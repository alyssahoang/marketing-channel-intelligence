# Insights Assistant (code name Ask MCI)

A small web app (local, or hosted on Vercel's free Hobby plan; Azure App Service is the alternative) that answers guided business questions about the Marketing Channel Intelligence report. Claude Haiku 5.5 reads the question, calls **one** read-only tool, `get_metric`, and writes a short answer: the number, what it means, one suggested next step, and 2–3 follow-up questions. Every answer states its filter context (period, comparison, attribution model, slice, filters), the attribution caveat (contribution, not cause) and the synthetic-data note.

Claude never writes DAX. `get_metric` takes enum arguments only (metric, period, compare, slice, filters); the app validates them and fills a fixed, read-only DAX template (`dax.py`) that reads the report's own measures.

The **Top 3 highlights for this view** load when the page opens: the three most decision-relevant facts for the reader's page, year, comparison, attribution model and filters, shown as three small cards and cached per view for 24 hours (see "Top 3 highlights" below). Since B8u the assistant also **explains** the report: how a metric is worked out, how to read a chart, what a figure such as 7.3x ROI means, from the owner-approved KPI dictionary and report guide (see "Explain answers and the page" below).

## Run it

```bash
python -m venv ai/ask_mci/.venv
ai/ask_mci/.venv/Scripts/python -m pip install -r ai/ask_mci/requirements.txt
# ANTHROPIC_API_KEY must be set in the environment; the app never reads it from a file
ai/ask_mci/.venv/Scripts/python ai/ask_mci/app.py
# open http://127.0.0.1:8765/?page=overview
```

| Command | What it does | Cost |
|---|---|---|
| `python ai/ask_mci/app.py` | Local web UI on 127.0.0.1:8765 | about $0.001 a question |
| open `http://127.0.0.1:8765/demo` | The live report beside the assistant in one page (see "Report + assistant page") | as `/`: the highlights, cached per view |
| `python -m pytest ai/ask_mci/tests` | Offline unit tests: tool schema, DAX templates (2,704 request combinations), fixture executor, URL parsing, answer checks, the tool loop with a fake client, hosting (limits, caps, health, headers, access code, fallback, Power BI identity token), slices by month, segment and country, the highlights schema, checker, cards and route, the Vercel entry and deploy folder, a read-only file system, the client-secret token, the qualified-lead labels, and (B8u) the explain schema and checker, the knowledge text, the highlights cache, question visibility and labels, the bar chart, the numbers table and steps, the badge, the bundled `knowledge.md`, and the `/demo` page (route, frame headers, compact mode, picker URLs, no cost in replies, the built Vercel folder) | free |
| `python ai/ask_mci/smoke_test.py` | Three live questions, one per page, on the offline data | about $0.005 |
| `python ai/ask_mci/eval_gate.py` | Accuracy gate: every guided question, checked against `docs/stage2/recon/expected_sql.csv`; writes `eval_results.md` | about $0.01 |
| `python ai/ask_mci/eval_gate.py --only HL.1,HL.2,HL.3 --tag b8w_highlights` | The Top 3 highlights, one per page; writes `eval_results_b8w_highlights.md` and leaves the full gate record alone | about $0.008 |
| `python ai/ask_mci/eval_gate.py --only E.1,E.2,E.3,E.4,E.5,HL.1,HL.2,HL.3,P2.1,P2.3,P2.3t,P3.1 --tag b8u` | The B8u set: the five explain questions, the highlights and four figure questions; writes `eval_results_b8u.md` | about $0.02 |
| `.venv/Scripts/python ai/ask_mci/deploy/build_knowledge.py` (the repo's main venv: needs openpyxl) | Rebuilds `knowledge.md` from `docs/kpi_dictionary.xlsx`, `docs/report_guide.md` and `docs/reporting_language_standard.md`. Rerun after any change to them; a test fails while it is older than its sources | free |
| `python ai/ask_mci/eval_gate.py --rescore [--tag <tag>]` | Re-checks the last run's saved answers after a checker change | free |
| `python ai/ask_mci/eval_gate.py --executor powerbi` | The same gate against the published model (after B7) | about $0.01 |
| `python ai/ask_mci/deploy/build_vercel.py`, then `npx vercel deploy` in `ai/ask_mci/vercel/` | Builds the self-contained Vercel folder and deploys a preview of project `mci-ask`. Read `vercel/README.md` first | free (Hobby) |
| `ai/ask_mci/deploy/deploy_azure.ps1 -Suffix <tag>` | Deploys to Azure App Service (`-DryRun` prints the commands, `-Teardown` deletes it). Read `deploy/RUNBOOK.md` first | about $13 a month (B1) |

## The URL contract (for the B5 "Ask" button)

The report's Ask button opens the assistant with the view the reader is looking at:

```
http://127.0.0.1:8765/?page=channel&year=2026&compare=QoQ&filters=model%3AFirst%20Touch%3Bregion%3AEurope
```

| Parameter | Values | Default |
|---|---|---|
| `page` | `overview`, `channel`, `projection` (or `1`, `2`, `3`) | `overview` |
| `year` | `2024`, `2025`, `2026` | `2026` |
| `compare` | `YoY`, `QoQ`, `MoM` | `YoY` |
| `filters` | URL-encoded `key:value` pairs joined by `;` | none |

Filter keys: `model` (Linear, First Touch, Last Touch; default Linear), `region` (Americas, Europe, Asia, Others), `segment` (Life Sciences, Diagnostics), `group` (Online, Offline, Partner), `channel` (one of the eight channels). Matching ignores case; `and` works for `&` in channel names. Unknown keys and invalid values are dropped and shown as a warning on the page; the assistant still opens. A double-encoded `filters` value is decoded once more.

The page opens with that page's question chips. Each question is sent with the view, so "Why is CPQL up?" on a Europe, QoQ view reads Europe, QoQ figures.

### A DAX measure for the button's web URL

One measure per page (change the `page=` literal), bound to the button's **Action > Web URL** with conditional formatting (fx):

```dax
Ask URL Channel =
VAR _year    = SELECTEDVALUE ( 'Year'[Year], 2026 )
VAR _compare = SELECTEDVALUE ( 'Compare'[Compare], "YoY" )
VAR _model   = SELECTEDVALUE ( 'Dim_Attribution Model'[Attribution Model], "Linear" )
VAR _region  = IF ( ISFILTERED ( 'Dim_Campaign'[Campaign Region] ) && HASONEVALUE ( 'Dim_Campaign'[Campaign Region] ),
                    ";region:" & VALUES ( 'Dim_Campaign'[Campaign Region] ) )
VAR _segment = IF ( ISFILTERED ( 'Dim_Campaign'[Business Segment] ) && HASONEVALUE ( 'Dim_Campaign'[Business Segment] ),
                    ";segment:" & VALUES ( 'Dim_Campaign'[Business Segment] ) )
VAR _group   = IF ( ISFILTERED ( 'Dim_Channel'[Channel Group] ) && HASONEVALUE ( 'Dim_Channel'[Channel Group] ),
                    ";group:" & VALUES ( 'Dim_Channel'[Channel Group] ) )
VAR _channel = IF ( ISFILTERED ( 'Dim_Channel'[Channel] ) && HASONEVALUE ( 'Dim_Channel'[Channel] ),
                    ";channel:" & VALUES ( 'Dim_Channel'[Channel] ) )
RETURN
    "http://127.0.0.1:8765/?page=channel&year=" & _year & "&compare=" & _compare
        & "&filters=" & ENCODEURL ( "model:" & _model & _region & _segment & _group & _channel )
```

The report builds these URLs from one measure, `Ask Base URL` (`http://127.0.0.1:8765` locally). Readers of the published report need the hosted https address there: `https://mci-ask.vercel.app`, or `https://mci-ask.vercel.app/k/<access code>` when an access code is set (on Azure, `https://mci-ask-<suffix>.azurewebsites.net`). `vercel/README.md` has the steps after B7.

## Executors

| Executor | Data | Status |
|---|---|---|
| `FixtureExecutor` (default) | `docs/stage2/recon/expected_sql.csv`, the SQL oracle the report was reconciled against. Covers YTD 2026 and 2025, QoQ and MoM 2026 totals, channel, channel-group, region and segment slices, the attribution heatmap and the Page 3 scenario (derived with the model's own formula). | Tested |
| `PowerBIRestExecutor` | The published model through the Power BI `executeQueries` REST API. Gets a token at run time, holds it in memory only, never prints or stores it: locally `az account get-access-token` (`ASK_MCI_PBI_AUTH=az`); on Azure the app's managed identity or a service principal through `azure-identity` `DefaultAzureCredential`, scope `https://analysis.windows.net/powerbi/api/.default` (`identity`); on Vercel a service principal's client-credentials grant with `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` and `AZURE_CLIENT_SECRET` from the environment, standard library only (`client_secret`). | **Untested** against a live model: waits for B7. Token paths unit-tested with fakes |
| `FallbackExecutor` | Power BI first; on any executor error (no access yet, token refused, network) the saved data answers and the page banner says so. Retries Power BI after 10 minutes. Hosted default (`ASK_MCI_FALLBACK=fixture`); off locally, so the accuracy gate never scores saved data as live | Tested |

Offline the fixture answers `NOT_AVAILABLE_OFFLINE` for views the oracle lacks (campaigns, revenue by channel and model, combined filters, and every slice by month, business segment or customer country); Claude tells the reader instead of guessing.

## Slices

`slice_by` takes `none`, `channel`, `channel_group`, `region` (campaign region), `campaign`, and since B8w:

| Slice | Model column | Metrics | Template |
|---|---|---|---|
| `month` | `Dim_Date[Month Start]` | every single period metric | The CY and PP measures clear every `Dim_Date` filter, so this template reads the base measure (`[CPQL]`, `[Leads]`, ...) per month inside a fixed `DATESBETWEEN` window and shifts each month with `DATEADD` for the comparison. YoY: every month of the year with data (Jan–Nov in 2026, Jan–Dec before), each vs the same month LY (none in 2024). QoQ: Jul–Sep, each vs the month a quarter earlier. MoM: Nov vs Oct. The app computes the change |
| `segment` | `Dim_Campaign[Business Segment]` | every single period metric | CY / PP measures, as the other slices. The campaign's segment, the column the report's segment filter uses |
| `country` | `Dim_Account[Country]` | leads, qualified leads, qualification rate, pipeline value, opportunities, closed-won and its rate, QL-to-Opportunity Rate, attributed pipeline and revenue, qualified-lead credit | `Fact_Spend` has no account key: spend is booked by campaign, so spend, CPL, CPQL, Pipeline per $ and ROI have no country split and the tool refuses them with that reason |

None of the three takes `overview_cards`, a share, a cohort metric or the scenario. A test checks every template for every measure, read-only words and determinism.

## Top 3 highlights (B8w)

The button posts `{"mode": "highlights", "view": ...}`; the request text is fixed on the server. Claude reads the figures through several `get_metric` calls in one turn and answers with its own strict schema (`highlights.py`): three items, each with `metric`, `value`, `change` (signed, empty when the result has no comparison), `baseline` (named: vs LY, vs all channels, vs the YTD actual), `direction` (good, bad or neutral for that metric) and one plain `sentence`, plus the filter context and caveats. Structured outputs take no `maxItems`, so the prompt asks for three and the app keeps the first three.

Page focus: Overview reads the five cards and the channel groups; Channel reads efficiency by channel, the Page 2 cards and campaigns; Investment Projection reads the best and weakest Pipeline per $ channels, one illustrative 10-point move from the weakest to the best (which also returns the planner's starting point) and the spend the planner starts from. The prompt asks for the three most decision-relevant facts, not the three largest numbers, at most one per metric, every number from a tool result and no arithmetic beyond rounding, in figures or in words.

The page shows three cards: the value large, the change in teal #0E8AA0 when good and orange #F2660A when bad (grey when neutral), the baseline beside it, the sentence below. The colour follows the direction the checker reads from the figures (the change's sign and the metric's direction: CPL and CPQL better when lower, Marketing Spend neutral, all else better when higher), so a wrong label never paints a bad change teal. `/api/ask` still returns `data` and `error` only.

The accuracy gate runs the highlights as HL.1–HL.3 and checks: three items, at most one per metric, every number traced to that turn's tool results at the precision written, no ratios worked out in words, the direction right for each metric, a named baseline for every change, the filter context, and (with `--executor powerbi`) the tool results against the oracle.

## Explain answers and the page (B8u)

**Explain mode.** `knowledge.md` (about 8,400 tokens, generated) holds each KPI's meaning, calculation in words, how to read it and where it sits, how to read each page's visuals, and the conventions of the reporting language standard. No DAX, no values beyond the documented examples. It sits in the cached system block after the rules (`prompts.SYSTEM_TEXT`), so a definition costs about $0.0001 a question in cache reads. The answer schema gained `kind` (`answer` or `explain`), `key_figure` and an `explain` object: `what_it_means`, `how_worked_out`, `how_to_read`, `where_in_report` and an optional `todays_figure`, filled only from a `get_metric` call. The gate's `check_explain` (`answer_check.py`) requires the four sections, a direction and a page, and traces every number to the knowledge text or a tool result (today's figure to a tool result only). The five questions sit in the topic "How to read the report" (`guided.EXPLAIN_QUESTIONS`, E.1–E.5).

**Short answers.** The page shows the key figure large with a headline of at most 12 words, then one line, then the details. The prompt keeps the figure out of the headline and leaves out a comparison that doesn't exist (no "(no LY channel change available)").

**From the tool results, not the model's text** (`answer_view.py`): a ranked bar chart for each sliced result (at most two, best first; cheapest first when lower is better; the bars the answer names in navy), the "Show the numbers" fold-out (metric, slice, period, value, change) and the steps taken ("Read CPQL, by channel (...)"; "Tried ..., by month: not in the saved data"). While a question runs, the page cycles through four plain stages.

**Highlights cache** (`hl_cache.py`). Keyed by page, year, compare, attribution model, filters and executor; in memory plus `<log folder>/highlights_cache/<key>.json` (Vercel: `/tmp/ask_mci`), 24 hours. A cached view costs nothing and counts against no limit; Refresh sends `"refresh": true` and replaces the entry. Failed answers are not stored.

**Questions.** Each guided question may carry a short `label`; the page shows it and sends the full text. With the saved data (fixture, or a fallback to it) the page hides the questions it can't answer (campaigns, revenue credit by model, month, country); with `powerbi` it shows them. The page lists "How has cost per qualified lead changed?"; the gate keeps "Why is cost per qualified lead up?" as the typed premise test P2.3t.

**Data badge.** A small "Saved data" badge in the header, with the full note on hover; "Live report data" on the live model. `/health` adds `"knowledge": true` when `knowledge.md` loaded.

## Report + assistant page (`/demo`)

A Power BI report can't host an outside web app on its canvas, so the assistant's site hosts the report instead. `GET /demo` shows the Publish to web report on the left (62% of the width, full screen allowed) and the assistant on the right (38%), under a slim navy header; under 1100 px wide the two stack, report first. The header of `/` links to it ("Report + assistant", carrying the view).

- **The assistant panel** is an iframe of `/?compact=1&<view>`: the same page with no big header and tighter spacing, so topics, highlights, answers and explain mode are the same code. `compact` changes the layout only; `parse_view` ignores it.
- **Page picker.** The report frame is cross-origin, so the assistant can't read its filters. A picker above the panel (Overview, Channel & Campaign, Investment Projection; Year, Compare and Attribution, default 2026, YoY, Linear) reloads the panel with a URL-contract query (`url_contract.build_query`, the inverse of `parse_view`; no new parameters) and keeps it in the address bar. `/demo?<contract query>` opens on that view.
- **Cost.** `/demo` itself calls no API. The framed page loads the highlights as `/` does, from the same per-view cache; a picker change waits 400 ms, so a quick run of changes loads one view.
- **Headers.** `/demo` sends `frame-src https://app.fabric.microsoft.com https://app.powerbi.com 'self'`; every page sends `frame-ancestors 'self'` and `X-Frame-Options: SAMEORIGIN`. With an access code, open `/k/<code>/demo`; its cookie then opens the framed page.

## Configuration

Environment variables (or `ai/ask_mci/ask_mci.local.json`, gitignored, which refuses any key that looks like a secret):

| Variable | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Environment only; the SDK reads it |
| `ASK_MCI_EXECUTOR` | `fixture` | `fixture` or `powerbi` |
| `ASK_MCI_DATASET_ID` | none | Semantic model id, for `powerbi` |
| `ASK_MCI_WORKSPACE_ID` | none | Workspace id (omit for My workspace) |
| `ASK_MCI_HOST`, `ASK_MCI_PORT` | `127.0.0.1`, `8765` | Web UI address |
| `ASK_MCI_MODEL` | `claude-haiku-5-5` | Claude model |
| `ASK_MCI_PLATFORM` | `local` | `vercel` (passed by `vercel/api/index.py`) makes the app hosted by default, logs to `/tmp/ask_mci` and uses `client_secret` for Power BI; `azure` and `local` change nothing |
| `ASK_MCI_HOSTED` | `false` (Vercel `true`) | `true` on Azure: binds `0.0.0.0` on `$PORT` (8000 if unset) and switches the defaults marked "hosted" below |
| `ASK_MCI_FALLBACK` | `none` (hosted `fixture`) | `fixture`: answer from the saved data if Power BI fails, with a banner |
| `ASK_MCI_PROBE` | `false` (hosted `true`) | One-row DAX query at start-up to confirm Power BI access |
| `ASK_MCI_PBI_AUTH` | `az` (hosted `identity`, Vercel `client_secret`) | How the Power BI executor gets its token |
| `ASK_MCI_GUARDRAILS` | `false` (hosted `true`) | The visitor limit and daily caps below |
| `ASK_MCI_RATE_PER_IP_HOUR` | `20` | Questions per visitor IP per rolling hour |
| `ASK_MCI_DAILY_QUESTIONS` | `300` | Questions per UTC day |
| `ASK_MCI_DAILY_SPEND_USD` | `1.00` | Estimated spend per UTC day; past it the app stops answering until midnight UTC |
| `ASK_MCI_MAX_QUESTION_CHARS` | `500` | Longest question accepted (always on) |
| `ASK_MCI_MAX_TOKENS` | `8000` | Hard cap on output tokens per model call (always on) |
| `ASK_MCI_MAX_QUESTION_TOKENS` | `60000` | Hard cap on all tokens of one question, across at most 4 model calls (always on) |
| `ASK_MCI_ACCESS_CODE` | none | Environment only. When set, the page opens only from `/k/<code>/` or `?code=<code>` and sets a cookie; `/health` stays open |
| `ASK_MCI_LOG_DIR` | `ai/ask_mci/logs` | Question log and daily usage files (Azure: `/home/LogFiles/ask_mci`; Vercel: `/tmp/ask_mci`, per instance). A folder that can't be written loses the log line, never the answer |
| `ASK_MCI_FIXTURE_CSV` | none | Saved report data for the fixture executor; default `docs/stage2/recon/expected_sql.csv`, else `data/expected_sql.csv` beside the package (the Vercel folder) |

## Cost and logs

The system prompt (glossary and answer rules) is cached, and the tool loop caches as it grows, so most input tokens are cache reads. A question takes 2 model calls and costs about $0.001. Each question writes one JSON line to `ai/ask_mci/logs/questions.jsonl` (gitignored): question, view, tool calls, tokens, estimated cost, latency and request ids. No keys or tokens are logged. The reply to the browser carries only the answer; cost and usage stay on the server. With the guardrails on, `usage-<UTC date>.json` in the same folder holds the day's question count and estimated spend (it survives restarts), and each answer logs the running daily spend to the console. Visitor IPs are kept in memory for the hourly limit only.

## Hosting (B8h)

`GET /health` returns `{"status": "ok", "executor": ..., "saved_data": ..., "model_key_set": ...}` for the platform's health check and the smoke test. Every response carries a Content-Security-Policy, `nosniff`, `X-Frame-Options: SAMEORIGIN` (with `frame-ancestors 'self'`: only this site's own `/demo` page may frame the assistant), `Referrer-Policy: no-referrer` and a Permissions-Policy; hosted responses add HSTS, and a request that reached the front end over plain HTTP is redirected to https. An unexpected error gives the visitor one plain sentence; the stack trace goes to the server log only. Limit and cap messages say what happened and when the assistant opens again. Deploy, Power BI access for the hosted identity, costs and teardown: `deploy/RUNBOOK.md`.

## Files

| File | Role |
|---|---|
| `metrics.py` | The metric catalogue: enum key to measure names, units, periods |
| `tool_schema.py` | The strict `get_metric` tool and its validation |
| `dax.py` | Fixed read-only DAX templates |
| `executors.py` | Fixture, Power BI REST and fallback executors |
| `results.py` | Tool result JSON with filter context and caveats |
| `prompts.py` | Cached system prompt and the answer JSON schema |
| `assistant.py` | The tool loop, cost and logging |
| `guided.py` | Question chips per page and topic; also the gate's test set, with the three highlight cases |
| `highlights.py` | Top 3 highlights: answer schema, page focus, checker, card data |
| `hl_cache.py` | Highlights cache per view, memory plus file, 24 hours |
| `answer_view.py` | Bar chart, numbers table and steps from the tool results |
| `knowledge.md`, `knowledge.py`, `deploy/build_knowledge.py` | Report knowledge for explain answers (generated; do not edit), its loader, its generator |
| `url_contract.py` | Parses the Ask button URL; `build_query` writes one (the `/demo` picker) |
| `app.py` | Web UI (standard library): routes (`/`, `/demo`, `/health`, `/api/ask`), compact mode, security headers, access code, local or hosted binding |
| `guardrails.py` | Visitor limit, daily question and spend caps, daily usage file |
| `deploy/build_vercel.py`, `vercel/` | Vercel deploy folder: entry `vercel/api/index.py`, `vercel.json`, `requirements.txt`, `vercel/README.md`; the build script copies the runtime modules and `expected_sql.csv` in |
| `deploy/deploy_azure.ps1`, `deploy/RUNBOOK.md` | Azure App Service deploy and teardown script (the alternative); runbook |
| `eval_gate.py`, `answer_check.py` | Accuracy gate |
| `smoke_test.py` | Three-question live check |
