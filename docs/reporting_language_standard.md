# Reporting language standard

A Marketing Manager should be able to read a KPI, understand what it says, and know which decision it supports without asking an analyst to translate. The standard applies to every KPI, guide, tooltip, filter, scenario control, the KPI dictionary and the Insights Assistant's answers. Adopted 3 Dec 2026.

## Ten rules

| Rule | Do | Avoid |
|---|---|---|
| 1. Business language first | Say what the number means for a marketing decision | Opening with a formula or technical term |
| 2. Explain differences in totals | Say why two pages show different numbers (1,626 all qualified leads vs 1,605 marketing-sourced) | Leaving users to assume one number is wrong |
| 3. Define the scope | Say what is included and excluded, and the period | Making users guess the population or the dates |
| 4. Calculation in words | "Marketing spend ÷ qualified leads", in words when it is read aloud | Symbols (Σ, ×, − 1) without a sentence |
| 5. Direction | Say whether higher or lower is better | Percentages with no reading |
| 6. Comparisons | Name the baseline: LY, the previous quarter, the channel's average campaign, the original budget | "+20%" without saying 20% of what |
| 7. Assumptions visible | Mark what is history and what is a scenario assumption | Showing estimates as forecasts |
| 8. One name per metric | The same KPI name on cards, tables, guides, docs and the assistant | Two names for one metric |
| 9. Interactions | Say what a control changes and what it leaves alone | Controls that silently change only some visuals |
| 10. Current documentation | Guides match the published report | Old card names, old attribution notes, mock-up notes |

## Three questions for every KPI

1. **What it means:** one sentence of business meaning.
2. **How it is worked out:** the calculation in plain words.
3. **Why it matters:** how to read it and what to do. Example: "Lower CPQL means marketing buys qualified demand more cheaply. Read it with Pipeline per $, because cheap leads that never become pipeline are not a win."

## Direction of each metric

| Metric | Better when |
|---|---|
| CPL, CPQL, CPM | Lower (CPM: check audience quality as well) |
| CTR, Qualification Rate, QL-to-Opportunity Rate, Closed-Won Rate | Higher |
| Pipeline Value, Pipeline per $, Attributed Revenue, Marketing ROI | Higher |
| Marketing Spend | Lower, when pipeline holds: read it with Pipeline per $ (owner, 3 Dec) |

For benchmarks against an average, word the change for the metric's direction:
- **Higher-is-better:** "+20% = 20% above the channel average".
- **Lower-is-better:** "−20% = 20% cheaper than the channel average".

Teal marks better and orange marks worse, whatever the sign.

## Conventions stated once

- **Marketing ROI is revenue-based:** (attributed billed revenue − spend) ÷ spend. 7.3x means each $1 brought $8.30 of billed revenue, $7.30 above its cost, before product and operating costs.
- **Qualified leads:** "All Qualified Leads" includes leads sales found themselves (Page 1, 1,626 YTD 2026). "Marketing-Sourced Qualified Leads" counts only those with a marketing touch (Pages 2 and 3, 1,605).
- **Rate changes are in points** (18.0% → 18.3% = +0.3 pts); count and cost changes are in % ($158 → $159 = +1%).

## Caveats where they affect a decision

Put each caveat next to the number it affects, not in a general disclaimer:
- **Qualification and opportunity rates** leave out leads too new to have converted.
- **Closed-Won Rate** leaves out deals still open.
- **Attribution** shares credit; it does not prove marketing caused the sale.
- **Scenario results** are estimates from stated assumptions, not forecasts.

## Guide template

Use only the sections a control needs. A filter needs two sentences; the scenario planner needs all five.

- **What it means:** one sentence.
- **How it works:** calculation or interaction, in plain words.
- **How to read it:** what higher, lower or a change means.
- **Compared with:** period, benchmark or baseline.
- **Note:** exclusions, assumptions, limits.

## Review before every release

Before any report change ships (block B6 checks each row):
- [ ] A Marketing Manager can understand it without knowing DAX or SQL.
- [ ] They can say where the number comes from.
- [ ] They know why it may differ from another page.
- [ ] They know whether higher or lower is better.
- [ ] They know what changes when they use the control.
- [ ] The comparison period and benchmark are explicit.
- [ ] Assumptions and limits are visible.
- [ ] The text matches the published report.
