# KPI dictionary

[kpi_dictionary.xlsx](kpi_dictionary.xlsx) explains every KPI in the report in plain language, works the hard ones through with real leads and deals, and rebuilds each number with live Excel formulas from the gold data. Figures match the report; the generator verifies them on every build.

The data is synthetic. YTD means 1 Jan to 30 Nov 2026; LY means the same months of 2025. Rate changes are in percentage points, cost and count changes in %.

## Sheets

| Sheet | What it holds |
|---|---|
| Start here | How to read the workbook, the colour key and the conventions |
| KPI Dictionary | One row per KPI: what it means, how it is worked out, why it matters, the date rule, better when, the YTD and LY values, a link to the Excel calculation, a link to its worked example, and the DAX copied from the model |
| Attribution examples | Four real deals: OPP-001394 (one touch, every model agrees), OPP-002067 (Partner Referral first, Email Nurture last), OPP-001920 (a touch after the opportunity opened earns nothing) and OPP-003091 (sales-sourced, no touch). First, Last and Linear credit as pipeline and billed revenue, then a roll-up showing the same total under every model with a different channel split. The touches are editable |
| Funnel and cost examples | Nine real leads with flags showing which rate each counts in and why (Qualification Rate card, Lead → Qualified Lead funnel step, QL-to-Opportunity Rate, Closed-Won Rate), and the four rates worked out from the flags. Then one channel's spend, leads, qualified leads, pipeline and billed revenue, with CPL, CPQL, Pipeline per $ and revenue-based ROI derived step by step (pick the channel), and a points vs % block |
| Data · Channels | The building blocks per channel, YTD 2026 and LY, built from `data/lakehouse` with the reconciliation's rules. Each header carries a note on how it was built |
| Calculator | Every KPI as an Excel formula, for all channels, per channel, by attribution model and by channel group, with a vs LY column |
| Scenario example | The Page 3 planner in plain formulas. The default plan returns 1,605 qualified leads and $41.6M pipeline; the STATUS B4 test plan returns 1,975 and $51.3M |
| Glossary | Lead, qualified lead, opportunity, closed-won, pipeline, billed revenue, attribution touch, YTD, LY, LQ, LM and more |

## KPIs

| KPI | Page | How it is worked out | Better when |
|---|---|---|---|
| Pipeline Value | 1 | Amount of marketing-sourced opportunities created in the period, every stage | Higher |
| Pipeline per $ | 1 | Pipeline Value ÷ Marketing Spend | Higher |
| All Qualified Leads | 1 | Leads qualified in the period, every source (1,626 YTD) | Higher |
| Marketing-Sourced Qualified Leads | 2, 3 | Leads qualified in the period from marketing campaigns only (1,605 YTD) | Higher |
| Attributed Revenue | 1 | ERP billing lines of marketing-sourced deals × each campaign's credit share | Higher |
| Marketing Spend | 1 | Paid media cost + ERP programme costs | Lower, when pipeline holds: read it with Pipeline per $ |
| Leads | 1 funnel | Leads created in the period, every source | Higher |
| Opportunities Created | 1 funnel | Marketing-sourced opportunities created in the period | Higher |
| Closed-Won Opportunities | 1 funnel | Marketing-sourced opportunities won in the period | Higher |
| Qualification Rate (funnel step) | 1 funnel | Leads created Jan–Sep and qualified by 30 Nov ÷ leads created Jan–Sep | Higher |
| QL → Opportunity (funnel step) | 1 funnel | Qualified leads created Jan–Jul with an opportunity by 30 Nov ÷ those qualified leads | Higher |
| Closed-Won Rate | 1 funnel, 2 table | Deals won ÷ deals closed (won or lost) in the period | Higher |
| CPL | 2 | Marketing Spend ÷ marketing-sourced leads | Lower |
| CPQL | 2 | Marketing Spend ÷ Marketing-Sourced Qualified Leads | Lower |
| Qualification Rate | 2 | All Qualified Leads ÷ Leads, same period | Higher |
| Pipeline per $ (Page 2) | 2 | Attributed Pipeline ÷ Marketing Spend | Higher |
| Marketing ROI | 2 | (Attributed Revenue − Marketing Spend) ÷ Marketing Spend. Revenue-based: 7.3x means each $1 brought $8.30 of billed revenue, $7.30 above its cost | Higher |
| QL-to-Opportunity Rate | 2 | Qualified leads with an opportunity within 60 days ÷ leads qualified in the period moved back 60 days | Higher |
| Attributed Pipeline · First Touch, Last Touch, Linear | 1, 2 | Opportunity amount × the campaign's credit share under that model | Higher |
| Attributed Revenue · First Touch, Last Touch, Linear | 1, 2 | Billing line × the campaign's credit share under that model | Higher |
| Qualified Lead Credit (heatmap) | 1 | Channel credit ÷ credit of all channels, per model | Read across the columns |
| Estimated Qualified Leads | 3 | Baseline + Σ budget moved × leads per $ × qualification rate + lead quality points × leads | Higher |
| Estimated Pipeline | 3 | Baseline + Σ qualified lead change × pipeline per qualified lead + lead-quality leads × all-channel pipeline per qualified lead | Higher |
| Estimated Revenue | 3 | Baseline + Σ budget moved × revenue per $ + lead-quality leads × all-channel revenue per qualified lead | Higher |
| Estimated Pipeline per $ | 3 | Estimated Pipeline ÷ budget | Higher |

Attribution shares credit; it does not prove marketing caused the sale. Each KPI's own caveats are in the workbook's Notes and caveats column.

## How the workbook is built

A script builds the workbook from the gold CSVs, the reconciled figures ([expected_sql.csv](stage2/recon/expected_sql.csv)) and the model's measures (`_Measures.tmdl`). It recalculates the workbook in Microsoft Excel (Windows), then compares 267 figures with the report's reconciled values and the gold data. It exits non-zero on any mismatch or formula error; `--no-recalc` skips that step. These checks run in the script only; the workbook shows the figures, not the checks. Sources of the definitions: [metric_definitions.md](metric_definitions.md), [report_guide.md](report_guide.md), [reporting_language_standard.md](reporting_language_standard.md).
