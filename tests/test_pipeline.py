"""The whole pipeline on the seeded sources: gates, totals, and the star schema's integrity."""

import json

import pytest
from conftest import ROOT

import medallion as M


@pytest.fixture(scope="module")
def run(sources):
    lake = M.LocalLake(ROOT)
    b = M.bronze(lake)
    s = M.silver(b)
    g = M.gold(s)
    truth = json.loads((ROOT / "data" / "truth" / "ground_truth.json").read_text(encoding="utf-8"))
    v = M.validate(b, s, g, truth)
    return b, s, g, v


def test_every_quality_gate_passes(run):
    dq = run[3]["dq_results"]
    failed = dq[dq.status == "FAIL"]
    assert failed.empty, failed[["check_name", "expected", "actual"]].to_string()
    assert (dq.status == "PASS").sum() == 28  # 26 + the two agg_campaign_day gates (B5j)


def test_totals_match_the_committed_expected_totals(run):
    """Regression guard: any change to generator or transforms that moves a number must update this file."""
    expected = json.loads((ROOT / "data" / "expected_totals.json").read_text(encoding="utf-8"))
    actual = json.loads(json.dumps(M.gold_totals(run[2]), default=str))
    assert actual == expected


@pytest.mark.parametrize(
    "table, key",
    [
        ("dim_date", "date"),
        ("dim_channel", "channel"),
        ("dim_campaign", "campaign_id"),
        ("dim_account", "account_id"),
        ("dim_attribution_model", "attribution_model"),
    ],
)
def test_dimension_keys_are_unique_and_present(run, table, key):
    dim = run[2][table]
    assert dim[key].notna().all()
    assert dim[key].is_unique


@pytest.mark.parametrize(
    "fact, key, dim",
    [
        ("fact_spend", "campaign_id", "dim_campaign"),
        ("fact_lead", "source_campaign_id", "dim_campaign"),
        ("fact_opportunity", "source_campaign_id", "dim_campaign"),
        ("fact_attribution", "campaign_id", "dim_campaign"),
        ("fact_opportunity", "account_id", "dim_account"),
        ("fact_revenue", "account_id", "dim_account"),
    ],
)
def test_fact_keys_resolve_to_a_dimension(run, fact, key, dim):
    g = run[2]
    dim_key = {"dim_campaign": "campaign_id", "dim_account": "account_id"}[dim]
    keys = g[fact][key].dropna()
    orphans = set(keys) - set(g[dim][dim_key])
    assert not orphans, f"{len(orphans)} orphan keys, e.g. {sorted(orphans)[:3]}"


def test_attribution_credit_sums_to_one_per_opportunity_and_model(run):
    att = run[2]["fact_attribution"]
    sums = att.groupby(["opportunity_id", "attribution_model"]).weight.sum()
    assert ((sums - 1).abs() < 1e-9).all()


def test_unmatched_records_are_kept_not_dropped(run):
    s = run[1]
    exceptions = sum(len(df) for name, df in s.items() if name.startswith("exceptions_"))
    assert exceptions == 2_268  # 2,257 before sales-sourced deals; +11 billing lines with no opportunity reference
