from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from jsonschema import validate

from .common import PipelineError, atomic_json, exactly_one, load_json, run_command, sha256_file


SUPPORTED_DATA = {".dta", ".csv", ".parquet", ".feather"}


def _script(repo_root: Path, relative: str) -> str:
    return str((repo_root / relative).resolve())


def _validate_step3_identity(response: dict[str, Any], survey: dict[str, Any]) -> None:
    expected = {
        "countrycode": survey["countrycode"],
        "year": survey["year"],
        "survey": survey["survey"],
    }
    if response["mapping"].get("survey") != expected:
        raise PipelineError("Step 3 mapping survey identity does not match the survey folder.")
    payload_survey = response["block_payload"].get("survey", {})
    normalized_payload = {
        "countrycode": payload_survey.get("countrycode"),
        "year": int(payload_survey.get("year", -1)),
        "survey": payload_survey.get("survey"),
    }
    if normalized_payload != expected:
        raise PipelineError("Step 3 block-payload survey identity does not match the survey folder.")
    setup = response["block_payload"].get("setup", {})
    expected_setup = {
        "country": survey["countrycode"],
        "year": str(survey["year"]),
        "survey": survey["survey"],
        "vermast": f"V{int(survey['vermast']):02d}",
        "veralt": f"V{int(survey['veralt']):02d}",
    }
    mismatched = [
        key for key, value in expected_setup.items() if setup.get(key) != value
    ]
    if mismatched:
        raise PipelineError(
            "Step 3 setup does not match the survey folder for: " + ", ".join(mismatched)
        )



def _source_variable_names(source_schema: Path) -> set[str]:
    names: set[str] = set()
    for unit in load_json(source_schema).get("units", []):
        for variable in unit.get("variables", []):
            if isinstance(variable, dict) and variable.get("name"):
                names.add(str(variable["name"]))
    return names


def _validate_source_collisions(payload: dict[str, Any], source_schema: Path) -> None:
    raw_names = _source_variable_names(source_schema)
    violations = []
    for row in payload.get("blocks", []):
        target = row.get("target")
        collision = row.get("source_name_collision")
        if target in raw_names and not collision:
            violations.append(str(target))
    if violations:
        raise PipelineError(
            "Raw variables collide with generated GLD targets and lack "
            "source_name_collision declarations: " + ", ".join(sorted(violations))
        )


def _archive_existing(paths: list[Path], backup_dir: Path, label: str) -> None:
    backup_dir.mkdir(parents=True, exist_ok=True)
    for path in paths:
        digest = sha256_file(path)[:12]
        destination = backup_dir / f"{path.stem}.{label}.{digest}{path.suffix}"
        if destination.exists():
            destination.unlink()
        path.replace(destination)


def _validate_stata_log(command: list[str], survey_root: Path, production: Path) -> None:
    executable = Path(command[0]).name.casefold()
    if "stata" not in executable:
        return
    log_path = survey_root / f"{production.stem}.log"
    if not log_path.is_file():
        raise PipelineError(f"Stata execution log was not created: {log_path}")
    text = log_path.read_text(encoding="utf-8", errors="replace")
    errors = re.findall(r"(?m)^r\(([1-9][0-9]*)\);\s*$", text)
    if errors:
        raise PipelineError("Stata log contains terminal error code(s): " + ", ".join(errors))
    if "end of do-file" not in text:
        raise PipelineError("Stata log does not contain a completed end-of-do-file marker.")

def write_step3_response(
    response: dict[str, Any], survey_root: Path, survey: dict[str, Any],
    repo_root: Path, template_file: Path | None, stata_command_json: Path,
    production_program: Path | None,
) -> dict[str, Any]:
    _validate_step3_identity(response, survey)
    work = survey_root / "Work" / "3 - Harmonization"
    work.mkdir(parents=True, exist_ok=True)
    prefix = survey["prefix"]
    mapping_path = work / f"{prefix}_mapping.json"
    payload_path = work / f"{prefix}_Block_Payload.json"
    source_schema = exactly_one(
        survey_root / "Work" / "1 - Metadata Comparison",
        "*_source_data_schema.json", "Step 1 source-data schema",
    )
    _validate_source_collisions(response["block_payload"], source_schema)
    atomic_json(mapping_path, response["mapping"])
    atomic_json(payload_path, response["block_payload"])

    mapping_validator = _script(repo_root, "gld-harmonization/scripts/validate_mapping.py")
    mapping_command = [
        sys.executable, mapping_validator, str(mapping_path),
        "--require-complete", "--validate-target-labels",
    ]
    if template_file:
        mapping_command.extend(["--template-file", str(template_file.resolve())])
    run_command(mapping_command, repo_root)
    block_schema = load_json(repo_root / "gld-harmonization/subskills/code-format-review/references/block_payload.schema.json")
    validate(instance=response["block_payload"], schema=block_schema)

    candidate = work / f"{prefix}_Candidate.do"
    assembly_manifest = work / f"{prefix}_Assembly_Manifest.json"
    assemble = [
        sys.executable,
        _script(repo_root, "gld-harmonization/subskills/code-format-review/scripts/assemble_harmonization_program.py"),
        "--payload", str(payload_path), "--out", str(candidate), "--manifest", str(assembly_manifest),
    ]
    if template_file:
        assemble.extend(["--template-file", str(template_file.resolve())])
    run_command(assemble, repo_root)

    production = production_program or survey_root / "Programs" / f"{survey_root.name}_ALL.do"
    format_dir = work / "Format Review"
    review = [
        sys.executable,
        _script(repo_root, "gld-harmonization/subskills/code-format-review/scripts/review_harmonization_program.py"),
        "--candidate", str(candidate), "--payload", str(payload_path),
        "--assembly-manifest", str(assembly_manifest), "--production-program", str(production),
        "--out-dir", str(format_dir), "--survey-prefix", prefix,
    ]
    if template_file:
        review.extend(["--template-file", str(template_file.resolve())])
    run_command(review, repo_root)
    review_json = format_dir / f"{prefix}_Format_Review.json"
    run_command([
        sys.executable,
        _script(repo_root, "gld-harmonization/subskills/code-format-review/scripts/validate_format_review.py"),
        str(review_json), "--require-passed",
    ], repo_root)

    command_spec = load_json(stata_command_json)
    command_schema = load_json(repo_root / "gld-harmonization-pipeline/references/stata_command.schema.json")
    validate(instance=command_spec, schema=command_schema)
    argv = command_spec.get("argv")
    if not isinstance(argv, list) or not argv or not all(isinstance(value, str) and value for value in argv):
        raise PipelineError("Stata command JSON must contain a nonempty string array named argv.")
    replacements = {
        "{program}": str(production.resolve()),
        "{survey_root}": str(survey_root.resolve()),
        "{programs_dir}": str((survey_root / "Programs").resolve()),
    }
    expanded = []
    for value in argv:
        for token, replacement in replacements.items():
            value = value.replace(token, replacement)
        expanded.append(value)
    harmonized = survey_root / "Data" / "Harmonized"
    harmonized.mkdir(parents=True, exist_ok=True)
    old_data = sorted(path for path in harmonized.iterdir() if path.is_file() and path.suffix.lower() in SUPPORTED_DATA)
    backup_dir = work / "Execution Backups"
    _archive_existing(old_data, backup_dir, "pre_step3")
    old_log = survey_root / f"{production.stem}.log"
    if old_log.is_file():
        _archive_existing([old_log], backup_dir, "pre_step3")

    run_command(expanded, survey_root)
    _validate_stata_log(expanded, survey_root, production)

    data_files = sorted(path for path in harmonized.iterdir() if path.is_file() and path.suffix.lower() in SUPPORTED_DATA)
    if len(data_files) != 1:
        raise PipelineError(f"Expected exactly one freshly created harmonized dataset after Step 3 execution; found {len(data_files)}.")
    semantic_gate = work / f"{prefix}_Semantic_Gate.json"
    run_command([
        sys.executable,
        _script(repo_root, "gld-harmonization/scripts/validate_step3_dataset.py"),
        str(data_files[0]), "--schema", str(repo_root / "gld-schema/gld_schema_seed.yaml"),
        "--out", str(semantic_gate),
    ], repo_root)
    summary = {
        "schema_version": "gld-stage-summary-1.0", "step": 3, "status": "completed",
        "execution_failed": False, "advance": True,
        "outputs": {
            "mapping": str(mapping_path.resolve()), "block_payload": str(payload_path.resolve()),
            "candidate": str(candidate.resolve()), "assembly_manifest": str(assembly_manifest.resolve()),
            "format_review": str(review_json.resolve()), "production_program": str(production.resolve()),
            "harmonized_data": str(data_files[0].resolve()), "semantic_gate": str(semantic_gate.resolve()),
        },
        "hashes": {
            "mapping": sha256_file(mapping_path), "block_payload": sha256_file(payload_path),
            "production_program": sha256_file(production), "harmonized_data": sha256_file(data_files[0]),
        },
        "findings": list(response["mapping"].get("user_review_items", [])),
    }
    summary_path = work / f"{prefix}_Harmonization_Summary.json"
    summary["outputs"]["summary"] = str(summary_path.resolve())
    atomic_json(summary_path, summary)
    return summary


def run_step4_evidence(
    survey_root: Path, survey: dict[str, Any], repo_root: Path,
    corpus_root: Path | None, archive_root: Path, gld_schema: Path,
) -> tuple[dict[str, Any], Path]:
    command = [
        sys.executable,
        _script(repo_root, "gld-prior-harmonization-comparison/scripts/compare_prior_harmonization.py"),
        "--current-survey-id", survey["prefix"], "--current-gld-root", str(survey_root),
        "--archive-root", str(archive_root),
        "--gld-schema", str(gld_schema),
    ]
    if corpus_root is not None:
        command.extend(["--corpus-root", str(corpus_root)])
    run_command(command, repo_root)
    output = survey_root / "Work" / "4 - Prior Harmonization Comparison"
    evidence = exactly_one(output, "*_Prior_Harmonization_Comparison.json", "Step 4 evidence JSON")
    run_command([
        sys.executable,
        _script(repo_root, "gld-prior-harmonization-comparison/scripts/validate_comparison.py"),
        str(evidence),
    ], repo_root)
    return load_json(evidence), evidence


def fetch_step4_context(
    survey: dict[str, Any], repo_root: Path, output_dir: Path,
) -> tuple[str, Path | None]:
    context_dir = output_dir / "Country Survey Details"
    command = [
        sys.executable,
        _script(repo_root, "gld-prior-harmonization-comparison/scripts/fetch_country_context.py"),
        "--country", survey["countrycode"], "--survey", survey["survey"], "--out-dir", str(context_dir),
    ]
    try:
        run_command(command, repo_root)
        return "passed", context_dir / "manifest.json"
    except PipelineError:
        return "not_accessible", None


def finalize_step4(
    response: dict[str, Any], evidence_path: Path, survey_root: Path,
    survey: dict[str, Any], repo_root: Path, context_status: str,
) -> dict[str, Any]:
    output = survey_root / "Work" / "4 - Prior Harmonization Comparison"
    assessment = output / f"{survey['prefix']}_Prior_Harmonization_Assessment.json"
    report = output / f"{survey['prefix']}_Prior_Harmonization_Comparison.md"
    atomic_json(assessment, {"summary": response["summary"], "notes": response["notes"]})
    run_command([
        sys.executable,
        _script(repo_root, "gld-prior-harmonization-comparison/scripts/render_assessed_report.py"),
        "--evidence-json", str(evidence_path), "--assessment-json", str(assessment), "--out", str(report),
    ], repo_root)
    run_command([
        sys.executable,
        _script(repo_root, "gld-prior-harmonization-comparison/scripts/validate_comparison.py"),
        str(evidence_path), "--require-assessment",
    ], repo_root)
    summary = {
        "schema_version": "gld-stage-summary-1.0", "step": 4,
        "status": "completed" if context_status == "passed" else "completed_with_findings",
        "execution_failed": False, "advance": True, "context_status": context_status,
        "outputs": {"comparison_json": str(evidence_path.resolve()), "report": str(report.resolve()), "assessment": str(assessment.resolve())},
        "findings": [],
    }
    summary_path = output / f"{survey['prefix']}_Prior_Harmonization_Summary.json"
    summary["outputs"]["summary"] = str(summary_path.resolve())
    atomic_json(summary_path, summary)
    return summary


def no_prior_step4(evidence_path: Path, survey: dict[str, Any]) -> dict[str, Any]:
    output = evidence_path.parent
    report = output / f"{survey['prefix']}_Prior_Harmonization_Comparison.md"
    summary = {
        "schema_version": "gld-stage-summary-1.0", "step": 4, "status": "not_applicable",
        "execution_failed": False, "advance": True, "result": "no_prior",
        "outputs": {"comparison_json": str(evidence_path.resolve()), "report": str(report.resolve())},
        "findings": [],
    }
    summary_path = output / f"{survey['prefix']}_Prior_Harmonization_Summary.json"
    summary["outputs"]["summary"] = str(summary_path.resolve())
    atomic_json(summary_path, summary)
    return summary


def run_step5(survey_root: Path, survey: dict[str, Any], repo_root: Path) -> dict[str, Any]:
    script = _script(repo_root, "gld-single-year-validation/scripts/run_single_year_validation.py")
    result = subprocess.run([sys.executable, script, "--survey-root", str(survey_root)], cwd=repo_root, text=True, capture_output=True)
    work = survey_root / "Work" / "5 - Single Year Validation"
    if result.returncode not in {0, 2}:
        raise PipelineError(result.stderr.strip() or result.stdout.strip() or "Step 5 runner failed without a finalized packet.")
    return load_json(exactly_one(work, "*_Summary.json", "Step 5 summary JSON"))


def run_step6(
    survey_root: Path, repo_root: Path, series_root: Path | None,
) -> dict[str, Any]:
    command = [sys.executable, _script(repo_root, "gld-multi-year-validation/scripts/run_multi_year_validation.py"), "--current-gld-root", str(survey_root)]
    if series_root:
        command.extend(["--series-root", str(series_root)])
    result = subprocess.run(command, cwd=repo_root, text=True, capture_output=True)
    work = survey_root / "Work" / "6 - Multi Year Validation"
    if result.returncode not in {0, 2}:
        raise PipelineError(result.stderr.strip() or result.stdout.strip() or "Step 6 runner failed without a finalized packet.")
    return load_json(exactly_one(work, "*_Summary.json", "Step 6 summary JSON"))
