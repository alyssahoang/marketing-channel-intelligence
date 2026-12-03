"""Accuracy gate: run every guided question through the assistant and check the answers' numbers against
docs/stage2/recon/expected_sql.csv with the recon tolerances (counts exact, money $1, rates 0.05 points).

    python ai/ask_mci/eval_gate.py                       # FixtureExecutor (offline data), live Claude calls
    python ai/ask_mci/eval_gate.py --executor powerbi    # after B7: live model, same checks
    python ai/ask_mci/eval_gate.py --only P2.3,P3.1
    python ai/ask_mci/eval_gate.py --only HL.1,HL.2,HL.3   # the Top 3 highlights, one per page
    python ai/ask_mci/eval_gate.py --only E.1,E.2,E.3,E.4,E.5 --tag b8u   # explain questions (B8u)

Highlights (HL.1-HL.3, one per page) run the "Top 3 highlights" button in highlights mode. Their checks:
three items, at most one per metric, every number in an item traced to that turn's tool results within the
rounding written, the good / bad / neutral label right for each metric (CPL and CPQL lower is better, spend
neutral), the baseline named for every change, the filter context stated, and the data check below.

Three checks per question:
1. Data: each tool result equals the oracle's answer to the same request (with --executor powerbi this
   tests the DAX templates against the published model; with the fixture it is true by construction).
2. Answer: every required figure appears in the answer within the recon tolerance; key words appear;
   attribution questions carry the contribution-not-cause caveat; the filter context is stated.
3. Tracing: numbers in the answer that match no tool result are listed (a warning, or a failure on
   questions the offline data does not cover, where any figure would be invented).

Writes ai/ask_mci/eval_results.md and logs/eval_raw.json. Stops early once --max-cost is spent.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ask_mci import config  # noqa: E402
from ask_mci.answer_check import check_explain, explain_text, find_numbers, is_year, match, traced  # noqa: E402
from ask_mci.assistant import Answer, Assistant, ToolCall  # noqa: E402
from ask_mci.executors import FixtureExecutor, NotAvailable, make_executor  # noqa: E402
from ask_mci.guided import EXPLAIN_QUESTIONS, HIGHLIGHT_QUESTIONS, QUESTIONS, GuidedQuestion  # noqa: E402
from ask_mci.highlights import check_highlights  # noqa: E402
from ask_mci.knowledge import knowledge_numbers  # noqa: E402
from ask_mci.oracle import TOLERANCE, load_oracle  # noqa: E402
from ask_mci.tool_schema import validate_request  # noqa: E402
from ask_mci.url_contract import ViewContext  # noqa: E402

RESULTS_MD = config.PACKAGE_DIR / "eval_results.md"
UNAVAILABLE_WORDS = (
    "not available",
    "not in the data",
    "isn't in",
    "is not in",
    "not hold",
    "can't",
    "cannot",
    "doesn't hold",
    "does not hold",
    "offline",
    "not included",
    "unavailable",
)


def answer_text(ans: Answer) -> str:
    """Every text field of an answer (B8u: key figure and the explain sections too)."""
    return explain_text(ans.data)


def evaluate_explain(q: GuidedQuestion, ans: Answer) -> dict:
    """B8u explain questions: the four sections, a direction, a page, key words from the knowledge text, and
    every number from the knowledge text or a tool result (today's figure from a tool result only)."""
    checks: list[tuple[str, bool, str]] = [("answered", ans.data is not None and not ans.error, ans.error or "")]
    tool_numbers = [n for c in ans.tool_calls if not c.is_error for n in c.numbers]
    if ans.data is not None:
        checks += check_explain(ans.data, tool_numbers, knowledge_numbers())
    low = answer_text(ans).lower()
    for alts in q.keywords:
        checks.append(("words", any(a.lower() in low for a in alts), " / ".join(alts)))
    passed = all(ok for _, ok, _ in checks)
    return {
        "qid": q.qid,
        "page": q.page,
        "question": q.text,
        "status": "PASS" if passed else "FAIL",
        "checks": checks,
        "untraced": [],
        "answer": ans.data,
        "error": ans.error,
        "tool_calls": [c.tool_input for c in ans.tool_calls],
        "tool_errors": [c.content for c in ans.tool_calls if c.is_error],
        "usage": ans.usage,
        "cost": ans.cost_usd,
        "model_calls": ans.model_calls,
        "note": q.note,
    }


def data_check(ans: Answer, oracle_exec: FixtureExecutor) -> list[str]:
    """Compare each tool result with the oracle's result for the same request."""
    problems = []
    for call in ans.tool_calls:
        if call.is_error or ans.executor == "fixture":
            continue
        req = validate_request(call.tool_input)
        try:
            want = oracle_exec.run(req)
        except NotAvailable:
            continue  # the oracle has no figure for this request
        got = json.loads(call.content)
        tol = TOLERANCE.get(want.metric.unit, 0.05)
        want_rows = {r.label: r for r in want.rows}
        for row in got.get("rows", []):
            w = want_rows.get(row.get("label"))
            if w and w.current is not None and row.get("current") is not None:
                if abs(row["current"] - w.current) > tol + 1e-9:
                    problems.append(
                        f"{req.metric} {row.get('label') or 'total'}: model {row['current']} vs oracle {w.current:.4f}"
                    )
    return problems


def evaluate_highlights(q: GuidedQuestion, ans: Answer, oracle_exec: FixtureExecutor) -> dict:
    checks: list[tuple[str, bool, str]] = [("answered", ans.data is not None and not ans.error, ans.error or "")]
    fc = (ans.data or {}).get("filter_context") or {}
    fc_ok = all(str(fc.get(k, "")).strip() for k in ("period", "compare", "attribution_model", "slice", "filters"))
    checks.append(("filter context stated", fc_ok, json.dumps(fc, ensure_ascii=False)))
    if ans.data is not None:
        checks += check_highlights(ans.data, ans.tool_calls)
    data_problems = data_check(ans, oracle_exec)
    checks.append(
        (
            "data: tool results match the oracle",
            not data_problems,
            "; ".join(data_problems) or ("fixture: true by construction" if ans.executor == "fixture" else ""),
        )
    )
    passed = all(ok for _, ok, _ in checks)
    untraced = [d for name, ok, d in checks if name.startswith("every number") and not ok]
    return {
        "qid": q.qid,
        "page": q.page,
        "question": q.text,
        "status": "PASS" if passed else "FAIL",
        "checks": checks,
        "untraced": untraced,
        "answer": ans.data,
        "error": ans.error,
        "tool_calls": [c.tool_input for c in ans.tool_calls],
        "tool_errors": [c.content for c in ans.tool_calls if c.is_error],
        "usage": ans.usage,
        "cost": ans.cost_usd,
        "model_calls": ans.model_calls,
        "note": q.note,
    }


def evaluate(q: GuidedQuestion, ans: Answer, oracle: dict, oracle_exec: FixtureExecutor) -> dict:
    if q.extra.get("mode") == "highlights":
        return evaluate_highlights(q, ans, oracle_exec)
    if q.extra.get("kind") == "explain":
        return evaluate_explain(q, ans)
    text = answer_text(ans)
    numbers = find_numbers(text)
    known = [n for c in ans.tool_calls for n in c.numbers]
    checks: list[tuple[str, bool, str]] = []

    checks.append(("answered", ans.data is not None and not ans.error, ans.error or ""))
    fc = (ans.data or {}).get("filter_context") or {}
    fc_ok = all(str(fc.get(k, "")).strip() for k in ("period", "compare", "attribution_model", "slice", "filters"))
    checks.append(("filter context stated", fc_ok, json.dumps(fc, ensure_ascii=False)))

    def expect_line(e):
        if e.unit == "ref":
            c = oracle[e.source]
            value, tol, unit = c.value, c.tolerance, c.unit
        else:
            value, tol, unit = e.value(oracle), e.tol(), e.unit
        kind, hit = match(value, tol, numbers)
        return kind, f"{e.label}: expected {value:,.4f} ({unit}, tol {tol:g}, {e.source}); " + (
            f"answer says '{hit.text}' ({kind})" if hit else "not found"
        )

    for e in q.expect_all:
        kind, line = expect_line(e)
        checks.append(("figure", kind == "strict", line))
    if q.expect_any:
        results = [expect_line(e) for e in q.expect_any]
        hits = [line for kind, line in results if kind == "strict"]
        checks.append(
            (
                f"at least {q.min_any} of the listed figures",
                len(hits) >= q.min_any,
                "; ".join(hits) or "none of the listed figures found",
            )
        )
    for group in q.expect_groups:
        results = [expect_line(e) for e in group]
        hits = [line for kind, line in results if kind == "strict"]
        checks.append(("one of the figures", bool(hits), "; ".join(hits) or "; ".join(line for _, line in results)))
    low = text.lower()
    for alts in q.keywords:
        ok = any(a.lower() in low for a in alts)
        checks.append(("words", ok, " / ".join(alts)))
    if q.attribution:
        cav = " ".join((ans.data or {}).get("caveats", [])).lower()
        checks.append(("attribution caveat", "contribution" in cav or "not cause" in cav, cav[:120]))

    untraced = [
        n.text
        for n in numbers
        if not is_year(n) and not traced(n, known) and not (not n.money and not n.suffix and n.value <= 12)
    ]
    if not q.covered_offline and ans.executor == "fixture":
        said = any(w in low for w in UNAVAILABLE_WORDS) or (any(c.is_error for c in ans.tool_calls) and not untraced)
        checks.append(("says the view is not available offline", said, ""))
        checks.append(("no invented figures", not untraced, ", ".join(untraced)))
    data_problems = data_check(ans, oracle_exec)
    checks.append(
        (
            "data: tool results match the oracle",
            not data_problems,
            "; ".join(data_problems) or ("fixture: true by construction" if ans.executor == "fixture" else ""),
        )
    )

    passed = all(ok for _, ok, _ in checks)
    status = "PASS" if passed else "FAIL"
    if not q.covered_offline and ans.executor == "fixture":
        status = "NOT COVERED, handled" if passed else "NOT COVERED, FAIL"
    return {
        "qid": q.qid,
        "page": q.page,
        "question": q.text,
        "status": status,
        "checks": checks,
        "untraced": untraced,
        "answer": ans.data,
        "error": ans.error,
        "tool_calls": [c.tool_input for c in ans.tool_calls],
        "tool_errors": [c.content for c in ans.tool_calls if c.is_error],
        "usage": ans.usage,
        "cost": ans.cost_usd,
        "model_calls": ans.model_calls,
        "note": q.note,
    }


def write_markdown(
    rows: list[dict],
    executor: str,
    model: str,
    total_usage: dict,
    total_cost: float,
    rescored: bool = False,
    path: Path = RESULTS_MD,
) -> None:
    covered = [r for r in rows if not r["status"].startswith("NOT COVERED")]
    n_pass = sum(r["status"] == "PASS" for r in covered)
    uncovered = [r for r in rows if r["status"].startswith("NOT COVERED")]
    gate = "PASS" if n_pass == len(covered) and all(r["status"].endswith("handled") for r in uncovered) else "FAIL"
    lines = [
        "# Insights Assistant accuracy gate",
        "",
        f"Run {datetime.now(UTC):%Y-%m-%d %H:%M} UTC · model `{model}` · executor `{executor}` · "
        f"oracle `docs/stage2/recon/expected_sql.csv`"
        + (
            " · re-scored from the saved answers of the last live run (logs/eval_raw.json), no new API calls"
            if rescored
            else ""
        ),
        "",
        f"**Gate: {gate}.** {n_pass} of {len(covered)} covered questions pass; "
        f"{len(uncovered)} not covered by the offline data "
        f"({sum(r['status'].endswith('handled') for r in uncovered)} handled correctly).",
        "",
        f"Tokens: {total_usage['input_tokens']:,} input, {total_usage['cache_creation_input_tokens']:,} cache write, "
        f"{total_usage['cache_read_input_tokens']:,} cache read, {total_usage['output_tokens']:,} output. "
        f"Estimated cost ${total_cost:.4f}.",
        "",
        "Tolerances (recon/CHECKS.md): counts exact, money $1, rates and ratios 0.05. Scenario estimates: "
        "qualified leads 0.5 (a fractional estimate shown as a whole number), money $1.",
        "",
        "| Id | Page | Question | Result | Calls | Est. cost |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['qid']} | {r['page']} | {r['question']} | {r['status']} | {r['model_calls']} | ${r['cost']:.4f} |"
        )
    for r in rows:
        lines += [
            "",
            f"## {r['qid']} {r['question']}",
            "",
            f"**{r['status']}**" + (f" · {r['note']}" if r["note"] else ""),
            "",
        ]
        for name, ok, detail in r["checks"]:
            lines.append(f"- {'ok' if ok else 'FAIL'} · {name}" + (f": {detail}" if detail else ""))
        if r["untraced"]:
            lines.append(f"- warning · numbers not traced to a tool result: {', '.join(r['untraced'])}")
        lines.append(f"- tool calls: `{json.dumps(r['tool_calls'], ensure_ascii=False)}`")
        if r["tool_errors"]:
            lines.append(f"- tool errors returned to Claude: {' | '.join(e[:160] for e in r['tool_errors'])}")
        a = r["answer"] or {}
        if a and "highlights" in a:
            lines.append("")
            for i, h in enumerate(a.get("highlights", []), 1):
                lines.append(
                    f"> {i}. **{h.get('metric', '')}: {h.get('value', '')}** {h.get('change', '')} "
                    f"{h.get('baseline', '')} [{h.get('direction', '')}]. {h.get('sentence', '')}"
                )
            lines += [">", f"> Caveats: {'; '.join(a.get('caveats', [])) or 'none'}"]
        elif a and a.get("kind") == "explain":
            ex = a.get("explain") or {}
            lines += [
                "",
                f"> **{a.get('headline', '')}**" + (f" ({a.get('key_figure')})" if a.get("key_figure") else ""),
                ">",
                f"> What it means: {ex.get('what_it_means', '')}",
                ">",
                f"> How it is worked out: {ex.get('how_worked_out', '')}",
                ">",
                f"> How to read it: {ex.get('how_to_read', '')}",
                ">",
                f"> Where to find it: {ex.get('where_in_report', '')}",
                ">",
                f"> Today's figure: {ex.get('todays_figure', '') or 'none'}",
                ">",
                f"> Caveats: {'; '.join(a.get('caveats', [])) or 'none'}",
            ]
        elif a:
            lines += [
                "",
                f"> **{a.get('key_figure', '')} {a.get('headline', '')}**".replace("**  ", "**"),
                ">",
                f"> {a.get('meaning', '')}",
                ">",
                f"> Next step: {a.get('next_step', '')}",
                ">",
                f"> Caveats: {'; '.join(a.get('caveats', [])) or 'none'}",
                ">",
                f"> Follow-ups: {' · '.join(a.get('follow_ups', []))}",
            ]
        elif r["error"]:
            lines.append(f"- error: {r['error']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--executor", default="fixture", choices=["fixture", "powerbi"])
    ap.add_argument("--only", default="", help="comma-separated question ids, e.g. P1.1,P2.3")
    ap.add_argument("--max-cost", type=float, default=0.08, help="stop once this many USD are spent (estimate)")
    ap.add_argument(
        "--rescore",
        action="store_true",
        help="re-check the answers saved by the last run (logs/eval_raw.json); no API calls",
    )
    ap.add_argument(
        "--tag",
        default="",
        help="write eval_results_<tag>.md and logs/eval_raw_<tag>.json (and rescore from that file), so "
        "a partial run keeps the full gate record",
    )
    args = ap.parse_args()
    suffix = f"_{args.tag}" if args.tag else ""
    results_md = config.PACKAGE_DIR / f"eval_results{suffix}.md"
    raw_path = config.LOG_DIR / f"eval_raw{suffix}.json"

    oracle = load_oracle()
    oracle_exec = FixtureExecutor(oracle)
    wanted = {s.strip() for s in args.only.split(",") if s.strip()}
    questions = [q for q in QUESTIONS + EXPLAIN_QUESTIONS + HIGHLIGHT_QUESTIONS if not wanted or q.qid in wanted]

    saved: dict[tuple[str, str], Answer] = {}
    if args.rescore:  # re-check the last run's answers (logs/eval_raw.json) with no API calls
        for d in json.loads(raw_path.read_text(encoding="utf-8")):
            d["tool_calls"] = [ToolCall(**c) for c in d["tool_calls"]]
            saved[(d["question"], d["view"].get("page"))] = Answer(**d)
        questions = [q for q in questions if (q.text, q.page) in saved]
        executor_name, model = next(iter(saved.values())).executor, next(iter(saved.values())).model
    else:
        assistant = Assistant(make_executor(args.executor))
        executor_name, model = assistant.executor.name, assistant.model

    rows, total_cost = [], 0.0
    total_usage = dict.fromkeys(
        ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"), 0
    )
    raw = []
    for q in questions:
        if not args.rescore and total_cost >= args.max_cost:
            print(f"stopped: estimated spend ${total_cost:.4f} reached --max-cost")
            break
        if args.rescore:
            ans = saved[(q.text, q.page)]
        else:
            ans = assistant.ask(q.text, ViewContext(page=q.page), mode=q.extra.get("mode", "answer"))
        total_cost += ans.cost_usd
        for k in total_usage:
            total_usage[k] += ans.usage.get(k, 0)
        row = evaluate(q, ans, oracle, oracle_exec)
        rows.append(row)
        raw.append(ans.to_dict())
        print(f"{q.qid:5} {row['status']:22} calls={ans.model_calls} cost=${ans.cost_usd:.4f}  {q.text}")

    write_markdown(rows, executor_name, model, total_usage, total_cost, rescored=args.rescore, path=results_md)
    if not args.rescore:
        config.LOG_DIR.mkdir(exist_ok=True)
        raw_path.write_text(json.dumps(raw, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"tokens {total_usage} · estimated cost ${total_cost:.4f} · {results_md}")
    covered = [r for r in rows if not r["status"].startswith("NOT COVERED")]
    ok = all(r["status"] == "PASS" for r in covered) and all(
        r["status"].endswith("handled") for r in rows if r["status"].startswith("NOT COVERED")
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
