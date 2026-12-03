"""The /demo page: the Publish to web report beside the assistant in one browser page. The route, its frame
headers, compact mode, the page picker's URLs (the existing URL contract) and the rule that no reply carries
cost or usage. Offline: a fake assistant, the fixture executor, no network."""

import html
import http.client
import itertools
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from ask_mci.app import CSP, DEMO_CSP, DEMO_HINT, DEMO_PAGE, PAGE, REPORT_URL, make_server
from ask_mci.assistant import Answer
from ask_mci.config import Config
from ask_mci.executors import FixtureExecutor
from ask_mci.metrics import ATTRIBUTION_MODELS
from ask_mci.url_contract import COMPARES, PAGES, YEARS, ViewContext, build_query, parse_view

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / "deploy"))
import build_vercel  # noqa: E402

FORBIDDEN_KEYS = {"cost", "cost_usd", "usage", "tokens", "input_tokens", "output_tokens", "model_calls"}
HL_DATA = {
    "highlights": [
        {
            "metric": "CPQL",
            "value": "$862",
            "change": "",
            "baseline": "all channels",
            "direction": "neutral",
            "sentence": "Cost per qualified lead across all channels.",
        }
    ],
    "filter_context": {"period": "YTD Jan–Nov 2026"},
    "caveats": ["Synthetic data."],
}


class FakeAssistant:
    """Counts model calls; every answer carries a cost the server must keep to itself."""

    def __init__(self):
        self.calls = []

    def ask(self, question, view, mode="answer"):
        self.calls.append((mode, question))
        data = HL_DATA if mode == "highlights" else {"headline": "ok", "kind": "answer"}
        return Answer(question=question, view=view.as_dict(), data=data, cost_usd=0.002, model_calls=2, mode=mode)


@pytest.fixture
def serve(tmp_path):
    servers = []

    def start(assistant=None, **cfg_kw):
        cfg = Config(host="127.0.0.1", port=0, log_dir=tmp_path, **cfg_kw)
        srv = make_server(cfg, executor=FixtureExecutor(), assistant=assistant or FakeAssistant())
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return srv.server_address[1]

    yield start
    for s in servers:
        s.shutdown()
        s.server_close()


def call(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    data = json.dumps(body).encode() if body is not None else None
    conn.request(method, path, body=data, headers={"Content-Type": "application/json", **(headers or {})})
    r = conn.getresponse()
    out = r.status, {k.lower(): v for k, v in r.getheaders()}, r.read().decode("utf-8")
    conn.close()
    return out


def picker(body: str) -> dict:
    return json.loads(re.search(r"const P = (\{.*?\});\n", body).group(1))


def ask_src(body: str) -> str:
    return html.unescape(re.search(r'<iframe id="ask" title="Insights Assistant" src="([^"]+)"', body).group(1))


def js_query(p: dict, page: str, year: str, compare: str, model: str) -> str:
    """The page's query() function, joined the same way (test_js_query_matches_the_page keeps them in step)."""
    return f"page={page}&year={year}&compare={compare}&filters={p['filters'][model]}"


def _keys(o):
    if isinstance(o, dict):
        return set(o) | {k for v in o.values() for k in _keys(v)}
    if isinstance(o, list):
        return {k for v in o for k in _keys(v)}
    return set()


# -- the route ------------------------------------------------------------------------------------------------
def test_demo_serves_the_report_and_the_assistant(serve):
    port = serve()
    status, h, body = call(port, "GET", "/demo")
    assert status == 200 and h["content-type"].startswith("text/html")
    assert f'src="{html.escape(REPORT_URL)}"' in body and "allowFullScreen" in body
    assert "app.fabric.microsoft.com/view?r=" in body
    assert ask_src(body) == "/?compact=1&page=overview&year=2026&compare=YoY&filters=model%3ALinear"
    assert "Marketing Channel Intelligence <span>&middot; report + Insights Assistant</span>" in body
    assert html.escape(DEMO_HINT) in body and "Saved data" in body
    assert 'href="/?page=overview&amp;year=2026' in body  # "Assistant only" keeps the view
    assert call(port, "GET", "/demo/")[0] == 200
    assert call(port, "HEAD", "/demo")[0] == 200
    assert call(port, "GET", "/demo/x")[0] == 404


def test_demo_layout_split_and_stack():
    assert ".report{flex:1 1 auto" in DEMO_PAGE and ".panel{flex:0 0 clamp(340px,26%,420px)" in DEMO_PAGE
    assert "@media(max-width:1099px)" in DEMO_PAGE and ".split{flex-direction:column}" in DEMO_PAGE
    # report first in the markup, so it stacks on top on narrow screens
    assert DEMO_PAGE.index('class="report"') < DEMO_PAGE.index('class="panel"')


def test_demo_takes_the_view_from_its_url(serve):
    q = "page=channel&year=2025&compare=QoQ&filters=model%3AFirst%20Touch%3Bregion%3AEurope"
    _, _, body = call(serve(), "GET", f"/demo?{q}")
    assert ask_src(body) == f"/?compact=1&{q}"
    p = picker(body)
    assert p["state"] == {"page": "channel", "year": "2025", "compare": "QoQ", "model": "First Touch"}
    assert p["filters"]["Linear"] == "model%3ALinear%3Bregion%3AEurope"  # the region stays when the model changes


def test_demo_page_has_no_em_dash_or_control_characters():
    for text in (DEMO_PAGE, PAGE, DEMO_HINT):
        assert chr(0x2014) not in text
    assert not [c for c in DEMO_PAGE if ord(c) < 32 and c != chr(10)]


# -- headers --------------------------------------------------------------------------------------------------
def test_demo_csp_frames_fabric_and_self(serve):
    port = serve()
    _, h, _ = call(port, "GET", "/demo")
    csp = h["content-security-policy"]
    assert csp == DEMO_CSP
    assert "frame-src https://app.fabric.microsoft.com https://app.powerbi.com 'self'" in csp
    assert "frame-ancestors 'self'" in csp and h["x-frame-options"] == "SAMEORIGIN"


def test_assistant_page_may_be_framed_by_its_own_site_only(serve):
    port = serve()
    for path in ("/", "/?compact=1&page=channel"):
        _, h, _ = call(port, "GET", path)
        assert h["content-security-policy"] == CSP
        assert "frame-ancestors 'self'" in CSP and "'none'" not in CSP.split("frame-ancestors")[1]
        assert h["x-frame-options"] == "SAMEORIGIN"  # not DENY: /demo frames it
        assert "frame-src" not in CSP  # the assistant page itself frames nothing (default-src 'none')


# -- compact mode ---------------------------------------------------------------------------------------------
def test_compact_mode_hides_the_header(serve):
    port = serve()
    _, _, compact = call(port, "GET", "/?compact=1&page=channel")
    _, _, full = call(port, "GET", "/?page=channel")
    assert '<body class="compact">' in compact and '<body class="">' in full
    assert "body.compact header{display:none}" in PAGE
    assert "body.compact .hl{grid-template-columns:1fr" in PAGE  # three highlight cards stack in the narrow panel
    # the same assistant: highlights, topics, questions and explain mode all still on the page
    for part in ('id="hlbox"', 'id="topics"', 'id="qi"', "loadHighlights(false);", "d.kind==='explain'"):
        assert part in compact


def test_compact_flag_does_not_change_the_view():
    assert parse_view("compact=1&page=channel&year=2025").as_dict() == parse_view("page=channel&year=2025").as_dict()
    assert not parse_view("compact=1").warnings


def test_main_page_links_to_demo(serve):
    _, _, body = call(serve(), "GET", "/?page=projection")
    assert '<a class="hlink" id="demolink" href="/demo">Report + assistant</a>' in body
    assert "document.getElementById('demolink').href='/demo?'+QS" in body  # carries the view across


# -- the page picker ------------------------------------------------------------------------------------------
def test_js_query_matches_the_page():
    assert (
        "function query(){ return 'page='+s.page+'&year='+s.year+'&compare='+s.compare+'&filters='+P.filters[s.model]; }"
        in DEMO_PAGE
    )
    assert "ask.src='/?compact=1&'+q" in DEMO_PAGE


def test_picker_options_come_from_the_contract(serve):
    p = picker(call(serve(), "GET", "/demo")[2])
    assert [k for k, _ in p["pages"]] == list(PAGES)
    assert [label for _, label in p["pages"]] == ["Overview", "Channel & Campaign", "Investment Projection"]
    assert p["years"] == list(YEARS) and p["compares"] == list(COMPARES) and p["models"] == ATTRIBUTION_MODELS
    assert p["state"] == {"page": "overview", "year": "2026", "compare": "YoY", "model": "Linear"}


def test_every_picker_choice_is_a_valid_contract_url(serve):
    p = picker(call(serve(), "GET", "/demo")[2])
    combos = list(itertools.product([k for k, _ in p["pages"]], p["years"], p["compares"], p["models"]))
    assert len(combos) == 81
    for page, year, compare, model in combos:
        q = js_query(p, page, year, compare, model)
        assert set(re.findall(r"([a-z]+)=", q)) == {"page", "year", "compare", "filters"}  # no new parameters
        v = parse_view(q)
        assert not v.warnings, (q, v.warnings)
        assert (v.page, str(v.year), v.compare, v.attribution_model) == (page, year, compare, model)
        assert q == build_query(v)


def test_build_query_round_trips_with_filters():
    views = [
        ViewContext(),
        ViewContext(page="channel", year=2024, compare="MoM", attribution_model="Last Touch", region="Asia"),
        ViewContext(page="projection", business_segment="Life Sciences", channel="Trade Shows & Events"),
        ViewContext(channel_group="Partner"),
    ]
    for v in views:
        back = parse_view(build_query(v))
        assert back.as_dict() == v.as_dict() and not back.warnings


# -- cost -----------------------------------------------------------------------------------------------------
def test_demo_makes_no_model_call(serve):
    fake = FakeAssistant()
    port = serve(assistant=fake)
    call(port, "GET", "/demo")
    call(port, "GET", "/demo?page=projection")
    assert fake.calls == []
    assert "/api/ask" not in DEMO_PAGE and "fetch(" not in DEMO_PAGE  # the framed / loads the highlights, as alone


def test_highlights_cache_shared_with_the_compact_view(serve):
    fake = FakeAssistant()
    port = serve(assistant=fake)
    for qs in ("compact=1&page=channel&year=2026&compare=YoY&filters=model%3ALinear", "page=channel"):
        status, _, body = call(port, "POST", "/api/ask", {"mode": "highlights", "view": qs})
        assert status == 200 and json.loads(body)["data"]["highlights"]
    assert [m for m, _ in fake.calls] == ["highlights"]  # the second view is the same view: served from the cache


def test_no_cost_or_usage_in_any_reply(serve):
    port = serve()
    view = "compact=1&page=overview&year=2026&compare=YoY&filters=model%3ALinear"
    for body in ({"question": "Which channel?", "view": view}, {"mode": "highlights", "view": view, "refresh": True}):
        status, _, text = call(port, "POST", "/api/ask", body)
        reply = json.loads(text)
        assert status == 200 and set(reply) == {"data", "error"}
        assert not _keys(reply) & FORBIDDEN_KEYS
        assert "0.002" not in text
    for path in ("/demo", "/?compact=1"):
        text = call(port, "GET", path)[2]
        assert "cost_usd" not in text and "usage" not in text.lower() and "0.002" not in text


# -- access code and Vercel -----------------------------------------------------------------------------------
def test_demo_needs_the_access_code_when_one_is_set(serve):
    port = serve(access_code="demo-42")
    assert call(port, "GET", "/demo")[0] == 403
    status, h, body = call(port, "GET", "/k/demo-42/demo?page=channel")
    assert status == 200 and "app.fabric.microsoft.com" in body
    cookie = h["set-cookie"].split(";")[0]
    # the framed assistant page then opens with the cookie the /demo response set
    assert call(port, "GET", "/?compact=1&page=channel", headers={"Cookie": cookie})[0] == 200


def test_built_vercel_folder_serves_demo(tmp_path):
    out = tmp_path / "vercel_build"
    build_vercel.build(out)
    script = (
        "import json, runpy, threading, http.client\n"
        "from http.server import HTTPServer\n"
        "ns = runpy.run_path('api/index.py')\n"
        "srv = HTTPServer(('127.0.0.1', 0), ns['handler'])\n"
        "threading.Thread(target=srv.serve_forever, daemon=True).start()\n"
        "c = http.client.HTTPConnection('127.0.0.1', srv.server_address[1], timeout=10)\n"
        "res = {}\n"
        "for p in ('/demo?page=channel', '/?compact=1&page=channel'):\n"
        "    c.request('GET', p); r = c.getresponse(); b = r.read().decode()\n"
        "    res[p] = [r.status, r.getheader('Content-Security-Policy'), r.getheader('X-Frame-Options'),\n"
        "              'app.fabric.microsoft.com' in b, '<body class=\"compact\">' in b]\n"
        "print(json.dumps(res))\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ASK_MCI_", "ANTHROPIC_", "AZURE_"))}
    env["ASK_MCI_LOG_DIR"] = str(tmp_path / "logs")
    proc = subprocess.run(
        [sys.executable, "-I", "-c", script], cwd=out, env=env, capture_output=True, text=True, timeout=120
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    got = json.loads(proc.stdout.strip().splitlines()[-1])
    status, csp, xfo, has_report, _ = got["/demo?page=channel"]
    assert status == 200 and has_report and "frame-src https://app.fabric.microsoft.com" in csp and xfo == "SAMEORIGIN"
    status, csp, xfo, _, compact = got["/?compact=1&page=channel"]
    assert status == 200 and compact and "frame-ancestors 'self'" in csp and xfo == "SAMEORIGIN"
