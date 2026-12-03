"""Live smoke test: up to three questions against Claude Haiku 5.5 on the FixtureExecutor.

    python ai/ask_mci/smoke_test.py

Skips (exit 0) when ANTHROPIC_API_KEY is not set. Prints each answer, tokens and estimated cost.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ask_mci.assistant import Assistant  # noqa: E402
from ask_mci.executors import FixtureExecutor  # noqa: E402
from ask_mci.url_contract import parse_view  # noqa: E402

QUESTIONS = [  # at most three: one per page
    ("page=overview&year=2026&compare=YoY", "Which channel brings the most qualified leads?"),
    ("page=channel&year=2026&compare=YoY&filters=model%3ALinear", "Why is cost per qualified lead up?"),
    ("page=projection&year=2026", "What happens if I move 10% from Display to Webinars?"),
]


def main() -> int:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set: live smoke test skipped.")
        return 0
    assistant = Assistant(FixtureExecutor())
    total = 0.0
    for qs, question in QUESTIONS[:3]:
        ans = assistant.ask(question, parse_view(qs))
        total += ans.cost_usd
        print(f"\n## {question}  [{qs}]")
        print(f"tool calls: {json.dumps([c.tool_input for c in ans.tool_calls])}")
        print(json.dumps(ans.data, indent=1, ensure_ascii=False) if ans.data else f"ERROR: {ans.error}")
        print(f"usage {ans.usage} · calls {ans.model_calls} · est. ${ans.cost_usd:.5f} · {ans.latency_s}s")
    print(f"\nTotal estimated cost ${total:.5f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
