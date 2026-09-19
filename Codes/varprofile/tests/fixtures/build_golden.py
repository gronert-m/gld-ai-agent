#!/usr/bin/env python3
"""Rebuild the golden workbook pin for the engine-equivalence tests.

Run this on a machine WITH Stata, from anywhere:

    python3 build_golden.py

It assembles fixture survey A into a scratch folder, builds the
workbook with the STATA engine, copies it to golden/, and writes
golden/manifest.json. The manifest records a hash of the profiler
do/ and scripts/ trees and of the fixture datasets, plus the versions
that built the golden. The Stata-less equivalence test FAILS, not
skips, when the current trees no longer match the manifest, so a
profiler change cannot leave the golden silently pinning dead code.

Rebuild the golden whenever the profiler code or the fixtures change,
and commit the new golden and manifest together with that change.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
VARPROFILE = HERE.parents[1]
REPO_CODES = VARPROFILE.parent
PROFILER = REPO_CODES / "Summarized Data" / "gld_var_profile"
GOLDEN_DIR = HERE / "golden"

# The fixture-A survey name. The stub, and so the workbook name,
# follows from it: twinfix_2021_lfs_raw_harmonizer_workbook.xlsx.
SURVEY_NAME = "TWINFIX_2021_LFS"

sys.path.insert(0, str(VARPROFILE))


def tree_sha256(*roots: Path) -> str:
    """One hash over every file in the given trees, path and content.

    Byte-compiled caches are skipped: they change without a code
    change and would make the golden look stale for no reason.
    """
    digest = hashlib.sha256()
    for root in roots:
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            digest.update(str(path.relative_to(root.parent)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def profiler_tree_hash() -> str:
    return tree_sha256(PROFILER / "do", PROFILER / "scripts")


def fixtures_tree_hash() -> str:
    return tree_sha256(HERE / "dta")


def find_stata() -> str | None:
    """The same lookup order run_readiness.find_stata uses, without
    importing the readiness stack into a fixture script."""
    import os
    exe = os.environ.get("STATA_EXE")
    if exe:
        return exe if Path(exe).exists() else None
    mac = Path("/Applications/Stata/StataMP.app/Contents/MacOS/stata-mp")
    return str(mac) if mac.exists() else None


def stata_version_from_log(log_path: Path | None) -> str:
    if not log_path or not Path(log_path).is_file():
        return "unknown"
    text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    match = re.search(r"Stata\s+(\d+\.\d+)", text)
    return match.group(1) if match else "unknown"


def main() -> int:
    import openpyxl
    import pandas
    import pyreadstat

    import build_profiles as bp

    stata_exe = find_stata()
    if not stata_exe:
        print("Stata was not found. The golden must be built by the "
              "Stata engine; run this on a Stata machine.")
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        survey = tmp_path / SURVEY_NAME
        stata_dir = survey / "Data" / "Stata"
        stata_dir.mkdir(parents=True)
        for dta in sorted((HERE / "dta" / "A").glob("*.dta")):
            shutil.copy2(dta, stata_dir / dta.name)
        out_root = tmp_path / "out"
        result = bp.build(survey, out_root, stata_exe, engine="stata")
        if result["status"] != "built":
            print(f"Stata build failed: {result['status']}: "
                  f"{result['reason']}")
            return 1

        GOLDEN_DIR.mkdir(exist_ok=True)
        workbook = Path(result["workbook"])
        target = GOLDEN_DIR / workbook.name
        shutil.copy2(workbook, target)

        manifest = {
            "survey_name": SURVEY_NAME,
            "workbook": workbook.name,
            "built": date.today().isoformat(),
            "built_by_engine": "stata",
            "stata_version": stata_version_from_log(result["log"]),
            "python": sys.version.split()[0],
            "pandas": pandas.__version__,
            "openpyxl": openpyxl.__version__,
            "pyreadstat": pyreadstat.__version__,
            "profiler_tree_sha256": profiler_tree_hash(),
            "fixtures_tree_sha256": fixtures_tree_hash(),
        }
        (GOLDEN_DIR / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"Golden written: {target}")
        print(f"Manifest written: {GOLDEN_DIR / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
