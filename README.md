# Marketing Channel Intelligence – which channels turn marketing spend into pipeline and revenue?

> [!IMPORTANT]
> **Five marketing and sales systems that share no common key, joined into one Power BI report on channel credit, efficiency and budget.** In 2026 year to date (Jan–Nov, linear attribution):
> - **Webinars return the most:** $73.2 of pipeline for each $1 of spend, against $30.1 for all channels.
> - **Paid Social buys the cheapest leads and the dearest qualified leads:** $63 per lead, but $2,566 per qualified lead, against $862 for all channels.
> - **Marketing ROI is 7.3x,** down 0.3x on last year (7.6x).
> - **Fewer qualified leads become opportunities:** QL-to-Opportunity Rate 40.2%, down 2.4 points on last year.

![Main menu of the Power BI report](docs/images/report_menu.png)

**[View the live report](https://app.fabric.microsoft.com/view?r=eyJrIjoiN2Y3ZDY2ZjEtZmM3MS00NGYzLTkwOGUtOTZiYjJjNGZiNmM0IiwidCI6IjYwNGJiNDE0LTgyYmItNDk5ZS1iMWRkLWNmYTNiYWZkM2E1YyIsImMiOjEwfQ%3D%3D)** · **[Ask the Insights Assistant](https://mci-ask.vercel.app)** · **[KPI dictionary (Excel)](docs/kpi_dictionary.xlsx)**

> **All data is synthetic.** A seeded Python generator (`src/generate_sources.py`, seed 42) simulates a B2B life sciences and diagnostics business. No record comes from a real company. The business taxonomy (Life Sciences and Diagnostics segments, four business lines, Americas, Europe and Asia) is inspired by Revvity's public FY2025 10-K, which supplies structure and rough proportions only ([business context](docs/business_context.md)).

## 1. How the data flows

![Architecture: five sources, the CRM through a REST API, into a Fabric lakehouse (bronze, silver, gold, quality gates and SQL reconciliation), an Import semantic model, a three-page Power BI report and the Insights Assistant](docs/images/architecture.png)

- **Sources.** A Salesforce-shaped CRM runs as a live Postgres database in Supabase behind a REST API (accounts, leads, campaigns, opportunities). Eloqua (marketing automation) delivers contacts and activities as paged JSON. Google Ads and LinkedIn Ads deliver daily campaign exports. SAP ERP delivers an Excel workbook of customers, invoices and marketing costs. Seven small reference tables hold the channel taxonomy, product hierarchy, regions and daily FX rates.
- **Bronze (Microsoft Fabric).** Each source lands as delivered, in Delta tables in OneLake, stamped with its load date. The CRM is pulled through its API in pages of 1,000, picking up only records changed since the last run.
- **Silver.** Cleans and matches the sources: one channel name per channel, one identity per person, ERP customers matched to CRM accounts, invoices matched to opportunities, every amount in USD. Records that cannot be matched go to exception tables and are counted, never dropped ([integration map](docs/integration_map.md)).
- **Gold.** A star schema of five dimensions and six fact tables (spend, leads, opportunities, revenue, touches, attribution credit under three models), plus a campaign-by-day table that precomputes the counts behind the conversion rates, so campaign rankings stay fast. A failed quality check stops the run before a wrong number reaches the report.
- **Power BI.** A semantic model in **Import mode**, stored as code (PBIP: TMDL model, PBIR report). It connects to the Fabric lakehouse's SQL analytics endpoint and imports the gold tables on each refresh. It does not use Direct Lake or DirectQuery: the model still builds two facts in Power Query, and Import keeps the published report fast on a trial capacity ([data model](docs/data_model.md), [architecture](docs/architecture.md)).

## 2. KPI documentation

- **[KPI dictionary (Excel)](docs/kpi_dictionary.xlsx): the main reference.** Each KPI in plain language, how to read it, worked examples with real leads and deals from the data, and Excel formulas that rebuild each figure. A web version: [kpi_dictionary.md](docs/kpi_dictionary.md).
- **[Reporting language standard](docs/reporting_language_standard.md):** ten rules that keep every card, guide and assistant answer in the same business language.
- **[Metric definitions](docs/metric_definitions.md):** every KPI, date rule and cohort rule, with the figure the report must return.
- **[Report guide](docs/report_guide.md):** how to read each page and visual.

## 3. How the data was created

The generator writes each system's extract in its native format: CSVs with preamble rows and footers, paged JSON, an Excel workbook and a database loaded through its API. Every rule and assumption is listed in [synthetic data rules](docs/synthetic_data_rules.md); the numbers live in `src/config.py`.

**The planted story.** Four patterns were built into the data on purpose, so the report has something real to find:

| Pattern | How it was planted |
|---|---|
| Paid Social: cheapest leads, worst cost per qualified lead | Lowest cost per lead with a 2% qualification rate |
| Webinars: best return | Moderate cost per lead with the highest qualification and win rates |
| Trade shows: largest deals, longest cycle | Larger deals and a 180-day sales cycle, so revenue lags spend by about two quarters |
| Display: spend up, qualified leads flat | Display spend more than doubles from June 2026 while its leads stay at the earlier level |

**The planted quirks.** Each source carries the defects real integrations meet: duplicate contacts in Eloqua, lead emails edited in the CRM after sync, blank regions and tax IDs on accounts, renamed ERP customers, invoices without an opportunity reference, LinkedIn campaigns without a tracking code, tracking codes in the wrong case, several spellings of one channel, and export formatting such as footers, byte-order marks and US dates. The silver layer fixes or isolates each one.

**Regenerate it.** Same seed, same rows:

```bash
uv sync --extra dev                       # Python 3.11+, dependencies pinned in uv.lock
uv run python src/generate_sources.py     # about 45 s; writes data/sources/
uv run python src/medallion.py            # bronze, silver, gold and the quality checks; writes data/lakehouse/
```

## 4. The dashboard

A main menu introduces the report and links to the Insights Assistant; three pages follow, each built for one question.

| Overview Performance | Channel & Campaign Analysis | Investment Projection |
|---|---|---|
| ![Overview Performance page](docs/images/report_page1_overview.png) | ![Channel and Campaign Analysis page](docs/images/report_page2_channel.png) | ![Investment Projection page](docs/images/report_page3_projection.png) |

- **Overview Performance.** *Are marketing results on track this year, and which channel groups drive them?* Five KPI cards with last year's value and a monthly trend (Pipeline Value, Pipeline per $, All Qualified Leads, Attributed Revenue, Marketing Spend), the funnel from lead to closed-won, the monthly trend against last year, the mix by channel group, credit by attribution model and a country map.
- **Channel & Campaign Analysis.** *Which channels and campaigns turn spend into qualified leads and pipeline most efficiently?* Six efficiency cards (CPL, CPQL, Qualification Rate, Pipeline per $, Marketing ROI, QL-to-Opportunity Rate), the flow of qualified leads to won, lost or open (a Sankey chart: hover any channel or ribbon for its numbers), a channel efficiency matrix, channel and regional tables, and the top and bottom five campaigns.
- **Investment Projection.** *What happens if budget moves between channels?* Move budget shares between the eight channels, improve cost per lead or lead quality, and read the estimated qualified leads, pipeline, revenue and pipeline per $ against this year's actuals.

## 5. What you can do in the report

- **Year and Compare:** pick 2024, 2025 or 2026 and compare with last year, last quarter or last month (YoY, QoQ, MoM). Every card and chart follows.
- **Attribution:** in the Page 2 Filters panel, switch credit between first touch, last touch and linear; Page 3 follows the same choice, and Page 1 shows all three side by side. Totals stay the same; only the split by channel changes.
- **Filters and Reset:** narrow Pages 1 and 2 to a business segment, region or channel group; Reset returns a page to its default view.
- **Report Guide and KPI Guide:** two buttons on every page. One explains how to use each visual, the other defines each KPI and how it is calculated.
- **Scenario planner:** a slider and a number box for each of the eight channels' budget shares, cost per lead and lead quality, with a region picker and a reset to the baseline.
- **Ask:** opens the Insights Assistant on the same page, year, comparison and filters.

**[Insights Assistant](https://mci-ask.vercel.app)** (Claude Haiku 5.5). It answers guided business questions on each page, such as "Which channel should get more budget?", with the number, what it means, one next step and the filters it used. It opens with the **top 3 highlights** for the current view, and in **explain mode** it describes how a metric is worked out or how to read a chart, from the KPI dictionary and report guide. Until it is connected to the published report, it answers from the saved, reconciled figures and labels them "Saved data". **Guardrails:** Claude never writes a query; it fills one read-only tool whose fixed templates read the report's own measures, and every answer states its filters and that attribution shows contribution, not cause ([how it works](ai/ask_mci/README.md)).

## The business questions it answers

| Question | Where to look |
|---|---|
| Which channels earn credit for leads and revenue? | Overview Performance: channel group mix and credit by attribution model; the attribution switch on the other pages |
| Which channels turn spend into pipeline most efficiently? | Channel & Campaign Analysis: efficiency cards, efficiency matrix, channel table and top and bottom campaigns |
| How should we reallocate the budget across channels? | Investment Projection: the scenario planner, with the efficiency matrix as the starting point |

## How we know the numbers are right

- **SQL reconciliation:** 36 checks restate every published figure from the written definitions, without reading the model. They run on DuckDB over the gold files and as T-SQL on the Fabric lakehouse; both returned the same 230 rows ([expected figures](docs/stage2/recon/expected_sql.csv)).
- **Data quality checks:** every pipeline run (`fabric/notebooks/04_validate`) applies 28 blocking gates plus information checks: match rates, no orphan keys, attribution credit summing to one, gold totals equal to the generator's own totals, and the campaign-by-day table equal to the facts it summarises. The last Fabric run passed all 28.
- **Assistant accuracy gate:** every guided question is answered and checked against the reconciled figures before release; the last full run passed 11 of the 11 questions the saved data covers ([results](ai/ask_mci/eval_results.md)).

## Limitations and next steps

- **Synthetic data.** The patterns were planted, and costs and conversion rates are assumptions, not industry benchmarks.
- **Attribution shows contribution, not cause.** Proving that a channel adds sales needs a holdout or geographic test.
- **Next:** Direct Lake on Fabric in place of Import, and a deal-journey view that follows one deal through every campaign it touched.

## Live demo

- **Power BI report (Publish to web):** https://app.fabric.microsoft.com/view?r=eyJrIjoiN2Y3ZDY2ZjEtZmM3MS00NGYzLTkwOGUtOTZiYjJjNGZiNmM0IiwidCI6IjYwNGJiNDE0LTgyYmItNDk5ZS1iMWRkLWNmYTNiYWZkM2E1YyIsImMiOjEwfQ%3D%3D
- **Insights Assistant:** https://mci-ask.vercel.app

## Run it yourself

1. Generate the data (section 3).
2. Run the four notebooks in `fabric/notebooks/` in your own Fabric workspace, then open `marketing-channel-intelligence-pbip/Marketing Channel Intelligence.pbip` in Power BI Desktop. Under **Transform data > Edit parameters**, set `FabricSqlEndpoint` and `FabricDatabase` to your lakehouse's SQL analytics endpoint, then **Refresh**. To read the local gold CSVs instead, without Fabric, swap in the local reader given in [architecture](docs/architecture.md#reading-the-local-files).
3. Optional: load the CRM into a free Supabase project (`sql/crm_schema.sql`, keys in a git-ignored `.env`, then `uv run python src/crm_api.py load`).
4. Tests: `uv run pytest` (pipeline and API client); the assistant's own tests are in `ai/ask_mci/tests`.

## License

All rights reserved. The code and documents are shared to show the work; please ask before reusing them.

## Repository

```
├── src/                                   synthetic data generator and the bronze → silver → gold pipeline
├── fabric/notebooks/                      the four Fabric notebooks: bronze, silver, gold, validate
├── sql/                                   the CRM schema for Supabase
├── marketing-channel-intelligence-pbip/   the Power BI report and semantic model, as code
├── ai/ask_mci/                            the Insights Assistant
├── docs/                                  architecture, KPI dictionary, metric definitions, report guide
├── tests/                                 pipeline and API client tests
└── data/                                  expected totals; the data itself is regenerated
```
