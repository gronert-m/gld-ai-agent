from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

from .common import PipelineError, ReviewPending, identity, load_json, run_command, sha256_file, sha256_json


def _required(path: Path, label: str) -> Path:
    if not path.is_file():
        raise PipelineError(f"Missing {label}: {path}")
    return path


def _same_survey(actual: dict[str, Any], expected: dict[str, Any], label: str) -> None:
    normalized = {
        "countrycode": str(actual.get("countrycode", actual.get("country", ""))),
        "year": int(actual.get("year", -1)),
        "survey": str(actual.get("survey", "")),
    }
    target = {key: expected[key] for key in ("countrycode", "year", "survey")}
    if normalized != target:
        raise PipelineError(f"{label} survey identity {normalized} does not match {target}.")


def _run_review_validator(command: list[str], repo_root: Path, label: str) -> None:
    result = subprocess.run(command, cwd=repo_root, text=True, capture_output=True)
    if result.returncode == 0:
        return
    detail = result.stderr.strip() or result.stdout.strip() or f"exit code {result.returncode}"
    if result.returncode == 3:
        raise ReviewPending(f"{label} is complete but not approved: {detail}")
    raise PipelineError(f"{label} is malformed: {detail}")


def _ensure_review_gate(
    *, label: str, report: Path, sidecar: Path, approval: Path,
    validator_command: list[str], checker_command: list[str], repo_root: Path,
) -> None:
    if approval.is_file():
        previous = load_json(approval)
        report_matches = previous.get("source_report_sha256") == sha256_file(report)
        sidecar_matches = previous.get("source_sidecar_sha256") == sha256_file(sidecar)
        if report_matches and sidecar_matches:
            if previous.get("status") != "approved":
                raise ReviewPending(f"{label} status is {previous.get('status')}.")
            run_command(checker_command, repo_root)
            return
        if report_matches and not sidecar_matches:
            raise PipelineError(
                f"{label} machine sidecar changed after human approval while the reviewed Markdown did not. "
                "Regenerate the report and obtain a new human review."
            )
        # The human-edited Markdown changed, so create a new approval from it.
    _run_review_validator(validator_command, repo_root, label)
    run_command(checker_command, repo_root)


def _optional_step1_artifacts(work1: Path, prefix: str) -> dict[str, Path]:
    """Discover optional questionnaire artifacts without making them prerequisites."""
    paths: dict[str, Path] = {}
    for suffix, key in (
        ("_Questionnaire_Dictionary.json", "questionnaire_dictionary_json"),
        ("_Questionnaire_Dictionary.md", "questionnaire_dictionary_md"),
    ):
        matches = sorted(work1.glob(f"{prefix}*{suffix}"), key=lambda path: path.name.casefold())
        if len(matches) > 1:
            raise PipelineError(f"Found multiple optional Step 1 {key} artifacts: {[path.name for path in matches]}")
        if matches:
            paths[key] = matches[0].resolve()
    for index, path in enumerate(
        sorted(work1.glob(f"{prefix}*_questionnaire_alignment.csv"), key=lambda item: item.name.casefold()),
        start=1,
    ):
        paths[f"questionnaire_alignment_{index:03d}"] = path.resolve()
    return paths


def validate_intake(survey_root: Path, repo_root: Path) -> dict[str, Any]:
    survey = identity(survey_root)
    prefix = survey["prefix"]
    work1 = survey_root / "Work" / "1 - Metadata Comparison"
    work2 = survey_root / "Work" / "2 - Identification"
    metadata_report = _required(work1 / f"{prefix}_Metadata_Comparison.md", "Step 1 Metadata Comparison Markdown")
    metadata_json = _required(work1 / f"{prefix}_Metadata_Comparison.json", "Step 1 Metadata Comparison JSON")
    source_schema = _required(work1 / f"{prefix}_source_data_schema.json", "Step 1 source-data schema")
    identification_report = _required(work2 / f"{prefix}_Identification_Report.md", "Step 2 Identification Report Markdown")
    decisions_json = _required(work2 / f"{prefix}_Identification_Decisions.json", "Step 2 Identification Decisions JSON")

    metadata_approval = work1 / f"{prefix}_Metadata_Review_Approval.json"
    identification_approval = work2 / f"{prefix}_Identification_Review_Approval.json"
    _ensure_review_gate(
        label="metadata review", report=metadata_report, sidecar=metadata_json,
        approval=metadata_approval, repo_root=repo_root,
        validator_command=[
            sys.executable, str(repo_root / "gld-metadata-review/scripts/validate_metadata_review.py"),
            "--report", str(metadata_report), "--comparison-json", str(metadata_json),
        ],
        checker_command=[
            sys.executable, str(repo_root / "gld-identification/scripts/check_metadata_review_approval.py"),
            "--approval-json", str(metadata_approval), "--report", str(metadata_report),
            "--comparison-json", str(metadata_json),
        ],
    )
    _ensure_review_gate(
        label="identification review", report=identification_report, sidecar=decisions_json,
        approval=identification_approval, repo_root=repo_root,
        validator_command=[
            sys.executable, str(repo_root / "gld-identification-review/scripts/validate_identification_review.py"),
            "--report", str(identification_report), "--decisions-json", str(decisions_json),
        ],
        checker_command=[
            sys.executable, str(repo_root / "gld-harmonization/scripts/check_identification_review_approval.py"),
            "--approval-json", str(identification_approval), "--report", str(identification_report),
            "--decisions-json", str(decisions_json),
        ],
    )

    metadata_approval = _required(metadata_approval, "metadata approval JSON")
    identification_approval = _required(identification_approval, "identification approval JSON")
    metadata_value = load_json(metadata_approval)
    identification_value = load_json(identification_approval)
    if metadata_value.get("status") != "approved" or identification_value.get("status") != "approved":
        raise PipelineError("Both human reviews must have status approved.")
    _same_survey(metadata_value.get("survey", {}), survey, "Metadata approval")
    _same_survey(identification_value.get("survey", {}), survey, "Identification approval")

    paths = {
        "metadata_report": metadata_report.resolve(),
        "metadata_json": metadata_json.resolve(),
        "source_schema": source_schema.resolve(),
        "metadata_approval": metadata_approval.resolve(),
        "identification_report": identification_report.resolve(),
        "decisions_json": decisions_json.resolve(),
        "identification_approval": identification_approval.resolve(),
    }
    paths.update(_optional_step1_artifacts(work1, prefix))
    fingerprint = sha256_json({
        key: load_json(path) if path.suffix == ".json" else path.read_text(encoding="utf-8-sig")
        for key, path in paths.items()
    })
    return {"survey": survey, "paths": paths, "fingerprint": fingerprint}
