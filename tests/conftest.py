"""Shared fixtures: generated source data, and an in-process stand-in for the Supabase REST API (PostgREST)."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import urllib.parse
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def sources() -> Path:
    """The seeded synthetic sources; generated once if this checkout has none."""
    if not (ROOT / "data" / "sources" / "salesforce" / "Lead.csv").exists():
        subprocess.run([sys.executable, str(ROOT / "src" / "generate_sources.py")], check=True, cwd=ROOT)
    return ROOT / "data" / "sources"


def _ts(v: str) -> datetime:
    return datetime.fromisoformat(v.replace("+0000", "+00:00"))


class FakePostgrest:
    """Implements the PostgREST behaviour crm_api relies on: gt filter, order, limit/offset, upsert, patch.

    `fail_next` queues HTTP status codes to return before serving normally (e.g. [429] to test a retry).
    `requests` records every call as (method, table, query dict).
    """

    def __init__(self):
        self.tables: dict[str, dict[str, dict]] = {}
        self.fail_next: list[int] = []
        self.requests: list[tuple[str, str, dict]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, body=None, headers=None):
                raw = json.dumps(body).encode() if body is not None else b""
                self.send_response(code)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _route(self):
                u = urllib.parse.urlparse(self.path)
                table, q = u.path.rsplit("/", 1)[-1], dict(urllib.parse.parse_qsl(u.query))
                fake.requests.append((self.command, table, q))
                if fake.fail_next:
                    code = fake.fail_next.pop(0)
                    self._send(code, {"message": "injected failure"}, {"Retry-After": "0"})
                    return None, None
                return table, q

            def _body(self):
                return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

            def do_GET(self):
                table, q = self._route()
                if table is None:
                    return
                rows = list(fake.tables.get(table, {}).values())
                if "SystemModstamp" in q:
                    since = _ts(q["SystemModstamp"].removeprefix("gt."))
                    rows = [r for r in rows if _ts(r["SystemModstamp"]) > since]
                if q.get("order", "").startswith("SystemModstamp"):
                    rows.sort(key=lambda r: (_ts(r["SystemModstamp"]), r["Id"]))
                off, lim = int(q.get("offset", 0)), int(q.get("limit", 1000))
                self._send(200, rows[off : off + lim])

            def do_POST(self):
                table, _ = self._route()
                if table is None:
                    return
                for r in self._body():
                    fake.tables.setdefault(table, {})[r["Id"]] = r
                self._send(201)

            def do_PATCH(self):
                table, q = self._route()
                if table is None:
                    return
                row = fake.tables[table][q["Id"].removeprefix("eq.")]
                row.update(self._body())
                row["SystemModstamp"] = datetime.now(UTC).isoformat()  # what the database trigger does
                self._send(204)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def seed(self, table: str, n: int, stamp: str = "2026-11-30T23:00:00+00:00", **extra) -> None:
        self.tables[table] = {f"id{i:05d}": {"Id": f"id{i:05d}", "SystemModstamp": stamp, **extra} for i in range(n)}


@pytest.fixture
def api():
    fake = FakePostgrest()
    yield fake
    fake.server.shutdown()
