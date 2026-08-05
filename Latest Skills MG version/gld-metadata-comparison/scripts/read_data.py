"""Read a survey data file (.dta / .sav / .csv) into normalized metadata.

Deterministic: the same file always yields the same structure.
"""

from __future__ import annotations

import os
import re
from typing import Optional

import numpy as np
import pandas as pd
import pyreadstat

from common import (
    make_metadata,
    make_variable,
    quarter_key,
    keyword_match,
)


# --------------------------------------------------------------------------- #
# Low-level loaders
# --------------------------------------------------------------------------- #
def _detect_delimiter(path: str, override: str = "") -> str:
    if override:
        return override
    header = _read_first_line(path)
    counts = {sep: header.count(sep) for sep in (";", ",", "\t", "|")}
    return max(counts, key=counts.get)


CSV_ENCODINGS = ("utf-8-sig", "cp1252", "latin-1")


def _detect_encoding(path: str) -> str:
    """Pick an encoding by trying to decode a large sample, once."""
    with open(path, "rb") as fh:
        sample = fh.read(2_000_000)
    for enc in CSV_ENCODINGS:
        try:
            sample.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    return "latin-1"


def _read_first_line(path: str) -> str:
    enc = _detect_encoding(path)
    with open(path, "r", encoding=enc, errors="replace") as fh:
        return fh.readline()


def _read_csv(path: str, sep: str, decimal: str):
    enc = _detect_encoding(path)
    df = pd.read_csv(path, sep=sep, decimal=decimal, dtype=str,
                     keep_default_na=True, encoding=enc, encoding_errors="replace")
    return _normalize_string_missing(df)


def _normalize_string_missing(df: pd.DataFrame) -> pd.DataFrame:
    """Trim string-like columns and convert empty strings to missing."""
    result = df.copy()
    for name in result.columns:
        series = result[name]
        if not (pd.api.types.is_object_dtype(series.dtype)
                or isinstance(series.dtype, pd.CategoricalDtype)
                or pd.api.types.is_string_dtype(series.dtype)):
            continue
        values = series.astype("string").str.strip()
        result[name] = values.mask(values.eq(""), pd.NA)
    return result


def _binary_encodings(config: Optional[dict]) -> list[str]:
    configured = (config or {}).get("binary", {}).get("encoding_fallbacks", [])
    return [str(value) for value in configured if str(value).strip()]


def _read_binary(path: str, ext: str, apply_value_formats: bool,
                 config: Optional[dict]):
    reader = pyreadstat.read_dta if ext == ".dta" else pyreadstat.read_sav
    attempts = [None, *_binary_encodings(config)]
    last_error = None
    for encoding in attempts:
        try:
            kwargs = {"apply_value_formats": apply_value_formats}
            if encoding:
                kwargs["encoding"] = encoding
            df, meta = reader(path, **kwargs)
            return _normalize_string_missing(df), meta, encoding or "default"
        except UnicodeDecodeError as error:
            last_error = error
    if last_error is not None:
        raise last_error
    raise RuntimeError(f"Unable to read binary data file: {path}")


def load_dataframe(path: str, csv_delimiter: str = "", csv_decimal: str = ".",
                   apply_value_formats: bool = False,
                   config: Optional[dict] = None):
    """Return (dataframe, pyreadstat-meta-or-None, format)."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".dta", ".sav"):
        df, meta, encoding = _read_binary(
            path, ext, apply_value_formats, config)
        setattr(meta, "gld_selected_encoding", encoding)
        return df, meta, ext.lstrip(".")
    if ext == ".csv":
        sep = _detect_delimiter(path, csv_delimiter)
        df = _read_csv(path, sep, csv_decimal)
        return df, None, "csv"
    raise ValueError(f"Unsupported data format: {ext}")


# --------------------------------------------------------------------------- #
# Per-variable statistics
# --------------------------------------------------------------------------- #
def _numeric_range(series: pd.Series):
    num = pd.to_numeric(series, errors="coerce")
    if num.notna().any():
        return float(num.min()), float(num.max())
    return None, None


def _var_type(name, meta, series) -> str:
    if meta is not None:
        rst = getattr(meta, "readstat_variable_types", {}) or {}
        t = rst.get(name)
        if t == "string":
            return "string"
        if t in ("double", "float", "int", "long"):
            return "numeric"
    # Fallback: infer from data.
    if pd.to_numeric(series, errors="coerce").notna().any():
        return "numeric"
    return "string"


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def read_data(
    path: str,
    config: Optional[dict] = None,
) -> dict:
    """Read *path* into the normalized-metadata schema."""
    config = config or {}
    csv_cfg = config.get("csv", {})
    det_cfg = config.get("detection", {})

    df, meta, fmt = load_dataframe(
        path,
        csv_delimiter=csv_cfg.get("delimiter", ""),
        csv_decimal=csv_cfg.get("decimal", "."),
        config=config,
    )

    names = list(df.columns)
    labels = {}
    value_labels = {}
    if meta is not None:
        labels = dict(zip(meta.column_names, meta.column_labels or []))
        value_labels = getattr(meta, "variable_value_labels", {}) or {}

    variables = []
    for order, name in enumerate(names):
        series = df[name]
        vtype = _var_type(name, meta, series)
        rmin, rmax = (_numeric_range(series) if vtype == "numeric" else (None, None))
        variables.append(
            make_variable(
                name=name,
                order=order,
                label=labels.get(name, "") or "",
                type=vtype,
                value_labels=value_labels.get(name, {}) or {},
                range_min=rmin,
                range_max=rmax,
                n_valid=int(series.notna().sum()),
                n_missing=int(series.isna().sum()),
                universe="",  # not available from data
            )
        )

    n_households, hh_id_var, hh_id_detection = _count_households(
        df, variables, det_cfg)

    partial = make_metadata({}, variables)
    age_name = find_age_variable(partial, det_cfg)
    n_adults, age_var = _count_adults(df, age_name, config.get("age", {}))

    source = {
        "kind": "data",
        "path": path,
        "format": fmt,
        "n_obs": int(len(df)),
        "n_vars": len(names),
        "n_households": n_households,
        "hh_id_var": hh_id_var,
        "hh_id_detection": hh_id_detection,
        "encoding": getattr(meta, "gld_selected_encoding", None),
        "n_adults": n_adults,
        "age_var": age_var,
        "quarter_key": quarter_key(os.path.basename(path)),
    }
    return make_metadata(source, variables)


def _count_adults(df, age_name, age_cfg):
    """Count records aged >= adult_min_age, excluding coded/sentinel ages."""
    if not age_name or age_name not in df.columns:
        return None, None
    adult_min = int(age_cfg.get("adult_min_age", 15))
    sentinel = int(age_cfg.get("age_sentinel_min", 200))
    ages = pd.to_numeric(df[age_name], errors="coerce")
    mask = (ages >= adult_min) & (ages < sentinel)
    return int(mask.sum()), age_name


def _count_households(df, variables, det_cfg):
    override = (det_cfg.get("hh_id_var_override") or "").strip()
    hh_keywords = det_cfg.get("hh_id_keywords", [])
    hh_name = None
    detection = None
    if override and override in df.columns:
        hh_name = override
        detection = "explicit_override"
    else:
        patterns = [re.compile(rf"(^|_)({re.escape(str(k))})(_|$)", re.I)
                    for k in hh_keywords if str(k).strip()]
        for variable in variables:
            if any(pattern.search(variable["name"]) for pattern in patterns):
                hh_name = variable["name"]
                detection = "name_pattern"
                break
    if hh_name is None:
        return None, None, None
    return int(df[hh_name].nunique(dropna=True)), hh_name, detection


def find_age_variable(meta: dict, det_cfg: dict) -> Optional[str]:
    """Return the name of the age variable, or None."""
    override = (det_cfg.get("age_var_override") or "").strip()
    if override:
        return override
    keywords = det_cfg.get("age_var_keywords", [])
    for v in meta.get("variables", []):
        if keyword_match(v["name"], v["label"], keywords):
            return v["name"]
    return None


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    import argparse
    import json

    ap = argparse.ArgumentParser(description="Read a data file to normalized metadata.")
    ap.add_argument("path")
    ap.add_argument("--config")
    ap.add_argument("--out")
    args = ap.parse_args()

    cfg = {}
    if args.config:
        from common import load_config
        cfg = load_config(args.config)

    result = read_data(args.path, cfg)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        print(text[:4000])




