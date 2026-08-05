from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from gld_pipeline.common import PipelineError, ReviewPending, atomic_json, file_record, load_json, sha256_json
from gld_pipeline.intake import validate_intake
from gld_pipeline.report import write_final_packet
from gld_pipeline.stages import (
    fetch_step4_context, finalize_step4, no_prior_step4, run_step4_evidence,
    run_step5, run_step6, write_step3_response,
)
from gld_pipeline.tasks import create_task, load_response, task_fingerprint
from validate_pipeline_output import validate_packet

MINIMUM_PYTHON = (3, 11)


def failed_stage(step: int, message: str) -> dict[str, Any]:
    return {"schema_version": "gld-stage-summary-1.0", "step": step, "status": "failed", "execution_failed": True, "advance": False, "message": message, "outputs": {}, "findings": []}


def blocked_stage(step: int, message: str) -> dict[str, Any]:
    return {"schema_version": "gld-stage-summary-1.0", "step": step, "status": "blocked_by_prior_failure", "execution_failed": False, "advance": False, "message": message, "outputs": {}, "findings": []}


def finalize_pipeline(survey_root: Path, survey: dict[str, Any], stages: dict[str, Any]) -> dict[str, Any]:
    summary = write_final_packet(survey_root, survey, stages)
    validate_packet(Path(summary["outputs"]["summary_json"]))
    return summary


def reusable(stage: dict[str, Any]) -> bool:
    if stage.get("execution_failed") or stage.get("status") not in {"completed", "completed_with_findings", "not_applicable"}:
        return False
    return all(Path(path).is_file() for path in stage.get("outputs", {}).values())


def save_state(path: Path, survey: dict[str, Any], fingerprint: str, stages: dict[str, Any], status: str, active_task: str | None = None) -> None:
    atomic_json(path, {
        "schema_version": "gld-harmonization-pipeline-state-1.0",
        "survey": {key: survey[key] for key in ("countrycode", "year", "survey")},
        "fingerprint": fingerprint, "status": status, "active_task": active_task, "stages": stages,
    })


def _instruction_paths(repo: Path) -> list[Path]:
    paths = [repo / "gld-harmonization" / "SKILL.md"]
    paths.extend(sorted((repo / "gld-harmonization" / "subskills").glob("*/SKILL.md"), key=lambda path: str(path).casefold()))
    references = repo / "gld-harmonization" / "references"
    paths.extend(sorted(
        (path for path in references.iterdir() if path.is_file()),
        key=lambda path: path.name.casefold(),
    ))
    return paths


def _step3_authority_inputs(repo: Path, template_file: str | None) -> list[Path]:
    paths = [repo / "gld-schema" / "gld_schema_seed.yaml"]
    manual_root = repo / "GLD Manual Files"
    paths.extend(sorted(
        (path for path in manual_root.rglob("*") if path.is_file()),
        key=lambda path: str(path).casefold(),
    ))
    if template_file:
        paths.append(Path(template_file).resolve())
    return paths


def run(args: argparse.Namespace) -> tuple[dict[str, Any] | None, int]:
    if sys.version_info < MINIMUM_PYTHON:
        raise PipelineError(
            f"Python {MINIMUM_PYTHON[0]}.{MINIMUM_PYTHON[1]} or newer is required."
        )
    repo = Path(__file__).resolve().parents[2]
    survey_root = Path(args.survey_root).resolve()
    try:
        intake = validate_intake(survey_root, repo)
    except ReviewPending as exc:
        print(f"REVIEW REQUIRED: {exc}", file=sys.stderr)
        return None, 3
    survey = intake["survey"]
    pipeline_work = survey_root / "Work" / "Pipeline"
    task_dir = pipeline_work / "Agent Tasks"
    state_path = pipeline_work / f"{survey['prefix']}_Pipeline_State.json"
    runtime_files = [Path(args.stata_command_json).resolve()]
    if args.template_file:
        runtime_files.append(Path(args.template_file).resolve())
    runtime_files.extend(sorted(task_dir.glob("step3_*_response.json"), key=lambda path: path.name.casefold()))
    runtime_fingerprint = sha256_json({
        "intake": intake["fingerprint"], "runtime_files": [file_record(path) for path in runtime_files],
        "corpus_root": str(Path(args.corpus_root).resolve()) if args.corpus_root else None, "archive_root": str(Path(args.archive_root).resolve()),
        "series_root": str(Path(args.series_root).resolve()) if args.series_root else None,
    })
    state = load_json(state_path) if state_path.is_file() else {}
    stages: dict[str, dict[str, Any]] = state.get("stages", {}) if state.get("fingerprint") == runtime_fingerprint else {}
    stages["intake"] = {"status": "completed", "execution_failed": False, "advance": True, "outputs": {key: str(path) for key, path in intake["paths"].items()}}

    step3 = stages.get("step3", {})
    if not reusable(step3):
        inputs = list(intake["paths"].values()) + _step3_authority_inputs(repo, args.template_file)
        fingerprint = task_fingerprint("step3", intake["fingerprint"], inputs + _instruction_paths(repo))
        task, task_path, response_path = create_task(
            "step3", "harmonization_payload",
            "Apply the approved Step 1 metadata resolutions and Step 2 identification resolutions. Produce only a schema-valid mapping and structured block payload; do not write a free-form production program.",
            _instruction_paths(repo), inputs,
            repo / "gld-harmonization-pipeline/references/step3_agent_response.schema.json",
            task_dir, fingerprint,
        )
        response = load_response(task, response_path, Path(task["response_schema"]))
        if response is None:
            stages["step3"] = {"status": "action_required", "execution_failed": False, "advance": False, "task": str(task_path.resolve())}
            save_state(state_path, survey, runtime_fingerprint, stages, "action_required", str(task_path.resolve()))
            print(f"ACTION REQUIRED: {task_path}")
            print(f"Write response: {response_path}")
            return None, 3
        try:
            step3 = write_step3_response(
                response, survey_root, survey, repo,
                Path(args.template_file).resolve() if args.template_file else None,
                Path(args.stata_command_json).resolve(),
                Path(args.production_program).resolve() if args.production_program else None,
            )
        except Exception as exc:
            step3 = failed_stage(3, f"{type(exc).__name__}: {exc}")
        stages["step3"] = step3
        save_state(state_path, survey, runtime_fingerprint, stages, "running")

    if step3.get("execution_failed"):
        stages["step4"] = blocked_stage(4, "Step 3 did not produce a valid executable harmonization.")
        stages["step5"] = blocked_stage(5, "Step 3 did not produce a valid harmonized dataset.")
        stages["step6"] = blocked_stage(6, "Step 3 did not produce a valid harmonized dataset.")
        summary = finalize_pipeline(survey_root, survey, stages)
        save_state(state_path, survey, runtime_fingerprint, stages, "finalized")
        return summary, 2

    step4 = stages.get("step4", {})
    if not reusable(step4):
        try:
            evidence, evidence_path = run_step4_evidence(
                survey_root, survey, repo, Path(args.corpus_root).resolve() if args.corpus_root else None,
                Path(args.archive_root).resolve(), repo / "gld-schema/gld_schema_seed.yaml",
            )
            if evidence["status"] == "no_prior":
                step4 = no_prior_step4(evidence_path, survey)
            else:
                context_status, context_manifest = fetch_step4_context(survey, repo, evidence_path.parent)
                step4_inputs = [evidence_path]
                if context_manifest:
                    step4_inputs.append(context_manifest)
                previous_doc = evidence.get("inputs", {}).get("previous_documentation")
                if previous_doc and Path(previous_doc).is_dir():
                    step4_inputs.extend(sorted((path for path in Path(previous_doc).rglob("*") if path.is_file()), key=lambda path: str(path).casefold()))
                step4_instructions = [
                    repo / "gld-prior-harmonization-comparison/SKILL.md",
                    repo / "gld-prior-harmonization-comparison/references/comparison_rules.md",
                ]
                fingerprint = task_fingerprint(
                    "step4", intake["fingerprint"], step4_inputs + step4_instructions,
                )
                task, task_path, response_path = create_task(
                    "step4", "prior_comparison_assessment",
                    "Explain the deterministic prior-harmonization evidence. Supply notes only for every required target; do not alter deterministic booleans, hashes, selection, or comparison evidence.",
                    step4_instructions,
                    step4_inputs, repo / "gld-harmonization-pipeline/references/step4_agent_response.schema.json",
                    task_dir, fingerprint,
                )
                response = load_response(task, response_path, Path(task["response_schema"]))
                if response is None:
                    stages["step4"] = {"status": "action_required", "execution_failed": False, "advance": False, "task": str(task_path.resolve())}
                    save_state(state_path, survey, runtime_fingerprint, stages, "action_required", str(task_path.resolve()))
                    print(f"ACTION REQUIRED: {task_path}")
                    print(f"Write response: {response_path}")
                    return None, 3
                step4 = finalize_step4(response, evidence_path, survey_root, survey, repo, context_status)
        except Exception as exc:
            step4 = failed_stage(4, f"{type(exc).__name__}: {exc}")
        stages["step4"] = step4
        save_state(state_path, survey, runtime_fingerprint, stages, "running")

    step5 = stages.get("step5", {})
    if not reusable(step5):
        try:
            step5 = run_step5(survey_root, survey, repo)
        except Exception as exc:
            step5 = failed_stage(5, f"{type(exc).__name__}: {exc}")
        stages["step5"] = step5
        save_state(state_path, survey, runtime_fingerprint, stages, "running")

    step4_failed = bool(step4.get("execution_failed"))
    step5_advance = step5.get("advance_to_step_6") is True
    if step4_failed or not step5_advance:
        reason = "Step 4 execution failed." if step4_failed else "Step 5 did not approve advancement to Step 6."
        stages["step6"] = blocked_stage(6, reason)
    else:
        step6 = stages.get("step6", {})
        if not reusable(step6):
            try:
                step6 = run_step6(survey_root, repo, Path(args.series_root).resolve() if args.series_root else None)
            except Exception as exc:
                step6 = failed_stage(6, f"{type(exc).__name__}: {exc}")
            stages["step6"] = step6

    summary = finalize_pipeline(survey_root, survey, stages)
    save_state(state_path, survey, runtime_fingerprint, stages, "finalized")
    return summary, 2 if summary["execution_failed"] else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the provider-neutral GLD Steps 3-6 pipeline.")
    parser.add_argument("--survey-root", required=True)
    parser.add_argument("--stata-command-json", required=True, help="JSON object with an argv array; supports {program}, {survey_root}, and {programs_dir} placeholders.")
    parser.add_argument("--template-file", help="Pinned template for offline/testing use; omit to require the official live template.")
    parser.add_argument("--production-program")
    parser.add_argument(
        "--corpus-root",
        help=(
            "Folder whose immediate children are COUNTRYCODE folders (e.g. the parent of "
            "'ZAF/'), used by Step 4 to find prior-year surveys. Defaults to survey-root's "
            "great-grandparent (CORPUS/COUNTRY/COUNTRY_YYYY_Survey/COUNTRY_YYYY_Survey_V##_M_V##_A_GLD)."
        ),
    )
    parser.add_argument("--archive-root", default=r"C:\Users\wb529026\WBG\GLD - GLD Files")
    parser.add_argument("--series-root")
    return parser


def main() -> None:
    try:
        summary, exit_code = run(build_parser().parse_args())
        if summary:
            print(json.dumps(summary, indent=2))
        raise SystemExit(exit_code)
    except (OSError, ValueError, PipelineError) as exc:
        print(f"PIPELINE STARTUP FAILED: {exc}", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
