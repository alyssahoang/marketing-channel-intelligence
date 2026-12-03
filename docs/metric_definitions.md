# Metric definitions

The KPI dictionary for the Marketing Channel Intelligence report, as agreed at the design stage and revised after review on 2 Dec 2026, then moved to calendar periods the same day. Every value was computed from the gold layer (seed 42) and is what the report's DAX must return. On 3 Dec every figure that the independent SQL reconciliation covers was checked against [stage2/recon/expected_sql.csv](stage2/recon/expected_sql.csv) and restated where it differed.

## 1. Conventions

| Rule | Detail |
|---|---|
| Report window | Calendar years, 1 Jan 2024 to 30 Nov 2026; 2026 is year to date (`dim_date.is_in_reporting_period`). The sources start on 1 Dec 2023; that month is warm-up only |
| Revenue window | Won deals, billed revenue and ROMI are complete from 1 Jan 2025 (`dim_date.is_revenue_complete`). The simulated history starts with no deals in flight, so 2024 under-states them: $6.2M attributed billed revenue against $13.6M in 2025. Report visuals for these measures start at Q1 2025 and say why |
| Time navigation | `Dim_Date` hierarchy Year → Quarter → Month. Complete quarters run Q1 2024 to Q3 2026 (`dim_date.is_complete_quarter`); Q4 2026 holds Oct–Nov only and is marked partial |
| Comparison | Default: year to date against the same months last year, Jan–Nov 2026 vs Jan–Nov 2025. The report's Compare switch also offers QoQ (last complete quarter vs the one before) and MoM (section 5); read QoQ with care, because pipeline peaks every Q3 (trade-show season). Full years 2024 and 2025 compare directly for spend, leads and pipeline. Cohort rates use matched months (section 3). The data has no targets |
| Chart benchmark | Portfolio average, weighted: total numerator / total denominator, never an average of channel ratios |
| Currency | USD, converted at the daily rate on the transaction date (section 6) |
| Filters | Campaign attributes only: channel, campaign, business segment, business line, campaign region. Spend exists only at campaign grain, so an account filter would cut leads and pipeline but not spend, and break every ratio |
| Unattributed | Leads, opportunities and revenue with no eligible marketing touch form their own bucket, shown and sorted last, never dropped. Efficiency KPIs exclude it from numerator and denominator alike, because it has no spend |
| Data | Synthetic. The report shows no real company's performance |

## 1a. Report labels

Labels use the business language of a B2B life sciences marketing team (campaign performance, pipeline and opportunity data, channel revenue, marketing ROI, investment optimization, monthly and quarterly business reviews) and the segment names of the 10-K the taxonomy follows (Life Sciences, Diagnostics). The organisation's name and brands stay off the canvas.

| Rule | Example |
|---|---|
| Comparisons say LY (last year; owner's choice on 2 Dec, replacing PY), LQ and LM, and YTD, the finance shorthand of business reviews | "vs LY ▼ 1.6%", "YTD Nov 2026" |
| Spell out every other abbreviation | Cost per Qualified Lead, not CPQL; Lead-to-Opportunity Rate, not L2O |
| Ratios of money read as dollars per $1; the metric name is short | Pipeline per $: $30.1 (values read "$42.0 per $1") |
| Salesforce stage names where the audience knows them | Opportunities, Closed-Won Deals, Win Rate |
| Sourced means the lead's source campaign; Attributed means split by the selected model | Marketing-Sourced Pipeline (Page 1), Attributed Pipeline (Page 2) |
| Titles state the business question; the panel that ends a page states actions | "Which channels generate the most pipeline per dollar spent?", "Recommended actions" |

## 1b. North star metrics

Each page leads with one north star; the two are linked, because Marketing-Sourced Pipeline = Marketing Spend × Pipeline per $.

| Page | North star | YTD Nov 2026 vs LY | Why this one | Checks shown beside it |
|---|---|---|---|---|
| 1 Overview Performance | **Marketing-Sourced Pipeline** | $41.6M vs $40.9M, +1.7% | The value marketing creates and owns, in dollars leadership reads directly. Revenue and Marketing ROI lag it by the sales cycle and depend on Sales closing; ROI also moves with the attribution model. Qualified Leads can be bought cheaply (Paid Social) | **Pipeline per $** (pipeline is not bought at any cost) and **Win Rate** (pipeline turns into deals). Marketing-Sourced Revenue stays on the page as the lagging confirmation |
| 2 Channel & Campaign Analysis | **Pipeline per $** | $30.1 vs $28.8, +4.5% | The number budget moves on: the channel table ranks by it and the budget scenario reallocates with it | Its three drivers, below |

**Driver tree.** Pipeline per $ = Qualified Leads per $1k × Opportunities per Qualified Lead × Average Opportunity Value ÷ 1,000. The identity is exact because all three use period counts.

| Driver | Formula | YTD Nov 2026 | LY | Change | Lever |
|---|---|---|---|---|---|
| **Qualified Leads per $1k** | Qualified Leads (by qualified date) / Marketing Spend × 1,000 | 1.18 | 1.16 | +1.2% | Channel mix, targeting, cost per lead |
| **Opportunities per Qualified Lead** | Marketing-sourced opportunities created in the period / Qualified Leads in the period | 39.1% | 41.4% | -2.3 pts | Lead quality and the hand-off to Sales |
| **Average Opportunity Value** | Marketing-Sourced Pipeline / marketing-sourced opportunities created in the period | $65.4k | $59.8k | +9.4% | Segment and product mix, deal sizing |

Counts: 1,626 qualified leads, 636 marketing-sourced opportunities (641 including 5 from Unattributed leads), $41.57M pipeline on $1.383M spend; LY 1,652, 684, $40.89M on $1.421M.

Opportunities per Qualified Lead is a period ratio for the driver tree only. The funnel reports the matched-cohort step QL → Opportunity (39.5% vs 42.4%), and the Page 2 card the QL-to-Opportunity Rate (40.2% vs 42.6%, section 5). In Power BI all four measures respond to the channel, segment and region filters, so the tree explains any selection.

**Reading.** The cost of a qualified lead held steady and fewer qualified leads became opportunities, but deals grew 9%, so pipeline per dollar still rose. Bigger deals hide a weaker hand-off to Sales.

## 2. Reporting dates

Each measure is dated by its own event, through its own relationship to `dim_date`.

| Event | Date used | Measures |
|---|---|---|
| Spend | Paid media: the platform's report day. Programme costs (email, content, partner, webinars, trade shows): the ERP posting date, so a trade show's deposit, main cost and travel land in the months they were posted | Marketing Spend |
| Lead created | `fact_lead.created_date` | Leads; cohort for every rate in section 3 |
| Lead qualified | `fact_lead.qualified_date` | Qualified Leads (volume) |
| Opportunity created | `fact_opportunity.created_date` | Marketing-Sourced Pipeline, Attributed Pipeline |
| Opportunity closed | `fact_opportunity.close_date` | Won Opportunities, Closed-Won Value, Win Rate |
| Billed | `fact_revenue.billing_date`, per billing line | Billed Revenue, Marketing-Sourced Revenue, Attributed Revenue, Marketing ROI |

## 3. Cohort maturity

Rates divide outcomes by the leads that had time to reach them, so each rate uses lead cohorts old enough to be fully observed.

| Rate | Observation window | Why | Matched comparison |
|---|---|---|---|
| Qualification Rate | 60 days from lead creation | Qualification takes 22 days at the median and 59 at p95 | Leads created Jan to Sep: 2026 vs 2025 |
| Lead-to-Opportunity Rate | 120 days from lead creation | Opportunity creation takes 47 days at the median, 83 at p95 and 109 at p99 | Leads created Jan to Jul: 2026 vs 2025 |

Volume KPIs need no cohort rule: Qualified Leads counts qualifications that happened inside each period, and matched periods are equally exposed to leads that qualify after they end. Trend charts mark Q4 2026 as partial, because a reader compares it with complete quarters.

## 4. Page 1 scorecard (Layer 0)

Page 1 carries no attribution-model slicer, and every card on it is model-independent.

| KPI | Question | Formula | 2026 YTD vs 2025 YTD (Jan–Nov) | 2025 | 2024 |
|---|---|---|---|---|---|
| **Marketing Spend** | How much did we invest? | Sum of paid-media cost and ERP programme costs | $1.38M vs $1.42M, -3% | $1.50M | $1.56M |
| **Qualified Leads** | How much qualified demand did we create? | Count of distinct leads with status Qualified, by qualified date | 1,626 vs 1,652, -2% | 1,765 | 1,724 |
| **Marketing-Sourced Pipeline** | How much opportunity value did marketing source? | Sum of amount of opportunities created in the period whose lead has an attributed source campaign. All stages: this is opportunity value created, not the open balance | $41.6M vs $40.9M, +2% | $43.7M | $45.2M |
| **Pipeline per $** | How efficiently did spend create pipeline? | Marketing-Sourced Pipeline / Marketing Spend, shown as dollars of pipeline per $1. A ratio of value created per dollar spent, not a return | 30.1 vs 28.8, +4% | 29.1 | 29.0 |
| **Marketing-Sourced Revenue** | What billed revenue came from marketing-sourced deals? | Sum of ERP net billing on opportunities with an attributed source campaign, by billing date | $11.4M vs $12.2M, -6% | $13.6M | ramp-up ($6.2M) |

Supporting measures (tooltips): **Open Pipeline**, the amount of opportunities still open at the end of the period ($16.8M on 247 opportunities at 30 Nov 2026); **Closed-Won Value**, the amount of won opportunities by close date ($12.2M vs $13.6M, year to date). Both dollar values count every opportunity with a lead (185 won deals vs 207); the dashboard counts marketing-sourced deals only (184 vs 203).

The Page 1 bar chart, Pipeline per $ by channel, uses the source campaign's channel: Partner Referral 76.4, Webinars 64.9, Trade Shows 43.3, Organic & Content 27.8, Email Nurture 25.6, Paid Search 14.5, Display 3.3, Paid Social 2.3; portfolio 30.1 (2026 year to date).

Quarterly view (spend, qualified leads, Marketing-Sourced Pipeline, Pipeline per $): Q1 2026 $385k, 441, $10.9M, 28.2; Q2 2026 $367k, 455, $10.9M, 29.8; Q3 2026 $405k, 401, $11.8M, 29.1; Q3 2025 $312k, 350, $14.2M, 45.4. Exact values per year, year to date and quarter are in `expected_totals.json` (`by_period`).

## 5. Page 2 measures (Layer 1 channel, Layer 2 campaign)

Pages 2 and 3 carry the **Attribution** switch in the header band: First touch, Last touch, Linear (default), synced across both pages. Measures named "Attributed" (channel pipeline, revenue, ROI, Pipeline per $, the Page 3 scenario) move with it; the others do not. Totals are the same under every model, so only the split by channel changes. Page 1 has no switch: its totals never move, and the heatmap compares the models side by side (owner and PM, 3 Dec).

| Measure | Layer | Formula | 2026 YTD vs 2025 YTD | 2025 |
|---|---|---|---|---|
| **Cost per Qualified Lead (CPQL)** | 1 | Marketing Spend / attributed Qualified Leads (excludes Unattributed, so channel rows add up to the total). Lower is better | $862 vs $873, -1% | $864 |
| **Attributed Pipeline per $** | 1 | Σ (credit weight × opportunity amount) for opportunities created in the period / Marketing Spend | 30.1 vs 28.8 at portfolio level, under every model | 29.1 |
| **Marketing ROI** | 1 | (Attributed Revenue - Marketing Spend) / Marketing Spend, with ERP billed revenue split by the selected model. Revenue-based: before cost of goods and sales cost | 7.3x vs 7.6x | 8.0x |
| **Qualification Rate** (funnel step) | 2 | Distinct leads qualified by the data date (30 Nov 2026) / leads created, on 60-day-mature cohorts (owner, 3 Dec: converted at any point by the data date, mature cohorts only; no 60-day cap). The Page 2 card is the period ratio Qualified Leads ÷ Leads | 18.9% vs 18.2%, +0.6 pp (Jan–Sep cohorts; 18.85% vs 18.25% unrounded) | |
| **Lead-to-Opportunity Rate** | 2 | Distinct leads with at least one opportunity by the data date / leads created, on 120-day-mature cohorts | 7.5% vs 7.7%, -0.2 pp (Jan–Jul cohorts) | |
| **Funnel step: QL → Opportunity** | 2 | Distinct qualified leads with at least one opportunity by the data date / qualified leads, on 120-day-mature cohorts. Every opportunity in this data comes from a qualified lead, so Lead-to-Opportunity = Qualification Rate × this step rate | 39.5% vs 42.4%, -2.9 pp (Jan–Jul cohorts) | |
| **QL-to-Opportunity Rate** (Page 2 card, renamed from Lead-to-Opportunity Rate by the owner on 3 Dec) | 2 | Marketing-sourced qualified leads with an opportunity created within 60 days of qualifying / marketing-sourced qualified leads qualified in the period shifted back 60 days (YTD 2026: qualified 2 Nov 2025 – 1 Oct 2026), so every lead has had its full 60 days | 40.2% vs 42.6% (YTD) | |
| **Win Rate** (Closed-Won Rate in the report) | 2 | Marketing-sourced won / marketing-sourced closed (won + lost) opportunities, by close date | 30.2% of 610 vs 28.6% of 709, +1.5 pp | |
| Campaign contribution | 2 | Attributed pipeline by campaign within the selected channel | | |

**Unattributed and the opportunity counts (restated 3 Dec).** Opportunities, Closed-Won and Win Rate count marketing-sourced opportunities only, as the dashboard does: 636 opportunities, 184 won, 30.2% of 610 closed in 2026 year to date. Earlier versions of this file counted every opportunity with a lead, Unattributed leads included: 641, 185 and 29.9% of 618. The gap is 5 opportunities, 1 won deal and 8 closed deals from Unattributed leads. Sales-sourced opportunities, which have no lead (418 created in 2026 year to date), sit outside both counts. Leads and Sales-Qualified Leads still count every source.

**Sourced and attributed are different views.** Marketing-Sourced Pipeline gives each opportunity wholly to its lead's source campaign; Attributed Pipeline splits it across every eligible touch. The portfolio total is the same, but channels differ: in 2026 year to date Partner Referral's pipeline per $ is 76.4 sourced and 59.3 under Linear, Email Nurture's 25.6 sourced and 40.9 under Linear. Page 1 shows the sourced view; Page 2 the attributed one, labelled as such.

**Marketing ROI is revenue-based and a period ratio.** It divides revenue billed in the period by spend posted in the same period, not the revenue a cohort of campaigns eventually returned. 0 means attributed billed revenue equalled spend; it ignores cost of goods, sales cost and other operating costs, so it is not profit. The tooltip says so.

**Commercial funnel (Page 1):** Leads 8,873 → Qualified Leads 1,626 → Opportunities 636 → Won Deals 184 in 2026 year to date (LY 9,191 → 1,652 → 684 → 203), each stage counted on its own date; opportunities and won deals are marketing-sourced. The steps between stages show the cohort rates above (Qualification Rate, QL-to-Opportunity Rate, Win Rate), never stage count over stage count, because the counts come from different cohorts.

**Geography (Page 1, "Where do leads and pipeline come from?"):** one map by the customer's country (`Dim_Account[Country]`, 15 countries), YTD. Shading: Qualified Leads (United States 476, Germany 208, China 188; sums to 1,626). Bubbles: Marketing-Sourced Pipeline (United States $13.5M, China $5.0M, Germany $4.5M). Region selection uses the region list under the map (owner's revision, 2 Dec, below). Pipeline per $ cannot be shown by country, because spend is recorded per campaign and campaigns carry a region, not a country; by campaign region it is Americas $42.0, Europe $24.8, Asia $23.7, Global campaigns $38.6 (the report labels Global "Others"). Built in Power BI as a Shape Map on a world-countries TopoJSON with region buttons and a ranked country list beside it; the Azure Maps design was dropped.

**Business segment (Page 1, "Which segment brings the pipeline?"):** Marketing-Sourced Pipeline and Pipeline per $ by the source campaign's business segment (`Dim_Campaign[Business Segment]`), YTD with LY. Life Sciences $21.9M vs $10.7M (+105%), $31.6 vs $15.7 per $1; Diagnostics $19.6M vs $30.2M (−35%), $28.5 vs $40.8 per $1; spend split about 50/50 in both years. The segment comes from the campaign, not the account or opportunity, because spend is recorded per campaign; the opportunity's own segment agrees on 94% of sourced deals. Unattributed opportunities (5 in 2026, $0.27M) sit outside both segments.

**Reporting groups (owner's classification, 2 Dec):** `Dim_Channel[Channel Group]` holds Online (Paid Search, Paid Social, Display, Email Nurture, Webinars, Organic & Content), Offline (Trade Shows & Events) and Partner (Partner Referral). Partner stays separate because a referral is an acquisition route, neither an online nor an offline interaction. This replaces the earlier Paid Media / Owned & Partner / Events grouping. Since 3 Dec the gold `dim_channel.channel_group` carries these groups (pipeline rule in `src/medallion.py`, live in Fabric); the semantic model derives the same groups in Power Query. Page 1 groups the channel bars under these headers with share of spend against share of sourced pipeline, 2026 YTD: Partner 9% → 24%, $76.4 per $1; Offline 27% → 39%, $43.3; Online 64% → 37%, $17.5. Page 2 drills into channels and campaigns.

**Paid media funnel (Page 2, "Paid media" view of the channel panel):** Impressions → Clicks → Leads → Qualified Leads for Paid Search, Paid Social and Display only, because only Google Ads and LinkedIn report impressions and clicks (45% of 2026 spend). Click rate = clicks / impressions; leads per click = leads created / clicks; qualification = qualified leads / leads created (leads by created date, qualified leads by qualified date, so this rate is a period ratio, not a cohort rate). Cost per Qualified Lead with LY: Paid Search $1,183 vs $1,163; Display $1,989 vs $1,226 (spend +43%, qualified leads 103 vs 117); Paid Social $2,566 vs $2,672; all paid media $1,579 vs $1,371. The Overview funnel keeps starting at Leads, because most channels have no impressions.

**Channel flow (Page 2, "Flow" view):** a Sankey of qualified leads Jan–Nov 2026 by source-campaign channel (1,605; Unattributed 21 excluded) to Opportunities 603 / No opportunity yet 1,002, then Closed-Won 106, Closed-Lost 251, Still open 246, outcomes as of the data date. Counts follow each lead, so they differ from the Overview funnel. Channel comes from the source campaign, because `lead_source_channel` is blank on 241 of the 1,626 qualified leads; gold should fill it from the campaign (Stage 2). Power BI (B5k, 3 Dec): Microsoft's certified Sankey visual (AppSource) over the hidden link table `'Lead Flow Link'` (channel → Opportunities / No opportunity yet → outcome; the channel-group column was removed on the owner's request) and `[Lead Flow Weight]`; hovering a node or ribbon opens the report-page tooltip `[Lead Flow Tooltip SVG]` (qualified leads, share reached opportunity, won, lost, still open; for a ribbon, its leads and share of the source). The earlier SVG image measure `[Lead Flow Sankey SVG]` stays in the model for rollback.

**Compare switch (owner, 2 Dec).** Page 1 has one *Compare* switch next to Year: YoY = YTD Jan–Nov 2026 vs the same months LY (default); QoQ = the last complete quarter vs the one before (Q3 vs Q2 2026); MoM = the last complete month vs the one before (Nov vs Oct 2026). Cards and funnel counts label the comparison LY, LQ (last quarter) or LM (last month): "LM $3.16M · vs LM ▲ 52.4%"; funnel rate circles keep LY. Page 2 has the same switch: the driver cards, channel table, campaign table, Sankey (sales-qualified leads qualified in the period, followed to today) and paid media funnel follow it; the budget scenario stays on YTD rates in every view. In Power BI both pages share the Year and Compare slicers through Sync slicers. The switch drives the cards, trend, funnel counts, channel groups and drill-down, segment donut and map. Funnel conversion rates stay on mature cohorts in every view, and Recommended actions stay on YTD results. In Power BI the switch is a disconnected *Compare* table (MoM, QoQ, YoY; default YoY) that every period measure reads, with hand-written windows ending 30 Nov, not a calculation group. Pipeline per $ by channel is unreliable over one month: event spend books in event months (no Trade Shows spend in Nov 2026), so the channel panel warns readers to judge it over a quarter or YTD.

**Funnel terminology (owner, 2 Dec).** The Page 1 funnel is the *Marketing-to-Revenue Funnel*: Leads → Sales-Qualified Leads → Opportunities Created → Closed-Won Opportunities. `Qualified_Date__c` is set in Salesforce when Sales qualifies a lead (after *Working - Contacted*), and no separate marketing-qualified stage exists, so the report says Sales-Qualified Leads, never MQL. Canvas labels and measure names use the full term (Sales-Qualified Leads, Cost per Sales-Qualified Lead); "Qualified Leads" and QL in this file mean the same measure. Closed-Won Opportunities counts opportunities, not customers. Retained Customers is a roadmap stage: it needs customer-level repeat-purchase or renewal history, which the current sources do not hold.

**Page 1 cards (revised 2 Dec, owner's choice):** Marketing-Sourced Pipeline (north star), Qualified Leads, Pipeline per $, Marketing Spend, Marketing-Sourced Revenue. Win Rate moved from a card to the funnel, where it shows between Opportunities and Closed-Won Deals. The revenue card stays "Marketing-Sourced": it covers the same deals as the north star and does not move with the attribution model; "Attributed" stays on Page 2, where revenue is split across campaigns by a model.

**Map regions and recommendations (owner, 2 Dec):** a region list under the map (All regions, Americas, Europe, Asia, plus Global campaigns for spend) shows the selected metric and its change; selecting a region zooms the map to its countries and rescales the colours to them (Power BI: region slicer or region-to-country drill on the map). Recommended actions are off the report canvas: an AI agent will produce recommendations. The three YTD findings (review Display and Paid Social; test more budget in Partner Referral and Webinars; review the lead hand-off to Sales) stay here as agent input.

**Year filter (owner, 2 Dec):** on Pages 1 and 2 the Year slicer selects 2024, 2025 or 2026 and works with every Compare view: 2025 YoY is Jan–Nov 2025 vs Jan–Nov 2024, QoQ is Q3 2025 vs Q2 2025, MoM is Nov 2025 vs Oct 2025. Funnel rates use the mature cohorts of the selected year. 2024 is selectable and shows its values with no comparison: it is the first year of data, so it has no prior year, and its revenue is still ramping up (2025 revenue shows +140% on LY for that reason). Recommended actions stay on 2026 YTD.

**Page 1 revisions (owner, 2 Dec evening):** the revenue card is now **Attributed Revenue**: ERP billed revenue credited to marketing campaigns by attribution weight, Unattributed excluded. Its total equals Marketing-Sourced Revenue ($11.4M YTD) and does not move with the attribution model, because each opportunity's weights sum to 1; the model changes only the split by channel on Page 2. Card order: Marketing-Sourced Pipeline, Pipeline per $, Sales-Qualified Leads, Marketing Spend, Attributed Revenue. The QoQ trend shows 2025–2026 by default (relative date filter, last 2 years); 2024 is added in the Filters pane. The trend metric buttons also drive the map: Sales-Qualified Leads, Pipeline and Attributed Revenue by customer (account) country; Marketing Spend and Pipeline per $ by campaign region, because spend carries no customer country (Global campaigns reported separately).

Supporting counts (tooltips and the campaign table), 2026 year to date: Leads 8,873, Opportunities created 636, Won Opportunities 184 (marketing-sourced).

**Cardinality, checked:** each lead has at most one opportunity, and each of the 2,098 opportunities that came from a lead has exactly one lead, so lead-based and opportunity-based counts agree. The other 1,399 of the 3,497 opportunities are sales-sourced and have no lead. The rates still count distinct leads, so the definition holds if that changes.

## 6. Attribution rules

| Rule | Detail |
|---|---|
| Unit | Each resolved marketing touch of the opportunity's lead: an Eloqua activity or a CRM campaign response, mapped to a CRM campaign |
| Eligible touch types | Form submit, email click-through, webinar registration, webinar attendance, trade-show booth scan, partner referral. Email opens and sales activities are not touches |
| Window | From the lead's first touch to the opportunity's created date, inclusive. No touch predates its lead; the span is 47 days at the median, 84 at p95 and 150 at most, so no separate look-back cut-off applies. A production model would add one (for example 180 days) |
| First Touch | 100% to the earliest eligible touch in the window |
| Last Touch | 100% to the latest eligible touch in the window |
| Linear (default) | Equal share to every eligible touch, then summed by campaign: a campaign that touched the buyer three times earns three shares. This is touch-weighted, by design; a campaign-weighted variant would first collapse repeat touches |
| Ties | Same-day touches are ordered by touch ID |
| No eligible touch | 100% to Unattributed under every model |
| Filters | Weights are computed in the gold layer across all eligible touches, before any report filter. Filtering campaigns never re-spreads credit among the rest |

Weights sum to 1 for each opportunity and model (a `dq_results` gate), so every model distributes the same total. Attributed revenue applies the opportunity's weights to each of its billing lines, on that line's billing date. **Attribution allocates credit; it does not measure incremental impact.** Proving that a channel caused revenue needs a holdout or geo experiment.

### 6a. Credit by Attribution Model heatmap (Page 1)

The heatmap shows each channel's share of credit under each model (rows: channels; columns: First touch, Last touch, Linear, in that order by owner decision on 3 Dec). The metric buttons above the trend chart pick what is credited.

| Step | Rule |
|---|---|
| Qualified-lead credit | Table `Fact_QL Credit`, built in Power Query from the touches. Unit: one sales-qualified lead. Window: the lead's marketing touches up to its **qualified date**, inclusive (not the opportunity date). First touch gives 1 to the earliest touch, Last touch gives 1 to the latest, and Linear gives 1 ÷ number of touches to each. Ordering and ties follow section 6. Touches on Unattributed are dropped before counting, so the 21 qualified leads with no marketing touch (YTD 2026) carry no channel credit. The SQL check books them on Unattributed instead; the heatmap leaves Unattributed out, so no channel's figure differs |
| Pipeline and revenue credit | The opportunity weights in section 6 (window to the opportunity's created date). Pipeline is dated by the opportunity created date; revenue by the billing date of each line |
| Channel total | Sum of credit over the channel's marketing campaigns (`Dim_Campaign[Is Marketing Campaign]`) for the selected period: Year and Compare buttons, YTD 2026 by default. Measures: `Sales-Qualified Lead Credit`, `Attributed Pipeline`, `Attributed Revenue` |
| Cell value | Qualified leads, pipeline, revenue: channel credit ÷ the column total for that model (`Selected Metric by Model % of Column`), so each column sums to 100%. Pipeline per $: credited pipeline ÷ channel spend, shown in dollars, because a ratio has no column total. Spend: not split by any model, so the three columns match |
| Same total under every model | Each lead or opportunity carries 1 credit under every model, so column totals match. Only the split between channels changes |
| Model context | Each model-dependent measure reads `SELECTEDVALUE('Dim_Attribution Model'[Attribution Model], "Linear")`: the heatmap's columns set the model per cell, and elsewhere the attribution switch sets it, with Linear as default. The heatmap ignores the switch |
| Shading | Light #EEF2FB to navy #123A99 on (cell ÷ largest cell)^0.8, as in the mock-up. The power keeps a few large cells from washing out the rest (`Attribution Heatmap Fill`) |
| Example | Qualified leads, YTD 2026: Trade Shows & Events earns about 23% under First touch, 17% under Last touch and 20% under Linear. It starts more leads than it finishes |

**Reading rule:** compare one channel across the columns. A channel strong in first touch opens journeys; one strong in last touch finishes them. The heatmap shows how credit is shared under each rule, not which channel caused the lead or deal.

## 7. Financial and data treatment

| Item | Treatment |
|---|---|
| FX | `fx_rates_daily.csv` holds a USD rate for every currency and every day of the history; each amount converts at its transaction date (spend day, posting date, billing date, opportunity created date) |
| Billing | Net billing value per line. The extract holds no credit notes or cancellations; a credit note would net against revenue on its own billing date |
| Billing without an opportunity | 25 of 1,205 lines (97.9% linked, a `dq_results` gate). In Billed Revenue, outside Marketing-Sourced and Attributed Revenue; listed in `exceptions_billing` |
| Billing without a CRM account | 4 lines, listed in `exceptions_account`; revenue kept |
| Lead duplicates | Counts use distinct CRM lead IDs. Eloqua's 869 duplicate contacts are merged on normalised email before their touches attach; CRM leads have no duplicate email |
| Campaign mapping | `UNATTRIBUTED` is a reporting bucket, not a campaign: no type, no dates, no spend, sorted last |
| Lead-source field | Not used for channel: 14% is blank or "Other". Channel always comes from the campaign |

## 8. Scenario planner (Page 3, Investment Projection)

Arithmetic on each channel's year-to-date rates for the selected year and campaign region, not a forecast. The budget stays at the year-to-date spend; the planner only moves it between channels. At default settings every estimate equals its baseline (2026, all regions: 1,605 qualified leads, $41.6M pipeline, $11.4M revenue, $30.1 per $). The first design, a single A-to-B shift on Page 2, was replaced by this page on 3 Dec.

| Control | Range | Meaning |
|---|---|---|
| Region buttons | All regions, Americas, Europe, Asia, Others | Sets the basis to that campaign region and resets the sliders to its shares |
| Budget share per channel (8 sliders) | 0 to 60%, step 1 | New share of the budget; defaults to the year-to-date share (whole percents, largest remainder). The shares must total 100%; until they do, the estimates show "Waiting for 100%" |
| Scenario 2: cost per lead improvement (E) | −20% to +30% | Spend buys E more leads per dollar in every channel |
| Scenario 3: lead quality (Δ) | −5 to +5 pp | Added to the qualification rate of all leads |

For each channel, effective change in spend = (new budget − current budget) + new budget × E. Each output adds the effective change times that channel's year-to-date rate (qualified leads, attributed pipeline, attributed revenue or closed-won per dollar).

| Output | Formula |
|---|---|
| Estimated Qualified Leads | Baseline QL + Σ effective change × channel QL per $ + (baseline leads + lead change) × Δ |
| Estimated Pipeline | Baseline pipeline + Σ effective change × channel attributed pipeline per $ + (QL added by Δ) × baseline pipeline per QL |
| Estimated Revenue | The same pattern on attributed revenue |
| Estimated Pipeline per $ | Estimated Pipeline / budget |
| Change vs baseline | Estimate − baseline for each output, with a one-sentence summary and the from → to table by channel |

## 9. Not in version 1

| Item | Status |
|---|---|
| Investigation flags | Deferred. If built: named "Investigation Flags", not underperformance. Cost outlier = CPQL above 1.5 × the median of campaigns in the same channel, counting only campaigns with spend and at least 10 qualified leads; campaigns with spend and no qualified lead flagged separately as "Spend with no qualified leads". Spend without return = spend share - attributed revenue share > 5 pp, on the same period, model and campaign population, only for campaigns whose opportunities are past the channel's median cycle; Unattributed revenue reported beside the denominator, not dropped |
| Marketing-Influenced Pipeline | Equals Marketing-Sourced Pipeline: every opportunity in this data starts from a marketing lead |
| Predicted qualification (60-day model) | Roadmap; scoped in design_thinking.md row 2.1 |
| Margin-based ROI | No margin data |

## 10. Reading rules

1. One definition per KPI, on one date role, everywhere in the report.
2. Compare like-for-like periods for volumes (year to date with the same months last year, a quarter with the same quarter last year) and matched mature cohorts for rates. Read won deals, billed revenue and ROMI from 2025 onward.
3. Opportunity value created, open pipeline and billed revenue are three different numbers; never relabel one as another.
4. Revenue lags spend: trade shows take a median 183 days from opportunity to close. Judge long-cycle channels on pipeline per $ first.
5. Higher is better for every KPI except CPQL; status colours flip for CPQL.
