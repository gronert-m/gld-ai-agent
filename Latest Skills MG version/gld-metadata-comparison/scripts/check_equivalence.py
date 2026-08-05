"""Cross-format equivalence check.

For each survey unit (e.g. one quarter) the same records may be stored as
CSV, SAV and DTA. This verifies they are truly the same on codes/shape/N.
Value labels are only carried by SAV/DTA, so equivalence is on the numeric
codes and structure, not on labels.
"""

from __future__ import annotations

import os
from collections import defaultdict
from typing import Optional

import numpy as np
import pandas as pd

from common import quarter_key
from read_data import load_dataframe

DATA_EXTS = (".dta", ".sav", ".csv")


def group_files(paths):
    """Group data files by their quarter key (fallback: filename stem)."""
    groups = defaultdict(list)
    for p in paths:
        key = quarter_key(os.path.basename(p)) or os.path.splitext(os.path.basename(p))[0]
        groups[key].append(p)
    return dict(sorted(groups.items()))


def _values_equal(a: pd.Series, b: pd.Series, tol: float) -> pd.Series:
    """Per-column equality between two columns from different formats.

    The comparison mode is decided ONCE per column (not per cell):
      * If every non-missing cell parses as a number on both sides, compare
        numerically within *tol* (NaN == NaN). This is the common, fast path.
      * Otherwise compare stripped strings, treating missing as equal.
    Whitespace-only CSV cells are already normalised to missing at load time.
    """
    a = a.reset_index(drop=True)
    b = b.reset_index(drop=True)
    a_na = (a.isna() | a.astype(str).str.strip().eq("")).to_numpy()
    b_na = (b.isna() | b.astype(str).str.strip().eq("")).to_numpy()

    an = pd.to_numeric(a, errors="coerce").to_numpy(dtype=float)
    bn = pd.to_numeric(b, errors="coerce").to_numpy(dtype=float)

    a_numeric_col = bool((~np.isnan(an) | a_na).all())
    b_numeric_col = bool((~np.isnan(bn) | b_na).all())

    if a_numeric_col and b_numeric_col:
        return pd.Series(np.isclose(an, bn, atol=tol, rtol=0, equal_nan=True))

    sa = a.astype(str).str.strip().to_numpy()
    sb = b.astype(str).str.strip().to_numpy()
    eq = (sa == sb) | (a_na & b_na)
    return pd.Series(eq)


def compare_pair(loaded_a, loaded_b, config) -> dict:
    eq_cfg = config.get("equivalence", {})
    tol = float(eq_cfg.get("float_tolerance", 1e-6))
    max_ex = int(eq_cfg.get("max_examples", 5))

    path_a, df_a, fmt_a = loaded_a
    path_b, df_b, fmt_b = loaded_b

    issues = []
    cols_a, cols_b = list(df_a.columns), list(df_b.columns)
    only_a = [c for c in cols_a if c not in cols_b]
    only_b = [c for c in cols_b if c not in cols_a]
    if only_a:
        issues.append({"type": "columns_only_in_" + fmt_a, "detail": only_a})
    if only_b:
        issues.append({"type": "columns_only_in_" + fmt_b, "detail": only_b})
    if cols_a != cols_b and not only_a and not only_b:
        issues.append({"type": "column_order_differs", "detail": None})

    if len(df_a) != len(df_b):
        issues.append({"type": "row_count_differs",
                       "detail": {fmt_a: len(df_a), fmt_b: len(df_b)}})

    common = [c for c in cols_a if c in cols_b]
    mismatch_cols = []
    if len(df_a) == len(df_b):
        a = df_a[common].reset_index(drop=True)
        b = df_b[common].reset_index(drop=True)
        for c in common:
            eq = _values_equal(a[c], b[c], tol)
            n_bad = int((~eq).sum())
            if n_bad:
                examples = []
                bad_idx = list(np.where(~eq.to_numpy())[0])[:max_ex]
                for i in bad_idx:
                    examples.append({"row": int(i),
                                     fmt_a: _cell(a[c].iloc[i]),
                                     fmt_b: _cell(b[c].iloc[i])})
                mismatch_cols.append({"variable": c, "n_mismatch": n_bad, "examples": examples})
    if mismatch_cols:
        issues.append({"type": "value_mismatch", "detail": mismatch_cols})

    return {
        "file_a": os.path.basename(path_a), "format_a": fmt_a,
        "file_b": os.path.basename(path_b), "format_b": fmt_b,
        "status": "PASS" if not issues else "FAIL",
        "issues": issues,
    }


def _cell(v):
    if pd.isna(v):
        return None
    return str(v)


def _load_for_equivalence(path, config, formatted=False):
    csv_cfg = config.get("csv", {})
    df, _, fmt = load_dataframe(
        path, csv_cfg.get("delimiter", ""), csv_cfg.get("decimal", "."),
        apply_value_formats=formatted, config=config)
    return path, df, fmt


def check_equivalence(paths, config) -> dict:
    """Compare formats on raw codes, retrying labelled values when needed."""
    groups = group_files(paths)
    results = {}
    for key, group in groups.items():
        group = sorted(group, key=lambda p: os.path.splitext(p)[1])
        raw = [_load_for_equivalence(path, config) for path in group]
        formatted_cache = {}
        pairs = []
        for i in range(len(raw)):
            for j in range(i + 1, len(raw)):
                result = compare_pair(raw[i], raw[j], config)
                result["representation"] = "raw_codes"
                if result["status"] == "FAIL" and (
                        raw[i][2] in ("dta", "sav")
                        or raw[j][2] in ("dta", "sav")):
                    alternatives = []
                    for index in (i, j):
                        if raw[index][2] in ("dta", "sav"):
                            if index not in formatted_cache:
                                formatted_cache[index] = _load_for_equivalence(
                                    raw[index][0], config, formatted=True)
                            alternatives.append(formatted_cache[index])
                        else:
                            alternatives.append(raw[index])
                    retry = compare_pair(alternatives[0], alternatives[1], config)
                    if retry["status"] == "PASS":
                        result = retry
                        result["representation"] = "formatted_labels"
                    else:
                        result["formatted_retry_issues"] = retry["issues"]
                pairs.append(result)
        status = "PASS" if all(pair["status"] == "PASS" for pair in pairs) else "FAIL"
        if len(group) < 2:
            status = "SINGLE"
        results[key] = {"files": [os.path.basename(path) for path in group],
                        "status": status, "pairs": pairs}
    return results


if __name__ == "__main__":
    import argparse
    import json
    from common import load_config

    ap = argparse.ArgumentParser(description="Cross-format equivalence check.")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--config", required=True)
    ap.add_argument("--out")
    args = ap.parse_args()

    cfg = load_config(args.config)
    res = check_equivalence(args.paths, cfg)
    text = json.dumps(res, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        print(text)



