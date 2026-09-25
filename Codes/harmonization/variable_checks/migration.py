"""Migration usual-residence coherence checks."""
from __future__ import annotations

from typing import Any

import pandas as pd

from .common import (code_mask, column, domain_faults, flag, numeric, present,
                     result)


def usual_residence(frame: pd.DataFrame,
                    args: dict[str, Any]) -> dict[str, Any]:
    """Check migration status, time window, module age, and follow-ups."""
    migrated = column(frame, args.get("migrated"), "migrated")
    yes_code = args.get("yes_code", 1)
    no_code = args.get("no_code", 0)
    migrant = code_mask(migrated, [yes_code])
    observed = present(migrated)
    invalid = domain_faults(migrated, [yes_code, no_code])
    flags: list[dict[str, str]] = []
    counts: dict[str, int | float] = {
        "rows": len(frame), "status_populated": int(observed.sum()),
        "migrants": int(migrant.sum()), "invalid_status": invalid}
    if invalid:
        flags.append(flag("status_domain", "migrated_binary has noncanonical populated values", "error"))

    below_age = 0
    age_name = str(args.get("age") or "").strip()
    module_age = args.get("module_age")
    if age_name and module_age is not None:
        age = numeric(column(frame, age_name, "age"))
        below = age.notna() & (age < float(module_age))
        below_age = int((below & observed).sum())
        if below_age:
            flags.append(flag("module_universe", "migration status is populated below migrated_mod_age", "error"))
    counts["below_module_age_populated"] = below_age

    years_name = str(args.get("years") or "").strip()
    negative_years = over_window = years_without_migrant = over_age = 0
    if years_name:
        years = numeric(column(frame, years_name, "migrated_years"))
        negative_years = int((years.notna() & (years < 0)).sum())
        years_without_migrant = int((years.notna() & ~migrant).sum())
        reference = args.get("reference_years")
        if reference is not None and float(reference) != 99:
            over_window = int((migrant & years.notna()
                               & (years > float(reference))).sum())
        if age_name:
            age = numeric(column(frame, age_name, "age"))
            over_age = int((migrant & years.notna() & age.notna()
                            & (years > age)).sum())
        if negative_years or over_window or years_without_migrant or over_age:
            flags.append(flag("migration_timing",
                              "migration duration conflicts with status, age, or reference window",
                              "error"))
    counts.update({"negative_years": negative_years,
                   "years_over_reference_window": over_window,
                   "years_without_migrant_status": years_without_migrant,
                   "years_above_age": over_age})

    followup_missing = followup_without_migrant = 0
    for name in args.get("followups") or []:
        values = column(frame, name, "migration follow-up")
        followup_missing += int((migrant & ~present(values)).sum())
        followup_without_migrant += int((~migrant & present(values)).sum())
    counts.update({"migrant_followup_missing": followup_missing,
                   "followup_without_migrant_status": followup_without_migrant})
    if followup_without_migrant:
        flags.append(flag("followup_universe",
                          "migration follow-ups are populated without migrated_binary = 1",
                          "error"))
    if followup_missing:
        flags.append(flag("followup_coverage",
                          "some migrants lack one or more requested follow-ups"))
    return result(
        "Checked usual-residence migration status, timing, module universe, and follow-up coherence.",
        counts, flags, review=True)
