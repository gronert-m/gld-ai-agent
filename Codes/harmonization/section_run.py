"""Run or resume one agent of the harmonization run.

Added (2026-09-30, GEO section run). The owner's go-ahead: "Ok i would rather
build that now than use a variable session."

CHANGED (2026-09-30, B1 run loop): this module runs one agent of the agent
table (schema_catalog.AGENTS). survey_run.py runs the 9 agents in order with
run_agent(). The one-agent command is for tests and reruns:

    python3 Codes/harmonization/harmonize.py <survey folder> --section GEO

After the plan page and its yes, one agent does these steps:

1. It builds or loads the payload of the agent. Each agent has its own
   current pointer, so one payload does not replace another.
2. It reads the saved state of each variable of the agent.
3. The find session runs once per payload revision (billable, at most 3
   requests). Its result is saved and reused on a rerun. The labor-status
   agent (LS) makes no model find: code builds its find from the saved
   lstatus questionnaire extract (questionnaire_extract.find_from_extract).
4. The fill session runs once for the variables that need a proposal
   (billable, at most 4 requests). The evidence is trimmed to the shortlist
   of the find. A variable that the find marks ``no_source``, and a variable
   whose fill gives no proposal, get an unresolved proposal from code, with
   no model call. A failed find gives each variable of the agent an
   unresolved card, and the run goes on (decision D5).
5. For each variable in card order: the local Python executor and the
   Stata block, the checks, the card and the decision. [a] or [k] moves to
   the next variable. [s] asks for a note and runs one small fill for that
   variable alone with its trimmed slice. lstatus runs on its route path
   (lstatus_pilot.run), between the cards of minlaborage and icls_v.

A rerun skips every saved step and starts at the first variable with no
decision. A skip counts as a decision, for every variable, lstatus
included. The end line gives the decisions, the requests and the tokens.
No line holds a data value: names, labels, codes and counts only.

CHANGED (2026-09-30, B1 run loop): approved results feed later cards (spec
R5). After [a], the run keeps the approved column in memory
(approved_columns.py). A later payload lists the approvals of the earlier
agents. The executor and the checker of a later card get the approved
columns of its parents (schema_catalog.NEEDS). A variable whose parent is
decided and not approved gets an unresolved card from code, with no model
call (decision D3). On a rerun, each approval is replayed for free and
compared with approval.json. The one-agent command replays the approvals of
the earlier agents and writes nothing for them.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Callable, Mapping, Sequence
import uuid

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import child_screen  # noqa: E402
import lstatus_pilot  # noqa: E402
import payload_builder  # noqa: E402
import plan_choices  # noqa: E402
import plan_page  # noqa: E402
import progress  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
import proposal_runtime  # noqa: E402
import questionnaire_extract  # noqa: E402
import schema_catalog  # noqa: E402
import section_session  # noqa: E402

INTERRUPTED = 130
REVIEW_PENDING = 2
# CHANGED (2026-09-30, B1 run loop): every agent of the agent table can run.
# Spec R3: "`--section <code>` runs one agent, for tests and reruns."
SECTIONS = schema_catalog.AGENT_CODES
AGENT = "section-run"
# The limitation text of an unresolved proposal from code, by its origin.
# CHANGED (2026-09-30, B1 run loop): spec R6 adds four reasons: the find
# failed, the parent is not approved, the construction cannot run yet, and
# the approved result changed. The unresolved card shows each one.
_NEEDED = {
    "no_source": "A column or a question that holds this variable.",
    "fill_failed": "A valid proposal from a new fill ([s] on the card).",
    "find_failed": "A valid find result. [s] runs the find again.",
    "waits_for": "An approved result of the parent variable.",
    "cannot_run": "The build that runs this construction.",
    "result_changed": "A new approval of the new result.",
}
_FAILED_FILL = "The fill gave no valid proposal for this variable."


class SectionRunError(lstatus_pilot.LstatusPilotError):
    """The section run cannot continue safely. The message is value-free."""


class RunState:
    """The state that the agents of one harmonization run share.

    Added (2026-09-30, B1 run loop). ``usage`` is the one counter of the
    requests and the tokens of the whole run (spec R3: "One counter serves
    all agents. A reused saved step counts 0 requests."). ``payloads`` gives
    the payload of each variable whose agent ran, so the summary line can
    find its current attempt. ``attempt`` is the attempt of the card that is
    open, for the "Saved work" line after a safe failure.

    CHANGED (2026-09-30, B1 run loop): ``approved`` holds the approved result
    columns of the run in memory (spec R5, approved_columns.py).
    """

    def __init__(self) -> None:
        self.usage: dict[str, int] = {"requests": 0, "tokens": 0}
        self.payloads: dict[str, payload_builder.PayloadBuild] = {}
        self.attempt: Path | None = None
        self.approved = approved_columns.ApprovedColumns()


def _agent(section: str) -> schema_catalog.Agent:
    for agent in schema_catalog.AGENTS:
        if agent.code == section:
            return agent
    raise SectionRunError(f"The agent {section} is not in the agent table.")


def payload_variables(section: str) -> tuple[str, ...]:
    """The variables of the payload of one agent: its variables in card
    order, without the variable of its route path (lstatus keeps its own
    payload)."""
    agent = _agent(str(section).upper())
    return tuple(name for name in agent.variables if name != agent.route)


def _load_or_build_payload(
    survey: Path,
    *,
    section: str,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    approved_dependencies: Mapping[str, Mapping[str, Any]] | None = None,
) -> payload_builder.PayloadBuild:
    """The current payload of the agent, or a new build when it is stale
    or its tasks differ from the payload variables of the agent.

    CHANGED (2026-09-30, B1 run loop): the variables come from the agent
    table, without the route variable. A new build holds the identities of
    the complete approvals of the earlier agents (``approved_dependencies``),
    so a fill can declare a dependency on them (spec R5). A current payload
    whose tasks match is reused as it is, whatever approvals it holds, so its
    saved attempts stay valid. Decision D4: the run does not reopen them."""
    variables = payload_variables(section)
    if not variables:
        raise SectionRunError(f"The section {section} has no active variable.")
    if confirmation is None:
        try:
            confirmation = plan_choices.confirmed_dataset_confirmation(survey)
        except plan_choices.DatasetError as error:
            raise SectionRunError(str(error)) from None
    try:
        current = payload_builder.load_current_payload(
            survey, confirmation=confirmation, section=section)
        if tuple(current.task_paths) == variables:
            return current
    except payload_builder.PayloadBuildError:
        pass
    return payload_builder.build_and_persist_payload(
        survey, section=section, assigned_variables=variables,
        approved_dependencies=dict(approved_dependencies or {}),
        confirmation=confirmation)


def _verified_records(payload: payload_builder.PayloadBuild, section: str):
    """The shared payload, the tasks and the categorical profile, after the
    manifest check and the categorical profile hash check (the find's own
    check)."""
    return questionnaire_extract._verified_find_inputs(payload, section)


def _unresolved_attempt(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    variable: str,
    *,
    section: str,
    origin: str,
    reason: str | None,
    waits_for: str | None = None,
    strategy: str | None = None,
    model_attempt: str | None = None,
    sources: list[Mapping[str, Any]] | None = None,
) -> Path:
    """Write an unresolved proposal from code in a new attempt, with its
    task.json and the moved current.json, as a model attempt has them.

    The execute step writes acceptance.json through the recovery path. The
    checker gives ``blocked`` for the mapping of an unresolved proposal, so
    the card cannot be approved. [k] and [s] work as on any card.

    CHANGED (2026-09-30, B1 run loop): task.json can also hold ``waits_for``
    (the parent name), ``strategy`` (the construction that cannot run yet)
    and ``model_attempt`` (the id of the model attempt that stays in its
    folder, so that build B2 can use it). ``sources`` are the assembled
    source columns of that model proposal, so the card names them.
    """
    if origin not in _NEEDED:
        raise SectionRunError("The origin of the unresolved proposal is unknown.")
    shared, tasks, _categorical, _assigned = _verified_records(payload, section)
    task = tasks[variable]
    schema = task["output"]["schema"]
    version = ((schema.get("properties") or {}).get("schema_version") or {}).get(
        "const", schema_catalog.PROPOSAL_SCHEMA_VERSION)
    issue = " ".join(str(reason or "").split())[:300] or _FAILED_FILL
    proposal = {
        "schema_version": version,
        "variable": variable,
        "survey_id": shared["survey"]["id"],
        "input_revision": copy.deepcopy(payload.input_revision),
        "shared_payload_sha256": task["shared_payload"]["sha256"],
        "status": "unresolved",
        "scope": {"row_unit": shared["scope"]["row_unit"],
                  "applies_if": {"always": True}, "reference_period": None},
        "dependencies": [], "dependency_revisions": {},
        "sources": [copy.deepcopy(dict(item)) for item in sources or []],
        "evidence": [], "questions": [], "bindings": [],
        "construction": None, "domain": None,
        "preserve_and_compare": {
            "provided_source_ids": [], "preserved_names": [],
            "comparison": "not_needed",
            "reason": "An unresolved proposal has no result to compare.",
        },
        "limitations": [{"affected_refs": [], "issue": issue,
                         "needed_evidence": _NEEDED[origin]}],
    }
    inputs = lstatus_pilot._validation_inputs(payload, proposal, shared, task,
                                              variable=variable)
    validated, _validation = proposal_runtime.validate_submission(
        {"variable": variable, "proposal": proposal}, **inputs)
    root = lstatus_pilot._harmonization_root(survey)
    attempts = root / "variables" / variable / "attempts"
    attempt_id = (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-")
                  + f"{variable}-{origin.replace('_', '-')}-"
                  + uuid.uuid4().hex[:8])
    attempt = attempts / attempt_id
    section_session._assert_confined_output(attempt, root)
    attempts.mkdir(parents=True, exist_ok=True)
    section_session._assert_confined_output(attempt, root)
    attempt.mkdir(exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    section_session._atomic_json(attempt / "task.json", {
        "schema_version": "1.0",
        "attempt_id": attempt_id,
        "agent": AGENT,
        "variable": variable,
        "payload_revision": payload.revision,
        "shared_payload": section_session._artifact_pointer(
            Path(payload.shared_path), root),
        "variable_task": section_session._artifact_pointer(
            Path(payload.task_paths[variable]), root),
        "started_at_utc": started,
        "section": section,
        "origin": origin,
        **({"waits_for": waits_for} if waits_for else {}),
        **({"strategy": strategy} if strategy else {}),
        **({"model_attempt": model_attempt} if model_attempt else {}),
    }, root=root)
    section_session._atomic_json(attempt / "proposal.json", validated, root=root)
    section_session._atomic_json(attempts.parent / "current.json", {
        "schema_version": "1.0",
        "variable": variable,
        "attempt_id": attempt_id,
        "attempt_ref": attempt.relative_to(root).as_posix(),
        "payload_revision": payload.revision,
        "task": {
            "ref": (attempt / "task.json").relative_to(root).as_posix(),
            "sha256": section_session._sha256(attempt / "task.json"),
        },
        "started_at_utc": started,
    }, root=root)
    return attempt


def _copied_attempt(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    attempt: Path,
) -> Path:
    """Copy a saved lstatus proposal into a new attempt from code, so that it
    runs again with the labor-age rule (free).

    Added (2026-09-30, B1 run loop). Decision D1: "after age (DEM) and
    minlaborage are approved, the run applies the GLD labor-age rule to
    lstatus ... Then the lstatus approval is complete". A saved lstatus result
    with the rule pending cannot change, so the copy holds the same proposal
    in a new attempt. task.json has the origin ``labor_age_rule``,
    ``copied_from`` and ``revision_of``, so no automatic revision runs. The
    copy is valid for the same lstatus payload only."""
    variable = "lstatus"
    shared, task = lstatus_pilot._payload_records(payload)
    proposal = lstatus_pilot._read_json(attempt / "proposal.json",
                                        "labor-status proposal")
    if proposal.get("variable") != variable:
        raise SectionRunError("The saved proposal is not a lstatus proposal.")
    inputs = lstatus_pilot._validation_inputs(payload, proposal, shared, task)
    validated, _validation = proposal_runtime.validate_submission(
        {"variable": variable, "proposal": proposal}, **inputs)
    root = lstatus_pilot._harmonization_root(survey)
    attempts = root / "variables" / variable / "attempts"
    attempt_id = (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-")
                  + f"{variable}-labor-age-rule-" + uuid.uuid4().hex[:8])
    copy_root = attempts / attempt_id
    section_session._assert_confined_output(copy_root, root)
    copy_root.mkdir(exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    section_session._atomic_json(copy_root / "task.json", {
        "schema_version": "1.0",
        "attempt_id": attempt_id,
        "agent": AGENT,
        "variable": variable,
        "payload_revision": payload.revision,
        "shared_payload": section_session._artifact_pointer(
            Path(payload.shared_path), root),
        "variable_task": section_session._artifact_pointer(
            Path(payload.task_paths[variable]), root),
        "started_at_utc": started,
        "section": payload_builder.POINTER_SECTION,
        "origin": "labor_age_rule",
        "copied_from": attempt.name,
        "revision_of": attempt.name,
    }, root=root)
    section_session._atomic_json(copy_root / "proposal.json", validated, root=root)
    section_session._atomic_json(attempts.parent / "current.json", {
        "schema_version": "1.0",
        "variable": variable,
        "attempt_id": attempt_id,
        "attempt_ref": copy_root.relative_to(root).as_posix(),
        "payload_revision": payload.revision,
        "task": {
            "ref": (copy_root / "task.json").relative_to(root).as_posix(),
            "sha256": section_session._sha256(copy_root / "task.json"),
        },
        "started_at_utc": started,
    }, root=root)
    return copy_root


def _labor_age_pending(attempt: Path) -> bool:
    """True when the saved lstatus result of the attempt has the labor-age
    rule pending."""
    try:
        result = proposal_review._read_result(attempt)
    except (proposal_review.ProposalReviewError, OSError, ValueError):
        return False
    gate = ((result or {}).get("diagnostics") or {}).get("labor_age_gate")
    return isinstance(gate, Mapping) and gate.get("status") == "pending_dependencies"


def _origin(attempt: Path | None) -> str | None:
    """The origin of an attempt from code, or None for a model attempt."""
    if attempt is None:
        return None
    try:
        task = lstatus_pilot._read_json(attempt / "task.json", "attempt task")
    except lstatus_pilot.LstatusPilotError:
        return None
    origin = task.get("origin")
    return origin if isinstance(origin, str) else None


def _key_context(survey: Path, payload: payload_builder.PayloadBuild) -> dict[str, Any]:
    """The person keys and the period keys of the assembled dataset, for
    the key checks of wave. Names only.

    Added (2026-09-30, B1 run loop). Spec R5: "The key checks of wave get
    person_keys and period_keys from unique-id-findings.json." The person
    keys are the confirmed unique key of the master dataset, when each key
    is an assembled column. The period keys hold the shared period column of
    the assembly plan when it is in that key. With no file, no key goes in,
    and the check stays blocked."""
    try:
        import prep_paths  # noqa: PLC0415

        survey = Path(survey)
        prep = payload_builder._harmonization_output_root(survey).parent \
            / prep_paths.PREP_DIRNAME
        findings_path = payload_builder._assert_trusted_input_file(
            prep / "unique-id-findings.json", survey, direct_parent=prep)
        findings = json.loads(findings_path.read_text(encoding="utf-8"))
    except (ImportError, OSError, ValueError, payload_builder.PayloadBuildError):
        return {}
    keys: list[str] | None = None
    for record in (findings.get("datasets") if isinstance(findings, Mapping) else None) or []:
        if not isinstance(record, Mapping) or record.get("position") != "M":
            continue
        key = record.get("candidate_key")
        if record.get("status") == "unique_primary_key_found" \
                and isinstance(key, list) and key \
                and all(isinstance(name, str) and name in payload.available_columns
                        for name in key):
            keys = list(key)
        break
    if keys is None:
        return {}
    period: list[str] = []
    try:
        plan_path = payload_builder._assert_trusted_input_file(
            prep / "assembly-plan.json", survey, direct_parent=prep)
        content = plan_path.read_bytes()
        expected = payload.input_revision["assembly_manifest"]["sha256"]
        if hashlib.sha256(content).hexdigest() == expected:
            column = json.loads(content.decode("utf-8")).get("shared_period_column")
            if isinstance(column, str) and column in keys:
                period = [column]
    except (OSError, ValueError, KeyError, TypeError, AttributeError,
            payload_builder.PayloadBuildError):
        period = []
    return {"person_keys": keys, "period_keys": period}


def _runtime_inputs(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    proposal: Mapping[str, Any],
    shared: Mapping[str, Any],
    task: Mapping[str, Any],
    *,
    section: str,
    variable: str,
    column_loader: Callable[[], Mapping[str, Any]] | None = None,
    approved_names: Sequence[str] = (),
) -> dict[str, Any]:
    """The trusted runtime inputs of one variable.

    The quotes are checked against the page text and the saved find only.
    This step never starts a find, so it never makes a paid request.

    CHANGED (2026-09-30, B1 run loop): the refusal of a dependency is gone
    (spec R5). ``approved_names`` are the approved columns that the executor
    takes outside the declared dependencies; the checker reads only these
    names as trusted columns (the context key ``approved_columns``). The
    context also gets the keys of the key checks (_key_context)."""
    inputs = lstatus_pilot._validation_inputs(payload, proposal, shared, task,
                                              variable=variable)
    before = column_loader() if column_loader is not None \
        else lstatus_pilot._load_columns(payload)
    try:
        saved = questionnaire_extract.load_saved_find(survey, payload,
                                                      section=section)
    except (section_session.SectionSessionError, OSError, ValueError,
            AttributeError, TypeError, KeyError):
        saved = None
    scope = shared["scope"]
    inputs.update({
        "before": before,
        "checker_context": {
            "actual_revision": payload.input_revision,
            "row_keys": list(scope["row_key"]),
            "row_key_receipt": {
                "input_revision": payload.input_revision,
                "row_keys": list(scope["row_key"]),
                "row_count": scope["row_count"],
            },
            "evidence_documents": lstatus_pilot._questionnaire_text(
                survey, shared, proposal, saved),
            "approved_columns": sorted(str(name) for name in approved_names),
            **_key_context(survey, payload),
        },
        "column_types": lstatus_pilot._column_types(shared),
    })
    return inputs


def _execute_and_persist(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    attempt: Path,
    *,
    section: str,
    status: Callable[..., None] | None = None,
    column_loader: Callable[[], Mapping[str, Any]] | None = None,
    approved: approved_columns.ApprovedColumns | None = None,
) -> proposal_review.ResumeState:
    """Validate, execute and check one saved proposal, then persist aggregates.

    The Stata block must write the proposal (render_required=True), so no
    person can approve a number that the do-file cannot make.

    CHANGED (2026-10-01, B1 run loop, verifier round 2): an unresolved
    proposal does not need its block, because a person cannot approve its
    card. Spec R6: "One short card for every unresolved case". The template
    refuses an unresolved block over an assembled column with the name of
    the variable (for example a raw weight). The saved block is then one
    Stata comment, and the card shows its LOGIC reason.

    CHANGED (2026-09-30, B1 run loop): ``approved`` is the store of the
    approved columns of the run. The executor takes the declared dependencies
    and the parents of the variable (schema_catalog.NEEDS) from it, and the
    store keeps the result column for [a]. result.json records the
    revisions of those columns (``approved_inputs``)."""
    variable = attempt.parent.parent.name
    shared, tasks, categorical, _assigned = _verified_records(payload, section)
    if variable not in tasks:
        raise SectionRunError(f"The {section} payload has no {variable} task.")
    task = tasks[variable]
    proposal, proposal_sha256 = lstatus_pilot._read_json_snapshot(
        attempt / "proposal.json", f"{variable} proposal")
    if proposal.get("variable") != variable:
        raise SectionRunError(f"The saved proposal is not a {variable} proposal.")
    if not (attempt / section_session.ACCEPTANCE_RECEIPT).exists():
        inputs = lstatus_pilot._validation_inputs(payload, proposal, shared, task,
                                                  variable=variable)
        validated, validation = proposal_runtime.validate_submission(
            {"variable": variable, "proposal": proposal}, **inputs)
        if validated != proposal:
            raise SectionRunError(
                f"Local validation returned a different {variable} proposal.")
        lstatus_pilot._recover_acceptance(
            attempt, validation, proposal_sha256=proposal_sha256,
            variable=variable)
    else:
        lstatus_pilot._verify_acceptance(attempt, proposal_sha256,
                                         variable=variable)
    chosen = (approved.inputs_for(variable, proposal) if approved is not None
              else approved_columns.NO_INPUTS)
    inputs = _runtime_inputs(survey, payload, proposal, shared, task,
                             section=section, variable=variable,
                             column_loader=column_loader,
                             approved_names=tuple(chosen.approved_columns))
    # CHANGED (2026-10-01, B1 run loop, verifier round 1): an approved
    # column takes the place of the assembled column with its name, as in
    # the do-file after the earlier block. The executor and the checker read
    # the same columns.
    # CHANGED (2026-10-01, B1 run loop, verifier round 2): a declared
    # dependency takes that place too.
    inputs["before"] = proposal_executor.columns_for_block(
        inputs["before"], chosen.approved_columns,
        dependency_columns=chosen.dependency_columns)
    executor = proposal_executor.VariableRuntimeExecutor(
        proposal, inputs["before"], copy_inputs=False,
        dependency_columns=dict(chosen.dependency_columns),
        dependency_revisions=dict(chosen.dependency_revisions),
        approved_columns=dict(chosen.approved_columns),
        column_types=inputs["column_types"], categorical_profiles=categorical)
    tell = status or (lambda **_: None)

    def run_block(block: str) -> Any:
        tell(action=f"calculating {variable} for "
                    f"{shared['scope']['row_count']:,} rows")
        execution = executor(block)
        tell(action="running checks")
        return execution

    checked = proposal_runtime.run_submission(
        {"variable": variable, "proposal": proposal},
        executor=run_block,
        defensive_copy_before=False,
        render_required=proposal.get("status") != "unresolved",
        **inputs,
    )
    if executor.last_execution is None:
        raise SectionRunError(f"The restricted {variable} executor returned no result.")
    result = executor.last_execution.result
    if approved is not None:
        approved.hold(attempt, variable, result.after[variable],
                      result.result_revision)
    return proposal_review.persist_checked_attempt(
        attempt, checked, execution_display=executor.last_execution.display,
        approved_inputs=dict(chosen.pins))


def _cannot_run(attempt: Path) -> tuple[str, list[dict[str, Any]]] | None:
    """The strategy of a model proposal that the runtime cannot run, with
    its assembled source columns, or None.

    Added (2026-09-30, B1 run loop). Spec R6: "A model proposal whose
    strategy is outside the four that run gets this card. Keep the model
    proposal in its attempt, so that B2 can use it." An unresolved proposal
    has no construction, so it runs as before."""
    proposal = lstatus_pilot._read_json(attempt / "proposal.json",
                                        "attempt proposal")
    construction = proposal.get("construction")
    if not isinstance(construction, Mapping):
        return None
    strategy = construction.get("strategy")
    if strategy in section_session.EXECUTABLE_STRATEGIES:
        return None
    sources = [dict(item) for item in proposal.get("sources") or []
               if isinstance(item, Mapping)
               and item.get("kind") in {"raw_answer", "provided_classification"}]
    return str(strategy), sources


def _failure_record(attempt: Path) -> dict[str, Any] | None:
    """The failure.json of a model attempt, or None when it has none."""
    path = attempt / "failure.json"
    if not path.is_file():
        return None
    return lstatus_pilot._read_json(path, "attempt failure receipt")


def count_outcomes(survey: Path, state: RunState,
                   variables: tuple[str, ...] | list[str]) -> dict[str, int]:
    """The counts of approved, skipped, unresolved and open variables.

    Added (2026-09-30, B1 run loop). A variable whose agent did not run, or
    whose saved state cannot be read, is open. Spec R6: "The counts keep
    unresolved apart from skipped."
    """
    counts = {"approved": 0, "skipped": 0, "unresolved": 0, "open": 0}
    for variable in variables:
        payload = state.payloads.get(variable)
        kind = "open"
        if payload is not None:
            try:
                found = lstatus_pilot._current_attempt(survey, payload,
                                                       variable=variable)
                if found is not None:
                    kind = proposal_review.outcome(found)
            except (lstatus_pilot.LstatusPilotError,
                    proposal_review.ProposalReviewError, OSError, ValueError):
                kind = "open"
        counts[kind] += 1
    return counts


def counts_text(counts: Mapping[str, int], stale: int = 0) -> str:
    """"N approved, N skipped, N unresolved, N open".

    CHANGED (2026-09-30, B1 run loop): decision D4. A stale approval is a
    part of the approved count, and "(N stale)" follows that count when N is
    above 0."""
    approved = f"{counts['approved']} approved"
    if stale > 0:
        approved += f" ({stale} stale)"
    return (f"{approved}, {counts['skipped']} skipped, "
            f"{counts['unresolved']} unresolved, {counts['open']} open")


def stale_count(state: RunState, variables: Sequence[str]) -> int:
    """The stale approvals among the variables (decision D4)."""
    return len(set(variables) & state.approved.stale)


def end_line(screen: plan_page.Screen, survey: Path, section: str,
             state: RunState) -> None:
    """The end line of the one-agent command.

    CHANGED (2026-09-30, B1 run loop): spec R6, "The counts keep unresolved
    apart from skipped." The counts cover the variables of the agent."""
    variables = _agent(section).variables
    counts = count_outcomes(survey, state, variables)
    screen.mark("done" if not counts["open"] else "flag", screen.sep.join([
        f"{section}: {counts_text(counts, stale_count(state, variables))}",
        progress.count(state.usage["requests"], "request"),
        progress.tokens_text(state.usage["tokens"]) or "0 tokens",
    ]), whole=True)


def run_agent(
    survey: Path,
    section: str,
    *,
    screen: plan_page.Screen,
    state: RunState,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    runner_factory: Callable | None = None,
    build_payload: Callable = _load_or_build_payload,
    find: Callable = questionnaire_extract.find_or_load,
    fill: Callable = section_session.run_section_fill,
    execute_and_persist: Callable = _execute_and_persist,
    inspect_attempt: Callable = proposal_review.inspect_attempt,
    review_attempt: Callable = proposal_review.review_attempt,
    review_failed_attempt: Callable = proposal_review.review_failed_attempt,
    persist_failed_attempt: Callable = proposal_review.persist_failed_attempt,
    load_review_feedback: Callable = section_session.load_review_feedback,
    read_questionnaire: Callable = questionnaire_extract.read_or_load,
    extract_find: Callable = questionnaire_extract.find_from_extract,
    build_route_payload: Callable = lstatus_pilot._load_or_build_payload,
    route_step: Callable = lstatus_pilot.run,
) -> str:
    """Run or resume one agent of the harmonization run.

    Added (2026-09-30, B1 run loop). It returns "done" when every variable
    of the agent has a decision and "paused" when a card waits for a
    decision. A Ctrl-C and an error go up to the caller, which prints the
    end texts. ``state`` holds the one request counter of the run.

    The agent with a route (LS) has two payloads: its own payload for
    minlaborage and icls_v, and the lstatus payload of lstatus_pilot, so the
    saved lstatus attempts stay valid. The questionnaire read of lstatus
    runs at most once in the agent, and its extract gives the find of the
    agent. A failed read is not read again, except by [s] on a card whose
    find failed.

    CHANGED (2026-09-30, B1 run loop): spec R5, approved results feed later
    cards. ``state.approved`` holds the approved columns of the run.

    1. The payload of the agent is built with the identities of the complete
       approvals of the earlier agents.
    2. Each variable of the agent with an approval is replayed in card order
       (free). An equal revision adds its column to the store. Another
       revision gives an unresolved card ("the approved result changed").
    3. Decision D3: a variable whose parent (schema_catalog.NEEDS) is decided
       and not approved gets an unresolved card from code ("waits for
       lstatus") and leaves the fill batch, with no model call. The check
       runs before every fill and before every card, [s] included. lstatus
       waits for age and minlaborage, and then no session runs.
    4. After [a], the store keeps the executed column. The approved lstatus
       of the route step goes into the store in the same pass.
    5. Decision D1: a saved lstatus result with the labor-age rule pending
       gets a free copy (_copied_attempt) when age and minlaborage are
       approved, so its approval can be complete.
    """
    section = str(section).upper()
    survey = Path(survey).resolve()
    agent = _agent(section)
    variables = agent.variables
    route = agent.route
    own = payload_variables(section)
    live = lstatus_pilot._LiveLine(screen, label=section)
    live.checked_words = "result checked"
    default_checks = execute_and_persist is _execute_and_persist
    usage = state.usage
    store = state.approved
    held: dict[str, Any] = {}
    payload: Any = None

    def tell(**fields: Any) -> None:
        tokens = fields.get("tokens")
        if tokens is not None:
            usage["requests"] += 1
            usage["tokens"] += max(int(tokens), 0)
        live.tell(**fields)

    def before_review(review: Callable, finish: Callable[[], None]) -> Callable:
        def call(root: Path, *, screen: plan_page.Screen):
            finish()
            return review(root, screen=screen)
        return call

    review_card = before_review(review_attempt, live.done)
    review_failure = before_review(review_failed_attempt, live.close)

    def check(survey: Path, payload: Any, root: Path) -> Any:
        variable = root.parent.parent.name
        live.label = f"{section} {variable}"
        live.step("checking", "reading the assembled dataset")
        if variable == route:
            # Only a card from code of the route variable runs here (D3).
            return lstatus_pilot._execute_and_persist(
                survey, payload, root, status=tell, approved=store)
        if default_checks:
            return execute_and_persist(survey, payload, root, section=section,
                                       status=tell, column_loader=held["columns"],
                                       approved=store)
        return execute_and_persist(survey, payload, root)

    def payload_of(variable: str) -> Any:
        return held["route_payload"] if variable == route else payload

    def section_of(variable: str) -> str:
        return payload_builder.POINTER_SECTION if variable == route else section

    def loader_of(variable: str) -> Callable[[], Mapping[str, Any]]:
        return held["route_columns"] if variable == route else held["columns"]

    def state_of(variable: str):
        found = lstatus_pilot._current_attempt(survey, payload_of(variable),
                                               variable=variable)
        return found, (inspect_attempt(found) if found is not None else None)

    def decided(state_record: Any) -> str | None:
        if state_record is None:
            return None
        if state_record.decision == "approve" \
                and state_record.next_action == "complete":
            return "approve"
        if state_record.decision == "skip":
            return "skip"
        return None

    def proposal_of(attempt: Path | None) -> Mapping[str, Any] | None:
        if attempt is None or not (attempt / "proposal.json").is_file():
            return None
        return lstatus_pilot._read_json(attempt / "proposal.json",
                                        "attempt proposal")

    def route_read(*, status: Callable | None = None,
                   before_read: Callable | None = None) -> Any:
        """The questionnaire read of the route variable, at most once.

        A failed read keeps its error, so a second call raises it again with
        no new request."""
        if "read_error" in held:
            raise held["read_error"]
        if "extract" not in held:
            try:
                held["extract"] = read_questionnaire(
                    survey, held["route_payload"], runner_factory=runner_factory,
                    status=status, before_read=before_read)
            except questionnaire_extract.SavedExtractError:
                raise
            except Exception as error:
                held["read_error"] = error
                raise
        return held["extract"]

    def the_find() -> Mapping[str, Any]:
        if "find" not in held:
            live.label = section
            if route is None:
                held["find"] = find(
                    survey, payload, section=section,
                    runner_factory=runner_factory, status=tell,
                    before_find=lambda: live.step("find", child_screen.WAITING))
            else:
                extract = route_read(status=tell, before_read=lambda: live.step(
                    "reading the questionnaire", child_screen.WAITING))
                held["find"] = extract_find(
                    survey, payload, extract, section=section,
                    extract_revision=held["route_payload"].revision)
        return held["find"]

    def unresolved(variable: str, origin: str, reason: str | None,
                   **fields: Any) -> None:
        _unresolved_attempt(survey, payload_of(variable), variable,
                            section=section_of(variable), origin=origin,
                            reason=reason, **fields)

    def waits(variable: str, names: Sequence[str],
              attempt: Path | None = None) -> None:
        """Decision D3: an unresolved card from code that names the parents
        with no approved result. A model attempt stays in its folder, and
        task.json names it."""
        text = approved_columns.names_text(names)
        model: str | None = None
        origin = _origin(attempt)
        if attempt is not None and origin in {None, "labor_age_rule"}:
            model = attempt.name
        elif attempt is not None and origin == "waits_for":
            task = lstatus_pilot._read_json(attempt / "task.json", "attempt task")
            model = task.get("model_attempt") if isinstance(
                task.get("model_attempt"), str) else None
        unresolved(variable, "waits_for",
                   f"{text} {'has' if len(names) == 1 else 'have'} no approved "
                   "result.", waits_for=text, model_attempt=model)

    def adopt(variable: str, attempt: Path) -> str:
        """Put the approved column of one attempt in the store, or write the
        unresolved card of a changed result or of a parent with no
        approval."""
        kind, names = approved_columns.adopt(
            survey, payload_of(variable), attempt, store=store,
            section=section_of(variable), column_loader=loader_of(variable))
        if kind == approved_columns.CHANGED:
            unresolved(variable, "result_changed",
                       f"A new run of the approved {variable} proposal gave "
                       "another result.", model_attempt=attempt.name)
        elif kind == approved_columns.WAITS:
            waits(variable, names, attempt)
        return kind

    def find_failed(names: list[str]) -> None:
        """D5: each variable gets an unresolved card, and the run goes on."""
        live.close()
        screen.mark("flag", f"The {section} find gave no valid result. Its "
                    "variables get unresolved cards.", whole=True)
        for name in names:
            unresolved(name, "find_failed",
                       f"The {section} find gave no valid result.")

    def found_or_failed(names: list[str]) -> Mapping[str, Any] | None:
        """The find, or None after the unresolved cards of a failed find.

        A saved find or a saved extract that does not validate stops the
        run, so a second paid step never runs without the person knowing."""
        try:
            return the_find()
        except (questionnaire_extract.SavedFindError,
                questionnaire_extract.SavedExtractError):
            raise
        except Exception:  # noqa: BLE001 - D5: unresolved cards, then go on
            find_failed(names)
            return None

    def open_without_proposal(variable: str) -> bool:
        _found, state_record = state_of(variable)
        return state_record is None or state_record.next_action == "proposal"

    def the_fill(names: list[str], note: str | None = None) -> dict[str, str]:
        """Run one fill; return the variables with no proposal and why."""
        found = the_find()
        live.label = section
        live.step("fill", child_screen.WAITING)
        before = {name: state_of(name)[0] for name in names}
        options: dict[str, Any] = {}
        if route is not None:
            universe = (held.get("extract") or {}).get("labor_universe")
            if universe is not None:
                options["labor_universe"] = universe
        try:
            result = fill(survey, payload, section=section, variables=names,
                          find=found, runner_factory=runner_factory,
                          column_loader=held["columns"], review_feedback=note,
                          status=tell, **options)
            return dict(result.failed)
        except section_session.SectionSessionError as error:
            if any(state_of(name)[0] == before[name] for name in names):
                # The fill stopped before its attempts existed, so another
                # fill would stop in the same way.
                raise
            # Each variable of the batch has its failure.json. An accepted
            # proposal stays; the others get an unresolved card.
            return {name: str(error) for name in names
                    if open_without_proposal(name)}

    def fill_and_mark(names: list[str], note: str | None = None) -> None:
        if found_or_failed(names) is None:
            return
        failed = the_fill(names, note)
        for name, reason in failed.items():
            unresolved(name, "fill_failed", reason)
        if note is None:
            screen.mark("done", f"{section} proposals received: "
                        f"{len(names) - len(failed)} of {len(names)}", whole=True)
        elif not failed:
            screen.mark("done", f"Revised {names[0]} proposal received", whole=True)

    def read_for_route(_survey: Path, _payload: Any, **options: Any) -> Any:
        return route_read(status=options.get("status"),
                          before_read=options.get("before_read"))

    def show_card(variable: str, attempt: Path, state_record: Any):
        """The free local stages and the card of one attempt."""
        action = state_record.next_action
        if action in {"acceptance", "execution", "result", "checker"}:
            return lstatus_pilot._execute_then_review(
                survey, payload_of(variable), attempt, screen=screen,
                execute_and_persist=check,
                review_attempt=review_card,
                persist_failed_attempt=persist_failed_attempt,
                review_failed_attempt=review_failure,
            )
        if action == "review" or (action == "complete"
                                  and state_record.failure_stage is None):
            return review_card(attempt, screen=screen)
        if action in {"failure_review", "complete"}:
            return review_failure(attempt, screen=screen)
        raise SectionRunError(f"The {variable} attempt has an unknown state.")

    def the_card(variable: str) -> str:
        """The card loop of one variable: "done" after a decision, or
        "paused"."""
        while True:
            attempt, state_record = state_of(variable)
            state.attempt = attempt
            kind = decided(state_record)
            if kind == "approve":
                if variable not in store and adopt(variable, attempt) in {
                        approved_columns.CHANGED, approved_columns.WAITS}:
                    continue
                return "done"
            if kind == "skip":
                return "done"
            if attempt is None or state_record is None:
                raise SectionRunError(f"The {variable} attempt is missing.")
            # D3: a parent that is decided and not approved. A model
            # proposal (or a copy) then gets the card from code, and the
            # model attempt stays. A card from code is unresolved already;
            # its [s] meets the same check below.
            if _origin(attempt) in {None, "labor_age_rule"}:
                missing = store.missing(variable, proposal_of(attempt))
                if missing:
                    waits(variable, missing, attempt)
                    continue
            action = state_record.next_action
            if action == "proposal":
                failure = _failure_record(attempt)
                if failure is not None and failure.get("status") == "failed":
                    unresolved(variable, "fill_failed", failure.get("reason"))
                else:
                    fill_and_mark([variable], load_review_feedback(
                        attempt, variable=variable,
                        payload_revision=payload.revision))
                continue
            if action in {"acceptance", "execution"}:
                refused = _cannot_run(attempt)
                if refused is not None:
                    strategy, sources = refused
                    words, build = schema_catalog.STRATEGY_BUILDS.get(
                        strategy, ("a construction", "a later build"))
                    unresolved(variable, "cannot_run",
                               f"The proposal needs {words}, which {build} runs.",
                               strategy=strategy, model_attempt=attempt.name,
                               sources=sources)
                    continue
            decision = show_card(variable, attempt, state_record)
            if decision.decision in {"approve", "skip"}:
                continue
            if decision.decision == "none":
                return "paused"
            if decision.decision != "retry" or not decision.instructions:
                raise SectionRunError(
                    f"The {variable} review returned an unknown decision.")
            # C6: the D3 check runs before the [s] fill too. While a parent
            # has no approval, [s] gives the same card with no model call.
            missing = store.missing(variable)
            if missing:
                waits(variable, missing, attempt)
                continue
            # [s]: one small fill for this variable with the note. The
            # find is free when it is saved. After a failed find, [s] runs
            # the find again, and for LS it reads the questionnaire again
            # (billable).
            if "find" not in held:
                held.pop("extract", None)
                held.pop("read_error", None)
            fill_and_mark([variable], decision.instructions)

    def the_route_step() -> str:
        """lstatus on its route path: its reader, its session and its card.

        D3: while age or minlaborage has no approval, lstatus gets an
        unresolved card from code and no session runs. D1: with both
        approvals the session and its executor apply the labor-age rule, and
        a saved result with the rule pending gets a free copy."""
        copied: set[str] = set()
        while True:
            found, state_record = state_of(route)
            state.attempt = found
            kind = decided(state_record)
            if kind == "approve":
                if route in store:
                    return "done"
                outcome = adopt(route, found)
                if outcome in {approved_columns.CHANGED, approved_columns.WAITS}:
                    continue
                if outcome == approved_columns.PENDING \
                        and not store.missing(route) \
                        and _origin(found) != "labor_age_rule" \
                        and found.name not in copied \
                        and _labor_age_pending(found):
                    # A routing-only approval: the copy runs with the rule.
                    copied.add(found.name)
                    _copied_attempt(survey, held["route_payload"], found)
                    continue
                return "done"
            if kind == "skip":
                return "done"
            missing = store.missing(route)
            if missing:
                if found is None or state_record is None \
                        or _origin(found) != "waits_for":
                    waits(route, missing, found)
                    continue
                live.close()
                decision = show_card(route, found, state_record)
                if decision.decision in {"approve", "skip"}:
                    continue
                if decision.decision == "none":
                    return "paused"
                if decision.decision != "retry":
                    raise SectionRunError(
                        f"The {route} review returned an unknown decision.")
                waits(route, missing, found)
                continue
            # CHANGED (2026-10-01, B1 run loop, verifier round 1): spec R6
            # names "the fill failed" as a reason of the unresolved card. A
            # failed lstatus session leaves its model attempt with a
            # failure.json, as a failed fill does. The card from code then
            # becomes the current attempt, so a rerun starts no new paid
            # session. [s] on the card runs one session with the note.
            if found is not None and state_record is not None \
                    and state_record.next_action == "proposal":
                failure = _failure_record(found)
                if failure is not None and failure.get("status") == "failed":
                    unresolved(route, "fill_failed", failure.get("reason"))
                    continue
            if found is not None and state_record is not None \
                    and state_record.next_action == "review" \
                    and state_record.decision is None \
                    and _origin(found) != "labor_age_rule" \
                    and found.name not in copied \
                    and _labor_age_pending(found):
                copied.add(found.name)
                _copied_attempt(survey, held["route_payload"], found)
                continue
            live.close()
            try:
                code = route_step(
                    survey, screen=screen,
                    build_payload=lambda _survey, **_options: held["route_payload"],
                    runner_factory=runner_factory, confirmation=confirmation,
                    in_run=True, usage=usage, read_questionnaire=read_for_route,
                    approved=store)
            except section_session.SectionSessionError:
                # The check above writes the card of a failed session that
                # saved its attempt. A session that stopped before its
                # attempt existed would stop in the same way again, so the
                # run stops safely, as for a fill.
                failed = state_of(route)[0]
                if failed is None or (found is not None
                                      and failed.resolve() == found.resolve()) \
                        or (_failure_record(failed) or {}).get("status") != "failed":
                    raise
                continue
            state.attempt = None
            if code == REVIEW_PENDING:
                return "paused"
            if code != 0:
                raise SectionRunError(f"The {route} step returned an unknown result.")
            if decided(state_of(route)[1]) is None:
                raise SectionRunError(f"The {route} step ended with no decision.")

    try:
        live.step("building the payload", "reading the assembled dataset")
        options: dict[str, Any] = {"approved_dependencies": store.complete()}
        if confirmation is not None:
            options["confirmation"] = confirmation
        payload = build_payload(survey, section=section, **options)
        for name in own:
            state.payloads[name] = payload
        held["columns"] = lstatus_pilot._column_loader(payload)
        if route is not None:
            # The lstatus payload (section LAB, current.json) never gets an
            # approved dependency, so the saved lstatus attempts stay valid.
            held["route_payload"] = (
                build_route_payload(survey) if confirmation is None
                else build_route_payload(survey, confirmation=confirmation))
            state.payloads[route] = held["route_payload"]
            held["route_columns"] = (
                held["columns"]
                if held["route_payload"].input_revision == payload.input_revision
                else lstatus_pilot._column_loader(held["route_payload"]))

        # The approvals of an earlier pass, in card order (free).
        for variable in variables:
            attempt, state_record = state_of(variable)
            if variable not in store and decided(state_record) == "approve":
                adopt(variable, attempt)

        # The variables that need a model proposal before the cards. A
        # parent with no decision is open: its card comes first, so its
        # dependents stay in the batch. A variable whose card waits for a
        # parent is not open for its own dependents, so D3 goes down the
        # chain (lstatus, then industrycat_isic, then isic_version).
        open_names = {name for name in variables if not decided(state_of(name)[1])}
        if route is not None and route not in store:
            found, state_record = state_of(route)
            if decided(state_record) == "approve" and _labor_age_pending(found):
                # A routing-only lstatus approval can still get its free
                # copy with the labor-age rule in this pass (D1).
                open_names.add(route)
        batch: list[str] = []
        small: list[tuple[str, str]] = []
        for variable in variables:
            if variable not in open_names:
                continue
            attempt, state_record = state_of(variable)
            if variable == route:
                if store.missing(route, open_names=open_names):
                    open_names.discard(route)
                continue
            if state_record is not None and state_record.next_action != "proposal":
                if _origin(attempt) in {None, "labor_age_rule"} and store.missing(
                        variable, proposal_of(attempt), open_names=open_names):
                    open_names.discard(variable)
                continue
            # D3: a parent that is decided and not approved. The variable
            # leaves the batch, so an agent with no variable left makes no
            # find and no fill.
            missing = store.missing(variable, open_names=open_names)
            if missing:
                waits(variable, missing, attempt)
                open_names.discard(variable)
                continue
            if attempt is None:
                batch.append(variable)
                continue
            failure = _failure_record(attempt)
            if failure is not None and failure.get("status") == "failed":
                # The model attempt keeps its failure.json with the reason.
                unresolved(variable, "fill_failed", failure.get("reason"))
                continue
            note = load_review_feedback(attempt, variable=variable,
                                        payload_revision=payload.revision)
            if note:
                small.append((variable, note))
            else:
                batch.append(variable)
        if batch or small:
            found = found_or_failed([*batch, *(name for name, _note in small)])
            if found is not None:
                for variable in list(batch):
                    entry = found["shortlist"][variable]
                    if entry.get("no_source"):
                        batch.remove(variable)
                        unresolved(variable, "no_source", entry.get("reason"))
                if batch:
                    fill_and_mark(batch)
                for variable, note in small:
                    fill_and_mark([variable], note)

        for variable in variables:
            if variable == route:
                if the_route_step() == "paused":
                    return "paused"
                continue
            if the_card(variable) == "paused":
                return "paused"
        state.attempt = None
        return "done"
    finally:
        live.close()


def replay_earlier(
    survey: Path,
    section: str,
    *,
    state: RunState,
    confirmation: plan_choices.DatasetConfirmation | None = None,
) -> None:
    """Rebuild the approved columns of the agents before one agent (free).

    Added (2026-09-30, B1 run loop). The one-agent command (``--section``)
    needs the approved results of the earlier agents, for example lstatus
    for JOB. It loads their current payloads and never builds one. It
    writes nothing. A variable of an earlier agent whose payload does not
    load, or whose replay fails, counts as not approved.
    """
    store = state.approved
    loaders: dict[str, Callable[[], Mapping[str, Any]]] = {}

    def loaded(code: str, variables: tuple[str, ...]):
        try:
            if code == payload_builder.POINTER_SECTION:
                found = payload_builder.load_current_payload(
                    survey, confirmation=confirmation)
            else:
                found = payload_builder.load_current_payload(
                    survey, confirmation=confirmation, section=code)
        except payload_builder.PayloadBuildError:
            return None
        return found if tuple(found.task_paths) == variables else None

    for agent in schema_catalog.AGENTS:
        if agent.code == section:
            return
        own = loaded(agent.code, payload_variables(agent.code))
        route = loaded(payload_builder.POINTER_SECTION, (agent.route,)) \
            if agent.route is not None else None
        for variable in agent.variables:
            payload = route if variable == agent.route else own
            if payload is None or variable in store:
                continue
            key = json.dumps(payload.input_revision, sort_keys=True)
            loader = loaders.setdefault(key, lstatus_pilot._column_loader(payload))
            try:
                attempt = lstatus_pilot._current_attempt(survey, payload,
                                                         variable=variable)
                if attempt is None:
                    continue
                approved_columns.adopt(
                    survey, payload, attempt, store=store,
                    section=(payload_builder.POINTER_SECTION
                             if variable == agent.route else agent.code),
                    column_loader=loader)
            except (lstatus_pilot.LstatusPilotError,
                    proposal_review.ProposalReviewError,
                    section_session.SectionSessionError, OSError, ValueError):
                continue


def run(
    survey_dir: Path | str,
    *,
    section: str,
    screen: plan_page.Screen | None = None,
    say: Callable[[str], None] = print,
    ask: Callable[[str], str | None] | None = None,
    runner_factory: Callable | None = None,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    **injectables: Any,
) -> int:
    """Run or resume one agent (``--section <code>``). The return value is
    the exit code: 0 when every variable has a decision, 2 for a paused
    review, 1 for a safe failure and 130 after a Ctrl-C.

    CHANGED (2026-09-30, B1 run loop): the body is run_agent(), which the
    whole run also uses. ``injectables`` are the keyword injectables of
    run_agent()."""
    section = str(section).upper()
    survey = Path(survey_dir).resolve()
    screen = screen or plan_page.Screen(say=say, ask=ask)
    if section not in SECTIONS:
        screen.mark("fail", f"The section run supports {', '.join(SECTIONS)} only.",
                    whole=True)
        return 1
    state = RunState()
    try:
        # CHANGED (2026-09-30, B1 run loop): the approved results of the
        # earlier agents, for free and with no write (spec R5).
        replay_earlier(survey, section, state=state, confirmation=confirmation)
        result = run_agent(survey, section, screen=screen, state=state,
                           confirmation=confirmation,
                           runner_factory=runner_factory, **injectables)
        if result == "paused":
            screen.dim(f"The {section} review is waiting for your "
                       "decision. Run the command again to resume.")
            end_line(screen, survey, section, state)
            return REVIEW_PENDING
        end_line(screen, survey, section, state)
        return 0
    except KeyboardInterrupt:
        if screen.asking:
            screen.end_prompt_line()
        screen.mark("flag", f"The {section} run was interrupted. Its completed "
                    "work was kept.", whole=True)
        return INTERRUPTED
    except Exception as error:  # the command must never print a false completion
        screen.mark("fail", lstatus_pilot._safe_error(error, run=section),
                    whole=True)
        if state.attempt is not None:
            screen.dim(f"Saved work: {lstatus_pilot._durable(state.attempt)}")
        screen.dim(f"The {section} run stopped safely before review was completed.")
        return 1
