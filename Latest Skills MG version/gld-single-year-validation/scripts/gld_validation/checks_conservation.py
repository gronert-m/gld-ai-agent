"""W2-B: source-to-harmonized N conservation.

FLAG ONLY. The expected harmonized N is genuinely unknown: a person-level file drawn from
a multi-unit source legitimately loses rows to merging and to dropped proxy or non-resident
records, and gains rows to quarter stacking. There is no defensible universal equality, so
there is nothing to block on. What this check buys is that SILENT disappearance becomes
VISIBLE disappearance. Its rule carries no ``content_block`` key, by construction.

The source N already exists and is already hash-pinned. Do NOT add a new record and do NOT
touch gld-metadata-comparison: ``units[].source.n_obs`` is written from ``int(len(df))`` at
``gld-metadata-comparison/scripts/read_data.py:200`` and the schema file is already a Step 3
pinned input. Read it with ``artifacts.find_source_schema`` / ``artifacts.source_units`` /
``artifacts.unit_n_obs``.

Contract (authored by S0, unchanged)::

    run_conservation_checks(df, survey_root, metadata, rules) -> list[Issue]

    df          the harmonized dataset (``len(df)`` is the harmonized N)
    survey_root pathlib.Path to the survey root
    metadata    io.derive_run_metadata output
    rules       the registry's ``rules`` list; see ``artifacts.rule_options``

Implementation decisions, so a reader does not have to infer them from the code:

* **What counts as a match.** The harmonized N matches when it equals *any one* unit's
  ``n_obs`` (the ordinary case: a person-level harmonized file next to a person file and a
  household file) or when it equals their *sum* (quarter stacking). Both are legitimate and
  neither is a finding. Comparing against the sum alone, or against every unit at once,
  would false-flag the single most common real survey shape, which is why the check does
  neither.
* **The closest unit is described, never chosen as authoritative.** Multi-unit schemas are
  the norm and nothing in the run says which unit the harmonized file was built from. Every
  unit is enumerated in the finding; "closest" (smallest absolute difference, ties broken by
  schema order so the output is deterministic) only supplies the difference and ratio a
  reviewer needs, and is never presented as the expected N.
* **The two findings are mutually exclusive.** A material shortfall against the closest unit
  is, arithmetically, always also an unmatched N, so emitting both would put the same fact in
  the findings table twice. ``n_conservation_shrunk`` is the specific diagnosis (rows left the
  data) and takes precedence; ``n_conservation_unmatched`` is the general one (the N belongs
  to nothing recorded, including when it is larger than everything recorded). Both are
  ``finding_ids`` of the one rule, so the ledger row is the same either way -- what differs is
  what the reviewer is told.
* **A unit whose ``n_obs`` is absent, non-numeric or ``<= 0`` carries no information about how
  many rows the source had**, so it is excluded from the comparison and the exclusion is
  reported in ``context_notes``. Zero is the contract's own placeholder value; treating it as
  a real count would manufacture a finding out of a field nobody filled in.
* **Every degradation path is ``not_applicable``, never a finding and never a crash**: no
  ``Work/`` folder, no schema file, two candidate schema files, unparseable JSON, or no unit
  with a usable count. A missing upstream artifact is not evidence about the data. The default
  SY fixture has no ``Work/`` folder at all, which is why every pre-existing test stays green.

Do not record ``passed``; the ledger reports that on its own.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from .artifacts import CheckEvents, find_source_schema, source_units, unit_n_obs
from .results import Issue

#: The registered check_id. Mirrors references/validation_rules.json.
CHECK_ID = "source_n_conservation"

#: Finding ids this module may emit. Mirrors the rule's ``finding_ids``.
FINDING_IDS = ("n_conservation_unmatched", "n_conservation_shrunk")

#: Report block label for the findings table.
BLOCK = "6. N conservation"

#: Shortfall against the closest recorded source count that is worth a reviewer's eye.
#: TUNING, NOT CONTRACT: 2% is large enough that a handful of records lost to a legitimate
#: merge is not announced as a disappearance, and small enough that a real drop is visible.
#: Changing it changes what is NOTICED. It cannot change what BLOCKS, because this rule
#: carries no ``content_block`` key.
SHRINK_NOTICE_RATIO = 0.02

#: The quantity being compared. It is not a harmonized column -- the comparison is about the
#: row count itself -- so the finding names the source schema field it is measured against.
_VARIABLE = "n_obs"

EVENTS = CheckEvents()


def reset_check_events() -> None:
    EVENTS.reset()


def get_check_events() -> list[dict[str, str]]:
    return EVENTS.events()


def _recorded_counts(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return the units that actually recorded a usable source row count, in schema order."""
    counts: list[dict[str, Any]] = []
    for position, unit in enumerate(units):
        n_obs = unit_n_obs(unit)
        if n_obs is None or n_obs <= 0:
            continue
        unit_id = unit.get("unit_id")
        authoritative_file = unit.get("authoritative_file")
        counts.append({
            "unit_id": str(unit_id) if unit_id else f"unit_{position}",
            "authoritative_file": str(authoritative_file) if authoritative_file else "",
            "n_obs": n_obs,
            "position": position,
        })
    return counts


def _inventory(counts: list[dict[str, Any]]) -> str:
    return "; ".join(
        f"{count['unit_id']} ({count['authoritative_file'] or 'file not recorded'}) "
        f"n_obs={count['n_obs']}"
        for count in counts
    )


def run_conservation_checks(
    df: pd.DataFrame,
    survey_root: Path,
    metadata: dict[str, Any],
    rules: list[dict[str, Any]],
) -> list[Issue]:
    """Report the harmonized row count against the recorded source row counts."""
    discovery = find_source_schema(survey_root)
    if not discovery:
        # No schema, two candidate schemas, or an unreadable one. None of those is evidence
        # about the data, so the check declines rather than guessing.
        EVENTS.record(CHECK_ID, "not_applicable")
        return []

    units = source_units(discovery)
    counts = _recorded_counts(units)
    if not counts:
        EVENTS.record(CHECK_ID, "not_applicable")
        return []

    harmonized_n = int(len(df))
    total = sum(int(count["n_obs"]) for count in counts)
    if harmonized_n == total or any(int(count["n_obs"]) == harmonized_n for count in counts):
        # Equal to one unit (a person-level file beside a household file) or to their sum
        # (quarter stacking). Both are legitimate; neither is a finding.
        return []

    closest = min(
        counts,
        key=lambda count: (abs(int(count["n_obs"]) - harmonized_n), count["position"]),
    )
    closest_n = int(closest["n_obs"])
    difference = harmonized_n - closest_n
    shortfall = -difference
    inventory = _inventory(counts)

    notes = (
        f"Compared against '{discovery.path.name}'. "
        f"Recorded source units: {inventory}."
        if discovery.path is not None
        else f"Recorded source units: {inventory}."
    )
    skipped = len(units) - len(counts)
    if skipped:
        notes += (
            f" {skipped} further unit(s) recorded no usable n_obs and were excluded from the "
            "comparison rather than counted as zero."
        )

    observed = {
        "harmonized_n": harmonized_n,
        "closest_unit": closest["unit_id"],
        "closest_unit_n_obs": closest_n,
        "difference": difference,
        "ratio": round(harmonized_n / closest_n, 4),
    }
    expected = [
        {key: count[key] for key in ("unit_id", "authoritative_file", "n_obs")}
        for count in counts
    ]

    if shortfall > 0 and shortfall > closest_n * SHRINK_NOTICE_RATIO:
        percent = round(100.0 * shortfall / closest_n, 1)
        message = (
            f"The harmonized file has {harmonized_n} rows, {shortfall} fewer than the "
            f"{closest_n} rows recorded for source unit '{closest['unit_id']}' "
            f"({percent}% of them). Rows left the data somewhere between Step 1 and Step 5. "
            "That can be legitimate - a merge, or dropped proxy or non-resident records - but "
            "nothing in this run says so, so it is reported rather than assumed. Recorded "
            f"source units: {inventory}."
        )
        finding_id = "n_conservation_shrunk"
    else:
        message = (
            f"The harmonized file has {harmonized_n} rows, which equals neither any single "
            f"recorded source unit count nor their total ({total}). The closest recorded unit "
            f"is '{closest['unit_id']}' at {closest_n} rows ({difference:+d}). Recorded source "
            f"units: {inventory}."
        )
        finding_id = "n_conservation_unmatched"

    return [Issue(
        block=BLOCK,
        check_id=finding_id,
        variable=_VARIABLE,
        severity="review",
        message=message,
        observed=observed,
        expected=expected,
        denominator=harmonized_n,
        source="python",
        context_notes=notes,
    )]
