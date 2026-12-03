"""Shared settings for the synthetic five-source generator.

Every number that shapes the data lives here, so the planted story can be
tuned without touching generation logic.
"""

from datetime import date
from pathlib import Path

SEED = 42
START = date(2023, 12, 1)  # source history begins a year before the report window, as real systems do
REPORT_START = date(2024, 1, 1)  # the report shows calendar 2024 to 2026 year to date; Dec 2023 is warm-up
REVENUE_START = date(2025, 1, 1)  # won deals and billed revenue are complete from here
END = date(2026, 11, 30)
CAMPAIGN_SCALE = 1.5  # campaigns per channel scale with the 36-month history, keeping monthly volumes level

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "data" / "sources"

# Channel profiles. cpl = cost per lead; *_rate = stage conversion;
# deal_mult scales the product-category base deal; cycle = days opp -> close.
CHANNELS = {
    "Paid Search": dict(code="PS", n=10, cpl=200, ql=0.15, opp=0.40, win=0.25, deal_mult=0.8, cycle=75),
    "Paid Social": dict(code="PSO", n=8, cpl=60, ql=0.02, opp=0.30, win=0.20, deal_mult=0.7, cycle=90),
    "Display": dict(code="DSP", n=7, cpl=160, ql=0.11, opp=0.30, win=0.22, deal_mult=0.7, cycle=90),
    "Email Nurture": dict(code="EML", n=8, cpl=90, ql=0.16, opp=0.40, win=0.24, deal_mult=0.8, cycle=70),
    "Webinars": dict(code="WEB", n=12, cpl=140, ql=0.28, opp=0.50, win=0.36, deal_mult=1.2, cycle=90),
    "Trade Shows & Events": dict(code="TSE", n=6, cpl=350, ql=0.25, opp=0.45, win=0.32, deal_mult=2.2, cycle=180),
    "Organic & Content": dict(code="ORG", n=6, cpl=70, ql=0.12, opp=0.35, win=0.26, deal_mult=1.0, cycle=100),
    "Partner Referral": dict(code="PRT", n=6, cpl=280, ql=0.42, opp=0.55, win=0.30, deal_mult=1.1, cycle=120),
}

# Monthly spend per always-on campaign (USD), or cost per event for events.
MONTHLY_SPEND = {
    "Paid Search": 6000,
    "Paid Social": 3500,
    "Display": 4000,
    "Email Nurture": 2500,
    "Organic & Content": 3000,
    "Partner Referral": 4000,
}
EVENT_COST = {"Webinars": 16000, "Trade Shows & Events": 150000}

# Planted story 4: Display spend ramps over the last two quarters, leads do not.
DISPLAY_RAMP_FROM = date(2026, 6, 1)
DISPLAY_RAMP_MULT = 2.2

# ---- Business taxonomy, modelled on a public life-sciences company's annual report (see docs/business_context.md).
# The filing supplies the structure and the rough mix only; every record stays synthetic.
#
# Product hierarchy: business segment -> business line (the 10-K's Note 2 revenue lines)
# -> product category (our own split of Life Sciences Solutions, following Item 1's
# Reagents / Instruments / Technology and Licensing headings).
PRODUCT_HIERARCHY = {  # category: (business line, business segment, base deal USD, campaign mix weight)
    "Reagents & Consumables": ("Life Sciences Solutions", "Life Sciences", 12000, 0.20),
    "Instruments": ("Life Sciences Solutions", "Life Sciences", 85000, 0.15),
    "Services & Licensing": ("Life Sciences Solutions", "Life Sciences", 30000, 0.07),
    "Software": ("Software", "Life Sciences", 45000, 0.08),
    "Immunodiagnostics": ("Immunodiagnostics", "Diagnostics", 40000, 0.30),
    "Reproductive Health": ("Reproductive Health", "Diagnostics", 55000, 0.20),
}
# Sales-sourced deals: opened by reps on the account with no lead and no campaign touch.
# share = share of all opportunities; marketing then earns credit for roughly 55-65% of billed revenue.
SALES_SOURCED = dict(share=0.40, win=0.30, deal_mult=1.3, cycle=110)
PRODUCT_CATEGORIES = {k: v[2] for k, v in PRODUCT_HIERARCHY.items()}  # base deal size, USD
CATEGORY_MIX = {k: v[3] for k, v in PRODUCT_HIERARCHY.items()}  # ~ FY2025 revenue mix by line
CATEGORY_MIX_BY_CHANNEL = {  # channel tilts on top of the default mix
    "Trade Shows & Events": [0.10, 0.40, 0.05, 0.05, 0.25, 0.15],
    "Paid Social": [0.45, 0.05, 0.05, 0.15, 0.20, 0.10],
}
# ERP material groups roll up to the product categories above.
MATERIAL_GROUPS = {
    "Reagents & Consumables": ["RGT-KIT", "RGT-ABS"],
    "Instruments": ["INS-IMG", "INS-LH"],
    "Services & Licensing": ["SVC-FLD", "SVC-LIC"],
    "Software": ["SW-SUB", "SW-LIC"],
    "Immunodiagnostics": ["IDX-ASY", "IDX-SVC"],
    "Reproductive Health": ["RH-NBS", "RH-SVC"],
}
# Second (service) invoice on a split order books to this material group.
SERVICE_MATERIAL = {
    "Reagents & Consumables": "SVC-FLD",
    "Instruments": "SVC-FLD",
    "Services & Licensing": "SVC-FLD",
    "Software": "SW-SUB",
    "Immunodiagnostics": "IDX-SVC",
    "Reproductive Health": "RH-SVC",
}

# Customer segments follow the customers the 10-K names for each business segment.
SEGMENTS = {  # customer segment: (business segment served, deal multiplier, share of accounts)
    "Pharma & Biotech": ("Life Sciences", 1.35, 0.30),
    "Academic & Government Research": ("Life Sciences", 0.70, 0.20),
    "Hospitals & Clinical Labs": ("Diagnostics", 1.00, 0.38),
    "Public Health & Screening": ("Diagnostics", 1.20, 0.12),
}
CROSS_SEGMENT_LEADS = 0.10  # share of a campaign's leads from accounts outside its business segment

# Regions follow the 10-K's geographic markets: Americas, Europe, Asia.
# country -> (region, ERP billing currency, VAT prefix)
COUNTRIES = {
    "United States": ("Americas", "USD", "US"),
    "Canada": ("Americas", "USD", "CA"),
    "Brazil": ("Americas", "USD", "BR"),
    "Germany": ("Europe", "EUR", "DE"),
    "France": ("Europe", "EUR", "FR"),
    "Netherlands": ("Europe", "EUR", "NL"),
    "Switzerland": ("Europe", "EUR", "CH"),
    "Sweden": ("Europe", "EUR", "SE"),
    "United Kingdom": ("Europe", "GBP", "GB"),
    "China": ("Asia", "USD", "CN"),
    "Japan": ("Asia", "JPY", "JP"),
    "Australia": ("Asia", "USD", "AU"),
    "Singapore": ("Asia", "USD", "SG"),
    "South Korea": ("Asia", "USD", "KR"),
    "India": ("Asia", "USD", "IN"),
}
# Account mix by country, loosely following the 10-K's revenue by geography
# (Americas ~44%, Europe ~29%, Asia ~27%; US and China the largest single countries).
COUNTRY_WEIGHTS = [0.38, 0.03, 0.03, 0.08, 0.05, 0.03, 0.03, 0.03, 0.06, 0.12, 0.06, 0.03, 0.02, 0.03, 0.02]
LEGAL_SUFFIX = {
    "Germany": "GmbH",
    "Switzerland": "AG",
    "France": "SAS",
    "Netherlands": "B.V.",
    "Sweden": "AB",
    "United Kingdom": "Ltd",
    "Japan": "K.K.",
}

# FX: USD per 1 unit of currency, starting points for a random walk.
FX_START = {"EUR": 1.08, "GBP": 1.27, "JPY": 0.0068}

N_ACCOUNTS = 1500

# Planted integration defects (rates).
DEFECTS = dict(
    eloqua_duplicate_contacts=0.03,  # same person, second ContactID, upper-case email
    crm_email_mismatch=0.025,  # CRM lead email edited after sync -> identity exception
    crm_region_null=0.06,  # Account.Region__c blank, derive from country
    crm_tax_id_missing=0.05,  # crosswalk falls back to normalised name
    erp_name_unmatched=0.008,  # ERP customer matches nothing -> exceptions_account
    erp_missing_opp_ref=0.02,  # sales order lacks the opportunity number
    linkedin_name_without_code=0.25,  # LinkedIn campaign names missing the UTM code -> override file
    utm_case_noise=0.10,  # utm_campaign in odd case / trailing space
)
