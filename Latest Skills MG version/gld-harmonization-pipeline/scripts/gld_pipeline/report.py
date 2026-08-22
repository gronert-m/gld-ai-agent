"""Consolidate the Steps 3-6 findings into the reviewer-facing Final Review packet.

Three contracts govern this module and none of them are re-stated here as literals:

* ``references/findings.schema.json`` (``gld-consolidated-findings-1.0``) owns the finding
  shape, the ``(source_step, native_severity) -> priority`` table, the deterministic sort
  key, the ``finding_id`` derivation, and the required-column contract of the Step 5 and
  Step 6 findings CSVs. It is read at run time so there is exactly one copy of the table.
* ``references/outcome_classes.json`` owns the failure taxonomy. Faults raised here carry
  ``outcome_class`` / ``reason_code`` on the ``PipelineError``.
* ``references/final_review_approval.schema.json`` owns the human decision vocabulary that
  ``scripts/check_final_review_approval.py`` enforces against this packet.

TASKS.md T5: the Step 5 numbers (``observed`` / ``expected`` / ``denominator``) are carried
through to the reviewer instead of being dropped, the CSV column contract is asserted, and
an unrecognised severity token is a hard error rather than a silent ``"warning"``.
TASKS.md T6: ``finding_id`` is content-addressed, not positional.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

from .common import PipelineError, atomic_json, atomic_text, load_json


FINDINGS_CONTRACT_PATH = Path(__file__).resolve().parents[2] / "references" / "findings.schema.json"
FINDINGS_SCHEMA_ID = "gld-consolidated-findings-1.0"
APPROVAL_SCHEMA_ID = "gld-final-review-approval-1.0"

#: The single packet-level approval vocabulary. Identical to the Step 1 and Step 2 gates
#: (``gld-identification-review/references/review_approval.schema.json``) so one word means
#: one thing across all three human gates. Note ``approved``, not ``approve``.
APPROVAL_STATUSES = ("approved", "revise", "reject")

#: The single per-finding disposition vocabulary, pinned by ``findings.schema.json``
#: ``$defs/finding.properties.human_decision``. A disposition is not an approval.
FINDING_DECISIONS = ("accept", "revise", "custom")

#: Native severity tokens Steps 3 and 4 actually mean. ``report.py`` used to fabricate
#: ``"warning"`` for both, which made a Step 3 review flag indistinguishable from a Step 5
#: contract violation.
STEP3_SEVERITY = "user_review_item"
STEP4_SEVERITY = "prior_difference"

STAGE_ACTIONS = {
    3: "Review the Step 3 mapping and production program.",
    4: "Review the Step 4 evidence and explanatory note.",
    5: "Review the Step 5 single-year validation output for this check.",
    6: "Review the Step 6 multi-year validation output for this issue.",
}

FINDING_COLUMN_ORDER = [
    "finding_id", "display_index", "source_step", "source_id", "topic",
    "native_severity", "priority", "priority_label",
    "evidence", "observed", "expected", "denominator", "units", "source",
    "recommended_action", "context", "human_decision", "human_explanation",
]


def _pipeline_error(message: str, outcome_class: str, reason_code: str) -> PipelineError:
    """Build a PipelineError that carries its outcome class.

    ``PipelineError`` is gaining ``outcome_class`` / ``reason_code`` constructor arguments
    (outcome_classes.json, ``exception_binding``). Until that lands the attributes are
    attached directly, so this module is correct either way and never depends on which
    version of ``common.py`` it is running against.
    """
    try:
        return PipelineError(message, outcome_class=outcome_class, reason_code=reason_code)  # type: ignore[call-arg]
    except TypeError:
        error = PipelineError(message)
        error.outcome_class = outcome_class  # type: ignore[attr-defined]
        error.reason_code = reason_code  # type: ignore[attr-defined]
        return error


def _contract_violation(message: str) -> PipelineError:
    """A stage output that does not match its declared schema or column contract.

    Routed as ``semantic`` / ``summary_schema_rejected`` rather than ``contract``: the
    ``contract`` class exits 3 and requires a ``{task_id}_rejection.json`` so a host can
    repair a response and retry, and there is no response, no task_id and nothing to repair
    when a validation stage emits a findings CSV that breaks its own column contract. The
    honest routing is "this packet cannot be trusted, stop" - exit 2, stage failed.
    """
    return _pipeline_error(message, "semantic", "summary_schema_rejected")


def _missing_output(message: str) -> PipelineError:
    return _pipeline_error(message, "environment", "path_missing")


@lru_cache(maxsize=1)
def _contract_defs() -> dict[str, Any]:
    try:
        payload = json.loads(FINDINGS_CONTRACT_PATH.read_text(encoding="utf-8-sig"))
        definitions = payload["$defs"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise _contract_violation(
            f"Consolidated findings contract {FINDINGS_SCHEMA_ID} is unreadable at "
            f"{FINDINGS_CONTRACT_PATH}: {type(exc).__name__}: {exc}"
        ) from exc
    return definitions


@lru_cache(maxsize=1)
def _priority_map() -> dict[tuple[int, str], tuple[int, str]]:
    """(source_step, native_severity) -> (priority, priority_label), read from the contract."""
    try:
        entries = _contract_defs()["priority_map"]["entries"]
        return {
            (int(entry["source_step"]), str(entry["native_severity"])):
                (int(entry["priority"]), str(entry["priority_label"]))
            for entry in entries
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise _contract_violation(
            f"Consolidated findings contract has no usable $defs/priority_map/entries: {exc}"
        ) from exc


@lru_cache(maxsize=1)
def _column_contract() -> dict[str, tuple[str, ...]]:
    """Required column lists for the upstream CSVs, read from the contract."""
    try:
        columns = _contract_defs()["csv_column_contract"]
        return {
            "step5_findings": tuple(columns["step_5"]["required"]["const"]),
            "step6_findings": tuple(columns["step_6"]["required"]["const"]),
            "step6_comparisons": tuple(columns["step_6"]["comparisons_columns"]["const"]),
        }
    except (KeyError, TypeError) as exc:
        raise _contract_violation(
            f"Consolidated findings contract has no usable $defs/csv_column_contract: {exc}"
        ) from exc


def _priority(source_step: int, native_severity: str) -> tuple[int, str]:
    """Normalise a native severity token. An unknown pair is a hard error, never a default."""
    table = _priority_map()
    resolved = table.get((int(source_step), str(native_severity)))
    if resolved is None:
        known = ", ".join(sorted(f"step{step}:{token}" for step, token in table))
        raise _contract_violation(
            f"Step {source_step} emitted severity {native_severity!r}, which is absent from the "
            f"{FINDINGS_SCHEMA_ID} priority map. Known pairs: {known}. Refusing to default it: "
            "defaulting an unknown token to 'warning' is how an error became indistinguishable "
            "from a note."
        )
    return resolved


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _text(value: Any, default: str = "") -> str:
    if _is_missing(value):
        return default
    return str(value).strip() or default


def _measurement(value: Any) -> Any:
    """Carry a number, category label or range string through without coercion.

    Step 5 types ``observed`` / ``expected`` / ``denominator`` as ``Any`` and they hold
    rates, counts, category labels and range strings such as ``0.04-0.09``. A failed float
    coercion must not become null, so nothing is coerced here; only pandas/numpy scalars are
    unwrapped to plain Python so the packet serialises as JSON rather than as ``str(repr)``.
    """
    if _is_missing(value):
        return None
    unwrap = getattr(value, "item", None)
    if callable(unwrap):
        try:
            value = unwrap()
        except (TypeError, ValueError):
            pass
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, (bool, int, float)):
        return value
    return str(value)


def _key_part(value: Any) -> str:
    """Normalise a join key component so 2019, '2019' and 2019.0 are the same key."""
    text = _text(value)
    try:
        number = float(text)
    except ValueError:
        return text
    return str(int(number)) if number.is_integer() else text


def _csv_path(summary: dict[str, Any], key: str, label: str) -> Path | None:
    outputs = summary.get("outputs") or {}
    candidate = outputs.get(key)
    if not candidate:
        return None
    path = Path(str(candidate))
    if not path.is_file():
        raise _missing_output(
            f"{label} declares {key} at {path} but the file is not present. Refusing to report "
            "zero findings for a stage whose findings file is missing."
        )
    return path


def _read_contracted_csv(path: Path, required: tuple[str, ...], label: str) -> list[dict[str, Any]]:
    try:
        frame = pd.read_csv(path)
    except (OSError, ValueError, pd.errors.ParserError) as exc:
        raise _contract_violation(f"{label} at {path} is not readable as CSV: {exc}") from exc
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise _contract_violation(
            f"{label} at {path} is missing required column(s) {missing}. "
            f"The contract requires exactly {list(required)}; found {list(frame.columns)}."
        )
    return frame.to_dict("records")


def _finding_id(source_step: int, source_id: str, topic: str, occurrence: int) -> str:
    canonical = json.dumps(
        {
            "source_step": int(source_step),
            "source_id": str(source_id),
            "topic": str(topic),
            "occurrence": int(occurrence),
        },
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return "FIND-" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]


def _finding(
    *, source_step: int, source_id: str, topic: str, native_severity: str, evidence: str,
    observed: Any = None, expected: Any = None, denominator: Any = None,
    units: str | None = None, source: str | None = None,
    recommended_action: str, context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    priority, priority_label = _priority(source_step, native_severity)
    return {
        "source_step": int(source_step),
        "source_id": source_id,
        "topic": topic,
        "native_severity": native_severity,
        "priority": priority,
        "priority_label": priority_label,
        "evidence": evidence,
        "observed": observed,
        "expected": expected,
        "denominator": denominator,
        "units": units,
        "source": source,
        "recommended_action": recommended_action,
        "context": dict(context or {}),
    }


def _step3_findings(stage: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in stage.get("findings", []) or []:
        if not isinstance(item, dict):
            raise _contract_violation(
                f"Step 3 user_review_items must be objects with target and issue; found {item!r}."
            )
        target = _text(item.get("target"), "mapping")
        rows.append(_finding(
            source_step=3,
            source_id=target,
            topic=_text(item.get("target"), "Harmonization decision"),
            native_severity=STEP3_SEVERITY,
            evidence=_text(item.get("issue"), "Unresolved Step 3 issue."),
            recommended_action=STAGE_ACTIONS[3],
            context={"target": target},
        ))
    return rows


def _step4_findings(stage: dict[str, Any]) -> list[dict[str, Any]]:
    comparison_path = (stage.get("outputs") or {}).get("comparison_json")
    if not comparison_path or not Path(str(comparison_path)).is_file():
        return []
    comparison = load_json(Path(str(comparison_path)))
    notes = (comparison.get("assessment") or {}).get("notes") or {}
    questionnaire_status = comparison.get("questionnaire_status")
    rows: list[dict[str, Any]] = []
    for item in comparison.get("comparisons", []) or []:
        target = _text(item.get("target"))
        code_comparison = item.get("code_comparison") or {}
        same = code_comparison.get("same", True)
        if questionnaire_status != "changed" and same:
            continue
        rows.append(_finding(
            source_step=4,
            source_id=target or "comparison",
            topic=target or "Prior harmonization comparison",
            native_severity=STEP4_SEVERITY,
            evidence=_text(notes.get(target), "Prior harmonization evidence differs."),
            recommended_action=STAGE_ACTIONS[4],
            context={
                "questionnaire_status": questionnaire_status,
                "code_comparison_same": bool(same),
            },
        ))
    return rows


def _step5_findings(stage: dict[str, Any]) -> list[dict[str, Any]]:
    path = _csv_path(stage, "findings_csv", "Step 5 summary")
    if path is None:
        return []
    required = _column_contract()["step5_findings"]
    rows: list[dict[str, Any]] = []
    for record in _read_contracted_csv(path, required, "Step 5 findings CSV"):
        check_id = _text(record.get("check_id"), "finding")
        severity = _text(record.get("severity"))
        if not severity:
            raise _contract_violation(
                f"Step 5 findings CSV at {path} has a row with an empty severity "
                f"(check_id={check_id!r}). Severity is a required column value."
            )
        rows.append(_finding(
            source_step=5,
            source_id=check_id,
            topic=_text(record.get("variable")) or _text(record.get("check_id"), "Validation finding"),
            native_severity=severity,
            evidence=_text(record.get("message"), "Validation finding."),
            observed=_measurement(record.get("observed")),
            expected=_measurement(record.get("expected")),
            denominator=_measurement(record.get("denominator")),
            source=_text(record.get("source")) or None,
            recommended_action=STAGE_ACTIONS[5],
            context={
                "block": _text(record.get("block")),
                "context_notes": _text(record.get("context_notes")),
            },
        ))
    return rows


def _step6_comparisons(stage: dict[str, Any]) -> dict[tuple[str, ...], dict[str, Any]]:
    """Index the Step 6 comparisons CSV, which is where Step 6 keeps its numbers."""
    path = _csv_path(stage, "comparisons_csv", "Step 6 summary")
    if path is None:
        return {}
    required = _column_contract()["step6_comparisons"]
    index: dict[tuple[str, ...], dict[str, Any]] = {}
    for record in _read_contracted_csv(path, required, "Step 6 comparisons CSV"):
        key = tuple(
            _key_part(record.get(column))
            for column in ("check_id", "variable", "year_from", "year_to", "category")
        )
        index.setdefault(key, record)
    return index


def _step6_findings(stage: dict[str, Any]) -> list[dict[str, Any]]:
    path = _csv_path(stage, "findings_csv", "Step 6 summary")
    if path is None:
        return []
    required = _column_contract()["step6_findings"]
    comparisons = _step6_comparisons(stage)
    rows: list[dict[str, Any]] = []
    for record in _read_contracted_csv(path, required, "Step 6 findings CSV"):
        issue_id = _text(record.get("issue_id"), "finding")
        severity = _text(record.get("severity"))
        if not severity:
            raise _contract_violation(
                f"Step 6 findings CSV at {path} has a row with an empty severity "
                f"(issue_id={issue_id!r}). Severity is a required column value."
            )
        key = tuple(
            _key_part(record.get(column))
            for column in ("check_id", "variable", "year_from", "year_to", "category")
        )
        matched = comparisons.get(key)
        context = {
            "check_id": _text(record.get("check_id")),
            "year_from": _key_part(record.get("year_from")),
            "year_to": _key_part(record.get("year_to")),
            "category": _key_part(record.get("category")),
            "human_response": _text(record.get("human_response")),
            "comparison_matched": matched is not None,
        }
        if matched is not None:
            context.update({
                "metric": _text(matched.get("metric")),
                "universe": _text(matched.get("universe")),
                "change_abs": _measurement(matched.get("change_abs")),
                "change_rel": _measurement(matched.get("change_rel")),
                "adaptive_score": _measurement(matched.get("adaptive_score")),
                "z_score": _measurement(matched.get("z_score")),
            })
        rows.append(_finding(
            source_step=6,
            source_id=issue_id,
            topic=_text(record.get("variable")) or _text(record.get("check_id"), "Validation finding"),
            native_severity=severity,
            evidence=_text(record.get("evidence"), "Validation finding."),
            observed=_measurement(matched.get("value_to")) if matched is not None else None,
            expected=_measurement(matched.get("value_from")) if matched is not None else None,
            denominator=None,
            source=_text(record.get("likely_cause")) or None,
            recommended_action=_text(record.get("recommended_action"), STAGE_ACTIONS[6]),
            context=context,
        ))
    return rows


def consolidate_findings(stages: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    findings.extend(_step3_findings(stages.get("step3", {}) or {}))
    findings.extend(_step4_findings(stages.get("step4", {}) or {}))
    findings.extend(_step5_findings(stages.get("step5", {}) or {}))
    findings.extend(_step6_findings(stages.get("step6", {}) or {}))

    findings.sort(key=lambda row: (
        row["priority"], row["source_step"], row["source_id"],
        row["topic"], row["native_severity"], row["evidence"],
    ))

    occurrences: dict[tuple[int, str, str], int] = {}
    for index, item in enumerate(findings, start=1):
        triple = (item["source_step"], item["source_id"], item["topic"])
        occurrence = occurrences.get(triple, 0)
        occurrences[triple] = occurrence + 1
        item["finding_id"] = _finding_id(*triple, occurrence)
        item["display_index"] = index
        item["human_decision"] = ""
        item["human_explanation"] = ""
    return findings


def _cell(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value).replace("|", "\\|").replace("\n", " ")


def _markdown(summary: dict[str, Any], findings: list[dict[str, Any]]) -> str:
    survey = summary["survey"]
    approval_name = f"{survey['countrycode']}_{survey['year']}_{survey['survey']}_Final_Review_Approval.json"
    lines = [
        "# GLD Harmonization and Validation Review", "",
        f"Survey: `{survey['countrycode']}_{survey['year']}_{survey['survey']}`", "",
        "## Pipeline outcome", "",
        f"- Status: `{summary['status']}`",
        f"- Execution failure: `{'yes' if summary['execution_failed'] else 'no'}`",
        f"- Content rejected: `{'yes' if summary.get('content_rejected') else 'no'}`",
        f"- Consolidated findings: {len(findings)}", "", "## Stage status", "",
        "| Step | Status | Execution failure | Message |", "|---:|---|---|---|",
    ]
    for key in ["step3", "step4", "step5", "step6"]:
        stage = summary["stages"].get(key, {})
        message = str(stage.get("message", "")).replace("|", "\\|")
        lines.append(f"| {key[-1]} | {stage.get('status', 'pending')} | {'yes' if stage.get('execution_failed') else 'no'} | {message} |")
    lines.extend(["", "## Consolidated findings", ""])
    if not findings:
        lines.append("No analytical findings were consolidated.")
        lines.append("")
    else:
        lines.extend([
            "Sorted by review priority (1 blocking, 2 high, 3 review, 4 informational). "
            "`Severity` is the producing step's own token and is deliberately not flattened "
            "across steps; `Priority` is the only comparable ordering.", "",
            "| ID | Step | Priority | Severity | Topic | Observed | Expected | Denominator | Evidence |",
            "|---|---:|---|---|---|---|---|---|---|",
        ])
        for item in findings:
            lines.append(
                f"| `{item['finding_id']}` | {item['source_step']} "
                f"| {item['priority']} {item['priority_label']} | {_cell(item['native_severity'])} "
                f"| `{_cell(item['topic'])}` | {_cell(item['observed'])} | {_cell(item['expected'])} "
                f"| {_cell(item['denominator'])} | {_cell(item['evidence'])} |"
            )
        lines.extend(["", "## Reviewer responses", ""])
        decisions = " | ".join(FINDING_DECISIONS)
        for item in findings:
            units = f" ({item['units']})" if item.get("units") else ""
            lines.extend([
                f"### [{item['finding_id']}] Step {item['source_step']}: {item['topic']}", "",
                f"- Display index: {item['display_index']} (layout only; quote the ID above)",
                f"- Severity: {item['native_severity']} (Step {item['source_step']} vocabulary)"
                f" / priority {item['priority']} {item['priority_label']}",
                f"- Source id: `{item['source_id']}`",
                f"- Observed: {_cell(item['observed'])}{units}",
                f"- Expected: {_cell(item['expected'])}{units}",
                f"- Denominator: {_cell(item['denominator'])}",
                f"- Source: {_cell(item['source'])}", "",
                f"Evidence: {item['evidence']}", "",
                f"Recommended action: {item['recommended_action']}", "",
                f"- Decision: <<< {decisions} >>>",
                "- Explanation: <<<  >>>", "",
            ])
    lines.extend([
        "## Review Approval", "",
        f"- Status:      <<< {' | '.join(APPROVAL_STATUSES)} >>>",
        "- Reviewer:    <<<  >>>",
        "- Explanation: <<<  >>>", "",
        "Replace every `<<< ... >>>` placeholder above, then transcribe the decisions into "
        f"`{approval_name}` against `references/final_review_approval.schema.json` and run "
        "`scripts/check_final_review_approval.py`. That checker hashes both this Markdown and "
        "the pipeline summary JSON, so editing either one after approval closes the gate.", "",
    ])
    return "\n".join(lines)


def _workbook_rows(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flatten `context` for the workbook; openpyxl cannot write a dict into a cell."""
    rows: list[dict[str, Any]] = []
    for item in findings:
        row = {key: item.get(key) for key in FINDING_COLUMN_ORDER}
        row["context"] = json.dumps(item.get("context") or {}, sort_keys=True, ensure_ascii=False, default=str)
        rows.append(row)
    return rows


def _packet_verdict(stages: dict[str, dict[str, Any]]) -> tuple[bool, bool]:
    """Split "a stage crashed" from "the content was rejected". Two booleans, not one.

    The old roll-up was a single ``failed = any(execution_failed) or
    any(status == "blocked_by_prior_failure")``, so a purely SEMANTIC stop -- a mapping
    the validator rejected, or Wave 1's Step 5 content-block channel clearing
    ``advance_to_step_6`` -- printed "Execution failure: yes" on the reviewer's report
    even though every process exited cleanly. ``outcome_classes.json`` reserves
    ``execution_failed`` for the ``execution`` class alone (``sets_execution_failed`` is
    true for exactly one class) and states that exit 2 covers ``semantic`` OR
    ``execution`` and "the exit code deliberately does not" separate them. This function
    brings the packet back into line with that registry; the caller keeps exit 2 for
    either boolean, so blocking behaviour is unchanged.

    ``content_rejected`` deliberately does NOT fire on a stage that was blocked behind an
    execution failure. NOTE (declared deviation from the Wave 2 plan snippet, which read
    ``status == "blocked_by_prior_failure" or (status == "failed" and not
    execution_failed)``): under that formula a pure Stata crash also reported
    "Content rejected: yes", because Steps 4-6 are blocked behind it -- the same
    conflation in mirror image, with no content ever judged. Downstream blockage is
    attributed to content only when no stage actually failed to execute.
    """
    execution_failed = any(bool(stage.get("execution_failed")) for stage in stages.values())
    rejected = any(
        stage.get("status") == "failed" and not stage.get("execution_failed")
        for stage in stages.values()
    )
    blocked = any(stage.get("status") == "blocked_by_prior_failure" for stage in stages.values())
    return execution_failed, rejected or (blocked and not execution_failed)


def write_final_packet(survey_root: Path, survey: dict[str, Any], stages: dict[str, dict[str, Any]]) -> dict[str, Any]:
    output = survey_root / "Work" / "Final Review"
    output.mkdir(parents=True, exist_ok=True)
    prefix = f"{survey['countrycode']}_{survey['year']}_{survey['survey']}"
    summary_path = output / f"{prefix}_Pipeline_Summary.json"
    report_path = output / f"{prefix}_Review_Report.md"
    workbook_path = output / f"{prefix}_Review.xlsx"
    findings = consolidate_findings(stages)
    execution_failed, content_rejected = _packet_verdict(stages)
    status = ("completed_with_execution_failure" if execution_failed
              else "completed_with_findings" if (content_rejected or findings)
              else "completed")
    summary = {
        "schema_version": "gld-harmonization-pipeline-output-1.0",
        "survey": {key: survey[key] for key in ("countrycode", "year", "survey")},
        "status": status, "execution_failed": execution_failed,
        "content_rejected": content_rejected, "stages": stages,
        "finding_count": len(findings),
        "outputs": {"summary_json": str(summary_path.resolve()), "report_md": str(report_path.resolve()), "workbook": str(workbook_path.resolve())},
    }
    stage_rows = [{"stage": key, "status": value.get("status"), "execution_failed": value.get("execution_failed", False), "message": value.get("message", "")} for key, value in stages.items()]
    findings_frame = pd.DataFrame(_workbook_rows(findings), columns=FINDING_COLUMN_ORDER)
    with pd.ExcelWriter(workbook_path.with_name(workbook_path.stem + ".tmp.xlsx"), engine="openpyxl") as writer:
        pd.DataFrame(stage_rows).to_excel(writer, index=False, sheet_name="stages")
        findings_frame.to_excel(writer, index=False, sheet_name="findings")
    workbook_path.with_name(workbook_path.stem + ".tmp.xlsx").replace(workbook_path)
    atomic_json(summary_path, summary)
    atomic_text(report_path, _markdown(summary, findings))
    return summary
