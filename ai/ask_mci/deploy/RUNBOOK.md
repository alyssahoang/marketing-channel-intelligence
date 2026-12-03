# Insights Assistant hosting: runbook (Vercel chosen; Azure kept as the alternative)

The Insights Assistant runs on Azure App Service (Linux, Python 3.14) so readers of the published report can click **Ask**. This runbook covers the one-time setup, the deploy order after the report is published (block B7), costs, teardown and what to do if the app is down.

Nothing here has been deployed yet. `deploy_azure.ps1` creates every resource; it holds no secrets and reads the API key from the shell's environment at run time.

## Vercel instead (owner's decision, 3 Dec)

The assistant is hosted on **Vercel's free Hobby plan**, project `mci-ask`, production address `https://mci-ask.vercel.app`. The Azure route below stays as the alternative; nothing was created in Azure.

| Step | Where |
|---|---|
| Add `ANTHROPIC_API_KEY` | Project → **Settings** → **Environment Variables**, for **Production** and **Preview**, marked Sensitive |
| Redeploy | `python ai/ask_mci/deploy/build_vercel.py`, then `npx vercel deploy` in `ai/ask_mci/vercel/`; or **Deployments** → **⋯** → **Redeploy** |
| Promote to production | **Deployments** → the preview's **⋯** → **Promote to Production**, or `npx vercel promote <preview URL>` |
| `Ask Base URL` after B7 | `"https://mci-ask.vercel.app"` (no trailing slash; `/k/<code>` with an access code), then republish |
| Teardown | **Settings** → **General** → **Delete Project**, or `npx vercel project delete mci-ask` |

Full steps, limits, Power BI with a service principal and checks: `ai/ask_mci/vercel/README.md`. On Vercel the visitor limits and daily caps hold per function instance only; **the hard cost cap is the spend limit on the Anthropic demo workspace**.

## What gets created

| Resource | Name | Notes |
|---|---|---|
| Resource group | `mci-ask-<suffix>-rg` | Tags `project=mci-ask`, `purpose=demo`. Deleting it removes everything below |
| App Service plan | `mci-ask-<suffix>-plan` | Linux, B1 (1 core, 1.75 GB), Poland Central by default |
| Web app | `mci-ask-<suffix>` | `https://mci-ask-<suffix>.azurewebsites.net`, HTTPS only, TLS 1.2, FTPS off, Always On, health check on `/health`, system-assigned managed identity |

`<suffix>` is 2 to 12 lowercase letters or digits, for example `hp01`. The web app name must be unique across Azure; if `az webapp create` says the name is taken, pick another suffix.

## Hosting choice and cost

**Decision: App Service B1 on Linux, zip deploy, no container registry.** It is the simplest setup with no cold start, which matters when a reviewer clicks Ask once and judges the result.

| Option | Monthly cost | First click after idle | Moving parts |
|---|---|---|---|
| **App Service B1, Linux** (chosen) | $13.15 ($0.01802 an hour, Poland Central retail price, 3 Dec 2026). A three-week demo costs about $9 | Instant (Always On) | Plan + web app; zip deploy, the platform installs `requirements.txt` |
| App Service F1, Linux | $0 | 10 to 30 seconds after 20 idle minutes; 60 CPU minutes a day; no Always On, no health check | Same as B1 (`-Sku F1`) |
| Container Apps, consumption, scale to zero | Compute about $0 (inside the monthly free grant); a Basic container registry about $5; Log Analytics a few cents | 5 to 15 seconds from zero | Dockerfile, registry, environment, Log Analytics workspace |

Anthropic API cost is separate: about $0.001 a question (Claude Haiku 5.5, cached prompt). The app stops answering at $1.00 a day of estimated spend, so the worst case is about $30 a month; a realistic demo costs well under $1.

Billing stops when the resource group is deleted (see Teardown). The plan bills by the hour whether or not anyone visits.

## Prerequisites (owner)

1. **Tools.** PowerShell 7, the Azure CLI, and `az login --tenant 604bb414-82bb-499e-b1dd-cfa3bafd3a5c` (the same tenant as the Fabric workspace). The script checks the tenant and stops on a mismatch.
2. **Subscription.** `Azure subscription 1`. `Microsoft.Web` is not registered yet; the script registers it (takes a minute, once). If plan creation fails with a quota message, rerun with `-Location westeurope`, or request B1 quota for Linux in Poland Central under Subscriptions > Usage + quotas.
3. **Anthropic API key with a spend limit.** In the Anthropic Console:
   - create a workspace for the demo (for example `mci-ask-demo`) and set a **monthly spend limit** on it (Settings > Workspaces > the workspace > Limits; $5 is plenty);
   - create an API key inside that workspace, used only by this app;
   - optionally lower the organisation's monthly limit too (Settings > Limits).

   The app's own $1 daily cap is an estimate from token counts; the Console limit is the hard stop if the estimate is ever wrong.
4. **Optional access code.** Pick 8 to 64 letters, digits or hyphens, keep it out of every file, and set `ASK_MCI_ACCESS_CODE` in the shell before deploying with `-UseAccessCode`. See "Access code" below for what it does and does not protect.

## Power BI access (for live answers)

Without these steps the hosted app answers from the saved copy of the report data (`docs/stage2/recon/expected_sql.csv`) and the page says: "Answers use a saved copy of the report data. Campaign questions and revenue credit by model need the published report." That is a working demo; the steps below make the answers live.

The hosted app cannot use your `az login`. It signs in as its own **managed identity** (`ASK_MCI_PBI_AUTH=identity`, through `azure-identity` `DefaultAzureCredential`, scope `https://analysis.windows.net/powerbi/api/.default`). No secret is involved.

1. **Group for the identity.** In Entra ID, create a security group (for example `mci-ask-readers`) and add the web app's managed identity as a member (search for `mci-ask-<suffix>`; the deploy script prints its object id).
2. **Tenant settings** (Fabric admin portal > Tenant settings; you need the Fabric administrator role, which a personal tenant's owner has):
   - Developer settings: **Service principals can call Fabric public APIs** (older name: "Allow service principals to use Power BI APIs"): Enabled, for the `mci-ask-readers` group.
   - Integration settings: **Semantic Model Execute Queries REST API** (older name: "Dataset Execute Queries REST API"): Enabled.
   - Changes can take up to 15 minutes to apply.
3. **Workspace access.** Open the workspace ` MCI-Portfolio` (the name starts with a space) > Manage access > add `mci-ask-<suffix>` as **Viewer**, then on the semantic model grant it **Build** (Manage permissions > Add > Build). executeQueries needs Read and Build on the model. Contributor or Member also works, because both include Build, but grant more than the app needs.
4. **Notes on executeQueries.**
   - It is a REST call; it does not need the XMLA endpoint. XMLA read only matters for tools that connect over XMLA (DAX Studio, SSMS), and needs a Fabric or Premium capacity.
   - Service principals cannot query a model in My workspace, or a model with row-level security. The model must sit in ` MCI-Portfolio`; it has no RLS.
   - Limits: 120 queries a minute per identity, 100,000 rows or 1,000,000 values per query. The assistant's templates return a few rows.
5. **Turn it on.** Find the ids in the semantic model's URL in the Power BI service: `/groups/<workspace id>/datasets/<dataset id>`. Redeploy with:

   ```powershell
   ./ai/ask_mci/deploy/deploy_azure.ps1 -Suffix hp01 -Executor powerbi -WorkspaceId <workspace id> -DatasetId <dataset id>
   ```

   At start-up the app runs a one-row query (`EVALUATE ROW("ok", 1)`). If it fails, the app falls back to the saved data and retries Power BI every 10 minutes. `https://<app>/health` shows `"executor": "powerbi", "saved_data": false` when live. If it still says `"saved_data": true`, run `az webapp log tail` and look for `Power BI probe failed`: HTTP 401 means the tenant setting or group, 403 or 404 means workspace access or Build.

**Alternative: a service principal with a secret.** Register an app in Entra ID, add it to the same group and workspace, and set `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` and `AZURE_CLIENT_SECRET` as app settings (`DefaultAzureCredential` reads them before the managed identity). Set the secret from the shell, as the script does for the API key, never from a file. The managed identity is simpler and has no secret to rotate.

## Deploy order after B7

1. **Publish** the report (B7) to ` MCI-Portfolio`. Note the workspace and dataset ids from the semantic model's URL.
2. **Deploy.** In a PowerShell 7 shell at the repo root:

   ```powershell
   az login --tenant 604bb414-82bb-499e-b1dd-cfa3bafd3a5c
   $env:ANTHROPIC_API_KEY = '<the demo workspace key>'     # this shell only
   # optional: $env:ASK_MCI_ACCESS_CODE = '<letters-digits-hyphens>'
   ./ai/ask_mci/deploy/deploy_azure.ps1 -Suffix hp01 -DryRun           # read the commands first
   ./ai/ask_mci/deploy/deploy_azure.ps1 -Suffix hp01                   # saved data
   # or, once Power BI access is set up:
   ./ai/ask_mci/deploy/deploy_azure.ps1 -Suffix hp01 -Executor powerbi -WorkspaceId <id> -DatasetId <id>
   # add -UseAccessCode to either if you set the access code
   ```

   The first deploy takes 5 to 10 minutes (the platform installs the packages). Reruns are safe and update settings and code in place.
3. **Smoke test.** The script ends with `curl https://mci-ask-hp01.azurewebsites.net/health` and stops if it gets no `"status": "ok"`. Then, in a browser:
   - open `https://mci-ask-hp01.azurewebsites.net/?page=channel&year=2026&compare=YoY&filters=model%3ALinear` (add `/k/<code>` before `/?` if you use an access code);
   - check the tags under the title read Channel & Campaign Analysis · 2026 · YoY · Linear attribution, and the banner says which data answers;
   - ask one guided question (about $0.001) and check the answer has a headline, a next step and the filter context.
4. **Point the report at the app.** Change the `Ask Base URL` measure (folder `04 Header\Ask`) from `"http://127.0.0.1:8765"` to `"https://mci-ask-hp01.azurewebsites.net"`, or `"https://mci-ask-hp01.azurewebsites.net/k/<code>"` with an access code. No trailing slash: the page measures add `/?page=...`. The measure is created by `docs/stage2/tools/b5_model.py` (line 31); change it there or in Desktop, save, and republish.
5. **Retest the Ask button** in the published report, on each of the three pages: it opens a new tab on the https address, the tags match the page's year, compare, attribution and filters, and one question gets an answer. Try one view with a region filter.

## Configuration (app settings)

The deploy script sets these. Change one with `az webapp config appsettings set --name mci-ask-<suffix> --resource-group mci-ask-<suffix>-rg --settings KEY=value` (the app restarts).

| Setting | Value set by the script | Meaning |
|---|---|---|
| `ASK_MCI_HOSTED` | `true` | Binds `0.0.0.0:$PORT`, turns on the limits, the fallback, the start-up probe and HSTS |
| `WEBSITES_PORT` | `8000` | The port App Service forwards to; the app listens on `PORT`, else 8000 |
| `ASK_MCI_EXECUTOR` | `fixture` or `powerbi` | Where answers come from |
| `ASK_MCI_FALLBACK` | `fixture` | If Power BI fails, answer from the saved data and show the banner. `none` makes it fail instead |
| `ASK_MCI_PBI_AUTH` | `identity` | Managed identity or service principal; `az` is for local runs |
| `ASK_MCI_DATASET_ID`, `ASK_MCI_WORKSPACE_ID` | from the parameters | The published semantic model |
| `ASK_MCI_RATE_PER_IP_HOUR` | `20` | Questions per visitor (IP address) per rolling hour |
| `ASK_MCI_DAILY_QUESTIONS` | `300` | Questions per UTC day, all visitors |
| `ASK_MCI_DAILY_SPEND_USD` | `1.00` | Estimated Anthropic spend per UTC day; past it the app stops answering until midnight UTC |
| `ASK_MCI_MAX_QUESTION_CHARS` | default `500` | Longest question accepted |
| `ASK_MCI_MAX_TOKENS` | default `8000` | Hard cap on output tokens per model call (thinking included) |
| `ASK_MCI_MAX_QUESTION_TOKENS` | default `60000` | Hard cap on all tokens for one question across its model calls (a question uses about 15,000); at most 4 model calls per question |
| `ASK_MCI_LOG_DIR` | `/home/LogFiles/ask_mci` | Question log and daily usage files; `/home` survives restarts |
| `ANTHROPIC_API_KEY` | from the shell | Secret; set in its own call with output suppressed |
| `ASK_MCI_ACCESS_CODE` | from the shell, with `-UseAccessCode` | Secret; without the switch the script removes it |

Visitors see plain messages when a limit is reached, for example: "You have asked 20 questions in the last hour, the limit for one visitor. Please try again in about 12 minutes." and "The assistant has used today's budget and is paused until midnight UTC (about 5 hours from now). The report itself still works."

## Access code

With `ASK_MCI_ACCESS_CODE` set, the page opens only from `https://<app>/k/<code>/?page=...` (or `?code=<code>`); any other visit gets a short page asking the reader to use the report's Ask button. The first visit sets an HttpOnly, Secure, SameSite=Strict cookie, so questions work without the code in every request. `/health` stays open.

The code keeps out people who find the bare address; it is not a password. Anyone who can open the published report can read it in the button's URL, and it sits in the `Ask Base URL` measure, which lives in the PBIP files in git: if the repository is public, so is the code. The daily caps are the real cost control. The `Referrer-Policy: no-referrer` header stops the code leaking to other sites.

## Monitoring

- Live log: `az webapp log tail --name mci-ask-<suffix> --resource-group mci-ask-<suffix>-rg`. Each answer logs a line such as `spend today (UTC 2026-12-10): est. $0.0123 of $1.00 cap; 12 of 300 questions`. Visitor IPs are never logged.
- Daily usage file: `/home/LogFiles/ask_mci/usage-<date>.json`; question log: `/home/LogFiles/ask_mci/questions.jsonl` (question, view, tool calls, tokens, cost; no keys, no IPs). Browse them in Kudu (`https://mci-ask-<suffix>.scm.azurewebsites.net` > Debug console) or download with `az webapp log download`.
- Actual spend: Anthropic Console > Usage, filtered to the demo workspace.

## If it is down

**What to say** (by email or in a demo): "The assistant runs as a small separate service and is paused right now. Every figure is in the report itself, and I can run the assistant live from my laptop and walk you through it." Locally it is `python ai/ask_mci/app.py` on http://127.0.0.1:8765.

**Checks, in order.**

1. `curl https://mci-ask-<suffix>.azurewebsites.net/health`. No answer: `az webapp restart --name mci-ask-<suffix> --resource-group mci-ask-<suffix>-rg`, wait 2 minutes, try again.
2. `az webapp log tail ...`. `ModuleNotFoundError: anthropic` means the build did not run: check `SCM_DO_BUILD_DURING_DEPLOYMENT=true` and rerun the script.
3. Visitors see the budget or daily-limit message: the caps worked. Raise `ASK_MCI_DAILY_SPEND_USD` or `ASK_MCI_DAILY_QUESTIONS` if the traffic is real, or wait for midnight UTC.
4. Visitors see "The assistant cannot answer right now": the log shows the Anthropic error behind it. A rejected key means it was revoked or the workspace hit its Console spend limit; set a new key with the script.
5. Answers say saved data when you expected live: see "Power BI access", step 5.
6. The Azure portal shows the app as Stopped or the plan as gone: rerun the script (same suffix); it recreates what is missing.

## Teardown

```powershell
./ai/ask_mci/deploy/deploy_azure.ps1 -Suffix hp01 -Teardown     # asks you to type the resource group name
az group exists --name mci-ask-hp01-rg                           # false = deleted, billing stopped
```

Then:

1. set the `Ask Base URL` measure back to `"http://127.0.0.1:8765"` (or hide the Ask button) and republish;
2. delete or disable the demo API key in the Anthropic Console;
3. remove `mci-ask-<suffix>` from the ` MCI-Portfolio` workspace and the `mci-ask-readers` group if they are still listed (the managed identity is deleted with the app).

## Security notes

- Secrets live only in App Service app settings (encrypted at rest) and in the deploying shell's environment. The script masks them in its output and suppresses az output for those calls. They are passed to `az` on the command line, visible to other processes on the deploying machine for a moment.
- HTTPS only at the platform, plus HSTS from the app, and a redirect for any request that arrives over plain HTTP.
- Headers on every response: Content-Security-Policy (same-origin only; framing by this site only, for `/demo`, which may also frame the Fabric report), `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`. The `Server` header names no Python version.
- Errors: visitors get a plain sentence; stack traces and API error details go to the server log only.
- Claude never writes DAX: one strict tool with enum arguments fills fixed read-only templates, and the identity has Viewer and Build only.
- The package excludes tests, logs, the venv and `ask_mci.local.json`; the script stops if any of them slips in.
