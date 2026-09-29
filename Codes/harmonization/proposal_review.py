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

Every artifact is create-once.  Re-entering the workflow verifies the bytes
already on disk rather than replacing them.  This makes interruption recovery
safe and keeps a later retry in a new attempt directory.  ``result.json`` never
contains row identifiers, source columns, or respondent-level output values.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import textwrap
from typing import Any, Mapping, Sequence

try:
    from . import checker_layer, plan_page, proposal_runtime
except ImportError:  # Direct script/test execution from Codes/harmonization.
    import checker_layer
    import plan_page
    import proposal_runtime


VARIABLE = "lstatus"
RENDERED_BLOCK = "rendered-block.do"
RESULT_RECORD = "result.json"
CHECKER_RECORD = "checker.json"
LOCAL_FAILURE_RECORD = "local-failure.json"
APPROVAL_RECORD = "approval.json"
RETRY_RECORD = "retry.json"
SKIP_RECORD = "skip.json"
DECISION_RECORDS = (APPROVAL_RECORD, RETRY_RECORD, SKIP_RECORD)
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
_AGE_GATE_STATUSES = frozenset({"applied", "pending_dependencies"})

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


COMPLETE_LSTATUS_RESULT = "complete_lstatus_result"
LSTATUS_ROUTING_PENDING_AGE = "lstatus_routing_pending_labor_age_rule"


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


def _safe_failure_details(error: BaseException, stage: str) -> tuple[str, str]:
    """Return locally authored feedback without retaining exception text."""
    error_type = _safe_error_type(error)
    if error_type in _SAFE_FAILURES:
        return _SAFE_FAILURES[error_type]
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
            os.link(temporary, path)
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
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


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


def _accepted_proposal(root: Path) -> dict[str, Any] | None:
    proposal_path = _artifact_path(root, "proposal.json")
    acceptance_path = _artifact_path(root, "acceptance.json")
    if not proposal_path.exists():
        if acceptance_path.exists():
            raise ProposalReviewError("acceptance.json exists without proposal.json")
        return None
    proposal = _read_json(proposal_path)
    if not acceptance_path.exists():
        return proposal
    acceptance = _read_json(acceptance_path)
    if acceptance.get("status") != "accepted" or acceptance.get("variable") != VARIABLE:
        raise ProposalReviewError("acceptance.json is not an accepted lstatus receipt")
    _verify_pointer(root, acceptance.get("proposal"), "proposal.json")
    if proposal.get("variable") != VARIABLE:
        raise ProposalReviewError("proposal.json is not an lstatus proposal")
    return proposal


def _read_result(root: Path) -> dict[str, Any] | None:
    path = _artifact_path(root, RESULT_RECORD)
    if not path.exists():
        return None
    result = _read_json(path)
    if result.get("schema_version") != "1.0" or result.get("variable") != VARIABLE:
        raise ProposalReviewError("result.json is not a supported lstatus result summary")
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
    if not isinstance(diagnostics, Mapping) \
            or set(diagnostics) != expected_diagnostics:
        raise ProposalReviewError(
            "result.json does not contain aggregate execution diagnostics"
        )
    for name in _DIAGNOSTIC_COUNTS:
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
    if (set(failure) != expected
            or failure.get("schema_version") != "1.0"
            or failure.get("variable") != VARIABLE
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
    if checker.get("schema_version") != "1.0" or checker.get("variable") != VARIABLE:
        raise ProposalReviewError("checker.json is not a supported lstatus checker record")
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
    parsed: dict[str, tuple[Path, dict[str, Any]]] = {}
    for name, path in found:
        record = _read_json(path)
        decision = {APPROVAL_RECORD: "approve", RETRY_RECORD: "retry",
                    SKIP_RECORD: "skip"}[name]
        if (record.get("schema_version") != "1.0"
                or record.get("variable") != VARIABLE
                or record.get("decision") != decision
                or not isinstance(record.get("decided_at_utc"), str)
                or not record["decided_at_utc"]):
            raise ProposalReviewError(f"{name} has the wrong decision")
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
            )
            if record != expected:
                raise ProposalReviewError(
                    "approval.json is not the runtime-approved record"
                )
        elif decision == "retry":
            instructions = record.get("instructions")
            if (not isinstance(instructions, str) or not instructions.strip()
                    or len(instructions) > 4000):
                raise ProposalReviewError("retry.json has invalid agent instructions")
            if failure is not None \
                    and record.get("automatic_feedback") != failure["safe_explanation"]:
                raise ProposalReviewError(
                    "retry.json has invalid automatic local feedback"
                )
            if failure is not None:
                _failure_retry_feedback(failure, instructions)
        parsed[decision] = (path, record)

    decision = "approve" if "approve" in parsed else \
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
    error_code, safe_explanation = _safe_failure_details(error, stage)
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
        "variable": VARIABLE,
        "status": "failed",
        "stage": stage,
        "error_type": error_type,
        "error_code": error_code,
        "safe_explanation": safe_explanation,
        "failed_at_utc": timestamp,
        "proposal": _pointer(_artifact_path(root, "proposal.json")),
        "acceptance": _pointer(acceptance_path),
    }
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
    return {
        "route_counts": routes,
        "labor_age_gate": {
            "status": status,
            "rows_set_missing": rows_set_missing,
        },
        **counts,
    }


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
    if checked.prepared.proposal.get("variable") != VARIABLE:
        raise ProposalReviewError("The review screen currently accepts lstatus only")
    if checked.checker_status != checked.report.get("status"):
        raise ProposalReviewError("The checked status differs from its report")
    if checked.checker_report_revision != _canonical_revision(checked.report):
        raise ProposalReviewError("The checked report changed after validation")
    if checked.execution.result_revision != checked.result_revision \
            or not _SHA256.fullmatch(str(checked.result_revision)):
        raise ProposalReviewError("The checked result revision is invalid")
    values = checked.execution.after.get(VARIABLE)
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        raise ProposalReviewError("The checked execution has no lstatus result column")


def persist_checked_attempt(
    attempt_root: Path | str,
    checked: proposal_runtime.CheckedProposal,
    *,
    execution_display: Mapping[str, Any] | None = None,
) -> ResumeState:
    """Create or verify the rendered block, aggregate result, and checker record.

    The function is restart-safe: after a partial write, passing the same checked
    result again verifies the completed files and creates only the missing next
    file.  A different result must use a new attempt directory.
    """
    root = _attempt_root(attempt_root)
    _validate_checked(root, checked)
    rendered_path = _artifact_path(root, RENDERED_BLOCK)
    _write_immutable(rendered_path, checked.prepared.rendered_block.encode("utf-8"))

    result_path = _artifact_path(root, RESULT_RECORD)
    result = {
        "schema_version": "1.0",
        "variable": VARIABLE,
        "proposal_revision": checked.prepared.proposal_revision,
        "result_revision": checked.result_revision,
        "rendered_block": _pointer(rendered_path),
        "summary": _result_summary(checked.execution.after[VARIABLE]),
        "diagnostics": _execution_diagnostics(execution_display),
    }
    _write_json_immutable(result_path, result)

    checker_path = _artifact_path(root, CHECKER_RECORD)
    checker = {
        "schema_version": "1.0",
        "variable": VARIABLE,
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


def _question_option_text(question: Mapping[str, Any], code: Any) -> str:
    for option in question.get("options") or []:
        if isinstance(option, Mapping) and option.get("code") == code:
            label = _terminal_text(option.get("text_en")).strip()
            if label:
                return f"{_scalar_text(code)} ({label})"
    return _scalar_text(code)


def _show_question_bindings(
    screen: plan_page.Screen,
    proposal: Mapping[str, Any],
) -> None:
    questions = {
        item.get("id"): item for item in proposal.get("questions") or []
        if isinstance(item, Mapping) and isinstance(item.get("id"), str)
    }
    bindings = [item for item in proposal.get("bindings") or []
                if isinstance(item, Mapping)]
    screen.rule("question to data mapping")
    if not bindings:
        screen.line("No questionnaire-to-column binding was proposed.")
        return
    for binding in bindings:
        question_id = _terminal_text(binding.get("question_id") or "question")
        status = _words(binding.get("status")) or "unknown"
        sources = ", ".join(
            _terminal_text(item) for item in binding.get("source_ids") or []
        ) or "no data column"
        screen.line(f"{question_id} -> {sources} ({status})")
        question = questions.get(binding.get("question_id"), {})
        for link in binding.get("code_map") or []:
            if not isinstance(link, Mapping):
                continue
            stored = ", ".join(
                _scalar_text(item) for item in link.get("stored_codes") or []
            ) or "none"
            answer = _question_option_text(question, link.get("question_code"))
            source = _terminal_text(link.get("source_id") or "source")
            screen.line(f"{source}: stored {stored} -> answer {answer}", 4)
        explanation = _terminal_text(binding.get("explanation")).strip()
        if explanation:
            _wrapped(screen, explanation, indent=4)


def _show_sources(screen: plan_page.Screen, proposal: Mapping[str, Any]) -> None:
    """Explain what every proposal source is and how missing values are read."""
    sources = [item for item in proposal.get("sources") or []
               if isinstance(item, Mapping)]
    screen.rule("data columns")
    if not sources:
        screen.line("No data columns were identified.")
        return
    for source in sources:
        source_id = _terminal_text(source.get("id") or "unknown")
        kind = _words(source.get("kind")) or "unknown kind"
        missing_codes = source.get("missing_codes")
        missing_text = ", ".join(
            _scalar_text(item) for item in missing_codes or []
        ) or "none declared"
        screen.line(f"{source_id}: {kind}; missing codes: {missing_text}")


def _show_construction(
    screen: plan_page.Screen,
    proposal: Mapping[str, Any],
    construction: Mapping[str, Any],
) -> None:
    strategy = _STRATEGIES.get(str(construction.get("strategy")),
                               _words(construction.get("strategy")) or "unresolved")
    screen.rule("coding logic")
    screen.line(f"Construction: {strategy}")
    scope = proposal.get("scope")
    if isinstance(scope, Mapping):
        screen.line(f"Who receives lstatus: {_condition_text(scope.get('applies_if'))}")
        period = _terminal_text(scope.get("reference_period")).strip()
        if period:
            screen.line(f"Reference period: {period}")
    explanation = _terminal_text(construction.get("explanation")).strip()
    if explanation:
        _wrapped(screen, explanation)

    strategy_id = construction.get("strategy")
    if strategy_id in {"verified_gld_variable_retained", "direct_copy"}:
        source = _terminal_text(construction.get("source_id") or "unknown")
        conversion = _words(construction.get("conversion") or "identity")
        screen.line(f"Copy {source} to lstatus ({conversion}).", 4)
        if strategy_id == "verified_gld_variable_retained":
            alignment = construction.get("alignment")
            if isinstance(alignment, Mapping):
                screen.line("Checks supporting reuse of the supplied GLD variable:", 4)
                for field in (
                    "definition", "universe", "reference_period", "codes_and_units"
                ):
                    finding = alignment.get(field)
                    if isinstance(finding, Mapping):
                        text = _terminal_text(finding.get("finding")).strip()
                        if text:
                            _wrapped(
                                screen,
                                f"{_words(field).capitalize()}: {text}",
                                indent=6,
                            )
    elif strategy_id == "recode_or_standardize":
        source = _terminal_text(construction.get("source_id") or "unknown")
        for item in construction.get("mapping") or []:
            if not isinstance(item, Mapping):
                continue
            codes = ", ".join(
                _scalar_text(code) for code in item.get("source_codes") or []
            )
            screen.line(
                f"{source} in [{codes}] -> lstatus = {_scalar_text(item.get('target'))}",
                4,
            )
        screen.line("Unmapped nonmissing codes stay missing and are flagged.", 4)

    routes = construction.get("routes")
    if isinstance(routes, list):
        for number, route in enumerate(routes, start=1):
            if not isinstance(route, Mapping):
                continue
            assignment = route.get("assign")
            assignment = assignment if isinstance(assignment, Mapping) else {}
            value = assignment.get("value")
            label = "Missing" if value is None else _LABELS.get(value, f"Value {value}")
            target = _terminal_text(assignment.get("variable") or VARIABLE)
            screen.line(f"Route {number}: IF {_condition_text(route.get('when'))}", 4)
            screen.line(f"THEN {target} = {_scalar_text(value)} ({label})", 6)
            route_explanation = _terminal_text(route.get("explanation")).strip()
            if route_explanation:
                _wrapped(screen, route_explanation, indent=6)
        otherwise = _words(construction.get("otherwise"))
        if otherwise:
            screen.line(f"If no route is conclusive: {otherwise}.", 4)


def _show_review_context(
    screen: plan_page.Screen,
    proposal: Mapping[str, Any],
) -> None:
    comparison = proposal.get("preserve_and_compare")
    comparison = comparison if isinstance(comparison, Mapping) else {}
    screen.rule("preserve and compare")
    provided = ", ".join(
        _terminal_text(item) for item in comparison.get("provided_source_ids") or []
    ) or "none"
    screen.line(f"Provided comparison columns: {provided}")
    preserved = comparison.get("preserved_names") or []
    if preserved:
        for item in preserved:
            if isinstance(item, Mapping):
                screen.line(
                    f"Keep {item.get('source_id')} as {item.get('name')}", 4
                )
    screen.line(f"Comparison: {_words(comparison.get('comparison')) or 'not stated'}")
    if provided != "none":
        screen.mark(
            "flag",
            "Provided status is preserved; comparison is not calculated yet",
            whole=True,
        )
        _wrapped(
            screen,
            "A reviewed mapping from the supplied status codes to GLD codes "
            "1/2/3 is required before agreement can be calculated.",
        )
    reason = _terminal_text(comparison.get("reason")).strip()
    if reason:
        _wrapped(screen, reason)

    domain = proposal.get("domain")
    screen.rule("labor-status interpretation")
    if not isinstance(domain, Mapping):
        screen.line("No complete labor-status interpretation was proposed.")
    else:
        screen.line(
            "Employment is evaluated before unemployment: "
            + ("yes" if domain.get("employment_before_unemployment") is True else "no")
        )
        screen.line(
            f"ICLS basis: {_terminal_text(domain.get('icls_dependency') or 'not stated')}"
        )
        own_use = domain.get("own_use_production")
        if isinstance(own_use, Mapping):
            treatment = _terminal_text(own_use.get("treatment")).strip()
            if treatment:
                _wrapped(screen, f"Own-use production: {treatment}")
        screen.line(
            "Outside labor force: "
            + (_words(domain.get("outside_lf_policy")) or "not stated")
        )
        screen.line(
            "Missing responses: "
            + (_words(domain.get("missing_response_policy")) or "not stated")
        )

    label_requests = [item for item in proposal.get("label_review_requests") or []
                      if isinstance(item, Mapping)]
    screen.rule("label questions for later review")
    if not label_requests:
        screen.line("None.")
    for number, item in enumerate(label_requests, start=1):
        source = _terminal_text(item.get("source_id") or "unknown column")
        kind = _words(item.get("label_kind")) or "label"
        reason = _words(item.get("reason")) or "review requested"
        values = ", ".join(
            _scalar_text(value) for value in item.get("raw_values") or []
        )
        heading = f"{number}. {source}: {kind}; {reason}"
        if values:
            heading += f"; values {values}"
        _wrapped(screen, heading)
        questions = ", ".join(
            _terminal_text(value) for value in item.get("question_ids") or []
        )
        if questions:
            _wrapped(screen, f"Related questions: {questions}", indent=4)
        needed = _terminal_text(item.get("needed_evidence")).strip()
        if needed:
            _wrapped(screen, f"Needed evidence: {needed}", indent=4)

    limitations = [item for item in proposal.get("limitations") or []
                   if isinstance(item, Mapping)]
    screen.rule("limitations")
    if not limitations:
        screen.line("None declared.")
    for number, item in enumerate(limitations, start=1):
        issue = _terminal_text(item.get("issue")).strip() or "Unspecified limitation"
        _wrapped(screen, f"{number}. {issue}")
        needed = _terminal_text(item.get("needed_evidence")).strip()
        if needed:
            _wrapped(screen, f"Needed evidence: {needed}", indent=4)

    evidence = [item for item in proposal.get("evidence") or []
                if isinstance(item, Mapping)]
    screen.rule("evidence")
    if not evidence:
        screen.line("None cited.")
    for item in evidence:
        evidence_id = _terminal_text(item.get("id") or "evidence")
        kind = _words(item.get("kind")) or "source"
        reference = _terminal_text(item.get("reference") or "unknown reference")
        page = item.get("page")
        suffix = f", page {page}" if isinstance(page, int) else ""
        screen.line(f"{evidence_id}: {kind} - {reference}{suffix}")
        quote = _terminal_text(item.get("quote")).strip()
        if quote:
            _wrapped(screen, f'"{quote}"', indent=4)


def _display_records(root: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    proposal = _accepted_proposal(root)
    result = _read_result(root)
    checker = _read_checker(root)
    if proposal is None or result is None or checker is None:
        raise ProposalReviewError("The lstatus result is not ready for human review")
    if result.get("proposal_revision") != _canonical_revision(proposal):
        raise ProposalReviewError("The saved result belongs to another proposal")
    return proposal, result, checker


def render_review(screen: plan_page.Screen, attempt_root: Path | str) -> None:
    """Print the accepted lstatus proposal, aggregate result, and checker status."""
    root = _attempt_root(attempt_root)
    proposal, result, checker = _display_records(root)
    survey = _terminal_text(proposal.get("survey_id") or "survey")
    screen.box(f"GLD HARMONIZATION · {survey} · labor status")

    screen.rule("agent proposal")
    status = _words(proposal.get("status")) or "unknown"
    screen.line(f"Proposal status: {status}")
    questions = [item for item in proposal.get("questions", [])
                 if isinstance(item, Mapping)
                 and (item.get("printed_id") or item.get("id"))]
    screen.dim(f"Proposal: {plan_page.durable(str(root / 'proposal.json'))}")
    _show_sources(screen, proposal)
    if questions:
        screen.line("Questionnaire items:")
        for question in questions:
            question_id = _terminal_text(
                question.get("printed_id") or question.get("id")
            )
            wording = _terminal_text(question.get("text_en")).strip()
            page = question.get("page")
            location = f" (page {page})" if isinstance(page, int) else ""
            screen.line(question_id + location, 4)
            if wording:
                _wrapped(screen, wording, indent=6)
            options = question.get("options")
            if isinstance(options, list) and options:
                texts = [
                    _question_option_text(question, item.get("code"))
                    for item in options if isinstance(item, Mapping)
                ]
                _wrapped(screen, "Answers: " + "; ".join(texts), indent=6)
            universe = _terminal_text(question.get("universe")).strip()
            if universe:
                _wrapped(screen, f"Asked of: {universe}", indent=6)
            routing = _terminal_text(question.get("routing")).strip()
            if routing:
                _wrapped(screen, f"Printed routing: {routing}", indent=6)
            applies_if = question.get("applies_if")
            if isinstance(applies_if, Mapping):
                _wrapped(
                    screen,
                    f"Used when: {_condition_text(applies_if)}",
                    indent=6,
                )
            reference_period = _terminal_text(question.get("reference_period")).strip()
            if reference_period:
                _wrapped(screen, f"Reference period: {reference_period}", indent=6)
    else:
        screen.line("Questionnaire items: none cited")
    _show_question_bindings(screen, proposal)
    construction = proposal.get("construction")
    construction = construction if isinstance(construction, Mapping) else {}
    _show_construction(screen, proposal, construction)
    _show_review_context(screen, proposal)

    diagnostics = result.get("diagnostics")
    diagnostics = diagnostics if isinstance(diagnostics, Mapping) else {}
    age_gate = diagnostics.get("labor_age_gate")
    age_gate = age_gate if isinstance(age_gate, Mapping) else {}
    age_gate_pending = age_gate.get("status") == "pending_dependencies"

    screen.rule("generated template block")
    rendered_path = _artifact_path(root, RENDERED_BLOCK)
    screen.dim(f"Saved: {plan_page.durable(str(rendered_path))}")
    if age_gate_pending:
        screen.mark(
            "flag",
            "The final template's age rule is shown below but is not in these counts",
            whole=True,
        )
        _wrapped(
            screen,
            "Approved age and minimum labor age are not available yet. This "
            "review therefore covers the labor-status routing logic and its "
            "preliminary result. The age rule must be applied and checked again "
            "before the final dataset is produced.",
        )
    try:
        rendered = rendered_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise ProposalReviewError("The rendered labor-status block is unreadable") from error
    for line in rendered.rstrip("\n").splitlines():
        screen.line(_terminal_text(line), 2)

    screen.rule(
        "preliminary result before the labor-age rule"
        if age_gate_pending else "result after the labor-age rule"
    )
    summary = result["summary"]
    for item in summary["distribution"]:
        label = str(item["label"])
        screen.line(f"{label:<28}{item['rows']:>10,}  {item['percent']:>5.1f}%")
    if summary["unexpected_rows"]:
        screen.mark("fail", "Unexpected labor-status values",
                    f"{summary['unexpected_rows']:,} rows")
    screen.dim(f"{summary['total_rows']:,} rows checked in total.")
    if isinstance(diagnostics, Mapping):
        for item in diagnostics.get("route_counts") or []:
            if isinstance(item, Mapping):
                screen.line(
                    f"Route {item.get('route')} assigned "
                    f"{int(item.get('rows', 0)):,} rows to {item.get('label')}."
                )
        for name, label in (
            ("out_of_scope_rows", "Outside the declared scope"),
            ("scope_unknown_rows", "Scope could not be determined"),
            ("unresolved_route_rows", "Stopped at an unresolved route"),
            ("no_true_route_rows", "No route was true"),
            ("unmapped_rows", "Observed source code was not mapped"),
        ):
            count = diagnostics.get(name, 0)
            if isinstance(count, int) and not isinstance(count, bool) and count:
                screen.mark("flag", label, f"{count:,} rows")
        if age_gate.get("status") == "applied":
            screen.mark(
                "done",
                "Labor-age rule applied",
                f"{int(age_gate.get('rows_set_missing', 0)):,} rows set to missing",
            )
        elif age_gate_pending:
            screen.mark(
                "flag",
                "Labor-age rule pending",
                "approval applies to routing logic only",
            )

    screen.rule("checks")
    report = checker["report"]
    counts = report.get("summary") if isinstance(report.get("summary"), Mapping) else {}
    for status, label, mark in (
        ("pass", "passed", "done"),
        ("review", "need review", "flag"),
        ("blocked", "blocked", "fail"),
        ("fail", "failed", "fail"),
    ):
        count = counts.get(status, 0)
        if isinstance(count, int) and not isinstance(count, bool) and count:
            screen.mark(mark, f"{count} {label}")
    findings = report.get("findings")
    if isinstance(findings, list):
        for finding in findings:
            if not isinstance(finding, Mapping) or finding.get("status") == "pass":
                continue
            status = str(finding.get("status"))
            mark = "flag" if status == "review" else "fail"
            name = _words(finding.get("check")) or "check"
            detail = _terminal_text(finding.get("message")
                                    or finding.get("explanation")).strip()
            screen.mark(mark, name)
            if detail:
                _wrapped(screen, detail, indent=4)
            metrics = finding.get("metrics")
            if isinstance(metrics, Mapping):
                for key in sorted(metrics):
                    value = metrics[key]
                    try:
                        rendered_metric = json.dumps(
                            value,
                            ensure_ascii=False,
                            sort_keys=True,
                            allow_nan=False,
                        )
                    except (TypeError, ValueError):
                        rendered_metric = str(value)
                    rendered_metric = _terminal_text(rendered_metric)
                    if len(rendered_metric) > 500:
                        rendered_metric = rendered_metric[:497] + "..."
                    _wrapped(
                        screen,
                        f"{_words(key).capitalize()}: {rendered_metric}",
                        indent=4,
                    )
    status = str(checker["status"])
    if status == "pass":
        screen.mark("done", "Ready for your decision", whole=True)
    elif status == "review":
        screen.mark("flag", "Review the findings before approving", whole=True)
    else:
        screen.mark("fail", "Approval is unavailable for this result", whole=True)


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
                     decided_at_utc: str) -> dict[str, Any]:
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
    return record


def save_approval(
    attempt_root: Path | str,
    *,
    review_acknowledged: bool = False,
    decided_at_utc: str | None = None,
) -> Path:
    """Save an approval after verifying all persisted proposal-stage artifacts."""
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
    if len(instructions) > 4000:
        raise ProposalReviewError("Agent instructions must be 4,000 characters or fewer")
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
        "variable": VARIABLE,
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
    """Build the bounded feedback sent to the replacement model attempt."""
    feedback = (
        f"Local validation feedback: {failure['safe_explanation']} "
        f"Human review: {instructions}"
    )
    if len(feedback) > 4000:
        raise ProposalReviewError(
            "Agent instructions plus automatic local feedback must be "
            "4,000 characters or fewer"
        )
    return feedback


def save_skip(
    attempt_root: Path | str,
    *,
    decided_at_utc: str | None = None,
) -> Path:
    """Save the person's decision to leave this accepted result unapproved."""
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
    record = {
        "schema_version": "1.0",
        "decision": "skip",
        "decided_at_utc": decided_at_utc or _utc_now(),
        "variable": VARIABLE,
        **context,
    }
    path = _artifact_path(root, SKIP_RECORD)
    _write_json_immutable(path, record)
    return path


def render_failed_review(screen: plan_page.Screen, attempt_root: Path | str) -> None:
    """Print the safe, value-free facts for one failed local attempt."""
    root = _attempt_root(attempt_root)
    proposal = _accepted_proposal(root)
    failure = _read_local_failure(root)
    if (proposal is None or failure is None
            or not _artifact_path(root, "acceptance.json").is_file()):
        raise ProposalReviewError(
            "The local failure is not ready for human review"
        )
    survey = _terminal_text(proposal.get("survey_id") or "survey")
    screen.box(f"GLD HARMONIZATION · {survey} · labor status")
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
    screen.dim("Approval is unavailable because there is no complete checked result.")


def review_failed_attempt(
    attempt_root: Path | str,
    *,
    screen: plan_page.Screen,
) -> ReviewDecision:
    """Review a local failure and durably request a retry or skip it for now."""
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

    while True:
        screen.blank()
        answer = screen.ask(
            "Approval is unavailable. Type agent: <instructions> "
            "(starts a new billable model attempt), or skip for now: "
        )
        if answer is None:
            screen.end_prompt_line()
            screen.dim("No failure review decision was saved.")
            return ReviewDecision("none", None, failed_attempt=True)
        answer = answer.strip()
        folded = answer.casefold()
        if folded == "approve":
            screen.mark(
                "fail", "A failed local attempt cannot be approved.", whole=True
            )
            continue
        if folded in {"skip", "skip for now"}:
            path = save_skip(root)
            screen.mark("flag", "Local failure skipped for now", whole=True)
            return ReviewDecision("skip", path, failed_attempt=True)
        if folded.startswith("agent:"):
            instructions = answer.split(":", 1)[1].strip()
            if not instructions:
                screen.mark("flag", "Add instructions after agent:", whole=True)
                continue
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
        screen.mark(
            "flag", "Choose agent: <instructions> or skip for now.", whole=True
        )


def review_attempt(
    attempt_root: Path | str,
    *,
    screen: plan_page.Screen,
) -> ReviewDecision:
    """Show one checked lstatus routing result and save one typed decision.

    ``agent: <instructions>`` records a retry request for the survey controller;
    this function never starts a billable session itself.  End-of-input leaves
    the attempt at the review stage so the same screen can be resumed later.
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
            f"The lstatus attempt is not ready for review; next action: {state.next_action}"
        )
    render_review(screen, root)
    checker = _read_checker(root)
    assert checker is not None
    status = checker["status"]

    while True:
        screen.blank()
        if status in {"pass", "review"}:
            prompt = ("Type approve, agent: <instructions> (starts a new billable "
                      "model attempt), or skip for now: ")
        else:
            prompt = ("Approval is unavailable. Type agent: <instructions> "
                      "(starts a new billable model attempt), or skip for now: ")
        answer = screen.ask(prompt)
        if answer is None:
            screen.end_prompt_line()
            screen.dim("No review decision was saved.")
            return ReviewDecision("none", None)
        answer = answer.strip()
        folded = answer.casefold()
        if folded == "approve":
            if status in {"blocked", "fail"}:
                screen.mark("fail", f"A {status} result cannot be approved.", whole=True)
                continue
            acknowledged = False
            if status == "review":
                confirmation = screen.ask(
                    "Type reviewed to confirm you read the flagged findings: "
                )
                if confirmation is None:
                    screen.end_prompt_line()
                    screen.dim("No review decision was saved.")
                    return ReviewDecision("none", None)
                if confirmation.strip().casefold() != "reviewed":
                    screen.mark("flag", "Approval was not saved; the findings "
                                "were not acknowledged.", whole=True)
                    continue
                acknowledged = True
            path = save_approval(root, review_acknowledged=acknowledged)
            approval_scope = _read_json(path).get("approval_scope")
            if approval_scope == LSTATUS_ROUTING_PENDING_AGE:
                screen.mark(
                    "done",
                    "Labor-status routing approved; the labor-age rule remains pending",
                    whole=True,
                )
            else:
                screen.mark("done", "Labor status approved", whole=True)
            return ReviewDecision(
                "approve", path, approval_scope=approval_scope
            )
        if folded in {"skip", "skip for now"}:
            path = save_skip(root)
            screen.mark("flag", "Labor status skipped for now", whole=True)
            return ReviewDecision("skip", path)
        if folded.startswith("agent:"):
            instructions = answer.split(":", 1)[1].strip()
            if not instructions:
                screen.mark("flag", "Add instructions after agent:", whole=True)
                continue
            try:
                path = save_retry(root, instructions)
            except ProposalReviewError as error:
                screen.mark("fail", str(error), whole=True)
                continue
            screen.mark("flag", "Agent revision requested", whole=True)
            return ReviewDecision("retry", path, instructions)
        if status in {"pass", "review"}:
            choices = "Choose approve, agent: <instructions>, or skip for now."
        else:
            choices = "Choose agent: <instructions> or skip for now."
        screen.mark("flag", choices, whole=True)
