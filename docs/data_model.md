# Data model

Two layers carry the model. The gold layer is a star schema of Delta tables (CSV locally). The Power BI semantic model imports it, adds two facts and the report's switch tables, and holds every measure. Every relationship is many-to-one and filters in a single direction, from dimension to fact.

## Gold star schema

```mermaid
erDiagram
    dim_date ||--o{ fact_spend : spend_date
    dim_date ||--o{ fact_lead : created_date
    dim_date ||--o{ fact_opportunity : created_date
    dim_date ||--o{ fact_attribution : opp_created_date
    dim_date ||--o{ fact_revenue : billing_date
    dim_channel ||--o{ dim_campaign : channel
    dim_campaign ||--o{ fact_spend : campaign_id
    dim_campaign ||--o{ fact_lead : source_campaign_id
    dim_campaign ||--o{ fact_opportunity : source_campaign_id
    dim_campaign ||--o{ fact_attribution : campaign_id
    dim_account ||--o{ fact_lead : account_id
    dim_account ||--o{ fact_opportunity : account_id
    dim_account ||--o{ fact_attribution : account_id
    dim_account ||--o{ fact_revenue : account_id
    dim_attribution_model ||--o{ fact_attribution : attribution_model
```

`dim_campaign → dim_channel` is the one snowflake link; it keeps the channel taxonomy (group, sort order) in one place. Each fact carries several dates; the semantic model below picks one active date relationship per fact and switches to the others with `USERELATIONSHIP`. Attributed Revenue is dated by billing date: the model applies each opportunity's attribution weights to its ERP billing lines.

Row counts from `dq_row_counts` (seed 42, run of 2 Dec 22:07 UTC; Fabric holds the same counts since 3 Dec):

| Table | Grain | Rows | Key columns |
|---|---|---|---|
| dim_date | Day, Dec 2023 – Dec 2027 (`is_in_reporting_period` marks Jan 2024 – Nov 2026; `is_revenue_complete` from Jan 2025; `is_complete_quarter`) | 1,492 | date, year_quarter, month_start, year_month |
| dim_channel | Channel + Unattributed | 9 | channel, channel_group, sort_order |
| dim_campaign | Campaign + Unattributed | 95 | campaign_id, channel, business_segment, business_line, product_category, campaign_region |
| dim_account | CRM account | 1,500 | account_id, region, customer_segment, business_segment, size_tier |
| dim_attribution_model | Model | 3 | attribution_model, sort_order |
| fact_spend | Campaign × day × platform | 12,071 | spend_usd, impressions, clicks |
| fact_lead | Lead | 29,897 | source_campaign_id, is_qualified |
| fact_opportunity | Opportunity: 2,098 from a lead, 1,399 sales-sourced with no lead | 3,497 | amount_usd, billed_revenue_usd, is_won, business_line |
| fact_revenue | ERP billing line | 1,205 | net_usd, business_line, opportunity_id (nullable; 25 lines have none) |
| fact_touch | Resolved touch | 78,524 | lead_id, campaign_id, touch_date |
| fact_attribution | Opportunity × campaign × model | 11,367 | weight, attributed_pipeline_usd, attributed_revenue_usd |
| agg_campaign_day | Source campaign × day (B5j, 3 Dec) | 18,016 | campaign_id, date, six additive counts (below) |

`fact_touch` is not loaded into the semantic model; the model reads it once in Power Query to build qualified-lead credit.

**Channel groups.** Since 3 Dec, `src/medallion.py` writes `dim_channel.channel_group` as the owner's reporting groups: Online (Paid Search, Paid Social, Display, Email Nurture, Webinars, Organic & Content), Offline (Trade Shows & Events), Partner (Partner Referral) and Unattributed. Fabric gold and, since the B5j rerun of `python src/medallion.py` (3 Dec), the local `data/lakehouse/dim_channel.csv` carry them.

### agg_campaign_day (Page 2 rates, precomputed)

The Page 2 campaign ranking and the channel table's rate columns used to follow every lead and deal through time for every campaign at query time, which hit the Power BI Service memory limit (`rsQueryMemoryLimitExceeded`) when Rank by was a rate. `campaign_day()` in `src/medallion.py` now does that work once in gold, in the local build and in the Fabric `03_gold` notebook alike (same code, `dbo.agg_campaign_day` in Fabric).

**Grain: source campaign × day.** Each count sits on the day its report measure filters by, so a date window over this table returns what the old measure returned:

| Column | Type | Counted on | Meaning | Used by |
|---|---|---|---|---|
| campaign_id | text | – | Source campaign of the lead or deal (`fact_lead.source_campaign_id`, `fact_opportunity.source_campaign_id`), UNATTRIBUTED included | relationship to Dim_Campaign |
| date | date | – | The day the counts fall on (see the next column) | relationship to Dim_Date |
| leads | int | lead created date | Leads created, all sources | Campaign Qualification Rate (denominator) |
| leads_qualified | int | lead created date | Of those leads, the ones Sales qualified (at any later date) | Campaign Qualification Rate (numerator) |
| eligible_qls | int | qualified date + 60 days | Qualified leads whose 60-day conversion window closes that day | QL-to-Opportunity Rate (denominator, 10-lead threshold) |
| converted_qls | int | qualified date + 60 days | Of those, leads whose opportunity was created within 60 days of qualification (`Converted Within 60 Days`) | QL-to-Opportunity Rate (numerator) |
| closed_deals | int | opportunity close date | Marketing-sourced opportunities closed, won or lost | Closed-Won Rate (denominator, 5-deal threshold) |
| won_deals | int | opportunity close date | Marketing-sourced opportunities won | Closed-Won Rate (numerator) |

**Why day, not month.** The QL-to-Opportunity Rate counts leads qualified from 60 days before the period starts to 60 days before it ends (for YTD 2026: 2 Nov 2025 to 1 Oct 2026). Storing the count on the day the window closes (qualified date + 60) turns that shifted window into the reporting window itself, but only at day grain: a month bucket would mix leads from both sides of the cut. 18,016 rows of integers load in well under a second.

**Why no segment, region or channel column.** Business Segment, Campaign Region, Channel Group and Channel are attributes of the campaign, so the relationship to Dim_Campaign carries every Page 2 filter. No measure that reads this table uses attribution credit, so it has no model column. Dim_Account filters (country, account segment) do not reach this table; Page 2 has none.

**Rates stay ratios of sums.** Every column is additive, so the rates aggregate correctly over any channel, segment, region or period: rate = SUM(numerator) / SUM(denominator).

**Checks.** `validate()` adds two gates (the local run and Fabric `04_validate`): the row count equals a rebuild from `fact_lead` and `fact_opportunity`, and the column sums equal the source facts (29,897 leads / 5,150 qualified / 5,150 eligible / 2,098 converted / 1,826 closed / 534 won).

## Semantic model (Power BI, Import)

The model imports the gold CSVs from one folder parameter, `DataFolder`, through one function, `fnReadCsv`, so every query shares one data source. Staging queries type each gold table and are not loaded. Since 3 Dec (B5b part 2) the model imports from the `lh_mci` lakehouse SQL endpoint: the parameter `Source` = Fabric makes `fnReadCsv` read `dbo.<table>` through `FabricSqlEndpoint` and `FabricDatabase`, and `Source` = Local reads the CSVs again. Direct Lake follows once the two Power Query facts move into the gold notebook.

### Tables

| Table | Grain / content | Active date relationship | Inactive (USERELATIONSHIP) |
|---|---|---|---|
| Dim_Date | Day, Dec 2023 – Dec 2027; marked as the date table; Year, Quarter, Year Quarter, Month, Year Month, Month Start, Is Reporting Period, Is Revenue Complete, Is Complete Quarter | – | – |
| Dim_Channel | 8 channels + Unattributed: Channel, Channel Short ("Trade Shows"), Channel Group, Channel Category (the gold column), Is Paid Media | – | – |
| Dim_Campaign | 95 rows: Campaign, Campaign Label, Code, Type, Business Segment, Business Line, Product Category, Target Segment, Campaign Region (Global shown as Others), Start and End Date | – | – |
| Dim_Account | Account, Country, Map Country (calculated, for the shape map), Region, Customer Segment, Account Business Segment, Size Tier | – | – |
| Dim_Attribution Model | First Touch, Last Touch, Linear, with Model Label (First touch, Last touch, Linear), sorted in that order (owner, 3 Dec) | – | – |
| Fact_Spend | Campaign × day × platform: Spend, Impressions, Clicks | Spend Date | – |
| Fact_Lead | One row per lead, plus Opportunity Created Date, Converted Within 60 Days, Opportunity Flow, Lead Outcome | Qualified Date | Created Date |
| Fact_Opportunity | Amount, Billed Revenue, Stage, Is Closed, Is Won, Is Marketing Sourced | Close Date | Created Date |
| Fact_Revenue | ERP billing lines, with the opportunity's source campaign | Billing Date | – |
| Fact_Attribution | Opportunity × campaign × model: Weight, Attributed Pipeline, Attributed Won Opps | Opp Close Date | Opp Created Date |
| Fact_Attributed Revenue | Billing line × campaign × model: net revenue × the opportunity's weight (Power Query) | Billing Date | – |
| Fact_QL Credit | Qualified lead × campaign × model: touches up to the qualified date; First and Last Touch give 1, Linear splits 1 equally per touch (Power Query, from fact_touch) | Qualified Date | – |
| Fact_Campaign Day | Hidden. `agg_campaign_day` (B5j): campaign × day with Leads, Leads Qualified, Eligible QLs, Converted QLs, Closed Deals, Won Deals; read only by the Page 2 rate measures (Campaign Qualification Rate, Campaign QL-to-Opportunity Rate, Campaign Closed-Won Rate, QL-to-Opportunity Rate CY (Shown), Closed-Won Rate CY (Shown)) | Date | – |

The facts also link to Dim_Campaign and Dim_Account (Fact_Spend has no account); the attribution facts link to Dim_Attribution Model; Dim_Campaign links to Dim_Channel. Fact_Campaign Day links to Dim_Date and Dim_Campaign only. That makes 29 relationships. Every key column is hidden.

**Channel Group.** `Dim_Channel[Channel Group]` is computed in Power Query from the channel name: Trade Shows & Events → Offline, Partner Referral → Partner, Unattributed → Unattributed, every other channel → Online, sorted Online, Offline, Partner, Unattributed. The gold column is loaded beside it as `Channel Category`. Both now hold the same groups wherever gold is current (Fabric today; local after the rerun above), so the Power Query rule can give way to the gold column. Until then, the computed column keeps the report right on either source.

**Unattributed.** Pipeline, opportunities, won and closed deals count marketing-sourced rows only (`Is Marketing Sourced`). CPL, CPQL, QL-to-Opportunity Rate and the scenario use sourced counts. Attributed measures leave out the Unattributed campaign. Leads, Sales-Qualified Leads and the Qualification Rate count every source. Channel visuals filter `Dim_Channel[Channel Group] <> "Unattributed"`.

### Switch and parameter tables

All are disconnected: slicers bind to them and measures read them.

| Table | Values | Default |
|---|---|---|
| Year | 2024, 2025, 2026 | 2026, the latest data year |
| Compare | MoM, QoQ, YoY (labels LM, LQ, LY) | YoY |
| Metric | Pipeline Value, Pipeline per $, Sales-Qualified Leads, Attributed Revenue, Marketing Spend | Sales-Qualified Leads |
| Rank By | Pipeline per $, Marketing ROI, Attributed Pipeline, Qualification Rate, QL-to-Opp. Rate, Closed-Won Rate | Pipeline per $ |
| Paid View | Volume, Rates (Page 2 paid media funnel) | Volume |
| Map Region | All regions, Americas, Europe, Asia (calculated) | All regions |
| Share Trade Shows, Paid Search, Display, Paid Social, Partner Referral, Email Nurture, Webinars, Organic & Content | 0–60%, step 1 (what-if) | the selected year's YTD share |
| Cost per Lead Improvement | −20% to +30%, step 1 | 0 |
| Lead Quality | −5 to +5 pp, step 0.5 | 0 |

### Measures

363 measures in `_Measures`, in display folders by page. Base measures sit in `00 Base`; period variants follow the naming `<Measure> CY`, `<Measure> PP`, `<Measure> vs PP %` (rates `vs PP pts`).

| Folder | Measures | Holds |
|---|---|---|
| 00 Base (with Period, Ratios, Labels) | 53 | Spend, leads, qualified leads, opportunities, pipeline, closed-won, billed and attributed revenue, qualified-lead credit; period windows (CY, PP, YTD, trend); ratios such as Pipeline per $, CPL, CPQL, Qualification Rate, Marketing ROI, QL-to-Opportunity Rate, Closed-Won Rate |
| 01 Overview | 94 | Page 1: period variants, the selected metric, funnel cohort rates, 12-month trends, monthly chart, channel mix, map, KPI card and panel images |
| 02 Channel | 123 | Page 2: period variants, trends, channel and regional tables, efficiency matrix, campaign ranking and panel, card and flow images |
| 03 Projection | 81 | Page 3: slider values, the year-to-date basis and baselines, per-channel reallocation, estimated outputs, planner and impact images |
| 90 QA | 12 | Row counts per table and the attribution weight check |

Every period window is hand-written to end on 30 Nov, the data date, because the built-in time intelligence cannot express "Q3 vs Q2 of the selected year". Definitions and reference values: [metric_definitions.md](metric_definitions.md).

## Medallion layers

| Layer | Tables | Purpose |
|---|---|---|
| Bronze | `bronze_*` (20), plus `ctl_api_pull_log` in Fabric | Source as delivered, all text, plus `_source_system`, `_file_name`, `_ingested_at` |
| Silver | `silver_*`, `map_identity`, `xref_account`, `exceptions_*` | Typed, conformed, USD, identity and crosswalk resolved; rejects kept, never dropped |
| Gold | `dim_*`, `fact_*`, `agg_campaign_day` | Star schema for the semantic model, plus one precomputed campaign × day table for the Page 2 rates |
| Quality | `dq_results`, `dq_row_counts` | 28 gate results (26 + the two `agg_campaign_day` gates, B5j) and the info checks, and row counts per table per run |
