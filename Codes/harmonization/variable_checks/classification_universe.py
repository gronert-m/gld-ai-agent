"""Official ISIC and ISCO universes and code-format profiling."""
from __future__ import annotations

import csv
from functools import lru_cache
import hashlib
from pathlib import Path
from typing import Any

import pandas as pd

from .common import CheckError, present


RESOURCE_DIR = Path(__file__).resolve().parent / "resources"
FILES = {"isic": "isic_codes.txt", "isco": "isco_codes.txt"}
FORMATS = ("raw", "left_pad_4", "right_pad_4", "truncate_4",
           "left_pad_4_first2_00", "right_pad_4_first2_00")


def _source_text(series: pd.Series) -> pd.Series:
    """Render source codes without adding a numeric ``.0`` suffix."""
    text = series.astype("string").fillna("").str.strip().str.upper()
    if pd.api.types.is_numeric_dtype(series.dtype):
        numbers = pd.to_numeric(series, errors="coerce")
        integer_like = numbers.notna() & ((numbers % 1).abs() < 1e-12)
        if integer_like.any():
            text.loc[integer_like] = numbers.loc[integer_like] \
                .astype("Int64").astype("string")
    return text


@lru_cache(maxsize=2)
def load_reference(family: str) -> tuple[dict[str, frozenset[str]], str, str]:
    """Load one bundled GLD classification universe and its content hash."""
    if family not in FILES:
        raise CheckError("classification family must be isic or isco")
    path = RESOURCE_DIR / FILES[family]
    raw = path.read_bytes()
    rows: dict[str, set[str]] = {}
    with path.open(encoding="latin-1", newline="") as handle:
        for row in csv.DictReader(handle):
            revision = str(row.get("Version") or "").strip()
            code = str(row.get("Code") or "").strip().upper()
            if revision and code:
                rows.setdefault(revision, set()).add(code)
    if not rows:
        raise CheckError(f"the bundled {family.upper()} universe is empty")
    return ({key: frozenset(value) for key, value in rows.items()},
            hashlib.sha256(raw).hexdigest(), path.name)


def format_code(value: Any, format_name: str) -> str:
    """Apply one declared, auditable formatting hypothesis to a source code."""
    text = str(value or "").strip().upper()
    if not text:
        return ""
    if format_name == "raw":
        return text
    if not text.isdigit():
        return ""
    if format_name == "left_pad_4":
        return text.zfill(4) if len(text) <= 4 else ""
    if format_name == "right_pad_4":
        return text.ljust(4, "0") if len(text) <= 4 else ""
    if format_name == "truncate_4":
        return text[:4] if len(text) >= 4 else ""
    if format_name == "left_pad_4_first2_00":
        return text.zfill(4)[:2] + "00" if len(text) <= 4 else ""
    if format_name == "right_pad_4_first2_00":
        return text.ljust(4, "0")[:2] + "00" if len(text) <= 4 else ""
    raise CheckError(f"unknown classification format {format_name}")


def candidate_series(source: pd.Series, format_name: str) -> pd.Series:
    if format_name not in FORMATS:
        raise CheckError(f"unknown classification format {format_name}")
    text = _source_text(source)
    return text.map(lambda value: format_code(value, format_name)) \
        .astype("string")


def profile_formats(source: pd.Series, family: str, *,
                    mask: pd.Series | None = None) -> dict[str, Any]:
    """Count code and row matches for every format against every revision."""
    universes, digest, filename = load_reference(family)
    use = present(source)
    if mask is not None:
        use &= mask
    raw = _source_text(source)
    denominator = int(use.sum())
    counts: dict[str, int] = {
        "profile_source_rows": denominator,
        "profile_source_distinct": int(raw[use].nunique()),
        "profile_pairs_tested": len(FORMATS) * len(universes),
    }
    candidates: dict[str, pd.Series] = {}
    for format_name in FORMATS:
        candidate = candidate_series(source, format_name)
        candidates[format_name] = candidate
        for revision, valid_codes in sorted(universes.items()):
            prefix = (f"profile__{format_name}__"
                      f"{revision.replace('.', '_')}__")
            matched = use & candidate.isin(valid_codes)
            unmatched = use & ~matched
            raw_counts = raw[unmatched].value_counts(dropna=False)
            large_codes = int(sum(
                int(value) * 100 > denominator
                for value in raw_counts.tolist())) if denominator else 0
            counts[prefix + "matched_distinct"] = int(raw[matched].nunique())
            counts[prefix + "unmatched_distinct"] = int(raw[unmatched].nunique())
            counts[prefix + "matched_rows"] = int(matched.sum())
            counts[prefix + "unmatched_rows"] = int(unmatched.sum())
            counts[prefix + "unmatched_codes_over_1pct"] = large_codes
            counts[prefix + "total_unmatched_over_1pct"] = int(
                int(unmatched.sum()) * 100 > denominator) if denominator else 0
    return {
        "counts": counts,
        "candidates": candidates,
        "universes": universes,
        "source_text": raw,
        "use": use,
        "reference_hashes": {filename: digest},
    }
