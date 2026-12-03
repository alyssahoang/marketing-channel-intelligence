# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {"name": "jupyter", "jupyter_kernel_name": "python3.11"},
# META   "dependencies": {"lakehouse": {"default_lakehouse_name": "lh_mci"}}
# META }

# PARAMETERS CELL ********************

load_date = "2026-12-02"  # folder under Files/bronze/<source>/ to ingest
crm_source = "api"  # "api": pull Salesforce objects from the CRM REST API; "files": use the CSV export
full_refresh = False  # True re-reads every CRM record; False asks only for records changed since the last pull
key_vault_url = ""  # e.g. https://<vault>.vault.azure.net/ ; blank = read Files/config/crm_api.json

# CELL ********************

# Locate lh_mci: the default-lakehouse mount if the session has one, otherwise mount it explicitly
import importlib
import json
import os
import sys

lakehouse = "lh_mci"
nbu = notebookutils  # noqa: F821  (built into Fabric notebooks)
ws_id = nbu.runtime.context["currentWorkspaceId"]
lh_id = nbu.runtime.context.get("defaultLakehouseId") or nbu.lakehouse.get(lakehouse)["id"]
onelake = f"abfss://{ws_id}@onelake.dfs.fabric.microsoft.com/{lh_id}"  # IDs: display names can carry stray spaces
base = "/lakehouse/default"
if not os.path.exists(f"{base}/Files"):  # no default-lakehouse mount in this session: mount lh_mci ourselves
    nbu.fs.mount(onelake, "/mnt_mci")
    base = nbu.fs.getMountPath("/mnt_mci")
print("lakehouse at", base, "| Files/code:", sorted(os.listdir(f"{base}/Files/code")))
sys.path.insert(0, f"{base}/Files/code")
importlib.invalidate_caches()
import crm_api
import medallion as M

# Delta tables are written to OneLake directly; the local mount cannot commit Delta writes
lake = M.FabricLake(
    load_date,
    base=base,
    table_uri=f"{onelake}/Tables",
    storage_options={"bearer_token": nbu.credentials.getToken("storage"), "use_fabric_endpoint": "true"},
)
print("tables folder:", lake.tables)

# CELL ********************

# Connection settings. Only the read-only publishable key comes to Fabric; the secret key never leaves
# the loading machine. Prefer Azure Key Vault; the lakehouse file is the fallback for a trial workspace.
crm_client = None
if crm_source == "api":
    if key_vault_url:
        get = notebookutils.credentials.getSecret  # noqa: F821  (built into Fabric notebooks)
        url, key = get(key_vault_url, "supabase-url"), get(key_vault_url, "supabase-publishable-key")
    else:
        cfg = json.load(open(f"{base}/Files/config/crm_api.json"))
        url, key = cfg["SUPABASE_URL"], cfg["SUPABASE_PUBLISHABLE_KEY"]
    crm_client = crm_api.RestClient(url, key)

# CELL ********************

# Bronze: land all five sources as delivered, every column text, plus lineage columns
b = M.bronze(lake, crm_client, incremental=not full_refresh)
for name, df in b.items():
    lake.write(name, df)
    print(f"{name:<40}{len(df):>8,} rows")
if "ctl_api_pull_log" in b:
    display(b["ctl_api_pull_log"])  # noqa: F821
