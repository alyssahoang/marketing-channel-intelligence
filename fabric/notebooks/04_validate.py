# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {"name": "jupyter", "jupyter_kernel_name": "python3.11"},
# META   "dependencies": {"lakehouse": {"default_lakehouse_name": "lh_mci"}}
# META }

# PARAMETERS CELL ********************

load_date = "2026-12-02"  # folder under Files/bronze/<source>/ to ingest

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

# Validate: data-quality gates written to dq_results; the pipeline fails if any gate fails
import os

b = lake.read_prefix("bronze_", "ctl_")  # ctl_api_pull_log: how the CRM arrived
s = lake.read_prefix("silver_", "map_", "xref_", "exceptions_")
g = lake.read_prefix("dim_", "fact_", "agg_")  # agg_campaign_day: row-count and sum gates (B5j)
truth_path = f"{base}/Files/truth/ground_truth.json"
truth = json.load(open(truth_path)) if os.path.exists(truth_path) else None
v = M.validate(b, s, g, truth)
for name, df in v.items():
    lake.write(name, df)
dq = v["dq_results"]
display(dq)
failed = dq[dq.status == "FAIL"]
if len(failed):
    raise RuntimeError(f"{len(failed)} data-quality gate(s) failed: {list(failed.check_name)}")
