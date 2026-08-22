"""The failure taxonomy for the Steps 3-6 runner (TASKS.md T3).

Every fault the runner can see is routed into exactly one of the five outcome classes
declared in ``references/outcome_classes.json`` -- transport, contract, semantic,
execution, environment -- and each class fixes, once, the three answers that used to be
improvised at each call site: what exit code, whether ``execution_failed`` is set, and
what stage status the summary carries.

Nothing in this module restates the contract. The class table, the exit codes and the
exception-binding rules are all read from ``outcome_classes.json`` at run time, and the
records this module builds are validated back against that same file, so the registry and
the runner cannot drift apart.
"""

from __future__ import annotations

import errno
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Sequence

import jsonschema

from .common import PipelineError, atomic_json, sha256_file


CONTRACT_PATH = Path(__file__).resolve().parents[2] / "references" / "outcome_classes.json"
REJECTION_SCHEMA_VERSION = "gld-task-rejection-1.0"

#: errno values worth naming rather than collapsing into ``path_unreadable``.
_ERRNO_REASONS = {errno.ENOSPC: "disk_full", errno.EACCES: "permission_denied", errno.EPERM: "permission_denied"}


class TaskPause(Exception):
    """The AI file handshake did not deliver a usable response, so the run pauses.

    Carries a ``transport`` or ``contract`` outcome. Both exit 3 and neither finalizes a
    packet: the host repairs or supplies the response and invokes the runner again. It is
    a dedicated type so it can be caught *before* the broad stage handlers, which is the
    concrete fix for TASKS.md T3's complaint that the identical response fault became a
    pause at the Step 3 touchpoint and ``failed_stage(4)`` at the Step 4 touchpoint.
    """

    def __init__(self, stage: str, task_path: Path, response_path: Path, outcome: dict[str, Any]) -> None:
        super().__init__(outcome["message"])
        self.stage = stage
        self.task_path = task_path
        self.response_path = response_path
        self.outcome = outcome


@lru_cache(maxsize=1)
def contract() -> dict[str, Any]:
    return json.loads(CONTRACT_PATH.read_text(encoding="utf-8-sig"))


@lru_cache(maxsize=1)
def _classes() -> dict[str, dict[str, Any]]:
    return {entry["id"]: entry for entry in contract()["classes"]}


def _class_entry(outcome_class: str) -> dict[str, Any]:
    entry = _classes().get(outcome_class)
    if entry is None:
        raise PipelineError(
            f"Unknown outcome class {outcome_class!r}; the registry declares "
            + ", ".join(sorted(_classes()))
        )
    return entry


def exit_code(outcome_class: str) -> int:
    return int(_class_entry(outcome_class)["exit_code"])


def sets_execution_failed(outcome_class: str) -> bool:
    return bool(_class_entry(outcome_class)["sets_execution_failed"])


def stage_status(outcome_class: str) -> str:
    return str(_class_entry(outcome_class)["stage_status"])


def blocks_downstream(outcome_class: str) -> bool:
    return bool(_class_entry(outcome_class)["blocks_downstream"])


def writes_rejection_file(outcome_class: str) -> str:
    return str(_class_entry(outcome_class)["writes_rejection_file"])


def pipeline_error(message: str, outcome_class: str, reason_code: str, **detail: Any) -> PipelineError:
    """Build a ``PipelineError`` that carries its outcome class.

    ``PipelineError`` is raised today for contract, semantic and execution faults alike,
    so its type discriminates nothing. The class travels on the exception instead. The
    constructor is tried first so this keeps working if ``common.PipelineError`` later
    grows the keyword arguments; ``common.py`` is not this owner's file to change.
    """
    _class_entry(outcome_class)
    try:
        error = PipelineError(message, outcome_class=outcome_class, reason_code=reason_code)  # type: ignore[call-arg]
    except TypeError:
        error = PipelineError(message)
    error.outcome_class = outcome_class  # type: ignore[attr-defined]
    error.reason_code = reason_code  # type: ignore[attr-defined]
    error.detail = dict(detail)  # type: ignore[attr-defined]
    return error


def _exception_names(exc: BaseException) -> set[str]:
    return {base.__name__ for base in type(exc).__mro__}


def classify(exc: BaseException, at: str = "any") -> tuple[str, str, str]:
    """Route an exception to (outcome_class, reason_code, classification).

    First matching rule from ``exception_binding.rules`` wins, exactly as the contract
    declares. ``classification`` is ``"explicit"`` when a rule or a carried attribute
    named the class and ``"default"`` when the fail-safe rule had to guess.
    """
    carried_class = getattr(exc, "outcome_class", None)
    carried_reason = getattr(exc, "reason_code", None)
    names = _exception_names(exc)
    for rule in contract()["exception_binding"]["rules"]:
        applies = rule.get("applies_at", ["any"])
        if "any" not in applies and at not in applies:
            continue
        if rule["exception"] not in names:
            continue
        if rule["outcome_class"] == "carried":
            if carried_class and carried_reason:
                return str(carried_class), str(carried_reason), "explicit"
            continue
        reason = str(rule["reason_code"])
        if rule["exception"] == "OSError":
            reason = _ERRNO_REASONS.get(getattr(exc, "errno", None), reason)
        classification = "default" if reason == "unclassified" else "explicit"
        return str(rule["outcome_class"]), reason, classification
    return "execution", "unclassified", "default"


def record(
    outcome_class: str, reason_code: str, message: str, *,
    exception: BaseException | None = None, rejection_path: Path | str | None = None,
    detail: dict[str, Any] | None = None, classification: str = "explicit",
) -> dict[str, Any]:
    """Build an outcome record and validate it against the registry that declared it."""
    entry = _class_entry(outcome_class)
    outcome: dict[str, Any] = {
        "class": outcome_class,
        "reason_code": reason_code,
        "message": message,
        "exit_code": int(entry["exit_code"]),
        "sets_execution_failed": bool(entry["sets_execution_failed"]),
        "retryable": bool(entry["retryable"]),
        "classification": classification,
        "exception_type": type(exception).__name__ if exception is not None else None,
        "rejection_path": str(rejection_path) if rejection_path is not None else None,
        "detail": dict(detail or {}),
    }
    jsonschema.validate(instance=outcome, schema=contract())
    return outcome


def outcome_of(exc: BaseException, message: str, at: str = "any", **detail: Any) -> dict[str, Any]:
    outcome_class, reason_code, classification = classify(exc, at)
    carried_detail = dict(getattr(exc, "detail", None) or {})
    carried_detail.update(detail)
    return record(
        outcome_class, reason_code, message, exception=exc,
        detail=carried_detail, classification=classification,
    )


def stage_summary(
    step: int, outcome: dict[str, Any], *,
    findings: Iterable[dict[str, Any]] = (), extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A stage summary whose status and ``execution_failed`` come from the outcome class.

    ``execution_failed`` is set by exactly one class. A rejected mapping, a survey
    identity mismatch or a Step 5 summary that fails its own schema are all ``semantic``:
    the stage is ``failed`` and downstream stages are blocked, but nothing failed to
    execute and the flag stays false.
    """
    summary = {
        "schema_version": "gld-stage-summary-1.0",
        "step": step,
        "status": stage_status(outcome["class"]),
        "execution_failed": bool(outcome["sets_execution_failed"]),
        "advance": False,
        "message": outcome["message"],
        "outputs": {},
        "findings": list(findings),
        "outcome": outcome,
    }
    summary.update(extra or {})
    return summary


def json_pointer(path: Sequence[Any]) -> str:
    parts = [str(part).replace("~", "~0").replace("/", "~1") for part in path]
    return "/" + "/".join(parts) if parts else ""


def schema_violations(schema: dict[str, Any], instance: Any) -> list[dict[str, str]]:
    """Every violation, not just the first, sorted so the rejection file is deterministic."""
    validator_class = jsonschema.validators.validator_for(schema)
    rows = [
        {
            "pointer": json_pointer(error.absolute_path),
            "message": error.message,
            "schema_pointer": json_pointer(error.absolute_schema_path),
        }
        for error in validator_class(schema).iter_errors(instance)
    ]
    return sorted(rows, key=lambda row: (row["pointer"], row["schema_pointer"], row["message"]))


def drift_rows(task: dict[str, Any]) -> list[dict[str, Any]]:
    """Pinned inputs and instructions that no longer match the packet, sorted by path.

    A resolved path that no longer resolves to itself counts as drift too, so a pinned
    file replaced by a symlink is caught rather than silently rehashed.
    """
    rows: list[dict[str, Any]] = []
    for role, key in (("input", "inputs"), ("instruction", "instructions")):
        for item in task.get(key, []):
            path = Path(item["path"])
            try:
                resolved = path.resolve()
                observed: str | None = sha256_file(resolved)
            except OSError:
                resolved, observed = path, None
            if observed != item["sha256"] or str(resolved) != item["path"]:
                rows.append({
                    "path": str(path), "role": role,
                    "expected_sha256": item["sha256"], "observed_sha256": observed,
                })
    return sorted(rows, key=lambda row: (row["path"], row["role"]))


def write_rejection(
    task: dict[str, Any], response_path: Path, outcome: dict[str, Any], task_dir: Path, *,
    violations: Sequence[dict[str, str]] = (), drift: Sequence[dict[str, Any]] = (),
) -> Path | None:
    """Write ``{task_id}_rejection.json`` beside the task packet, atomically.

    Required for the ``contract`` class and forbidden for ``execution`` and
    ``environment``; ``response_absent`` is the documented pause, not an error, and
    deliberately writes nothing.
    """
    permission = writes_rejection_file(outcome["class"])
    if permission == "forbidden" or outcome["reason_code"] == "response_absent":
        return None
    rejection_path = task_dir / f"{task['task_id']}_rejection.json"
    payload = {
        "schema_version": REJECTION_SCHEMA_VERSION,
        "task_id": task["task_id"],
        "stage": task["stage"],
        "outcome": dict(outcome, rejection_path=str(rejection_path.resolve())),
        "response_path": str(response_path.resolve()),
        "response_schema": str(Path(task["response_schema"]).resolve()),
        "violations": list(violations),
        "drift": list(drift),
    }
    definitions = contract()
    jsonschema.validate(
        instance=payload,
        schema={"$schema": definitions["$schema"], "$defs": definitions["$defs"], "$ref": "#/$defs/rejection_file"},
    )
    atomic_json(rejection_path, payload)
    outcome["rejection_path"] = str(rejection_path.resolve())
    return rejection_path
