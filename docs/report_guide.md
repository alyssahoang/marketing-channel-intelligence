# Report guide and KPI guide

Every page has two guides in its header. The **Report Guide** explains the page's controls and charts. The **KPI Guide** explains each KPI on the page: what it means, how it is worked out and which direction is better. Both are image overlays (bookmarks) built by `docs/stage2/tools/build_overlays_b5.py`; this file is written from the same texts.

## Main menu

The landing page introduces the report; the guides no longer repeat it (B5m, 3 Dec 2026).

- **Data:** DATA · JAN 2024 – NOV 2026 · SYNTHETIC
- **Question:** How marketing investment turns into commercial impact. Campaigns, channels, leads, pipeline and revenue in one view: see what drives results, how efficiently the budget works, and where ROI can improve. Monitor: the year's results against marketing and commercial KPIs. Compare: which channels and campaigns return the most. Optimise: test budget shifts and their effect on ROI.
- **Start exploring →** opens Overview Performance. **Ask the assistant ↗** opens the Insights Assistant in a new tab.
- **Pages:** 01 Overview Performance; 02 Channel & Campaign Analysis; 03 Investment Projection, each with Explore →.
- **Home button:** the house icon left of the tabs on every page returns to the menu.

## Overview Performance

### Report Guide

1. **Filters.** Year and Compare set the period and its comparison (LY, LQ = last quarter, LM = last month). Filters narrows the page by segment, region or channel; the badge counts them. Reset restores the default.
2. **KPI cards.** Teal ▲▼ = better than the comparison, orange = worse. Hover the line for each month.
3. **Select metrics.** Sets the metric for the trend chart, the map and the credit heatmap.
4. **Pipeline Value Funnel.** Find the stage that lost most vs LY. Hover a circle for its change.
5. **Trend chart.** Check whether a gap to LY holds every month or comes from one.
6. **Map.** Pick a region to zoom in. The list shows the top 10 countries in view.
7. **Channel group mix.** Hover a slice for its value, pipeline per $1 and top channel.
8. **Credit by attribution model.** Compare the columns: strong in first touch = opens journeys; strong in last touch = closes them.

### KPI Guide

| KPI | What it means | How it is worked out |
|---|---|---|
| Pipeline Value | New opportunities marketing helped create, at full value. Higher is better. | Opportunity amounts by created date; each deal counts once. |
| Pipeline per $ | Pipeline for each $1 of marketing spend. Higher is better. | Pipeline Value ÷ Marketing Spend. |
| All Qualified Leads | Leads sales accepted, including leads sales found. Higher is better. | Count by qualified date. Pages 2 and 3 count marketing-sourced only (1,605 of 1,626). |
| Attributed Revenue | Invoiced revenue, credited to the campaigns that touched each deal. Higher is better. | Invoice amount × campaign credit, by invoice date. |
| Marketing Spend | Ad spend plus event and programme costs. Lower is better if pipeline holds. | Counted on the day spent. |

2. **Pipeline Value Funnel**
   - *Counts:* Each stage on its own date in the period.
   - *Rates:* Only leads old enough to move on: qualified from leads created Jan–Sep, opportunity from Jan–Jul.
   - *Circles:* The step's rate; its change vs LY is in points.
3. **Trend chart**
   - *Dates:* Leads by qualified date, pipeline by created date, spend by spend date, revenue by invoice date.
   - *Benchmarks:* Grey bar = LY. Dashed line = average of the months shown.
   - *Caveat:* 2024 revenue starts low (no open deals in Jan 2024), so 2025 growth looks high. Q4 2026 = Oct–Nov.
4. **Map**
   - *Country:* The customer's billing country.
   - *Spend:* Shaded by campaign region; global campaigns sit in Others, not mapped.
5. **Channel group mix**
   - *Share:* The group's share of the selected metric (pipeline for Pipeline per $), linear credit.
   - *Events:* Trade-show costs count in the month of the show.
6. **Credit by attribution model**
   - *First touch:* All credit to the first campaign.
   - *Last touch:* All credit to the last campaign before the opportunity.
   - *Linear:* Credit split equally across touches.
   - *Cell:* Share of the column; each column adds up to 100%.
   - *Totals:* The same under every model. Credit shows contribution, not cause.

## Channel & Campaign Analysis

### Report Guide

1. **Filters.** Year and Compare set the period and its comparison. Filters holds the attribution model (it moves credit between channels; totals stay the same) and narrows the page by segment, region or channel. Reset restores the default.
2. **KPI cards.** Read cost (CPL, CPQL) and lead quality first, then return (Pipeline per $, Marketing ROI).
3. **Lead flow and paid media.** All channels: hover a channel or ribbon to follow its qualified leads to won, lost or open. Paid media: find the stage where a platform loses volume.
4. **Efficiency map.** Left = cheaper qualified leads; up = more pipeline per $1. Top left: try more budget. Bottom right: check targeting or cut.
5. **Channel table.** Select a channel to list its campaigns. Regional shows the same columns by campaign region.
6. **Campaigns.** Pick Rank by, then Top 5 or Bottom 5, to find campaigns to scale or fix.

### KPI Guide

| KPI | What it means | How it is worked out |
|---|---|---|
| CPL | Spend for each marketing-sourced lead. Lower is better. | Marketing Spend ÷ leads. |
| CPQL | Spend for each marketing-sourced qualified lead. Lower is better. | Marketing Spend ÷ qualified leads. |
| Qualification Rate | Share of leads that sales accepts. Higher is better. | Qualified leads ÷ leads, all sources. |
| Pipeline per $ | Attributed pipeline for each $1 spent. Higher is better. | Attributed pipeline ÷ spend. |
| Marketing ROI | Revenue above cost for each $1: 7.3x = $8.30 back. Higher is better. | (Attributed revenue − spend) ÷ spend; before product costs. |
| QL-to-Opportunity Rate | Qualified leads that became an opportunity within 60 days. Higher is better. | Leads qualified in the last 60 days are left out. |

2. **Lead flow and paid media**
   - *All channels:* Qualified leads by source channel, followed to today's outcome. Leads with no marketing touch are left out.
   - *Paid media:* Google Ads and LinkedIn Ads: Paid Search, Paid Social, Display.
   - *Rates:* CPM = spend per 1,000 impressions. CTR = clicks ÷ impressions. Click-to-lead = leads ÷ clicks.
   - *Change:* Rates in points, counts and costs in %. Dashed marker = LY.
3. **Efficiency map**
   - *Axes:* Across: CPQL. Up: Pipeline per $. Size: spend. Dashed lines: all channels.
   - *Region:* Campaign region of the spend.
4. **Channel table**
   - *Attribution:* Pipeline, revenue, ROI and Pipeline per $ follow the model in Filters (Linear by default).
   - *CPQL over month:* 3-month average, last 12 months. Teal dot = cheapest, orange = dearest. Each line has its own scale.
   - *Closed-Won Rate:* Won ÷ finished deals in the period; "–" under 5 finished. Higher is better.
   - *Cost per closed-won deal:* Spend ÷ attributed closed-won deals (hover a row).
5. **Campaigns**
   - *vs Channel AVG:* Against the channel's average campaign: +20% = 20% better (Pipeline per $, ROI, rates); −20% = 20% cheaper (CPL, CPQL). Teal = better, orange = worse.
   - *Left out:* Under 20 leads, 5 finished deals or 10 eligible qualified leads, or no spend.

## Investment Projection

### Report Guide

1. **Budget reallocation.** Moves budget between channels at the same total. Results show once the plan adds up to 100%.
2. **Lead cost and lead quality.** Assumptions, not history: test an upside or a downside.
3. **Outputs.** Change in qualified leads, pipeline and revenue vs the YTD actual: estimates, not a forecast. Reset returns to the baseline.
4. **From → to.** Which channels gain or lose budget, and what that does to their leads and pipeline.

### KPI Guide

| KPI | What it means | How it is worked out |
|---|---|---|
| Est. Marketing-Sourced Qualified Leads | Qualified leads the scenario would bring. Higher is better. | New budget ÷ cost per lead × qualification rate, per channel, plus the sliders. |
| Estimated pipeline | Pipeline from those leads. Higher is better. | Qualified leads × pipeline per qualified lead, per channel. |
| Estimated revenue | Billed revenue, arriving as deals close. Higher is better. | New budget × today's revenue per $1, per channel. |
| Pipeline per $ | Scenario pipeline for each $1. Higher is better. | Scenario pipeline ÷ scenario spend. |

2. **Budget reallocation**
   - *Basis:* Jan–Nov 2026 spend and results for the region you pick.
   - *Total:* Fixed; the shares must add up to 100%.
3. **Lead cost and lead quality**
   - *Cost per lead:* +10% = 10% more leads per $1, so a lead costs about 9% less.
   - *Lead quality:* Raises or lowers every channel's qualification rate, in points.
4. **From → to**
   - *Money moved:* Each $1 earns what that channel's $1 earns today.
   - *Effects:* Include the cost-per-lead slider, not the lead-quality slider.
