import json
from types import SimpleNamespace

import pytest
from ask_mci.answer_check import find_numbers, match, traced
from ask_mci.assistant import Assistant
from ask_mci.executors import FixtureExecutor
from ask_mci.guided import BY_PAGE, QUESTIONS, chips
from ask_mci.url_contract import parse_view


def test_url_defaults():
    v = parse_view("")
    assert (v.page, v.year, v.compare, v.attribution_model, v.filters(), v.warnings) == (
        "overview",
        2026,
        "YoY",
        "Linear",
        {},
        [],
    )


def test_url_full():
    v = parse_view(
        "page=channel&year=2025&compare=QoQ&filters=model%3AFirst%20Touch%3Bregion%3AEurope%3B"
        "segment%3ALife%20Sciences%3Bgroup%3AOnline"
    )
    assert (v.page, v.year, v.compare, v.attribution_model) == ("channel", 2025, "QoQ", "First Touch")
    assert v.filters() == {"region": "Europe", "business_segment": "Life Sciences", "channel_group": "Online"}
    assert "Year: 2025" in v.describe() and "region = Europe" in v.describe()


def test_url_aliases_and_case():
    v = parse_view("?page=3&compare=mom&filters=channel:trade shows and events")
    assert v.page == "projection" and v.compare == "MoM" and v.channel == "Trade Shows & Events"


def test_url_double_encoded_filters():
    # ENCODEURL in DAX applied to an already encoded string
    v = parse_view("page=2&filters=region%253AAsia%253Bmodel%253ALast%2520Touch")
    assert v.region == "Asia" and v.attribution_model == "Last Touch"


def test_url_bad_values_warn_and_fall_back():
    v = parse_view("page=9&year=2030&compare=WoW&filters=region:Mars;foo:bar;oops")
    assert (v.page, v.year, v.compare, v.region) == ("overview", 2026, "YoY", None)
    assert len(v.warnings) == 6


def test_url_channel_beats_group():
    v = parse_view("filters=group:Online;channel:Display")
    assert v.channel == "Display" and v.channel_group is None and v.warnings


def test_guided_chips_per_page():
    assert chips("overview")[:3] == [
        "What changed vs last year?",
        "Are we on track this year?",
        "Which channel brings the most qualified leads?",
    ]
    assert chips("channel")[:3] == [
        "Which channel should get more budget?",
        "Which campaigns need attention?",
        "How has cost per qualified lead changed?",
    ]  # B8u: neutral wording
    assert chips("projection")[0] == "What happens if I move 10% from Display to Webinars?"
    for page in ("overview", "channel", "projection"):
        assert any(q.attribution for q in BY_PAGE[page])
    assert len({q.qid for q in QUESTIONS}) == len(QUESTIONS)


def test_find_numbers():
    nums = find_numbers("Pipeline Value: $41,568,812, +1.7% vs LY ($41.6M); 18.3%; 7.3x; 1,626 leads; -0.3 pts")
    vals = [(n.value, n.money, n.scaled, n.suffix) for n in nums]
    assert (41568812.0, True, False, "") in vals
    assert (1.7, False, False, "%") in vals
    assert (41.6e6, True, True, "") in vals
    assert (7.3, False, False, "x") in vals
    assert (1626.0, False, False, "") in vals
    assert (0.3, False, False, "pts") in vals


def test_match_strict_and_rounded():
    nums = find_numbers("CPQL $862 vs $873; pipeline $41.6M")
    assert match(861.658097, 1.0, nums)[0] == "strict"
    assert match(41568812.4178, 1.0, nums)[0] == "rounded"
    assert match(500.0, 1.0, nums)[0] == "missing"
    assert traced(find_numbers("18.3%")[0], [18.325256])
    assert not traced(find_numbers("19.3%")[0], [18.325256])


def _resp(stop, content, **usage):
    u = {"input_tokens": 100, "output_tokens": 50, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    u.update(usage)
    return SimpleNamespace(stop_reason=stop, content=content, usage=SimpleNamespace(**u), _request_id="req_test")


class FakeClient:
    """Replays a tool call then a JSON answer; records requests. No network."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        return self.responses.pop(0)


def test_assistant_loop_offline():
    tool_input = {
        "metric": "cpql",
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
    answer = {
        "headline": "CPQL: $862, -1.3% vs LY",
        "meaning": "m",
        "next_step": "n",
        "filter_context": {
            "period": "YTD Jan–Nov 2026",
            "compare": "LY",
            "attribution_model": "Linear",
            "slice": "All channels",
            "filters": "none",
        },
        "caveats": [],
        "follow_ups": ["a", "b", "c", "d"],
    }
    client = FakeClient(
        [
            _resp("tool_use", [SimpleNamespace(type="tool_use", id="tu1", name="get_metric", input=tool_input)]),
            _resp("end_turn", [SimpleNamespace(type="text", text=json.dumps(answer))], cache_read_input_tokens=900),
        ]
    )
    ans = Assistant(FixtureExecutor(), client=client, model="claude-haiku-5-5", log=False).ask(
        "Why is cost per qualified lead up?", parse_view("page=channel")
    )
    assert ans.error is None and ans.model_calls == 2
    assert ans.data["follow_ups"] == ["a", "b", "c"]
    assert ans.tool_calls[0].is_error is False and 861.658 in [round(n, 3) for n in ans.tool_calls[0].numbers]
    assert ans.usage["cache_read_input_tokens"] == 900 and ans.cost_usd > 0
    first = client.calls[0]
    assert first["model"] == "claude-haiku-5-5"
    assert first["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert first["tools"][0]["strict"] is True
    assert first["output_config"]["format"]["type"] == "json_schema"
    assert "temperature" not in first
    tool_result = client.calls[1]["messages"][-1]["content"][0]
    assert tool_result["tool_use_id"] == "tu1" and tool_result["is_error"] is False


def test_assistant_returns_tool_errors_to_claude():
    bad = {
        "metric": "cpql",
        "period": "2026",
        "compare": "YoY",
        "slice_by": "campaign",
        "filters": {
            "attribution_model": "Linear",
            "channel": None,
            "channel_group": None,
            "region": None,
            "business_segment": None,
            "scenario": None,
        },
    }
    call = Assistant(FixtureExecutor(), client=FakeClient([]), model="m", log=False).run_tool(bad)
    assert call.is_error and call.content.startswith("NOT_AVAILABLE_OFFLINE")


@pytest.mark.parametrize("q", QUESTIONS, ids=lambda q: q.qid)
def test_expected_figures_compute(q):
    from ask_mci.oracle import load_oracle

    o = load_oracle()
    for e in q.expect_all + q.expect_any:
        v = o[e.source].value if e.unit == "ref" else e.value(o)
        assert v is not None and v == v
