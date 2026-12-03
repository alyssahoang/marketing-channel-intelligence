"""CRM over a REST API: Supabase Postgres + PostgREST standing in for the Salesforce REST API.

Three jobs:
  load      push the generated Salesforce CSVs into the database through the API (secret key, upsert)
  pull      read every CRM object back through the API (publishable key, read-only), paged and
            incremental on SystemModstamp, and check the result against the CSV extract
  simulate  change a few opportunities through the API, so the next incremental pull has work to do

Keys come from environment variables or a git-ignored .env file in the repo root:
  SUPABASE_URL=https://<project-ref>.supabase.co
  SUPABASE_PUBLISHABLE_KEY=sb_publishable_...    read-only through row level security
  SUPABASE_SECRET_KEY=sb_secret_...              load/simulate only; never copy it to Fabric

Standard library only (urllib), so the same module runs locally and in a Fabric notebook.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

# Salesforce object -> table, in foreign-key load order
OBJECTS = {
    "Account": "sf_account",
    "Campaign": "sf_campaign",
    "Opportunity": "sf_opportunity",
    "Lead": "sf_lead",
    "Contact": "sf_contact",
    "CampaignMember": "sf_campaign_member",
}
BOOL_COLS = {"IsConverted", "IsClosed", "IsWon", "HasResponded"}
NUM_COLS = {"NumberOfEmployees", "Amount", "BudgetedCost"}
INT_COLS = {"NumberOfEmployees"}
PAGE_SIZE = 1000  # Supabase caps a response at 1,000 rows by default
RETRY_STATUS = {429, 500, 502, 503, 504}


class RestClient:
    def __init__(self, base_url: str, key: str, timeout: int = 60, max_retries: int = 5):
        self.base = base_url.rstrip("/") + "/rest/v1"
        self.headers = {"apikey": key, "Accept": "application/json"}
        if key.startswith("eyJ"):  # legacy JWT keys also go in the Authorization header
            self.headers["Authorization"] = f"Bearer {key}"
        self.timeout, self.max_retries = timeout, max_retries
        self.calls = 0

    def _request(self, method: str, path: str, body=None, extra_headers=None):
        """One HTTP call with exponential back-off on throttling, server errors and network faults."""
        data = json.dumps(body).encode() if body is not None else None
        headers = {**self.headers, **(extra_headers or {})}
        if data is not None:
            headers["Content-Type"] = "application/json"
        for attempt in range(self.max_retries):
            req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
            try:
                self.calls += 1
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    raw = r.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                if e.code not in RETRY_STATUS or attempt == self.max_retries - 1:
                    raise RuntimeError(f"{method} {path} -> HTTP {e.code}: {e.read()[:300]!r}") from None
                wait = float(e.headers.get("Retry-After") or 2**attempt)
            except urllib.error.URLError:
                if attempt == self.max_retries - 1:
                    raise
                wait = 2**attempt
            time.sleep(wait)

    # ---------------------------------------------------------------- read
    def fetch(self, table: str, since: str | None = None, page_size: int = PAGE_SIZE) -> list[dict]:
        """All rows changed after `since` (ISO timestamp), ordered and paged so no row is skipped or repeated."""
        rows, offset = [], 0
        params = {"select": "*", "order": "SystemModstamp.asc,Id.asc"}
        if since:
            params["SystemModstamp"] = f"gt.{since}"
        while True:
            q = urllib.parse.urlencode({**params, "limit": page_size, "offset": offset}, safe=",.()")
            page = self._request("GET", f"/{table}?{q}")
            rows.extend(page)
            if len(page) < page_size:
                return rows
            offset += page_size

    # ---------------------------------------------------------------- write
    def upsert(self, table: str, rows: list[dict], batch: int = 500) -> None:
        for i in range(0, len(rows), batch):
            self._request(
                "POST",
                f"/{table}?on_conflict=Id",
                rows[i : i + batch],
                {"Prefer": "resolution=merge-duplicates,return=minimal"},
            )

    def patch(self, table: str, record_id: str, changes: dict) -> None:
        self._request("PATCH", f"/{table}?Id=eq.{urllib.parse.quote(record_id)}", changes, {"Prefer": "return=minimal"})


def to_text_frame(rows: list[dict], columns: list[str] | None = None) -> pd.DataFrame:
    """API JSON -> the same all-text shape as the CSV export (nulls become empty strings)."""
    df = pd.DataFrame(rows, columns=columns, dtype=object)  # object dtype keeps JSON null as None, not NaN

    def text(v):
        if v is None or (isinstance(v, float) and v != v):
            return ""
        if isinstance(v, bool):
            return "true" if v else "false"
        return str(v)

    for c in df.columns:
        df[c] = df[c].map(text).astype(object)
    return df


def pull_crm(client: RestClient, since: dict[str, str] | None = None) -> tuple[dict[str, pd.DataFrame], list[dict]]:
    """Pull every CRM object. Returns frames keyed by Salesforce object name, plus a run log per object."""
    frames, log = {}, []
    for obj, table in OBJECTS.items():
        start, calls = time.perf_counter(), client.calls
        wm = (since or {}).get(obj)
        rows = client.fetch(table, since=wm)
        frames[obj] = to_text_frame(rows)
        log.append(
            dict(
                object=obj,
                endpoint=f"/rest/v1/{table}",
                mode="incremental" if wm else "full",
                since=wm or "",
                rows_fetched=len(rows),
                api_calls=client.calls - calls,
                seconds=round(time.perf_counter() - start, 2),
                pulled_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        )
    return frames, log


# ---------------------------------------------------------------- local commands
def _env(name: str) -> str:
    env_file = Path(__file__).resolve().parents[1] / ".env"
    if name not in os.environ and env_file.exists():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))
    if not os.environ.get(name):
        sys.exit(f"Set {name} in the environment or in .env")
    return os.environ[name]


def _csv_rows(path: Path) -> list[dict]:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    out = []
    for rec in df.to_dict("records"):
        row = {}
        for k, v in rec.items():
            if v == "":
                row[k] = None
            elif k in BOOL_COLS:
                row[k] = v.lower() == "true"
            elif k in NUM_COLS:
                row[k] = int(float(v)) if k in INT_COLS else float(v)
            else:
                row[k] = v
        out.append(row)
    return out


def cmd_load() -> None:
    sf = Path(__file__).resolve().parents[1] / "data" / "sources" / "salesforce"
    client = RestClient(_env("SUPABASE_URL"), _env("SUPABASE_SECRET_KEY"))
    for obj, table in OBJECTS.items():
        rows = _csv_rows(sf / f"{obj}.csv")
        t = time.perf_counter()
        client.upsert(table, rows)
        print(f"loaded {table:<20}{len(rows):>7,} rows  {time.perf_counter() - t:5.1f}s")
    print(f"{client.calls} API calls")


def cmd_pull() -> None:
    sf = Path(__file__).resolve().parents[1] / "data" / "sources" / "salesforce"
    client = RestClient(_env("SUPABASE_URL"), _env("SUPABASE_PUBLISHABLE_KEY"))
    frames, log = pull_crm(client)
    ok = True
    for entry in log:
        obj = entry["object"]
        csv = pd.read_csv(sf / f"{obj}.csv", dtype=str, keep_default_na=False)
        api = frames[obj]
        same_ids = set(csv.Id) == set(api.Id)
        ok &= same_ids
        print(
            f"{entry['endpoint']:<30}{entry['rows_fetched']:>7,} rows  {entry['api_calls']:>3} calls  "
            f"{entry['seconds']:5.1f}s  ids match extract: {same_ids}"
        )
    sys.exit(0 if ok else 1)


def cmd_simulate(n: int = 5) -> None:
    """Advance a few open opportunities one stage, as a sales rep would, to feed the incremental pull."""
    client = RestClient(_env("SUPABASE_URL"), _env("SUPABASE_SECRET_KEY"))
    stages = ["Qualification", "Needs Analysis", "Proposal/Price Quote", "Negotiation/Review", "Closed Won"]
    open_opps = client._request("GET", f"/sf_opportunity?select=Id,StageName&IsClosed=is.false&order=Id&limit={n}")
    for o in open_opps:
        nxt = stages[min(stages.index(o["StageName"]) + 1, len(stages) - 1)]
        changes = {"StageName": nxt}
        if nxt == "Closed Won":
            changes.update(IsClosed=True, IsWon=True)
        client.patch("sf_opportunity", o["Id"], changes)
        print(f"{o['Id']}: {o['StageName']} -> {nxt}")


if __name__ == "__main__":
    {"load": cmd_load, "pull": cmd_pull, "simulate": cmd_simulate}.get(
        (sys.argv[1:] or ["?"])[0], lambda: sys.exit("usage: python src/crm_api.py load|pull|simulate")
    )()
