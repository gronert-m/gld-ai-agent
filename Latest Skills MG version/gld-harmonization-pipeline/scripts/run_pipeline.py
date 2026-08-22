from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

from jsonschema import ValidationError

from gld_pipeline import outcomes
from gld_pipeline.common import (
    PipelineError, ReviewPending, atomic_json, atomic_text, file_record, load_json, sha256_file,
    sha256_json,
)
from gld_pipeline.intake import validate_intake
from gld_pipeline.outcomes import TaskPause
from gld_pipeline.report import write_final_packet
from gld_pipeline.stages import (
    fetch_step4_context, finalize_step4, no_prior_step4, run_step4_evidence,
    run_step5, run_step6, write_step3_response,
)
from gld_pipeline.tasks import create_task, load_response, task_fingerprint, task_id_for
from validate_pipeline_output import validate_packet

#: The file that defines what "the official template" means. Reusing its ``fetch_template``
#: rather than reimplementing the fetch keeps ONE definition of the retry policy, timeout,
#: BOM handling and line-ending normalization, so the bytes this runner pins are exactly the
#: bytes the three subprocesses would otherwise have fetched for themselves.
TEMPLATE_PROGRAM = (
    Path(__file__).resolve().parents[2]
    / "gld-harmonization" / "subskills" / "code-format-review" / "scripts" / "template_program.py"
)


def _load_fetch_template() -> Any:
    """Load ``template_program`` by FILE PATH, never by name off ``sys.path``.

    A ``sys.path`` entry would also let any other module called ``template_program`` answer
    instead, silently, and this runner would then pin bytes fetched by code it did not mean
    to run. Naming the file removes the search. A failure here is deferred rather than
    raised at import time: ``main()`` routes every exception through the outcome taxonomy,
    and a module-level raise would escape it as a bare traceback with an undefined exit code.
    """
    spec = importlib.util.spec_from_file_location("gld_code_format_review_template", TEMPLATE_PROGRAM)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.fetch_template


try:
    fetch_template = _load_fetch_template()
except Exception:  # pragma: no cover - a broken installation, reported at the call site
    fetch_template = None

MINIMUM_PYTHON = (3, 11)

#: The stage statuses that mean "this stage produced what the next one needs".
ADVANCING_STATUS = {"completed", "completed_with_findings", "not_applicable"}


def blocked_stage(step: int, message: str) -> dict[str, Any]:
    return {"schema_version": "gld-stage-summary-1.0", "step": step, "status": "blocked_by_prior_failure", "execution_failed": False, "advance": False, "message": message, "outputs": {}, "findings": []}


def stage_ok(stage: dict[str, Any]) -> bool:
    """Did this stage produce what the next stage needs?

    Not the same question as ``execution_failed``. A semantic failure -- a mapping the
    validator rejected, a survey identity that does not match the folder -- executed
    perfectly and still leaves no harmonized dataset behind, so it blocks downstream work
    while ``execution_failed`` stays false.
    """
    return not stage.get("execution_failed") and stage.get("status") in ADVANCING_STATUS


def stage_failure(step: int, exc: BaseException, at: str = "any") -> dict[str, Any]:
    """Route one exception into a stage summary carrying its outcome class."""
    if getattr(exc, "outcome_class", None):
        message = str(exc)
    else:
        message = f"Step {step} failed with an unrouted {type(exc).__name__}: {exc}"
    outcome = outcomes.outcome_of(exc, message, at)
    findings: list[dict[str, Any]] = []
    if outcome["class"] == "semantic":
        findings.append({"target": f"step{step}", "issue": message})
    return outcomes.stage_summary(step, outcome, findings=findings)


def _schema_violations(response_path: Path, schema_path: Path, exc: ValidationError) -> list[dict[str, str]]:
    """Every violation in the rejected response, so a host repairs it in one pass."""
    try:
        return outcomes.schema_violations(load_json(schema_path), load_json(response_path))
    except (OSError, ValueError, PipelineError):
        return [{
            "pointer": outcomes.json_pointer(exc.absolute_path),
            "message": exc.message,
            "schema_pointer": outcomes.json_pointer(exc.absolute_schema_path),
        }]


def await_response(
    task: dict[str, Any], task_path: Path, response_path: Path, task_dir: Path, step: int,
) -> dict[str, Any]:
    """Load the agent response, or raise ``TaskPause`` describing why the run must wait.

    Transport and contract faults are the two ways the file handshake can fail without
    saying anything about the harmonization: both pause at exit 3, and a contract fault
    writes ``{task_id}_rejection.json`` next to the packet so an automation host can
    repair the response and retry against the same task rather than read a traceback.
    Anything else is a real stage failure and is re-raised for the stage handler.
    """
    schema_path = Path(task["response_schema"])
    try:
        response = load_response(task, response_path, schema_path)
    except Exception as exc:
        outcome = outcomes.outcome_of(
            exc, f"Step {step} response at {response_path} was rejected: {exc}", at="response_load",
        )
        if outcome["class"] not in {"transport", "contract"}:
            raise
        violations = _schema_violations(response_path, schema_path, exc) if isinstance(exc, ValidationError) else []
        outcomes.write_rejection(
            task, response_path, outcome, task_dir,
            violations=violations, drift=outcome["detail"].get("drift", []),
        )
        raise TaskPause(task["stage"], task_path, response_path, outcome) from exc
    if response is None:
        outcome = outcomes.record(
            "transport", "response_absent",
            f"No response has been written yet for task {task['task_id']}.",
        )
        raise TaskPause(task["stage"], task_path, response_path, outcome)
    return response


def finalize_pipeline(survey_root: Path, survey: dict[str, Any], stages: dict[str, Any]) -> dict[str, Any]:
    summary = write_final_packet(survey_root, survey, stages)
    validate_packet(Path(summary["outputs"]["summary_json"]))
    return summary


#: Steps whose producer records a ``hashes`` object beside ``outputs``. Today only Step 3
#: does (``stages.write_step3_response``), and it records one for every output whose
#: content a later stage relies on. A summary from one of these steps that carries no
#: hashes was written by an older runner or edited by hand: it cannot be checked, so its
#: reuse is refused rather than granted on trust. A step that never recorded hashes claims
#: no verification in the first place, so requiring them there would false-block every
#: resumed run for a promise nobody made.
HASH_RECORDING_STEPS = {3}


def reusable(stage: dict[str, Any]) -> bool:
    """Can the next run stand on this finished stage, or must the stage be redone?

    Existence was the entire test until TASKS.md T5. ``stages.write_step3_response``
    records the sha256 of the mapping, the block payload, the production program and the
    harmonized dataset, and nothing ever re-read them, so a ``.dta`` edited, truncated or
    swapped after Step 3 finished was reused as though it had been validated -- and Steps
    5 and 6 then delivered verdicts about a dataset no gate had ever seen. Every recorded
    hash is now recomputed against the file on disk.

    A hash failure RAISES instead of returning False. Returning False would re-run the
    stage, which for Step 3 means minting a fresh task packet -- the "rebuild the packet
    to make the drift go away" the outcome contract forbids for input drift. The same rule
    applies pointed at outputs: the drift is reported, not erased. The ``contract`` outcome
    travels on the exception to ``main()``, which exits 3 and finalizes no packet.

    A missing output file still returns False, unchanged: nothing drifted, the stage simply
    has work to redo.
    """
    if stage.get("execution_failed") or stage.get("status") not in {"completed", "completed_with_findings", "not_applicable"}:
        return False
    outputs = stage.get("outputs", {})
    if not all(Path(path).is_file() for path in outputs.values()):
        return False
    hashes = stage.get("hashes") or {}
    step = stage.get("step")
    if not hashes:
        if step in HASH_RECORDING_STEPS:
            raise outcomes.pipeline_error(
                f"Step {step} recorded no output hashes, so reusing its outputs would claim a "
                "verification that never happened. This summary predates output hashing or was "
                "edited by hand. Delete the stage from the pipeline state file to re-run it.",
                "contract", "output_hash_unverifiable", step=step, outputs=sorted(outputs),
            )
        return True
    for key in sorted(hashes):
        path = outputs.get(key)
        if path is None:
            raise outcomes.pipeline_error(
                f"Step {step} recorded a hash for {key!r} but no output path of that name, so "
                "nothing can be compared and the reuse cannot be verified. Delete the stage from "
                "the pipeline state file to re-run it.",
                "contract", "output_hash_unverifiable", step=step, key=key, outputs=sorted(outputs),
            )
        observed = sha256_file(Path(path))
        if observed != hashes[key]:
            raise outcomes.pipeline_error(
                f"The Step {step} output {key!r} at {path} changed after the stage recorded it: "
                f"expected sha256 {hashes[key]}, found {observed}. It is not being reused, because "
                "every later verdict would describe a file no gate has seen. Restore the recorded "
                "file, or delete the stage from the pipeline state file to re-run it.",
                "contract", "output_drift",
                step=step, key=key, path=str(path),
                expected_sha256=hashes[key], observed_sha256=observed,
            )
    return True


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


def _is_environment(stage: dict[str, Any]) -> bool:
    return stage.get("outcome", {}).get("class") == "environment"


def _environment_exit(
    state_path: Path, survey: dict[str, Any], fingerprint: str, stages: dict[str, Any],
) -> tuple[None, int]:
    """Stop without finalizing a packet: the machine failed, the data was never judged.

    Recording an unreachable path or a full disk as a stage failure is how a bad
    ``--archive-root`` silently costs Step 6, the only cross-year level-break detector.
    """
    faulted = next(stage for stage in stages.values() if _is_environment(stage))
    save_state(state_path, survey, fingerprint, stages, "environment_failed")
    reason = faulted.get("outcome", {}).get("reason_code", "unclassified")
    print(f"ENVIRONMENT FAULT ({reason}): {faulted['message']}", file=sys.stderr)
    print("No packet was finalized and no claim was made about the data.", file=sys.stderr)
    return None, outcomes.exit_code("environment")


def _pause(
    state_path: Path, survey: dict[str, Any], fingerprint: str, stages: dict[str, Any],
    stage_key: str, step: int, pause: TaskPause,
) -> tuple[None, int]:
    task_path = str(pause.task_path.resolve())
    stages[stage_key] = outcomes.stage_summary(step, pause.outcome, extra={"task": task_path})
    save_state(state_path, survey, fingerprint, stages, "action_required", task_path)
    print(f"ACTION REQUIRED: {pause.task_path}")
    print(f"Write response: {pause.response_path}")
    if pause.outcome["reason_code"] != "response_absent":
        print(f"RESPONSE REJECTED ({pause.outcome['reason_code']}): {pause.outcome['message']}", file=sys.stderr)
    if pause.outcome.get("rejection_path"):
        print(f"Rejection detail: {pause.outcome['rejection_path']}", file=sys.stderr)
    return None, outcomes.exit_code(pause.outcome["class"])


def step5_verdict(step5: dict[str, Any]) -> tuple[dict[str, Any], bool, str]:
    """Separate "Step 5 declined to advance" from "Step 5 never delivered a verdict".

    The old test was ``step5.get("advance_to_step_6") is True``, which returned False for a
    truncated summary, for the string ``"true"`` and for ``1`` alike, and the runner then
    reported every one of them as "Step 5 did not approve advancement to Step 6" -- a
    validation failure dressed up as a validation decision. The summary is now schema-
    validated at its load site, so the flag is a real boolean or the stage already failed;
    anything else left is a broken summary and is failed as one, never declined.
    """
    if not stage_ok(step5):
        return step5, False, (
            f"Step 5 did not complete ({step5.get('status')}). {step5.get('message', '')}".strip()
        )
    value = step5.get("advance_to_step_6")
    if value is True:
        return step5, True, ""
    if value is False:
        return step5, False, "Step 5 completed and did not approve advancement to Step 6."
    outcome = outcomes.record(
        "semantic", "summary_schema_rejected",
        "Step 5 reported advance_to_step_6 as "
        f"{value!r}, which is not the boolean its own output schema requires. "
        "This is a broken Step 5 summary, not a decision not to advance.",
    )
    failed = outcomes.stage_summary(5, outcome, extra={"outputs": step5.get("outputs", {})})
    return failed, False, outcome["message"]


def superseded_task(stage: str, task_dir: Path, task_id: str) -> None:
    """Refuse to let a changed input quietly retire an answered task packet.

    The pinned-input check in ``load_response`` was almost unreachable: change an input and
    the fingerprint changes with it, so the runner minted a *new* task_id, found no
    response at the new path, and printed ACTION REQUIRED again. The host's answer was
    discarded with no artifact saying why -- exactly the "rebuild the packet to make the
    drift go away" the outcome contract forbids. An answered packet whose inputs no longer
    match is now a contract rejection naming the files that moved.
    """
    for path in sorted(task_dir.glob(f"{stage}_*.json"), key=lambda item: item.name.casefold()):
        if path.name.endswith("_response.json") or path.name.endswith("_rejection.json"):
            continue
        prior = load_json(path)
        if prior.get("task_id") == task_id:
            continue
        response_path = Path(prior.get("response_path", ""))
        if not response_path.is_file():
            continue
        drift = outcomes.drift_rows(prior)
        outcome = outcomes.record(
            "contract", "input_drift",
            f"The answered task {prior['task_id']} no longer matches its pinned inputs, so the "
            f"response at {response_path} cannot be accepted: "
            + (", ".join(row["path"] for row in drift) if drift else "the pinned input set itself changed")
            + f". Restore the pinned inputs to reuse that response, or delete {response_path} "
            f"to accept the changed inputs and be issued task {task_id}.",
            detail={"drift": drift, "superseded_by": task_id},
        )
        outcomes.write_rejection(prior, response_path, outcome, task_dir, drift=drift)
        raise TaskPause(stage, path, response_path, outcome)


#: Files in the crosswalk folder that are not themselves crosswalk tables.
CROSSWALK_NON_TABLES = {"index.json", "crosswalk.schema.json"}


def _require_authority(path: Path, role: str) -> Path:
    """One mandatory authority file: it must exist and it must carry bytes.

    An empty file is treated exactly like a missing one. A zero-byte crosswalk is the worse
    of the two failures, because it looks installed.
    """
    if not path.is_file() or path.stat().st_size == 0:
        raise outcomes.pipeline_error(
            f"The Step 3 authority manifest requires {role} at {path}, and it is "
            f"{'empty' if path.is_file() else 'missing'}. Without it the mapping would be judged "
            "against an incomplete standard, so no task packet is issued. This installation is "
            "missing part of the standard it validates against.",
            "environment", "authority_input_missing", authority=role, path=str(path),
        )
    return path


def _crosswalk_floor(repo: Path) -> list[Path]:
    """The ISIC/ISCO crosswalk tables the Step 3 packet must pin, or a hard stop.

    This is the floor, not the inventory: ``index.json`` plus at least one non-empty
    crosswalk table. Naming all eight tables would false-block a legitimate rename or a new
    revision; accepting the bare folder would let an empty directory pass as an authority.

    Silence here is the failure this exists to end. With no crosswalk attached the model is
    free to guess industry and occupation codes for the whole dataset, and a uniform,
    confident guess produces a file that looks entirely normal downstream.
    """
    directory = repo / "gld-harmonization" / "references" / "crosswalks"
    index = _require_authority(directory / "index.json", "the ISIC/ISCO crosswalk index")
    tables = sorted(
        (
            path for path in directory.glob("*.json")
            if path.name not in CROSSWALK_NON_TABLES and path.is_file() and path.stat().st_size > 0
        ),
        key=lambda path: path.name.casefold(),
    )
    if not tables:
        raise outcomes.pipeline_error(
            f"The ISIC/ISCO crosswalk floor at {directory} carries an index but no non-empty "
            "crosswalk table, so Step 3 would map industry and occupation codes against nothing. "
            "Restore the crosswalk tables before running Step 3.",
            "environment", "authority_input_missing",
            authority="the ISIC/ISCO crosswalk tables", path=str(directory),
        )
    return [index, *tables]


def _manual_file_inputs(repo: Path) -> list[Path]:
    """The GLD Manual Files, ADVISORY by owner decision: logged loudly, never blocking.

    The folder does not exist in this checkout, so requiring it would false-block every
    run. What it must not do is stay silent, which is what it did before: the manifest was
    quietly short and nothing said so.
    """
    manual_root = repo / "GLD Manual Files"
    paths = sorted(
        (path for path in manual_root.rglob("*") if path.is_file()),
        key=lambda path: str(path).casefold(),
    ) if manual_root.is_dir() else []
    if not paths:
        print(
            f"ADVISORY: the Step 3 authority manifest pinned no manual reference files from "
            f"{manual_root} (the folder is absent or holds no files). The packet ships without "
            "the GLD Manual Files, so the model has no manual text to cite. This is advisory and "
            "does not block the run.",
            file=sys.stderr,
        )
    return paths


def _step3_authority_inputs(repo: Path, template: Path) -> list[Path]:
    """Everything Step 3 treats as AUTHORITY, with the mandatory set actually enforced.

    Mandatory: the schema seed, the crosswalk floor, and the harmonization template. Any of
    these missing or empty is an ``environment`` fault -- exit 4, ``execution_failed``
    false, downstream blocked -- because the run then has no opinion about the data, only
    about the installation.

    The template is no longer conditional on ``--template-file``. It used to be appended
    only when a local file was supplied, which meant the live path -- the one production
    uses -- fingerprinted every authority EXCEPT the one that decides tag structure and
    which regions of the production program may be edited. By the time this function runs
    the template is always a file on disk (``_pinned_template``), so it is always pinned.

    Advisory: ``GLD Manual Files/**``. See ``_manual_file_inputs``.
    """
    paths = [_require_authority(repo / "gld-schema" / "gld_schema_seed.yaml", "the GLD schema seed")]
    paths.extend(_crosswalk_floor(repo))
    paths.extend(_manual_file_inputs(repo))
    paths.append(_require_authority(
        Path(template).resolve(), "the pinned harmonization template",
    ))
    return paths


#: Where a run writes the template bytes it pins. Deliberately NOT a ``.do`` file:
#: ``gld-identification/scripts/query_corpus_by_tag.py:77`` and
#: ``gld-harmonization/scripts/index_prior_harmonizations.py:90`` both ``rglob("*.do")``
#: over a GLD root, and the template carries every ``*<_target_>`` tag there is, so a
#: ``.do`` copy of it would be indexed as though this survey had harmonized everything.
PINNED_TEMPLATE_NAME = "_pinned_template.do.txt"


def _pinned_template(pipeline_work: Path, template_file: str | None) -> Path:
    """The one copy of the template this run uses, on disk, before anything is fingerprinted.

    The defect this closes (TASKS.md T9). The template was appended to the Step 3 pinned
    inputs ONLY when ``--template-file`` was passed. In the live path it was pulled from a
    mutable URL by three separate subprocesses -- ``validate_mapping.py`` (via
    ``read_template``), ``assemble_harmonization_program.py`` and
    ``review_harmonization_program.py`` (both via ``fetch_template``) -- and every one of
    those fetches happened AFTER the response handshake. Two silent consequences: two runs
    on different days shared a ``task_id`` while running a different program, and the three
    fetches inside a SINGLE run could disagree with each other, so the file that was
    reviewed need not have been the file that was assembled.

    Fetching once, here, fixes both. The bytes land in a file, the file joins the Step 3
    authority manifest and therefore the ``task_fingerprint``, and the same path is handed
    to all three subprocesses as ``--template-file``, so none of them fetches anything.
    What was fingerprinted is what ran.

    Why pin the bytes rather than verify the response's ``template_sha256``: that field is
    self-reported by the agent (``provenance.schema.json``, nullable), it describes what the
    agent looked at rather than what the subprocesses will execute against, and checking it
    would still leave the three live fetches free to disagree. Hashing the bytes the run
    actually uses needs no cooperation from anyone.

    A fetch failure is ``environment``/``authority_input_missing``: the installation could
    not reach the standard it validates against. It says nothing about the data, exits 4,
    and finalizes no packet.
    """
    if template_file:
        return Path(template_file).resolve()
    pinned = pipeline_work / PINNED_TEMPLATE_NAME
    if fetch_template is None:
        raise outcomes.pipeline_error(
            f"This installation has no readable {TEMPLATE_PROGRAM}, so the runner cannot "
            "fetch the official template and Step 3 has nothing to pin. Reinstall "
            "gld-harmonization, or pass --template-file.",
            "environment", "authority_input_missing",
            authority="the code-format-review template loader", path=str(TEMPLATE_PROGRAM),
        )
    try:
        text, _meta = fetch_template()
    except Exception as exc:
        raise outcomes.pipeline_error(
            "The official GLD harmonization template could not be fetched, so Step 3 has no "
            f"template to pin and no task packet is issued: {exc}. Supply --template-file to "
            "run against a known-good local copy.",
            "environment", "authority_input_missing",
            authority="the official GLD harmonization template", path=str(pinned),
        ) from exc
    # An empty body is written out and then rejected by ``_require_authority`` exactly like
    # an empty ``--template-file``: a zero-byte authority is the worse failure, because it
    # looks fetched.
    atomic_text(pinned, text)
    return pinned.resolve()


def run(args: argparse.Namespace) -> tuple[dict[str, Any] | None, int]:
    if sys.version_info < MINIMUM_PYTHON:
        raise outcomes.pipeline_error(
            f"Python {MINIMUM_PYTHON[0]}.{MINIMUM_PYTHON[1]} or newer is required.",
            "environment", "python_version_unsupported",
            observed=".".join(str(part) for part in sys.version_info[:3]),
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
        # The authority manifest is assembled here, outside the stage handlers below, so a
        # raise would leave the run as a bare traceback and an exit code the contract does
        # not define. Route it through the same taxonomy every other stage fault uses.
        authority: dict[str, Any] | None = None
        try:
            # Materialized INSIDE this branch, not beside ``runtime_files`` above, so a run
            # that reuses a finished Step 3 still needs no network: its outputs are already
            # hash-verified against the template that produced them, and re-fetching only to
            # re-derive a fingerprint nothing consults would turn every offline resume into a
            # network dependency. Template drift that matters is drift on a Step 3 that has
            # to be redone, and that lands here.
            template = _pinned_template(pipeline_work, args.template_file)
            inputs = list(intake["paths"].values()) + _step3_authority_inputs(repo, template)
            fingerprint = task_fingerprint("step3", intake["fingerprint"], inputs + _instruction_paths(repo))
        except Exception as exc:
            authority = step3 = stage_failure(3, exc)
        if authority is None:
            try:
                superseded_task("step3", task_dir, task_id_for("step3", "harmonization_payload", fingerprint))
            except TaskPause as pause:
                return _pause(state_path, survey, runtime_fingerprint, stages, "step3", 3, pause)
            task, task_path, response_path = create_task(
                "step3", "harmonization_payload",
                "Apply the approved Step 1 metadata resolutions and Step 2 identification resolutions. Produce only a schema-valid mapping and structured block payload; do not write a free-form production program.",
                _instruction_paths(repo), inputs,
                repo / "gld-harmonization-pipeline/references/step3_agent_response.schema.json",
                task_dir, fingerprint,
            )
            try:
                response = await_response(task, task_path, response_path, task_dir, 3)
            except TaskPause as pause:
                return _pause(state_path, survey, runtime_fingerprint, stages, "step3", 3, pause)
            try:
                step3 = write_step3_response(
                    # ``template`` and not ``args.template_file``: this is the path that was
                    # fingerprinted, and handing it to all three subprocesses is what stops
                    # them fetching the live URL and disagreeing with each other.
                    response, survey_root, survey, repo, template,
                    Path(args.stata_command_json).resolve(),
                    Path(args.production_program).resolve() if args.production_program else None,
                )
            except Exception as exc:
                step3 = stage_failure(3, exc)
        stages["step3"] = step3
        save_state(state_path, survey, runtime_fingerprint, stages, "running")
        if _is_environment(step3):
            return _environment_exit(state_path, survey, runtime_fingerprint, stages)

    if not stage_ok(step3):
        detail = step3.get("message") or "Step 3 did not complete."
        stages["step4"] = blocked_stage(4, f"Step 3 did not produce a valid executable harmonization. {detail}")
        stages["step5"] = blocked_stage(5, f"Step 3 did not produce a valid harmonized dataset. {detail}")
        stages["step6"] = blocked_stage(6, f"Step 3 did not produce a valid harmonized dataset. {detail}")
        summary = finalize_pipeline(survey_root, survey, stages)
        save_state(state_path, survey, runtime_fingerprint, stages, "finalized")
        return summary, outcomes.exit_code(step3.get("outcome", {}).get("class", "execution"))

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
                superseded_task("step4", task_dir, task_id_for("step4", "prior_comparison_assessment", fingerprint))
                task, task_path, response_path = create_task(
                    "step4", "prior_comparison_assessment",
                    "Explain the deterministic prior-harmonization evidence. Supply notes only for every required target; do not alter deterministic booleans, hashes, selection, or comparison evidence.",
                    step4_instructions,
                    step4_inputs, repo / "gld-harmonization-pipeline/references/step4_agent_response.schema.json",
                    task_dir, fingerprint,
                )
                response = await_response(task, task_path, response_path, task_dir, 4)
                step4 = finalize_step4(response, evidence_path, survey_root, survey, repo, context_status)
        except TaskPause as pause:
            return _pause(state_path, survey, runtime_fingerprint, stages, "step4", 4, pause)
        except Exception as exc:
            step4 = stage_failure(4, exc)
        stages["step4"] = step4
        save_state(state_path, survey, runtime_fingerprint, stages, "running")
        if _is_environment(step4):
            return _environment_exit(state_path, survey, runtime_fingerprint, stages)

    step5 = stages.get("step5", {})
    if not reusable(step5):
        try:
            step5 = run_step5(survey_root, survey, repo)
        except Exception as exc:
            step5 = stage_failure(5, exc, at="summary_load")
        stages["step5"] = step5
        save_state(state_path, survey, runtime_fingerprint, stages, "running")
        if _is_environment(step5):
            return _environment_exit(state_path, survey, runtime_fingerprint, stages)

    step5, advance, reason = step5_verdict(step5)
    stages["step5"] = step5
    if not stage_ok(step4):
        stages["step6"] = blocked_stage(
            6, f"Step 4 did not complete ({step4.get('status')}). {step4.get('message', '')}".strip()
        )
    elif not advance:
        stages["step6"] = blocked_stage(6, reason)
    else:
        step6 = stages.get("step6", {})
        if not reusable(step6):
            try:
                step6 = run_step6(survey_root, repo, Path(args.series_root).resolve() if args.series_root else None)
            except Exception as exc:
                step6 = stage_failure(6, exc, at="summary_load")
            stages["step6"] = step6
            if _is_environment(step6):
                return _environment_exit(state_path, survey, runtime_fingerprint, stages)

    summary = finalize_pipeline(survey_root, survey, stages)
    save_state(state_path, survey, runtime_fingerprint, stages, "finalized")
    # ``outcome_classes.json`` (exit_codes, "2"): a finalized packet carrying a stage
    # failure of class `semantic` OR `execution`, and "the exit code deliberately does
    # not" tell them apart. Reading only ``execution_failed`` here was the reason the
    # roll-up could not be narrowed to the execution class without a content-blocked run
    # silently starting to exit 0. Both booleans block; the packet says which one it was.
    return summary, 2 if (summary["execution_failed"] or summary["content_rejected"]) else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the provider-neutral GLD Steps 3-6 pipeline.")
    parser.add_argument("--survey-root", required=True)
    parser.add_argument("--stata-command-json", required=True, help="JSON object with an argv array; supports {program}, {survey_root}, and {programs_dir} placeholders.")
    parser.add_argument("--template-file", help="Pinned template for offline/testing use; omit to fetch the official live template once, pin it under Work/Pipeline, and hash it into the Step 3 task.")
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
    """Exit 1 is reserved and must stay unreachable.

    Every exception is routed through the taxonomy and exits with its class's code, so a
    malformed response can no longer kill the run with a raw traceback and an exit code
    the contract does not define. ``BaseException`` is deliberately not caught: a
    ``KeyboardInterrupt`` is not a pipeline outcome.
    """
    try:
        summary, exit_code = run(build_parser().parse_args())
    except Exception as exc:
        outcome = outcomes.outcome_of(exc, f"The pipeline could not finish: {exc}")
        print(
            f"PIPELINE {outcome['class'].upper()} FAILURE [{outcome['reason_code']}]: {outcome['message']}",
            file=sys.stderr,
        )
        raise SystemExit(outcome["exit_code"])
    if summary:
        print(json.dumps(summary, indent=2))
    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
