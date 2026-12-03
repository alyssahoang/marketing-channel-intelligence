"""Vercel entry point for the Insights Assistant (Python runtime, one function).

vercel.json rewrites every path to this function, and Vercel's Python runtime serves the class named `handler`
(a BaseHTTPRequestHandler subclass) with the request's original path. So the routes are the local app's own:

GET  /            the assistant page for the view in the query string (/k/<code>/ when an access code is set)
GET  /health      {"status": "ok", ...}
POST /api/ask     a question, or {"mode": "highlights", ...}; the reply carries the answer only, never cost or usage

Configuration comes from the environment (Project > Settings > Environment Variables); platform `vercel`
makes the app hosted by default: visitor limits and daily caps per instance, logs in /tmp/ask_mci, answers from
the saved report data (`data/expected_sql.csv`) unless ASK_MCI_EXECUTOR=powerbi. The Anthropic key is read by
the SDK from ANTHROPIC_API_KEY; without it the page and /health work and questions get a plain message.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # the deploy folder: api/, ask_mci/, data/
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

import ask_mci.app as web  # noqa: E402
from ask_mci.config import load_config  # noqa: E402

web.configure_handler(load_config(platform="vercel"))


class handler(web.Handler):  # noqa: N801  the name Vercel's Python runtime looks for
    """The local app's handler, unchanged: routes, security headers, guardrails and the fallback banner."""
