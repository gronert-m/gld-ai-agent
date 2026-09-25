"""Subnational hierarchy, representativeness, and GAUL checks."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .common import CheckError, column, flag, present, result


def _code_text(series: pd.Series) -> pd.Series:
    text = series.astype("string").fillna("").str.strip()
    if pd.api.types.is_numeric_dtype(series.dtype):
        numbers = pd.to_numeric(series, errors="coerce")
        integer_like = numbers.notna() & np.isclose(numbers % 1, 0)
        text.loc[integer_like] = numbers.loc[integer_like].astype("Int64").astype("string")
    return text


def hierarchy(frame: pd.DataFrame, args: dict[str, Any]) -> dict[str, Any]:
    """Check nested source geography and household-period invariance."""
    levels = [str(name) for name in (args.get("levels") or []) if str(name).strip()]
    if not levels:
        raise CheckError("geography check needs at least one hierarchy level")
    for name in levels:
        column(frame, name, "geography level")
    flags: list[dict[str, str]] = []
    counts: dict[str, int | float] = {"rows": len(frame), "level_count": len(levels)}
    hierarchy_faults = 0
    globally_unique = [str(name) for name in
                       (args.get("globally_unique_levels") or [])]
    unknown_global = sorted(set(globally_unique) - set(levels))
    if unknown_global:
        raise CheckError("globally_unique_levels names unknown hierarchy column "
                         + ", ".join(unknown_global))
    for number in range(1, len(levels)):
        parent, child = levels[number - 1], levels[number]
        if child not in globally_unique:
            continue
        usable = present(frame[parent]) & present(frame[child])
        parent_counts = frame.loc[usable].groupby(child, dropna=False)[parent].nunique(dropna=True)
        faults = int((parent_counts > 1).sum())
        hierarchy_faults += faults
        counts[f"level_{number + 1}_ambiguous_children"] = faults
    if hierarchy_faults:
        flags.append(flag("parent_child_hierarchy",
                          "a documented globally unique lower-level code maps to multiple parents",
                          "error"))

    width_faults = 0
    widths = args.get("widths") or {}
    for name, width in widths.items():
        if name not in levels:
            raise CheckError(f"widths names unknown hierarchy column {name}")
        text = _code_text(frame[name])
        use = present(frame[name])
        width_faults += int((use & text.str.len().ne(int(width))).sum())
    counts["width_faults"] = width_faults
    if width_faults:
        flags.append(flag("code_width", "geography codes violate their documented fixed width", "error"))

    household_faults = 0
    hhid = str(args.get("hhid") or "").strip()
    if hhid:
        hhid_values = column(frame, hhid, "hhid")
        keys = [hhid]
        valid_group = present(hhid_values)
        wave = str(args.get("wave") or "").strip()
        if wave:
            wave_values = column(frame, wave, "wave")
            keys.append(wave)
            valid_group &= present(wave_values)
        for name in levels:
            groups = frame.loc[valid_group].groupby(
                keys, dropna=False)[name].nunique(dropna=True)
            household_faults += int((groups > 1).sum())
        counts["household_period_invariance_faults"] = household_faults
        if household_faults:
            flags.append(flag("household_invariance",
                              "a household-period contains multiple current-residence codes",
                              "error"))

    representative = str(args.get("subnatidsurvey") or "").strip()
    representative_populated = 0
    if representative:
        representative_populated = int(present(column(
            frame, representative, "subnatidsurvey")).sum())
        counts["representative_domain_populated"] = representative_populated

    gaul = [str(name) for name in (args.get("gaul") or []) if str(name).strip()]
    gaul_missing = 0
    for name in gaul:
        gaul_missing += int((~present(column(frame, name, "GAUL column"))).sum())
    counts["gaul_missing_cells"] = gaul_missing
    if gaul_missing:
        flags.append(flag("gaul_coverage",
                          "one or more requested GAUL outputs are missing"))
    return result(
        "Checked source geography hierarchy, widths, household-period invariance, and supporting outputs.",
        counts, flags, review=bool(representative or gaul))
