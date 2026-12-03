# Business context: taxonomy aligned to Revvity's public 10-K

The segment, product and geography taxonomy follows Revvity's annual report on Form 10-K for fiscal 2025 (year ended 28 December 2025, filed 24 February 2026). The filing supplies **structure and rough proportions only**. Every account, campaign, lead, opportunity and invoice remains synthetic, and no figure in the data is Revvity's.

Source: [Revvity 10-K, FY2025](https://www.boardroomalpha.com/sec/rvty-10-k-2026-02-24-0000031791-26-000012) (Item 1 *Business*, Note 2 *Revenue*, Note 22 *Segment and Geographic Area Information*). Segment totals also appear in Revvity's [Q4 and full-year 2025 results release](https://ir.revvity.com/news/investor-news/news-details/2026/Revvity-Announces-Financial-Results-for-the-Fourth-Quarter-and-Full-Year-of-2025/default.aspx).

## What the 10-K says

| Topic | 10-K content |
|---|---|
| Segments | "We report our business in two segments: Life Sciences and Diagnostics." |
| Segment composition (Note 22) | Life Sciences = Life Sciences Solutions + Software; Diagnostics = Immunodiagnostics + Reproductive Health. |
| Life Sciences customers | Pharmaceutical, biotech and contract research organisations, plus academic and government institutions. |
| Diagnostics customers | Hospitals, medical labs, clinicians and medical research professionals; public health authorities named company-wide. |
| Life Sciences offer (Item 1) | Product headings: Reagents, Instruments, Software, Technology and Licensing. |
| Diagnostics offer (Item 1) | Product headings: Reproductive Health (prenatal and newborn screening), Immunodiagnostics. |
| FY2025 revenue by line (Note 2) | Life Sciences Solutions $1,195M · Software $236M · Immunodiagnostics $870M · Reproductive Health $555M · total $2,856M |
| FY2025 revenue by market (Note 2) | Americas $1,256M (44%) · Europe $825M (29%) · Asia $775M (27%) |
| Sales channels (Item 1, Note 2) | Mainly own specialised sales forces; distributors where there is no direct presence. E-commerce is not discussed. |

## How the synthetic model uses it

| Model element | Rule | 10-K basis |
|---|---|---|
| `business_segment` | Life Sciences, Diagnostics | Reportable segments |
| `business_line` | Life Sciences Solutions, Software, Immunodiagnostics, Reproductive Health | Note 2 revenue lines |
| `product_category` | Life Sciences Solutions split into Reagents & Consumables, Instruments, Services & Licensing; the other three lines map one to one | Item 1 product headings |
| Customer segment | Pharma & Biotech and Academic & Government Research buy Life Sciences; Hospitals & Clinical Labs and Public Health & Screening buy Diagnostics | Customers named per segment |
| Region | Americas, Europe, Asia | Note 2 geographic markets |
| Campaign product mix | Campaigns weighted 42 / 8 / 30 / 20 across the four lines | FY2025 revenue mix by line |
| Account mix by country | US and China the largest countries; Americas ~44%, Europe ~29%, Asia ~27% | Revenue by market and by customer location |
| Partner Referral channel | Kept: it stands for distributor and partner-sourced leads | Distributor use where no direct presence |

Category names describe **types** of product. No Revvity brand or product name (for example a specific assay platform, antibody brand or software suite) appears anywhere in the data or the report.

## Synthetic result versus the 10-K mix

The data reflects marketing-sourced deals over three years of history, not a company's full revenue, so the mix should look similar, not identical.

| Business line | 10-K FY2025 share | Synthetic billed revenue share |
|---|---|---|
| Life Sciences Solutions | 41.8% | 41.7% |
| Software | 8.3% | 8.1% |
| Immunodiagnostics | 30.5% | 22.9% |
| Reproductive Health | 19.4% | 27.3% |

| Region | 10-K FY2025 share | Synthetic account share |
|---|---|---|
| Americas | 44% | 44% |
| Europe | 29% | 28% |
| Asia | 27% | 28% |

Life Sciences Solutions and Software land close to the filing. Reproductive Health runs high and Immunodiagnostics low because the data counts marketing-sourced deals only, whose mix follows campaign targeting and deal size rather than total company revenue.

## What this alignment does not claim

- It does not describe Revvity's marketing channels, spend, funnel, conversion rates or attribution. The 10-K reports none of these.
- It does not represent Revvity's customers, campaigns or performance.
- Using the public taxonomy lets the dashboard speak the language of the business: segment, line, product and region.
