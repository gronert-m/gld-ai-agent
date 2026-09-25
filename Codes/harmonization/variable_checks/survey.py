"""Survey-weight and identifier/panel integrity checks."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .common import (CheckError, column, flag, numeric, present, result,
                     universe_mask)


def _fixed_width_text(series: pd.Series, width: int) -> pd.Series:
    """Format integer-like numeric components without a trailing .0."""
    numbers = numeric(series)
    integer_like = numbers.notna() & np.isclose(numbers % 1, 0)
    text = series.astype("string").fillna("").str.strip()
    if integer_like.any():
        text.loc[integer_like] = numbers.loc[integer_like].astype("Int64").astype("string")
    return text.str.zfill(width)


def weight_basis(frame: pd.DataFrame, args: dict[str, Any]) -> dict[str, Any]:
    """Compare weight candidates and audit the selected unit and time basis."""
    candidates = args.get("candidates") or []
    if not candidates:
        raise CheckError("weight check needs at least one candidate column")
    selected_name = str(args.get("selected") or "")
    if not selected_name:
        raise CheckError("selected must name the proposed GLD weight column")
    eligible = universe_mask(frame, args.get("universe"))
    counts: dict[str, int | float] = {"rows": len(frame),
                                     "eligible": int(eligible.sum()),
                                     "candidate_count": len(candidates)}
    flags: list[dict[str, str]] = []
    for number, name in enumerate(candidates, 1):
        values = numeric(column(frame, name, f"candidates[{number}]"))
        populated = eligible & values.notna()
        counts[f"candidate_{number}_populated"] = int(populated.sum())
        counts[f"candidate_{number}_nonpositive"] = int((populated & (values <= 0)).sum())
    selected = numeric(column(frame, selected_name, "selected"))
    selected_populated = eligible & selected.notna()
    missing = int((eligible & selected.isna()).sum())
    nonpositive = int((selected_populated & (selected <= 0)).sum())
    counts.update({"selected_populated": int(selected_populated.sum()),
                   "selected_missing": missing,
                   "selected_nonpositive": nonpositive})
    if missing:
        flags.append(flag("coverage", "the selected weight is missing inside its declared universe"))
    if nonpositive:
        flags.append(flag("positive_weight", "the selected weight contains nonpositive values", "error"))

    period_name = str(args.get("period") or "").strip()
    period_count = period_imbalance = 0
    if period_name:
        period = column(frame, period_name, "period")
        work = pd.DataFrame({"period": period, "weight": selected}) \
            .loc[selected_populated & present(period)]
        totals = work.groupby("period", dropna=False)["weight"].sum()
        period_count = int(len(totals))
        if len(totals) > 1 and totals.mean() != 0:
            ratio = float(totals.max() / totals.min()) if totals.min() > 0 else float("inf")
            period_imbalance = int(not np.isfinite(ratio) or ratio > float(args.get("period_ratio_limit", 2)))
        counts["period_count"] = period_count
        counts["period_imbalance"] = period_imbalance
        if period_imbalance:
            flags.append(flag("period_totals", "selected-weight totals differ sharply across periods"))

    proposed_divisor = args.get("proposed_divisor")
    if proposed_divisor is not None and float(proposed_divisor) <= 0:
        raise CheckError("proposed_divisor must be positive")
    normalization_faults = 0
    normalization_name = str(args.get("normalization_source") or "").strip()
    if normalization_name:
        if normalization_name not in candidates:
            raise CheckError("normalization_source must be one of the weight candidates")
        source = numeric(column(frame, normalization_name,
                                "normalization_source"))
        expected = source / float(proposed_divisor or 1)
        compared = eligible & expected.notna() & selected.notna()
        normalization_faults = int((compared & ~np.isclose(
            expected, selected, atol=1e-9, rtol=0, equal_nan=True)).sum())
        normalization_faults += int((eligible & expected.notna()
                                     & selected.isna()).sum())
        if normalization_faults:
            flags.append(flag("normalization",
                              "the selected weight disagrees with the declared normalization",
                              "error"))
    counts["normalization_faults"] = normalization_faults
    benchmark = args.get("benchmark_population")
    benchmark_outside_tolerance = 0
    if benchmark is not None and selected_populated.any():
        adjusted = float(selected[selected_populated].sum()) / float(proposed_divisor or 1)
        gap = abs(adjusted - float(benchmark)) / float(benchmark) if float(benchmark) else 0
        tolerance = float(args.get("benchmark_tolerance", 0.1))
        benchmark_outside_tolerance = int(gap > tolerance)
        if benchmark_outside_tolerance:
            flags.append(flag("benchmark_total",
                              "the adjusted selected-weight total is outside the declared benchmark tolerance"))
    counts["benchmark_outside_tolerance"] = benchmark_outside_tolerance
    return result(
        "Compared candidate weight coverage and audited the selected weight's positivity and time basis.",
        counts, flags, review=True)


def identifier_panel(frame: pd.DataFrame,
                     args: dict[str, Any]) -> dict[str, Any]:
    """Check stable identifiers and cross-section/person-period keys."""
    id_name = str(args.get("id") or "")
    identifier = column(frame, id_name, "id")
    use = present(identifier)
    wave_name = str(args.get("wave") or "").strip()
    keys = [id_name]
    if wave_name:
        column(frame, wave_name, "wave")
        keys.append(wave_name)
    key_missing = pd.Series(False, index=frame.index)
    for name in keys:
        key_missing |= ~present(frame[name])
    duplicates = int(frame.loc[~key_missing].duplicated(keys, keep=False).sum())
    flags: list[dict[str, str]] = []
    if int((~use).sum()):
        flags.append(flag("missing_identifier", "the identifier is missing for some records"))
    missing_key_rows = int(key_missing.sum())
    if missing_key_rows and wave_name:
        flags.append(flag("missing_record_key",
                          "the identifier or wave is missing for some records"))
    if duplicates:
        flags.append(flag("key_uniqueness", "the declared record key is not unique", "error"))

    reconstruction_faults = 0
    components = args.get("components") or []
    if components:
        built = pd.Series("", index=frame.index, dtype="string")
        for item in components:
            series = column(frame, item.get("column"), "identifier component")
            width = int(item.get("width", 0))
            if width <= 0:
                raise CheckError("identifier component width must be positive")
            text = _fixed_width_text(series, width)
            built = built + text
        expected_width = sum(int(item["width"]) for item in components)
        held_identifier = _fixed_width_text(identifier, expected_width)
        reconstruction_faults = int((use & built.ne(held_identifier)).sum())
        if reconstruction_faults:
            flags.append(flag("component_construction",
                              "the identifier disagrees with its declared fixed-width components",
                              "error"))

    stable_people = repeated_people = 0
    if wave_name:
        waves = frame.loc[use & present(frame[wave_name])] \
            .groupby(id_name, dropna=False)[wave_name].nunique(dropna=True)
        repeated_people = int((waves > 1).sum())
        stable_people = int(len(waves))
    return result(
        "Checked identifier completeness, fixed-width reconstruction, and record-key uniqueness.",
        {"rows": len(frame), "id_populated": int(use.sum()),
         "id_missing": int((~use).sum()), "duplicate_key_rows": duplicates,
         "missing_key_rows": missing_key_rows,
         "reconstruction_faults": reconstruction_faults,
         "distinct_ids": int(identifier[use].nunique(dropna=True)),
         "ids_seen_in_multiple_waves": repeated_people,
         "ids_with_wave_records": stable_people}, flags, review=True)
