"""Metric catalogue: the tool's enum values mapped to the semantic model's real measure names.

Every name here exists in `_Measures.tmdl` (tests/test_dax.py checks this against the PBIP).
Nothing outside this file decides which measure a question reads.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date

# Reporting window: data runs to 30 Nov 2026; 2024 is the first year of data.
DATA_END = date(2026, 11, 30)
FIRST_YEAR = 2024

CHANNELS = [
    "Paid Search",
    "Paid Social",
    "Display",
    "Email Nurture",
    "Webinars",
    "Trade Shows & Events",
    "Organic & Content",
    "Partner Referral",
]
CHANNEL_GROUPS = ["Online", "Offline", "Partner"]
# The model shows global campaigns as "Others" (Dim_Campaign[Campaign Region]).
REGIONS = ["Americas", "Europe", "Asia", "Others"]
SEGMENTS = ["Life Sciences", "Diagnostics"]
ATTRIBUTION_MODELS = ["First Touch", "Last Touch", "Linear"]  # display order (owner, 3 Dec); default is Linear
PERIODS = ["2026", "2025", "2024"]
COMPARES = ["YoY", "QoQ", "MoM", "none"]
SLICES = ["none", "channel", "channel_group", "region", "campaign", "month", "segment", "country"]
SHARE_POINTS = list(range(1, 31))
# Customer countries (Dim_Account[Country], 15 values in the gold dim_account).
COUNTRIES = [
    "United States",
    "China",
    "Germany",
    "Japan",
    "France",
    "United Kingdom",
    "South Korea",
    "Brazil",
    "Sweden",
    "Australia",
    "Canada",
    "Switzerland",
    "Netherlands",
    "Singapore",
    "India",
]

# Model column behind each slice (DAX group-by).
SLICE_COLUMNS = {
    "channel": "Dim_Channel[Channel]",
    "channel_group": "Dim_Channel[Channel Group]",
    "region": "Dim_Campaign[Campaign Region]",
    "campaign": "Dim_Campaign[Campaign]",
    "month": "Dim_Date[Month Start]",
    # The report's segment filter reads the campaign's segment (Dim_Account's own segment is not used).
    "segment": "Dim_Campaign[Business Segment]",
    "country": "Dim_Account[Country]",
}
SLICE_LABELS = {
    "none": "All channels",
    "channel": "By channel",
    "channel_group": "By channel group",
    "region": "By campaign region",
    "campaign": "By campaign",
    "month": "By month",
    "segment": "By business segment",
    "country": "By customer country",
}
# Slices added in B8w: single period metrics only (no bundle, share, cohort or scenario).
PERIOD_ONLY_SLICES = {"month", "segment", "country"}
# Facts that carry the customer account (Dim_Account). Fact_Spend has no account key: spend is booked by
# campaign, so spend and every spend ratio (CPL, CPQL, Pipeline per $, ROI) have no country split.
COUNTRY_METRICS = {
    "leads",
    "sales_qualified_leads",
    "qualification_rate",
    "pipeline_value",
    "opportunities_created",
    "closed_won",
    "closed_won_rate",
    "ql_to_opportunity_rate",
    "attributed_pipeline",
    "attributed_revenue",
    "sql_credit",
}

# What-if slider table per channel (Page 3).
SHARE_TABLES = {
    "Trade Shows & Events": "Share Trade Shows",
    "Paid Search": "Share Paid Search",
    "Display": "Share Display",
    "Paid Social": "Share Paid Social",
    "Partner Referral": "Share Partner Referral",
    "Email Nurture": "Share Email Nurture",
    "Webinars": "Share Webinars",
    "Organic & Content": "Share Organic & Content",
}


@dataclass(frozen=True)
class Metric:
    key: str
    name: str  # label the report uses
    unit: str  # usd | count | pct | ratio | credit
    kind: str  # period | cohort | share | bundle | scenario
    change: str = "pct"  # pct (relative %) | pts (percentage points) | x (difference in x)
    measure: str | None = None  # base measure in _Measures
    cy: str | None = None
    pp: str | None = None
    delta: str | None = None
    model_dependent: bool = False
    lower_is_better: bool = False
    fraction: bool = False  # model returns a fraction; the app reports percent points
    definition: str = ""


def _period(key, name, measure, unit, *, change="pct", model=False, lower=False, fraction=False, definition=""):
    delta = f"{measure} vs PP pts" if change == "pts" else f"{measure} vs PP" if change == "x" else f"{measure} vs PP %"
    return Metric(
        key=key,
        name=name,
        unit=unit,
        kind="period",
        change=change,
        measure=measure,
        cy=f"{measure} CY",
        pp=f"{measure} PP",
        delta=delta,
        model_dependent=model,
        lower_is_better=lower,
        fraction=fraction,
        definition=definition,
    )


METRICS: dict[str, Metric] = {
    m.key: m
    for m in [
        _period(
            "marketing_spend",
            "Marketing Spend",
            "Marketing Spend",
            "usd",
            definition="Paid-media cost plus ERP programme costs, by spend date.",
        ),
        _period(
            "pipeline_value",
            "Pipeline Value (marketing-sourced)",
            "Pipeline Value",
            "usd",
            definition="Amount of marketing-sourced opportunities created in the period, all stages.",
        ),
        _period(
            "pipeline_per_dollar",
            "Pipeline per $",
            "Pipeline per $",
            "ratio",
            definition="Marketing-sourced pipeline per $1 of marketing spend.",
        ),
        _period(
            "sales_qualified_leads",
            "All Qualified Leads",
            "Sales-Qualified Leads",
            "count",
            definition="Leads qualified by Sales in the period (qualified date), all sources, including leads "
            "Sales found without a marketing touch (Page 1 card). Split by channel, each channel "
            "counts Marketing-Sourced Qualified Leads.",
        ),
        _period(
            "attributed_revenue",
            "Attributed Revenue",
            "Attributed Revenue",
            "usd",
            model=True,
            definition="ERP billed revenue x attribution weight, by billing date; Unattributed left out.",
        ),
        _period("leads", "Leads", "Leads", "count", definition="Leads created in the period, all sources."),
        _period(
            "opportunities_created",
            "Opportunities Created",
            "Opportunities Created",
            "count",
            definition="Marketing-sourced opportunities created in the period.",
        ),
        _period(
            "closed_won",
            "Closed-Won",
            "Closed-Won",
            "count",
            definition="Marketing-sourced opportunities won, by close date.",
        ),
        _period(
            "closed_won_rate",
            "Closed-Won Rate",
            "Closed-Won Rate",
            "pct",
            change="pts",
            fraction=True,
            definition="Won / closed (won + lost) marketing-sourced deals, by close date.",
        ),
        _period(
            "cpl",
            "CPL (cost per lead)",
            "CPL",
            "usd",
            lower=True,
            definition="Marketing spend / marketing-sourced leads. Lower is better.",
        ),
        _period(
            "cpql",
            "CPQL (cost per qualified lead)",
            "CPQL",
            "usd",
            lower=True,
            definition="Marketing spend / Marketing-Sourced Qualified Leads. Lower is better.",
        ),
        _period(
            "qualification_rate",
            "Qualification Rate",
            "Qualification Rate",
            "pct",
            change="pts",
            fraction=True,
            definition="All Qualified Leads / leads in the period, all sources (Page 2 card).",
        ),
        _period(
            "marketing_roi",
            "Marketing ROI",
            "Marketing ROI",
            "ratio",
            change="x",
            model=True,
            definition="(Attributed revenue - marketing spend) / marketing spend. Revenue-based, not profit.",
        ),
        _period(
            "ql_to_opportunity_rate",
            "QL-to-Opportunity Rate",
            "QL-to-Opportunity Rate",
            "pct",
            change="pts",
            fraction=True,
            definition="Marketing-sourced qualified leads with an opportunity within 60 days of qualifying, "
            "on leads qualified in the period shifted back 60 days.",
        ),
        _period(
            "attributed_pipeline",
            "Attributed Pipeline",
            "Attributed Pipeline",
            "usd",
            model=True,
            definition="Opportunity amount x attribution weight, by opportunity created date.",
        ),
        _period(
            "attributed_pipeline_per_dollar",
            "Attributed Pipeline per $",
            "Attributed Pipeline per $",
            "ratio",
            model=True,
            definition="Attributed pipeline per $1 of marketing spend (Page 2).",
        ),
        _period(
            "sql_credit",
            "Qualified Lead Credit",
            "Sales-Qualified Lead Credit",
            "credit",
            model=True,
            definition="Marketing-Sourced Qualified Leads credited to channels by touches up to the qualified date.",
        ),
        Metric(
            key="sql_credit_share",
            name="Share of Qualified Lead Credit",
            unit="pct",
            kind="share",
            change="pts",
            measure="Sales-Qualified Lead Credit",
            cy="Share of Sales-Qualified Lead Credit CY",
            pp="Sales-Qualified Lead Credit PP",
            model_dependent=True,
            fraction=True,
            definition="Each channel's share of the qualified-lead credit under the model (Page 1 heatmap).",
        ),
        Metric(
            key="qualification_rate_cohort",
            name="Qualification Rate (funnel cohort)",
            unit="pct",
            kind="cohort",
            change="pts",
            measure="Qualification Rate (Cohort)",
            cy="Qualification Rate (Cohort)",
            pp="Qualification Rate (Cohort) LY",
            delta="Qualification Rate (Cohort) vs LY pts",
            fraction=True,
            definition="Leads created Jan-Sep of the year that qualified by 30 Nov 2026; compared with LY.",
        ),
        Metric(
            key="ql_to_opportunity_rate_cohort",
            name="Funnel step QL -> Opportunity (cohort)",
            unit="pct",
            kind="cohort",
            change="pts",
            measure="QL-to-Opportunity Rate (Cohort)",
            cy="QL-to-Opportunity Rate (Cohort)",
            pp="QL-to-Opportunity Rate (Cohort) LY",
            delta="QL-to-Opportunity Rate (Cohort) vs LY pts",
            fraction=True,
            definition="Qualified leads created Jan-Jul of the year with an opportunity by 30 Nov 2026; vs LY.",
        ),
        Metric(
            key="overview_cards",
            name="Overview KPI cards",
            unit="mixed",
            kind="bundle",
            definition="The five Page 1 cards: Pipeline Value, Pipeline per $, All Qualified Leads, "
            "Attributed Revenue, Marketing Spend.",
        ),
        Metric(
            key="budget_scenario",
            name="Budget reallocation scenario",
            unit="mixed",
            kind="scenario",
            model_dependent=True,
            definition="Page 3: moves share points of the YTD budget between two channels at historical "
            "average rates; returns estimated qualified leads, pipeline and revenue vs the YTD actual.",
        ),
    ]
}

OVERVIEW_CARDS = [
    "pipeline_value",
    "pipeline_per_dollar",
    "sales_qualified_leads",
    "attributed_revenue",
    "marketing_spend",
]

# Page 3 outputs: (result key, report label, measure, unit)
SCENARIO_OUTPUTS = [
    (
        "baseline_qualified_leads",
        "Baseline Marketing-Sourced Qualified Leads (YTD actual)",
        "Baseline Qualified Leads",
        "count",
    ),
    ("estimated_qualified_leads", "Estimated Marketing-Sourced Qualified Leads", "Estimated Qualified Leads", "count"),
    ("qualified_leads_change", "Marketing-Sourced Qualified Leads change", "Estimated Qualified Leads Change", "count"),
    ("baseline_pipeline", "Baseline Pipeline (YTD actual, attributed)", "Baseline Pipeline", "usd"),
    ("estimated_pipeline", "Estimated Pipeline", "Estimated Pipeline", "usd"),
    ("pipeline_change", "Pipeline change", "Estimated Pipeline Change", "usd"),
    ("baseline_revenue", "Baseline Revenue (YTD actual, attributed)", "Baseline Revenue", "usd"),
    ("estimated_revenue", "Estimated Revenue", "Estimated Revenue", "usd"),
    ("revenue_change", "Revenue change", "Estimated Revenue Change", "usd"),
    ("budget", "Scenario budget (YTD spend)", "Scenario Budget", "usd"),
]


def period_labels(year: int, compare: str, kind: str = "period") -> tuple[str, str | None]:
    """Current and comparison period labels, as the report's Period Label measures write them."""
    end = DATA_END.strftime("%b")
    if kind == "cohort":
        return (
            f"Cohort of leads created in {year} (mature months)",
            f"Same cohort in {year - 1}" if year - 1 >= FIRST_YEAR else None,
        )
    if kind == "scenario":
        return (f"Scenario on YTD Jan–{end} {year} spend and rates", None)
    if compare == "QoQ":
        q = (DATA_END.month - DATA_END.month % 3) // 3
        return (f"Q{q} {year}", f"Q{q - 1} {year}")
    if compare == "MoM":
        m = date(year, DATA_END.month, 1)
        p = date(year, DATA_END.month - 1, 1)
        return (m.strftime("%b %Y"), p.strftime("%b %Y"))
    current = f"YTD Jan–{end} {year}"
    if compare == "none":
        return (current, None)
    return (current, f"YTD Jan–{end} {year - 1}" if year - 1 >= FIRST_YEAR else None)


def compare_short(compare: str) -> str:
    return {"YoY": "LY", "QoQ": "LQ", "MoM": "LM"}.get(compare, "")


@dataclass(frozen=True)
class MonthWindow:
    """The months a slice_by month request returns, and how each month is compared."""

    start: date
    end: date
    shift_months: int | None  # each month vs the month this many months earlier; None = no comparison
    label: str
    comparison_label: str | None


def month_window(year: int, compare: str) -> MonthWindow:
    """YoY / none: every month of the year with data (Jan-Dec; Jan-Nov in 2026), each vs the same month LY.
    QoQ: the three months of the last complete quarter (Jul-Sep), each vs the month a quarter earlier.
    MoM: the last month (Nov) vs the month before."""

    def last_day(y: int, m: int) -> date:
        return date(y, m, calendar.monthrange(y, m)[1])

    end_month = DATA_END.month if year == DATA_END.year else 12
    if compare == "QoQ":
        q_end = DATA_END.month - DATA_END.month % 3
        start, end, shift = date(year, q_end - 2, 1), last_day(year, q_end), 3
        label = f"Each month of Q{q_end // 3} {year}"
        cmp_label = f"Same month LQ (Q{q_end // 3 - 1} {year})"
    elif compare == "MoM":
        m = DATA_END.month
        start, end, shift = date(year, m, 1), min(last_day(year, m), DATA_END), 1
        label = f"{start:%b %Y}"
        cmp_label = f"{date(year, m - 1, 1):%b %Y} (LM)"
    else:
        start, end = date(year, 1, 1), min(last_day(year, end_month), DATA_END)
        shift = 12 if compare == "YoY" and year - 1 >= FIRST_YEAR else None
        label = f"Each month Jan–{end:%b} {year}"
        cmp_label = f"Same month LY ({year - 1})" if shift else None
    return MonthWindow(start, end, shift, label, cmp_label)
