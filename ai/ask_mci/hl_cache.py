"""Server-side cache of the Top 3 highlights per view (B8u): in memory plus a JSON file per view in the log
folder (Vercel: /tmp/ask_mci), kept for 24 hours. A repeat view costs nothing; the page's Refresh button
asks again and replaces the entry.

The key is the view the highlights depend on (page, year, compare, attribution model, filters) and the
executor (saved data and the live model give different figures). Only answered highlights are stored.
"""

from __future__ import annotations

import hashlib
import json
import sys
import threading
import time
from pathlib import Path

from ask_mci.url_contract import ViewContext

TTL_S = 24 * 3600


def view_key(view: ViewContext, executor: str) -> str:
    filters = sorted((k, str(v)) for k, v in view.filters().items())
    raw = json.dumps([view.page, view.year, view.compare, view.attribution_model, filters, executor])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class HighlightsCache:
    def __init__(self, folder: Path | None, ttl_s: float = TTL_S, clock=time.time):
        self.folder = Path(folder) / "highlights_cache" if folder else None
        self.ttl_s = ttl_s
        self.clock = clock
        self._mem: dict[str, tuple[float, dict]] = {}
        self._lock = threading.Lock()

    def _file(self, key: str) -> Path | None:
        return self.folder / f"{key}.json" if self.folder else None

    def get(self, key: str) -> dict | None:
        now = self.clock()
        with self._lock:
            hit = self._mem.get(key)
        if hit and now - hit[0] < self.ttl_s:
            return hit[1]
        f = self._file(key)
        try:
            if f and f.exists():
                saved = json.loads(f.read_text(encoding="utf-8"))
                if now - float(saved["saved_at"]) < self.ttl_s:
                    with self._lock:
                        self._mem[key] = (float(saved["saved_at"]), saved["data"])
                    return saved["data"]
        except (OSError, ValueError, KeyError, TypeError):
            pass  # an unreadable entry is a miss
        return None

    def put(self, key: str, data: dict) -> None:
        now = self.clock()
        with self._lock:
            self._mem[key] = (now, data)
        f = self._file(key)
        if not f:
            return
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"saved_at": now, "data": data}, ensure_ascii=False), encoding="utf-8")
        except OSError as e:  # a read-only folder keeps the memory copy only
            sys.stderr.write(f"highlights cache: could not write ({type(e).__name__})\n")
