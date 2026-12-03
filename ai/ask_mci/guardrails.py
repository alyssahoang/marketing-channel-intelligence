"""Visitor limits for a public URL: a per-visitor hourly limit, a daily question cap and a daily spend cap.

The daily counters (questions asked, estimated USD) persist in <log_dir>/usage-<UTC date>.json, so a restart
on App Service does not reset them. The per-visitor counter is in memory only and keys on the client IP; no
IP address is written to disk or to the question log.

Serverless (Vercel): each function instance keeps its own counters, in memory and in /tmp, and loses them when
the instance is recycled; several instances can run at once. The limits then hold per instance only, and the
hard cost cap is the spend limit on the Anthropic workspace that owns the key. A folder that can't be written
or read never blocks an answer: the counters carry on in memory.

Every refusal message is plain language: it says what happened and when the assistant opens again.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ask_mci.config import Config


@dataclass(frozen=True)
class Refusal:
    status: int  # HTTP status for the client (429)
    message: str
    retry_after_s: int
    reason: str  # visitor_hour | daily_questions | daily_spend (for logs and tests)


def _hours(seconds: float) -> str:
    h = max(1, round(seconds / 3600))
    return "about 1 hour" if h == 1 else f"about {h} hours"


def _minutes(seconds: float) -> str:
    m = max(1, round(seconds / 60))
    return "about 1 minute" if m == 1 else f"about {m} minutes"


class Guardrails:
    def __init__(self, cfg: Config, clock=time.time, state_dir: Path | None = None):
        self.per_ip_hour = cfg.rate_per_ip_hour
        self.daily_questions = cfg.daily_questions
        self.daily_spend_usd = cfg.daily_spend_usd
        self.clock = clock
        self.state_dir = Path(state_dir or cfg.log_dir)
        self._lock = threading.Lock()
        self._ip_hits: dict[str, deque[float]] = {}
        self._day = ""
        self.questions_today = 0
        self.spend_today = 0.0

    # -- daily state --------------------------------------------------------------------------------
    def _today(self) -> str:
        return datetime.fromtimestamp(self.clock(), UTC).strftime("%Y-%m-%d")

    def _seconds_to_midnight(self) -> float:
        now = datetime.fromtimestamp(self.clock(), UTC)
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return (midnight - now).total_seconds()

    def _state_file(self, day: str) -> Path:
        return self.state_dir / f"usage-{day}.json"

    def _roll(self) -> None:
        """Load today's counters on first use and after midnight UTC."""
        day = self._today()
        if day == self._day:
            return
        self._day, self.questions_today, self.spend_today = day, 0, 0.0
        f = self._state_file(day)
        try:
            if f.exists():
                data = json.loads(f.read_text(encoding="utf-8"))
                self.questions_today = int(data.get("questions", 0))
                self.spend_today = float(data.get("cost_usd_est", 0.0))
        except (ValueError, OSError):
            pass  # an unreadable file or folder starts the day at zero rather than blocking the app

    def _save(self) -> None:
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            f = self._state_file(self._day)
            tmp = f.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(
                    {
                        "date": self._day,
                        "questions": self.questions_today,
                        "cost_usd_est": round(self.spend_today, 6),
                        "daily_spend_cap_usd": self.daily_spend_usd,
                        "daily_question_cap": self.daily_questions,
                    }
                ),
                encoding="utf-8",
            )
            tmp.replace(f)
        except OSError as e:  # the caps still hold in memory
            sys.stderr.write(f"guardrails: could not save usage ({type(e).__name__})\n")

    # -- checks -------------------------------------------------------------------------------------
    def admit(self, ip: str) -> Refusal | None:
        """Count a question if every limit allows it; otherwise return the refusal."""
        with self._lock:
            self._roll()
            now = self.clock()
            if self.daily_spend_usd > 0 and self.spend_today >= self.daily_spend_usd:
                wait = self._seconds_to_midnight()
                return Refusal(
                    429,
                    "The assistant has used today's budget and is paused until midnight UTC "
                    f"({_hours(wait)} from now). The report itself still works.",
                    int(wait),
                    "daily_spend",
                )
            if self.daily_questions > 0 and self.questions_today >= self.daily_questions:
                wait = self._seconds_to_midnight()
                return Refusal(
                    429,
                    f"The assistant has answered {self.daily_questions} questions today, its daily "
                    f"limit. It opens again at midnight UTC ({_hours(wait)} from now).",
                    int(wait),
                    "daily_questions",
                )
            hits = self._ip_hits.setdefault(ip, deque())
            while hits and hits[0] <= now - 3600:
                hits.popleft()
            if self.per_ip_hour > 0 and len(hits) >= self.per_ip_hour:
                wait = hits[0] + 3600 - now
                return Refusal(
                    429,
                    f"You have asked {self.per_ip_hour} questions in the last hour, the limit for "
                    f"one visitor. Please try again in {_minutes(wait)}.",
                    int(wait) + 1,
                    "visitor_hour",
                )
            hits.append(now)
            self.questions_today += 1
            self._save()
            if len(self._ip_hits) > 10_000:  # keep memory bounded on a public URL
                stale = [k for k, v in self._ip_hits.items() if not v or v[-1] <= now - 3600]
                for k in stale:
                    del self._ip_hits[k]
            return None

    def record_cost(self, cost_usd: float) -> None:
        """Add one answer's estimated cost and log the running daily spend (no question text, no IP)."""
        with self._lock:
            self._roll()
            self.spend_today += max(0.0, cost_usd)
            self._save()
            sys.stderr.write(
                f"spend today (UTC {self._day}): est. ${self.spend_today:.4f} of "
                f"${self.daily_spend_usd:.2f} cap; {self.questions_today} of "
                f"{self.daily_questions} questions\n"
            )

    def status(self) -> dict:
        with self._lock:
            self._roll()
            return {"date": self._day, "questions": self.questions_today, "cost_usd_est": round(self.spend_today, 4)}
