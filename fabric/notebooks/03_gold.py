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

# Gold: star schema and multi-touch attribution for the semantic model
s = lake.read_prefix("silver_", "map_", "xref_", "exceptions_")
g = M.gold(s)
# Channel groups are the report's Online / Offline / Partner; older groups mean Files/code holds a stale medallion.py
groups = set(g["dim_channel"].channel_group)
if not groups <= {"Online", "Offline", "Partner", "Unattributed"}:
    raise RuntimeError(f"dim_channel carries old channel groups {sorted(groups)}: upload the current medallion.py")
# agg_campaign_day (B5j): Page 2 campaign and channel rates precomputed; its absence also means a stale medallion.py
if "agg_campaign_day" not in g:
    raise RuntimeError("gold has no agg_campaign_day: upload the current medallion.py")
for name, df in g.items():
    lake.write(name, df)
    print(f"{name:<40}{len(df):>8,} rows")
