# Report guide and KPI guide

Owner, 3 Dec 2026: two bookmarks on every page. The Report Guide gives the page's intended use and a short how-to line per visual. The KPI Guide gives each KPI's definition and calculation, and the logic behind each chart.

**Power BI build:** two bookmarks per page (`Report Guide – <page>`, `KPI Guide – <page>`, Data unchecked so filters stay). Each shows a group with a dim shape, numbered markers on the visuals and a text panel. The header buttons run them; Close runs the page's default bookmark.

## Overview Performance

### Report Guide

**Intended use.** Are marketing results on track this year, and which channel groups drive them?

1. **Filters.** Pick a year and a comparison: YoY, QoQ or MoM. Filters narrows the page to a business segment, region or channel group. Reset returns the page to its default view.
2. **KPI cards.** Start here. Teal ▲▼ is better than the comparison, orange worse. Hover the line for each month.
3. **Select metrics.** Pick the metric for the trend chart, the map and the credit heatmap.
4. **Pipeline Value Funnel.** Find the stage that lost the most against LY. The circles show how many move on to the next stage.
5. **Trend chart.** Check whether a gap to LY holds every month or comes from one. Judge direction in YoY; single months swing with events.
6. **Channel group mix.** See which channel group carries the result. Hover a group for its channels.
7. **Credit by attribution model.** Compare the columns. A channel strong in first touch opens deals; one strong in last touch closes them.
8. **Map.** Pick a region to zoom in. The list ranks every country in view with its change.

### KPI Guide

| KPI | Definition | Calculation |
|---|---|---|
| Pipeline Value | Value of new sales opportunities that marketing helped create in the period. | Full amount of each marketing-sourced opportunity, by created date. Each deal counts once, so the total is the same under every attribution model |
| Pipeline per $ | Pipeline for each dollar of marketing spend. | `Pipeline Value ÷ Marketing Spend` |
| All Qualified Leads | Every lead sales accepted in the period, including leads sales found themselves. Pages 2 and 3 use Marketing-Sourced Qualified Leads (1,605 of the 1,626 YTD). | Count of leads by the date sales qualified them |
| Attributed Revenue | Money invoiced to customers (ERP), shared between the marketing campaigns that touched each deal. | ERP billed amount × each campaign's share of credit, by billing date. The total is the same under every model; the switch on Pages 2 and 3 changes only the split by channel |
| Marketing Spend | Paid media plus programme costs. | `Ad-platform cost by report day + ERP programme cost by posting date` |

1. **Pipeline Value Funnel**
   - *Counts:* Each stage in the period, on its own date: lead created, qualified, opportunity created, closed.
   - *Conversion:* Cohorts old enough to convert: qualification on leads created Jan–Sep, opportunity on leads created Jan–Jul, win rate on deals closed.
2. **Trend chart**
   - *Dates:* SQLs by qualified date, pipeline by opportunity created date, spend by report or posting date, revenue by billing date.
   - *Benchmarks:* Grey bar = same period LY. Dashed line = average of the months shown.
   - *Caveat:* Q4 2026 holds Oct–Nov only. Revenue ramps up through 2024 because the history starts with no deals in flight, so 2025 growth on LY is overstated.
3. **Channel group mix**
   - *Share:* Group total ÷ all groups, linear credit for qualified leads, pipeline and revenue.
   - *Labels:* Each slice is labelled with its group and share. Hover a slice for its value, pipeline per $1 spent and top channel. Event spend books in the event month.
4. **Credit by attribution model**
   - *First touch:* All credit to the campaign that brought the contact in.
   - *Last touch:* All credit to the last campaign before the opportunity (before qualification, for SQLs).
   - *Linear:* Credit split equally across every touch.
   - *Cell:* Channel credit ÷ column total. Pipeline per $ = credited pipeline ÷ channel spend. Spend is not split by a model, so its columns match.
   - *Totals:* Each lead or deal carries one credit under every model, so column totals match. Leads with no marketing touch are left out. Credit shows contribution, not cause.
5. **Map**
   - *Country:* The customer account's billing country.
   - *Spend:* No customer country: shaded by campaign region. Global campaigns sit in Others, listed but not mapped.

**Data notes.** Synthetic data, Jan 2024 to 30 Nov 2026. CRM, marketing automation, ad platforms and ERP joined in a bronze/silver/gold lakehouse. Revenue is billed revenue from the ERP, not CRM deal amounts. Mock-up filters: Business segment filters the page; time period follows Year; business line, product category and target segment are not live.

## Channel & Campaign Analysis

### Report Guide

**Intended use.** Which channels and campaigns turn spend into qualified leads and pipeline most efficiently, and where should budget be tested?

1. **Filters.** Year and Compare apply to every visual. Filters narrows the page to a business segment, region or channel group. Reset returns the page to its default view.
2. **KPI cards.** Read cost (CPL, CPQL) and lead quality first, then return (Pipeline per $, Marketing ROI). For CPL and CPQL lower is better.
3. **Lead flow and paid media.** All channels: hover a channel to follow its qualified leads to won, lost or open. Paid media: find the stage where a platform loses volume; Rates shows the conversion at each step.
4. **Efficiency map.** Top left: cheap qualified leads that turn into pipeline, so test more budget. Bottom right: review the mix. Campaign region in Filters narrows the bubbles to one region.
5. **Channel table.** Select a channel to list its campaigns. The Regional tab shows the same columns by campaign region. The CPQL line shows whether a channel is getting cheaper or dearer.
6. **Campaigns.** Pick Rank by, then Top 5 or Bottom 5, to find the campaigns to scale or fix.

### KPI Guide

| KPI | Definition | Calculation |
|---|---|---|
| CPL | Marketing spend for each lead. | `Marketing Spend ÷ Leads (marketing-sourced)` |
| CPQL | Marketing spend for each qualified lead. | `Marketing Spend ÷ Qualified Leads (marketing-sourced)` |
| Qualification Rate | Share of leads that sales accepts. | `Qualified Leads ÷ Leads, all sources` |
| Pipeline per $ | Attributed pipeline for each dollar of spend. | `Attributed Pipeline ÷ Marketing Spend` |
| Marketing ROI | Revenue returned per dollar, net of the spend; before cost of goods. | `(Attributed Billed Revenue − Marketing Spend) ÷ Marketing Spend` |
| QL-to-Opportunity Rate | Share of qualified leads that became an opportunity within 60 days. | `Marketing-sourced qualified leads with an opportunity ≤ 60 days after qualifying ÷ marketing-sourced qualified leads qualified in the period shifted back 60 days (YTD 2026: 2 Nov 2025 – 1 Oct 2026)` |

1. **Lead flow and paid media**
   - *All channels:* Qualified leads of the period by source channel, followed to today's outcome. Unattributed leads left out; no attribution model.
   - *Paid media:* Google Ads and LinkedIn Ads: Paid Search, Paid Social, Display. Leads by created date, qualified leads by qualified date.
   - *Rates:* CPM = spend ÷ impressions × 1,000. CTR = clicks ÷ impressions. Click-to-lead = leads ÷ clicks. CPL and CPQL as on the cards.
   - *Change:* Rates in points; counts and costs in %. Dashed marker = comparison period.
2. **Efficiency map**
   - *Axes:* Across: CPQL. Up: Pipeline per $. Bubble size: spend. Dashed lines: all channels.
   - *Region:* Campaign region of the spend. There is no city level.
3. **Channel table**
   - *Attribution:* Every figure uses linear attribution.
   - *CPQL over month:* 3-month rolling CPQL, 12 months to the end of the period. Each row on its own scale.
   - *Closed-Won Rate:* Deals won ÷ deals closed in the period, by the row's source campaigns; – under 5 closed deals.
   - *Cost per closed-won deal:* Spend ÷ attributed closed-won deals (row hover).
4. **Campaigns**
   - *vs Channel AVG:* Campaign value ÷ the selected channel's average − 1.
   - *Left out:* Qualification Rate under 20 leads (leads created Jan–Sep); Closed-Won Rate under 5 closed deals; QL-to-Opp. Rate under 10 eligible leads; campaigns without spend.

**Data notes.** Linear attribution: every campaign that touched a deal gets an equal share. Sales-sourced deals (no marketing touch) sit outside channel figures. Synthetic data to 30 Nov 2026. Mock-up filters: Business segment filters the page; time period follows Year; business line, product category and target segment are not live.

## Investment Projection

### Report Guide

**Intended use.** What happens to qualified leads and pipeline if budget moves between channels, or cost per lead and lead quality improve?

1. **Budget reallocation.** Shift budget between channels at the same total. Results show once the plan adds up to 100%.
2. **Lead cost and lead quality.** Add the upside from a lower cost per lead or better lead quality, or reverse them to test the downside.
3. **Outputs.** Read the change in qualified leads, pipeline and revenue against the YTD actual. Reset returns to the baseline.
4. **From → to.** See which channels gain or lose budget, and what each change does to their leads and pipeline.

### KPI Guide

| KPI | Definition | Calculation |
|---|---|---|
| Estimated qualified leads | Qualified leads the scenario budget would bring. | `(Moved $ + scenario $ × leads-per-$ lift) ÷ CPL × qualification rate, per channel; + lead-quality shift` |
| Estimated pipeline | Pipeline from those leads. | `Estimated qualified leads × pipeline per qualified lead, per channel` |
| Estimated revenue | Billed revenue the scenario would bring; it lands over the following months as deals close. | `(Moved $ + scenario $ × leads-per-$ lift) × channel revenue per $; + lead-quality shift × revenue per qualified lead` |
| Pipeline per $ | Scenario return on spend. | `Scenario pipeline ÷ scenario spend` |

1. **Budget reallocation**
   - *Basis:* Jan–Nov 2026 YTD spend and rates of the chosen region, whatever the Compare setting.
   - *Total:* Fixed; a slider stops at 100%, and outputs wait until the shares add up to 100%.
2. **Lead cost and lead quality**
   - *Cost per lead:* Assumed change in leads per $ on every channel's budget, set by the planner; 0% = YTD rates. +10% leads per $ = CPL −9%.
   - *Lead quality:* Shifts the qualification rate of every lead.
3. **From → to**
   - *Money moved:* Earns or loses the channel's average yield.
   - *Effects:* Include the cost-per-lead improvement; the lead-quality shift is left out of per-channel effects.

**Data notes.** An illustrative scenario, not a forecast. History cannot prove what extra spend returns, so test a change before scaling it.
