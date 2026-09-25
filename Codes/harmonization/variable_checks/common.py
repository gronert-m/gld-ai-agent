"""Shared, value-safe helpers for variable-domain checks."""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Iterable

import numpy as np
import pandas as pd


class CheckError(ValueError):
    """A check request is invalid or cannot be measured safely."""


def column(frame: pd.DataFrame, name: Any, role: str) -> pd.Series:
    held = str(name or "").strip()
    if not held:
        raise CheckError(f"{role} must name a column")
    if held not in frame.columns:
        raise CheckError(f"{role} names missing column {held}")
    return frame[held]


def optional_column(frame: pd.DataFrame, name: Any) -> pd.Series | None:
    held = str(name or "").strip()
    if not held:
        return None
    if held not in frame.columns:
        raise CheckError(f"the check names missing column {held}")
    return frame[held]


def present(series: pd.Series) -> pd.Series:
    """The GLD runtime's ordinary nonmissing mask for numeric or text data."""
    mask = series.notna()
    if pd.api.types.is_object_dtype(series.dtype) \
            or pd.api.types.is_string_dtype(series.dtype):
        mask &= series.astype("string").fillna("").str.strip().ne("")
    return mask


def numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def finite(series: pd.Series) -> pd.Series:
    values = numeric(series)
    return values.notna() & np.isfinite(values)


def code_key(value: Any) -> tuple[str, Any]:
    """Type-preserving identity for a categorical source code."""
    if isinstance(value, bool):
        return ("bool", bool(value))
    if isinstance(value, (int, float, np.integer, np.floating)):
        number = float(value)
        if math.isfinite(number):
            return ("number", number)
    return ("text", str(value).strip())


def code_mask(series: pd.Series, values: Iterable[Any]) -> pd.Series:
    wanted = {code_key(value) for value in values}
    return series.map(lambda value: code_key(value) in wanted) & present(series)


def map_codes(series: pd.Series, rows: list[dict[str, Any]], *,
              raw: str = "raw", target: str = "target") -> pd.Series:
    mapping = {code_key(row[raw]): row[target] for row in rows}
    return series.map(lambda value: mapping.get(code_key(value), np.nan))


def universe_mask(frame: pd.DataFrame, spec: Any) -> pd.Series:
    if spec in (None, {}):
        return pd.Series(True, index=frame.index, dtype=bool)
    if not isinstance(spec, dict):
        raise CheckError("universe must be an object")
    series = column(frame, spec.get("column"), "universe.column")
    values = spec.get("values")
    if not isinstance(values, list) or not values:
        raise CheckError("universe.values must be a nonempty list")
    return code_mask(series, values)


def mismatch_count(left: pd.Series, right: pd.Series,
                   mask: pd.Series | None = None,
                   *, tolerance: float = 1e-9) -> int:
    use = present(left) & present(right)
    if mask is not None:
        use &= mask
    if not use.any():
        return 0
    lnum = numeric(left[use])
    rnum = numeric(right[use])
    both_num = lnum.notna() & rnum.notna()
    unequal = pd.Series(False, index=left[use].index)
    if both_num.any():
        unequal.loc[both_num.index[both_num]] = ~np.isclose(
            lnum[both_num], rnum[both_num], atol=tolerance, rtol=0,
            equal_nan=True)
    other = ~both_num
    if other.any():
        unequal.loc[other.index[other]] = (
            left[use][other].astype("string").to_numpy()
            != right[use][other].astype("string").to_numpy())
    return int(unequal.sum())


def domain_faults(series: pd.Series, allowed: Iterable[Any],
                  mask: pd.Series | None = None) -> int:
    use = present(series)
    if mask is not None:
        use &= mask
    return int((use & ~code_mask(series, allowed)).sum())


def outside_universe_populated(series: pd.Series, universe: pd.Series) -> int:
    return int((present(series) & ~universe).sum())


def canonical_hash(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"),
                      default=str, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def status(flags: list[dict[str, str]], *, review: bool = False) -> str:
    if any(flag.get("severity") == "error" for flag in flags):
        return "flag"
    return "review_required" if review else "pass"


def flag(kind: str, text: str, severity: str = "warning") -> dict[str, str]:
    return {"kind": kind, "text": text, "severity": severity}


def result(summary: str, counts: dict[str, int],
           flags: list[dict[str, str]] | None = None, *,
           review: bool = False,
           reference_hashes: dict[str, str] | None = None) -> dict[str, Any]:
    held = list(flags or [])
    clean_counts: dict[str, int] = {}
    for key, value in counts.items():
        if isinstance(value, (np.integer, int)) and not isinstance(value, bool):
            clean_counts[str(key)] = int(value)
        else:
            raise CheckError(f"count {key} is not an integer")
    return {"status": status(held, review=review), "summary": summary,
            "counts": clean_counts, "flags": held,
            "reference_hashes": dict(reference_hashes or {})}


def grouped_problem_count(frame: pd.DataFrame, keys: list[str],
                          value: str, predicate) -> int:
    for name in [*keys, value]:
        column(frame, name, "grouping column")
    groups = frame.groupby(keys, dropna=False)[value].nunique(dropna=True)
    return int(predicate(groups).sum())
