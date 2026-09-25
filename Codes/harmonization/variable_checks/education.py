"""Education-attainment and completed-years checks."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .common import (column, domain_faults, flag, mismatch_count, numeric,
                     present, result)


_SEVEN_TO_FIVE = {1: 1, 2: 2, 3: 3, 4: 3, 5: 4, 6: 5, 7: 5}
_SEVEN_TO_FOUR = {1: 1, 2: 2, 3: 2, 4: 2, 5: 3, 6: 4, 7: 4}
_FIVE_TO_FOUR = {1: 1, 2: 2, 3: 2, 4: 3, 5: 4}


def _mapped(series: pd.Series, mapping: dict[int, int]) -> pd.Series:
    source = numeric(series)
    return source.map(mapping)


def attainment(frame: pd.DataFrame, args: dict[str, Any]) -> dict[str, Any]:
    """Check the finest-first education ladder and deterministic collapses."""
    names = {key: str(args.get(key) or "").strip()
             for key in ("educat7", "educat5", "educat4", "educy", "age")}
    if not any(names[key] for key in ("educat7", "educat5", "educat4", "educy")):
        raise ValueError("education check needs at least one output column")
    flags: list[dict[str, str]] = []
    counts: dict[str, int | float] = {"rows": len(frame)}
    series: dict[str, pd.Series] = {}
    for key, allowed in (("educat7", range(1, 8)),
                         ("educat5", range(1, 6)),
                         ("educat4", range(1, 5))):
        if not names[key]:
            continue
        series[key] = column(frame, names[key], key)
        bad = domain_faults(series[key], allowed)
        counts[f"{key}_populated"] = int(present(series[key]).sum())
        counts[f"{key}_invalid"] = bad
        if bad:
            flags.append(flag("output_domain", f"{key} contains noncanonical values", "error"))

    def compare(source_key: str, target_key: str,
                mapping: dict[int, int]) -> None:
        if source_key not in series or target_key not in series:
            return
        expected = _mapped(series[source_key], mapping)
        usable = expected.notna() & present(series[target_key])
        faults = mismatch_count(series[target_key], expected, usable)
        missing = int((expected.notna() & ~present(series[target_key])).sum())
        counts[f"{source_key}_to_{target_key}_compared"] = int(usable.sum())
        counts[f"{source_key}_to_{target_key}_faults"] = faults
        counts[f"{source_key}_to_{target_key}_missing"] = missing
        if faults or missing:
            flags.append(flag("canonical_collapse",
                              f"{target_key} disagrees with the canonical {source_key} recode",
                              "error"))

    compare("educat7", "educat5", _SEVEN_TO_FIVE)
    compare("educat7", "educat4", _SEVEN_TO_FOUR)
    compare("educat5", "educat4", _FIVE_TO_FOUR)

    if names["educy"]:
        years = numeric(column(frame, names["educy"], "educy"))
        populated = years.notna()
        negative = int((populated & (years < 0)).sum())
        above_age = 0
        if names["age"]:
            age = numeric(column(frame, names["age"], "age"))
            above_age = int((populated & age.notna() & (years > age)).sum())
        counts.update({"educy_populated": int(populated.sum()),
                       "educy_negative": negative,
                       "educy_above_age": above_age})
        if negative or above_age:
            flags.append(flag("completed_years",
                              "completed education years violate nonnegative or age bounds",
                              "error"))

    age_name = names["age"]
    module_age = args.get("module_age")
    if age_name and module_age is not None:
        age_values = numeric(column(frame, age_name, "age"))
        below = age_values.notna() & (age_values < float(module_age))
        outside = 0
        for value in series.values():
            outside += int((below & present(value)).sum())
        counts["below_module_age_populated"] = outside
        if outside:
            flags.append(flag("module_universe",
                              "education outputs are populated below ed_mod_age", "error"))

    return result(
        "Checked education output domains, canonical collapses, and completed-years bounds.",
        counts, flags, review=True)
