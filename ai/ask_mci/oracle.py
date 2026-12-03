"""The independent SQL figures in docs/stage2/recon/expected_sql.csv, used as the test oracle."""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
REPO = PACKAGE_DIR.parents[1]
REPO_CSV = REPO / "docs" / "stage2" / "recon" / "expected_sql.csv"
# The Vercel deploy folder (deploy/build_vercel.py) ships the same file beside the package: <root>/data/.
BUNDLED_CSV = PACKAGE_DIR.parent / "data" / "expected_sql.csv"


def default_csv() -> Path:
    """ASK_MCI_FIXTURE_CSV if set, else the repository copy, else the copy bundled in the deploy folder."""
    override = os.environ.get("ASK_MCI_FIXTURE_CSV")
    if override:
        return Path(override)
    return REPO_CSV if REPO_CSV.exists() else BUNDLED_CSV


EXPECTED_CSV = default_csv()

# Recon tolerances (recon/CHECKS.md): counts exact, money $1, rates and ratios 0.05.
TOLERANCE = {"count": 0.0, "usd": 1.0, "pct": 0.05, "ratio": 0.05, "credit": 0.05, "blank": 0.0}


@dataclass(frozen=True)
class Check:
    check_id: str
    metric: str
    value: float | None
    unit: str
    tolerance: float


def load_oracle(path: Path = EXPECTED_CSV) -> dict[str, Check]:
    out: dict[str, Check] = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            raw = row["value"].strip()
            out[row["check_id"]] = Check(
                check_id=row["check_id"],
                metric=row["metric"],
                value=float(raw) if raw else None,
                unit=row["unit"],
                tolerance=float(row["tolerance"] or 0),
            )
    return out


def slug(name: str) -> str:
    """Slice key used in check ids: 'Trade Shows & Events' -> 'Trade_Shows_Events'."""
    return name.replace(" & ", "_").replace(" ", "_")
