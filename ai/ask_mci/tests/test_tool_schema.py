import pytest
from ask_mci.metrics import ATTRIBUTION_MODELS, CHANNELS, COMPARES, METRICS, PERIODS, SLICES
from ask_mci.tool_schema import GET_METRIC_TOOL, ToolInputError, validate_request


def _objects(schema):
    """Every object schema inside the tool schema, including anyOf branches."""
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            yield schema
        for v in schema.values():
            yield from _objects(v)
    elif isinstance(schema, list):
        for v in schema:
            yield from _objects(v)


def good(**over):
    base = {
        "metric": "marketing_spend",
        "period": "2026",
        "compare": "YoY",
        "slice_by": "none",
        "filters": {
            "attribution_model": "Linear",
            "channel": None,
            "channel_group": None,
            "region": None,
            "business_segment": None,
            "scenario": None,
        },
    }
    filters = over.pop("filters", {})
    base.update(over)
    base["filters"] = {**base["filters"], **filters}
    return base


def test_tool_is_strict_and_single():
    assert GET_METRIC_TOOL["name"] == "get_metric"
    assert GET_METRIC_TOOL["strict"] is True


def test_every_object_is_closed_and_fully_required():
    objs = list(_objects(GET_METRIC_TOOL["input_schema"]))
    assert len(objs) >= 3  # top level, filters, scenario
    for o in objs:
        assert o["additionalProperties"] is False
        assert set(o["required"]) == set(o["properties"])


def test_no_unsupported_constraints():
    text = str(GET_METRIC_TOOL)
    for kw in ("minimum", "maximum", "minLength", "maxLength", "multipleOf", "minItems"):
        assert kw not in text


def test_enums_match_catalogue():
    props = GET_METRIC_TOOL["input_schema"]["properties"]
    assert props["metric"]["enum"] == list(METRICS)
    assert props["period"]["enum"] == PERIODS
    assert props["compare"]["enum"] == COMPARES == ["YoY", "QoQ", "MoM", "none"]
    assert (
        props["slice_by"]["enum"]
        == SLICES
        == ["none", "channel", "channel_group", "region", "campaign", "month", "segment", "country"]
    )
    assert props["filters"]["properties"]["attribution_model"]["enum"] == ATTRIBUTION_MODELS


def test_validate_good_request():
    req = validate_request(good(slice_by="channel", filters={"region": "Europe"}))
    assert req.metric == "marketing_spend" and req.year == 2026 and req.region == "Europe"
    assert req.filter_items() == {"region": "Europe"}


def test_validate_scenario():
    req = validate_request(
        good(
            metric="budget_scenario",
            compare="none",
            filters={"scenario": {"from_channel": "Display", "to_channel": "Webinars", "share_points": 10}},
        )
    )
    assert req.scenario.share_points == 10


@pytest.mark.parametrize(
    "bad",
    [
        good(metric="revenue"),
        good(period="2023"),
        good(compare="WoW"),
        good(slice_by="country"),
        good(filters={"channel": "TikTok"}),
        good(filters={"attribution_model": "Time Decay"}),
        good(filters={"channel": "Display", "channel_group": "Online"}),
        good(slice_by="channel", filters={"channel": "Display"}),
        good(metric="overview_cards", slice_by="channel"),
        good(filters={"scenario": {"from_channel": "Display", "to_channel": "Webinars", "share_points": 10}}),
        good(metric="budget_scenario"),
        good(
            metric="budget_scenario",
            filters={"scenario": {"from_channel": "Display", "to_channel": "Display", "share_points": 10}},
        ),
        good(
            metric="budget_scenario",
            filters={"scenario": {"from_channel": "Display", "to_channel": "Webinars", "share_points": 45}},
        ),
        {**good(), "dax": "EVALUATE Fact_Spend"},
    ],
)
def test_validate_rejects(bad):
    with pytest.raises(ToolInputError):
        validate_request(bad)


def test_channels_cover_eight():
    assert len(CHANNELS) == 8
