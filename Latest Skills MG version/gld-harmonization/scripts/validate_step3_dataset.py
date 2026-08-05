#!/usr/bin/env python3
"""Narrow hard-stop semantic gate for a freshly harmonized Step 3 dataset."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def read_data(path: Path) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix == ".dta": return pd.read_stata(path, convert_categoricals=False)
    if suffix == ".csv": return pd.read_csv(path)
    if suffix == ".parquet": return pd.read_parquet(path)
    if suffix == ".feather": return pd.read_feather(path)
    raise ValueError(f"Unsupported harmonized format: {suffix}")


def numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").dropna()


def expected_industry(code: str) -> int | None:
    try: division = int(code[:2])
    except (TypeError, ValueError): return None
    for lower, upper, result in ((1,5,1),(10,14,2),(15,37,3),(40,41,4),(45,45,5),(50,55,6),(60,64,7),(65,74,8),(75,75,9),(80,99,10)):
        if lower <= division <= upper: return result
    return None


def expected_occupation(code: str) -> int | None:
    if not code: return None
    try: major = int(code[0])
    except (TypeError, ValueError): return None
    return 10 if major == 0 else major


def validate(frame: pd.DataFrame, schema: dict[str, Any]) -> list[str]:
    violations: list[str] = []
    for name, rule in schema.get("variables", {}).items():
        if name not in frame: continue
        series = frame[name]
        if rule.get("type") == "string" and rule.get("allowed_string_lengths"):
            present = series.astype("string").dropna()
            present = present[present.str.strip() != ""]
            bad = ~present.str.len().isin(rule["allowed_string_lengths"])
            if bad.any(): violations.append(f"{name}: nonmissing strings have disallowed lengths")
        if rule.get("type") == "numeric":
            values = numeric(series)
            bounds = rule.get("allowed_range") or rule.get("range")
            if bounds and not values.empty and ((values < bounds[0]) | (values > bounds[1])).any():
                violations.append(f"{name}: values outside allowed range {bounds}")
            allowed = rule.get("allowed_values")
            if allowed and not values.empty and (~values.isin(allowed)).any():
                violations.append(f"{name}: values outside allowed set")
    if {"industrycat_isic","industrycat10"} <= set(frame):
        for code, category in zip(frame["industrycat_isic"].astype("string"), frame["industrycat10"]):
            if pd.isna(code) or not str(code).strip() or pd.isna(category): continue
            expected = expected_industry(str(code))
            if expected is not None and int(category) != expected:
                violations.append("industrycat10 is inconsistent with industrycat_isic")
                break
    if {"occup_isco","occup"} <= set(frame):
        for code, category in zip(frame["occup_isco"].astype("string"), frame["occup"]):
            if pd.isna(code) or not str(code).strip() or pd.isna(category): continue
            expected = expected_occupation(str(code))
            if expected is not None and int(category) != expected:
                violations.append("occup is inconsistent with occup_isco")
                break
    for l_var, u_var in [
        ("firmsize_l", "firmsize_u"),
        ("firmsize_l_2", "firmsize_u_2"),
        ("firmsize_l_year", "firmsize_u_year"),
        ("firmsize_l_2_year", "firmsize_u_2_year"),
    ]:
        if {l_var, u_var} <= set(frame):
            l = pd.to_numeric(frame[l_var], errors="coerce")
            u = pd.to_numeric(frame[u_var], errors="coerce")
            both = l.notna() & u.notna()
            if (u[both] < l[both]).any():
                violations.append(f"{u_var} is less than {l_var} for some observations")
    return violations


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data",type=Path); parser.add_argument("--schema",type=Path,required=True); parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    try:
        violations=validate(read_data(args.data),load_json(args.schema))
        result={"schema_version":"gld-step3-semantic-gate-1.0","status":"failed" if violations else "passed","data":str(args.data.resolve()),"violations":violations}
        args.out.parent.mkdir(parents=True,exist_ok=True); args.out.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
        if violations: raise ValueError("; ".join(violations))
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print(f"STEP 3 SEMANTIC GATE FAILED: {exc}",file=sys.stderr); return 2
    print(f"STEP 3 SEMANTIC GATE PASSED: {args.data}"); return 0

if __name__ == "__main__": raise SystemExit(main())
