# Synthetic data rules

These rules govern how `src/generate_sources.py` builds the five source extracts. Every tunable number lives in `src/config.py`; this page explains what each rule does and why.

## 1. Provenance: what the data is and is not

| Rule | Detail |
|---|---|
| **No company records** | No record comes from Revvity or any other company. No Revvity product, brand, customer, event or campaign name appears in the data. |
| **Public taxonomy only** | Business segments, business lines, customer types and regions follow Revvity's public FY2025 10-K, and the campaign product mix and country mix roughly follow its revenue disaggregation. The filing contributes structure and proportions, never records. Detail and citations: [business_context.md](business_context.md). |
| **No public dataset rows** | The Kaggle and Hugging Face marketing datasets informed column choices only. No row was copied or sampled from them. |
| **Assumptions, not benchmarks** | Cost per lead, conversion rates, deal sizes and cycle lengths are judgement calls for a plausible B2B life-science market. Neither the 10-K nor any published benchmark backs them, and the README must not present them as industry or company figures. |
| **Designed findings are disclosed** | The four headline patterns were planted on purpose (section 6). The README says so next to the findings. |

## 2. Fiction rules

- **Companies:** names combine a word list (`Helix`, `Cobalt`, …) with a segment noun (`Genomics`, `Diagnostics`, …). They are random combinations, not real firms; a match with a real company name would be coincidence.
- **People:** first and last names drawn independently from two 40-name lists; no real individuals.
- **Events, webinars and vendors:** invented (`Global Lab Automation Expo`, `Webinar Platform Services`). Real conference and vendor brands are excluded.
- **Identifiers:** Salesforce-style IDs, VAT numbers, ERP numbers and campaign codes have the right shape but follow no real registry. VAT numbers carry a country prefix plus 9 random digits and will not pass a real checksum.
- **Emails:** `first.last@<companyname>.<country TLD>`. The domains are made up but could exist. Never send mail to them. Before the repo goes public, switch them to the reserved `.example` TLD (RFC 2606).

## 3. Reproducibility

- One seeded generator: `numpy.random.default_rng(42)`. Same seed and config, same rows and values (only file metadata such as the Excel creation time differs).
- Period: 1 Dec 2023 to 30 Nov 2026 (1,096 days). The report shows calendar 2024 to 2026 year to date, with won deals and revenue from 2025; Dec 2023 and the 2024 deal ramp are warm-up history, so deals and invoices already in flight enter the window as they would in a real business. Anything that would fall after 30 Nov 2026 (a close date, an invoice) is left open or unbilled, as it would be in a real extract.
- The generator writes `data/truth/ground_truth.json` with its own totals. The pipeline must reconcile to it; any change to the rules is checked by rerunning `python src/medallion.py`.
- Changing any config value reshuffles the random sequence, so all figures move. After a change, re-verify the README findings.

## 4. Entity rules

### Accounts (1,500)
| Attribute | Rule |
|---|---|
| Customer segment | Pharma & Biotech 30% and Academic & Government Research 20% (buy Life Sciences); Hospitals & Clinical Labs 38% and Public Health & Screening 12% (buy Diagnostics) |
| Country | 15 countries, weighted so Americas ≈ 44%, Europe ≈ 29%, Asia ≈ 27% (US 38%, China 12%, Germany 8%, …); region (Americas, Europe, Asia) and billing currency follow from country |
| Size tier | Employees ~ lognormal(6.5, 1.4): over 5,000 Enterprise, over 500 Mid-Market, else SMB |
| ERP name | CRM name + local legal suffix (GmbH, K.K., Inc., …); 40% upper-cased |

### Campaigns (63)
| Attribute | Rule |
|---|---|
| Count per channel | Paid Search 10, Paid Social 8, Display 7, Email Nurture 8, Webinars 12, Trade Shows 6, Organic & Content 6, Partner Referral 6 |
| Region | Rotates through a fixed list per channel; Organic & Content is Global |
| Product category | Six categories under four business lines and two business segments (see `config.PRODUCT_HIERARCHY`). Default mix follows the 10-K revenue lines (Reagents 20%, Instruments 15%, Services & Licensing 7%, Software 8%, Immunodiagnostics 30%, Reproductive Health 20%); trade shows lean to Instruments (40%), Paid Social to Reagents (45%) |
| Target segment | 50% "All", otherwise one customer segment that buys the campaign's business segment |
| Webinar names | Topic chosen to match the campaign's product category |
| Always-on dates | Staggered evenly across the period (±20 days), with some already running on day 0 and some still live at the end, so coverage stays level; each runs 365–540 days; the last three Display campaigns run to the end. Campaign counts per channel are 1.5× the profile `n` (95 campaigns) to cover 36 months |
| Event dates | Evenly spaced (±10 days). Webinars promote for 28 days; trade shows are active from 90 days before (deposit) to 2 days after |
| Code | `MCI-<channel>-<product>-<region>-<nn>`, the key every source system shares in some form |

## 5. Behaviour rules

### Spend
| Channel type | Rule |
|---|---|
| Paid media (Search, Social, Display) | Daily spend = monthly budget / 30.4 × weekday factor (1.15 weekdays, 0.6 weekends) × lognormal noise (σ 0.25). Impressions from a channel CPM, clicks drawn from a channel click-through rate |
| Always-on programmes (Email, Content, Partner) | One ERP cost posting per month, prorated for partial months, ±15% noise |
| Webinars | Event cost ±15%: 65% posted 21 days before, 35% on the day |
| Trade shows | Event cost ±15%: 40% deposit 90 days before, 45% on the day, 15% travel 10 days after |
| Currency | LinkedIn Europe campaigns bill in EUR or GBP; ERP company code DE10 posts in EUR; everything else in USD |
| FX | Daily random walk (σ 0.4% a day) from EUR 1.08, GBP 1.27, JPY 0.0068 USD per unit |

### Funnel
| Stage | Rule |
|---|---|
| Lead | Daily leads ~ Poisson(baseline spend / channel CPL). Webinar registrations spread over the 28-day promotion; trade show scans on event days 0–2 |
| Account assignment | A lead's account comes from the campaign's region (any region if Global) and from the customer segments that buy the campaign's business segment: 70% from the targeted segment when the campaign has one. 10% of leads come from any segment (a hospital lab reading a research webinar) |
| Later touches | Poisson(1.8) more touches within 240 days, chosen by channel weight (Email and Webinars most likely) from campaigns active in the lead's region. One campaign-member record per lead per CRM campaign |
| Qualified lead | Probability = channel rate × (1 + 0.12 × later touches, capped at 3); qualified 3 + Gamma(2, 12) days after creation |
| Opportunity | Channel rate; created 5–40 days after qualification. The product must suit the buyer: if the campaign's business segment matches the account's, 70% inherit the campaign's category; otherwise the category is drawn from the account's business segment using the 10-K mix |
| Amount | Category base (Reagents $12k, Instruments $85k, Services & Licensing $30k, Software $45k, Immunodiagnostics $40k, Reproductive Health $55k) × channel deal multiplier × customer-segment multiplier (Pharma 1.35, Academic 0.7, Hospitals 1.0, Public Health 1.2) × lognormal noise (σ 0.35), in the account's currency, rounded to 100 (10,000 for JPY) |
| Close | Created date + channel cycle × lognormal noise (σ 0.3). Closed in period: won at the channel win rate. Still open: stage set by elapsed share of cycle |
| Billing | Won deals only. 65% one invoice; 35% split 70/30, the second a service line in the same business line 30 days later. Billed 0–45 days after close at 88–102% of amount (discounts, partial delivery) |

### Channel economics (`config.CHANNELS`)
| Channel | CPL | Lead → QL | QL → Opp | Win | Deal × | Cycle (days) |
|---|---|---|---|---|---|---|
| Paid Search | 200 | 15% | 40% | 25% | 0.8 | 75 |
| Paid Social | 60 | 2% | 30% | 20% | 0.7 | 90 |
| Display | 160 | 11% | 30% | 22% | 0.7 | 90 |
| Email Nurture | 90 | 16% | 40% | 24% | 0.8 | 70 |
| Webinars | 140 | 28% | 50% | 36% | 1.2 | 90 |
| Trade Shows & Events | 350 | 25% | 45% | 32% | 2.2 | 180 |
| Organic & Content | 70 | 12% | 35% | 26% | 1.0 | 100 |
| Partner Referral | 280 | 42% | 55% | 30% | 1.1 | 120 |

## 6. Planted story

| Finding | Mechanism |
|---|---|
| Paid Social: cheapest leads, worst cost per qualified lead | Lowest CPL (60) with a 2% qualification rate and a low weight for later touches |
| Webinars: best return | Moderate CPL with the highest qualification and win rates |
| Trade shows: largest deals, longest cycle | Deal multiplier 2.2, 180-day cycle, Instruments-heavy |
| Display: spend up, qualified leads flat | From 1 Jun 2026 Display spend × 2.2, while leads are generated from the pre-increase baseline |

## 7. Planted defects

Each defect mirrors a common real-world integration problem and has a fix or an exception table in the silver layer (see `integration_map.md`).

| Defect | Rate |
|---|---|
| Eloqua duplicate contact (upper-case email or trailing space) | 3% of contacts |
| CRM lead email edited after sync (identity can't match) | 2.5% of marketing-sourced leads |
| CRM account region blank | 6% |
| CRM account tax ID blank | 5% |
| ERP customer renamed with no VAT (crosswalk can't match) | 0.8% |
| ERP sales order missing opportunity reference | 2% of won deals (seed 42 draws 13 of 540, 2.4%) |
| LinkedIn campaign name without UTM code | 25% of LinkedIn campaigns |
| `utm_campaign` in wrong case or padded | 10% of rows |
| Channel label variants in CRM campaigns and LeadSource | every campaign draws from 3–4 spellings; 20% of LeadSource values blank, "Other" or wrong |
| Export formatting (preamble rows, footers, thousands separators, BOM, `M/D/YYYY`, epoch seconds) | always |

## 8. Change rules

1. Change numbers in `config.py`, not in generator logic.
2. Rerun `python src/generate_sources.py` then `python src/medallion.py`; all gates must pass.
3. If a gate fails because a defect rate moved past its threshold, change the defect rate, not the gate.
4. Re-verify the four findings, then update the README and docs figures from `data/expected_totals.json`.
