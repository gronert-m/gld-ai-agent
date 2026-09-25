"""Crash-safe state for the section agent's durable artifacts.

The section agent has two model phases: candidate selection and the later
adversarial card audit.  A rerun of either phase must retire its earlier
result immediately, even when the rerun fails or the process stops halfway.
This module provides that state machine without knowing anything about model
prompts or the candidate/audit schemas.

The public candidate and audit JSON files are conveniences for people and
other commands.  The ``current.json`` pointer under ``section-revisions`` is
authoritative.  Consumers should call :func:`load_current` rather than read a
public file directly.  An artifact is current only when the pointer says the
attempt succeeded and both the immutable history copy and public copy match
the pointer's hash.

Critical-gate decisions use the same publication rule.  Their receipt binds
them to the exact candidate receipts, so a new candidate pass makes an older
waiver or draft-email decision stale instead of silently carrying it forward.
No function here sends an email or invents a human decision.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any
import uuid


SCHEMA_VERSION = 1
KINDS = frozenset({"candidates", "audit"})
CRITICAL_ACTIONS = frozenset({"confirm_missing", "draft_email", "waive"})
CRITICAL_VARIABLES = frozenset({"weight", "lstatus"})
_SECTION = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _survey_id(survey: Path | str) -> str:
    name = Path(survey).resolve().name
    if not name:
        raise ValueError("the survey path has no survey name")
    return name


def section_slug(section: str) -> str:
    """Return the canonical, path-safe spelling of a section name."""
    if not isinstance(section, str) or not _SECTION.fullmatch(section):
        raise ValueError("section must use 1-64 letters, numbers, underscores or hyphens")
    return section.casefold()


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise ValueError("section artifact kind must be candidates or audit")
    return kind


def _json_copy(value: Any) -> Any:
    """Deep-copy one strict JSON value, rejecting NaN and custom objects."""
    try:
        encoded = json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False, allow_nan=False)
        return json.loads(encoded)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"section state must be strict JSON: {exc}") from None


def fingerprint(value: Any) -> str:
    """Stable SHA-256 of a strict JSON value."""
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def file_fingerprint(path: Path | str) -> dict[str, Any]:
    """Hash one unchanged regular file and return its digest and size.

    A JSON file also gets ``content_sha256``, the hash of its parsed
    content in one canonical form (see ``content_sha256``).
    """
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"section input is missing, nonregular, or a symlink: {path.name}")
    return bytes_fingerprint(path, error=(
        f"section input changed while it was fingerprinted: {path.name}"))


# The file fingerprint and the content of a JSON input.
#
# A person or a tool can save a JSON input again with a new indent or a
# new key order. The content is the same, so a saved result that used
# the file must stay current. The bytes of a JSON file therefore do not
# decide alone: two fingerprints agree when the bytes agree, or when
# both carry the same ``content_sha256``. A binary input, for example a
# .dta file, keeps its byte hash only.

JSON_SUFFIXES = frozenset({".json"})
_FINGERPRINT_KEYS = frozenset({"sha256", "size", "content_sha256", "path"})


def content_sha256(data: bytes) -> str | None:
    """The sha256 of the parsed JSON content of ``data`` in one canonical
    form (sorted keys, no spaces), or None when ``data`` is not JSON."""
    try:
        value = json.loads(data.decode("utf-8"))
        text = json.dumps(value, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=True)
    except (UnicodeDecodeError, ValueError, TypeError, RecursionError):
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def bytes_fingerprint(path: Path | str, *, error: str) -> dict[str, Any]:
    """The byte digest and the size of one file that did not change
    while it was read. A JSON file also gets ``content_sha256`` from the
    same bytes. ``error`` is the text of the ValueError for a file that
    changed during the read."""
    path = Path(path)
    before = path.stat()
    digest = hashlib.sha256()
    is_json = path.suffix.casefold() in JSON_SUFFIXES
    held = bytearray() if is_json else None
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            if held is not None:
                held.extend(chunk)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError(error)
    result: dict[str, Any] = {"sha256": digest.hexdigest(),
                              "size": after.st_size}
    if held is not None:
        content = content_sha256(bytes(held))
        if content is not None:
            result["content_sha256"] = content
    return result


def _is_fingerprint(value: Any) -> bool:
    return (isinstance(value, dict) and "sha256" in value and "size" in value
            and set(value) <= _FINGERPRINT_KEYS)


def same_fingerprint(saved: Any, now: Any) -> bool:
    """True when two file fingerprints name the same input.

    The bytes agree, or both fingerprints carry the same JSON content
    hash. A fingerprint from an older release has no content hash, so
    only its bytes can agree. A "path" member must agree in both cases.
    """
    if saved == now:
        return True
    if not (_is_fingerprint(saved) and _is_fingerprint(now)):
        return False
    if saved.get("path") != now.get("path"):
        return False
    if saved["sha256"] == now["sha256"] and saved["size"] == now["size"]:
        return True
    content = saved.get("content_sha256")
    return bool(content) and content == now.get("content_sha256")


def _self_revision(value: dict) -> bool:
    """True when ``input_revision`` is the fingerprint of the other
    members of the same object. Such a member is derived, so a compare
    of the other members decides."""
    rest = {key: item for key, item in value.items() if key != "input_revision"}
    try:
        return value.get("input_revision") == fingerprint(rest)
    except (TypeError, ValueError):
        return False


def same_inputs(saved: Any, now: Any) -> bool:
    """True when two input descriptions name the same inputs.

    The compare is exact, but a file fingerprint compares with
    ``same_fingerprint``. An ``input_revision`` that is derived from the
    other members of its object is skipped, because those members
    decide.
    """
    if saved == now:
        return True
    if isinstance(saved, dict) and isinstance(now, dict):
        if _is_fingerprint(saved) or _is_fingerprint(now):
            return same_fingerprint(saved, now)
        keys = set(saved) | set(now)
        if ("input_revision" in keys and _self_revision(saved)
                and _self_revision(now)):
            keys.discard("input_revision")
        return all(key in saved and key in now
                   and same_inputs(saved[key], now[key]) for key in keys)
    if isinstance(saved, list) and isinstance(now, list):
        return len(saved) == len(now) and all(
            same_inputs(left, right) for left, right in zip(saved, now))
    return False


def same_receipt(saved: Any, now: Any) -> bool:
    """True when two section input receipts name the same run and the
    same inputs (``same_inputs``)."""
    if saved == now:
        return True
    if not (isinstance(saved, dict) and isinstance(now, dict)):
        return False
    heads = ("schema_version", "survey", "section", "kind")
    if any(saved.get(key) != now.get(key) for key in heads):
        return False
    if set(saved) != set(now):
        return False
    return same_inputs(saved.get("inputs"), now.get("inputs"))


def _work_folder(survey: Path | str) -> Path:
    # Keep the same one-Work-folder rule as execution_context while avoiding
    # an import of the data engine just to resolve an output path.
    readiness = Path(__file__).resolve().parent.parent / "readiness"
    if str(readiness) not in sys.path:
        sys.path.insert(0, str(readiness))
    import prep_paths  # noqa: PLC0415

    return prep_paths.work_folder(survey) / "harmonization"


def default_paths(survey: Path | str, section: str) -> dict[str, Path]:
    """Canonical files and revision roots for one section.

    Candidate output intentionally retains the path already consumed by
    ``brief.py`` and the one-variable CLI.
    """
    slug = section_slug(section)
    work = _work_folder(survey)
    revisions = work / "section-revisions" / slug
    return {
        "work": work,
        "candidate": work / f"candidates-{slug}.json",
        "audit": work / "audits" / f"{slug}.json",
        "candidate_revisions": revisions / "candidates",
        "audit_revisions": revisions / "audit",
        "critical_gate": work / "critical-gate.json",
        "critical_revisions": work / "section-revisions" / "critical-gate",
    }


def candidate_path(survey: Path | str, section: str) -> Path:
    return default_paths(survey, section)["candidate"]


def audit_path(survey: Path | str, section: str) -> Path:
    return default_paths(survey, section)["audit"]


def critical_gate_path(survey: Path | str) -> Path:
    # Any valid section yields the survey-wide locations.
    return default_paths(survey, "critical")["critical_gate"]


def build_receipt(survey: Path | str, section: str, kind: str,
                  inputs: dict[str, Any]) -> dict[str, Any]:
    """Bind an artifact to the exact JSON descriptions of all its inputs.

    Callers decide which files and prompt/schema versions are inputs.  Values
    should normally be file fingerprints or already-versioned receipts.  The
    receipt itself is immutable: :func:`validate_receipt` recomputes its hash.
    """
    if not isinstance(inputs, dict):
        raise ValueError("section receipt inputs must be an object")
    held = _json_copy(inputs)
    return {
        "schema_version": SCHEMA_VERSION,
        "survey": _survey_id(survey),
        "section": section_slug(section),
        "kind": _kind(kind),
        "inputs": held,
        "input_revision": fingerprint(held),
    }


def validate_receipt(receipt: dict[str, Any], *,
                     survey: Path | str | None = None,
                     section: str | None = None,
                     kind: str | None = None,
                     inputs: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate a receipt and optionally require exact current inputs."""
    if not isinstance(receipt, dict):
        raise ValueError("section input receipt must be an object")
    held = _json_copy(receipt)
    required = {"schema_version", "survey", "section", "kind", "inputs",
                "input_revision"}
    if set(held) != required or held.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("section input receipt has an unsupported shape or version")
    section_slug(str(held.get("section") or ""))
    _kind(str(held.get("kind") or ""))
    if not isinstance(held["inputs"], dict):
        raise ValueError("section input receipt inputs must be an object")
    if fingerprint(held["inputs"]) != held.get("input_revision"):
        raise ValueError("section input receipt was modified after it was built")
    if survey is not None and held["survey"] != _survey_id(survey):
        raise ValueError("section input receipt names a different survey")
    if section is not None and held["section"] != section_slug(section):
        raise ValueError("section input receipt names a different section")
    if kind is not None and held["kind"] != _kind(kind):
        raise ValueError("section input receipt names a different artifact kind")
    if inputs is not None and not same_inputs(held["inputs"], _json_copy(inputs)):
        raise ValueError("section inputs changed; rerun this section phase")
    return held


def _sync_folder(folder: Path) -> None:
    try:
        descriptor = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    """Publish one JSON object by same-directory replace and fsync."""
    path = Path(path)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("section state paths must not be symlinks")
    payload = _json_copy(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".section-state-", delete=False) as stream:
            temp = Path(stream.name)
            json.dump(payload, stream, indent=2, ensure_ascii=False,
                      allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        temp = None
        _sync_folder(path.parent)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def _read_json(path: Path) -> dict[str, Any]:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"section state file is missing or unsafe: {path.name}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError(f"section state file is unreadable: {path.name}") from None
    if not isinstance(value, dict):
        raise ValueError(f"section state file must contain an object: {path.name}")
    return value


def _revision_root(survey: Path | str, section: str, kind: str) -> Path:
    paths = default_paths(survey, section)
    return paths["candidate_revisions" if _kind(kind) == "candidates"
                 else "audit_revisions"]


def artifact_path(survey: Path | str, section: str, kind: str) -> Path:
    paths = default_paths(survey, section)
    return paths["candidate" if _kind(kind) == "candidates" else "audit"]


def current_status(survey: Path | str, section: str,
                   kind: str) -> dict[str, Any] | None:
    """Return the current attempt record, including running/failed states."""
    root = _revision_root(survey, section, kind)
    pointer = root / "current.json"
    if not pointer.exists():
        return None
    record = _read_json(pointer)
    _validate_attempt_record(record, survey, section, kind)
    return record


def _validate_attempt_record(record: dict[str, Any], survey: Path | str,
                             section: str, kind: str) -> None:
    required = {"schema_version", "survey", "section", "kind", "attempt_id",
                "status", "started_at", "finished_at", "input_receipt",
                "artifact_sha256", "reason"}
    if set(record) != required or record.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("section current pointer has an unsupported shape or version")
    if (record.get("survey") != _survey_id(survey)
            or record.get("section") != section_slug(section)
            or record.get("kind") != _kind(kind)):
        raise ValueError("section current pointer names a different run")
    if record.get("status") not in {"running", "succeeded", "failed"}:
        raise ValueError("section current pointer has an unknown status")
    try:
        uuid.UUID(hex=str(record.get("attempt_id") or ""))
    except ValueError:
        raise ValueError("section current pointer has an invalid attempt id") from None
    validate_receipt(record.get("input_receipt"), survey=survey,
                     section=section, kind=kind)
    if record["status"] == "running" and (record["finished_at"] is not None
                                             or record["artifact_sha256"] is not None):
        raise ValueError("a running section attempt carries a finished result")
    if record["status"] == "succeeded" and not record["artifact_sha256"]:
        raise ValueError("a succeeded section attempt has no artifact hash")


def begin(survey: Path | str, section: str, kind: str,
          input_receipt: dict[str, Any]) -> dict[str, Any]:
    """Start a candidate/audit attempt and retire its earlier current result."""
    receipt = validate_receipt(input_receipt, survey=survey, section=section,
                               kind=kind)
    record = {
        "schema_version": SCHEMA_VERSION,
        "survey": _survey_id(survey),
        "section": section_slug(section),
        "kind": _kind(kind),
        "attempt_id": uuid.uuid4().hex,
        "status": "running",
        "started_at": _now(),
        "finished_at": None,
        "input_receipt": receipt,
        "artifact_sha256": None,
        "reason": None,
    }
    root = _revision_root(survey, section, kind)
    _atomic_json(root / record["attempt_id"] / "attempt.json", record)
    # Publication of the running pointer is the retirement event.  The old
    # public JSON may remain for diagnosis, but load_current will not return it.
    _atomic_json(root / "current.json", record)
    return deepcopy(record)


def _owned_running(survey: Path | str, section: str, kind: str,
                   attempt: dict[str, Any]) -> tuple[dict[str, Any], Path]:
    if not isinstance(attempt, dict):
        raise ValueError("section attempt must be an object")
    current = current_status(survey, section, kind)
    if (not current or current.get("status") != "running"
            or current.get("attempt_id") != attempt.get("attempt_id")):
        raise ValueError("this section attempt was superseded or already completed")
    return current, _revision_root(survey, section, kind)


def succeed(survey: Path | str, section: str, kind: str,
            attempt: dict[str, Any], artifact: dict[str, Any]) -> Path:
    """Publish a successful immutable artifact; the current pointer is last."""
    current, root = _owned_running(survey, section, kind, attempt)
    value = _json_copy(artifact)
    if not isinstance(value, dict):
        raise ValueError("section artifact must be an object")
    digest = fingerprint(value)
    finished = {**current, "status": "succeeded", "finished_at": _now(),
                "artifact_sha256": digest, "reason": None}
    history = root / current["attempt_id"]
    _atomic_json(history / "artifact.json", value)
    _atomic_json(history / "attempt.json", finished)
    public = artifact_path(survey, section, kind)
    _atomic_json(public, value)
    # Detect a concurrent replacement before making this attempt current.
    held, _ = _owned_running(survey, section, kind, attempt)
    if held.get("input_receipt") != current.get("input_receipt"):
        raise ValueError("the section attempt input receipt changed before publication")
    _atomic_json(root / "current.json", finished)
    return public


def fail(survey: Path | str, section: str, kind: str,
         attempt: dict[str, Any], reason: str,
         details: dict[str, Any] | None = None) -> Path:
    """Finish an attempt as failed without publishing a candidate/audit file."""
    current, root = _owned_running(survey, section, kind, attempt)
    reason = str(reason or "the section attempt failed")
    failure = {"survey": current["survey"], "section": current["section"],
               "kind": current["kind"], "attempt_id": current["attempt_id"],
               "reason": reason, "details": _json_copy(details or {})}
    finished = {**current, "status": "failed", "finished_at": _now(),
                "artifact_sha256": fingerprint(failure), "reason": reason}
    history = root / current["attempt_id"]
    path = history / "failure.json"
    _atomic_json(path, failure)
    _atomic_json(history / "attempt.json", finished)
    _atomic_json(root / "current.json", finished)
    return path


def record_failed_attempt(survey: Path | str, section: str, kind: str,
                          input_receipt: dict[str, Any], reason: str,
                          details: dict[str, Any] | None = None) -> Path:
    """Record one attempt that failed before it could begin, and keep
    the current result.

    A preflight that refuses its inputs (for example a label workbook
    that is open in Excel) did not start a new search. The succeeded
    current result stays current, so the run keeps its saved source
    list. The attempt and its reason stay in the history for diagnosis.
    """
    receipt = validate_receipt(input_receipt, survey=survey, section=section,
                               kind=kind)
    reason = str(reason or "the section attempt failed")
    now = _now()
    record = {
        "schema_version": SCHEMA_VERSION,
        "survey": _survey_id(survey),
        "section": section_slug(section),
        "kind": _kind(kind),
        "attempt_id": uuid.uuid4().hex,
        "status": "failed",
        "started_at": now,
        "finished_at": now,
        "input_receipt": receipt,
        "artifact_sha256": None,
        "reason": reason,
    }
    failure = {"survey": record["survey"], "section": record["section"],
               "kind": record["kind"], "attempt_id": record["attempt_id"],
               "reason": reason, "details": _json_copy(details or {})}
    record["artifact_sha256"] = fingerprint(failure)
    history = _revision_root(survey, section, kind) / record["attempt_id"]
    path = history / "failure.json"
    _atomic_json(path, failure)
    _atomic_json(history / "attempt.json", record)
    return path


def load_current(survey: Path | str, section: str, kind: str, *,
                 input_receipt: dict[str, Any] | None = None,
                 required: bool = False) -> dict[str, Any] | None:
    """Load the one succeeded current artifact and verify both copies.

    ``None`` means there is no succeeded current result.  With ``required`` it
    becomes a plain ValueError that names the current state.  A malformed or
    modified succeeded artifact always raises.
    """
    current = current_status(survey, section, kind)
    if current is None or current.get("status") != "succeeded":
        if required:
            state = "absent" if current is None else current.get("status")
            raise ValueError(f"the current {kind} result for {section_slug(section)} is {state}")
        return None
    if input_receipt is not None:
        expected = validate_receipt(input_receipt, survey=survey,
                                    section=section, kind=kind)
        if not same_receipt(current["input_receipt"], expected):
            raise ValueError(f"the current {kind} result is stale for these inputs")
    root = _revision_root(survey, section, kind)
    history = _read_json(root / current["attempt_id"] / "artifact.json")
    public = _read_json(artifact_path(survey, section, kind))
    digest = current["artifact_sha256"]
    if fingerprint(history) != digest or fingerprint(public) != digest:
        raise ValueError(f"the current {kind} artifact changed outside section state")
    return public


def validate_current(survey: Path | str, section: str, kind: str,
                     input_receipt: dict[str, Any]) -> dict[str, Any]:
    """Required-current shorthand used by downstream brief/audit callers."""
    result = load_current(survey, section, kind, input_receipt=input_receipt,
                          required=True)
    assert result is not None
    return result


def current_reference(survey: Path | str, section: str,
                      kind: str) -> dict[str, Any]:
    """Small immutable reference suitable as another phase's receipt input."""
    current = current_status(survey, section, kind)
    if current is None or current.get("status") != "succeeded":
        state = "absent" if current is None else current.get("status")
        raise ValueError(f"the current {kind} result for {section_slug(section)} is {state}")
    # load_current also proves that the history and public copies still match.
    load_current(survey, section, kind, required=True)
    return {"survey": current["survey"], "section": current["section"],
            "kind": current["kind"], "attempt_id": current["attempt_id"],
            "artifact_sha256": current["artifact_sha256"],
            "input_revision": current["input_receipt"]["input_revision"]}


# ---------------------------------------------------------------------------
# survey-wide critical-variable gate
# ---------------------------------------------------------------------------


def _critical_candidate_revision(candidate_receipts: dict[str, Any]) -> tuple[dict, str]:
    if not isinstance(candidate_receipts, dict) or not candidate_receipts:
        raise ValueError("critical gate needs candidate receipts by critical variable")
    held = _json_copy(candidate_receipts)
    return held, fingerprint(held)


def _critical_finding_variables(findings: list[dict[str, Any]]) -> set[str]:
    """Validate findings and return their two allowed GLD variable names."""
    variables: set[str] = set()
    for finding in findings:
        if not isinstance(finding, dict):
            raise ValueError("each critical finding must be an object")
        variable = finding.get("variable")
        if variable not in CRITICAL_VARIABLES:
            raise ValueError("critical findings may name only weight or lstatus")
        if variable in variables:
            raise ValueError(f"critical findings repeat {variable}")
        variables.add(variable)
    return variables


def _validate_critical_decisions(decisions: list[dict[str, Any]],
                                 revision: str,
                                 finding_variables: set[str]) -> set[str]:
    """Validate ordered human actions and return the resolved variables."""
    confirmed: set[str] = set()
    resolved: set[str] = set()
    for decision in decisions:
        if not isinstance(decision, dict):
            raise ValueError("each critical decision must be an object")
        if decision.get("candidate_revision") != revision:
            raise ValueError("a critical decision is stale for these candidates")
        variable = decision.get("variable")
        action = decision.get("action")
        actor = decision.get("actor")
        if variable not in CRITICAL_VARIABLES:
            raise ValueError("a critical decision variable must be weight or lstatus")
        if variable not in finding_variables:
            raise ValueError("a critical decision may name only a current finding")
        if action not in CRITICAL_ACTIONS:
            raise ValueError("a critical decision has an unknown action")
        if not isinstance(actor, str) or not actor.strip():
            raise ValueError("a critical decision must name its person")
        if action == "confirm_missing":
            confirmed.add(variable)
            continue
        if variable not in confirmed:
            raise ValueError(
                "confirm that the critical variable is missing before drafting or waiving")
        if action == "waive":
            note = decision.get("note")
            if not isinstance(note, str) or not note.strip():
                raise ValueError("a critical-variable waiver needs a nonblank note")
        resolved.add(variable)
    return resolved


def _validate_critical_content(findings: list[dict[str, Any]],
                               decisions: list[dict[str, Any]],
                               revision: str,
                               state: str | None = None) -> str:
    """Enforce the complete finding/decision/state invariant.

    There is exactly one valid state for any content: no findings are clear;
    findings with an ordered human resolution for each variable are resolved;
    every other set of findings still needs confirmation.
    """
    finding_variables = _critical_finding_variables(findings)
    resolved = _validate_critical_decisions(
        decisions, revision, finding_variables)
    expected = ("clear" if not finding_variables else
                "resolved" if resolved == finding_variables else
                "needs_confirmation")
    if state is not None:
        if state not in {"clear", "needs_confirmation", "resolved"}:
            raise ValueError(
                "critical gate state must be clear, needs_confirmation, or resolved")
        if state != expected:
            raise ValueError(
                f"critical gate state must be {expected} for its findings and decisions")
    return expected


def _validate_draft_files(survey: Path | str,
                          decisions: list[dict[str, Any]]) -> None:
    """A draft resolution is valid only while its canonical file exists."""
    work = _work_folder(survey)
    for decision in decisions:
        if decision.get("action") != "draft_email":
            continue
        variable = str(decision.get("variable") or "")
        path = work / "emails" / f"{variable}-request.md"
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise ValueError(
                f"the {variable} email draft must exist before resolving the gate")


def save_critical_gate(survey: Path | str,
                       candidate_receipts: dict[str, Any],
                       findings: list[dict[str, Any]], *,
                       decisions: list[dict[str, Any]] | None = None,
                       state: str | None = None) -> Path:
    """Atomically publish a critical gate bound to candidate receipts.

    Findings are limited to the two critical variables.  When ``state`` is
    omitted, the helper derives it from the ordered human decisions.  Saving
    against changed candidates starts a new gate with only the decisions the
    caller explicitly supplies.
    """
    receipts, revision = _critical_candidate_revision(candidate_receipts)
    held_findings = _json_copy(findings)
    held_decisions = _json_copy(decisions or [])
    if not isinstance(held_findings, list) or not isinstance(held_decisions, list):
        raise ValueError("critical findings and decisions must be arrays")
    requested_state = None if state is None else str(state)
    state = _validate_critical_content(
        held_findings, held_decisions, revision, requested_state)
    _validate_draft_files(survey, held_decisions)
    work = _work_folder(survey)
    paths = default_paths(survey, "critical")
    root = paths["critical_revisions"]
    attempt_id = uuid.uuid4().hex
    running = {"schema_version": SCHEMA_VERSION, "survey": _survey_id(survey),
               "attempt_id": attempt_id, "status": "running",
               "candidate_revision": revision, "artifact_sha256": None,
               "started_at": _now(), "finished_at": None}
    _atomic_json(root / attempt_id / "attempt.json", running)
    _atomic_json(root / "current.json", running)
    artifact = {"schema_version": SCHEMA_VERSION, "survey": _survey_id(survey),
                "state": state, "candidate_receipts": receipts,
                "candidate_revision": revision, "findings": held_findings,
                "decisions": held_decisions, "saved_at": _now()}
    digest = fingerprint(artifact)
    finished = {**running, "status": "succeeded", "artifact_sha256": digest,
                "finished_at": _now()}
    _atomic_json(root / attempt_id / "artifact.json", artifact)
    _atomic_json(root / attempt_id / "attempt.json", finished)
    path = work / "critical-gate.json"
    _atomic_json(path, artifact)
    # The pointer remains running if publication is interrupted.
    pointer = _read_json(root / "current.json")
    if pointer.get("attempt_id") != attempt_id or pointer.get("status") != "running":
        raise ValueError("this critical gate save was superseded")
    _atomic_json(root / "current.json", finished)
    return path


def load_critical_gate(survey: Path | str, *,
                       candidate_receipts: dict[str, Any] | None = None,
                       required: bool = False) -> dict[str, Any] | None:
    """Load the current gate and reject stale candidate evidence."""
    paths = default_paths(survey, "critical")
    root = paths["critical_revisions"]
    pointer_path = root / "current.json"
    if not pointer_path.exists():
        if required:
            raise ValueError("the critical variables gate has not run")
        return None
    pointer = _read_json(pointer_path)
    expected_fields = {"schema_version", "survey", "attempt_id", "status",
                       "candidate_revision", "artifact_sha256", "started_at",
                       "finished_at"}
    if set(pointer) != expected_fields or pointer.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("the critical gate pointer has an unsupported shape or version")
    if pointer.get("survey") != _survey_id(survey):
        raise ValueError("the critical gate pointer names another survey")
    if pointer.get("status") != "succeeded":
        if required:
            raise ValueError(f"the critical variables gate is {pointer.get('status')}")
        return None
    history = _read_json(root / pointer["attempt_id"] / "artifact.json")
    public = _read_json(paths["critical_gate"])
    if (fingerprint(history) != pointer.get("artifact_sha256")
            or fingerprint(public) != pointer.get("artifact_sha256")):
        raise ValueError("the critical gate artifact changed outside section state")
    if history != public:
        raise ValueError("the critical gate history and public file disagree")
    expected_artifact = {"schema_version", "survey", "state", "candidate_receipts",
                         "candidate_revision", "findings", "decisions", "saved_at"}
    if (set(public) != expected_artifact
            or public.get("schema_version") != SCHEMA_VERSION
            or public.get("survey") != _survey_id(survey)
            or public.get("state") not in {"clear", "needs_confirmation", "resolved"}
            or not isinstance(public.get("findings"), list)
            or not isinstance(public.get("decisions"), list)):
        raise ValueError("the critical gate artifact has an unsupported shape or version")
    if (fingerprint(public.get("candidate_receipts"))
            != public.get("candidate_revision")):
        raise ValueError("the critical gate candidate receipt was modified")
    _validate_critical_content(public["findings"], public["decisions"],
                               public["candidate_revision"], public["state"])
    _validate_draft_files(survey, public["decisions"])
    if candidate_receipts is not None:
        _, revision = _critical_candidate_revision(candidate_receipts)
        if revision != public["candidate_revision"]:
            raise ValueError("the critical variables gate is stale; candidates changed")
    return public


def validate_critical_gate(survey: Path | str,
                           candidate_receipts: dict[str, Any]) -> dict[str, Any]:
    result = load_critical_gate(survey, candidate_receipts=candidate_receipts,
                                required=True)
    assert result is not None
    return result


def record_critical_decision(survey: Path | str,
                             candidate_receipts: dict[str, Any], *,
                             variable: str, action: str, actor: str,
                             note: str = "", state: str | None = None) -> Path:
    """Append one explicit human gate decision against current candidates."""
    if variable not in CRITICAL_VARIABLES:
        raise ValueError("critical decision variable must be weight or lstatus")
    if action not in CRITICAL_ACTIONS:
        raise ValueError("critical decision action must be confirm_missing, draft_email, or waive")
    if not isinstance(actor, str) or not actor.strip():
        raise ValueError("critical decision must name the person who made it")
    actor = actor.strip()
    if not isinstance(note, str):
        raise ValueError("critical decision note must be text")
    gate = validate_critical_gate(survey, candidate_receipts)
    decisions = list(gate.get("decisions") or [])
    if action in {"draft_email", "waive"} and not any(
            row.get("variable") == variable
            and row.get("action") == "confirm_missing" for row in decisions):
        raise ValueError("confirm that the critical variable is missing before drafting or waiving")
    decisions.append({"variable": variable, "action": action, "actor": actor,
                      "note": str(note or ""), "at_utc": _now(),
                      "candidate_revision": gate["candidate_revision"]})
    return save_critical_gate(survey, candidate_receipts,
                              list(gate.get("findings") or []),
                              decisions=decisions, state=state)
