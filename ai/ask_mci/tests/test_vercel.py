"""B8v Vercel hosting: the deploy folder, the entry the Python runtime serves, the serverless config, the
read-only file system, the service-principal token and the qualified-lead labels. Offline: no network, no API
key, no Vercel; the `handler` class runs in a loopback HTTPServer the way Vercel's runtime runs it."""

import errno
import http.client
import importlib.util
import io
import json
import os
import subprocess
import sys
import threading
import urllib.error
from http.server import HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
from ask_mci import app as web
from ask_mci import assistant as assistant_mod
from ask_mci import config
from ask_mci.assistant import Assistant
from ask_mci.config import Config, load_config
from ask_mci.executors import ExecutorError, FixtureExecutor, PowerBIRestExecutor
from ask_mci.guardrails import Guardrails
from ask_mci.highlights import HIGHLIGHTS_QUESTION
from ask_mci.metrics import METRICS, SCENARIO_OUTPUTS
from ask_mci.prompts import SYSTEM_PROMPT
from ask_mci.results import MARKETING_SOURCED_QL, QL_SPLIT_NOTE
from ask_mci.tool_schema import validate_request

PACKAGE = Path(__file__).resolve().parents[1]
VERCEL = PACKAGE / "vercel"
sys.path.insert(0, str(PACKAGE / "deploy"))
import build_vercel  # noqa: E402

FX = FixtureExecutor()
ENV = [
    "ASK_MCI_HOSTED",
    "ASK_MCI_PLATFORM",
    "PORT",
    "ASK_MCI_PORT",
    "ASK_MCI_HOST",
    "ASK_MCI_EXECUTOR",
    "ASK_MCI_FALLBACK",
    "ASK_MCI_PROBE",
    "ASK_MCI_PBI_AUTH",
    "ASK_MCI_GUARDRAILS",
    "ASK_MCI_ACCESS_CODE",
    "ASK_MCI_DATASET_ID",
    "ASK_MCI_WORKSPACE_ID",
    "ASK_MCI_LOG_DIR",
    "ASK_MCI_MODEL",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "AZURE_TENANT_ID",
    "AZURE_CLIENT_ID",
    "AZURE_CLIENT_SECRET",
    "ASK_MCI_FIXTURE_CSV",
]


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(config, "LOCAL_CONFIG", tmp_path / "absent.json")
    return monkeypatch


# -- config ---------------------------------------------------------------------------------------------------
def test_vercel_platform_defaults(clean_env):
    cfg = load_config(platform="vercel")
    assert (cfg.platform, cfg.hosted, cfg.guardrails, cfg.fallback) == ("vercel", True, True, "fixture")
    assert (cfg.executor, cfg.pbi_auth, cfg.access_code) == ("fixture", "client_secret", "")
    assert cfg.log_dir.as_posix().endswith("/tmp/ask_mci")
    clean_env.setenv("ASK_MCI_PLATFORM", "vercel")
    assert load_config().platform == "vercel"
    clean_env.setenv("ASK_MCI_PLATFORM", "heroku")
    with pytest.raises(ValueError):
        load_config()


def test_local_and_azure_defaults_unchanged(clean_env):
    cfg = load_config()
    assert (cfg.platform, cfg.hosted, cfg.pbi_auth, cfg.log_dir) == ("local", False, "az", config.LOG_DIR)
    clean_env.setenv("ASK_MCI_HOSTED", "true")
    assert load_config().pbi_auth == "identity"


# -- the deploy folder ----------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("vercel_build")
    return out, {f.as_posix() for f in build_vercel.build(out)}


def test_build_is_self_contained(built):
    out, files = built
    for need in (
        "api/index.py",
        "vercel.json",
        ".vercelignore",
        "requirements.txt",
        ".python-version",
        "ask_mci/app.py",
        "ask_mci/answer_check.py",
        "ask_mci/highlights.py",
        "data/expected_sql.csv",
    ):
        assert need in files, need
    assert not {f for f in files if "tests/" in f or "logs/" in f or ".venv" in f or f.endswith(".jsonl")}
    assert "ask_mci/eval_gate.py" not in files and "ask_mci/smoke_test.py" not in files
    assert {f.split("/")[0] for f in files} <= {
        "api",
        "ask_mci",
        "data",
        "vercel.json",
        ".vercelignore",
        "requirements.txt",
        ".python-version",
        "README.md",
    }
    assert (out / "data" / "expected_sql.csv").read_bytes() == build_vercel.SAVED_DATA.read_bytes()


def test_vercel_json_and_requirements():
    vj = json.loads((VERCEL / "vercel.json").read_text(encoding="utf-8"))
    fn = vj["functions"]["api/index.py"]
    assert fn["maxDuration"] == 60 and "ask_mci/**" in fn["includeFiles"] and "data/**" in fn["includeFiles"]
    assert len(vj["regions"]) == 1  # Hobby: one region
    assert vj["rewrites"] == [{"source": "/(.*)", "destination": "/api/index"}]
    reqs = [ln.split("#")[0].strip() for ln in (VERCEL / "requirements.txt").read_text().splitlines()]
    assert [r for r in reqs if r] == ["anthropic>=2.16,<3"]
    ignore = (VERCEL / ".vercelignore").read_text()
    for pattern in (".venv", "__pycache__", "logs", "tests"):
        assert pattern in ignore


def test_built_entry_runs_alone(built, tmp_path):
    """The built folder imports and answers /health and a question from its own copy (no repo paths)."""
    out, _ = built
    script = (
        "import json, runpy, threading, http.client\n"
        "from http.server import HTTPServer\n"
        "ns = runpy.run_path('api/index.py')\n"
        "import ask_mci, ask_mci.oracle as o\n"
        "srv = HTTPServer(('127.0.0.1', 0), ns['handler'])\n"
        "threading.Thread(target=srv.serve_forever, daemon=True).start()\n"
        "c = http.client.HTTPConnection('127.0.0.1', srv.server_address[1], timeout=10)\n"
        "c.request('GET', '/health'); h = c.getresponse(); health = json.loads(h.read())\n"
        "c.request('POST', '/api/ask', body=json.dumps({'question': 'q', 'view': 'page=overview'}),\n"
        "          headers={'Content-Type': 'application/json'}); a = c.getresponse(); ask = json.loads(a.read())\n"
        "print(json.dumps({'pkg': ask_mci.__file__, 'csv': str(o.EXPECTED_CSV), 'health': [h.status, health],\n"
        "                  'ask': [a.status, ask]}))\n"
    )
    env = {k: v for k, v in os.environ.items() if k not in ENV and not k.startswith("ASK_MCI_")}
    env["ASK_MCI_LOG_DIR"] = str(tmp_path)
    proc = subprocess.run(
        [sys.executable, "-I", "-c", script], cwd=out, env=env, capture_output=True, text=True, timeout=120
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    got = json.loads(proc.stdout.strip().splitlines()[-1])
    assert Path(got["pkg"]).resolve().is_relative_to(out.resolve())
    assert Path(got["csv"]).resolve() == (out / "data" / "expected_sql.csv").resolve()
    status, health = got["health"]
    assert status == 200 and health["status"] == "ok" and health["saved_data"] and not health["model_key_set"]
    status, ask = got["ask"]
    assert status == 200 and set(ask) == {"data", "error"} and ask["data"] is None
    assert ask["error"].startswith("The assistant cannot answer right now")  # no key yet: plain, no setup detail


# -- the entry the runtime serves -----------------------------------------------------------------------------
def _resp(stop, content):
    usage = SimpleNamespace(
        input_tokens=100, output_tokens=50, cache_creation_input_tokens=0, cache_read_input_tokens=0
    )
    return SimpleNamespace(stop_reason=stop, content=content, usage=usage, _request_id="req_test")


class FakeClient:
    def __init__(self, texts):
        self.texts, self.calls = list(texts), []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        return _resp("end_turn", [SimpleNamespace(type="text", text=self.texts.pop(0))])


ANSWER = {
    "headline": "CPQL: $862, -1.3% vs LY",
    "meaning": "m",
    "next_step": "n",
    "filter_context": {
        "period": "YTD",
        "compare": "LY",
        "attribution_model": "Linear",
        "slice": "All",
        "filters": "none",
    },
    "caveats": ["Synthetic data."],
    "follow_ups": ["a", "b"],
}
HIGHLIGHTS = {
    "highlights": [
        {
            "metric": "CPQL",
            "value": "$862",
            "change": "-1.3%",
            "baseline": "vs LY",
            "direction": "good",
            "sentence": "s",
        }
    ],
    "filter_context": ANSWER["filter_context"],
    "caveats": [],
}


@pytest.fixture
def entry(clean_env, tmp_path):
    """Load vercel/api/index.py as Vercel does and serve its `handler` class on loopback."""
    clean_env.setenv("ASK_MCI_LOG_DIR", str(tmp_path))
    spec = importlib.util.spec_from_file_location("vercel_index_under_test", VERCEL / "api" / "index.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    servers = []

    def start(texts=()):
        if texts:  # swap the real client for a fake one; everything else stays as the entry wired it
            cfg = web.Handler.cfg
            web.configure_handler(
                cfg,
                executor=FX,
                assistant=Assistant(FX, client=FakeClient(texts), model="m", log_dir=tmp_path),
                guard=Guardrails(cfg),
            )
        srv = HTTPServer(("127.0.0.1", 0), mod.handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return srv.server_address[1]

    yield mod, start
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


def _keys(o):
    if isinstance(o, dict):
        return set(o) | {k for v in o.values() for k in _keys(v)}
    if isinstance(o, list):
        return {k for v in o for k in _keys(v)}
    return set()


def test_entry_is_the_app_handler_configured_for_vercel(entry):
    mod, _ = entry
    assert issubclass(mod.handler, web.Handler) and mod.handler.__name__ == "handler"
    cfg = mod.handler.cfg
    assert cfg.platform == "vercel" and cfg.hosted and mod.handler.guard is not None
    assert mod.handler.executor.name == "fixture"
    assert not hasattr(mod, "app") and not hasattr(mod, "application")  # the runtime must pick `handler`


def test_entry_get_page_and_health(entry):
    _, start = entry
    port = start()
    status, h, body = call(port, "GET", "/?page=channel&year=2026&compare=QoQ")
    assert status == 200 and "Insights Assistant" in body and "Answers use a saved copy" in body
    assert (
        h["strict-transport-security"].startswith("max-age=")
        and "frame-ancestors 'self'" in h["content-security-policy"]
    )
    status, _, body = call(port, "GET", "/health")
    data = json.loads(body)
    assert status == 200 and data == {
        "status": "ok",
        "executor": "fixture",
        "saved_data": True,
        "model_key_set": False,
        "knowledge": True,
    }  # B8u: knowledge.md loaded
    assert call(port, "GET", "/api/index")[0] == 404


def test_entry_post_answer_and_highlights_carry_no_cost(entry):
    _, start = entry
    port = start([json.dumps(ANSWER), json.dumps(HIGHLIGHTS)])
    hdr = {"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https"}
    status, _, body = call(port, "POST", "/api/ask", {"question": "Why is CPQL up?", "view": "page=channel"}, hdr)
    reply = json.loads(body)
    assert status == 200 and set(reply) == {"data", "error"} and reply["data"]["headline"].startswith("CPQL")
    assert not {k for k in _keys(reply) if "cost" in k or "usage" in k or "token" in k}
    status, _, body = call(port, "POST", "/api/ask", {"mode": "highlights", "view": "page=channel"}, hdr)
    reply = json.loads(body)
    assert status == 200 and reply["data"]["kind"] == "highlights" and reply["data"]["highlights"][0]["colour"]
    assert not {k for k in _keys(reply) if "cost" in k or "usage" in k or "token" in k}
    assert (
        HIGHLIGHTS_QUESTION
        in json.loads((Path(web.Handler.cfg.log_dir) / "questions.jsonl").read_text(encoding="utf-8").splitlines()[-1])[
            "question"
        ]
    )


def test_entry_without_key_answers_plainly(entry):
    _, start = entry
    port = start()  # the real SDK client, no ANTHROPIC_API_KEY: no network call is attempted
    status, _, body = call(port, "POST", "/api/ask", {"question": "q", "view": ""})
    reply = json.loads(body)
    assert status == 200 and reply["data"] is None
    assert reply["error"] == "The assistant cannot answer right now. Please try again in a few minutes."


def test_missing_key_is_caught_before_the_sdk(clean_env):
    a = Assistant(FX, model="m", log=False)  # real client, no key in the environment
    ans = a.ask("q", web.parse_view(""))
    assert ans.error == "The Anthropic API key in ANTHROPIC_API_KEY is not set." and ans.model_calls == 0
    assert web.public_error(ans.error, True).startswith("The assistant cannot answer right now")


# -- read-only file system --------------------------------------------------------------------------------------
def _read_only(*_a, **_k):
    raise OSError(errno.EROFS, "Read-only file system")


def test_guardrails_tolerate_a_read_only_file_system(monkeypatch, tmp_path):
    g = Guardrails(Config(log_dir=tmp_path, daily_questions=2, rate_per_ip_hour=100))
    (tmp_path / f"usage-{g._today()}.json").write_text('{"questions": 0}', encoding="utf-8")  # unreadable below
    monkeypatch.setattr(Path, "mkdir", _read_only)
    monkeypatch.setattr(Path, "write_text", _read_only)
    monkeypatch.setattr(Path, "read_text", _read_only)
    assert g.admit("a") is None and g.admit("b") is None
    g.record_cost(0.01)
    assert g.admit("c").reason == "daily_questions"  # the caps hold in memory
    assert g.status()["questions"] == 2


def test_question_log_tolerates_a_read_only_file_system(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(Path, "mkdir", _read_only)
    monkeypatch.setattr(assistant_mod, "open", _read_only, raising=False)
    a = Assistant(FX, client=FakeClient([json.dumps(ANSWER)]), model="m", log_dir=tmp_path / "ro")
    ans = a.ask("q", web.parse_view(""))
    assert ans.error is None and ans.data["headline"].startswith("CPQL")
    assert "question log: could not write (OSError)" in capsys.readouterr().err


def test_post_answers_on_a_read_only_file_system(entry, monkeypatch):
    _, start = entry
    port = start([json.dumps(ANSWER)])
    monkeypatch.setattr(Path, "mkdir", _read_only)
    monkeypatch.setattr(Path, "write_text", _read_only)
    monkeypatch.setattr(assistant_mod, "open", _read_only, raising=False)
    status, _, body = call(port, "POST", "/api/ask", {"question": "q", "view": ""})
    assert status == 200 and json.loads(body)["data"]["headline"].startswith("CPQL")


# -- Power BI on Vercel: service principal, client secret ------------------------------------------------------
class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def test_client_secret_token(clean_env, monkeypatch):
    clean_env.setenv("AZURE_TENANT_ID", "tenant-1")
    clean_env.setenv("AZURE_CLIENT_ID", "client-1")
    clean_env.setenv("AZURE_CLIENT_SECRET", "s3cret-value")
    seen = []

    def fake_urlopen(req, timeout):
        seen.append((req.full_url, req.data.decode()))
        return FakeResponse(json.dumps({"access_token": "tok-9", "expires_in": 3599}).encode())

    monkeypatch.setattr(PowerBIRestExecutor, "_urlopen", staticmethod(fake_urlopen))
    ex = PowerBIRestExecutor("ds", "ws", auth="client_secret")
    assert ex._access_token() == "tok-9" and ex._access_token() == "tok-9" and len(seen) == 1
    url, body = seen[0]
    assert url == "https://login.microsoftonline.com/tenant-1/oauth2/v2.0/token"
    assert "grant_type=client_credentials" in body and "scope=https%3A%2F%2Fanalysis.windows.net" in body


def test_client_secret_errors_never_show_the_secret(clean_env, monkeypatch):
    with pytest.raises(ExecutorError) as e:
        PowerBIRestExecutor("ds", auth="client_secret")._access_token()
    assert "AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET" in str(e.value)
    for k, v in (("AZURE_TENANT_ID", "t"), ("AZURE_CLIENT_ID", "c"), ("AZURE_CLIENT_SECRET", "s3cret-value")):
        clean_env.setenv(k, v)

    def refused(req, timeout):
        body = json.dumps(
            {
                "error": "invalid_client",
                "error_codes": [7000215],
                "error_description": "Invalid client secret s3cret-value",
            }
        ).encode()
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(body))

    monkeypatch.setattr(PowerBIRestExecutor, "_urlopen", staticmethod(refused))
    with pytest.raises(ExecutorError) as e:
        PowerBIRestExecutor("ds", auth="client_secret")._access_token()
    assert "invalid_client" in str(e.value) and "AADSTS7000215" in str(e.value) and "s3cret" not in str(e.value)


def test_powerbi_on_vercel_falls_back_with_the_banner(clean_env):
    clean_env.setenv("ASK_MCI_EXECUTOR", "powerbi")  # no dataset id, no service principal yet
    from ask_mci.executors import make_executor

    ex = make_executor(cfg=load_config(platform="vercel"))
    assert ex.using_fallback and web.banner_text(ex) == web.SAVED_DATA_BANNER


# -- labels (reporting language standard) ---------------------------------------------------------------------
def _tool(metric, slice_by="none", **filters):
    f = {
        "attribution_model": "Linear",
        "channel": None,
        "channel_group": None,
        "region": None,
        "business_segment": None,
        "scenario": None,
        **filters,
    }
    req = validate_request({"metric": metric, "period": "2026", "compare": "none", "slice_by": slice_by, "filters": f})
    return json.loads(FX.run(req).to_tool_json())


def test_page1_count_is_all_qualified_leads():
    assert METRICS["sales_qualified_leads"].name == "All Qualified Leads"
    assert METRICS["sales_qualified_leads"].measure == "Sales-Qualified Leads"  # the model's measure, unchanged
    total = _tool("sales_qualified_leads")
    assert total["metric"] == "All Qualified Leads" and total["rows"][0]["current"] == 1626
    cards = _tool("overview_cards")
    assert "All Qualified Leads" in [r["label"] for r in cards["rows"]]


def test_channel_split_is_marketing_sourced():
    by_channel = _tool("sales_qualified_leads", "channel")
    assert by_channel["metric"] == MARKETING_SOURCED_QL and QL_SPLIT_NOTE in by_channel["notes"]
    one = _tool("sales_qualified_leads", channel="Webinars")
    assert one["metric"] == MARKETING_SOURCED_QL
    labels = {k: lbl for k, lbl, *_ in SCENARIO_OUTPUTS}
    assert "Marketing-Sourced Qualified Leads" in labels["baseline_qualified_leads"]


def test_glossary_uses_the_report_names():
    assert "All Qualified Leads (metric sales_qualified_leads" in SYSTEM_PROMPT
    assert "Marketing-Sourced Qualified Leads (Pages 2 and 3)" in SYSTEM_PROMPT
    assert "- Sales-Qualified Leads:" not in SYSTEM_PROMPT and "cost per sales-qualified" not in SYSTEM_PROMPT
    names = " ".join(m.name for m in METRICS.values())
    assert "Sales-Qualified" not in names
