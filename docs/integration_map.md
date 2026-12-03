# Integration map

Five systems describe the same marketing-to-revenue journey, and no two share a key. This page lists each join the pipeline makes, the rule it uses, and where unmatched records go. All logic lives in `src/medallion.py` (`silver()`), and every rate below is checked in `dq_results`.

## Sources

| System | Mimics | Format as delivered | Grain | Rows (seed 42) |
|---|---|---|---|---|
| Google Ads | Campaign report export | CSV with 2 preamble rows, thousands separators, a `Total` footer | Campaign × day | 7,772 (+ footer) |
| LinkedIn Ads | Campaign Manager export, one per ad account | 3 CSVs (USD, EUR, GBP), UTF-8 BOM, 3 preamble rows, `M/D/YYYY` dates | Campaign × day | 3,897 |
| Eloqua | Bulk API export | Paged JSON; nested `contact`, `campaign` and `details` (key/value array); epoch-second dates | Contact; activity | 29,592 contacts; 71,265 activities |
| Salesforce CRM | Live database behind a REST API (Supabase Postgres); CSV object exports as the file fallback | JSON pages of 1,000 rows, Salesforce API field names, 18-character IDs, `SystemModstamp` for incremental pulls | One row per record | 1,500 accounts; 94 campaigns; 29,897 leads; 2,098 contacts; 3,497 opportunities (2,098 from leads, 1,399 sales-sourced); 8,852 campaign members |
| SAP ERP | Extract workbook | Excel: `Customer_Master`, `Billing_Documents`, `Marketing_Program_Costs` | Customer; billing line; cost posting | 1,500; 1,205; 402 |
| Reference | Business-owned mappings | 7 small CSVs, incl. the 10-K-aligned product hierarchy and customer segments | – | 4,476 rows, of which FX: 4,384 |

**In total:** 41 files, about 166,000 rows, land in 20 bronze tables. Silver writes 12 tables (about 162,000 rows) and 2,268 exception rows; row and match figures are from the 3 Dec run (`dq_row_counts`, `dq_results`).

## Joins

| # | From | To | Rule | Unmatched go to | Result |
|---|---|---|---|---|---|
| 1 | Google Ads row | CRM campaign | `utm_campaign` parsed from *Final URL suffix*, trimmed and upper-cased, matched to `Campaign.UTM_Code__c` | `exceptions_spend` | 100% |
| 2 | LinkedIn row | CRM campaign | Code parsed from the start of *Campaign Name*; if absent, `campaign_mapping_overrides.csv` by LinkedIn Campaign ID | `exceptions_spend` | 100% (6 campaigns via override) |
| 3 | ERP cost posting | CRM campaign | *WBS Element* `MKT-<code>` → code | `exceptions_spend` | 100% |
| 4 | Eloqua contact | CRM lead | Email trimmed and lower-cased; duplicate contacts (same normalised email) collapse to one person | `exceptions_identity` | 97.9% (869 duplicates merged) |
| 5 | Eloqua activity | CRM campaign | `campaign.crmCampaignId` when present; otherwise `utm_campaign` from `details` | `exceptions_touch` | 98.0% of touches (Eloqua activities and CRM campaign members) resolve to lead and campaign: 78,524 of 80,117 |
| 6 | ERP customer | CRM account | Exact VAT number = `Account.Tax_ID__c`; otherwise normalised name (legal suffixes and punctuation removed) + country | `exceptions_account` | 99.4% of billed customers (4 of 663 unmatched); of all 1,500 customers, 1,409 by tax ID, 76 by name + country, 15 unmatched |
| 7 | ERP billing line | CRM opportunity | `OPP-nnnnnn` extracted from *Customer Reference* | `exceptions_billing` (revenue kept, unattributed) | 97.9% |
| 8 | Any amount | USD | Daily rate from `fx_rates_daily.csv` on the transaction date | – | spend on spend date, pipeline on opportunity created date, revenue on billing date |
| 9 | Free-text channel labels | 8 conformed channels | `channel_taxonomy.csv` maps CRM channel field, LeadSource and UTM medium values | – | 100% |
| 10 | Product category, ERP material group | Business line and segment | `product_hierarchy.csv` (material group → category → line → segment, per the 10-K) | – | 100% of campaigns and billing lines |
| 11 | CRM account segment | Business segment | `customer_segment.csv` | – | 100% |

## Planted defects and the fix for each

| Defect | Where | Fix | Where to see it |
|---|---|---|---|
| Channel name variants (`paid_search`, `PPC `, `Programmatic`) | CRM Campaign | Taxonomy lookup on trimmed lower-case value | `silver_campaign.channel_raw` vs `channel` |
| `utm_campaign` in odd case or with spaces | Google Ads, Eloqua | Trim and upper-case before matching | join 1 and 5 |
| LinkedIn names without the UTM code | LinkedIn | Override table owned by marketing ops | `silver_marketing_spend.mapping_method` |
| Spend in EUR and GBP | LinkedIn, ERP | Daily FX to USD | `spend_local`, `currency`, `spend_usd` |
| Duplicate Eloqua contacts | Eloqua | Merge on normalised email | `map_identity.is_duplicate` |
| Lead email edited after sync | Salesforce | None possible; logged and counted | `exceptions_identity` |
| Blank `Region__c` | Salesforce Account | Derive from billing country | `silver_account.region_filled_from_country` |
| Missing tax ID | Salesforce Account | Fall back to name + country match | `xref_account.match_method` |
| Renamed ERP customer, no VAT | SAP | Cannot match; logged | `exceptions_account` |
| Sales order without opportunity reference | SAP | Revenue kept in totals, excluded from attribution | `exceptions_billing` |

## Attribution window

A touch counts toward an opportunity when it belongs to the opportunity's converted lead and happened on or before the opportunity's created date. A lead's **source campaign** is its earliest touch on or before the day after the lead was created. Leads and opportunities with no qualifying touch sit under the `Unattributed` campaign, so totals never drop rows.
