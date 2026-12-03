"""B8w: slices by month, business segment and customer country; the Top 3 highlights (schema, checker, card
data, the assistant loop, the web route) and the gate entries. Offline, no network."""

import http.client
import json
import threading
from types import SimpleNamespace

import pytest
from ask_mci.app import PAGE, make_server
from ask_mci.assistant import Answer, Assistant
from ask_mci.config import Config
from ask_mci.dax import build_query
from ask_mci.eval_gate import evaluate
from ask_mci.executors import FixtureExecutor, NotAvailable, shape_rows
from ask_mci.guided import BY_PAGE, EXPLAIN_QUESTIONS, HIGHLIGHT_QUESTIONS, QUESTIONS, TOPICS, by_topic
from ask_mci.highlights import (
    BAD,
    GOOD,
    HIGHLIGHTS_QUESTION,
    HIGHLIGHTS_SCHEMA,
    NEUTRAL,
    PAGE_FOCUS,
    check_highlights,
    expected_direction,
    highlights_message,
    metric_family,
    page_data,
    render_cards,
)
from ask_mci.metrics import COUNTRY_METRICS, METRICS, month_window
from ask_mci.oracle import load_oracle
from ask_mci.results import MetricResult
from ask_mci.tool_schema import MetricRequest, ToolInputError, validate_request
from ask_mci.url_contract import parse_view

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


# -- validation -------------------------------------------------------------------------------------------
def test_new_slices_accept_period_metrics():
    for s in ("month", "segment", "country"):
        assert validate_request(tool_input("sales_qualified_leads", s)).slice_by == s
    assert validate_request(tool_input("cpql", "month")).metric == "cpql"
    assert validate_request(tool_input("cpql", "segment")).slice_by == "segment"


@pytest.mark.parametrize("metric", ["overview_cards", "sql_credit_share", "qualification_rate_cohort"])
@pytest.mark.parametrize("slice_by", ["month", "segment", "country"])
def test_new_slices_reject_bundles_shares_and_cohorts(metric, slice_by):
    with pytest.raises(ToolInputError, match="single period metrics|one total"):
        validate_request(tool_input(metric, slice_by))


def test_country_rejects_spend_metrics_with_a_reason():
    for metric in (
        "marketing_spend",
        "cpl",
        "cpql",
        "pipeline_per_dollar",
        "attributed_pipeline_per_dollar",
        "marketing_roi",
    ):
        with pytest.raises(ToolInputError, match="booked by campaign"):
            validate_request(tool_input(metric, "country"))
    assert COUNTRY_METRICS <= set(METRICS)
    for metric in COUNTRY_METRICS:
        assert METRICS[metric].kind == "period"
        validate_request(tool_input(metric, "country"))


def test_segment_slice_with_segment_filter_rejected():
    with pytest.raises(ToolInputError, match="one row"):
        validate_request(tool_input("leads", "segment", business_segment="Diagnostics"))


# -- DAX templates ----------------------------------------------------------------------------------------
def test_month_query_reads_the_base_measure_in_a_fixed_window():
    q = build_query(MetricRequest(metric="cpql", year=2026, compare="YoY", slice_by="month", region="Europe"))
    assert "template v2" in q
    assert "'Dim_Date'[Month Start]," in q
    assert "DATESBETWEEN ( 'Dim_Date'[Date], DATE ( 2026, 1, 1 ), DATE ( 2026, 11, 30 ) )" in q
    assert '"Current", [CPQL]' in q and "[CPQL CY]" not in q  # CY clears Dim_Date, so it can't split by month
    assert "\"Comparison\", CALCULATE ( [CPQL], DATEADD ( 'Dim_Date'[Date], -12, MONTH ) )" in q
    assert "TREATAS ( { \"Europe\" }, 'Dim_Campaign'[Campaign Region] )" in q
    assert q.rstrip().endswith("ORDER BY 'Dim_Date'[Month Start]")
    assert '"Change"' not in q


@pytest.mark.parametrize(
    "year,compare,start,end,shift",
    [
        (2026, "YoY", "DATE ( 2026, 1, 1 )", "DATE ( 2026, 11, 30 )", 12),
        (2025, "YoY", "DATE ( 2025, 1, 1 )", "DATE ( 2025, 12, 31 )", 12),
        (2024, "YoY", "DATE ( 2024, 1, 1 )", "DATE ( 2024, 12, 31 )", None),
        (2026, "QoQ", "DATE ( 2026, 7, 1 )", "DATE ( 2026, 9, 30 )", 3),
        (2026, "MoM", "DATE ( 2026, 11, 1 )", "DATE ( 2026, 11, 30 )", 1),
        (2026, "none", "DATE ( 2026, 1, 1 )", "DATE ( 2026, 11, 30 )", None),
    ],
)
def test_month_windows(year, compare, start, end, shift):
    q = build_query(MetricRequest(metric="leads", year=year, compare=compare, slice_by="month"))
    assert f"DATESBETWEEN ( 'Dim_Date'[Date], {start}, {end} )" in q
    if shift:
        assert f"DATEADD ( 'Dim_Date'[Date], -{shift}, MONTH )" in q
    else:
        assert "Comparison" not in q
    assert build_query(MetricRequest(metric="leads", year=year, compare=compare, slice_by="month")) == q


def test_month_window_labels():
    assert month_window(2026, "YoY").label == "Each month Jan–Nov 2026"
    assert month_window(2026, "YoY").comparison_label == "Same month LY (2025)"
    assert month_window(2026, "QoQ").label == "Each month of Q3 2026"
    assert month_window(2026, "MoM").comparison_label == "Oct 2026 (LM)"
    assert month_window(2024, "YoY").comparison_label is None


def test_segment_and_country_queries_group_by_the_model_columns():
    q = build_query(MetricRequest(metric="cpql", year=2026, compare="YoY", slice_by="segment"))
    assert "'Dim_Campaign'[Business Segment]," in q and '"Current", [CPQL CY]' in q
    q = build_query(MetricRequest(metric="pipeline_value", year=2026, compare="YoY", slice_by="country"))
    assert "'Dim_Account'[Country]," in q and '"Change", [Pipeline Value vs PP %]' in q
    assert q.rstrip().endswith("ORDER BY [Current] DESC")


# -- fixture and row shaping ------------------------------------------------------------------------------
@pytest.mark.parametrize("slice_by", ["month", "segment", "country"])
def test_fixture_says_not_available_offline(slice_by):
    with pytest.raises(NotAvailable, match="^NOT_AVAILABLE_OFFLINE"):
        FX.run(MetricRequest(metric="sales_qualified_leads", year=2026, compare="YoY", slice_by=slice_by))
    call = Assistant(FX, client=SimpleNamespace(), model="m", log=False).run_tool(
        tool_input("sales_qualified_leads", slice_by)
    )
    assert call.is_error and call.content.startswith("NOT_AVAILABLE_OFFLINE") and not call.numbers


def test_shape_month_rows_labels_and_change():
    req = MetricRequest(metric="cpql", year=2026, compare="YoY", slice_by="month")
    raw = [
        {"Dim_Date[Month Start]": "2026-01-01T00:00:00", "[Current]": 900.0, "[Comparison]": 1000.0},
        {"Dim_Date[Month Start]": "2026-02-01T00:00:00", "[Current]": 800.0, "[Comparison]": None},
    ]
    rows = [{k.strip("[]") if k.startswith("[") else k: v for k, v in r.items()} for r in raw]
    res = shape_rows(req, rows, source="powerbi")
    assert [r.label for r in res.rows] == ["Jan 2026", "Feb 2026"]
    assert res.rows[0].change == pytest.approx(-10.0) and res.rows[1].change is None
    ctx = res.context()
    assert ctx["period"] == "Each month Jan–Nov 2026" and ctx["slice"] == "By month"


def test_shape_month_rows_rates_in_points():
    req = MetricRequest(metric="qualification_rate", year=2026, compare="YoY", slice_by="month")
    res = shape_rows(
        req, [{"Dim_Date[Month Start]": "2026-03-01T00:00:00", "Current": 0.183, "Comparison": 0.18}], source="powerbi"
    )
    r = res.rows[0]
    assert (r.current, r.comparison) == (pytest.approx(18.3), pytest.approx(18.0))
    assert r.change == pytest.approx(0.3)


def test_shape_country_rows():
    req = MetricRequest(metric="pipeline_value", year=2026, compare="YoY", slice_by="country")
    res = shape_rows(
        req, [{"Dim_Account[Country]": "Germany", "Current": 5e6, "Comparison": 4e6, "Change": 0.25}], source="powerbi"
    )
    assert res.rows[0].label == "Germany" and res.rows[0].change == pytest.approx(25.0)
    assert res.context()["slice"] == "By customer country"


# -- highlights: schema, focus, direction ---------------------------------------------------------------------
def _objects(schema):
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            yield schema
        for v in schema.values():
            yield from _objects(v)
    elif isinstance(schema, list):
        for v in schema:
            yield from _objects(v)


def test_highlights_schema_is_strict():
    item = HIGHLIGHTS_SCHEMA["properties"]["highlights"]["items"]
    assert item["required"] == ["metric", "value", "change", "baseline", "direction", "sentence"]
    assert item["properties"]["direction"]["enum"] == ["good", "bad", "neutral"]
    for obj in _objects(HIGHLIGHTS_SCHEMA):
        assert obj["additionalProperties"] is False and set(obj["required"]) == set(obj["properties"])
    assert "maxItems" not in json.dumps(HIGHLIGHTS_SCHEMA)  # not supported by structured outputs


def test_page_focus_in_the_message():
    for page, words in (
        ("overview", ("overview_cards", "channel_group")),
        ("channel", ("cpql", "campaign")),
        ("projection", ("budget_scenario", "attributed_pipeline_per_dollar")),
    ):
        msg = highlights_message(parse_view(f"page={page}&year=2025&compare=QoQ&filters=model:First Touch"))
        assert HIGHLIGHTS_QUESTION in msg and PAGE_FOCUS[page] in msg
        assert "Year: 2025" in msg and "Compare: QoQ" in msg and "First Touch" in msg
        assert all(w in msg for w in words)


@pytest.mark.parametrize(
    "name,family,better",
    [
        ("CPQL", "cpql", "lower"),
        ("Cost per qualified lead", "cpql", "lower"),
        ("Paid Social CPL", "cpl", "lower"),
        ("Marketing Spend", "spend", "neutral"),
        ("Webinars Pipeline per $", "pipeline_per_dollar", "higher"),
        ("Attributed Pipeline per $", "pipeline_per_dollar", "higher"),
        ("Pipeline Value", "pipeline", "higher"),
        ("All Qualified Leads", "qualified_leads", "higher"),
        ("Webinars Marketing-Sourced Qualified Leads", "qualified_leads", "higher"),
        ("Qualification Rate", "qualification_rate", "higher"),
        ("Share of Qualified Lead Credit", "credit", "neutral"),  # B8u: KPI dictionary, "Neither"
        ("Marketing ROI", "roi", "higher"),
        ("Budget scenario: 10 points from Paid Social to Webinars", "scenario", "higher"),
        ("Budget scenario: Estimated Pipeline", "pipeline", "higher"),
        ("Scenario budget (YTD spend)", "spend", "neutral"),
    ],
)
def test_metric_family(name, family, better):
    assert metric_family(name) == (family, better)


@pytest.mark.parametrize(
    "item,want",
    [
        ({"metric": "CPQL", "change": "-1.3%", "baseline": "vs LY"}, "good"),
        ({"metric": "CPQL", "change": "+4.0%", "baseline": "vs LY"}, "bad"),
        ({"metric": "All Qualified Leads", "change": "-1.6%", "baseline": "vs LY"}, "bad"),
        ({"metric": "Pipeline per $", "change": "+4.5%", "baseline": "vs LY"}, "good"),
        ({"metric": "Qualification Rate", "change": "0.4 pts lower", "baseline": "vs LY"}, "bad"),
        ({"metric": "Marketing Spend", "change": "-2.7%", "baseline": "vs LY"}, "neutral"),
        (
            {
                "metric": "Webinars Pipeline per $",
                "value": "$73.2",
                "change": "",
                "baseline": "vs all channels ($30.1)",
            },
            "good",
        ),
        ({"metric": "Paid Social CPQL", "value": "$2,566", "change": "", "baseline": "vs all channels ($862)"}, "bad"),
        ({"metric": "Webinars share of credit", "value": "12%", "change": "", "baseline": "under linear"}, "neutral"),
    ],
)
def test_expected_direction(item, want):
    assert expected_direction(item, []) == want


def test_unsigned_change_takes_the_tool_results_sign():
    assert expected_direction({"metric": "CPQL", "change": "1.3%", "baseline": "vs LY"}, [-1.3027]) == "good"


# -- highlights: checker and cards ---------------------------------------------------------------------------
def fixture_calls(*inputs):
    a = Assistant(FX, client=SimpleNamespace(), model="m", log=False)
    return [a.run_tool(i) for i in inputs]


CHANNEL_CALLS = (
    tool_input("attributed_pipeline_per_dollar", "channel"),
    tool_input("cpql"),
    tool_input("cpql", "channel"),
)
GOOD_ANSWER = {
    "highlights": [
        {
            "metric": "Webinars Pipeline per $",
            "value": "$73.2",
            "change": "",
            "baseline": "vs Paid Social ($6.7)",
            "direction": "good",
            "sentence": "Webinars turn each dollar into the most pipeline.",
        },
        {
            "metric": "CPQL",
            "value": "$862",
            "change": "-1.3%",
            "baseline": "vs LY ($873)",
            "direction": "good",
            "sentence": "Qualified leads cost a little less than last year.",
        },
        {
            "metric": "Paid Social CPL",
            "value": "$2,566",
            "change": "",
            "baseline": "vs Webinars ($407)",
            "direction": "bad",
            "sentence": "Paid Social buys qualified leads at the highest cost.",
        },
    ],
    "filter_context": {
        "period": "YTD Jan–Nov 2026",
        "compare": "LY",
        "attribution_model": "Linear",
        "slice": "By channel",
        "filters": "none",
    },
    "caveats": ["Attribution shows contribution, not cause.", "Synthetic data."],
}


def test_checker_passes_a_traced_answer():
    calls = fixture_calls(*CHANNEL_CALLS)
    assert not any(c.is_error for c in calls)
    checks = check_highlights(GOOD_ANSWER, calls)
    assert all(ok for _, ok, _ in checks), checks


def test_checker_flags_invented_numbers_wrong_direction_and_duplicates():
    calls = fixture_calls(*CHANNEL_CALLS)
    bad = json.loads(json.dumps(GOOD_ANSWER))
    bad["highlights"][0]["value"] = "$80.4"  # invented
    bad["highlights"][1]["direction"] = "bad"  # CPQL fell: good
    bad["highlights"][2]["metric"] = "Paid Social CPQL"  # second CPQL item
    bad["highlights"][2]["sentence"] = "Paid Social costs nearly three times the average; Webinars more than double."
    failed = {name: detail for name, ok, detail in check_highlights(bad, calls) if not ok}
    assert failed["no ratios worked out in words"] == "#3: double, three times"
    assert "80.4" in failed["every number traced to a tool result"]
    assert "should be good" in failed["direction labels right for each metric"]
    assert failed["at most one per metric"] == "cpql"
    two = dict(GOOD_ANSWER, highlights=GOOD_ANSWER["highlights"][:2])
    assert ("three highlights", False, "2 returned") in check_highlights(two, calls)


def test_checker_ignores_definitions_and_dates():
    calls = fixture_calls(tool_input("cpql"))
    item = {
        "metric": "CPQL",
        "value": "$862",
        "change": "-1.3%",
        "baseline": "vs LY to 30 Nov",
        "direction": "good",
        "sentence": "Each $1 of spend in Q3 bought leads that convert within 60 days.",
    }
    data = dict(GOOD_ANSWER, highlights=[item])
    assert dict((n, ok) for n, ok, _ in check_highlights(data, calls))["every number traced to a tool result"]


def test_cards_take_the_checked_colour():
    calls = fixture_calls(*CHANNEL_CALLS)
    wrong = json.loads(json.dumps(GOOD_ANSWER))
    wrong["highlights"][1]["direction"] = "bad"
    wrong["highlights"].append(dict(wrong["highlights"][0], metric="Extra"))
    cards = render_cards(wrong, calls)
    assert len(cards) == 3
    assert [c["colour"] for c in cards] == [GOOD, GOOD, BAD]
    assert cards[1]["direction"] == "good" and cards[1]["change"] == "-1.3%"
    spend = render_cards(
        {
            "highlights": [
                {
                    "metric": "Marketing Spend",
                    "value": "$1,382,961",
                    "change": "-2.7%",
                    "baseline": "vs LY",
                    "direction": "good",
                    "sentence": "s",
                }
            ]
        }
    )
    assert spend[0]["colour"] == NEUTRAL
    data = page_data(GOOD_ANSWER, calls)
    assert data["kind"] == "highlights" and len(data["highlights"]) == 3 and data["caveats"]
    assert page_data(None) is None


# -- the assistant loop in highlights mode --------------------------------------------------------------------
def _resp(stop, content):
    usage = SimpleNamespace(
        input_tokens=100, output_tokens=50, cache_creation_input_tokens=0, cache_read_input_tokens=0
    )
    return SimpleNamespace(stop_reason=stop, content=content, usage=usage, _request_id="req_test")


class FakeClient:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        return self.responses.pop(0)


def test_assistant_highlights_mode_offline():
    blocks = [
        SimpleNamespace(type="tool_use", id=f"tu{i}", name="get_metric", input=t) for i, t in enumerate(CHANNEL_CALLS)
    ]
    four = dict(GOOD_ANSWER, highlights=GOOD_ANSWER["highlights"] + [GOOD_ANSWER["highlights"][0]])
    client = FakeClient(
        [_resp("tool_use", blocks), _resp("end_turn", [SimpleNamespace(type="text", text=json.dumps(four))])]
    )
    ans = Assistant(FX, client=client, model="claude-haiku-5-5", log=False).ask(
        HIGHLIGHTS_QUESTION, parse_view("page=channel"), mode="highlights"
    )
    assert ans.error is None and ans.mode == "highlights" and len(ans.data["highlights"]) == 3
    assert len(ans.tool_calls) == 3 and len(client.calls[1]["messages"][-1]["content"]) == 3  # one user message
    first = client.calls[0]
    assert first["output_config"]["format"]["schema"] is HIGHLIGHTS_SCHEMA
    assert PAGE_FOCUS["channel"] in first["messages"][0]["content"]
    assert first["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "# Top 3 highlights" in first["system"][0]["text"]
    with pytest.raises(ValueError):
        Assistant(FX, client=client, model="m", log=False).ask("q", parse_view(""), mode="poem")


# -- the gate -------------------------------------------------------------------------------------------------
def test_gate_has_highlights_per_page_and_the_new_guided_questions():
    assert [(q.qid, q.page) for q in HIGHLIGHT_QUESTIONS] == [
        ("HL.1", "overview"),
        ("HL.2", "channel"),
        ("HL.3", "projection"),
    ]
    assert all(q.text == HIGHLIGHTS_QUESTION and q.extra["mode"] == "highlights" for q in HIGHLIGHT_QUESTIONS)
    new = {q.qid: q for q in QUESTIONS if q.qid in ("P1.5", "P2.5")}
    assert new["P1.5"].text == "How did Germany do vs last year?"
    assert new["P2.5"].text == "Which month had the highest CPQL this year?"
    assert not new["P1.5"].covered_offline and not new["P2.5"].covered_offline
    in_topics = {qid for _, _, ids in TOPICS for qid in ids}
    # every chip shown on the page sits in a topic (B8u: typed tests such as P2.3t are gate-only)
    assert {q.qid for q in QUESTIONS + EXPLAIN_QUESTIONS if q.in_ui} == in_topics
    assert any("Germany" in q["text"] for t in by_topic(live=True) for q in t["questions"])
    assert BY_PAGE["channel"][-1].qid == "P2.5"


def test_gate_scores_a_highlights_answer():
    calls = fixture_calls(*CHANNEL_CALLS)
    ans = Answer(
        question=HIGHLIGHTS_QUESTION,
        view=parse_view("page=channel").as_dict(),
        data=GOOD_ANSWER,
        tool_calls=calls,
        executor="fixture",
        mode="highlights",
    )
    row = evaluate(HIGHLIGHT_QUESTIONS[1], ans, load_oracle(), FX)
    assert row["status"] == "PASS", row["checks"]
    ans.data = dict(
        GOOD_ANSWER, filter_context={"period": "", "compare": "", "attribution_model": "", "slice": "", "filters": ""}
    )
    assert evaluate(HIGHLIGHT_QUESTIONS[1], ans, load_oracle(), FX)["status"] == "FAIL"


# -- the web route --------------------------------------------------------------------------------------------
class FakeHighlightsAssistant:
    def __init__(self):
        self.calls = []

    def ask(self, question, view, mode="answer"):
        self.calls.append((question, view.page, mode))
        data = GOOD_ANSWER if mode == "highlights" else {"headline": "ok"}
        return Answer(
            question=question,
            view=view.as_dict(),
            data=data,
            cost_usd=0.003,
            model_calls=2,
            tool_calls=fixture_calls(*CHANNEL_CALLS) if mode == "highlights" else [],
            mode=mode,
        )


@pytest.fixture
def server(tmp_path):
    fake = FakeHighlightsAssistant()
    srv = make_server(Config(host="127.0.0.1", port=0, log_dir=tmp_path), executor=FX, assistant=fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1], fake
    srv.shutdown()
    srv.server_close()


def post(port, body):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("POST", "/api/ask", body=json.dumps(body), headers={"Content-Type": "application/json"})
    r = conn.getresponse()
    out = r.status, json.loads(r.read().decode("utf-8"))
    conn.close()
    return out


def test_highlights_route_returns_cards_without_cost(server):
    port, fake = server
    status, body = post(
        port,
        {
            "mode": "highlights",
            "view": "page=channel&year=2026",
            "question": "ignored: the request text is fixed on the server",
        },
    )
    assert status == 200 and set(body) == {"data", "error"}
    assert fake.calls == [(HIGHLIGHTS_QUESTION, "channel", "highlights")]
    d = body["data"]
    assert d["kind"] == "highlights" and [c["colour"] for c in d["highlights"]] == [GOOD, GOOD, BAD]

    def keys(o):
        if isinstance(o, dict):
            return set(o) | {k for v in o.values() for k in keys(v)}
        if isinstance(o, list):
            return {k for v in o for k in keys(v)}
        return set()

    assert not {k for k in keys(body) if "cost" in k or "usage" in k or "token" in k}
    assert post(port, {"mode": "poem", "view": ""})[0] == 400
    status, body = post(port, {"question": "Which channel?", "view": "page=channel"})
    assert status == 200 and set(body) == {"data", "error"} and fake.calls[-1][2] == "answer"


def test_page_has_the_highlights_button_above_the_topics():
    assert PAGE.index("Top 3 highlights for this view") < PAGE.index('id="topics"')
    assert "#0E8AA0" in PAGE and "#F2660A" in PAGE
    assert chr(0x2014) not in PAGE  # no em dashes on the page


def test_metric_result_still_serialises_month_context():
    req = MetricRequest(metric="leads", year=2025, compare="QoQ", slice_by="month")
    ctx = MetricResult(request=req, rows=[], source="powerbi").context()
    assert ctx["period"] == "Each month of Q3 2025" and ctx["comparison"] == "Same month LQ (Q2 2025)"
