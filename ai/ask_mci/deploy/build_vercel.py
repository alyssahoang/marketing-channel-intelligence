"""Build the self-contained Vercel deploy folder for the Insights Assistant.

    ai/ask_mci/.venv/Scripts/python ai/ask_mci/deploy/build_vercel.py            # fills ai/ask_mci/vercel/
    ai/ask_mci/.venv/Scripts/python ai/ask_mci/deploy/build_vercel.py --out DIR  # a fresh copy elsewhere

The tracked files in ai/ask_mci/vercel/ (api/index.py, vercel.json, .vercelignore, requirements.txt,
.python-version, README.md) stay as they are. The script adds two generated folders, both gitignored:

    ask_mci/   the package's runtime modules and knowledge.md, the report knowledge the system prompt carries (no
               tests, eval gate, smoke test, logs, venv, deploy scripts or local config)
    data/      expected_sql.csv, the saved report data the fixture executor reads

Nothing else from the repository goes in: no other data, no keys. The script stops if a file that looks like a
secret or a local config slips into the folder.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]  # ai/ask_mci
REPO = PACKAGE.parents[1]
TEMPLATE = PACKAGE / "vercel"
SAVED_DATA = REPO / "docs" / "stage2" / "recon" / "expected_sql.csv"
TEMPLATE_FILES = ["api/index.py", "vercel.json", ".vercelignore", "requirements.txt", ".python-version", "README.md"]
# Runtime modules only. eval_gate.py and smoke_test.py call the API on purpose; they stay out.
LEAVE_OUT = {"eval_gate.py", "smoke_test.py"}
FORBIDDEN = {".env", "ask_mci.local.json", "questions.jsonl"}
# Data files the runtime reads beside its modules (B8u: the report knowledge in the system prompt).
RUNTIME_DATA = ["knowledge.md"]


def runtime_modules() -> list[Path]:
    return sorted(p for p in PACKAGE.glob("*.py") if p.name not in LEAVE_OUT)


def build(out: Path = TEMPLATE) -> list[Path]:
    """Write the deploy folder and return the files it holds (relative paths)."""
    out = out.resolve()
    if out != TEMPLATE.resolve():
        for rel in TEMPLATE_FILES:
            src = TEMPLATE / rel
            if src.exists():
                (out / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, out / rel)
    pkg, data = out / "ask_mci", out / "data"
    for folder in (pkg, data):
        if folder.exists():
            shutil.rmtree(folder)  # a stale module must never ship
        folder.mkdir(parents=True)
    for src in runtime_modules():
        shutil.copy2(src, pkg / src.name)
    for name in RUNTIME_DATA:
        if not (PACKAGE / name).exists():
            raise SystemExit(f"refusing to build: {name} is missing (run deploy/build_knowledge.py)")
        shutil.copy2(PACKAGE / name, pkg / name)
    shutil.copy2(SAVED_DATA, data / SAVED_DATA.name)
    for cache in [p for p in out.rglob("__pycache__") if p.is_dir()]:  # left by local test imports
        shutil.rmtree(cache)
    files = sorted(
        p.relative_to(out) for p in out.rglob("*") if p.is_file() and ".vercel" not in p.relative_to(out).parts
    )
    bad = [f for f in files if f.name in FORBIDDEN or f.name.startswith(".env")]
    if bad:
        raise SystemExit(f"refusing to build: {', '.join(map(str, bad))} must not be deployed")
    return files


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=TEMPLATE, help="deploy folder (default: ai/ask_mci/vercel)")
    args = ap.parse_args()
    files = build(args.out)
    print(f"Vercel deploy folder: {args.out.resolve()}")
    for f in files:
        print(f"  {f.as_posix()}")
    print(f"{len(files)} files. Next: cd into the folder and run npx vercel deploy (see its README.md).")


if __name__ == "__main__":
    sys.exit(main())
