"""Settings from environment variables, then an optional local JSON file (gitignored).

The Anthropic API key is read by the SDK from ANTHROPIC_API_KEY only; it is never read from or written
to any file here, and never logged or printed. The Power BI token is fetched at run time (executors.py).
The access code (ASK_MCI_ACCESS_CODE) is read from the environment only and is never printed.

Two modes:
- local (default): binds 127.0.0.1:8765, no visitor limits, executor `fixture` unless set.
- hosted (ASK_MCI_HOSTED=true, set by deploy/deploy_azure.ps1): binds 0.0.0.0 on $PORT (8000 if unset),
  turns the guardrails on, falls back to the saved data if Power BI is not reachable, adds HSTS.

Platform (ASK_MCI_PLATFORM, or the `platform` argument): `local`, `azure` or `vercel`. The Vercel entry
(vercel/api/index.py) passes `vercel`, which makes the app hosted by default, keeps the question log and the
daily usage file in /tmp/ask_mci (the only writable folder in a Vercel Function, wiped with the instance) and
gets a Power BI token with a service principal's client secret (no managed identity on Vercel).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
LOCAL_CONFIG = PACKAGE_DIR / "ask_mci.local.json"  # gitignored; dataset and workspace ids, never secrets
# Question log and guardrail usage files. Hosted on App Service this is /home/LogFiles/ask_mci (persistent).
LOG_DIR = Path(os.environ.get("ASK_MCI_LOG_DIR") or PACKAGE_DIR / "logs")  # gitignored

MODEL = "claude-haiku-5-5"  # owner's choice for cost (STATUS PM decision 11)
EFFORT = "medium"  # Haiku 5.5 default, set explicitly
MAX_TOKENS = 8000  # hard cap per model call (max_tokens); short answers, thinking included
MAX_TOOL_ROUNDS = 4  # hard cap on model calls per question: rounds with tool calls + the final answer
MAX_QUESTION_TOKENS = 60_000  # hard cap on all tokens of one question (a question uses about 15,000)
HOSTED_PORT = 8000  # App Service forwards to this port (WEBSITES_PORT) when PORT is not set
PLATFORMS = ("local", "azure", "vercel")
VERCEL_LOG_DIR = Path("/tmp/ask_mci")  # a Vercel Function can write only to /tmp, per instance
PBI_AUTHS = ("az", "identity", "client_secret")

# Claude Haiku 5.5 list prices, USD per million tokens, prompts up to 100K tokens (claude-api skill, Nov 2026).
# Cache writes (5-minute TTL) bill at 1.25x input, cache reads at 0.1x input.
PRICE_INPUT = 0.10
PRICE_OUTPUT = 0.50
PRICE_CACHE_WRITE = PRICE_INPUT * 1.25
PRICE_CACHE_READ = PRICE_INPUT * 0.10

SECRET_KEYS = {
    "api_key",
    "anthropic_api_key",
    "token",
    "access_token",
    "client_secret",
    "password",
    "access_code",
    "azure_client_secret",
}
TRUE = {"1", "true", "yes", "on"}
FALSE = {"0", "false", "no", "off"}


@dataclass(frozen=True)
class Config:
    executor: str = "fixture"  # fixture | powerbi
    dataset_id: str = ""
    workspace_id: str = ""
    host: str = "127.0.0.1"
    port: int = 8765
    model: str = MODEL
    hosted: bool = False
    # What to do when the powerbi executor cannot run: "fixture" (saved data, with a banner) or "none" (fail).
    fallback: str = "none"
    probe: bool = False  # run a one-row DAX query at start-up to confirm Power BI access
    # az (owner's az login) | identity (azure-identity: managed identity or app settings) |
    # client_secret (service principal from AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET; Vercel)
    pbi_auth: str = "az"
    platform: str = "local"  # local | azure | vercel
    guardrails: bool = False  # visitor limits and the daily caps below
    rate_per_ip_hour: int = 20
    daily_questions: int = 300
    daily_spend_usd: float = 1.00
    max_question_chars: int = 500
    max_tokens: int = MAX_TOKENS
    max_question_tokens: int = MAX_QUESTION_TOKENS
    access_code: str = field(default="", repr=False)  # environment only; never printed
    log_dir: Path = LOG_DIR


def _flag(value: str | bool | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    v = str(value).strip().lower()
    if v in TRUE:
        return True
    if v in FALSE:
        return False
    raise ValueError(f"expected true or false, got {value!r}")


def load_config(platform: str | None = None) -> Config:
    data: dict = {}
    if LOCAL_CONFIG.exists():
        data = json.loads(LOCAL_CONFIG.read_text(encoding="utf-8"))
        leaked = SECRET_KEYS & {k.lower() for k in data}
        if leaked:
            raise ValueError(f"{LOCAL_CONFIG.name} must not hold secrets ({sorted(leaked)}); use environment variables")
    env = os.environ

    def get(name: str, key: str, default):
        val = env.get(name)
        return val if val not in (None, "") else data.get(key, default)

    platform = str(platform or env.get("ASK_MCI_PLATFORM") or "local").strip().lower()
    if platform not in PLATFORMS:
        raise ValueError(f"ASK_MCI_PLATFORM must be one of {', '.join(PLATFORMS)}, not {platform!r}")
    vercel = platform == "vercel"
    hosted = _flag(get("ASK_MCI_HOSTED", "hosted", None), vercel)
    if hosted:
        # App Service and Container Apps pass the port in PORT; listen on every interface in the container.
        host = env.get("ASK_MCI_HOST") or "0.0.0.0"
        port = int(env.get("PORT") or env.get("ASK_MCI_PORT") or HOSTED_PORT)
    else:
        host = get("ASK_MCI_HOST", "host", "127.0.0.1")
        port = int(get("ASK_MCI_PORT", "port", 8765))
    fallback = str(get("ASK_MCI_FALLBACK", "fallback", "fixture" if hosted else "none")).lower()
    if fallback not in ("fixture", "none"):
        raise ValueError(f"ASK_MCI_FALLBACK must be fixture or none, not {fallback!r}")
    default_auth = "client_secret" if vercel else "identity" if hosted else "az"
    pbi_auth = str(get("ASK_MCI_PBI_AUTH", "pbi_auth", default_auth)).lower()
    if pbi_auth not in PBI_AUTHS:
        raise ValueError(f"ASK_MCI_PBI_AUTH must be one of {', '.join(PBI_AUTHS)}, not {pbi_auth!r}")
    return Config(
        executor=str(get("ASK_MCI_EXECUTOR", "executor", "fixture")).lower(),
        dataset_id=get("ASK_MCI_DATASET_ID", "dataset_id", ""),
        workspace_id=get("ASK_MCI_WORKSPACE_ID", "workspace_id", ""),
        host=host,
        port=port,
        model=get("ASK_MCI_MODEL", "model", MODEL),
        hosted=hosted,
        fallback=fallback,
        probe=_flag(get("ASK_MCI_PROBE", "probe", None), hosted),
        pbi_auth=pbi_auth,
        platform=platform,
        guardrails=_flag(get("ASK_MCI_GUARDRAILS", "guardrails", None), hosted),
        rate_per_ip_hour=int(get("ASK_MCI_RATE_PER_IP_HOUR", "rate_per_ip_hour", 20)),
        daily_questions=int(get("ASK_MCI_DAILY_QUESTIONS", "daily_questions", 300)),
        daily_spend_usd=float(get("ASK_MCI_DAILY_SPEND_USD", "daily_spend_usd", 1.00)),
        max_question_chars=int(get("ASK_MCI_MAX_QUESTION_CHARS", "max_question_chars", 500)),
        max_tokens=int(get("ASK_MCI_MAX_TOKENS", "max_tokens", MAX_TOKENS)),
        max_question_tokens=int(get("ASK_MCI_MAX_QUESTION_TOKENS", "max_question_tokens", MAX_QUESTION_TOKENS)),
        access_code=env.get("ASK_MCI_ACCESS_CODE", "").strip(),  # environment only, like the API key
        log_dir=Path(env.get("ASK_MCI_LOG_DIR") or (VERCEL_LOG_DIR if vercel else LOG_DIR)),
    )


def estimate_cost(usage: dict) -> float:
    """Estimated USD for summed usage counters."""
    return (
        usage.get("input_tokens", 0) * PRICE_INPUT
        + usage.get("cache_creation_input_tokens", 0) * PRICE_CACHE_WRITE
        + usage.get("cache_read_input_tokens", 0) * PRICE_CACHE_READ
        + usage.get("output_tokens", 0) * PRICE_OUTPUT
    ) / 1_000_000
