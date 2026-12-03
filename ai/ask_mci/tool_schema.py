"""The single strict tool Claude may call, and the validation of its input.

Strict mode guarantees the input matches the schema; `validate_request` repeats every check in code
(ranges and cross-field rules that JSON Schema can't express) before any query runs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ask_mci.metrics import (
    ATTRIBUTION_MODELS,
    CHANNEL_GROUPS,
    CHANNELS,
    COMPARES,
    COUNTRY_METRICS,
    METRICS,
    PERIOD_ONLY_SLICES,
    PERIODS,
    REGIONS,
    SEGMENTS,
    SHARE_POINTS,
    SLICES,
)

TOOL_NAME = "get_metric"


def _nullable_enum(values: list, description: str) -> dict:
    return {"anyOf": [{"type": "string", "enum": values}, {"type": "null"}], "description": description}


def _metric_enum_description() -> str:
    lines = [f"- {m.key}: {m.name}. {m.definition}" for m in METRICS.values()]
    return "Which governed metric to read:\n" + "\n".join(lines)


GET_METRIC_TOOL: dict = {
    "name": TOOL_NAME,
    "description": (
        "Read one governed metric from the Marketing Channel Intelligence semantic model. The app turns the "
        "arguments into a fixed, read-only query; you never write queries. Returns the current value, the "
        "comparison value and the change for the whole selection or for each slice row, plus the filter "
        "context the numbers were read under. Call it for every number you state. Call it several times "
        "(in parallel) when a question needs several metrics or two attribution models."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "metric": {"type": "string", "enum": list(METRICS), "description": _metric_enum_description()},
            "period": {
                "type": "string",
                "enum": PERIODS,
                "description": "Report Year. 2026 is year to date (Jan-Nov); data ends 30 Nov 2026; 2024 has no "
                "earlier year to compare with.",
            },
            "compare": {
                "type": "string",
                "enum": COMPARES,
                "description": "YoY = YTD Jan-Nov vs the same months LY. QoQ = Q3 vs Q2 of the year (last complete "
                "quarter vs LQ). MoM = Nov vs Oct (LM). none = YTD with no comparison. Cohort "
                "metrics always compare with LY; budget_scenario ignores this.",
            },
            "slice_by": {
                "type": "string",
                "enum": SLICES,
                "description": "Break the result down; none for one total. channel, channel_group, region "
                "(campaign region), campaign. month: each month of the year (Jan-Nov in 2026), "
                "each vs the same month LY; with compare QoQ the months of Q3 vs a quarter "
                "earlier; with MoM Nov vs Oct. segment: campaign business segment. country: the "
                "customer's country; only for leads, qualified leads, rates, pipeline, deals, "
                "revenue and credit (spend has no country, so CPL, CPQL, Pipeline per $ and ROI "
                "have no country split). month, segment and country take one period metric, not "
                "overview_cards, shares, cohorts or the scenario.",
            },
            "filters": {
                "type": "object",
                "description": "Filter context. Use null for no filter. Keep the user's report filters unless "
                "the question asks for something else.",
                "properties": {
                    "attribution_model": {
                        "type": "string",
                        "enum": ATTRIBUTION_MODELS,
                        "description": "Attribution model for model-dependent metrics (attributed revenue, "
                        "attributed pipeline, ROI, qualified-lead credit, budget scenario). "
                        "Linear is the report default.",
                    },
                    "channel": _nullable_enum(CHANNELS, "Only this channel."),
                    "channel_group": _nullable_enum(CHANNEL_GROUPS, "Only this channel group."),
                    "region": _nullable_enum(REGIONS, "Only this campaign region (Others = global campaigns)."),
                    "business_segment": _nullable_enum(SEGMENTS, "Only this campaign business segment."),
                    "scenario": {
                        "anyOf": [
                            {
                                "type": "object",
                                "properties": {
                                    "from_channel": {"type": "string", "enum": CHANNELS},
                                    "to_channel": {"type": "string", "enum": CHANNELS},
                                    "share_points": {
                                        "type": "integer",
                                        "enum": SHARE_POINTS,
                                        "description": 'Points of the total YTD budget to move ("move 10%" = 10).',
                                    },
                                },
                                "required": ["from_channel", "to_channel", "share_points"],
                                "additionalProperties": False,
                            },
                            {"type": "null"},
                        ],
                        "description": "Only for metric budget_scenario: the budget move to test. Null otherwise.",
                    },
                },
                "required": ["attribution_model", "channel", "channel_group", "region", "business_segment", "scenario"],
                "additionalProperties": False,
            },
        },
        "required": ["metric", "period", "compare", "slice_by", "filters"],
        "additionalProperties": False,
    },
}


class ToolInputError(ValueError):
    """The tool input is valid JSON but asks for something the templates don't support."""


@dataclass(frozen=True)
class Scenario:
    from_channel: str
    to_channel: str
    share_points: int


@dataclass(frozen=True)
class MetricRequest:
    metric: str
    year: int
    compare: str
    slice_by: str = "none"
    attribution_model: str = "Linear"
    channel: str | None = None
    channel_group: str | None = None
    region: str | None = None
    business_segment: str | None = None
    scenario: Scenario | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)

    def filter_items(self) -> dict[str, str]:
        items = {
            "channel": self.channel,
            "channel_group": self.channel_group,
            "region": self.region,
            "business_segment": self.business_segment,
        }
        return {k: v for k, v in items.items() if v}

    def as_dict(self) -> dict:
        return {
            "metric": self.metric,
            "period": str(self.year),
            "compare": self.compare,
            "slice_by": self.slice_by,
            "attribution_model": self.attribution_model,
            "filters": self.filter_items(),
            "scenario": None if self.scenario is None else self.scenario.__dict__,
        }


def _check(value, allowed, name, nullable=False):
    if value is None and nullable:
        return None
    if value not in allowed:
        raise ToolInputError(f"{name} must be one of {allowed}, got {value!r}")
    return value


def validate_request(tool_input: dict) -> MetricRequest:
    """Turn a get_metric tool input into a MetricRequest, or raise ToolInputError."""
    if not isinstance(tool_input, dict):
        raise ToolInputError("tool input must be an object")
    extra = set(tool_input) - {"metric", "period", "compare", "slice_by", "filters"}
    if extra:
        raise ToolInputError(f"unknown arguments: {sorted(extra)}")
    metric = _check(tool_input.get("metric"), list(METRICS), "metric")
    period = _check(tool_input.get("period"), PERIODS, "period")
    compare = _check(tool_input.get("compare"), COMPARES, "compare")
    slice_by = _check(tool_input.get("slice_by"), SLICES, "slice_by")
    filters = tool_input.get("filters") or {}
    if not isinstance(filters, dict):
        raise ToolInputError("filters must be an object")
    extra = set(filters) - {"attribution_model", "channel", "channel_group", "region", "business_segment", "scenario"}
    if extra:
        raise ToolInputError(f"unknown filters: {sorted(extra)}")
    model = _check(filters.get("attribution_model") or "Linear", ATTRIBUTION_MODELS, "attribution_model")
    channel = _check(filters.get("channel"), CHANNELS, "channel", nullable=True)
    group = _check(filters.get("channel_group"), CHANNEL_GROUPS, "channel_group", nullable=True)
    region = _check(filters.get("region"), REGIONS, "region", nullable=True)
    segment = _check(filters.get("business_segment"), SEGMENTS, "business_segment", nullable=True)

    scenario = None
    raw = filters.get("scenario")
    kind = METRICS[metric].kind
    if kind == "scenario":
        if not isinstance(raw, dict):
            raise ToolInputError("budget_scenario needs filters.scenario with from_channel, to_channel, share_points")
        frm = _check(raw.get("from_channel"), CHANNELS, "scenario.from_channel")
        to = _check(raw.get("to_channel"), CHANNELS, "scenario.to_channel")
        pts = raw.get("share_points")
        if not isinstance(pts, int) or isinstance(pts, bool) or pts not in SHARE_POINTS:
            raise ToolInputError(f"scenario.share_points must be a whole number from 1 to {SHARE_POINTS[-1]}")
        if frm == to:
            raise ToolInputError("scenario.from_channel and scenario.to_channel must differ")
        if slice_by != "none":
            raise ToolInputError("budget_scenario returns one total: use slice_by none")
        if channel or group:
            raise ToolInputError("budget_scenario runs on all channels: leave channel and channel_group null")
        scenario = Scenario(frm, to, pts)
    elif raw is not None:
        raise ToolInputError("filters.scenario is only for metric budget_scenario; set it to null")

    if kind == "bundle" and slice_by != "none":
        raise ToolInputError(
            "overview_cards returns the five cards as one total: use slice_by none, or ask for single metrics by slice"
        )
    if slice_by in PERIOD_ONLY_SLICES and kind != "period":
        raise ToolInputError(
            f"slice_by {slice_by} works with single period metrics only, not {metric}: ask for "
            "one metric at a time (for example cpql or sales_qualified_leads)"
        )
    if slice_by == "country" and metric not in COUNTRY_METRICS:
        raise ToolInputError(
            f"{METRICS[metric].name} has no country split: marketing spend is booked by campaign, not by customer, "
            "so spend, CPL, CPQL, Pipeline per $ and ROI can't be read by country. Use slice_by region (campaign "
            f"region), or one of {sorted(COUNTRY_METRICS)} by country"
        )
    if slice_by == "segment" and segment:
        raise ToolInputError("slice_by segment with a business_segment filter returns one row: set slice_by none")
    if channel and group:
        raise ToolInputError("use either channel or channel_group, not both")
    if slice_by == "channel" and channel:
        raise ToolInputError("slice_by channel with a channel filter returns one row: set slice_by none")
    if slice_by == "region" and region:
        raise ToolInputError("slice_by region with a region filter returns one row: set slice_by none")

    return MetricRequest(
        metric=metric,
        year=int(period),
        compare=compare,
        slice_by=slice_by,
        attribution_model=model,
        channel=channel,
        channel_group=group,
        region=region,
        business_segment=segment,
        scenario=scenario,
    )
