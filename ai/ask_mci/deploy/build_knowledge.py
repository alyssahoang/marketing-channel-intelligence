"""Build ai/ask_mci/knowledge.md, the report knowledge the assistant's explain answers draw on.

    .venv/Scripts/python ai/ask_mci/deploy/build_knowledge.py     # the repo's main venv (needs openpyxl)

Sources, all owner-approved plain-language docs:
    docs/kpi_dictionary.xlsx            KPI Dictionary sheet: what it means, how it is worked out, why it matters,
                                        better when, compared with, notes (no DAX, no values)
    docs/report_guide.md                Report Guide and KPI Guide per page: how to use and read each visual
    docs/reporting_language_standard.md the conventions and caveats sections

The text goes into the cached system prompt (prompts.py), so it must stay small: the script fails above
MAX_CHARS (about 9,000 tokens; 8,367 counted on 3 Dec). Rerun it after any change to the three docs; a test checks that knowledge.md is
newer than its sources.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
REPO = PACKAGE.parents[1]
XLSX = REPO / "docs" / "kpi_dictionary.xlsx"
GUIDE = REPO / "docs" / "report_guide.md"
STANDARD = REPO / "docs" / "reporting_language_standard.md"
OUT = PACKAGE / "knowledge.md"
MAX_CHARS = 24_000  # about 9,000 tokens: this text runs near 2.7 characters a token (counted with the API)
DEFAULT_COMPARE = "LY, LQ or LM (Compare switch)"


def _clean(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _where(page: str) -> str:
    """'1 · card; 2 · ROI' -> 'P1 card; P2 ROI' (the page names are given once, in the intro)."""
    return "; ".join(re.sub(r"^(\d)\s*·\s*", r"P\1 ", bit.strip()) for bit in _clean(page).split(";"))


MODELS = ("First Touch", "Last Touch", "Linear")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def _new_sentences(text: str, seen: set[str], limit: int = 9) -> str:
    """The first `limit` sentences of text not already written anywhere above (notes repeat each other and the
    conventions)."""
    keep: list[str] = []
    for sent in _SENTENCE.split(_clean(text)):
        key = sent.strip().rstrip(".").lower()
        if key and key not in seen and len(keep) < limit:
            seen.add(key)
            keep.append(sent.strip())
    return " ".join(keep)


def kpi_section(seen: set[str]) -> list[str]:
    import openpyxl  # the repo's main venv; the runtime never imports this script

    ws = openpyxl.load_workbook(XLSX, read_only=True, data_only=True)["KPI Dictionary"]
    rows = list(ws.iter_rows(values_only=True))
    head = next(i for i, r in enumerate(rows) if r and r[0] == "KPI")
    cols = [_clean(c) for c in rows[head]]
    out = [
        "## KPIs (KPI dictionary)",
        "",
        f"Every KPI is better when higher and compared with {DEFAULT_COMPARE}, unless its entry says otherwise.",
        "",
    ]
    groups: set[str] = set()
    for r in rows[head + 1 :]:
        d = dict(zip(cols, r, strict=False))
        name = _clean(d.get("KPI"))
        if not name or not d.get("What it means"):
            continue
        means, worked = _clean(d.get("What it means")), _clean(d.get("How it is worked out"))
        better = _clean(d.get("Better when"))
        note = _new_sentences(d.get("Notes and caveats"), seen, limit=2)
        if " · " in name:  # one entry per KPI for its three attribution models
            base, model = name.split(" · ", 1)
            if base not in groups:
                groups.add(base)
                for m in MODELS:
                    means, worked = means.replace(m, "the chosen model's"), worked.replace(m, "the chosen model's")
                out += [
                    f"### {base} ({', '.join(MODELS)})",
                    f"- Where: {_where(d.get('Page'))}",
                    f"- Means: {means}",
                    f"- Worked out: {worked}",
                ]
                if note:
                    out.append(f"- Note: {note}")
                out.append("")
            read = _new_sentences(d.get("Why it matters"), seen)
            if read:  # Attributed Revenue reads as Attributed Pipeline
                idx = next(i for i, ln in enumerate(out) if ln.startswith(f"### {base} ("))
                end = next(i for i in range(idx + 1, len(out)) if not out[i])
                out.insert(end, f"- How to read, {model}: {read}")
            continue
        read = _new_sentences(d.get("Why it matters"), seen)
        out += [
            f"### {name}",
            f"- Where: {_where(d.get('Page'))}",
            f"- Means: {means}",
            f"- Worked out: {worked}",
            f"- How to read: {read}" + ("" if better == "Higher" else f" Better when: {better}."),
        ]
        compared = _clean(d.get("Compared with"))
        if compared and compared != DEFAULT_COMPARE:  # the default is stated once, above
            out.append(f"- Compared with: {compared}")
        if note:
            out.append(f"- Note: {note}")
        out.append("")
    return out


def guide_section() -> list[str]:
    """Each page's Report Guide (intended use and how-to per visual) and the KPI Guide's chart logic. Left out:
    the KPI Guide tables (they repeat the dictionary), the Filters how-to, data notes, build and mock-up notes."""
    out = ["## How to read each page (Report Guide and KPI Guide)", ""]
    for line in GUIDE.read_text(encoding="utf-8").splitlines():
        s = line.rstrip()
        if s.startswith(("# ", "Owner, ", "**Power BI build:**", "**Data notes.**", "1. **Filters.**", "|")):
            continue
        if s.startswith("## "):
            out.append(f"### {s[3:]}")
            continue
        if s.startswith("### "):
            out.append(f"#### {s[4:]}")
            continue
        if s or (out and out[-1]):
            out.append(s)
    return out


def conventions_section() -> list[str]:
    text = STANDARD.read_text(encoding="utf-8")
    keep = ("## Direction of each metric", "## Conventions stated once", "## Caveats where they affect a decision")
    out = ["## Conventions (reporting language standard)", ""]
    for block in re.split(r"(?m)^(?=## )", text):
        if block.startswith(keep):
            lines = block.strip().splitlines()
            out.append("### " + lines[0][3:])
            out += [ln for ln in lines[1:] if ln.strip() and not ln.startswith("Put each caveat")]
            out.append("")
    return out


def build() -> str:
    lines = [
        "# Report knowledge",
        "",
        "Generated by deploy/build_knowledge.py from docs/kpi_dictionary.xlsx, docs/report_guide.md and "
        "docs/reporting_language_standard.md. Do not edit; rerun the script.",
        "",
        "Pages: P1 Overview Performance, P2 Channel & Campaign Analysis, P3 Investment Projection.",
        "",
    ]
    conventions = conventions_section()
    seen: set[str] = set()
    _new_sentences(" ".join(conventions), seen)
    lines += conventions + kpi_section(seen) + guide_section()
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"
    return text


def main() -> int:
    text = build()
    if len(text) > MAX_CHARS:
        print(f"knowledge.md would be {len(text):,} characters, above {MAX_CHARS:,} (about 9,000 tokens)")
        return 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"{OUT}: {len(text):,} characters, about {len(text) * 10 // 27:,} tokens")
    return 0


if __name__ == "__main__":
    sys.exit(main())
