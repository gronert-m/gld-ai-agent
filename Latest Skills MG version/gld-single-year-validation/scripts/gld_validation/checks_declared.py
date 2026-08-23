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

C1, Wave 2b -- THE UNIVERSE-GATED EXEMPTION. The open risk the paragraph below used to
state ("a target whose universe is legitimately empty in this survey will block") is now
narrowed, and the narrowing is the fifth guard, not a replacement for G1-G4.

  G5  A ``declared_target_all_missing`` diagnosis is withdrawn -- and ONLY that diagnosis,
      never ``declared_target_absent`` -- when the target has a gate in the registry's
      ``universe_gates`` and that gate, evaluated against THIS RUN'S OWN harmonized data,
      is both usable and empty. The gates are registry data, curated in a diff, and are
      NOT writable by the AI that authors the mapping. That is the whole design: any
      exemption the checked party can author is an exemption it can use to silence its own
      failure.

      Fail closed at every step (the table is stated verbatim in the rule's
      ``universe_gates_reason``):

        1. no gate for this target                     -> block stands
        2. gate malformed (keys, types, vocabulary)    -> block stands
        3. gate column absent from the data            -> block stands
        4. gate column itself unpopulated              -> block stands  <-- ANTI-FORGERY
        5. gate column populated, zero records qualify -> EXEMPT + advisory finding
        6. gate column populated, N > 0 qualify        -> block stands, message names N

      Step 4 is the load-bearing rule. Gating target X on a column that was also left
      empty is exactly how an empty mapping would otherwise silence itself, so an
      unpopulated gate proves nothing and grants nothing.

      An exemption is never silent: it emits ``declared_target_universe_exempt``
      (severity ``review``) under its OWN advisory rule, which carries no ``content_block``
      key. No third blocking mechanism is created -- the exemption narrows the existing
      content-block channel on ``declared_targets_populated``, which is unchanged.

      KILL SWITCH: empty ``universe_gates`` in the registry and behaviour is bit-identical
      to the pre-C1 tree. The last-resort switch is still deleting ``"content_block"``.

Residual, still open (OQ-2): a target that is legitimately empty for a survey-specific
reason with no gate variable ("this province was not enumerated this year") still blocks.
That is deliberate. The answer is the kill switch plus a captured fixture, NOT a
mapping-authored ``expected_empty`` field, which would hand the exemption pen back to the
writer being checked.
"""

from __future__ import annotations

from dataclasses import dataclass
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

#: C1. The advisory rule the exemption reports under. It is a SEPARATE registry entry with
#: no ``content_block`` key, so an exemption is visible in the ledger and the findings CSV
#: without being able to block the run it exists to release. Never add this id to
#: ``FINDING_IDS``.
EXEMPT_CHECK_ID = "declared_target_universe_exempt"

#: The complete universe-gate vocabulary. THREE FORMS, AND IT MUST NOT GROW. A gate whose
#: key set is not exactly one of these is malformed, and malformed fails closed (step 2).
#:
#: MEASURED, and worth knowing before anyone seeds one: the ``nonmissing`` form can never
#: grant an exemption. Its universe is "the records where the gate column has a value", so
#: step 4 (the gate column must be populated) and step 5 (nobody may be in the universe)
#: are mutually exclusive. That is fail-closed and consistent -- if anyone answered the
#: screening question and the target is still empty, that IS the failure this check exists
#: for -- but a ``nonmissing`` gate is inert, not a safeguard. Nothing in the seed uses one.
#: Asserted in ``test_declared_targets.py``.
GATE_FORMS: tuple[frozenset[str], ...] = (
    frozenset({"column", "equals"}),
    frozenset({"column", "at_least"}),
    frozenset({"column", "nonmissing"}),
)

EVENTS = CheckEvents()


def reset_check_events() -> None:
    EVENTS.reset()


def get_check_events() -> list[dict[str, str]]:
    return EVENTS.events()


def _record_not_applicable() -> None:
    """THE LEDGER CONTRACT for C1, stated in the advisory rule's own ``notes``.

    Whenever this module cannot run its check at all, the advisory rule must read
    ``not_applicable`` too. No mapping means no exemption analysis was performed, and
    ``passed`` on the advisory row would claim that one was.
    """
    EVENTS.record(CHECK_ID, "not_applicable")
    EVENTS.record(EXEMPT_CHECK_ID, "not_applicable")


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


def present_mask(series: pd.Series) -> pd.Series:
    """Row-wise "this record carries a value", the mask behind ``non_missing_count``.

    Extracted for C1: the gate evaluator needs the same definition of "present" applied to
    the gate column, and two definitions of non-missing in one module is how an exemption
    quietly widens.
    """
    present = series.notna()
    if series.dtype == "object" or pd.api.types.is_string_dtype(series):
        try:
            text = series.astype("string").fillna("")
        except (TypeError, ValueError):
            return present
        present = present & (text.str.strip() != "")
    return present


def non_missing_count(series: pd.Series) -> int:
    """How many records actually carry a value for this target.

    ``notna`` alone is not enough. Stata writes a missing string as the empty string, so a
    string target that the harmonization never populated comes back as 14 rows of ``""`` --
    present to pandas, and empty to every human and every downstream user. Counting those
    as values is exactly the half-populated dataset this check exists to catch.
    """
    return int(present_mask(series).sum())


# ---------------------------------------------------------------------------
# C1: the universe gate evaluator (G5). Fail closed at every step.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GateVerdict:
    """What the gate for one target says, and the sentence that says why.

    ``exempt`` is the only field that changes the verdict; everything else exists so the
    finding -- advisory or blocking -- can name the evidence. ``reason`` is always
    populated, so a block that survived a gate explains which step of the fail-closed table
    it fell through.
    """

    exempt: bool
    reason: str
    column: str = ""
    condition: str = ""
    populated: int = 0
    qualifying: int = 0


def universe_gates(rules: list[dict[str, Any]] | Any) -> dict[str, Any]:
    """The registry's ``universe_gates`` object, or ``{}`` (the kill switch)."""
    gates = rule_options(rules, CHECK_ID).get("universe_gates")
    return gates if isinstance(gates, dict) else {}


def _is_number(value: Any) -> bool:
    """A real number. ``bool`` is excluded deliberately -- ``True`` is an ``int`` in Python
    and ``{"at_least": true}`` is a typo, not a threshold."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def gate_condition_text(gate: dict[str, Any]) -> str:
    """The gate as a reviewer would write it, for the message."""
    column = gate.get("column")
    if "equals" in gate:
        return f"{column} == {gate['equals']!r}"
    if "at_least" in gate:
        return f"{column} >= {gate['at_least']}"
    return f"{column} is non-missing"


def malformed_reason(gate: Any) -> str:
    """Why this gate is unusable, or ``""`` when it is one of the three legal forms.

    Every return here ends in the block standing. A typo must never silence a blocker, so
    the check is an EXACT key-set match against ``GATE_FORMS`` -- an extra key, a missing
    key or a misspelling all land here rather than being ignored.
    """
    if not isinstance(gate, dict):
        return f"the gate is a {type(gate).__name__}, not an object"
    keys = frozenset(gate)
    if keys not in GATE_FORMS:
        return (
            f"its key set {sorted(keys)} is not one of the three legal forms "
            f"(column+equals, column+at_least, column+nonmissing)"
        )
    if not isinstance(gate.get("column"), str) or not gate["column"].strip():
        return "'column' is not a non-empty string"
    if "equals" in gate and not (_is_number(gate["equals"]) or isinstance(gate["equals"], str)):
        return f"'equals' is a {type(gate['equals']).__name__}, not a number or a string"
    if "at_least" in gate and not _is_number(gate["at_least"]):
        return f"'at_least' is a {type(gate['at_least']).__name__}, not a number"
    if "nonmissing" in gate and gate["nonmissing"] is not True:
        return "'nonmissing' is only legal as true"
    return ""


def _qualifying_mask(series: pd.Series, present: pd.Series, gate: dict[str, Any]) -> pd.Series | None:
    """Which present records satisfy the gate, or ``None`` when the column cannot answer.

    ``None`` is a fail-closed outcome, not an error: a gate that asks ``njobs >= 2`` of a
    column holding no numbers has not been evaluated, and an unevaluated gate grants
    nothing.
    """
    if gate.get("nonmissing") is True:
        return present
    if "at_least" in gate:
        numeric = pd.to_numeric(series, errors="coerce")
        if not bool(numeric.notna().any()):
            return None
        return present & numeric.notna() & (numeric >= gate["at_least"])
    wanted = gate["equals"]
    numeric = pd.to_numeric(series, errors="coerce")
    wanted_numeric = pd.to_numeric(pd.Series([wanted]), errors="coerce").iloc[0]
    if pd.notna(wanted_numeric) and bool(numeric.notna().any()):
        # Numeric comparison when both sides read as numbers, so a float 1.0 column
        # satisfies ``equals: 1`` and a string "1" does too.
        return present & numeric.notna() & (numeric == wanted_numeric)
    try:
        text = series.astype("string").fillna("").str.strip()
    except (TypeError, ValueError):
        return None
    return present & (text == str(wanted).strip())


def evaluate_gate(df: pd.DataFrame, target: str, gates: dict[str, Any]) -> GateVerdict:
    """Steps 1-6 of the fail-closed table, in order. Only step 5 returns ``exempt=True``."""
    if target not in gates:
        return GateVerdict(False, "no universe gate is recorded for this target")
    gate = gates[target]
    problem = malformed_reason(gate)
    if problem:
        return GateVerdict(False, f"its universe gate is malformed ({problem})")
    column = str(gate["column"])
    condition = gate_condition_text(gate)
    if column not in df.columns:
        return GateVerdict(
            False,
            f"its universe gate ({condition}) cannot be evaluated: the harmonized dataset "
            f"has no '{column}' column",
            column=column, condition=condition,
        )
    series = df[column]
    present = present_mask(series)
    populated = int(present.sum())
    if populated == 0:
        # STEP 4, THE ANTI-FORGERY RULE. An unpopulated gate proves nothing. Gating an
        # empty target on a column that is also empty is precisely how a mapping that
        # produced nothing would otherwise silence itself.
        return GateVerdict(
            False,
            f"its universe gate ({condition}) proves nothing here: '{column}' is itself "
            f"entirely missing, so the universe it describes was never measured",
            column=column, condition=condition,
        )
    qualifying = _qualifying_mask(series, present, gate)
    if qualifying is None:
        return GateVerdict(
            False,
            f"its universe gate ({condition}) could not be evaluated against the values "
            f"'{column}' actually holds",
            column=column, condition=condition, populated=populated,
        )
    count = int(qualifying.sum())
    if count == 0:
        return GateVerdict(
            True,
            f"no record satisfies the declared universe ({condition}), measured on "
            f"{populated} populated '{column}' values in this survey",
            column=column, condition=condition, populated=populated,
        )
    return GateVerdict(
        False,
        f"{count} records satisfy the declared universe ({condition}) and none of them "
        f"carries a value",
        column=column, condition=condition, populated=populated, qualifying=count,
    )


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
        _record_not_applicable()
        return []

    mapping = find_mapping(survey_root)
    if not mapping:
        # G1. Absent, ambiguous or unparseable mapping. A missing mapping is not evidence
        # about the data; every standalone Step 5 run depends on this line.
        _record_not_applicable()
        return []

    targets = in_scope_targets(declared_targets(mapping), rules)
    if not targets:
        _record_not_applicable()
        return []

    gates = universe_gates(rules)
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
            #
            # G5 (C1) decides whether that is a failure or an empty universe, using ONLY
            # this run's own data. Every path but step 5 leaves the block standing.
            verdict = evaluate_gate(df, target, gates)
            if verdict.exempt:
                issues.append(Issue(
                    block=BLOCK, check_id=EXEMPT_CHECK_ID, variable=target,
                    severity="review",
                    message=(
                        f"The Step 3 mapping declares '{target}' and all {n_rows} records "
                        f"are missing for it, but its declared universe is empty in this "
                        f"survey: {verdict.reason}. The block is withdrawn and the "
                        f"exemption is recorded here so it is not invisible."
                    ),
                    observed=(
                        f"0 of {n_rows} records non-missing; 0 of {verdict.populated} "
                        f"populated '{verdict.column}' values satisfy {verdict.condition}"
                    ),
                    expected="a value for every record inside the declared universe",
                    denominator=n_rows,
                    context_notes=(
                        f"declared in {where}; universe gate {verdict.condition} from "
                        f"validation_rules.json (registry data, not mapping-authored)"
                    ),
                ))
                continue
            issues.append(Issue(
                block=BLOCK, check_id="declared_target_all_missing", variable=target,
                severity="error",
                message=(
                    f"The Step 3 mapping declares '{target}' and names the source "
                    f"variable(s) it is built from, but all {n_rows} records are missing "
                    f"for it. The mapping ran and produced nothing, and {verdict.reason}."
                ),
                observed=f"0 of {n_rows} records non-missing",
                expected="at least one non-missing value for a declared target",
                denominator=n_rows,
                context_notes=f"declared in {where}",
            ))
    return issues
