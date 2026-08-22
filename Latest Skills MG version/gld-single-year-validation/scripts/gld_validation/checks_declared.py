"""W2-C: every declared target is populated. STUB -- agent C fills the body in.

THIS IS THE ONLY NEW BLOCKER IN WAVE 2. Its rule ``declared_targets_populated`` carries
``"content_block": true`` in ``references/validation_rules.json``, which is the ONE
blocking mechanism in this skill (``results.content_blocking_checks``). Do not build a
second one. A finding here clears ``advance_to_step_6`` and leaves ``execution_failed``
False: the run executed correctly and the data contradicts the mapping.

Why blocking is defensible here and nowhere else in this wave: there is no threshold and
no tolerance. A mapping that claims a target and produces zero non-missing values is not
"unusual", it is two artifacts of the same run contradicting each other, and the
contradiction is machine-checkable.

Shared contract authored by S0. Agent C owns this module's BODY and nothing else.

    run_declared_checks(df, survey_root, metadata, rules) -> list[Issue]

    df          the harmonized dataset
    survey_root pathlib.Path to the survey root
    metadata    io.derive_run_metadata output
    rules       the registry's ``rules`` list

    options = artifacts.rule_options(rules, CHECK_ID)
    options["exempt_targets"]   -> the reserved _prev fields (MANDATORY, see G3)
    options["skip_empty_sources"] -> True; targets declaring ``sources: []`` are Step 3's
                                     question, not Step 5's (G2)

MANDATORY SCOPING -- without all four guards this check false-blocks a correct survey:

  G1  Mapping absent, ambiguous or unparseable -> the WHOLE check is ``not_applicable``.
      ``EVENTS.record(CHECK_ID, "not_applicable")`` and return []. A missing mapping is
      not evidence about the data; every standalone Step 5 run depends on this.
  G2  Targets whose mapping row declares ``sources: []`` are OUT OF SCOPE. Those are the
      Step 2 constants (icls_v, countrycode, year, vermast, veralt, ...). Whether they may
      be empty is W2-G's question, asked at Step 3.
  G3  EXEMPT the reserved previous-subnational fields, read from ``exempt_targets`` in the
      rule entry -- NOT hard-coded here. ``subnatid_previous_populated`` (same registry)
      requires subnatid1_prev / subnatid2_prev / subnatid3_prev to remain ENTIRELY
      MISSING. Without the exemption, a mapping that declares them makes two shipped rules
      demand opposite things and a CORRECT dataset blocks.
  G4  Keep the two diagnoses apart: ``declared_target_absent`` (the column was never
      written -- a mapping that never ran) versus ``declared_target_all_missing`` (the
      column exists and holds nothing -- a mapping that ran and produced nothing).

Do not record ``passed``; the ledger reports that on its own.

Two decisions this module makes, recorded so they are arguable rather than buried:

  * "non-missing" excludes the EMPTY STRING. Stata writes a missing string as ``""``, so a
    string target the harmonization never filled comes back present-to-pandas and empty to
    every human. Counting those as values would let the half-populated dataset walk
    through. See ``non_missing_count``.
  * A mapping row whose ``sources`` is not a list at all is SKIPPED, not blocked. A
    malformed mapping is a Step 3 artifact problem; this check does not convert one into a
    verdict about the data.

Open risk to REPORT, not to solve (OQ-3): a target whose universe is legitimately empty in
this survey (``migrated_years`` where nobody migrated) will block. No artifact says "empty
is expected here" today. Do not invent a schema field for it; the kill switch is deleting
``"content_block"`` from the rule.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from .artifacts import CheckEvents, declared_targets, find_mapping, rule_options
from .results import Issue

#: The registered check_id. Mirrors references/validation_rules.json, where it is the
#: rule that carries ``content_block``.
CHECK_ID = "declared_targets_populated"

#: Finding ids this module may emit. Mirrors the rule's ``finding_ids``. Every one of
#: these BLOCKS Step 6, so nothing advisory may be emitted under these ids.
FINDING_IDS = ("declared_target_absent", "declared_target_all_missing")

#: Report block label for the findings table.
BLOCK = "7. Declared targets"

#: The rule that demands the OPPOSITE of this one. ``subnatid_previous_populated`` requires
#: the reserved previous-subnational fields to be ENTIRELY MISSING; this check blocks a
#: declared target that is entirely missing. G3's exemption list on our own rule is the
#: primary guard and is DATA, not code -- but reading the contradicting rule's own
#: ``requires_any`` as a floor makes the contradiction structurally impossible: a target
#: another shipped rule requires to be empty can never be blocked here for being empty,
#: even if someone edits ``exempt_targets`` out of the registry. Both are read from the
#: registry the run was handed; no target name is hard-coded in this module.
CONTRADICTING_RULE = "subnatid_previous_populated"

EVENTS = CheckEvents()


def reset_check_events() -> None:
    EVENTS.reset()


def get_check_events() -> list[dict[str, str]]:
    return EVENTS.events()


def exempt_targets(rules: list[dict[str, Any]] | Any) -> set[str]:
    """Targets this check must never block on, read from the registry (G3).

    The union of our own rule's ``exempt_targets`` and the ``requires_any`` of the rule
    that requires those same fields to stay empty. See ``CONTRADICTING_RULE``.
    """
    exempt: set[str] = set()
    for source in (
        rule_options(rules, CHECK_ID).get("exempt_targets"),
        rule_options(rules, CONTRADICTING_RULE).get("requires_any"),
    ):
        if isinstance(source, list):
            exempt.update(str(name) for name in source if isinstance(name, str))
    return exempt


def in_scope_targets(rows: list[dict[str, Any]], rules: list[dict[str, Any]] | Any) -> list[str]:
    """The declared targets this check is entitled to demand a value for.

    Dropped, in this order: the exempt reserved fields (G3), then every row whose mapping
    declares ``sources: []`` when the rule says so (G2), then any row whose ``sources`` is
    not a list at all -- a malformed mapping row is a Step 3 artifact problem and this
    check does not convert one into a verdict about the data.
    """
    skip_empty = rule_options(rules, CHECK_ID).get("skip_empty_sources", True)
    exempt = exempt_targets(rules)
    scoped: list[str] = []
    seen: set[str] = set()
    for row in rows:
        target = str(row["target"])
        if target in exempt or target in seen:
            continue
        sources = row.get("sources")
        if not isinstance(sources, list):
            continue
        if skip_empty and not sources:
            continue
        seen.add(target)
        scoped.append(target)
    return scoped


def non_missing_count(series: pd.Series) -> int:
    """How many records actually carry a value for this target.

    ``notna`` alone is not enough. Stata writes a missing string as the empty string, so a
    string target that the harmonization never populated comes back as 14 rows of ``""`` --
    present to pandas, and empty to every human and every downstream user. Counting those
    as values is exactly the half-populated dataset this check exists to catch.
    """
    present = series.notna()
    if series.dtype == "object" or pd.api.types.is_string_dtype(series):
        try:
            text = series.astype("string").fillna("")
        except (TypeError, ValueError):
            return int(present.sum())
        present = present & (text.str.strip() != "")
    return int(present.sum())


def run_declared_checks(
    df: pd.DataFrame,
    survey_root: Path,
    metadata: dict[str, Any],
    rules: list[dict[str, Any]],
) -> list[Issue]:
    """Check that every target the Step 3 mapping declares carries a value."""
    if not rule_options(rules, CHECK_ID):
        # The registry the run was handed does not carry this rule, so this check is not
        # registered for this run. It reads its scoping from that entry (G2, G3) and must
        # not fall back to code: unscoped, it is the false-blocker its own guards prevent.
        EVENTS.record(CHECK_ID, "not_applicable")
        return []

    mapping = find_mapping(survey_root)
    if not mapping:
        # G1. Absent, ambiguous or unparseable mapping. A missing mapping is not evidence
        # about the data; every standalone Step 5 run depends on this line.
        EVENTS.record(CHECK_ID, "not_applicable")
        return []

    targets = in_scope_targets(declared_targets(mapping), rules)
    if not targets:
        EVENTS.record(CHECK_ID, "not_applicable")
        return []

    where = mapping.path.name if mapping.path is not None else "the Step 3 mapping"
    n_rows = int(len(df))
    issues: list[Issue] = []
    for target in targets:
        if target not in df.columns:
            # G4, first diagnosis: the mapping named sources and the column was never
            # written. The harmonization step for this target did not run.
            issues.append(Issue(
                block=BLOCK, check_id="declared_target_absent", variable=target,
                severity="error",
                message=(
                    f"The Step 3 mapping declares '{target}' and names the source "
                    f"variable(s) it is built from, but the harmonized dataset has no "
                    f"'{target}' column. The mapping claims a target the data does not "
                    f"carry."
                ),
                observed="column absent",
                expected="the declared target present with at least one non-missing value",
                denominator=n_rows,
                context_notes=f"declared in {where}",
            ))
            continue
        populated = non_missing_count(df[target])
        if populated == 0:
            # G4, second diagnosis: the column exists and holds nothing. The harmonization
            # ran and produced no value, which reads downstream as a legitimate all-missing
            # variable rather than as a failure.
            issues.append(Issue(
                block=BLOCK, check_id="declared_target_all_missing", variable=target,
                severity="error",
                message=(
                    f"The Step 3 mapping declares '{target}' and names the source "
                    f"variable(s) it is built from, but all {n_rows} records are missing "
                    f"for it. The mapping ran and produced nothing."
                ),
                observed=f"0 of {n_rows} records non-missing",
                expected="at least one non-missing value for a declared target",
                denominator=n_rows,
                context_notes=f"declared in {where}",
            ))
    return issues
