"""Fixed, read-only DAX templates for get_metric.

Claude never writes DAX. It picks enum values; this module places them into one of three templates
(period / cohort / share / bundle use SUMMARIZECOLUMNS over the CY and PP measures; slices by month use
SUMMARIZECOLUMNS over the base measure in a fixed date window; the scenario uses one ROW). Every measure,
table and column name comes from `metrics.py`; every literal comes from a validated enum, and string
literals are escaped anyway. A DAX query can only read (EVALUATE), so nothing here can change the model.
"""

from __future__ import annotations

from datetime import date

from ask_mci.metrics import METRICS, OVERVIEW_CARDS, SCENARIO_OUTPUTS, SHARE_TABLES, SLICE_COLUMNS, month_window
from ask_mci.tool_schema import MetricRequest

TEMPLATE_VERSION = "v2"  # v2 (B8w): slices by month, business segment and customer country


def _s(text: str) -> str:
    """DAX string literal."""
    return '"' + text.replace('"', '""') + '"'


def _m(name: str) -> str:
    """Measure reference."""
    return "[" + name.replace("]", "]]") + "]"


def _t(name: str) -> str:
    """Table reference."""
    return "'" + name.replace("'", "''") + "'"


def filter_args(req: MetricRequest) -> list[str]:
    """The filter context every template applies: Year, Compare, attribution model and report filters."""
    compare = "YoY" if req.compare == "none" else req.compare
    args = [
        f"TREATAS ( {{ {req.year} }}, 'Year'[Year] )",
        f"TREATAS ( {{ {_s(compare)} }}, 'Compare'[Compare] )",
        f"TREATAS ( {{ {_s(req.attribution_model)} }}, 'Dim_Attribution Model'[Attribution Model] )",
    ]
    if req.channel:
        args.append(f"TREATAS ( {{ {_s(req.channel)} }}, 'Dim_Channel'[Channel] )")
    if req.channel_group:
        args.append(f"TREATAS ( {{ {_s(req.channel_group)} }}, 'Dim_Channel'[Channel Group] )")
    if req.region:
        args.append(f"TREATAS ( {{ {_s(req.region)} }}, 'Dim_Campaign'[Campaign Region] )")
    if req.business_segment:
        args.append(f"TREATAS ( {{ {_s(req.business_segment)} }}, 'Dim_Campaign'[Business Segment] )")
    return args


def group_columns(req: MetricRequest) -> list[str]:
    if req.slice_by == "none":
        return []
    if req.slice_by == "campaign":
        return ["'Dim_Campaign'[Campaign]", "'Dim_Campaign'[Channel]"]
    table, col = SLICE_COLUMNS[req.slice_by].split("[")
    return [f"{_t(table)}[{col}"]


def value_columns(req: MetricRequest) -> list[tuple[str, str]]:
    """(output column, DAX expression) pairs."""
    m = METRICS[req.metric]
    if m.kind == "bundle":
        cols = []
        for key in OVERVIEW_CARDS:
            c = METRICS[key]
            cols += [(f"{key}|current", _m(c.cy))]
            if req.compare != "none":
                cols += [(f"{key}|comparison", _m(c.pp)), (f"{key}|change", _m(c.delta))]
        return cols
    if m.kind == "share":
        cols = [("Current", _m(m.cy))]
        if req.compare != "none":
            pp = _m(m.pp)
            cols.append(("Comparison", f"DIVIDE ( {pp}, CALCULATE ( {pp}, ALLSELECTED ( 'Dim_Channel' ) ) )"))
        return cols
    cols = [("Current", _m(m.cy))]
    if m.kind == "cohort" or req.compare != "none":
        cols += [("Comparison", _m(m.pp)), ("Change", _m(m.delta))]
    return cols


def _d(day: date) -> str:
    """DAX date literal."""
    return f"DATE ( {day.year}, {day.month}, {day.day} )"


def _month_query(req: MetricRequest) -> str:
    """slice_by month. The CY / PP measures clear every Dim_Date filter (they set the window from the Year and
    Compare buttons), so this template reads the base measure per Dim_Date[Month Start] inside a fixed date
    window and shifts each month with DATEADD for the comparison. Dim_Date is the marked date table, so the
    shifted Date filter replaces the month filter. The change is computed in the app (executors.shape_rows)."""
    m = METRICS[req.metric]
    w = month_window(req.year, req.compare)
    base = _m(m.measure)
    args = ["'Dim_Date'[Month Start]"] + filter_args(req)
    args.append(f"DATESBETWEEN ( 'Dim_Date'[Date], {_d(w.start)}, {_d(w.end)} )")
    args.append(f'"Current", {base}')
    if w.shift_months and req.compare != "none":
        args.append(f"\"Comparison\", CALCULATE ( {base}, DATEADD ( 'Dim_Date'[Date], -{w.shift_months}, MONTH ) )")
    body = ",\n    ".join(args)
    return f"EVALUATE\nSUMMARIZECOLUMNS (\n    {body}\n)\nORDER BY 'Dim_Date'[Month Start]"


def build_query(req: MetricRequest) -> str:
    m = METRICS[req.metric]
    header = f"// Insights Assistant get_metric template {TEMPLATE_VERSION}: {req.metric} (read-only)"
    if m.kind == "scenario":
        return header + "\n" + _scenario_query(req)
    if req.slice_by == "month":
        return header + "\n" + _month_query(req)
    args = group_columns(req) + filter_args(req)
    args += [f"{_s(name)}, {expr}" for name, expr in value_columns(req)]
    body = ",\n    ".join(args)
    query = f"{header}\nEVALUATE\nSUMMARIZECOLUMNS (\n    {body}\n)"
    if req.slice_by != "none":
        query += "\nORDER BY [Current] DESC"
    return query


def _scenario_query(req: MetricRequest) -> str:
    sc = req.scenario
    assert sc is not None
    base_filters = [a for a in filter_args(req) if "'Compare'" not in a]
    ctx = ",\n        ".join(base_filters)
    share_from = _t(SHARE_TABLES[sc.from_channel])
    share_to = _t(SHARE_TABLES[sc.to_channel])
    pts = sc.share_points
    outputs = ",\n        ".join(f"{_s(key)}, {_m(measure)}" for key, _, measure, _ in SCENARIO_OUTPUTS)
    return f"""DEFINE
    VAR __BaseFrom =
        CALCULATE (
            [Scenario Base Share],
            {ctx},
            TREATAS ( {{ {_s(sc.from_channel)} }}, 'Dim_Channel'[Channel] )
        )
    VAR __BaseTo =
        CALCULATE (
            [Scenario Base Share],
            {ctx},
            TREATAS ( {{ {_s(sc.to_channel)} }}, 'Dim_Channel'[Channel] )
        )
    VAR __NewFrom = __BaseFrom - {pts}
    VAR __NewTo = __BaseTo + {pts}
    VAR __Valid = __NewFrom >= 0 && __NewTo <= 60
EVALUATE
CALCULATETABLE (
    ROW (
        "valid", __Valid,
        "base_share_from", __BaseFrom,
        "base_share_to", __BaseTo,
        "new_share_from", __NewFrom,
        "new_share_to", __NewTo,
        "status", [Scenario Status],
        {outputs}
    ),
    {ctx},
    TREATAS ( {{ __NewFrom }}, {share_from}[{SHARE_TABLES[sc.from_channel]}] ),
    TREATAS ( {{ __NewTo }}, {share_to}[{SHARE_TABLES[sc.to_channel]}] )
)"""
