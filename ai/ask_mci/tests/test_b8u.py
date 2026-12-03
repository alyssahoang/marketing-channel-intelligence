"""B8u: explain answers and the report knowledge, the highlights cache, question visibility and labels, the bar
chart, the "Show the numbers" fold-out and the steps, the data badge. Offline, no API calls."""

from __future__ import annotations

import http.client
import json
import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from ask_mci import answer_view
from ask_mci.answer_check import check_explain
from ask_mci.app import LIVE_BADGE, PAGE, SAVED_DATA_BADGE, SAVED_DATA_BANNER, badge_text, make_server
from ask_mci.assistant import Answer, Assistant
from ask_mci.config import Config
from ask_mci.eval_gate import evaluate
from ask_mci.executors import FixtureExecutor
from ask_mci.guided import EXPLAIN_QUESTIONS, QUESTIONS, TOPICS, by_topic, chips, visible
from ask_mci.hl_cache import HighlightsCache, view_key
from ask_mci.knowledge import KNOWLEDGE_MD, knowledge_numbers, load_knowledge
from ask_mci.oracle import load_oracle
from ask_mci.prompts import ANSWER_SCHEMA, EXPLAIN_FIELDS, SYSTEM_PROMPT, SYSTEM_TEXT
from ask_mci.url_contract import parse_view

PACKAGE = Path(__file__).resolve().parents[1]
REPO = PACKAGE.parents[1]
FX = FixtureExecutor()


def tool_input(metric, slice_by="none", compare="YoY", period="2026", **filters):
    f = {
        "attribution_model": "Linear",
        "channel": None,
        "channel_group": None,
        "region": None,
        "business_segment": None,
        "scenario": None,
        **filters,
    }
    return {"metric": metric, "period": period, "compare": compare, "slice_by": slice_by, "filters": f}


def calls(*inputs):
    a = Assistant(FX, client=SimpleNamespace(), model="m", log=False)
    return [a.run_tool(i) for i in inputs]


# -- knowledge ----------------------------------------------------------------------------------------------
def test_knowledge_is_built_small_and_in_the_cached_system_block():
    text = load_knowledge()
    assert text.startswith("# Report knowledge")
    assert len(text) <= 24_000  # about 9,000 tokens at this text's 2.7 characters a token
    for need in (
        "### Pipeline per $",
        "### Marketing ROI",
        "### Qualified Lead Credit (heatmap)",
        "Credit by attribution model",
        "$8.30",
        "$7.30",
        "1,626",
        "1,605",
        "Rate changes are in points",
    ):
        assert need in text, need
    for banned in ("DAX", "CALCULATE(", "SUMMARIZECOLUMNS", "Mock-up filters", chr(0x2014)):
        assert banned not in text, banned
    assert SYSTEM_TEXT.startswith(SYSTEM_PROMPT) and text in SYSTEM_TEXT


def test_knowledge_is_newer_than_its_sources():
    built = KNOWLEDGE_MD.stat().st_mtime
    for src in ("docs/kpi_dictionary.xlsx", "docs/report_guide.md", "docs/reporting_language_standard.md"):
        assert built >= (REPO / src).stat().st_mtime, f"rerun deploy/build_knowledge.py: {src} changed"


def test_knowledge_numbers_include_the_roi_example():
    nums = knowledge_numbers()
    assert 8.30 in nums and 7.30 in nums and 1626 in nums and 1605 in nums


def test_the_system_block_is_what_the_assistant_sends():
    from ask_mci.assistant import SYSTEM

    assert SYSTEM[0]["text"] == SYSTEM_TEXT and SYSTEM[0]["cache_control"] == {"type": "ephemeral"}


# -- explain schema and prompt --------------------------------------------------------------------------------
def test_answer_schema_has_kind_key_figure_and_explain():
    props = ANSWER_SCHEMA["properties"]
    assert props["kind"]["enum"] == ["answer", "explain"]
    assert set(ANSWER_SCHEMA["required"]) == set(props) and ANSWER_SCHEMA["additionalProperties"] is False
    ex = props["explain"]
    assert tuple(ex["required"]) == EXPLAIN_FIELDS and ex["additionalProperties"] is False
    assert set(EXPLAIN_FIELDS) == {"what_it_means", "how_worked_out", "how_to_read", "where_in_report", "todays_figure"}


def test_prompt_has_short_headline_and_missing_comparison_rules():
    assert "at most 12 words" in SYSTEM_PROMPT
    assert "When a comparison does not exist" in SYSTEM_PROMPT and "leave it out" in SYSTEM_PROMPT
    assert "# Explain questions" in SYSTEM_PROMPT and "todays_figure" in SYSTEM_PROMPT


GOOD_EXPLAIN = {
    "kind": "explain",
    "key_figure": "",
    "headline": "Marketing ROI: billed revenue returned per $1",
    "meaning": "",
    "next_step": "Compare channels on the Page 2 channel table.",
    "explain": {
        "what_it_means": "7.3x means each $1 of spend brought $8.30 of billed revenue, $7.30 above its cost.",
        "how_worked_out": "Attributed revenue minus marketing spend, divided by marketing spend.",
        "how_to_read": "Higher is better; it is revenue-based, not profit.",
        "where_in_report": "Page 2 Channel & Campaign Analysis: KPI card and channel table.",
        "todays_figure": "",
    },
    "filter_context": {
        "period": "YTD 2026",
        "compare": "LY",
        "attribution_model": "Linear",
        "slice": "All channels",
        "filters": "none",
    },
    "caveats": [],
    "follow_ups": ["Which channel has the best ROI?"],
}


def test_check_explain_passes_a_good_answer():
    checks = check_explain(GOOD_EXPLAIN, [], knowledge_numbers())
    assert all(ok for _, ok, _ in checks), checks


def test_check_explain_catches_invented_numbers_and_an_untraced_todays_figure():
    bad = json.loads(json.dumps(GOOD_EXPLAIN))
    bad["explain"]["what_it_means"] = "7.3x means each $1 brought $9.10 of revenue."
    names = {n for n, ok, _ in check_explain(bad, [], knowledge_numbers()) if not ok}
    assert "numbers from the knowledge text or a tool result" in names
    bad = json.loads(json.dumps(GOOD_EXPLAIN))
    bad["explain"]["todays_figure"] = "$30.1 YTD 2026"  # no tool call this turn
    names = {n for n, ok, _ in check_explain(bad, [], knowledge_numbers()) if not ok}
    assert names == {"today's figure from a get_metric result"}
    ok = check_explain(bad, [30.058], knowledge_numbers())
    assert all(o for _, o, _ in ok)


def test_check_explain_needs_sections_direction_and_page():
    bad = json.loads(json.dumps(GOOD_EXPLAIN))
    bad["kind"] = "answer"
    bad["explain"]["how_to_read"] = "It is revenue-based."
    bad["explain"]["where_in_report"] = ""
    names = {n for n, ok, _ in check_explain(bad, [], knowledge_numbers()) if not ok}
    assert names == {"kind is explain", "four sections filled", "how to read names a direction", "where names a page"}


def test_gate_scores_an_explain_question():
    q = next(q for q in EXPLAIN_QUESTIONS if q.qid == "E.3")
    ans = Answer(question=q.text, view=parse_view("page=channel").as_dict(), data=GOOD_EXPLAIN, executor="fixture")
    row = evaluate(q, ans, load_oracle(), FX)
    assert row["status"] == "PASS", row["checks"]
    ans.data = dict(GOOD_EXPLAIN, explain=dict(GOOD_EXPLAIN["explain"], what_it_means="It is a return."))
    assert evaluate(q, ans, load_oracle(), FX)["status"] == "FAIL"  # 8.30 and 7.30 missing


# -- questions: labels, visibility, the premise question -----------------------------------------------------------
def test_explain_topic_has_short_questions_with_keywords():
    title, _, ids = TOPICS[-1]
    assert title == "How to read the report" and len(ids) == 5
    assert all(q.extra["kind"] == "explain" and q.keywords for q in EXPLAIN_QUESTIONS)
    assert all(len(q.display) <= 45 for q in EXPLAIN_QUESTIONS)


def test_long_questions_get_short_labels_and_send_the_full_text():
    shown = {q["text"]: q["label"] for t in by_topic(live=True) for q in t["questions"]}
    full = "Which channel gets the most qualified-lead credit under first touch vs last touch?"
    assert shown[full] == "First vs last touch: who gets the credit?"
    assert all(len(label) <= 48 for label in shown.values())


def test_saved_data_hides_questions_it_cannot_answer():
    offline = {q["text"] for t in by_topic(live=False) for q in t["questions"]}
    live = {q["text"] for t in by_topic(live=True) for q in t["questions"]}
    hidden = {
        "How did Germany do vs last year?",
        "Which month had the highest CPQL this year?",
        "Which campaigns need attention?",
        "Which channel gets the most revenue credit under first touch vs linear?",
    }
    assert hidden <= live and not hidden & offline
    assert all(visible(q, live=False) == q.covered_offline for q in QUESTIONS if q.in_ui)


def test_premise_question_is_a_typed_test_only():
    p23t = next(q for q in QUESTIONS if q.qid == "P2.3t")
    assert p23t.text == "Why is cost per qualified lead up?" and not p23t.in_ui
    assert "Why is cost per qualified lead up?" not in chips("channel")
    assert "How has cost per qualified lead changed?" in chips("channel")
    shown = {q["text"] for t in by_topic(live=True) for q in t["questions"]}
    assert "Why is cost per qualified lead up?" not in shown


# -- highlights cache ---------------------------------------------------------------------------------------
def test_view_key_follows_the_view_and_executor():
    a = parse_view("page=channel&year=2026&compare=YoY&filters=model%3ALinear%3Bregion%3AEurope")
    b = parse_view("page=channel&year=2026&compare=YoY&filters=region%3AEurope%3Bmodel%3ALinear")
    c = parse_view("page=channel&year=2026&compare=QoQ&filters=model%3ALinear%3Bregion%3AEurope")
    assert view_key(a, "fixture") == view_key(b, "fixture")
    assert view_key(a, "fixture") != view_key(c, "fixture") != view_key(a, "powerbi")


def test_cache_memory_file_and_ttl(tmp_path):
    now = [1000.0]
    cache = HighlightsCache(tmp_path, clock=lambda: now[0])
    assert cache.get("k") is None
    cache.put("k", {"kind": "highlights", "highlights": [1]})
    assert cache.get("k") == {"kind": "highlights", "highlights": [1]}
    fresh = HighlightsCache(tmp_path, clock=lambda: now[0])  # a new instance (or a restart) reads the file
    assert fresh.get("k") == {"kind": "highlights", "highlights": [1]}
    now[0] += 24 * 3600 + 1
    assert cache.get("k") is None and fresh.get("k") is None


def test_cache_survives_a_read_only_folder(tmp_path):
    ro = tmp_path / "file-not-folder"
    ro.write_text("x")
    cache = HighlightsCache(ro)  # mkdir under a file fails: memory only
    cache.put("k", {"a": 1})
    assert cache.get("k") == {"a": 1}


HL = {
    "highlights": [
        {
            "metric": "CPQL",
            "value": "$862",
            "change": "-1.3%",
            "baseline": "vs LY ($873)",
            "direction": "good",
            "sentence": "Cheaper.",
        }
    ],
    "filter_context": {
        "period": "YTD 2026",
        "compare": "LY",
        "attribution_model": "Linear",
        "slice": "All channels",
        "filters": "none",
    },
    "caveats": [],
}
ANSWER = {
    "kind": "answer",
    "key_figure": "$73.2",
    "headline": "Webinars Pipeline per $, best of eight channels",
    "meaning": "Webinars return $73.2 of pipeline per $1.",
    "next_step": "Test more budget.",
    "explain": dict.fromkeys(EXPLAIN_FIELDS, ""),
    "filter_context": {
        "period": "YTD 2026",
        "compare": "LY",
        "attribution_model": "Linear",
        "slice": "By channel",
        "filters": "none",
    },
    "caveats": [],
    "follow_ups": [],
}


class FakeAssistant:
    def __init__(self):
        self.calls = []

    def ask(self, question, view, mode="answer"):
        self.calls.append(mode)
        if mode == "highlights":
            return Answer(
                question=question,
                view=view.as_dict(),
                data=HL,
                cost_usd=0.003,
                mode=mode,
                tool_calls=calls(tool_input("cpql")),
            )
        return Answer(
            question=question,
            view=view.as_dict(),
            data=ANSWER,
            cost_usd=0.001,
            tool_calls=calls(
                tool_input("attributed_pipeline_per_dollar", "channel"), tool_input("cpql"), tool_input("cpql", "month")
            ),
        )


@pytest.fixture
def server(tmp_path):
    fake = FakeAssistant()
    srv = make_server(Config(host="127.0.0.1", port=0, log_dir=tmp_path), executor=FX, assistant=fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1], fake, tmp_path
    srv.shutdown()
    srv.server_close()


def post(port, body):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("POST", "/api/ask", body=json.dumps(body), headers={"Content-Type": "application/json"})
    r = conn.getresponse()
    out = r.status, json.loads(r.read().decode("utf-8"))
    conn.close()
    return out


def get(port, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", path)
    r = conn.getresponse()
    out = r.status, r.read().decode("utf-8")
    conn.close()
    return out


def test_highlights_cached_per_view_and_refresh_asks_again(server):
    port, fake, folder = server
    body = {"mode": "highlights", "view": "page=channel&year=2026"}
    s1, r1 = post(port, body)
    s2, r2 = post(port, body)
    assert s1 == s2 == 200 and r1 == r2 and fake.calls == ["highlights"]  # the repeat cost nothing
    assert list((folder / "highlights_cache").glob("*.json"))
    assert r1["data"]["numbers"] and r1["data"]["steps"][0].startswith("Read CPQL")
    post(port, {**body, "refresh": True})
    assert fake.calls == ["highlights", "highlights"]
    post(port, {"mode": "highlights", "view": "page=channel&year=2025"})  # another view: a new read
    assert fake.calls == ["highlights"] * 3


def test_a_failed_highlights_answer_is_not_cached(tmp_path):
    cache = HighlightsCache(tmp_path)

    class Failing(FakeAssistant):
        def ask(self, question, view, mode="answer"):
            self.calls.append(mode)
            return Answer(question=question, view=view.as_dict(), data=None, error="no", mode=mode)

    fake = Failing()
    srv = make_server(Config(host="127.0.0.1", port=0, log_dir=tmp_path), executor=FX, assistant=fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]
        post(port, {"mode": "highlights", "view": "page=overview"})
        post(port, {"mode": "highlights", "view": "page=overview"})
        assert fake.calls == ["highlights", "highlights"]
        assert cache.get(view_key(parse_view("page=overview"), "fixture")) is None
    finally:
        srv.shutdown()
        srv.server_close()


def test_answer_route_adds_chart_numbers_and_steps_without_cost(server):
    port, _, _ = server
    status, body = post(port, {"question": "Which channel should get more budget?", "view": "page=channel"})
    assert status == 200 and set(body) == {"data", "error"}
    d = body["data"]
    assert d["kind"] == "answer" and d["key_figure"] == "$73.2"
    assert len(d["chart"]) == 1  # the month call failed offline; the total has no slice
    chart = d["chart"][0]
    assert chart["title"] == "Attributed Pipeline per $ by channel"
    assert chart["bars"][0] == {
        "label": "Webinars",
        "value": 73.208,
        "text": "$73.2",
        "width": 100.0,
        "highlight": True,
    }
    assert [b["highlight"] for b in chart["bars"]].count(True) == 1
    assert {
        "metric": "CPQL (cost per qualified lead)",
        "slice": "All channels",
        "period": "YTD Jan–Nov 2026",
        "value": "$862",
        "change": "-1.3% vs LY",
    } in d["numbers"]
    assert d["steps"][2] == "Tried CPQL (cost per qualified lead), by month: not in the saved data"
    text = json.dumps(body).lower()
    assert "cost_usd" not in text and "usage" not in text and "token" not in text


# -- chart, numbers and steps from tool results ------------------------------------------------------------------
def test_chart_ranks_lower_is_better_cheapest_first():
    ch = answer_view.chart_data(calls(tool_input("cpql", "channel")), "Paid Social costs the most")
    assert len(ch) == 1 and ch[0]["note"].startswith("Lower is better: cheapest first.")
    values = [b["value"] for b in ch[0]["bars"]]
    assert values == sorted(values)
    assert [b["label"] for b in ch[0]["bars"] if b["highlight"]] == ["Paid Social"]


def test_chart_skips_totals_errors_and_keeps_two_at_most():
    cs = calls(
        tool_input("cpql"),
        tool_input("cpql", "month"),
        tool_input("cpql", "channel"),
        tool_input("attributed_pipeline_per_dollar", "channel"),
        tool_input("sql_credit_share", "channel"),
    )
    ch = answer_view.chart_data(cs, "")
    assert [c["title"] for c in ch] == [
        "CPQL (cost per qualified lead) by channel",
        "Attributed Pipeline per $ by channel",
    ]


def test_numbers_table_formats_bundle_and_scenario():
    cs = calls(
        tool_input("overview_cards"),
        tool_input(
            "budget_scenario", scenario={"from_channel": "Display", "to_channel": "Webinars", "share_points": 10}
        ),
    )
    rows = answer_view.numbers_table(cs)
    by_metric = {r["metric"]: r for r in rows}
    assert by_metric["All Qualified Leads"]["value"] == "1,626"
    assert by_metric["All Qualified Leads"]["change"] == "-1.6% vs LY"
    assert by_metric["Pipeline per $"]["value"] == "$30.1"
    assert by_metric["Estimated pipeline"]["value"] == "$50,356,888"
    assert by_metric["Qualified leads change %"]["value"] == "16.8%"
    assert "Estimated revenue" not in by_metric  # no figure offline


def test_value_formats():
    f = answer_view.fmt_value
    assert f(41568812.4, "usd") == "$41,568,812" and f(861.66, "usd") == "$862"
    assert f(7.31, "ratio", "Marketing ROI") == "7.3x" and f(18.27, "pct") == "18.3%" and f(1626, "count") == "1,626"
    assert answer_view.fmt_change(0.4, "percentage points") == "+0.4 pts"
    assert answer_view.fmt_change(-1.3, "% change") == "-1.3%"


def test_answer_page_data_normalises_an_old_style_answer():
    d = answer_view.answer_page_data({"headline": "ok"}, [])
    assert d["kind"] == "answer" and d["key_figure"] == "" and d["chart"] == [] and d["numbers"] == []
    assert set(d["explain"]) == set(EXPLAIN_FIELDS)
    assert answer_view.answer_page_data(None, []) is None


# -- page -----------------------------------------------------------------------------------------------------
def test_badge_replaces_the_banner():
    assert badge_text(FX) == SAVED_DATA_BADGE == "Saved data" and LIVE_BADGE == "Live report data"
    assert 'id="badge"' in PAGE and 'class="banner"' not in PAGE


def test_page_loads_highlights_on_open_and_keeps_a_refresh_button():
    assert "loadHighlights(false);" in PAGE and 'id="hlbtn">Refresh<' in PAGE
    assert "Show the numbers" in PAGE and "Steps taken" in PAGE and "Reading the report figures" in PAGE
    assert chr(0x2014) not in PAGE
    assert not [c for c in PAGE if ord(c) < 32 and c != chr(10)], "control character in the page"


def test_page_served_offline_hides_uncovered_questions_and_shows_the_badge(server):
    port, _, _ = server
    status, body = get(port, "/?page=channel")
    assert status == 200 and '"Saved data"' in body and SAVED_DATA_BANNER in body
    assert "How did Germany do" not in body and "First vs last touch: who gets the credit?" in body
    assert "Why is cost per qualified lead up?" not in body


# -- Vercel bundle ------------------------------------------------------------------------------------------
def test_vercel_build_copies_knowledge_and_keeps_it_uploaded(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("bv", PACKAGE / "deploy" / "build_vercel.py")
    bv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bv)
    files = {f.as_posix() for f in bv.build(tmp_path / "out")}
    assert "ask_mci/knowledge.md" in files and "ask_mci/knowledge.py" in files
    assert (tmp_path / "out" / "ask_mci" / "knowledge.md").read_text(encoding="utf-8") == load_knowledge()
    ignore = (PACKAGE / "vercel" / ".vercelignore").read_text().splitlines()
    assert "!ask_mci/knowledge.md" in ignore and ignore.index("!ask_mci/knowledge.md") > ignore.index("**/*.md")
    assert os.path.basename(str(KNOWLEDGE_MD)) == "knowledge.md"
