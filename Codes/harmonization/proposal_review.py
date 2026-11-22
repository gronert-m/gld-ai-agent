"""Persist and review one checked harmonization proposal.

The model session saves ``proposal.json`` and ``acceptance.json``.  A caller then
uses :mod:`proposal_runtime` to render, execute, and check that accepted
proposal.  This module owns the next boundary:

* save or verify the exact rendered block;
* save an aggregate-only result summary;
* save the deterministic checker report; and
* ask the person to approve, request another agent attempt, or skip.

If local execution, checking, or persistence stops before that checked review
exists, the module instead saves a value-free failure receipt.  That screen can
request a new agent attempt or pause, but it can never approve the failed run.

CHANGED (2026-09-30, GEO section run): an attempt of any active variable can
be reviewed. The variable comes from ``proposal.json``, and it must match the
folder ``variables/<variable>/attempts/<id>``. The lstatus files, texts and
card stay as they were. Another variable gets its own summary form, its own
card and the approval scope ``complete_result``.

Every artifact is create-once.  Re-entering the workflow verifies the bytes
already on disk rather than replacing them.  This makes interruption recovery
safe and keeps a later retry in a new attempt directory.  ``result.json`` never
contains row identifiers, source columns, or respondent-level output values.

CHANGED (2026-10-03, household list): one exception, at the owner's request.
A relationharm attempt also gets ``household-heads.csv`` (HOUSEHOLD_LIST),
with the hhid and the pid of each person that the head rule changed or
flagged. Owner, 2026-10-03: "the household id should he stored somewhere but
not in the output bec its too long but if i pull it up i should be able to
see the hhid." The file stays in the attempt folder. The run puts no value
of it in a payload, a prompt, a request or a screen line; the card shows its
name and its row count only.

CHANGED (2026-10-26, set to missing and screen layout). Owner, 2026-10-26:
"a s k c and m for missing" and "I want the outputs in the screen to have
some white space ... use bullet points or whatever". Every card that shows
[k] shows [m] after it. [m] saves missing.json (save_missing): the reason,
the row count and the identity of a result where every row is blank. It is
final like an approval. NOTES gives one bullet for each note
(notes_lines), and LOGIC gives each route its own lines with the result
first and one bullet for each "or" alternative (_question_lines).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import copy
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import tempfile
import textwrap
from typing import Any, Callable, Mapping, Sequence

try:
    from . import checker_layer, file_retry, override_rules, plan_page, proposal_runtime
    from . import route_chain, schema_catalog, source_labels
except ImportError:  # Direct script/test execution from Codes/harmonization.
    import checker_layer
    import file_retry
    import override_rules
    import plan_page
    import proposal_runtime
    import route_chain
    import schema_catalog
    import source_labels


VARIABLE = "lstatus"
RENDERED_BLOCK = "rendered-block.do"
RESULT_RECORD = "result.json"
# CHANGED (2026-10-02, direct instruction): the agent name of the [s] card
# conversation in task.json, and the NOTES line of its message.
CONVERSATION_AGENT = "card-conversation"
SET_BY_YOU = "set by you in the conversation: "
# CHANGED (2026-10-27, do-file notes): the NOTES tag of a do-file note of
# the person (do_file_note_lines).
DO_FILE_TAG = "do-file note"
# CHANGED (2026-10-27, do-file notes): the key of the do-file notes in a
# decision record (approval.json, skip.json, missing.json). The decision
# keeps the notes that the card showed, and the export writes those notes
# (decision_notes). A decision with no note has no such key, so its record
# keeps the bytes of before.
DECISION_NOTES = "do_file_notes"
CHECKER_RECORD = "checker.json"
LOCAL_FAILURE_RECORD = "local-failure.json"
APPROVAL_RECORD = "approval.json"
RETRY_RECORD = "retry.json"
SKIP_RECORD = "skip.json"
# CHANGED (2026-10-26, set to missing): the record of the key [m]. The
# person decides that the variable is missing in this survey. The decision
# is final like an approval, and the do-file writes the variable as missing.
# Owner, 2026-10-26: "Please add the set to missing option for every card…
# a s k c and m for missing… is what i mean".
MISSING_RECORD = "missing.json"
# CHANGED (2026-10-27, do-file notes): the saved reason keeps these words, so
# the decision files of before, the card log and the export summary keep
# working. The do-file placeholder names no person: it says "set to
# missing" (export_do.MISSING_WORDS).
MISSING_REASON = "set to missing by the reviewer"
DECISION_RECORDS = (APPROVAL_RECORD, RETRY_RECORD, SKIP_RECORD, MISSING_RECORD)
LINE_LIMIT = 99
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_ERROR_TYPE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}\Z")
_FAILURE_STAGES = frozenset({"execution", "check", "persistence"})
_SAFE_FAILURES = {
    "ProposalExecutionError": (
        "restricted_proposal_not_executable",
        "The accepted proposal could not be executed by the restricted labor-status "
        "interpreter. Revise it to use supported sources, conditions, and construction.",
    ),
    "ProposalRuntimeError": (
        "trusted_runtime_validation_failed",
        "The accepted proposal failed a trusted local rendering or runtime-context "
        "check. Revise the proposal so it matches the current payload and supported "
        "template construction.",
    ),
    "ProposalConstructionError": (
        "unsupported_proposal_construction",
        "The accepted proposal uses a construction that the restricted local "
        "runtime cannot execute. Revise the proposal to use supported operations.",
    ),
}
_DIAGNOSTIC_COUNTS = (
    "out_of_scope_rows",
    "scope_unknown_rows",
    "unresolved_route_rows",
    "no_true_route_rows",
    "unmapped_rows",
)
# Question-state counts from the shared route walk. A result saved before
# these counts existed does not have them, so they are optional on read.
_ROUTE_STATE_COUNTS = (
    "applicable_missing_rows",
    "structural_skip_rows",
    "unresolved_applicability_rows",
    "later_route_rows",
)
_AGE_GATE_STATUSES = frozenset({"applied", "pending_dependencies"})
# CHANGED (2026-10-04, lstatus fix A3, F20): True in the diagnostics of a
# result whose route counts leave out the rows that the labor-age rule set
# to missing (proposal_executor.execute_lstatus). A result saved before has
# no key, and its route table keeps the form of before.
_AFTER_RULE = "route_counts_after_rule"

_LABELS = {
    1: "Employed",
    2: "Unemployed",
    3: "Outside the labor force",
}
_STRATEGIES = {
    "verified_gld_variable_retained": "verified supplied GLD variable",
    "direct_copy": "direct copy",
    "recode_or_standardize": "recode or standardize",
    "multi_question_construction": "questionnaire routing",
    "fixed_value_or_metadata": "fixed value or metadata",
    "derived_formula": "derived formula",
    "range_or_bracket_imputation": "range or bracket imputation",
    "crosswalk_or_classification": "classification or crosswalk",
}


class ProposalReviewError(RuntimeError):
    """The review artifacts are incomplete, changed, or internally inconsistent."""


@dataclass(frozen=True)
class ResumeState:
    """The durable stage reached by one attempt.

    ``next_action`` is one of ``proposal``, ``acceptance``, ``execution``,
    ``result``, ``checker``, ``review``, ``failure_review``, or ``complete``.
    A complete state names an ``approve`` or ``retry`` decision. A saved skip
    deliberately reopens the same result or local-failure review on the next
    run. ``failure_stage`` is populated only for a local failure review.
    """

    attempt_root: Path
    next_action: str
    decision: str | None = None
    decision_path: Path | None = None
    failure_stage: str | None = None


@dataclass(frozen=True)
class ReviewDecision:
    """One saved answer or pause from a result or local-failure review."""

    decision: str
    path: Path | None
    instructions: str | None = None
    approval_scope: str | None = None
    failed_attempt: bool = False


@dataclass(frozen=True)
class VersionPair:
    """The version that code sets for the card of its partner.

    Added (2026-10-04, build D2b, item 6 of BUILD-PLAN.md section D: "The
    version pairs on one card"). Owner, 2026-10-04: "1 2 6 7 ... I think
    pretty much they are all important". ``attempt`` is the version attempt
    that code wrote and checked for this partner attempt, or None when code
    cannot set the version; ``reason`` then says why, and the version keeps
    its own card. ``value`` is the version, ``source`` the words of its
    source ("the codes", "the declared version", "the documentation" or
    "the crosswalk table"),
    ``basis`` and ``flag`` the words of the version rule, and ``status`` the
    checker status of the version result."""

    variable: str
    attempt: Path | None
    value: str | None = None
    source: str = "the codes"
    basis: str = ""
    flag: str | None = None
    status: str | None = None
    reason: str | None = None

    @property
    def decided_with_partner(self) -> bool:
        """True when one decision on the partner card decides the version."""
        return self.attempt is not None and self.status in {"pass", "review"}


COMPLETE_LSTATUS_RESULT = "complete_lstatus_result"
LSTATUS_ROUTING_PENDING_AGE = "lstatus_routing_pending_labor_age_rule"
# CHANGED (2026-09-30, GEO section run): the approval scope of a variable
# other than lstatus.
COMPLETE_RESULT = "complete_result"
# The diagnostics of a result of another variable, and its summary forms.
_VARIABLE_DIAGNOSTICS = ("out_of_scope_rows", "scope_unknown_rows",
                         "unmapped_rows")
# CHANGED (2026-09-30, household fill): the counts of a household fill. A
# result of a proposal with a fill holds them, and no other result does.
_HOUSEHOLD_FILL = "household_fill"
# CHANGED (2026-09-30, universe rule): the people outside the universe with
# a value in a counted source column. A result saved before the rule has no
# count, and its card says "not counted".
_ANSWERED_ANYWAY = "answered_anyway_rows"
# CHANGED (2026-10-01, B2 new constructions): the codes whose division
# depends on the pad direction, for a pad_two_digit result whose width no
# evidence decides. Codes and whole counts only.
# CHANGED (2026-11-14, card text is never cut): every code. The record
# held at most 20 codes.
_PAD_DIRECTION = "pad_direction"
# CHANGED (2026-10-04, build D2b): the counts of a crosswalk result
# (constructions.crosswalk_summary): codes and whole counts only, every
# code of each list (CHANGED 2026-11-14, card text is never cut: it was
# at most 12 codes). Owner, 2026-10-04: "1 2 6 7 ... I think pretty much
# they are all important". A crosswalk result holds them, and no other
# result does.
_CROSSWALK = "crosswalk"
_CROSSWALK_GROUPS = ("one_target", "split", "not_in_table")
# CHANGED (2026-10-08, the arithmetic operation): the counts of an arithmetic
# result (constructions.arithmetic_summary): the people of each blank
# reason, the people that the template lines cleared, and for each column
# of the blank rule zero the people whose blank answer counted as 0. Counts
# and column names only. An arithmetic result holds them, and no other
# result does. They are the constructions constants (a test keeps the two
# equal; this module does not import constructions).
_ARITHMETIC = "arithmetic"
_ARITHMETIC_BLANKS = ("missing_code", "every_blank", "part_blank", "zero_divisor",
                      "too_large", "template_line")
_COUNTED_AS_ZERO = "counted_as_zero"
_HOUSEHOLD_FILL_KEYS = frozenset({"keys", "key_unique",
                                  *checker_layer.HOUSEHOLD_FILL_COUNTS})
# CHANGED (2026-10-02, build D head rule): the counts of the head rule of
# relationharm (checker_layer.household_head). A relationharm result with a
# construction holds them, and no other result does. A result saved before
# the rule has none.
_HOUSEHOLD_HEAD = "household_head"
# CHANGED (2026-10-03, household list): the summary of the relationharm
# codes before the head rule (the "before" column of NUMBERS), and the file
# of the people that the rule changed or flagged. Owner, 2026-10-03: "I
# thinks its better to present it like that before the code and after the
# code, the household id should he stored somewhere but not in the output".
# A new relationharm result holds both. A result saved before 2026-10-03
# has neither, and its card keeps one count column.
_HEAD_BEFORE = "household_head_before"
HOUSEHOLD_LIST = "household-heads.csv"
# The key of the executor display that holds the rows of the file. It never
# reaches result.json (_variable_diagnostics copies named counts only).
_HOUSEHOLD_LIST_ROWS = "household_list"
# CHANGED (2026-10-03, household list, fixer): the key of result.json that
# holds the pointer to household-heads.csv (its name and its SHA-256), as
# "rendered_block" holds the pointer to rendered-block.do. A result with the
# summary before the head rule has it. The card compares the hash with the
# file and gives a fail line when the file changed.
_HOUSEHOLD_LIST_POINTER = "household_heads"
# CHANGED (2026-10-04, routes for every category variable): the route counts
# of a route result of a category variable other than lstatus, and the
# patterns of the people whom no route fits. A result of another
# construction has none of them.
_ROUTE_COUNTS = "route_counts"
_ROUTE_ROWS = ("unresolved_route_rows", "no_true_route_rows")
_ROUTE_MISSES = "route_misses"
# CHANGED (2026-10-05, the number routes): the people of each route of a
# number route variable that takes a column whose value is blank
# (proposal_executor.ROUTE_BLANK), one count for each such route. A route
# result of a number route variable holds it, and no other result does.
_ROUTE_BLANK = "route_blank_rows"
# CHANGED (2026-10-04, the route table after the template lines): the
# people that each fixed template line cleared after a route, on a route
# result (proposal_executor._template_cleared). A result has the key only
# when a line cleared people, and its route counts are then counted after
# the lines. The arity of each kind of rule of template_adapter.fixed_rules.
_TEMPLATE_CLEARED = "template_cleared"
# CHANGED (2026-10-08, the lstatus universe): the template line "lstatus !=
# k" of a route result and the people outside its group whose scope is true
# or unknown (proposal_executor.TEMPLATE_UNIVERSE). They count among the
# people outside the universe (out_of_scope_rows). The run walks no route
# for them, so the route counts hold only the people of the group. Check
# round 1: a result of any construction can hold it.
_TEMPLATE_UNIVERSE = "template_universe"
# CHANGED (2026-10-04, the route table after the head rule): the counts of
# the people whose code the head rule changed, on a relationharm route
# result (proposal_executor._head_rule_rows, checker_layer.HEAD_RULE_ROWS).
# A result has the key only when the rule changed people, and its route
# counts are then counted after the rule.
_HEAD_RULE_ROWS = "head_rule_rows"
# CHANGED (2026-10-08, the education-age rule): and the rule of the section
# "Correction min age" (template_adapter.education_age_rules).
# CHANGED (2026-11-14, lstatus residual): and the residual of lstatus
# (template_adapter.residual_rules).
# CHANGED (2026-11-14, text weight): and the rule of 0 or less of a weight
# (template_adapter.not_positive_rules).
_RULE_ARITY = {"ne": 3, "missing": 2, "labor_age": 1, "labor_age_known": 1,
               "education_age": 1, "labor_residual": 1, "not_positive": 2}
# Added (2026-11-14, text weight): the counts of a weight result
# (proposal_executor.NUMBER_READS and NOT_POSITIVE_ROWS). number_reads names
# each text source that was read as a number, with its texts that are not a
# number. not_positive_rows counts the weights of 0 or less that became
# missing. Counts and trusted column names only.
_NUMBER_READS = "number_reads"
_NOT_POSITIVE_ROWS = "not_positive_rows"
# Added (2026-11-14, lstatus residual): the people that the residual gave 3
# (proposal_executor.execute_lstatus). A result has the key only when the
# residual gave 3 to some people.
_RESIDUAL_ROWS = "residual_rows"
# Added (2026-11-14, residual outside the universe): of these people, the
# people outside the universe and the people with an unknown scope. The
# counts out_of_scope_rows and scope_unknown_rows still hold them, but they
# are not blank. A result has each key only above 0.
_RESIDUAL_OUTSIDE = "residual_outside_rows"
_RESIDUAL_UNKNOWN = "residual_unknown_rows"
# The row of the route table and the LOGIC words of the residual.
RESIDUAL_ROW = "outside the labor force (no route 1 or 2, age >= minlaborage)"
RESIDUAL_WHEN = "missing(lstatus) & age >= minlaborage & !missing(age)"
RESIDUAL_MEANING = ("Code gives 3 to each person with no 1 or 2 and a known age "
                    "of minlaborage or more.")
_RULE_INPUT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,31}\Z")
# CHANGED (2026-10-04, the minimum ages): the data minimum of minlaborage
# and ed_mod_age (proposal_executor.data_minimum).
_DATA_MINIMUM = "data_minimum"
_DATA_MINIMUM_STATUSES = frozenset({"counted", "no_column", "no_age", "absent",
                                    "no_answer"})
# CHANGED (2026-10-04, routes build, additions C and D): the classification
# of the find (route_chain.classification_record) and the counts of the data
# steps of a chain from the data (route_chain.step_counts).
CLASSIFICATION = "classification"
_CHAIN_STEPS = "chain_steps"
_STEP_STATUSES = frozenset({"skip", "no_skip", "above", "no_column"})
_SUMMARY_KEYS = {
    "codes": {"form", "total_rows", "distribution", "unexpected_rows"},
    "values": {"form", "total_rows", "distribution", "missing_rows"},
    "counts": {"form", "total_rows", "distinct_values", "missing_rows"},
    # CHANGED (2026-10-01, B2 new constructions): the weight card (spec S5).
    "weights": {"form", "total_rows", "positive_rows", "zero_rows",
                "below_zero_rows", "missing_rows", "weight_sum"},
    # CHANGED (2026-10-01, B2 new constructions, stage 3): the numbers card
    # (spec S6): one count per value (12 values or fewer), or the bands, the
    # flags and the statistics.
    "numbers": {"form", "total_rows", "missing_rows", "distinct_values",
                "values", "bands", "flags", "stats"},
}
_NUMBER_STATS = ("mean", "median", "min", "max", "sd")
# CHANGED (2026-10-02, domain flag): "outside" is a value outside the GLD
# domain (for example an age above the cap). Its line is the type_domain
# flag line of the card.
_FLAG_KINDS = frozenset({"impossible", "implausible", "outside"})
_WEIGHT_COUNTS = ("positive_rows", "zero_rows", "below_zero_rows", "missing_rows")


def _canonical_json(value: Any) -> bytes:
    try:
        text = json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        ) + "\n"
    except (TypeError, ValueError, RecursionError) as error:
        raise ProposalReviewError("A review artifact is not valid JSON") from error
    return text.encode("utf-8")


def _canonical_revision(value: Mapping[str, Any]) -> str:
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as error:
        raise ProposalReviewError("A review record cannot be fingerprinted") from error
    return hashlib.sha256(encoded).hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _valid_utc_timestamp(value: Any) -> bool:
    if (not isinstance(value, str) or not value or len(value) > 64
            or any(character < " " or character == "\x7f" for character in value)):
        return False
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() == timezone.utc.utcoffset(None)


def _safe_error_type(error: BaseException) -> str:
    """Return an exception class name without retaining its message or arguments."""
    name = type(error).__name__
    return name if _ERROR_TYPE.fullmatch(name) else "RunFailure"


# Added (2026-11-14, text weight): the optional key reason of
# local-failure.json. It holds the fixed words of a refusal of a column that
# is not a number, with a trusted column name
# (proposal_runtime.construction_reason). The card and the agent show it.
_FAILURE_REASON_KEY = "reason"
_FAILURE_REASON = re.compile(
    r"The (?:formula column|weight source) [A-Za-z_][A-Za-z0-9_]{0,31} is not "
    r"(?:a number column|numeric)\.(?: It is a text column\.)?")


def _failure_reason(failure: Mapping[str, Any] | None) -> str:
    """The reason of a local failure, with a space before it, or ""."""
    reason = failure.get(_FAILURE_REASON_KEY) if isinstance(failure, Mapping) else None
    return " " + reason if isinstance(reason, str) else ""


def _safe_failure_details(error: BaseException, stage: str,
                          variable: str = VARIABLE) -> tuple[str, str]:
    """Return locally authored feedback without retaining exception text."""
    error_type = _safe_error_type(error)
    if error_type in _SAFE_FAILURES:
        code, text = _SAFE_FAILURES[error_type]
        if variable != VARIABLE:
            text = text.replace("restricted labor-status interpreter",
                                "restricted interpreter")
        return code, text
    return (
        f"local_{stage}_failed",
        "A local post-proposal step failed. Review the proposal structure and the "
        "trusted inputs for this stage before starting another model attempt.",
    )


def _link_like(path: Path) -> bool:
    junction = getattr(path, "is_junction", None)
    return path.is_symlink() or bool(junction and junction())


def _attempt_root(path: Path | str) -> Path:
    root = Path(path).absolute()
    if not root.is_dir():
        raise ProposalReviewError("The proposal attempt folder does not exist")
    confinement = next(
        (item for item in (root, *root.parents) if item.name == "harmonization"),
        None,
    )
    if confinement is not None:
        try:
            relative = root.relative_to(confinement)
        except ValueError:
            raise ProposalReviewError(
                "The proposal attempt leaves Work/harmonization"
            ) from None
        current = confinement
        for part in relative.parts:
            current = current / part
            if current.exists() and _link_like(current):
                raise ProposalReviewError(
                    "The proposal attempt path contains a symlink or junction"
                )
        try:
            root.resolve(strict=True).relative_to(confinement.resolve(strict=True))
        except (OSError, ValueError):
            raise ProposalReviewError(
                "The proposal attempt resolves outside Work/harmonization"
            ) from None
    elif _link_like(root):
        raise ProposalReviewError(
            "The proposal attempt folder cannot be a symlink or junction"
        )
    return root


def _artifact_path(root: Path, name: str) -> Path:
    if Path(name).name != name or name in {"", ".", ".."}:
        raise ProposalReviewError("A review artifact name is unsafe")
    path = root / name
    if path.exists() and _link_like(path):
        raise ProposalReviewError(f"{name} cannot be a symlink or junction")
    return path


def _write_immutable(path: Path, content: bytes) -> None:
    """Create ``path`` atomically, or verify an identical existing artifact.

    A fully flushed temporary file is hard-linked into place.  The link is an
    atomic no-clobber operation on both NTFS and POSIX filesystems.  If another
    process already created the artifact, its exact bytes must match.
    """
    if path.exists():
        if path.read_bytes() != content:
            raise ProposalReviewError(
                f"{path.name} already exists with different content; "
                "start a new attempt instead of replacing it"
            )
        return
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            file_retry.link(temporary, path)
        except FileExistsError:
            if path.read_bytes() != content:
                raise ProposalReviewError(
                    f"{path.name} was concurrently created with different content"
                ) from None
        try:
            directory = os.open(path.parent, os.O_RDONLY)
        except OSError:
            directory = None
        if directory is not None:
            try:
                os.fsync(directory)
            except OSError:
                pass
            finally:
                os.close(directory)
    finally:
        file_retry.remove(temporary)


def _write_json_immutable(path: Path, value: Mapping[str, Any]) -> None:
    _write_immutable(path, _canonical_json(value))


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ProposalReviewError(f"{path.name} is not a readable JSON object") from error
    if not isinstance(value, dict):
        raise ProposalReviewError(f"{path.name} must contain one JSON object")
    return value


def _pointer(path: Path) -> dict[str, str]:
    return {"ref": path.name, "sha256": _sha256(path)}


def _verify_pointer(root: Path, pointer: Any, expected_name: str) -> Path:
    if not isinstance(pointer, Mapping) or set(pointer) != {"ref", "sha256"}:
        raise ProposalReviewError(f"The pointer to {expected_name} is malformed")
    if pointer.get("ref") != expected_name:
        raise ProposalReviewError(f"The pointer to {expected_name} names another file")
    expected_hash = pointer.get("sha256")
    if not isinstance(expected_hash, str) or not _SHA256.fullmatch(expected_hash):
        raise ProposalReviewError(f"The pointer to {expected_name} has an invalid hash")
    path = _artifact_path(root, expected_name)
    if not path.is_file():
        raise ProposalReviewError(f"{expected_name} is missing")
    if _sha256(path) != expected_hash:
        raise ProposalReviewError(f"{expected_name} changed after it was recorded")
    return path


@lru_cache(maxsize=1)
def _active_variables() -> frozenset[str]:
    return frozenset(schema_catalog.catalog_scopes()["active"])


def _folder_variable(root: Path) -> str | None:
    """<name> of an attempt path .../variables/<name>/attempts/<id>, or None."""
    if root.parent.name == "attempts" and root.parent.parent.parent.name == "variables":
        return root.parent.parent.name
    return None


def _checked_variable(root: Path, variable: Any) -> str:
    """The attempt's variable after two checks: it is an active catalog
    variable, and the attempt folder names the same variable."""
    if not isinstance(variable, str) or variable not in _active_variables():
        raise ProposalReviewError("proposal.json names no active GLD variable")
    folder = _folder_variable(root)
    if folder is not None and folder != variable:
        raise ProposalReviewError(
            "proposal.json belongs to another variable than its attempt folder")
    return variable


def _attempt_variable(root: Path) -> str:
    """The variable of one attempt, read from its proposal.json.

    An attempt without proposal.json takes the variable of its folder, or
    lstatus when the path has no variable folder.
    """
    path = _artifact_path(root, "proposal.json")
    if path.exists():
        return _checked_variable(root, _read_json(path).get("variable"))
    return _checked_variable(root, _folder_variable(root) or VARIABLE)


def _accepted_proposal(root: Path) -> dict[str, Any] | None:
    proposal_path = _artifact_path(root, "proposal.json")
    acceptance_path = _artifact_path(root, "acceptance.json")
    if not proposal_path.exists():
        if acceptance_path.exists():
            raise ProposalReviewError("acceptance.json exists without proposal.json")
        return None
    proposal = _read_json(proposal_path)
    variable = _checked_variable(root, proposal.get("variable"))
    if not acceptance_path.exists():
        return proposal
    acceptance = _read_json(acceptance_path)
    if acceptance.get("status") != "accepted" or acceptance.get("variable") != variable:
        raise ProposalReviewError(
            f"acceptance.json is not an accepted {variable} receipt")
    _verify_pointer(root, acceptance.get("proposal"), "proposal.json")
    return proposal


def _summary_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _check_text_values(values: Any, distinct: int, rows: int,
                       problem: Exception) -> None:
    """Refuse the "values" of a counts summary unless it holds one entry
    for each distinct value, each a short text (short_text_values) with
    at least one row, and the rows add up to the rows with a value.
    Added (2026-10-02, short text table)."""
    if not isinstance(values, list) or len(values) != distinct \
            or any(not isinstance(item, Mapping)
                   or set(item) != {"value", "rows"}
                   or not _summary_count(item.get("rows"))
                   or item["rows"] < 1 for item in values):
        raise problem
    try:
        from . import proposal_executor  # noqa: PLC0415
    except ImportError:  # Direct script/test execution.
        import proposal_executor  # noqa: PLC0415
    texts = [item["value"] for item in values]
    if not proposal_executor.short_text_values(texts) \
            or len(set(texts)) != len(texts) \
            or sum(item["rows"] for item in values) != rows:
        raise problem


def _check_variable_summary(summary: Any, variable: str,
                            proposal: Mapping[str, Any]) -> None:
    """Refuse a result summary of another variable than lstatus that does
    not have its exact form.

    ``codes`` must list the contract codes and labels, ``values`` may list
    only mapping targets of proposal.json, and every count must add up.
    """
    problem = ProposalReviewError(
        f"result.json does not contain the {variable} aggregate summary")
    knowledge = (checker_layer.contract(variable) or {}).get("x-gld") or {}
    labels = knowledge.get("value_labels") if isinstance(knowledge, Mapping) else None
    labels = labels if isinstance(labels, list) else []
    if not isinstance(summary, Mapping):
        raise problem
    form = summary.get("form")
    # CHANGED (2026-10-02, short text table): the counts form of a short
    # text result also holds "values". A summary saved before has none.
    keys = set(summary) - ({"values"} if form == "counts" else set())
    if form not in _SUMMARY_KEYS or keys != _SUMMARY_KEYS[form] \
            or (form == "codes") != bool(labels) \
            or not _summary_count(summary.get("total_rows")):
        raise problem
    total = summary["total_rows"]
    if form == "weights":
        # CHANGED (2026-10-01, B2 new constructions): weight and weight_q
        # only; the four counts add up and the sum is a finite number.
        weight_sum = summary.get("weight_sum")
        if variable not in schema_catalog.WEIGHT_VARIABLES \
                or not all(_summary_count(summary.get(key)) for key in _WEIGHT_COUNTS) \
                or sum(summary[key] for key in _WEIGHT_COUNTS) != total \
                or isinstance(weight_sum, bool) \
                or not isinstance(weight_sum, (int, float)) \
                or not math.isfinite(weight_sum):
            raise problem
        return
    if variable in schema_catalog.WEIGHT_VARIABLES:
        raise problem
    if form == "numbers":
        _check_numbers_summary(summary, variable, problem)
        return
    if form == "counts":
        distinct, missing = summary.get("distinct_values"), summary.get("missing_rows")
        if not _summary_count(distinct) or not _summary_count(missing) \
                or missing > total or distinct > total - missing:
            raise problem
        if "values" in summary:
            _check_text_values(summary["values"], distinct, total - missing,
                               problem)
        return
    distribution = summary.get("distribution")
    if not isinstance(distribution, list):
        raise problem
    rows = 0
    for item in distribution:
        if not isinstance(item, Mapping) or not _summary_count(item.get("rows")) \
                or isinstance(item.get("percent"), bool) \
                or not isinstance(item.get("percent"), (int, float)):
            raise problem
        rows += item["rows"]
    if form == "codes":
        expected = [(item.get("value"), item.get("label")) for item in labels
                    if isinstance(item, Mapping)] + [(None, "Missing")]
        found = [(item.get("code"), item.get("label")) for item in distribution]
        if any(set(item) != {"code", "label", "rows", "percent"}
               for item in distribution) \
                or len(found) != len(expected) \
                or any(isinstance(code, bool) or code != want or label != text
                       for (code, label), (want, text) in zip(found, expected)) \
                or not _summary_count(summary.get("unexpected_rows")) \
                or rows + summary["unexpected_rows"] != total:
            raise problem
        return
    construction = proposal.get("construction")
    mapping = construction.get("mapping") if isinstance(construction, Mapping) \
        and construction.get("strategy") == "recode_or_standardize" else None
    targets = {item.get("target") for item in mapping or []
               if isinstance(item, Mapping) and isinstance(item.get("target"), str)}
    values = [item.get("value") for item in distribution]
    if any(set(item) != {"value", "rows", "percent"} for item in distribution) \
            or any(not isinstance(value, str) or value not in targets
                   for value in values) \
            or len(set(values)) != len(values) \
            or not _summary_count(summary.get("missing_rows")) \
            or rows + summary["missing_rows"] != total:
        raise problem


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(value)


def _check_numbers_summary(summary: Mapping[str, Any], variable: str,
                           problem: ProposalReviewError) -> None:
    """Refuse a numbers summary that does not have its exact form.

    Added (2026-10-01, B2 new constructions, stage 3). The variable is a
    number with no contract value labels. Either ``values`` holds at most 12
    rows and the other three parts are null, or ``values`` is null and the
    bands, the flags and the statistics are present. The rows and the
    missing rows add up to the total."""
    knowledge = (checker_layer.contract(variable) or {}).get("x-gld") or {}
    if not str(knowledge.get("data_type") or "").startswith("numeric"):
        raise problem
    total, missing = summary["total_rows"], summary.get("missing_rows")
    distinct = summary.get("distinct_values")
    if not _summary_count(missing) or not _summary_count(distinct) or missing > total:
        raise problem
    values, bands = summary.get("values"), summary.get("bands")
    flags, stats = summary.get("flags"), summary.get("stats")
    if values is not None:
        if bands is not None or flags is not None or stats is not None \
                or not isinstance(values, list) or len(values) > 12 \
                or len(values) != distinct:
            raise problem
        for item in values:
            if not isinstance(item, Mapping) or set(item) != {"value", "rows"} \
                    or not _finite(item.get("value")) \
                    or not _summary_count(item.get("rows")):
                raise problem
        if sum(item["rows"] for item in values) + missing != total:
            raise problem
        return
    if not isinstance(bands, list) or not bands or not isinstance(flags, list) \
            or not isinstance(stats, Mapping) or set(stats) != set(_NUMBER_STATS):
        raise problem
    for item in bands:
        if not isinstance(item, Mapping) or set(item) != {"label", "rows"} \
                or not isinstance(item.get("label"), str) \
                or not _summary_count(item.get("rows")):
            raise problem
    for item in flags:
        if not isinstance(item, Mapping) or set(item) != {"label", "kind", "rows"} \
                or not isinstance(item.get("label"), str) \
                or item.get("kind") not in _FLAG_KINDS \
                or not _summary_count(item.get("rows")):
            raise problem
    if any(stats[name] is not None and not _finite(stats[name])
           for name in _NUMBER_STATS):
        raise problem
    if sum(item["rows"] for item in [*bands, *flags]) + missing != total:
        raise problem


def _fill_keys(proposal: Mapping[str, Any]) -> list[Any] | None:
    """The household key names of the proposal, or None without a fill."""
    construction = proposal.get("construction")
    fill = construction.get("household_fill") \
        if isinstance(construction, Mapping) else None
    if not isinstance(fill, Mapping):
        return None
    keys = fill.get("key_source_ids")
    return list(keys) if isinstance(keys, list) else []


def _check_household_fill(diagnostics: Mapping[str, Any],
                          proposal: Mapping[str, Any]) -> None:
    """The fill counts exist exactly when the proposal has a fill.

    They hold the key names of the proposal, three counts and key_unique."""
    keys = _fill_keys(proposal)
    held = diagnostics.get(_HOUSEHOLD_FILL)
    problem = ProposalReviewError(
        "result.json does not contain valid household fill counts")
    if keys is None:
        if _HOUSEHOLD_FILL in diagnostics:
            raise problem
        return
    if not isinstance(held, Mapping) or set(held) != _HOUSEHOLD_FILL_KEYS \
            or held.get("keys") != keys \
            or type(held.get("key_unique")) is not bool \
            or not all(_summary_count(held.get(name))
                       for name in checker_layer.HOUSEHOLD_FILL_COUNTS):
        raise problem


def _check_household_head(diagnostics: Mapping[str, Any],
                          proposal: Mapping[str, Any], *,
                          required: bool = False) -> None:
    """The head counts belong to a relationharm result with a construction.

    Added (2026-10-02, build D head rule). They hold the whole counts of
    checker_layer.HOUSEHOLD_HEAD_COUNTS, and the counts must agree: each
    household with no head gets one new head, and each household with two
    or more heads gives one head or more to 5. ``required`` is True for a
    new result. A result saved before the rule may have no counts."""
    problem = ProposalReviewError(
        "result.json does not contain valid household head counts")
    applies = proposal.get("variable") == "relationharm" \
        and isinstance(proposal.get("construction"), Mapping)
    if _HOUSEHOLD_HEAD not in diagnostics:
        if applies and required:
            raise problem
        return
    held = diagnostics[_HOUSEHOLD_HEAD]
    names = checker_layer.HOUSEHOLD_HEAD_COUNTS
    if not applies or not isinstance(held, Mapping) or set(held) != set(names) \
            or not all(_summary_count(held.get(name)) for name in names):
        raise problem
    decided = (held["no_head_households"] + held["multiple_head_households"]
               + held["no_relationship_households"])
    if decided > held["households"] \
            or held["new_heads"] != held["no_head_households"] \
            or held["heads_to_other"] < held["multiple_head_households"] \
            or held["tied_households"] > (held["no_head_households"]
                                          + held["multiple_head_households"]):
        raise problem


def _code_rows(summary: Mapping[str, Any]) -> dict[Any, int]:
    """The rows of each code of a codes summary, with None for Missing and
    "other" for the values outside the codes."""
    rows = {item["code"]: item["rows"] for item in summary["distribution"]}
    rows["other"] = summary["unexpected_rows"]
    return rows


def _rows_fit_head_before(before: Mapping[str, Any], summary: Mapping[str, Any],
                          rows: Sequence[Sequence[str]]) -> bool:
    """True when the rows of household-heads.csv turn the summary before the
    head rule into the result summary exactly.

    Added (2026-10-03, household list, fixer). For each code, and for
    Missing and the values outside the codes, the count before the rule
    equals the count after it, plus the rows whose "before" holds the code,
    minus the rows whose "after" holds it. A row of a household with no
    value has "" on both sides, and a kept head has 1 on both sides, so
    they change no count. Codes and counts only; no id is read."""
    was, now = _code_rows(before), _code_rows(summary)
    texts = {checker_layer.list_text(code): code for code in (*was, *now)
             if code is not None and code != "other"}
    change: dict[Any, int] = {}
    for row in rows:
        for text, step in ((row[2], 1), (row[3], -1)):
            code = None if text == "" else texts.get(text, "other")
            change[code] = change.get(code, 0) + step
    return all(was.get(code, 0) == now.get(code, 0) + change.get(code, 0)
               for code in {*was, *now, *change})


def _check_head_before(diagnostics: Mapping[str, Any],
                       summary: Mapping[str, Any], variable: str,
                       proposal: Mapping[str, Any], *,
                       required: bool = False,
                       rows: Sequence[Sequence[str]] | None = None) -> None:
    """The summary of the codes before the head rule belongs to a result
    with head counts, and it agrees with the result and the counts.

    Added (2026-10-03, household list). It has the codes form of the
    result and the same total. The rule moves people to code 1 (the new
    heads) and from code 1 to code 5 (the other heads), so code 1 changes
    by new_heads - heads_to_other, code 5 gains at most heads_to_other, and
    no other code gains. ``required`` is True for a new result.

    CHANGED (2026-10-03, household list, fixer): with the ``rows`` of
    household-heads.csv in hand, the check is exact (_rows_fit_head_before):
    each count before the rule equals the count after it, plus the rows
    that leave the code and minus the rows that come to it. Without the
    rows, the bounds above stay the check."""
    problem = ProposalReviewError(
        "result.json does not contain a valid summary before the head rule")
    if _HEAD_BEFORE not in diagnostics:
        if required and _HOUSEHOLD_HEAD in diagnostics:
            raise problem
        return
    before = diagnostics[_HEAD_BEFORE]
    heads = diagnostics.get(_HOUSEHOLD_HEAD)
    if not isinstance(heads, Mapping) or not isinstance(before, Mapping) \
            or before.get("total_rows") != summary.get("total_rows"):
        raise problem
    # relationharm has contract value labels, so the check allows the codes
    # form only, as for the result summary.
    _check_variable_summary(before, variable, proposal)
    was, now = _code_rows(before), _code_rows(summary)
    head = checker_layer.HEAD_CODE
    other = checker_layer.OTHER_RELATIVES_CODE
    if now.get(head, 0) - was.get(head, 0) \
            != heads["new_heads"] - heads["heads_to_other"] \
            or now.get(other, 0) - was.get(other, 0) > heads["heads_to_other"] \
            or any(now[code] > was[code] for code in now
                   if code not in (head, other)):
        raise problem
    if rows is not None and not _rows_fit_head_before(before, summary, rows):
        raise problem


def read_household_list(path: Path) -> list[tuple[str, ...]]:
    """The rows of one household-heads.csv, after its header.

    Added (2026-10-03, household list). A file with another header or a row
    of another length raises ValueError. The caller never prints a row."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        if tuple(next(reader, ())) != checker_layer.HOUSEHOLD_LIST_HEADER:
            raise ValueError("household-heads.csv has another header")
        rows = [tuple(row) for row in reader]
    if any(len(row) != len(checker_layer.HOUSEHOLD_LIST_HEADER) for row in rows):
        raise ValueError("A household-heads.csv row has another length")
    return rows


def _household_list_bytes(rows: Sequence[Sequence[str]]) -> bytes:
    """The bytes of household-heads.csv: the header, then one row a line,
    UTF-8 with "\\n" line ends."""
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(checker_layer.HOUSEHOLD_LIST_HEADER)
    writer.writerows(rows)
    return text.getvalue().encode("utf-8")


def _household_list_rows(display: Mapping[str, Any],
                         diagnostics: Mapping[str, Any]) -> list[tuple[str, ...]]:
    """The rows of household-heads.csv from the executor display, after two
    checks: each row has the form of the file, and the rows give the head
    counts of result.json.

    Added (2026-10-03, household list). Owner, 2026-10-03: "if i pull it up
    i should be able to see the hhid." The brief: "the counts in it must
    equal the counts of result.json"."""
    problem = ProposalReviewError(
        "The household list does not match the household head counts")
    rows = display.get(_HOUSEHOLD_LIST_ROWS)
    if not isinstance(rows, (list, tuple)) \
            or not all(isinstance(row, (list, tuple)) for row in rows):
        raise problem
    rows = [tuple(row) for row in rows]
    try:
        counts = checker_layer.household_list_counts(rows)
    except ValueError:
        raise problem from None
    held = diagnostics[_HOUSEHOLD_HEAD]
    if counts != {name: held[name] for name in checker_layer.HOUSEHOLD_LIST_COUNTS}:
        raise problem
    return rows


def _check_pad_direction(diagnostics: Mapping[str, Any],
                         proposal: Mapping[str, Any]) -> None:
    """The pad-direction record exists only for a pad_two_digit proposal
    whose width basis is undecided. It holds codes and whole counts only.

    Added (2026-10-01, B2 new constructions)."""
    held = diagnostics.get(_PAD_DIRECTION)
    if held is None:
        return
    construction = proposal.get("construction")
    problem = ProposalReviewError(
        "result.json does not contain valid pad-direction counts")
    if not isinstance(construction, Mapping) \
            or construction.get("operation") != "pad_two_digit" \
            or construction.get("width_basis") != "undecided" \
            or not isinstance(held, Mapping) \
            or set(held) != {"distinct_codes", "cases", "codes"} \
            or not _summary_count(held.get("distinct_codes")) \
            or not _summary_count(held.get("cases")) \
            or not isinstance(held.get("codes"), list) \
            or len(held["codes"]) > held["distinct_codes"]:
        raise problem
    for item in held["codes"]:
        if not isinstance(item, Mapping) or set(item) != {"code", "cases"} \
                or not isinstance(item.get("code"), str) \
                or not item["code"].isdigit() \
                or not _summary_count(item.get("cases")):
            raise problem


def route_card(proposal: Mapping[str, Any]) -> bool:
    """True for the route card: a proposal with routes of a category
    variable other than lstatus (schema_catalog.ROUTE_VARIABLES).

    Added (2026-10-04, routes for every category variable).

    CHANGED (2026-10-05, the number routes): of a number route variable too
    (firmsize_l, firmsize_u and wage_no_compen are in ROUTE_VARIABLES)."""
    construction = proposal.get("construction")
    return (proposal.get("variable") in schema_catalog.ROUTE_VARIABLES
            and isinstance(construction, Mapping)
            and construction.get("strategy") == "multi_question_construction"
            and construction.get("operation") is None)


def _scalar_value(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _template_cleared_rows(value: Any) -> int:
    """The sum of the template line counts of a route result. Each count
    names one rule of template_adapter.fixed_rules and its rows (1 or
    more), and a rule shows once.

    Added (2026-10-04, the route table after the template lines)."""
    problem = ProposalReviewError(
        "result.json does not contain valid template line counts")
    if not isinstance(value, list) or not value:
        raise problem
    total = 0
    seen: list[list] = []
    for item in value:
        if not isinstance(item, Mapping) or set(item) != {"rule", "rows"}:
            raise problem
        rule, rows = item["rule"], item["rows"]
        if not isinstance(rule, list) or not rule \
                or _RULE_ARITY.get(rule[0]) != len(rule) or rule in seen \
                or not (len(rule) < 2 or (isinstance(rule[1], str)
                                          and _RULE_INPUT.fullmatch(rule[1]))) \
                or not (len(rule) < 3 or (isinstance(rule[2], int)
                                          and not isinstance(rule[2], bool))) \
                or not _summary_count(rows) or rows < 1:
            raise problem
        seen.append(rule)
        total += rows
    return total


def group_rule(variable: str) -> tuple | None:
    """The fixed template line ("ne", "lstatus", k) of one variable, for
    example ``replace empstat = . if lstatus != 1``, or None.

    Added (2026-10-08, the lstatus universe). CHANGED (2026-10-09, the
    lstatus group): the rule of the final rules
    (template_adapter.lstatus_rule), so a variable of an lstatus group
    with no such template line (industry_orig, occup_orig, unitwage) has
    its group rule here too."""
    try:
        try:
            from . import template_adapter  # noqa: PLC0415
        except ImportError:
            import template_adapter  # noqa: PLC0415
        return template_adapter.lstatus_rule(variable)
    except (ImportError, ValueError, OSError):
        return None


def _check_template_universe(diagnostics: Mapping[str, Any],
                             proposal: Mapping[str, Any]) -> None:
    """The template universe of a result: the template line "lstatus != k"
    of the variable, and the people outside its group, who are among the
    people outside the universe.

    Added (2026-10-08, the lstatus universe). CHANGED (2026-10-08, check
    round 1): of a result of any construction, not only of a route
    result.

    CHANGED (2026-10-09, the lstatus group): a record of this build also
    holds "answered", the people outside the group whose value the
    proposal gave before the group rule blanked it, at most "rows". A
    record of 2026-10-08 has no "answered" and reads as before."""
    held = diagnostics[_TEMPLATE_UNIVERSE]
    rule = group_rule(str(proposal.get("variable")))
    if rule is None or not isinstance(held, Mapping) \
            or set(held) - {"answered"} != {"rule", "rows"} \
            or not isinstance(held.get("rule"), list) \
            or any(isinstance(part, bool) for part in held["rule"]) \
            or held["rule"] != list(rule) \
            or not _summary_count(held.get("rows")) \
            or held["rows"] > _count(diagnostics.get("out_of_scope_rows")) \
            or ("answered" in held and (not _summary_count(held["answered"])
                                        or held["answered"] > held["rows"])):
        raise ProposalReviewError(
            "result.json does not contain a valid template universe")


def _check_route_diagnostics(diagnostics: Mapping[str, Any],
                             proposal: Mapping[str, Any], *,
                             required: bool = False) -> None:
    """The route counts of a route result: one count for each route, in
    route order, with the value of the route; the undecided and the
    no-route rows; the route states; and the patterns of the people whom no
    route fits, whose rows add up to the no-route rows.

    Added (2026-10-04, routes for every category variable). A result of
    another proposal has none of these keys. ``required``: a route result
    must have them (persist_checked_attempt).

    CHANGED (2026-10-04, the route table after the template lines): a route
    result can also hold the counts of the template lines
    (_template_cleared_rows). No other result holds them.

    CHANGED (2026-10-04, the route table after the head rule): a
    relationharm route result can also hold the head rule rows
    (_check_head_rule_rows). No other result holds them.

    CHANGED (2026-10-05, the number routes): a route result of a number
    route variable also holds the blank rows of each route that takes a
    column (_ROUTE_BLANK), one item for each such route in route order. No
    other result holds them."""
    number = proposal.get("variable") in schema_catalog.NUMBER_ROUTE_VARIABLES
    keys = {_ROUTE_COUNTS, *_ROUTE_ROWS, *_ROUTE_STATE_COUNTS, _ROUTE_MISSES,
            *([_ROUTE_BLANK] if number else [])}
    held = keys & set(diagnostics)
    problem = ProposalReviewError("result.json does not contain valid route counts")
    extra = {_TEMPLATE_CLEARED, _HEAD_RULE_ROWS} & set(diagnostics)
    # CHANGED (2026-10-08, the lstatus universe, check round 1): a result of
    # any construction can hold the template universe, so the check comes
    # before the check of the route keys.
    if _TEMPLATE_UNIVERSE in diagnostics:
        _check_template_universe(diagnostics, proposal)
    if not number and _ROUTE_BLANK in diagnostics:
        raise problem
    if not route_card(proposal):
        if held or extra:
            raise problem
        return
    if not held and not required:
        if extra:
            raise problem
        return
    if held != keys:
        raise problem
    if number:
        columns = route_chain.route_value_columns(proposal["construction"])
        blank = diagnostics[_ROUTE_BLANK]
        if not isinstance(blank, list) or len(blank) != len(columns):
            raise problem
        for item, index in zip(blank, sorted(columns)):
            if not isinstance(item, Mapping) or set(item) != {"route", "rows"} \
                    or item.get("route") != index + 1 \
                    or not _summary_count(item.get("rows")):
                raise problem
    if _TEMPLATE_CLEARED in diagnostics:
        _template_cleared_rows(diagnostics[_TEMPLATE_CLEARED])
    routes = proposal["construction"].get("routes") or []
    counts = diagnostics[_ROUTE_COUNTS]
    if not isinstance(counts, list) or len(counts) != len(routes):
        raise problem
    for number, (item, route) in enumerate(zip(counts, routes), start=1):
        if not isinstance(item, Mapping) \
                or set(item) != {"route", "assigned_value", "rows"} \
                or item.get("route") != number \
                or isinstance(item.get("rows"), bool) \
                or not isinstance(item.get("rows"), int) or item["rows"] < 0 \
                or not isinstance(route, Mapping) \
                or not checker_layer.equal(item.get("assigned_value"),
                                           (route.get("assign") or {}).get("value")):
            raise problem
    for name in (*_ROUTE_ROWS, *_ROUTE_STATE_COUNTS):
        if not _summary_count(diagnostics[name]):
            raise problem
    misses = diagnostics[_ROUTE_MISSES]
    if not isinstance(misses, Mapping) or set(misses) != {"patterns", "other_rows"} \
            or not isinstance(misses.get("patterns"), list) \
            or not _summary_count(misses.get("other_rows")):
        raise problem
    total = misses["other_rows"]
    for item in misses["patterns"]:
        if not isinstance(item, Mapping) or set(item) != {"answers", "blank", "rows"} \
                or not isinstance(item.get("answers"), list) \
                or not (item.get("blank") is None or isinstance(item["blank"], str)) \
                or not _summary_count(item.get("rows")) or item["rows"] < 1:
            raise problem
        for answer in item["answers"]:
            if not isinstance(answer, list) or len(answer) != 2 \
                    or not isinstance(answer[0], str) or not _scalar_value(answer[1]):
                raise problem
        total += item["rows"]
    if total != diagnostics["no_true_route_rows"]:
        raise problem
    if _HEAD_RULE_ROWS in diagnostics:
        _check_head_rule_rows(diagnostics, proposal)


def _check_head_rule_rows(diagnostics: Mapping[str, Any],
                          proposal: Mapping[str, Any]) -> None:
    """The head rule rows of a relationharm route result agree with the head
    counts and the walk counts.

    Added (2026-10-04, the route table after the head rule). They hold the
    whole counts of checker_layer.HEAD_RULE_ROWS. new_heads and
    heads_to_other equal the head counts, and the rule changed one person
    or more. The new heads with no value before the rule are at most the
    new heads, and each part is at most the walk count of its kind."""
    problem = ProposalReviewError(
        "result.json does not contain valid head rule rows")
    held = diagnostics[_HEAD_RULE_ROWS]
    heads = diagnostics.get(_HOUSEHOLD_HEAD)
    names = checker_layer.HEAD_RULE_ROWS
    if proposal.get("variable") != "relationharm" \
            or not isinstance(heads, Mapping) or not isinstance(held, Mapping) \
            or set(held) != set(names) \
            or not all(_summary_count(held.get(name)) for name in names):
        raise problem
    if held["new_heads"] != heads.get("new_heads") \
            or held["heads_to_other"] != heads.get("heads_to_other") \
            or held["new_heads"] + held["heads_to_other"] < 1 \
            or held["new_heads_no_route"] + held["new_heads_undecided"] \
            > held["new_heads"] \
            or held["new_heads_no_route"] > diagnostics["no_true_route_rows"] \
            or held["new_heads_undecided"] > diagnostics["unresolved_route_rows"]:
        raise problem


def _head_rule_counts(diagnostics: Mapping[str, Any]) -> dict[str, int]:
    """The head rule rows of a result (checker_layer.HEAD_RULE_ROWS), with 0
    for each count when the result has none.

    Added (2026-10-04, the route table after the head rule)."""
    held = diagnostics.get(_HEAD_RULE_ROWS)
    held = held if isinstance(held, Mapping) else {}
    return {name: _count(held.get(name)) for name in checker_layer.HEAD_RULE_ROWS}


def _check_data_minimum(diagnostics: Mapping[str, Any], variable: str) -> None:
    """The data minimum of minlaborage and ed_mod_age: its status, the
    column and the question, and for "counted" up to three ages with their
    rows, youngest first. Added (2026-10-04, the minimum ages)."""
    held = diagnostics.get(_DATA_MINIMUM)
    if held is None:
        return
    problem = ProposalReviewError("result.json does not contain a valid data minimum")
    names = {"status", "column", "question"}
    if variable not in MINIMUM_AGE_VARIABLES or not isinstance(held, Mapping) \
            or held.get("status") not in _DATA_MINIMUM_STATUSES:
        raise problem
    # CHANGED (2026-10-07, the later list, item b): an ed_mod_age record may
    # name the attainment variable whose proposal lists the column.
    if "attainment" in held:
        if variable != "ed_mod_age" or held["column"] is None \
                or held["attainment"] not in ATTAINMENT_VARIABLES:
            raise problem
        names = names | {"attainment"}
    # CHANGED (2026-10-08, the data-minimum candidates): a record of a
    # column that code picked names its place ("origin") and the other
    # candidates; a record with no candidate has an empty "candidates" list
    # and the status no_column.
    if "candidates" in held:
        _check_candidates(held, variable, problem)
        names = names | {"candidates"} | ({"origin"} if "origin" in held else set())
    counted = held["status"] == "counted"
    if set(held) != (names | {"youngest"} if counted else names) \
            or not (held.get("column") is None or isinstance(held["column"], str)) \
            or not (held.get("question") is None or isinstance(held["question"], str)) \
            or (held["column"] is None) != (held["status"] == "no_column"):
        raise problem
    if not counted:
        return
    ages = held["youngest"]
    if not isinstance(ages, list) or not 1 <= len(ages) <= 3:
        raise problem
    for item in ages:
        if not isinstance(item, Mapping) or set(item) != {"age", "rows"} \
                or not checker_layer.numeric(item.get("age")) \
                or not _summary_count(item.get("rows")) or item["rows"] < 1:
            raise problem
    if [item["age"] for item in ages] != sorted({item["age"] for item in ages}):
        raise problem


def _check_candidates(held: Mapping[str, Any], variable: str,
                      problem: ProposalReviewError) -> None:
    """The fields "origin" and "candidates" of a data minimum: an origin of
    the variable (DATA_MINIMUM_ORIGINS) with a column, and at most four other
    candidates, each a column, an origin, a status and the youngest age of
    a counted column (else None). Names, ages and statuses only (Added
    2026-10-08, the data-minimum candidates)."""
    origins = DATA_MINIMUM_ORIGINS.get(variable, ())
    others = held.get("candidates")
    if not isinstance(others, list) or len(others) > DATA_MINIMUM_CANDIDATES - 1:
        raise problem
    if "origin" in held:
        if held["origin"] not in origins or not isinstance(held.get("column"), str):
            raise problem
    elif held.get("status") != "no_column" or others:
        raise problem
    seen = {held.get("column")}
    for item in others:
        if not isinstance(item, Mapping) \
                or set(item) != {"column", "origin", "status", "age"} \
                or not isinstance(item["column"], str) or not item["column"] \
                or item["column"] in seen or item["origin"] not in origins \
                or item["status"] not in ("counted", "no_age", "absent", "no_answer") \
                or (item["status"] == "counted") != (item["age"] is not None) \
                or not (item["age"] is None or checker_layer.numeric(item["age"])):
            raise problem
        seen.add(item["column"])


def _check_classification(diagnostics: Mapping[str, Any], variable: str) -> None:
    """The classification of the find: its kind, the printed question ids,
    the reason (or None) and who set it. Added (2026-10-04, routes build,
    addition C)."""
    held = diagnostics.get(CLASSIFICATION)
    if held is None:
        return
    problem = ProposalReviewError("result.json does not contain a valid classification")
    if variable not in schema_catalog.ROUTE_VARIABLES or not isinstance(held, Mapping) \
            or set(held) != {"kind", "questions", "reason", "by"} \
            or held.get("kind") not in route_chain.KINDS \
            or held.get("by") not in ("find", "person") \
            or not isinstance(held.get("questions"), list) \
            or not all(isinstance(item, str) for item in held["questions"]) \
            or not (held.get("reason") is None or isinstance(held["reason"], str)):
        raise problem


def _check_chain_steps(diagnostics: Mapping[str, Any], proposal: Mapping[str, Any],
                       *, required: bool = False) -> None:
    """The counts of the data steps: one record for each data step of each
    route with the chain source data, in order, with counts that add up.
    Added (2026-10-04, routes build, addition D). ``required``: a new
    result with data steps must have them."""
    held = diagnostics.get(_CHAIN_STEPS)
    expected = [(number, index) for number, route in route_chain.data_routes(proposal)
                for index, _step in enumerate(route.get("data_steps") or [], start=1)]
    problem = ProposalReviewError("result.json does not contain valid data step counts")
    if held is None:
        if expected and required:
            raise problem
        return
    if not isinstance(held, list) or len(held) != len(expected):
        raise problem
    keys = {"route", "step", "question", "given", "no_skip", "asked_if", "status",
            "rows", "answers", "other_answers", "outside_rows", "answered_anyway"}
    for (number, index), item in zip(expected, held):
        if not isinstance(item, Mapping) or set(item) != keys \
                or item.get("route") != number or item.get("step") != index \
                or item.get("status") not in _STEP_STATUSES \
                or not isinstance(item.get("answers"), list) \
                or not isinstance(item.get("asked_if"), list) \
                or not all(_summary_count(item.get(name)) for name in (
                    "rows", "outside_rows", "answered_anyway")):
            raise problem
        total = 0
        for answer in item["answers"]:
            if not isinstance(answer, Mapping) \
                    or set(answer) != {"answer", "rows", "answered", "percent"} \
                    or not _scalar_value(answer.get("answer")) \
                    or not _summary_count(answer.get("rows")) \
                    or not _summary_count(answer.get("answered")) \
                    or answer["answered"] > answer["rows"]:
                raise problem
            total += answer["rows"]
        other = item.get("other_answers")
        if other is not None:
            if not isinstance(other, Mapping) or set(other) != {"rows", "answered"} \
                    or not _summary_count(other.get("rows")) \
                    or not _summary_count(other.get("answered")):
                raise problem
            total += other["rows"]
        if item["status"] != "no_column" and total != item["rows"]:
            raise problem
        if item["answered_anyway"] > item["outside_rows"] \
                or item["outside_rows"] > item["rows"]:
            raise problem


# The variables whose card shows the data minimum (the module minimum ages).
MINIMUM_AGE_VARIABLES = ("minlaborage", "ed_mod_age")
# CHANGED (2026-10-07, the later list, item b): the attainment variables of
# proposal_executor.ATTAINMENT_VARIABLES (a test keeps the two equal; this
# module does not import the executor). A data minimum of ed_mod_age may
# name one of them.
ATTAINMENT_VARIABLES = ("educat7", "educat_orig")
# CHANGED (2026-10-08, the data-minimum candidates): the places of the
# candidate columns of each minimum age, in priority order, and the most
# candidates of one record. They are proposal_executor.candidate_origins and
# CANDIDATE_LIMIT (a test keeps them equal; this module does not import the
# executor).
DATA_MINIMUM_ORIGINS = {
    "ed_mod_age": ("the school proposal", "the find shortlist of school",
                   "the find shortlist of ed_mod_age"),
    "minlaborage": ("the find shortlist of minlaborage", "the lstatus proposal"),
}
DATA_MINIMUM_CANDIDATES = 5
# The reason of an unresolved minimum age that the fill prompt and the
# contracts ask for. Owner, 2026-10-04: "it should still show unresolved".
NO_MINIMUM_AGE = "the questionnaire states no minimum age"
# CHANGED (2026-10-05, option B): the reason of an unresolved minimum age of a
# survey with no document. The fill prompt asks for these exact words. Owner,
# 2026-10-05: "if there is no questionnaire and no codebook, it will just go
# tabulate the minimum age or get the summary from the non-missing response".
NO_DOCUMENT_AGE = "no document states a minimum age"
# CHANGED (2026-10-07, the later list, item c): the reason of an unresolved
# minimum age whose limitation has other words. The run takes the data
# minimum from the state of the proposal (minimum_age_unstated), not from
# the words, so the card and the basis need a reason for every case.
NO_STATED_AGE = "the proposal gives no minimum age"


def minimum_age_unstated(proposal: Mapping[str, Any]) -> bool:
    """True for a minlaborage or ed_mod_age proposal that gives no minimum
    age: its status is unresolved, and its construction holds no value.

    Added (2026-10-07, the later list, item c). The data-minimum step of the
    run started only when a limitation issue started with NO_MINIMUM_AGE or
    NO_DOCUMENT_AGE. An agent that wrote other words got no value from the
    data. The state of the proposal decides now. A proposal with a
    documented age is not unresolved, so a documented age still wins.
    Owner, 2026-10-05: "Use the data minimum"."""
    if proposal.get("variable") not in MINIMUM_AGE_VARIABLES \
            or proposal.get("status") != "unresolved":
        return False
    construction = proposal.get("construction")
    return not (isinstance(construction, Mapping)
                and construction.get("value") is not None)


def minimum_age_reason(proposal: Mapping[str, Any]) -> str | None:
    """NO_MINIMUM_AGE or NO_DOCUMENT_AGE when a limitation issue of a
    minlaborage or ed_mod_age proposal starts with it, else None.

    Added (2026-10-05, the minimum ages from the data), from
    unresolved_logic. The run then takes the value from the data
    (section_run, code_built.data_minimum_proposal). Owner, 2026-10-05: "Use
    the data minimum"."""
    if proposal.get("variable") not in MINIMUM_AGE_VARIABLES:
        return None
    for reason in (NO_MINIMUM_AGE, NO_DOCUMENT_AGE):
        if any(isinstance(item, Mapping) and isinstance(item.get("issue"), str)
               and item["issue"].strip().casefold().startswith(reason)
               for item in proposal.get("limitations") or []):
            return reason
    return None


_FOUR_DIGIT_CODE = re.compile(r"[0-9]{4}")


def _check_crosswalk(diagnostics: Mapping[str, Any],
                     proposal: Mapping[str, Any]) -> None:
    """The crosswalk record exists only for a crosswalk proposal, and it
    names the table of the proposal. It holds 4-digit codes and whole counts
    only.

    Added (2026-10-04, build D2b). Owner, 2026-10-04: "1 2 6 7 ... I think
    pretty much they are all important"."""
    held = diagnostics.get(_CROSSWALK)
    if held is None:
        return
    construction = proposal.get("construction")
    problem = ProposalReviewError("result.json does not contain valid crosswalk counts")
    if not isinstance(construction, Mapping) \
            or construction.get("operation") != "crosswalk" \
            or not isinstance(held, Mapping) \
            or set(held) != {"table", "split_rule", *_CROSSWALK_GROUPS, "not_a_code"} \
            or held.get("table") != construction.get("table") \
            or held.get("split_rule") != construction.get("split_rule") \
            or not _summary_count(held.get("not_a_code")):
        raise problem
    for group in _CROSSWALK_GROUPS:
        part = held.get(group)
        keys = {"codes", "rows"} if group == "one_target" else {"codes", "rows", "listed"}
        if not isinstance(part, Mapping) or set(part) != keys \
                or not _summary_count(part.get("codes")) \
                or not _summary_count(part.get("rows")) \
                or part["codes"] > part["rows"]:
            raise problem
        if group == "one_target":
            continue
        listed = part.get("listed")
        item_keys = {"code", "rows", "targets"} if group == "split" else {"code", "rows"}
        if not isinstance(listed, list) or len(listed) > part["codes"]:
            raise problem
        for item in listed:
            if not isinstance(item, Mapping) or set(item) != item_keys \
                    or not isinstance(item.get("code"), str) \
                    or not _FOUR_DIGIT_CODE.fullmatch(item["code"]) \
                    or not _summary_count(item.get("rows")) \
                    or (group == "split" and (not _summary_count(item.get("targets"))
                                              or item["targets"] < 2)):
                raise problem


def _formula_of(proposal: Mapping[str, Any]) -> Any:
    """The formula of an arithmetic proposal, or None."""
    construction = proposal.get("construction")
    if not isinstance(construction, Mapping) \
            or construction.get("operation") != _ARITHMETIC:
        return None
    return construction.get("formula")


def _formula_names(formula: Any, rule: str | None = None) -> list[str]:
    """The column names of a formula in formula order, once each, with the
    blank rule ``rule`` when it is given. [] for a broken formula."""
    try:
        columns = schema_catalog.formula_columns(formula)
    except ValueError:
        return []
    rules: dict[str, Any] = {}
    for node in columns:
        rules.setdefault(node.get("source_id"), node.get("if_blank"))
    return [str(name) for name, kind in rules.items()
            if rule is None or kind == rule]


def _check_arithmetic(diagnostics: Mapping[str, Any], summary: Any,
                      proposal: Mapping[str, Any]) -> None:
    """The arithmetic record exists for an arithmetic proposal only, and an
    arithmetic result has it. Its six blank counts add up to the Blank row
    (missing_rows minus the people outside the scope and the undecided
    people), and counted_as_zero names the columns of the rule zero of the
    formula, in formula order.

    Added (2026-10-08, the arithmetic operation). Without the key in the
    reader's set, every arithmetic result failed to read."""
    held = diagnostics.get(_ARITHMETIC)
    formula = _formula_of(proposal)
    if held is None and formula is None:
        return
    problem = ProposalReviewError("result.json does not contain valid arithmetic counts")
    missing = None
    if isinstance(summary, Mapping):
        missing = summary.get("missing_rows")
        if missing is None and isinstance(summary.get("distribution"), list):
            blanks = [item.get("rows") for item in summary["distribution"]
                      if isinstance(item, Mapping) and item.get("code") is None]
            if len(blanks) == 1:
                missing = blanks[0]
    if formula is None or not isinstance(held, Mapping) \
            or set(held) != {*_ARITHMETIC_BLANKS, _COUNTED_AS_ZERO} \
            or not all(_summary_count(held.get(name)) for name in _ARITHMETIC_BLANKS) \
            or not isinstance(summary, Mapping) \
            or not _summary_count(missing) \
            or not _summary_count(summary.get("total_rows")):
        raise problem
    # CHANGED (2026-11-14, lstatus residual): the residual gave 3 to some
    # people that the counts below hold as blank, so they count here too.
    # CHANGED (2026-11-14, text weight): the weights of 0 or less and the
    # texts that are not a number have their own rows, so they do not
    # count here.
    reads = diagnostics.get(_NUMBER_READS)
    blank = missing + _count(diagnostics.get(_RESIDUAL_ROWS)) \
        - _count(diagnostics.get("out_of_scope_rows")) \
        - _count(diagnostics.get("scope_unknown_rows")) \
        - _count(diagnostics.get(_NOT_POSITIVE_ROWS)) \
        - sum(_count(item.get("not_a_number_rows")) for item in reads or []
              if isinstance(item, Mapping))
    if sum(held[name] for name in _ARITHMETIC_BLANKS) != blank:
        raise problem
    counted = held.get(_COUNTED_AS_ZERO)
    with_value = summary["total_rows"] - missing
    if not isinstance(counted, list) \
            or [item.get("source_id") if isinstance(item, Mapping) else None
                for item in counted] != _formula_names(formula, "zero") \
            or not all(set(item) == {"source_id", "rows"}
                       and _summary_count(item.get("rows"))
                       and item["rows"] <= with_value for item in counted):
        raise problem


# CHANGED (2026-09-30, B1 run loop): the optional record of the approved
# GLD columns that a result used, as name -> result revision.
APPROVED_INPUTS = "approved_inputs"


def _check_approved_inputs(value: Any) -> dict[str, str]:
    """The approved inputs of a result, after the shape check: each name is
    an active variable and each value is a SHA-256."""
    if not isinstance(value, Mapping):
        raise ProposalReviewError("result.json has invalid approved inputs")
    active = _active_variables()
    pins: dict[str, str] = {}
    for name, revision in value.items():
        if not isinstance(name, str) or name not in active \
                or not isinstance(revision, str) or not _SHA256.fullmatch(revision):
            raise ProposalReviewError("result.json has invalid approved inputs")
        pins[name] = revision
    return dict(sorted(pins.items()))


def approved_inputs(attempt_root: Path | str) -> dict[str, str]:
    """The approved inputs that result.json records, or an empty mapping."""
    root = _attempt_root(attempt_root)
    result = _read_result(root)
    if result is None:
        return {}
    return _check_approved_inputs(result.get(APPROVED_INPUTS) or {})


def _read_variable_result(root: Path, result: Mapping[str, Any],
                          variable: str) -> dict[str, Any]:
    """Check the result summary of a variable other than lstatus."""
    if result.get("schema_version") != "1.0" or result.get("variable") != variable:
        raise ProposalReviewError(
            f"result.json is not a supported {variable} result summary")
    if APPROVED_INPUTS in result:
        _check_approved_inputs(result[APPROVED_INPUTS])
    if not _SHA256.fullmatch(str(result.get("proposal_revision", ""))):
        raise ProposalReviewError("result.json has an invalid proposal revision")
    if not _SHA256.fullmatch(str(result.get("result_revision", ""))):
        raise ProposalReviewError("result.json has an invalid result revision")
    _verify_pointer(root, result.get("rendered_block"), RENDERED_BLOCK)
    proposal = _read_json(_artifact_path(root, "proposal.json"))
    _check_variable_summary(result.get("summary"), variable, proposal)
    diagnostics = result.get("diagnostics")
    counted = [*_VARIABLE_DIAGNOSTICS,
               *([_ANSWERED_ANYWAY] if _ANSWERED_ANYWAY in diagnostics else [])] \
        if isinstance(diagnostics, Mapping) else []
    if not isinstance(diagnostics, Mapping) \
            or set(diagnostics) - {_HOUSEHOLD_FILL, _ANSWERED_ANYWAY, _PAD_DIRECTION,
                                   _HOUSEHOLD_HEAD, _HEAD_BEFORE, _ROUTE_COUNTS,
                                   *_ROUTE_ROWS, *_ROUTE_STATE_COUNTS,
                                   _ROUTE_MISSES, _DATA_MINIMUM, CLASSIFICATION,
                                   _CHAIN_STEPS, _CROSSWALK, _TEMPLATE_CLEARED,
                                   _HEAD_RULE_ROWS, _ROUTE_BLANK,
                                   _EDUCATION_AGE_GATE, _ARITHMETIC,
                                   _TEMPLATE_UNIVERSE, _NUMBER_READS,
                                   _NOT_POSITIVE_ROWS} \
            != set(_VARIABLE_DIAGNOSTICS) \
            or not all(_summary_count(diagnostics[name]) for name in counted):
        raise ProposalReviewError(
            "result.json does not contain aggregate execution diagnostics")
    _check_household_fill(diagnostics, proposal)
    _check_household_head(diagnostics, proposal)
    _check_head_before(diagnostics, result["summary"], variable, proposal)
    _check_household_pointer(result, diagnostics)
    _check_pad_direction(diagnostics, proposal)
    # CHANGED (2026-10-04, routes for every category variable, the minimum
    # ages): the route counts and the data minimum.
    _check_route_diagnostics(diagnostics, proposal)
    _check_data_minimum(diagnostics, variable)
    # CHANGED (2026-10-08, the education-age rule).
    _check_education_age(diagnostics, variable)
    # CHANGED (2026-10-04, routes build, additions C and D).
    _check_classification(diagnostics, variable)
    _check_chain_steps(diagnostics, proposal)
    _check_crosswalk(diagnostics, proposal)
    # CHANGED (2026-10-08, the arithmetic operation).
    _check_arithmetic(diagnostics, result["summary"], proposal)
    # CHANGED (2026-11-14, text weight).
    # CHANGED (2026-11-15, the column types): the proposal with the types of
    # its columns, as the run read it. A saved proposal of before gets the
    # key conversion here too (schema_catalog.match_column_types).
    held = _shared_payload(root)
    if held is not None:
        proposal = schema_catalog.match_column_types(
            proposal, override_rules.column_kinds(held[0]))[0]
    _check_weight_reasons(diagnostics, proposal, variable)
    return dict(result)


def _check_weight_reasons(diagnostics: Mapping[str, Any],
                          proposal: Mapping[str, Any], variable: str) -> None:
    """The counts of a weight result: number_reads names sources of the
    proposal with the key conversion, and each count is a whole number.
    Only weight and weight_q have the keys. A result of before has none.

    Added (2026-11-14, text weight)."""
    problem = ProposalReviewError("result.json does not contain valid weight counts")
    reads = diagnostics.get(_NUMBER_READS)
    rows = diagnostics.get(_NOT_POSITIVE_ROWS)
    if variable not in schema_catalog.WEIGHT_VARIABLES:
        if reads is not None or rows is not None:
            raise problem
        return
    if rows is not None and not _summary_count(rows):
        raise problem
    if reads is None:
        return
    keyed = {source.get("id") for source in proposal.get("sources") or []
             if isinstance(source, Mapping)
             and source.get("conversion") == "text_to_number"}
    if not isinstance(reads, list) or not all(
            isinstance(item, Mapping)
            and set(item) == {"column", "not_a_number_rows"}
            and item.get("column") in keyed
            and _summary_count(item.get("not_a_number_rows")) for item in reads):
        raise problem


def _check_household_pointer(result: Mapping[str, Any],
                             diagnostics: Mapping[str, Any]) -> None:
    """The pointer to household-heads.csv has the form of a pointer and the
    name of the file. A result with the summary before the head rule has
    one.

    Added (2026-10-03, household list, fixer). The read checks the form
    only. The card reads the file and compares its hash with the pointer
    (_household_list_line), so a changed file gives a fail line on the
    card and does not stop the read of the result."""
    if _HOUSEHOLD_LIST_POINTER not in result:
        if _HEAD_BEFORE in diagnostics:
            raise ProposalReviewError(
                f"result.json has no pointer to {HOUSEHOLD_LIST}")
        return
    pointer = result[_HOUSEHOLD_LIST_POINTER]
    if not isinstance(pointer, Mapping) or set(pointer) != {"ref", "sha256"} \
            or pointer.get("ref") != HOUSEHOLD_LIST \
            or not isinstance(pointer.get("sha256"), str) \
            or not _SHA256.fullmatch(pointer["sha256"]):
        raise ProposalReviewError(f"The pointer to {HOUSEHOLD_LIST} is malformed")


def _read_result(root: Path) -> dict[str, Any] | None:
    path = _artifact_path(root, RESULT_RECORD)
    if not path.exists():
        return None
    result = _read_json(path)
    variable = _attempt_variable(root)
    if variable != VARIABLE:
        return _read_variable_result(root, result, variable)
    if result.get("schema_version") != "1.0" or result.get("variable") != VARIABLE:
        raise ProposalReviewError("result.json is not a supported lstatus result summary")
    if APPROVED_INPUTS in result:
        _check_approved_inputs(result[APPROVED_INPUTS])
    if not _SHA256.fullmatch(str(result.get("proposal_revision", ""))):
        raise ProposalReviewError("result.json has an invalid proposal revision")
    if not _SHA256.fullmatch(str(result.get("result_revision", ""))):
        raise ProposalReviewError("result.json has an invalid result revision")
    _verify_pointer(root, result.get("rendered_block"), RENDERED_BLOCK)
    summary = result.get("summary")
    if not isinstance(summary, Mapping) or set(summary) != {
        "total_rows", "distribution", "unexpected_rows"
    }:
        raise ProposalReviewError("result.json does not contain the aggregate summary")
    total = summary.get("total_rows")
    unexpected = summary.get("unexpected_rows")
    distribution = summary.get("distribution")
    if (isinstance(total, bool) or not isinstance(total, int) or total < 0
            or isinstance(unexpected, bool) or not isinstance(unexpected, int)
            or unexpected < 0 or not isinstance(distribution, list)):
        raise ProposalReviewError("result.json contains invalid aggregate counts")
    diagnostics = result.get("diagnostics")
    expected_diagnostics = {
        "route_counts", "labor_age_gate", *_DIAGNOSTIC_COUNTS
    }
    # CHANGED (2026-10-04, the route table after the template lines): a
    # route result can hold the people that the labor-age rule cleared
    # after a route.
    # CHANGED (2026-10-05, option B): and the counts of the data steps of a
    # chain from the data (_check_chain_steps below).
    # CHANGED (2026-11-14, lstatus residual): and the people that the
    # residual gave 3.
    optional = {*_ROUTE_STATE_COUNTS, _ANSWERED_ANYWAY, _TEMPLATE_CLEARED,
                _CHAIN_STEPS, _ARITHMETIC, _RESIDUAL_ROWS,
                _RESIDUAL_OUTSIDE, _RESIDUAL_UNKNOWN}
    if not isinstance(diagnostics, Mapping) \
            or set(diagnostics) - optional - {_AFTER_RULE} != expected_diagnostics:
        raise ProposalReviewError(
            "result.json does not contain aggregate execution diagnostics"
        )
    if _AFTER_RULE in diagnostics and diagnostics[_AFTER_RULE] is not True:
        raise ProposalReviewError(
            "result.json contains invalid aggregate execution diagnostics"
        )
    for name in (*_DIAGNOSTIC_COUNTS,
                 *(item for item in optional
                   if item in diagnostics
                   and item not in (_TEMPLATE_CLEARED, _CHAIN_STEPS, _ARITHMETIC))):
        count = diagnostics.get(name)
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ProposalReviewError(
                "result.json contains invalid aggregate execution diagnostics"
            )
    routes = diagnostics.get("route_counts")
    if not isinstance(routes, list):
        raise ProposalReviewError(
            "result.json contains invalid aggregate execution diagnostics"
        )
    seen_routes: set[int] = set()
    for item in routes:
        if not isinstance(item, Mapping) or set(item) != {
            "route", "assigned_value", "label", "rows"
        }:
            raise ProposalReviewError(
                "result.json contains invalid aggregate execution diagnostics"
            )
        route = item.get("route")
        value = item.get("assigned_value")
        rows = item.get("rows")
        if (isinstance(route, bool) or not isinstance(route, int) or route < 1
                or route in seen_routes
                or isinstance(value, bool) or value not in {1, 2, 3, None}
                or item.get("label") != _LABELS.get(value, "Missing")
                or isinstance(rows, bool) or not isinstance(rows, int) or rows < 0):
            raise ProposalReviewError(
                "result.json contains invalid aggregate execution diagnostics"
            )
        seen_routes.add(route)
    age_gate = diagnostics.get("labor_age_gate")
    if (not isinstance(age_gate, Mapping)
            or set(age_gate) != {"status", "rows_set_missing"}
            or age_gate.get("status") not in _AGE_GATE_STATUSES
            or isinstance(age_gate.get("rows_set_missing"), bool)
            or not isinstance(age_gate.get("rows_set_missing"), int)
            or age_gate["rows_set_missing"] < 0
            or (age_gate["status"] == "pending_dependencies"
                and age_gate["rows_set_missing"] != 0)):
        raise ProposalReviewError(
            "result.json contains an invalid labor-age diagnostic"
        )
    # The people that the rule cleared after a route are all the people
    # that the rule cleared, because a route gives each value.
    if _TEMPLATE_CLEARED in diagnostics and (
            not routes or age_gate["status"] != "applied"
            or _template_cleared_rows(diagnostics[_TEMPLATE_CLEARED])
            != age_gate["rows_set_missing"]):
        raise ProposalReviewError(
            "result.json does not contain valid template line counts")
    # CHANGED (2026-10-05, option B): the counts of the data steps.
    if _CHAIN_STEPS in diagnostics:
        _check_chain_steps(diagnostics,
                           _read_json(_artifact_path(root, "proposal.json")))
    _check_arithmetic(diagnostics, summary,
                      _read_json(_artifact_path(root, "proposal.json")))
    return result


def _read_local_failure(root: Path) -> dict[str, Any] | None:
    """Read the value-free receipt for a failed local post-acceptance stage."""
    path = _artifact_path(root, LOCAL_FAILURE_RECORD)
    if not path.exists():
        return None
    failure = _read_json(path)
    expected = {
        "schema_version", "variable", "status", "stage", "error_type",
        "error_code", "safe_explanation", "failed_at_utc", "proposal",
        "acceptance",
    }
    # CHANGED (2026-11-14, text weight): the key reason is optional. A
    # receipt of before has no reason and still reads.
    reason = failure.get(_FAILURE_REASON_KEY)
    if (set(failure) - {_FAILURE_REASON_KEY} != expected
            or (reason is not None and not (isinstance(reason, str)
                                            and _FAILURE_REASON.fullmatch(reason)))
            or failure.get("schema_version") != "1.0"
            or failure.get("variable") != _attempt_variable(root)
            or failure.get("status") != "failed"
            or failure.get("stage") not in _FAILURE_STAGES
            or not isinstance(failure.get("error_type"), str)
            or not _ERROR_TYPE.fullmatch(failure["error_type"])
            or not isinstance(failure.get("error_code"), str)
            or not re.fullmatch(r"[a-z][a-z0-9_]{0,79}", failure["error_code"])
            or not isinstance(failure.get("safe_explanation"), str)
            or not failure["safe_explanation"]
            or not _valid_utc_timestamp(failure.get("failed_at_utc"))):
        raise ProposalReviewError(
            f"{LOCAL_FAILURE_RECORD} is not a supported local failure receipt"
        )
    _verify_pointer(root, failure.get("proposal"), "proposal.json")
    _verify_pointer(root, failure.get("acceptance"), "acceptance.json")
    return failure


def _read_checker(root: Path) -> dict[str, Any] | None:
    path = _artifact_path(root, CHECKER_RECORD)
    if not path.exists():
        return None
    checker = _read_json(path)
    variable = _attempt_variable(root)
    if checker.get("schema_version") != "1.0" or checker.get("variable") != variable:
        raise ProposalReviewError(
            f"checker.json is not a supported {variable} checker record")
    result_path = _verify_pointer(root, checker.get("result"), RESULT_RECORD)
    result = _read_result(root)
    if result is None or checker.get("proposal_revision") != result.get("proposal_revision"):
        raise ProposalReviewError("checker.json belongs to another proposal")
    if checker.get("result_revision") != result.get("result_revision"):
        raise ProposalReviewError("checker.json belongs to another result")
    report = checker.get("report")
    if not isinstance(report, Mapping):
        raise ProposalReviewError("checker.json has no checker report")
    report_revision = checker.get("checker_report_revision")
    if report_revision != _canonical_revision(report):
        raise ProposalReviewError("The checker report changed after it was recorded")
    if checker.get("status") != report.get("status") \
            or checker.get("status") not in {"pass", "review", "blocked", "fail"}:
        raise ProposalReviewError("checker.json has an invalid checker status")
    if _sha256(result_path) != checker["result"]["sha256"]:
        raise ProposalReviewError("result.json changed after checking")
    return checker


def _read_decision(root: Path) -> tuple[str, Path, dict[str, Any]] | None:
    found = [(name, _artifact_path(root, name)) for name in DECISION_RECORDS
             if _artifact_path(root, name).exists()]
    terminal = [item for item in found if item[0] != SKIP_RECORD]
    if len(terminal) > 1:
        raise ProposalReviewError("This attempt has conflicting human decisions")
    if not found:
        return None

    failure = _read_local_failure(root)
    variable = _attempt_variable(root)
    parsed: dict[str, tuple[Path, dict[str, Any]]] = {}
    for name, path in found:
        record = _read_json(path)
        decision = {APPROVAL_RECORD: "approve", RETRY_RECORD: "retry",
                    SKIP_RECORD: "skip", MISSING_RECORD: "missing"}[name]
        if (record.get("schema_version") != "1.0"
                or record.get("variable") != variable
                or record.get("decision") != decision
                or not isinstance(record.get("decided_at_utc"), str)
                or not record["decided_at_utc"]):
            raise ProposalReviewError(f"{name} has the wrong decision")
        # CHANGED (2026-10-27, do-file notes): the do-file notes that the
        # decision keeps, when it has notes (DECISION_NOTES).
        notes = _pinned_notes(name, record)
        _verify_pointer(root, record.get("proposal"), "proposal.json")
        if failure is not None:
            if decision == "approve":
                raise ProposalReviewError("A failed local attempt cannot be approved")
            _verify_pointer(root, record.get("failure"), LOCAL_FAILURE_RECORD)
            if record.get("failure_stage") != failure["stage"]:
                raise ProposalReviewError(
                    f"{name} belongs to another local failure stage"
                )
            expected_keys = {
                "schema_version", "decision", "decided_at_utc", "variable",
                "proposal", "failure", "failure_stage",
            }
            if decision == "retry":
                expected_keys.update({"instructions", "automatic_feedback"})
            if decision == "missing":
                expected_keys.update(_MISSING_KEYS)
            if notes is not None:
                expected_keys.add(DECISION_NOTES)
            if set(record) != expected_keys:
                raise ProposalReviewError(
                    f"{name} is not a stage-aware local failure decision"
                )
        else:
            _verify_pointer(root, record.get("rendered_block"), RENDERED_BLOCK)
            _verify_pointer(root, record.get("result"), RESULT_RECORD)
            _verify_pointer(root, record.get("checker"), CHECKER_RECORD)
        if decision == "approve":
            expected = _approval_record(
                root,
                review_acknowledged=record.get("review_acknowledged") is True,
                decided_at_utc=record["decided_at_utc"],
                do_file_notes=notes,
            )
            if record != expected:
                raise ProposalReviewError(
                    "approval.json is not the runtime-approved record"
                )
        elif decision == "retry":
            instructions = record.get("instructions")
            # CHANGED (2026-10-27, the card agent marks): no length cap on
            # the note. Owner, 2026-10-26: "Don't add a check on what I'm
            # saying." It refused a note of more than 4,000 characters.
            if not isinstance(instructions, str) or not instructions.strip():
                raise ProposalReviewError("retry.json has invalid agent instructions")
            if failure is not None \
                    and record.get("automatic_feedback") != failure["safe_explanation"]:
                raise ProposalReviewError(
                    "retry.json has invalid automatic local feedback"
                )
            if failure is not None:
                _failure_retry_feedback(failure, instructions)
        elif decision == "missing":
            _check_missing_record(root, record)
        parsed[decision] = (path, record)

    # CHANGED (2026-10-26, set to missing): a missing.json is final, as an
    # approval is. A skip before it stays as its audit record.
    decision = "approve" if "approve" in parsed else \
        "missing" if "missing" in parsed else \
        "retry" if "retry" in parsed else "skip"
    path, record = parsed[decision]
    return decision, path, record


def persist_failed_attempt(
    attempt_root: Path | str,
    *,
    stage: str,
    error: BaseException,
    failed_at_utc: str | None = None,
) -> ResumeState:
    """Save a value-free receipt for a failed local post-acceptance stage.

    Only the controlled stage and sanitized exception class name cross this
    boundary. The exception message, arguments, traceback, and runtime values
    are deliberately never serialized.
    """
    root = _attempt_root(attempt_root)
    proposal = _accepted_proposal(root)
    acceptance_path = _artifact_path(root, "acceptance.json")
    if proposal is None or not acceptance_path.is_file():
        raise ProposalReviewError(
            "A local failure can be recorded only after proposal acceptance"
        )
    if not isinstance(stage, str) or stage not in _FAILURE_STAGES:
        raise ProposalReviewError(
            "A local failure stage must be execution, check, or persistence"
        )
    if not isinstance(error, BaseException):
        raise ProposalReviewError("A local failure requires an exception")
    error_type = _safe_error_type(error)
    variable = _attempt_variable(root)
    error_code, safe_explanation = _safe_failure_details(error, stage, variable)
    timestamp = failed_at_utc or _utc_now()
    if not _valid_utc_timestamp(timestamp):
        raise ProposalReviewError("A local failure timestamp is invalid")
    failure_path = _artifact_path(root, LOCAL_FAILURE_RECORD)
    if failure_path.exists():
        failure = _read_local_failure(root)
        assert failure is not None
        if failure["stage"] != stage or failure["error_type"] != error_type:
            raise ProposalReviewError(
                f"{LOCAL_FAILURE_RECORD} already records another local failure"
            )
        return inspect_attempt(root)
    if any(_artifact_path(root, name).exists() for name in DECISION_RECORDS):
        raise ProposalReviewError(
            "A human decision already exists for this attempt"
        )
    if _artifact_path(root, CHECKER_RECORD).exists():
        raise ProposalReviewError(
            "A checked attempt cannot be replaced by a local failure receipt"
        )
    receipt = {
        "schema_version": "1.0",
        "variable": variable,
        "status": "failed",
        "stage": stage,
        "error_type": error_type,
        "error_code": error_code,
        "safe_explanation": safe_explanation,
        "failed_at_utc": timestamp,
        "proposal": _pointer(_artifact_path(root, "proposal.json")),
        "acceptance": _pointer(acceptance_path),
    }
    # CHANGED (2026-11-14, text weight): the reason of a refusal of a column
    # that is not a number, in fixed words with a trusted column name.
    reason = getattr(error, "reason", None)
    if isinstance(reason, str) and _FAILURE_REASON.fullmatch(reason):
        receipt[_FAILURE_REASON_KEY] = reason
    _write_json_immutable(failure_path, receipt)
    return inspect_attempt(root)


def inspect_attempt(attempt_root: Path | str) -> ResumeState:
    """Verify an attempt and report the first unfinished local stage."""
    root = _attempt_root(attempt_root)
    proposal = _accepted_proposal(root)
    if proposal is None:
        return ResumeState(root, "proposal")
    if not _artifact_path(root, "acceptance.json").exists():
        return ResumeState(root, "acceptance")
    failure = _read_local_failure(root)
    if failure is not None:
        decision = _read_decision(root)
        if decision is None:
            return ResumeState(
                root, "failure_review", failure_stage=str(failure["stage"])
            )
        name, path, _ = decision
        if name == "skip":
            return ResumeState(
                root,
                "failure_review",
                decision=name,
                decision_path=path,
                failure_stage=str(failure["stage"]),
            )
        return ResumeState(
            root,
            "complete",
            decision=name,
            decision_path=path,
            failure_stage=str(failure["stage"]),
        )
    rendered = _artifact_path(root, RENDERED_BLOCK)
    result_path = _artifact_path(root, RESULT_RECORD)
    checker_path = _artifact_path(root, CHECKER_RECORD)
    decision_paths = [_artifact_path(root, name) for name in DECISION_RECORDS]
    if not rendered.exists():
        if result_path.exists() or checker_path.exists() \
                or any(path.exists() for path in decision_paths):
            raise ProposalReviewError("A later review artifact exists before the rendered block")
        return ResumeState(root, "execution")
    if not result_path.exists():
        if checker_path.exists() or any(path.exists() for path in decision_paths):
            raise ProposalReviewError("A later review artifact exists before result.json")
        return ResumeState(root, "result")
    _read_result(root)
    if not checker_path.exists():
        if any(path.exists() for path in decision_paths):
            raise ProposalReviewError("A human decision exists before checker.json")
        return ResumeState(root, "checker")
    _read_checker(root)
    decision = _read_decision(root)
    if decision is None:
        return ResumeState(root, "review")
    name, path, _ = decision
    if name == "skip":
        # ``skip for now`` is a pause, not an irreversible rejection. Keep the
        # audit record and show the same checked result again on a later run.
        return ResumeState(root, "review", decision=name, decision_path=path)
    return ResumeState(root, "complete", decision=name, decision_path=path)


def next_resume_action(attempt_root: Path | str) -> str:
    """Return the next durable action for a controller's resume switch."""
    return inspect_attempt(attempt_root).next_action


def _same_code(value: Any, code: int) -> bool:
    if checker_layer.missing(value) or isinstance(value, bool):
        return False
    try:
        return bool(value == code)
    except (TypeError, ValueError):
        return False


def _result_summary(values: Sequence[Any]) -> dict[str, Any]:
    total = len(values)
    counts = {code: 0 for code in _LABELS}
    missing = unexpected = 0
    for value in values:
        if checker_layer.missing(value):
            missing += 1
            continue
        matched = next((code for code in _LABELS if _same_code(value, code)), None)
        if matched is None:
            unexpected += 1
        else:
            counts[matched] += 1

    def row(code: int | None, label: str, count: int) -> dict[str, Any]:
        return {
            "code": code,
            "label": label,
            "rows": count,
            "percent": round(100 * count / total, 1) if total else 0.0,
        }

    distribution = [row(code, label, counts[code])
                    for code, label in _LABELS.items()]
    distribution.append(row(None, "Missing", missing))
    return {
        "total_rows": total,
        "distribution": distribution,
        "unexpected_rows": unexpected,
    }


def _execution_diagnostics(display: Mapping[str, Any] | None) -> dict[str, Any]:
    """Keep only aggregate executor facts that help a person review routing."""
    display = display if isinstance(display, Mapping) else {}
    counts: dict[str, int] = {}
    for name in _DIAGNOSTIC_COUNTS:
        value = display.get(name, 0)
        counts[name] = value if isinstance(value, int) and not isinstance(value, bool) \
            and value >= 0 else 0
    for name in _ROUTE_STATE_COUNTS:
        if name not in display:
            continue
        value = display[name]
        counts[name] = value if isinstance(value, int) and not isinstance(value, bool) \
            and value >= 0 else 0
    # CHANGED (2026-09-30, universe rule): the count is saved only when the
    # display holds one. A 0 for a count that was not made would be false.
    if _summary_count(display.get(_ANSWERED_ANYWAY)):
        counts[_ANSWERED_ANYWAY] = display[_ANSWERED_ANYWAY]
    # CHANGED (2026-11-14, lstatus residual): the people that the residual
    # gave 3, when there are some.
    # CHANGED (2026-11-14, residual outside the universe): and, of these
    # people, the people outside the universe or with an unknown scope.
    for name in (_RESIDUAL_ROWS, _RESIDUAL_OUTSIDE, _RESIDUAL_UNKNOWN):
        if _summary_count(display.get(name)) and display[name]:
            counts[name] = display[name]
    after_rule = {_AFTER_RULE: True} if display.get(_AFTER_RULE) is True else {}
    routes: list[dict[str, Any]] = []
    seen_routes: set[int] = set()
    for item in display.get("route_counts") or []:
        if not isinstance(item, Mapping):
            continue
        index = item.get("index")
        count = item.get("count")
        value = item.get("assigned_value")
        if (not isinstance(index, int) or isinstance(index, bool) or index < 1
                or index in seen_routes
                or not isinstance(count, int) or isinstance(count, bool) or count < 0
                or isinstance(value, bool) or value not in {1, 2, 3, None}):
            continue
        seen_routes.add(index)
        routes.append({
            "route": index,
            "assigned_value": value,
            "label": _LABELS.get(value, "Missing"),
            "rows": count,
        })
    raw_age_gate = display.get("labor_age_gate")
    raw_age_gate = raw_age_gate if isinstance(raw_age_gate, Mapping) else {}
    status = raw_age_gate.get("status")
    rows_set_missing = raw_age_gate.get("rows_set_missing")
    if status not in _AGE_GATE_STATUSES:
        status = "pending_dependencies"
    if (isinstance(rows_set_missing, bool)
            or not isinstance(rows_set_missing, int)
            or rows_set_missing < 0):
        rows_set_missing = 0
    if status == "pending_dependencies":
        rows_set_missing = 0
    # CHANGED (2026-10-04, the route table after the template lines): the
    # people that the labor-age rule cleared after a route, when there are
    # some. The route counts above are then counted after the rule.
    cleared = display.get(_TEMPLATE_CLEARED)
    # CHANGED (2026-10-05, option B): the counts of the data steps of a chain
    # from the data, when the display holds them (routes with chain_source
    # "data"). persist_checked_attempt checks them.
    steps = display.get(_CHAIN_STEPS)
    arithmetic = display.get(_ARITHMETIC)
    return {
        "route_counts": routes,
        "labor_age_gate": {
            "status": status,
            "rows_set_missing": rows_set_missing,
        },
        **counts,
        **after_rule,
        **({_TEMPLATE_CLEARED: copy.deepcopy(list(cleared))}
           if isinstance(cleared, list) and cleared else {}),
        **({_CHAIN_STEPS: copy.deepcopy(list(steps))}
           if isinstance(steps, list) else {}),
        **({_ARITHMETIC: copy.deepcopy(dict(arithmetic))}
           if isinstance(arithmetic, Mapping) else {}),
    }


def _variable_diagnostics(display: Mapping[str, Any] | None) -> dict[str, Any]:
    """The aggregate executor counts of a variable other than lstatus.

    CHANGED (2026-09-30, household fill): the counts of a household fill
    come from the display. persist_checked_attempt checks them."""
    display = display if isinstance(display, Mapping) else {}
    counts: dict[str, Any] = {
        name: display[name] if _summary_count(display.get(name)) else 0
        for name in _VARIABLE_DIAGNOSTICS}
    if _summary_count(display.get(_ANSWERED_ANYWAY)):
        counts[_ANSWERED_ANYWAY] = display[_ANSWERED_ANYWAY]
    shift = display.get(_PAD_DIRECTION)
    if isinstance(shift, Mapping):
        counts[_PAD_DIRECTION] = copy.deepcopy(dict(shift))
    # CHANGED (2026-10-04, build D2b): the counts of a crosswalk result.
    crosswalk = display.get(_CROSSWALK)
    if isinstance(crosswalk, Mapping):
        counts[_CROSSWALK] = copy.deepcopy(dict(crosswalk))
    # CHANGED (2026-10-08, the arithmetic operation): the counts of a formula.
    arithmetic = display.get(_ARITHMETIC)
    if isinstance(arithmetic, Mapping):
        counts[_ARITHMETIC] = copy.deepcopy(dict(arithmetic))
    # CHANGED (2026-11-14, text weight): the counts of each reason that set
    # a weight to missing. _check_weight_reasons checks them.
    if isinstance(display.get(_NUMBER_READS), list):
        counts[_NUMBER_READS] = copy.deepcopy(list(display[_NUMBER_READS]))
    if _summary_count(display.get(_NOT_POSITIVE_ROWS)):
        counts[_NOT_POSITIVE_ROWS] = display[_NOT_POSITIVE_ROWS]
    fill = display.get(_HOUSEHOLD_FILL)
    if isinstance(fill, Mapping):
        counts[_HOUSEHOLD_FILL] = {key: copy.deepcopy(fill[key])
                                   for key in sorted(_HOUSEHOLD_FILL_KEYS)
                                   if key in fill}
    # CHANGED (2026-10-02, build D head rule): the head counts.
    heads = display.get(_HOUSEHOLD_HEAD)
    if isinstance(heads, Mapping):
        counts[_HOUSEHOLD_HEAD] = {key: copy.deepcopy(heads[key])
                                   for key in checker_layer.HOUSEHOLD_HEAD_COUNTS
                                   if key in heads}
    # CHANGED (2026-10-03, household list): the summary before the rule
    # (counts only). The rows of household-heads.csv never come here.
    before = display.get(_HEAD_BEFORE)
    if isinstance(before, Mapping):
        counts[_HEAD_BEFORE] = copy.deepcopy(dict(before))
    # CHANGED (2026-10-04, routes for every category variable): the route
    # counts of a route result, as for lstatus, and the patterns of the
    # people whom no route fits. persist_checked_attempt checks them.
    if isinstance(display.get("route_counts"), list):
        counts[_ROUTE_COUNTS] = [
            {"route": item.get("index"), "assigned_value": item.get("assigned_value"),
             "rows": item.get("count")}
            for item in display["route_counts"] if isinstance(item, Mapping)]
        for name in (*_ROUTE_ROWS, *_ROUTE_STATE_COUNTS):
            counts[name] = display.get(name)
        counts[_ROUTE_MISSES] = copy.deepcopy(display.get(_ROUTE_MISSES))
        # CHANGED (2026-10-04, the route table after the template lines).
        if display.get(_TEMPLATE_CLEARED):
            counts[_TEMPLATE_CLEARED] = copy.deepcopy(display[_TEMPLATE_CLEARED])
        # CHANGED (2026-10-04, the route table after the head rule).
        if isinstance(display.get(_HEAD_RULE_ROWS), Mapping):
            counts[_HEAD_RULE_ROWS] = copy.deepcopy(dict(display[_HEAD_RULE_ROWS]))
        # CHANGED (2026-10-05, the number routes): the blank rows of each
        # route that takes a column.
        if isinstance(display.get(_ROUTE_BLANK), list):
            counts[_ROUTE_BLANK] = copy.deepcopy(list(display[_ROUTE_BLANK]))
    # CHANGED (2026-10-08, the education-age rule): its status and the
    # people that it left out of the universe. _check_education_age checks
    # them.
    if isinstance(display.get(_EDUCATION_AGE_GATE), Mapping):
        counts[_EDUCATION_AGE_GATE] = copy.deepcopy(dict(display[_EDUCATION_AGE_GATE]))
    # CHANGED (2026-10-08, the lstatus universe): the template line of the
    # group and the people outside it. _check_template_universe checks them.
    # Check round 1: of every result, not only of a route result.
    if isinstance(display.get(_TEMPLATE_UNIVERSE), Mapping):
        counts[_TEMPLATE_UNIVERSE] = copy.deepcopy(dict(display[_TEMPLATE_UNIVERSE]))
    # CHANGED (2026-10-04, the minimum ages): the youngest approved age with
    # an answer in the named column (minlaborage, ed_mod_age).
    if isinstance(display.get(_DATA_MINIMUM), Mapping):
        counts[_DATA_MINIMUM] = copy.deepcopy(dict(display[_DATA_MINIMUM]))
    # CHANGED (2026-10-04, routes build, additions C and D): the
    # classification of the find and the counts of the data steps.
    if isinstance(display.get(CLASSIFICATION), Mapping):
        counts[CLASSIFICATION] = copy.deepcopy(dict(display[CLASSIFICATION]))
    if isinstance(display.get(_CHAIN_STEPS), list):
        counts[_CHAIN_STEPS] = copy.deepcopy(list(display[_CHAIN_STEPS]))
    return counts


def _validate_checked(root: Path, checked: proposal_runtime.CheckedProposal) -> None:
    if not isinstance(checked, proposal_runtime.CheckedProposal):
        raise ProposalReviewError("Only a checked proposal can enter human review")
    if _read_local_failure(root) is not None:
        raise ProposalReviewError(
            "This attempt already has a local failure receipt; start a new attempt"
        )
    proposal = _accepted_proposal(root)
    if proposal is None or not _artifact_path(root, "acceptance.json").exists():
        raise ProposalReviewError("The attempt has no accepted proposal")
    if proposal != checked.prepared.proposal:
        raise ProposalReviewError("The checked proposal differs from proposal.json")
    if _canonical_revision(proposal) != checked.prepared.proposal_revision:
        raise ProposalReviewError("The checked proposal revision is invalid")
    variable = _checked_variable(root, checked.prepared.proposal.get("variable"))
    if checked.checker_status != checked.report.get("status"):
        raise ProposalReviewError("The checked status differs from its report")
    if checked.checker_report_revision != _canonical_revision(checked.report):
        raise ProposalReviewError("The checked report changed after validation")
    if checked.execution.result_revision != checked.result_revision \
            or not _SHA256.fullmatch(str(checked.result_revision)):
        raise ProposalReviewError("The checked result revision is invalid")
    values = checked.execution.after.get(variable)
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        raise ProposalReviewError(
            f"The checked execution has no {variable} result column")


# Added (2026-10-28, resume gap): the refusal of a saved block that cannot be
# read, and the first line of the block of a proposal that the Stata template
# cannot write (proposal_runtime.prepare_submission writes it).
SAVED_BLOCK_UNREADABLE = ("The saved Stata block of this attempt (rendered-block.do) "
                          "cannot be read, so the attempt cannot go on.")
_NO_TEMPLATE_BLOCK = re.compile(
    r"\* The Stata template cannot write this proposal: (?P<reason>.+)\.\n?")


def _saved_block(root: Path, path: Path) -> bytes | None:
    """The bytes of the saved rendered block of an attempt that stopped
    before checker.json, or None when the attempt has no saved block or is
    complete (Added 2026-10-28, resume gap). A block that cannot be read,
    that is not UTF-8 text or that is empty raises SAVED_BLOCK_UNREADABLE."""
    if not path.exists() or _artifact_path(root, CHECKER_RECORD).exists():
        return None
    try:
        content = path.read_bytes()
        text = content.decode("utf-8")
    except (OSError, UnicodeError):
        raise ProposalReviewError(SAVED_BLOCK_UNREADABLE) from None
    if not text.strip():
        raise ProposalReviewError(SAVED_BLOCK_UNREADABLE)
    return content


def _saved_render_note(content: bytes) -> str | None:
    """The render note of a saved block: the reason of a block that the
    Stata template could not write, else None (Added 2026-10-28, resume
    gap)."""
    match = _NO_TEMPLATE_BLOCK.fullmatch(content.decode("utf-8"))
    if match is None:
        return None
    return (f"The Stata template cannot write this proposal ({match['reason']}). "
            "The numbers come from the Python executor.")


def persist_checked_attempt(
    attempt_root: Path | str,
    checked: proposal_runtime.CheckedProposal,
    *,
    execution_display: Mapping[str, Any] | None = None,
    approved_inputs: Mapping[str, str] | None = None,
) -> ResumeState:
    """Create or verify the rendered block, aggregate result, and checker record.

    The function is restart-safe: after a partial write, passing the same checked
    result again verifies the completed files and creates only the missing next
    file.  A different result must use a new attempt directory.

    CHANGED (2026-10-28, resume gap): before checker.json exists, a saved
    rendered-block.do stays, also when the new render gives other bytes, and
    the function writes the missing files. A saved block that cannot be read
    raises SAVED_BLOCK_UNREADABLE.

    CHANGED (2026-09-30, B1 run loop): ``approved_inputs`` gives the result
    revision of each approved GLD column that the executor took (the declared
    dependencies and the approved columns of the run). When it is not empty,
    result.json holds it as ``approved_inputs``, with names and fingerprints
    only. The run compares it with the approvals of a later run and counts a
    stale approval (decision D4). Without it, result.json does not change.

    CHANGED (2026-10-03, household list): a relationharm result also writes
    household-heads.csv (HOUSEHOLD_LIST) from the ``household_list`` rows of
    the display, before result.json. result.json gets the summary before the
    head rule, and never a row of the list.
    """
    root = _attempt_root(attempt_root)
    _validate_checked(root, checked)
    pins = _check_approved_inputs(approved_inputs or {})
    variable = _attempt_variable(root)
    household_rows = None
    if variable == VARIABLE:
        summary = _result_summary(checked.execution.after[VARIABLE])
        diagnostics = _execution_diagnostics(execution_display)
        # CHANGED (2026-10-05, option B): a new lstatus result with data
        # steps needs their counts, as a route result of another variable.
        _check_chain_steps(diagnostics, checked.prepared.proposal,
                           required=True)
        _check_arithmetic(diagnostics, summary, checked.prepared.proposal)
    else:
        # CHANGED (2026-09-30, GEO section run): the executor's display
        # gives the summary. It is checked with the reader's rules and bound
        # to this result before the first write.
        display = execution_display if isinstance(execution_display, Mapping) else {}
        summary = copy.deepcopy(display.get("summary"))
        _check_variable_summary(summary, variable, checked.prepared.proposal)
        if display.get("variable") != variable \
                or display.get("result_revision") != checked.result_revision \
                or summary["total_rows"] != len(checked.execution.after[variable]):
            raise ProposalReviewError(
                "The result summary belongs to another execution")
        diagnostics = _variable_diagnostics(display)
        try:
            _check_household_fill(diagnostics, checked.prepared.proposal)
        except ProposalReviewError:
            raise ProposalReviewError(
                "The household fill counts do not match the proposal") from None
        _check_household_head(diagnostics, checked.prepared.proposal,
                              required=True)
        # CHANGED (2026-10-03, household list): a new result with head
        # counts needs the summary before the rule and the rows of
        # household-heads.csv, and the rows must give the same counts.
        # CHANGED (2026-10-03, household list, fixer): the rows come first,
        # so the check of the summary before the rule is exact.
        if _HOUSEHOLD_HEAD in diagnostics:
            household_rows = _household_list_rows(display, diagnostics)
        _check_head_before(diagnostics, summary, variable,
                           checked.prepared.proposal, required=True,
                           rows=household_rows)
        _check_pad_direction(diagnostics, checked.prepared.proposal)
        # CHANGED (2026-10-04, routes for every category variable, the
        # minimum ages): a route result needs its route counts.
        _check_route_diagnostics(diagnostics, checked.prepared.proposal,
                                 required=True)
        _check_data_minimum(diagnostics, variable)
        # CHANGED (2026-10-04, routes build, additions C and D): the
        # classification and the counts of the data steps.
        _check_classification(diagnostics, variable)
        _check_chain_steps(diagnostics, checked.prepared.proposal,
                           required=True)
        _check_crosswalk(diagnostics, checked.prepared.proposal)
        # CHANGED (2026-10-08, the arithmetic operation).
        _check_arithmetic(diagnostics, summary, checked.prepared.proposal)
    rendered_path = _artifact_path(root, RENDERED_BLOCK)
    rendered = checked.prepared.rendered_block.encode("utf-8")
    render_note = getattr(checked.prepared, "render_note", None)
    # CHANGED (2026-10-28, resume gap): an attempt that stopped after
    # rendered-block.do and before checker.json goes on with the saved block.
    # A new render can give other bytes, for example after a change of the
    # Stata writer, and the immutable write refused them. The executor does
    # not read the block, so the result and the checks do not change. The
    # render note then comes from the saved block. A complete attempt keeps
    # the refusal of different bytes.
    saved = _saved_block(root, rendered_path)
    if saved is not None and saved != rendered:
        render_note = _saved_render_note(saved)
    else:
        _write_immutable(rendered_path, rendered)
    # CHANGED (2026-10-03, household list): the file goes before result.json,
    # so a result with head counts always has its file. Owner, 2026-10-03:
    # "if i pull it up i should be able to see the hhid." With no change and
    # no flag, the file holds the header only.
    household_path = None
    if household_rows is not None:
        household_path = _artifact_path(root, HOUSEHOLD_LIST)
        _write_immutable(household_path, _household_list_bytes(household_rows))

    result_path = _artifact_path(root, RESULT_RECORD)
    result = {
        "schema_version": "1.0",
        "variable": variable,
        "proposal_revision": checked.prepared.proposal_revision,
        "result_revision": checked.result_revision,
        "rendered_block": _pointer(rendered_path),
        "summary": summary,
        "diagnostics": diagnostics,
    }
    # CHANGED (2026-10-03, household list, fixer): the name and the SHA-256
    # of household-heads.csv, never a row of it. The card compares the hash
    # with the file.
    if household_path is not None:
        result[_HOUSEHOLD_LIST_POINTER] = _pointer(household_path)
    # CHANGED (2026-09-29, check cleanup): the reason when the Stata
    # template cannot write the proposal. The card shows it as one note.
    if isinstance(render_note, str) and render_note:
        result["render_note"] = render_note
    if pins:
        result[APPROVED_INPUTS] = pins
    _write_json_immutable(result_path, result)

    checker_path = _artifact_path(root, CHECKER_RECORD)
    checker = {
        "schema_version": "1.0",
        "variable": variable,
        "proposal_revision": checked.prepared.proposal_revision,
        "result_revision": checked.result_revision,
        "checker_report_revision": checked.checker_report_revision,
        "status": checked.checker_status,
        "result": _pointer(result_path),
        "report": checked.report,
    }
    _write_json_immutable(checker_path, checker)
    return inspect_attempt(root)


def _words(value: Any) -> str:
    return _terminal_text(value).replace("_", " ").strip()


def _terminal_text(value: Any) -> str:
    """Flatten control characters before model-authored text reaches a terminal."""
    text = str(value or "").replace("\r", " ").replace("\n", " ")
    return "".join(character if character >= " " and character != "\x7f" else " "
                   for character in text)


def _wrapped(screen: plan_page.Screen, text: str, *, indent: int = 2) -> None:
    width = max(20, LINE_LIMIT - (indent if screen.styled else max(indent - 2, 0)))
    for line in textwrap.wrap(_terminal_text(text), width=width) or [""]:
        screen.line(line, indent)


def _scalar_text(value: Any) -> str:
    """One bounded, terminal-safe literal used in a proposal explanation."""
    try:
        rendered = json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        rendered = str(value)
    return _terminal_text(rendered)


def _input_text(reference: Any) -> str:
    if not isinstance(reference, Mapping):
        return "unknown input"
    if isinstance(reference.get("question_id"), str):
        return f"answer to {reference['question_id']}"
    if isinstance(reference.get("source_id"), str):
        return f"column {reference['source_id']}"
    if isinstance(reference.get("gld_variable"), str):
        return f"approved {reference['gld_variable']}"
    return "unknown input"


def _condition_text(condition: Any) -> str:
    """Translate the restricted condition language into reviewable prose."""
    if not isinstance(condition, Mapping):
        return "unresolved condition"
    if condition.get("always") is True:
        return "always"
    if condition.get("unresolved") is True:
        reason = _terminal_text(condition.get("reason")).strip()
        return "unresolved" + (f" ({reason})" if reason else "")
    if "not" in condition:
        return f"NOT ({_condition_text(condition['not'])})"
    for key, joiner in (("all", " AND "), ("any", " OR ")):
        children = condition.get(key)
        if isinstance(children, list):
            return "(" + joiner.join(_condition_text(item) for item in children) + ")"

    left = _input_text(condition.get("input", condition.get("left")))
    if "right" in condition:
        right = _input_text(condition.get("right"))
    else:
        right = _scalar_text(condition.get("value"))
    operator = {
        "eq": "=", "ne": "!=", "lt": "<", "le": "<=",
        "gt": ">", "ge": ">=", "in": "is one of",
        "not_in": "is not one of", "contains_any": "contains any of",
        "contains_all": "contains all of",
    }.get(str(condition.get("operator")), _words(condition.get("operator")) or "?")
    return f"{left} {operator} {right}"


def _option_label(question: Mapping[str, Any], code: Any) -> str | None:
    """The questionnaire label of one answer code, or None."""
    for option in question.get("options") or []:
        if isinstance(option, Mapping) and option.get("code") == code:
            label = _terminal_text(option.get("text_en")).strip()
            if label:
                return label
    return None


def _question_option_text(question: Mapping[str, Any], code: Any) -> str:
    label = _option_label(question, code)
    return f"{_scalar_text(code)} ({label})" if label else _scalar_text(code)


def _display_records(root: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    proposal = _accepted_proposal(root)
    result = _read_result(root)
    checker = _read_checker(root)
    if proposal is None or result is None or checker is None:
        raise ProposalReviewError(
            f"The {_attempt_variable(root)} result is not ready for human review")
    if result.get("proposal_revision") != _canonical_revision(proposal):
        raise ProposalReviewError("The saved result belongs to another proposal")
    return proposal, result, checker


# ---------------------------------------------------------------------------
# the review card
# ---------------------------------------------------------------------------
#
# CHANGED (2026-09-29, lstatus MVP): the review screen follows the approved
# card of the earlier harmonization console (Environment Prepping/
# harmonization_theme_mock.md). The Stata block, the
# checker metrics, the evidence ids, the schema constants and the paths stay
# in the saved files. The key "code" prints the saved Stata block.
#
# CHANGED (2026-10-01, B4b item 15): the card blocks are WHAT, SOURCE,
# UNIVERSE, LOGIC, MAP, NUMBERS and NOTES, then a rule, the verdict with its
# check lines, and the key row. No card has a CHECKER block. Owner,
# 2026-10-01: "Can we also remove the checker in the output? we dont need
# that". The checks still run, still decide [a], and stay in checker.json.
#
# CHANGED (2026-10-01, B4b items 22 and 23): the block labels are magenta in
# the styled screen (owner: "magenta!"), and a thin rule separates each block
# from the block before it. The rows inside a block keep their blank lines
# (owner: "just line between WHAT SOURCE, etc... UNIVERSE LOGIC just to
# separate them? I think white space is enough to separate the rows").
#
# CHANGED (2026-10-02, blue labels): the block labels are the blue of the
# title box and the verdict rule (theme color "c", ANSI 36), in place of the
# magenta of B4b item 22. Owner, 2026-10-02: "Change the color -- i dont
# think we used magenta for that i the harmonization consople? i think we
# used blue or something?", then "no i like the blue".
#
# CHANGED (2026-10-02, card titles): the box "GLD HARMONIZATION · <survey>"
# shows once, before the first card of a harmonization command. The title
# box of each card then holds "<template name> (<agent>) <k>/<n> ·
# <variable>" (card_box). Owner, 2026-10-02: "can we remove GLD
# HARMONIZATIOn GHA 2025 QLFS in every variable? Because we just want that
# at the very first... then in the succedding ones, it should jsut be Survey
# (SUR -- whatever SUR (say 1/10) whatever space dot space WAVE is in the do
# file template".

CARD_LABEL = 11
MAP_ROW_LIMIT = 15
# The column widths of the two LOGIC tables, each with its gap of 2, after
# the route number column of 3. A table line stays within 88 columns, so the
# short last column stays on the first line of its row in a narrower window.
# The questionnaire chain is 43 wide, because the longest conclusion,
# "outside the labor force (3)", has 27.
_DATA_WIDTHS = (27, 30, 12)
_CHAIN_WIDTHS = (45, 27)
# CHANGED (2026-10-04, lstatus fix A3, F26): _WHAT is gone. The lstatus WHAT
# line comes from the contract (_what_line), as on every card.
# CHANGED (2026-09-29, card keys): the key row of the card approved on
# 2026-09-21. [s] asks one line for the note of the new attempt.
_NOTE_PROMPT = "What should the agent change? "
# CHANGED (2026-09-29, questionnaire read): the rows outside the declared
# scope get a plain line in _number_lines, not a flag.
_DIAGNOSTIC_FLAGS = (
    ("scope_unknown_rows", "Scope could not be determined"),
    ("unmapped_rows", "Observed source code was not mapped"),
)


# The review key of a card. The run gives ``lister`` to the cards that it
# shows in its card order. On such a card, [r] saves nothing and the card
# returns LIST_OUTCOME, so the run can show the list of the cards. Owner,
# 2026-11-15: "i want an option in each variable card to type [r] to show me
# to main screen where i can see the previous variables harmonized".
LIST_KEY_WORDS = "review the cards"
LIST_ANSWERS = frozenset({"r", "review", LIST_KEY_WORDS})
LIST_OUTCOME = "list"


def _key_row(screen: plan_page.Screen, *, approvable: bool,
             code: bool = True, spawn: bool = True,
             billable: bool = True, lister: bool = False) -> str:
    """The keys that apply: [a] only when the result can be approved.

    CHANGED (2026-10-01, B2 new constructions): a card computed by code has
    no [s] (``spawn`` False), because no model made its result (decision
    B2-D14).

    CHANGED (2026-10-20, the waiting cards): "(billable)" follows [s] only
    when [s] can make a model call (``billable``). The run decides it for
    every card (section_run, spawn_billable). Owner, 2026-10-20, issue 4
    option B: "Yes do this".

    CHANGED (2026-10-26, set to missing): [m] follows [k] on every card that
    shows [k]. Owner, 2026-10-26: "Please add the set to missing option for
    every card… a s k c and m for missing… is what i mean".

    CHANGED (2026-11-20, the review key): ``lister`` adds "[r] review the
    cards" as the last key (list_key_lines). The four decision keys then
    stay together, and the first line of the keys stays as it is today.
    False adds nothing."""
    keys = [("a", "approve")] if approvable else []
    if spawn:
        keys.append(("s", "spawn agent" + (" " + screen.c("y", "(billable)")
                                           if billable else "")))
    keys.append(("k", "skip"))
    keys.append(("m", "set to missing"))
    if code:
        keys.append(("c", "show the harmonization code"))
    return list_key_lines(screen, [screen.c("b", f"[{key}]") + " " + words
                                   for key, words in keys], lister)


def list_key_lines(screen: plan_page.Screen, parts: Sequence[str],
                   lister: bool) -> str:
    """The keys of a card (key_lines), with "[r] review the cards" last when
    ``lister`` is True.

    The first line of the keys stays the line of before, so [r] never joins
    it. It joins a later line when the line has room, else it starts a new
    line. The mockup of the key, approved on 2026-11-16, shows this form."""
    row = key_lines(screen, parts)
    if not lister:
        return row
    key = screen.c("b", "[r]") + " " + LIST_KEY_WORDS
    if "\n" not in row:
        return row + "\n" + " " * (2 if screen.styled else 0) + key
    return key_lines(screen, [*parts, key])


_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def visible(text: str) -> int:
    """The width of a text on the screen, without its color codes."""
    return len(_ESCAPE.sub("", str(text)))


def key_lines(screen: plan_page.Screen, parts: Sequence[str]) -> str:
    """The keys of a card joined with three spaces. A row that is wider than
    the screen breaks between two keys, and the next line starts under the
    first key (Added 2026-10-26, set to missing: the fifth key made the row
    wider than 99 columns). The text holds a line end, and the next line
    has the indent of the first."""
    pad = 2 if screen.styled else 0
    room = LINE_LIMIT - pad
    lines: list[str] = []
    for part in parts:
        if lines and visible(lines[-1]) + 3 + visible(part) <= room:
            lines[-1] += "   " + part
        else:
            lines.append(part)
    return ("\n" + " " * pad).join(lines)


def _key_prompt(screen: plan_page.Screen, variable: str = VARIABLE) -> str:
    return f"{variable} {screen.marks.get('live') or '>'} "


# CHANGED (2026-10-27, card no cuts): _cut is gone. It ended a long text
# with "..." in a column of a card. _cell and _cell_row wrap the text inside
# its column. The screen rule S6: "Never cut text with "...". Wrap at the
# width that the screen already uses." Owner, 2026-10-08: "we don't like
# trunctation.... dont put ...".
def _cell(value: Any, width: int, hang: int = 0) -> list[str]:
    """The lines of one table cell, each at most ``width`` columns.

    The words fold inside the column. A word that is wider than the column
    folds after an underscore, else at the column end (_CellWrapper), so no
    letter is lost. A text that fits gives one line. The wrapped lines
    start ``hang`` columns into the column (_key_hang)."""
    hang = hang if 0 < hang <= int(width) // 2 else 0
    return _CellWrapper(width=max(int(width), 1), subsequent_indent=" " * hang).wrap(
        _terminal_text(value).strip()) or [""]


def _key_hang(text: str) -> int:
    """The column of the first letter of the label in a cell that starts
    with a code, as in '3 Technicians and associate professionals' or
    '1 "no education"', so a wrapped line starts under the label and the
    code stands alone (the screen rule S3)."""
    head, space, rest = str(text).partition(" ")
    if not space or not head or not rest:
        return 0
    return len(head) + 1 + (1 if rest.startswith('"') else 0)


def _number_hang(text: str) -> int:
    """_key_hang for a NUMBERS label that starts with a number, as in
    "3 Technicians and associate professionals"; 0 for a label such as
    "Other values (not a GLD code)"."""
    return _key_hang(text) if re.match(r"-?[0-9]+(\.[0-9]+)? ", str(text)) else 0


def _cell_row(cells: Sequence[tuple[Sequence[str], int | None]]) -> list[str]:
    """One table row of cells that wrap. Each cell is (lines, width): line k
    of the row holds line k of each cell, padded to the width of its
    column. A width of None is the last column, with no padding. A cell
    with fewer lines leaves its column blank, so a wrapped line starts
    under the first letter of its column (the screen rule S3). A row whose
    cells fit gives the one line of before."""
    height = max(len(lines) for lines, _width in cells)
    rows = []
    for index in range(height):
        parts = []
        for lines, width in cells:
            text = lines[index] if index < len(lines) else ""
            parts.append(text if width is None
                         else text + " " * max(width - visible(text), 0))
        line = "".join(parts)
        rows.append(line if index == 0 else line.rstrip())
    return rows


def _count(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) \
        and value > 0 else 0


def _flagged(screen: plan_page.Screen, kind: str, text: str) -> str:
    color = {"done": "g", "flag": "y", "fail": "r"}[kind]
    return screen.c(color, screen.marks[kind]) + " " + text


# The first block of every card. It follows the box after a blank line.
FIRST_BLOCK = "WHAT"
# The width of the thin rule before every other block. With the styled
# indent of 2 it ends at column 68, where the end rule of the card ends.
BLOCK_RULE_WIDTH = 66
# Added (2026-11-04, card spacing): the widest prose of a card block, in
# columns. The fold helpers wrap prose at its words within this width. It
# was 84. Owner, 2026-11-04: "Need more white space in that card. Its all
# packed text."
PROSE_WIDTH = 72
# CHANGED (2026-11-04, card spacing): the widest prose line of a block: the
# prose and 2 columns for a bullet or for the indent of a wrapped line. It
# was LINE_LIMIT - CARD_LABEL - 2 (86). The bullets of NOTES and the lines
# of WHAT wrap at this width.
BLOCK_TEXT_WIDTH = PROSE_WIDTH + 2
# Added (2026-11-04, card spacing): the widest table line or code line of a
# block: the screen width less the label column and the styled indent. A
# table and a line of code keep the width of before, so their columns stay
# in place. Only a longer line wraps.
TABLE_TEXT_WIDTH = LINE_LIMIT - CARD_LABEL - 2
# Added (2026-11-04, card spacing): the blocks that hold prose only. A long
# line of these blocks wraps at BLOCK_TEXT_WIDTH. WHAT gives the label and
# the values of the GLD contract on one line, which can be 200 columns.
PROSE_BLOCKS = (FIRST_BLOCK,)
# Added (2026-11-04, card spacing): the lines that start a new group inside
# a block, by the label of the block. A blank line comes before each of
# them, so the groups of a block have white space between them. WHAT: the
# line "computed by code" and the line "proposal: ..." (proposal_lines).
# LOGIC: the record key and the padding of the keys card, and the basis of
# a card. "computed by code" must be the whole line, because the WHAT text
# of an automatic card ends with "computed by code from the approved ...",
# and a wrapped line of that text can start with these words.
GROUP_STARTS = {
    "WHAT": re.compile(r"(computed by code$|proposal: )"),
    "LOGIC": re.compile(r"(record key = |each part padded |basis: )"),
}


def block_groups(label: str, lines: Sequence[str]) -> list[str]:
    """The lines of one block with a blank line before each line that
    starts a new group (GROUP_STARTS). The first line of the block and a
    line after a blank line get no blank line.

    Added (2026-11-04, card spacing). Owner, 2026-11-04: "Need more white
    space in that card. Its all packed text"."""
    starts = GROUP_STARTS.get(label)
    shown: list[str] = []
    for text in lines:
        if starts is not None and shown and shown[-1] != "" \
                and starts.match(_ESCAPE.sub("", str(text)).strip()):
            shown.append("")
        shown.append(text)
    return shown


def _block(screen: plan_page.Screen, label: str, lines: Sequence[str]) -> None:
    """One card block: the label in the first column, then its lines.

    CHANGED (2026-10-01, B4b item 22): the label column is magenta ("m") in
    the styled screen, in place of cyan. Owner, 2026-10-01: "magenta!". The
    plain screen does not change.

    CHANGED (2026-10-02, blue labels): the label column is the blue ("c") of
    the title box and the verdict rule again, in place of magenta. Owner,
    2026-10-02: "no i like the blue". The plain screen does not change.

    CHANGED (2026-10-01, B4b item 23): a thin rule takes the place of the
    blank line before every block but WHAT (decision B4b-D14). Owner,
    2026-10-01: "maybe no need lines between rows, just line between WHAT
    SOURCE, etc... UNIVERSE LOGIC just to separate them? I think white space
    is enough to separate the rows". The blank lines inside a block stay.

    CHANGED (2026-10-26, screen layout): one blank line comes before the
    thin rule, so two blocks have white space between them. Owner,
    2026-10-26: "I want the outputs in the screen to have some white
    space".

    CHANGED (2026-11-04, card spacing): one blank line also comes after the
    thin rule, so the label has white space above it. A blank line comes
    before each group of the block that GROUP_STARTS names (block_groups).
    A long line of WHAT wraps at BLOCK_TEXT_WIDTH, so the prose stays
    narrow. Owner, 2026-11-04: "Need more white space in that card. Its all
    packed text"."""
    screen.blank()
    if label != FIRST_BLOCK:
        screen.line(screen.c("dim", screen.marks["hline"] * BLOCK_RULE_WIDTH))
        screen.blank()
    # CHANGED (2026-10-26, screen layout): a line with no color that is wider
    # than the block wraps at its words, and the next line starts under its
    # first letter (the screen rules S3 and S6). The WHAT line of a variable
    # with many codes was one line of 200 columns.
    # CHANGED (2026-11-04, card spacing): the room of a line is
    # BLOCK_TEXT_WIDTH in a block of prose (PROSE_BLOCKS). In the other
    # blocks it stays TABLE_TEXT_WIDTH, because a table or a line of code
    # keeps its width. The fold helpers wrap the prose of those blocks.
    room = BLOCK_TEXT_WIDTH if label in PROSE_BLOCKS else TABLE_TEXT_WIDTH
    shown: list[str] = []
    for text in block_groups(label, list(lines or ["none"])):
        if "\x1b" in text or len(text) <= room:
            shown.append(text)
            continue
        indent = len(text) - len(text.lstrip(" "))
        shown += textwrap.wrap(text.strip(), room - indent,
                               initial_indent=" " * indent,
                               subsequent_indent=" " * indent,
                               break_on_hyphens=False) or [text]
    for index, text in enumerate(shown):
        head = label if index == 0 else ""
        screen.line(screen.c("c", f"{head:<{CARD_LABEL}}") + text)


# The box that shows once, before the first card of a harmonization command.
SURVEY_BOX = "GLD HARMONIZATION · {survey}"
# The longest card title that keeps the box at theme.WIDTH: the box adds two
# spaces before the title, two at the end and the two border characters.
TITLE_WIDTH = plan_page.theme.WIDTH - 6
# The color of a question to the person (Added 2026-10-15, reply style).
QUESTION_COLOR = plan_page.theme.QUESTION_COLOR


def _place_ranges(numbers: Sequence[int]) -> str:
    """The places of a card as runs: "1-6" for 1 to 6, "1-2,4" for 1, 2
    and 4."""
    runs: list[list[int]] = []
    for number in sorted(set(numbers)):
        if runs and number == runs[-1][1] + 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    return ",".join(str(first) if first == last else f"{first}-{last}"
                    for first, last in runs)


def card_title(variables: Sequence[str]) -> str:
    """The title of one card: "<template name> (<agent>) <k>/<n> ·
    <variables>", on one line. The box wraps a long title (title_lines).

    The template name is the section of the do-file template that holds the
    agent (schema_catalog.TEMPLATE_SECTIONS). k is the place of the variable
    in its agent, counted from 1, and n is the number of variables of the
    agent. A card of several variables shows the runs of their places and
    their names, for example "Survey & ID (SUR) 7-8/14 · hhid, pid". An
    automatic variable has no place, so its title has no k/n. Variables of
    no agent, or of two agents, give the names alone.

    Added (2026-10-02, card titles). Owner, 2026-10-02: "it should jsut be
    Survey (SUR -- whatever SUR (say 1/10) whatever space dot space WAVE is
    in the do file template".

    CHANGED (2026-10-27, card no cuts): the title is whole. It was cut with
    "..." at TITLE_WIDTH, for example "Survey & ID (SUR) 1-6/14 ·
    harmonization, countrycode, year..."."""
    names = [_terminal_text(name).strip() for name in variables]
    places = [schema_catalog.card_place(name) for name in names]
    codes = {place[0] for place in places if place is not None}
    if not names or None in places or len(codes) != 1:
        return ", ".join(names)
    code = codes.pop()
    section = schema_catalog.TEMPLATE_SECTIONS.get(code)
    head = f"{section} ({code})" if section else code
    numbers = [place[1] for place in places]
    if None not in numbers:
        head += f" {_place_ranges(numbers)}/{places[0][2]}"
        names = [name for _number, name in sorted(zip(numbers, names))]
    return f"{head} · {', '.join(names)}"


def title_lines(title: str) -> list[str]:
    """The lines of a card title in its box, each at most TITLE_WIDTH
    columns.

    Added (2026-10-27, card no cuts). A long title wraps at its words, and
    the next line starts under the first name after " · ", so the names
    keep one column (the screen rules S3 and S6). A title that fits gives
    one line."""
    head, mark, _names = title.partition(" · ")
    indent = len(head) + len(mark) if mark else 0
    if indent > TITLE_WIDTH - 20:
        indent = 0
    return _CellWrapper(width=TITLE_WIDTH, subsequent_indent=" " * indent,
                        break_on_hyphens=False).wrap(title) or [""]


def card_box(screen: plan_page.Screen, survey: Any,
             variables: Sequence[str]) -> None:
    """The title box of one card. The first card on a screen gets the survey
    box before its title box.

    One harmonization command passes one screen to every card, so the survey
    box shows once per command. A resumed run is a new command with a new
    screen, so it shows the survey box again. Added (2026-10-02, card
    titles)."""
    if not getattr(screen, "survey_shown", False):
        screen.box(SURVEY_BOX.format(survey=_terminal_text(survey).strip()
                                     or "survey"))
        screen.survey_shown = True
    # CHANGED (2026-10-27, card no cuts): a long title wraps inside the box.
    screen.box("\n".join(title_lines(card_title(variables))))


def _fold(text: str, width: int = PROSE_WIDTH) -> list[str]:
    """One text of prose, wrapped at its words on lines of at most
    ``width`` columns.

    CHANGED (2026-11-04, card spacing): a line holds at most PROSE_WIDTH
    (72) columns, also when ``width`` is wider. The default was
    LINE_LIMIT - CARD_LABEL - 4 (84). A narrower ``width`` stays. A word
    with a hyphen, such as ISCO-08, stays on one line, as in the other wrap
    helpers of the card (_block, bullet_lines, _wrap_at). Owner,
    2026-11-04: "Need more white space in that card. Its all packed
    text"."""
    return textwrap.wrap(_terminal_text(text), width=min(width, PROSE_WIDTH),
                         break_on_hyphens=False) or [""]


def _note(text: str, width: int = PROSE_WIDTH) -> list[str]:
    """One note, folded at words on as many card lines as it needs.

    Added (2026-10-01, B2 new constructions, stage 3): late addition L3 of
    the B1 free simulation. A cut note stopped in the middle of a sentence
    with no mark.

    CHANGED (2026-10-15, reply style): every folded line shows. A note kept
    two lines and ended with "..." (NOTE_LINES and _CUT_MARK are gone).
    The owner's rule of 2026-10-08 is no cut on the screens: "we don't like
    trunctation"."""
    return _fold(text, width)


# CHANGED (2026-10-26, screen layout): the NOTES block of the approved
# mockup. Each note is one bullet. The tag word (needed, limit, basis and
# the other tags) is blue, the rest of the note has the normal color, a
# wrapped line starts under the text of the note, and one blank line
# separates two notes. The plain screen has the same layout with no color.
# Owner, 2026-10-26: "use bullet points or whatever ... and add white space".
class FlagNote(str):
    """One whole note of the NOTES block that carries the flag mark."""


class DimNote(str):
    """One whole note of the NOTES block that shows dim (Added 2026-10-28,
    second look): the line of a second look that stopped."""


# The tags of a note: the words before ": " at the start of a note. A tag of
# up to SHORT_TAG characters takes the column of TAG_COLUMN characters, so
# the text of every such note starts in one column, as in the mockup
# ("needed  ", "limit   "). A longer tag is followed by two spaces.
# CHANGED (2026-10-28, second look): the tags of the points of a second look
# (found, cause, change, before, after and total), as in the mockups of the
# design. Owner, 2026-10-28: "Yes, good Lets try to do everything".
NOTE_TAGS = ("needed", "limit", "basis", "version basis", "Stata", "routes",
             "rename", "head rule", "Own-use production",
             SET_BY_YOU.rstrip(": "), DO_FILE_TAG,
             "found", "cause", "change", "before", "after", "total",
             "recreated")
SHORT_TAG = 6
TAG_COLUMN = 8
LONG_TAG = 20
# CHANGED (2026-11-04, card spacing): a bullet line holds the bullet and at
# most PROSE_WIDTH columns of text (BLOCK_TEXT_WIDTH). It was LINE_LIMIT -
# CARD_LABEL - 4 (84).
NOTE_WIDTH = BLOCK_TEXT_WIDTH
# The tags of the points of the REUSE block, and the column of their text.
REUSE_TAGS = ("recommendation", "reference", "why", "source", "change",
              "new source", "run")
REUSE_COLUMN = 16


def note_parts(text: str, tags: Sequence[str] = NOTE_TAGS) -> tuple[str | None, str]:
    """(the tag, the rest) of one note, or (None, the note) for a note with
    no tag."""
    clean = _terminal_text(text).strip()
    for tag in tags:
        if clean.startswith(tag + ": "):
            return tag, clean[len(tag) + 2:].strip()
    return None, clean


def bullet_lines(screen: plan_page.Screen, head: str, text: str, *,
                 shown: int | None = None, width: int = NOTE_WIDTH,
                 hang: int | None = None) -> list[str]:
    """One bullet: the bullet glyph, ``head`` (already painted, ``shown``
    columns wide on the screen), then ``text`` wrapped at its words. A
    wrapped line starts under the first letter of the text, or ``hang``
    columns after the bullet glyph when it is given. No word is cut."""
    # CHANGED (2026-10-27, screen layout): the bullet is blue and the sub
    # dash is dim, as on the compare page (BULLET_COLOR and SUB_COLOR in
    # harmonize_compare.py), so the two screens look the same.
    start = len(screen.marks["bullet"]) + 1
    mark = screen.c("c", screen.marks["bullet"])
    lead = start + (len(head) if shown is None else shown)
    pieces = textwrap.wrap(_terminal_text(text), max(20, width - lead),
                           break_on_hyphens=False) or [""]
    if hang is not None and len(pieces) > 1:
        rest = textwrap.wrap(" ".join(pieces[1:]), max(20, width - start - hang),
                             break_on_hyphens=False)
        return [mark + " " + head + pieces[0],
                *(" " * (start + hang) + piece for piece in rest)]
    return [mark + " " + head + pieces[0],
            *(" " * lead + piece for piece in pieces[1:])]


def notes_lines(screen: plan_page.Screen, notes: Sequence[str], *,
                tags: Sequence[str] = NOTE_TAGS, column: int | None = None,
                spaced: bool = True) -> list[str]:
    """The lines of the NOTES block: one bullet for each note, with one
    blank line between two notes (Added 2026-10-26, screen layout).

    A FlagNote has the yellow flag mark before its text. Another note with a
    tag has its tag in blue. A note with no tag has its text alone.
    ``tags``, ``column`` and ``spaced`` serve another block of points (the
    REUSE block): its tags, one column for the text of every tag, and a
    blank line only before a note of two or more lines (the screen rule
    S1)."""
    lines: list[str] = []
    last = 0
    for note in notes:
        text = _terminal_text(note).strip()
        if not text:
            continue
        start = len(lines)
        if isinstance(note, FlagNote):
            mark = screen.marks["flag"]
            held = bullet_lines(screen, screen.c("y", mark) + " ", text,
                                shown=len(mark) + 1, width=BLOCK_TEXT_WIDTH)
        elif isinstance(note, DimNote):
            # CHANGED (2026-10-28, second look): a dim note is laid out as a
            # note with no tag, and the bullet and the text show dim.
            lead = len(screen.marks["bullet"]) + 1
            pieces = textwrap.wrap(text, max(20, BLOCK_TEXT_WIDTH - lead),
                                   break_on_hyphens=False) or [""]
            held = [screen.c("dim", screen.marks["bullet"] + " " + pieces[0]),
                    *(" " * lead + screen.c("dim", piece) for piece in pieces[1:])]
        else:
            tag, rest = note_parts(text, tags)
            if tag is None:
                held = bullet_lines(screen, "", text, shown=0, width=BLOCK_TEXT_WIDTH)
            elif len(tag) > LONG_TAG:
                # A tag of several words keeps its colon, and a wrapped line
                # starts under its first letter, so the text keeps the width.
                held = bullet_lines(screen, screen.c("c", tag) + ": ", rest,
                                    shown=len(tag) + 2, width=BLOCK_TEXT_WIDTH, hang=0)
            else:
                width = column if column is not None and len(tag) + 2 <= column \
                    else TAG_COLUMN if len(tag) <= SHORT_TAG else len(tag) + 2
                held = bullet_lines(screen, screen.c("c", tag)
                                    + " " * (width - len(tag)), rest, shown=width,
                                    width=BLOCK_TEXT_WIDTH)
        if start and (spaced or len(held) > 1 or last > 1):
            lines.append("")
        lines += held
        last = len(held)
    return lines


def _shared_payload(root: Path) -> tuple[dict[str, Any], Path] | None:
    """The shared payload of the attempt and its path, or None."""
    try:
        task = _read_json(_artifact_path(root, "task.json"))
        pointer = task.get("shared_payload")
        ref = pointer.get("ref") if isinstance(pointer, Mapping) else None
        if not isinstance(ref, str) or Path(ref).is_absolute() or ".." in ref:
            return None
        path = root.parents[3] / ref
        return _read_json(path), path
    except (ProposalReviewError, IndexError, OSError, ValueError):
        return None


def _code_key(value: Any) -> str:
    """One text per stored code: 1 and 1.0 are the same numeric code.

    CHANGED (2026-10-01, B4b item 14): the body moved to
    source_labels.code_key, so the recode label rule keys a code as the
    card does (CHECKER K6)."""
    return source_labels.code_key(value)


def _stored_key(value: Any, kind: Any = None) -> str:
    """One text per stored code on both sides of a comparison.

    CHANGED (2026-09-29, data logic): the profile of a numeric column can
    hold the stored code 1 as the text "1.0". A numeric column, or a number
    in a column without a profile, gets its code as a plain decimal without
    an exponent, so 1, 1.0 and "1.0" all give "1". Other codes keep
    ``_code_key``.

    CHANGED (2026-10-01, B4b item 14): the body moved to
    source_labels.stored_key (CHECKER K6).
    """
    return source_labels.stored_key(value, kind)


def _key_order(key: str) -> tuple:
    """Sort numeric code keys by value and the other keys as text."""
    try:
        number = Decimal(key)
    except (InvalidOperation, ValueError):
        return (1, Decimal(0), key)
    return (0, number, "") if number.is_finite() else (1, Decimal(0), key)


def _column_kinds(root: Path | None) -> dict[str, Any]:
    """The profile kind of each profiled column. No data row is read."""
    columns = _profile_columns(root) if root is not None else None
    return {str(column.get("variable")): column.get("kind")
            for column in columns or []}


def _profile_columns(root: Path) -> list[Mapping[str, Any]] | None:
    """The columns of the categorical profile of the attempt's payload,
    or None when the profile cannot be read. No data row is read."""
    held = _shared_payload(root)
    pointer = held[0].get("categorical_profiles") if held else None
    if not isinstance(pointer, Mapping) \
            or pointer.get("ref") != "categorical-profiles.json":
        return None
    try:
        profiles = _read_json(held[1].parent / pointer["ref"])
    except ProposalReviewError:
        return None
    return [column for column in profiles.get("columns") or []
            if isinstance(column, Mapping)]


def _dataset_labels(root: Path) -> dict[str, dict[str, str]] | None:
    """The effective value label ("" for none) of each profiled stored
    code, by column, or None when the profile cannot be read.

    The labels come from the categorical profile of the attempt's payload,
    so they are the labels that the model saw."""
    columns = _profile_columns(root)
    if columns is None:
        return None
    labels: dict[str, dict[str, str]] = {}
    for column in columns:
        codes = labels.setdefault(str(column.get("variable")), {})
        for value in column.get("values") or []:
            if isinstance(value, Mapping):
                key = _stored_key(value.get("raw_value"), column.get("kind"))
                codes[key] = _terminal_text(
                    value.get("effective_value_label")).strip()
    return labels


def _variable_labels(root: Path) -> dict[str, str]:
    """The variable label of each column of the attempt's shared payload,
    or {} when the payload cannot be read. A column with no label is left
    out.

    Added (2026-10-01, B4b item 20). The label is the ``variable_label`` of
    the payload column: the effective label after prep's label review,
    which the find also sees (decision B4b-D15). Labels are metadata, never
    a data value."""
    held = _shared_payload(root)
    labels: dict[str, str] = {}
    for column in (held[0].get("columns") or []) if held else []:
        if not isinstance(column, Mapping) \
                or not isinstance(column.get("variable"), str):
            continue
        label = _terminal_text(column.get("variable_label")).strip()
        if label:
            labels[column["variable"]] = label
    return labels


# The room for a column line of "codes used": 88 - 2 - CARD_LABEL.
COLUMN_LINE_ROOM = 88 - 2 - CARD_LABEL
# The least room for a label in parentheses after the name. With less room,
# the label goes on its own line under the name.
COLUMN_LABEL_ROOM = 12


def _column_head(screen: plan_page.Screen, name: str, label: str) -> list[str]:
    """The lines of one source column in "codes used": the name, then its
    variable label in parentheses when it has one.

    Added (2026-10-01, B4b item 20). Owner, 2026-10-01: "we are seeing the
    variables in logic and what their category labels mean but we dont see
    what the variable label is... maybe here we could put the label in
    parentheses like wklw (label)". The name keeps its cyan color. A line
    stays within COLUMN_LINE_ROOM characters.

    CHANGED (2026-10-01, B4b simulation fix F4): the whole column name
    shows. Before, a name longer than 20 characters was cut, for example
    "G5_Type_of_employ...", against the owner's "no cut" items 20, 21 and
    24. When the name leaves less than COLUMN_LABEL_ROOM characters for the
    label, the label goes on the next line.

    CHANGED (2026-10-08, card no cuts): a long label wraps at its words
    inside the parentheses, and its next lines start under the label. It
    was cut with "...)". Owner, 2026-10-08: "we don't like
    trunctation.... dont put ..."."""
    shown = _terminal_text(name).strip()
    if not label:
        return [screen.c("c", shown)]
    room = COLUMN_LINE_ROOM - len(shown) - len(" ()")
    if room < COLUMN_LABEL_ROOM:
        pieces = textwrap.wrap(f"{label})", COLUMN_LINE_ROOM - len("  ("))
        return [screen.c("c", shown), "  (" + pieces[0],
                *["   " + piece for piece in pieces[1:]]]
    pieces = textwrap.wrap(f"{label})", room + len(")"))
    indent = " " * (len(shown) + len(" ("))
    return [screen.c("c", shown) + " (" + pieces[0],
            *[indent + piece for piece in pieces[1:]]]


def _label_key(text: str) -> str:
    """A label without case, punctuation or a leading code number."""
    words = re.sub(r"[\W_]+", " ", text.casefold()).split()
    while words[1:] and words[0].isdigit():
        words = words[1:]
    return " ".join(words)


def _labels_differ(stored: str | None, answer: str | None) -> bool:
    """A hint only: both labels exist and neither holds the other."""
    if not stored or not answer:
        return False
    first, second = _label_key(stored), _label_key(answer)
    return bool(first and second) and first not in second \
        and second not in first


def _document_files(root: Path) -> dict[str, str]:
    """The file name of each questionnaire document of the shared payload
    manifest, by its id. Added (2026-10-01, B4b item 14) for the code label
    source of a recode row."""
    held = _shared_payload(root)
    holder = held[0].get("questionnaires") if held else None
    holder = holder if isinstance(holder, Mapping) else {}
    names: dict[str, str] = {}
    for key in ("documents", "files"):
        for item in holder.get(key) or []:
            if isinstance(item, Mapping) and isinstance(item.get("ref"), str) \
                    and isinstance(item.get("id"), str):
                names[item["id"]] = _terminal_text(Path(item["ref"]).name)
    return names


# The widths of the three text columns of SOURCE: source variable, kind and
# question. Each column has a gap of 1 after it, and the page follows.
_SOURCE_WIDTHS = (15, 15, 35)


def _source_row(cells: Sequence[Any], page: str) -> list[str]:
    """One SOURCE row: each cell wraps at its words inside its column, and
    the page stays on the first line.

    Added (2026-10-08, card no cuts). Before, each cell was cut with "...",
    for example 'B5 "Is [NAME] currently attendin...' and "provided
    cla...". Owner, 2026-10-08, on the mockup of the wrapped question: "Yes
    tahts perfect!". A short row keeps its one line. A name longer than its
    column folds after an underscore (_CellWrapper)."""
    folded = [_CellWrapper(width=width).wrap(_terminal_text(cell).strip()) or [""]
              for cell, width in zip(cells, _SOURCE_WIDTHS)]
    lines = []
    for index in range(max(len(pieces) for pieces in folded)):
        parts = [pieces[index] if index < len(pieces) else ""
                 for pieces in folded]
        line = "".join(f"{part:<{width + 1}}"
                       for part, width in zip(parts, _SOURCE_WIDTHS))
        lines.append(line + page if index == 0 else line.rstrip())
    return lines


def _source_lines(proposal: Mapping[str, Any], root: Path) -> list[str]:
    """CHANGED (2026-10-08, card no cuts): a long question, source variable
    or kind wraps inside its column (_source_row). Nothing is cut with
    "...". Owner, 2026-10-08: "Yes tahts perfect!"."""
    questions = {item.get("id"): item for item in proposal.get("questions") or []
                 if isinstance(item, Mapping)}
    sources = {item.get("id"): item for item in proposal.get("sources") or []
               if isinstance(item, Mapping)}
    lines = [f"{'source variable':<16}{'kind':<16}{'question':<36}page"]
    shown: set[str] = set()
    for binding in proposal.get("bindings") or []:
        if not isinstance(binding, Mapping):
            continue
        question = questions.get(binding.get("question_id"), {})
        label = _terminal_text(question.get("printed_id")
                               or binding.get("question_id") or "question")
        wording = _terminal_text(question.get("text_en")).strip()
        cell = f'{label} "{wording}"' if wording else label
        page = question.get("page")
        page_text = str(page) if isinstance(page, int) else "-"
        for source_id in binding.get("source_ids") or ["(none)"]:
            kind = _words((sources.get(source_id) or {}).get("kind")) or "-"
            lines += _source_row((source_id, kind, cell), page_text)
            shown.add(str(source_id))
    for source_id, source in sources.items():
        if str(source_id) in shown:
            continue
        kind = source.get("kind")
        question = ("(not asked: NSO-derived)"
                    if kind == "provided_classification" else "-")
        lines += _source_row((source_id, _words(kind), question), "-")
    for source_id, source in sources.items():
        codes = source.get("missing_codes") or []
        if codes:
            lines.append(f"{_terminal_text(source_id)} missing codes: "
                         + ", ".join(_scalar_text(code) for code in codes))
    # CHANGED (2026-10-01, B2 new constructions): a derived operation reads
    # the approved detailed variable, which is no assembled source.
    construction = proposal.get("construction")
    detail = construction.get("detail_variable") \
        if isinstance(construction, Mapping) else None
    if isinstance(detail, str) and detail:
        lines += _source_row((detail, "approved GLD", "-"), "-")
    # CHANGED (2026-10-04, build D2a): the count of hsize reads the approved
    # hhid, which is no assembled source either.
    key = construction.get("key_variable") if isinstance(construction, Mapping) else None
    if isinstance(key, str) and key:
        lines += _source_row((key, "approved GLD", "-"), "-")
    # CHANGED (2026-10-02, card cuts): SOURCE has no "questionnaire <file>"
    # rows. The plan page and the questionnaire prompt name the same files
    # (option C6 of the screens brainstorm). Owner, 2026-10-02: "Yes to the
    # four options in screen report".
    return lines


# CHANGED (2026-10-04, lstatus fix A3, F25): the lstatus card has no UNIVERSE
# block. Owner, 2026-10-04: "yes" to "remove the UNIVERSE block". Its three
# facts move: the universe is the first fact line of NUMBERS, as on every
# card (_universe_numbers); the recall period is the first fact line of LOGIC
# (_recall_lines); and the labor-age rule is a fact line of NUMBERS under the
# people asked (_labor_age_lines). Before, the card showed "UNIVERSE always"
# above "universe everyone".
LABOR_AGE_PENDING = ("labor-age rule pending, so approval applies to routing "
                     "logic only")
LABOR_AGE_WORDS = "missing when approved age < minlaborage or blank: {people}"
# CHANGED (2026-10-08, the education-age rule): the lines of the rule of the
# section "Correction min age" on the cards of its variables (school,
# literacy, educat7, educat_orig, and educat5 and educat4 from educat7).
# With age and ed_mod_age approved, the universe line says who is left, and
# the fact line under the people asked gives the people that the rule left
# out. Else the flag says that the rule is pending. Owner report,
# 2026-10-08: "the universe of the educat7 is saying all... but i already
# stipulated in edmodage that the minimum age is... but still calcuates for
# all".
_EDUCATION_AGE_GATE = "education_age_gate"
EDUCATION_AGE_PENDING = ("education-age rule pending, so approval applies to "
                         "the coding only")
EDUCATION_AGE_FACT = "age rule"
EDUCATION_AGE_WORDS = "missing when approved age < ed_mod_age: {people}"
EDUCATION_AGE_UNIVERSE = "approved age >= ed_mod_age or blank"
EDUCATION_AGE_OUTSIDE = "approved age < ed_mod_age"
EDUCATION_AGE_ROW = "education-age rule: age < ed_mod_age"


def _recall_lines(proposal: Mapping[str, Any]) -> list[str]:
    """The recall period of the lstatus scope as one fact, then a blank
    line, or nothing when the scope has none. One fact a line (CARD-RULES
    section 7, rule 11)."""
    scope = proposal.get("scope")
    scope = scope if isinstance(scope, Mapping) else {}
    period = _terminal_text(scope.get("reference_period")).strip()
    return [*_fact("recall period", period), ""] if period else []


def _labor_age_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                     age_gate: Mapping[str, Any]) -> list[str]:
    """The labor-age rule as one fact of NUMBERS. It names the approved age,
    because the universe tests the column of the scope and the rule tests
    the approved age and minlaborage (F24). A pending rule keeps its flag."""
    if age_gate.get("status") != "applied":
        return [_flagged(screen, "flag", LABOR_AGE_PENDING)]
    count = _count(age_gate.get("rows_set_missing"))
    return _fact("labor-age rule", LABOR_AGE_WORDS.format(
        people=_people(count, proposal)))


def _education_age_gate(diagnostics: Any) -> Mapping[str, Any] | None:
    """The education-age rule of a result, or None for a result with no
    rule (Added 2026-10-08, the education-age rule)."""
    gate = diagnostics.get(_EDUCATION_AGE_GATE) \
        if isinstance(diagnostics, Mapping) else None
    return gate if isinstance(gate, Mapping) else None


def _education_age_applied(diagnostics: Any) -> bool:
    """True when the education-age rule of a result applies."""
    gate = _education_age_gate(diagnostics)
    return gate is not None and gate.get("status") == "applied"


def _education_age_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                         gate: Mapping[str, Any]) -> list[str]:
    """The education-age rule as one fact of NUMBERS, with the people that
    it left out of the universe, or the flag of a pending rule (Added
    2026-10-08, the education-age rule)."""
    if gate.get("status") != "applied":
        return [_flagged(screen, "flag", EDUCATION_AGE_PENDING)]
    return _fact(EDUCATION_AGE_FACT, EDUCATION_AGE_WORDS.format(
        people=_people(_count(gate.get("rows")), proposal)))


def _check_education_age(diagnostics: Mapping[str, Any], variable: str) -> None:
    """The education-age rule of a result: a variable of the rule only, a
    status, and the people that it left out (0 for a pending rule), who
    are among the people outside the universe. A result saved before the
    rule has none. Added (2026-10-08, the education-age rule)."""
    if _EDUCATION_AGE_GATE not in diagnostics:
        return
    try:
        try:
            from . import template_adapter  # noqa: PLC0415
        except ImportError:
            import template_adapter  # noqa: PLC0415
        ruled = bool(template_adapter.education_age_rules(variable))
    except (ImportError, ValueError, OSError):
        ruled = False
    gate = diagnostics[_EDUCATION_AGE_GATE]
    if not ruled or not isinstance(gate, Mapping) \
            or set(gate) != {"status", "rows"} \
            or gate.get("status") not in _AGE_GATE_STATUSES \
            or not _summary_count(gate.get("rows")) \
            or (gate["status"] == "pending_dependencies" and gate["rows"] != 0) \
            or gate["rows"] > _count(diagnostics.get("out_of_scope_rows")):
        raise ProposalReviewError(
            "result.json contains an invalid education-age diagnostic")


def _stata_codes(proposal: Mapping[str, Any]) -> tuple[dict, dict]:
    """From the proposal's bindings: for each question, the (column, stored
    code) pairs of each question code, and the columns of each question."""
    codes: dict[Any, dict[str, list[tuple[str, Any]]]] = {}
    columns: dict[Any, list[str]] = {}
    for binding in proposal.get("bindings") or []:
        if not isinstance(binding, Mapping):
            continue
        question = binding.get("question_id")
        columns[question] = [_terminal_text(name)
                             for name in binding.get("source_ids") or []]
        held = codes.setdefault(question, {})
        for link in binding.get("code_map") or []:
            if isinstance(link, Mapping):
                held.setdefault(_code_key(link.get("question_code")), []).extend(
                    (_terminal_text(link.get("source_id")), code)
                    for code in link.get("stored_codes") or [])
    return codes, columns


def _stata_text(condition: Any, codes: Mapping, columns: Mapping,
                used: list | None = None) -> tuple[str, str]:
    """The condition in Stata-like syntax over the source variables and
    their stored codes, and its kind: "atom", "and" or "or". ``used`` gets
    each (source variable, stored code) that a comparison uses."""
    if not isinstance(condition, Mapping) or condition.get("unresolved") is True:
        return "unresolved", "atom"
    if condition.get("always") is True:
        return "always", "atom"
    if "not" in condition:
        return f"!({_stata_text(condition['not'], codes, columns, used)[0]})", "atom"
    for key, joiner, other in (("all", " & ", "or"), ("any", " | ", "and")):
        children = condition.get(key)
        if isinstance(children, list):
            parts = [_stata_text(child, codes, columns, used) for child in children]
            return (joiner.join(f"({text})" if kind == other else text
                                for text, kind in parts),
                    "and" if key == "all" else "or")

    def names(reference: Any) -> list[str]:
        reference = reference if isinstance(reference, Mapping) else {}
        if "question_id" in reference:
            return columns.get(reference["question_id"]) \
                or [_terminal_text(reference["question_id"])]
        name = reference.get("source_id", reference.get("gld_variable"))
        return [_terminal_text(name)] if isinstance(name, str) else ["?"]

    operator = str(condition.get("operator"))
    symbol = {"eq": "==", "ne": "!=", "lt": "<", "le": "<=", "gt": ">",
              "ge": ">=", "in": "==", "not_in": "!=", "contains_any": "==",
              "contains_all": "=="}.get(operator, "?")
    joiner = " & " if operator in {"ne", "not_in", "contains_all"} else " | "
    reference = condition.get("input", condition.get("left"))
    if "right" in condition:
        return (f"{names(reference)[0]} {symbol} "
                f"{names(condition.get('right'))[0]}"), "atom"
    value = condition.get("value")
    tests: list[str] = []
    question = reference.get("question_id") if isinstance(reference, Mapping) else None
    for item in value if isinstance(value, list) else [value]:
        if item is None:
            tests += [("!" if symbol == "!=" else "") + f"missing({name})"
                      for name in names(reference)]
            continue
        pairs = [(name, item) for name in names(reference)]
        if question is not None and operator not in {"lt", "le", "gt", "ge"}:
            pairs = codes.get(question, {}).get(_code_key(item)) or pairs
        if used is not None and "gld_variable" not in reference:
            if operator in {"lt", "le", "gt", "ge"}:
                # A comparison still puts its variable in the legend.
                used += [(name, _COMPARED) for name, _ in pairs]
            else:
                used += pairs
        tests += [f"{name} {symbol} {_code_key(code)}" for name, code in pairs]
    text = joiner.join(tests)
    return (f"({text})" if len(tests) > 1 else text), "atom"


def _table(header: Sequence[str], rows: Sequence[tuple[str, Sequence[str]]],
           widths: Sequence[int], *, spaced: bool = True) -> list[str]:
    """A LOGIC table: the heading, then the numbered rows with one blank
    line between two rows.

    CHANGED (2026-10-04, routes for every category variable): ``spaced``
    False gives no blank line between two rows, as the mockup of the route
    card shows (owner: "ok that looks good")."""
    lines = _table_lines(header, widths)
    for index, (number, cells) in enumerate(rows):
        lines += ([""] if index and spaced else []) + _table_lines(cells, widths, number)
    return lines


class _CellWrapper(textwrap.TextWrapper):
    """The fold of a table cell: between words, and inside a word that is
    longer than a whole line only after an underscore.

    Added (2026-10-01, B4b simulation fix F4). TextWrapper calls
    _handle_long_word for a word longer than a whole line. This wrapper puts
    the part of the word up to its last underscore that fits on the line.
    With no such underscore it starts the word on the next line, and on an
    empty line it cuts the word at the width, as TextWrapper does."""

    def _handle_long_word(self, reversed_chunks, cur_line, cur_len, width):
        room = max(width - cur_len, 1)
        chunk = reversed_chunks[-1]
        # An underscore at the start of the word is no fold point.
        end = chunk.rfind("_", 1, room) + 1
        if end > 0:
            cur_line.append(chunk[:end])
            reversed_chunks[-1] = chunk[end:]
        elif cur_line:
            # The line ends here, and the next line starts with the word.
            return
        else:
            cur_line.append(chunk[:room])
            reversed_chunks[-1] = chunk[room:]


def _table_lines(cells: Sequence[str], widths: Sequence[int],
                 number: str = "") -> list[str]:
    """One table row in fixed columns after a route number column of 3.
    Each cell but the last wraps inside its column, and its next lines
    indent by two spaces. The last cell is short: it never wraps and stays
    on the first line.

    CHANGED (2026-10-01, B4b items 21 and 24): a cell shows its whole text,
    folded over as many lines as it needs, with no cut. The line limit of
    fix 5 (2026-09-30) is gone. Owner, 2026-10-01: "can we just show as many
    lines".

    CHANGED (2026-10-01, B4b simulation fix F4): a cell folds between words
    (_CellWrapper). A name longer than its column folds after an
    underscore, for example "G5_Type_of_" and "employment_sought". Before,
    the fold fell in the middle of a name ("G5_Type_of_emp", "loyment_sought").
    """
    held = [_CellWrapper(width=width - 2, subsequent_indent="  ",
                         break_on_hyphens=False).wrap(_terminal_text(cell)) or [""]
            for cell, width in zip(cells[:-1], widths)]
    held.append([_terminal_text(cells[-1])])
    lines = []
    for index in range(max(len(cell) for cell in held)):
        parts = [cell[index] if index < len(cell) else "" for cell in held]
        lines.append((f"{number:<3}" if not index else "   ")
                     + "".join(f"{part:<{width}}" for part, width
                               in zip(parts, widths)).rstrip())
    return lines


def _logic_lines(screen: plan_page.Screen, construction: Mapping[str, Any],
                 proposal: Mapping[str, Any], root: Path | None = None,
                 result: Mapping[str, Any] | None = None) -> list[str]:
    """Two tables of the same routes in the same order: the questionnaire
    chain with its conclusion, then the data condition with the agent's
    interpretation and the GLD map.

    CHANGED (2026-09-29, card keys): the data table writes the condition in
    Stata-like syntax over the source variables and their stored codes.

    CHANGED (2026-10-05, option B): a route of lstatus can take its chain
    from the data. Then the questionnaire table gets the title of the chain
    (chain_title), and under it the steps of the chain with the counts of
    ``result`` and the flag to check the chain (chain_step_lines), as on
    the route card of another category variable. With the printed chain
    the lines do not change."""
    strategy = construction.get("strategy")
    if strategy is None:
        return ["no construction (the proposal is unresolved)"]
    operation = _operation_line(construction, str(proposal.get("variable")))
    if operation is not None:
        lines = _fold(operation)
        if construction.get("operation") == _ARITHMETIC:
            lines += _fold(blank_rule_line(proposal) or "")
        return lines
    if strategy in {"verified_gld_variable_retained", "direct_copy"}:
        source = _terminal_text(construction.get("source_id") or "unknown")
        conversion = _words(construction.get("conversion") or "identity")
        line = [f"copy {source} to lstatus ({conversion})"]
        # CHANGED (2026-10-27, the card agent marks): "set by you" on a copy
        # that the person directed.
        if schema_catalog.directed(schema_catalog.person_parts(dict(proposal)),
                                   "/construction"):
            return _set_by_you(screen, line)
        return line
    codes, columns = _stata_codes(proposal)
    title = chain_title(proposal)
    lines = (_question_lines(screen, construction, proposal, heading=title,
                             residual=True)
             if construction.get("routes") else [])
    steps = chain_step_lines(screen, proposal, result) \
        if construction.get("routes") else []
    if steps:
        lines += [""] + steps
    used: list[tuple[str, Any]] = []

    # CHANGED (2026-10-26, screen layout): the data part has the layout of
    # the questionnaire part: the GLD value first, in bold, the words of the
    # agent under it, and one bullet for each "|" alternative. It was a
    # table with the columns data, interpretation and GLD map.
    def gld(value: Any) -> str:
        return f"{VARIABLE} = {'.' if value is None else _scalar_text(value)}"

    lines += ([""] if lines else []) + ["data"]
    # CHANGED (2026-10-27, the card agent marks): a row or a route that the
    # person directed ends with the dim words "set by you".
    parts = schema_catalog.person_parts(dict(proposal))
    for number, item in enumerate(construction.get("mapping") or [], start=1):
        if isinstance(item, Mapping):
            test = {"input": {"source_id": construction.get("source_id")},
                    "operator": "in", "value": list(item.get("source_codes") or [])}
            lines += _data_route(screen, str(number), gld(item.get("target")),
                                 _data_alternatives(test, codes, columns, used),
                                 _LABELS.get(item.get("target"), ""),
                                 directed=schema_catalog.directed(
                                     parts, f"/construction/mapping/{number - 1}"))
    for number, route in enumerate(construction.get("routes") or [], start=1):
        if not isinstance(route, Mapping):
            continue
        assignment = route.get("assign")
        assignment = assignment if isinstance(assignment, Mapping) else {}
        # CHANGED (2026-09-29, data logic): the interpretation names each
        # step that the data logic replaces, before the explanation.
        # CHANGED (2026-10-01, B4b item 21): the labels and the whole
        # explanation print in full, folded in the column with no cut
        # (decision B4b-D16). Owner, 2026-10-01: "i think the interpretation
        # column is not complete. its truncated... maybe we can just lengthen
        # that?". An empty explanation adds nothing.
        labels = _substitution_labels(route, proposal)
        explanation = _terminal_text(route.get("explanation")).strip()
        meaning = [explanation] if explanation else []
        lines += _data_route(screen, str(number), gld(assignment.get("value")),
                             _data_alternatives(route.get("when"), codes, columns, used),
                             " ".join([*(label + "." for label in labels), *meaning]),
                             directed=schema_catalog.directed(
                                 parts, f"/construction/routes/{number - 1}"))
    fallback = ("No route fits" if construction.get("routes")
                else "No mapping fits")
    # CHANGED (2026-11-14, lstatus residual): code gives 3 after the routes,
    # so the people with no value are the people with a blank age or an age
    # below minlaborage.
    if construction.get("routes"):
        lines += _data_route(screen, "residual", gld(3), [RESIDUAL_WHEN],
                             RESIDUAL_MEANING)
        fallback = "The age is blank or below minlaborage."
    lines += ["", _route_head(screen, "otherwise", gld(None))]
    lines += _wrap_at(fallback, ROUTE_TEXT, " " * ROUTE_TEXT)
    return lines + ([""] + _codes_lines(screen, proposal, used, root)
                    if used else [])


def _substitution_labels(route: Mapping[str, Any],
                         proposal: Mapping[str, Any]) -> list[str]:
    """One label per substitution of a route: "proxy for A1, A2: Status" or
    "provided: Employed". The reason stays in proposal.json."""
    questions = {item.get("id"): item for item in proposal.get("questions") or []
                 if isinstance(item, Mapping)}
    labels: list[str] = []
    for item in route.get("substitutes") or []:
        if not isinstance(item, Mapping):
            continue
        sources = ", ".join(_terminal_text(source).strip()
                            for source in item.get("source_ids") or [])
        if item.get("kind") == "provided":
            labels.append(f"provided: {sources}")
            continue
        printed = ", ".join(
            _terminal_text((questions.get(key) or {}).get("printed_id") or key).strip()
            for key in item.get("questions") or [])
        labels.append(f"proxy for {printed}: {sources}")
    return labels


# The privacy gate's reasons for a column whose codes it withheld.
_WITHHELD_WORDS = {
    "row_identifier_values_not_enumerated": "a row identifier",
    "more_than_40_distinct_values": "more than 40 distinct values",
    "non_integer_numeric_values_not_enumerated": "values that are not whole numbers",
    "free_text_values_not_enumerated": "free text",
}
# CHANGED (2026-10-08, card no cuts): the most codes of one column in "codes
# used", in the vertical form (_codes_lines) and in the horizontal form
# (_compact_codes_lines). It was LEGEND_CODE_LIMIT, 12. Owner, 2026-10-08:
# "lets show all the codes per variable and maybe we should add whites
# space. so up the limit is up to 50 codes".
CODES_USED_LIMIT = 50
# The widest column name that keeps the codes on the line of the name.
_CODES_NAME_WIDTH = 20


def _more_codes(count: int) -> str:
    """"1 more code" or "3 more codes"."""
    return f"{count:,} more {'code' if count == 1 else 'codes'}"


def _legend_pair(code: str, label: str) -> list[str]:
    """One code of the vertical legend, "  1 = Yes". A long label wraps at
    its words onto the next lines, under the label.

    Added (2026-10-08, card no cuts). Before, a long label was cut with
    "...". Owner, 2026-10-08: "we don't like trunctation.... dont put
    ...". A code longer than 20 characters puts the next lines under the
    place of a label after a code of 20."""
    indent = 2 + min(len(code), _CODES_NAME_WIDTH) + len(" = ")
    return textwrap.wrap(_terminal_text(f"{code} = {label}"), COLUMN_LINE_ROOM,
                         initial_indent="  ", subsequent_indent=" " * indent)


# The legend marker for a variable that a condition compares with >, >=,
# < or <=. The variable gets a block, but the comparison adds no code.
_COMPARED = object()


def _codes_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                 used: Sequence[tuple[str, Any]], root: Path | None) -> list[str]:
    """The legend under the data table: one block per source variable that
    the conditions use, in first-use order, including a variable that is
    only compared with >, >=, < or <=.

    CHANGED (2026-09-29, card keys): each block lists all the codes of the
    variable in the saved categorical profile, at most CODES_USED_LIMIT.
    The meaning is the dataset's own label, then the questionnaire answer
    that the code map pairs with the code. A variable that is not in the
    profile lists the codes that the conditions use. Labels and codes only,
    never a data value.

    CHANGED (2026-10-08, card no cuts): a block lists up to 50 codes (it was
    12), and no code or label is cut with "...". A long label wraps under
    the label (_legend_pair). Owner, 2026-10-08: "we don't like
    trunctation.... dont put ..." and "so up the limit is up to 50
    codes"."""
    profile = {str(column.get("variable")): column for column in
               (_profile_columns(root) if root is not None else None) or []}
    # CHANGED (2026-09-29, data logic): both sides key a stored code with
    # _stored_key and the profile kind of its column, so 1 and "1.0" match.
    kinds = {name: column.get("kind") for name, column in profile.items()}
    questions = {item.get("id"): item for item in proposal.get("questions") or []
                 if isinstance(item, Mapping)}
    answers: dict[tuple[str, str], str | None] = {}
    for binding in proposal.get("bindings") or []:
        if not isinstance(binding, Mapping):
            continue
        question = questions.get(binding.get("question_id"), {})
        for link in binding.get("code_map") or []:
            if isinstance(link, Mapping):
                source = _terminal_text(link.get("source_id"))
                for code in link.get("stored_codes") or []:
                    answers.setdefault(
                        (source, _stored_key(code, kinds.get(source))),
                        _option_label(question, link.get("question_code")))
    groups: dict[str, dict[str, Any]] = {}
    for name, code in used:
        held = groups.setdefault(name, {})
        if code is not _COMPARED:
            held[_stored_key(code, kinds.get(name))] = code
    variable_labels = _variable_labels(root) if root is not None else {}
    lines = ["codes used"]
    for index, (name, held) in enumerate(groups.items()):
        lines += ([""] if index else []) + _column_head(
            screen, name, variable_labels.get(name, ""))
        column = profile.get(name)
        labels: dict[str, str] = {}
        if column is not None and column.get("status") == "withheld":
            reason = column.get("withheld_reason")
            words = _WITHHELD_WORDS.get(reason) or _words(reason) or "withheld"
            lines.append(f"  codes not listed ({words})")
            continue
        if column is not None:
            values = [value for value in column.get("values") or []
                      if isinstance(value, Mapping)]
            kind = column.get("kind")
            held = {_stored_key(value.get("raw_value"), kind): value.get("raw_value")
                    for value in values}
            labels = {_stored_key(value.get("raw_value"), kind): _terminal_text(
                value.get("effective_value_label")).strip() for value in values}
        if not held:
            lines.append("  values not listed (used in a comparison such as >= or <)")
            continue
        order = sorted(held, key=_key_order)
        for key in order[:CODES_USED_LIMIT]:
            answer = answers.get((name, key))
            label = labels.get(key) or (f"{answer} (questionnaire)" if answer
                                        else "no label")
            lines += _legend_pair(_terminal_text(key).strip(), label)
        if len(order) > CODES_USED_LIMIT:
            lines.append(f"  ({_more_codes(len(order) - CODES_USED_LIMIT)} in "
                         "the profile)")
    return lines


_FLIPPED = {"eq": "ne", "ne": "eq", "in": "not_in", "not_in": "in",
            "lt": "ge", "ge": "lt", "le": "gt", "gt": "le"}


def _answer_step(condition: Any, questions: Mapping) -> tuple[Any, str] | None:
    """One comparison in questionnaire terms: the question id (or the GLD
    variable) and the answer words ("= Yes or No"), or None."""
    if not isinstance(condition, Mapping):
        return None
    operator = str(condition.get("operator"))
    if "not" in condition:
        inner = condition["not"]
        if not isinstance(inner, Mapping) or inner.get("operator") not in _FLIPPED:
            return None
        return _answer_step({**inner, "operator": _FLIPPED[inner["operator"]]},
                            questions)
    reference = condition.get("input")
    reference = reference if isinstance(reference, Mapping) else {}
    value = condition.get("value")
    variable = reference.get("gld_variable")
    if isinstance(variable, str) and "right" not in condition:
        amount = _scalar_text(value)
        words = {"ge": f"of {amount} or more", "le": f"of {amount} or less",
                 "gt": f"over {amount}", "lt": f"under {amount}",
                 "eq": f"= {amount}", "ne": f"is not {amount}"}.get(operator)
        return None if words is None else (variable, words)
    question = questions.get(reference.get("question_id"))
    if question is None or "right" in condition \
            or operator not in {"eq", "ne", "in", "not_in"}:
        return None
    if value is None:
        return question.get("id"), "is blank" if operator == "eq" else "is answered"
    answers = " or ".join(_option_label(question, item) or _scalar_text(item)
                          for item in (value if isinstance(value, list) else [value]))
    return question.get("id"), ("= " if operator in {"eq", "in"} else "is not ") + answers


def _chain_tree(condition: Any, questions: Mapping) -> tuple | None:
    """The questionnaire logic as a tree: ("all", parts), ("any", parts) or
    ("step", (question id, answer words)). A group inside a group of the
    same kind joins its parent. An "always" part of an all adds no step.
    None when a part cannot be written in questionnaire terms.

    CHANGED (2026-09-30, fix 5): the tree keeps every nesting. Before, an
    any could hold comparisons only, so a nested group gave "not stated"."""
    if isinstance(condition, Mapping) and condition.get("always") is True:
        return ("all", [])
    for kind in ("all", "any"):
        children = condition.get(kind) if isinstance(condition, Mapping) else None
        if not isinstance(children, list):
            continue
        parts: list[tuple] = []
        for child in children:
            held = _chain_tree(child, questions)
            if held is None or (kind == "any" and held == ("all", [])):
                return None
            parts += held[1] if held[0] == kind else [held]
        if kind == "any" and not parts:
            return None
        return parts[0] if len(parts) == 1 else (kind, parts)
    piece = _answer_step(condition, questions)
    return None if piece is None else ("step", piece)


def _question_lines(screen: plan_page.Screen, construction: Mapping[str, Any],
                    proposal: Mapping[str, Any], *, wording: bool = True,
                    conclude: Callable[[Any, Any], str] | None = None,
                    otherwise: str = "no labor status",
                    gap: str = "  ",
                    widths: Sequence[int] = _CHAIN_WIDTHS,
                    spaced: bool = True,
                    heading: str = "questionnaire",
                    residual: bool = False) -> list[str]:
    """The questionnaire table: for each route, the chain of questions and
    answers that leads to its conclusion.

    CHANGED (2026-10-04, routes build, addition D): ``heading`` is the title
    of the table, "chain inferred from the data (no questionnaire)" for a
    chain from the data.

    CHANGED (2026-09-29, data logic): the chain is the route's
    questionnaire_when (the questionnaire logic), or its when for a proposal
    without it. Only question numbers, question text and answer labels;
    never a source variable, a stored code or a data value.

    CHANGED (2026-09-30, fix 5): the chain shows the route's logic only. It
    does not add the skip rule (applies_if) of each question that it names.
    On GEO the skip rules gave route 2 a chain of 40 lines that repeated
    the whole A module. An all joins its parts with the arrow in
    questionnaire order, an any joins them with "or", and a nested group
    gets parentheses.

    CHANGED (2026-10-01, B4b item 24): a chain shows whole, folded over as
    many lines as it needs, with no "...". The cut at 4 lines of fix 5 is
    gone. Owner, 2026-10-01: "the logic in the questionnaire is not complete
    because the characters are also truncated... can we just show as many
    lines". The first mention of a question keeps its wording shortened to
    40 characters (decision B4b-D17).

    CHANGED (2026-10-04, routes for every category variable): the route
    card of another variable gives ``wording`` False (the question number
    only, because SOURCE shows the wording), its ``conclude`` (route, value),
    its ``otherwise`` words, one space around the arrow (``gap``) and its
    ``widths``, as the mockup that the owner approved shows ("ok that looks
    good"). The lstatus card does not change.

    CHANGED (2026-10-26, screen layout): the LOGIC layout of the approved
    mockup. One blank line separates two routes. The result comes first, in
    bold, on the line of the route number, and the column of the conclusion
    is gone, so a long condition has the whole width. Each "or" alternative
    is its own bullet, and a follow-up question reads "then" in place of the
    arrow. Two or more answers of the last question of a bullet are sub
    bullets, one for each answer code (a label can hold the word "or"). A
    wrapped line starts under the text of its bullet. The first mention of a
    question keeps its whole wording, with no "..." (the screen rule S6).
    ``gap``, ``widths`` and ``spaced`` stay for the callers and change
    nothing now. Owner, 2026-10-26: "I want the outputs in the screen to have
    some white space ... use bullet points or whatever"."""
    listed = [item for item in proposal.get("questions") or []
              if isinstance(item, Mapping)]
    questions = {item.get("id"): item for item in listed}
    place = {item.get("id"): (item.get("page") if isinstance(item.get("page"), int)
                              else 10 ** 6, index)
             for index, item in enumerate(listed)}
    seen: set[Any] = set()

    def name(key: Any) -> str:
        question = questions.get(key)
        if question is None:
            return _terminal_text(key)
        number = _terminal_text(question.get("printed_id") or key).strip()
        text = _terminal_text(question.get("text_en")).strip() if wording else ""
        if key in seen or not text:
            return number
        seen.add(key)
        return f'{number} "{text}"'

    def conclusion(value: Any) -> str:
        if value is None:
            return "no labor status"
        words = _LABELS.get(value) if isinstance(value, int) \
            and not isinstance(value, bool) else None
        return f"{words.lower()} ({value})" if words else f"value {_scalar_text(value)}"

    lines = [heading]
    for number, route in enumerate(construction.get("routes") or [], start=1):
        if not isinstance(route, Mapping):
            continue
        assignment = route.get("assign")
        assignment = assignment if isinstance(assignment, Mapping) else {}
        result = (conclusion(assignment.get("value")) if conclude is None
                  else conclude(route, assignment.get("value")))
        lines += ["", _route_head(screen, str(number), result)]
        tree = _answer_tree(route.get("questionnaire_when", route.get("when")), questions)
        lines += _route_bullets(screen, tree, name, place)
    # CHANGED (2026-11-14, lstatus residual): ``residual`` adds the residual
    # of lstatus before "otherwise".
    if residual:
        bullet = screen.marks["bullet"]
        lines += ["", _route_head(screen, "residual", conclusion(3))]
        lines += _wrap_at("no 1 or 2, and the age is minlaborage or more",
                          ROUTE_BULLET + len(bullet) + 1,
                          " " * ROUTE_BULLET + screen.c("c", bullet) + " ")
    lines += ["", _route_head(screen, "otherwise", otherwise)]
    return lines


# CHANGED (2026-10-26, screen layout): the parts of the LOGIC layout. The
# columns of a route, counted from the text column of the block: the route
# number at 0, the result at ROUTE_TEXT, a bullet at ROUTE_BULLET, the text
# of a bullet at ROUTE_BULLET + 2, a sub bullet at ROUTE_SUB and its text at
# ROUTE_SUB + 2. The word "otherwise" takes the place of a number.
ROUTE_TEXT = 4
ROUTE_BULLET = 6
ROUTE_SUB = 10
# CHANGED (2026-11-04, card spacing): the routes are prose, so they wrap at
# PROSE_WIDTH. It was LINE_LIMIT - CARD_LABEL - 4 (84).
LOGIC_WIDTH = PROSE_WIDTH
# Added (2026-11-04, card spacing): the widest line of a data condition of
# LOGIC. A condition is code, so it keeps the width of before.
CODE_WIDTH = LINE_LIMIT - CARD_LABEL - 4


def _route_head(screen: plan_page.Screen, number: str, result: str) -> str:
    """The first line of a route: the number, then the result in bold."""
    head = f"{number:<{ROUTE_TEXT}}" if len(number) < ROUTE_TEXT else number + "   "
    return head + screen.c("b", _terminal_text(result).strip())


def _wrap_at(text: str, indent: int, first: str = "", *,
             width: int = LOGIC_WIDTH) -> list[str]:
    """``first`` and ``text`` on lines of at most ``width`` columns; the next
    lines start at ``indent``. A word is never cut."""
    lead = len(_ESCAPE.sub("", first))
    pieces = textwrap.wrap(_terminal_text(text), max(20, width - lead),
                           break_on_hyphens=False, break_long_words=False) or [""]
    return [first + pieces[0], *(" " * indent + piece for piece in pieces[1:])]


def _answers(condition: Any, questions: Mapping) -> tuple[Any, str, list[str]] | None:
    """One comparison in questionnaire terms: the question id (or the GLD
    variable), the words of the operator, and the answer labels, one for
    each answer code. None when the part cannot be written in questionnaire
    terms. The labels come from the code list, so a label that holds the
    word "or" stays one answer."""
    if not isinstance(condition, Mapping):
        return None
    if "not" in condition:
        inner = condition["not"]
        if not isinstance(inner, Mapping) or inner.get("operator") not in _FLIPPED:
            return None
        return _answers({**inner, "operator": _FLIPPED[inner["operator"]]}, questions)
    operator = str(condition.get("operator"))
    reference = condition.get("input")
    reference = reference if isinstance(reference, Mapping) else {}
    value = condition.get("value")
    variable = reference.get("gld_variable")
    if isinstance(variable, str) and "right" not in condition:
        found = _answer_step(condition, questions)
        return None if found is None else (variable, found[1], [])
    question = questions.get(reference.get("question_id"))
    if question is None or "right" in condition \
            or operator not in {"eq", "ne", "in", "not_in"}:
        return None
    if value is None:
        return question.get("id"), "is blank" if operator == "eq" else "is answered", []
    labels = [_option_label(question, item) or _scalar_text(item)
              for item in (value if isinstance(value, list) else [value])]
    return question.get("id"), "=" if operator in {"eq", "in"} else "is not", labels


def _answer_tree(condition: Any, questions: Mapping) -> tuple | None:
    """The questionnaire logic as a tree, as _chain_tree gives it, with the
    answer labels of each comparison: ("all", parts), ("any", parts) or
    ("step", (question id, operator words, labels))."""
    if isinstance(condition, Mapping) and condition.get("always") is True:
        return ("all", [])
    for kind in ("all", "any"):
        children = condition.get(kind) if isinstance(condition, Mapping) else None
        if not isinstance(children, list):
            continue
        parts: list[tuple] = []
        for child in children:
            held = _answer_tree(child, questions)
            if held is None or (kind == "any" and held == ("all", [])):
                return None
            parts += held[1] if held[0] == kind else [held]
        if kind == "any" and not parts:
            return None
        return parts[0] if len(parts) == 1 else (kind, parts)
    piece = _answers(condition, questions)
    return None if piece is None else ("step", piece)


def _route_bullets(screen: plan_page.Screen, tree: tuple | None,
                   name: Callable[[Any], str], place: Mapping) -> list[str]:
    """The bullets of one route: one for each "or" alternative, the second
    and later with "or". The parts of an alternative follow in questionnaire
    order with ", then ". Two or more answers of the last part are sub
    bullets."""
    # CHANGED (2026-10-27, screen layout): the bullet is blue and the sub
    # dash is dim, as on the compare page (BULLET_COLOR and SUB_COLOR in
    # harmonize_compare.py), so the two screens look the same.
    bullet, sub = screen.marks["bullet"], screen.marks["sub"]
    head = " " * ROUTE_BULLET + screen.c("c", bullet) + " "
    text_at = ROUTE_BULLET + len(bullet) + 1
    if tree is None:
        return [head + _flagged(screen, "flag", "not stated")]
    if tree == ("all", []):
        return [head + "everyone in the universe"]

    def first(part: tuple) -> tuple[int, int]:
        if part[0] == "step":
            return place.get(part[1][0], (-1, -1))
        return min((first(item) for item in part[1]), default=(-1, -1))

    def inline(part: tuple, nested: bool = False) -> str:
        kind, parts = part
        if kind == "step":
            key, words, labels = parts
            if not labels:
                return f"{name(key)} {words}"
            return f"{name(key)} {words} " + " or ".join(labels)
        if kind == "all":
            text = ", then ".join(inline(item, True)
                                  for item in sorted(parts, key=first))
        elif all(item[0] == "step" for item in parts) \
                and len({item[1][0] for item in parts}) == 1 \
                and len({item[1][1] for item in parts}) == 1 and parts[0][1][2]:
            # One question with several answers: "Q1 = Yes or No".
            key, words, _labels = parts[0][1]
            text = f"{name(key)} {words} " + " or ".join(
                label for item in parts for label in item[1][2])
        else:
            text = " or ".join(inline(item, True) for item in parts)
        return f"({text})" if nested and len(parts) > 1 else text

    if tree[0] == "any" and all(part[0] == "step" for part in tree[1]) \
            and len({part[1][0] for part in tree[1]}) == 1 \
            and len({part[1][1] for part in tree[1]}) == 1:
        # One question with several answers: one step with every label.
        key, words, _labels = tree[1][0][1]
        tree = ("step", (key, words, [label for part in tree[1] for label in part[1][2]]))
    alternatives = tree[1] if tree[0] == "any" else [tree]
    lines: list[str] = []
    for index, alternative in enumerate(alternatives):
        parts = sorted(alternative[1], key=first) if alternative[0] == "all" \
            else [alternative]
        last = parts[-1]
        labels = last[1][2] if last[0] == "step" else []
        pieces = [inline(part, True) for part in parts[:-1]]
        if len(labels) > 1:
            key, words = last[1][0], last[1][1]
            pieces.append(f"{name(key)} {'is one of' if words == '=' else 'is none of'}:")
        else:
            pieces.append(inline(last, len(parts) > 1))
        text = ("or " if index else "") + ", then ".join(pieces)
        lines += _wrap_at(text, text_at, head)
        if len(labels) > 1:
            sub_head = " " * ROUTE_SUB + screen.c("dim", sub) + " "
            for label in labels:
                lines += _wrap_at(label, ROUTE_SUB + len(sub) + 1, sub_head)
    return lines


def _data_alternatives(condition: Any, codes: Mapping, columns: Mapping,
                       used: list) -> list[str]:
    """The data condition of one route, one text for each "|" alternative at
    the top of the condition. Outer parentheses of a whole alternative go."""
    children = condition.get("any") if isinstance(condition, Mapping) else None
    parts = children if isinstance(children, list) and children else [condition]
    texts = []
    for part in parts:
        text = _stata_text(part, codes, columns, used)[0]
        if text.startswith("(") and text.endswith(")") and _balanced(text[1:-1]):
            text = text[1:-1]
        texts.append(text)
    return texts


def _balanced(text: str) -> bool:
    """True when the parentheses of the text close in order."""
    depth = 0
    for character in text:
        depth += {"(": 1, ")": -1}.get(character, 0)
        if depth < 0:
            return False
    return depth == 0


def _data_route(screen: plan_page.Screen, number: str, target: str,
                alternatives: Sequence[str], meaning: str = "", *,
                directed: bool = False) -> list[str]:
    """One route of the data part: the GLD value first, in bold, the words
    of the agent under it, then one bullet for each "|" alternative.

    CHANGED (2026-10-27, the card agent marks): ``directed`` adds the dim
    words "set by you" after the GLD value of a route or a mapping row that
    the person directed (_set_by_you)."""
    bullet = screen.marks["bullet"]
    head = " " * ROUTE_BULLET + screen.c("c", bullet) + " "
    text_at = ROUTE_BULLET + len(bullet) + 1
    first = [_route_head(screen, number, target)]
    lines = ["", *(_set_by_you(screen, first, LOGIC_WIDTH) if directed else first)]
    if meaning:
        lines += _wrap_at(meaning, ROUTE_TEXT, " " * ROUTE_TEXT)
    # CHANGED (2026-11-04, card spacing): an alternative is a data
    # condition, a line of code, so it keeps the width of before
    # (CODE_WIDTH). The words of the agent above it are prose (LOGIC_WIDTH).
    for index, text in enumerate(alternatives):
        lines += _wrap_at(("or " if index else "") + text, text_at, head,
                          width=CODE_WIDTH)
    return lines


def _map_row(screen: plan_page.Screen, name: str, key: str, label: str | None,
             answer: str, *, differ: bool = False) -> list[str]:
    """One MAP row; the answer wraps inside its column.

    CHANGED (2026-10-27, card no cuts): the source variable and the stored
    code with its label wrap inside their columns too (_cell). They were
    cut with "..." at 17 and 16 columns."""
    code = _terminal_text(key).strip()
    stored = (f'{code} "{_terminal_text(label).strip()}"' if label
              else f"{code}  no label")
    room = LINE_LIMIT - 2 - CARD_LABEL - 49
    pieces = textwrap.wrap(_terminal_text(answer), room) or [""]
    if differ:
        flag = _flagged(screen, "flag", "labels differ")
        if len(pieces[-1]) + 21 <= room:
            pieces[-1] += "   " + flag
        else:
            pieces.append(flag)
    return _cell_row([(_cell(name, 28), 29), (_cell(stored, 19, _key_hang(stored)), 20),
                      (pieces, None)])


def _map_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
               root: Path) -> list[str]:
    """Only the stored codes that need attention. The full map stays in
    proposal.json.

    CHANGED (2026-09-29, card keys): a row shows a stored code whose
    dataset label clearly differs from the questionnaire option ("labels
    differ", a hint that blocks nothing), or an observed stored code with no
    questionnaire option. The labels come from the attempt's categorical
    profile; no data row is read."""
    bindings = [item for item in proposal.get("bindings") or []
                if isinstance(item, Mapping) and item.get("code_map")]
    if not bindings:
        return []
    labels = _dataset_labels(root)
    if labels is None:
        return ["The dataset labels could not be read. The full map is in "
                "proposal.json."]
    kinds = _column_kinds(root)
    questions = {item.get("id"): item for item in proposal.get("questions") or []
                 if isinstance(item, Mapping)}
    sources = {item.get("id"): item for item in proposal.get("sources") or []
               if isinstance(item, Mapping)}
    rows: list[list[str]] = []
    for binding in bindings:
        question = questions.get(binding.get("question_id"), {})
        number = _terminal_text(question.get("printed_id")
                                or binding.get("question_id") or "").strip()

        def name(column: Any) -> str:
            # CHANGED (2026-10-27, card no cuts): whole; _map_row wraps it.
            column = _terminal_text(column).strip()
            return column + (f" ({number})" if number else "")

        mapped: dict[str, set[str]] = {}
        for link in binding["code_map"]:
            if not isinstance(link, Mapping):
                continue
            column = str(link.get("source_id"))
            code = link.get("question_code")
            for stored_code in link.get("stored_codes") or []:
                key = _stored_key(stored_code, kinds.get(column))
                mapped.setdefault(column, set()).add(key)
                label = labels.get(column, {}).get(key)
                if _labels_differ(label, _option_label(question, code)):
                    rows.append(_map_row(screen, name(column), key, label,
                                         _question_option_text(question, code),
                                         differ=True))
        for column, keys in mapped.items():
            declared = {_stored_key(code, kinds.get(column)) for code in
                        (sources.get(column) or {}).get("missing_codes") or []}
            for key, label in labels.get(column, {}).items():
                if key not in keys:
                    rows.append(_map_row(
                        screen, name(column), key, label,
                        "no questionnaire option: treated as missing"
                        + (" (declared by the agent)" if key in declared else "")))
    # CHANGED (2026-10-01, B4b item 14): the block starts with one line for
    # each code label source of a mapped code with no dataset label. Owner,
    # 2026-10-01: "Maybe we need a map output there showing how those
    # missing labels map to the labels in the questionnaire or codebook".
    sourced = _label_source_lines(proposal, bindings, labels, kinds,
                                  _document_files(root))
    if not rows:
        return sourced or ["Every stored label agrees with the questionnaire."]
    shown = [line for row in rows[:MAP_ROW_LIMIT] for line in row]
    if len(rows) > MAP_ROW_LIMIT:
        shown.append(f"({_rows(len(rows) - MAP_ROW_LIMIT, 'more')} not shown)")
    return [*sourced, f"{'source variable (question)':<29}{'stored':<20}answer",
            *shown]


def _number_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                  result: Mapping[str, Any],
                  checker: Mapping[str, Any] | None = None, *,
                  root: Path | str | None = None) -> list[str]:
    """NUMBERS of the lstatus card.

    CHANGED (2026-11-21, weighted route counts): ``root`` is the attempt
    folder. With the approved weight of its run, a route result gets the
    column "weighted count" (route_weights). None keeps the card of
    before."""
    summary = result["summary"]
    diagnostics = result.get("diagnostics")
    diagnostics = diagnostics if isinstance(diagnostics, Mapping) else {}
    # CHANGED (2026-09-30, universe rule): the owner approved the universe
    # rule for every card: "Yes thats good, that should apply for all", and
    # "Make sure that employed, unemployed and outside the labor force and no
    # status are within the universe of 15 and above." The block of
    # CARD-RULES section 1 replaces the rows-checked line and the four rows,
    # and "not asked" replaces the line of the people outside the universe.
    categories = [(_terminal_text(item.get("label")), _count(item.get("rows")))
                  for item in summary["distribution"]
                  if isinstance(item, Mapping) and item.get("code") is not None]
    # CHANGED (2026-11-04, benchmark weights): the code of each row, for the
    # column "weighted".
    codes = [item.get("code") for item in summary["distribution"]
             if isinstance(item, Mapping) and item.get("code") is not None]
    missing = sum(_count(item.get("rows")) for item in summary["distribution"]
                  if isinstance(item, Mapping) and item.get("code") is None)
    construction = proposal.get("construction")
    routes = construction.get("routes") if isinstance(construction, Mapping) else None
    gate = diagnostics.get("labor_age_gate")
    gate_missing = (_count(gate.get("rows_set_missing"))
                    if isinstance(gate, Mapping) else 0)
    blank_label = ("No status (no route fits)"
                   if isinstance(routes, list) and routes
                   and not _count(diagnostics.get("unresolved_route_rows"))
                   and not gate_missing else "No status")
    # CHANGED (2026-10-04, lstatus fix A3, F24 and F25): the universe fact
    # names its input as the scope line of every card does ("column Age >=
    # 15", "approved age >= 15"), and the labor-age rule follows the people
    # asked. They were the UNIVERSE block.
    # CHANGED (2026-10-27, the card agent marks): the values outside the
    # codes that a directed part made get their own row with no flag, and
    # the flag line counts only the other values (directed_other_rows).
    directed = directed_other_rows(proposal, summary, checker)
    other = _count(summary["unexpected_rows"]) - directed
    weighted = weighted_numbers(VARIABLE, result)
    counts = (route_weights(root, VARIABLE, result, proposal, diagnostics, weighted,
                            missing=missing)
              if len(codes) == len(categories) else None)
    lines = _universe_numbers(
        screen, proposal, total=summary["total_rows"], diagnostics=diagnostics,
        categories=categories, other=other, directed=directed,
        missing=missing, blank_label=blank_label,
        between=_arithmetic_number_lines(screen, proposal, diagnostics),
        head=_labor_age_lines(screen, proposal,
                              gate if isinstance(gate, Mapping) else {}),
        universe=_scope_words(proposal),
        weighted=weighted, codes=codes, route_weights=counts)
    if other:
        lines.append(_flagged(screen, unexpected_mark(checker),
                              f"Unexpected labor-status values: "
                              f"{_rows(other)}"))
    # CHANGED (2026-09-29, card): the owner asked, "I want to see that route
    # result and people table". The route table replaces the line of the
    # route rows.
    lines += _route_table(proposal, diagnostics, weights=counts)
    for name, label in _DIAGNOSTIC_FLAGS:
        count = _count(diagnostics.get(name))
        if count:
            lines.append(_flagged(screen, "flag", f"{label}: {_rows(count)}"))
    lines += check_flag_lines(screen, proposal, checker)
    # CHANGED (2026-10-04, lstatus fix A3, F19): the coverage reviews of the
    # checker give flags with their counts.
    lines += _coverage_lines(screen, proposal, checker)
    lines += _comparison_lines(screen, proposal, checker)
    return lines + _route_lines(screen, proposal, diagnostics)


def _scope_words(proposal: Mapping[str, Any]) -> str | None:
    """The universe of the lstatus card in the words of the scope line
    (_condition_text: "column Age >= 15"), or None for the scope always,
    which keeps "everyone" (Added 2026-10-04, lstatus fix A3, F24)."""
    if _everyone(proposal):
        return None
    scope = proposal.get("scope")
    condition = scope.get("applies_if") if isinstance(scope, Mapping) else None
    return _condition_text(condition)


# CHANGED (2026-10-04, lstatus fix A3, F19): the flag words of the two
# coverage reviews of lstatus (specialized_checks._lstatus_thresholds and
# _labor). Before, the card showed no line for them.
COVERAGE_WORDS = ("labor status for {classified:,} of {eligible:,} eligible "
                  "{unit} ({percent:.1f}%, below {minimum:g}%)")
NO_ELIGIBLE_WORDS = "no eligible person to classify"
ROUTE_GAP_WORDS = "no route gives {missing}"
NO_ROUTES_WORDS = ("no routes: the definition, the period and the codes of the "
                   "source need review")


def _coverage_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                    checker: Mapping[str, Any] | None) -> list[str]:
    """The flags of the eligible coverage and of the route coverage, when
    the checker gives them as a review. Counts and code names only."""
    lines: list[str] = []
    coverage = _review_metrics(checker, "eligible_coverage")
    if coverage is not None and "unclassified_rows" in coverage:
        eligible = _count(coverage.get("eligible_rows"))
        scope = proposal.get("scope")
        unit = ("people" if isinstance(scope, Mapping)
                and scope.get("row_unit") == "person" else "rows")
        percent = coverage.get("coverage_percent")
        minimum = coverage.get("minimum_percent")
        if not eligible:
            lines.append(_flagged(screen, "flag", NO_ELIGIBLE_WORDS))
        elif _finite(percent) and _finite(minimum):
            lines += _flag_fold(screen, COVERAGE_WORDS.format(
                classified=_count(coverage.get("classified_rows")),
                eligible=eligible, unit=unit, percent=float(percent),
                minimum=float(minimum)))
    if _review_metrics(checker, "labor_route_coverage") is not None:
        construction = proposal.get("construction")
        routes = construction.get("routes") if isinstance(construction, Mapping) else None
        if isinstance(routes, list) and routes:
            given = {route.get("assign", {}).get("value") for route in routes
                     if isinstance(route, Mapping)
                     and isinstance(route.get("assign"), Mapping)}
            missing = [f"{_LABELS[value].lower()} ({value})" for value in (1, 2)
                       if value not in given]
            if missing:
                lines += _flag_fold(screen, ROUTE_GAP_WORDS.format(
                    missing=" or ".join(missing)))
        else:
            lines += _flag_fold(screen, NO_ROUTES_WORDS)
    return lines


def _review_metrics(checker: Mapping[str, Any] | None,
                    check: str) -> Mapping[str, Any] | None:
    """The metrics of the first review finding of one check, or None."""
    report = checker.get("report") if isinstance(checker, Mapping) else None
    for finding in (report if isinstance(report, Mapping) else {}).get(
            "findings") or []:
        if isinstance(finding, Mapping) and finding.get("check") == check \
                and finding.get("status") == "review":
            metrics = finding.get("metrics")
            return metrics if isinstance(metrics, Mapping) else {}
    return None


def _flag_fold(screen: plan_page.Screen, text: str) -> list[str]:
    """One flag line, folded within the card; the folded lines start two
    spaces in."""
    pieces = _fold(text, LINE_LIMIT - CARD_LABEL - 8)
    return [_flagged(screen, "flag", pieces[0]), *("  " + piece for piece in pieces[1:])]


# CHANGED (2026-09-30, universe rule): the NUMBERS block of CARD-RULES
# section 1, on every card. The rows inside the universe carry the shares of
# the people asked, and they add up to 100%. Below a line, "not asked" gives
# the people outside the universe and, under it, the people among them who
# still have a value in a counted source column.
_UNIVERSE_WIDTH = 26
_UNIVERSE_WIDEST = 46
_OTHER_VALUES = "Other values (not a GLD code)"
# CHANGED (2026-10-27, the card agent marks): the row of the values outside
# the GLD codes that a part directed by the person made (directed_other_rows).
# The row has no flag, and no flag line counts these rows. Owner,
# 2026-10-26: "Don't add a check on what I'm saying."
_DIRECTED_VALUES = "Other values (set by you)"
_NOT_ASKED = "not asked (outside the universe)"
_ANSWERED_WORDS = "of which answered anyway"
# CHANGED (2026-10-03, household list): the label of the header line of a
# table with the "before" and "after" columns of the head rule.
_HEAD_TABLE = "head rule"
# CHANGED (2026-10-02, one fact a line): a card line holds one fact. The
# name of the fact fills this column, and its value follows, as in
# "universe       everyone" and "people asked   121,665". Owner, 2026-10-02:
# "Card universe line two lines yes".
FACT_WIDTH = 15


def _fact(name: str, value: Any, width: int | None = None) -> list[str]:
    """One fact: the name in the fact column, then the value. A long value
    folds under its first line, within ``width`` (the NUMBERS table width
    by default)."""
    room = (_TABLE_WIDTH if width is None else width) - FACT_WIDTH
    pieces = _fold(_terminal_text(value), max(room, 10))
    return [f"{name:<{FACT_WIDTH}}{pieces[0]}"] + [
        " " * FACT_WIDTH + piece for piece in pieces[1:]]


def _everyone(proposal: Mapping[str, Any]) -> bool:
    """True when the scope of the proposal is always, the universe
    "everyone"."""
    scope = proposal.get("scope")
    condition = scope.get("applies_if") if isinstance(scope, Mapping) else None
    return isinstance(condition, Mapping) and condition.get("always") is True


def _universe_words(proposal: Mapping[str, Any]) -> str:
    """The scope in Stata-like words, or "everyone" for the scope always."""
    if _everyone(proposal):
        return "everyone"
    scope = proposal.get("scope")
    condition = scope.get("applies_if") if isinstance(scope, Mapping) else None
    codes, columns = _stata_codes(proposal)
    return _stata_text(condition, codes, columns)[0]


def _share(count: int, asked: int) -> float:
    return round(100 * count / asked, 1) if asked else 0.0


# Added (2026-11-04, benchmark weights): the weighted share next to the share
# of rows in the NUMBERS block of a category card. Owner, 2026-11-04: "Yes
# please do the weights fix adn the spacing", after the audit found that the
# block showed shares of rows, with no word about the weight, right above the
# weighted COMPARE block (CARD-RULES.md section 2). The weighted share uses
# the approved weight in the same way as COMPARE (benchmark_tools.card_tally,
# the rules of card_share): a person counts with a weight above 0, and the
# base is the people with a value. A card with no weighted share keeps the
# shares of rows and gets one plain line that says so.
NUMBERS_COUNT_HEAD = "count"
NUMBERS_ROWS_HEAD = "rows"
NUMBERS_WEIGHTED_HEAD = "weighted"
ROWS_LINE = "These shares count rows."
ROWS_NO_WEIGHT = f"{ROWS_LINE} No approved weight exists yet."
ROWS_NOT_COMPUTED = f"{ROWS_LINE} Code has no weighted share for this card."
# CHANGED (2026-11-04, check round 1): the line of the blank rows names the
# two bases and the count of the blank rows. It was "The weighted shares
# leave out the blank rows.", and a reader could take the whole gap between
# the columns as the effect of the weight. Owner, 2026-11-04: "Yes please do
# the weights fix adn the spacing".
WEIGHTED_NO_BLANK = ("The column rows counts the {rows} blank {noun} in its total. "
                     "The column weighted leaves them out, as COMPARE does.")
# Added (2026-11-04, check round 1): the line of a card with both rows of
# other values. Code cannot split their weight, so each row shows "-".
WEIGHTED_OTHERS = ("The two rows of other values have no weighted share each, "
                   "because code cannot split their weight. Together they have "
                   "{percent}%.")
# The state of a card whose weighted counts code did not compute in this
# process (stored_compare.numbers_of gives None).
NOT_COMPUTED_NUMBERS: Mapping[str, Any] = {"state": "not_computed"}
_NOT_COMPUTED = NOT_COMPUTED_NUMBERS


def weighted_numbers(variable: Any, result: Mapping[str, Any]) -> Mapping[str, Any]:
    """The weighted counts of the NUMBERS block of one category card
    (stored_compare.weighted_numbers, kept by stored_compare.refresh before
    the card shows), or the state "not_computed" (Added 2026-11-04,
    benchmark weights)."""
    try:
        import stored_compare  # noqa: PLC0415 - it imports benchmark_tools
    except Exception:  # noqa: BLE001 - the card then says that it has no weighted share
        return _NOT_COMPUTED
    found = stored_compare.numbers_of(variable, result.get("result_revision"))
    return found if isinstance(found, Mapping) else _NOT_COMPUTED


def _weighted_cells(record: Mapping[str, Any], codes: Sequence[Any], other: int,
                    directed: int) -> dict[str, Any]:
    """The weighted share of each code row, of the row of the other values
    and of the row of the values set by the person, from a record of
    weighted_numbers (Added 2026-11-04, benchmark weights). The other values
    are every weighted value outside ``codes``. When the card has both other
    rows, code cannot split their weight, so both get no share.

    CHANGED (2026-11-21, weighted route counts): the record also gives the
    weighted count of each row for the column "weighted count" of a route
    card: "code_counts", "other_count" and "directed_count", with the same
    rule as the shares."""
    import benchmark_tools  # noqa: PLC0415

    found = record.get("codes") if isinstance(record.get("codes"), Mapping) else {}
    among = record.get("among")
    if not isinstance(among, (int, float)) or isinstance(among, bool) or among <= 0:
        return {"codes": [None] * len(codes), "other": None, "directed": None,
                "both": None, "code_counts": [None] * len(codes),
                "other_count": None, "directed_count": None}

    def percent(part: float) -> float:
        return round(100.0 * part / among, 1)

    keys = [benchmark_tools._code(code) for code in codes]
    parts = [float((found.get(key) or [0, 0.0])[1]) for key in keys]
    rest = max(float(among) - sum(parts), 0.0)
    both = bool(other) and bool(directed)
    return {"codes": [percent(part) for part in parts],
            "other": None if both or not other else percent(rest),
            "directed": None if both or not directed else percent(rest),
            # CHANGED (2026-11-04, check round 1): the share of the two rows
            # of other values together, for the line WEIGHTED_OTHERS.
            "both": percent(rest) if both else None,
            "code_counts": parts,
            "other_count": None if both or not other else rest,
            "directed_count": None if both or not directed else rest}


def _weighted_lines(screen: plan_page.Screen, record: Mapping[str, Any],
                    blank: int, cells: Mapping[str, Any] | None = None) -> list[str]:
    """The lines under the rows of NUMBERS that say what the shares are
    (Added 2026-11-04, benchmark weights). A weighted card says that the
    weighted shares leave out the blank rows (when it has any), and flags
    the people with a value and a blank weight. Another card says that its
    shares count rows, and why it has no weighted share.

    CHANGED (2026-11-04, check round 1): the line of the blank rows names
    the two bases and the count (WEIGHTED_NO_BLANK). ``cells`` is the
    record of _weighted_cells: with both rows of other values, one line
    gives their share together (WEIGHTED_OTHERS). A weighted record with no
    cells (the codes do not match the rows) gets ROWS_NOT_COMPUTED, as the
    block then shows no column "weighted"."""
    import benchmark_tools  # noqa: PLC0415

    state = record.get("state")
    if state == "weighted" and cells is not None:
        lines = []
        if cells.get("both") is not None:
            lines += _fold(WEIGHTED_OTHERS.format(percent=f"{cells['both']:.1f}"),
                           _TABLE_WIDTH)
        if blank:
            lines += _fold(WEIGHTED_NO_BLANK.format(
                rows=f"{blank:,}", noun="row" if blank == 1 else "rows"), _TABLE_WIDTH)
        rows = record.get("no_weight_rows")
        if isinstance(rows, int) and not isinstance(rows, bool) and rows > 0:
            lines += _flag_fold(screen, benchmark_tools.weight_part_words(rows))
        return lines
    if state == "none":
        text = ROWS_NO_WEIGHT
    elif state == "blank":
        text = f"{ROWS_LINE} {benchmark_tools.WEIGHT_BLANK}"
    elif state == "refused" and record.get("reason"):
        text = f"{ROWS_LINE} {_terminal_text(record['reason']).strip()}"
    else:
        text = ROWS_NOT_COMPUTED
    return _fold(text, _TABLE_WIDTH)


def _weighted_text(value: Any) -> str:
    """One cell of the column "weighted", 11 columns wide: "67.1%", or "-"
    with no share."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value:>10.1f}%"
    return f"{'-':>11}"


# Added (2026-11-21, weighted route counts): the weighted count of each row
# of the route table and of NUMBERS on a route card, with the approved
# weight. Owner, 2026-11-16: "the route table on number of people in numbers
# should have also weighted totals". The owner chose on 2026-11-19 from the
# mockup: the column is "weighted count" in both tables, only the approved
# weight counts, the lines "people asked" and "of which answered anyway"
# get one weighted count each, and a card with no route table keeps its
# NUMBERS. A person counts with a weight above 0, as in the column
# "weighted" (benchmark_tools.card_tally). Each figure is a whole number.
NUMBERS_WEIGHTED_COUNT_HEAD = "weighted count"


@dataclass(frozen=True)
class RouteWeights:
    """The weighted counts of one route card (route_weights): ``rows`` by
    the key of each row of the route table (_route_rows), the people asked,
    the people outside the universe, the blank people of the universe and
    the people outside the universe who answered anyway (None when the card
    did not count them)."""

    rows: Mapping[Any, float]
    asked: float
    not_asked: float
    blank: float
    answered: float | None


def _weighted_count(value: Any) -> str:
    """One weighted count as a whole number with thousands separators, or
    "-" when code has none."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{int(round(value)):,}"
    return "-"


def _approved_weight(root: Path | str | None) -> Sequence[Any] | None:
    """The approved weight of the run of one attempt folder, or None. Only
    the store of approved columns counts, never a draft weight."""
    if root is None:
        return None
    try:
        import benchmark_tools  # noqa: PLC0415

        found = benchmark_tools.context(Path(root).parents[3])
    except Exception:  # noqa: BLE001 - a folder outside the layout has no weight
        return None
    store = getattr(found, "store", None)
    try:
        if store is None or "weight" not in store:
            return None
        column = store.column("weight")
    except Exception:  # noqa: BLE001 - the card then shows no weighted count
        return None
    return column if column is not None else None


# The sums of the last few cards, so that a card that shows again does not
# sum its weights again. A sum belongs to one record of places and one
# weight column, and a new approval of the weight gives a new column.
_SUMS_KEPT = 8
_SUMS: list[tuple[Any, Any, Any]] = []


def _kept_sums(found: Any, weight: Sequence[Any]) -> Any:
    """_place_sums of one record of places and one weight column, kept."""
    for record, column, sums in _SUMS:
        if record is found and column is weight:
            return sums
    sums = _place_sums(found.places, weight, (found.answered, found.group_answered))
    _SUMS.insert(0, (found, weight, sums))
    del _SUMS[_SUMS_KEPT:]
    return sums


def _place_sums(places: Sequence[int], weight: Sequence[Any],
                rows: Sequence[Sequence[int]]) -> tuple[dict[int, int], dict[int, float],
                                                         list[tuple[int, float]]]:
    """The people and the weighted count of each place, and the people and
    the weighted count of each group of ``rows``."""
    import benchmark_tools  # noqa: PLC0415

    people: dict[int, int] = {}
    sums: dict[int, float] = {}

    def share(row: int) -> float:
        value = benchmark_tools._number(weight[row])
        return value if value is not None and value > 0 else 0.0

    for row, place in enumerate(places):
        people[place] = people.get(place, 0) + 1
        sums[place] = sums.get(place, 0.0) + share(row)
    groups = [(len(group), sum(share(row) for row in group)) for group in rows]
    return people, sums, groups


# The route places of proposal_executor hold routes 1 to 50.
_PLACE_ROUTE_LIMIT = 50


def route_weights(root: Path | str | None, variable: Any, result: Mapping[str, Any],
                  proposal: Mapping[str, Any], diagnostics: Mapping[str, Any],
                  record: Mapping[str, Any] | None, *, missing: int,
                  describe: Callable[[Any, Any], str] | None = None,
                  group_answers: bool = True) -> RouteWeights | None:
    """The weighted counts of a route card, or None. With None the card
    keeps the form of before.

    The counts need four things: the record of the column "weighted" of
    NUMBERS (weighted_numbers) with the state "weighted", the approved
    weight of the run, the places of the route result (proposal_executor.
    route_places), and a route table. The people of each place must equal
    each count of the card: each row of the route table, the people outside
    the universe and with an unknown scope, the blank people (``missing``
    is the blank count of the summary) and the people who answered anyway.
    When one count differs, the places belong to another result, and the
    card shows no weighted count."""
    import proposal_executor  # noqa: PLC0415

    if not isinstance(record, Mapping) or record.get("state") != "weighted":
        return None
    table = _route_rows(proposal, diagnostics, describe=describe)
    if not table:
        return None
    weight = _approved_weight(root)
    if weight is None:
        return None
    residual_outside = _count(diagnostics.get(_RESIDUAL_OUTSIDE))
    residual_unknown = _count(diagnostics.get(_RESIDUAL_UNKNOWN))
    outside = _count(diagnostics.get("out_of_scope_rows"))
    unknown = _count(diagnostics.get("scope_unknown_rows"))
    blank = missing - outside - unknown + residual_outside + residual_unknown
    answered = diagnostics.get(_ANSWERED_ANYWAY)
    held = diagnostics.get(_TEMPLATE_UNIVERSE) if group_answers else None
    rule = held.get("rule") if isinstance(held, Mapping) else None
    group_answered = (_count(held.get("answered"))
                      if isinstance(rule, list) and len(rule) == 3 else 0)
    blank_places = {proposal_executor.PLACE_NO_ROUTE, proposal_executor.PLACE_UNDECIDED}
    wanted: dict[Any, tuple[int, ...]] = {}
    for key, _label, _text, _cell, _people in table:
        if isinstance(key, tuple) and key[0] == "route":
            number = key[1]
            if isinstance(number, bool) or not isinstance(number, int) \
                    or not 0 < number <= _PLACE_ROUTE_LIMIT:
                return None
            wanted[key] = (number - 1,)
        elif isinstance(key, tuple) and key[0] == "template":
            wanted[key] = (proposal_executor.template_place(key[1]),)
            blank_places.add(wanted[key][0])
        elif isinstance(key, tuple) and key[0] == "blank":
            wanted[key] = (proposal_executor.route_blank_place(key[1] - 1),)
            blank_places.add(wanted[key][0])
        elif key == ("head", "new_heads"):
            wanted[key] = (proposal_executor.PLACE_HEAD_NEW,)
        elif key == ("head", "heads_to_other"):
            wanted[key] = (proposal_executor.PLACE_HEAD_OTHER,)
        elif key == ROUTE_KEY_RESIDUAL:
            wanted[key] = (proposal_executor.PLACE_RESIDUAL,
                           proposal_executor.PLACE_RESIDUAL_OUTSIDE,
                           proposal_executor.PLACE_RESIDUAL_UNKNOWN)
        elif key == ROUTE_KEY_OUTSIDE:
            wanted[key] = (proposal_executor.PLACE_OUTSIDE,)
        elif key == ROUTE_KEY_NO_ROUTE:
            wanted[key] = (proposal_executor.PLACE_NO_ROUTE,)
        elif key == ROUTE_KEY_UNDECIDED:
            wanted[key] = (proposal_executor.PLACE_UNDECIDED,)
        else:
            # The labor-age row of an old result has no place.
            return None
    expected = {key: people for key, _label, _text, _cell, people in table}
    for found in proposal_executor.route_places(variable, result.get("result_revision")):
        if len(found.places) != len(weight):
            continue
        people, sums, (said, group) = _kept_sums(found, weight)
        placed = {place for places in wanted.values() for place in places}
        others = {proposal_executor.PLACE_SCOPE_UNKNOWN: unknown - residual_unknown,
                  proposal_executor.PLACE_RESIDUAL_OUTSIDE: residual_outside,
                  proposal_executor.PLACE_RESIDUAL_UNKNOWN: residual_unknown}
        if any(sum(people.get(place, 0) for place in wanted[key]) != expected[key]
               for key in wanted) \
                or any(people.get(place, 0) != count for place, count in others.items()) \
                or any(count and place not in placed and place not in others
                       for place, count in people.items()) \
                or sum(people.get(place, 0) for place in blank_places) != blank:
            continue
        counted = _summary_count(answered)
        if counted and (said[0] != answered or group[0] != group_answered):
            continue
        if not counted and group[0] != group_answered:
            continue
        outside_places = (proposal_executor.PLACE_OUTSIDE,
                          proposal_executor.PLACE_RESIDUAL_OUTSIDE)
        away = (*outside_places, proposal_executor.PLACE_SCOPE_UNKNOWN,
                proposal_executor.PLACE_RESIDUAL_UNKNOWN)
        return RouteWeights(
            rows={key: sum(sums.get(place, 0.0) for place in places)
                  for key, places in wanted.items()},
            asked=sum(value for place, value in sums.items() if place not in away),
            not_asked=sum(sums.get(place, 0.0) for place in outside_places),
            blank=sum(sums.get(place, 0.0) for place in blank_places),
            answered=(said[1] + group[1]) if counted else None)
    return None


# CHANGED (2026-10-09, the lstatus group): the words of the people outside
# each lstatus group, by the code of the group. The flag of the people
# outside the group who answered anyway and the review lines of the three
# universe checks use them. Owner, 2026-10-09: "if there are outside lf or
# non employed w values we should just show that in the numbers, not add a
# layer here that would block. Just flag that".
GROUP_OUTSIDE_WORDS = {1: "outside employment", 2: "outside unemployment",
                       3: "inside the labor force"}
# The text of that flag wraps at 50 characters, as in the mockup that the
# owner approved.
GROUP_FLAG_WIDTH = 50


def flag_fold(screen: plan_page.Screen, kind: str, text: str, width: int) -> list[str]:
    """One check line that wraps at words and is never cut: the mark and
    the first piece, then each next piece under the text of the first.

    Added (2026-10-09, the lstatus group). Owner rule since 2026-10-08:
    "we don't like trunctation.... dont put ...". ``kind`` is "flag" or
    "fail"."""
    pieces = _fold(text, width)
    indent = " " * (len(screen.marks[kind]) + 1)
    return [_flagged(screen, kind, pieces[0]), *(indent + piece for piece in pieces[1:])]


def _answer_names(proposal: Mapping[str, Any]) -> str:
    """The columns whose answer gives the value of the proposal: the source
    of a copy or a recode ("s4aq41a3"), else the raw answers that its scope
    does not read ("h1 or h2"), or "" (Added 2026-10-09, the lstatus
    group)."""
    construction = proposal.get("construction")
    source = construction.get("source_id") if isinstance(construction, Mapping) else None
    if isinstance(source, str) and source:
        names = [source]
    else:
        scope = proposal.get("scope")
        read = _condition_sources(scope.get("applies_if")
                                  if isinstance(scope, Mapping) else None)
        names = [item["id"] for item in proposal.get("sources") or []
                 if isinstance(item, Mapping) and item.get("kind") == "raw_answer"
                 and isinstance(item.get("id"), str) and item["id"] not in read]
    names = [_terminal_text(name).strip() for name in names]
    names = [name for name in names if name]
    # CHANGED (2026-11-14, card text has no limit): every column. More than
    # three columns gave "a, b, c or 2 more columns".
    return names[0] if len(names) == 1 else \
        (", ".join(names[:-1]) + " or " + names[-1] if names else "")


def group_flag_text(proposal: Mapping[str, Any], code: int, count: int) -> str:
    """The flag of the people outside the lstatus group ``code`` whose
    value the proposal gave, for example "2,411 people outside employment
    answered s4aq41a3 (lstatus is not 1 or is blank). The do-file sets them
    to blank, as for the other job variables."

    Added (2026-10-09, the lstatus group), as the mockup that the owner
    approved. The flag never blocks [a]."""
    where = GROUP_OUTSIDE_WORDS.get(code, f"outside lstatus = {code}")
    names = _answer_names(proposal)
    verb = (f"answered {names}" if names
            else "has a value" if count == 1 else "have a value")
    tail = ", as for the other job variables" if code == 1 else ""
    return (f"{_people(count, proposal)} {where} {verb} (lstatus is not {code} "
            f"or is blank). The do-file sets them to blank{tail}.")


def _universe_numbers(screen: plan_page.Screen, proposal: Mapping[str, Any], *,
                      total: Any, diagnostics: Mapping[str, Any],
                      categories: Sequence[tuple[str, int]], other: int,
                      missing: int, blank_label: str,
                      between: Sequence[str] = (),
                      head: Sequence[str] = (),
                      before: tuple[Sequence[int], int, int] | None = None,
                      universe: str | None = None,
                      pending: bool = False,
                      group_answers: bool = True,
                      directed: int = 0,
                      weighted: Mapping[str, Any] | None = None,
                      codes: Sequence[Any] = (),
                      route_weights: RouteWeights | None = None,
                      ) -> list[str]:
    """The universe block: the fact lines of the universe and the people
    asked, the rows inside the universe, the ``between`` lines, then the
    line, "not asked" and "answered anyway" (not on a card whose universe
    is everyone when both counts are zero).

    CHANGED (2026-11-04, benchmark weights): ``weighted`` is the record of
    weighted_numbers of a category card, and ``codes`` the code of each
    category row. A weighted record adds a head line ("count", "rows",
    "weighted") and the column "weighted" next to the share of rows, with
    "-" for the blank row. Any other record keeps the rows of before and
    adds one plain line under them that says that the shares count rows
    (_weighted_lines). None (a card that is not a category card) changes
    nothing. Owner, 2026-11-04: "Yes please do the weights fix adn the
    spacing".

    ``categories`` holds the label and the count of each category row.
    ``other`` counts the values outside the GLD codes. ``missing`` is the
    Missing count of the summary, which also holds the rows outside the
    universe and the undecided rows. A count below 0, or rows inside the
    universe that do not add up to the people asked, give 0 and one fail
    line. ``head`` lines come right after the people asked line.

    CHANGED (2026-10-03, household list): ``before`` gives the counts of a
    step before the result (the category counts, ``other`` and ``missing``
    of that step), for the relationharm head rule. The table then has a
    header line and two count columns, "before" and "after", and the share
    of the "after" count. Owner, 2026-10-03: "I thinks its better to
    present it like that before the code and after the code".

    CHANGED (2026-10-04, routes for every category variable): ``universe``
    gives the words of the universe line, for the route card ("approved age
    >= approved ed_mod_age" in the mockup that the owner approved). None
    keeps the Stata-like words.

    CHANGED (2026-10-08, the lstatus universe, check round 1): ``pending``
    adds UNIVERSE_PENDING under the universe value, on a card with no
    UNIVERSE block (lstatus_universe).

    CHANGED (2026-10-09, the lstatus group): "of which answered anyway"
    also counts the people outside the lstatus group whose value the
    proposal gave before the group rule blanked it ("answered" of the
    template universe), and a flag line follows when they are more than 0
    (group_flag_text). The flag never blocks [a]. The mark of the line
    stays for the people outside the scope of the proposal, as before. With
    ``group_answers`` False (the card of an automatic variable, which
    copies the diagnostics of its parent) the part of the group does not
    show.

    CHANGED (2026-10-27, the card agent marks): ``directed`` counts the
    values outside the GLD codes that a part directed by the person made
    (directed_other_rows). They get the row _DIRECTED_VALUES after the row
    of ``other``, with no flag, and ``other`` holds only the other values
    outside the codes. A table with the "before" column has no count of
    the directed rows before the head rule, so it keeps one row for all of
    them, as before. Owner, 2026-10-26: "Don't add a check on what I'm
    saying."

    CHANGED (2026-11-21, weighted route counts): ``route_weights`` (the
    record of route_weights, on a route card only) adds the column
    "weighted count" between "rows" and "weighted", and one weighted count
    at the end of the lines "people asked", "not asked" and "of which
    answered anyway", under that column. It needs the column "weighted".
    None, or a table with the "before" column, keeps the block of before.
    The label column then has room for 30 characters at most, and a longer
    label wraps at a word.
    """
    if before is not None and directed:
        other, directed = other + directed, 0
    # CHANGED (2026-11-04, benchmark weights): the weighted share of each row.
    cells = None
    if isinstance(weighted, Mapping) and weighted.get("state") == "weighted" \
            and len(codes) == len(categories):
        cells = _weighted_cells(weighted, codes, _count(other), _count(directed))
    held = diagnostics.get(_TEMPLATE_UNIVERSE) if group_answers else None
    rule = held.get("rule") if isinstance(held, Mapping) else None
    group_code = rule[2] if isinstance(rule, list) and len(rule) == 3 else None
    group_answered = _count(held.get("answered")) if group_code is not None else 0
    outside = _count(diagnostics.get("out_of_scope_rows"))
    undecided = _count(diagnostics.get("scope_unknown_rows"))
    total = _count(total)
    asked = total - outside - undecided
    # CHANGED (2026-11-14, residual outside the universe): the residual gave
    # 3 to some people outside the universe or with an unknown scope. The
    # rows above the line hold them, so they count in the sum and in the
    # shares. "people asked" stays the people asked.
    residual = _count(diagnostics.get(_RESIDUAL_OUTSIDE)) \
        + _count(diagnostics.get(_RESIDUAL_UNKNOWN))
    blank = missing - outside - undecided + residual
    broken = asked < 0 or blank < 0
    asked, blank = max(asked, 0), max(blank, 0)
    counted = asked + residual
    rows = [(label, _count(count)) for label, count in categories]
    shares: list[Any] = (list(cells["codes"]) if cells is not None
                         else [None] * len(rows))
    earlier: list[int] | None = None
    if before is not None:
        earlier = [_count(count) for count in before[0]]
        earlier_blank = before[2] - outside - undecided
        broken = broken or earlier_blank < 0 or len(earlier) != len(rows)
    if other or (before is not None and before[1]):
        rows.append((_OTHER_VALUES, _count(other)))
        shares.append(cells["other"] if cells is not None and other else None)
        if earlier is not None:
            earlier.append(_count(before[1]))
    if directed:
        rows.append((_DIRECTED_VALUES, _count(directed)))
        shares.append(cells["directed"] if cells is not None else None)
    rows.append((blank_label, blank))
    shares.append(None)
    if earlier is not None:
        earlier.append(max(earlier_blank, 0))
        if sum(earlier) != asked:
            broken = True
    if sum(count for _, count in rows) != counted:
        broken = True
    longest = max(len(label) for label, _ in rows)
    width = (_UNIVERSE_WIDTH if longest < _UNIVERSE_WIDTH
             else min(longest + 2, _UNIVERSE_WIDEST))
    # CHANGED (2026-11-21, weighted route counts): the weighted count of
    # each row, of the people asked, of "not asked" and of "of which
    # answered anyway". The column takes its room from the label column.
    if cells is None or earlier is not None:
        route_weights = None
    figures: list[str] = []
    wide = 0
    if route_weights is not None:
        figures = [_weighted_count(part) for part in cells["code_counts"]]
        if other or (before is not None and before[1]):
            figures.append(_weighted_count(cells["other_count"] if other else None))
        if directed:
            figures.append(_weighted_count(cells["directed_count"]))
        figures.append(_weighted_count(route_weights.blank))
        ends = [_weighted_count(route_weights.asked), _weighted_count(route_weights.not_asked),
                _weighted_count(route_weights.answered)]
        wide = 2 + max(len(NUMBERS_WEIGHTED_COUNT_HEAD), *map(len, figures + ends))
        width = min(width, max(_UNIVERSE_WIDTH, _UNIVERSE_WIDEST - wide))

    def weighted_end(line: str, value: Any, shown: int | None = None) -> str:
        """``line`` with a weighted count at the end of the column "weighted
        count". ``shown`` is the width of the line on the screen, when a
        mark makes it differ from its length."""
        if route_weights is None or value is None:
            return line
        text = _weighted_count(value)
        room = width + 18 + wide - (len(line) if shown is None else shown)
        return line + f"{text:>{max(room, len(text) + 1)}}"
    # CHANGED (2026-10-04, lstatus fix A3, F24): ``universe`` gives the
    # words of the universe fact in place of _universe_words (the lstatus
    # card names the input of its scope). The route card of every category
    # variable passes its universe words in the same keyword (routes).
    words = _terminal_text(_universe_words(proposal) if universe is None
                           else universe).strip() or "unknown"
    # CHANGED (2026-10-08, the education-age rule): on the card of a variable
    # of the rule, the universe line says who is left, and the rule is the
    # first line after the people asked (or its flag, when it is pending).
    gate = _education_age_gate(diagnostics)
    applied = _education_age_applied(diagnostics)
    if applied:
        words = (EDUCATION_AGE_UNIVERSE if _everyone(proposal)
                 else f"{words} & ({EDUCATION_AGE_UNIVERSE})")
    if gate is not None:
        head = [*_education_age_lines(screen, proposal, gate), *head]
    # CHANGED (2026-10-02, one fact a line): the universe and the people
    # asked are two lines, "universe       everyone" and "people asked
    # 121,665", in place of "universe: everyone · 121,665 people asked".
    # Owner, 2026-10-02: "Card universe line two lines yes".
    asked_lines = _fact(_asked_name(proposal), f"{asked:,}")
    if route_weights is not None:
        asked_lines[0] = weighted_end(asked_lines[0], route_weights.asked)
    lines = _fact("universe", words) \
        + (_fact("", UNIVERSE_PENDING) if pending else []) \
        + asked_lines
    lines += list(head)
    # CHANGED (2026-11-04, benchmark weights): a weighted card has the column
    # "weighted" after the share of rows, and its share column is "rows".
    extra = len(_weighted_text(None)) if cells is not None else 0
    if earlier is not None and len(earlier) == len(rows):
        lines.append(f"{_HEAD_TABLE:<{width}}{'before':>10}{'after':>10}"
                     + (f"{NUMBERS_ROWS_HEAD:>8}{NUMBERS_WEIGHTED_HEAD:>{extra}}"
                        if cells is not None else f"{'share':>8}"))
        # CHANGED (2026-10-27, card no cuts): a long label wraps inside its
        # column (_cell), and the counts stay on its first line. It was cut
        # with "..." at the column width. The label of a code wraps under
        # its first letter after the code (_number_hang).
        for (label, count), was, part in zip(rows, earlier, shares):
            lines += _cell_row([(_cell(label, width - 1, _number_hang(label)), width), (
                [f"{was:>10,}{count:>10,}  {_share(count, counted):>5.1f}%"
                 + (_weighted_text(part) if cells is not None else "")], None)])
    else:
        if cells is not None:
            lines.append(f"{'':<{width}}{NUMBERS_COUNT_HEAD:>10}{NUMBERS_ROWS_HEAD:>8}"
                         + (f"{NUMBERS_WEIGHTED_COUNT_HEAD:>{wide}}" if figures else "")
                         + f"{NUMBERS_WEIGHTED_HEAD:>{extra}}")
        for index, ((label, count), part) in enumerate(zip(rows, shares)):
            # A label keeps at least one space before its count column.
            lines += _cell_row([(_cell(label, width - 1, _number_hang(label)), width), (
                [f"{count:>10,}  {_share(count, counted):>5.1f}%"
                 + (f"{figures[index]:>{wide}}" if figures else "")
                 + (_weighted_text(part) if cells is not None else "")], None)])
    if weighted is not None:
        lines += _weighted_lines(screen, weighted, blank, cells)
    lines += list(between)
    answered = diagnostics.get(_ANSWERED_ANYWAY)
    # CHANGED (2026-10-02, card cuts): on a card whose universe is everyone,
    # the line, "not asked" and "of which answered anyway" do not show when
    # both counts are zero (CARD-RULES.md section 1, rules 3 and 4). A count
    # that is not zero, or a count that was not counted, always shows.
    # Owner, 2026-10-02: "Yes to the four options in screen report".
    if not (_everyone(proposal) and not applied and outside == 0
            and answered == 0 and _summary_count(answered)):
        lines.append("-" * (width + 19 + (10 if earlier is not None else 0) + extra + wide))
        lines.append(weighted_end(f"{_NOT_ASKED}{outside:>8,}",
                                  route_weights.not_asked if route_weights else None))
        said = route_weights.answered if route_weights is not None else None
        if not _summary_count(answered):
            lines.append(f"  {_ANSWERED_WORDS}{'not counted':>14}")
        elif answered:
            text = f"{_ANSWERED_WORDS}{answered + group_answered:>14,}"
            text = weighted_end(text, said, len(screen.marks["flag"]) + 1 + len(text))
            lines.append(_flagged(screen, "flag", text))
        else:
            lines.append(weighted_end(f"  {_ANSWERED_WORDS}{group_answered:>14,}", said))
        if group_answered:
            lines += flag_fold(screen, "flag",
                               group_flag_text(proposal, group_code, group_answered),
                               GROUP_FLAG_WIDTH)
    if broken:
        lines.append(_flagged(screen, "fail", "The saved counts do not add up"))
    return lines


def _condition_sources(condition: Any) -> set[str]:
    """The source ids that one condition reads."""
    found: set[str] = set()
    stack = [condition]
    while stack:
        node = stack.pop()
        if isinstance(node, Mapping):
            if isinstance(node.get("source_id"), str) and len(node) == 1:
                found.add(node["source_id"])
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return found


UNALIGNED_WORDS = ("no comparison with {names}: the proposal gives no code "
                   "alignment")


def _comparison_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                      checker: Mapping[str, Any] | None) -> list[str]:
    """The result compared by code with the provided variables.

    CHANGED (2026-09-29, data logic): the checker computes the comparison.
    The lines hold counts and column names only.

    CHANGED (2026-10-02, one fact a line): one fact a line, in place of one
    line that joined the groups with " · ": the names compared, the rows
    that agree, the rows that disagree and, under them, the rows of each
    group. Owner, 2026-10-02: "Card universe line two lines yes", and the
    brief applies the split to every card line that joins two facts."""
    report = checker.get("report") if isinstance(checker, Mapping) else None
    findings = report.get("findings") if isinstance(report, Mapping) else None
    finding = next((finding for finding in findings or []
                    if isinstance(finding, Mapping)
                    and finding.get("check") == "provided_comparison"
                    and isinstance(finding.get("metrics"), Mapping)
                    and "agree_rows" in finding["metrics"]), None)
    if finding is None:
        # CHANGED (2026-10-04, lstatus fix A3, F22): a comparison that waits
        # for a code alignment gives one flag that names the sources. Before,
        # the card showed no line, and it read "Ready for your decision".
        unaligned = _review_metrics(checker, "provided_comparison") or {}
        names = [_terminal_text(name) for name in unaligned.get("sources") or []]
        if names:
            return _flag_fold(screen, UNALIGNED_WORDS.format(names=", ".join(names)))
        return []
    metrics = finding["metrics"]
    groups = metrics.get("disagreements_by_group")
    groups = groups if isinstance(groups, Mapping) else {}
    limit = metrics.get("maximum_disagreements_per_group")
    limit = limit if isinstance(limit, int) and not isinstance(limit, bool) \
        else checker_layer.PROVIDED_GROUP_MAX_DISAGREEMENTS
    flagged = any(_count(groups.get(group)) > limit for group in groups)
    # A flagged first line has the mark and a space before it, so every line
    # of a flagged comparison is 4 columns shorter.
    width = LINE_LIMIT - CARD_LABEL - (8 if flagged else 4)
    names = ", ".join(_terminal_text(name) for name in metrics.get("sources") or [])
    lines = _fact("compared with", names, width)
    lines += _fact("agree", f"{_count(metrics.get('agree_rows')):,}", width)
    lines += _fact("disagree", f"{_count(metrics.get('disagree_rows')):,}", width)
    lines += [f"  {group:<{FACT_WIDTH - 2}}{_count(groups.get(group)):,}"
              for group in ("employed", "unemployed", "outside", "missing")]
    provided = {item.get("id") for item in proposal.get("sources") or []
                if isinstance(item, Mapping)
                and item.get("kind") == "provided_classification"}
    construction = proposal.get("construction")
    routes = construction.get("routes") if isinstance(construction, Mapping) else None
    by_construction = any(
        isinstance(route, Mapping) and (
            _condition_sources(route.get("when")) & provided
            or any(isinstance(item, Mapping) and item.get("kind") == "provided"
                   for item in route.get("substitutes") or []))
        for route in routes or [])
    if by_construction:
        lines += _fold("(routes that use a provided variable agree by construction)",
                       width)
    if not flagged:
        return lines
    # CHANGED (2026-10-02, lighter checks): more than the limit in a group is
    # a flag with the counts of each group, never a fail. Owner, 2026-10-02:
    # "It should just show me the numbers rather than deny the coding
    # proposal." A record from before keeps its fail mark.
    mark = "fail" if finding.get("status") == "fail" else "flag"
    return [_flagged(screen, mark, lines[0])] + ["  " + line for line in lines[1:]]


# CHANGED (2026-10-02, one fact a line): no card line joins two facts with
# the separator glyph, so _dimmed and _SEP_GLYPH are gone.


def _people(count: int, proposal: Mapping[str, Any]) -> str:
    """"12 people" when the payload row unit is person, else "12 rows"."""
    scope = proposal.get("scope")
    if isinstance(scope, Mapping) and scope.get("row_unit") == "person":
        return f"{count:,} {'person' if count == 1 else 'people'}"
    return f"{count:,} {'row' if count == 1 else 'rows'}"


def _asked_name(proposal: Mapping[str, Any]) -> str:
    """"people asked" when the payload row unit is person, else "rows
    asked". Added (2026-10-02, one fact a line) for the fact line of the
    people asked."""
    scope = proposal.get("scope")
    if isinstance(scope, Mapping) and scope.get("row_unit") == "person":
        return "people asked"
    return "rows asked"


def _rows(count: int, kind: str = "") -> str:
    """"1 row" or "1,234 rows". A kind goes before the noun, for example
    "1 blank row".

    Added (2026-10-01, B3 short fixes, F5). Owner: "On the short-fix: yes do
    them". A card line said "1 rows"."""
    noun = "row" if count == 1 else "rows"
    return f"{count:,} {kind + ' ' if kind else ''}{noun}"


def _codes(count: int) -> str:
    """"1 code" or "1,234 codes" (B3 short fixes, F5)."""
    return f"{count:,} {'code' if count == 1 else 'codes'}"


# CHANGED (2026-09-29, card): the route table of NUMBERS. The card is 88
# columns wide. A card line has an indent of 2 and the label column.
_TABLE_WIDTH = 88 - 2 - CARD_LABEL
_UNIVERSE_WORDS = "outside the universe"


def _route_words(route: Any, value: Any) -> str:
    """The label of one route, or the GLD label of its value."""
    label = route.get("label") if isinstance(route, Mapping) else None
    text = _terminal_text(label).strip() if isinstance(label, str) else ""
    if text:
        return text
    word = None if isinstance(value, bool) else _LABELS.get(value)
    return word.lower() if word else "no labor status"


def _unwrapped(text: str) -> str:
    """The text without one pair of parentheses around all of it."""
    if not (text.startswith("(") and text.endswith(")")):
        return text
    depth, quoted = 0, False
    for index, character in enumerate(text):
        if character == '"':
            quoted = not quoted
        elif not quoted and character in "()":
            depth += 1 if character == "(" else -1
            if depth == 0:
                return text[1:-1] if index == len(text) - 1 else text
    return text


def _has_unresolved(condition: Any) -> bool:
    """True when the condition holds an unresolved part."""
    stack = [condition]
    while stack:
        node = stack.pop()
        if isinstance(node, Mapping):
            if node.get("unresolved") is True:
                return True
            stack.extend(node.get(key) for key in ("all", "any", "not"))
        elif isinstance(node, list):
            stack.extend(node)
    return False


def _outside_words(proposal: Mapping[str, Any]) -> str | None:
    """The people outside the scope, in Stata-like words, or None.

    One comparison flips its operator. A range adds " or blank", because a
    range is false on a blank. Another scope gives "not (...)". An "always"
    scope and a scope with an unresolved part give None."""
    scope = proposal.get("scope")
    condition = scope.get("applies_if") if isinstance(scope, Mapping) else None
    if (not isinstance(condition, Mapping) or condition.get("always") is True
            or _has_unresolved(condition)):
        return None
    codes, columns = _stata_codes(proposal)
    operator = condition.get("operator")
    reference = condition.get("input")
    if (operator in _FLIPPED and isinstance(reference, Mapping)
            and "question_id" not in reference and "right" not in condition):
        text, _ = _stata_text({**condition, "operator": _FLIPPED[operator]},
                              codes, columns)
        return _unwrapped(text) + (" or blank" if operator in {"lt", "le", "gt", "ge"}
                                   else "")
    text, kind = _stata_text(condition, codes, columns)
    if kind == "atom" and not text.startswith("("):
        return "not " + text
    return f"not ({_unwrapped(text)})"


# CHANGED (2026-10-04, join of the lstatus fix and the route table after
# the template lines): the row of the people that the labor-age rule set
# to missing. The lstatus fix named it "set to missing by the labor-age
# rule", and the route table after the template lines named it
# "labor-age rule: age < minlaborage or blank". The card shows one row,
# with the words of the template lines and of the NUMBERS fact.
LABOR_AGE_ROW = "labor-age rule: age < minlaborage or blank"


def _template_words(rule: Any) -> str:
    """Why one fixed template line cleared the people of its route-table
    row, for example "template line: lstatus is not 3".

    Added (2026-10-04, the route table after the template lines). The words
    follow the template lines of LOGIC (fixed_rule_lines), and the
    labor-age rule of lstatus keeps its name."""
    kind = rule[0] if isinstance(rule, list) and rule else None
    if kind == "ne" and len(rule) == 3:
        return (f"template line: {_terminal_text(rule[1]).strip()} is not "
                f"{_scalar_text(rule[2])}")
    if kind == "missing" and len(rule) == 2:
        return f"template line: {_terminal_text(rule[1]).strip()} is blank"
    if kind == "labor_age_known":
        return "template line: age < minlaborage"
    if kind == "labor_age":
        return LABOR_AGE_ROW
    if kind == "education_age":
        return EDUCATION_AGE_ROW
    return "template line"


# CHANGED (2026-10-04, the route table after the head rule): the words of
# the head rule rows of the relationharm route table, in the words of the
# NOTES line of the head rule ("no head -> spouse, ...; extras -> 5").
HEAD_RULE_WORDS = (("new_heads", "head rule: no head -> head (1)"),
                   ("heads_to_other", "head rule: extra head -> other relatives (5)"))
# The code that each head rule row gives, for the GLD column (2026-10-08).
_HEAD_RULE_CODES = {"new_heads": 1, "heads_to_other": 5}
# CHANGED (2026-10-08, the GLD column of the route table): the GLD cell of
# a row whose people get no value. Owner, 2026-10-08: "tehre is the route
# in numbers, but we need to also show how this maps to the GLD variable".
MISSING_CELL = ". missing"


def _gld_cell(variable: str, route: Any, value: Any) -> str:
    """The GLD cell of one route table row: the code and its contract label
    ("2 primary incomplete"), the number alone when the contract has no
    label (a number route), "value of f2" for a route that takes a column,
    MISSING_CELL for no value, and "" for a value that is not one code.

    Added (2026-10-08, the GLD column of the route table)."""
    assign = route.get("assign") if isinstance(route, Mapping) else None
    column = assign.get("source_id") if isinstance(assign, Mapping) else None
    if isinstance(column, str):
        return f"value of {_terminal_text(column).strip()}"
    if value is None:
        return MISSING_CELL
    if isinstance(value, (bool, Mapping, list)):
        return ""
    label = _contract_label(variable, value)
    return f"{_scalar_text(value)} {label}" if label else _scalar_text(value)


def _cell_lines(text: str, width: int) -> list[str]:
    """One text of the route table on lines of at most ``width``. A line
    breaks at a space, so "Not-in-labor" stays whole. Only a word longer
    than the column breaks inside, and no text is cut.
    Added (2026-10-08, the GLD column of the route table)."""
    return textwrap.wrap(text, width=width, break_on_hyphens=False) or [""]


def _table_widths(texts: Sequence[str], cells: Sequence[str], header: str,
                  space: int) -> tuple[int, int]:
    """The widths of the result column and the GLD column. Both fit when
    they can. Else the split of ``space`` gives the fewest lines, and the
    widest result column of those. Added (2026-10-08, the GLD column)."""
    result_need = max(len("result"), *(len(text) for text in texts))
    cell_need = max(len(header), *(len(cell) for cell in cells))
    if result_need + cell_need <= space:
        return result_need, cell_need

    def height(cell_width: int) -> int:
        return sum(max(len(_cell_lines(text, space - cell_width)),
                       len(_cell_lines(cell, cell_width)))
                   for text, cell in zip(texts, cells))

    # The GLD column holds at least its header, and the result column at
    # least the word "result".
    most = max(1, min(cell_need, space - len("result")))
    least = min(len(header), most)
    cell_width = min(range(least, most + 1), key=lambda width: (height(width), width))
    return space - cell_width, cell_width


def _route_table(proposal: Mapping[str, Any],
                 diagnostics: Mapping[str, Any], *,
                 describe: Callable[[Any, Any], str] | None = None,
                 weights: RouteWeights | None = None) -> list[str]:
    """The route table: one row for each route (number, label, people),
    then the people outside the universe, the people that no route fits
    and, above zero, the people for whom a route could not be decided.
    Counts only. Empty when there are no routes and no route counts.

    CHANGED (2026-10-04, routes for every category variable): ``describe``
    gives the words of a route (route, value) on the route card of another
    variable. None keeps the lstatus words.

    CHANGED (2026-10-04, the route table after the template lines): a
    result with template line counts counts each route after the lines,
    and each line that cleared people gets a row after the people outside
    the universe, with the reason (_template_words). The rows of each code
    then add up to its NUMBERS row.

    CHANGED (2026-10-04, the route table after the head rule): a
    relationharm result with head rule rows counts each route after the
    head rule. The new heads and the heads that got 5 each get a row after
    the people outside the universe, with the code in the words. A new
    head who had no value before the rule leaves the row "no route fits"
    or "could not be decided". The rows of each code then add up to its
    NUMBERS row, and the rows inside the universe add up to the people
    asked.

    CHANGED (2026-10-08, the GLD column of the route table): a GLD column
    "GLD <variable>" comes between the result and the count. It gives the
    value of each row (_gld_cell): the code and its contract label, the
    number or the column of a number route, or ". missing" for the rows
    whose people get no value. The head rule rows give their codes.
    Owner, 2026-10-08: "tehre is the route in numbers, but we need to also
    show how this maps to the GLD variable", and after the mockup: "Yes".
    CHANGED (2026-10-08, the same build): no text is cut with "...". The
    result and the GLD cell wrap at words inside their columns, and the
    count stays on the first line of the row. Owner: "we don't like
    trunctation.... dont put ...", on the cards.

    CHANGED (2026-11-21, weighted route counts): ``weights`` (route_weights)
    adds the column "weighted count" right of the count, with the approved
    weight of the people of each row. None keeps the table of before. The
    rows come from _route_rows."""
    variable = _terminal_text(proposal.get("variable") or VARIABLE).strip()
    found = _route_rows(proposal, diagnostics, describe=describe)
    if found is None:
        return []
    rows = [(number, text, cell, count) for _key, number, text, cell, count in found]
    figures = ([_weighted_count(weights.rows.get(key)) for key, *_rest in found]
               if weights is not None else [])
    scope = proposal.get("scope")
    unit = ("people" if isinstance(scope, Mapping) and scope.get("row_unit") == "person"
            else "rows")
    # The count column is right-aligned. The two text columns share the
    # rest of the table width, with a gap of 2 after each. A text wraps at
    # words inside its column, and the count stays on the first line.
    # CHANGED (2026-11-21, weighted route counts): the column "weighted
    # count" takes its room from the two text columns, which then wrap.
    count_width = max(len(unit), *(len(f"{count:,}") for *_, count in rows))
    weighted_width = (max(len(NUMBERS_WEIGHTED_COUNT_HEAD), *map(len, figures))
                      if figures else 0)
    extra = weighted_width + 2 if figures else 0
    header = f"GLD {variable}"
    texts = [_terminal_text(text).strip() for _, text, _, _ in rows]
    cells = [cell for _, _, cell, _ in rows]
    result_width, cell_width = _table_widths(
        texts, cells, header, _TABLE_WIDTH - 7 - 4 - count_width - extra)
    lines = ["", f"{'route':<7}{'result':<{result_width + 2}}"
                 f"{header:<{cell_width + 2}}{unit:>{count_width}}"
                 + (f"  {NUMBERS_WEIGHTED_COUNT_HEAD:>{weighted_width}}" if figures else "")]
    for position, ((number, _, _, count), text, cell) in enumerate(zip(rows, texts, cells)):
        words = _cell_lines(text, result_width)
        values = _cell_lines(cell, cell_width)
        lines.append(f"{number:<7}{words[0]:<{result_width + 2}}"
                     f"{values[0]:<{cell_width + 2}}{count:>{count_width},}"
                     + (f"  {figures[position]:>{weighted_width}}" if figures else ""))
        for index in range(1, max(len(words), len(values))):
            word = words[index] if index < len(words) else ""
            value = values[index] if index < len(values) else ""
            lines.append(f"{'':7}{word:<{result_width + 2}}{value}".rstrip())
    return lines


# Added (2026-11-21, weighted route counts): the key of each row of the route
# table (_route_rows). route_weights gives the weighted count of each key.
ROUTE_KEY_RESIDUAL = "residual"
ROUTE_KEY_OUTSIDE = "outside"
ROUTE_KEY_LABOR_AGE = "labor_age"
ROUTE_KEY_NO_ROUTE = "no_route"
ROUTE_KEY_UNDECIDED = "undecided"


def _route_rows(proposal: Mapping[str, Any], diagnostics: Mapping[str, Any], *,
                describe: Callable[[Any, Any], str] | None = None
                ) -> list[tuple[Any, str, str, str, int]] | None:
    """The rows of the route table: (key, number, words, GLD cell, count),
    or None when there are no routes and no route counts.

    Added (2026-11-21, weighted route counts): the rows of _route_table,
    with no change, and a key for each row. The key of a route is ("route",
    number), of a template line ("template", its index), of the blank people
    of a route that takes a column ("blank", number), of a head rule row
    ("head", its name), else one of the ROUTE_KEY names."""
    variable = _terminal_text(proposal.get("variable") or VARIABLE).strip()
    construction = proposal.get("construction")
    routes = construction.get("routes") if isinstance(construction, Mapping) else None
    routes = routes if isinstance(routes, list) else []
    counts = [item for item in diagnostics.get("route_counts") or []
              if isinstance(item, Mapping)]
    if not routes and not counts:
        return None
    rows: list[tuple[Any, str, str, str, int]] = []
    for item in counts:
        number = item.get("route")
        route = (routes[number - 1] if isinstance(number, int)
                 and not isinstance(number, bool) and 0 < number <= len(routes)
                 else None)
        value = item.get("assigned_value")
        rows.append((("route", number), str(number), (describe or _route_words)(route, value),
                     _gld_cell(variable, route, value), _count(item.get("rows"))))
    # CHANGED (2026-11-14, lstatus residual): the people that the residual
    # gave 3 get a row after the routes. The row has no flag.
    residual = _count(diagnostics.get(_RESIDUAL_ROWS))
    if residual:
        rows.append((ROUTE_KEY_RESIDUAL, "-", RESIDUAL_ROW, _gld_cell(variable, None, 3),
                     residual))
    # CHANGED (2026-11-14, residual outside the universe): the row counts
    # only the people outside the universe that stay blank. The residual
    # row above holds the others.
    outside = max(_count(diagnostics.get("out_of_scope_rows"))
                  - _count(diagnostics.get(_RESIDUAL_OUTSIDE)), 0)
    words = _outside_words(proposal)
    # CHANGED (2026-10-08, the education-age rule): the people that the rule
    # left out are among the people outside the universe.
    if _education_age_applied(diagnostics):
        words = (EDUCATION_AGE_OUTSIDE if words is None
                 else f"{words} or {EDUCATION_AGE_OUTSIDE}")
    if words is not None or outside:
        rows.append((ROUTE_KEY_OUTSIDE, "-", _UNIVERSE_WORDS if words is None
                     else f"{_UNIVERSE_WORDS} ({words})", MISSING_CELL, outside))
    head = _head_rule_counts(diagnostics)
    for name, text in HEAD_RULE_WORDS:
        if head[name]:
            rows.append((("head", name), "-", text,
                         _gld_cell(variable, None, _HEAD_RULE_CODES[name]), head[name]))
    template_rows = [item for item in diagnostics.get(_TEMPLATE_CLEARED) or []
                     if isinstance(item, Mapping)]
    for index, item in enumerate(template_rows):
        rows.append((("template", index), "-", _template_words(item.get("rule")),
                     MISSING_CELL, _count(item.get("rows"))))
    # CHANGED (2026-10-04, lstatus fix A3, F20): a result whose route counts
    # leave out the rows of the labor-age rule (_AFTER_RULE) shows those rows
    # in their own row, above zero. The rows then add up to the total.
    # CHANGED (2026-10-04, join): a result with template line counts has
    # that row already (_template_words), so this row comes only from a
    # result with the marker and no template line counts, at the same place.
    gate = diagnostics.get("labor_age_gate")
    cleared = (_count(gate.get("rows_set_missing"))
               if not template_rows and diagnostics.get(_AFTER_RULE) is True
               and isinstance(gate, Mapping) and gate.get("status") == "applied"
               else 0)
    if cleared:
        rows.append((ROUTE_KEY_LABOR_AGE, "-", LABOR_AGE_ROW, MISSING_CELL, cleared))
    # CHANGED (2026-10-05, the number routes): the people of a route that
    # takes a column whose value is blank. They have no value, so the route
    # row does not count them.
    for item in diagnostics.get(_ROUTE_BLANK) or []:
        number = item.get("route") if isinstance(item, Mapping) else None
        if not isinstance(number, int) or isinstance(number, bool) \
                or not 0 < number <= len(routes) or not _count(item.get("rows")):
            continue
        assign = routes[number - 1].get("assign") \
            if isinstance(routes[number - 1], Mapping) else None
        column = assign.get("source_id") if isinstance(assign, Mapping) else None
        rows.append((("blank", number), "-", f"route {number}: no value in "
                     f"{_terminal_text(column).strip()}", MISSING_CELL,
                     _count(item["rows"])))
    rows.append((ROUTE_KEY_NO_ROUTE, "-", "no route fits", MISSING_CELL, _count(
        _count(diagnostics.get("no_true_route_rows")) - head["new_heads_no_route"])))
    undecided = _count(_count(diagnostics.get("unresolved_route_rows"))
                       - head["new_heads_undecided"])
    if undecided:
        rows.append((ROUTE_KEY_UNDECIDED, "-", "could not be decided", MISSING_CELL,
                     undecided))
    return rows


def _route_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                 diagnostics: Mapping[str, Any]) -> list[str]:
    """The route counts in the owner's words (2026-09-29).

    CHANGED (2026-09-29, card keys): the lines say what happened to the
    people. They replace the labels "No route was true", "An asked question
    has no answer", "Could not tell if a question was asked" and "Stopped at
    an unresolved route".

    CHANGED (2026-09-29, check cleanup): the card keeps two route lines, "no
    route fits" and "a route could not be decided". The other route-state
    counts stay in result.json.

    CHANGED (2026-09-29, card): the route table of NUMBERS shows the
    no-route and undecided counts."""
    lines: list[str] = []

    def flag(text: str) -> None:
        pieces = _fold(text, LINE_LIMIT - CARD_LABEL - 8)
        lines.append(_flagged(screen, "flag", pieces[0]))
        lines.extend("  " + piece for piece in pieces[1:])

    def who(count: int, one: str, many: str) -> str:
        return f"{_people(count, proposal)} {one if count == 1 else many}"

    no_route = _count(diagnostics.get("no_true_route_rows"))
    undecided = _count(diagnostics.get("unresolved_route_rows"))
    if proposal.get("status") == "partial":
        remainder = undecided + no_route
        flag("Partial result: " + who(remainder, "has", "have")
             + " no labor status, because no route supports them")
        lines.append("A person must review a partial result. It is never "
                     "approved automatically.")
    return lines


BLOCKING_STATUSES = ("fail", "blocked")


def check_line_texts(checker: Mapping[str, Any]) -> list[str]:
    """The text of each check line, before the mark: "<check words>:
    <message>", or "<check words> (N findings): <message>" for two or more
    findings of one check with one message. Only a fail or blocked finding
    gives a text, in the order of the report."""
    report = checker.get("report") if isinstance(checker, Mapping) else None
    grouped: dict[tuple[str, str, str], int] = {}
    for finding in (report if isinstance(report, Mapping) else {}).get(
            "findings") or []:
        if not isinstance(finding, Mapping) \
                or finding.get("status") not in BLOCKING_STATUSES:
            continue
        key = (str(finding.get("status")),
               _words(finding.get("check")) or "check",
               _terminal_text(finding.get("message")
                              or finding.get("explanation")).strip())
        grouped[key] = grouped.get(key, 0) + 1
    texts: list[str] = []
    for (_status, name, message), count in grouped.items():
        times = f" ({count} findings)" if count > 1 else ""
        texts.append(f"{name}{times}" + (f": {message}" if message else ""))
    return texts


def blocking_lines(screen: plan_page.Screen,
                   checker: Mapping[str, Any]) -> list[str]:
    """One check line under the verdict for each failed or blocked check.

    Added (2026-10-01, B4b item 15) in place of the CHECKER block. Owner,
    2026-10-01: "Can we also remove the checker in the output? we dont need
    that". The spec: "The checks still run and still decide [a]. A failed
    or blocked check shows one line with the reason." The approved default:
    the review lines do not move to NOTES, so a review or pass finding
    gives no line.

    CHANGED (2026-10-09, the lstatus group): a long line wraps at words
    (fail_lines), in place of a cut with "..." at the end. Owner rule since
    2026-10-08: "we don't like trunctation.... dont put ..."; the owner's
    photo of 2026-10-09 showed "including unk..."."""
    return [line for text in check_line_texts(checker)
            for line in fail_lines(screen, text)]


def fail_lines(screen: plan_page.Screen, text: str) -> list[str]:
    """One fail line of a check, wrapped at words, never cut. The text keeps
    the width of the old cut (LINE_LIMIT - 4) after the mark (Added
    2026-10-09, the lstatus group).

    CHANGED (2026-11-04, card spacing): the text is prose, so _fold wraps
    it at PROSE_WIDTH (72) after the mark. Owner, 2026-11-04: "Need more
    white space in that card. Its all packed text"."""
    return flag_fold(screen, "fail", text, LINE_LIMIT - 4)


def _note_lines(proposal: Mapping[str, Any],
                files: Mapping[str, str] | None = None) -> list[str]:
    """The NOTES lines of the proposal.

    CHANGED (2026-10-17, the label checks flag): in the flag of the recode
    label rule (needed_evidence source_labels.FLAG_EVIDENCE), the file name
    of each cited document (``files``, by id) takes the place of its id, so
    the line reads "page 12 of codebook.pdf". The line is never cut.

    CHANGED (2026-10-26, screen layout): one whole text for each note, with
    no fold. notes_lines lays the notes out as bullets."""
    lines: list[str] = []
    # CHANGED (2026-10-02, build D head rule): the head rule in one line.
    if proposal.get("variable") == "relationharm" \
            and isinstance(proposal.get("construction"), Mapping):
        lines.append(HEAD_RULE_NOTE)
    for item in proposal.get("limitations") or []:
        if isinstance(item, Mapping):
            issue = _terminal_text(item.get("issue")).strip()
            # CHANGED (2026-10-27, check audit): a flag of the fill (the
            # route flags and the flag of a proposal that cites no question,
            # proposal_transport._record_fill_flags) is one note with the
            # flag mark. These were refusals of the fill.
            if issue and item.get("needed_evidence") == schema_catalog.FILL_FLAG_EVIDENCE:
                lines.append(FlagNote(issue))
                continue
            # Added (2026-11-04, the override question): the limitation that
            # code writes after a yes of the person to the override question
            # has the tag "override:" and names the overridden rule.
            if issue and override_rules.is_override(item):
                lines.append(override_rules.CARD_TAG + issue)
                continue
            if issue and files \
                    and item.get("needed_evidence") == source_labels.FLAG_EVIDENCE:
                for document, name in files.items():
                    if document and name:
                        issue = re.sub(rf"(?<![\w-]){re.escape(document)}(?![\w-])",
                                       lambda _found, name=name: name, issue)
            if issue:
                lines.append("limit: " + issue)
    # CHANGED (2026-09-29, check cleanup): no compare line. NUMBERS shows
    # the comparison with the provided variables.
    domain = proposal.get("domain")
    own_use = domain.get("own_use_production") if isinstance(domain, Mapping) else None
    if isinstance(own_use, Mapping):
        treatment = _terminal_text(own_use.get("treatment")).strip()
        if treatment:
            lines.append("Own-use production: " + treatment)
    return lines


# ---------------------------------------------------------------------------
# the card of another variable (2026-09-30, GEO section run)
# ---------------------------------------------------------------------------
#
# CHANGED (2026-09-30, GEO section run): a variable other than lstatus gets
# the blocks WHAT, SOURCE, LOGIC, MAP (when it has lines), NUMBERS and NOTES,
# the rule and the verdict. CHANGED (2026-10-01, B4b item 15): no CHECKER
# block. The labels come from the contract and
# from the categorical profile of the attempt's payload. The card holds
# names, labels, codes and counts, never a respondent value.

LOGIC_ROW_LIMIT = 40


def _knowledge(variable: str) -> Mapping[str, Any]:
    record = checker_layer.contract(variable) or {}
    knowledge = record.get("x-gld") if isinstance(record, Mapping) else None
    return knowledge if isinstance(knowledge, Mapping) else {}


def _what_line(variable: str) -> str:
    """The canonical label and the GLD values of the contract."""
    knowledge = _knowledge(variable)
    label = _terminal_text(knowledge.get("canonical_label") or variable).strip()
    labels = knowledge.get("value_labels")
    if isinstance(labels, list) and labels:
        values = ", ".join(f"{_scalar_text(item.get('value'))} "
                           f"{_terminal_text(item.get('label')).strip()}"
                           for item in labels if isinstance(item, Mapping))
    elif knowledge.get("data_type") == "string":
        values = "text"
    else:
        values = _words(knowledge.get("data_type")) or "value"
    return f"{label} (GLD: {values})"


def _gld_value(variable: str, value: Any) -> str:
    """One GLD value with its contract label: 1 (Urban), or a quoted text."""
    if value is None:
        return "missing"
    for item in _knowledge(variable).get("value_labels") or []:
        if isinstance(item, Mapping) and not isinstance(value, bool) \
                and item.get("value") == value:
            return f"{_scalar_text(value)} ({_terminal_text(item.get('label')).strip()})"
    return _scalar_text(value)


def _printed_source(found: "source_labels.LabelSource",
                    files: Mapping[str, str]) -> bool:
    """True when the code label source is a question with a printed id on a
    page of a PDF (the B1 form of the row, for example (D2))."""
    name = files.get(found.document_id, "")
    return bool(found.printed_id) and found.sheet is None \
        and (not name or name.casefold().endswith(".pdf"))


def _label_source_row(key: str, found: "source_labels.LabelSource",
                      files: Mapping[str, str]) -> str:
    """The stored cell of a recode row whose label comes from a code label
    source.

    Added (2026-10-01, B4b item 14). Owner, 2026-10-01: "Maybe we need a map
    output there showing how those missing labels map to the labels in the
    questionnaire or codebook". A printed question of a PDF keeps the B1
    form, for example 1 "widowed" (D2). Another source names the short
    document name and the sheet or the page, for example
    1 "no education" (DataLayout-Records1, sheet Records1-5).

    CHANGED (2026-10-27, card no cuts): the cell is whole, and the table
    wraps it inside its column. Each part was cut with "..."."""
    key = _terminal_text(key).strip()
    label = _terminal_text(found.label).strip()
    if _printed_source(found, files):
        return f'{key} "{label}" ({_terminal_text(found.printed_id).strip()})'
    name = files.get(found.document_id) or found.document_id
    short = _terminal_text(Path(name).stem if name else "document").strip()
    where = (f", sheet {_terminal_text(found.sheet).strip()}" if found.sheet
             else f", p. {found.page}" if found.page is not None else "")
    return f'{key} "{label}" ({short}{where})'


def _label_source_lines(proposal: Mapping[str, Any],
                        bindings: Sequence[Mapping[str, Any]],
                        labels: Mapping[str, Mapping[str, str]],
                        kinds: Mapping[str, Any],
                        files: Mapping[str, str]) -> list[str]:
    """One MAP line for each code label source that gives the label of a
    mapped observed stored code with no dataset label, with its number of
    codes.

    Added (2026-10-01, B4b item 14). The spec: "each row carries the label
    that the agent used and its source (document and page or sheet)"."""
    held: dict[tuple[str, str], tuple["source_labels.LabelSource", set[str]]] = {}
    for binding in bindings:
        for link in binding.get("code_map") or []:
            if not isinstance(link, Mapping):
                continue
            column = str(link.get("source_id"))
            for stored_code in link.get("stored_codes") or []:
                key = _stored_key(stored_code, kinds.get(column))
                # An observed code with no dataset label, as in the recode
                # label rule. A column outside the profile gives no line.
                if key not in labels.get(column, {}) or labels[column][key]:
                    continue
                found = source_labels.label_source(proposal, column, key,
                                                   kinds.get(column))
                if found is None:
                    continue
                entry = held.setdefault((column, found.question_id), (found, set()))
                entry[1].add(key)
    lines: list[str] = []
    # CHANGED (2026-10-27, card no cuts): the names are whole; the block
    # wraps a long line under its first letter (_block). Each name was cut
    # with "...".
    for (column, _question), (found, keys) in held.items():
        name = files.get(found.document_id) or found.document_id
        where = (f"sheet {_terminal_text(found.sheet).strip()}" if found.sheet
                 else f"page {found.page}" if found.page is not None else "")
        lines.append(f"labels of {_terminal_text(column).strip()}: "
                     f"{_terminal_text(found.printed_id or found.question_id).strip()} on "
                     f"{_terminal_text(name).strip()}" + (f", {where}" if where else "")
                     + f" ({_codes(len(keys))})")
    return lines


def _code_map_label(proposal: Mapping[str, Any], source: str, key: str,
                    kind: Any) -> tuple[str, str] | None:
    """The questionnaire label of one stored code from the code map of the
    proposal, with the number of its question, or None.

    Added (2026-09-30, B1 run loop). Owner, 2026-09-30: "yes, we should use
    the label that was extracted from the questionnaire, done by the fill
    step." A matched binding of the source gives the question code of the
    stored code. The option of that question gives the label.

    CHANGED (2026-10-01, B4b item 14): source_labels.label_source finds the
    binding, so the card and the recode label rule read one rule."""
    found = source_labels.label_source(proposal, source, key, kind)
    if found is None:
        return None
    return found.label, found.printed_id or found.question_id


# The words of each width basis of pad_two_digit and pad_full on the card.
_WIDTH_BASIS_WORDS = {
    "documented": "documented",
    "storage_type": "storage type",
    "short_code_pattern": "short-code pattern",
    "code_list": "code list",
    "broad_crosstab": "cross-tab with a broad column",
    "undecided": "undecided",
}


# CHANGED (2026-10-08, the arithmetic operation): the words of a formula on
# the card. x and / come before + and -. A term gets brackets when its form
# ranks lower than its parent, or when it is a later term of the same rank,
# so the words read left to right as code computes: "rev (cash) - (c1 (cash)
# + c2 (cash))", and "12 x s5q2 (years) + s5q3 (months)" with no brackets.
# Every argument of minimum, maximum, round and floor has brackets, and such
# a form gets brackets as a term of +, -, x or /. The review found 633
# ambiguous card lines of the ten forms without these brackets
# (arithmetic-CHALLENGE.md section 6.1).
_FORMULA_RANK = {"add": 1, "subtract": 1, "multiply": 2, "divide": 2}
_FORMULA_SIGNS = {"add": "+", "subtract": "-", "multiply": "x", "divide": "/"}
_FUNCTION_FORMS = ("minimum", "maximum", "round", "floor")


def _formula_number(value: Any) -> str:
    """A number of a formula: a whole number with no decimal point, else
    its repr."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        return _scalar_text(value)
    number = float(value)
    if number.is_integer() and abs(number) < 1e16:
        return str(int(number))
    return repr(number)


def _listed_names(names: Sequence[str]) -> str:
    """"a", "a or b", or "a, b or c"."""
    names = [_terminal_text(name) for name in names]
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " or " + names[-1]


def formula_words(node: Any) -> str:
    """The formula in words, for example "12 x s5q2 (years) + s5q3
    (months)". Column names, units and the numbers of the proposal only,
    never a data value (Added 2026-10-08, the arithmetic operation)."""
    kind = schema_catalog.formula_kind(node)
    if kind == "column":
        return (f"{_terminal_text(node.get('source_id'))} "
                f"({_terminal_text(node.get('unit'))})")
    if kind == "number":
        return _formula_number(node["number"])
    if kind == "round":
        step = node.get("to")
        nearest = ("whole number" if isinstance(step, (int, float))
                   and not isinstance(step, bool) and step == 1
                   else _formula_number(step))
        return f"({formula_words(node['round'])}) rounded to the nearest {nearest}"
    if kind == "floor":
        return f"rounded down to a whole number of ({formula_words(node['floor'])})"
    if kind in ("minimum", "maximum"):
        terms = [f"({formula_words(term)})" for term in node[kind]]
        if len(terms) == 2:
            word = "smaller" if kind == "minimum" else "larger"
        else:
            word = "smallest" if kind == "minimum" else "largest"
        return f"the {word} of " + ", ".join(terms[:-1]) + " and " + terms[-1]
    if kind is None:
        return "unknown"
    rank = _FORMULA_RANK[kind]
    pieces = []
    for index, term in enumerate(node[kind]):
        text = formula_words(term)
        inner_kind = schema_catalog.formula_kind(term)
        inner = _FORMULA_RANK.get(inner_kind, 3)
        if inner_kind in _FUNCTION_FORMS or inner < rank or (index > 0 and inner == rank):
            text = f"({text})"
        pieces.append(text)
    return f" {_FORMULA_SIGNS[kind]} ".join(pieces)


def _divides_by_column(formula: Any) -> bool:
    """True when a divisor of the formula holds a column, so a row can meet
    a division by 0."""
    stack = [formula]
    while stack:
        node = stack.pop()
        kind = schema_catalog.formula_kind(node)
        if kind is None:
            continue
        if kind == "divide" and len(node["divide"]) == 2:
            try:
                if schema_catalog.formula_columns(node["divide"][1]):
                    return True
            except ValueError:
                pass
        stack.extend(schema_catalog.formula_terms(node))
    return False


def _formula_codes(proposal: Mapping[str, Any], formula: Any) -> list[tuple[str, str]]:
    """(column, its declared missing codes in words) for each formula
    column with codes, in formula order."""
    declared = {item.get("id"): item.get("missing_codes") or []
                for item in proposal.get("sources") or [] if isinstance(item, Mapping)}
    found = []
    for name in _formula_names(formula):
        codes = [code for code in declared.get(name) or [] if code is not None]
        if codes:
            found.append((name, ", ".join(_formula_number(code) for code in codes)))
    return found


def blank_rule_line(proposal: Mapping[str, Any]) -> str | None:
    """The LOGIC line of the blank rule of an arithmetic proposal, or None.

    Added (2026-10-08, the arithmetic operation). The parts: the columns
    whose blank counts as 0, the columns whose blank gives a blank, the
    declared missing codes, a division by 0 when a divisor holds a column,
    and "with every column blank" when a column of the rule zero exists
    (with columns of the rule blank only, that part repeats the rule
    before it)."""
    formula = _formula_of(proposal)
    if formula is None:
        return None
    variable = _terminal_text(proposal.get("variable"))
    zero = _formula_names(formula, "zero")
    blank = _formula_names(formula, "blank")
    parts = []
    if zero:
        parts.append(f"a blank {_listed_names(zero)} counts as 0")
    if blank:
        parts.append(f"a blank {_listed_names(blank)} gives a blank {variable}")
    coded = _formula_codes(proposal, formula)
    if coded:
        listed = "; ".join(f"{_terminal_text(name)} {codes}" for name, codes in coded)
        parts.append(f"a missing code ({listed}) gives a blank {variable}")
    if _divides_by_column(formula):
        parts.append("a division by 0 gives a blank")
    if zero:
        parts.append(f"with every column blank, {variable} is blank")
    return "blank rule: " + "; ".join(parts)


def _template_line_words(variable: str) -> str:
    """"template line, lstatus is not 2" for the fixed lines of a variable
    (Added 2026-10-08, the arithmetic operation)."""
    try:
        try:
            from . import template_adapter  # noqa: PLC0415
        except ImportError:
            import template_adapter  # noqa: PLC0415
        rules = template_adapter.fixed_rules(variable)
    except (ImportError, ValueError, OSError):
        return "template line"
    words = [_template_words(list(rule)).removeprefix("template line: ")
             for rule in rules]
    words = [item for item in words if item != "template line"]
    return "template line, " + " or ".join(words) if words else "template line"


def _arithmetic_number_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                             diagnostics: Mapping[str, Any]) -> list[str]:
    """The NUMBERS lines of an arithmetic result, under the Blank row: one
    line for each blank reason, then one line for each column of the rule
    zero ("s5q2 blank, counted as 0: 32"). A count of 0 shows no line. The
    reasons add up to the Blank row; the "counted as 0" lines count people
    with a value, so they are not part of it.

    Added (2026-10-08, the arithmetic operation). A value above the largest
    Stata number is a flag, because it is a value that Stata cannot hold."""
    held = diagnostics.get(_ARITHMETIC) if isinstance(diagnostics, Mapping) else None
    formula = _formula_of(proposal)
    if not isinstance(held, Mapping) or formula is None:
        return []
    lines: list[str] = []

    def line(text: str, count: int) -> None:
        if count:
            lines.append(f"  {text}: {count:,}")

    coded = _formula_codes(proposal, formula)
    listed = " or ".join(f"{_terminal_text(name)} {codes}" for name, codes in coded)
    line(f"a missing code ({listed})" if listed else "a missing code",
         _count(held.get("missing_code")))
    line("every column blank", _count(held.get("every_blank")))
    line(f"{_listed_names(_formula_names(formula, 'blank'))} blank",
         _count(held.get("part_blank")))
    line("a division by 0", _count(held.get("zero_divisor")))
    large = _count(held.get("too_large"))
    if large:
        lines.append("  " + _flagged(screen, "flag", "above the largest Stata number, "
                                                     f"left blank: {large:,}"))
    line(_template_line_words(str(proposal.get("variable"))),
         _count(held.get("template_line")))
    for item in held.get(_COUNTED_AS_ZERO) or []:
        if isinstance(item, Mapping) and _count(item.get("rows")):
            lines.append(f"{_terminal_text(item.get('source_id'))} blank, counted as 0: "
                         f"{_count(item['rows']):,}")
    return lines


def _operation_line(construction: Mapping[str, Any], variable: str) -> str | None:
    """The LOGIC line of an operation of the closed set, or None.

    Added (2026-10-01, B2 new constructions). For example "pad_two_digit:
    pad Brunch to 4 (documented: column label), first two digits + 00". The
    line holds names, widths and the rule only.

    CHANGED (2026-10-01, B3, R1): two operations now pad a code, so the
    line of each starts with the name of its operation. pad_full ends with
    "keep every digit". Owner: "Yes, they should keep to 4 digits, if only
    the 0 is missing in the beginning, and everything matches then lets
    keep it to four digits.\""""
    operation = construction.get("operation")
    if not isinstance(operation, str):
        return None
    source = _terminal_text(construction.get("source_id") or "unknown")
    if operation in ("date_year", "date_month"):
        part = "year" if operation == "date_year" else "month"
        return f"{part} of {source} (Stata date)"
    if operation in ("pad_two_digit", "pad_full"):
        basis = _WIDTH_BASIS_WORDS.get(str(construction.get("width_basis")),
                                       "unknown")
        note = _terminal_text(construction.get("width_note")).strip()
        evidence = f"{basis}: {note}" if note else basis
        rule = ("keep every digit" if operation == "pad_full"
                else "first two digits + 00")
        return (f"{operation}: pad {source} to "
                f"{_scalar_text(construction.get('width'))} ({evidence}), {rule}")
    if operation == "divide_by_periods":
        # CHANGED (2026-10-01, B4b item 16): the weight rule.
        period = _terminal_text(construction.get("period_id") or "unknown")
        return (f"divide_by_periods: weight = {source} / k, k = the periods of "
                f"{period} in the file")
    if operation == "band_midpoint":
        # CHANGED (2026-10-01, B4b item 17): wage_no_compen from bands.
        return (f"band_midpoint: the midpoint of each band of {source}, the lower "
                "bound of the open top band, and 0 where empstat is 2 (non-paid)")
    if operation == "crosswalk":
        # CHANGED (2026-10-04, build D2b): the crosswalk step.
        name = construction.get("table")
        table = schema_catalog.CROSSWALK_TABLES.get(name) if isinstance(name, str) \
            else None
        words = f" ({table.source} to {table.target})" if table is not None else ""
        return f"crosswalk: {source} through {_terminal_text(name or 'unknown')}{words}"
    if operation == "concatenate_padded":
        parts = ", ".join(
            f"{_terminal_text(part.get('source_id'))} "
            f"({_scalar_text(part.get('width'))})"
            for part in construction.get("parts") or [] if isinstance(part, Mapping))
        separator = _terminal_text(construction.get("separator") or "-")
        return f'join {parts} with "{separator}"'
    if operation == "household_count":
        # CHANGED (2026-10-04, build D2a): hsize, a count per household.
        key = _terminal_text(construction.get("key_variable") or "unknown")
        return (f"household_count: {variable} = the people with the same "
                f"approved {key}")
    if operation == "data_minimum":
        # CHANGED (2026-10-05, the minimum ages from the data). Owner,
        # 2026-10-05: "Use the data minimum". The card says "from the data".
        return (f"from the data: every row gets the youngest approved age with "
                f"an answer to {source}")
    if operation == "arithmetic":
        # CHANGED (2026-10-08, the arithmetic operation): the formula in
        # words. Owner, 2026-10-08: "we need to be able to combine months and
        # years ... Then we need to be able to convert this".
        return f"formula: {variable} = {formula_words(construction.get('formula'))}"
    detail = _terminal_text(construction.get("detail_variable") or "unknown")
    version = _terminal_text(construction.get("version") or "unknown")
    if operation == "isic_broad_group":
        return (f"{variable} from {detail} ({version}): division to section "
                "to GLD group")
    if operation == "isco_major_group":
        return f"{variable} from the first digit of {detail} ({version})"
    return f"{_words(operation)} (an operation of the closed set)"


# CHANGED (2026-10-04, build D2a): the second LOGIC line of the hsize card.
# The policy of hsize: "A filtered adult or labor file may not contain a
# complete household roster".
HOUSEHOLD_ROSTER_LINE = ("every person record counts; a file without the "
                         "whole roster gives smaller households")
# CHANGED (2026-10-04, build D2a): the owner's rule of each labor variable,
# one LOGIC line on its card, so the person can check the routes against it.
# Owner, 2026-10-04: "Potential_lf shoud just be seeking but not available or
# those not seeking but available. Underemployment should basically be a
# question among the employed, who still want to work more work. Nlfreason i
# think we talked about that."
# CHANGED (2026-10-04, the D2a check, round 1): the nlfreason line states
# the owner's rule of 2026-09-30: "if those people who are available to work
# are not looking for work, then we go and see what their reason was". The
# line gave the reason for no job search to every person with a blank
# availability reason, and the rule check, the VAR page and the statement
# availability_first did not.
LABOR_RULES = {
    "potential_lf": ("rule: 1 = searched but not available, or available but "
                     "did not search; 0 = both answers known and neither case; "
                     "blank when an answer is blank"),
    "underemployment": ("rule: 1 = an employed person who wants more work (more "
                        "hours, more work or another job); 0 = asked and does "
                        "not; availability is not needed"),
    "nlfreason": ("rule: the reason for no availability first; the reason for "
                  "no job search only for a person who gave no reason for no "
                  "availability, could start work and did not look for work"),
}


def labor_rule_lines(variable: str) -> list[str]:
    """The rule line of potential_lf, underemployment or nlfreason, or [].

    Added (2026-10-04, build D2a)."""
    text = LABOR_RULES.get(variable)
    return _fold(text) if text else []


# CHANGED (2026-10-01, B2 new constructions, stage 3): the short
# classification card (spec S7, CARD-RULES.md section 3): "LOGIC gives the
# rule in one line, then the version with its match share, then only the
# codes that match no list." Owner, 2026-09-30: "Why do we need to see the
# codes for industry and occupation?" and then "Yes".
# CHANGED (2026-11-12, section 10): the second-job codes get the same card.
CLASSIFICATION_CARD = ("industrycat_isic", "occup_isco",
                       "industrycat_isic_2", "occup_isco_2")
UNMATCHED_SHOWN = 12
BROAD_FALLBACK = "broad fallback: no detailed code"


def _finding_metrics(checker: Mapping[str, Any] | None,
                     check: str) -> Mapping[str, Any] | None:
    """The metrics of the first finding of one check, or None."""
    report = checker.get("report") if isinstance(checker, Mapping) else None
    for finding in (report or {}).get("findings") or []:
        if isinstance(finding, Mapping) and finding.get("check") == check \
                and isinstance(finding.get("metrics"), Mapping):
            return finding["metrics"]
    return None


def fixed_rule_lines(variable: str) -> list[str]:
    """One LOGIC line for each fixed line of the template block that the
    run applies to the variable, in plain words.

    Added (2026-10-01, B2 new constructions, stage 3): late addition L2 of
    the B1 free simulation. The unitwage card said "every row in scope gets
    5 (Monthly)", but NUMBERS showed blanks, because the block adds the line
    `replace unitwage = . if mi(wage_no_compen)`.

    CHANGED (2026-11-04, card spacing): a line is prose, so it wraps at
    PROSE_WIDTH (_fold). A long line, such as the line of
    "labor_age_known" for underemployment, now takes two LOGIC lines. It was
    one line of up to 80 columns. Owner, 2026-11-04: "Need more white space
    in that card. Its all packed text"."""
    try:
        try:
            from . import template_adapter  # noqa: PLC0415
        except ImportError:
            import template_adapter  # noqa: PLC0415
        rules = template_adapter.fixed_rules(variable)
    except (ImportError, ValueError, OSError):
        return []
    lines: list[str] = []
    for rule in rules:
        if rule[0] == "ne":
            lines.append(f"template line: {variable} is blank where {rule[1]} "
                         f"is not {rule[2]}")
        elif rule[0] == "missing":
            lines.append(f"template line: {variable} is blank where {rule[1]} "
                         "is blank")
        elif rule[0] == "labor_age":
            lines.append(f"template line: {variable} is blank where age < minlaborage")
        elif rule[0] == "labor_age_known":
            lines.append(f"template line: {variable} is blank where age < "
                         "minlaborage and age is known")
    return [piece for line in lines for piece in _fold(line)]


def _crosswalk_lines(screen: plan_page.Screen, held: Mapping[str, Any],
                     proposal: Mapping[str, Any]) -> list[str]:
    """The counts of a crosswalk result, one fact a line: the codes and the
    people with one target, the split codes (two or more targets) with the
    split rule, the codes that are not in the table, and the values that are
    not codes. Under each of the middle two, every code with its people.

    Added (2026-10-04, build D2b). Owner, 2026-10-04: "1 2 6 7 ... I think
    pretty much they are all important". The brief: the card shows "how many
    codes and people map one to one, map to several targets (the rule for a
    split: state it ...), and do not map". A line with a count above zero
    in the last three groups is flagged, because those people stay blank."""
    def count(group: str) -> tuple[int, int]:
        part = held.get(group)
        part = part if isinstance(part, Mapping) else {}
        return _count(part.get("codes")), _count(part.get("rows"))

    def listed(group: str) -> list[str]:
        part = held.get(group)
        items = part.get("listed") if isinstance(part, Mapping) else None
        rows = []
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, Mapping):
                continue
            code = _terminal_text(item.get("code"))
            text = f"{code:<13}{_people(_count(item.get('rows')), proposal)}"
            if group == "split":
                text += f", {_count(item.get('targets')):,} targets"
            rows.append(" " * (FACT_WIDTH + 2) + text)
        return rows

    lines: list[str] = []
    codes, rows = count("one_target")
    lines += _fact("one target", f"{_codes(codes)}, {_people(rows, proposal)}")
    rule = _terminal_text(held.get("split_rule") or "unknown")
    for group, name, tail in (("split", "split codes",
                               f", blank (split rule: {rule})"),
                              ("not_in_table", "not in table", ", blank")):
        codes, rows = count(group)
        if not codes and not rows:
            continue
        fact = _fact(name, f"{_codes(codes)}, {_people(rows, proposal)}{tail}")
        lines += [_flagged(screen, "flag", fact[0]), *fact[1:], *listed(group)]
    other = _count(held.get("not_a_code"))
    if other:
        fact = _fact("not a code", f"{_people(other, proposal)}, blank")
        lines += [_flagged(screen, "flag", fact[0]), *fact[1:]]
    return lines


def _classification_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                          rule: str, result: Mapping[str, Any] | None,
                          checker: Mapping[str, Any] | None) -> list[str]:
    """The rule in one line, the declared version with its match share, and
    only the codes that are not in the list of that version (at most 12).
    With an undecided width, one flagged line names the codes whose division
    depends on the pad direction. Codes and counts only.

    CHANGED (2026-10-04, build D2b): a crosswalk result gives its counts
    under the rule (_crosswalk_lines)."""
    lines = _fold(rule)
    diagnostics = (result or {}).get("diagnostics") if isinstance(result, Mapping) else None
    held = diagnostics.get(_CROSSWALK) if isinstance(diagnostics, Mapping) else None
    if isinstance(held, Mapping):
        lines += _crosswalk_lines(screen, held, proposal)
    domain = proposal.get("domain")
    revision = _terminal_text(domain.get("target_revision") or "unknown") \
        if isinstance(domain, Mapping) else "unknown"
    matches = _finding_metrics(checker, "classification_matches")
    if matches is None:
        lines.append(_flagged(screen, "flag", f"version {revision} (declared): the "
                              "code list check did not run"))
    else:
        lines.append(f"version {revision} (declared): "
                     f"{_count(matches.get('matched_distinct')):,} of "
                     f"{_codes(_count(matches.get('distinct_codes')))}, "
                     f"{_count(matches.get('matched_records')):,} of "
                     f"{_people(_count(matches.get('records')), proposal)}")
        unmatched = matches.get("unmatched")
        unmatched = [item for item in unmatched or [] if isinstance(item, Mapping)] \
            if isinstance(unmatched, list) else []
        if unmatched:
            lines.append(_flagged(screen, "fail", f"codes not in the {revision} list:"))
            for item in unmatched[:UNMATCHED_SHOWN]:
                # CHANGED (2026-10-27, card no cuts): a long code wraps
                # inside its column. It was cut with "..." at 12.
                lines += _cell_row([([""], 2), (_cell(item.get("code"), 12), 14),
                                    ([_people(_count(item.get("rows")), proposal)], None)])
            more = _count(matches.get("unmatched_codes")) - min(len(unmatched),
                                                                UNMATCHED_SHOWN)
            if more > 0:
                lines.append(f"  ({more:,} more codes)")
        else:
            lines.append(f"every code is in the {revision} list")
    diagnostics = (result or {}).get("diagnostics") if isinstance(result, Mapping) else None
    shift = diagnostics.get(_PAD_DIRECTION) if isinstance(diagnostics, Mapping) else None
    if isinstance(shift, Mapping):
        codes = ", ".join(_terminal_text(item.get("code"))
                          for item in shift.get("codes") or []
                          if isinstance(item, Mapping))
        text = (f"the pad direction decides the division of "
                f"{_codes(_count(shift.get('distinct_codes')))} "
                f"({_people(_count(shift.get('cases')), proposal)}): {codes}")
        pieces = _fold(text, LINE_LIMIT - CARD_LABEL - 8)
        lines.append(_flagged(screen, "flag", pieces[0]))
        lines += ["  " + piece for piece in pieces[1:]]
    return lines


def number_read_lines(result: Mapping[str, Any] | None) -> list[str]:
    """One LOGIC line for each text source of a weight that the run read as
    a number, for example "raw_weight is text, read as a number".

    Added (2026-11-14, text weight). The names come from the counts of the
    result, which _check_weight_reasons checked."""
    diagnostics = result.get("diagnostics") if isinstance(result, Mapping) else None
    reads = diagnostics.get(_NUMBER_READS) if isinstance(diagnostics, Mapping) else None
    return [f"{_terminal_text(item.get('column')).strip()} is text, read as a number"
            for item in reads or [] if isinstance(item, Mapping)]


def _variable_logic_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                          root: Path, *, result: Mapping[str, Any] | None = None,
                          checker: Mapping[str, Any] | None = None) -> list[str]:
    """The construction of a variable other than lstatus, in plain lines.

    A recode gets a table: each stored code with its dataset label, then the
    GLD value with its contract label, then "otherwise -> missing", or
    "otherwise -> keep the source code" for a recode that keeps an unlisted
    code (``unmapped: preserve_nonmissing_source``). A copy, a retained
    column and a fixed value get one line each.

    CHANGED (2026-10-01, B3 short fixes, F1): the last row of a recode that
    keeps an unlisted code said "otherwise -> missing", but the executor
    keeps the source code. Owner: "On the short-fix: yes do them".

    CHANGED (2026-09-30, B1 run loop): a stored code with no dataset label
    takes the label of the proposal's code map, with its question, for
    example 1 "widowed" (D2). Spec R7.

    CHANGED (2026-10-01, B2 new constructions, stage 3): each fixed line of
    the template block gets one line at the end (fixed_rule_lines, L2).
    industrycat_isic and occup_isco get the short classification card
    (_classification_lines). A model proposal of industrycat10 or occup
    starts with "broad fallback: no detailed code", because code derives the
    variable when the detailed variable is approved (spec S7).

    CHANGED (2026-10-04, build D2a): the rule line of potential_lf,
    underemployment and nlfreason (labor_rule_lines) comes before the fixed
    lines, as on the route card."""
    lines = _construction_lines(screen, proposal, root, result=result,
                                checker=checker)
    variable = str(proposal.get("variable"))
    construction = proposal.get("construction")
    # CHANGED (2026-10-20, the derivation fallback): the copy of the agent's
    # proposal after code could not derive the variable has no such line,
    # because the detailed code is approved. Its NOTES flag gives the reason.
    # CHANGED (2026-11-12, the talk on a derived card): a result of the talk
    # on the derived card has no such line too, because the detailed code is
    # approved. NOTES names the message of the person.
    if variable in schema_catalog.CODE_INPUTS and isinstance(construction, Mapping) \
            and construction.get("operation") not in ("isic_broad_group",
                                                      "isco_major_group") \
            and _task_record(root).get("origin") != DERIVE_REFUSED \
            and talk_card(root) is None:
        lines = [BROAD_FALLBACK, *lines]
    if isinstance(construction, Mapping):
        lines += labor_rule_lines(variable) + fixed_rule_lines(variable)
    return lines


def _construction_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                        root: Path, *, result: Mapping[str, Any] | None = None,
                        checker: Mapping[str, Any] | None = None) -> list[str]:
    """The scope line and the construction lines of _variable_logic_lines.

    CHANGED (2026-10-01, B4b item 19): a review finding scope_printed gives
    a flag line under the scope line (_scope_flag_lines), because item 15
    hides the review lines. Owner (decision 5, approved "yes aprpove"): the
    scope holds only the universe that the questionnaire prints."""
    variable = _terminal_text(proposal.get("variable"))
    lines: list[str] = []
    scope = proposal.get("scope")
    applies = scope.get("applies_if") if isinstance(scope, Mapping) else None
    if not (isinstance(applies, Mapping) and applies.get("always") is True):
        lines += _fold("scope: " + _condition_text(applies))
        lines += _scope_flag_lines(screen, checker)
    construction = proposal.get("construction")
    if not isinstance(construction, Mapping):
        return lines + ["no construction (the proposal is unresolved)"]
    # CHANGED (2026-10-27, the card agent marks): the construction line of a
    # construction that the person directed ends with the dim words "set by
    # you" (_set_by_you), with no flag color and no count.
    if schema_catalog.directed(schema_catalog.person_parts(dict(proposal)),
                               "/construction"):
        head = len(lines)
        found = _construction_body(screen, proposal, root, list(lines), construction,
                                   variable, result=result, checker=checker)
        body = found[head:]
        return lines + _set_by_you(screen, body[:1]) + body[1:]
    return _construction_body(screen, proposal, root, lines, construction,
                              variable, result=result, checker=checker)


# CHANGED (2026-10-27, the card agent marks): the dim words of a LOGIC row, a
# route or a construction line that the person directed. They are no flag:
# no flag color and no count. Owner, 2026-10-26: "Don't add a check on what
# I'm saying."
DIRECTED_WORDS = "set by you"


def _set_by_you(screen: plan_page.Screen | None, lines: Sequence[str],
                width: int = LINE_LIMIT - CARD_LABEL - 2) -> list[str]:
    """The lines with the dim words DIRECTED_WORDS at the end of the last line,
    two spaces after it, or on a new line under its text when the line is
    too long. No text is cut."""
    words = screen.c("dim", DIRECTED_WORDS) if screen is not None else DIRECTED_WORDS
    lines = list(lines)
    if not lines:
        return [words]
    last = lines[-1]
    if visible(last) + 2 + len(DIRECTED_WORDS) <= width:
        return [*lines[:-1], last + "  " + words]
    plain = _ESCAPE.sub("", last)
    return [*lines, " " * (len(plain) - len(plain.lstrip())) + words]


def _construction_body(screen: plan_page.Screen, proposal: Mapping[str, Any],
                       root: Path, lines: list[str],
                       construction: Mapping[str, Any], variable: str, *,
                       result: Mapping[str, Any] | None = None,
                       checker: Mapping[str, Any] | None = None) -> list[str]:
    """The construction lines of _construction_lines after the scope lines
    (Added 2026-10-27, the card agent marks: the body of before, moved)."""
    strategy = construction.get("strategy")
    source = construction.get("source_id")
    shown = _terminal_text(source or "unknown")
    # CHANGED (2026-10-01, B2 new constructions): an operation of the closed
    # set gets one line. It comes before the recode table, because
    # pad_two_digit has the strategy recode_or_standardize and no mapping.
    operation = _operation_line(construction, variable)
    if variable in CLASSIFICATION_CARD:
        if operation is None:
            if strategy == "recode_or_standardize":
                rows = sum(len(item.get("source_codes") or [])
                           for item in construction.get("mapping") or []
                           if isinstance(item, Mapping))
                operation = (f"recode {shown} to {variable} ({_rows(rows, 'code')} in "
                             "proposal.json)")
            elif strategy == "direct_copy":
                operation = (f"copy {shown} to {variable} "
                             f"({_words(construction.get('conversion') or 'identity')})")
            elif strategy == "verified_gld_variable_retained":
                operation = (f"keep the supplied column {shown} as {variable} "
                             "(verified GLD variable)")
            else:
                operation = (f"{_STRATEGIES.get(strategy) or _words(strategy) or 'unknown'}"
                             " (the local runtime does not run it)")
        return lines + _classification_lines(screen, proposal, operation, result,
                                             checker)
    if operation is not None and construction.get("operation") == "band_midpoint":
        return lines + _fold(operation) + _band_rows(proposal, root)
    if operation is not None and construction.get("operation") == "household_count":
        # CHANGED (2026-10-04, build D2a): the limit of a count of records.
        # CHANGED (2026-11-04, rotation panel): in a rotation panel, the line
        # names the time part that the count groups by, for example "and the
        # same quarter". Every other survey keeps the line of before.
        times = _household_times(root)
        if times:
            operation = f"{operation} and the same {times}"
        return lines + _fold(operation) + _fold(HOUSEHOLD_ROSTER_LINE)
    if operation is not None and construction.get("operation") == "arithmetic":
        # CHANGED (2026-10-08, the arithmetic operation): the formula line,
        # then the blank rule line, as band_midpoint adds its band rows.
        return lines + _fold(operation) + _fold(blank_rule_line(proposal) or "")
    if operation is not None:
        return lines + _fold(operation)
    if strategy == "direct_copy":
        conversion = _words(construction.get("conversion") or "identity")
        return lines + [f"copy {shown} to {variable} ({conversion})",
                        *_fill_logic_lines(proposal)]
    if strategy == "verified_gld_variable_retained":
        return lines + [f"keep the supplied column {shown} as {variable} "
                        "(verified GLD variable)"]
    if strategy == "fixed_value_or_metadata":
        lines.append(f"every row in scope gets "
                     f"{_gld_value(variable, construction.get('value'))}")
        basis = _terminal_text(construction.get("context_basis")).strip()
        return lines + (_note("basis: " + basis) if basis else [])
    if strategy != "recode_or_standardize":
        words = _STRATEGIES.get(strategy) or _words(strategy) or "unknown"
        return lines + [f"{words} (the local runtime does not run it)"]
    return lines + [f"recode {shown} to {variable}",
                    *_recode_rows(proposal, root, variable, construction,
                                  screen=screen),
                    *_fill_logic_lines(proposal)]


def _observed_codes(root: Path, source: str) -> dict[str, int | None] | None:
    """The rows (``n_obs``) of each observed stored code of one column, by
    stored key, or None when the categorical profile does not list the codes
    of the column (a withheld column, or no profile). A code whose profile
    row has no count gets None. Counts, codes and labels only: no data row
    is read.

    Added (2026-10-02, every category in LOGIC)."""
    for column in _profile_columns(root) or []:
        if str(column.get("variable")) != source:
            continue
        if column.get("status") != "enumerated":
            return None
        counts: dict[str, int | None] = {}
        for value in column.get("values") or []:
            if not isinstance(value, Mapping):
                continue
            key = _stored_key(value.get("raw_value"), column.get("kind"))
            rows = value.get("n_obs")
            rows = rows if isinstance(rows, int) and not isinstance(rows, bool) \
                and rows >= 0 else None
            known = counts.get(key, 0)
            counts[key] = None if rows is None or known is None else known + rows
        return counts or None
    return None


def _recode_rows(proposal: Mapping[str, Any], root: Path, variable: str,
                 construction: Mapping[str, Any], *,
                 screen: plan_page.Screen | None = None) -> list[str]:
    """The rows of the recode table of LOGIC.

    CHANGED (2026-10-02, every category in LOGIC): the table lists every
    observed source code with its rows and its target: a GLD value, "keep
    the source code" or missing. A code that goes to missing has its own
    row. Owner, 2026-10-02: "it should comprehensviely tabulate all the
    categories, even if it sets it to missing, so all the source variable
    categories should be shown and mapped to missing rather than hiding them
    in 'otherwise'. Also, if you have nothing to code to missing, no need to
    show otherwise --> missing". The codes and the rows come from the
    categorical profile, sorted by code. The line "otherwise" shows only when
    it covers observed codes that the table does not list: when the profile
    does not list the codes of the column (a withheld column), as before. A
    declared missing code of the source reads as missing in the executor, so
    its row says missing.

    CHANGED (2026-10-01, B3 short fixes, F1): a recode with
    preserve_nonmissing_source keeps a code that the table does not list.
    CHANGED (2026-10-01, B4b item 14): a code with no dataset label shows
    the label of its code label source and the source.
    CHANGED (2026-10-27, card no cuts): the stored cell and the GLD value
    are whole, and each wraps inside its column (_recode_row). They were
    cut with "...". The stored column is at most as wide as leaves
    TARGET_ROOM columns for the GLD value.
    CHANGED (2026-10-27, the card agent marks): each code of a mapping row
    that the person directed ends with the dim words "set by you"
    (DIRECTED_WORDS), with no flag color and no count."""
    parts = schema_catalog.person_parts(dict(proposal))
    directed_keys: set[str] = set()
    source = construction.get("source_id")
    labels = (_dataset_labels(root) or {}).get(str(source), {})
    kind = _column_kinds(root).get(str(source))
    files = _document_files(root)
    fallback = ("keep the source code"
                if construction.get("unmapped") == "preserve_nonmissing_source"
                else "missing")
    entry = next((item for item in proposal.get("sources") or []
                  if isinstance(item, Mapping) and item.get("id") == source), {})
    declared = {_stored_key(code, kind) for code in entry.get("missing_codes") or []
                if code is not None}

    def stored_cell(key: str) -> str:
        label = labels.get(key)
        found = None if label else source_labels.label_source(
            proposal, str(source), key, kind)
        if label:
            return f'{_terminal_text(key).strip()} "{_terminal_text(label).strip()}"'
        if found is not None:
            return _label_source_row(key, found, files)
        return f"{_terminal_text(key).strip()} (no label)"

    pairs: list[tuple[str, str, str]] = []
    for index, item in enumerate(construction.get("mapping") or []):
        if not isinstance(item, Mapping):
            continue
        marked = schema_catalog.directed(parts, f"/construction/mapping/{index}")
        for code in item.get("source_codes") or []:
            key = _stored_key(code, kind)
            if marked:
                directed_keys.add(key)
            pairs.append((key, stored_cell(key), "missing" if key in declared
                          else _gld_value(variable, item.get("target"))))
    observed = _observed_codes(root, str(source))
    if observed is not None:
        listed = {key for key, _stored, _target in pairs}
        pairs += [(key, stored_cell(key), "missing" if key in declared else fallback)
                  for key in observed if key not in listed]
        pairs.sort(key=lambda pair: _key_order(pair[0]))
    # A count column needs the count of every observed code; a mapped code
    # that nobody has counts 0.
    counted = observed is not None and None not in observed.values()
    # The stored column is as wide as its longest cell, so the GLD value
    # keeps the rest of the line.
    otherwise = observed is None
    digits = max([len(f"{observed.get(key, 0):,}") for key, _stored, _target in pairs]
                 or [1]) if counted else 0
    count_width = digits + 2 if counted else 0
    width = min(max([len("otherwise") if otherwise else 0,
                     *(len(stored) for _key, stored, _target in pairs)]) + 2,
                LINE_LIMIT - CARD_LABEL - 2 - count_width - 4 - TARGET_ROOM)
    room = LINE_LIMIT - CARD_LABEL - 2 - width - count_width - 4
    rows = [_recode_row(stored, width, target, room,
                        f"{observed.get(key, 0):>{digits},}" if counted else None,
                        count_width, screen=screen,
                        directed=key in directed_keys)
            for key, stored, target in pairs]
    if len(rows) > LOGIC_ROW_LIMIT:
        place = "in proposal.json" if observed is None \
            else "in proposal.json and the column profile"
        rows = rows[:LOGIC_ROW_LIMIT] + [
            [f"  ({_rows(len(rows) - LOGIC_ROW_LIMIT, 'more')} {place})"]]
    if otherwise:
        rows.append([f"  {'otherwise':<{width}}-> {fallback}"])
    return [line for row in rows for line in row]


# The least room of the GLD value of a recode row, in columns (Added
# 2026-10-27, card no cuts). A longer stored cell wraps in its column.
TARGET_ROOM = 20


def _recode_row(stored: str, width: int, target: str, room: int,
                count: str | None = None, count_width: int = 0, *,
                screen: plan_page.Screen | None = None,
                directed: bool = False) -> list[str]:
    """One recode row: the stored cell, the count when the table has a
    count column, "->" and the GLD value. The stored cell and the GLD value
    wrap inside their columns, and a wrapped line starts under the first
    letter of its column (Added 2026-10-27, card no cuts). A wrapped
    stored cell starts under its label, after the code (_key_hang).

    CHANGED (2026-10-27, the card agent marks): ``directed`` adds the dim
    words "set by you" after the GLD value (_set_by_you)."""
    cells: list[tuple[Sequence[str], int | None]] = [
        ([""], 2), (_cell(stored, width - 2, _key_hang(stored)), width)]
    if count is not None:
        cells.append(([count], count_width))
    shown = _cell(target, room)
    if directed:
        shown = _set_by_you(screen, shown, room)
    cells += [(["-> "], 3), (shown, None)]
    return _cell_row(cells)


def _names_text(names: Sequence[str]) -> str:
    """"a", "a and b" or "a, b and c". The same join as
    approved_columns.names_text, which this module cannot import."""
    names = list(names)
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def scope_flag_text(columns: Sequence[Any]) -> str:
    """The flag text of a scope that tests a column that no printed filter
    of the cited questions tests (B4b item 19)."""
    names = _names_text([_terminal_text(name) for name in columns])
    return (f"The scope tests {names}, which no printed filter of the cited "
            "questions tests.")


def _scope_flag_lines(screen: plan_page.Screen,
                      checker: Mapping[str, Any] | None) -> list[str]:
    """The flag lines of a review finding scope_printed, folded as the scope
    line folds, or [] (B4b item 19)."""
    report = checker.get("report") if isinstance(checker, Mapping) else None
    finding = next((item for item in (report or {}).get("findings") or []
                    if isinstance(item, Mapping) and item.get("check") == "scope_printed"
                    and item.get("status") == "review"), None)
    metrics = finding.get("metrics") if isinstance(finding, Mapping) else None
    columns = metrics.get("columns") if isinstance(metrics, Mapping) else None
    if not isinstance(columns, list) or not columns:
        return []
    pieces = _fold(scope_flag_text(columns), LINE_LIMIT - CARD_LABEL - 8)
    return [_flagged(screen, "flag", pieces[0]), *("  " + piece for piece in pieces[1:])]


def _band_rows(proposal: Mapping[str, Any], root: Path) -> list[str]:
    """One LOGIC row for each band of a band_midpoint proposal (at most
    LOGIC_ROW_LIMIT): the band code with its label, the bounds and the value.

    Added (2026-10-01, B4b item 17). Owner, 2026-10-01: "Ok if no exact
    amount then lets impute the wage_no_compen using the midpoint, for the
    top band, just use the minimum". The label comes from the dataset label
    or from the code label source, as on a recode row. The open top band
    shows "<lower> and over". The bounds are the printed bands of the
    questionnaire, not respondent values."""
    construction = proposal.get("construction")
    bands = construction.get("bands") if isinstance(construction, Mapping) else None
    if not isinstance(bands, list):
        return []
    source = construction.get("source_id")
    labels = (_dataset_labels(root) or {}).get(str(source), {})
    kind = _column_kinds(root).get(str(source))
    files = _document_files(root)
    rows: list[tuple[str, str, str]] = []
    for band in bands:
        if not isinstance(band, Mapping):
            continue
        cells = []
        for code in band.get("source_codes") or []:
            key = _stored_key(code, kind)
            label = labels.get(key)
            found = None if label else source_labels.label_source(
                proposal, str(source), key, kind)
            if label:
                cells.append(f'{_terminal_text(key).strip()} '
                             f'"{_terminal_text(label).strip()}"')
            elif found is not None:
                cells.append(_label_source_row(key, found, files))
            else:
                cells.append(f"{_terminal_text(key).strip()} (no label)")
        lower, upper = band.get("lower"), band.get("upper")
        bounds = (f"{_number_text(lower)} and over" if upper is None
                  else f"{_number_text(lower)} to {_number_text(upper)}")
        value = (lower if upper is None else (lower + upper) / 2) \
            if _is_number(lower) and (upper is None or _is_number(upper)) else None
        rows.append((", ".join(cells), bounds, _number_text(value)))
    if not rows:
        return []
    span = max(len(bounds) for _, bounds, _ in rows) + 2
    # CHANGED (2026-10-27, card no cuts): the codes and labels are whole,
    # and a long cell wraps inside its column, which leaves TARGET_ROOM
    # columns for the bounds and the value. They were cut with "...".
    width = min(max(len(stored) for stored, _, _ in rows) + 2,
                LINE_LIMIT - CARD_LABEL - 2 - 2 - span - TARGET_ROOM)
    lines = [_cell_row([([""], 2), (_cell(stored, width - 2, _key_hang(stored)), width),
                        ([bounds], span), ([f"-> {value}"], None)])
             for stored, bounds, value in rows]
    if len(lines) > LOGIC_ROW_LIMIT:
        lines = lines[:LOGIC_ROW_LIMIT] + [
            [f"  ({_rows(len(lines) - LOGIC_ROW_LIMIT, 'more')} in proposal.json)"]]
    return [line for row in lines for line in row]


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(value)


def _fill_keys_text(keys: Sequence[Any]) -> str:
    return ", ".join(_terminal_text(key) for key in keys)


def _fill_logic_lines(proposal: Mapping[str, Any]) -> list[str]:
    """CHANGED (2026-09-30, household fill): the LOGIC line of a fill."""
    keys = _fill_keys(proposal)
    if keys is None:
        return []
    return _fold(f"then fill from the household ({_fill_keys_text(keys)}): a "
                 "member with no value takes the household's one value")


def _fill_number_lines(screen: plan_page.Screen,
                       diagnostics: Mapping[str, Any]) -> list[str]:
    """CHANGED (2026-09-30, household fill): the NUMBERS lines of a fill.

    The filled count always shows. A household with two values and a key
    that is unique for every row each give a flagged line."""
    fill = diagnostics.get(_HOUSEHOLD_FILL)
    if not isinstance(fill, Mapping):
        return []
    lines = [f"filled from the household: {_count(fill.get('filled_rows')):,}"]
    households = _count(fill.get("conflict_households"))
    if households:
        blank = _count(fill.get("conflict_blank_rows"))
        lines.append(_flagged(
            screen, "flag",
            f"households with two values: {households:,} ({blank:,} "
            f"{'member' if blank == 1 else 'members'} left blank)"))
    if fill.get("key_unique") is True:
        pieces = _fold(f"the household key ({_fill_keys_text(fill.get('keys') or [])}) "
                       "is unique for every row, so no member was filled",
                       LINE_LIMIT - CARD_LABEL - 8)
        lines.append(_flagged(screen, "flag", pieces[0]))
        lines += ["  " + piece for piece in pieces[1:]]
    return lines


# Added (2026-10-02, build D head rule): the NUMBERS lines and the NOTES line
# of the head rule on the relationharm card. Owner, 2026-10-02: "So there
# should be one household head... Its the spouse thats next as household
# head." NUMBERS gives one count a line. The tied households and the
# households with no relationharm value get a flag when the count is above 0.
_HEAD_LINES = (
    # CHANGED (2026-11-04, rotation panel): in a rotation panel the rule
    # counts each household in each period. CHANGED (2026-11-04, check
    # round 2 of the build): the label names the time parts only in a
    # rotation panel (_head_households_label). The label of every other
    # survey is the label of before.
    ("households", "households (distinct hhid)", False),
    ("no_head_households", "households with no head before the rule", False),
    ("multiple_head_households", "households with two or more heads before", False),
    ("new_heads", "people who became head", False),
    ("heads_to_other", "heads recoded to 5 (other relatives)", False),
    ("tied_households", "tied households (lowest pid chosen)", True),
    ("no_relationship_households", "households with no relationharm value", True),
)
_HEAD_LABEL = 42
# CHANGED (2026-10-03, rank fix): the note names the first rank step. Owner:
# "Yes, women with age is prioritized". The note must fit one card line.
HEAD_RULE_NOTE = ("head rule: no head -> spouse, else rank 1 (known sex+age, male, "
                  "older); extras -> 5")


def _head_number_lines(screen: plan_page.Screen,
                       diagnostics: Mapping[str, Any], *,
                       root: Path | None = None,
                       result: Mapping[str, Any] | None = None) -> list[str]:
    """The head lines, one count a line, or [] for a result with no head
    counts. A tied household and a household with no relationharm value
    give a flagged line when the count is above 0.

    CHANGED (2026-10-03, household list): with the attempt ``root``, one
    more line names household-heads.csv and counts its rows
    (_household_list_line). ``result`` gives the pointer of the file and the
    result summary."""
    held = diagnostics.get(_HOUSEHOLD_HEAD)
    if not isinstance(held, Mapping):
        return []
    lines = []
    for name, label, flagged in _HEAD_LINES:
        if name == "households":
            label = _head_households_label(root)
        count = _count(held.get(name))
        if flagged and count:
            lines.append(_flagged(screen, "flag", f"{label}: {count:,}"))
        else:
            lines.append(f"{label:<{_HEAD_LABEL}}{count:>8,}")
    return lines + _household_list_line(screen, diagnostics, root, result)


def _household_times(root: Path | None) -> str:
    """The time parts that hsize and the head rule add to hhid, for
    example "QuarterNo", or "" (Added 2026-11-04, rotation panel). The
    record reader is rotation_panel.card_time_parts."""
    try:
        from . import rotation_panel  # noqa: PLC0415
    except ImportError:  # Direct script/test execution from Codes/harmonization.
        import rotation_panel  # noqa: PLC0415
    return rotation_panel.names_text(
        [_terminal_text(name) for name in rotation_panel.card_time_parts(root)])


def _head_households_label(root: Path | None) -> str:
    """The label of the first head count (Added 2026-11-04, rotation panel).
    In a rotation panel whose hhid leaves out the time parts, the label
    names them: "households (hhid and QuarterNo)". Every other survey gets
    "households (distinct hhid)"."""
    times = _household_times(root)
    return f"households (hhid and {times})" if times else _HEAD_LINES[0][1]


# CHANGED (2026-10-03, household list): the line of household-heads.csv.
HOUSEHOLD_LIST_WORDS = f"people listed in {HOUSEHOLD_LIST}"
HOUSEHOLD_LIST_MISSING = f"{HOUSEHOLD_LIST} is missing"
HOUSEHOLD_LIST_UNREADABLE = f"{HOUSEHOLD_LIST} cannot be read"
HOUSEHOLD_LIST_DIFFERS = f"{HOUSEHOLD_LIST} does not match the counts above"
HOUSEHOLD_LIST_CHANGED = f"{HOUSEHOLD_LIST} changed after result.json recorded it"


def _household_list_line(screen: plan_page.Screen,
                         diagnostics: Mapping[str, Any],
                         root: Path | None,
                         result: Mapping[str, Any] | None = None) -> list[str]:
    """One line with the name of household-heads.csv and its row count,
    never a value of it.

    Added (2026-10-03, household list). Owner, 2026-10-03: "the household
    id should he stored somewhere but not in the output bec its too long but
    if i pull it up i should be able to see the hhid." The line reads the
    file and compares its counts with the head counts of result.json. A
    missing file of a new result, a file that does not read and a file
    with other counts give a fail line. A result saved before 2026-10-03
    has no file and no summary before the rule, and it gets no line.

    CHANGED (2026-10-03, household list, fixer): with the summary before
    the rule, the rows must also turn it into the result summary exactly
    (_rows_fit_head_before). Then the line compares the SHA-256 of the file
    with the pointer of result.json. A file that changed after result.json
    recorded it gives a fail line, also when its counts still fit, for
    example after an edit of an hhid. A file that does not read or gives
    other counts keeps its own fail line."""
    if root is None:
        return []
    result = result if isinstance(result, Mapping) else {}
    try:
        path = _artifact_path(Path(root), HOUSEHOLD_LIST)
        if not path.is_file():
            return ([_flagged(screen, "fail", HOUSEHOLD_LIST_MISSING)]
                    if _HEAD_BEFORE in diagnostics else [])
        rows = read_household_list(path)
        counts = checker_layer.household_list_counts(rows)
        digest = _sha256(path)
    except (OSError, UnicodeError, ValueError, csv.Error, ProposalReviewError):
        return [_flagged(screen, "fail", HOUSEHOLD_LIST_UNREADABLE)]
    held = diagnostics[_HOUSEHOLD_HEAD]
    before, summary = diagnostics.get(_HEAD_BEFORE), result.get("summary")
    if counts != {name: held.get(name) for name in checker_layer.HOUSEHOLD_LIST_COUNTS} \
            or (isinstance(before, Mapping) and isinstance(summary, Mapping)
                and not _rows_fit_head_before(before, summary, rows)):
        return [_flagged(screen, "fail", HOUSEHOLD_LIST_DIFFERS)]
    pointer = result.get(_HOUSEHOLD_LIST_POINTER)
    if isinstance(pointer, Mapping) and digest != pointer.get("sha256"):
        return [_flagged(screen, "fail", HOUSEHOLD_LIST_CHANGED)]
    return [f"{HOUSEHOLD_LIST_WORDS:<{_HEAD_LABEL}}{len(rows):>8,}"]


# CHANGED (2026-10-01, B2 new constructions): the weight card (spec S5).
_WEIGHT_LABEL = 30
POPULATION_MISSING = ("benchmarks.json has no total population; run the free "
                      "benchmark fetch")


def _benchmarks_module():
    """The benchmark module of Codes/benchmarks, imported when a card needs
    it (B2 plan, section 3.3)."""
    import sys  # noqa: PLC0415

    folder = str(Path(__file__).resolve().parents[1] / "benchmarks")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import benchmarks  # noqa: PLC0415

    return benchmarks


def _population(root: Path | None) -> tuple[float | None, float | None, Any]:
    """(the WDI total population, the WDI population aged 15 and over, their
    year) of the benchmarks.json of the run, or (None, None, None). The file
    is in the Work/harmonization folder that holds the attempt. Reading it
    never touches the network.

    CHANGED (2026-10-01, B4b item 16): and the population aged 15 and over.
    Owner, 2026-10-01: "The benchmark step also fetches the population aged
    15 and over." """
    if root is None:
        return None, None, None
    try:
        folder = Path(root).parents[3]
        if Path(root).parents[2].name != "variables":
            return None, None, None
        bench = _benchmarks_module()
        cache = bench.read_cache(folder / bench.CACHE_NAME)
    except (ImportError, OSError, ValueError, IndexError):
        return None, None, None
    if cache is None:
        return None, None, None
    value = bench.population(cache)
    adults = bench.population_15_plus(cache)
    return ((value if value is not None and value > 0 else None),
            (adults if adults is not None and adults > 0 else None),
            cache.get("year"))


def _population_years(root: Path | None) -> tuple[Any, Any]:
    """(the year of the total population, the year of the population aged 15
    and over) of the benchmarks.json of the run, or (None, None). A cache from
    before the year fallback gives the survey year.

    Added (2026-10-02, benchmarks). Owner addition 2: the weight card names the
    year "when it is not the survey year"."""
    if root is None:
        return None, None
    try:
        folder = Path(root).parents[3]
        if Path(root).parents[2].name != "variables":
            return None, None
        bench = _benchmarks_module()
        cache = bench.read_cache(folder / bench.CACHE_NAME)
    except (ImportError, OSError, ValueError, IndexError):
        return None, None
    return bench.population_year(cache), bench.population_15_year(cache)


def _population_sources(root: Path | None) -> tuple[str | None, str | None]:
    """(the source of the total population, the source of the population
    aged 15 and over) of the benchmarks.json of the run: "WDI", "ILOSTAT (UN
    estimates)" or None for each (Added 2026-10-03, ilopop)."""
    if root is None:
        return None, None
    try:
        folder = Path(root).parents[3]
        if Path(root).parents[2].name != "variables":
            return None, None
        bench = _benchmarks_module()
        cache = bench.read_cache(folder / bench.CACHE_NAME)
    except (ImportError, OSError, ValueError, IndexError):
        return None, None
    return (bench.population_source(cache, bench.TOTAL),
            bench.population_source(cache, bench.AGED_15_PLUS))


def population_year_line(words: str, used: Any, survey_year: Any,
                         source: str | None = None) -> str | None:
    """The line under a population of another year than the survey year, for
    example "population of 2024, the latest WDI year: WDI 2024, 1 year before
    the survey", or None (Added 2026-10-02, benchmarks).

    CHANGED (2026-10-03, ilopop): a population from ILOSTAT always has its
    line, which names the year and the source, for example "population of
    2003, ILOSTAT (UN estimates)". Another year than the survey year adds the
    year note, for example "population of 2001, ILOSTAT (UN estimates):
    ILOSTAT 2001, 2 years before the survey". Owner, 2026-10-03: "Yes. take it
    from ILOSTAT"."""
    bench = _benchmarks_module()
    if source == bench.ILOSTAT_POPULATION:
        note = bench.year_note("ILOSTAT", used, survey_year)
        return f"{words} of {used}, {source}" + (f": {note}" if note else "")
    note = bench.year_note("WDI", used, survey_year)
    if note is None:
        return None
    try:
        before = int(used) < int(survey_year)
    except (TypeError, ValueError):
        return None
    return f"{words} of {used}" + (", the latest WDI year" if before else "") \
        + f": {note}"


# CHANGED (2026-10-01, B4b item 16): the words of each population of the
# weight rule (code_built.TOTAL_POPULATION and POPULATION_15_PLUS).
_POPULATION_WORDS = {"total": "total population",
                     "aged 15 and over": "population aged 15 and over"}


def weight_rule_line(metrics: Mapping[str, Any] | None) -> str | None:
    """The rule line of the weight card, from the metrics of the weight_rule
    finding, or None (no finding, or no population).

    Added (2026-10-01, B4b item 16). Owner, 2026-10-01: "an annual source
    weight gives weight = source and no weight_q; a period weight gives
    weight_q = source and weight = source / k; any other result shows the
    ratios, and the agent reasons." """
    if not isinstance(metrics, Mapping):
        return None
    if metrics.get("operation") == "arithmetic":
        return ("rule: arithmetic adjustment. Review the documented formula, scale, "
                "population universe and time basis; matching population ratios do "
                "not validate the adjustment.")
    verdict = metrics.get("verdict")
    source = _terminal_text(metrics.get("source") or "unknown")
    words = _POPULATION_WORDS.get(str(metrics.get("population")), "population")
    if verdict == "annual":
        return (f"rule: an annual weight. The whole-file sum is within 10% of the "
                f"{words}, so weight = {source} and weight_q stays missing.")
    if verdict == "period":
        period = _terminal_text(metrics.get("period") or "unknown")
        k = _count(metrics.get("periods"))
        return (f"rule: a weight for each {period} period (k = {k}). Each period "
                f"sum is within 10% of the {words}, so weight_q = {source} and "
                f"weight = {source} / {k}.")
    if verdict == "other":
        return ("rule: no sum is within 10% of a population. The agent reasons; "
                "see the ratios.")
    return None


def _weight_sum_lines(screen: plan_page.Screen, summary: Mapping[str, Any],
                      checker: Mapping[str, Any] | None,
                      root: Path | None) -> list[str]:
    """The sum of the weights of the whole file and of each period, each
    with the ratio to the WDI total population (spec S5). Owner: "Yes lets
    add that population" and "Yes agree with the sum for each period".

    CHANGED (2026-10-01, B4b item 16): the line of the population aged 15
    and over follows the total population line when benchmarks.json holds
    it. Each ratio uses the population of the weight rule (the metric
    ``population`` of the weight_rule finding), or the total population when
    the rule names none. The last line is the rule line (weight_rule_line).
    Owner, 2026-10-01: "compare the sums with the population of the weight's
    universe; within 10% is close"."""
    total_population, adults, year = _population(root)
    # CHANGED (2026-10-02, benchmarks): the year of each population. A value
    # of another year than the survey year names its year and the gap.
    total_year, adults_year = _population_years(root)
    # CHANGED (2026-10-03, ilopop): a population from ILOSTAT has no "WDI" in
    # its label, and the line under it names the year and the source. Owner,
    # 2026-10-03: "Yes. take it from ILOSTAT".
    total_source, adults_source = _population_sources(root)

    def prefix(source: str | None) -> str:
        # A WDI population, and one of unknown source, keep the label "WDI".
        return "" if source == _benchmarks_module().ILOSTAT_POPULATION else "WDI "

    rule = _finding_metrics(checker, "weight_rule")
    population = (adults if isinstance(rule, Mapping)
                  and rule.get("population") == "aged 15 and over" and adults
                  else total_population)
    total = float(summary["weight_sum"])

    def number(value: float) -> str:
        # A sum of real weights is in the thousands or more; a small sum keeps
        # two decimals, so it does not round to a wrong whole number.
        return f"{value:,.0f}" if abs(value) >= 1000 else f"{value:,.2f}"

    # CHANGED (2026-10-27, card no cuts): a long label wraps inside its
    # column (_cell), and the number stays on its first line. It was cut
    # with "...".
    def row(label: str, value: float) -> list[str]:
        text = f"{number(value):>16}"
        return _cell_row([(_cell(label, _WEIGHT_LABEL - 1), _WEIGHT_LABEL), (
            [text + (f"   ratio {value / population:.2f}" if population else "")],
            None)])

    lines = row("sum of weights (whole file)", total)
    if total_population:
        shown = total_year if total_year is not None else year
        label = prefix(total_source) + f"total population {shown}"
        lines += _cell_row([(_cell(label, _WEIGHT_LABEL - 1), _WEIGHT_LABEL),
                            ([f"{number(total_population):>16}"], None)])
        note = population_year_line("population", shown, year, total_source)
        if note is not None:
            lines += _fold(note)
    else:
        lines.append(_flagged(screen, "flag", POPULATION_MISSING))
    if adults:
        shown = adults_year if adults_year is not None else year
        label = prefix(adults_source) + f"population aged 15+ {shown}"
        lines += _cell_row([(_cell(label, _WEIGHT_LABEL - 1), _WEIGHT_LABEL),
                            ([f"{number(adults):>16}"], None)])
        note = population_year_line("population aged 15+", shown, year, adults_source)
        if note is not None:
            lines += _fold(note)
    report = checker.get("report") if isinstance(checker, Mapping) else None
    metrics = next((item.get("metrics") for item in (report or {}).get("findings") or []
                    if isinstance(item, Mapping) and item.get("check") == "weight_summary"
                    and isinstance(item.get("metrics"), Mapping)), None)
    periods = (metrics or {}).get("periods")
    if isinstance(periods, Mapping):
        name = _terminal_text(periods.get("period")).strip()
        sums = periods.get("sums")
        if isinstance(sums, list):
            for item in sums:
                if isinstance(item, Mapping) and isinstance(item.get("sum"), (int, float)) \
                        and not isinstance(item.get("sum"), bool):
                    lines += row(f"{name} {_code_key(item.get('code'))}",
                                 float(item["sum"]))
        else:
            lines.append(f"{_count(periods.get('period_count')):,} periods of {name}; "
                         "too many to list")
    line = weight_rule_line(rule)
    if line is not None:
        lines += _fold(line)
    return lines


def _weight_number_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                         summary: Mapping[str, Any], diagnostics: Mapping[str, Any],
                         checker: Mapping[str, Any] | None,
                         root: Path | None) -> list[str]:
    """The NUMBERS block of weight and weight_q: the universe block with the
    positive, zero and below-0 rows and Blank, the flag of a weight below 0,
    and the sums. A blank weight is not an error by itself (CARD-RULES.md
    section 4)."""
    below = _count(summary["below_zero_rows"])
    # CHANGED (2026-11-14, text weight): a weight of 0 or less becomes
    # missing, so the rows "zero" and "below 0 (impossible)" give way to
    # the row "0 or less, set to missing". A text source adds the row "not a
    # number, set to missing" and its flag. Blank holds the other missing
    # weights. A result of before keeps its rows "zero" and "below 0".
    reads = diagnostics.get(_NUMBER_READS) if isinstance(diagnostics, Mapping) else None
    reads = reads if isinstance(reads, list) else []
    not_number = sum(_count(item.get("not_a_number_rows")) for item in reads
                     if isinstance(item, Mapping))
    not_positive = _count(diagnostics.get(_NOT_POSITIVE_ROWS)) \
        if isinstance(diagnostics, Mapping) else 0
    categories = [("positive", summary["positive_rows"])]
    if reads:
        categories.append(("not a number, set to missing", not_number))
    categories.append(("0 or less, set to missing", not_positive))
    if _count(summary["zero_rows"]) or below:
        categories += [("zero", summary["zero_rows"]),
                       ("below 0 (impossible)", summary["below_zero_rows"])]
    lines = _universe_numbers(
        screen, proposal, total=summary["total_rows"], diagnostics=diagnostics,
        categories=categories, other=0,
        missing=_count(summary["missing_rows"]) - not_number - not_positive,
        blank_label="Blank",
        between=_arithmetic_number_lines(screen, proposal, diagnostics))
    if not_number:
        lines.append(_flagged(screen, "flag",
                              f"not a number, set to missing: {_rows(not_number)}"))
    if below:
        # CHANGED (2026-10-02, lighter checks): weight_positive is a review,
        # so the line is a flag (plausibility_mark).
        lines.append(_flagged(screen, plausibility_mark(checker),
                              f"below 0 (impossible): {_rows(below)}"))
    lines += check_flag_lines(screen, proposal, checker, shown=("weight_positive",))
    return lines + _weight_sum_lines(screen, summary, checker, root)


def _compare_block(screen: plan_page.Screen, root: Path, variable: str,
                   proposal: Mapping[str, Any] | None = None) -> None:
    """The COMPARE block: the comparison table of comparison.json, with its
    sources and years. An attempt with no comparison.json has no block.

    Added (2026-10-02, benchmarks). Owner addition 5: "The card shows the
    comparison table with its sources and years."

    CHANGED (2026-11-14, ILO approach): the block ILO comes after COMPARE
    when the second look set the ILO approach aside (ilo_approach.card_lines).
    Owner, 2026-11-13: "Every set aside, call it ILO approach in card, only
    when we decide not to use the ilo approach". """
    import benchmark_tools  # noqa: PLC0415
    import ilo_approach  # noqa: PLC0415 - it imports this module

    lines = benchmark_tools.card_lines(screen, root, variable)
    if lines:
        _block(screen, "COMPARE", lines)
    approach = ilo_approach.card_lines(screen, root, proposal)
    if approach:
        _block(screen, "ILO", approach)


def _compare_stamp(root: Path) -> str | None:
    """The stamp of comparison.json of one attempt (Added 2026-10-03,
    compare)."""
    import benchmark_tools  # noqa: PLC0415

    return benchmark_tools.record_stamp(root)


# CHANGED (2026-10-08, no word triggers): _asks_compare is gone. It sent an
# [s] note with a word of compare or benchmark to ``compare`` in place of
# the retry. Owner, 2026-10-08: "Agree let th emodel judge by meaning not
# word rules. please no word triggers...".


def _number_text(value: Any) -> str:
    """A number on the card: a whole number with separators, else two
    decimals; "-" when it is absent."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        return "-"
    number = float(value)
    if number.is_integer() and abs(number) < 1e15:
        return f"{int(number):,}"
    return f"{number:,.2f}"


def _stats_lines(stats: Mapping[str, Any]) -> list[str]:
    """The mean, median, min, max and SD of the numbers card. Min and max are
    the owner's exception to the data rule ("min and max").

    CHANGED (2026-10-02, one fact a line): one statistic a line, in place of
    one line that joined the five with " · ". Owner, 2026-10-02: "Card
    universe line two lines yes"."""
    words = {"mean": "mean", "median": "median", "min": "min", "max": "max",
             "sd": "SD"}
    return [line for name in _NUMBER_STATS
            for line in _fact(words[name], _number_text(stats.get(name)))]


def _numbers_number_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                          summary: Mapping[str, Any],
                          diagnostics: Mapping[str, Any],
                          checker: Mapping[str, Any] | None = None, *,
                          universe: str | None = None,
                          pending: bool = False) -> list[str]:
    """The NUMBERS block of a number (spec S6): the universe block with one
    row for each value (12 values or fewer, decision E2), or with the band
    rows and the flag rows; then one marked line for each flag with rows;
    then the statistics (owner: "Yes, move the whole number card to B2.").

    CHANGED (2026-10-08, the lstatus universe): ``universe`` gives the words
    of the universe line (_universe_numbers). None keeps the scope words.
    Check round 1: ``pending`` adds the pending line (_universe_numbers).
    """
    values = summary.get("values")
    flags = summary.get("flags") or []
    if values is not None:
        # A value row shows the value as it is stored, with no separator, as
        # a code row does (2024, not 2,024).
        categories = [(_number_text(item["value"]).replace(",", ""), item["rows"])
                      for item in values]
    else:
        categories = [(_terminal_text(item["label"]), item["rows"])
                      for item in summary.get("bands") or []]
        categories += [(f"{_terminal_text(item['label'])} ({item['kind']})", item["rows"])
                       for item in flags]
    # CHANGED (2026-10-08, the arithmetic operation): the count lines of a
    # formula sit under the Blank row, after the household fill lines.
    lines = _universe_numbers(
        screen, proposal, total=summary["total_rows"], diagnostics=diagnostics,
        categories=categories, other=0, missing=summary["missing_rows"],
        blank_label="Blank", between=_fill_number_lines(screen, diagnostics)
        + _arithmetic_number_lines(screen, proposal, diagnostics),
        universe=universe, pending=pending)
    for item in flags:
        # CHANGED (2026-10-02, domain flag): a row outside the GLD domain
        # gets no line here. The type_domain flag line gives its count.
        # CHANGED (2026-10-02, lighter checks): a band flag of kind
        # impossible ("168+", "below 0") is a review of its plausibility
        # check now, so its line is a flag (plausibility_mark). A value that
        # is not a number, or outside every band, keeps the fail mark.
        if _count(item.get("rows")) and item.get("kind") != "outside":
            if item.get("kind") != "impossible":
                mark = "flag"
            elif item.get("label") in ("not a number", "outside the bands"):
                mark = "fail"
            else:
                mark = plausibility_mark(checker)
            lines.append(_flagged(
                screen, mark,
                f"{_terminal_text(item['label'])} ({item['kind']}): "
                f"{_rows(_count(item['rows']))}"))
    stats = summary.get("stats")
    if isinstance(stats, Mapping):
        lines += _stats_lines(stats)
    return lines


# The most pairs that the pair table shows (decision B2-D25, the E2 limit).
PAIR_LIMIT = 12
# The checks whose count a band flag line of NUMBERS shows, so their own
# flag line does not show. Moved (2026-10-05, the number routes) into one
# name, with no change, for the card of a number route variable.
_BAND_CHECKS = ("weekly_hours", "wage_nonnegative", "household_size_positive")


def _pair_lines(screen: plan_page.Screen, variable: str,
                checker: Mapping[str, Any] | None) -> list[str]:
    """The pair table of a lower and upper pair, on the card of the upper
    bound (spec S6: "A lower and upper pair ... shows the survey's own pairs
    with their counts, in one table, with no predefined bands"). More than
    12 distinct pairs are exact values: the card gives their count only."""
    first = schema_catalog.PAIRS.get(variable)
    metrics = _finding_metrics(checker, "paired_interval")
    pairs = metrics.get("pairs") if isinstance(metrics, Mapping) else None
    if first is None or not isinstance(pairs, Mapping):
        return []
    count = _count(pairs.get("pair_count"))
    rows = pairs.get("pairs")
    if not isinstance(rows, list):
        return [f"{count:,} distinct pairs of {first} and {variable} (exact values)"]
    width = _UNIVERSE_WIDTH + 8
    # CHANGED (2026-10-27, card no cuts): the title and a pair wrap inside
    # their column, and the count stays on the first line. They were cut
    # with "...".
    lines = _cell_row([(_cell(f"pairs of {first} and {variable}", width + 1), width + 2),
                       ([f"{'rows':>10}"], None)])
    for item in rows[:PAIR_LIMIT]:
        if not isinstance(item, Mapping):
            continue
        lower = _number_text(item.get("lower")) if item.get("lower") is not None else "blank"
        upper = _number_text(item.get("upper")) if item.get("upper") is not None else "blank"
        lines += _cell_row([([""], 2), (_cell(f"{lower} - {upper}", width - 1), width),
                            ([f"{_count(item.get('rows')):>10,}"], None)])
    return lines


SIZE_CHECK = "household_size_consistency"


def _size_row_flagged(variable: str, checker: Mapping[str, Any] | None) -> bool:
    """True when the hsize table shows the row "two sizes or no size" and the
    check household_size_consistency gives review (Added 2026-10-28, one
    place for each count). The row then has the flag mark, and the card
    shows no flag line of the check."""
    if variable != "hsize":
        return False
    report = checker.get("report") if isinstance(checker, Mapping) else None
    finding = next((item for item in (report if isinstance(report, Mapping) else {})
                    .get("findings") or []
                    if isinstance(item, Mapping) and item.get("check") == SIZE_CHECK),
                   None)
    if not isinstance(finding, Mapping) or finding.get("status") != "review" \
            or not isinstance(finding.get("metrics"), Mapping):
        return False
    metrics = finding["metrics"]
    sizes = metrics.get("sizes")
    return _count(metrics.get("affected_households")) > 0 \
        and isinstance(sizes, Mapping) and isinstance(sizes.get("bands"), list) \
        and _count(sizes.get("other_households")) > 0


def _household_size_lines(variable: str,
                          checker: Mapping[str, Any] | None,
                          screen: plan_page.Screen | None = None) -> list[str]:
    """The households by size on the hsize card, with the bands of
    CARD-RULES.md section 4 (1, 2, 3, 4, 5, 6, 7-9, 10+): the households and
    their people in each band, then the households in all. Counts only.

    Added (2026-10-04, build D2a). The counts come from the metric ``sizes``
    of the check household_size_consistency.

    CHANGED (2026-10-28, one place for each count): the row "two sizes or no
    size" has the flag mark when the check gives review (_size_row_flagged),
    and the card shows no flag line "two or more sizes in one household".
    The row counts more than the flag: the households with two sizes, with
    no size and with a size outside the bands. So the row stays."""
    if variable != "hsize":
        return []
    metrics = _finding_metrics(checker, SIZE_CHECK)
    sizes = metrics.get("sizes") if isinstance(metrics, Mapping) else None
    if not isinstance(sizes, Mapping) or not isinstance(sizes.get("bands"), list):
        return []
    width = _UNIVERSE_WIDTH
    lines = ["", f"{'households by size':<{width}}{'households':>12}{'people':>10}"]
    for item in sizes["bands"]:
        if not isinstance(item, Mapping):
            continue
        # CHANGED (2026-10-27, card no cuts): a long band wraps inside its
        # column. It was cut with "...".
        lines += _cell_row([([""], 2), (_cell(item.get("band"), width - 3), width - 2),
                            ([f"{_count(item.get('households')):>12,}"
                              f"{_count(item.get('people')):>10,}"], None)])
    other = _count(sizes.get("other_households"))
    if other and screen is not None and _size_row_flagged(variable, checker):
        # The mark takes the place of the indent of 2, so the counts stay in
        # their column (the plain mark "flag " takes 3 more columns).
        lead = len(screen.marks["flag"]) + 1
        lines.append(_flagged(screen, "flag", f"{'two sizes or no size':<{width - lead}}")
                     + f"{other:>12,}")
    elif other:
        lines.append(f"  {'two sizes or no size':<{width - 2}}{other:>12,}")
    lines.append(f"  {'households':<{width - 2}}"
                 f"{_count(sizes.get('households')):>12,}")
    return lines


def _wage_unit_lines(checker: Mapping[str, Any] | None,
                     variable: str = "unitwage") -> list[str]:
    """The statistics of wage_no_compen for each pay period, on the unitwage
    card (CARD-RULES.md section 4: "the summary statistics, per pay period
    in unitwage"). The pay period is approved only on this card (B1 D6).

    CHANGED (2026-11-12, section 10): ``variable`` names the unit of the
    card, so the card of unitwage_2 shows "wage_no_compen_2 by unitwage_2".
    The card of unitwage keeps its bytes."""
    amount = schema_catalog.PAIRS.get(variable, "wage_no_compen")
    metrics = _finding_metrics(checker, "wage_unit_pair")
    units = metrics.get("wage_by_unit") if isinstance(metrics, Mapping) else None
    if not isinstance(units, list) or not units:
        return []
    # CHANGED (2026-10-27, card no cuts): a long label wraps inside its
    # column, and a statistic column is as wide as its longest number (at
    # least 9 columns). The label and the numbers were cut with "...".
    items = [item for item in units if isinstance(item, Mapping)]
    numbers = [[_number_text(item.get(name)) for name in _NUMBER_STATS]
               for item in items]
    widths = [max([9, *(len(row[index]) + 1 for row in numbers)])
              for index in range(len(_NUMBER_STATS))]
    lines = [f"{f'{amount} by {variable}':<26}{'rows':>8}"
             + "".join(f"{word:>{width}}" for word, width in zip(
                 ("mean", "median", "min", "max", "SD"), widths))]
    for item, row in zip(items, numbers):
        label = _gld_value(variable, item.get("code"))
        lines += _cell_row([([""], 2), (_cell(label, 23), 24), (
            [f"{_count(item.get('rows')):>8,}"
             + "".join(f"{text:>{width}}" for text, width in zip(row, widths))], None)])
    return lines


def _broad_comparison_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                            checker: Mapping[str, Any] | None) -> list[str]:
    """One line for a derived industrycat10 or occup: the comparison with
    the broad column through the model's map (spec S7: "the card should show
    that"). Counts and names only."""
    construction = proposal.get("construction")
    if not isinstance(construction, Mapping) or construction.get("operation") \
            not in ("isic_broad_group", "isco_major_group"):
        return []
    lines = []
    report = checker.get("report") if isinstance(checker, Mapping) else None
    for finding in (report or {}).get("findings") or []:
        metrics = finding.get("metrics") if isinstance(finding, Mapping) else None
        if finding.get("check") != "provided_comparison" \
                or not isinstance(metrics, Mapping) or "compared_rows" not in metrics:
            continue
        both = _count(metrics.get("both_missing_rows"))
        disagree = _count(metrics.get("disagreements"))
        blank = _count(metrics.get("missing_state_disagreements"))
        agree = max(_count(metrics.get("compared_rows")) - disagree - both, 0)
        other = max(disagree - blank, 0)
        text = (f"compared with {_terminal_text(metrics.get('source'))} (the model's "
                f"map): {agree:,} agree, {other:,} give another group, "
                f"{_count(metrics.get('unaligned_rows')):,} not in the map")
        if blank:
            text += f", {blank:,} blank in one of the two"
        pieces = _fold(text, LINE_LIMIT - CARD_LABEL - 8)
        if other or blank or _count(metrics.get("unaligned_rows")):
            lines.append(_flagged(screen, "flag", pieces[0]))
            lines += ["  " + piece for piece in pieces[1:]]
        else:
            lines += _fold(text)
    return lines


def _variable_number_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                           result: Mapping[str, Any], *,
                           checker: Mapping[str, Any] | None = None,
                           root: Path | None = None) -> list[str]:
    """The NUMBERS block of a variable other than lstatus, in its form.

    CHANGED (2026-10-01, B2 new constructions): the weights form gets the
    weight block; ``checker`` gives its period sums and ``root`` locates
    benchmarks.json.

    CHANGED (2026-10-08, the lstatus universe, check round 1): the universe
    of a variable with the template line "lstatus != k" names the group, as
    on the route card (lstatus_universe), for a recode, a copy or an
    operation too. The people asked are the people of the group. Without
    the approved lstatus, the pending line follows the universe line.
    Owner, 2026-10-08: "the universe for potential_lf and nlfreason should
    be the out of labor force"."""
    variable = _terminal_text(proposal.get("variable"))
    summary = result["summary"]
    diagnostics = result.get("diagnostics")
    diagnostics = diagnostics if isinstance(diagnostics, Mapping) else {}
    total = summary["total_rows"]
    form = summary.get("form")
    if form == "weights":
        return _weight_number_lines(screen, proposal, summary, diagnostics,
                                    checker, root)
    status, group, shown = lstatus_universe(proposal, result, stata=True)
    universe = group if status == "applied" else None
    pending = status == "pending"
    # CHANGED (2026-10-01, B2 new constructions, stage 3): the numbers card
    # (spec S6), with the pair table on the card of an upper bound.
    if form == "numbers":
        lines = _numbers_number_lines(screen, shown, summary, diagnostics, checker,
                                      universe=universe, pending=pending)
        lines += domain_flag_lines(screen, proposal, checker)
        # CHANGED (2026-10-02, lighter checks): the flag lines of the checks
        # whose count no band line shows.
        # CHANGED (2026-10-04, build D2a): the band flag "0 or below" of
        # hsize shows the count of household_size_positive.
        # CHANGED (2026-10-28, one place for each count): the flagged row of
        # the households by size holds the count of household_size_consistency.
        lines += check_flag_lines(
            screen, proposal, checker,
            shown=(*(_BAND_CHECKS if summary.get("flags") else ()),
                   *((SIZE_CHECK,) if _size_row_flagged(variable, checker) else ())))
        for name, label in _DIAGNOSTIC_FLAGS:
            count = _count(diagnostics.get(name))
            if count:
                lines.append(_flagged(screen, "flag", f"{label}: {_rows(count)}"))
        # CHANGED (2026-10-04, build D2a): the households by size of hsize.
        return (lines + _pair_lines(screen, variable, checker)
                + _household_size_lines(variable, checker, screen))
    # CHANGED (2026-09-30, universe rule): the block of CARD-RULES section 1
    # replaces the rows-checked line and the rows, and "not asked" replaces
    # the line of the people outside the scope. "Blank" is a row inside the
    # universe. The household fill lines sit before the line.
    head: list[str] = []
    other = directed = 0
    before = None
    # CHANGED (2026-11-04, benchmark weights): a card of codes gets the
    # column "weighted" (_universe_numbers). Another form keeps its rows.
    weighted: Mapping[str, Any] | None = None
    codes: list[Any] = []
    if form == "counts" and isinstance(summary.get("values"), list):
        # CHANGED (2026-10-02, short text table): a short text result
        # (at most 12 values of at most 30 characters) gets one row for
        # each value, as a categorical variable does. Owner, 2026-10-02:
        # "For wave it should tabulate it not do this".
        categories = [(_terminal_text(item["value"]), item["rows"])
                      for item in summary["values"]]
        missing = summary["missing_rows"]
    elif form == "counts":
        head = [f"{'distinct values':<{_UNIVERSE_WIDTH}}"
                f"{summary['distinct_values']:>10,}"]
        missing = summary["missing_rows"]
        categories = [("with a value", total - missing)]
    elif form == "codes":
        categories = [(f"{_scalar_text(item['code'])} "
                       f"{_terminal_text(item['label']).strip()}", item["rows"])
                      for item in summary["distribution"]
                      if item["code"] is not None]
        missing = sum(item["rows"] for item in summary["distribution"]
                      if item["code"] is None)
        other = _count(summary["unexpected_rows"])
        codes = [item["code"] for item in summary["distribution"]
                 if item["code"] is not None]
        weighted = weighted_numbers(variable, result)
        # CHANGED (2026-10-03, household list): the codes before the head
        # rule give the "before" column. Owner, 2026-10-03: "I thinks its
        # better to present it like that before the code and after the
        # code". _read_variable_result checked the summary.
        was = diagnostics.get(_HEAD_BEFORE)
        if isinstance(was, Mapping):
            before = ([item["rows"] for item in was["distribution"]
                       if item["code"] is not None],
                      _count(was["unexpected_rows"]),
                      sum(item["rows"] for item in was["distribution"]
                          if item["code"] is None))
        # CHANGED (2026-10-27, the card agent marks): the values outside the
        # codes that a directed part made get their own row with no flag,
        # and the flag line below counts only the other values. A table
        # with the "before" column keeps one row (_universe_numbers).
        if before is None:
            directed = directed_other_rows(proposal, summary, checker)
            other -= directed
    else:
        categories = [(_terminal_text(item["value"]), item["rows"])
                      for item in summary["distribution"]]
        missing = summary["missing_rows"]
    lines = _universe_numbers(
        screen, shown, total=total, diagnostics=diagnostics,
        categories=categories, other=other, missing=missing,
        blank_label="Blank", between=(_fill_number_lines(screen, diagnostics)
                                      + _arithmetic_number_lines(
                                          screen, proposal, diagnostics)),
        head=head, before=before, universe=universe, pending=pending,
        directed=directed, weighted=weighted, codes=codes)
    lines = _head_number_lines(screen, diagnostics, root=root,
                               result=result) + lines
    if form == "codes" and other:
        lines.append(_flagged(screen, unexpected_mark(checker),
                              f"Unexpected {variable} values: "
                              f"{_rows(other)}"))
    # CHANGED (2026-10-02, domain flag): the codes form has its line above.
    lines += domain_flag_lines(screen, proposal, checker,
                               skip=("codes_rows",) if form == "codes" else ())
    lines += check_flag_lines(screen, proposal, checker)
    for name, label in _DIAGNOSTIC_FLAGS:
        count = _count(diagnostics.get(name))
        if count:
            lines.append(_flagged(screen, "flag", f"{label}: {_rows(count)}"))
    # CHANGED (2026-10-01, B2 new constructions, stage 3): the pair table of an
    # upper bound with a counts form, the wage statistics of each pay period
    # on the unitwage card, and the comparison of a derived broad variable.
    return (lines + _pair_lines(screen, variable, checker)
            + (_wage_unit_lines(checker, variable)
               if schema_catalog.primary_of(variable) == "unitwage" else [])
            + _broad_comparison_lines(screen, proposal, checker))


# CHANGED (2026-10-02, domain flag): one flag line for each kind of value
# outside the GLD domain, with its count and no value. Owner, 2026-10-02:
# "This is over engineered. It should just show me the numbers rather than
# deny the coding proposal."
_DOMAIN_WORDS = (("range_rows", "outside the GLD range"),
                 ("codes_rows", "outside the GLD codes"),
                 ("whole_rows", "not a whole number"),
                 ("format_rows", "outside the GLD format"))


def _range_words(bounds: Any) -> str:
    """"(0 to 200)", "(0 or more)" or "(12 or less)"; "" with no bound."""
    if not isinstance(bounds, Mapping):
        return ""
    low, high = bounds.get("min"), bounds.get("max")
    low_ok, high_ok = _finite(low), _finite(high)
    if low_ok and high_ok:
        return f" ({_number_text(low)} to {_number_text(high)})"
    if low_ok:
        return f" ({_number_text(low)} or more)"
    return f" ({_number_text(high)} or less)" if high_ok else ""


# CHANGED (2026-10-02, lighter checks): the words of the flag line of each
# plausibility check (specialized_checks.PLAUSIBILITY_CHECKS). The check is a
# review with its count now, never a fail. Owner, 2026-10-02: "It should
# just show me the numbers rather than deny the coding proposal."
_PLAUSIBILITY_WORDS = {
    "household_size_positive": "household size below 1",
    "interval_nonnegative": "below 0",
    "weekly_hours": "below 0 or 168 hours or more",
    "wage_nonnegative": "below 0",
    "weight_positive": "below 0",
    "annual_hours_nonnegative": "below 0",
    "job_count": "below 0",
    "job_count_integer": "not a whole number",
    "job_count_documented_maximum": "above the documented maximum",
}


def plausibility_mark(checker: Mapping[str, Any] | None) -> str:
    """"fail" when a plausibility check of the record failed (a record from
    before 2026-10-02), else "flag"."""
    report = checker.get("report") if isinstance(checker, Mapping) else None
    for finding in (report if isinstance(report, Mapping) else {}).get(
            "findings") or []:
        if isinstance(finding, Mapping) and finding.get("check") in _PLAUSIBILITY_WORDS \
                and finding.get("status") == "fail":
            return "fail"
    return "flag"


def check_flag_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                     checker: Mapping[str, Any] | None, *,
                     shown: Sequence[str] = ()) -> list[str]:
    """The flag lines of the review findings that the lighter checks made
    from fails, with their counts and never a value.

    Added (2026-10-02, lighter checks). A value outside the universe gives
    "12 people outside the universe have a value". A plausibility check gives
    its words and count, for example "household size below 1: 2 people".
    ``shown`` names the checks whose count another line of the card shows,
    for example the band flag "168+ (impossible)" of whours.

    CHANGED (2026-10-09, the lstatus group): a review of one of the three
    universe checks gives "2 people outside employment have a value
    (lstatus is not 1 or is blank)", wrapped at words.

    CHANGED (2026-10-27, check audit): a review of a content check that
    gave fail before gives its words and count (content_review_text), for
    example "no head, or more than one head: 3 households". The review of
    classification_inventory names the columns, and the review of a weight
    construction that differs from the weight rule names the construction
    of the rule. The card hid these reviews before."""
    report = checker.get("report") if isinstance(checker, Mapping) else None
    lines: list[str] = []
    for finding in (report if isinstance(report, Mapping) else {}).get(
            "findings") or []:
        if not isinstance(finding, Mapping) or finding.get("status") != "review":
            continue
        metrics = finding.get("metrics")
        count = _count(metrics.get("affected_rows")) if isinstance(metrics, Mapping) else 0
        check = finding.get("check")
        if check in shown:
            continue
        text = content_review_text(finding, proposal)
        if text is not None:
            lines += flag_fold(screen, "flag", text, LINE_LIMIT - CARD_LABEL - 8)
            continue
        if not count:
            continue
        if check == "universe":
            lines.append(_flagged(screen, "flag",
                                  f"{_people(count, proposal)} outside the universe "
                                  f"{'has' if count == 1 else 'have'} a value"))
        elif check in checker_layer.LSTATUS_GROUP_CODES:
            # CHANGED (2026-10-09, the lstatus group): the three universe
            # checks are review lines with their counts, never a fail.
            code = checker_layer.LSTATUS_GROUP_CODES[check]
            lines += flag_fold(screen, "flag", (
                f"{_people(count, proposal)} {GROUP_OUTSIDE_WORDS[code]} "
                f"{'has' if count == 1 else 'have'} a value (lstatus is not {code} "
                "or is blank)"), LINE_LIMIT - CARD_LABEL - 8)
        elif check in _PLAUSIBILITY_WORDS:
            lines.append(_flagged(screen, "flag", f"{_PLAUSIBILITY_WORDS[check]}: "
                                                  f"{_people(count, proposal)}"))
        elif check == UNMAPPED_STORED:
            # CHANGED (2026-10-27, the card agent marks): the stored codes
            # that a code map does not list. The checker message holds the
            # count, the column and the question id, never a value. The card
            # did not show it, but the talk got it.
            lines += flag_fold(screen, "flag",
                               _terminal_text(finding.get("message")).strip(),
                               LINE_LIMIT - CARD_LABEL - 8)
    return lines


# CHANGED (2026-10-27, check audit): the words of the flag line of each
# content check that gave fail and refused [a], with the metric of its count.
# Each check gives review now, and [a] stays open. Owner, 2026-10-17:
# "checks flag, never block". original_industry_zero gave review since the
# first round of the audit, but the card did not show it. A line gives the
# count and names, never a value. {source} is the source column of the
# finding, and {documented} is the documented value of a survey constant.
_CONTENT_REVIEW_WORDS = {
    "geography_code_coverage": (
        "affected_rows", "a stored code of {source} that the recode does not map"),
    "blank_part": ("affected_rows", "a code that needs a blank answer"),
    "labor_age_universe": (
        "affected_rows", "a labor status below minlaborage or with a blank age"),
    "employment_priority": (
        "affected_rows", "confirmed work, but the status is not employed"),
    "unknown_labor_routes": (
        "affected_rows", "unemployed or outside the labor force, but a route "
        "of work or of job search is unknown"),
    "household_identifiers": ("affected_rows", "a blank household or period id"),
    "hhid_household": (
        "affected_rows", "two hhid values in one household, or one hhid in "
        "two households"),
    "identifier_blank": ("affected_rows", "a blank identifier"),
    "pid_unique": ("affected_rows", "a pid that repeats"),
    # CHANGED (2026-11-04, rotation panel): the flag of the wave card.
    "wave_panel_key": ("affected_rows", "pid and wave that repeat in a rotation panel"),
    "person_key": ("affected_rows", "a person key that is incomplete or repeats"),
    "metadata_value": ("affected_rows", "differs from the documented value {documented}"),
    "original_industry_zero": (
        "affected_rows", "a zero code that the result loses or changes"),
    "household_heads": ("affected_households", "no head, or more than one head"),
    "household_size_consistency": (
        "affected_households", "two or more sizes in one household"),
}
INVENTORY_CHECK = "classification_inventory"
WEIGHT_RULE_CHECK = "weight_rule"
# CHANGED (2026-10-27, check audit): the review of the key check that uses
# the row key of the payload, because prep gave no confirmed key.
PERSON_KEY_BASIS = "person_key_basis"
PERSON_KEY_BASIS_WORDS = ("prep gave no confirmed key, so the key check uses "
                          "the row key of the payload: ")


def content_review_text(finding: Mapping[str, Any],
                        proposal: Mapping[str, Any]) -> str | None:
    """The text of the flag line of one review finding of a content check
    (_CONTENT_REVIEW_WORDS, classification_inventory and a weight_rule with
    the metric ``differs``), or None for another finding or a count of 0.

    Added (2026-10-27, check audit). For example "a blank identifier: 2
    people", "no head, or more than one head: 3 households", "the
    candidates leave out columns of the find: ind2, ind3" and "the
    construction differs from the weight rule: wgt is an annual weight:
    weight is a copy of wgt"."""
    if not isinstance(finding, Mapping) or finding.get("status") != "review":
        return None
    metrics = finding.get("metrics")
    metrics = metrics if isinstance(metrics, Mapping) else {}
    check = finding.get("check")
    if check == INVENTORY_CHECK:
        names = [_terminal_text(name).strip() for name
                 in metrics.get("missing_candidates") or [] if isinstance(name, str)]
        names = [name for name in names if name]
        return ("the candidates leave out columns of the find: " + ", ".join(names)
                if names else None)
    if check == WEIGHT_RULE_CHECK:
        if metrics.get("differs") is not True:
            return None
        message = _terminal_text(finding.get("message")).strip().rstrip(".")
        return "the construction differs from the weight rule: " + message
    if check == PERSON_KEY_BASIS:
        # CHANGED (2026-10-27, check audit): the key check with the row key
        # of the payload, when prep gave no confirmed key.
        names = [_terminal_text(name).strip() for name
                 in metrics.get("key_columns") or [] if isinstance(name, str)]
        return PERSON_KEY_BASIS_WORDS + ", ".join(name for name in names if name)
    if check not in _CONTENT_REVIEW_WORDS:
        return None
    metric, words = _CONTENT_REVIEW_WORDS[check]
    count = _count(metrics.get(metric))
    if not count:
        return None
    words = words.format(
        source=_terminal_text(metrics.get("source") or "the source column").strip(),
        documented=_scalar_text(metrics.get("documented")))
    if metric == "affected_households":
        return f"{words}: {count:,} household{'' if count == 1 else 's'}"
    return f"{words}: {_people(count, proposal)}"


# CHANGED (2026-10-27, the card agent marks): the review findings that the
# card shows by their check name (check_flag_lines, domain_flag_lines, the
# NUMBERS, LOGIC and NOTES lines). card_findings gives the talk only the
# findings that the card shows. A finding with fail or blocked always shows
# (blocking_lines).
UNMAPPED_STORED = "unmapped_stored_codes"
# CHANGED (2026-10-27, check audit): the content checks of
# _CONTENT_REVIEW_WORDS and classification_inventory, because the card shows
# their review lines now (content_review_text).
CARD_REVIEW_CHECKS = frozenset({
    "universe", "type_domain", "provided_comparison", "eligible_coverage",
    "labor_route_coverage", "classification_matches", "weight_rule",
    "paired_interval", "household_size_consistency", "wage_unit_pair",
    "route_reach", "labor_rule", "scope_printed", "limitations",
    "unmapped_codes", UNMAPPED_STORED, INVENTORY_CHECK, PERSON_KEY_BASIS,
    *_CONTENT_REVIEW_WORDS,
})


def card_findings(checker: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    """The findings that the card shows, in the order of the report: each
    finding with fail or blocked, and each review finding of a check that
    the card shows (CARD_REVIEW_CHECKS, the plausibility checks and the
    checks of an lstatus group). A pass finding is no flag, so it is none.
    Added (2026-10-27, the card agent marks)."""
    report = checker.get("report") if isinstance(checker, Mapping) else None
    shown = CARD_REVIEW_CHECKS | set(_PLAUSIBILITY_WORDS) \
        | set(checker_layer.LSTATUS_GROUP_CODES)
    return [finding for finding in (report if isinstance(report, Mapping) else {}).get(
                "findings") or []
            if isinstance(finding, Mapping) and finding.get("status") != "pass"
            and (finding.get("status") in BLOCKING_STATUSES
                 or finding.get("check") in shown)]


def domain_flag_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                      checker: Mapping[str, Any] | None, *,
                      skip: Sequence[str] = ()) -> list[str]:
    """The flag lines of the values outside the GLD domain, from the
    metrics of type_domain, for example "outside the GLD range (0 to 200):
    1 person". A line gives the count and the range, never a value."""
    metrics = _finding_metrics(checker, "type_domain") or {}
    lines = []
    for name, words in _DOMAIN_WORDS:
        count = _count(metrics.get(name))
        if count and name not in skip:
            shown = words + (_range_words(metrics.get("range"))
                             if name == "range_rows" else "")
            lines.append(_flagged(screen, "flag",
                                  f"{shown}: {_people(count, proposal)}"))
    return lines


def directed_other_rows(proposal: Mapping[str, Any], summary: Mapping[str, Any],
                        checker: Mapping[str, Any] | None) -> int:
    """The rows of a codes summary outside the GLD codes that a part directed
    by the person made, or 0.

    Added (2026-10-27, the card agent marks): type_domain counts its domain
    rows only on the rows that no directed part made, and it counts every
    type fault (checker_layer._type_domain). For a variable with codes, the
    codes of the contract are the codes of the summary, so the unexpected
    rows of the summary minus the affected rows of type_domain are the rows
    that a directed part made. The card shows them in their own row with no
    flag, and the flag line counts only the other rows. A proposal with no
    directed part, or a checker record with no type_domain finding, gives 0,
    so the card shows the rows as before. Owner, 2026-10-26: "Don't add a
    check on what I'm saying." """
    if not schema_catalog.person_parts(dict(proposal)):
        return 0
    metrics = _finding_metrics(checker, "type_domain")
    if metrics is None or not _summary_count(metrics.get("affected_rows")):
        return 0
    return max(_count(summary.get("unexpected_rows"))
               - _count(metrics.get("affected_rows")), 0)


def unexpected_mark(checker: Mapping[str, Any] | None) -> str:
    """"flag" when type_domain gives review (the values outside the codes
    can be stored), else "fail" as before."""
    report = checker.get("report") if isinstance(checker, Mapping) else None
    for finding in (report if isinstance(report, Mapping) else {}).get(
            "findings") or []:
        if isinstance(finding, Mapping) and finding.get("check") == "type_domain":
            return "flag" if finding.get("status") == "review" else "fail"
    return "fail"


# CHANGED (2026-10-02, card cuts): the words of a code-built card in WHAT.
COMPUTED_BY_CODE = "computed by code"


def proposal_lines(proposal: Mapping[str, Any], *, by_code: bool = False) -> list[str]:
    """The proposal line of WHAT: "proposal: partial" or "proposal:
    unknown", and "computed by code" for a result that code built.

    CHANGED (2026-10-02, card cuts): a proposed result has no "proposal:
    proposed" line, because almost every card is proposed. A partial result
    keeps its line, because on a partial card it is the only partial signal
    (option C6 of the screens brainstorm). Owner, 2026-10-02: "Yes to the
    four options in screen report"."""
    status = _words(proposal.get("status")) or "unknown"
    if status == "proposed":
        return [COMPUTED_BY_CODE] if by_code else []
    return [f"proposal: {status}" + (f", {COMPUTED_BY_CODE}" if by_code else "")]


def _verdict(screen: plan_page.Screen, checker: Mapping[str, Any], *,
             blocking: Sequence[str] | None = None) -> None:
    """The verdict under the rule, then its check lines.

    CHANGED (2026-10-01, B4b item 15): a review result reads like a pass
    (decision B4b-D1), because the card no longer shows the findings. Owner,
    2026-10-01: "Can we also remove the checker in the output? we dont need
    that". A fail or blocked result gives one check line for each failed or
    blocked check: the lines of ``blocking``, or of ``blocking_lines`` when
    ``blocking`` is None."""
    verdict = str(checker["status"])
    if verdict in {"pass", "review"}:
        screen.mark("done", "Ready for your decision", whole=True)
        return
    screen.mark("fail", "Approval is unavailable for this result", whole=True)
    for line in (blocking_lines(screen, checker) if blocking is None
                 else blocking):
        screen.line(line)


# ---------------------------------------------------------------------------
# the route card of a category variable (2026-10-04)
# ---------------------------------------------------------------------------
#
# CHANGED (2026-10-04, routes for every category variable): a category
# variable other than lstatus with routes gets the blocks of the lstatus
# card: WHAT, SOURCE, UNIVERSE, LOGIC (the questionnaire table, the data
# table and the codes used), MAP when a stored code needs attention,
# NUMBERS (the categories, the people whom no route fits, the route table
# and its flags) and NOTES ("routes: 8 from 3 questions"). Owner,
# 2026-10-04, after the mockup of routes/MOCKUP.md: "ok that looks good".
# The codes, the labels, the type and the missing rule are the variable's
# own. Names, labels, codes and counts only, never a respondent value.

# The words of a person with no value in LOGIC ("otherwise") and the short
# word of the NUMBERS row ("No level (no route fits)").
ROUTE_NOUNS = {
    "urban": ("area type", "type"),
    "male": ("sex", "value"),
    "relationharm": ("relationship", "relationship"),
    "marital": ("marital status", "status"),
    "school": ("attendance status", "status"),
    "literacy": ("literacy status", "status"),
    "educat7": ("education level", "level"),
    "potential_lf": ("potential labor force status", "status"),
    "underemployment": ("underemployment status", "status"),
    "nlfreason": ("reason", "reason"),
    "empstat": ("employment status", "status"),
    "ocusec": ("sector", "sector"),
    "contract": ("contract status", "status"),
    "industrycat10": ("industry group", "group"),
    "occup": ("occupation group", "group"),
    "unitwage": ("wage unit", "unit"),
    # CHANGED (2026-10-05, the number routes): the three number route
    # variables.
    "firmsize_l": ("firm size", "size"),
    "firmsize_u": ("firm size", "size"),
    "wage_no_compen": ("wage amount", "amount"),
}
# CHANGED (2026-11-12, section 10): a second-job variable takes the words of
# its primary counterpart.
ROUTE_NOUNS.update({second: ROUTE_NOUNS[primary]
                    for second, primary in schema_catalog.SECOND_JOB.items()
                    if primary in ROUTE_NOUNS})
# The two columns of the data table: the data condition, then the GLD map.
_ROUTE_DATA_WIDTHS = (29, 20)
# The questionnaire table of the mockup: the chain, then the conclusion.
# "E1 = Yes -> E2 = Yes -> E3 = Upper secondary" has 44 characters.
_ROUTE_CHAIN_WIDTHS = (46, 27)
ROUTE_REACH = "route_reach"
_MAP_AGREES = "Every stored label agrees with the questionnaire."


def _contract_label(variable: str, value: Any) -> str | None:
    """The contract label of one GLD code, or None."""
    for item in _knowledge(variable).get("value_labels") or []:
        if isinstance(item, Mapping) and not isinstance(value, bool) \
                and checker_layer.equal(item.get("value"), value):
            text = _terminal_text(item.get("label")).strip()
            return text or None
    return None


def _route_result_words(variable: str, route: Any, value: Any) -> str:
    """The words of one route: its label, else the contract label of its
    code, else the code."""
    label = route.get("label") if isinstance(route, Mapping) else None
    text = _terminal_text(label).strip() if isinstance(label, str) else ""
    if text:
        return text
    if value is None:
        return "no " + ROUTE_NOUNS.get(variable, ("value", "value"))[0]
    return _contract_label(variable, value) or f"code {_scalar_text(value)}"


def number_route_words(route: Any, *, detail: bool = True) -> str:
    """The words of one route of a number route variable: its label, then
    the number or the column that it gives, for example "10 to 19 workers
    (10)" or "exact count (value of f2)". With no label, only the number or
    "value of f2". ``detail`` False gives the label alone when there is one
    (the route table).

    Added (2026-10-05, the number routes). Owner, 2026-10-05: "we should dadd
    that fo rall variables taht allow multi_question_construction"."""
    assign = route.get("assign") if isinstance(route, Mapping) else None
    assign = assign if isinstance(assign, Mapping) else {}
    column = assign.get("source_id")
    # CHANGED (2026-10-07, the later list, item g): a route that gives a
    # blank (the open top band of firmsize_u) says "blank", not "null".
    tail = (f"value of {_terminal_text(column).strip()}" if isinstance(column, str)
            else "blank" if assign.get("value") is None
            else _scalar_text(assign.get("value")))
    label = route.get("label") if isinstance(route, Mapping) else None
    text = _terminal_text(label).strip() if isinstance(label, str) else ""
    if not text:
        return tail
    return f"{text} ({tail})" if detail else text


def _route_questions(proposal: Mapping[str, Any]) -> list[str]:
    """The printed numbers of the questions that the routes name, in the
    order of first use in the questionnaire logic (else the data logic)."""
    questions = {item.get("id"): item for item in proposal.get("questions") or []
                 if isinstance(item, Mapping)}
    construction = proposal.get("construction")
    found: list[str] = []
    for route in (construction.get("routes") or []
                  if isinstance(construction, Mapping) else []):
        if not isinstance(route, Mapping):
            continue
        for key in checker_layer.route_question_ids(
                route.get("questionnaire_when", route.get("when"))):
            number = _terminal_text((questions.get(key) or {}).get("printed_id")
                                    or key).strip()
            if number not in found:
                found.append(number)
    return found


def _code_pieces_lines(pieces: Sequence[str], room: int) -> list[str]:
    """The pieces "1 = Yes" of one column, joined with ", " on lines of at
    most ``room`` characters. A line breaks between two pieces, never inside
    "5 = University". A piece longer than a whole line starts a new line and
    wraps at its words.

    Added (2026-10-08, card no cuts). Before, textwrap cut a piece longer
    than the line in the middle of a word."""
    lines: list[str] = []
    current = ""
    for index, piece in enumerate(pieces):
        piece += "," if index < len(pieces) - 1 else ""
        if current and len(current) + 1 + len(piece) <= room:
            current += " " + piece
            continue
        if current:
            lines.append(current)
        folded = [piece] if len(piece) <= room else textwrap.wrap(piece, room)
        lines += folded[:-1]
        current = folded[-1]
    return lines + [current] if current else lines or [""]


def _compact_codes_lines(proposal: Mapping[str, Any],
                         used: Sequence[tuple[str, Any]],
                         root: Path | None) -> list[str]:
    """The codes used, one line for each source variable as the mockup
    shows: "e1   1 = Yes, 2 = No". The labels come from the dataset, then
    from the questionnaire answer of the code map. At most
    CODES_USED_LIMIT codes of a column; a longer list ends with "and N
    more codes". A withheld column names its reason.

    CHANGED (2026-10-08, card no cuts): the form stays horizontal, but no
    code, label or column name is cut with "...". A column shows up to 50
    codes (it was 12), the line wraps between two codes, and one blank line
    separates two columns. A column name longer than 20 characters has its
    own line, and its codes start on the next line. Owner, 2026-10-08: "i
    like it that way like horizontal because that saves space... but we
    don't like trunctation.... dont put ..." and "lets show all the codes
    per variable and maybe we should add whites space. so up the limit is
    up to 50 codes"."""
    profile = {str(column.get("variable")): column for column in
               (_profile_columns(root) if root is not None else None) or []}
    kinds = {name: column.get("kind") for name, column in profile.items()}
    questions = {item.get("id"): item for item in proposal.get("questions") or []
                 if isinstance(item, Mapping)}
    answers: dict[tuple[str, str], str | None] = {}
    for binding in proposal.get("bindings") or []:
        if not isinstance(binding, Mapping):
            continue
        question = questions.get(binding.get("question_id"), {})
        for link in binding.get("code_map") or []:
            if isinstance(link, Mapping):
                source = _terminal_text(link.get("source_id"))
                for code in link.get("stored_codes") or []:
                    answers.setdefault((source, _stored_key(code, kinds.get(source))),
                                       _option_label(question, link.get("question_code")))
    groups: dict[str, dict[str, Any]] = {}
    for name, code in used:
        held = groups.setdefault(name, {})
        if code is not _COMPARED:
            held[_stored_key(code, kinds.get(name))] = code
    if not groups:
        return []
    names = {name: _terminal_text(name).strip() for name in groups}
    width = min(max(len(shown) for shown in names.values()),
                _CODES_NAME_WIDTH) + 3
    lines = ["codes used"]
    for index, (name, held) in enumerate(groups.items()):
        lines += [""] if index else []
        column = profile.get(name)
        labels: dict[str, str] = {}
        if column is not None and column.get("status") == "withheld":
            reason = column.get("withheld_reason")
            words = _WITHHELD_WORDS.get(reason) or _words(reason) or "withheld"
            pieces = [f"codes not listed ({words})"]
        else:
            if column is not None:
                values = [value for value in column.get("values") or []
                          if isinstance(value, Mapping)]
                held = {_stored_key(value.get("raw_value"), column.get("kind")):
                        value.get("raw_value") for value in values} or held
                labels = {_stored_key(value.get("raw_value"), column.get("kind")):
                          _terminal_text(value.get("effective_value_label")).strip()
                          for value in values}
            order = sorted(held, key=_key_order)
            pieces = []
            for key in order[:CODES_USED_LIMIT]:
                label = labels.get(key) or answers.get((name, key)) or "no label"
                pieces.append(f"{_terminal_text(key).strip()} = {label}")
            if len(order) > CODES_USED_LIMIT:
                pieces.append(f"and {_more_codes(len(order) - CODES_USED_LIMIT)}")
            if not pieces:
                pieces = ["values not listed (used in a comparison such as >= or <)"]
        folded = _code_pieces_lines(pieces, LINE_LIMIT - CARD_LABEL - 4 - width)
        shown = names[name]
        if len(shown) > _CODES_NAME_WIDTH:
            lines.append(shown)
            lines += [" " * width + piece for piece in folded]
            continue
        lines.append(f"{shown:<{width}}{folded[0]}")
        lines += [" " * width + piece for piece in folded[1:]]
    return lines


# CHANGED (2026-10-04, routes build, addition D): the title of the
# questionnaire table of a chain from the data, the title of a chain with
# printed steps and data steps, and the flag that asks the person to check
# the chain. Owner, 2026-10-04: "if no questionnaire, then it should imply
# the route based on the missing, or near missing responses".
DATA_CHAIN_TITLE = "chain inferred from the data (no questionnaire)"
MIXED_CHAIN_TITLE = "chain: printed steps and data steps"
_DATA_CHAIN_WIDTHS = (50, 27)


def _chain_steps(proposal: Mapping[str, Any]) -> list[tuple[int, str, bool]]:
    """The steps of each route chain: (route, question id, from the data).
    A step is each question of the chain after the first
    (route_chain.chain_steps). A route with the chain source
    "questionnaire" has printed steps only."""
    construction = proposal.get("construction")
    routes = construction.get("routes") if isinstance(construction, Mapping) else None
    found: list[tuple[int, str, bool]] = []
    for number, route in enumerate(routes or [], start=1):
        if not isinstance(route, Mapping):
            continue
        data = {step.get("question") for step in route.get("data_steps") or []
                if isinstance(step, Mapping)} \
            if route.get("chain_source") == route_chain.DATA else set()
        found += [(number, key, key in data) for key in route_chain.chain_steps(route)]
    return found


def chain_title(proposal: Mapping[str, Any]) -> str:
    """The title of the questionnaire table: "questionnaire" when no step
    comes from the data; DATA_CHAIN_TITLE when every step comes from the
    data; else MIXED_CHAIN_TITLE."""
    steps = _chain_steps(proposal)
    if not any(data for _route, _key, data in steps):
        return "questionnaire"
    if all(data for _route, _key, data in steps):
        return DATA_CHAIN_TITLE
    return MIXED_CHAIN_TITLE


def _codes_words(column: str, codes: Sequence[Any]) -> str:
    shown = ", ".join(_scalar_text(code) for code in codes)
    return f"{column} = {shown}" if len(codes) == 1 else f"{column} in ({shown})"


def chain_step_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                     result: Mapping[str, Any] | None) -> list[str]:
    """The steps of a chain from the data, under the questionnaire table:
    each data step with its source, the counts that code computed, the
    people who answered anyway and the reason; the printed steps of a mixed
    chain; then the flag that asks the person to check the chain. [] when no
    route has the chain source data."""
    routes = route_chain.data_routes(proposal)
    if not routes or chain_title(proposal) == "questionnaire":
        return []
    diagnostics = result.get("diagnostics") if isinstance(result, Mapping) else None
    counts = diagnostics.get(_CHAIN_STEPS) if isinstance(diagnostics, Mapping) else None
    counted = {(item.get("route"), item.get("step")): item for item in counts or []
               if isinstance(item, Mapping)}
    questions = {item.get("id"): item for item in proposal.get("questions") or []
                 if isinstance(item, Mapping)}

    def number(key: Any) -> str:
        return _terminal_text((questions.get(key) or {}).get("printed_id") or key).strip()

    def column(key: Any) -> str:
        return route_chain._bound_column(proposal, key) or number(key)

    room = LINE_LIMIT - CARD_LABEL - 4
    # CHANGED (2026-10-27, check audit): a step above the answered-anyway
    # limit was a refusal of the fill. The card flags it now, and a step that
    # only routes of the person give has the same line with no flag mark.
    # Owner, 2026-10-26: "Don't add a check on what I'm saying."
    marked = schema_catalog.person_parts(dict(proposal))
    lines = ["steps of the chain"]
    shown: dict[tuple, list[int]] = {}
    held: dict[tuple, tuple[Mapping[str, Any], Mapping[str, Any] | None]] = {}
    for route_number, route in routes:
        for index, step in enumerate(route.get("data_steps") or [], start=1):
            if not isinstance(step, Mapping):
                continue
            key = (step.get("question"), step.get("given"),
                   tuple(_scalar_text(code) for code in step.get("asked_if") or []),
                   step.get("no_skip") is True)
            shown.setdefault(key, []).append(route_number)
            held.setdefault(key, (step, counted.get((route_number, index))))
    data_count = 0
    for key, numbers in shown.items():
        step, record = held[key]
        data_count += 1
        on = ", ".join(str(item) for item in numbers)
        where = f"route{'' if len(numbers) == 1 else 's'} {on}"
        directed = bool(marked) and all(schema_catalog.directed(
            marked, f"/construction/routes/{route - 1}") for route in numbers)
        if step.get("no_skip") is True:
            head = (f"{number(step.get('question'))} is asked whatever "
                    f"{number(step.get('given'))} (no skip; from the data; {where})")
        elif not step.get("asked_if"):
            # CHANGED (2026-10-27, check audit): a step with no asked_if and
            # no no_skip was refused. Its count names every answer outside.
            head = (f"{number(step.get('question'))}: the step names no answer "
                    f"of {number(step.get('given'))} (from the data; {where})")
        else:
            head = (f"{number(step.get('question'))} is asked if "
                    + _codes_words(column(step.get("given")), step.get("asked_if") or [])
                    + f" (from the data; {where})")
        lines += _fold(head, room)
        if isinstance(record, Mapping) and record.get("status") != "no_column":
            parts = []
            for answer in record.get("answers") or []:
                code = answer.get("answer")
                name = "blank" if code is None else \
                    f"{column(step.get('given'))} = {_scalar_text(code)}"
                parts.append(f"{name}: {_count(answer.get('answered')):,} of "
                             f"{_count(answer.get('rows')):,} answered "
                             f"({float(answer.get('percent') or 0.0):.1f}%)")
            other = record.get("other_answers")
            if isinstance(other, Mapping):
                parts.append(f"other codes: {_count(other.get('answered')):,} of "
                             f"{_count(other.get('rows')):,} answered")
            # A line breaks between two answers, never inside one. The
            # parts hold counts, codes and names that are terminal safe.
            # CHANGED (2026-11-04, card spacing): the answers are prose, so
            # they wrap at PROSE_WIDTH, as the lines of _fold above. It was
            # room - 2 (82). Owner, 2026-11-04: "Need more white space in
            # that card. Its all packed text."
            lines += ["  " + piece.replace("\x00", " ") for piece in textwrap.wrap(
                "; ".join(_terminal_text(part).replace(" ", "\x00")
                          for part in parts), min(room - 2, PROSE_WIDTH)) or [""]]
            outside = _count(record.get("outside_rows"))
            anyway = _count(record.get("answered_anyway"))
            share = round(100.0 * anyway / outside, 1) if outside else 0.0
            if record.get("status") == "above" and directed:
                lines += ["  " + piece for piece in _fold(
                    f"answered anyway: {anyway:,} of the {outside:,} people outside "
                    f"the condition ({share:.1f}%)", room - 2)]
            elif record.get("status") == "above":
                text = (f"{anyway:,} of the {outside:,} people outside the condition "
                        f"answered ({share:.1f}%), above "
                        f"{route_chain.ANSWERED_ANYWAY_LIMIT:g}%")
                pieces = _fold(text, room - 6)
                lines.append("  " + _flagged(screen, "flag", pieces[0]))
                lines += ["    " + piece for piece in pieces[1:]]
            elif record.get("status") == "skip":
                lines += ["  " + piece for piece in _fold(
                    f"answered anyway: {anyway:,} of the {outside:,} people outside "
                    f"the condition ({share:.1f}%)", room - 2)]
        elif isinstance(record, Mapping):
            lines.append("  " + _flagged(screen, "flag",
                                         "no column of a question is in the data"))
        reason = _terminal_text(step.get("reason")).strip()
        if reason:
            lines += ["  " + piece for piece in _fold("reason: " + reason, room - 2)]
    printed: dict[str, list[int]] = {}
    for route_number, key, data in _chain_steps(proposal):
        if not data:
            printed.setdefault(key, [])
            if route_number not in printed[key]:
                printed[key].append(route_number)
    for key, numbers in printed.items():
        question = questions.get(key) or {}
        routing = _terminal_text(question.get("routing")).strip()
        page = question.get("page")
        where = (f"printed, page {page}" if isinstance(page, int)
                 and not isinstance(page, bool) else "printed")
        on = ", ".join(str(item) for item in numbers)
        text = (f"{number(key)}: {routing or 'a printed filter'} ({where}; "
                f"route{'' if len(numbers) == 1 else 's'} {on})")
        lines += _fold(text, room)
    text = (f"Check the chain before you approve: {data_count} "
            f"step{'' if data_count == 1 else 's'} come{'s' if data_count == 1 else ''} "
            "from the data, not from a printed filter.")
    pieces = _fold(text, room - 4)
    lines.append(_flagged(screen, "flag", pieces[0]))
    lines += ["  " + piece for piece in pieces[1:]]
    return lines


def classification_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                         result: Mapping[str, Any] | None) -> list[str]:
    """The WHAT lines of the classification (addition C): "built from 3
    questions (E1, E2, E3)" for a "several questions" variable, and the flag
    of a copy or a recode of it: "the find named 3 questions (E1, E2, E3);
    the proposal uses 1". [] for "one question" or with no classification.
    Owner, 2026-10-04: "it should first classify if this is a
    multi-varianle of multi-qeuestion resopnse"."""
    diagnostics = result.get("diagnostics") if isinstance(result, Mapping) else None
    held = diagnostics.get(CLASSIFICATION) if isinstance(diagnostics, Mapping) else None
    if not isinstance(held, Mapping):
        return []
    room = LINE_LIMIT - CARD_LABEL - 4
    lines: list[str] = []
    text = route_chain.built_from(held)
    if text:
        if held.get("by") == "person":
            text += ", as you asked in the conversation"
        lines += _fold(text, room)
    flag = route_chain.uses_flag(held, proposal)
    if flag:
        pieces = _fold(flag, room - 4)
        lines.append(_flagged(screen, "flag", pieces[0]))
        lines += ["  " + piece for piece in pieces[1:]]
    return lines


def route_logic_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                      root: Path | None = None,
                      result: Mapping[str, Any] | None = None) -> list[str]:
    """LOGIC of the route card: the questionnaire table, the data table and
    the codes used, as the mockup shows.

    CHANGED (2026-10-04, routes build, addition D): a chain from the data
    gets its title and, under the table, its steps with the counts of
    ``result`` and the flag to check the chain."""
    variable = str(proposal.get("variable"))
    construction = proposal.get("construction") or {}
    noun = ROUTE_NOUNS.get(variable, ("value", "value"))[0]
    # CHANGED (2026-10-05, the number routes): a route of a number route
    # variable concludes with its number or its column (number_route_words),
    # and the GLD map names the column that gives the value.
    gives_number = variable in schema_catalog.NUMBER_ROUTE_VARIABLES

    def conclude(route: Any, value: Any) -> str:
        if gives_number:
            return number_route_words(route)
        words = _route_result_words(variable, route, value)
        return words if value is None else f"{words} ({_scalar_text(value)})"

    title = chain_title(proposal)
    lines = _question_lines(screen, construction, proposal, wording=False,
                            conclude=conclude, otherwise="no " + noun,
                            heading=title)
    steps = chain_step_lines(screen, proposal, result)
    if steps:
        lines += [""] + steps
    codes, columns = _stata_codes(proposal)
    used: list[tuple[str, Any]] = []

    # CHANGED (2026-10-26, screen layout): the data part has the layout of
    # the questionnaire part: the GLD value first, in bold, then one bullet
    # for each "|" alternative of the condition. It was a table with the
    # column "GLD map" ("educat7 == 7").
    def gld(value: Any) -> str:
        return f"{variable} = {'.' if value is None else _scalar_text(value)}"

    lines += ["", "data"]
    # CHANGED (2026-10-27, the card agent marks): a route that the person
    # directed ends with the dim words "set by you".
    parts = schema_catalog.person_parts(dict(proposal))
    for number, route in enumerate(construction.get("routes") or [], start=1):
        if not isinstance(route, Mapping):
            continue
        assignment = route.get("assign")
        assignment = assignment if isinstance(assignment, Mapping) else {}
        target = gld(assignment.get("value"))
        if isinstance(assignment.get("source_id"), str):
            target = f"{variable} = {_terminal_text(assignment['source_id']).strip()}"
        lines += _data_route(screen, str(number), target, _data_alternatives(
            route.get("when"), codes, columns, used),
            directed=schema_catalog.directed(parts, f"/construction/routes/{number - 1}"))
    lines += ["", _route_head(screen, "otherwise", gld(None))]
    legend = _compact_codes_lines(proposal, used, root)
    return lines + ([""] + legend if legend else [])


def _miss_words(proposal: Mapping[str, Any], pattern: Mapping[str, Any],
                count: int = 2) -> str:
    """One pattern of the people whom no route fits in words: "said Yes to
    E1 but have no answer to E3". ``count`` 1 gives "has"."""
    questions = {item.get("id"): item for item in proposal.get("questions") or []
                 if isinstance(item, Mapping)}

    def number(key: Any) -> str:
        question = questions.get(key)
        return _terminal_text((question or {}).get("printed_id") or key).strip()

    said: list[str] = []
    held: list[str] = []
    for key, value in pattern.get("answers") or []:
        question = questions.get(key)
        if question is None or value == "answered":
            held.append(number(key))
            continue
        label = _option_label(question, value) or _scalar_text(value)
        said.append(f"{label} to {number(key)}")
    parts: list[str] = []
    if said:
        parts.append("said " + (" and ".join(said) if len(said) < 3
                                else ", ".join(said[:-1]) + " and " + said[-1]))
    have = "has" if count == 1 else "have"
    if held:
        parts.append(f"{have} a value in " + ", ".join(held))
    blank = pattern.get("blank")
    if blank is None:
        tail = "no route fits"
        return (" and ".join(parts) + ", but " + tail) if parts else tail
    missing = (f"{have} no answer to {number(blank)}" if blank in questions
               else f"{have} no value in {_terminal_text(blank)}")
    return (" and ".join(parts) + " but " + missing) if parts else missing


def _reach_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                 checker: Mapping[str, Any] | None) -> list[str]:
    """The flag of each route that the questionnaire chain cannot reach,
    from the review finding route_reach."""
    metrics = _finding_metrics(checker, ROUTE_REACH) or {}
    questions = {item.get("id"): item for item in proposal.get("questions") or []
                 if isinstance(item, Mapping)}
    lines: list[str] = []
    for item in metrics.get("unreachable") or []:
        if not isinstance(item, Mapping):
            continue
        key = item.get("question")
        shown = _terminal_text((questions.get(key) or {}).get("printed_id") or key).strip()
        why = (f"{shown} is not asked after the answers before it"
               if item.get("reason") == "not_asked"
               else f"it needs two different answers to {shown}")
        text = f"route {_count(item.get('route'))} cannot be reached: {why}"
        pieces = _fold(text, LINE_LIMIT - CARD_LABEL - 8)
        lines.append(_flagged(screen, "flag", pieces[0]))
        lines += ["  " + piece for piece in pieces[1:]]
    return lines


# CHANGED (2026-10-04, the rule check of potential_lf and nlfreason): the
# flags of the review finding labor_rule (specialized_checks), counts only.
# The check of build D2a found that no code check enforced the order of the
# nlfreason routes or the exclusive-or of potential_lf. The finding is a
# flag, never a fail. Owner, 2026-10-02: "It should just show me the numbers
# rather than deny the coding proposal".
LABOR_RULE_CHECK = "labor_rule"
# The kinds of an nlfreason that comes from the wrong question, in the order
# of specialized_checks.ORDER_KINDS, and their words on the card.
_ORDER_WORDS = (
    ("availability_reason", "they gave a reason for no availability"),
    ("not_available", "they could not start work"),
    ("no_availability_answer", "they have no availability answer"),
    ("looked", "they looked for work"),
    ("no_search_answer", "they have no job-search answer"),
)
# The words of a role that code cannot check, when question_roles of
# nlfreason names no such question (null).
_UNCHECKED_WORDS = {"availability": ("could start work", "availability question"),
                    "search": ("did not look for work", "search question")}


def _rule_code(value: Any) -> str:
    return "blank" if value is None else _scalar_text(value)


def rule_check_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                     checker: Mapping[str, Any] | None) -> list[str]:
    """The flags of the rule check of potential_lf or nlfreason on the route
    card: the people whose code differs from the owner's rule (potential_lf)
    or comes from the wrong question (nlfreason), with one count for each
    kind, and the flag that code cannot check the rule or a part of it. []
    when the check passed or did not run.

    Added (2026-10-04, the rule check of potential_lf and nlfreason)."""
    metrics = _finding_metrics(checker, LABOR_RULE_CHECK)
    if not isinstance(metrics, Mapping):
        return []
    variable = str(proposal.get("variable"))
    room = LINE_LIMIT - CARD_LABEL - 8
    lines: list[str] = []

    def flag(text: str) -> None:
        pieces = _fold(text, room)
        lines.append(_flagged(screen, "flag", pieces[0]))
        lines.extend("  " + piece for piece in pieces[1:])

    def detail(text: str) -> None:
        lines.extend("    " + piece for piece in _fold(text, room - 2))

    roles = metrics.get("roles")
    if roles == "missing":
        flag("code cannot check the rule: the routes name no question roles "
             "(question_roles)")
        return lines
    if roles == "unbound":
        named = ", ".join(_terminal_text(item).strip()
                          for item in metrics.get("unbound") or []
                          if isinstance(item, str))
        flag(f"code cannot check the rule: question_roles names {named}, which "
             "has no matched binding")
        return lines
    count = _count(metrics.get("affected_rows"))
    # CHANGED (2026-10-07, the later list, item i): underemployment as
    # potential_lf, with lstatus 1.
    if variable in ("potential_lf", "underemployment"):
        if count:
            people = _count(metrics.get("people"))
            status = 1 if variable == "underemployment" else 3
            flag(f"rule check: {count:,} of {_people(people, proposal)} with "
                 f"lstatus {status} {'has' if count == 1 else 'have'} a code that "
                 "differs from the rule")
            for item in metrics.get("differences") or []:
                rows = _count(item.get("rows")) if isinstance(item, Mapping) else 0
                if rows:
                    detail(f"{variable} {_rule_code(item.get('proposed'))} where the "
                           f"rule gives {_rule_code(item.get('rule'))}: "
                           f"{_people(rows, proposal)}")
        return lines
    if count:
        flag(f"rule check: {_people(count, proposal)} "
             f"{'gets' if count == 1 else 'get'} the reason for no job search "
             "against the rule")
        kinds = metrics.get("wrong_question")
        kinds = kinds if isinstance(kinds, Mapping) else {}
        for key, words in _ORDER_WORDS:
            rows = _count(kinds.get(key))
            if rows:
                detail(f"{words}: {_people(rows, proposal)}")
    unchecked = [name for name in metrics.get("unchecked") or []
                 if name in _UNCHECKED_WORDS]
    if unchecked:
        who = " and ".join(_UNCHECKED_WORDS[name][0] for name in unchecked)
        what = " and no ".join(_UNCHECKED_WORDS[name][1] for name in unchecked)
        flag(f"code cannot check who {who}: question_roles names no {what}")
    return lines


def _miss_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                diagnostics: Mapping[str, Any]) -> list[str]:
    """One flag for each of the largest groups of people whom no route fits,
    then one line for the others.

    Moved (2026-10-05, the number routes) out of route_number_lines, with no
    change, so the card of a number route variable uses it too."""
    lines: list[str] = []
    misses = diagnostics.get(_ROUTE_MISSES)
    misses = misses if isinstance(misses, Mapping) else {}
    for pattern in misses.get("patterns") or []:
        if not isinstance(pattern, Mapping) or not _count(pattern.get("rows")):
            continue
        rows = _count(pattern["rows"])
        text = f"{_people(rows, proposal)} {_miss_words(proposal, pattern, rows)}"
        pieces = _fold(text, LINE_LIMIT - CARD_LABEL - 8)
        lines.append(_flagged(screen, "flag", pieces[0]))
        lines += ["  " + piece for piece in pieces[1:]]
    if _count(misses.get("other_rows")):
        lines.append(f"  {_people(_count(misses['other_rows']), proposal)} more fit "
                     "no route in other ways")
    return lines


# CHANGED (2026-10-08, the lstatus universe): the line of a route card whose
# variable has the template line "lstatus != k" when the run had no
# approved lstatus.
UNIVERSE_PENDING = "universe pending: lstatus not approved yet"


def lstatus_universe(proposal: Mapping[str, Any], result: Mapping[str, Any] | None,
                     *, stata: bool = False,
                     ) -> tuple[str, str, Mapping[str, Any]]:
    """The universe of a card whose variable has the template line "lstatus
    != k" (group_rule): (status, words, the proposal to show).

    Added (2026-10-08, the lstatus universe). Owner, 2026-10-08: "the
    universe for potential_lf and nlfreason should be the out of labor
    force". The status is "applied" when the result holds the template
    universe: the words name the group with the lstatus label of the card
    and the code, for example "outside the labor force (lstatus = 3)" or
    "employed (lstatus = 1)", and then the words of a narrower scope. The
    proposal to show has the group and the scope as its scope, so the row
    of the people outside the universe of the route table names the group.
    The status is "pending" when the run had no approved lstatus. Else the
    status is "" (no such line, or a result saved before 2026-10-08), and
    the card keeps its lines. The proposal itself does not change.

    CHANGED (2026-10-08, check round 1): of the card of any construction,
    not only of the route card. The owner's request names no form of card.
    ``stata`` gives the words of a narrower scope in the Stata-like words of
    the card with no routes (_universe_words)."""
    rule = group_rule(str(proposal.get("variable")))
    if rule is None or not isinstance(result, Mapping):
        return "", "", proposal
    diagnostics = result.get("diagnostics")
    diagnostics = diagnostics if isinstance(diagnostics, Mapping) else {}
    if not isinstance(diagnostics.get(_TEMPLATE_UNIVERSE), Mapping):
        pins = result.get(APPROVED_INPUTS)
        cleared = [item.get("rule") for item in diagnostics.get(_TEMPLATE_CLEARED) or []
                   if isinstance(item, Mapping)]
        old = (isinstance(pins, Mapping) and "lstatus" in pins) or list(rule) in cleared
        return ("" if old else "pending"), "", proposal
    code = rule[2]
    label = _LABELS.get(code)
    words = f"{label.lower()} (lstatus = {code})" if label else f"lstatus = {code}"
    test = {"input": {"gld_variable": "lstatus"}, "operator": "eq", "value": code}
    scope = proposal.get("scope")
    scope = scope if isinstance(scope, Mapping) else {}
    condition = scope.get("applies_if", {"always": True})
    if not isinstance(condition, Mapping) or condition.get("always") is True \
            or condition == test:
        rest: list[Any] = []
    elif isinstance(condition.get("all"), list) and test in condition["all"]:
        rest = [item for item in condition["all"] if item != test]
    else:
        rest = [condition]
    if rest:
        narrower = rest[0] if len(rest) == 1 else {"all": rest}
        words += " and " + (_universe_words({**proposal, "scope": {
            **scope, "applies_if": narrower}}) if stata
            else _condition_text(narrower))
    shown = {**proposal, "scope": {**scope, "applies_if": (
        {"all": [test, *rest]} if rest else test)}}
    return "applied", words, shown


def number_route_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                       result: Mapping[str, Any],
                       checker: Mapping[str, Any] | None = None) -> list[str]:
    """NUMBERS of the route card of a number route variable: the numbers
    block of a number (the values, or the bands of CARD-RULES.md section 4
    with the statistics), the route table, the flags of the route card, and
    the pair table on the card of firmsize_u.

    Added (2026-10-05, the number routes). Owner, 2026-10-05: "we should dadd
    that fo rall variables taht allow multi_question_construction". A value
    outside the domain (for example a wage below 0) is a flag with its
    count, never a fail.

    CHANGED (2026-10-08, the lstatus universe): the universe of a variable
    with the template line "lstatus != 1" names the group
    (lstatus_universe)."""
    variable = str(proposal.get("variable"))
    summary = result["summary"]
    diagnostics = result.get("diagnostics")
    diagnostics = diagnostics if isinstance(diagnostics, Mapping) else {}
    status, words, shown = lstatus_universe(proposal, result)
    lines = _numbers_number_lines(screen, shown, summary, diagnostics, checker,
                                  universe=words if status == "applied" else None)
    lines += _route_table(shown, diagnostics, describe=lambda route, _value:
                          number_route_words(route, detail=False))
    lines += _miss_lines(screen, proposal, diagnostics)
    lines += _reach_lines(screen, proposal, checker)
    lines += domain_flag_lines(screen, proposal, checker)
    lines += check_flag_lines(
        screen, proposal, checker,
        shown=_BAND_CHECKS if summary.get("flags") else ())
    for name, label in _DIAGNOSTIC_FLAGS:
        count = _count(diagnostics.get(name))
        if count:
            lines.append(_flagged(screen, "flag", f"{label}: {_rows(count)}"))
    return lines + _pair_lines(screen, variable, checker)


def route_number_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                       result: Mapping[str, Any],
                       checker: Mapping[str, Any] | None = None, *,
                       root: Path | str | None = None) -> list[str]:
    """NUMBERS of the route card: the universe block with the category rows
    and the people whom no route fits, the route table, then the flags.

    CHANGED (2026-10-05, the number routes): a number result (the numbers
    form) gets number_route_lines.

    CHANGED (2026-10-08, the lstatus universe): the universe of a variable
    with the template line "lstatus != k" names the group, for example
    "outside the labor force (lstatus = 3)" (lstatus_universe). The people
    asked are the people of the group, and the people outside it count with
    "not asked" and in the row of the route table of the people outside the
    universe. Owner, 2026-10-08: "the universe for potential_lf and
    nlfreason should be the out of labor force".

    CHANGED (2026-11-21, weighted route counts): ``root`` is the attempt
    folder. With the approved weight of its run, the card gets the column
    "weighted count" in NUMBERS and in the route table (route_weights).
    None, or a number result, keeps the card of before."""
    variable = str(proposal.get("variable"))
    summary = result["summary"]
    if summary.get("form") == "numbers":
        return number_route_lines(screen, proposal, result, checker)
    diagnostics = result.get("diagnostics")
    diagnostics = diagnostics if isinstance(diagnostics, Mapping) else {}
    categories = [(f"{_scalar_text(item['code'])} "
                   f"{_terminal_text(item['label']).strip()}", item["rows"])
                  for item in summary["distribution"] if item["code"] is not None]
    missing = sum(item["rows"] for item in summary["distribution"]
                  if item["code"] is None)
    outside = _count(diagnostics.get("out_of_scope_rows"))
    undecided = _count(diagnostics.get("scope_unknown_rows"))
    # CHANGED (2026-10-04, the route table after the head rule): a new head
    # who had no value before the head rule is not blank in NUMBERS.
    head = _head_rule_counts(diagnostics)
    no_route = _count(diagnostics.get("no_true_route_rows")) - head["new_heads_no_route"]
    short = ROUTE_NOUNS.get(variable, ("value", "value"))[1]
    # CHANGED (2026-11-14, residual outside the universe): the people that
    # the residual gave 3 outside the universe are not blank.
    exact = (missing - outside - undecided
             + _count(diagnostics.get(_RESIDUAL_OUTSIDE))
             + _count(diagnostics.get(_RESIDUAL_UNKNOWN)) == no_route
             and not (_count(diagnostics.get("unresolved_route_rows"))
                      - head["new_heads_undecided"]))
    blank_label = f"No {short}" + (" (no route fits)" if exact else "")
    scope = proposal.get("scope")
    applies = scope.get("applies_if") if isinstance(scope, Mapping) else None
    words = "everyone" if _everyone(proposal) else _condition_text(applies)
    status, group, shown = lstatus_universe(proposal, result)
    # CHANGED (2026-10-27, the card agent marks): the values outside the
    # codes that a directed route made get their own row with no flag, and
    # the flag line counts only the other values (directed_other_rows).
    directed = directed_other_rows(proposal, summary, checker)
    other = _count(summary["unexpected_rows"]) - directed
    # CHANGED (2026-11-04, benchmark weights): the column "weighted".
    # CHANGED (2026-11-21, weighted route counts): and the column "weighted
    # count" in NUMBERS and in the route table.
    codes = [item["code"] for item in summary["distribution"] if item["code"] is not None]
    weighted = weighted_numbers(variable, result)

    def describe(route: Any, value: Any) -> str:
        return _route_result_words(variable, route, value)

    counts = (route_weights(root, variable, result, shown, diagnostics, weighted,
                            missing=missing, describe=describe)
              if len(codes) == len(categories) else None)
    lines = _universe_numbers(
        screen, shown, total=summary["total_rows"], diagnostics=diagnostics,
        categories=categories, other=other, directed=directed,
        missing=missing, blank_label=blank_label,
        universe=group if status == "applied" else words,
        weighted=weighted, codes=codes, route_weights=counts)
    lines += _route_table(shown, diagnostics, describe=describe, weights=counts)
    lines += _miss_lines(screen, proposal, diagnostics)
    if other:
        lines.append(_flagged(screen, unexpected_mark(checker),
                              f"Unexpected {variable} values: "
                              f"{_rows(other)}"))
    lines += _reach_lines(screen, proposal, checker)
    lines += domain_flag_lines(screen, proposal, checker, skip=("codes_rows",))
    lines += check_flag_lines(screen, proposal, checker)
    # CHANGED (2026-10-04, the rule check of potential_lf and nlfreason).
    lines += rule_check_lines(screen, proposal, checker)
    for name, label in _DIAGNOSTIC_FLAGS:
        count = _count(diagnostics.get(name))
        if count:
            lines.append(_flagged(screen, "flag", f"{label}: {_rows(count)}"))
    return lines


def route_universe_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                         checker: Mapping[str, Any] | None, *,
                         result: Mapping[str, Any] | None = None) -> list[str]:
    """UNIVERSE of the route card: the scope in words, the recall period
    and the flag of a scope that no printed filter tests.

    CHANGED (2026-10-08, the education-age rule): ``result`` gives the
    rule; when it applies, a line after the scope says who is left.

    CHANGED (2026-10-08, the lstatus universe): ``result`` gives the
    template universe. When it applies, the words name the group, as the
    universe line of NUMBERS does (lstatus_universe). When the run had no
    approved lstatus, the scope keeps its words and UNIVERSE_PENDING
    follows."""
    scope = proposal.get("scope")
    scope = scope if isinstance(scope, Mapping) else {}
    status, group, _shown = lstatus_universe(proposal, result)
    lines = _fold(group if status == "applied"
                  else "everyone" if _everyone(proposal)
                  else _condition_text(scope.get("applies_if")))
    if _education_age_applied((result or {}).get("diagnostics")):
        lines += _fold("education-age rule: " + EDUCATION_AGE_UNIVERSE)
    if status == "pending":
        lines += _fold(UNIVERSE_PENDING)
    period = _terminal_text(scope.get("reference_period")).strip()
    if period:
        lines += _fold(f"recall period: {period}")
    return lines + _scope_flag_lines(screen, checker)


def route_note_line(proposal: Mapping[str, Any]) -> str:
    """"routes: 8 from 3 questions (E1, E2, E3)"."""
    construction = proposal.get("construction") or {}
    count = len([route for route in construction.get("routes") or []
                 if isinstance(route, Mapping)])
    numbers = _route_questions(proposal)
    asked = (f" from {len(numbers)} question{'' if len(numbers) == 1 else 's'} "
             f"({', '.join(numbers)})") if numbers else ""
    return f"routes: {count}{asked}"


# ---------------------------------------------------------------------------
# the data minimum of a module minimum age (2026-10-04)
# ---------------------------------------------------------------------------

def data_minimum_lines(screen: plan_page.Screen, proposal: Mapping[str, Any],
                       result: Mapping[str, Any] | None, *,
                       unresolved: bool = False) -> list[str]:
    """The lines of _data_minimum_body, then the flag of an attainment
    column.

    Added (2026-10-07, the later list, item b). The contract of ed_mod_age
    says "Never use the educational attainment question", but only the
    prompt and the contract held the rule. When the record names the
    attainment variable whose proposal lists the column (and the school
    proposal does not), the card flags it. A flag, never a refusal. Owner,
    2026-10-02: "It should just show me the numbers rather than deny the
    coding proposal"."""
    lines = _data_minimum_body(screen, proposal, result, unresolved=unresolved)
    diagnostics = result.get("diagnostics") if isinstance(result, Mapping) else None
    held = diagnostics.get(_DATA_MINIMUM) if isinstance(diagnostics, Mapping) else None
    attainment = held.get("attainment") if isinstance(held, Mapping) else None
    if lines and isinstance(attainment, str) and attainment:
        column = _terminal_text(held.get("column")).strip()
        text = (f"{column} is a column of {_terminal_text(attainment).strip()} (the "
                "educational attainment question), not of school; the rule needs the "
                "school attendance question")
        pieces = _fold(text, LINE_LIMIT - CARD_LABEL - 8)
        lines.append(_flagged(screen, "flag", pieces[0]))
        lines += ["  " + piece for piece in pieces[1:]]
    return lines


def _and_list(parts: Sequence[str]) -> str:
    """"a", "a and b" or "a, b and c" (Added 2026-10-08)."""
    parts = list(parts)
    if len(parts) < 2:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


# The words of the status of a data-minimum candidate that has no age.
_CANDIDATE_WORDS = {"no_age": "no approved age", "absent": "not in the data",
                    "no_answer": "nobody has an answer"}


def _candidate_text(item: Mapping[str, Any], *, status: bool = True) -> str:
    """One data-minimum candidate, for example "s2 (the find shortlist of
    school): 6", or with no ``status`` "s2 (the find shortlist of school)"
    (Added 2026-10-08, the data-minimum candidates)."""
    column = _terminal_text(item.get("column")).strip()
    origin = _terminal_text(item.get("origin")).strip()
    if not status:
        return f"{column} ({origin})"
    found = item.get("status")
    value = _scalar_text(item.get("age")) if found == "counted" \
        else _CANDIDATE_WORDS.get(found, "unknown")
    return f"{column} ({origin}): {value}"


def _data_minimum_body(screen: plan_page.Screen, proposal: Mapping[str, Any],
                       result: Mapping[str, Any] | None, *,
                       unresolved: bool = False) -> list[str]:
    """The data minimum of minlaborage or ed_mod_age, for a resolved and an
    unresolved card: "youngest age with an answer to <column> (<question>):
    N", the rows of the three youngest ages, and a flag when the proposed
    value differs. [] when the result has no data minimum.

    Added (2026-10-04, the minimum ages). Owner, 2026-10-04: "it should
    still show unresolved, BUT somewhere it should show the minimum age with
    non-missing values".

    CHANGED (2026-10-05, the minimum ages from the data): when no document
    states the minimum age, the run takes the value from the data. So on an
    unresolved card (``unresolved``), the line of a missing column or of an
    age that is not approved says that code cannot take the value: "so code
    cannot take the youngest age with an answer". A card of the operation
    data_minimum has no flag, because its value is the data minimum. Owner,
    2026-10-05: "Use the data minimum".

    CHANGED (2026-10-08, the data-minimum candidates): a column that code
    picked from the candidates names its place ("s1 (from the school
    proposal)"). The card lists the youngest age of each other candidate and
    flags the candidates that give another youngest age. When no candidate
    has an answer, or age is not approved, the line says why and lists the
    candidates tried. With no candidate at all, the no-column line names the
    places that code read. Owner, 2026-10-08: "it needs to identfiy out of
    all the candidates it addressed during the fill, it will check the
    minimum age, it should just present that"."""
    diagnostics = result.get("diagnostics") if isinstance(result, Mapping) else None
    held = diagnostics.get(_DATA_MINIMUM) if isinstance(diagnostics, Mapping) else None
    if not isinstance(held, Mapping):
        return []
    variable = str(proposal.get("variable"))
    column = _terminal_text(held.get("column")).strip()
    question = _terminal_text(held.get("question")).strip()
    # CHANGED (2026-10-08, the data-minimum candidates): a column that code
    # picked names its place, for example "s1 (from the school proposal)".
    origin = _terminal_text(held.get("origin")).strip()
    place = ", ".join(part for part in (question, f"from {origin}" if origin else "")
                      if part)
    named = f"{column} ({place})" if place else column
    status = held.get("status")
    room = LINE_LIMIT - CARD_LABEL - 4
    verb = "take" if unresolved else "show"
    others = [item for item in held.get("candidates") or []
              if isinstance(item, Mapping)]
    if status == "no_column":
        what = ("the school attendance question" if variable == "ed_mod_age"
                else "the first question of the labour module")
        # CHANGED (2026-10-08, the data-minimum candidates): with no
        # candidate either, the line names the places that code read.
        searched = ""
        if "candidates" in held:
            searched = (f", and {_and_list(DATA_MINIMUM_ORIGINS.get(variable, ()))} "
                        "name no other column")
        return _fold(f"data minimum: no column of {what} is named{searched}, so "
                     f"code cannot {verb} the youngest age with an answer", room)
    if status != "counted" and origin:
        # CHANGED (2026-10-08, the data-minimum candidates): no candidate
        # has an answer, or age is not approved. The line says why and names
        # each candidate that code tried.
        tried = [{"column": held.get("column"), "origin": held.get("origin"),
                  "status": status, "age": None}, *others]
        why = ("age is not approved" if status == "no_age"
               else "no candidate column has an answer")
        return (_fold(f"data minimum: {why}, so code cannot {verb} the youngest age "
                      "with an answer", room)
                + _fold("candidates tried: " + "; ".join(
                    _candidate_text(item, status=status != "no_age")
                    for item in tried), room))
    if status == "no_age":
        return _fold(f"data minimum: age is not approved, so code cannot {verb} "
                     f"the youngest age with an answer to {named}", room)
    if status == "absent":
        return _fold(f"data minimum: {column} is not in the data", room)
    if status == "no_answer":
        return _fold(f"data minimum: nobody has an answer to {named}", room)
    ages = [item for item in held.get("youngest") or [] if isinstance(item, Mapping)]
    youngest = ages[0]["age"]
    lines = _fold(f"youngest age with an answer to {named}: {_scalar_text(youngest)}",
                  room)
    lines += _fold("three youngest ages: " + ", ".join(
        f"{_scalar_text(item['age'])} ({_people(_count(item['rows']), proposal)})"
        for item in ages), room)
    # CHANGED (2026-10-08, the data-minimum candidates): the youngest age of
    # each other candidate, and a flag when one differs. A flag, never a
    # refusal. Owner, 2026-10-02: "It should just show me the numbers rather
    # than deny the coding proposal".
    if others:
        lines += _fold("other candidates: " + "; ".join(
            _candidate_text(item) for item in others), room)
    differ = [item for item in others if item.get("status") == "counted"
              and not checker_layer.equal(item.get("age"), youngest)]
    if differ:
        text = ("The candidates give other youngest ages: "
                f"{column} {_scalar_text(youngest)}, " + ", ".join(
                    f"{_terminal_text(item.get('column')).strip()} "
                    f"{_scalar_text(item.get('age'))}" for item in differ))
        pieces = _fold(text, LINE_LIMIT - CARD_LABEL - 8)
        lines.append(_flagged(screen, "flag", pieces[0]))
        lines += ["  " + piece for piece in pieces[1:]]
    construction = proposal.get("construction")
    value = construction.get("value") if isinstance(construction, Mapping) else None
    if isinstance(construction, Mapping) \
            and construction.get("operation") == _DATA_MINIMUM:
        return lines
    if checker_layer.numeric(value) and not checker_layer.equal(value, youngest):
        text = (f"The proposed {variable} {_scalar_text(value)} differs from the "
                f"data minimum {_scalar_text(youngest)}")
        pieces = _fold(text, LINE_LIMIT - CARD_LABEL - 8)
        lines.append(_flagged(screen, "flag", pieces[0]))
        lines += ["  " + piece for piece in pieces[1:]]
    return lines


def version_what(pair: VersionPair) -> str:
    """The WHAT line of the version on the card of its partner, for example
    'version: "isic_4" (ISIC Revision 4), set by code from the codes'.

    Added (2026-10-04, build D2b). Owner, 2026-10-04: "1 2 6 7 ... I think
    pretty much they are all important"."""
    if pair.attempt is None or pair.value is None:
        return "version: none, code cannot set it"
    return (f"version: {_gld_value(pair.variable, pair.value)}, set by code from "
            f"{_terminal_text(pair.source)}")


def version_notes(screen: plan_page.Screen, pair: VersionPair) -> list[str]:
    """The NOTES lines of the version on the card of its partner: the basis
    and the flag of the version rule, or the reason that code cannot set the
    version. A version result that cannot be approved keeps its own card,
    and one flagged line says so (Added 2026-10-04, build D2b).

    CHANGED (2026-10-26, screen layout): one whole note for each point (a
    FlagNote for a flag). notes_lines folds them."""
    notes: list[str] = []
    if pair.attempt is None:
        reason = _terminal_text(pair.reason or "code cannot set the version").strip()
        return [FlagNote(f"{reason}; {pair.variable} keeps its own card")]
    basis = _terminal_text(pair.basis).strip()
    if basis:
        notes.append("version basis: " + basis)
    if pair.flag:
        notes.append(FlagNote(_terminal_text(pair.flag).strip()))
    if not pair.decided_with_partner:
        notes.append(FlagNote(f"{pair.variable}: approval is unavailable for its "
                              "result; it keeps its own card"))
        return notes
    # CHANGED (2026-10-27, check audit): the review of a version that differs
    # from its documented value (metadata_value) is one flag. It gave fail,
    # and the version kept its own card. Owner, 2026-10-17: "checks flag,
    # never block".
    try:
        proposal, _result, checker = _display_records(_attempt_root(pair.attempt))
    except (ProposalReviewError, OSError, ValueError):
        return notes
    report = checker.get("report") if isinstance(checker, Mapping) else None
    for finding in (report if isinstance(report, Mapping) else {}).get("findings") or []:
        text = content_review_text(finding, proposal)
        if text is not None:
            notes.append(FlagNote(f"{pair.variable}: {text}"))
    return notes


# CHANGED (2026-10-27, check audit): the two cases where the export keeps the
# do-file a draft after [a], said on the card before [a]. The export holds a
# block with a render note ("approved proposal has no executable Stata
# block") and each variable that reads it, and a block with a declared
# dependency on a later block of the pinned template. Both rules stay,
# because Stata would not make the approved numbers. Before, the person
# learned of them only at the export. The words of FORWARD_DRAFT after the
# colon are the line of the export (export_do).
STATA_DRAFT_ROUTES = ("Stata cannot write these routes, so the do-file stays a "
                      "draft until they change. The export also holds each "
                      "variable that reads lstatus.")
STATA_DRAFT = ("Stata cannot write this construction, so the do-file stays a "
               "draft until it changes. The export also holds each variable "
               "that reads {variable}.")
FORWARD_DRAFT = ("The export holds {variable}, so the do-file stays a draft: "
                 "approved input {later} appears after {variable} in the pinned "
                 "template; revise the proposal or template before verification")
_TEMPLATE_ORDER: dict[str, int] | None = None


def _template_order() -> dict[str, int]:
    """The place of each block in the pinned GLD template, read once. An
    empty map when the template does not read."""
    global _TEMPLATE_ORDER
    if _TEMPLATE_ORDER is None:
        try:
            try:
                from . import template_adapter  # noqa: PLC0415
            except ImportError:
                import template_adapter  # noqa: PLC0415
            blocks = template_adapter.Template.from_path().blocks
            _TEMPLATE_ORDER = {name: index for index, name in enumerate(blocks)}
        except Exception:  # noqa: BLE001 - the card shows no order line
            _TEMPLATE_ORDER = {}
    return _TEMPLATE_ORDER


def draft_notes(variable: str, proposal: Mapping[str, Any],
                result: Mapping[str, Any] | None) -> list[FlagNote]:
    """The NOTES flags of a result that the export keeps out of the
    do-file: a render note (STATA_DRAFT_ROUTES for lstatus, else
    STATA_DRAFT), and a declared dependency on a later block of the pinned
    template (FORWARD_DRAFT, the rule of
    export_do._defer_reverse_template_dependencies). Added (2026-10-27,
    check audit). Names only, never a value."""
    notes: list[FlagNote] = []
    render_note = result.get("render_note") if isinstance(result, Mapping) else None
    if isinstance(render_note, str) and render_note.strip():
        notes.append(FlagNote(STATA_DRAFT_ROUTES if variable == VARIABLE
                              else STATA_DRAFT.format(variable=variable)))
    order = _template_order()
    found = proposal.get("dependencies") if isinstance(proposal, Mapping) else None
    later = next((name for name in (found if isinstance(found, list) else [])
                  if isinstance(name, str)
                  and order.get(name, -1) > order.get(variable, -1)), None) \
        if order else None
    if later is not None:
        notes.append(FlagNote(FORWARD_DRAFT.format(variable=variable, later=later)))
    return notes


def _render_variable_review(screen: plan_page.Screen, root: Path,
                            variable: str, pair: VersionPair | None = None) -> None:
    """Print the review card of one checked result of another variable.

    CHANGED (2026-10-04, routes for every category variable): a route
    result of a category variable gets the route card (route_card). The
    card of minlaborage and ed_mod_age shows the data minimum under LOGIC.

    CHANGED (2026-10-04, build D2b): ``pair`` is the version that code sets
    for this card (the card of industrycat_isic or occup_isco). The title
    names both variables, WHAT gives the version line, and NOTES gives its
    basis. Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all
    important"."""
    proposal, result, checker = _display_records(root)
    # CHANGED (2026-10-02, card titles): the survey box shows once; the
    # title box names the template section, the agent, k/n and the variable.
    names = [variable, pair.variable] if pair is not None and pair.attempt is not None \
        else [variable]
    card_box(screen, proposal.get("survey_id") or "survey", names)
    # CHANGED (2026-10-01, B2 new constructions): WHAT of a result that code
    # built ends with "computed by code", and NOTES gives its basis.
    task = _task_record(root)
    by_code = task.get("origin") == CODE_BUILT
    # CHANGED (2026-10-07, harmonize-compare, part B): a reused card says
    # where its logic comes from, and NOTES gives its basis.
    reused = reused_line(task)
    # CHANGED (2026-10-04, routes build, addition C): the classification
    # lines of WHAT (classification_lines).
    _block(screen, "WHAT", [_what_line(variable)]
           + proposal_lines(proposal, by_code=by_code)
           + ([reused] if reused else [])
           + classification_lines(screen, proposal, result)
           + ([version_what(pair)] if pair is not None else []))
    _reuse_assessment_block(screen, root)
    _block(screen, "SOURCE", _source_lines(proposal, root))
    routed = route_card(proposal)
    # CHANGED (2026-10-04, build D2a): the owner's rule of potential_lf,
    # underemployment and nlfreason under LOGIC, then the template lines of
    # the universe. A card of another construction gets both from
    # _variable_logic_lines.
    rule = labor_rule_lines(variable)
    if routed:
        _block(screen, "UNIVERSE", route_universe_lines(screen, proposal, checker,
                                                        result=result))
        _block(screen, "LOGIC", route_logic_lines(screen, proposal, root,
                                                  result=result)
               + ([""] + rule + fixed_rule_lines(variable) if rule else []))
    else:
        _block(screen, "LOGIC", _variable_logic_lines(screen, proposal, root,
                                                      result=result, checker=checker)
               + number_read_lines(result)
               + data_minimum_lines(screen, proposal, result))
    mapped = _map_lines(screen, proposal, root)
    if mapped and not (routed and mapped == [_MAP_AGREES]):
        _block(screen, "MAP", mapped)
    _block(screen, "NUMBERS",
           route_number_lines(screen, proposal, result, checker, root=root) if routed
           else _variable_number_lines(screen, proposal, result,
                                       checker=checker, root=root))
    # CHANGED (2026-10-02, benchmarks): the comparison with the published
    # figures (benchmark_tools.card_lines), when the attempt has one.
    _compare_block(screen, root, variable, proposal)
    notes = ([route_note_line(proposal)] if routed else []) \
        + _note_lines(proposal, _document_files(root))
    # CHANGED (2026-10-26, screen layout): each note is one whole text, and a
    # flag is one FlagNote. notes_lines lays them out as bullets.
    render_note = result.get("render_note")
    if isinstance(render_note, str) and render_note.strip():
        notes = ["Stata: " + _terminal_text(render_note).strip()] + notes
    # CHANGED (2026-10-27, check audit): the flags of a result that the
    # export keeps out of the do-file (draft_notes), before [a].
    notes = draft_notes(variable, proposal, result) + notes
    basis = _terminal_text(task.get("basis")).strip() \
        if by_code or reused else ""
    if basis:
        notes = ["basis: " + basis] + notes
    # CHANGED (2026-10-07, harmonize-compare, check round 1): a reused card
    # flags each rename of its plan entry in NOTES (design 3.3). Owner,
    # 2026-10-06: "If different name we have to flag it".
    renamed: list[str] = [FlagNote(line) for line in reused_renames(task)]
    notes = renamed + notes
    # CHANGED (2026-10-02, direct instruction): the card of a proposal that
    # the [s] conversation revised names the message of the person, cut to
    # one line. Owner, 2026-10-02: "it should just do what i told it to do".
    # CHANGED (2026-10-15, reply style): the message folds on as many lines
    # as it needs (_note). It was cut to one line with "...".
    # CHANGED (2026-11-04, the override question, text fixes): the message
    # comes from conversation_note, which names no message after a no to
    # the override question.
    asked = conversation_note(task)
    if asked:
        notes = [SET_BY_YOU + asked] + notes
    # CHANGED (2026-10-01, B2 new constructions, stage 3): a flag that code
    # wrote, for example a version rule that differs from the declared
    # version ("When the rule differs from the declared version, NOTES flags
    # both", B2 plan, section 4.2).
    # CHANGED (2026-10-20, the derivation fallback): and the flag of the
    # copy of the agent's proposal when code could not derive the variable.
    # CHANGED (2026-10-27, check audit): and the flag of the free copy of a
    # changed result (FLAGGED_ORIGINS).
    flag = (_terminal_text(task.get("flag")).strip()
            if by_code or task.get("origin") in FLAGGED_ORIGINS else "")
    if flag:
        notes = [FlagNote(flag)] + notes
    # CHANGED (2026-10-04, build D2b): the basis of the version of the pair.
    if pair is not None:
        notes = notes + version_notes(screen, pair)
    # CHANGED (2026-10-27, do-file notes): the do-file notes of the variable
    # come last, so the person sees what the do-file will say before the
    # decision.
    notes = notes + do_file_note_lines(root)
    # CHANGED (2026-11-12, reference payload): the lines of the match record
    # of a run with a reference come first: the note, the extent, each
    # difference and the version check. An attempt with no record adds none.
    notes = reference_note_lines(root) + notes
    # CHANGED (2026-10-16, resume change): a card that the resume kept for
    # the rebuilt inputs flags the old rules and a changed number.
    notes = carried_notes(screen, root, task) + notes
    # CHANGED (2026-10-01, B4b item 28): the last-request line comes first.
    # CHANGED (2026-10-28, second look): the lines of a second look come
    # before it, so NOTES starts with them.
    notes = _with_second_look(root, _with_last_request(root, notes))
    if notes:
        _block(screen, "NOTES", notes_lines(screen, notes))
    screen.rule("")
    _verdict(screen, checker)


# ---------------------------------------------------------------------------
# the unresolved card (2026-09-30, B1 run loop, R6)
# ---------------------------------------------------------------------------
#
# CHANGED (2026-09-30, B1 run loop): spec R6, "One short card for every
# unresolved case: WHAT; SOURCE when a column is named; one LOGIC line with
# the reason; NOTES with the evidence that is missing; a flag mark; the keys
# [s] and [k]. No [a] and no [c]." An unresolved proposal from code names its
# reason in task.json ("origin"). A model proposal names it in its
# limitation. The card holds names, labels and counts, never a data value.

# The start of the limitation issue of a model proposal whose column clearly
# matches the variable but whose codes no document explains (spec R7). The
# fill prompt asks for these exact words.
CODES_UNREADABLE = "The codes cannot be read"
# CHANGED (2026-10-04, build D2b): the start of the limitation issue of a
# model proposal whose codes need a crosswalk that no bundled table holds,
# for example a national classification. The fill prompt asks for these
# exact words.
NO_TABLE = "No bundled table maps"
_UNRESOLVED_LOGIC = {
    "no_source": "no source: the find found no column for this variable",
    "find_failed": "the find failed, so no fill ran",
    "fill_failed": "the fill gave no valid proposal",
    "result_changed": "the approved result changed",
    # CHANGED (2026-10-01, B2 new constructions): spec S2. The card names the
    # problem of prep's key from task.json logic; this text is the default.
    "keys_unclear": "the confirmed key of harmonization-prep is not clear",
    # CHANGED (2026-10-01, B4a item 5): a variable that a stopped fill left
    # open. The card names the stop from task.json logic; this text is the
    # default. Owner, 2026-10-01: "we need to know if the variable is
    # missing because its not looked at."
    "fill_stopped": "not looked at: the fill stopped",
    # CHANGED (2026-10-06, Escape stops one variable): a variable that the
    # person stopped with Escape during the fill. Owner, 2026-10-06: "Yes,
    # create a key to stop one variable".
    "person_stopped": "stopped by you during the fill",
}
# CHANGED (2026-10-06, Escape stops one variable): the origin of the card of
# a variable that the person stopped during the fill (section_run writes
# it). [s] asks for a note and runs one small fill (billable), and [k]
# skips. A rerun treats the card with no decision as a skipped card
# (stopped_by_person).
PERSON_STOPPED = "person_stopped"
_NO_CONSTRUCTION = "the agent found no construction that runs today"
UNRESOLVED_FLAG = "Unresolved: approval is unavailable"
CODES_FLAG = "A plausible source, but the codes cannot be read"
# CHANGED (2026-10-01, B2 new constructions): the origin of an attempt that
# code wrote with a complete proposal (code_built.write_code_attempt).
CODE_BUILT = "code_built"
CODE_BUILT_NO_SPAWN = "Code computed this result, so no agent can be spawned."
# CHANGED (2026-10-07, harmonize-compare, part B): the origin of an attempt
# that code built from the reuse plan (reuse_cards.py). Its card keeps the
# keys [a] [s] [k] [c]: [s] opens the conversation with the agent.
REUSED = "reused"
# CHANGED (2026-10-20, the derivation fallback): the origin of the card of
# industrycat10 or occup when code cannot derive it from the approved
# detailed variable (section_run.cannot_derive). A copy of the agent's
# proposal shows the flag of task.json in NOTES; the unresolved card of the
# same origin gives the reason as its LOGIC line.
DERIVE_REFUSED = "derive_refused"
# CHANGED (2026-10-27, check audit): the origin of the free copy of an
# approved model proposal whose new run gave another result
# (section_run.changed_copy). Its NOTES flag comes from task.json, and [a]
# approves the new result. Before, the card was the unresolved card
# result_changed. Owner, 2026-10-26: "Stop being so anal".
RESULT_CHANGED_COPY = "result_changed_copy"
# The origins whose task.json flag shows in NOTES on a card of a proposal.
FLAGGED_ORIGINS = frozenset({DERIVE_REFUSED, RESULT_CHANGED_COPY})


def reused_line(task: Mapping[str, Any]) -> str | None:
    """The WHAT line of a reused card, for example "reused from GEO 2023
    V03, lines 412 to 418", or None for another card."""
    if task.get("origin") != REUSED:
        return None
    lines = _terminal_text(task.get("reference_lines") or "").strip()
    marker = ", line"
    where = lines[lines.find(marker) + 2:] if marker in lines else ""
    label = _terminal_text(task.get("reused_from") or "the reference year").strip()
    return f"reused from {label}" + (f", {where}" if where else "")


def _mappings(value: Any) -> list[Mapping[str, Any]]:
    return [item for item in value if isinstance(item, Mapping)] if isinstance(value, list) else []


def _other_sources(root: Path, assessed: Any) -> tuple[str, str] | None:
    """(the source columns of the proposal, the assessed columns) as text
    when the two sets differ, else None. None also with no assessed column
    or no readable proposal with sources. Added (2026-10-22, reuse review
    fix)."""
    if not isinstance(assessed, list) or not assessed:
        return None
    try:
        proposal = _read_json(_artifact_path(root, "proposal.json"))
    except (ProposalReviewError, OSError, ValueError):
        return None
    if not isinstance(proposal, Mapping) or proposal.get("status") == "unresolved":
        return None
    used = [str(item.get("id")) for item in _mappings(proposal.get("sources")) if item.get("id")]
    named = [str(name) for name in assessed]
    if set(used) == set(named):
        return None
    return (", ".join(_terminal_text(name) for name in used) or "no source column",
            ", ".join(_terminal_text(name) for name in named))


def _reuse_assessment_block(screen: plan_page.Screen, root: Path) -> None:
    """Show the prior-year recommendation beside this result's normal approval."""
    path = root / "reuse-assessment.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(record, Mapping) or not isinstance(record.get("assessment"), Mapping):
        return
    assessment = record["assessment"]
    titles = {"reuse": "Reuse the previous construction",
              "reuse_renamed": "Reuse with renamed sources",
              "reuse_recoded": "Reuse with changed response codes",
              "fill": "Known sources; revise the construction",
              "find_fill": "Find sources and prepare a new construction",
              "unresolved": "The reuse assessment needs more evidence",
              "unavailable": "No usable source identified"}
    # CHANGED (2026-10-26, screen layout): each point of the block is one
    # bullet with its tag word in blue, as in NOTES (notes_lines). A flag is a
    # FlagNote. Owner, 2026-10-26: "use bullet points or whatever".
    lines = ["recommendation: " + titles.get(assessment.get("route"), "Previous-year assessment")]
    lines.append("reference: " + _terminal_text(record.get("reference")))
    lines.append("why: " + _terminal_text(assessment.get("reason")))
    for alignment in assessment.get("source_alignments", []):
        reference = alignment.get("reference") or {}
        old = _terminal_text(reference.get("variable") or "new source")
        targets = ", ".join(_terminal_text(item.get("variable"))
                            for item in alignment.get("target", [])) or "not identified"
        lines.append(f"source: {old} -> {targets}")
    for adjustment in assessment.get("adjustments", []):
        lines.append("change: " + _terminal_text(adjustment.get("description")))
    # CHANGED (2026-10-22, reuse review fix): the new-source and
    # shared-setup findings that name this variable (compare_plan
    # _findings_of), and the line of what the run did (reuse_cards
    # RUN_LINES).
    for finding in _mappings(assessment.get("new_sources")):
        source = finding.get("source") if isinstance(finding.get("source"), Mapping) else {}
        lines.append(f"new source: {_terminal_text(source.get('variable'))} "
                     f"({_words(finding.get('disposition'))}): "
                     + _terminal_text(finding.get("reason")))
    for finding in _mappings(assessment.get("shared_setup")):
        lines.append(f"shared setup ({_words(finding.get('kind'))}): "
                     + _terminal_text(finding.get("description")))
    if isinstance(record.get("run"), str) and record["run"].strip():
        lines.append("run: " + _terminal_text(record["run"]))
    # CHANGED (2026-10-22, reuse review fix): a check of evidence flags the
    # decision and does not refuse it; an input that changed after the
    # assessment flags it too. Each flag shows here, folded, never cut.
    flags = assessment.get("flags")
    for flag in flags if isinstance(flags, list) else []:
        lines.append(FlagNote(_terminal_text(flag)))
    # CHANGED (2026-10-22, reuse review fix): a flag when the proposal reads
    # other source columns than the assessed sources that Fill got. The
    # approval is not blocked.
    other = _other_sources(root, record.get("assessed_columns"))
    if other is not None:
        used, named = other
        lines.append(FlagNote(f"The proposal reads {used}, but the assessment "
                              f"named {named}. Check the source before you approve."))
    if _task_record(root).get("conversation_of"):
        lines.append("This was the starting recommendation. The code and result below include your later revision.")
    _block(screen, "REUSE", notes_lines(screen, lines, tags=REUSE_TAGS,
                                        column=REUSE_COLUMN, spaced=False))


# CHANGED (2026-10-07, harmonize-compare, check round 1): the renames of a
# reused card, from the field "renames" of task.json (reuse_cards.py).
def reused_renames(task: Mapping[str, Any]) -> list[str]:
    """One NOTES line for each rename of a reused card, for example
    "rename: Sex in GEO 2023 V03 is Gender in this survey." An empty list
    for another card. Each line shows once."""
    if task.get("origin") != REUSED:
        return []
    label = _terminal_text(task.get("reused_from") or "the reference year").strip()
    held: list[str] = []
    renames = task.get("renames")
    for item in renames if isinstance(renames, list) else []:
        if not isinstance(item, Mapping):
            continue
        old = _terminal_text(item.get("from") or "").strip()
        new = _terminal_text(item.get("to") or "").strip()
        line = f"rename: {old} in {label} is {new} in this survey."
        if old and new and line not in held:
            held.append(line)
    return held


# CHANGED (2026-10-16, resume change): the NOTES flags of a card that the
# yes to the resume question kept for the rebuilt inputs (section_run,
# _carried_attempt). Owner, 2026-10-15: a card under changed rules keeps
# its approval "with the note "made under the old rules"", and a card whose
# numbers change shows again for the person's decision.
CARRIED_OLD_RULES = "made under the old rules"
CARRIED_CHANGED = ("the check on the new inputs gave other numbers than "
                   "the ones you approved before")


def carried_notes(screen: plan_page.Screen, root: Path,
                  task: Mapping[str, Any]) -> list[str]:
    """The flag lines of a carried card: the old rules (task.json
    old_rules), and other numbers than the approval of the saved attempt
    (task.json carried_from). Any read error gives no line about the
    numbers."""
    source = task.get("carried_from")
    if not isinstance(source, str) or not source:
        return []
    lines: list[str] = []
    # CHANGED (2026-10-26, screen layout): each flag is one FlagNote, which
    # notes_lines folds.
    if task.get("old_rules") is True:
        lines.append(FlagNote(CARRIED_OLD_RULES))
    try:
        before = _read_decision(_attempt_root(root.parent / source))
        result = _read_result(root)
        identity = before[2].get("identity") if before and before[0] == "approve" else None
        if isinstance(identity, Mapping) and isinstance(result, Mapping) \
                and identity.get("result_revision") != result.get("result_revision"):
            lines.append(FlagNote(CARRIED_CHANGED))
    except (ProposalReviewError, OSError, ValueError):
        pass
    return lines


# CHANGED (2026-10-01, B4b item 28): the first NOTES line of a card whose
# proposal came from the request with the last-request notice. Owner,
# 2026-10-01: "i also want a note in the card saying submitted on the last
# allowe request of the fill".
LAST_REQUEST_NOTE = "submitted on the last allowed request of the fill"


def _last_request(root: Path) -> bool:
    """True when acceptance.json of the attempt has ``last_request_notice``
    true (B4b item 28)."""
    try:
        acceptance = _read_json(_artifact_path(root, "acceptance.json"))
    except (ProposalReviewError, OSError, ValueError):
        return False
    return isinstance(acceptance, Mapping) \
        and acceptance.get("last_request_notice") is True


def _with_last_request(root: Path, notes: list[str]) -> list[str]:
    """The notes with the last-request line first when it applies.

    CHANGED (2026-11-15, the column types): the lines of what code changed
    in the types of the proposal (column_type_lines) come after it."""
    notes = [*column_type_lines(root), *notes]
    return [LAST_REQUEST_NOTE, *notes] if _last_request(root) else notes


# Added (2026-11-15, the column types): a column name of the record
# "column_types" of acceptance.json. Another name gives no line.
_COLUMN_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,31}")


def column_type_lines(root: Path) -> list[str]:
    """One NOTES line for each change of code in the types of the proposal
    (acceptance.json "column_types", proposal_transport._match_column_types):
    "The column raw_weight stores text. The code reads it as a number." or
    "The code made 3 codes of q_1 text, because the column is text."

    Added (2026-11-15, the column types). The lines hold fixed words, a
    trusted column name and a count. A record of another form gives no
    line."""
    try:
        acceptance = _read_json(_artifact_path(root, "acceptance.json"))
    except (ProposalReviewError, OSError, ValueError):
        return []
    records = acceptance.get("column_types") if isinstance(acceptance, Mapping) else None
    lines: list[str] = []
    for item in records if isinstance(records, list) else []:
        column = item.get("column") if isinstance(item, Mapping) else None
        if not isinstance(column, str) or not _COLUMN_NAME.fullmatch(column):
            continue
        codes = item.get("codes")
        if item.get("read_as_number") is True:
            lines.append(f"The column {column} stores text. The code reads it as a number.")
        elif type(codes) is int and codes > 0 and item.get("kind") in {"string", "numeric"}:
            word = "code" if codes == 1 else "codes"
            lines.append(
                f"The code made {codes} {word} of {column} text, because the column is text."
                if item["kind"] == "string" else
                f"The code made {codes} {word} of {column} numbers, because the column "
                "stores numbers.")
    return lines


def _task_record(root: Path) -> dict[str, Any]:
    """The task.json of the attempt, or an empty record when it is unreadable."""
    try:
        return _read_json(_artifact_path(root, "task.json"))
    except (ProposalReviewError, OSError, ValueError):
        return {}


def talk_card(root: Path | None) -> Path | None:
    """The card from code on which the talk gave the attempt ``root``: the
    attempt from code at the end of the conversation_of links of task.json.
    None when ``root`` is no result of a talk on a card that code computed,
    for example the proposal of the fill, or a result of the talk on the
    broad fallback card.

    Added (2026-11-12, the talk on a derived card). Owner, 2026-11-12:
    "There ahould be spawn agent option for industrycat10 and occup". The
    run keeps such a result of industrycat10 or occup in place of the
    result that code derives (section_run, talk_stays)."""
    for _link in range(100):
        if root is None:
            return None
        task = _task_record(root)
        name = task.get("conversation_of")
        if task.get("origin") is not None or not isinstance(name, str) \
                or not name or "/" in name or name == "..":
            return None
        root = Path(root).parent / name
        if _task_record(root).get("origin") == CODE_BUILT:
            return root
    return None


def conversation_note(task: Mapping[str, Any]) -> str:
    """The message of the person that the card conversation followed, for
    the NOTES line SET_BY_YOU, or "" when the card names no message.

    Added (2026-11-04, the override question, text fixes): both cards
    (_render_variable_review and the lstatus card) read it here. A revision
    after a no to the override question (override_rules.DECLINED_FIELD)
    names no message, because the card does not hold the change that the
    message asked for. Before, NOTES said "set by you in the conversation"
    with the words of the declined change."""
    if task.get("agent") != CONVERSATION_AGENT \
            or task.get(override_rules.DECLINED_FIELD) is True:
        return ""
    return _terminal_text(task.get("human_review_feedback")).strip()


def stopped_by_person(attempt_root: Path | str) -> bool:
    """True when the attempt is the card of a variable that the person
    stopped during the fill (task.json origin PERSON_STOPPED). Any read
    error gives False. Added (2026-10-06, Escape stops one variable)."""
    try:
        return _task_record(_attempt_root(attempt_root)).get("origin") \
            == PERSON_STOPPED
    except (ProposalReviewError, OSError, ValueError):
        return False


def _unresolved_proposal(root: Path) -> bool:
    """True when the accepted proposal of the attempt is unresolved."""
    proposal = _accepted_proposal(root)
    return isinstance(proposal, Mapping) and proposal.get("status") == "unresolved"


def _from_data(root: Path) -> bool:
    """True when the accepted proposal of the attempt has the operation
    data_minimum (the value from the data). Added (2026-10-05, the minimum
    ages from the data)."""
    proposal = _accepted_proposal(root)
    construction = proposal.get("construction") if isinstance(proposal, Mapping) else None
    return isinstance(construction, Mapping) \
        and construction.get("operation") == _DATA_MINIMUM


def _codes_column(proposal: Mapping[str, Any],
                  words: str = CODES_UNREADABLE) -> str | None:
    """The column of the R7 case, or None when the case does not apply.

    The case applies to a model proposal whose limitation issue starts with
    CODES_UNREADABLE. The column is the first source of the proposal; an
    empty text means that the proposal names no source.

    CHANGED (2026-10-04, build D2b): ``words`` is the start of the issue, so
    the same rule finds the case NO_TABLE."""
    for item in proposal.get("limitations") or []:
        issue = item.get("issue") if isinstance(item, Mapping) else None
        if isinstance(issue, str) and issue.strip().casefold().startswith(
                words.casefold()):
            for source in proposal.get("sources") or []:
                if isinstance(source, Mapping) and isinstance(source.get("id"), str):
                    return source["id"]
            return ""
    return None


def unresolved_logic(proposal: Mapping[str, Any],
                     task: Mapping[str, Any]) -> tuple[str, bool]:
    """The one LOGIC line of an unresolved card, and True for the R7 case."""
    origin = task.get("origin")
    if origin == "waits_for":
        return f"waits for {_terminal_text(task.get('waits_for') or 'its parent')}", False
    # CHANGED (2026-10-20, the derivation fallback): and DERIVE_REFUSED,
    # whose logic names the reason why code could not derive the variable.
    if origin in {"cannot_run", "keys_unclear", "fill_stopped", DERIVE_REFUSED}:
        # CHANGED (2026-10-01, B2 new constructions): the reason of an
        # operation that cannot run, or the problem of prep's key, which code
        # wrote in task.json.
        # CHANGED (2026-10-01, B4a item 5): also the stop of a fill ("not
        # looked at" or "not finished"), which code wrote in task.json.
        logic = task.get("logic")
        if isinstance(logic, str) and logic.strip():
            return _terminal_text(logic).strip(), False
        if origin in {"keys_unclear", "fill_stopped"}:
            return _UNRESOLVED_LOGIC[origin], False
        strategy = task.get("strategy")
        # CHANGED (2026-10-16, the leftover plan labels): the fallback of an
        # unknown strategy is LATER_VERSION. It was "a later build". Owner,
        # 2026-10-15: no build label in any text a person or a model sees.
        words, build = schema_catalog.STRATEGY_BUILDS.get(
            strategy, (_words(strategy) or "a construction",
                       schema_catalog.LATER_VERSION))
        return f"needs {words} ({build})", False
    # CHANGED (2026-10-22, reuse review fix): the no_source card of an
    # assessed variable names the reuse assessment (reuse_cards
    # NO_SOURCE_LOGIC), because no Find ran. A no_source card of a Find has
    # no logic field, so it keeps the text of before.
    # CHANGED (2026-10-30, card issue): the issue card of section_run (origin
    # fill_failed) names its logic too ("there is an issue"), because its
    # fill gave a proposal. A fill_failed card with no logic field keeps the
    # text of before.
    logic = task.get("logic")
    if origin in ("no_source", "fill_failed") and isinstance(logic, str) \
            and logic.strip():
        return _terminal_text(logic).strip(), False
    if origin in _UNRESOLVED_LOGIC:
        return _UNRESOLVED_LOGIC[origin], False
    # CHANGED (2026-10-04, the minimum ages): a minimum age that the
    # questionnaire does not state gives its reason as the LOGIC line.
    # CHANGED (2026-10-05, option B): and a minimum age of a survey with no
    # document (NO_DOCUMENT_AGE).
    # CHANGED (2026-10-05, the minimum ages from the data): the rule is
    # minimum_age_reason, which the run reads too.
    # CHANGED (2026-10-07, the later list, item c): an unresolved minimum age
    # with other words gives NO_STATED_AGE, because the run reads the state
    # (minimum_age_unstated). It gave the line of no construction.
    reason = minimum_age_reason(proposal) if origin is None else None
    if reason is None and origin is None and minimum_age_unstated(proposal):
        reason = NO_STATED_AGE
    if reason is not None:
        return reason, False
    if origin is None:
        column = _codes_column(proposal)
        if column is not None:
            if column:
                return f"the codes of {_terminal_text(column)} cannot be read", True
            return "the codes cannot be read", True
        # CHANGED (2026-10-04, build D2b): a classification with no bundled
        # crosswalk table (for example a national classification). Owner,
        # 2026-10-04: "1 2 6 7 ... I think pretty much they are all
        # important". The fill prompt asks for these words.
        column = _codes_column(proposal, NO_TABLE)
        if column is not None:
            return ("no bundled table maps the codes"
                    + (f" of {_terminal_text(column)}" if column else "")), False
    return _NO_CONSTRUCTION, False


def _render_unresolved_review(screen: plan_page.Screen, root: Path,
                              variable: str) -> None:
    """Print the short card of one unresolved proposal, lstatus included."""
    proposal = _accepted_proposal(root)
    if proposal is None:
        raise ProposalReviewError(
            f"The {_attempt_variable(root)} result is not ready for human review")
    task = _task_record(root)
    # CHANGED (2026-10-02, card titles): the short title, for example
    # "Labour (LS) 2/3 · lstatus" in place of "labor status".
    card_box(screen, proposal.get("survey_id") or "survey", [variable])
    # CHANGED (2026-10-04, lstatus fix A3, F26): the lstatus WHAT line comes
    # from the contract too, as on every card. It was "Labor status (GLD: 1
    # employed, 2 unemployed, 3 outside the labor force)".
    _block(screen, "WHAT", [_what_line(variable), "proposal: unresolved"])
    _reuse_assessment_block(screen, root)
    if any(isinstance(source, Mapping) for source in proposal.get("sources") or []):
        _block(screen, "SOURCE", _source_lines(proposal, root))
    logic, codes_case = unresolved_logic(proposal, task)
    # CHANGED (2026-10-04, the minimum ages): the data minimum of
    # minlaborage and ed_mod_age under the reason, from result.json.
    try:
        result = _read_result(root) if variable in MINIMUM_AGE_VARIABLES else None
    except (ProposalReviewError, OSError, ValueError):
        result = None
    # CHANGED (2026-11-04, card spacing): the reason is prose, so it wraps
    # at PROSE_WIDTH (_fold). It was one line, which the block wrapped at
    # 86 columns.
    _block(screen, "LOGIC", _fold(logic) + data_minimum_lines(screen, proposal, result,
                                                              unresolved=True))
    notes: list[str] = []
    for item in proposal.get("limitations") or []:
        if not isinstance(item, Mapping):
            continue
        # CHANGED (2026-10-26, screen layout): one whole note each, laid out
        # by notes_lines as in the approved mockup.
        needed = _terminal_text(item.get("needed_evidence")).strip()
        if needed:
            notes.append("needed: " + needed)
        issue = _terminal_text(item.get("issue")).strip()
        if issue:
            notes.append("limit: " + issue)
    # CHANGED (2026-10-27, do-file notes): the do-file notes of the variable
    # come last. A variable that the person sets to missing keeps them in its
    # placeholder block.
    notes = notes + do_file_note_lines(root)
    # CHANGED (2026-10-01, B4b item 28): the last-request line comes first.
    # CHANGED (2026-10-28, second look): the lines of a second look come
    # before it, so NOTES starts with them.
    notes = _with_second_look(root, _with_last_request(root, notes))
    if notes:
        _block(screen, "NOTES", notes_lines(screen, notes))
    screen.rule("")
    screen.mark("flag", CODES_FLAG if codes_case else UNRESOLVED_FLAG, whole=True)


def outcome(attempt_root: Path | str) -> str:
    """The class of one attempt for the counts: approved, skipped,
    unresolved or open.

    Added (2026-09-30, B1 run loop). Spec R6: "The counts keep unresolved
    apart from skipped." A skip of an unresolved proposal or of an attempt
    with a local failure is unresolved. Every other attempt without a final
    decision is open."""
    root = _attempt_root(attempt_root)
    state = inspect_attempt(root)
    if state.decision == "approve" and state.next_action == "complete":
        return "approved"
    # CHANGED (2026-10-26, set to missing): a card that the person set to
    # missing has its own class. It is decided, as an approval is.
    if state.decision == "missing" and state.next_action == "complete":
        return "missing"
    if state.decision == "skip":
        if state.failure_stage is not None or _unresolved_proposal(root):
            return "unresolved"
        return "skipped"
    # CHANGED (2026-10-06, Escape stops one variable): the card of a
    # variable that the person stopped counts as a skipped unresolved card
    # while it has no decision.
    if state.decision is None and stopped_by_person(root):
        return "unresolved"
    return "open"


def render_review(screen: plan_page.Screen, attempt_root: Path | str,
                  pair: VersionPair | None = None) -> None:
    """Print the review card of one checked lstatus result.

    CHANGED (2026-10-04, build D2b): ``pair`` is the version that code sets
    for the card of industrycat_isic or occup_isco (_render_variable_review).

    CHANGED (2026-09-30, GEO section run): another variable gets its own
    card (_render_variable_review). The lstatus card does not change.

    CHANGED (2026-09-30, B1 run loop): an unresolved proposal of any
    variable, lstatus included, gets the short unresolved card.

    CHANGED (2026-10-03, compare): the lstatus card shows the COMPARE block
    after NUMBERS when its attempt has comparison rows. With no
    comparison.json it does not change.

    CHANGED (2026-10-04, lstatus fix A3): the lstatus card follows the card
    rules of every card. WHAT comes from the contract (F26). The UNIVERSE
    block is gone (F25, owner: "yes"): the recall period opens LOGIC, and
    the labor-age rule is a fact of NUMBERS. A proposal that the card
    conversation revised names the message of the person in NOTES ("set by
    you in the conversation: ..."), as on every card (F4)."""
    root = _attempt_root(attempt_root)
    variable = _attempt_variable(root)
    if _unresolved_proposal(root):
        _render_unresolved_review(screen, root, variable)
        return
    if variable != VARIABLE:
        _render_variable_review(screen, root, variable, pair)
        return
    proposal, result, checker = _display_records(root)
    # CHANGED (2026-10-02, card titles): "Labour (LS) 2/3 · lstatus".
    card_box(screen, proposal.get("survey_id") or "survey", [variable])
    construction = proposal.get("construction")
    construction = construction if isinstance(construction, Mapping) else {}

    _block(screen, "WHAT", [_what_line(variable)] + proposal_lines(proposal))
    _reuse_assessment_block(screen, root)
    _block(screen, "SOURCE", _source_lines(proposal, root))
    _block(screen, "LOGIC", _recall_lines(proposal)
           + _logic_lines(screen, construction, proposal, root, result))
    mapped = _map_lines(screen, proposal, root)
    if mapped:
        _block(screen, "MAP", mapped)
    _block(screen, "NUMBERS", _number_lines(screen, proposal, result, checker, root=root))
    # CHANGED (2026-10-03, compare): the lstatus card shows the COMPARE block
    # too, when its attempt has comparison rows. Owner, 2026-10-03: "can you
    # compare our estimates with the official report or ILOSTAT?"
    _compare_block(screen, root, variable, proposal)
    notes = _note_lines(proposal, _document_files(root))
    render_note = result.get("render_note")
    if isinstance(render_note, str) and render_note.strip():
        # CHANGED (2026-09-29, check cleanup): the Stata template could not
        # write this proposal. The numbers come from the Python executor.
        notes = ["Stata: " + _terminal_text(render_note).strip()] + notes
    # CHANGED (2026-10-27, check audit): the flags of a result that the
    # export keeps out of the do-file (draft_notes): Stata cannot write
    # these routes, or a declared input comes later in the template. They
    # show before [a].
    notes = draft_notes(variable, proposal, result) + notes
    # CHANGED (2026-10-04, lstatus fix A1, F4): the message of the person
    # that the conversation followed, cut to one line (_render_variable_review
    # has the same line).
    # CHANGED (2026-10-15, reply style): the message folds on as many lines
    # as it needs (_note). It was cut to one line with "...".
    # CHANGED (2026-11-04, the override question, text fixes): the message
    # comes from conversation_note, as on the card of another variable.
    task = _task_record(root)
    asked = conversation_note(task)
    if asked:
        notes = [SET_BY_YOU + asked] + notes
    # CHANGED (2026-10-27, check audit): the flag of the free copy of a
    # changed result (FLAGGED_ORIGINS), as on the card of another variable.
    flag = (_terminal_text(task.get("flag")).strip()
            if task.get("origin") in FLAGGED_ORIGINS else "")
    if flag:
        notes = [FlagNote(flag)] + notes
    # CHANGED (2026-10-27, do-file notes): the do-file notes of lstatus come
    # last, as on every card.
    notes = notes + do_file_note_lines(root)
    # CHANGED (2026-11-12, reference payload): the lines of the match record
    # come first, as on the card of another variable.
    notes = reference_note_lines(root) + notes
    # CHANGED (2026-10-01, B4b item 28): the last-request line comes first.
    # CHANGED (2026-10-28, second look): the lines of a second look come
    # before it, so NOTES starts with them.
    notes = _with_second_look(root, _with_last_request(root, notes))
    if notes:
        _block(screen, "NOTES", notes_lines(screen, notes))
    screen.rule("")
    # CHANGED (2026-10-01, B4b item 15): the shared verdict, with its check
    # lines and no CHECKER block.
    _verdict(screen, checker)


def revision_context(attempt_root: Path | str) -> dict[str, Any] | None:
    """The context of the one automatic revision, or None.

    A revision runs only when the checker failed or the proposal is
    partial. A result that only needs review gets no revision, because a
    routing-only lstatus always needs review for the pending labor-age rule,
    and a revision is one more billable session. The context holds the
    earlier proposal, the aggregate result, the route counts, the checker
    findings and the comparison with the provided variables. It holds no
    respondent value.

    CHANGED (2026-09-29, data logic): ``provided_comparison`` holds the
    status and the metrics of every provided_comparison finding, also a
    pass. The metrics hold counts and column names only.
    """
    root = _attempt_root(attempt_root)
    proposal, result, checker = _display_records(root)
    if checker["status"] != "fail" and proposal.get("status") != "partial":
        return None
    findings = [
        {
            "check": finding.get("check"),
            "status": finding.get("status"),
            "message": finding.get("message") or finding.get("explanation"),
            "metrics": finding.get("metrics"),
        }
        for finding in checker["report"].get("findings") or []
        if isinstance(finding, Mapping) and finding.get("status") != "pass"
    ]
    comparison = [
        {"status": finding.get("status"), "metrics": finding.get("metrics")}
        for finding in checker["report"].get("findings") or []
        if isinstance(finding, Mapping)
        and finding.get("check") == "provided_comparison"
    ]
    return {
        "proposal": proposal,
        "result_summary": model_summary(result["summary"]),
        "diagnostics": model_diagnostics(result["diagnostics"]),
        "checker_status": checker["status"],
        "checker_findings": findings,
        "provided_comparison": comparison,
    }


def model_diagnostics(diagnostics: Any) -> Any:
    """The result diagnostics that a model gets: the saved diagnostics
    without the format key _AFTER_RULE (Added 2026-10-04, lstatus fix A3).
    The openings of a model session keep their bytes of before."""
    if isinstance(diagnostics, Mapping):
        return {key: value for key, value in diagnostics.items()
                if key != _AFTER_RULE}
    return diagnostics


def model_summary(summary: Any) -> Any:
    """The result summary that a model gets: the counts form without its
    "values". Added (2026-10-02, short text table): the card shows the
    values of a short text result to the person, and the model inputs stay
    as before, with no text value of the result."""
    if isinstance(summary, Mapping) and summary.get("form") == "counts":
        return {key: value for key, value in summary.items() if key != "values"}
    return summary


def conversation_facts(attempt_root: Path | str) -> dict[str, Any]:
    """The facts of one card for the card conversation, with no
    respondent value.

    Added (2026-10-01, B4b item 13). BUILD-PLAN.md section 8, item 7: the
    agent gets the card's facts. The facts are the variable, the origin and
    the reason of a card from code (task.json and the limitation of its
    unresolved proposal), the proposal, the result summary and diagnostics,
    the checker status and every finding that did not pass (check, status,
    message, metrics), as revision_context builds them, for every status. A
    card with no result or no checker gives None for those keys."""
    root = _attempt_root(attempt_root)
    variable = _attempt_variable(root)
    task = _task_record(root)
    origin = task.get("origin") if isinstance(task.get("origin"), str) else None
    proposal = _accepted_proposal(root)
    reason = None
    if origin is not None and isinstance(proposal, Mapping):
        for item in proposal.get("limitations") or []:
            if isinstance(item, Mapping) and isinstance(item.get("issue"), str):
                reason = item["issue"]
                break
    result = checker = None
    if proposal is not None:
        try:
            result = _read_result(root)
            checker = _read_checker(root)
        except ProposalReviewError:
            result = checker = None
        if result is not None and result.get("proposal_revision") \
                != _canonical_revision(proposal):
            result = checker = None
    findings = None
    if checker is not None:
        # CHANGED (2026-10-27, the card agent marks): only the findings that
        # the card shows (card_findings). Before, the talk got every
        # finding that did not pass, also the findings that the card hides.
        findings = [
            {
                "check": finding.get("check"),
                "status": finding.get("status"),
                "message": finding.get("message") or finding.get("explanation"),
                "metrics": finding.get("metrics"),
            }
            for finding in card_findings(checker)
        ]
    facts = {
        "variable": variable,
        "origin": origin,
        "reason": reason,
        "proposal": proposal,
        "result_summary": (model_summary(result.get("summary"))
                           if result is not None else None),
        "diagnostics": (model_diagnostics(result.get("diagnostics"))
                        if result is not None else None),
        "checker_status": checker["status"] if checker is not None else None,
        "checker_findings": findings,
    }
    # CHANGED (2026-10-27, the card agent marks): the safe text of a local
    # failure, which the local-failure card shows. The talk starts its
    # resolve turn with it (card_conversation.resolve_facts).
    try:
        failure = _read_local_failure(root)
    except (ProposalReviewError, OSError, ValueError):
        failure = None
    # CHANGED (2026-11-14, text weight): and its reason (_failure_reason).
    if isinstance(failure, Mapping) and isinstance(failure.get("safe_explanation"), str):
        facts["local_failure"] = failure["safe_explanation"] + _failure_reason(failure)
    # CHANGED (2026-10-27, do-file notes): the do-file notes of the variable,
    # when it has notes, so the agent keeps them when it sets the notes. A
    # file that cannot be read gives none here; the card flags it.
    try:
        notes = do_file_notes(root)
    except ProposalReviewError:
        notes = []
    if notes:
        facts["do_file_notes"] = notes
    # CHANGED (2026-10-28, second look): the record of the second look of the
    # card, with the fill's proposal of a changed card, so the talk can give
    # the fill's version back. A card with no second look has no such fact.
    looked = second_look_facts(root)
    if looked is not None:
        facts["second_look"] = looked
    return facts


# CHANGED (2026-09-29, card): the owner asked for the code "color code like
# that too". Comments are dim, Stata commands cyan, functions bold, and
# numbers and strings green. A plain screen prints no color codes.
# CHANGED (2026-10-28, code colors): the list holds the other Stata commands
# of the blocks (egen, bysort, local, quietly, sort and more), and a command
# after a prefix (capture, quietly, noisily, by and bysort with its colon)
# or after a closing brace gets the color too. Before, only the first word of
# a line got the color, so "bysort hhid: gen ..." and "capture confirm ..."
# had one cyan word or none.
_STATA_PREFIXES = frozenset({"capture", "cap", "quietly", "qui", "quie", "noisily",
                             "noi"})
_STATA_BY = frozenset({"by", "bys", "bysort"})
_STATA_COMMANDS = frozenset({
    "gen", "generate", "replace", "label", "la", "lab", "clonevar", "rename",
    "ren", "confirm", "conf", "tempvar", "tempname", "tempfile", "drop", "keep",
    "capture", "cap", "assert", "egen", "bysort", "bys", "by", "local", "loc",
    "global", "quietly", "qui", "quie", "noisily", "noi", "sort", "gsort",
    "order", "recode", "destring", "tostring", "encode", "decode", "format",
    "merge", "append", "preserve", "restore", "foreach", "forvalues", "while",
    "if", "else", "exit", "error", "display", "di", "count", "summarize", "sum",
    "tabulate", "tab", "isid", "duplicates", "levelsof", "scalar", "matrix",
    "set", "use", "save", "compress", "describe", "mvdecode", "mvencode",
    "expand", "collapse", "reshape", "xtile", "inspect", "codebook", "notes",
    "note", "char", "macro", "return", "program", "end", "putmata", "mata",
})
_CODE_TOKEN = re.compile(
    r'(?P<string>"[^"]*")|(?P<word>[A-Za-z_][A-Za-z0-9_]*)(?P<call>\()?'
    r'|(?P<number>(?<![\w.])\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?![\w.]))')
_CODE_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _command_starts(text: str) -> set[int]:
    """The columns of the command words of one Stata line: the first word,
    the word after a prefix (capture, quietly, noisily), the word after the
    colon of by or bysort, and the first word after a closing brace (Added
    2026-10-28, code colors)."""
    starts: set[int] = set()
    position = len(text) - len(text.lstrip())
    if text.startswith("}", position):
        position += 1
        position += len(text[position:]) - len(text[position:].lstrip())
    while True:
        match = _CODE_WORD.match(text, position)
        if match is None:
            return starts
        starts.add(position)
        word = match.group(0)
        if word in _STATA_PREFIXES:
            position = match.end()
            if text.startswith(":", position):
                position += 1
        elif word in _STATA_BY:
            colon = text.find(":", match.end())
            if colon < 0:
                return starts
            position = colon + 1
        else:
            return starts
        position += len(text[position:]) - len(text[position:].lstrip())


def _code_line(screen: plan_page.Screen, line: str) -> str:
    """One line of the Stata block, in color on a styled screen."""
    text = _terminal_text(line)
    if not screen.styled:
        return text
    if text.lstrip().startswith(("*", "//")):
        return screen.c("dim", text)
    starts = _command_starts(text)

    def paint(match: re.Match) -> str:
        if match.group("string") is not None or match.group("number") is not None:
            return screen.c("g", match.group(0))
        word = match.group("word")
        if match.group("call"):
            return screen.c("b", word) + "("
        if match.start() in starts and word in _STATA_COMMANDS:
            return screen.c("c", word)
        return match.group(0)

    return _CODE_TOKEN.sub(paint, text)


def _show_code(screen: plan_page.Screen, root: Path) -> None:
    """Print the saved Stata block (the key "code").

    CHANGED (2026-09-29, card): the block is in color on a styled screen.
    After the block, review_attempt shows the keys again."""
    try:
        rendered = _artifact_path(root, RENDERED_BLOCK).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        variable = _attempt_variable(root)
        name = "labor-status" if variable == VARIABLE else variable
        raise ProposalReviewError(
            f"The rendered {name} block is unreadable") from error
    for line in rendered.rstrip("\n").splitlines():
        screen.line(_code_line(screen, line))


def _decision_pointers(root: Path) -> dict[str, Any]:
    return {
        "proposal": _pointer(_artifact_path(root, "proposal.json")),
        "rendered_block": _pointer(_artifact_path(root, RENDERED_BLOCK)),
        "result": _pointer(_artifact_path(root, RESULT_RECORD)),
        "checker": _pointer(_artifact_path(root, CHECKER_RECORD)),
    }


def _failure_decision_pointers(
    root: Path,
    failure: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind retry/skip to the immutable failure stage without result pointers."""
    return {
        "proposal": _pointer(_artifact_path(root, "proposal.json")),
        "failure": _pointer(_artifact_path(root, LOCAL_FAILURE_RECORD)),
        "failure_stage": failure["stage"],
    }


def _approval_record(root: Path, *, review_acknowledged: bool,
                     decided_at_utc: str,
                     do_file_notes: Sequence[str] | None = None) -> dict[str, Any]:
    """CHANGED (2026-10-27, do-file notes): ``do_file_notes`` are the notes
    that the approval keeps (DECISION_NOTES). With no note, the record has
    no such key and keeps the bytes of before."""
    proposal, result, checker = _display_records(root)
    status = str(checker["status"])
    prepared = proposal_runtime.PreparedProposal(
        proposal=copy.deepcopy(proposal),
        validation={},
        rendered_block=_artifact_path(root, RENDERED_BLOCK).read_text(
            encoding="utf-8"
        ),
        proposal_revision=str(result["proposal_revision"]),
    )
    execution = proposal_runtime.ExecutionResult(
        # Respondent rows are deliberately not persisted. approve_result only
        # promotes the immutable proposal/report/result identities below.
        after={},
        result_revision=str(result["result_revision"]),
    )
    checked = proposal_runtime.CheckedProposal(
        prepared=prepared,
        execution=execution,
        report=copy.deepcopy(checker["report"]),
        checker_status=status,
        checker_report_revision=str(checker["checker_report_revision"]),
        result_revision=str(result["result_revision"]),
    )
    if proposal.get("variable") != VARIABLE:
        # CHANGED (2026-09-30, GEO section run): another variable has no
        # labor-age rule, so its approval is a complete result.
        approval_scope = COMPLETE_RESULT
        dependency_scope = proposal_runtime.COMPLETE_APPROVAL_SCOPE
    else:
        approval_scope = (
            COMPLETE_LSTATUS_RESULT
            if result["diagnostics"]["labor_age_gate"]["status"] == "applied"
            else LSTATUS_ROUTING_PENDING_AGE
        )
        dependency_scope = (
            proposal_runtime.COMPLETE_APPROVAL_SCOPE
            if approval_scope == COMPLETE_LSTATUS_RESULT
            else proposal_runtime.ROUTING_ONLY_APPROVAL_SCOPE
        )
    try:
        promoted = proposal_runtime.approve_result(
            checked,
            human_decision="approve",
            review_acknowledged=review_acknowledged,
            approval_scope=dependency_scope,
        )
    except proposal_runtime.PromotionError as error:
        raise ProposalReviewError(str(error)) from error
    record = {
        "schema_version": "1.0",
        "decision": "approve",
        "decided_at_utc": decided_at_utc,
        "approval_scope": approval_scope,
        **promoted,
    }
    record.update(_decision_pointers(root))
    return _with_notes(record, do_file_notes)


def save_approval(
    attempt_root: Path | str,
    *,
    review_acknowledged: bool = False,
    decided_at_utc: str | None = None,
) -> Path:
    """Save an approval after verifying all persisted proposal-stage artifacts.

    CHANGED (2026-10-27, do-file notes): the approval keeps the do-file
    notes of the variable (_notes_at_decision), so a note that changes later
    needs a new decision before it reaches the approved block."""
    root = _attempt_root(attempt_root)
    if _read_local_failure(root) is not None:
        raise ProposalReviewError("A failed local attempt cannot be approved")
    existing = _read_decision(root)
    if existing is not None and existing[0] != "skip":
        if existing[0] != "approve":
            raise ProposalReviewError("This attempt already has another human decision")
        return existing[1]
    record = _approval_record(
        root,
        review_acknowledged=review_acknowledged,
        decided_at_utc=decided_at_utc or _utc_now(),
        do_file_notes=_notes_at_decision(root),
    )
    path = _artifact_path(root, APPROVAL_RECORD)
    _write_json_immutable(path, record)
    return path


def save_retry(
    attempt_root: Path | str,
    instructions: str,
    *,
    decided_at_utc: str | None = None,
) -> Path:
    """Save instructions for a new, separately identified model attempt."""
    root = _attempt_root(attempt_root)
    instructions = str(instructions).strip()
    if not instructions:
        raise ProposalReviewError("Agent instructions cannot be blank")
    # CHANGED (2026-10-27, the card agent marks): no length cap. Owner,
    # 2026-10-26: "Don't add a check on what I'm saying." It refused a note
    # of more than 4,000 characters.
    existing = _read_decision(root)
    if existing is not None and existing[0] != "skip":
        if existing[0] == "retry" and existing[2].get("instructions") == instructions:
            return existing[1]
        raise ProposalReviewError("This attempt already has a human decision")
    failure = _read_local_failure(root)
    if failure is not None:
        _failure_retry_feedback(failure, instructions)
    if failure is None:
        _display_records(root)
        context = _decision_pointers(root)
    else:
        context = _failure_decision_pointers(root, failure)
    record = {
        "schema_version": "1.0",
        "decision": "retry",
        "decided_at_utc": decided_at_utc or _utc_now(),
        "variable": _attempt_variable(root),
        "instructions": instructions,
        **context,
    }
    if failure is not None:
        record["automatic_feedback"] = failure["safe_explanation"]
    path = _artifact_path(root, RETRY_RECORD)
    _write_json_immutable(path, record)
    return path


def _failure_retry_feedback(
    failure: Mapping[str, Any], instructions: str
) -> str:
    """Build the feedback sent to the replacement model attempt.

    CHANGED (2026-10-27, the card agent marks): no length cap. Owner,
    2026-10-26: "Don't add a check on what I'm saying." It refused a
    feedback of more than 4,000 characters."""
    # CHANGED (2026-11-14, text weight): and the reason of the failure.
    feedback = (
        f"Local validation feedback: {failure['safe_explanation']}"
        f"{_failure_reason(failure)} "
        f"Human review: {instructions}"
    )
    return feedback


def save_skip(
    attempt_root: Path | str,
    *,
    decided_at_utc: str | None = None,
) -> Path:
    """Save the person's decision to leave this accepted result unapproved.

    CHANGED (2026-10-27, do-file notes): the skip keeps the do-file notes
    of the variable, as an approval does."""
    root = _attempt_root(attempt_root)
    existing = _read_decision(root)
    if existing is not None:
        if existing[0] == "skip":
            return existing[1]
        raise ProposalReviewError("This attempt already has a human decision")
    failure = _read_local_failure(root)
    if failure is None:
        _display_records(root)
        context = _decision_pointers(root)
    else:
        context = _failure_decision_pointers(root, failure)
    record = _with_notes({
        "schema_version": "1.0",
        "decision": "skip",
        "decided_at_utc": decided_at_utc or _utc_now(),
        "variable": _attempt_variable(root),
        **context,
    }, _notes_at_decision(root))
    path = _artifact_path(root, SKIP_RECORD)
    _write_json_immutable(path, record)
    _forget_values(root)
    return path


def _forget_values(root: Path) -> None:
    """Remove the values file of the variable of one attempt, after a
    decision with no result (a skip, set to missing).

    Added (2026-11-12, saved approved values). An approval of before saved
    the values of the variable in Work/harmonization/approved-values. The
    new decision replaces that approval, so the values do not stay on the
    disk. When the approval comes back, the run saves them again."""
    import approved_values  # noqa: PLC0415 - it imports modules that import this one

    approved_values.forget(root)


# CHANGED (2026-10-26, set to missing): the keys of missing.json beside the
# pointers of a skip, and the words of the screen.
_MISSING_KEYS = frozenset({"reason", "rows", "identity"})
MISSING_DONE = "{variable} set to missing"
MISSING_NO_ROWS = ("The row count of {variable} is unknown, so the card cannot be "
                   "set to missing.")


def _missing_rows(root: Path) -> int:
    """The row count of the attempt: the total of result.json, else the row
    count of the shared payload. No value of a person is read."""
    try:
        result = _read_result(root)
    except (ProposalReviewError, OSError, ValueError):
        result = None
    summary = result.get("summary") if isinstance(result, Mapping) else None
    total = summary.get("total_rows") if isinstance(summary, Mapping) else None
    if isinstance(total, int) and not isinstance(total, bool) and total >= 0:
        return total
    shared = _shared_payload(root)
    scope = shared[0].get("scope") if shared is not None else None
    count = scope.get("row_count") if isinstance(scope, Mapping) else None
    if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
        return count
    raise ProposalReviewError(MISSING_NO_ROWS.format(variable=_attempt_variable(root)))


@lru_cache(maxsize=256)
def blank_revision(variable: str, rows: int) -> str:
    """The result revision of a column of ``rows`` blank rows. The run reads
    it often, so it is computed once for each variable and row count."""
    try:
        from . import proposal_executor  # noqa: PLC0415
    except ImportError:
        import proposal_executor  # noqa: PLC0415 - it does not import this module
    return proposal_executor._result_revision([None] * rows, variable)


def _missing_identity(root: Path, rows: int) -> dict[str, Any]:
    """The identity of an all-missing result of ``rows`` rows. It has the
    keys of an approval identity, so the store of the run takes it as a
    complete approval."""
    proposal = _accepted_proposal(root)
    if proposal is None:
        raise ProposalReviewError("The attempt has no accepted proposal")
    variable = _attempt_variable(root)
    return {
        "survey_id": proposal.get("survey_id"),
        "input_revision": copy.deepcopy(proposal.get("input_revision")),
        "shared_payload_sha256": proposal.get("shared_payload_sha256"),
        "result_revision": blank_revision(variable, rows),
        "approval_scope": proposal_runtime.COMPLETE_APPROVAL_SCOPE,
    }


def _check_missing_record(root: Path, record: Mapping[str, Any]) -> None:
    rows = record.get("rows")
    if record.get("reason") != MISSING_REASON or not isinstance(rows, int) \
            or isinstance(rows, bool) or rows < 0 \
            or record.get("identity") != _missing_identity(root, rows):
        raise ProposalReviewError("missing.json is not the record of a missing result")


def missing_identity(attempt_root: Path | str) -> dict[str, Any] | None:
    """The identity of the all-missing result of an attempt that the person
    set to missing, or None for another attempt (Added 2026-10-26, set to
    missing)."""
    root = _attempt_root(attempt_root)
    state = inspect_attempt(root)
    if state.decision != "missing" or state.next_action != "complete" \
            or state.decision_path is None:
        return None
    return dict(_read_json(state.decision_path)["identity"])


def missing_values(attempt_root: Path | str) -> tuple[list[Any], dict[str, Any]] | None:
    """(the all-missing column, its identity) of an attempt that the person
    set to missing, or None for another attempt. The column holds no value
    of a person: every row is blank."""
    root = _attempt_root(attempt_root)
    state = inspect_attempt(root)
    if state.decision != "missing" or state.decision_path is None:
        return None
    record = _read_json(state.decision_path)
    return [None] * int(record["rows"]), dict(record["identity"])


def save_missing(
    attempt_root: Path | str,
    *,
    decided_at_utc: str | None = None,
) -> Path:
    """Save the person's decision that the variable is missing in this survey.

    Added (2026-10-26, set to missing). The record keeps the pointers of a
    skip, the reason MISSING_REASON, the row count and the identity of the
    all-missing result. A card with a skip can get it. A card with an
    approval or a retry cannot: its new decision goes in a copy (the review
    at the end of the run). It makes no model call.

    CHANGED (2026-10-27, do-file notes): the decision keeps the do-file
    notes of the variable, as an approval does."""
    root = _attempt_root(attempt_root)
    existing = _read_decision(root)
    if existing is not None and existing[0] != "skip":
        if existing[0] == "missing":
            return existing[1]
        raise ProposalReviewError("This attempt already has another human decision")
    failure = _read_local_failure(root)
    if failure is None:
        _display_records(root)
        context = _decision_pointers(root)
    else:
        context = _failure_decision_pointers(root, failure)
    rows = _missing_rows(root)
    record = _with_notes({
        "schema_version": "1.0",
        "decision": "missing",
        "decided_at_utc": decided_at_utc or _utc_now(),
        "variable": _attempt_variable(root),
        **context,
        "reason": MISSING_REASON,
        "rows": rows,
        "identity": _missing_identity(root, rows),
    }, _notes_at_decision(root))
    path = _artifact_path(root, MISSING_RECORD)
    _write_json_immutable(path, record)
    _forget_values(root)
    return path


# ---------------------------------------------------------------------------
# the do-file notes of a variable (2026-10-27, do-file notes)
# ---------------------------------------------------------------------------
#
# Added (2026-10-27, do-file notes). Owner, 2026-10-27: "in the spawn agent, I
# should be able to say, hey, add this comment on the do file. Not say or log
# that it was done by me... I just want to put all the caveats in that
# coding. Let's say we have a missing variable. I want to add it a caveat in
# the do file as a note." The talk of [s] saves the caveats of the person in
# one file of the variable (DO_FILE_NOTES, beside current.json). The card
# shows each caveat in NOTES ("do-file note: <caveat>"). The export writes
# each one as "* Note: <caveat>" in the block of the variable: an approved
# block of a model or of code, and the placeholder of a variable that is set
# to missing, skipped or has no approval. The file holds the safe text of
# each note (template_adapter.safe_note) and no name of a person.
#
# One file for every kind of card is the simplest path: a new attempt, a
# reopened card and a carried card keep the notes with no copy step, and a
# variable with no proposal block has them too. A note never changes a saved
# block, and the candidate shows each note as its own comment line.
#
# CHANGED (2026-10-27, do-file notes, check round 1): the decision keeps the
# notes. An approval, a skip and a decision to set to missing copy the notes
# that the card showed into their record (DECISION_NOTES), and the export
# writes the notes of the decision (decision_notes). So a note that changes
# after a decision reaches the block only with a new decision on a new
# attempt, and export.json pins the decision record. The notes file of the
# variable holds the notes for the next decision, and the export writes it
# only for a variable with no decision. The end of input on a reopened card
# gives back the notes of the decision of before (section_run keep_before).
# Before, the export read the notes file, so a note of a reopened card that
# the person left with no decision went into the old approved block.

DO_FILE_NOTES = "do-file-notes.json"
DO_FILE_NOTE = DO_FILE_TAG + ": "
NOTES_UNREADABLE = "The do-file notes of this variable cannot be read."
NOTES_INVALID = "{name} has invalid do-file notes"


def notes_path(attempt_root: Path | str) -> Path | None:
    """The do-file notes file of the variable of a card attempt, or None for
    a folder that is no attempt of a variable folder
    (<harmonization>/variables/<variable>/attempts/<attempt>)."""
    root = Path(attempt_root)
    if root.parent.name != "attempts" or not root.parent.parent.name:
        return None
    return root.parent.parent / DO_FILE_NOTES


def variable_notes_path(harmonization_root: Path | str, variable: str) -> Path:
    """The do-file notes file of ``variable`` under the harmonization
    folder of a survey."""
    return Path(harmonization_root) / "variables" / str(variable) / DO_FILE_NOTES


def clean_note(text: Any) -> str:
    """The note as the do-file writes it: one line, no control character, a
    space in place of each text that could end or open a Stata comment, and
    no text cut (template_adapter.safe_note)."""
    try:
        from . import template_adapter  # noqa: PLC0415
    except ImportError:
        import template_adapter  # noqa: PLC0415
    return template_adapter.safe_note(text)


def read_notes(path: Path | str) -> list[str]:
    """The do-file notes of one notes file, in order. [] when the file does
    not exist. A file that is no notes record raises ProposalReviewError."""
    path = Path(path)
    if not path.exists():
        return []
    if _link_like(path) or not path.is_file():
        raise ProposalReviewError(NOTES_UNREADABLE)
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as error:
        raise ProposalReviewError(NOTES_UNREADABLE) from error
    notes = record.get("notes") if isinstance(record, dict) else None
    if not isinstance(record, dict) or record.get("schema_version") != "1.0" \
            or not isinstance(notes, list) \
            or not all(isinstance(note, str) for note in notes):
        raise ProposalReviewError(NOTES_UNREADABLE)
    return [text for note in notes if (text := clean_note(note))]


def do_file_notes(attempt_root: Path | str) -> list[str]:
    """The do-file notes of the variable of a card attempt ([] for a folder
    that is no attempt of a variable folder)."""
    path = notes_path(attempt_root)
    return [] if path is None else read_notes(path)


def save_do_file_notes(attempt_root: Path | str, notes: Sequence[Any]) -> Path:
    """Save the whole list of the do-file notes of the variable of a card
    attempt: the safe text of each note, each once, in order. An empty list
    keeps a file with no note. It makes no model call."""
    path = notes_path(attempt_root)
    if path is None or not path.parent.is_dir():
        raise ProposalReviewError("This card has no variable folder for do-file notes.")
    if path.exists() and (_link_like(path) or not path.is_file()):
        raise ProposalReviewError(NOTES_UNREADABLE)
    cleaned = list(dict.fromkeys(text for note in notes if (text := clean_note(note))))
    content = _canonical_json({"schema_version": "1.0", "variable": path.parent.name,
                               "notes": cleaned})
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        file_retry.replace(temporary, path)
    finally:
        file_retry.remove(temporary)
    return path


def _notes_at_decision(root: Path) -> list[str]:
    """The do-file notes that a decision keeps: the notes of the variable,
    which the card showed. A notes file that cannot be read gives [] here,
    so the decision is saved; the card flagged the file, and the export
    flags the difference (Added 2026-10-27, do-file notes). Each note comes
    once, as _pinned_notes reads it."""
    try:
        return list(dict.fromkeys(do_file_notes(root)))
    except ProposalReviewError:
        return []


def _with_notes(record: dict[str, Any], notes: Sequence[str] | None) -> dict[str, Any]:
    """``record`` with the do-file notes of the decision (DECISION_NOTES)
    when there are notes. With no note it adds nothing, so the record keeps
    the bytes of before (Added 2026-10-27, do-file notes)."""
    if notes:
        record[DECISION_NOTES] = list(notes)
    return record


def _pinned_notes(name: str, record: Mapping[str, Any]) -> list[str] | None:
    """The do-file notes that one decision record keeps, or None for a
    record with none (also every record of before 2026-10-27). A value that
    is no list of safe note texts, each once, raises ProposalReviewError
    (Added 2026-10-27, do-file notes)."""
    if DECISION_NOTES not in record:
        return None
    notes = record[DECISION_NOTES]
    if not isinstance(notes, list) or not notes \
            or not all(isinstance(note, str) and note and clean_note(note) == note
                       for note in notes) \
            or len(set(notes)) != len(notes):
        raise ProposalReviewError(NOTES_INVALID.format(name=name))
    return list(notes)


def decision_notes(attempt_root: Path | str) -> list[str] | None:
    """The do-file notes that the decision of an attempt keeps: an
    approval, a decision to set to missing, or a skip. [] for a decision
    with no note, also a decision of before 2026-10-27. None for an attempt
    with no such decision. A decision that cannot be read raises
    ProposalReviewError (Added 2026-10-27, do-file notes)."""
    found = _read_decision(_attempt_root(attempt_root))
    if found is None or found[0] == "retry":
        return None
    return list(found[2].get(DECISION_NOTES) or [])


def notes_stamp(attempt_root: Path | str) -> str | None:
    """The sha256 of the do-file notes file of the card, or None when it
    does not exist, so a card can show again after a talk that changed the
    notes."""
    path = notes_path(attempt_root)
    try:
        return _sha256(path) if path is not None and path.is_file() else None
    except (OSError, ProposalReviewError):
        return None


def reference_note_lines(attempt_root: Path | str) -> list[str]:
    """The NOTES lines of the match record of a card attempt
    (reference_payload.MATCH_NAME): the note of the agent, the extent of the
    match, one sentence for each difference and the version check. A flag of
    the record is a FlagNote. [] for an attempt with no record, so the card
    of a run with no reference does not change. Added (2026-11-12, reference
    payload)."""
    import reference_payload  # noqa: PLC0415

    # CHANGED (2026-11-12, section 10): a second-job card also names the
    # primary card that it was built from, and flags a primary card that
    # changed after (reference_payload.primary_lines). The match record of
    # such a card has the primary card as its reference.
    record = reference_payload.read_record(attempt_root)
    lines = reference_payload.card_lines(record) if record is not None else []
    try:
        lines = lines + reference_payload.primary_lines(attempt_root)
    except (OSError, ValueError):
        pass
    return [FlagNote(text) if kind == "flag" else text for kind, text in lines]


def do_file_note_lines(attempt_root: Path | str) -> list[str]:
    """The NOTES lines of the do-file notes of a card: "do-file note:
    <caveat>" for each note, or one flag when the file cannot be read."""
    try:
        return [DO_FILE_NOTE + note for note in do_file_notes(attempt_root)]
    except ProposalReviewError:
        return [FlagNote(NOTES_UNREADABLE)]


# ---------------------------------------------------------------------------
# the lines of a second look (2026-10-28, second look)
# ---------------------------------------------------------------------------
#
# Added (2026-10-28, second look). Owner, 2026-10-28: "Yes, good Lets try to
# do everything" and "If the gap is driven by valid inclusions, then we need
# to accommodate those in our harmonization. If they are based on some
# assumptions or definitions, then we need to flag them." The second look
# (second_look.py) writes SECOND_LOOK_FILE into the attempt of the card: the
# new attempt of a changed card, or the fill's attempt of a card that it kept
# or that it did not finish. NOTES starts with its lines. Each judgment call
# of the second look is a limitation of its proposal, so the card shows it
# as a "limit" line and the do-file writes it as a "* Note:" line. These
# lines are for the card only, and the do-file gets none of them.

SECOND_LOOK_FILE = "second-look.json"
SECOND_LOOK_CHANGED = "changed"
SECOND_LOOK_KEPT = "kept"
SECOND_LOOK_STOPPED = "stopped"
# CHANGED (2026-10-28, second look follow-up): the lines use short plain
# words, as a harmonizer writes them. Owner, 2026-10-28: "Avoid ai sounding
# comments or prose." They were "second look changed this card", "second look
# kept this card: {reason}", "second look stopped: {stop}. The fill's
# proposal stays." and "the second look cites no question or data fact for
# this change".
SECOND_LOOK_UNCITED = "no question, page or data fact backs this change"
SECOND_LOOK_CHANGE = "changed on a second look"
SECOND_LOOK_KEEP = "kept on a second look: {reason}"
# Added (2026-11-14, ILO approach): the end of the NOTES line of a card that
# shows the block ILO, and of a change that uses the ILO approach.
SECOND_LOOK_ILO_ASIDE = "; the ILO approach is set aside (block ILO)"
SECOND_LOOK_ILO_USED = "the ILO approach agrees with the GLD definition"
SECOND_LOOK_STOP = "second look did not finish ({stop}). The fill's coding stays."
# The label of the line of the figure that the data can recreate (Added
# 2026-10-28, second look follow-up).
SECOND_LOOK_RECREATED = "recreated"
# The words of the kind of cause, for the line "cause". A keep for an
# assumption or a definition takes its words from second_look_definition.
SECOND_LOOK_CAUSES = {
    "valid_inclusion": "people that the fill left out, who belong here by the "
                       "questions and the data",
    "implied_answer": "the value that the skip of the questionnaire implies",
    "other_fault": "a mistake in the fill's coding",
    "assumption_or_definition": "a definition or an assumption of ILOSTAT that our "
                                "coding does not use",
    "total_gap": ("our people aged 15 and older differ from the ILOSTAT population, so "
                  "the weights or the ages may explain the gap"),
    "true_result": "the numbers are right",
    "no_fix": "nothing in the documents or the data fixes it",
}
# CHANGED (2026-10-28, second look follow-up): a keep for an assumption or a
# definition gets its own true words. The line said "an assumption or a
# definition of ILOSTAT, which the second look flagged with a do-file note"
# for every such keep, also for a keep with no ILOSTAT gap (a flag of the
# lens) and for a keep whose note code could not add.
SECOND_LOOK_DEFINITION = {
    (True, True): "a definition or an assumption of ILOSTAT that our coding does not "
                  "use. The do-file notes it",
    (True, False): "a definition or an assumption of ILOSTAT that our coding does not "
                   "use",
    (False, True): "a definition or an assumption of the published figures that our "
                   "coding does not use. The do-file notes it",
    (False, False): "a definition or an assumption of the published figures that our "
                    "coding does not use",
}


def second_look_definition(record: Mapping[str, Any]) -> str:
    """The words of a keep for an assumption or a definition: ILOSTAT when an
    ILOSTAT gap started the second look, else the published figures, and
    the do-file note only when code added it (Added 2026-10-28, second look
    follow-up)."""
    ilostat = any(isinstance(item, Mapping) and item.get("kind") == "ilostat_gap"
                  for item in record.get("triggers") or [])
    noted = isinstance(record.get("note"), str) and bool(record["note"].strip())
    return SECOND_LOOK_DEFINITION[(ilostat, noted)]


# The kinds of a keep that give the flag mark (the others give a plain line).
_FLAGGED_KEEPS = frozenset({"assumption_or_definition", "total_gap", "no_fix"})


def second_look_record(attempt_root: Path | str) -> dict[str, Any] | None:
    """SECOND_LOOK_FILE of an attempt, or None when it has none or it
    cannot be read."""
    try:
        path = _artifact_path(Path(attempt_root), SECOND_LOOK_FILE)
        if not path.is_file():
            return None
        record = _read_json(path)
    except (ProposalReviewError, OSError, ValueError):
        return None
    return record if record.get("schema_version") == "1.0" else None


def _second_look_total(check: Mapping[str, Any]) -> str:
    """One total check of a second look in plain words (the words of
    second_look.total_words)."""
    try:
        from . import second_look  # noqa: PLC0415
    except ImportError:
        import second_look  # noqa: PLC0415
    return second_look.total_words(check)


def second_look_lines(attempt_root: Path | str) -> list[str]:
    """The NOTES lines of the second look of a card, first in NOTES, or []
    for a card with no second look.

    A changed card has the flag SECOND_LOOK_CHANGE, with the verdict of an
    ILOSTAT gap, then found, recreated, cause, change, before and after, the
    total check of an ILOSTAT gap, and one flag for the changed parts that
    cite no question or data fact. A kept card has SECOND_LOOK_KEEP with its
    reason, with the flag mark for an assumption or a definition, a total
    gap or no fix, then found, recreated, cause and the total check. A
    second look that did not finish gives one dim line. Each text holds
    names, codes, labels, shares, counts and fixed words only.

    CHANGED (2026-10-28, second look follow-up): the line "recreated" and
    the words of a keep for an assumption or a definition
    (second_look_definition)."""
    record = second_look_record(attempt_root)
    if record is None:
        return []
    outcome = record.get("outcome")
    found = [_terminal_text(text).strip() for text in record.get("found") or []
             if isinstance(text, str) and text.strip()]
    kind = record.get("cause_kind")
    ilostat = any(isinstance(item, Mapping) and item.get("kind") == "ilostat_gap"
                  for item in record.get("triggers") or [])
    totals = [check for check in record.get("totals") or [] if isinstance(check, Mapping)]
    notes: list[str] = []
    if outcome == SECOND_LOOK_STOPPED:
        stop = _terminal_text(record.get("stop")).strip() or "it did not finish"
        return [DimNote(SECOND_LOOK_STOP.format(stop=stop))]
    # CHANGED (2026-11-14, ILO approach): a change for a valid inclusion of
    # an ILOSTAT gap uses the ILO approach, and the line says so. A keep that
    # sets the approach aside names the block ILO.
    import ilo_approach  # noqa: PLC0415 - it imports this module

    if outcome == SECOND_LOOK_CHANGED:
        verdict = _terminal_text(record.get("verdict")).strip()
        words = [verdict] if verdict else []
        if ilostat and kind == "valid_inclusion":
            words.append(SECOND_LOOK_ILO_USED)
        notes.append(FlagNote(SECOND_LOOK_CHANGE + (": " + "; ".join(words) if words else "")))
    elif outcome == SECOND_LOOK_KEPT:
        reason = _terminal_text(record.get("reason")).strip()
        verdict = _terminal_text(record.get("verdict")).strip()
        line = SECOND_LOOK_KEEP.format(reason=reason or "no reason")
        if verdict:
            line = f"{line} ({verdict})"
        try:
            accepted = _accepted_proposal(Path(attempt_root))
        except (ProposalReviewError, OSError, ValueError):
            accepted = None
        if ilo_approach.shown(record, accepted) is not None:
            line += SECOND_LOOK_ILO_ASIDE
        notes.append(FlagNote(line) if kind in _FLAGGED_KEEPS else line)
    else:
        return []
    if found:
        notes.append("found: " + " ".join(found))
    # CHANGED (2026-10-28, second look follow-up): the figure that the data
    # can recreate under the ILOSTAT definition, with its way (step 2 of the
    # owner's procedure), when the second look gave it.
    recreated = _terminal_text(record.get(SECOND_LOOK_RECREATED)).strip()
    if recreated:
        notes.append(f"{SECOND_LOOK_RECREATED}: {recreated}")
    cause = _terminal_text(record.get("cause")).strip()
    words = SECOND_LOOK_CAUSES.get(kind) if isinstance(kind, str) else None
    if kind == "assumption_or_definition":
        words = second_look_definition(record)
    if words and cause:
        notes.append(f"cause: {words}: {cause}")
    elif words:
        notes.append(f"cause: {words}")
    elif cause:
        notes.append(f"cause: {cause}")
    if outcome == SECOND_LOOK_CHANGED:
        change = _terminal_text(record.get("change")).strip()
        if change:
            notes.append("change: " + change)
        before = _terminal_text(record.get("before")).strip()
        after = _terminal_text(record.get("after")).strip()
        if before:
            notes.append("before: " + before)
        if after:
            notes.append("after: " + after)
    if ilostat:
        for check in record.get("totals_after") or totals:
            if not isinstance(check, Mapping):
                continue
            text = "total: " + _second_look_total(check)
            notes.append(FlagNote(text) if check.get("status") == "different" else text)
    uncited = [str(part) for part in record.get("uncited") or [] if isinstance(part, str)]
    if uncited:
        notes.append(FlagNote(f"{SECOND_LOOK_UNCITED}: {', '.join(uncited)}"))
    fault = _terminal_text(record.get("note_fault")).strip()
    if fault:
        notes.append(FlagNote(fault))
    # CHANGED (2026-11-14, ILO approach): the fault line of an ILO approach
    # that code could not compute.
    approach = record.get(ilo_approach.FIELD)
    fault = _terminal_text(approach.get("fault") if isinstance(approach, Mapping) else "")
    if fault.strip():
        notes.append(FlagNote("ILO approach: " + fault.strip()))
    return notes


def _with_second_look(root: Path, notes: list[str]) -> list[str]:
    """The notes with the lines of the second look first (Added 2026-10-28,
    second look)."""
    return [*second_look_lines(root), *notes]


def second_look_facts(attempt_root: Path | str) -> dict[str, Any] | None:
    """The fact second_look of the card talk ([s]): the record of the
    second look with no ILOSTAT table, and the fill's proposal of a changed
    card, so the talk can give the fill's version back. None for a card
    with no second look (Added 2026-10-28, second look)."""
    root = Path(attempt_root)
    record = second_look_record(root)
    if record is None:
        return None
    facts = {key: value for key, value in record.items() if key != "before_ilostat"}
    fill = record.get("fill_attempt")
    if record.get("outcome") in {SECOND_LOOK_CHANGED, SECOND_LOOK_KEPT} \
            and isinstance(fill, str) and fill != root.name \
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", fill):
        try:
            facts["fill_proposal"] = _accepted_proposal(root.parent / fill)
        except (ProposalReviewError, OSError, ValueError):
            facts["fill_proposal"] = None
    return facts


def render_failed_review(screen: plan_page.Screen, attempt_root: Path | str) -> None:
    """Print the safe, value-free facts for one failed local attempt.

    CHANGED (2026-10-27, do-file notes): a NOTES block with the do-file
    notes of the variable comes before the failure, when it has notes."""
    root = _attempt_root(attempt_root)
    proposal = _accepted_proposal(root)
    failure = _read_local_failure(root)
    if (proposal is None or failure is None
            or not _artifact_path(root, "acceptance.json").is_file()):
        raise ProposalReviewError(
            "The local failure is not ready for human review"
        )
    variable = _attempt_variable(root)
    # CHANGED (2026-10-02, card titles): the short title of the variable.
    card_box(screen, proposal.get("survey_id") or "survey", [variable])
    _reuse_assessment_block(screen, root)
    notes = do_file_note_lines(root)
    if notes:
        _block(screen, "NOTES", notes_lines(screen, notes))
    screen.rule("local failure")
    screen.mark(
        "fail",
        "The accepted proposal stopped before checked review was completed",
        whole=True,
    )
    screen.line(f"Stage: {_words(failure['stage'])}")
    screen.line(f"Exception type: {_terminal_text(failure['error_type'])}")
    screen.line(f"Reason code: {_terminal_text(failure['error_code'])}")
    _wrapped(screen, failure["safe_explanation"])
    # CHANGED (2026-11-14, text weight): the reason, when the receipt has one.
    if _failure_reason(failure):
        _wrapped(screen, failure[_FAILURE_REASON_KEY])
    screen.dim("Approval is unavailable because there is no complete checked result.")


def review_failed_attempt(
    attempt_root: Path | str,
    *,
    screen: plan_page.Screen,
    billable: bool = True,
    converse: Callable[[Path], bool] | None = None,
    talk_first: bool = False,
    lister: bool = False,
) -> ReviewDecision:
    """Review a local failure and durably request a retry or skip it for now.

    CHANGED (2026-11-20, the review key): with ``lister``, the keys end with
    "[r] review the cards". The answer r saves nothing and returns the
    decision LIST_OUTCOME. False changes nothing.

    CHANGED (2026-10-20, the waiting cards): ``billable`` False shows [s]
    with no "(billable)", because the retry of this card makes no model
    call (section_run, spawn_billable).

    CHANGED (2026-10-27, the card agent marks): ``converse`` is the card
    talk that the run gives, or None. With a talk, [s] opens it, and the
    talk starts the resolve turn at once with the safe failure text as its
    issue (design section 5.3). CHANGED (2026-11-12, chat box first): the
    chat box comes first, and an empty Enter in it starts the resolve turn
    (card_conversation.talk). A revised proposal returns "revised". With
    None, [s] keeps the note and the retry of before.

    CHANGED (2026-11-02, the general agent): with ``talk_first`` and a
    talk, the first pass of the keys acts as [s] with no question, because
    the person asked for a change in the chat of the general agent. The key
    row comes after the talk. False changes nothing."""
    root = _attempt_root(attempt_root)
    failure = _read_local_failure(root)
    if failure is None:
        raise ProposalReviewError("This attempt has no local failure to review")
    state = inspect_attempt(root)
    if state.next_action == "complete":
        instructions = None
        if state.decision == "retry" and state.decision_path is not None:
            record = _read_json(state.decision_path)
            instructions = record.get("instructions")
            automatic = record.get("automatic_feedback")
            if isinstance(automatic, str) and automatic:
                instructions = _failure_retry_feedback(failure, instructions)
        return ReviewDecision(
            state.decision or "none", state.decision_path, instructions,
            failed_attempt=True,
        )
    if state.next_action != "failure_review":
        raise ProposalReviewError(
            "The local failure is not ready for human review"
        )
    render_failed_review(screen, root)

    keys = _key_row(screen, approvable=False, code=False, billable=billable,
                    lister=lister)
    prompt = _key_prompt(screen, _attempt_variable(root))
    # CHANGED (2026-11-02, the general agent): the talk opens first.
    pending = talk_first and converse is not None
    while True:
        if pending:
            pending = False
            answer = "s"
        else:
            screen.blank()
            screen.line(keys)
            # CHANGED (2026-10-15, reply style): the key question and the
            # note question have the question color of theme.py (cyan).
            answer = screen.ask(prompt, color=QUESTION_COLOR)
        if converse is not None and answer is not None \
                and answer.strip().casefold() == "s":
            # CHANGED (2026-10-27, do-file notes): the card shows again after
            # a talk that changed the do-file notes.
            notes = notes_stamp(root)
            if converse(root):
                return ReviewDecision("revised", None, failed_attempt=True)
            if notes_stamp(root) != notes:
                render_failed_review(screen, root)
            continue
        if answer is not None and answer.strip().casefold() == "s":
            answer = screen.ask(_NOTE_PROMPT, color=QUESTION_COLOR)
            # CHANGED (2026-10-04, lstatus fix A1, F5): a note with no
            # printable character is no note, as on the review card.
            if answer is not None and not _terminal_text(answer).strip():
                continue
            key = "s"
        else:
            key = None if answer is None else answer.strip().casefold()
        if answer is None:
            screen.end_prompt_line()
            screen.dim("No failure review decision was saved.")
            return ReviewDecision("none", None, failed_attempt=True)
        if lister and key in LIST_ANSWERS:
            return ReviewDecision(LIST_OUTCOME, None, failed_attempt=True)
        if key in {"a", "approve"}:
            screen.mark(
                "fail", "A failed local attempt cannot be approved.", whole=True
            )
            continue
        if key in {"k", "skip", "skip for now"}:
            path = save_skip(root)
            screen.mark("flag", "Local failure skipped for now", whole=True)
            return ReviewDecision("skip", path, failed_attempt=True)
        # CHANGED (2026-10-26, set to missing): [m] on the local-failure
        # card, as on every card that shows [k].
        if key in {"m", "missing", "set to missing"}:
            try:
                path = save_missing(root)
            except ProposalReviewError as error:
                screen.mark("fail", _terminal_text(error), whole=True)
                continue
            screen.mark("done", MISSING_DONE.format(variable=_attempt_variable(root)),
                        whole=True)
            return ReviewDecision("missing", path, failed_attempt=True)
        if key == "s":
            instructions = answer.strip()
            try:
                path = save_retry(root, instructions)
            except ProposalReviewError as error:
                screen.mark("fail", _terminal_text(error), whole=True)
                continue
            screen.mark("flag", "Agent revision requested", whole=True)
            feedback = _failure_retry_feedback(failure, instructions)
            return ReviewDecision(
                "retry", path, feedback, failed_attempt=True
            )


def _decide_pair(screen: plan_page.Screen, pair: VersionPair | None, *,
                 approve: bool, missing: bool = False) -> None:
    """Save the decision of the partner card for the version of the pair.

    Added (2026-10-04, build D2b). Owner, 2026-10-04: "1 2 6 7 ... I think
    pretty much they are all important". [a] approves a version result that
    can be approved (pass or review: the [a] is its acknowledgement). [k]
    skips the version attempt. A version that cannot be approved, and a
    pair with no version attempt, keep their own card.

    CHANGED (2026-10-26, set to missing): ``missing`` sets the version to
    missing too, after [m] on the partner card."""
    if pair is None or pair.attempt is None:
        return
    if missing:
        save_missing(pair.attempt)
        screen.mark("done", MISSING_DONE.format(variable=pair.variable), whole=True)
        return
    if not approve:
        save_skip(pair.attempt)
        screen.mark("flag", f"{pair.variable} skipped for now", whole=True)
        return
    if not pair.decided_with_partner:
        screen.mark("flag", f"{pair.variable} keeps its own card: approval is "
                    "unavailable for its result", whole=True)
        return
    save_approval(pair.attempt, review_acknowledged=pair.status == "review")
    screen.mark("done", f"{pair.variable} approved", whole=True)


def review_attempt(
    attempt_root: Path | str,
    *,
    screen: plan_page.Screen,
    converse: Callable[[Path], bool] | None = None,
    pair: VersionPair | None = None,
    billable: bool = True,
    talk_first: bool = False,
    lister: bool = False,
) -> ReviewDecision:
    """Show one checked lstatus routing result and save one typed decision.

    CHANGED (2026-11-20, the review key): with ``lister``, the keys end with
    "[r] review the cards". The answer r saves nothing, also for the version
    of a pair, and returns the decision LIST_OUTCOME. The run then shows the
    list of the cards. False changes nothing.

    CHANGED (2026-11-02, the general agent): with ``talk_first`` and a
    ``converse`` callback, the first pass of the keys acts as [s] with no
    question, because the person asked for a change in the chat of the
    general agent. The card shows first, then the talk, then the key row.
    False changes nothing. Owner, 2026-11-02: "lets add the general
    harmonizaton agent, with lots of capabilities, to edit do fies and go
    back to previous cards".

    CHANGED (2026-10-20, the waiting cards): ``billable`` False shows [s]
    with no "(billable)", because [s] on this card makes no model call. The
    run decides it for every card (section_run, spawn_billable). Owner,
    2026-10-20, issue 4 option B: "Yes do this".

    CHANGED (2026-10-04, build D2b, item 6 of BUILD-PLAN.md section D: "The
    version pairs on one card"): ``pair`` is the version that code sets for
    the card of industrycat_isic or occup_isco. Owner, 2026-10-04: "1 2 6 7
    ... I think pretty much they are all important". The card shows the
    version, [c] shows the block of the partner and then the block of the
    version, [a] approves the partner and then the version (one decision),
    and [k] skips both. A version result that cannot be approved is not
    approved, and it keeps its own card. With no version attempt
    (``pair.attempt`` None), the keys decide the partner only.

    The keys are the card's (2026-09-21): [a] approve, [s] spawn agent, [k]
    skip and [c] show the harmonization code. [s] asks one line for the note
    and records a retry request for the survey controller; this function
    never starts a billable session itself. Any other answer asks again.  End-of-input leaves
    the attempt at the review stage so the same screen can be resumed later.

    CHANGED (2026-10-01, B4b item 15): [a] approves a pass or review result
    at once. The "Type reviewed" prompt is gone; the [a] answer is the
    acknowledgement of a review result, so approval.json keeps
    ``review_acknowledged`` true (decision B4b-D2). The spec: "The
    "Type reviewed" prompt goes away."

    CHANGED (2026-10-01, B4b item 13): when the run gives ``converse``, [s]
    opens the card conversation (card_conversation.talk) in place of the
    note. True (the agent's revised proposal was accepted) returns
    ReviewDecision("revised", None); False shows the key row again. With
    no callback, [s] asks for the note as before. Owner, 2026-10-01: "lets
    just do A... then that convesatoin agent can also revise the proposal".

    CHANGED (2026-10-03, compare): the card shows again when the
    conversation recorded comparison rows (comparison.json changed). On a
    card that keeps the note (the lstatus card), a note that asks to compare
    (benchmark_tools.compare_only) runs ``compare(root, note)`` in place of
    the retry, when the run gives it: no retry is saved, so the proposal and
    the approval state do not change, and the card shows again with its
    COMPARE rows. Owner, 2026-10-03: "so i can ask it, can you compare our
    estimates with the official report or ILOSTAT?".

    CHANGED (2026-10-04, lstatus fix A1): the run gives the lstatus card a
    ``converse`` callback too, so it passes no ``compare`` now. The
    parameter stays for a direct call. On a card that keeps the note, a
    note with no printable character (an Escape and Enter) is no note.

    CHANGED (2026-10-08, no word triggers): the parameter ``compare`` is
    gone. It chose the comparison by the words of the note (a word of
    compare or benchmark), and no caller passed it. Every [s] note is the
    retry of before. Owner, 2026-10-08: "please no word triggers...".
    """
    root = _attempt_root(attempt_root)
    state = inspect_attempt(root)
    if state.next_action != "review":
        if state.next_action == "complete":
            instructions = None
            approval_scope = None
            if state.decision == "retry" and state.decision_path is not None:
                instructions = _read_json(state.decision_path).get("instructions")
            elif state.decision == "approve" and state.decision_path is not None:
                approval_scope = _read_json(state.decision_path).get("approval_scope")
            return ReviewDecision(state.decision or "none", state.decision_path,
                                  instructions, approval_scope)
        raise ProposalReviewError(
            f"The {_attempt_variable(root)} attempt is not ready for review; "
            f"next action: {state.next_action}"
        )
    render_review(screen, root, pair)
    checker = _read_checker(root)
    assert checker is not None
    status = checker["status"]
    variable = _attempt_variable(root)
    # CHANGED (2026-09-30, B1 run loop): an unresolved card has the keys [s]
    # and [k] only. Spec R6: "No [a] and no [c]."
    unresolved = _unresolved_proposal(root)
    # CHANGED (2026-10-01, B2 new constructions): a card computed by code
    # (task.json origin code_built) has the keys [a] [k] [c] and no [s],
    # because no model is involved (decision B2-D14). "s" asks again.
    by_code = _task_record(root).get("origin") == CODE_BUILT
    # CHANGED (2026-10-05, the minimum ages from the data): the card of a
    # minimum age from the data (the operation data_minimum) keeps [s] when
    # the run gives it a conversation, so the person can give a documented
    # age. A documented age wins. Every other card from code keeps no [s],
    # also when a callback is given (decision B2-D14).
    # CHANGED (2026-10-27, the card agent marks): every card from code
    # opens the talk when the run gives one, so the value or the rule of the
    # person wins over the result of code. A card from code with no talk
    # keeps CODE_BUILT_NO_SPAWN.
    talks = converse is not None

    keys = _key_row(screen, approvable=status in {"pass", "review"}
                    and not unresolved, code=not unresolved,
                    spawn=not by_code or talks, billable=billable,
                    lister=lister)
    # CHANGED (2026-11-02, the general agent): the talk opens first.
    pending = talk_first and talks
    while True:
        if pending:
            pending = False
            answer = "s"
        else:
            screen.blank()
            screen.line(keys)
            answer = screen.ask(_key_prompt(screen, variable),
                                color=QUESTION_COLOR)
        if by_code and not talks and answer is not None \
                and answer.strip().casefold() in {"s", "spawn"}:
            screen.mark("fail", CODE_BUILT_NO_SPAWN, whole=True)
            continue
        # CHANGED (2026-10-01, B4b item 13): the card conversation.
        if converse is not None and answer is not None \
                and answer.strip().casefold() == "s":
            stamp = _compare_stamp(root)
            # CHANGED (2026-10-27, do-file notes): the card shows again after
            # a talk that changed the do-file notes, so NOTES shows them
            # before the decision.
            notes = notes_stamp(root)
            if converse(root):
                return ReviewDecision("revised", None)
            if _compare_stamp(root) != stamp or notes_stamp(root) != notes:
                render_review(screen, root, pair)
            continue
        if answer is not None and answer.strip().casefold() == "s":
            answer = screen.ask(_NOTE_PROMPT, color=QUESTION_COLOR)
            # CHANGED (2026-10-04, lstatus fix A1, F5): a note with no
            # printable character (an Escape and Enter) is no note, as an
            # empty line. Before, "\x1b" was saved as the note, and a paid
            # session started.
            if answer is not None and not _terminal_text(answer).strip():
                continue
            folded = "s"
        else:
            folded = None if answer is None else answer.strip().casefold()
        if answer is None:
            screen.end_prompt_line()
            screen.dim("No review decision was saved.")
            return ReviewDecision("none", None)
        answer = answer.strip()
        if lister and folded in LIST_ANSWERS:
            return ReviewDecision(LIST_OUTCOME, None)
        if folded in {"c", "code"}:
            if not unresolved:
                _show_code(screen, root)
                # CHANGED (2026-10-04, build D2b): [c] shows the code of
                # both. Owner: "so when we show the code, we show the code
                # for isic_version, industrycat_isic as well."
                if pair is not None and pair.attempt is not None:
                    _show_code(screen, pair.attempt)
            continue
        if folded in {"a", "approve"}:
            if unresolved:
                screen.mark("fail", "An unresolved card cannot be approved.",
                            whole=True)
                continue
            if status in {"blocked", "fail"}:
                screen.mark("fail", f"A {status} result cannot be approved.", whole=True)
                continue
            # CHANGED (2026-10-01, B4b item 15): no "Type reviewed" prompt.
            # [a] is the acknowledgement of a review result.
            acknowledged = status == "review"
            path = save_approval(root, review_acknowledged=acknowledged)
            approval_scope = _read_json(path).get("approval_scope")
            # CHANGED (2026-10-04, lstatus fix A3, F26): "lstatus approved",
            # as on every card. It was "Labor status approved".
            if variable == VARIABLE \
                    and approval_scope == LSTATUS_ROUTING_PENDING_AGE:
                screen.mark(
                    "done",
                    "Labor-status routing approved; the labor-age rule remains pending",
                    whole=True,
                )
            else:
                screen.mark("done", f"{variable} approved", whole=True)
            # CHANGED (2026-10-04, build D2b): one decision approves the
            # version of the pair too, when its result can be approved.
            if variable != VARIABLE:
                _decide_pair(screen, pair, approve=True)
            return ReviewDecision(
                "approve", path, approval_scope=approval_scope
            )
        if folded in {"k", "skip", "skip for now"}:
            path = save_skip(root)
            # CHANGED (2026-10-04, lstatus fix A3, F26): "lstatus skipped for
            # now", as on every card. It was "Labor status skipped for now".
            screen.mark("flag", f"{variable} skipped for now", whole=True)
            # CHANGED (2026-10-04, build D2b): [k] skips the version of the
            # pair too.
            _decide_pair(screen, pair, approve=False)
            return ReviewDecision("skip", path)
        # CHANGED (2026-10-26, set to missing): [m] saves missing.json on
        # every card, an unresolved card and a card from code included. No
        # model call and no other question. The version of a pair is set to
        # missing too, as [k] skips it.
        if folded in {"m", "missing", "set to missing"}:
            try:
                path = save_missing(root)
            except ProposalReviewError as error:
                screen.mark("fail", _terminal_text(error), whole=True)
                continue
            screen.mark("done", MISSING_DONE.format(variable=variable), whole=True)
            _decide_pair(screen, pair, approve=False, missing=True)
            return ReviewDecision("missing", path)
        if folded == "s":
            try:
                path = save_retry(root, answer)
            except ProposalReviewError as error:
                screen.mark("fail", str(error), whole=True)
                continue
            screen.mark("flag", "Agent revision requested", whole=True)
            return ReviewDecision("retry", path, answer)
