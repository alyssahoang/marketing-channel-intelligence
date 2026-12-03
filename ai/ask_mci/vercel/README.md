# Insights Assistant on Vercel (Hobby, free)

The assistant runs as one Python function on Vercel's free Hobby plan, in Frankfurt (`fra1`). The page, the questions, the Top 3 highlights and `/health` are the local app's own code; nothing in Azure is needed. The Azure route (`../deploy/deploy_azure.ps1`, `../deploy/RUNBOOK.md`) stays as the alternative.

| Item | Value |
|---|---|
| Project | `mci-ask` (team `alyssahoangs-projects`, Hobby) |
| Production address | `https://mci-ask.vercel.app` (public) |
| Preview addresses | `https://mci-<hash>-alyssahoangs-projects.vercel.app`, one per deploy, behind Vercel sign-in |
| Function | `api/index.py`, Python 3.14, 60 s limit, region `fra1` |
| Data | `data/expected_sql.csv` (the saved report data); live Power BI later, see below |
| Secrets | `ANTHROPIC_API_KEY` only, set in the dashboard. No key is in any file here |

## What is in this folder

| File | Role |
|---|---|
| `api/index.py` | The entry. Vercel's Python runtime serves its `handler` class (a `BaseHTTPRequestHandler`, the app's own `Handler`) |
| `vercel.json` | Every path rewritten to `/api/index`; `maxDuration` 60; region `fra1`; `ask_mci/` and `data/` bundled |
| `requirements.txt` | `anthropic` only. The web page, the saved-data executor and the Power BI client-secret token use the standard library |
| `.python-version` | 3.14, the version the tests run on |
| `.vercelignore` | Keeps out venvs, `__pycache__`, logs, tests, Markdown, local config and `.env` files |
| `ask_mci/`, `data/` | **Generated** by `../deploy/build_vercel.py` (gitignored): the package's runtime modules and `expected_sql.csv` |
| `.vercel/` | The CLI's link to the `mci-ask` project (ids only; gitignored) |

## Add the API key (owner, once)

1. Open https://vercel.com/alyssahoangs-projects/mci-ask/settings/environment-variables (Project **mci-ask** → **Settings** → **Environment Variables**).
2. **Key** `ANTHROPIC_API_KEY`; **Value** the key from the dedicated demo workspace in the Anthropic Console; **Environments** tick **Production** and **Preview** (leave Development off); turn on **Sensitive**; **Save**.
3. Redeploy (next section). A variable reaches only deployments built after it was saved.

The app reads the key from the environment through the Anthropic SDK. It never prints, logs or stores it, and `/health` reports only `"model_key_set": true` or `false`.

Optional, same screen: `ASK_MCI_ACCESS_CODE` (Sensitive; 8 to 64 letters, digits or hyphens) turns on the access code; leave it unset to keep the page open. `ASK_MCI_DAILY_SPEND_USD`, `ASK_MCI_DAILY_QUESTIONS` and `ASK_MCI_RATE_PER_IP_HOUR` change the limits.

## Redeploy

```powershell
ai/ask_mci/.venv/Scripts/python ai/ask_mci/deploy/build_vercel.py   # refresh ask_mci/ and data/ from the source
cd ai/ask_mci/vercel
npx vercel project inspect --non-interactive                         # must say Name: mci-ask
npx vercel deploy --non-interactive                                  # a preview; prints its URL
```

Without code changes (for example after adding the key), the dashboard does the same: **Deployments** → the latest deployment's **⋯** menu → **Redeploy**.

## Check a preview

Preview addresses ask for a Vercel sign-in (Standard Deployment Protection). In a browser signed in as the owner, open `<preview URL>/health` and `<preview URL>/?page=channel`. From the shell:

```powershell
cd ai/ask_mci/vercel
npx vercel curl /health --deployment <preview URL>
```

`vercel curl` uses a **Protection Bypass for Automation** secret on the project (it created one on 3 Dec). Revoke it under **Settings** → **Deployment Protection** → **Protection Bypass for Automation** when it is no longer needed.

## Promote to production

Only after a preview answers a question correctly:

- dashboard: **Deployments** → the preview's **⋯** menu → **Promote to Production**; or
- shell, from this folder: `npx vercel promote <preview URL>` (or `npx vercel deploy --prod` to build and promote in one step).

`https://mci-ask.vercel.app` then serves that deployment. Production is public under Standard Protection, which is what report readers need.

## Point the report at it (after B7)

Set the `Ask Base URL` measure (folder `04 Header\Ask`) to `"https://mci-ask.vercel.app"`, no trailing slash: the page measures add `/?page=...`. With an access code: `"https://mci-ask.vercel.app/k/<code>"`. The measure comes from `docs/stage2/tools/b5_model.py` (line 31); change it there or in Desktop, save and republish. Then click **Ask** on each of the three pages of the published report and ask one question.

## Limits and cost

- **Vercel**: Hobby has no billing. If the free allowance ran out, Vercel would pause the project rather than charge.
- **Anthropic**: about $0.001 a question. The app's caps (20 questions per visitor per hour, 300 a day, $1.00 estimated a day) are kept **per function instance**, in memory and in `/tmp`, and reset when Vercel recycles the instance; several instances can run at once. **The hard cost cap is the monthly spend limit on the Anthropic demo workspace** (Anthropic Console → Settings → Workspaces → the workspace → Limits).
- Each answer logs a line such as `spend today (UTC 2026-12-10): est. $0.0123 of $1.00 cap` to the function log (**Logs** tab, or `npx vercel logs <deployment URL>`). The question log lives in `/tmp/ask_mci` and is lost with the instance. No IP address is logged.

## Live Power BI later (after B7)

Vercel has no managed identity, so the app signs in as a **service principal with a client secret** (`ASK_MCI_PBI_AUTH=client_secret`, the Vercel default). Register an app in Entra ID, create a client secret, add the app to the `mci-ask-readers` group and the ` MCI-Portfolio` workspace (Viewer, plus Build on the semantic model), and enable the two tenant settings in `../deploy/RUNBOOK.md` ("Power BI access"). Then add, for Production and Preview: `ASK_MCI_EXECUTOR=powerbi`, `ASK_MCI_WORKSPACE_ID`, `ASK_MCI_DATASET_ID`, `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, and `AZURE_CLIENT_SECRET` (Sensitive), and redeploy. If Power BI refuses, the app answers from the saved data and the page banner says so; `/health` shows `"saved_data": false` once live.

## Local checks

`npx vercel dev` fails in CLI 68.4 with `DEV_BUILDER_RESULT_HAS_MAXDURATION` (a CLI bug: the cloud build accepts the same `maxDuration`). Test the entry offline instead: `ai/ask_mci/.venv/Scripts/python -m pytest -q ai/ask_mci/tests/test_vercel.py` loads `api/index.py`, serves its `handler` class on loopback and builds this folder into a scratch copy that runs on its own.

## Teardown

1. Delete the project: **Settings** → **General** → **Delete Project** (type `mci-ask`), or `npx vercel project delete mci-ask`. Its addresses stop answering at once. To stop it for a while instead: `npx vercel project pause mci-ask` (and `resume`).
2. Disable or delete the demo key in the Anthropic Console.
3. Set `Ask Base URL` back to `"http://127.0.0.1:8765"` (or hide the Ask button) and republish.
4. Remove the service principal from the workspace and group, and delete its secret, if one was made.
