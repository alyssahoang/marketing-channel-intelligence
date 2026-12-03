"""Top 3 highlights for the reader's view (STATUS decision 28): answer schema, page focus, checker, card data.

The button on the assistant page sends the fixed request HIGHLIGHTS_QUESTION with the view. Claude reads the
figures through get_metric (several calls in one turn) and returns three items: metric, value, change vs a
named baseline, direction (good / bad / neutral for that metric) and one plain sentence. This module:
- holds the answer schema and the per-page focus that goes in the user message;
- checks an answer (accuracy gate): every number traced to that turn's tool results within rounding, the
  direction labels right for each metric, one item per metric, the baseline named;
- turns an answer into card data for the page, with the colour taken from the checked direction.
"""

from __future__ import annotations

import re

from ask_mci.answer_check import find_numbers, is_year, traced
from ask_mci.url_contract import ViewContext

HIGHLIGHTS_QUESTION = "Top 3 highlights for this view"
GOOD, BAD, NEUTRAL = "#0E8AA0", "#F2660A", "#59688C"  # owner's status colours; neutral = muted text
COLOURS = {"good": GOOD, "bad": BAD, "neutral": NEUTRAL}

FILTER_CONTEXT_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "period": {"type": "string"},
        "compare": {"type": "string"},
        "attribution_model": {"type": "string"},
        "slice": {"type": "string"},
        "filters": {"type": "string"},
    },
    "required": ["period", "compare", "attribution_model", "slice", "filters"],
    "additionalProperties": False,
}

ITEM_FIELDS = ("metric", "value", "change", "baseline", "direction", "sentence")

# Structured outputs take no maxItems: the prompt asks for three and the app keeps the first three.
HIGHLIGHTS_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "highlights": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "metric": {"type": "string"},
                    "value": {"type": "string"},
                    "change": {"type": "string"},
                    "baseline": {"type": "string"},
                    "direction": {"type": "string", "enum": ["good", "bad", "neutral"]},
                    "sentence": {"type": "string"},
                },
                "required": list(ITEM_FIELDS),
                "additionalProperties": False,
            },
        },
        "filter_context": FILTER_CONTEXT_SCHEMA,
        "caveats": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["highlights", "filter_context", "caveats"],
    "additionalProperties": False,
}

PAGE_FOCUS = {
    "overview": (
        "Overview Performance. Look at the five cards (overview_cards, with the view's compare) and the channel "
        "groups (sales_qualified_leads and attributed_pipeline by channel_group, and sql_credit_share by "
        "channel_group under the view's attribution model)."
    ),
    "channel": (
        "Channel & Campaign Analysis. Look at efficiency by channel (attributed_pipeline_per_dollar and cpql by "
        "channel), the Page 2 cards with their comparison (cpl, cpql, qualification_rate, "
        "attributed_pipeline_per_dollar, marketing_roi, ql_to_opportunity_rate, slice none) and campaigns "
        "(attributed_pipeline_per_dollar by campaign). Compare a channel with the all-channels figure when the "
        "slice has no comparison."
    ),
    "projection": (
        "Investment Projection. Look at the channels with the best and the weakest Pipeline per $ "
        "(attributed_pipeline_per_dollar by channel; one highlight: the best channel's value, with the weakest "
        "channel or all channels as its baseline), one illustrative move of 10 points of budget from the weakest "
        "Pipeline per $ channel to the best one (budget_scenario; the from channel must hold at least 10 points; "
        "the result also gives the planner's starting point: baseline qualified leads, pipeline and budget), and "
        "the spend the planner starts from (marketing_spend, slice none). Say the scenario is an estimate at "
        "historical rates, not a forecast."
    ),
}


def highlights_message(view: ViewContext) -> str:
    """The user message for the highlights button (after the cached system prompt)."""
    return (
        f"Report view: {view.describe()}\n\nRequest: {HIGHLIGHTS_QUESTION}. Return the three most "
        f"decision-relevant facts for this view, following the Top 3 highlights rules.\n"
        f"Page focus: {PAGE_FOCUS[view.page]}"
    )


# -- metric direction ---------------------------------------------------------------------------------------
# Ordered: the first pattern found in the item's metric name decides (longer, more specific names first).
FAMILIES: list[tuple[str, str, str]] = [
    (r"cpql|cost per (sales-)?qualified", "cpql", "lower"),
    (r"\bcpl\b|cost per lead", "cpl", "lower"),
    (r"\broi\b|return on", "roi", "higher"),
    (r"pipeline per \$|pipeline per dollar", "pipeline_per_dollar", "higher"),
    # KPI dictionary: Qualified Lead Credit is better "Neither: read across the columns" (B8u: the knowledge text
    # now tells the model so, and it labels a credit share neutral).
    (r"credit", "credit", "neutral"),
    (r"qualification rate", "qualification_rate", "higher"),
    (r"ql-to-opp|ql to opp|qualified lead to opp|ql\s*->\s*opp", "ql_to_opportunity_rate", "higher"),
    (r"closed-won rate|win rate|closed won rate", "closed_won_rate", "higher"),
    (r"closed-won|closed won|won deals", "closed_won", "higher"),
    (r"revenue", "revenue", "higher"),
    (r"pipeline", "pipeline", "higher"),
    (r"qualified lead|\bsqls?\b|\bqls?\b", "qualified_leads", "higher"),
    (r"opportunit", "opportunities", "higher"),
    (r"\bleads?\b", "leads", "higher"),
    # A scenario outcome named without its measure ("Budget scenario: 10 points from A to B") is an estimated
    # result, better when higher; checked before spend so the word "budget" in it doesn't make it neutral.
    (r"scenario(?!\s+budget)|reallocation", "scenario", "higher"),
    (r"spend|budget", "spend", "neutral"),  # language standard: spend is neither; judge it by what it returns
]


def metric_family(name: str) -> tuple[str, str]:
    """(family, better) for a highlight's metric name; better is higher | lower | neutral."""
    low = (name or "").lower()
    for pattern, family, better in FAMILIES:
        if re.search(pattern, low):
            return family, better
    return low.strip(), "higher"


_SIGN_RE = re.compile(r"^\s*([+\-−–])")
_DOWN = re.compile(r"\b(down|lower|fell|decreas\w*|dropped|declin\w*|cheaper|below|less)\b", re.I)
_UP = re.compile(r"\b(up|higher|rose|increas\w*|grew|above|more)\b", re.I)


def _sign(x: float) -> int:
    return 0 if abs(x) < 1e-12 else (1 if x > 0 else -1)


def change_sign(item: dict, signed_known: list[float]) -> int | None:
    """+1 / -1 / 0 for the item's change, or None when it can't be read. The change string's sign first, then
    words, then the sign of the tool result it came from; with no change, the value against the baseline figure."""
    text = str(item.get("change") or "").strip()
    nums = find_numbers(text)
    if nums:
        if nums[0].value == 0:
            return 0
        m = _SIGN_RE.match(text)
        if m:
            return 1 if m.group(1) == "+" else -1
        if _DOWN.search(text):
            return -1
        if _UP.search(text):
            return 1
        n = nums[0]
        signs = {_sign(k) for k in signed_known if abs(abs(k) - n.value) <= max(n.precision, 1e-6) + 1e-9}
        signs.discard(0)
        return signs.pop() if len(signs) == 1 else None
    value = [n for n in find_numbers(str(item.get("value") or "")) if not is_year(n)]
    base = [n for n in find_numbers(str(item.get("baseline") or "")) if not is_year(n)]
    if value and base:
        return _sign(value[0].value - base[0].value)
    return None


def expected_direction(item: dict, signed_known: list[float]) -> str | None:
    """good / bad / neutral as the metric's direction and the change's sign say; None when not readable."""
    _, better = metric_family(str(item.get("metric") or ""))
    if better == "neutral":
        return "neutral"
    s = change_sign(item, signed_known)
    if s is None:
        return None
    if s == 0:
        return "neutral"
    return "good" if (s > 0) == (better == "higher") else "bad"


# -- number tracing -----------------------------------------------------------------------------------------
_MONTHS = r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
_NOT_FIGURES = [
    re.compile(r"\b\d+\s+days?\b", re.I),  # definitions such as "within 60 days"
    re.compile(r"\b(per|every|each)\s+\$1\b(?![\d,.])", re.I),  # "per $1 of spend"
    re.compile(rf"\b\d{{1,2}}\s+{_MONTHS}\b"),  # dates such as "30 Nov"
    re.compile(r"\bQ[1-4]\b"),
]


# A ratio stated in words is a computed number too ("three times the average", "more than double").
RATIO_WORDS = re.compile(r"\b(twice|doubled?|tripled?|half as|(?:two|three|four|five|six|ten)\s+times)\b", re.I)


def item_text(item: dict) -> str:
    return " ".join(str(item.get(k) or "") for k in ("metric", "value", "change", "baseline", "sentence"))


def untraced_numbers(text: str, known: list[float]) -> list[str]:
    """Numbers in the text that match no tool result at the precision written. Years and small whole numbers
    (counts such as "3 highlights", "10 points" are also in the tool input) are not figures."""
    for pattern in _NOT_FIGURES:
        text = pattern.sub(" ", text)
    out = []
    for n in find_numbers(text):
        if is_year(n) or (not n.money and not n.suffix and not n.scaled and n.value <= 12 and n.value == int(n.value)):
            continue
        if not traced(n, known):
            out.append(n.text)
    return out


def known_numbers(tool_calls) -> list[float]:
    return [n for c in tool_calls if not c.is_error for n in c.numbers]


# -- gate checks --------------------------------------------------------------------------------------------
def check_highlights(data: dict | None, tool_calls) -> list[tuple[str, bool, str]]:
    """The accuracy gate's checks for one highlights answer: (name, ok, detail)."""
    items = list((data or {}).get("highlights") or [])
    known = known_numbers(tool_calls)
    checks: list[tuple[str, bool, str]] = [("three highlights", len(items) == 3, f"{len(items)} returned")]

    families = [metric_family(str(i.get("metric") or ""))[0] for i in items]
    dupes = sorted({f for f in families if families.count(f) > 1})
    checks.append(("at most one per metric", not dupes, ", ".join(dupes)))

    untraced = {i + 1: untraced_numbers(item_text(it), known) for i, it in enumerate(items)}
    bad = "; ".join(f"#{k}: {', '.join(v)}" for k, v in untraced.items() if v)
    checks.append(("every number traced to a tool result", not bad, bad))

    wrong, unread = [], []
    for i, it in enumerate(items, 1):
        want = expected_direction(it, known)
        got = it.get("direction")
        if want is None:
            unread.append(f"#{i} {it.get('metric')}")
        elif want != got:
            wrong.append(f"#{i} {it.get('metric')}: says {got}, should be {want}")
    detail = "; ".join(wrong) + (f" (not readable, accepted: {', '.join(unread)})" if unread else "")
    checks.append(("direction labels right for each metric", not wrong, detail.strip()))

    worded = {
        i: sorted({m.group(0).lower() for m in RATIO_WORDS.finditer(item_text(it))}) for i, it in enumerate(items, 1)
    }
    worded_detail = "; ".join(f"#{k}: {', '.join(v)}" for k, v in worded.items() if v)
    checks.append(("no ratios worked out in words", not worded_detail, worded_detail))

    unnamed = [
        f"#{i}"
        for i, it in enumerate(items, 1)
        if str(it.get("change") or "").strip() and not str(it.get("baseline") or "").strip()
    ]
    checks.append(("baseline named for every change", not unnamed, ", ".join(unnamed)))
    return checks


# -- card data for the page ---------------------------------------------------------------------------------
def render_cards(data: dict | None, tool_calls=()) -> list[dict]:
    """Three cards for the page. The colour follows the direction the checker reads from the figures (the
    model's label is used only when the figures don't settle it), so a wrong label never paints a bad change
    teal."""
    known = known_numbers(tool_calls)
    cards = []
    for it in list((data or {}).get("highlights") or [])[:3]:
        direction = expected_direction(it, known) or it.get("direction") or "neutral"
        if direction not in COLOURS:
            direction = "neutral"
        cards.append(
            {
                "metric": str(it.get("metric") or ""),
                "value": str(it.get("value") or ""),
                "change": str(it.get("change") or ""),
                "baseline": str(it.get("baseline") or ""),
                "direction": direction,
                "colour": COLOURS[direction],
                "sentence": str(it.get("sentence") or ""),
            }
        )
    return cards


def page_data(data: dict | None, tool_calls=()) -> dict | None:
    """What /api/ask returns as `data` for the highlights button."""
    if data is None:
        return None
    return {
        "kind": "highlights",
        "highlights": render_cards(data, tool_calls),
        "filter_context": data.get("filter_context") or {},
        "caveats": list(data.get("caveats") or []),
    }
