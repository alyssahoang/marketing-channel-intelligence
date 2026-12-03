"""Pluggable executors: each turns a validated MetricRequest into a MetricResult.

- FixtureExecutor answers from recon/expected_sql.csv (tests, offline demos, the accuracy gate's oracle).
- PowerBIRestExecutor runs the templated DAX through the Power BI executeQueries REST API against the
  published dataset. UNTESTED until block B7 publishes the model.
- FallbackExecutor wraps the Power BI executor for the hosted app: if Power BI cannot be reached (no access
  yet, token refused, network), answers come from the saved data and the page says so.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from datetime import datetime

from ask_mci.dax import build_query
from ask_mci.metrics import (
    CHANNEL_GROUPS,
    CHANNELS,
    METRICS,
    OVERVIEW_CARDS,
    PERIOD_ONLY_SLICES,
    SCENARIO_OUTPUTS,
    SLICE_LABELS,
)
from ask_mci.oracle import load_oracle, slug
from ask_mci.results import MetricResult, Row
from ask_mci.tool_schema import MetricRequest


class NotAvailable(Exception):
    """The executor cannot answer this request (the message is shown to Claude)."""


class ExecutorError(RuntimeError):
    """The executor failed (network, auth, query error)."""


class Executor(ABC):
    name = "base"

    @abstractmethod
    def run(self, req: MetricRequest) -> MetricResult: ...


def change_of(metric_change: str, cur: float | None, cmp: float | None) -> float | None:
    """Change as the model's vs PP measures compute it: % change, points, or a difference in x."""
    if cur is None or cmp is None:
        return None
    if metric_change == "pct":
        return None if cmp == 0 else (cur - cmp) / cmp * 100
    return cur - cmp


# --------------------------------------------------------------------------------------------------
# Fixture executor
# --------------------------------------------------------------------------------------------------

HEADLINE = {
    "marketing_spend": "H01",
    "pipeline_value": "H02",
    "pipeline_per_dollar": "H03",
    "sales_qualified_leads": "H04",
    "attributed_revenue": "H05",
    "leads": "H06",
    "opportunities_created": "H07",
    "closed_won": "H08",
    "closed_won_rate": "H09",
    "cpl": "H10",
    "cpql": "H11",
    "qualification_rate": "H12",
    "marketing_roi": "H13",
    "ql_to_opportunity_rate": "H17",
    "qualification_rate_cohort": "H16",
    "ql_to_opportunity_rate_cohort": "H15",
}
# Totals that are the same under every attribution model (weights sum to 1 per opportunity).
MODEL_INVARIANT_TOTAL = {"attributed_revenue", "marketing_roi", "attributed_pipeline", "attributed_pipeline_per_dollar"}
YTD_2024 = {
    "marketing_spend": "E03.SPEND.2024",
    "pipeline_value": "E03.PIPE.2024",
    "sales_qualified_leads": "E03.SQL.2024",
    "pipeline_per_dollar": "E03.PIPE_PER_USD.2024",
}
WINDOWS = {"QoQ": ("Q3_2026", "Q2_2026"), "MoM": ("Nov_2026", "Oct_2026")}
WINDOW_IDS = {"marketing_spend": "P01", "pipeline_value": "P02", "sales_qualified_leads": "P03"}
REGION_IDS = {"Americas": "Americas", "Europe": "Europe", "Asia": "Asia", "Others": "Global"}
OFFLINE = "NOT_AVAILABLE_OFFLINE: the offline test data (expected_sql.csv) does not hold {what}."


class FixtureExecutor(Executor):
    """Answers from the reconciliation oracle. Derived values (CPQL by channel, Pipeline per $ by channel,
    the budget scenario) are computed from oracle rows with the model's own formulas."""

    name = "fixture"

    def __init__(self, oracle: dict | None = None):
        self.oracle = oracle or load_oracle()

    # -- helpers ------------------------------------------------------------------------------------
    def v(self, check_id: str) -> float | None:
        c = self.oracle.get(check_id)
        if c is None:
            raise NotAvailable(OFFLINE.format(what=f"check {check_id}"))
        return c.value

    def has(self, check_id: str) -> bool:
        return check_id in self.oracle

    @staticmethod
    def _div(a, b, scale=1.0):
        return None if a is None or not b else a / b * scale

    # -- totals -------------------------------------------------------------------------------------
    def _ytd_total(self, key: str, year: int) -> float | None:
        if year == 2024:
            if key in YTD_2024:
                return self.v(YTD_2024[key])
            raise NotAvailable(OFFLINE.format(what=f"{METRICS[key].name} for 2024"))
        if key == "attributed_pipeline":
            return self.v(f"H02.{year}")  # identity: attributed total = sourced pipeline (S08 proves it)
        if key == "attributed_pipeline_per_dollar":
            return self.v(f"H03.{year}")
        if key == "sql_credit":
            if year != 2026:
                raise NotAvailable(OFFLINE.format(what="qualified-lead credit outside 2026"))
            return None  # model-specific; filled by caller
        if key in HEADLINE:
            return self.v(f"{HEADLINE[key]}.{year}")
        raise NotAvailable(OFFLINE.format(what=f"{METRICS[key].name} totals"))

    def _window_total(self, key: str, window: str) -> float | None:
        if key == "pipeline_per_dollar":
            return self._div(self.v(f"P02.{window}"), self.v(f"P01.{window}"))
        if key in WINDOW_IDS:
            return self.v(f"{WINDOW_IDS[key]}.{window}")
        raise NotAvailable(OFFLINE.format(what=f"{METRICS[key].name} by quarter or month"))

    def _total(self, req: MetricRequest, key: str, notes: list[str]) -> Row:
        m = METRICS[key]
        if key == "sql_credit":
            if req.year != 2026 or req.compare not in ("YoY", "none"):
                raise NotAvailable(OFFLINE.format(what="qualified-lead credit outside YTD 2026"))
            model = slug(req.attribution_model)
            cur = sum(self.v(f"S05b.{g}.{model}") for g in CHANNEL_GROUPS)
            if req.compare == "YoY":
                notes.append("Comparison: LY by attribution model is not in the offline test data.")
            return Row(None, cur)
        if key in MODEL_INVARIANT_TOTAL and req.attribution_model != "Linear":
            notes.append("Total is the same under every attribution model (weights sum to 1 per deal).")
        if m.kind == "cohort":
            cur = self.v(f"{HEADLINE[key]}.{req.year}")
            prev = f"{HEADLINE[key]}.{req.year - 1}"
            cmp = self.v(prev) if self.has(prev) else None
            if cmp is None and req.year - 1 >= 2024:
                notes.append("Comparison cohort is not in the offline test data.")
            return Row(None, cur, cmp, change_of(m.change, cur, cmp))
        if req.compare in ("QoQ", "MoM"):
            if req.year != 2026:
                raise NotAvailable(OFFLINE.format(what=f"{req.compare} windows outside 2026"))
            cw, pw = WINDOWS[req.compare]
            cur, cmp = self._window_total(key, cw), self._window_total(key, pw)
            return Row(None, cur, cmp, change_of(m.change, cur, cmp))
        cur = self._ytd_total(key, req.year)
        cmp = None
        if req.compare == "YoY":
            if req.year - 1 < 2024:
                notes.append("2024 is the first year of data: there is no earlier year to compare with.")
            else:
                try:
                    cmp = self._ytd_total(key, req.year - 1)
                except NotAvailable:
                    notes.append(f"Comparison: {m.name} for {req.year - 1} is not in the offline test data.")
        return Row(None, cur, cmp, change_of(m.change, cur, cmp))

    # -- slices -------------------------------------------------------------------------------------
    def _channel_value(self, key: str, ch: str, model: str) -> float | None:
        s = slug(ch)
        ids = lambda p: f"{p}.{s}"  # noqa: E731
        unattr = ch == "Unattributed"
        if key == "marketing_spend":
            return None if unattr else self.v(ids("S01"))
        if key == "leads":
            return self.v(ids("S02"))
        if key == "sales_qualified_leads":
            return self.v(ids("S03"))
        if key == "qualification_rate":
            return self._div(self.v(ids("S03")), self.v(ids("S02")), 100)
        if key == "cpql":
            return None if unattr else self._div(self.v(ids("S01")), self.v(ids("S03")))
        if key == "cpl":
            return None if unattr else self._div(self.v(ids("S01")), self.v(ids("S02")))
        if key == "sql_credit_share":
            return None if unattr else self.v(f"S05b.HM.{s}.{slug(model)}")
        if key in ("attributed_pipeline", "attributed_pipeline_per_dollar"):
            if model != "Linear":
                raise NotAvailable(OFFLINE.format(what=f"attributed pipeline by channel under {model}"))
            if unattr:
                return None  # the model's attributed measures leave Unattributed out
            pipe = self.v(ids("S04"))
            return pipe if key == "attributed_pipeline" else self._div(pipe, self.v(ids("S01")))
        raise NotAvailable(OFFLINE.format(what=f"{METRICS[key].name} by channel"))

    def _group_value(self, key: str, g: str, model: str) -> float | None:
        unattr = g == "Unattributed"
        spend = None if unattr else self.v(f"S05.{g}.SPEND")
        if key == "marketing_spend":
            return spend
        if key == "sales_qualified_leads":
            return self.v(f"S05.{g}.SQL")
        if key == "cpql":
            return None if unattr else self._div(spend, self.v(f"S05.{g}.SQL"))
        if key in ("sql_credit", "sql_credit_share"):
            if unattr:
                return None
            credit = self.v(f"S05b.{g}.{slug(model)}")
            if key == "sql_credit":
                return credit
            total = sum(self.v(f"S05b.{x}.{slug(model)}") for x in CHANNEL_GROUPS)
            return self._div(credit, total, 100)
        if key in ("attributed_pipeline", "attributed_pipeline_per_dollar"):
            if model != "Linear":
                raise NotAvailable(OFFLINE.format(what=f"attributed pipeline by channel group under {model}"))
            if unattr:
                return None
            pipe = self.v(f"S05.{g}.PIPE_LINEAR")
            return pipe if key == "attributed_pipeline" else self._div(pipe, spend)
        raise NotAvailable(OFFLINE.format(what=f"{METRICS[key].name} by channel group"))

    def _region_value(self, key: str, r: str) -> float | None:
        ids = {"marketing_spend": "SPEND", "pipeline_value": "PIPE", "pipeline_per_dollar": "PIPE_PER_USD"}
        if key not in ids:
            raise NotAvailable(OFFLINE.format(what=f"{METRICS[key].name} by campaign region"))
        return self.v(f"S07.{REGION_IDS[r]}.{ids[key]}")

    def _segment_row(self, req: MetricRequest, key: str, seg: str, notes: list[str]) -> Row:
        s, m = slug(seg), METRICS[key]
        ids = {
            "marketing_spend": "SPEND",
            "sales_qualified_leads": "SQL",
            "pipeline_value": "PIPE",
            "pipeline_per_dollar": "PIPE_PER_USD",
        }
        if key not in ids or req.year not in (2025, 2026) or req.compare in ("QoQ", "MoM"):
            raise NotAvailable(OFFLINE.format(what=f"{m.name} for one business segment in this view"))
        cur_id = f"S06.{s}.{ids[key]}.{req.year}"
        if not self.has(cur_id):
            raise NotAvailable(OFFLINE.format(what=f"{m.name} for {seg} in {req.year}"))
        cur = self.v(cur_id)
        cmp = None
        if req.compare == "YoY":
            prev = f"S06.{s}.{ids[key]}.{req.year - 1}"
            if self.has(prev):
                cmp = self.v(prev)
            else:
                notes.append(f"Comparison: {m.name} for {seg} in {req.year - 1} is not in the offline test data.")
        return Row(None, cur, cmp, change_of(m.change, cur, cmp))

    def _slice_rows(self, req: MetricRequest, notes: list[str]) -> list[Row]:
        key = req.metric
        if req.year != 2026 or req.compare in ("QoQ", "MoM"):
            raise NotAvailable(OFFLINE.format(what=f"slices outside YTD 2026 ({req.compare} {req.year})"))
        if req.compare == "YoY":
            notes.append(f"Comparison: LY {req.slice_by.replace('_', ' ')} rows are not in the offline test data.")
        if req.slice_by == "channel":
            members = CHANNELS + ["Unattributed"]
            vals = [(c, self._channel_value(key, c, req.attribution_model)) for c in members]
        elif req.slice_by == "channel_group":
            vals = [(g, self._group_value(key, g, req.attribution_model)) for g in CHANNEL_GROUPS + ["Unattributed"]]
        elif req.slice_by == "region":
            vals = [(r, self._region_value(key, r)) for r in REGION_IDS]
        else:
            raise NotAvailable(OFFLINE.format(what="campaign-level figures"))
        rows = [Row(label, val) for label, val in vals if val is not None]
        rows.sort(key=lambda r: r.current, reverse=True)
        return rows

    # -- scenario -----------------------------------------------------------------------------------
    def base_shares(self) -> dict[str, int]:
        """Whole-% YTD 2026 spend shares, largest remainder (the model's Scenario Base Share)."""
        tot = self.v("H01.2026")
        raw = {c: self.v(f"S01.{slug(c)}") / tot * 100 for c in CHANNELS}
        floor = {c: int(x) for c, x in raw.items()}
        left = 100 - sum(floor.values())
        ranked = sorted(CHANNELS, key=lambda c: raw[c] - floor[c], reverse=True)
        return {c: floor[c] + (1 if c in ranked[:left] else 0) for c in CHANNELS}

    def _scenario(self, req: MetricRequest, notes: list[str]) -> dict:
        sc = req.scenario
        if req.year != 2026 or req.attribution_model != "Linear" or req.region or req.business_segment:
            raise NotAvailable(OFFLINE.format(what="the scenario outside YTD 2026, Linear, all regions and segments"))
        base = self.base_shares()
        new_from, new_to = base[sc.from_channel] - sc.share_points, base[sc.to_channel] + sc.share_points
        if new_from < 0 or new_to > 60:
            raise NotAvailable(
                f"MOVE_TOO_LARGE: {sc.from_channel} holds {base[sc.from_channel]}% of the budget and a slider "
                f"goes to 60%; move at most {min(base[sc.from_channel], 60 - base[sc.to_channel])} points."
            )
        tot = self.v("H01.2026")
        moved = sc.share_points / 100 * tot

        def per_dollar(prefix: str, ch: str) -> float:
            return self.v(f"{prefix}.{slug(ch)}") / self.v(f"S01.{slug(ch)}")

        d_ql = moved * (per_dollar("S03", sc.to_channel) - per_dollar("S03", sc.from_channel))
        d_pipe = moved * (per_dollar("S04", sc.to_channel) - per_dollar("S04", sc.from_channel))
        ql0 = self.v("E01.SQL_SOURCED")
        pipe0 = self.v("S08.Linear.EXCL_UNATTR.YTD_2026")
        notes.append("Estimated revenue needs revenue by channel, which the offline test data does not hold.")
        return {
            "base_share_from": base[sc.from_channel],
            "base_share_to": base[sc.to_channel],
            "new_share_from": new_from,
            "new_share_to": new_to,
            "status": "Balanced",
            "budget": tot,
            "moved_budget": moved,
            "baseline_qualified_leads": ql0,
            "estimated_qualified_leads": ql0 + d_ql,
            "qualified_leads_change": d_ql,
            "qualified_leads_change_pct": d_ql / ql0 * 100,
            "baseline_pipeline": pipe0,
            "estimated_pipeline": pipe0 + d_pipe,
            "pipeline_change": d_pipe,
            "pipeline_change_pct": d_pipe / pipe0 * 100,
            "baseline_revenue": self.v("H05.2026"),
            "estimated_revenue": None,
            "revenue_change": None,
        }

    # -- entry --------------------------------------------------------------------------------------
    def run(self, req: MetricRequest) -> MetricResult:
        m = METRICS[req.metric]
        notes: list[str] = []
        values: dict = {}
        rows: list[Row] = []
        n_filters = len(req.filter_items())
        if req.slice_by in PERIOD_ONLY_SLICES:
            raise NotAvailable(OFFLINE.format(what=f"{m.name} {SLICE_LABELS[req.slice_by].lower()}"))
        if m.kind == "scenario":
            values = self._scenario(req, notes)
        elif req.slice_by != "none":
            if n_filters:
                raise NotAvailable(OFFLINE.format(what="slices combined with filters"))
            rows = self._slice_rows(req, notes)
        elif n_filters > 1:
            raise NotAvailable(OFFLINE.format(what="several filters at once"))
        elif n_filters == 1:
            rows = [self._filtered_row(req, notes)]
        elif m.kind == "bundle":
            for key in OVERVIEW_CARDS:
                try:
                    r = self._total(req, key, notes)
                except NotAvailable:
                    r = Row(None, None)
                    notes.append(f"{METRICS[key].name}: not in the offline test data for this view.")
                rows.append(Row(METRICS[key].name, r.current, r.comparison, r.change, unit=METRICS[key].unit))
        elif m.kind == "share":
            rows = [Row(None, 100.0)]
        else:
            rows = [self._total(req, req.metric, notes)]
        if req.compare == "none":
            rows = [Row(r.label, r.current, None, None, r.unit) for r in rows]
        return MetricResult(request=req, rows=rows, source=self.name, notes=notes, values=values)

    def _filtered_row(self, req: MetricRequest, notes: list[str]) -> Row:
        key = req.metric
        if req.business_segment:
            return self._segment_row(req, key, req.business_segment, notes)
        if req.year != 2026 or req.compare in ("QoQ", "MoM"):
            raise NotAvailable(OFFLINE.format(what=f"filtered figures outside YTD 2026 ({req.compare} {req.year})"))
        if req.compare == "YoY":
            notes.append("Comparison: LY for one channel, group or region is not in the offline test data.")
        if req.channel:
            return Row(None, self._channel_value(key, req.channel, req.attribution_model))
        if req.channel_group:
            return Row(None, self._group_value(key, req.channel_group, req.attribution_model))
        return Row(None, self._region_value(key, req.region))


# --------------------------------------------------------------------------------------------------
# Power BI REST executor (UNTESTED until B7 publishes the dataset)
# --------------------------------------------------------------------------------------------------

PBI_RESOURCE = "https://analysis.windows.net/powerbi/api"
PBI_SCOPE = PBI_RESOURCE + "/.default"
PBI_API = "https://api.powerbi.com/v1.0/myorg"
PROBE_DAX = 'EVALUATE ROW("ok", 1)'
ENTRA_LOGIN = "https://login.microsoftonline.com"


class PowerBIRestExecutor(Executor):
    """Runs the templated DAX through Power BI executeQueries against the published dataset.

    UNTESTED against a live model: the report is not published yet (block B7). Two ways to get a token, both
    at run time, held in memory only and never printed, logged or written to disk:
    - auth="az": `az account get-access-token --resource https://analysis.windows.net/powerbi/api` (the
      owner's az login; local runs).
    - auth="identity": azure-identity DefaultAzureCredential, scope .../powerbi/api/.default. On App Service
      this is the app's managed identity, or a service principal from the AZURE_TENANT_ID, AZURE_CLIENT_ID and
      AZURE_CLIENT_SECRET app settings. Prerequisites: deploy/RUNBOOK.md, "Power BI access".
    - auth="client_secret": a service principal's client-credentials grant against Entra ID, with
      AZURE_TENANT_ID, AZURE_CLIENT_ID and AZURE_CLIENT_SECRET read from the environment at run time (Vercel,
      which has no managed identity). Standard library only, so the Vercel package needs no azure-identity.
    """

    name = "powerbi"

    def __init__(
        self, dataset_id: str, workspace_id: str | None = None, timeout: float = 60.0, auth: str = "az", credential=None
    ):
        if not dataset_id:
            raise ExecutorError("Power BI dataset id missing: set ASK_MCI_DATASET_ID or dataset_id in the local config")
        if auth not in ("az", "identity", "client_secret"):
            raise ExecutorError(f"unknown Power BI auth {auth!r}: use az, identity or client_secret")
        self.dataset_id = dataset_id
        self.workspace_id = workspace_id
        self.timeout = timeout
        self.auth = auth
        self._credential = credential  # tests inject a fake; otherwise built on first use
        self._token: str | None = None
        self._token_expiry = 0.0
        self._token_lock = threading.Lock()

    @property
    def url(self) -> str:
        if self.workspace_id:
            return f"{PBI_API}/groups/{self.workspace_id}/datasets/{self.dataset_id}/executeQueries"
        return f"{PBI_API}/datasets/{self.dataset_id}/executeQueries"

    def _access_token(self) -> str:
        with self._token_lock:
            if self._token and time.time() < self._token_expiry - 300:
                return self._token
            if self.auth == "identity":
                self._token, self._token_expiry = self._identity_token()
            elif self.auth == "client_secret":
                self._token, self._token_expiry = self._client_secret_token()
            else:
                self._token, self._token_expiry = self._az_token()
            return self._token

    def _identity_token(self) -> tuple[str, float]:
        try:
            if self._credential is None:
                from azure.identity import DefaultAzureCredential  # only needed when hosted

                self._credential = DefaultAzureCredential(exclude_interactive_browser_credential=True)
            tok = self._credential.get_token(PBI_SCOPE)
        except ImportError:
            raise ExecutorError("azure-identity is not installed; pip install -r requirements.txt") from None
        except Exception as e:  # noqa: BLE001  azure-identity raises several types; none carry the token
            first = str(e).strip().splitlines()[:1]
            raise ExecutorError(
                f"no Power BI token from the app identity ({type(e).__name__}: "
                f"{first[0][:200] if first else 'no detail'})"
            ) from None
        return tok.token, float(tok.expires_on)

    def _client_secret_token(self) -> tuple[str, float]:
        """Client-credentials grant (Entra ID v2 endpoint). The secret goes only into the POST body; neither it nor
        the token is printed, logged or stored. Errors name the Entra error code, not the response body."""
        env = os.environ
        tenant, client, secret = (
            env.get(k, "").strip() for k in ("AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET")
        )
        missing = [
            k
            for k, v in (("AZURE_TENANT_ID", tenant), ("AZURE_CLIENT_ID", client), ("AZURE_CLIENT_SECRET", secret))
            if not v
        ]
        if missing:
            raise ExecutorError(f"service principal not configured: set {', '.join(missing)}")
        body = urllib.parse.urlencode(
            {"grant_type": "client_credentials", "client_id": client, "client_secret": secret, "scope": PBI_SCOPE}
        ).encode()
        url = f"{ENTRA_LOGIN}/{urllib.parse.quote(tenant, safe='')}/oauth2/v2.0/token"
        request = urllib.request.Request(
            url, data=body, method="POST", headers={"Content-Type": "application/x-www-form-urlencoded"}
        )
        try:
            with self._urlopen(request, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read().decode("utf-8", "replace"))
                code = err.get("error") or "error"
                aadsts = (err.get("error_codes") or [""])[0]
            except ValueError:
                code, aadsts = "error", ""
            raise ExecutorError(
                f"Entra ID refused the service principal (HTTP {e.code}, {code}{f', AADSTS{aadsts}' if aadsts else ''})"
            ) from None
        except urllib.error.URLError as e:
            raise ExecutorError(f"Entra ID unreachable: {e.reason}") from None
        token = data.get("access_token")
        if not token:
            raise ExecutorError("Entra ID returned no access token")
        return token, time.time() + float(data.get("expires_in") or 3600)

    _urlopen = staticmethod(urllib.request.urlopen)  # tests replace it; no network in the test suite

    def _az_token(self) -> tuple[str, float]:
        az = shutil.which("az") or shutil.which("az.cmd")
        if not az:
            raise ExecutorError("Azure CLI (az) not found; install it and run az login")
        proc = subprocess.run(
            [az, "account", "get-access-token", "--resource", PBI_RESOURCE, "--output", "json"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            # stderr can be long but holds no token; show only its first line
            first = (proc.stderr or "").strip().splitlines()[:1]
            raise ExecutorError(
                f"az could not get a Power BI token ({first[0] if first else 'no detail'}); run az login"
            )
        data = json.loads(proc.stdout)
        token = data["accessToken"]
        exp = data.get("expires_on")
        if exp:
            return token, float(exp)
        try:
            return token, datetime.strptime(data["expiresOn"], "%Y-%m-%d %H:%M:%S.%f").timestamp()
        except (KeyError, ValueError):
            return token, time.time() + 1800

    def probe(self) -> None:
        """One-row query that proves the token, the workspace access and the executeQueries setting."""
        self.execute_dax(PROBE_DAX)

    def execute_dax(self, dax: str) -> list[dict]:
        body = json.dumps({"queries": [{"query": dax}], "serializerSettings": {"includeNulls": True}}).encode()
        request = urllib.request.Request(
            self.url,
            data=body,
            method="POST",
            headers={"Authorization": f"Bearer {self._access_token()}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:500]
            raise ExecutorError(f"executeQueries returned HTTP {e.code}: {detail}") from None
        except urllib.error.URLError as e:
            raise ExecutorError(f"executeQueries unreachable: {e.reason}") from None
        result = data["results"][0]
        if result.get("error"):
            raise ExecutorError(f"DAX error: {json.dumps(result['error'])[:500]}")
        tables = result.get("tables") or [{}]
        return [{_col(k): v for k, v in row.items()} for row in tables[0].get("rows", [])]

    def run(self, req: MetricRequest) -> MetricResult:
        dax = build_query(req)
        rows = self.execute_dax(dax)
        return shape_rows(req, rows, source=self.name, dax=dax)


def _col(key: str) -> str:
    """'[Current]' -> 'Current'; 'Dim_Channel[Channel]' -> 'Dim_Channel[Channel]' (group-by keeps its table)."""
    return key[1:-1] if key.startswith("[") and key.endswith("]") else key


def month_label(value) -> str | None:
    """executeQueries returns dates as '2026-01-01T00:00:00'; the answer names the month: 'Jan 2026'."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)[:10]).strftime("%b %Y")
    except ValueError:
        return str(value)


def shape_rows(req: MetricRequest, raw: list[dict], source: str, dax: str | None = None) -> MetricResult:
    """Turn executeQueries rows into a MetricResult in report units (rates in percent points)."""
    m = METRICS[req.metric]
    notes: list[str] = []
    if m.kind == "scenario":
        r = raw[0] if raw else {}
        if r.get("valid") is False:
            raise NotAvailable(
                f"MOVE_TOO_LARGE: {req.scenario.from_channel} holds {r.get('base_share_from')}% of "
                f"the budget and a slider goes to 60%."
            )
        values = {k: r.get(k) for k, *_ in SCENARIO_OUTPUTS}
        values.update({k: r.get(k) for k in ("base_share_from", "base_share_to", "new_share_from", "new_share_to")})
        values["status"] = r.get("status")
        if values.get("budget") is not None:
            values["moved_budget"] = req.scenario.share_points / 100 * values["budget"]
        for change, base, out in (
            ("qualified_leads_change", "baseline_qualified_leads", "qualified_leads_change_pct"),
            ("pipeline_change", "baseline_pipeline", "pipeline_change_pct"),
        ):
            if values.get(change) is not None and values.get(base):
                values[out] = values[change] / values[base] * 100
        return MetricResult(request=req, rows=[], source=source, notes=notes, values=values, dax=dax)

    def scale(metric, v, field):
        if v is None:
            return None
        if field in ("current", "comparison") and metric.fraction:
            return v * 100
        if field == "change" and metric.change == "pct":
            return v * 100
        return v

    if m.kind == "bundle":
        r = raw[0] if raw else {}
        rows = []
        for key in OVERVIEW_CARDS:
            c = METRICS[key]
            rows.append(
                Row(
                    c.name,
                    scale(c, r.get(f"{key}|current"), "current"),
                    scale(c, r.get(f"{key}|comparison"), "comparison"),
                    scale(c, r.get(f"{key}|change"), "change"),
                    unit=c.unit,
                )
            )
        return MetricResult(request=req, rows=rows, source=source, notes=notes, dax=dax)

    rows = []
    for r in raw or [{}]:
        if req.slice_by == "campaign":
            label = f"{r.get('Dim_Campaign[Campaign]')} ({r.get('Dim_Campaign[Channel]')})"
        elif req.slice_by == "month":
            label = month_label(r.get("Dim_Date[Month Start]"))
        elif req.slice_by != "none":
            label = next((v for k, v in r.items() if "[" in k), None)
        else:
            label = None
        cur = scale(m, r.get("Current"), "current")
        cmp = scale(m, r.get("Comparison"), "comparison")
        if m.kind == "share":
            chg = change_of("pts", cur, cmp)
        elif req.slice_by == "month":  # the month template returns no Change column
            chg = change_of(m.change, cur, cmp)
        else:
            chg = scale(m, r.get("Change"), "change")
        rows.append(Row(label, cur, cmp, chg))
    return MetricResult(request=req, rows=rows, source=source, notes=notes, dax=dax)


class FallbackExecutor(Executor):
    """Power BI first; on an ExecutorError, the saved data (FixtureExecutor), retrying Power BI later.

    `using_fallback` drives the page banner ("Answers use a saved copy of the report data ..."). NotAvailable
    is an answer, not a failure, so it passes through unchanged.
    """

    def __init__(
        self,
        primary: Executor | None,
        fallback: Executor,
        reason: str = "",
        retry_after_s: float = 600.0,
        clock=time.time,
    ):
        self.primary = primary
        self.fallback = fallback
        self.retry_after_s = retry_after_s
        self.clock = clock
        self.reason = reason
        self._failed_at = clock() if (primary is None or reason) else None
        self._lock = threading.Lock()

    @property
    def using_fallback(self) -> bool:
        with self._lock:
            if self.primary is None or self._failed_at is None:
                return self.primary is None
            return self.clock() - self._failed_at < self.retry_after_s

    @property
    def name(self) -> str:  # type: ignore[override]
        return self.fallback.name if self.using_fallback else self.primary.name

    def _fail(self, err: Exception) -> None:
        with self._lock:
            self._failed_at = self.clock()
            self.reason = str(err)[:300]
        sys.stderr.write(f"executor: Power BI failed, answering from the saved data ({self.reason})\n")

    def run(self, req: MetricRequest) -> MetricResult:
        if not self.using_fallback:
            try:
                return self.primary.run(req)
            except ExecutorError as e:
                self._fail(e)
        return self.fallback.run(req)


def make_executor(kind: str | None = None, cfg=None) -> Executor:
    """Executor from config: ASK_MCI_EXECUTOR (fixture | powerbi), ASK_MCI_FALLBACK (fixture | none),
    ASK_MCI_PROBE (check Power BI at start-up), ASK_MCI_PBI_AUTH (az | identity).

    Local default: fixture, no fallback (a failing powerbi run stops with the error, so the accuracy gate never
    scores saved data as live). Hosted default: powerbi if configured, falling back to the saved data.
    """
    from ask_mci.config import load_config

    cfg = cfg or load_config()
    kind = (kind or cfg.executor).lower()
    if kind == "fixture":
        return FixtureExecutor()
    if kind != "powerbi":
        raise ExecutorError(f"unknown executor {kind!r}: use fixture or powerbi")
    if cfg.fallback == "none":
        return PowerBIRestExecutor(cfg.dataset_id, cfg.workspace_id, auth=cfg.pbi_auth)
    try:
        primary = PowerBIRestExecutor(cfg.dataset_id, cfg.workspace_id, auth=cfg.pbi_auth)
    except ExecutorError as e:
        sys.stderr.write(f"executor: Power BI not configured, answering from the saved data ({e})\n")
        return FallbackExecutor(None, FixtureExecutor(), reason=str(e))
    if cfg.probe:
        try:
            primary.probe()
        except ExecutorError as e:
            sys.stderr.write(f"executor: Power BI probe failed, answering from the saved data ({e})\n")
            return FallbackExecutor(primary, FixtureExecutor(), reason=str(e))
    return FallbackExecutor(primary, FixtureExecutor())
