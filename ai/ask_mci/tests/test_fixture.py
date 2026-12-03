import json

import pytest
from ask_mci.executors import FixtureExecutor, NotAvailable, shape_rows
from ask_mci.oracle import load_oracle
from ask_mci.tool_schema import MetricRequest, Scenario

FX = FixtureExecutor()
ORACLE = load_oracle()


def run(**kw):
    kw.setdefault("year", 2026)
    kw.setdefault("compare", "YoY")
    return FX.run(MetricRequest(**kw))


def test_oracle_loads_all_rows():
    assert len(ORACLE) == 230
    assert ORACLE["H01.2026"].unit == "usd" and ORACLE["E03.SPEND.LY"].value is None


def test_headline_ytd_with_ly():
    r = run(metric="marketing_spend").rows[0]
    assert r.current == pytest.approx(1382961.245457)
    assert r.comparison == pytest.approx(1421260.867206)
    assert r.change == pytest.approx((1382961.245457 / 1421260.867206 - 1) * 100)


def test_rate_change_in_points_and_roi_in_x():
    assert run(metric="closed_won_rate").rows[0].change == pytest.approx(30.163934 - 28.631876)
    assert run(metric="marketing_roi").rows[0].change == pytest.approx(7.266496 - 7.566045)


def test_qoq_and_mom_windows():
    r = run(metric="pipeline_per_dollar", compare="QoQ").rows[0]
    assert r.current == pytest.approx(11800956.481 / 405058.818671)
    assert r.comparison == pytest.approx(10925427.3886 / 366856.03914)
    r = run(metric="sales_qualified_leads", compare="MoM").rows[0]
    assert (r.current, r.comparison) == (131, 198)
    with pytest.raises(NotAvailable):
        run(metric="cpql", compare="QoQ")


def test_2024_has_no_comparison():
    res = run(metric="marketing_spend", year=2024)
    assert res.rows[0].comparison is None
    assert any("first year" in n for n in res.notes)


def test_2025_yoy_uses_2024_rows():
    r = run(metric="pipeline_value", year=2025).rows[0]
    assert r.comparison == pytest.approx(41904103.9813)


def test_compare_none_drops_comparison():
    r = run(metric="leads", compare="none").rows[0]
    assert r.current == 8873 and r.comparison is None and r.change is None


def test_sql_by_channel_sorted_with_unattributed():
    rows = run(metric="sales_qualified_leads", slice_by="channel", compare="none").rows
    assert rows[0].label == "Trade Shows & Events" and rows[0].current == 368
    assert {r.label for r in rows} >= {"Unattributed"}
    assert sum(r.current for r in rows) == 1626


def test_derived_channel_ratios():
    rows = {r.label: r.current for r in run(metric="cpql", slice_by="channel").rows}
    assert rows["Webinars"] == pytest.approx(90316.884708 / 222)
    assert "Unattributed" not in rows
    rows = {r.label: r.current for r in run(metric="attributed_pipeline_per_dollar", slice_by="channel").rows}
    assert max(rows, key=rows.get) == "Webinars"
    assert rows["Webinars"] == pytest.approx(6611934.507433 / 90316.884708)


def test_attribution_by_channel_needs_linear_offline():
    with pytest.raises(NotAvailable):
        run(metric="attributed_pipeline", slice_by="channel", attribution_model="First Touch")


def test_credit_share_by_model():
    first = {
        r.label: r.current
        for r in run(metric="sql_credit_share", slice_by="channel", attribution_model="First Touch").rows
    }
    last = {
        r.label: r.current
        for r in run(metric="sql_credit_share", slice_by="channel", attribution_model="Last Touch").rows
    }
    assert max(first, key=first.get) == "Trade Shows & Events" and first["Trade Shows & Events"] == pytest.approx(
        22.928349
    )
    assert max(last, key=last.get) == "Email Nurture"


def test_group_and_region_and_segment():
    rows = {
        r.label: r.current
        for r in run(metric="sql_credit", slice_by="channel_group", attribution_model="Linear", compare="none").rows
    }
    assert rows == pytest.approx({"Online": 1055.55, "Offline": 314.416667, "Partner": 235.033333})
    rows = {r.label: r.current for r in run(metric="pipeline_per_dollar", slice_by="region").rows}
    assert rows["Others"] == pytest.approx(38.648032)
    r = run(metric="pipeline_value", business_segment="Life Sciences").rows[0]
    assert r.current == pytest.approx(21931885.7927) and r.comparison == pytest.approx(10701597.9647)


def test_campaigns_not_offline():
    with pytest.raises(NotAvailable, match="NOT_AVAILABLE_OFFLINE"):
        run(metric="cpql", slice_by="campaign")


def test_overview_cards():
    res = run(metric="overview_cards")
    assert [r.label for r in res.rows][0] == "Pipeline Value (marketing-sourced)"
    assert res.rows[0].current == pytest.approx(41568812.4178)
    assert len(res.rows) == 5 and all(r.comparison for r in res.rows)


def test_base_shares_match_slider_defaults():
    assert FX.base_shares() == {
        "Trade Shows & Events": 27,
        "Paid Search": 20,
        "Display": 15,
        "Paid Social": 10,
        "Partner Referral": 9,
        "Email Nurture": 7,
        "Webinars": 7,
        "Organic & Content": 5,
    }


def test_scenario_display_to_webinars():
    res = run(metric="budget_scenario", compare="none", scenario=Scenario("Display", "Webinars", 10))
    v = res.values
    moved = 0.1 * 1382961.245457
    assert v["moved_budget"] == pytest.approx(moved)
    assert v["qualified_leads_change"] == pytest.approx(moved * (222 / 90316.884708 - 103 / 204849.11))
    assert v["estimated_qualified_leads"] == pytest.approx(1605 + v["qualified_leads_change"])
    assert v["new_share_from"] == 5 and v["new_share_to"] == 17
    assert v["estimated_revenue"] is None


def test_scenario_move_too_large():
    with pytest.raises(NotAvailable, match="MOVE_TOO_LARGE"):
        run(metric="budget_scenario", compare="none", scenario=Scenario("Organic & Content", "Webinars", 10))


def test_tool_json_has_context_and_notes():
    payload = json.loads(run(metric="attributed_revenue").to_tool_json())
    assert payload["filter_context"]["period"] == "YTD Jan–Nov 2026"
    assert payload["filter_context"]["comparison"] == "YTD Jan–Nov 2025"
    assert payload["filter_context"]["attribution_model"] == "Linear"
    assert any("contribution, not cause" in n for n in payload["notes"])
    assert any("Synthetic" in n for n in payload["notes"])


def test_shape_rows_converts_fractions_to_points():
    req = MetricRequest(metric="qualification_rate", year=2026, compare="YoY", slice_by="channel")
    res = shape_rows(
        req, [{"Dim_Channel[Channel]": "Webinars", "Current": 0.35, "Comparison": 0.3, "Change": 5.0}], source="powerbi"
    )
    r = res.rows[0]
    assert (r.label, r.current, r.comparison, r.change) == ("Webinars", 35.0, 30.0, 5.0)
    req = MetricRequest(metric="marketing_spend", year=2026, compare="YoY")
    r = shape_rows(req, [{"Current": 110.0, "Comparison": 100.0, "Change": 0.1}], source="powerbi").rows[0]
    assert r.change == pytest.approx(10.0)
