"""Generate synthetic extracts from five source systems.

Each source is written in the shape its real system exports:
  google_ads/    Google Ads campaign report CSV (preamble rows, formatted numbers, total footer)
  linkedin_ads/  LinkedIn Campaign Manager CSVs, one per ad account and currency
  eloqua/        Eloqua-style paged JSON (contacts, activities with nested details)
  salesforce/    Salesforce object exports (18-char IDs, API field names)
  sap_erp/       SAP-style Excel workbook (customer master, billing, marketing costs)
  reference/     business-owned mapping tables (FX, channel taxonomy, regions, products)

The planted defects listed in config.DEFECTS are what the silver layer must fix.
data/truth/ground_truth.json records the generator's own totals for reconciliation.

Run:  python src/generate_sources.py
"""

from __future__ import annotations

import csv
import json
import shutil
import string
from collections import defaultdict
from datetime import timedelta

import numpy as np
import pandas as pd

import config as C

rng = np.random.default_rng(C.SEED)
srng = np.random.default_rng(C.SEED + 101)  # sales-sourced deals only, so marketing data stays identical
DAYS = pd.date_range(C.START, C.END, freq="D")
N_DAYS = len(DAYS)
RAMP_DAY = (C.DISPLAY_RAMP_FROM - C.START).days
D = C.DEFECTS

PREFIX = [
    "Helix",
    "Northbridge",
    "Cobalt",
    "Meridian",
    "Aurora",
    "Summit",
    "Crescent",
    "Vertex",
    "Pioneer",
    "Halcyon",
    "Sterling",
    "Beacon",
    "Evergreen",
    "Quantum",
    "Silverline",
    "Bluewater",
    "Redwood",
    "Polaris",
    "Granite",
    "Lumen",
    "Orion",
    "Cascade",
    "Zenith",
    "Harbor",
    "Nova",
    "Atlas",
    "Keystone",
    "Ridgeway",
    "Solace",
    "Trident",
    "Westbrook",
    "Oakmont",
    "Clearwater",
    "Brightwell",
    "Ironwood",
    "Stonegate",
    "Maple",
    "Fairview",
    "Riverside",
    "Kestrel",
    "Falcon",
    "Osprey",
    "Juniper",
    "Cedar",
    "Sapphire",
    "Emerald",
    "Onyx",
    "Amber",
    "Coral",
    "Indigo",
]
MID = ["", "", "", "Bio ", "Applied ", "Advanced ", "Integrated ", "Precision "]
CORE = {
    "Pharma & Biotech": ["Therapeutics", "Pharma", "Biologics", "BioPharma", "Biotech", "Clinical Research"],
    "Academic & Government Research": [
        "Research Institute",
        "University",
        "National Laboratory",
        "Cancer Center",
        "Genome Centre",
    ],
    "Hospitals & Clinical Labs": [
        "Clinical Labs",
        "Medical Laboratories",
        "Hospital Group",
        "Pathology Group",
        "Diagnostics",
    ],
    "Public Health & Screening": ["Public Health Laboratory", "Screening Laboratory", "Health Agency"],
}
FIRST = [
    "James",
    "Maria",
    "Wei",
    "Anna",
    "David",
    "Sofia",
    "Kenji",
    "Laura",
    "Ahmed",
    "Emma",
    "Lucas",
    "Yuki",
    "Daniel",
    "Chloe",
    "Ravi",
    "Hannah",
    "Marco",
    "Ingrid",
    "Jun",
    "Olivia",
    "Thomas",
    "Elena",
    "Samuel",
    "Mei",
    "Felix",
    "Grace",
    "Jonas",
    "Priya",
    "Oliver",
    "Sara",
    "Min-jun",
    "Claire",
    "Mateo",
    "Leah",
    "Henrik",
    "Aiko",
    "Noah",
    "Isabel",
    "Paul",
    "Nina",
]
LAST = [
    "Smith",
    "Muller",
    "Chen",
    "Garcia",
    "Tanaka",
    "Johansson",
    "Brown",
    "Rossi",
    "Kim",
    "Dubois",
    "Patel",
    "Schmidt",
    "Wilson",
    "Nakamura",
    "Jansen",
    "Taylor",
    "Lopez",
    "Fischer",
    "Wang",
    "Martin",
    "Andersson",
    "Clarke",
    "Weber",
    "Sato",
    "Moreau",
    "Singh",
    "Becker",
    "Lee",
    "Evans",
    "Bauer",
    "Walker",
    "Novak",
    "Hughes",
    "Larsen",
    "Park",
    "Meyer",
    "Wright",
    "Costa",
    "Ito",
    "Hall",
]
TLD = {
    "United States": "com",
    "Canada": "ca",
    "Germany": "de",
    "France": "fr",
    "Netherlands": "nl",
    "Switzerland": "ch",
    "Sweden": "se",
    "United Kingdom": "co.uk",
    "Japan": "co.jp",
    "China": "cn",
    "Australia": "com.au",
    "Singapore": "com.sg",
    "South Korea": "co.kr",
    "Brazil": "com.br",
    "India": "co.in",
}
ERP_SUFFIX = {
    **C.LEGAL_SUFFIX,
    "United States": "Inc.",
    "Canada": "Inc.",
    "China": "Co., Ltd.",
    "South Korea": "Co., Ltd.",
    "Australia": "Pty Ltd",
    "Singapore": "Pte. Ltd.",
    "Brazil": "Ltda.",
    "India": "Pvt. Ltd.",
}
CAT_ABBR = {
    "Reagents & Consumables": "RGT",
    "Instruments": "INS",
    "Services & Licensing": "SVC",
    "Software": "SW",
    "Immunodiagnostics": "IDX",
    "Reproductive Health": "RH",
}
REG_ABBR = {"Americas": "AM", "Europe": "EU", "Asia": "AS", "Global": "GLB"}
REGION_PLAN = {
    "Paid Search": ["Americas", "Europe", "Asia"],
    "Paid Social": ["Americas", "Europe", "Europe", "Asia"],
    "Display": ["Americas", "Europe", "Asia"],
    "Email Nurture": ["Global", "Americas", "Europe", "Asia"],
    "Webinars": ["Global", "Americas", "Europe"],
    "Trade Shows & Events": ["Americas", "Europe", "Asia"],
    "Organic & Content": ["Global"],
    "Partner Referral": ["Americas", "Europe", "Asia"],
}
WEBINAR_TOPICS = {  # two per product category, used in rotation
    "Reagents & Consumables": ["Multiplex Immunoassays for Drug Discovery", "Choosing Antibodies for Flow Cytometry"],
    "Instruments": ["High-Content Imaging at Scale", "Automating Liquid Handling in Screening Labs"],
    "Services & Licensing": ["Outsourcing Preclinical Oncology Studies", "Cell Line Development Explained"],
    "Software": ["Electronic Lab Notebooks for Regulated Labs", "From Sample to Insight with Lab Informatics"],
    "Immunodiagnostics": ["Autoimmune Testing Workflows", "Latent TB Testing in Practice"],
    "Reproductive Health": ["Newborn Screening Programme Design", "Prenatal Screening: Getting to Results Faster"],
}
EVENT_NAMES = [
    "Global Lab Automation Expo",
    "European Clinical Diagnostics Congress",
    "Asia Life Science Expo",
    "BioPharma Discovery Forum",
    "Newborn Screening Symposium",
    "Precision Medicine Summit",
]
CRM_CHANNEL_VARIANTS = {
    "Paid Search": ["Paid Search", "paid_search", "PPC ", "Paid search"],
    "Paid Social": ["Paid Social", "paid_social", "LinkedIn"],
    "Display": ["Display", "display ", "Programmatic"],
    "Email Nurture": ["Email", "Email Nurture", "email"],
    "Webinars": ["Webinar", "Webinars", "webinar "],
    "Trade Shows & Events": ["Trade Show", "Events", "Trade Shows & Events"],
    "Organic & Content": ["Organic", "Content", "SEO/Content"],
    "Partner Referral": ["Partner", "Partner Referral", "channel partner"],
}
LEAD_SOURCE_VARIANTS = {
    "Paid Search": ["Paid Search", "PPC", "Google Ads"],
    "Paid Social": ["Paid Social", "LinkedIn", "Social Media"],
    "Display": ["Display", "Programmatic", "Banner"],
    "Email Nurture": ["Email", "Nurture"],
    "Webinars": ["Webinar", "Webinars"],
    "Trade Shows & Events": ["Trade Show", "Event", "Tradeshow"],
    "Organic & Content": ["Website", "Organic", "Content Download"],
    "Partner Referral": ["Partner", "Partner Referral", "Distributor"],
}
SF_TYPE = {
    "Paid Search": "Advertisement",
    "Paid Social": "Advertisement",
    "Display": "Advertisement",
    "Email Nurture": "Email",
    "Webinars": "Webinar",
    "Trade Shows & Events": "Trade Show",
    "Organic & Content": "Content",
    "Partner Referral": "Partners",
}
UTM = {
    "Paid Search": ("google", "cpc"),
    "Display": ("google", "display"),
    "Paid Social": ("linkedin", "paid_social"),
    "Organic & Content": ("website", "organic"),
}
SALES_SOURCED_LABEL = "Sales-sourced (no marketing touch)"
ELOQUA_CHANNELS = {"Paid Search", "Paid Social", "Display", "Email Nurture", "Webinars", "Organic & Content"}
COMPANY_CODE = {"Americas": "US10", "Europe": "DE10", "Asia": "SG10", "Global": "US10"}
CC_CURRENCY = {"US10": "USD", "DE10": "EUR", "SG10": "USD"}
VENDORS = {
    "Email Nurture": "Marketing Automation Services Ltd",
    "Organic & Content": "Content Studio Partners",
    "Partner Referral": "Channel Partner Programme",
    "Webinars": "Webinar Platform Services",
    "Trade Shows & Events": "Exhibit Build & Logistics Co.",
}


# ---------------------------------------------------------------- helpers
B62 = string.digits + string.ascii_uppercase + string.ascii_lowercase
_ids: dict[str, int] = defaultdict(int)


def sfid(prefix: str, g=None) -> str:
    """Salesforce-style 18-character ID: 3-char key prefix + 12-char body + 3-char suffix."""
    _ids[prefix] += 1
    n, body = _ids[prefix], ""
    for _ in range(9):
        n, r = divmod(n, 62)
        body = B62[r] + body
    suffix = "".join(B62[i] for i in (g or rng).integers(10, 36, 3))
    return f"{prefix}5g0{body}{suffix}"


def day_ts(d: int) -> pd.Timestamp:
    return DAYS[d]


def sf_datetime(d: int, g=None) -> str:
    g = g or rng
    t = DAYS[d] + timedelta(hours=int(g.integers(13, 21)), minutes=int(g.integers(0, 60)))
    return t.strftime("%Y-%m-%dT%H:%M:%S.000+0000")


def epoch(d: int) -> str:
    t = DAYS[d] + timedelta(hours=int(rng.integers(13, 21)), minutes=int(rng.integers(0, 60)))
    return str(int(t.tz_localize("UTC").timestamp()))


def pick(seq):
    return seq[int(rng.integers(len(seq)))]


def noisy_code(code: str) -> str:
    if rng.random() < D["utm_case_noise"]:
        return pick([code.lower(), code + " ", " " + code.title()])
    return code


# ---------------------------------------------------------------- reference: FX
FX = {"USD": np.ones(N_DAYS)}
for cur, start in C.FX_START.items():
    FX[cur] = np.round(start * np.exp(np.cumsum(rng.normal(0, 0.004, N_DAYS))), 6)


def to_local(usd: float, cur: str, d: int, nd: int = 2) -> float:
    return round(usd / FX[cur][d], 0 if cur == "JPY" else nd)


def to_usd(local: float, cur: str, d: int) -> float:
    return local * FX[cur][d]


# ---------------------------------------------------------------- accounts
def build_accounts() -> pd.DataFrame:
    segs, seg_w = list(C.SEGMENTS), [v[2] for v in C.SEGMENTS.values()]
    countries = list(C.COUNTRIES)
    used, rows = set(), []
    while len(rows) < C.N_ACCOUNTS:
        seg = str(rng.choice(segs, p=seg_w))
        name = f"{pick(PREFIX)} {pick(MID)}{pick(CORE[seg])}"
        if name in used:
            continue
        used.add(name)
        country = str(rng.choice(countries, p=C.COUNTRY_WEIGHTS))
        region, cur, vat = C.COUNTRIES[country]
        emp = int(rng.lognormal(6.5, 1.4))
        unmatched = rng.random() < D["erp_name_unmatched"]
        tax = f"{vat}{rng.integers(100000000, 999999999)}"
        erp_name = f"{name} {ERP_SUFFIX[country]}"
        if rng.random() < 0.4:
            erp_name = erp_name.upper()
        if unmatched:  # acquired / renamed entity: nothing in ERP points back to CRM
            erp_name = f"{pick(PREFIX)} Holdings {ERP_SUFFIX[country]}"
        rows.append(
            dict(
                idx=len(rows),
                sf_id=sfid("001"),
                name=name,
                country=country,
                region=region,
                currency=cur,
                segment=seg,
                employees=emp,
                size_tier="Enterprise" if emp > 5000 else "Mid-Market" if emp > 500 else "SMB",
                tax_id=tax,
                crm_tax_id="" if rng.random() < D["crm_tax_id_missing"] else tax,
                crm_region="" if rng.random() < D["crm_region_null"] else region,
                crm_name=f"{name} {ERP_SUFFIX[country]}" if rng.random() < 0.2 else name,
                erp_customer=f"10{rng.integers(100000, 999999)}",
                erp_name=erp_name,
                erp_vat="" if unmatched else tax,
                erp_unmatched=unmatched,
                domain=f"{name.lower().replace(' ', '')}.{TLD[country]}",
                created=int(rng.integers(0, 60)),
            )
        )
    df = pd.DataFrame(rows)
    df["erp_customer"] = [f"10{100000 + i * 37:06d}"[:8] for i in range(len(df))]  # unique 8-digit numbers
    return df


# ---------------------------------------------------------------- campaigns
def build_campaigns() -> list[dict]:
    camps = []
    cats = list(C.PRODUCT_HIERARCHY)
    default_w = [C.CATEGORY_MIX[k] for k in cats]
    topic_i = defaultdict(int)
    for ch, p in C.CHANNELS.items():
        n = max(1, round(p["n"] * C.CAMPAIGN_SCALE))
        for i in range(n):
            region = REGION_PLAN[ch][i % len(REGION_PLAN[ch])]
            cat = str(rng.choice(cats, p=C.CATEGORY_MIX_BY_CHANNEL.get(ch, default_w)))
            bseg = C.PRODUCT_HIERARCHY[cat][1]
            seg = "All" if rng.random() < 0.5 else pick([s for s, v in C.SEGMENTS.items() if v[0] == bseg])
            ev = None
            if ch in C.EVENT_COST:
                ev = int(np.clip(int((i + 0.5) * N_DAYS / n) + int(rng.integers(-10, 11)), 30, N_DAYS - 3))
                s, e = (ev - 28, ev) if ch == "Webinars" else (max(ev - 90, 0), min(ev + 2, N_DAYS - 1))
            else:
                # always-on campaigns run 12-18 months and are staggered across the whole history, including
                # some already running on day 0 and some still live at the end, so coverage stays level
                s0 = int(-450 + (i + 0.5) * (N_DAYS + 450) / n) + int(rng.integers(-20, 21))
                s = int(np.clip(s0, 0, N_DAYS - 90))
                e = min(max(s0 + int(rng.integers(365, 541)), s + 90), N_DAYS - 1)
                if ch == "Display" and i >= n - 3:
                    e = N_DAYS - 1
            code = f"MCI-{p['code']}-{CAT_ABBR[cat]}-{REG_ABBR[region]}-{i + 1:02d}"
            year = DAYS[ev if ev is not None else s].year
            if ch == "Webinars":
                name = f"Webinar: {WEBINAR_TOPICS[cat][topic_i[cat] % 2]} ({REG_ABBR[region]})"
                topic_i[cat] += 1
            elif ch == "Trade Shows & Events":
                name = f"{EVENT_NAMES[i % len(EVENT_NAMES)]} {year}"
            else:
                name = f"FY{year % 100} {ch} - {cat} - {region}"
            camps.append(
                dict(
                    idx=len(camps),
                    channel=ch,
                    region=region,
                    category=cat,
                    bseg=bseg,
                    segment=seg,
                    start=s,
                    end=e,
                    event=ev,
                    code=code,
                    sf_id=sfid("701"),
                    name=name,
                    eloqua_id=f"EQ-{10000 + len(camps)}",
                )
            )
    return camps


# ---------------------------------------------------------------- spend
def build_spend(camps):
    """Returns paid-media daily rows, ERP cost postings and per-campaign daily lead baselines."""
    paid, erp_costs, lead_base = [], [], {}
    for c in camps:
        ch, s, e = c["channel"], c["start"], c["end"]
        days = np.arange(s, e + 1)
        if ch in ("Paid Search", "Display", "Paid Social"):
            weekday = DAYS[days].day_of_week.to_numpy()
            base = C.MONTHLY_SPEND[ch] / 30.4 * np.where(weekday < 5, 1.15, 0.6) * rng.lognormal(0, 0.25, len(days))
            usd = base * np.where((days >= RAMP_DAY) & (ch == "Display"), C.DISPLAY_RAMP_MULT, 1.0)
            cpm = {"Paid Search": 40, "Display": 6, "Paid Social": 35}[ch]
            ctr = {"Paid Search": 0.035, "Display": 0.0015, "Paid Social": 0.005}[ch]
            for d, u in zip(days, usd, strict=True):
                impr = int(u / cpm * 1000 * rng.lognormal(0, 0.1))
                paid.append(
                    dict(camp=c["idx"], day=int(d), usd=float(u), impressions=impr, clicks=int(rng.binomial(impr, ctr)))
                )
            lead_base[c["idx"]] = dict(zip(days.tolist(), base.tolist(), strict=True))
        elif ch in C.MONTHLY_SPEND:  # always-on programmes billed monthly through ERP
            months = pd.Series(DAYS[days]).dt.to_period("M").unique()
            for m in months:
                in_m = [d for d in days if DAYS[d].to_period("M") == m]
                frac = len(in_m) / m.days_in_month
                erp_costs.append(
                    dict(
                        camp=c["idx"],
                        day=int(pick(in_m)),
                        usd=C.MONTHLY_SPEND[ch] * frac * rng.lognormal(0, 0.15),
                        desc=f"{ch} programme fee {m}",
                    )
                )
            lead_base[c["idx"]] = {int(d): C.MONTHLY_SPEND[ch] / 30.4 for d in days}
        else:  # events
            cost = C.EVENT_COST[ch] * rng.lognormal(0, 0.15)
            ev = c["event"]
            parts = (
                [(ev - 21, 0.65, "platform and promotion"), (ev, 0.35, "production")]
                if ch == "Webinars"
                else [
                    (max(ev - 90, 0), 0.40, "booth deposit"),
                    (ev, 0.45, "booth build and staffing"),
                    (min(ev + 10, N_DAYS - 1), 0.15, "travel and expenses"),
                ]
            )
            for d, share, desc in parts:
                erp_costs.append(dict(camp=c["idx"], day=int(max(d, 0)), usd=cost * share, desc=f"{c['name']}: {desc}"))
            c["event_cost"] = cost
    return paid, erp_costs, lead_base


# ---------------------------------------------------------------- people, touches, funnel
def build_people(camps, accounts, lead_base):
    all_regions = ("Americas", "Europe", "Asia")
    acc_by_rs = {
        (r, s): accounts.index[(accounts.region == r) & (accounts.segment == s)].to_numpy()
        for r in all_regions
        for s in C.SEGMENTS
    }
    emails, people = set(), []

    def new_person(c, d):
        """Account comes from the campaign's region and, mostly, the customer segments its product serves."""
        regions = all_regions if c["region"] == "Global" else (c["region"],)
        if rng.random() < C.CROSS_SEGMENT_LEADS:
            segs = list(C.SEGMENTS)
        elif c["segment"] != "All" and rng.random() < 0.7:
            segs = [c["segment"]]
        else:
            segs = [s for s, v in C.SEGMENTS.items() if v[0] == c["bseg"]]
        pool = np.concatenate([acc_by_rs[(r, s)] for r in regions for s in segs])
        if not len(pool):
            pool = np.concatenate([acc_by_rs[(r, s)] for r in regions for s in C.SEGMENTS])
        a = int(pick(pool))
        fn, ln = pick(FIRST), pick(LAST)
        local = f"{fn}.{ln}".lower().replace("-", "")
        email = f"{local}@{accounts.at[a, 'domain']}"
        k = 2
        while email in emails:
            email = f"{local}{k}@{accounts.at[a, 'domain']}"
            k += 1
        emails.add(email)
        people.append(
            dict(
                pid=len(people),
                camp=c["idx"],
                day=d,
                acc=a,
                first=fn,
                last=ln,
                email=email,
                region=accounts.at[a, "region"],
            )
        )

    for c in camps:
        ch, cpl = c["channel"], C.CHANNELS[c["channel"]]["cpl"]
        if c["event"] is None:
            for d, base in lead_base[c["idx"]].items():
                for _ in range(rng.poisson(base / cpl)):
                    new_person(c, d)
        else:
            n = rng.poisson(c["event_cost"] / cpl)
            ev = c["event"]
            for _ in range(n):
                d = (
                    int(rng.integers(ev - 28, ev + 1))
                    if ch == "Webinars"
                    else ev + int(rng.choice(3, p=[0.4, 0.4, 0.2]))
                )
                new_person(c, min(d, N_DAYS - 1))

    # extra touches after lead creation
    first_kind = {
        "Paid Search": "FormSubmit",
        "Paid Social": "FormSubmit",
        "Display": "FormSubmit",
        "Organic & Content": "FormSubmit",
        "Email Nurture": "EmailClickthrough",
        "Webinars": "WebinarRegistration",
        "Trade Shows & Events": "CM:Attended",
        "Partner Referral": "CM:Referred",
    }
    extra_kind = {**first_kind, "Webinars": "WebinarAttended"}
    ch_list = list(C.CHANNELS)
    ch_w = np.array([1.0, 0.5, 1.0, 2.0, 2.0, 0.8, 1.5, 0.2])
    ch_w /= ch_w.sum()
    by_ch = defaultdict(list)
    for c in camps:
        by_ch[c["channel"]].append(c)

    touches, cm_seen = [], set()
    for p in people:
        c0 = camps[p["camp"]]
        touches.append(dict(pid=p["pid"], camp=c0["idx"], day=p["day"], kind=first_kind[c0["channel"]]))
        if c0["channel"] in ("Trade Shows & Events", "Partner Referral"):
            cm_seen.add((p["pid"], c0["idx"]))
        lo, hi = p["day"] + 1, min(p["day"] + 240, N_DAYS - 1)
        n_extra = 0
        if lo <= hi:
            for _ in range(rng.poisson(1.8)):
                ch = ch_list[int(rng.choice(len(ch_list), p=ch_w))]
                cands = [
                    c
                    for c in by_ch[ch]
                    if (c["region"] in ("Global", p["region"]))
                    and (
                        (c["event"] is not None and lo <= c["event"] <= hi)
                        or (c["event"] is None and c["start"] <= hi and c["end"] >= lo)
                    )
                ]
                if not cands:
                    continue
                c = pick(cands)
                kind = extra_kind[ch]
                if kind.startswith("CM:"):
                    if (p["pid"], c["idx"]) in cm_seen:
                        continue
                    cm_seen.add((p["pid"], c["idx"]))
                d = (
                    c["event"]
                    if c["event"] is not None
                    else int(rng.integers(max(lo, c["start"]), min(hi, c["end"]) + 1))
                )
                touches.append(dict(pid=p["pid"], camp=c["idx"], day=int(d), kind=kind))
                n_extra += 1
        p["n_extra"] = n_extra

    # funnel
    opps = []
    cats = list(C.PRODUCT_CATEGORIES)
    for p in people:
        c0 = camps[p["camp"]]
        prof = C.CHANNELS[c0["channel"]]
        p.update(ql_day=None, opp=None)
        if rng.random() < min(prof["ql"] * (1 + 0.12 * min(p["n_extra"], 3)), 0.95):
            qd = p["day"] + 3 + int(rng.gamma(2, 12))
            if qd < N_DAYS:
                p["ql_day"] = qd
        if p["ql_day"] is None or rng.random() >= prof["opp"]:
            continue
        od = p["ql_day"] + int(rng.integers(5, 41))
        if od >= N_DAYS:
            continue
        acc = accounts.loc[p["acc"]]
        # the deal's product must suit the buyer: Life Sciences customers buy Life Sciences lines, and so on
        acc_bseg, seg_mult = C.SEGMENTS[acc.segment][0], C.SEGMENTS[acc.segment][1]
        if c0["bseg"] == acc_bseg and rng.random() < 0.7:
            cat = c0["category"]
        else:
            fit = [k for k in cats if C.PRODUCT_HIERARCHY[k][1] == acc_bseg]
            w = np.array([C.CATEGORY_MIX[k] for k in fit])
            cat = str(rng.choice(fit, p=w / w.sum()))
        usd = C.PRODUCT_CATEGORIES[cat] * prof["deal_mult"] * seg_mult * rng.lognormal(0, 0.35)
        cur = acc.currency
        amount = round(usd / FX[cur][od], -4 if cur == "JPY" else -2)
        close = od + int(prof["cycle"] * rng.lognormal(0, 0.3))
        if close < N_DAYS:
            won = bool(rng.random() < prof["win"])
            stage = "Closed Won" if won else "Closed Lost"
        else:
            won = False
            frac = (N_DAYS - 1 - od) / (close - od)
            stage = (
                "Qualification"
                if frac < 0.25
                else "Needs Analysis"
                if frac < 0.5
                else "Proposal/Price Quote"
                if frac < 0.75
                else "Negotiation/Review"
            )
        o = dict(
            oid=len(opps),
            pid=p["pid"],
            acc=p["acc"],
            day=od,
            close=close,
            amount=amount,
            cur=cur,
            cat=cat,
            won=won,
            closed=close < N_DAYS,
            stage=stage,
            sf_id=sfid("006"),
            number=f"OPP-{len(opps) + 1:06d}",
            src_channel=c0["channel"],
        )
        opps.append(o)
        p["opp"] = o["oid"]

    # sales-sourced deals: reps open them straight on the account, with no lead and no campaign touch.
    # Real B2B pipelines carry these, so marketing earns credit for only part of revenue.
    # A separate random stream keeps every marketing lead and deal above unchanged.
    sp = C.SALES_SOURCED
    n_sales = round(len(opps) * sp["share"] / (1 - sp["share"]))
    for _ in range(n_sales):
        od = int(srng.integers(0, N_DAYS))
        a = int(srng.integers(len(accounts)))
        acc = accounts.loc[a]
        acc_bseg, seg_mult = C.SEGMENTS[acc.segment][0], C.SEGMENTS[acc.segment][1]
        fit = [k for k in cats if C.PRODUCT_HIERARCHY[k][1] == acc_bseg]
        w = np.array([C.CATEGORY_MIX[k] for k in fit])
        cat = str(srng.choice(fit, p=w / w.sum()))
        usd = C.PRODUCT_CATEGORIES[cat] * sp["deal_mult"] * seg_mult * srng.lognormal(0, 0.35)
        cur = acc.currency
        amount = round(usd / FX[cur][od], -4 if cur == "JPY" else -2)
        close = od + int(sp["cycle"] * srng.lognormal(0, 0.3))
        if close < N_DAYS:
            won = bool(srng.random() < sp["win"])
            stage = "Closed Won" if won else "Closed Lost"
        else:
            won = False
            frac = (N_DAYS - 1 - od) / (close - od)
            stage = (
                "Qualification"
                if frac < 0.25
                else "Needs Analysis"
                if frac < 0.5
                else "Proposal/Price Quote"
                if frac < 0.75
                else "Negotiation/Review"
            )
        opps.append(
            dict(
                oid=len(opps),
                pid=None,
                acc=a,
                day=od,
                close=close,
                amount=amount,
                cur=cur,
                cat=cat,
                won=won,
                closed=close < N_DAYS,
                stage=stage,
                sf_id=sfid("006", srng),
                number=f"OPP-{len(opps) + 1:06d}",
                src_channel=SALES_SOURCED_LABEL,
            )
        )
    return people, touches, opps


# ---------------------------------------------------------------- writers
def write_reference(out, camps, linkedin_overrides):
    ref = out / "reference"
    ref.mkdir(parents=True)
    fx_rows = [
        dict(rate_date=DAYS[d].date().isoformat(), currency=cur, usd_per_unit=FX[cur][d])
        for cur in ("USD", *C.FX_START)
        for d in range(N_DAYS)
    ]
    pd.DataFrame(fx_rows).to_csv(ref / "fx_rates_daily.csv", index=False)
    pd.DataFrame([dict(country=k, region=v[0], erp_billing_currency=v[1]) for k, v in C.COUNTRIES.items()]).to_csv(
        ref / "country_region.csv", index=False
    )
    pd.DataFrame(
        [
            dict(
                material_group=mg,
                product_category=cat,
                business_line=C.PRODUCT_HIERARCHY[cat][0],
                business_segment=C.PRODUCT_HIERARCHY[cat][1],
            )
            for cat, mgs in C.MATERIAL_GROUPS.items()
            for mg in mgs
        ]
    ).to_csv(ref / "product_hierarchy.csv", index=False)
    pd.DataFrame([dict(customer_segment=k, business_segment=v[0]) for k, v in C.SEGMENTS.items()]).to_csv(
        ref / "customer_segment.csv", index=False
    )
    tax = []
    for ch in C.CHANNELS:
        for v in CRM_CHANNEL_VARIANTS[ch]:
            tax.append(dict(raw_field="crm_campaign_channel", raw_value=v.strip().lower(), channel=ch))
        for v in LEAD_SOURCE_VARIANTS[ch]:
            tax.append(dict(raw_field="crm_lead_source", raw_value=v.lower(), channel=ch))
        if ch in UTM:
            tax.append(dict(raw_field="utm_medium", raw_value=UTM[ch][1], channel=ch))
    order = list(C.CHANNELS)
    tax_df = pd.DataFrame(tax).drop_duplicates(["raw_field", "raw_value"])
    tax_df.to_csv(ref / "channel_taxonomy.csv", index=False)
    pd.DataFrame(
        [
            dict(
                channel=ch,
                channel_group="Paid Media"
                if ch in ("Paid Search", "Paid Social", "Display")
                else "Events"
                if ch in ("Webinars", "Trade Shows & Events")
                else "Owned & Partner",
                sort_order=i + 1,
            )
            for i, ch in enumerate(order)
        ]
    ).to_csv(ref / "channel_dim.csv", index=False)
    pd.DataFrame(linkedin_overrides).to_csv(ref / "campaign_mapping_overrides.csv", index=False)


def write_google_ads(out, camps, paid):
    rows = [r for r in paid if camps[r["camp"]]["channel"] in ("Paid Search", "Display")]
    gid = {c["idx"]: 20000000000 + c["idx"] * 7919 for c in camps}
    path = out / "google_ads" / "campaign_report_daily.csv"
    path.parent.mkdir(parents=True)
    tot = dict(impr=0, clicks=0, cost=0.0)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Campaign report"])
        w.writerow(
            [
                f"{DAYS[0].strftime('%B')} {DAYS[0].day}, {DAYS[0].year} - "
                f"{DAYS[-1].strftime('%B')} {DAYS[-1].day}, {DAYS[-1].year}"
            ]
        )
        w.writerow(
            [
                "Day",
                "Campaign ID",
                "Campaign",
                "Campaign type",
                "Currency code",
                "Impr.",
                "Clicks",
                "Cost",
                "Final URL suffix",
            ]
        )
        for r in sorted(rows, key=lambda r: (r["day"], r["camp"])):
            c = camps[r["camp"]]
            src, med = UTM[c["channel"]]
            cost = round(r["usd"], 2)
            tot["impr"] += r["impressions"]
            tot["clicks"] += r["clicks"]
            tot["cost"] += cost
            w.writerow(
                [
                    DAYS[r["day"]].date().isoformat(),
                    gid[c["idx"]],
                    f"{REG_ABBR[c['region']]} | {'Search' if c['channel'] == 'Paid Search' else 'Display'} | "
                    f"{c['category']} | {c['idx']:03d}",
                    "Search" if c["channel"] == "Paid Search" else "Display",
                    "USD",
                    f"{r['impressions']:,}",
                    f"{r['clicks']:,}",
                    f"{cost:,.2f}",
                    f"utm_source={src}&utm_medium={med}&utm_campaign={noisy_code(c['code'])}",
                ]
            )
        w.writerow(
            [
                "Total: Account",
                "--",
                "--",
                "--",
                "USD",
                f"{tot['impr']:,}",
                f"{tot['clicks']:,}",
                f"{tot['cost']:,.2f}",
                "--",
            ]
        )
    return round(tot["cost"], 2)


def write_linkedin(out, camps, paid):
    """One export per ad account. Europe campaigns alternate between the EUR and GBP accounts."""
    accounts = {"USD": "MCI Americas & Asia", "EUR": "MCI DACH & Benelux", "GBP": "MCI UK & Ireland"}
    li = [c for c in camps if c["channel"] == "Paid Social"]
    emea_i = 0
    for c in li:
        if c["region"] == "Europe":
            c["li_cur"] = "EUR" if emea_i % 2 == 0 else "GBP"
            emea_i += 1
        else:
            c["li_cur"] = "USD"
        c["li_id"] = str(500000000 + c["idx"] * 104729)
        c["li_has_code"] = rng.random() >= D["linkedin_name_without_code"]
    overrides = [
        dict(
            platform="linkedin_ads",
            platform_campaign_id=c["li_id"],
            crm_campaign_code=c["code"],
            note="Campaign name lacks the UTM code; mapped by marketing ops",
        )
        for c in li
        if not c["li_has_code"]
    ]
    (out / "linkedin_ads").mkdir(parents=True)
    local_usd = 0.0
    for cur, acct in accounts.items():
        rows = [r for r in paid if camps[r["camp"]]["channel"] == "Paid Social" and camps[r["camp"]]["li_cur"] == cur]
        path = out / "linkedin_ads" / f"campaign_performance_{cur.lower()}.csv"
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["Campaign Performance Report (in UTC)"])
            w.writerow(
                [
                    f"Report Start: {DAYS[0].month}/{DAYS[0].day}/{DAYS[0].year}",
                    f"Report End: {DAYS[-1].month}/{DAYS[-1].day}/{DAYS[-1].year}",
                ]
            )
            w.writerow([])
            w.writerow(
                [
                    "Start Date (in UTC)",
                    "Account Name",
                    "Campaign Group Name",
                    "Campaign Name",
                    "Campaign ID",
                    "Currency",
                    "Total Spent",
                    "Impressions",
                    "Clicks",
                ]
            )
            for r in sorted(rows, key=lambda r: (r["day"], r["camp"])):
                c = camps[r["camp"]]
                dt = DAYS[r["day"]]
                spent = to_local(r["usd"], cur, r["day"])
                local_usd += to_usd(spent, cur, r["day"])
                name = (
                    f"{c['code']} | Sponsored Content"
                    if c["li_has_code"]
                    else f"{c['category']} Awareness {REG_ABBR[c['region']]} | Sponsored Content"
                )
                w.writerow(
                    [
                        f"{dt.month}/{dt.day}/{dt.year}",
                        acct,
                        f"{c['category']} {REG_ABBR[c['region']]}",
                        name,
                        c["li_id"],
                        cur,
                        f"{spent:.2f}",
                        r["impressions"],
                        r["clicks"],
                    ]
                )
    return overrides


def write_eloqua(out, camps, people, touches, accounts):
    el = out / "eloqua"
    el.mkdir(parents=True)
    by_pid = defaultdict(list)
    for t in touches:
        if not t["kind"].startswith("CM:"):
            by_pid[t["pid"]].append(t)
    contacts, activities, cid = [], [], 100001
    stats = dict(duplicate_contacts=0)
    for p in people:
        has_el = bool(by_pid[p["pid"]])
        if not has_el and camps[p["camp"]]["channel"] == "Partner Referral":
            continue
        if not has_el:
            continue
        acc = accounts.loc[p["acc"]]
        primary = dict(
            type="Contact",
            id=str(cid),
            emailAddress=p["email"],
            firstName=p["first"],
            lastName=p["last"],
            accountName=acc["name"],
            country=acc.country,
            createdAt=epoch(min(t["day"] for t in by_pid[p["pid"]])),
        )
        contacts.append(primary)
        ids = [(str(cid), p["email"])]
        cid += 1
        if rng.random() < D["eloqua_duplicate_contacts"]:
            dup_email = p["email"].upper() if rng.random() < 0.5 else p["email"] + " "
            contacts.append({**primary, "id": str(cid), "emailAddress": dup_email})
            ids.append((str(cid), dup_email))
            cid += 1
            stats["duplicate_contacts"] += 1
        for t in by_pid[p["pid"]]:
            c = camps[t["camp"]]
            con_id, con_email = ids[int(rng.integers(len(ids)))]
            act = dict(
                type="Activity",
                id=str(len(activities) + 9000001),
                activityType=t["kind"],
                activityDate=epoch(t["day"]),
                contact=dict(id=con_id, emailAddress=con_email),
                campaign=None,
                details=[],
            )
            if t["kind"] == "FormSubmit":
                src, med = UTM[c["channel"]]
                act["details"] = [
                    dict(Key="utm_source", Value=src),
                    dict(Key="utm_medium", Value=med),
                    dict(Key="utm_campaign", Value=noisy_code(c["code"])),
                ]
            else:
                act["campaign"] = dict(id=c["eloqua_id"], name=c["name"], crmCampaignId=c["sf_id"])
            activities.append(act)
    for name, items in (("contacts", contacts), ("activities", activities)):
        size = 5000
        for i in range(0, len(items), size):
            page = dict(elements=items[i : i + size], page=i // size + 1, pageSize=size, total=len(items))
            (el / f"{name}_page_{i // size + 1:03d}.json").write_text(json.dumps(page), encoding="utf-8")
    stats.update(contacts=len(contacts), activities=len(activities))
    return stats


def write_salesforce(out, camps, people, touches, opps, accounts):
    sf = out / "salesforce"
    sf.mkdir(parents=True)
    pd.DataFrame(
        dict(
            Id=accounts.sf_id,
            Name=accounts.crm_name,
            BillingCountry=accounts.country,
            Region__c=accounts.crm_region,
            Segment__c=accounts.segment,
            NumberOfEmployees=accounts.employees,
            Tax_ID__c=accounts.crm_tax_id,
            CreatedDate=[sf_datetime(d) for d in accounts.created],
        )
    ).to_csv(sf / "Account.csv", index=False)

    pd.DataFrame(
        [
            dict(
                Id=c["sf_id"],
                Name=c["name"],
                Type=SF_TYPE[c["channel"]],
                Campaign_Channel__c=pick(CRM_CHANNEL_VARIANTS[c["channel"]]),
                UTM_Code__c=c["code"],
                Product_Category__c=c["category"],
                Target_Segment__c=c["segment"],
                Region__c=c["region"],
                StartDate=DAYS[c["start"]].date().isoformat(),
                EndDate=DAYS[c["end"]].date().isoformat(),
                BudgetedCost=round(
                    C.MONTHLY_SPEND.get(c["channel"], 0) * (c["end"] - c["start"]) / 30.4
                    or C.EVENT_COST.get(c["channel"], 0),
                    -2,
                ),
                Status="Completed" if c["end"] < N_DAYS - 1 else "In Progress",
            )
            for c in camps
        ]
    ).to_csv(sf / "Campaign.csv", index=False)

    lead_ids = {p["pid"]: sfid("00Q") for p in people}
    contact_ids = {p["pid"]: sfid("003") for p in people if p["opp"] is not None}
    mismatched = 0
    leads = []
    for p in people:
        acc = accounts.loc[p["acc"]]
        email = p["email"]
        if rng.random() < 0.10:
            email = email[0].upper() + email[1:]
        if rng.random() < D["crm_email_mismatch"] and camps[p["camp"]]["channel"] in ELOQUA_CHANNELS:
            email = email.replace(".", "_", 1)  # edited by a rep after sync; no longer matches Eloqua
            mismatched += 1
        true_ch = camps[p["camp"]]["channel"]
        r = rng.random()
        lead_source = (
            pick(LEAD_SOURCE_VARIANTS[true_ch])
            if r < 0.80
            else ""
            if r < 0.88
            else pick(["Other", pick(LEAD_SOURCE_VARIANTS[pick(list(C.CHANNELS))])])
        )
        o = opps[p["opp"]] if p["opp"] is not None else None
        if o is not None:
            status = "Qualified"
        elif p["ql_day"] is not None:
            status = "Qualified"
        else:
            age = N_DAYS - 1 - p["day"]
            status = "Open - Not Contacted" if age < 14 else "Working - Contacted" if age < 60 else "Unqualified"
        leads.append(
            dict(
                Id=lead_ids[p["pid"]],
                FirstName=p["first"],
                LastName=p["last"],
                Email=email,
                Company=acc.crm_name,
                Matched_Account__c=acc.sf_id,
                LeadSource=lead_source,
                Status=status,
                Qualified_Date__c=DAYS[p["ql_day"]].date().isoformat() if p["ql_day"] is not None else "",
                IsConverted=o is not None,
                ConvertedDate=DAYS[o["day"]].date().isoformat() if o else "",
                ConvertedAccountId=acc.sf_id if o else "",
                ConvertedContactId=contact_ids.get(p["pid"], ""),
                ConvertedOpportunityId=o["sf_id"] if o else "",
                CreatedDate=sf_datetime(p["day"]),
            )
        )
    pd.DataFrame(leads).to_csv(sf / "Lead.csv", index=False)

    pd.DataFrame(
        [
            dict(
                Id=contact_ids[p["pid"]],
                AccountId=accounts.at[p["acc"], "sf_id"],
                FirstName=p["first"],
                LastName=p["last"],
                Email=p["email"],
                CreatedDate=sf_datetime(opps[p["opp"]]["day"]),
            )
            for p in people
            if p["opp"] is not None
        ]
    ).to_csv(sf / "Contact.csv", index=False)

    pd.DataFrame(
        [
            dict(
                Id=o["sf_id"],
                Opportunity_Number__c=o["number"],
                Name=f"{accounts.at[o['acc'], 'crm_name']} - {o['cat']}",
                AccountId=accounts.at[o["acc"], "sf_id"],
                StageName=o["stage"],
                Amount=o["amount"],
                CurrencyIsoCode=o["cur"],
                IsClosed=o["closed"],
                IsWon=o["won"],
                CreatedDate=sf_datetime(o["day"], srng if o["pid"] is None else None),
                CloseDate=DAYS[min(o["close"], N_DAYS - 1)].date().isoformat()
                if o["closed"]
                else (DAYS[-1] + timedelta(days=o["close"] - N_DAYS + 1)).date().isoformat(),
                Product_Category__c=o["cat"],
                Contact_Lead_Id__c=lead_ids.get(o["pid"], ""),
            )
            for o in opps
        ]
    ).to_csv(sf / "Opportunity.csv", index=False)

    cm_status = {"CM:Attended": "Attended - Booth Scan", "CM:Referred": "Referred"}
    pd.DataFrame(
        [
            dict(
                Id=sfid("00v"),
                CampaignId=camps[t["camp"]]["sf_id"],
                LeadId=lead_ids[t["pid"]],
                Status=cm_status[t["kind"]],
                HasResponded=True,
                FirstRespondedDate=DAYS[t["day"]].date().isoformat(),
                CreatedDate=sf_datetime(t["day"]),
            )
            for t in touches
            if t["kind"].startswith("CM:")
        ]
    ).to_csv(sf / "CampaignMember.csv", index=False)
    add_system_modstamp(sf)
    return dict(identity_mismatch_leads=mismatched)


def add_system_modstamp(sf):
    """Salesforce stamps every record with SystemModstamp, the last time it changed. The API pull uses it
    as the incremental watermark. Derived from each record's own dates, so it consumes no random draws."""
    end = pd.Timestamp(C.END)
    later_dates = {
        "Account": [],
        "Campaign": ["StartDate"],
        "Contact": [],
        "CampaignMember": [],
        "Lead": ["Qualified_Date__c", "ConvertedDate"],
        "Opportunity": [],
    }
    for obj, cols in later_dates.items():
        p = sf / f"{obj}.csv"
        df = pd.read_csv(p, dtype=str, keep_default_na=False)
        if obj == "Campaign":  # campaigns get edited until they end
            stamp = np.minimum(pd.to_datetime(df.EndDate), end)
        else:
            stamp = pd.to_datetime(df.CreatedDate.str[:10])
        for c in cols:
            stamp = np.maximum(stamp, pd.to_datetime(df[c].replace("", None)).fillna(stamp))
        if obj == "Opportunity":  # closed deals last change at close; open deals sometime in the last 30 days
            closed = df.IsClosed.str.lower().eq("true")
            recent = end - pd.to_timedelta(np.arange(len(df)) % 30, unit="D")
            stamp = np.where(closed, pd.to_datetime(df.CloseDate), np.maximum(recent, stamp))
            stamp = pd.to_datetime(stamp)
        df["SystemModstamp"] = pd.Series(stamp).dt.strftime("%Y-%m-%dT23:00:00.000+0000").values
        df.to_csv(p, index=False)


def write_erp(out, camps, opps, accounts, erp_costs):
    erp = out / "sap_erp"
    erp.mkdir(parents=True)
    cust = pd.DataFrame(
        {
            "Customer": accounts.erp_customer,
            "Name 1": accounts.erp_name,
            "Country": accounts.country,
            "VAT Registration No.": accounts.erp_vat,
            "Created On": [DAYS[d].date() for d in accounts.created],
        }
    )
    bills, missing_ref = [], 0
    doc = 90000001
    for o in opps:
        if not o["won"]:
            continue
        g = srng if o["pid"] is None else rng
        parts = [1.0] if g.random() < 0.65 else [0.7, 0.3]
        mg_main = C.MATERIAL_GROUPS[o["cat"]][0]
        has_ref = g.random() >= D["erp_missing_opp_ref"]
        missing_ref += not has_ref
        so = f"{1000000000 + o['oid'] * 13}"
        for k, share in enumerate(parts):
            d = o["close"] + int(g.integers(0, 46)) + 30 * k
            if d >= N_DAYS:
                continue  # not billed yet
            net = o["amount"] * share * g.uniform(0.88, 1.02)
            mg = mg_main if k == 0 else C.SERVICE_MATERIAL[o["cat"]]
            bills.append(
                {
                    "Billing Document": str(doc),
                    "Billing Date": DAYS[d].date(),
                    "Sold-To": accounts.at[o["acc"], "erp_customer"],
                    "Sales Order": so,
                    "Customer Reference": f"SF-{o['number']}" if has_ref else "",
                    "Material Group": mg,
                    "Net Value": round(net, 0 if o["cur"] == "JPY" else 2),
                    "Currency": o["cur"],
                }
            )
            doc += 1
    costs = []
    for r in erp_costs:
        c = camps[r["camp"]]
        cc = COMPANY_CODE[c["region"]]
        cur = CC_CURRENCY[cc]
        costs.append(
            {
                "Posting Date": DAYS[r["day"]].date(),
                "Company Code": cc,
                "Cost Center": f"CC-MKT-{REG_ABBR[c['region']]}",
                "WBS Element": f"MKT-{c['code']}",
                "Vendor": VENDORS[c["channel"]],
                "Amount": to_local(r["usd"], cur, r["day"]),
                "Currency": cur,
                "Description": r["desc"],
            }
        )
    with pd.ExcelWriter(erp / "erp_extract.xlsx", engine="openpyxl") as xw:
        cust.to_excel(xw, sheet_name="Customer_Master", index=False)
        pd.DataFrame(bills).to_excel(xw, sheet_name="Billing_Documents", index=False)
        pd.DataFrame(costs).to_excel(xw, sheet_name="Marketing_Program_Costs", index=False)
    return bills, costs, dict(missing_opp_ref_orders=missing_ref)


# ---------------------------------------------------------------- main
def main():
    out = C.SOURCES
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    accounts = build_accounts()
    camps = build_campaigns()
    paid, erp_costs, lead_base = build_spend(camps)
    people, touches, opps = build_people(camps, accounts, lead_base)

    write_google_ads(out, camps, paid)
    overrides = write_linkedin(out, camps, paid)
    write_reference(out, camps, overrides)
    el_stats = write_eloqua(out, camps, people, touches, accounts)
    sf_stats = write_salesforce(out, camps, people, touches, opps, accounts)
    bills, costs, erp_stats = write_erp(out, camps, opps, accounts, erp_costs)

    # ---- ground truth, using the same rounding the extracts carry
    spend_by_ch = defaultdict(float)
    for r in paid:
        c = camps[r["camp"]]
        if c["channel"] == "Paid Social":
            spend_by_ch[c["channel"]] += to_usd(to_local(r["usd"], c["li_cur"], r["day"]), c["li_cur"], r["day"])
        else:
            spend_by_ch[c["channel"]] += round(r["usd"], 2)
    for r in erp_costs:
        c = camps[r["camp"]]
        cur = CC_CURRENCY[COMPANY_CODE[c["region"]]]
        spend_by_ch[c["channel"]] += to_usd(to_local(r["usd"], cur, r["day"]), cur, r["day"])

    sourced = {ch: defaultdict(float) for ch in [*C.CHANNELS, SALES_SOURCED_LABEL]}
    for p in people:
        s = sourced[camps[p["camp"]]["channel"]]
        s["leads"] += 1
        s["qualified_leads"] += p["ql_day"] is not None
    rev_by_opp = defaultdict(float)
    for b in bills:
        d = (pd.Timestamp(b["Billing Date"]) - DAYS[0]).days
        rev_by_opp[b["Sales Order"]] += to_usd(b["Net Value"], b["Currency"], d)
    for o in opps:
        s = sourced[o["src_channel"]]
        s["opportunities"] += 1
        s["won_opportunities"] += o["won"]
        s["pipeline_usd"] += to_usd(o["amount"], o["cur"], o["day"])
        s["revenue_usd"] += rev_by_opp.get(f"{1000000000 + o['oid'] * 13}", 0.0)
    for ch in C.CHANNELS:
        sourced[ch]["spend_usd"] = spend_by_ch[ch]

    def total(k):
        return round(sum(s[k] for s in sourced.values()), 2)

    billed_customers = {b["Sold-To"] for b in bills}
    truth = dict(
        generated_with_seed=C.SEED,
        period=[C.START.isoformat(), C.END.isoformat()],
        totals=dict(
            spend_usd=total("spend_usd"),
            leads=int(total("leads")),
            qualified_leads=int(total("qualified_leads")),
            opportunities=int(total("opportunities")),
            won_opportunities=int(total("won_opportunities")),
            pipeline_usd=total("pipeline_usd"),
            billed_revenue_usd=round(sum(rev_by_opp.values()), 2),
        ),
        sourced_by_channel={ch: {k: round(v, 2) for k, v in s.items()} for ch, s in sourced.items()},
        row_counts=dict(
            accounts=len(accounts),
            campaigns=len(camps),
            people=len(people),
            touches=len(touches),
            opportunities=len(opps),
            billing_lines=len(bills),
            erp_cost_postings=len(costs),
            paid_media_rows=len(paid),
            **el_stats,
        ),
        planted_defects=dict(
            **sf_stats,
            **erp_stats,
            eloqua_duplicate_contacts=el_stats["duplicate_contacts"],
            linkedin_campaigns_without_code=len(overrides),
            crm_accounts_region_null=int((accounts.crm_region == "").sum()),
            crm_accounts_tax_id_missing=int((accounts.crm_tax_id == "").sum()),
            erp_billed_customers_unmatchable=int(
                accounts[accounts.erp_customer.isin(billed_customers) & accounts.erp_unmatched].shape[0]
            ),
            erp_billed_customers=len(billed_customers),
        ),
    )
    tdir = C.ROOT / "data" / "truth"
    tdir.mkdir(parents=True, exist_ok=True)
    (tdir / "ground_truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")

    t = truth["totals"]
    print(
        f"Spend ${t['spend_usd']:,.0f} | leads {t['leads']:,} | QL {t['qualified_leads']:,} | "
        f"opps {t['opportunities']:,} | won {t['won_opportunities']:,} | pipeline ${t['pipeline_usd']:,.0f} | "
        f"billed ${t['billed_revenue_usd']:,.0f}"
    )
    print(
        f"{'channel':<22}{'spend':>11}{'leads':>7}{'CPL':>7}{'QL':>6}{'CPQL':>8}{'opps':>6}{'won':>5}{'revenue':>12}{'ROMI':>7}"
    )
    for ch, s in truth["sourced_by_channel"].items():
        s = {
            k: s.get(k, 0.0)
            for k in ("spend_usd", "leads", "qualified_leads", "opportunities", "won_opportunities", "revenue_usd")
        }
        cpl = s["spend_usd"] / max(s["leads"], 1)
        cpql = s["spend_usd"] / max(s["qualified_leads"], 1)
        romi = (s["revenue_usd"] - s["spend_usd"]) / s["spend_usd"] if s["spend_usd"] else float("nan")
        print(
            f"{ch:<22}{s['spend_usd']:>11,.0f}{s['leads']:>7,.0f}{cpl:>7,.0f}{s['qualified_leads']:>6,.0f}"
            f"{cpql:>8,.0f}{s['opportunities']:>6,.0f}{s['won_opportunities']:>5,.0f}{s['revenue_usd']:>12,.0f}{romi:>7.1f}"
        )
    print("Defects:", truth["planted_defects"])


if __name__ == "__main__":
    main()
