"""The result an executor returns for one get_metric call, and its compact JSON form for Claude."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from ask_mci.metrics import METRICS, SLICE_LABELS, compare_short, month_window, period_labels
from ask_mci.tool_schema import MetricRequest

SYNTHETIC_NOTE = "Synthetic data: the figures show no real company's performance."
# Reporting language standard: All Qualified Leads (Page 1, every source) vs Marketing-Sourced Qualified Leads
# (Pages 2 and 3, the count a channel split shows).
MARKETING_SOURCED_QL = "Marketing-Sourced Qualified Leads"
CHANNEL_SPLITS = {"channel", "channel_group", "campaign"}
QL_SPLIT_NOTE = (
    "Each channel row counts Marketing-Sourced Qualified Leads. The Unattributed row holds qualified "
    "leads with no marketing touch (found by Sales); all rows together make All Qualified Leads."
)
ATTRIBUTION_NOTE = (
    "Attribution splits credit across touches; it shows contribution, not cause. "
    "Proving that a channel caused revenue needs a holdout or geo test."
)


@dataclass
class Row:
    label: str | None
    current: float | None
    comparison: float | None = None
    change: float | None = None
    unit: str | None = None  # set on bundle rows, where each row is a different metric


@dataclass
class MetricResult:
    request: MetricRequest
    rows: list[Row]
    source: str  # "fixture" or "powerbi"
    notes: list[str] = field(default_factory=list)
    values: dict[str, float | None] = field(default_factory=dict)  # scenario outputs
    dax: str | None = None

    @property
    def metric(self):
        return METRICS[self.request.metric]

    @property
    def channel_split(self) -> bool:
        req = self.request
        return req.slice_by in CHANNEL_SPLITS or bool(req.channel or req.channel_group)

    @property
    def label(self) -> str:
        """The report name for this result: qualified leads split by channel are Marketing-Sourced."""
        if self.request.metric == "sales_qualified_leads" and self.channel_split:
            return MARKETING_SOURCED_QL
        return self.metric.name

    def context(self) -> dict:
        req = self.request
        m = self.metric
        current, comparison = period_labels(req.year, req.compare, m.kind)
        if req.slice_by == "month" and m.kind == "period":
            w = month_window(req.year, req.compare)
            current, comparison = w.label, w.comparison_label
        if m.kind == "period" and req.compare == "none":
            comparison = None
        ctx = {
            "period": current,
            "comparison": comparison or "none",
            "compare": "LY (cohort)" if m.kind == "cohort" else (compare_short(req.compare) or "none"),
            "attribution_model": req.attribution_model
            if m.model_dependent or m.kind == "bundle"
            else f"{req.attribution_model} (this metric does not depend on it)",
            "slice": SLICE_LABELS[req.slice_by],
            "filters": req.filter_items() or "none",
        }
        if req.scenario:
            ctx["scenario"] = (
                f"move {req.scenario.share_points} points of the total YTD budget from "
                f"{req.scenario.from_channel} to {req.scenario.to_channel}"
            )
        return ctx

    def to_tool_json(self) -> str:
        m = self.metric
        payload: dict = {
            "metric": self.label,
            "unit": m.unit,
            "change_unit": {"pct": "% change", "pts": "percentage points", "x": "difference in x"}.get(m.change),
            "lower_is_better": m.lower_is_better,
            "filter_context": self.context(),
            "source": "offline test data (expected_sql.csv)" if self.source == "fixture" else "published model",
        }
        if m.kind == "scenario":
            payload["unit"] = "see each value"
            payload.pop("change_unit")
            # percentages at 3 decimals so Claude rounds once (16.847 -> 16.8, not 16.85 -> 16.9)
            payload["values"] = {k: _round(v, "ratio" if k.endswith("_pct") else "usd") for k, v in self.values.items()}
        else:
            payload["rows"] = [_row_json(r, r.unit or m.unit) for r in self.rows]
            if m.kind == "bundle":
                payload["unit"] = "see each row"
                payload["change_unit"] = "% change; Pipeline per $ also % change"
        notes = list(self.notes)
        if self.request.metric == "sales_qualified_leads" and self.request.slice_by in CHANNEL_SPLITS:
            notes.append(QL_SPLIT_NOTE)
        if m.model_dependent:
            notes.append(ATTRIBUTION_NOTE)
        notes.append(SYNTHETIC_NOTE)
        payload["notes"] = notes
        return json.dumps(payload, ensure_ascii=False)

    def numbers(self) -> list[float]:
        """Every number this result shows Claude (the eval uses it to trace numbers in answers)."""
        out = []
        for r in self.rows:
            out += [v for v in (r.current, r.comparison, r.change) if v is not None]
        out += [float(v) for v in self.values.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if self.request.scenario:
            out.append(float(self.request.scenario.share_points))
        return out


def _round(v, unit: str):
    if v is None or isinstance(v, (str, bool)):
        return v
    if unit == "count" and abs(v - round(v)) < 1e-9:
        return int(round(v))
    if unit in ("usd", "count", "credit"):
        return round(v, 2)
    return round(v, 3)


def _row_json(r: Row, unit: str) -> dict:
    d = {
        "current": _round(r.current, unit),
        "comparison": _round(r.comparison, unit),
        "change": _round(r.change, "ratio"),
    }
    if r.label is not None:
        d = {"label": r.label, **d}
    if r.unit:
        d["unit"] = r.unit
    return d
