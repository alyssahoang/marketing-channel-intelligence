"""Find numbers in an answer and match them against expected figures (used by eval_gate.py and tests)."""

from __future__ import annotations

import re
from dataclasses import dataclass

NUM_RE = re.compile(
    r"(?<![\w.])(?P<sign>[+\-−–])?\s?(?P<dollar>\$)?(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<dec>\d+))?"
    r"(?:\s?(?P<scale>million|billion|thousand|bn|k|K|M|B)(?![A-Za-z]))?(?P<suffix>\s?%|x(?![A-Za-z])|\s?pts|\s?pp|\s?points)?"
)
SCALES = {"k": 1e3, "K": 1e3, "thousand": 1e3, "M": 1e6, "million": 1e6, "B": 1e9, "bn": 1e9, "billion": 1e9}


@dataclass(frozen=True)
class Number:
    text: str
    value: float  # unsigned, scaled
    precision: float  # half a unit of the last digit written, after scaling
    scaled: bool
    money: bool
    suffix: str


def find_numbers(text: str) -> list[Number]:
    out = []
    for m in NUM_RE.finditer(text or ""):
        digits = m.group("int").replace(",", "")
        dec = m.group("dec") or ""
        scale = SCALES.get(m.group("scale") or "", 1.0)
        value = float(f"{digits}.{dec}" if dec else digits) * scale
        precision = 0.5 * (10 ** -len(dec)) * scale
        out.append(
            Number(
                m.group(0).strip(),
                value,
                precision,
                scale != 1.0,
                bool(m.group("dollar")),
                (m.group("suffix") or "").strip(),
            )
        )
    return out


def is_year(n: Number) -> bool:
    return not n.money and not n.suffix and not n.scaled and 2023 <= n.value <= 2027 and n.value == int(n.value)


def match(expected: float, tolerance: float, numbers: list[Number]) -> tuple[str, Number | None]:
    """'strict' when a number is within the recon tolerance; 'rounded' when only within the precision the
    answer wrote it at (for example $41.6M); 'missing' otherwise. Signs are ignored (changes read as words)."""
    target = abs(expected)
    for n in numbers:
        if abs(n.value - target) <= tolerance + 1e-9:
            return "strict", n
    for n in numbers:
        if abs(n.value - target) <= max(tolerance, n.precision) + 1e-9:
            return "rounded", n
    return "missing", None


def traced(n: Number, known: list[float]) -> bool:
    """True when the number equals a figure the tool returned, at the precision the answer wrote it."""
    tol = max(n.precision, 1e-6)
    return any(abs(n.value - abs(k)) <= tol + 1e-9 for k in known)


# -- explain answers (B8u) ----------------------------------------------------------------------------------
EXPLAIN_SECTIONS = ("what_it_means", "how_worked_out", "how_to_read", "where_in_report")
_DIRECTION_WORDS = re.compile(r"\b(higher|lower|neither|more|less|cheaper|better|worse)\b", re.I)
_PAGE_WORDS = re.compile(
    r"\b(page\s*[123]|p[123]|overview performance|channel & campaign|channel and campaign|"
    r"investment projection)\b",
    re.I,
)


def _small_count(n: Number) -> bool:
    """Small whole numbers ("3 models", "Page 2", "8 channels") are words, not figures."""
    return not n.money and not n.suffix and not n.scaled and n.value <= 12 and n.value == int(n.value)


def explain_text(data: dict | None) -> str:
    d = data or {}
    ex = d.get("explain") or {}
    return " ".join(
        [str(d.get(k) or "") for k in ("key_figure", "headline", "meaning", "next_step")]
        + [str(ex.get(k) or "") for k in EXPLAIN_SECTIONS + ("todays_figure",)]
    )


def check_explain(
    data: dict | None, tool_numbers: list[float], knowledge: list[float] | tuple[float, ...]
) -> list[tuple[str, bool, str]]:
    """The accuracy gate's checks for one explain answer: (name, ok, detail). Numbers may come from the report
    knowledge text or a tool result; today's figure only from a tool result."""
    d = data or {}
    ex = d.get("explain") or {}
    checks: list[tuple[str, bool, str]] = [("kind is explain", d.get("kind") == "explain", str(d.get("kind")))]
    empty = [k for k in EXPLAIN_SECTIONS if not str(ex.get(k) or "").strip()]
    checks.append(("four sections filled", not empty, ", ".join(empty)))
    checks.append(
        (
            "how to read names a direction",
            bool(_DIRECTION_WORDS.search(str(ex.get("how_to_read") or ""))),
            str(ex.get("how_to_read") or "")[:80],
        )
    )
    checks.append(
        (
            "where names a page",
            bool(_PAGE_WORDS.search(str(ex.get("where_in_report") or ""))),
            str(ex.get("where_in_report") or "")[:80],
        )
    )
    allowed = list(tool_numbers) + list(knowledge)
    body = explain_text({**d, "explain": {**ex, "todays_figure": ""}, "key_figure": ""})
    untraced = [n.text for n in find_numbers(body) if not is_year(n) and not _small_count(n) and not traced(n, allowed)]
    checks.append(("numbers from the knowledge text or a tool result", not untraced, ", ".join(untraced)))
    today = " ".join(str(x or "") for x in (ex.get("todays_figure"), d.get("key_figure")))
    today_bad = [
        n.text for n in find_numbers(today) if not is_year(n) and not _small_count(n) and not traced(n, tool_numbers)
    ]
    checks.append(("today's figure from a get_metric result", not today_bad, ", ".join(today_bad)))
    return checks
