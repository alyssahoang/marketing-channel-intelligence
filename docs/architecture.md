# Architecture

![Architecture overview](images/architecture.png)

The overview above is drawn in Excalidraw; edit [images/architecture.excalidraw](images/architecture.excalidraw) at excalidraw.com and export a PNG over the file beside it. [images/architecture_email.png](images/architecture_email.png) is the short executive version.

Below are seven views of the same system, each answering one question. Table-level detail: [data_model.md](data_model.md).

## 1. Context: what connects to what

```mermaid
flowchart LR
    subgraph Laptop["Developer laptop (repo)"]
        GEN["generate_sources.py<br/>seeded synthetic data"]
        LOAD["crm_api.py load<br/>secret key"]
    end

    subgraph Sources["Source systems"]
        ADS["Google Ads + LinkedIn Ads<br/>CSV exports"]
        ELQ["Eloqua<br/>paged JSON"]
        ERP["SAP ERP<br/>Excel extract"]
        REF["Reference data<br/>FX, taxonomy, mappings"]
        CRM[("Supabase Postgres<br/>Salesforce-shaped CRM")]
    end

    subgraph Fabric["Microsoft Fabric workspace: MCI-Portfolio"]
        FILES["lh_mci / Files<br/>bronze drops, code, config"]
        NB["Python notebooks<br/>01_bronze → 04_validate"]
        TABLES[("lh_mci / Tables / dbo<br/>51 Delta tables")]
        RECON["Independent SQL reconciliation<br/>36 checks · DuckDB + T-SQL"]
        SM["Semantic model<br/>Import from gold<br/>(Direct Lake next)"]
    end

    RPT["Power BI report<br/>Overview Performance<br/>Channel & Campaign Analysis<br/>Investment Projection"]
    AI["Insights Assistant (next)<br/>Claude Haiku 5.5<br/>guided questions"]
    USERS(["Marketing leaders<br/>Analytics team"])

    GEN --> ADS & ELQ & ERP & REF
    GEN --> LOAD -- "REST upsert" --> CRM
    ADS & ELQ & ERP & REF -- "file upload" --> FILES
    CRM -- "REST API pull<br/>publishable key, read-only" --> NB
    FILES --> NB --> TABLES --> SM --> RPT --> USERS
    TABLES --> RECON -. "same checks as DAX" .-> SM
    SM -. "read-only DAX" .-> AI -.-> USERS
```

Five sources arrive as files, the way most marketing and ERP exports do. The CRM arrives through an API, the way Salesforce is integrated in practice.

The semantic model runs in **Import mode**: it connects to the `lh_mci` lakehouse SQL analytics endpoint (`Sql.Database`) and imports the gold tables on each refresh. It uses neither Direct Lake nor DirectQuery. Since 3 Dec the reader (`fnReadCsv`) holds only the Fabric source: the Power BI Service checks every source in the M code, and a local folder there would demand a gateway. The local gold CSVs match the Fabric gold tables table for table; see [Reading the local files](#reading-the-local-files). Direct Lake follows once the two facts the model builds in Power Query (attributed revenue by billing line, qualified-lead credit) move into the gold notebook.

## 2. Data flow: what each layer holds

```mermaid
flowchart LR
    subgraph Bronze["Bronze: as delivered"]
        B1["20 bronze_* tables<br/>all text, snake_case,<br/>_source_system, _file_name, _ingested_at"]
        B2["ctl_api_pull_log<br/>one row per CRM object per run"]
    end
    subgraph Silver["Silver: conformed"]
        S1["10 silver_* tables<br/>typed, USD, one channel taxonomy"]
        S2["map_identity · xref_account<br/>cross-system keys"]
        S3["5 exceptions_* tables<br/>about 2,270 unmatched records, kept"]
    end
    subgraph Gold["Gold: star schema"]
        G1["5 dim_* tables"]
        G2["6 fact_* tables<br/>incl. fact_attribution<br/>(opportunity × campaign × model)"]
    end
    subgraph Quality["Quality"]
        Q1["dq_results · dq_row_counts<br/>28 gates + info checks"]
        Q2["Independent SQL reconciliation<br/>36 checks, 230 rows<br/>expected_sql.csv"]
    end
    B1 & B2 --> S1 & S2 & S3
    S1 & S2 --> G1 & G2
    B1 & S1 & S2 & S3 & G1 & G2 --> Q1
    G1 & G2 --> Q2
```

| Layer | Rule | Why |
|---|---|---|
| Bronze | Change nothing but column names; add lineage | Replay any later rule without re-extracting |
| Silver | Type, convert, resolve identities; route failures to `exceptions_*` | Joins five systems with no shared key, without losing rows |
| Gold | One grain per fact; dimensions filter facts one way | What the Power BI engine and DAX are built for |
| Gold aggregate (B5j) | `agg_campaign_day`: per-lead and per-deal cohort logic for the Page 2 rates computed once, campaign × day, in `gold()` | The Service capacity's query memory limit; the rates become sums over 18k rows |
| Quality gates | Fail the run on any failed gate; info checks report without stopping | Bad data stops before the report |
| Reconciliation | Restate every published figure in SQL from the written definitions, never from the model; compare the model's DAX with it | A wrong measure fails a check before a reader sees it |

The reconciliation's expected figures are in [stage2/recon/expected_sql.csv](stage2/recon/expected_sql.csv). It runs on DuckDB over the gold CSVs and as T-SQL on the `lh_mci` SQL endpoint; on 3 Dec both sides returned the same 230 rows. The DAX side runs the same checks against the model before publishing.

## 3. The CRM API pull

```mermaid
sequenceDiagram
    autonumber
    participant NB as 01_bronze notebook
    participant LH as lh_mci bronze tables
    participant API as Supabase REST API (PostgREST)
    participant DB as Postgres CRM

    NB->>LH: newest SystemModstamp per object (incremental run)
    LH-->>NB: watermark, e.g. 2026-11-30T23:00Z
    loop each object: Account, Campaign, Opportunity, Lead, Contact, CampaignMember
        loop pages of 1,000
            NB->>API: GET /rest/v1/sf_lead?SystemModstamp=gt.{watermark}<br/>&order=SystemModstamp.asc,Id.asc&limit=1000&offset=n
            API->>DB: SELECT under row-level security (read-only role)
            DB-->>API: rows
            API-->>NB: JSON page
            Note over NB,API: 429 / 5xx: wait (Retry-After or 2^n s), retry<br/>4xx: stop, report
        end
    end
    NB->>LH: merge on Id (newest wins), write bronze_sfdc_* + ctl_api_pull_log
```

Measured: a full pull is 48 calls for 44,539 records. After 5 deals changed, an incremental pull was 6 calls for 5 records. A rollback or a delete moves no timestamp forward, so those need a full refresh (`full_refresh = True`).

## 4. Runtime: one codebase, two places to run

```mermaid
flowchart TB
    CODE["src/medallion.py<br/>bronze() · silver() · gold() · validate()"]
    subgraph Local["Laptop: python src/medallion.py [--crm-api]"]
        LL["LocalLake<br/>reads data/sources/<br/>writes data/lakehouse/*.csv"]
    end
    subgraph InFabric["Fabric Python notebook"]
        FL["FabricLake<br/>reads /lakehouse/default/Files<br/>writes Delta to abfss://…/Tables/dbo"]
    end
    CODE --> LL
    CODE --> FL
```

The transforms never touch storage directly; an adapter does. The whole pipeline, all 28 gates and the info checks included, runs on a laptop in about 15 seconds before anything is deployed. In Fabric the notebooks are thin wrappers that load the same file from `Files/code/`.

| Repo path | Deployed to |
|---|---|
| `src/medallion.py`, `src/crm_api.py` | `lh_mci/Files/code/` |
| `data/sources/<system>/` | `lh_mci/Files/bronze/<system>/<load_date>/` |
| `data/truth/ground_truth.json` | `lh_mci/Files/truth/` |
| `fabric/notebooks/0*.ipynb` | Workspace notebooks, default lakehouse `lh_mci` |
| `sql/crm_schema.sql` | Supabase SQL editor (once) |
| `marketing-channel-intelligence-pbip/` | Semantic model and report, published to the workspace (after the source switch) |
| `ai/ask_mci/` | Insights Assistant web app; it queries the published model, so it needs an https host to reach other readers |

## 5. Security: where each secret lives

```mermaid
flowchart LR
    subgraph Laptop["Laptop"]
        ENV[".env (git-ignored)<br/>URL · publishable key · secret key"]
    end
    subgraph Fabric["Fabric"]
        CFG["Files/config/crm_api.json<br/>URL · publishable key only"]
        KV["Azure Key Vault<br/>(production option)"]
    end
    subgraph Supabase["Supabase"]
        RLS["Row-level security<br/>anon: SELECT only<br/>service_role: INSERT, UPDATE, no DELETE"]
    end
    ENV -- "secret key: load, simulate" --> RLS
    CFG -- "publishable key: read" --> RLS
    KV -. "notebookutils.credentials.getSecret" .-> RLS
```

- The secret key never leaves the laptop and never enters the repo.
- Fabric holds only the read-only key; a write attempted with it returns HTTP 401.
- The database enforces the limits, so a mistake in pipeline code cannot change the CRM.
- The Insights Assistant reads its Anthropic API key from the environment only, never from a file. It queries the model with the signed-in user's Azure token, held in memory and never logged; a read-only service principal replaces it later.

## 6. Run order and control

```mermaid
flowchart LR
    A["01_bronze<br/>files + CRM API"] --> B["02_silver"] --> C["03_gold"] --> D{"04_validate<br/>any of 28 gates FAIL?"}
    D -- no --> M["Sync the SQL endpoint<br/>(refreshMetadata)"] --> E["Refresh semantic model"]
    D -- yes --> F["Stop: run fails,<br/>report keeps last good data"]
    E -. "after a model change" .-> R{"SQL reconciliation<br/>and assistant accuracy gate"}
    R -- pass --> P["Publish report<br/>and Insights Assistant"]
```

Today the notebooks run in order as Fabric jobs (about 7 minutes in the 3 Dec run). The SQL endpoint lags new Delta commits until its metadata is refreshed, so the model refresh comes after that call. A change to the model must pass the SQL reconciliation and the assistant's accuracy gate before release. The next step is a Fabric Data Pipeline that chains the notebooks and refreshes the semantic model only when validation passes.

## 7. The Insights Assistant: one question

```mermaid
sequenceDiagram
    autonumber
    participant U as Reader
    participant APP as Insights Assistant app (ai/ask_mci)
    participant C as Claude Haiku 5.5
    participant PBI as Published semantic model

    U->>APP: Ask button on a report page (URL carries page, Year, Compare, filters)
    APP-->>U: 4–6 guided questions for that page
    U->>APP: picks a question
    APP->>C: question + view + cached glossary and rules
    C->>APP: get_metric(metric, period, compare, slice_by, filters), every argument an enum
    APP->>APP: validate the call, fill a fixed read-only DAX template
    APP->>PBI: executeQueries (REST)
    PBI-->>APP: rows
    APP->>C: result rows
    C-->>APP: number, one plain sentence, one next step, filter context
    APP-->>U: answer + 2–3 follow-up questions
```

Claude never writes DAX: it chooses arguments for one strict tool, and the app owns every query. The guided questions double as the release test: before each release they are checked against the reconciliation's `expected_sql.csv`. The offline gate passes on fixture data; the live executor runs once the model is published. A question costs about $0.001.

## Reading the local files

The published model reads only Fabric. To run the report on the local gold CSVs (`data/lakehouse/`) without a Fabric workspace, open **Transform data > Advanced editor** on `fnReadCsv`, replace its body with this reader, set the `DataFolder` parameter to your `data/lakehouse/` folder, and refresh:

```
(FileName as text) as table =>
let
    Files = Folder.Files(DataFolder),
    #"Picked the file" = Files{[Name = FileName]}[Content],
    #"Parsed the CSV" = Csv.Document(#"Picked the file", [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    #"Promoted headers" = Table.PromoteHeaders(#"Parsed the CSV", [PromoteAllScalars = true])
in
    #"Promoted headers"
```

The rest of the model is unchanged: every staging query types the columns itself. Keep this local reader out of a model you publish, or the Service will ask for a gateway.
