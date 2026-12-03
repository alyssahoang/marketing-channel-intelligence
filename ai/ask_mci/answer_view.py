"""What the page shows beside an answer, built from the tool results the server already holds (never from the
model's text): a mini ranked bar chart for a by-channel (or any slice) result, the "Show the numbers" table
and the steps taken.

    answer_page_data(data, tool_calls)  -> the answer JSON plus "chart", "numbers" and "steps"
"""

from __future__ import annotations

import json
import re

from ask_mci.metrics import METRICS, SLICE_LABELS

MAX_CHARTS = 2
MAX_BARS = 12
MAX_NUMBER_ROWS = 60
SCENARIO_LABELS = {
    "budget": "Budget",
    "moved_budget": "Budget moved",
    "baseline_qualified_leads": "Marketing-Sourced Qualified Leads, YTD actual",
    "estimated_qualified_leads": "Estimated qualified leads",
    "qualified_leads_change": "Qualified leads change",
    "qualified_leads_change_pct": "Qualified leads change %",
    "baseline_pipeline": "Pipeline, YTD actual",
    "estimated_pipeline": "Estimated pipeline",
    "pipeline_change": "Pipeline change",
    "pipeline_change_pct": "Pipeline change %",
    "baseline_revenue": "Revenue, YTD actual",
    "estimated_revenue": "Estimated revenue",
    "revenue_change": "Revenue change",
    "base_share_from": "Share of budget, from channel (before)",
    "base_share_to": "Share of budget, to channel (before)",
    "new_share_from": "Share of budget, from channel (after)",
    "new_share_to": "Share of budget, to channel (after)",
}


# -- formatting ---------------------------------------------------------------------------------------------
def fmt_value(value, unit: str, metric: str = "") -> str:
    """A figure as the report writes it: $41,568,812, $862, $73.2, 7.3x, 18.3%, 1,626."""
    if value is None:
        return ""
    v = float(value)
    name = metric.lower()
    if "roi" in name or unit == "x":
        return f"{v:.1f}x"
    if "per $" in name or "per dollar" in name:
        return f"${v:,.1f}"
    if unit == "usd":
        return f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}"
    if unit == "pct":
        return f"{v:.1f}%"
    if unit in ("count", "credit"):
        return f"{v:,.0f}" if abs(v - round(v)) < 1e-9 else f"{v:,.1f}"
    return f"{v:,.1f}"


def fmt_change(change, change_unit: str | None, unit: str = "") -> str:
    if change is None:
        return ""
    c = float(change)
    sign = "+" if c > 0 else ("-" if c < 0 else "")
    if (change_unit or "").startswith("percentage points"):
        return f"{sign}{abs(c):.1f} pts"
    if (change_unit or "").startswith("difference in x"):
        return f"{sign}{abs(c):.1f}x"
    return f"{sign}{abs(c):.1f}%"


def _parse(call) -> dict | None:
    if getattr(call, "is_error", True):
        return None
    try:
        payload = json.loads(call.content)
    except (TypeError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _slice_phrase(slice_label: str) -> str:
    """'By channel' -> 'by channel'; 'All channels' -> 'all channels'."""
    return (slice_label or "").strip()[:1].lower() + (slice_label or "").strip()[1:]


# -- chart --------------------------------------------------------------------------------------------------
def _mentioned(label: str, text: str) -> bool:
    low = text.lower()
    lab = label.lower()
    if lab in low:
        return True
    short = lab.split(" & ")[0].split(" (")[0]  # "Trade Shows & Events" -> "trade shows"
    return len(short) > 3 and re.search(rf"\b{re.escape(short)}\b", low) is not None


def chart_data(tool_calls, answer_text: str = "") -> list[dict]:
    """A ranked bar chart for each successful sliced result (at most MAX_CHARTS), best first: highest first,
    lowest first when lower is better. Bars the answer names are highlighted."""
    charts = []
    for call in tool_calls:
        p = _parse(call)
        if not p or "rows" not in p:
            continue
        ctx = p.get("filter_context") or {}
        if ctx.get("slice") in (None, "", SLICE_LABELS["none"]):
            continue
        unit = p.get("unit") or ""
        rows = [r for r in p["rows"] if r.get("label") and isinstance(r.get("current"), (int, float))]
        if len(rows) < 2 or unit.startswith("see each"):
            continue
        lower = bool(p.get("lower_is_better"))
        rows.sort(key=lambda r: r["current"], reverse=not lower)
        rows = rows[:MAX_BARS]
        top = max(abs(r["current"]) for r in rows) or 1.0
        metric = str(p.get("metric") or "")
        bars = [
            {
                "label": r["label"],
                "value": r["current"],
                "text": fmt_value(r["current"], unit, metric),
                "width": round(abs(r["current"]) / top * 100, 1),
                "highlight": _mentioned(r["label"], answer_text),
            }
            for r in rows
        ]
        model = str(ctx.get("attribution_model") or "")
        model = "" if "does not depend" in model else model  # spend-based metrics: no attribution to name
        charts.append(
            {
                "title": f"{metric} {_slice_phrase(ctx.get('slice', ''))}",
                "note": ("Lower is better: cheapest first. " if lower else "")
                + ", ".join(x for x in (str(ctx.get("period") or ""), f"{model} attribution" if model else "") if x),
                "bars": bars,
            }
        )
        if len(charts) >= MAX_CHARTS:
            break
    return charts


# -- numbers table and steps ---------------------------------------------------------------------------------
def numbers_table(tool_calls) -> list[dict]:
    """Every figure the answer could use: metric, slice, period, value, change (with its baseline)."""
    out: list[dict] = []
    for call in tool_calls:
        p = _parse(call)
        if not p:
            continue
        ctx = p.get("filter_context") or {}
        metric, unit = str(p.get("metric") or ""), str(p.get("unit") or "")
        period, compare = str(ctx.get("period") or ""), str(ctx.get("compare") or "")
        if "values" in p:  # the budget scenario
            for key, v in p["values"].items():
                if not isinstance(v, (int, float)) or isinstance(v, bool):
                    continue
                if key.endswith("_pct") or key.startswith(("base_share", "new_share")):
                    text = f"{v:.1f}%" if key.endswith("_pct") else f"{v:g} pts"
                elif "qualified_leads" in key:
                    text = fmt_value(v, "count")
                else:
                    text = fmt_value(v, "usd")
                out.append(
                    {
                        "metric": SCENARIO_LABELS.get(key, key.replace("_", " ").capitalize()),
                        "slice": ctx.get("scenario", ""),
                        "period": period,
                        "value": text,
                        "change": "",
                    }
                )
            continue
        for r in p.get("rows", []):
            row_unit = r.get("unit") or unit
            row_metric = r.get("label") if row_unit != unit or unit.startswith("see each") else metric
            slice_label = "" if row_metric == r.get("label") else (r.get("label") or ctx.get("slice", ""))
            change = fmt_change(r.get("change"), p.get("change_unit"), row_unit)
            out.append(
                {
                    "metric": row_metric or metric,
                    "slice": slice_label or ctx.get("slice", ""),
                    "period": period,
                    "value": fmt_value(r.get("current"), row_unit, row_metric or metric),
                    "change": f"{change} vs {compare}" if change and compare and compare != "none" else change,
                }
            )
    return out[:MAX_NUMBER_ROWS]


def steps(tool_calls) -> list[str]:
    """One plain line per get_metric call: 'Read CPQL by channel (YTD Jan-Nov 2026, Linear)'."""
    out = []
    for call in tool_calls:
        ti = getattr(call, "tool_input", {}) or {}
        m = METRICS.get(str(ti.get("metric")))
        name = m.name if m else str(ti.get("metric") or "a figure")
        slice_phrase = _slice_phrase(SLICE_LABELS.get(str(ti.get("slice_by") or "none"), ""))
        model = (ti.get("filters") or {}).get("attribution_model") or ""
        if call.is_error:
            why = (
                "not in the saved data"
                if "NOT_AVAILABLE_OFFLINE" in (call.content or "")
                else "not available for this view"
            )
            out.append(f"Tried {name}, {slice_phrase}: {why}")
            continue
        p = _parse(call) or {}
        period = (p.get("filter_context") or {}).get("period", "")
        detail = ", ".join(x for x in (period, f"{model} attribution" if model else "") if x)
        out.append(f"Read {p.get('metric') or name}, {slice_phrase}" + (f" ({detail})" if detail else ""))
    return out


# -- the page's answer data ---------------------------------------------------------------------------------
EXPLAIN_KEYS = ("what_it_means", "how_worked_out", "how_to_read", "where_in_report", "todays_figure")


def answer_page_data(data: dict | None, tool_calls=()) -> dict | None:
    """What /api/ask returns as `data` for a question: the answer, normalised, plus chart, numbers and steps."""
    if data is None:
        return None
    d = dict(data)
    d["kind"] = "explain" if d.get("kind") == "explain" else "answer"
    for k in ("key_figure", "headline", "meaning", "next_step"):
        d[k] = str(d.get(k) or "")
    ex = d.get("explain") if isinstance(d.get("explain"), dict) else {}
    d["explain"] = {k: str(ex.get(k) or "") for k in EXPLAIN_KEYS}
    d["filter_context"] = d.get("filter_context") or {}
    d["caveats"] = list(d.get("caveats") or [])
    d["follow_ups"] = list(d.get("follow_ups") or [])
    text = " ".join([d["key_figure"], d["headline"], d["meaning"]])
    d["chart"] = chart_data(tool_calls, text) if d["kind"] == "answer" else []
    d["numbers"] = numbers_table(tool_calls)
    d["steps"] = steps(tool_calls)
    return d
