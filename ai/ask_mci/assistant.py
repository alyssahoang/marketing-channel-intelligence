"""The question loop: Claude Haiku 5.5 with one strict tool, a cached system prompt and a JSON answer.

A manual tool loop (not the beta tool runner) so the app can cap the number of model calls per question,
add up tokens and cost across calls, and keep every tool call for logging and the accuracy gate.
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import anthropic

from ask_mci import config
from ask_mci.executors import Executor, ExecutorError, NotAvailable
from ask_mci.highlights import HIGHLIGHTS_SCHEMA, highlights_message
from ask_mci.prompts import ANSWER_SCHEMA, SYSTEM_TEXT, user_message
from ask_mci.tool_schema import GET_METRIC_TOOL, TOOL_NAME, ToolInputError, validate_request
from ask_mci.url_contract import ViewContext

SYSTEM = [{"type": "text", "text": SYSTEM_TEXT, "cache_control": {"type": "ephemeral"}}]
TOOLS = [GET_METRIC_TOOL]
USAGE_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


@dataclass
class ToolCall:
    tool_input: dict
    is_error: bool
    content: str  # what Claude saw
    numbers: list[float] = field(default_factory=list)
    request: dict | None = None
    dax: str | None = None


@dataclass
class Answer:
    question: str
    view: dict
    data: dict | None = None
    error: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict = field(default_factory=lambda: dict.fromkeys(USAGE_KEYS, 0))
    cost_usd: float = 0.0
    model_calls: int = 0
    stop_reason: str | None = None
    latency_s: float = 0.0
    model: str = ""
    executor: str = ""
    request_ids: list[str] = field(default_factory=list)
    mode: str = "answer"  # answer | highlights

    def to_dict(self) -> dict:
        return asdict(self)


class Assistant:
    def __init__(
        self,
        executor: Executor,
        client: anthropic.Anthropic | None = None,
        model: str | None = None,
        log: bool = True,
        max_tokens: int | None = None,
        max_question_tokens: int | None = None,
        log_dir: Path | None = None,
    ):
        self.executor = executor
        # The SDK reads ANTHROPIC_API_KEY from the environment; the key never passes through this code.
        self.client = client or anthropic.Anthropic(max_retries=2)
        self.model = model or config.load_config().model
        self.log = log
        self.log_dir = Path(log_dir) if log_dir else None  # None: config.LOG_DIR at write time
        self.max_tokens = max_tokens or config.MAX_TOKENS  # hard cap per model call
        self.max_question_tokens = max_question_tokens or config.MAX_QUESTION_TOKENS  # hard cap per question

    # -- tool ---------------------------------------------------------------------------------------
    def run_tool(self, tool_input: dict) -> ToolCall:
        try:
            req = validate_request(tool_input)
        except ToolInputError as e:
            return ToolCall(tool_input, True, f"INVALID_ARGUMENTS: {e}")
        try:
            result = self.executor.run(req)
        except NotAvailable as e:
            return ToolCall(tool_input, True, str(e), request=req.as_dict())
        except ExecutorError as e:
            return ToolCall(tool_input, True, f"QUERY_FAILED: {e}", request=req.as_dict())
        return ToolCall(tool_input, False, result.to_tool_json(), result.numbers(), req.as_dict(), result.dax)

    # -- question -----------------------------------------------------------------------------------
    def ask(self, question: str, view: ViewContext, mode: str = "answer") -> Answer:
        """mode "answer": one question, the answer JSON. mode "highlights": the Top 3 highlights for the view
        (the question is HIGHLIGHTS_QUESTION), the highlights JSON."""
        if mode not in ("answer", "highlights"):
            raise ValueError(f"unknown mode {mode!r}")
        ans = Answer(question=question, view=view.as_dict(), model=self.model, executor=self.executor.name, mode=mode)
        if mode == "highlights":
            content, schema = highlights_message(view), HIGHLIGHTS_SCHEMA
        else:
            content, schema = user_message(question, view.describe()), ANSWER_SCHEMA
        messages: list[dict] = [{"role": "user", "content": content}]
        start = time.perf_counter()
        if self._key_missing():
            # Hosted before the owner adds the key: say so plainly instead of failing inside the SDK.
            ans.error = "The Anthropic API key in ANTHROPIC_API_KEY is not set."
            if self.log:
                write_log(ans, self.log_dir)
            return ans
        try:
            for _ in range(config.MAX_TOOL_ROUNDS):
                resp = self.client.messages.create(
                    model=self.model,
                    max_tokens=self.max_tokens,
                    system=SYSTEM,
                    tools=TOOLS,
                    messages=messages,
                    cache_control={"type": "ephemeral"},  # also caches the growing tool loop
                    output_config={"effort": config.EFFORT, "format": {"type": "json_schema", "schema": schema}},
                )
                ans.model_calls += 1
                ans.stop_reason = resp.stop_reason
                if getattr(resp, "_request_id", None):
                    ans.request_ids.append(resp._request_id)
                for k in USAGE_KEYS:
                    ans.usage[k] += getattr(resp.usage, k, 0) or 0

                if resp.stop_reason == "refusal":
                    ans.error = (
                        "The assistant declined this question. Try rephrasing it as a question about the report."
                    )
                    break
                if resp.stop_reason == "max_tokens":
                    ans.error = "The answer was cut off. Try a narrower question."
                    break
                if resp.stop_reason == "tool_use" and sum(ans.usage.values()) >= self.max_question_tokens:
                    ans.error = "This question needed more reading than one answer allows. Try a narrower question."
                    break
                if resp.stop_reason == "tool_use":
                    messages.append({"role": "assistant", "content": resp.content})
                    results = []
                    for block in resp.content:
                        if block.type == "tool_use":
                            if block.name != TOOL_NAME:
                                call = ToolCall(dict(block.input), True, f"UNKNOWN_TOOL: {block.name}")
                            else:
                                call = self.run_tool(dict(block.input))
                            ans.tool_calls.append(call)
                            results.append(
                                {
                                    "type": "tool_result",
                                    "tool_use_id": block.id,
                                    "content": call.content,
                                    "is_error": call.is_error,
                                }
                            )
                    messages.append({"role": "user", "content": results})
                    continue
                text = next((b.text for b in resp.content if b.type == "text"), "")
                try:
                    ans.data = json.loads(text)
                    if mode == "highlights":
                        ans.data["highlights"] = list(ans.data.get("highlights", []))[:3]
                    else:
                        ans.data["follow_ups"] = [f for f in ans.data.get("follow_ups", []) if f.strip()][:3]
                except json.JSONDecodeError:
                    ans.error = "The answer could not be read. Please ask again."
                break
            else:
                ans.error = "The question needed too many look-ups. Try a narrower question."
        except anthropic.AuthenticationError:
            ans.error = "The Anthropic API key in ANTHROPIC_API_KEY was rejected."
        except anthropic.RateLimitError:
            ans.error = "Rate limited by the Anthropic API. Wait a minute and ask again."
        except anthropic.APIStatusError as e:
            ans.error = f"Anthropic API error {e.status_code}: {getattr(e, 'message', '')}"[:300]
        except anthropic.APIConnectionError:
            ans.error = "Could not reach the Anthropic API. Check the network connection."
        ans.latency_s = round(time.perf_counter() - start, 2)
        ans.cost_usd = config.estimate_cost(ans.usage)
        if self.log:
            write_log(ans, self.log_dir)
        return ans

    def _key_missing(self) -> bool:
        """True only for the real SDK client with neither an API key nor a token (test fakes are never 'missing')."""
        return (
            isinstance(self.client, anthropic.Anthropic)
            and not getattr(self.client, "api_key", None)
            and not getattr(self.client, "auth_token", None)
        )


def write_log(ans: Answer, log_dir: Path | None = None) -> None:
    """One JSON line per question in <log dir>/questions.jsonl: tokens, estimated cost, tool calls. No secrets.

    A folder that can't be written (a read-only file system, a full disk) loses the line, never the answer."""
    folder = Path(log_dir or config.LOG_DIR)
    entry = {
        "ts": datetime.now(UTC).isoformat(timespec="seconds"),
        "question": ans.question,
        "mode": ans.mode,
        "view": ans.view,
        "model": ans.model,
        "executor": ans.executor,
        "model_calls": ans.model_calls,
        "tool_calls": [{"input": c.tool_input, "error": c.is_error} for c in ans.tool_calls],
        "usage": ans.usage,
        "cost_usd_est": round(ans.cost_usd, 6),
        "stop_reason": ans.stop_reason,
        "error": ans.error,
        "latency_s": ans.latency_s,
        "request_ids": ans.request_ids,
    }
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / "questions.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as e:
        sys.stderr.write(f"question log: could not write ({type(e).__name__})\n")
