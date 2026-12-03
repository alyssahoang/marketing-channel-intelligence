import itertools
import re
from pathlib import Path

import pytest
from ask_mci.dax import _s, build_query
from ask_mci.metrics import METRICS, SCENARIO_OUTPUTS, SHARE_TABLES, SLICES
from ask_mci.tool_schema import MetricRequest, Scenario, ToolInputError, validate_request

MODEL_DIR = (
    Path(__file__).resolve().parents[3]
    / "marketing-channel-intelligence-pbip"
    / "Marketing Channel Intelligence.SemanticModel"
    / "definition"
    / "tables"
)
MEASURES_TMDL = MODEL_DIR / "_Measures.tmdl"


def model_measures() -> set[str]:
    names = set()
    for line in MEASURES_TMDL.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\tmeasure ('(?:[^']|'')+'|[^\s=]+)", line)
        if m:
            names.add(m.group(1).strip("'").replace("''", "'"))
    return names


def referenced_measures() -> set[str]:
    names = {"Scenario Base Share", "Scenario Status"}
    for m in METRICS.values():
        names |= {n for n in (m.cy, m.pp, m.delta) if n}
    names |= {measure for _, _, measure, _ in SCENARIO_OUTPUTS}
    names |= {m.measure for m in METRICS.values() if m.kind == "period"}  # base measures (month template)
    return names


@pytest.mark.skipif(not MEASURES_TMDL.exists(), reason="PBIP model not on disk")
def test_every_referenced_measure_exists_in_the_model():
    missing = referenced_measures() - model_measures()
    assert not missing, f"measures not in _Measures.tmdl: {sorted(missing)}"


@pytest.mark.skipif(not MODEL_DIR.exists(), reason="PBIP model not on disk")
def test_tables_and_columns_exist():
    for table in [
        "Year",
        "Compare",
        "Dim_Attribution Model",
        "Dim_Channel",
        "Dim_Campaign",
        "Dim_Date",
        "Dim_Account",
        *SHARE_TABLES.values(),
    ]:
        assert (MODEL_DIR / f"{table}.tmdl").exists(), table
    campaign = (MODEL_DIR / "Dim_Campaign.tmdl").read_text(encoding="utf-8")
    for col in ("column 'Campaign Region'", "column 'Business Segment'", "column Campaign", "column Channel"):
        assert col in campaign
    assert "column 'Channel Group'" in (MODEL_DIR / "Dim_Channel.tmdl").read_text(encoding="utf-8")
    assert "column 'Attribution Model'" in (MODEL_DIR / "Dim_Attribution Model.tmdl").read_text(encoding="utf-8")
    dim_date = (MODEL_DIR / "Dim_Date.tmdl").read_text(encoding="utf-8")
    assert "column 'Month Start'" in dim_date and "	column Date" in dim_date
    assert "dataCategory: Time" in dim_date  # marked date table: a shifted Date filter replaces the month filter
    assert "	column Country" in (MODEL_DIR / "Dim_Account.tmdl").read_text(encoding="utf-8")


def all_requests():
    filters = [
        {},
        {"region": "Europe"},
        {"channel_group": "Online"},
        {"business_segment": "Life Sciences"},
        {"channel": "Display"},
    ]
    for metric, compare, slice_by, f in itertools.product(METRICS, ["YoY", "QoQ", "MoM", "none"], SLICES, filters):
        tool_input = {
            "metric": metric,
            "period": "2026",
            "compare": compare,
            "slice_by": slice_by,
            "filters": {
                "attribution_model": "First Touch",
                "channel": None,
                "channel_group": None,
                "region": None,
                "business_segment": None,
                "scenario": None,
                **f,
            },
        }
        if metric == "budget_scenario":
            tool_input["filters"]["scenario"] = {
                "from_channel": "Display",
                "to_channel": "Webinars",
                "share_points": 10,
            }
        try:
            yield validate_request(tool_input)
        except ToolInputError:
            continue


def test_templates_are_read_only_and_complete():
    reqs = list(all_requests())
    assert len(reqs) > 300
    known = referenced_measures()
    for req in reqs:
        q = build_query(req)
        assert q.startswith("// Insights Assistant get_metric template")
        assert "EVALUATE" in q
        upper = q.upper()
        for word in ("CREATEOR", "ALTER ", "DELETE", "INSERT", "DROP ", "REFRESH", ";"):
            assert word not in upper, (word, q)
        for ref in re.findall(r"(?<!')\[([^\]]+)\]", q):
            if (
                ref
                in (
                    "Current",
                    "Year",
                    "Compare",
                    "Attribution Model",
                    "Channel",
                    "Channel Group",
                    "Campaign Region",
                    "Business Segment",
                    "Campaign",
                    "Month Start",
                    "Date",
                    "Country",
                )
                or ref in SHARE_TABLES.values()
            ):
                continue
            assert ref in known, (ref, q)
        assert build_query(req) == q  # deterministic


def test_period_query_shape():
    req = MetricRequest(metric="cpql", year=2025, compare="QoQ", slice_by="channel", region="Europe")
    q = build_query(req)
    assert "'Dim_Channel'[Channel]," in q
    assert "TREATAS ( { 2025 }, 'Year'[Year] )" in q
    assert "TREATAS ( { \"QoQ\" }, 'Compare'[Compare] )" in q
    assert "TREATAS ( { \"Europe\" }, 'Dim_Campaign'[Campaign Region] )" in q
    assert '"Current", [CPQL CY]' in q and '"Comparison", [CPQL PP]' in q and '"Change", [CPQL vs PP %]' in q
    assert q.rstrip().endswith("ORDER BY [Current] DESC")


def test_compare_none_reads_current_only():
    q = build_query(MetricRequest(metric="leads", year=2026, compare="none"))
    assert '"Current", [Leads CY]' in q and "Comparison" not in q
    assert "TREATAS ( { \"YoY\" }, 'Compare'[Compare] )" in q


def test_cohort_always_has_ly():
    q = build_query(MetricRequest(metric="qualification_rate_cohort", year=2026, compare="none"))
    assert "[Qualification Rate (Cohort) LY]" in q


def test_scenario_query():
    req = MetricRequest(
        metric="budget_scenario", year=2026, compare="none", scenario=Scenario("Display", "Webinars", 10)
    )
    q = build_query(req)
    assert "VAR __NewFrom = __BaseFrom - 10" in q and "VAR __NewTo = __BaseTo + 10" in q
    assert "TREATAS ( { __NewFrom }, 'Share Display'[Share Display] )" in q
    assert "TREATAS ( { __NewTo }, 'Share Webinars'[Share Webinars] )" in q
    assert "[Estimated Pipeline Change]" in q
    q2 = build_query(
        MetricRequest(
            metric="budget_scenario",
            year=2026,
            compare="none",
            scenario=Scenario("Trade Shows & Events", "Partner Referral", 5),
        )
    )
    assert "'Share Trade Shows'[Share Trade Shows]" in q2


def test_string_literals_are_escaped():
    assert _s('a"b') == '"a""b"'
