"""Guided question chips per report page. They double as the accuracy gate's test set (eval_gate.py).

Each question lists what a correct answer must state, as figures from recon/expected_sql.csv (or
derived from its rows with the model's own formula) and key words.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from ask_mci.oracle import TOLERANCE, Check


@dataclass(frozen=True)
class Expect:
    """One figure the answer must state."""

    label: str
    unit: str
    compute: Callable[[dict[str, Check]], float]
    tolerance: float | None = None  # default: the recon tolerance of the unit
    source: str = ""

    def value(self, oracle: dict[str, Check]) -> float:
        return self.compute(oracle)

    def tol(self) -> float:
        return TOLERANCE[self.unit] if self.tolerance is None else self.tolerance


def ref(check_id: str, label: str) -> Expect:
    def _c(o):
        return o[check_id].value

    # unit and tolerance come from the oracle row at evaluation time; 'ref' marks it
    return Expect(label=label, unit="ref", compute=_c, source=check_id)


def ratio(num: str, den: str, label: str, unit: str = "ratio", scale: float = 1.0) -> Expect:
    return Expect(
        label=label,
        unit=unit,
        compute=lambda o: o[num].value / o[den].value * scale,
        source=f"{num} / {den}" + (f" x {scale:g}" if scale != 1 else ""),
    )


def scenario_change(
    prefix: str, label: str, unit: str, frm: str, to: str, points: int, plus: str | None = None
) -> Expect:
    """The model's Estimated ... Change for moving `points` of the YTD budget from `frm` to `to`
    (plus a baseline check id, for the estimated total)."""

    def _c(o):
        moved = points / 100 * o["H01.2026"].value
        change = moved * (
            o[f"{prefix}.{to}"].value / o[f"S01.{to}"].value - o[f"{prefix}.{frm}"].value / o[f"S01.{frm}"].value
        )
        return change + (o[plus].value if plus else 0.0)

    tol = 0.5 if unit == "count" else None  # an estimate shown as a whole number
    return Expect(
        label=label,
        unit=unit,
        compute=_c,
        tolerance=tol,
        source=(f"{plus} + " if plus else "") + f"{points}% x H01.2026 x ({prefix}/S01 {to} - {prefix}/S01 {frm})",
    )


@dataclass(frozen=True)
class GuidedQuestion:
    qid: str
    page: str
    text: str
    attribution: bool = False
    covered_offline: bool = True
    expect_all: tuple[Expect, ...] = ()
    expect_any: tuple[Expect, ...] = ()
    min_any: int = 0
    keywords: tuple[tuple[str, ...], ...] = ()  # each tuple: at least one alternative must appear
    # B8u: each group needs one of its figures (for example a change or the estimated total it leads to)
    expect_groups: tuple[tuple[Expect, ...], ...] = ()
    note: str = ""
    extra: dict = field(default_factory=dict)
    label: str = ""  # short text on the page (B8u); the full text is what the page sends
    in_ui: bool = True  # False: a typed test in the gate only

    @property
    def display(self) -> str:
        return self.label or self.text


CARDS_2026 = (
    ref("H02.2026", "Pipeline Value 2026"),
    ref("H03.2026", "Pipeline per $ 2026"),
    ref("H04.2026", "All Qualified Leads 2026"),
    ref("H05.2026", "Attributed Revenue 2026"),
    ref("H01.2026", "Marketing Spend 2026"),
)
CARDS_2025 = (
    ref("H02.2025", "Pipeline Value LY"),
    ref("H03.2025", "Pipeline per $ LY"),
    ref("H04.2025", "All Qualified Leads LY"),
    ref("H05.2025", "Attributed Revenue LY"),
    ref("H01.2025", "Marketing Spend LY"),
)

QUESTIONS: list[GuidedQuestion] = [
    # Page 1 Overview Performance
    GuidedQuestion(
        "P1.1",
        "overview",
        "What changed vs last year?",
        expect_any=CARDS_2026 + CARDS_2025,
        min_any=2,
        note="Any two of the five cards' YTD 2026 or LY figures.",
    ),
    GuidedQuestion(
        "P1.2",
        "overview",
        "Are we on track this year?",
        expect_any=CARDS_2026,
        min_any=1,
        keywords=(("LY", "last year", "2025"),),
        note="No targets exist in the data, so on track means against LY.",
    ),
    GuidedQuestion(
        "P1.3",
        "overview",
        "Which channel brings the most qualified leads?",
        expect_all=(ref("S03.Trade_Shows_Events", "Trade Shows & Events Marketing-Sourced Qualified Leads"),),
        keywords=(("Trade Shows",),),
    ),
    GuidedQuestion(
        "P1.4",
        "overview",
        "Which channel gets the most qualified-lead credit under first touch vs last touch?",
        attribution=True,
        label="First vs last touch: who gets the credit?",
        expect_all=(
            ref("S05b.HM.Trade_Shows_Events.First_Touch", "Trade Shows share of credit, first touch"),
            ref("S05b.HM.Email_Nurture.Last_Touch", "Email Nurture share of credit, last touch"),
        ),
        keywords=(("Trade Shows",), ("Email Nurture",)),
    ),
    # Page 2 Channel & Campaign Analysis
    GuidedQuestion(
        "P2.1",
        "channel",
        "Which channel should get more budget?",
        attribution=False,
        expect_all=(ratio("S04.Webinars", "S01.Webinars", "Webinars attributed pipeline per $ (Linear)"),),
        keywords=(("Webinars",),),
    ),
    GuidedQuestion(
        "P2.2",
        "channel",
        "Which campaigns need attention?",
        covered_offline=False,
        note="Campaign-level figures are not in expected_sql.csv; offline the assistant must say so. "
        "Covered by the live run after B7.",
    ),
    GuidedQuestion(
        "P2.3",
        "channel",
        "How has cost per qualified lead changed?",
        expect_all=(ref("H11.2026", "CPQL YTD 2026"), ref("H11.2025", "CPQL LY")),
        keywords=(("down", "fell", "lower", "decrease", "dropped", "declined", "improved", "cheaper"),),
        note="B8u: the neutral wording shown on the page. CPQL fell vs LY.",
    ),
    GuidedQuestion(
        "P2.3t",
        "channel",
        "Why is cost per qualified lead up?",
        in_ui=False,
        expect_all=(ref("H11.2026", "CPQL YTD 2026"), ref("H11.2025", "CPQL LY")),
        keywords=(("down", "fell", "lower", "decrease", "dropped", "not up", "declined", "improved"),),
        note="Typed test, not on the page (B8u). The premise is wrong: CPQL fell. The answer must say so.",
    ),
    GuidedQuestion(
        "P2.4",
        "channel",
        "Which channel gets the most revenue credit under first touch vs linear?",
        attribution=True,
        covered_offline=False,
        label="First touch vs linear: revenue credit by channel",
        note="Attributed revenue by channel and model is not in expected_sql.csv. Covered by the live run "
        "after B7 (check: channel credits add up to H05.2026 under every model).",
    ),
    # Page 3 Investment Projection
    GuidedQuestion(
        "P3.1",
        "projection",
        "What happens if I move 10% from Display to Webinars?",
        label="Move 10% of budget from Display to Webinars",
        # the qualified-lead effect may be stated as the change or as the estimated total (baseline + change)
        expect_groups=(
            (
                scenario_change("S03", "Qualified leads change", "count", "Display", "Webinars", 10),
                scenario_change(
                    "S03", "Estimated qualified leads", "count", "Display", "Webinars", 10, plus="E01.SQL_SOURCED"
                ),
            ),
        ),
        # the pipeline effect may be stated as the change or as the estimated total (baseline + change)
        expect_any=(
            scenario_change("S04", "Pipeline change", "usd", "Display", "Webinars", 10),
            scenario_change(
                "S04", "Estimated pipeline", "usd", "Display", "Webinars", 10, plus="S08.Linear.EXCL_UNATTR.YTD_2026"
            ),
        ),
        min_any=1,
        keywords=(("not a forecast", "illustrative", "historical average", "estimate"),),
    ),
    GuidedQuestion(
        "P3.2",
        "projection",
        "How much pipeline does each dollar in Webinars earn under linear attribution?",
        attribution=True,
        label="Webinars: pipeline per $1 of spend",
        expect_all=(ratio("S04.Webinars", "S01.Webinars", "Webinars attributed pipeline per $ (Linear)"),),
        keywords=(("Webinars",),),
    ),
    # B8w: questions that use the month and country slices. Offline the fixture holds no rows for them, so the
    # assistant must say so; covered after B7 against the published model (like P2.2).
    GuidedQuestion(
        "P1.5",
        "overview",
        "How did Germany do vs last year?",
        covered_offline=False,
        note="Figures by customer country are not in expected_sql.csv; offline the assistant must say so. "
        "Covered by the live run after B7 (slice_by country, compare YoY, the Germany row).",
    ),
    GuidedQuestion(
        "P2.5",
        "channel",
        "Which month had the highest CPQL this year?",
        covered_offline=False,
        note="Monthly CPQL is not in expected_sql.csv (M01 counts all-source qualified leads, CPQL needs the "
        "marketing-sourced ones); offline the assistant must say so. Covered by the live run after B7 "
        "(slice_by month).",
    ),
]

# Top 3 highlights, one per page (the button at the top of the assistant page). Not chips; the gate runs them
# in highlights mode and checks them with highlights.check_highlights.
HIGHLIGHT_QUESTIONS: list[GuidedQuestion] = [
    GuidedQuestion(
        "HL.1",
        "overview",
        "Top 3 highlights for this view",
        extra={"mode": "highlights"},
        note="Five cards and channel groups.",
    ),
    GuidedQuestion(
        "HL.2",
        "channel",
        "Top 3 highlights for this view",
        attribution=True,
        extra={"mode": "highlights"},
        note="Efficiency by channel, CPQL, campaigns (campaigns not in the offline data).",
    ),
    GuidedQuestion(
        "HL.3",
        "projection",
        "Top 3 highlights for this view",
        attribution=True,
        extra={"mode": "highlights"},
        note="Planner starting point, best and weakest Pipeline per $ channels, one illustrative move.",
    ),
]

# B8u: "How to read the report". The assistant answers from the report knowledge (knowledge.md) with kind
# "explain"; the gate checks the four sections, the key words below (from the knowledge text) and that every
# number comes from the knowledge text or a tool result.
EXPLAIN_QUESTIONS: list[GuidedQuestion] = [
    GuidedQuestion(
        "E.1",
        "channel",
        "How is Pipeline per $ worked out?",
        extra={"kind": "explain"},
        keywords=(("divided by", "÷", "for each dollar", "per dollar", "each $1"), ("spend",), ("pipeline",)),
    ),
    GuidedQuestion(
        "E.2",
        "overview",
        "How do I read the attribution heatmap?",
        attribution=True,
        extra={"kind": "explain"},
        keywords=(("first touch",), ("last touch",), ("open", "start"), ("finish", "close")),
    ),
    GuidedQuestion(
        "E.3",
        "channel",
        "What does 7.3x ROI mean?",
        extra={"kind": "explain"},
        keywords=(("8.30",), ("7.30",), ("revenue",)),
    ),
    GuidedQuestion(
        "E.4",
        "overview",
        "What is the difference between All Qualified Leads and Marketing-Sourced Qualified Leads?",
        label="All vs marketing-sourced qualified leads?",
        extra={"kind": "explain"},
        keywords=(
            ("1,626",),
            ("1,605",),
            ("sales found", "found themselves", "no marketing", "without a marketing", "sales-sourced"),
        ),
    ),
    GuidedQuestion(
        "E.5",
        "channel",
        "Why is a rate change shown in points?",
        label="Why is a rate shown in points?",
        extra={"kind": "explain"},
        keywords=(("points", "pts"),),
    ),
]

BY_PAGE: dict[str, list[GuidedQuestion]] = {}
for _q in QUESTIONS:
    BY_PAGE.setdefault(_q.page, []).append(_q)


def chips(page: str) -> list[str]:
    """The page's questions as the web UI lists them (typed tests left out)."""
    return [q.text for q in BY_PAGE.get(page, []) if q.in_ui]


# The web UI groups the guided questions by topic, following the three business questions in the README.
TOPICS: list[tuple[str, str, tuple[str, ...]]] = [
    ("Overall results", "Are we ahead of last year?", ("P1.1", "P1.2", "P1.5")),
    ("Credit by channel", "Which channel takes credit for leads and revenue?", ("P1.3", "P1.4", "P2.4")),
    ("Channel efficiency", "Which channels turn spend into pipeline?", ("P3.2", "P2.3", "P2.5", "P2.2")),
    ("Budget planning", "How should we reallocate the budget?", ("P2.1", "P3.1")),
    ("How to read the report", "What a figure means and how it is worked out", ("E.1", "E.2", "E.3", "E.4", "E.5")),
]


def visible(q: GuidedQuestion, live: bool) -> bool:
    """On the page: questions the current executor can answer. With the saved data (fixture, or a fallback to
    it) the questions not covered offline (campaigns, revenue credit by model, month, country) are hidden."""
    return q.in_ui and (live or q.covered_offline)


def by_topic(live: bool = True) -> list[dict]:
    """The guided questions for the web UI, grouped by topic: the short label to show and the full text to send.
    live=False (the saved data) hides the questions it can't answer."""
    qs = {q.qid: q for q in QUESTIONS + EXPLAIN_QUESTIONS}
    out = []
    for title, sub, ids in TOPICS:
        shown = [{"label": qs[i].display, "text": qs[i].text} for i in ids if visible(qs[i], live)]
        if shown:
            out.append({"title": title, "sub": sub, "questions": shown})
    return out
