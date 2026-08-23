from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from jsonschema import ValidationError, validate

from . import outcomes
from .common import PipelineError, atomic_json, exactly_one, load_json, run_command, sha256_file


SUPPORTED_DATA = {".dta", ".csv", ".parquet", ".feather"}

#: Step 5 and Step 6 both publish a summary schema that the runner never called. TASKS.md T4.
SUMMARY_SCHEMAS = {
    5: "gld-single-year-validation/references/validation_output.schema.json",
    6: "gld-multi-year-validation/references/multi_year_output.schema.json",
}


def _script(repo_root: Path, relative: str) -> str:
    return str((repo_root / relative).resolve())


def _stage_command(
    command: list[str], cwd: Path, outcome_class: str, reason_code: str,
) -> None:
    """Run a sub-command and re-raise its failure carrying an outcome class.

    ``run_command`` raises a bare ``PipelineError`` whose type says nothing about whether
    the mapping was rejected, Stata died, or the disk was full. The call site knows, so
    the call site names it.
    """
    try:
        run_command(command, cwd)
    except PipelineError as exc:
        if getattr(exc, "outcome_class", None):
            raise
        raise outcomes.pipeline_error(str(exc), outcome_class, reason_code, command=command[:2]) from exc


def _validate_summary(summary: dict[str, Any], schema_path: Path, step: int) -> dict[str, Any]:
    """Validate a sub-skill summary against the schema that sub-skill already publishes.

    A schema failure here is a distinct, loud ``semantic`` outcome. It must never reach
    ``run_pipeline`` as a truncated dict whose missing ``advance_to_step_6`` reads as a
    considered decision not to advance -- that reported a validation *failure* as a
    validation *decision* and silently deleted Step 6, the only cross-year level-break
    detector in the system.
    """
    try:
        schema = load_json(schema_path)
    except OSError as exc:
        raise outcomes.pipeline_error(
            f"Step {step} summary schema is unreadable at {schema_path}: {exc}",
            "environment", "path_missing",
        ) from exc
    try:
        validate(instance=summary, schema=schema)
    except ValidationError as exc:
        raise outcomes.pipeline_error(
            f"Step {step} summary does not satisfy {schema.get('$id', schema_path.name)} "
            f"at {outcomes.json_pointer(exc.absolute_path) or '(root)'}: {exc.message}",
            "semantic", "summary_schema_rejected",
            schema_id=schema.get("$id"),
            violations=outcomes.schema_violations(schema, summary),
        ) from exc
    return summary


def _load_stage_summary(work: Path, label: str, repo_root: Path, step: int) -> dict[str, Any]:
    summary_path = exactly_one(work, "*_Summary.json", label)
    try:
        summary = load_json(summary_path)
    except json.JSONDecodeError as exc:
        raise outcomes.pipeline_error(
            f"{label} at {summary_path} is not parseable JSON: {exc}",
            "semantic", "summary_schema_rejected",
        ) from exc
    return _validate_summary(summary, repo_root / SUMMARY_SCHEMAS[step], step)


def _validate_step3_identity(response: dict[str, Any], survey: dict[str, Any]) -> None:
    expected = {
        "countrycode": survey["countrycode"],
        "year": survey["year"],
        "survey": survey["survey"],
    }
    if response["mapping"].get("survey") != expected:
        raise outcomes.pipeline_error(
            "Step 3 mapping survey identity does not match the survey folder.",
            "semantic", "identity_mismatch",
            produced=response["mapping"].get("survey"), expected=expected,
        )
    payload_survey = response["block_payload"].get("survey", {})
    normalized_payload = {
        "countrycode": payload_survey.get("countrycode"),
        "year": int(payload_survey.get("year", -1)),
        "survey": payload_survey.get("survey"),
    }
    if normalized_payload != expected:
        raise outcomes.pipeline_error(
            "Step 3 block-payload survey identity does not match the survey folder.",
            "semantic", "identity_mismatch",
            produced=normalized_payload, expected=expected,
        )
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
        raise outcomes.pipeline_error(
            "Step 3 setup does not match the survey folder for: " + ", ".join(mismatched),
            "semantic", "identity_mismatch",
            produced={key: setup.get(key) for key in mismatched},
            expected={key: expected_setup[key] for key in mismatched},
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
        raise outcomes.pipeline_error(
            "Raw variables collide with generated GLD targets and lack "
            "source_name_collision declarations: " + ", ".join(sorted(violations)),
            "semantic", "source_name_collision", targets=sorted(violations),
        )


def _archive_existing(paths: list[Path], backup_dir: Path, label: str) -> None:
    backup_dir.mkdir(parents=True, exist_ok=True)
    for path in paths:
        digest = sha256_file(path)[:12]
        destination = backup_dir / f"{path.stem}.{label}.{digest}{path.suffix}"
        if destination.exists():
            destination.unlink()
        path.replace(destination)


#: The one declared engine whose log the gate reads. Anything else must say so.
STATA_ENGINE = "stata"


def _expand_command_tokens(value: str, replacements: dict[str, str]) -> str:
    for token, replacement in replacements.items():
        value = value.replace(token, replacement)
    return value


def _resolve_stata_log_path(
    command_spec: dict[str, Any], survey_root: Path, production: Path,
    replacements: dict[str, str] | None = None,
) -> Path:
    """The single answer to "where is this run's log?".

    Called once by ``run_step3`` and its result handed to *both* the pre-run archival and
    the gate. Two independent resolutions is exactly how a stale log survives: the
    archival clears ``<survey_root>/<program>.log`` while a wrapper writes somewhere else,
    and the gate then reads a previous run's clean log and passes a run that failed.
    """
    declared = command_spec.get("log_path")
    if isinstance(declared, str) and declared.strip():
        expanded = _expand_command_tokens(declared.strip(), replacements or {})
        path = Path(expanded)
        return path if path.is_absolute() else survey_root / path
    return survey_root / f"{production.stem}.log"


def _validate_stata_log(
    command: list[str], survey_root: Path, production: Path,
    *, engine: str | None = None, log_path: Path | None = None,
) -> None:
    """Assert the do-file actually completed, whatever the executor is called.

    Stata exits 0 even after a terminal ``r(nnn)`` error, so the log is the only reliable
    signal that the program ran to the end. This used to be gated on ``"stata" in
    Path(argv[0]).name`` -- an inference from a filename -- so a wrapper called anything
    else (``runner``, ``batch.sh``, ``sbatch``) silently disabled every log check and a
    failed harmonization advanced looking exactly like a successful one.

    The gate now reads a *declaration*, fail-closed-optional:

    * ``engine == "stata"``  -> gate runs;
    * ``engine`` present and not ``"stata"`` -> gate skipped, and the skip is reported
      loudly on stderr so the bypass is in the record rather than inferred from a filename;
    * ``engine`` absent -> gate **runs**. Backward compatibility must not mean silently
      skipping; an undeclared executor is treated as Stata.

    ``log_path`` is the resolved path from ``_resolve_stata_log_path``; absent, the default
    ``<survey_root>/<program stem>.log`` is used so a direct caller need not resolve it.
    """
    declared_engine = engine.strip().casefold() if isinstance(engine, str) else ""
    if declared_engine and declared_engine != STATA_ENGINE:
        print(
            f"STATA LOG GATE SKIPPED: the executor spec declares engine "
            f"'{declared_engine}', so no execution log was checked for "
            f"{Path(command[0]).name if command else '(no argv)'}. Nothing verified that "
            f"{production.name} ran to completion.",
            file=sys.stderr,
        )
        return
    if log_path is None:
        log_path = survey_root / f"{production.stem}.log"
    if not log_path.is_file():
        raise outcomes.pipeline_error(
            f"Stata execution log was not created: {log_path}",
            "execution", "stata_log_missing", log_path=str(log_path),
        )
    text = log_path.read_text(encoding="utf-8", errors="replace")
    errors = re.findall(r"(?m)^r\(([1-9][0-9]*)\);\s*$", text)
    if errors:
        raise outcomes.pipeline_error(
            "Stata log contains terminal error code(s): " + ", ".join(errors),
            "execution", "stata_log_error", return_codes=errors, log_path=str(log_path),
        )
    if "end of do-file" not in text:
        raise outcomes.pipeline_error(
            "Stata log does not contain a completed end-of-do-file marker.",
            "execution", "stata_log_incomplete", log_path=str(log_path),
        )

#: The single registry of shippable vocabularies, shared with the Step 3 dataset gate in
#: gld-harmonization. stages.py is four levels down from the repo root:
#: <repo>/gld-harmonization-pipeline/scripts/gld_pipeline/stages.py
VOCABULARIES_PATH = Path(__file__).resolve().parents[3] / "gld-schema" / "vocabularies.json"

#: The GLD targets whose approved Step 2 decision this module binds Step 3 against.
BOUND_VOCABULARY_TARGETS = ("isic_version", "isco_version", "icls_v")


def _load_binding_vocabulary(path: Path = VOCABULARIES_PATH) -> dict[str, tuple[str, ...]]:
    """GLD target -> the vocabulary a human can approve for it, longest token first.

    Longest-first is load-bearing: the alternation in ``_tokens_in`` is first-match-wins,
    and ``isic_3`` would otherwise swallow ``isic_3.1`` (``.`` satisfies the trailing
    ``(?![0-9A-Za-z_])`` lookahead).

    Read from ``gld-schema/vocabularies.json`` rather than kept as a literal here. A copy
    is a copy: the previous literal was sourced partly from the seed and partly from the
    lstatus subskill checker, and the subskill's set legitimately contains ``mixed`` and
    ``unclear`` -- decision-only values that must never reach a dataset. Only the
    ``shippable`` layer is read; the union is a bug. A missing or malformed registry is a
    loud failure, never a fallback to a literal, because a fallback is the drift.
    """
    try:
        registry = load_json(path)["vocabularies"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise RuntimeError(
            f"The shared vocabulary registry is unreadable at {path}: {exc}. Step 3 cannot "
            "bind classification versions without it, and this module will not fall back "
            "to a private copy.",
        ) from exc
    return {
        target: tuple(sorted(registry[target]["shippable"], key=len, reverse=True))
        for target in BOUND_VOCABULARY_TARGETS
    }


BINDING_VOCABULARY: dict[str, tuple[str, ...]] = _load_binding_vocabulary()
#: Values that mean "the human did not resolve this", not "the human chose this".
UNRESOLVED_DECISIONS = {None, "", "none", "mixed", "unclear"}
WEIGHT_TARGETS = ("weight", "weight_q", "weight_m")


def _approved_decisions(survey_root: Path) -> tuple[dict[str, Any], Path]:
    decisions_path = exactly_one(
        survey_root / "Work" / "2 - Identification",
        "*_Identification_Decisions.json", "Step 2 identification decisions",
    )
    return load_json(decisions_path), decisions_path


def _approved_value(decisions: dict[str, Any], *keys: str) -> str | None:
    node: Any = decisions
    for key in keys:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    if not isinstance(node, str) or node.strip().casefold() in {
        value for value in UNRESOLVED_DECISIONS if isinstance(value, str)
    }:
        return None
    return node.strip()


def _tokens_in(text: str, vocabulary: tuple[str, ...]) -> set[str]:
    canonical = {token.casefold(): token for token in vocabulary}
    pattern = re.compile(
        r"(?<![0-9A-Za-z_])(" + "|".join(re.escape(token) for token in vocabulary) + r")(?![0-9A-Za-z_])",
        re.IGNORECASE,
    )
    return {canonical[match.casefold()] for match in pattern.findall(text)}


def _produced_tokens(response: dict[str, Any], target: str) -> set[str]:
    """Every vocabulary token the produced harmonization asserts for one GLD target.

    Two surfaces carry it: the mapping's recode table for the target, and the Stata block
    that generates it. Both are searched; a token found on either surface is a claim.
    """
    vocabulary = BINDING_VOCABULARY[target]
    found: set[str] = set()
    for variable in response["mapping"].get("variables", []) or []:
        if not isinstance(variable, dict) or variable.get("target") != target:
            continue
        for row in variable.get("value_map", []) or []:
            if isinstance(row, dict):
                found |= _tokens_in(f"{row.get('to', '')} {row.get('target_label', '')}", vocabulary)
    for block in response["block_payload"].get("blocks", []) or []:
        if not isinstance(block, dict) or block.get("target") != target:
            continue
        code = block.get("code", "")
        found |= _tokens_in(code if isinstance(code, str) else "\n".join(code), vocabulary)
    return found


def _bind_identification_decisions(
    response: dict[str, Any], survey_root: Path,
) -> dict[str, Any]:
    """Assert the produced harmonization agrees with what a human approved in Step 2.

    TASKS.md T2: the pipeline hashes the identification decisions, requires
    ``status == approved``, hands them to the model and never opens them again, so a human
    approving ICLS-19 could not stop Step 3 shipping ICLS-13. Five surfaces are bound here
    -- the ICLS version, the ISIC version, the ISCO version, the education ceiling and the
    chosen weight variables -- and a disagreement is a ``semantic`` failure naming both
    values.

    An approval that resolved nothing binds nothing, and is reported as a gap rather than
    invented into agreement. The presence half of T2 lives in
    ``identification_decisions.schema.json`` ``$defs/binding_profile``; it cannot be
    enforced as a hard gate here without failing every survey whose subskills legitimately
    left a family unresolved, so the gap is surfaced and left to the reviewer.
    """
    decisions, decisions_path = _approved_decisions(survey_root)
    approved = {
        "icls_v": _approved_value(decisions, "lstatus", "icls_decision", "version"),
        "isic_version": _approved_value(decisions, "ind_occ_class", "industry", "recommended_version"),
        "isco_version": _approved_value(decisions, "ind_occ_class", "occupation", "recommended_version"),
        "education_target": _approved_value(decisions, "education", "highest_safe_target"),
    }
    checks: list[dict[str, Any]] = []
    mismatches: list[str] = []
    gaps: list[str] = []

    for target in ("icls_v", "isic_version", "isco_version"):
        expected = approved[target]
        produced = sorted(_produced_tokens(response, target))
        verdict = "agree"
        if expected is None:
            verdict = "unbound_approval"
            gaps.append(f"{target} (Step 2 approved no version)")
        elif not produced:
            verdict = "unbound_output"
            gaps.append(f"{target} (Step 3 asserts no version to compare)")
        elif produced != [expected]:
            verdict = "mismatch"
            mismatches.append(
                f"{target}: Step 2 approved {expected!r} but Step 3 ships {', '.join(repr(token) for token in produced)}"
            )
        checks.append({"binding": target, "approved": expected, "produced": produced, "verdict": verdict})

    expected_education = approved["education_target"]
    produced_education = response["block_payload"].get("education_target")
    if expected_education is None:
        education_verdict = "unbound_approval"
        gaps.append("education_target (Step 2 approved no ceiling)")
    elif produced_education == expected_education:
        education_verdict = "agree"
    else:
        education_verdict = "mismatch"
        mismatches.append(
            f"education_target: Step 2 approved {expected_education!r} but Step 3 ships {produced_education!r}"
        )
    checks.append({
        "binding": "education_target", "approved": expected_education,
        "produced": produced_education, "verdict": education_verdict,
    })

    sources_by_target = {
        variable.get("target"): [str(value) for value in variable.get("sources", []) or []]
        for variable in response["mapping"].get("variables", []) or []
        if isinstance(variable, dict)
    }
    approved_weights = [
        entry for entry in ((decisions.get("weights") or {}).get("weights") or [])
        if isinstance(entry, dict)
        and entry.get("target") in WEIGHT_TARGETS
        and str(entry.get("raw_variable") or "").strip().casefold() not in {"", "none"}
    ]
    if not approved_weights:
        gaps.append("weights (Step 2 approved no raw weight variable)")
        checks.append({"binding": "weights", "approved": None, "produced": None, "verdict": "unbound_approval"})
    for entry in approved_weights:
        target = str(entry["target"])
        raw = str(entry["raw_variable"]).strip()
        produced_sources = sources_by_target.get(target)
        if produced_sources is None:
            verdict = "mismatch"
            mismatches.append(
                f"weights: Step 2 approved raw variable {raw!r} for {target!r} but Step 3 maps no {target!r} at all"
            )
        elif raw in produced_sources:
            verdict = "agree"
        else:
            verdict = "mismatch"
            mismatches.append(
                f"weights: Step 2 approved raw variable {raw!r} for {target!r} but Step 3 builds it from "
                + (", ".join(repr(value) for value in produced_sources) or "no source at all")
            )
        checks.append({
            "binding": f"weights.{target}", "approved": raw,
            "produced": produced_sources, "verdict": verdict,
        })

    binding = {
        "decisions": str(decisions_path.resolve()),
        "approved": approved,
        "checks": checks,
        "unbound": gaps,
    }
    if mismatches:
        raise outcomes.pipeline_error(
            "Step 3 disagrees with the approved Step 2 identification decisions: "
            + "; ".join(mismatches) + f". Approved decisions: {decisions_path}.",
            "semantic", "decision_binding_mismatch", binding=binding, mismatches=mismatches,
        )
    if gaps:
        print(
            "STEP 2 BINDING GAP: the approved identification decisions bind nothing for "
            + ", ".join(gaps)
            + ". Step 3 was not checked against a human decision for these; a reviewer must.",
            file=sys.stderr,
        )
    return binding


def write_step3_response(
    response: dict[str, Any], survey_root: Path, survey: dict[str, Any],
    repo_root: Path, template_file: Path | None, stata_command_json: Path,
    production_program: Path | None,
) -> dict[str, Any]:
    _validate_step3_identity(response, survey)
    binding = _bind_identification_decisions(response, survey_root)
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
        # W2-F. The value-map coverage check is inactive without the source-data schema, so
        # dropping this one argument is its kill switch: the validator keeps running and
        # keeps reporting, it just stops judging raw value coverage. The schema is already
        # resolved above for the collision check, so this costs nothing to pass.
        "--source-schema", str(source_schema),
        "--report", str(work / f"{prefix}_Mapping_Validation.json"),
    ]
    if template_file:
        mapping_command.extend(["--template-file", str(template_file.resolve())])
    _stage_command(mapping_command, repo_root, "semantic", "mapping_rejected")
    block_schema = load_json(repo_root / "gld-harmonization/subskills/code-format-review/references/block_payload.schema.json")
    try:
        validate(instance=response["block_payload"], schema=block_schema)
    except ValidationError as exc:
        raise outcomes.pipeline_error(
            "Step 3 block payload does not satisfy the code-format-review block schema at "
            f"{outcomes.json_pointer(exc.absolute_path) or '(root)'}: {exc.message}",
            "semantic", "mapping_rejected",
            violations=outcomes.schema_violations(block_schema, response["block_payload"]),
        ) from exc

    candidate = work / f"{prefix}_Candidate.do"
    assembly_manifest = work / f"{prefix}_Assembly_Manifest.json"
    assemble = [
        sys.executable,
        _script(repo_root, "gld-harmonization/subskills/code-format-review/scripts/assemble_harmonization_program.py"),
        "--payload", str(payload_path), "--out", str(candidate), "--manifest", str(assembly_manifest),
    ]
    if template_file:
        assemble.extend(["--template-file", str(template_file.resolve())])
    _stage_command(assemble, repo_root, "semantic", "format_review_rejected")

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
    _stage_command(review, repo_root, "semantic", "format_review_rejected")
    review_json = format_dir / f"{prefix}_Format_Review.json"
    _stage_command([
        sys.executable,
        _script(repo_root, "gld-harmonization/subskills/code-format-review/scripts/validate_format_review.py"),
        str(review_json), "--require-passed",
    ], repo_root, "semantic", "format_review_rejected")

    command_spec = load_json(stata_command_json)
    command_schema = load_json(repo_root / "gld-harmonization-pipeline/references/stata_command.schema.json")
    # A broken invocation spec is the machine failing to supply an executor, not the
    # harmonization being wrong: environment, exit 4, no verdict about the data.
    try:
        validate(instance=command_spec, schema=command_schema)
    except ValidationError as exc:
        raise outcomes.pipeline_error(
            f"Stata command JSON at {stata_command_json} does not satisfy its schema at "
            f"{outcomes.json_pointer(exc.absolute_path) or '(root)'}: {exc.message}",
            "environment", "dependency_missing",
        ) from exc
    argv = command_spec.get("argv")
    if not isinstance(argv, list) or not argv or not all(isinstance(value, str) and value for value in argv):
        raise outcomes.pipeline_error(
            "Stata command JSON must contain a nonempty string array named argv.",
            "environment", "dependency_missing", path=str(stata_command_json),
        )
    replacements = {
        "{program}": str(production.resolve()),
        "{survey_root}": str(survey_root.resolve()),
        "{programs_dir}": str((survey_root / "Programs").resolve()),
    }
    expanded = [_expand_command_tokens(value, replacements) for value in argv]
    harmonized = survey_root / "Data" / "Harmonized"
    harmonized.mkdir(parents=True, exist_ok=True)
    old_data = sorted(path for path in harmonized.iterdir() if path.is_file() and path.suffix.lower() in SUPPORTED_DATA)
    backup_dir = work / "Execution Backups"
    _archive_existing(old_data, backup_dir, "pre_step3")
    # Resolved once and used for BOTH the archival and the gate. If the archival cleared a
    # different path from the one the gate reads, a previous run's clean log would still be
    # sitting there and would pass a run that produced no log at all.
    log_path = _resolve_stata_log_path(command_spec, survey_root, production, replacements)
    if log_path.is_file():
        _archive_existing([log_path], backup_dir, "pre_step3")

    _stage_command(expanded, survey_root, "execution", "stata_nonzero_exit")
    _validate_stata_log(
        expanded, survey_root, production,
        engine=command_spec.get("engine"), log_path=log_path,
    )

    data_files = sorted(path for path in harmonized.iterdir() if path.is_file() and path.suffix.lower() in SUPPORTED_DATA)
    if len(data_files) != 1:
        raise outcomes.pipeline_error(
            f"Expected exactly one freshly created harmonized dataset after Step 3 execution; found {len(data_files)}.",
            "execution", "dataset_count_mismatch", found=len(data_files), folder=str(harmonized),
        )
    semantic_gate = work / f"{prefix}_Semantic_Gate.json"
    gate_command = [
        sys.executable,
        _script(repo_root, "gld-harmonization/scripts/validate_step3_dataset.py"),
        str(data_files[0]), "--schema", str(repo_root / "gld-schema/gld_schema_seed.yaml"),
        "--out", str(semantic_gate),
    ]
    # The approved classification versions select the crosswalk the gate applies (T1).
    # Passing them turns "the data says what the data says" into "the data matches what a
    # human approved": a decision/data disagreement is fatal at the gate by design.
    for flag, key in (("--isic-version", "isic_version"), ("--isco-version", "isco_version")):
        approved = binding["approved"].get(key)
        if approved:
            gate_command.extend([flag, str(approved)])
    _stage_command(gate_command, repo_root, "semantic", "semantic_gate_rejected")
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
        "decision_binding": binding,
    }
    if binding["unbound"]:
        summary["findings"].append({
            "target": "identification_decisions",
            "issue": "Step 3 could not be bound to an approved Step 2 decision for "
                     + ", ".join(binding["unbound"])
                     + ". A reviewer must confirm these by hand.",
        })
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
    _stage_command(command, repo_root, "execution", "subprocess_failed")
    output = survey_root / "Work" / "4 - Prior Harmonization Comparison"
    evidence = exactly_one(output, "*_Prior_Harmonization_Comparison.json", "Step 4 evidence JSON")
    _stage_command([
        sys.executable,
        _script(repo_root, "gld-prior-harmonization-comparison/scripts/validate_comparison.py"),
        str(evidence),
    ], repo_root, "semantic", "summary_schema_rejected")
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
    _stage_command([
        sys.executable,
        _script(repo_root, "gld-prior-harmonization-comparison/scripts/render_assessed_report.py"),
        "--evidence-json", str(evidence_path), "--assessment-json", str(assessment), "--out", str(report),
    ], repo_root, "execution", "subprocess_failed")
    _stage_command([
        sys.executable,
        _script(repo_root, "gld-prior-harmonization-comparison/scripts/validate_comparison.py"),
        str(evidence_path), "--require-assessment",
    ], repo_root, "semantic", "summary_schema_rejected")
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
        raise outcomes.pipeline_error(
            result.stderr.strip() or result.stdout.strip() or "Step 5 runner failed without a finalized packet.",
            "execution", "subprocess_failed", returncode=result.returncode,
        )
    return _load_stage_summary(work, "Step 5 summary JSON", repo_root, 5)


def run_step6(
    survey_root: Path, repo_root: Path, series_root: Path | None,
) -> dict[str, Any]:
    command = [sys.executable, _script(repo_root, "gld-multi-year-validation/scripts/run_multi_year_validation.py"), "--current-gld-root", str(survey_root)]
    if series_root:
        command.extend(["--series-root", str(series_root)])
    result = subprocess.run(command, cwd=repo_root, text=True, capture_output=True)
    work = survey_root / "Work" / "6 - Multi Year Validation"
    if result.returncode not in {0, 2}:
        raise outcomes.pipeline_error(
            result.stderr.strip() or result.stdout.strip() or "Step 6 runner failed without a finalized packet.",
            "execution", "subprocess_failed", returncode=result.returncode,
        )
    return _load_stage_summary(work, "Step 6 summary JSON", repo_root, 6)
