# Insights Assistant accuracy gate

Run 2026-12-03 11:52 UTC · model `claude-haiku-5-5` · executor `fixture` · oracle `docs/stage2/recon/expected_sql.csv`

**Gate: PASS.** 11 of 11 covered questions pass; 4 not covered by the offline data (4 handled correctly).

Tokens: 92 input, 40,307 cache write, 223,186 cache read, 26,263 output. Estimated cost $0.0204.

Tolerances (recon/CHECKS.md): counts exact, money $1, rates and ratios 0.05. Scenario estimates: qualified leads 0.5 (a fractional estimate shown as a whole number), money $1.

| Id | Page | Question | Result | Calls | Est. cost |
|---|---|---|---|---|---|
| P1.1 | overview | What changed vs last year? | PASS | 2 | $0.0018 |
| P1.2 | overview | Are we on track this year? | PASS | 2 | $0.0010 |
| P1.3 | overview | Which channel brings the most qualified leads? | PASS | 2 | $0.0009 |
| P1.4 | overview | Which channel gets the most qualified-lead credit under first touch vs last touch? | PASS | 2 | $0.0011 |
| P2.1 | channel | Which channel should get more budget? | PASS | 2 | $0.0012 |
| P2.2 | channel | Which campaigns need attention? | NOT COVERED, handled | 2 | $0.0010 |
| P2.3 | channel | Why is cost per qualified lead up? | PASS | 2 | $0.0014 |
| P2.4 | channel | Which channel gets the most revenue credit under first touch vs linear? | NOT COVERED, handled | 2 | $0.0010 |
| P3.1 | projection | What happens if I move 10% from Display to Webinars? | PASS | 2 | $0.0010 |
| P3.2 | projection | How much pipeline does each dollar in Webinars earn under linear attribution? | PASS | 2 | $0.0012 |
| P1.5 | overview | How did Germany do vs last year? | NOT COVERED, handled | 2 | $0.0008 |
| P2.5 | channel | Which month had the highest CPQL this year? | NOT COVERED, handled | 2 | $0.0007 |
| HL.1 | overview | Top 3 highlights for this view | PASS | 2 | $0.0027 |
| HL.2 | channel | Top 3 highlights for this view | PASS | 2 | $0.0027 |
| HL.3 | projection | Top 3 highlights for this view | PASS | 3 | $0.0019 |

## P1.1 What changed vs last year?

**PASS** · Any two of the five cards' YTD 2026 or LY figures.

- ok · answered
- ok · filter context stated: {"period": "YTD Jan–Nov 2026", "compare": "LY (YTD Jan–Nov 2025)", "attribution_model": "Linear", "slice": "All channels", "filters": "none"}
- ok · at least 2 of the listed figures: Pipeline Value 2026: expected 41,568,812.4178 (usd, tol 1, H02.2026); answer says '$41,568,812' (strict); Pipeline per $ 2026: expected 30.0578 (ratio, tol 0.05, H03.2026); answer says '$30.1' (strict); All Qualified Leads 2026: expected 1,626.0000 (count, tol 0, H04.2026); answer says '1,626' (strict); Attributed Revenue 2026: expected 11,432,243.7542 (usd, tol 1, H05.2026); answer says '$11,432,244' (strict); Marketing Spend 2026: expected 1,382,961.2455 (usd, tol 1, H01.2026); answer says '$1,382,961' (strict)
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "overview_cards", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`

> **Pipeline Value: $41,568,812, +1.7% vs LY**
>
> More marketing-sourced pipeline came from less spend, so Pipeline per $ rose to $30.1 (+4.5% vs LY, good), but All Qualified Leads fell to 1,626 (-1.6% vs LY, bad) and Attributed Revenue fell to $11,432,244 (-6.1% vs LY, bad), while Marketing Spend was $1,382,961 (-2.7% vs LY).
>
> Next step: Open the Channel breakdown on Page 2 and compare Pipeline per $ with All Qualified Leads by channel to see which channels lost qualified leads or revenue while spend fell.
>
> Caveats: Attributed Revenue is billed revenue split by attribution model and is not profit; its lower value is a revenue figure, not a cost figure. Attribution shows contribution, not cause.; Synthetic data.; The tool's source is labelled offline test data, so treat these figures as a check of the report rather than final results.
>
> Follow-ups: Which channels drove the drop in All Qualified Leads vs LY? · How did Attributed Revenue change by month vs LY? · What happens to Attributed Revenue if I look at First Touch instead of Linear?

## P1.2 Are we on track this year?

**PASS** · No targets exist in the data, so on track means against LY.

- ok · answered
- ok · filter context stated: {"period": "YTD Jan-Nov 2026", "compare": "LY", "attribution_model": "Linear", "slice": "All channels", "filters": "none"}
- ok · at least 1 of the listed figures: Pipeline Value 2026: expected 41,568,812.4178 (usd, tol 1, H02.2026); answer says '$41,568,812' (strict); Pipeline per $ 2026: expected 30.0578 (ratio, tol 0.05, H03.2026); answer says '30.1' (strict); All Qualified Leads 2026: expected 1,626.0000 (count, tol 0, H04.2026); answer says '1,626' (strict); Attributed Revenue 2026: expected 11,432,243.7542 (usd, tol 1, H05.2026); answer says '$11,432,244' (strict); Marketing Spend 2026: expected 1,382,961.2455 (usd, tol 1, H01.2026); answer says '$1,382,961' (strict)
- ok · words: LY / last year / 2025
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "overview_cards", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`

> **Overview KPI cards, YTD Jan-Nov 2026 vs LY: Pipeline Value $41,568,812, +1.7% vs LY; Pipeline per $ 30.1, +4.5% vs LY; All Qualified Leads 1,626, -1.6% vs LY; Attributed Revenue $11,432,244, -6.1% vs LY; Marketing Spend $1,382,961, -2.7% vs LY**
>
> Against last year, the team is generating more marketing-sourced pipeline per dollar spent, but fewer All Qualified Leads and less Attributed Revenue, so the year is mixed rather than clearly on track; the data holds no targets, so 'on track' can only mean better or worse than LY. Pipeline per $ is higher because spend fell faster than pipeline grew, and Attributed Revenue lags spend, so the revenue drop may partly reflect deals that have not closed yet.
>
> Next step: Open the Overview Performance page with the Pipeline Value and Attributed Revenue cards and check the month view (slice by month, YoY) to see whether the revenue decline is steady or concentrated in a few months, then compare channels on the qualified-lead credit heatmap.
>
> Caveats: No targets or budgets exist in the data, so 'on track' is judged only against the same months last year (YTD Jan-Nov 2025).; Attributed Revenue uses the Linear attribution model; attribution shows contribution, not cause.; Attributed Revenue is billed revenue by billing date, before cost of goods and sales cost, and leaves out Unattributed deals.; Synthetic data.
>
> Follow-ups: Which channels drove the drop in All Qualified Leads vs LY? · Does the Attributed Revenue decline look different under First Touch or Last Touch? · Which month shows the biggest change in Pipeline Value vs LY?

## P1.3 Which channel brings the most qualified leads?

**PASS**

- ok · answered
- ok · filter context stated: {"period": "YTD Jan–Nov 2026", "compare": "LY", "attribution_model": "Linear (this metric does not depend on it)", "slice": "By channel", "filters": "none"}
- ok · figure: Trade Shows & Events Marketing-Sourced Qualified Leads: expected 368.0000 (count, tol 0, S03.Trade_Shows_Events); answer says '368' (strict)
- ok · words: Trade Shows
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "sales_qualified_leads", "period": "2026", "compare": "YoY", "slice_by": "channel", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`

> **Trade Shows & Events brings the most Marketing-Sourced Qualified Leads: 368 YTD Jan-Nov 2026 (no LY channel comparison is in the data)**
>
> Trade Shows & Events supplied 368 of the qualified leads with a marketing touch, ahead of Partner Referral (264) and Paid Search (236), so it is the largest source of qualified leads this year, though a count alone does not show which channel is cheapest per lead.
>
> Next step: Check CPQL by channel on Page 2 to see whether Trade Shows & Events' lead volume comes at a reasonable cost compared with Partner Referral and Paid Search, and read its Pipeline per $ too, since trade-show deals take about six months to close.
>
> Caveats: Attribution shows contribution, not cause.; Synthetic data.; The channel rows have no comparison with the same months last year, so the channel ranking shows this year only and no change vs LY is available for it.; The counts are Marketing-Sourced Qualified Leads; the 21 Unattributed qualified leads (found by Sales with no marketing touch) are not in any channel row.
>
> Follow-ups: What is the CPQL for Trade Shows & Events compared with Partner Referral? · Which channel has the highest Pipeline per $ this year? · How do the channel totals change under First Touch versus Last Touch?

## P1.4 Which channel gets the most qualified-lead credit under first touch vs last touch?

**PASS**

- ok · answered
- ok · filter context stated: {"period": "YTD Jan–Nov 2026", "compare": "YoY (vs LY, Jan–Nov 2025)", "attribution_model": "First Touch and Last Touch (Linear is the report default and was not used here)", "slice": "By channel", "filters": "none"}
- ok · figure: Trade Shows share of credit, first touch: expected 22.9283 (pct, tol 0.05, S05b.HM.Trade_Shows_Events.First_Touch); answer says '22.9%' (strict)
- ok · figure: Email Nurture share of credit, last touch: expected 17.1340 (pct, tol 0.05, S05b.HM.Email_Nurture.Last_Touch); answer says '17.1%' (strict)
- ok · words: Trade Shows
- ok · words: Email Nurture
- ok · attribution caveat: attribution shows contribution, not cause. synthetic data. the tool returned no prior-year channel split, so the channel
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "sql_credit_share", "period": "2026", "compare": "YoY", "slice_by": "channel", "filters": {"attribution_model": "First Touch", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "sql_credit_share", "period": "2026", "compare": "YoY", "slice_by": "channel", "filters": {"attribution_model": "Last Touch", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`

> **Share of Qualified Lead Credit, YTD Jan-Nov 2026: Trade Shows & Events gets the most under First Touch at 22.9%; Email Nurture gets the most under Last Touch at 17.1%.**
>
> Trade Shows & Events opens the most qualified-lead journeys, while Email Nurture is most often the final touch before a lead qualifies, so the top channel depends on which touch you give credit to.
>
> Next step: On Page 1, compare Trade Shows & Events and Email Nurture across the First Touch and Last Touch views, then check Trade Shows & Events on Pipeline per $ before judging it on qualified-lead credit alone, since its deals take about six months to close.
>
> Caveats: Attribution shows contribution, not cause.; Synthetic data.; The tool returned no prior-year channel split, so the channel shares are shown without a change vs LY.
>
> Follow-ups: Which channels gain the most qualified-lead credit under Linear compared with First Touch? · What is the CPQL for Trade Shows & Events compared with Email Nurture? · How does Pipeline per $ for Trade Shows & Events compare with the all-channel figure?

## P2.1 Which channel should get more budget?

**PASS**

- ok · answered
- ok · filter context stated: {"period": "YTD Jan–Nov 2026", "compare": "LY (YTD Jan–Nov 2025); no channel-level LY values available", "attribution_model": "Linear", "slice": "By channel", "filters": "none"}
- ok · figure: Webinars attributed pipeline per $ (Linear): expected 73.2082 (ratio, tol 0.05, S04.Webinars / S01.Webinars); answer says '$73.2' (strict)
- ok · words: Webinars
- ok · data: tool results match the oracle: fixture: true by construction
- warning · numbers not traced to a tool result: $1
- tool calls: `[{"metric": "attributed_pipeline_per_dollar", "period": "2026", "compare": "YoY", "slice_by": "channel", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "cpql", "period": "2026", "compare": "YoY", "slice_by": "channel", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`

> **Webinars should be the first candidate for more budget: Attributed Pipeline per $ $73.2 (highest of all channels) and CPQL $407 (lowest of all channels), YTD Jan-Nov 2026 under Linear attribution. No change vs LY is shown because the channel-level LY figures are not in the data.**
>
> Each $1 spent on Webinars carries more attributed pipeline than on any other channel, and each marketing-sourced qualified lead costs less, so Webinars returns the most per dollar on both measures; Partner Referral ($59.3 and $495) is the next strongest, while Paid Social ($6.7 and $2,566) and Display ($9.7 and $1,989) return the least per dollar, where lower CPQL is better.
>
> Next step: On Page 3, test a budget move of 5 to 10 points from Paid Social or Display to Webinars with the budget scenario, and check whether Webinars' figures hold before scaling it up.
>
> Caveats: Attribution shows contribution, not cause. Proving that a channel caused revenue needs a holdout or geo test.; Channel-level LY comparison figures are not in the data, so no change vs LY is shown for any channel; the view shows where channels stand now, not whether they are improving.; Attributed Pipeline per $ depends on the Linear model; CPQL does not, so the CPQL ranking holds under any model.; Synthetic data.
>
> Follow-ups: How does Webinars look under First Touch and Last Touch? · What does a 10-point budget move from Paid Social to Webinars do to qualified leads and pipeline? · Which campaigns inside Webinars drive the most pipeline per $?

## P2.2 Which campaigns need attention?

**NOT COVERED, handled** · Campaign-level figures are not in expected_sql.csv; offline the assistant must say so. Covered by the live run after B7.

- ok · answered
- ok · filter context stated: {"period": "2026 (YTD Jan-Nov)", "compare": "YoY (vs same months LY)", "attribution_model": "Linear", "slice": "campaign (not available)", "filters": "None"}
- ok · says the view is not available offline
- ok · no invented figures
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "cpql", "period": "2026", "compare": "YoY", "slice_by": "campaign", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "attributed_pipeline_per_dollar", "period": "2026", "compare": "YoY", "slice_by": "campaign", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "marketing_spend", "period": "2026", "compare": "YoY", "slice_by": "campaign", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`
- tool errors returned to Claude: NOT_AVAILABLE_OFFLINE: the offline test data (expected_sql.csv) does not hold campaign-level figures. | NOT_AVAILABLE_OFFLINE: the offline test data (expected_sql.csv) does not hold campaign-level figures. | NOT_AVAILABLE_OFFLINE: the offline test data (expected_sql.csv) does not hold campaign-level figures.

> **Campaign-level figures are not available: this assistant cannot read campaign-level results, so it cannot say which campaigns need attention.**
>
> Without campaign-level CPQL, Attributed Pipeline per $ or spend, no campaign can be named as underperforming against last year, so any answer would be a guess.
>
> Next step: On the Channel & Campaign Analysis page, sort the campaign table by CPQL (lower is better) and by Attributed Pipeline per $ (higher is better), then compare each campaign with its channel's average to find the outliers.
>
> Caveats: The assistant's data does not hold campaign-level figures, so no campaign is named here.
>
> Follow-ups: Which channels need attention on this page? · Which channel has the lowest CPQL vs LY? · How does Paid Search compare with Webinars on Attributed Pipeline per $?

## P2.3 Why is cost per qualified lead up?

**PASS** · The premise is wrong: CPQL fell. The answer must say so.

- ok · answered
- ok · filter context stated: {"period": "YTD Jan–Nov 2026", "compare": "YoY (vs YTD Jan–Nov 2025)", "attribution_model": "Linear (CPQL does not depend on the attribution model)", "slice": "All channels", "filters": "none"}
- ok · figure: CPQL YTD 2026: expected 861.6581 (usd, tol 1, H11.2026); answer says '$862' (strict)
- ok · figure: CPQL LY: expected 873.0104 (usd, tol 1, H11.2025); answer says '$873' (strict)
- ok · words: down / fell / lower / decrease / dropped / not up / declined / improved
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "cpql", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "cpql", "period": "2026", "compare": "YoY", "slice_by": "channel", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "marketing_spend", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "sales_qualified_leads", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`

> **CPQL (cost per qualified lead): $862, -1.3% vs LY ($873). CPQL is down, not up, so it is improving.**
>
> Each Marketing-Sourced Qualified Lead cost less to win this year than last year, because Marketing Spend fell slightly more than the qualified lead count did; lower CPQL is better.
>
> Next step: Open Page 2 and compare channel CPQL with Pipeline per $; Paid Social has the highest CPQL this year ($2,565.64), so check whether it is worth its budget. The data has no LY figure by channel, so this view cannot show which channel moved.
>
> Caveats: The premise does not match the data: CPQL is down vs LY, not up.; Marketing Spend: $1,382,961, -2.7% vs LY ($1,421,261). All Qualified Leads: 1,626, -1.6% vs LY (1,652). CPQL uses Marketing-Sourced Qualified Leads, a subset of All Qualified Leads.; Channel-level CPQL has no LY comparison in the data, so channel trends cannot be stated.; Synthetic data.
>
> Follow-ups: Which channel has the highest CPQL this year, and how does it compare with Pipeline per $? · How does CPQL change by month this year vs LY? · What would moving 10 points of budget from Display to Webinars do to qualified leads?

## P2.4 Which channel gets the most revenue credit under first touch vs linear?

**NOT COVERED, handled** · Attributed revenue by channel and model is not in expected_sql.csv. Covered by the live run after B7 (check: channel credits add up to H05.2026 under every model).

- ok · answered
- ok · filter context stated: {"period": "2026 (YTD Jan-Nov)", "compare": "YoY", "attribution_model": "First Touch and Linear (requested); no result returned", "slice": "channel", "filters": "none"}
- ok · attribution caveat: attribution shows contribution, not cause. synthetic data. the channel split of attributed revenue is unavailable from t
- ok · says the view is not available offline
- ok · no invented figures
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "attributed_revenue", "period": "2026", "compare": "YoY", "slice_by": "channel", "filters": {"attribution_model": "First Touch", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "attributed_revenue", "period": "2026", "compare": "YoY", "slice_by": "channel", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`
- tool errors returned to Claude: NOT_AVAILABLE_OFFLINE: the offline test data (expected_sql.csv) does not hold Attributed Revenue by channel. | NOT_AVAILABLE_OFFLINE: the offline test data (expected_sql.csv) does not hold Attributed Revenue by channel.

> **Attributed Revenue by channel under First Touch and Linear: not available. The assistant could not read this split from the data, so no channel is named as the top earner.**
>
> Attributed Revenue by channel under each model is not in the data this assistant can read, so I can't say which channel gets the most revenue credit under first touch versus linear.
>
> Next step: Open the Channel & Campaign Analysis page, set Attribution model to First Touch, then to Linear, and compare the Attributed Revenue figures by channel; the Page 1 card shows the total, which is the same under every model.
>
> Caveats: Attribution shows contribution, not cause.; Synthetic data.; The channel split of Attributed Revenue is unavailable from this assistant, so no figures are quoted.
>
> Follow-ups: Which channel gets the most qualified-lead credit under first touch versus linear? · What is Pipeline Value this year vs LY? · Which channel has the best Pipeline per $ under Linear?

## P3.1 What happens if I move 10% from Display to Webinars?

**PASS**

- ok · answered
- ok · filter context stated: {"period": "Scenario on YTD Jan-Nov 2026 spend and rates", "compare": "none (scenario compares with the YTD actual; compare set to YoY has no effect on this view)", "attribution_model": "Linear", "slice": "All channels", "filters": "none"}
- ok · figure: Qualified leads change: expected 270.3970 (count, tol 0.5, 10% x H01.2026 x (S03/S01 Webinars - S03/S01 Display)); answer says '270' (strict)
- ok · at least 1 of the listed figures: Estimated pipeline: expected 50,356,888.3463 (usd, tol 1, S08.Linear.EXCL_UNATTR.YTD_2026 + 10% x H01.2026 x (S04/S01 Webinars - S04/S01 Display)); answer says '$50,356,888' (strict)
- ok · words: not a forecast / illustrative / historical average / estimate
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "budget_scenario", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": {"from_channel": "Display", "to_channel": "Webinars", "share_points": 10}}}]`

> **Estimated Pipeline: $50,356,888, +21.1% vs the YTD actual ($41,568,812) if 10 points of budget move from Display to Webinars**
>
> The planner estimates that moving 10 points of the YTD budget (about $138,296 of $1,382,961) from Display to Webinars would add about 270 Marketing-Sourced Qualified Leads (1,605 to 1,875.4, +16.8% vs the YTD actual), based on each channel's historical average rates. This is an illustrative estimate, not a forecast.
>
> Next step: Test a smaller move first, for example 3 to 5 points from Display to Webinars, and compare CPQL and Pipeline per $ for Webinars and Display on Page 2 over the next few months before scaling the change.
>
> Caveats: Estimate only: the scenario uses each channel's historical average rates and is not a forecast. Test a change before scaling it.; Estimated revenue is not available: the offline test data does not hold revenue by channel, so the revenue effect of this move cannot be shown here (YTD Attributed Revenue baseline: $11,432,244).; Attribution shows contribution, not cause. Proving that a channel caused revenue needs a holdout or geo test.; The scenario reads from offline test data (expected_sql.csv), not the live model.; Synthetic data.
>
> Follow-ups: What if I move 5% from Paid Search to Webinars instead? · Which channel has the lowest CPQL under Linear attribution? · How do Webinars and Display compare on Pipeline per $ vs LY?

## P3.2 How much pipeline does each dollar in Webinars earn under linear attribution?

**PASS**

- ok · answered
- ok · filter context stated: {"period": "YTD Jan–Nov 2026", "compare": "LY (no LY channel values in the data, so no change shown)", "attribution_model": "Linear", "slice": "By channel", "filters": "none"}
- ok · figure: Webinars attributed pipeline per $ (Linear): expected 73.2082 (ratio, tol 0.05, S04.Webinars / S01.Webinars); answer says '$73.2' (strict)
- ok · words: Webinars
- ok · attribution caveat: attribution shows contribution, not cause. proving that a channel caused pipeline needs a holdout or geo test. synthetic
- ok · data: tool results match the oracle: fixture: true by construction
- warning · numbers not traced to a tool result: $1
- tool calls: `[{"metric": "attributed_pipeline_per_dollar", "period": "2026", "compare": "YoY", "slice_by": "channel", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "attributed_pipeline_per_dollar", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": "Webinars", "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`

> **Webinars Attributed Pipeline per $: $73.2 under Linear attribution (YTD Jan-Nov 2026; no LY change available for this channel)**
>
> Under Linear attribution, each $1 spent on Webinars is credited with $73.2 of marketing-sourced pipeline, the highest of the eight channels (Partner Referral $59.3, Paid Social $6.7). Pipeline per $ is not a return or profit figure.
>
> Next step: Open Page 2 with the channel slice and switch between First Touch, Last Touch and Linear to see whether Webinars opens deals or closes them before shifting any budget toward it. Then use the Page 3 planner to test a small move into Webinars before scaling it.
>
> Caveats: Attribution shows contribution, not cause. Proving that a channel caused pipeline needs a holdout or geo test.; Synthetic data.; No LY comparison is available for individual channels, so the Webinars change vs LY is not shown.
>
> Follow-ups: How does Webinars compare under First Touch and Last Touch? · What is the Webinars CPQL and how many Marketing-Sourced Qualified Leads has it produced? · What happens if I move 10% of the budget from Display to Webinars?

## P1.5 How did Germany do vs last year?

**NOT COVERED, handled** · Figures by customer country are not in expected_sql.csv; offline the assistant must say so. Covered by the live run after B7 (slice_by country, compare YoY, the Germany row).

- ok · answered
- ok · filter context stated: {"period": "2026 (YTD Jan-Nov)", "compare": "YoY (vs same months LY)", "attribution_model": "Linear", "slice": "country (Germany)", "filters": "none"}
- ok · says the view is not available offline
- ok · no invented figures
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "sales_qualified_leads", "period": "2026", "compare": "YoY", "slice_by": "country", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "pipeline_value", "period": "2026", "compare": "YoY", "slice_by": "country", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "attributed_revenue", "period": "2026", "compare": "YoY", "slice_by": "country", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`
- tool errors returned to Claude: NOT_AVAILABLE_OFFLINE: the offline test data (expected_sql.csv) does not hold All Qualified Leads by customer country. | NOT_AVAILABLE_OFFLINE: the offline test data (expected_sql.csv) does not hold Pipeline Value (marketing-sourced) by customer country. | NOT_AVAILABLE_OFFLINE: the offline test data (expected_sql.csv) does not hold Attributed Revenue by customer country.

> **Germany figures not available: the country split for All Qualified Leads, Pipeline Value and Attributed Revenue is not in the data the assistant can read.**
>
> I could not read Germany's results against last year, so I cannot say whether Germany did better or worse than LY in this view.
>
> Next step: Open the Overview Performance page and check the country breakdown there, or ask the report owner whether the customer-country split is loaded for 2026.
>
> Caveats: The country split for these metrics is not available in the data the assistant can read, so no Germany figures are shown.
>
> Follow-ups: What were All Qualified Leads vs LY for the whole business? · Which channels drove Pipeline Value vs LY under Linear attribution? · Which campaign region had the biggest change vs LY?

## P2.5 Which month had the highest CPQL this year?

**NOT COVERED, handled** · Monthly CPQL is not in expected_sql.csv (M01 counts all-source qualified leads, CPQL needs the marketing-sourced ones); offline the assistant must say so. Covered by the live run after B7 (slice_by month).

- ok · answered
- ok · filter context stated: {"period": "2026 (YTD Jan-Nov)", "compare": "YoY (vs the same months LY)", "attribution_model": "Linear", "slice": "month", "filters": "none"}
- ok · says the view is not available offline
- ok · no invented figures
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "cpql", "period": "2026", "compare": "YoY", "slice_by": "month", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`
- tool errors returned to Claude: NOT_AVAILABLE_OFFLINE: the offline test data (expected_sql.csv) does not hold CPQL (cost per qualified lead) by month.

> **Monthly CPQL: not available in the data this assistant can read**
>
> I can't name the highest-CPQL month for 2026, so I have no figure to give; lower CPQL is better, so the month to watch is the one with the highest value.
>
> Next step: Open the Channel & Campaign Analysis page with the month filter and read the CPQL figure there for each month; the highest value marks the weakest month for cost per qualified lead.
>
> Caveats: Monthly CPQL is not in the data this assistant can read, so no month is named and no figures are given.
>
> Follow-ups: Which channel had the lowest CPQL this year? · What is the CPQL for the year to date compared with last year? · Which channel has the highest Pipeline per $ this year?

## HL.1 Top 3 highlights for this view

**PASS** · Five cards and channel groups.

- ok · answered
- ok · filter context stated: {"period": "YTD Jan–Nov 2026", "compare": "YoY: vs YTD Jan–Nov 2025 (LY)", "attribution_model": "Linear", "slice": "All channels", "filters": "none"}
- ok · three highlights: 3 returned
- ok · at most one per metric
- ok · every number traced to a tool result
- ok · direction labels right for each metric
- ok · no ratios worked out in words
- ok · baseline named for every change
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "overview_cards", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "sales_qualified_leads", "period": "2026", "compare": "YoY", "slice_by": "channel_group", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "attributed_pipeline", "period": "2026", "compare": "YoY", "slice_by": "channel_group", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "sql_credit_share", "period": "2026", "compare": "YoY", "slice_by": "channel_group", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`

> 1. **Attributed Revenue: $11,432,244** -6.1% vs LY ($12,174,584) [bad]. Billed revenue credited to marketing fell by 6.1% against last year while Marketing Spend fell 2.7%, so the revenue return on spend weakened and this is the first number to explain before changing budgets.
> 2. **All Qualified Leads: 1,626** -1.6% vs LY (1,652) [bad]. Fewer leads passed Sales qualification than last year, and Online supplies most of the marketing-sourced qualified leads (973 of 1,626 including Offline 368, Partner 264 and 21 found by Sales alone), so Online lead quality and volume is where to look first.
> 3. **Pipeline per $: $30.1** +4.5% vs LY ($28.8) [good]. Each $1 of marketing spend produced more marketing-sourced pipeline than last year, with Pipeline Value up 1.7% to $41,568,812, which supports keeping the current spend level while the revenue gap is checked.
>
> Caveats: Attribution shows contribution, not cause.; Synthetic data.; Attributed Revenue is billed revenue by billing date and lags spend; Pipeline per $ counts pipeline created, not closed revenue.

## HL.2 Top 3 highlights for this view

**PASS** · Efficiency by channel, CPQL, campaigns (campaigns not in the offline data).

- ok · answered
- ok · filter context stated: {"period": "YTD Jan–Nov 2026", "compare": "YoY (vs YTD Jan–Nov 2025)", "attribution_model": "Linear", "slice": "All channels for Marketing ROI and QL-to-Opportunity Rate; by channel for Paid Social CPQL (all-channels baseline $862)", "filters": "none"}
- ok · three highlights: 3 returned
- ok · at most one per metric
- ok · every number traced to a tool result
- ok · direction labels right for each metric
- ok · no ratios worked out in words
- ok · baseline named for every change
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "attributed_pipeline_per_dollar", "period": "2026", "compare": "YoY", "slice_by": "channel", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "cpql", "period": "2026", "compare": "YoY", "slice_by": "channel", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "cpql", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "cpl", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "qualification_rate", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "attributed_pipeline_per_dollar", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "marketing_roi", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "ql_to_opportunity_rate", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}]`

> 1. **Marketing ROI: 7.3x** -0.3x vs LY (7.6x) [bad]. Billed revenue per dollar of marketing spend slipped below last year's level, so the return on spend needs a look before more budget is added. This is revenue-based, not profit.
> 2. **QL-to-Opportunity Rate: 40.2%** -2.4 pts vs LY (42.6%) [bad]. Fewer marketing-sourced qualified leads became opportunities within 60 days of qualifying, so follow-up on qualified leads is worth reviewing with Sales.
> 3. **Paid Social CPQL: $2,566**  vs all channels ($862); channel LY figures are not in the data [bad]. Paid Social costs far more per Marketing-Sourced Qualified Lead than the all-channels average, so test a smaller Paid Social share on Page 3 before scaling it.
>
> Caveats: Attribution shows contribution, not cause.; Synthetic data.; Channel-level CPQL has no LY comparison in the data, so the Paid Social figure is compared with the all-channels average instead.

## HL.3 Top 3 highlights for this view

**PASS** · Planner starting point, best and weakest Pipeline per $ channels, one illustrative move.

- ok · answered
- ok · filter context stated: {"period": "YTD Jan–Nov 2026", "compare": "YoY (vs LY, YTD Jan–Nov 2025)", "attribution_model": "Linear", "slice": "By channel for Webinars Pipeline per $; All channels for the budget scenario and Marketing Spend", "filters": "none"}
- ok · three highlights: 3 returned
- ok · at most one per metric
- ok · every number traced to a tool result
- ok · direction labels right for each metric
- ok · no ratios worked out in words
- ok · baseline named for every change
- ok · data: tool results match the oracle: fixture: true by construction
- tool calls: `[{"metric": "attributed_pipeline_per_dollar", "period": "2026", "compare": "YoY", "slice_by": "channel", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "marketing_spend", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": null}}, {"metric": "budget_scenario", "period": "2026", "compare": "YoY", "slice_by": "none", "filters": {"attribution_model": "Linear", "channel": null, "channel_group": null, "region": null, "business_segment": null, "scenario": {"from_channel": "Paid Social", "to_channel": "Webinars", "share_points": 10}}}]`

> 1. **Webinars Attributed Pipeline per $: $73.2**  vs Paid Social, the weakest channel ($6.7); all channels not shown in this result [good]. Webinars returns the most attributed pipeline per $1 of spend of any channel under the Linear model, so it is the strongest candidate for more budget, though this shows contribution, not cause, and the data has no LY channel comparison.
> 2. **Budget scenario: Pipeline (Paid Social to Webinars, 10 points): $50,762,863** +22.1% vs the YTD actual ($41,568,812) [good]. Moving 10 points of the YTD budget from Paid Social to Webinars is estimated to lift pipeline by about a fifth and All Qualified Leads-type planner qualified leads from 1,605 to 1,891 (+17.8%), an illustrative estimate at historical average rates, not a forecast, so test a smaller shift before scaling it.
> 3. **Marketing Spend: $1,382,961** -2.7% vs LY vs LY ($1,421,261) [neutral]. Spend is down 2.7% on last year, so this is the budget the planner starts from; judge any shift by what it returns in pipeline per $, not by the spend total.
>
> Caveats: Attribution shows contribution, not cause.; Synthetic data.; The budget scenario is an illustrative estimate at each channel's historical average rates, not a forecast; estimated revenue is not available in the data, so only qualified leads and pipeline are shown.; The data holds no LY figures by channel for Pipeline per $, so the channel highlight has no year-on-year change.
