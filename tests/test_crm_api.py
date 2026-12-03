"""The CRM REST client: paging, retries, incremental filter, type handling, and the bronze merge."""

import pandas as pd
import pytest

import crm_api
import medallion as M


def test_fetch_reads_every_page_in_stable_order(api):
    api.seed("sf_lead", 2_500)
    client = crm_api.RestClient(api.url, "test-key")
    rows = client.fetch("sf_lead", page_size=1_000)
    assert [r["Id"] for r in rows] == sorted(api.tables["sf_lead"])
    assert client.calls == 3  # 1,000 + 1,000 + 500
    assert all(q["order"] == "SystemModstamp.asc,Id.asc" for _, _, q in api.requests)


def test_fetch_stops_on_an_exact_page_boundary(api):
    api.seed("sf_lead", 2_000)
    client = crm_api.RestClient(api.url, "test-key")
    assert len(client.fetch("sf_lead", page_size=1_000)) == 2_000
    assert client.calls == 3  # the third, empty page proves there is nothing left


def test_incremental_fetch_asks_only_for_newer_rows(api):
    api.seed("sf_opportunity", 10)
    api.tables["sf_opportunity"]["id00003"]["SystemModstamp"] = "2026-12-02T10:00:00+00:00"
    rows = crm_api.RestClient(api.url, "test-key").fetch("sf_opportunity", since="2026-11-30T23:00:00+00:00")
    assert [r["Id"] for r in rows] == ["id00003"]


@pytest.mark.parametrize("status", [429, 503])
def test_throttling_and_server_errors_are_retried(api, status):
    api.seed("sf_account", 3)
    api.fail_next = [status, status]
    client = crm_api.RestClient(api.url, "test-key")
    assert len(client.fetch("sf_account")) == 3
    assert client.calls == 3  # two failures, then success


@pytest.mark.parametrize("status", [400, 401, 403])
def test_client_errors_fail_at_once(api, status):
    api.fail_next = [status]
    client = crm_api.RestClient(api.url, "test-key")
    with pytest.raises(RuntimeError, match=f"HTTP {status}"):
        client.fetch("sf_account")
    assert client.calls == 1  # retrying a bad request cannot succeed


def test_retries_give_up_after_the_limit(api):
    api.fail_next = [503] * 5
    client = crm_api.RestClient(api.url, "test-key", max_retries=3)
    with pytest.raises(RuntimeError, match="HTTP 503"):
        client.fetch("sf_account")
    assert client.calls == 3


def test_api_json_becomes_the_same_text_shape_as_the_csv_export():
    df = crm_api.to_text_frame(
        [
            {"Id": "a", "Qualified_Date__c": None, "IsWon": True, "Amount": 1250.5},
            {"Id": "b", "Qualified_Date__c": "2026-06-14", "IsWon": False, "Amount": None},
        ]
    )
    assert df.Qualified_Date__c.tolist() == ["", "2026-06-14"]  # JSON null must not become the text "nan"
    assert df.IsWon.tolist() == ["true", "false"]
    assert df.Amount.tolist() == ["1250.5", ""]


def test_csv_rows_are_typed_for_postgres(tmp_path):
    p = tmp_path / "Account.csv"
    p.write_text("Id,NumberOfEmployees,Amount,IsWon,Region__c\nA1,847.0,1250.50,TRUE,\n", encoding="utf-8")
    (row,) = crm_api._csv_rows(p)
    assert row == {"Id": "A1", "NumberOfEmployees": 847, "Amount": 1250.5, "IsWon": True, "Region__c": None}
    assert isinstance(row["NumberOfEmployees"], int)  # Postgres rejects "847.0" for an integer column


class _MemoryLake:
    """Just enough of a lake for the bronze CRM merge: remembers what was written."""

    def __init__(self):
        self.tables = {}

    def read_existing(self, name):
        return self.tables.get(name)


def test_bronze_incremental_pull_merges_changes_by_id(api):
    for table in crm_api.OBJECTS.values():
        api.seed(table, 5, StageName="Qualification")
    lake, client = _MemoryLake(), crm_api.RestClient(api.url, "test-key")

    first = M._bronze_crm_from_api(lake, client, incremental=True, at="t1")
    lake.tables.update(first)
    assert set(first["ctl_api_pull_log"]["mode"]) == {"full"}

    client.patch("sf_opportunity", "id00002", {"StageName": "Closed Won"})
    second = M._bronze_crm_from_api(lake, client, incremental=True, at="t2")
    log = second["ctl_api_pull_log"].set_index("object")
    assert set(log["mode"]) == {"incremental"}
    assert log.loc["Opportunity", "rows_fetched"] == 1
    assert log.drop(index="Opportunity")["rows_fetched"].sum() == 0

    opp = second["bronze_sfdc_opportunity"].set_index("id")
    assert len(opp) == 5  # merged, not appended
    assert opp.loc["id00002", "stage_name"] == "Closed Won"
    assert opp.loc["id00001", "stage_name"] == "Qualification"


def test_full_refresh_ignores_the_watermark(api):
    for table in crm_api.OBJECTS.values():
        api.seed(table, 2)
    lake = _MemoryLake()
    lake.tables["bronze_sfdc_account"] = pd.DataFrame({"id": ["old"], "system_modstamp": ["2026-12-31T00:00:00+00:00"]})
    out = M._bronze_crm_from_api(lake, crm_api.RestClient(api.url, "test-key"), incremental=False, at="t")
    assert sorted(out["bronze_sfdc_account"].id) == ["id00000", "id00001"]  # rebuilt from the source only
