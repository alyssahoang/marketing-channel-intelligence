"""Bronze -> silver -> gold for the five marketing sources.

One codebase, two runtimes:
  * local:  python src/medallion.py           (tables written as CSV under data/lakehouse/;
            --out <dir> or MCI_LAKEHOUSE_DIR writes them elsewhere)
  * Fabric: the notebooks in fabric/notebooks import this module and pass a FabricLake,
            which reads Files/bronze/<source>/<load_date>/ and writes Delta tables.

The data is ~100k rows, so pandas on a single node is the right-sized engine; Spark
would add start-up time and cost without a benefit at this volume.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

UNATTRIBUTED = "UNATTRIBUTED"
MODELS = ["First Touch", "Last Touch", "Linear"]
SOURCE_SYSTEMS = {
    "google_ads": "Google Ads",
    "linkedin_ads": "LinkedIn Ads",
    "eloqua": "Eloqua",
    "salesforce": "Salesforce",
    "salesforce_api": "Salesforce (REST API)",
    "sap_erp": "SAP ERP",
    "reference": "Reference",
}
HISTORY_START = pd.Timestamp("2023-12-01")  # first day any source holds data
REPORT_START = pd.Timestamp("2024-01-01")  # report window: calendar years 2024 to 2026 year to date
REVENUE_START = pd.Timestamp("2025-01-01")  # won deals, billed revenue and ROMI are complete from here; 2024 ramps up
REPORT_END = pd.Timestamp("2026-11-30")
# Report channel groups (owner, 2 Dec): one offline channel, one partner channel, the rest online.
CHANNEL_GROUP_OVERRIDES = {
    "Trade Shows & Events": "Offline",
    "Partner Referral": "Partner",
    "Unattributed": "Unattributed",
}
CHANNEL_GROUPS = ("Online", "Offline", "Partner", "Unattributed")


def channel_group(channel: pd.Series) -> pd.Series:
    """Online / Offline / Partner (+ Unattributed). Replaces the reference file's older Paid Media / Owned & Partner /
    Events split, which the report no longer uses."""
    return channel.map(CHANNEL_GROUP_OVERRIDES).fillna("Online")


# ============================================================== storage adapters
class LocalLake:
    """Reads data/sources/<source>/, writes tables as CSV under data/lakehouse/."""

    def __init__(self, root: Path, tables: Path | None = None):
        self.sources = root / "data" / "sources"
        self.tables = tables or root / "data" / "lakehouse"
        self.tables.mkdir(parents=True, exist_ok=True)

    def source_dir(self, source: str) -> Path:
        return self.sources / source

    def write(self, name: str, df: pd.DataFrame) -> None:
        df.to_csv(self.tables / f"{name}.csv", index=False)

    def read_existing(self, name: str) -> pd.DataFrame | None:
        p = self.tables / f"{name}.csv"
        return pd.read_csv(p, dtype=str, keep_default_na=False) if p.exists() else None


def to_arrow_for_delta(df: pd.DataFrame):
    """Arrow table Delta accepts: a column with no values (e.g. in an empty exceptions table) becomes text, not Null."""
    import pyarrow as pa

    tbl = pa.Table.from_pandas(df, preserve_index=False)
    schema = pa.schema([f.with_type(pa.string()) if pa.types.is_null(f.type) else f for f in tbl.schema])
    return tbl.cast(schema)


class FabricLake:
    """Default-lakehouse paths inside a Fabric notebook; tables written as Delta."""

    def __init__(
        self,
        load_date: str,
        base: str = "/lakehouse/default",
        table_uri: str | None = None,
        storage_options: dict | None = None,
    ):
        """base: local mount, used to read Files and list tables.
        table_uri: abfss://<ws>@onelake.dfs.fabric.microsoft.com/<lakehouse>/Tables, used to read and write Delta;
        the local mount cannot commit Delta writes (it refuses the rename a commit needs)."""
        self.base, self.load_date = Path(base), load_date
        # a schema-enabled lakehouse keeps tables under Tables/<schema>/; tables at Tables/ root would be "Unidentified"
        dbo = self.base / "Tables" / "dbo"
        self.tables = dbo if dbo.exists() else self.base / "Tables"
        self.table_uri = (table_uri.rstrip("/") + ("/dbo" if dbo.exists() else "")) if table_uri else str(self.tables)
        self.storage_options = storage_options

    def _uri(self, name: str) -> str:
        return f"{self.table_uri}/{name}"

    def source_dir(self, source: str) -> Path:
        return self.base / "Files" / "bronze" / source / self.load_date

    def write(self, name: str, df: pd.DataFrame) -> None:
        from deltalake import write_deltalake  # preinstalled in Fabric Python notebooks

        df = df.copy()
        for col in df.select_dtypes(include=["datetime", "datetimetz"]).columns:
            # every timestamp here is a calendar date; store it as Delta DATE, which Direct Lake reads natively
            df[col] = df[col].dt.date.astype(object).where(df[col].notna(), None)
        write_deltalake(
            self._uri(name),
            to_arrow_for_delta(df),
            mode="overwrite",
            schema_mode="overwrite",
            storage_options=self.storage_options,
        )

    def read(self, name: str) -> pd.DataFrame:
        from deltalake import DeltaTable

        return DeltaTable(self._uri(name), storage_options=self.storage_options).to_pandas()

    def read_existing(self, name: str) -> pd.DataFrame | None:
        return self.read(name).astype(str) if (self.tables / name).exists() else None

    def read_prefix(self, *prefixes: str) -> dict[str, pd.DataFrame]:
        """Every Delta table whose name starts with one of the prefixes."""
        names = sorted(p.name for p in self.tables.iterdir() if p.name.startswith(prefixes))
        return {n: self.read(n) for n in names}


def snake(col: str) -> str:
    """'Campaign ID' -> campaign_id, 'CurrencyIsoCode' -> currency_iso_code, 'Tax_ID__c' -> tax_id_c."""
    col = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(col))
    return re.sub(r"[^0-9a-zA-Z]+", "_", col).strip("_").lower()


def _tag(df: pd.DataFrame, source: str, file: str, at: str) -> pd.DataFrame:
    df = df.astype(str)
    df.columns = [snake(c) for c in df.columns]  # Delta and the SQL endpoint reject spaces and dots
    df["_source_system"] = SOURCE_SYSTEMS[source]
    df["_file_name"] = file
    df["_ingested_at"] = at
    return df


# ============================================================== bronze
def bronze(lake, crm_client=None, incremental: bool = True) -> dict[str, pd.DataFrame]:
    """Land every source as delivered: values untouched and all text; only column names are made safe.

    With crm_client (a crm_api.RestClient), the six Salesforce objects come from the REST API instead
    of CSV exports. Incremental mode asks only for rows whose SystemModstamp is after the newest one
    already in bronze, then merges them in by Id (newest version wins).
    """
    at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    b: dict[str, pd.DataFrame] = {}

    p = lake.source_dir("google_ads") / "campaign_report_daily.csv"
    b["bronze_google_ads"] = _tag(
        pd.read_csv(p, skiprows=2, dtype=str, keep_default_na=False), "google_ads", p.name, at
    )

    frames = []
    for p in sorted(lake.source_dir("linkedin_ads").glob("*.csv")):
        frames.append(
            _tag(
                pd.read_csv(p, skiprows=3, dtype=str, keep_default_na=False, encoding="utf-8-sig"),
                "linkedin_ads",
                p.name,
                at,
            )
        )
    b["bronze_linkedin_ads"] = pd.concat(frames, ignore_index=True)

    for kind in ("contacts", "activities"):
        frames = []
        for p in sorted(lake.source_dir("eloqua").glob(f"{kind}_page_*.json")):
            page = json.loads(p.read_text(encoding="utf-8"))
            df = pd.DataFrame(page["elements"])
            for col in df.columns:  # nested objects stay as JSON text in bronze
                if df[col].map(lambda v: isinstance(v, (dict, list))).any():
                    df[col] = df[col].map(json.dumps)
            frames.append(_tag(df, "eloqua", p.name, at))
        b[f"bronze_eloqua_{kind}"] = pd.concat(frames, ignore_index=True)

    if crm_client is None:
        for obj in ("Account", "Campaign", "Lead", "Contact", "Opportunity", "CampaignMember"):
            p = lake.source_dir("salesforce") / f"{obj}.csv"
            b[f"bronze_sfdc_{obj.lower()}"] = _tag(
                pd.read_csv(p, dtype=str, keep_default_na=False), "salesforce", p.name, at
            )
    else:
        b.update(_bronze_crm_from_api(lake, crm_client, incremental, at))

    p = lake.source_dir("sap_erp") / "erp_extract.xlsx"
    for sheet, name in (
        ("Customer_Master", "customer_master"),
        ("Billing_Documents", "billing"),
        ("Marketing_Program_Costs", "marketing_costs"),
    ):
        df = pd.read_excel(p, sheet_name=sheet, dtype=str, keep_default_na=False)
        b[f"bronze_erp_{name}"] = _tag(df, "sap_erp", f"{p.name}#{sheet}", at)

    for p in sorted(lake.source_dir("reference").glob("*.csv")):
        b[f"bronze_ref_{p.stem}"] = _tag(pd.read_csv(p, dtype=str, keep_default_na=False), "reference", p.name, at)
    return b


def _bronze_crm_from_api(lake, client, incremental: bool, at: str) -> dict[str, pd.DataFrame]:
    import crm_api

    names = {obj: f"bronze_sfdc_{obj.lower()}" for obj in crm_api.OBJECTS}
    existing = {obj: lake.read_existing(n) for obj, n in names.items()} if incremental else {}
    since = {
        obj: pd.to_datetime(df.system_modstamp, utc=True, format="ISO8601").max().isoformat()
        for obj, df in existing.items()
        if df is not None and len(df) and "system_modstamp" in df.columns
    }
    frames, log = crm_api.pull_crm(client, since)
    out = {}
    for obj, df in frames.items():
        new = _tag(df, "salesforce_api", crm_api.OBJECTS[obj], at) if len(df) else None
        old = existing.get(obj)
        merged = pd.concat([d for d in (old, new) if d is not None], ignore_index=True)
        out[names[obj]] = merged.drop_duplicates("id", keep="last").reset_index(drop=True)
        next(e for e in log if e["object"] == obj)["rows_in_bronze"] = len(out[names[obj]])
    out["ctl_api_pull_log"] = pd.DataFrame(log)
    return out


# ============================================================== silver helpers
LEGAL = r"\b(gmbh|ag|sas|b\.?v\.?|ab|ltd|ltda|pvt|k\.?k\.?|inc|llc|corp|co|pty|pte)\b\.?"


def norm_name(s: pd.Series) -> pd.Series:
    s = s.str.lower().str.replace("&", " and ", regex=False)
    s = s.str.replace(LEGAL, " ", regex=True).str.replace(r"[^a-z0-9 ]", " ", regex=True)
    return s.str.split().str.join(" ")


def norm_code(s: pd.Series) -> pd.Series:
    return s.str.strip().str.upper()


def to_num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.str.replace(",", "", regex=False).replace({"": None, "--": None}), errors="coerce")


def fx_convert(df, amount_col, cur_col, date_col, fx, out_col="amount_usd"):
    m = df.merge(fx, left_on=[date_col, cur_col], right_on=["rate_date", "currency"], how="left", suffixes=("", "_fx"))
    m[out_col] = m[amount_col] * m["usd_per_unit"]
    return m.drop(columns=[c for c in ("rate_date", "currency_fx", "usd_per_unit") if c in m.columns])


# ============================================================== silver
def silver(b: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    s: dict[str, pd.DataFrame] = {}

    # ---- reference
    fx = b["bronze_ref_fx_rates_daily"]
    fx = pd.DataFrame(
        {
            "rate_date": pd.to_datetime(fx.rate_date),
            "currency": fx.currency,
            "usd_per_unit": fx.usd_per_unit.astype(float),
        }
    )
    s["silver_fx_rate"] = fx
    tax = b["bronze_ref_channel_taxonomy"]
    taxonomy = {f: dict(zip(g.raw_value, g.channel, strict=True)) for f, g in tax.groupby("raw_field")}
    regions = b["bronze_ref_country_region"].set_index("country").region.to_dict()
    ph = b["bronze_ref_product_hierarchy"]
    s["silver_product_hierarchy"] = ph[
        ["material_group", "product_category", "business_line", "business_segment"]
    ].copy()
    products = ph.drop_duplicates("product_category").set_index("product_category")[
        ["business_line", "business_segment"]
    ]
    mat_to_cat = ph.set_index("material_group").product_category.to_dict()
    cust_seg = b["bronze_ref_customer_segment"].set_index("customer_segment").business_segment.to_dict()
    s["silver_channel"] = b["bronze_ref_channel_dim"][["channel", "channel_group", "sort_order"]].astype(
        {"sort_order": int}
    )

    # ---- CRM campaigns: conform the free-text channel field through the taxonomy
    c = b["bronze_sfdc_campaign"]
    camp = pd.DataFrame(
        {
            "campaign_id": c.id,
            "campaign_name": c.name,
            "campaign_type": c.type,
            "channel_raw": c.campaign_channel_c,
            "channel": c.campaign_channel_c.str.strip().str.lower().map(taxonomy["crm_campaign_channel"]),
            "campaign_code": norm_code(c.utm_code_c),
            "product_category": c.product_category_c,
            "business_line": c.product_category_c.map(products.business_line),
            "business_segment": c.product_category_c.map(products.business_segment),
            "target_segment": c.target_segment_c,
            "campaign_region": c.region_c,
            "start_date": pd.to_datetime(c.start_date),
            "end_date": pd.to_datetime(c.end_date),
            "budgeted_cost": to_num(c.budgeted_cost),
            "status": c.status,
        }
    )
    s["silver_campaign"] = camp
    code_to_id = dict(zip(camp.campaign_code, camp.campaign_id, strict=True))

    # ---- paid media: Google Ads (USD) + LinkedIn (USD/EUR/GBP)
    g = b["bronze_google_ads"]
    g = g[~g.day.str.startswith("Total")]
    google = pd.DataFrame(
        {
            "spend_date": pd.to_datetime(g.day),
            "platform": "Google Ads",
            "platform_campaign_id": g.campaign_id,
            "campaign_code": norm_code(g.final_url_suffix.str.extract(r"utm_campaign=([^&]*)", expand=False)),
            "currency": g.currency_code,
            "spend_local": to_num(g.cost),
            "impressions": to_num(g.impr),
            "clicks": to_num(g.clicks),
            "mapping_method": "utm_campaign",
        }
    )
    li = b["bronze_linkedin_ads"]
    overrides = b["bronze_ref_campaign_mapping_overrides"]
    ov = dict(zip(overrides.platform_campaign_id, overrides.crm_campaign_code, strict=True))
    li_code = li.campaign_name.str.extract(r"^(MCI-[A-Z]+-[A-Z]+-[A-Z]+-\d{2})", expand=False)
    linkedin = pd.DataFrame(
        {
            "spend_date": pd.to_datetime(li.start_date_in_utc, format="%m/%d/%Y"),
            "platform": "LinkedIn Ads",
            "platform_campaign_id": li.campaign_id,
            "campaign_code": norm_code(li_code.fillna(li.campaign_id.map(ov)).fillna("")),
            "currency": li.currency,
            "spend_local": to_num(li.total_spent),
            "impressions": to_num(li.impressions),
            "clicks": to_num(li.clicks),
            "mapping_method": np.where(li_code.notna(), "campaign name code", "override table"),
        }
    )
    ads = fx_convert(
        pd.concat([google, linkedin], ignore_index=True), "spend_local", "currency", "spend_date", fx, "spend_usd"
    )

    # ---- programme costs booked in ERP against WBS elements
    k = b["bronze_erp_marketing_costs"]
    costs = pd.DataFrame(
        {
            "spend_date": pd.to_datetime(k.posting_date).dt.normalize(),
            "platform": "SAP ERP",
            "platform_campaign_id": k.wbs_element,
            "campaign_code": norm_code(k.wbs_element.str.removeprefix("MKT-")),
            "currency": k.currency,
            "spend_local": to_num(k.amount),
            "impressions": 0,
            "clicks": 0,
            "mapping_method": "WBS element",
        }
    )
    costs = fx_convert(costs, "spend_local", "currency", "spend_date", fx, "spend_usd")
    spend = pd.concat([ads, costs], ignore_index=True)
    spend["campaign_id"] = spend.campaign_code.map(code_to_id)
    s["silver_marketing_spend"] = spend[spend.campaign_id.notna()].reset_index(drop=True)
    s["exceptions_spend"] = spend[spend.campaign_id.isna()].reset_index(drop=True)

    # ---- accounts: fill missing region from country, normalise name for the ERP crosswalk
    a = b["bronze_sfdc_account"]
    emp = to_num(a.number_of_employees)
    acct = pd.DataFrame(
        {
            "account_id": a.id,
            "account_name": a.name,
            "country": a.billing_country,
            "region": a.region_c.replace("", None).fillna(a.billing_country.map(regions)),
            "region_filled_from_country": a.region_c.eq(""),
            "customer_segment": a.segment_c,
            "business_segment": a.segment_c.map(cust_seg),
            "employees": emp,
            "size_tier": np.select([emp > 5000, emp > 500], ["Enterprise", "Mid-Market"], "SMB"),
            "tax_id": a.tax_id_c.replace("", None),
            "name_norm": norm_name(a.name),
        }
    )
    s["silver_account"] = acct

    # ---- ERP customer -> CRM account crosswalk: tax ID first, then normalised name + country
    cm = b["bronze_erp_customer_master"]
    cust = pd.DataFrame(
        {
            "erp_customer": cm.customer,
            "erp_name": cm.name_1,
            "country": cm.country,
            "vat": cm.vat_registration_no.replace("", None),
            "name_norm": norm_name(cm.name_1),
        }
    )
    by_tax = cust.merge(
        acct[acct.tax_id.notna()][["tax_id", "account_id"]], left_on="vat", right_on="tax_id", how="left"
    )
    by_name = cust.merge(
        acct[["name_norm", "country", "account_id"]].drop_duplicates(["name_norm", "country"]),
        on=["name_norm", "country"],
        how="left",
    )
    xref = cust[["erp_customer", "erp_name", "country"]].copy()
    xref["account_id"] = by_tax.account_id.values
    xref["match_method"] = np.where(xref.account_id.notna(), "tax id", None)
    fill = xref.account_id.isna() & pd.Series(by_name.account_id.notna().values, index=xref.index)
    xref.loc[fill, "account_id"] = by_name.account_id.values[fill.values]
    xref.loc[fill, "match_method"] = "normalised name + country"
    xref["match_method"] = xref.match_method.fillna("unmatched")
    s["xref_account"] = xref
    s["exceptions_account"] = xref[xref.account_id.isna()].reset_index(drop=True)

    # ---- leads and opportunities
    lead = b["bronze_sfdc_lead"]
    lead = pd.DataFrame(
        {
            "lead_id": lead.id,
            "email_norm": lead.email.str.strip().str.lower(),
            "account_id": lead.matched_account_c,
            "created_date": pd.to_datetime(lead.created_date.str[:10]),
            "status": lead.status,
            "lead_source_raw": lead.lead_source,
            "lead_source_channel": lead.lead_source.str.strip().str.lower().map(taxonomy["crm_lead_source"]),
            "is_qualified": lead.qualified_date_c.ne(""),
            "qualified_date": pd.to_datetime(lead.qualified_date_c.replace("", None)),
            "is_converted": lead.is_converted.str.lower().eq("true"),
            "opportunity_id": lead.converted_opportunity_id.replace("", None),
        }
    )
    s["silver_lead"] = lead

    o = b["bronze_sfdc_opportunity"]
    opp = pd.DataFrame(
        {
            "opportunity_id": o.id,
            "opportunity_number": o.opportunity_number_c,
            "opportunity_name": o.name,
            "account_id": o.account_id,
            "stage": o.stage_name,
            "is_closed": o.is_closed.str.lower().eq("true"),
            "is_won": o.is_won.str.lower().eq("true"),
            "amount_local": to_num(o.amount),
            "currency": o.currency_iso_code,
            "created_date": pd.to_datetime(o.created_date.str[:10]),
            "close_date": pd.to_datetime(o.close_date),
            "product_category": o.product_category_c,
            "business_line": o.product_category_c.map(products.business_line),
            "business_segment": o.product_category_c.map(products.business_segment),
        }
    )
    opp = fx_convert(opp, "amount_local", "currency", "created_date", fx, "amount_usd")
    s["silver_opportunity"] = opp

    # ---- identity: Eloqua contacts -> CRM leads on normalised email
    ec = b["bronze_eloqua_contacts"]
    contacts = pd.DataFrame({"eloqua_contact_id": ec.id, "email_norm": ec.email_address.str.strip().str.lower()})
    contacts["is_duplicate"] = contacts.duplicated("email_norm")
    ident = contacts.merge(lead.drop_duplicates("email_norm")[["email_norm", "lead_id"]], on="email_norm", how="left")
    s["map_identity"] = ident
    s["exceptions_identity"] = ident[ident.lead_id.isna()].reset_index(drop=True)

    # ---- touches: Eloqua activities (campaign object or UTM) + CRM campaign members
    ea = b["bronze_eloqua_activities"]
    contact_id = ea.contact.map(lambda v: json.loads(v)["id"])
    crm_cid = ea.campaign.map(lambda v: (json.loads(v) or {}).get("crmCampaignId") if v not in ("", "None") else None)
    utm = ea.details.map(lambda v: next((d["Value"] for d in json.loads(v) if d["Key"] == "utm_campaign"), None))
    el = pd.DataFrame(
        {
            "touch_id": "ELQ-" + ea.id,
            "eloqua_contact_id": contact_id,
            "touch_date": pd.to_datetime(ea.activity_date.astype("int64"), unit="s").dt.normalize(),
            "touch_type": ea.activity_type,
            "source_system": "Eloqua",
            "campaign_id": crm_cid.fillna(norm_code(utm.fillna("")).map(code_to_id)),
            "campaign_resolution": np.where(crm_cid.notna(), "Eloqua campaign -> CRM ID", "utm_campaign code"),
        }
    )
    el = el.merge(ident[["eloqua_contact_id", "lead_id"]], on="eloqua_contact_id", how="left")
    mem = b["bronze_sfdc_campaignmember"]
    crm_t = pd.DataFrame(
        {
            "touch_id": "CM-" + mem.id,
            "eloqua_contact_id": None,
            "touch_date": pd.to_datetime(mem.first_responded_date),
            "touch_type": mem.status,
            "source_system": "Salesforce",
            "campaign_id": mem.campaign_id,
            "campaign_resolution": "CRM campaign member",
            "lead_id": mem.lead_id,
        }
    )
    touch = pd.concat([el, crm_t], ignore_index=True)
    ok = touch.lead_id.notna() & touch.campaign_id.notna()
    s["silver_touch"] = touch[ok].reset_index(drop=True)
    s["exceptions_touch"] = touch[~ok].reset_index(drop=True)

    # ---- ERP billing -> CRM account (crosswalk) and opportunity (customer reference)
    bl = b["bronze_erp_billing"]
    cat = bl.material_group.map(mat_to_cat)
    bill = pd.DataFrame(
        {
            "billing_document": bl.billing_document,
            "billing_date": pd.to_datetime(bl.billing_date).dt.normalize(),
            "erp_customer": bl.sold_to,
            "sales_order": bl.sales_order,
            "opportunity_number": bl.customer_reference.str.extract(r"(OPP-\d{6})", expand=False),
            "material_group": bl.material_group,
            "product_category": cat,
            "business_line": cat.map(products.business_line),
            "business_segment": cat.map(products.business_segment),
            "net_local": to_num(bl.net_value),
            "currency": bl.currency,
        }
    )
    bill = fx_convert(bill, "net_local", "currency", "billing_date", fx, "net_usd")
    bill = bill.merge(xref[["erp_customer", "account_id"]], on="erp_customer", how="left")
    bill = bill.merge(opp[["opportunity_number", "opportunity_id"]], on="opportunity_number", how="left")
    s["silver_billing"] = bill
    s["exceptions_billing"] = bill[bill.opportunity_id.isna() | bill.account_id.isna()].reset_index(drop=True)
    return s


# ============================================================== gold
def gold(s: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    g: dict[str, pd.DataFrame] = {}
    camp, lead, opp, touch = s["silver_campaign"], s["silver_lead"], s["silver_opportunity"], s["silver_touch"]

    dates = pd.date_range(HISTORY_START, "2027-12-31", freq="D")
    g["dim_date"] = pd.DataFrame(
        {
            "date": dates,
            "year": dates.year,
            "quarter": "Q" + dates.quarter.astype(str),
            "year_quarter": dates.year.astype(str) + " Q" + dates.quarter.astype(str),
            "month_start": dates.to_period("M").to_timestamp(),
            "month_label": dates.strftime("%b %Y"),
            "year_month": dates.year * 100 + dates.month,
            "is_in_reporting_period": (dates >= REPORT_START) & (dates <= REPORT_END),
            "is_revenue_complete": (dates >= REVENUE_START) & (dates <= REPORT_END),
            "is_complete_quarter": (dates.to_period("Q").end_time.normalize() <= REPORT_END) & (dates >= REPORT_START),
        }
    )

    ch = s["silver_channel"].copy()
    ch.loc[len(ch)] = ["Unattributed", "Unattributed", 99]
    ch["channel_group"] = channel_group(ch.channel)
    g["dim_channel"] = ch

    dc = camp[
        [
            "campaign_id",
            "campaign_name",
            "campaign_code",
            "campaign_type",
            "channel",
            "business_segment",
            "business_line",
            "product_category",
            "target_segment",
            "campaign_region",
            "start_date",
            "end_date",
        ]
    ].copy()
    dc.loc[len(dc)] = [
        UNATTRIBUTED,
        "Unattributed",
        UNATTRIBUTED,
        "None",
        "Unattributed",
        "Unattributed",
        "Unattributed",
        "Unattributed",
        "All",
        "Global",
        pd.NaT,
        pd.NaT,
    ]
    g["dim_campaign"] = dc
    g["dim_account"] = s["silver_account"][
        ["account_id", "account_name", "country", "region", "customer_segment", "business_segment", "size_tier"]
    ]
    g["dim_attribution_model"] = pd.DataFrame({"attribution_model": MODELS, "sort_order": [1, 2, 3]})

    sp = s["silver_marketing_spend"]
    g["fact_spend"] = sp[["spend_date", "campaign_id", "platform", "spend_usd", "impressions", "clicks"]].assign(
        impressions=lambda d: d.impressions.fillna(0).astype("int64"),
        clicks=lambda d: d.clicks.fillna(0).astype("int64"),
    )

    g["fact_touch"] = touch[["touch_id", "lead_id", "campaign_id", "touch_date", "touch_type", "source_system"]]

    # lead source = earliest resolved touch on or before the day after the lead was created
    t = touch.merge(lead[["lead_id", "created_date"]], on="lead_id")
    t = t[t.touch_date <= t.created_date + pd.Timedelta(days=1)].sort_values(["lead_id", "touch_date", "touch_id"])
    src = t.drop_duplicates("lead_id")[["lead_id", "campaign_id"]].rename(columns={"campaign_id": "source_campaign_id"})
    fl = lead.merge(src, on="lead_id", how="left")
    fl["source_campaign_id"] = fl.source_campaign_id.fillna(UNATTRIBUTED)
    g["fact_lead"] = fl[
        [
            "lead_id",
            "account_id",
            "created_date",
            "source_campaign_id",
            "status",
            "is_qualified",
            "qualified_date",
            "is_converted",
            "opportunity_id",
            "lead_source_channel",
        ]
    ]

    rev = (
        s["silver_billing"]
        .groupby("opportunity_id", as_index=False)
        .net_usd.sum()
        .rename(columns={"net_usd": "billed_revenue_usd"})
    )
    fo = opp.merge(lead[["lead_id", "opportunity_id"]].dropna(), on="opportunity_id", how="left")
    fo = fo.merge(fl[["lead_id", "source_campaign_id"]], on="lead_id", how="left").merge(
        rev, on="opportunity_id", how="left"
    )
    fo["source_campaign_id"] = fo.source_campaign_id.fillna(UNATTRIBUTED)
    fo["billed_revenue_usd"] = fo.billed_revenue_usd.fillna(0.0)
    g["fact_opportunity"] = fo[
        [
            "opportunity_id",
            "opportunity_number",
            "account_id",
            "lead_id",
            "source_campaign_id",
            "created_date",
            "close_date",
            "stage",
            "is_closed",
            "is_won",
            "business_segment",
            "business_line",
            "product_category",
            "amount_usd",
            "billed_revenue_usd",
        ]
    ]

    b = s["silver_billing"]
    g["fact_revenue"] = b[
        [
            "billing_document",
            "billing_date",
            "account_id",
            "opportunity_id",
            "business_segment",
            "business_line",
            "product_category",
            "material_group",
            "net_usd",
        ]
    ]

    # attribution: touches of the opportunity's lead up to the opportunity creation date
    ot = touch.merge(fo[["opportunity_id", "lead_id", "created_date"]], on="lead_id")
    ot = ot[ot.touch_date <= ot.created_date].sort_values(["opportunity_id", "touch_date", "touch_id"])
    first = ot.drop_duplicates("opportunity_id", keep="first").assign(attribution_model="First Touch", weight=1.0)
    last = ot.drop_duplicates("opportunity_id", keep="last").assign(attribution_model="Last Touch", weight=1.0)
    lin = ot.assign(attribution_model="Linear", weight=1.0 / ot.groupby("opportunity_id").touch_id.transform("count"))
    att = pd.concat([first, last, lin])[["opportunity_id", "campaign_id", "attribution_model", "weight"]]
    missing = fo.loc[~fo.opportunity_id.isin(ot.opportunity_id), ["opportunity_id"]]
    att = pd.concat([att] + [missing.assign(campaign_id=UNATTRIBUTED, attribution_model=m, weight=1.0) for m in MODELS])
    att = att.groupby(["opportunity_id", "campaign_id", "attribution_model"], as_index=False).weight.sum()
    att = att.merge(
        fo[
            ["opportunity_id", "account_id", "created_date", "close_date", "is_won", "amount_usd", "billed_revenue_usd"]
        ],
        on="opportunity_id",
    )
    att["attributed_pipeline_usd"] = att.weight * att.amount_usd
    att["attributed_revenue_usd"] = att.weight * att.billed_revenue_usd
    att["attributed_won_opps"] = att.weight * att.is_won
    g["agg_campaign_day"] = campaign_day(g["fact_lead"], g["fact_opportunity"])
    g["fact_attribution"] = att.rename(columns={"created_date": "opp_created_date", "close_date": "opp_close_date"})[
        [
            "opportunity_id",
            "campaign_id",
            "attribution_model",
            "account_id",
            "opp_created_date",
            "opp_close_date",
            "weight",
            "attributed_pipeline_usd",
            "attributed_revenue_usd",
            "attributed_won_opps",
        ]
    ]
    return g


CONVERSION_WINDOW_DAYS = 60  # a qualified lead has 60 days to become an opportunity (QL-to-Opportunity Rate)
CAMPAIGN_DAY_COUNTS = ["leads", "leads_qualified", "eligible_qls", "converted_qls", "closed_deals", "won_deals"]


def _flag(s: pd.Series) -> pd.Series:
    """True/False from bool, 0/1 or 'True'/'False' text (CSV and Delta round trips)."""
    return s.astype(str).str.strip().str.lower().isin(["true", "1", "1.0"])


def campaign_day(fl: pd.DataFrame, fo: pd.DataFrame) -> pd.DataFrame:
    """agg_campaign_day: one row per source campaign and day with the additive counts behind the Page 2 rates, so the
    report sums a small table instead of following every lead and deal at query time. Each count sits on the date its
    report measure filters by, so a date window over this table returns exactly what the measure returned:
      leads, leads_qualified        lead created date (Campaign Qualification Rate: created Jan-Sep, qualified or not)
      eligible_qls, converted_qls   qualified date + 60 days, the day the lead's 60-day window closes (QL-to-Opp. Rate:
                                    eligible in [start, end] = qualified in [start - 60, end - 60])
      closed_deals, won_deals       opportunity close date, marketing-sourced opportunities only (Closed-Won Rate)
    Every lead and deal keeps its source campaign, including UNATTRIBUTED; the report filters marketing campaigns."""
    w = pd.Timedelta(days=CONVERSION_WINDOW_DAYS)
    lead = pd.DataFrame(
        {
            "campaign_id": fl.source_campaign_id.values,
            "created": pd.to_datetime(fl.created_date).values,
            "qualified": pd.to_datetime(fl.qualified_date).values,
            "is_qualified": _flag(fl.is_qualified).values,
            "opportunity_id": fl.opportunity_id.values,
        }
    )
    opp_created = fo[["opportunity_id", "created_date"]].dropna(subset=["opportunity_id"])
    opp_created = opp_created.assign(opp_created=pd.to_datetime(opp_created.created_date))
    lead = lead.merge(opp_created[["opportunity_id", "opp_created"]], on="opportunity_id", how="left")
    lead["converted"] = lead.qualified.notna() & lead.opp_created.notna() & (lead.opp_created <= lead.qualified + w)

    created = lead.groupby(["campaign_id", "created"]).agg(
        leads=("is_qualified", "size"), leads_qualified=("is_qualified", "sum")
    )
    created.index.names = ["campaign_id", "date"]
    ql = lead[lead.qualified.notna()].assign(date=lambda d: d.qualified + w)
    eligible = ql.groupby(["campaign_id", "date"]).agg(
        eligible_qls=("converted", "size"), converted_qls=("converted", "sum")
    )

    sourced = fo.source_campaign_id != UNATTRIBUTED
    deals = pd.DataFrame(
        {
            "campaign_id": fo.source_campaign_id.values,
            "date": pd.to_datetime(fo.close_date).values,
            "closed_deals": (_flag(fo.is_closed) & sourced).values,
            "won_deals": (_flag(fo.is_won) & sourced).values,
        }
    )
    deals = (
        deals[deals.closed_deals | deals.won_deals]
        .groupby(["campaign_id", "date"])[["closed_deals", "won_deals"]]
        .sum()
    )

    out = pd.concat([created, eligible, deals], axis=1).fillna(0).reset_index()
    out[CAMPAIGN_DAY_COUNTS] = out[CAMPAIGN_DAY_COUNTS].astype("int64")
    return out.sort_values(["campaign_id", "date"]).reset_index(drop=True)[
        ["campaign_id", "date"] + CAMPAIGN_DAY_COUNTS
    ]


# ============================================================== validation
def validate(b, s, g, truth: dict | None = None) -> dict[str, pd.DataFrame]:
    run_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []

    def check(name, layer, ok, expected, actual, info=False):
        rows.append(
            dict(
                check_name=name,
                layer=layer,
                status="INFO" if info else ("PASS" if ok else "FAIL"),
                expected=str(expected),
                actual=str(actual),
                run_at=run_at,
            )
        )

    gb = b["bronze_google_ads"]
    footer = to_num(gb.loc[gb.day.str.startswith("Total"), "cost"]).sum()
    body = to_num(gb.loc[~gb.day.str.startswith("Total"), "cost"]).sum()
    check(
        "Google Ads export complete (footer total = sum of rows)",
        "bronze",
        abs(footer - body) < 1,
        f"{footer:,.2f}",
        f"{body:,.2f}",
    )

    sp_all = len(s["silver_marketing_spend"]) + len(s["exceptions_spend"])
    check(
        "Spend rows mapped to a CRM campaign",
        "silver",
        len(s["exceptions_spend"]) == 0,
        "100%",
        f"{len(s['silver_marketing_spend']) / sp_all:.2%}",
    )
    check(
        "Every campaign maps to a channel and business segment",
        "silver",
        bool(s["silver_campaign"][["channel", "business_segment"]].notna().all().all()),
        "100%",
        f"{s['silver_campaign'][['channel', 'business_segment']].notna().all(axis=1).mean():.2%}",
    )
    ident = s["map_identity"]
    canon = ident[~ident.is_duplicate]
    rate = canon.lead_id.notna().mean()
    check("Eloqua contacts resolved to a CRM lead", "silver", rate >= 0.95, ">= 95%", f"{rate:.2%}")
    check(
        "Eloqua duplicate contacts merged on normalised email",
        "silver",
        True,
        "-",
        f"{int(ident.is_duplicate.sum())} duplicates",
        info=True,
    )
    billed = set(s["silver_billing"].erp_customer)
    xb = s["xref_account"][s["xref_account"].erp_customer.isin(billed)]
    rate = xb.account_id.notna().mean()
    check("Billed ERP customers matched to a CRM account", "silver", rate >= 0.98, ">= 98%", f"{rate:.2%}")
    check(
        "ERP crosswalk by method (billed customers)",
        "silver",
        True,
        "-",
        "; ".join(f"{k}: {v}" for k, v in xb.match_method.value_counts().items()),
        info=True,
    )
    rate = s["silver_billing"].opportunity_id.notna().mean()
    check("Billing lines linked to a CRM opportunity", "silver", rate >= 0.95, ">= 95%", f"{rate:.2%}")
    check(
        "Billing lines mapped to a product line",
        "silver",
        bool(s["silver_billing"].business_line.notna().all()),
        "100%",
        f"{s['silver_billing'].business_line.notna().mean():.2%}",
    )
    check(
        "Touches resolved to lead and campaign",
        "silver",
        True,
        "-",
        f"{len(s['silver_touch']) / (len(s['silver_touch']) + len(s['exceptions_touch'])):.2%}",
        info=True,
    )

    fl = g["fact_lead"]
    fl_src = fl.merge(
        g["dim_campaign"][["campaign_id", "channel"]], left_on="source_campaign_id", right_on="campaign_id"
    )
    known = fl_src[fl_src.lead_source_channel.notna() & (fl_src.channel != "Unattributed")]
    check(
        "CRM LeadSource agrees with first-touch channel",
        "gold",
        True,
        "-",
        f"{(known.lead_source_channel == known.channel).mean():.1%}",
        info=True,
    )

    w = g["fact_attribution"].groupby(["opportunity_id", "attribution_model"]).weight.sum()
    check(
        "Attribution weights sum to 1 per opportunity and model",
        "gold",
        bool(np.allclose(w, 1.0)),
        "1.0",
        f"min {w.min():.6f} max {w.max():.6f}",
    )
    pipe = g["fact_opportunity"].amount_usd.sum()
    for m, v in g["fact_attribution"].groupby("attribution_model").attributed_pipeline_usd.sum().items():
        check(f"{m}: attributed pipeline = total pipeline", "gold", abs(v - pipe) < 1, f"{pipe:,.2f}", f"{v:,.2f}")
    fo = g["fact_opportunity"]
    funnel = [len(fl), int(fl.is_qualified.sum()), len(fo), int(fo.is_won.sum())]
    check(
        "Funnel decreases at each stage",
        "gold",
        funnel == sorted(funnel, reverse=True),
        "Leads >= QL >= Opps >= Won",
        " >= ".join(f"{x:,}" for x in funnel),
    )
    camp_ids = set(g["dim_campaign"].campaign_id)
    for t, col in (
        ("fact_spend", "campaign_id"),
        ("fact_lead", "source_campaign_id"),
        ("fact_opportunity", "source_campaign_id"),
        ("fact_attribution", "campaign_id"),
    ):
        orphans = int((~g[t][col].isin(camp_ids)).sum())
        check(f"No orphan campaign keys in {t}", "gold", orphans == 0, 0, orphans)
    acc_ids = set(g["dim_account"].account_id)
    for t in ("fact_lead", "fact_opportunity", "fact_attribution"):
        orphans = int((~g[t].account_id.isin(acc_ids)).sum())
        check(f"No orphan account keys in {t}", "gold", orphans == 0, 0, orphans)

    agg = g.get("agg_campaign_day")
    if agg is not None:  # the Page 2 campaign table: same rows and sums as rebuilt from the facts it summarises
        rebuilt = campaign_day(fl, fo)
        check(
            "agg_campaign_day row count = rebuilt from fact_lead and fact_opportunity",
            "gold",
            len(agg) == len(rebuilt),
            f"{len(rebuilt):,}",
            f"{len(agg):,}",
        )
        sourced = fo.source_campaign_id != UNATTRIBUTED
        expected = {
            "leads": len(fl),
            "leads_qualified": int(_flag(fl.is_qualified).sum()),
            "eligible_qls": int(pd.to_datetime(fl.qualified_date).notna().sum()),
            "converted_qls": int(rebuilt.converted_qls.sum()),
            "closed_deals": int((_flag(fo.is_closed) & sourced & pd.to_datetime(fo.close_date).notna()).sum()),
            "won_deals": int((_flag(fo.is_won) & sourced & pd.to_datetime(fo.close_date).notna()).sum()),
        }
        actual = {c: int(pd.to_numeric(agg[c]).sum()) for c in CAMPAIGN_DAY_COUNTS}
        check(
            "agg_campaign_day sums = source facts",
            "gold",
            actual == expected,
            " / ".join(f"{expected[c]:,}" for c in CAMPAIGN_DAY_COUNTS),
            " / ".join(f"{actual[c]:,}" for c in CAMPAIGN_DAY_COUNTS),
        )

    totals = gold_totals(g)
    log = b.get("ctl_api_pull_log")
    if log is not None:
        for r in log.itertuples():
            check(
                f"CRM via REST API: {r.object}",
                "bronze",
                True,
                r.mode,
                f"{r.rows_fetched:,} rows in {r.api_calls} calls; {r.rows_in_bronze:,} in bronze",
                info=True,
            )
    # Once the live CRM has changed since the generated snapshot, the snapshot is history, not a target.
    # A record stamped after the reporting end was edited in the live CRM after the snapshot was taken.
    snapshot_end = REPORT_END + pd.Timedelta(days=1)
    changed = sum(
        int(
            (
                pd.to_datetime(df["system_modstamp"], utc=True, format="ISO8601").dt.tz_convert(None) >= snapshot_end
            ).sum()
        )
        for n, df in b.items()
        if n.startswith("bronze_sfdc_") and "system_modstamp" in df.columns
    )
    crm_changed = changed > 0
    if log is not None or crm_changed:
        check("CRM records edited after the snapshot", "bronze", True, 0, f"{changed:,}", info=True)
    if truth:
        tt = truth["totals"]
        for k in (
            "spend_usd",
            "leads",
            "qualified_leads",
            "opportunities",
            "won_opportunities",
            "pipeline_usd",
            "billed_revenue_usd",
        ):
            ok = abs(totals[k] - tt[k]) <= max(1.0, abs(tt[k]) * 1e-6)
            check(
                f"Reconciles to source ground truth: {k}",
                "gold",
                ok,
                f"{tt[k]:,.2f}",
                f"{totals[k]:,.2f}",
                info=crm_changed and not ok,
            )

    counts = [
        dict(table_name=n, layer=n.split("_")[0], row_count=len(df), run_at=run_at)
        for layer in (b, s, g)
        for n, df in layer.items()
    ]
    return {"dq_results": pd.DataFrame(rows), "dq_row_counts": pd.DataFrame(counts)}


def gold_totals(g) -> dict:
    fl, fo, att = g["fact_lead"], g["fact_opportunity"], g["fact_attribution"]
    out = dict(
        spend_usd=round(g["fact_spend"].spend_usd.sum(), 2),
        leads=len(fl),
        qualified_leads=int(fl.is_qualified.sum()),
        opportunities=len(fo),
        won_opportunities=int(fo.is_won.sum()),
        pipeline_usd=round(fo.amount_usd.sum(), 2),
        billed_revenue_usd=round(g["fact_revenue"].net_usd.sum(), 2),
        attributed_revenue_usd=round(fo.billed_revenue_usd.sum(), 2),
    )
    out["billed_revenue_by_business_line"] = {
        k: round(v, 2) for k, v in g["fact_revenue"].groupby("business_line").net_usd.sum().items()
    }
    by = att.merge(g["dim_campaign"][["campaign_id", "channel"]], on="campaign_id")
    out["by_model_and_channel"] = {
        m: {
            ch: dict(
                pipeline_usd=round(x.attributed_pipeline_usd.sum(), 2),
                revenue_usd=round(x.attributed_revenue_usd.sum(), 2),
                won_opps=round(x.attributed_won_opps.sum(), 3),
            )
            for ch, x in d.groupby("channel")
        }
        for m, d in by.groupby("attribution_model")
    }
    out["by_period"] = period_totals(g)  # what the report's calendar and year-to-date DAX must return
    return out


def period_totals(g) -> dict:
    """Totals per calendar year, year to date and quarter, each fact on its own event date."""
    fs, fl, fo, fr = g["fact_spend"], g["fact_lead"], g["fact_opportunity"], g["fact_revenue"]
    ytd_end = REPORT_END.strftime("%m-%d")
    periods = {f"{y}": (f"{y}-01-01", f"{y}-12-31") for y in range(REPORT_START.year, REPORT_END.year)}
    periods |= {f"{y} YTD": (f"{y}-01-01", f"{y}-{ytd_end}") for y in range(REPORT_START.year, REPORT_END.year + 1)}
    for q in pd.period_range(REPORT_START, REPORT_END, freq="Q"):
        periods[f"{q.year} Q{q.quarter}"] = (q.start_time, min(q.end_time.normalize(), REPORT_END))
    out = {}
    for name, (start, end) in periods.items():
        start, end = pd.Timestamp(start), pd.Timestamp(end)

        def within(col, start=start, end=end):
            d = pd.to_datetime(col)
            return (d >= start) & (d <= end)

        won = fo[fo.is_won & within(fo.close_date)]
        out[name] = dict(
            spend_usd=round(fs.loc[within(fs.spend_date), "spend_usd"].sum(), 2),
            leads=int(within(fl.created_date).sum()),
            qualified_leads=int(within(fl.qualified_date).sum()),
            opportunities=int(within(fo.created_date).sum()),
            pipeline_usd=round(fo.loc[within(fo.created_date), "amount_usd"].sum(), 2),
            won_opportunities=len(won),
            billed_revenue_usd=round(fr.loc[within(fr.billing_date), "net_usd"].sum(), 2),
        )
    return out


# ============================================================== local runner
def _out_dir() -> Path | None:
    """--out <dir> (or MCI_LAKEHOUSE_DIR): write the tables there instead of data/lakehouse/, e.g. to check a change
    against the current tables without overwriting them."""
    if "--out" in sys.argv:
        return Path(sys.argv[sys.argv.index("--out") + 1]).resolve()
    return Path(os.environ["MCI_LAKEHOUSE_DIR"]).resolve() if os.environ.get("MCI_LAKEHOUSE_DIR") else None


def main():
    root = Path(__file__).resolve().parents[1]
    lake = LocalLake(root, _out_dir())
    keep = ("bronze_sfdc_", "ctl_") if "--crm-api" in sys.argv else ()
    for old in lake.tables.glob("*.csv"):  # a clean run: no stale tables, except API state when pulling by API
        if not old.name.startswith(keep) or not keep:
            old.unlink()
    truth_path = root / "data" / "truth" / "ground_truth.json"
    truth = json.loads(truth_path.read_text()) if truth_path.exists() else None

    crm_client = None
    if "--crm-api" in sys.argv:  # pull Salesforce objects through the REST API instead of the CSV extract
        import crm_api

        crm_client = crm_api.RestClient(crm_api._env("SUPABASE_URL"), crm_api._env("SUPABASE_PUBLISHABLE_KEY"))
    b = bronze(lake, crm_client, incremental="--full" not in sys.argv)
    s = silver(b)
    g = gold(s)
    v = validate(b, s, g, truth)
    for layer in (b, s, g, v):
        for name, df in layer.items():
            lake.write(name, df)
    totals = gold_totals(g)
    totals_path = (lake.tables if _out_dir() else root / "data") / "expected_totals.json"
    totals_path.write_text(json.dumps(totals, indent=2, default=str), encoding="utf-8")

    dq = v["dq_results"]
    width = dq.check_name.str.len().max()
    for r in dq.itertuples():
        print(f"[{r.status:4}] {r.check_name:<{width}}  expected {r.expected:<22} actual {r.actual}")
    print(f"\n{(dq.status == 'FAIL').sum()} failed, {(dq.status == 'PASS').sum()} passed")
    raise SystemExit(1 if (dq.status == "FAIL").any() else 0)


if __name__ == "__main__":
    main()
