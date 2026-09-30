"""Run or resume one section of the harmonization block (GEO in this build).

Added (2026-09-30, GEO section run). The owner's go-ahead: "Ok i would rather
build that now than use a variable session."

    python3 Codes/harmonization/harmonize.py <survey folder> --section GEO

After the plan page and its yes, the run does these steps:

1. It builds or loads the section payload. Each section has its own current
   pointer, so the GEO payload does not replace the labor-status payload.
2. It reads the saved state of each section variable.
3. The find session runs once per payload revision (billable, at most 3
   requests). Its result is saved and reused on a rerun.
4. The fill session runs once for the variables that need a proposal
   (billable, at most 4 requests). The evidence is trimmed to the shortlist
   of the find. A variable that the find marks ``no_source``, and a variable
   whose fill gives no proposal, get an unresolved proposal from code, with
   no model call.
5. For each variable in catalog order: the local Python executor and the
   Stata block, the checks, the card and the decision. [a] or [k] moves to
   the next variable. [s] asks for a note and runs one small fill for that
   variable alone with its trimmed slice.

A rerun skips every saved step and starts at the first variable with no
decision. A skip counts as a decision here. The end line gives the
decisions, the requests and the tokens of the run. No line holds a data
value: names, labels, codes and counts only.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any, Callable, Mapping
import uuid

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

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
# The sections that this build can run. Other sections need strategies and
# checks that this build does not add.
SECTIONS = ("GEO",)
AGENT = "section-run"
# The limitation text of an unresolved proposal from code, by its origin.
_NEEDED = {
    "no_source": "A column or a question that holds this variable.",
    "fill_failed": "A valid proposal from a new fill ([s] on the card).",
}
_FAILED_FILL = "The fill gave no valid proposal for this variable."


class SectionRunError(lstatus_pilot.LstatusPilotError):
    """The section run cannot continue safely. The message is value-free."""


def _load_or_build_payload(
    survey: Path,
    *,
    section: str,
    confirmation: plan_choices.DatasetConfirmation | None = None,
) -> payload_builder.PayloadBuild:
    """The current payload of the section, or a new build when it is stale
    or its tasks differ from the section variables."""
    variables = tuple(schema_catalog.section_variables(section))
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
) -> Path:
    """Write an unresolved proposal from code in a new attempt, with its
    task.json and the moved current.json, as a model attempt has them.

    The execute step writes acceptance.json through the recovery path. The
    checker gives ``blocked`` for the mapping of an unresolved proposal, so
    the card cannot be approved. [k] and [s] work as on any card.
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
        "sources": [], "evidence": [], "questions": [], "bindings": [],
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
) -> dict[str, Any]:
    """The trusted runtime inputs of one variable.

    The quotes are checked against the page text and the saved find only.
    This step never starts a find, so it never makes a paid request."""
    inputs = lstatus_pilot._validation_inputs(payload, proposal, shared, task,
                                              variable=variable)
    if proposal.get("dependencies"):
        raise SectionRunError(
            "The section run cannot yet materialize an approved dependency column.")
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
) -> proposal_review.ResumeState:
    """Validate, execute and check one saved proposal, then persist aggregates.

    The Stata block must write the proposal (render_required=True), so no
    person can approve a number that the do-file cannot make."""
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
    inputs = _runtime_inputs(survey, payload, proposal, shared, task,
                             section=section, variable=variable,
                             column_loader=column_loader)
    executor = proposal_executor.VariableRuntimeExecutor(
        proposal, inputs["before"], copy_inputs=False,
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
        render_required=True,
        **inputs,
    )
    if executor.last_execution is None:
        raise SectionRunError(f"The restricted {variable} executor returned no result.")
    return proposal_review.persist_checked_attempt(
        attempt, checked, execution_display=executor.last_execution.display)


def _failure_record(attempt: Path) -> dict[str, Any] | None:
    """The failure.json of a model attempt, or None when it has none."""
    path = attempt / "failure.json"
    if not path.is_file():
        return None
    return lstatus_pilot._read_json(path, "attempt failure receipt")


def run(
    survey_dir: Path | str,
    *,
    section: str,
    screen: plan_page.Screen | None = None,
    say: Callable[[str], None] = print,
    ask: Callable[[str], str | None] | None = None,
    runner_factory: Callable | None = None,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    build_payload: Callable = _load_or_build_payload,
    find: Callable = questionnaire_extract.find_or_load,
    fill: Callable = section_session.run_section_fill,
    execute_and_persist: Callable = _execute_and_persist,
    inspect_attempt: Callable = proposal_review.inspect_attempt,
    review_attempt: Callable = proposal_review.review_attempt,
    review_failed_attempt: Callable = proposal_review.review_failed_attempt,
    persist_failed_attempt: Callable = proposal_review.persist_failed_attempt,
    load_review_feedback: Callable = section_session.load_review_feedback,
) -> int:
    """Run or resume one section. The return value is the exit code:
    0 when every variable has a decision, 2 for a paused review, 1 for a
    safe failure and 130 after a Ctrl-C."""
    section = str(section).upper()
    survey = Path(survey_dir).resolve()
    screen = screen or plan_page.Screen(say=say, ask=ask)
    if section not in SECTIONS:
        screen.mark("fail", f"The section run supports {', '.join(SECTIONS)} only.",
                    whole=True)
        return 1
    variables = tuple(schema_catalog.section_variables(section))
    live = lstatus_pilot._LiveLine(screen, label=section)
    live.checked_words = "result checked"
    default_checks = execute_and_persist is _execute_and_persist
    # The run keeps its own count, because the live line counts from zero
    # again after each card.
    usage = {"requests": 0, "tokens": 0}
    attempt: Path | None = None
    payload: Any = None
    held: dict[str, Any] = {}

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
        live.label = f"{section} {root.parent.parent.name}"
        live.step("checking", "reading the assembled dataset")
        if default_checks:
            return execute_and_persist(survey, payload, root, section=section,
                                       status=tell, column_loader=held["columns"])
        return execute_and_persist(survey, payload, root)

    def state_of(variable: str):
        found = lstatus_pilot._current_attempt(survey, payload, variable=variable)
        return found, (inspect_attempt(found) if found is not None else None)

    def decided(state: Any) -> str | None:
        if state is None:
            return None
        if state.decision == "approve" and state.next_action == "complete":
            return "approve"
        if state.decision == "skip":
            return "skip"
        return None

    def the_find() -> Mapping[str, Any]:
        if "find" not in held:
            live.label = section
            held["find"] = find(
                survey, payload, section=section, runner_factory=runner_factory,
                status=tell,
                before_find=lambda: live.step("find", child_screen.WAITING))
        return held["find"]

    def unresolved(variable: str, origin: str, reason: str | None) -> None:
        _unresolved_attempt(survey, payload, variable, section=section,
                            origin=origin, reason=reason)

    def open_without_proposal(variable: str) -> bool:
        _found, state = state_of(variable)
        return state is None or state.next_action == "proposal"

    def the_fill(names: list[str], note: str | None = None) -> dict[str, str]:
        """Run one fill; return the variables with no proposal and why."""
        found = the_find()
        live.label = section
        live.step("fill", child_screen.WAITING)
        before = {name: state_of(name)[0] for name in names}
        try:
            result = fill(survey, payload, section=section, variables=names,
                          find=found, runner_factory=runner_factory,
                          column_loader=held["columns"], review_feedback=note,
                          status=tell)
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
        failed = the_fill(names, note)
        for name, reason in failed.items():
            unresolved(name, "fill_failed", reason)
        if note is None:
            screen.mark("done", f"{section} proposals received: "
                        f"{len(names) - len(failed)} of {len(names)}", whole=True)
        elif not failed:
            screen.mark("done", f"Revised {names[0]} proposal received", whole=True)

    def end_line() -> None:
        counts = {"approve": 0, "skip": 0}
        for variable in variables:
            answer = decided(state_of(variable)[1])
            if answer:
                counts[answer] += 1
        left = len(variables) - counts["approve"] - counts["skip"]
        screen.mark("done" if not left else "flag", screen.sep.join([
            f"{section}: {counts['approve']} approved, {counts['skip']} skipped, "
            f"{left} open",
            progress.count(usage["requests"], "request"),
            progress.tokens_text(usage["tokens"]) or "0 tokens",
        ]), whole=True)

    try:
        live.step("building the payload", "reading the assembled dataset")
        if confirmation is None:
            payload = build_payload(survey, section=section)
        else:
            payload = build_payload(survey, section=section,
                                    confirmation=confirmation)
        held["columns"] = lstatus_pilot._column_loader(payload)

        # The variables that need a model proposal before the cards.
        batch: list[str] = []
        small: list[tuple[str, str]] = []
        for variable in variables:
            attempt, state = state_of(variable)
            if decided(state) or (state is not None
                                  and state.next_action != "proposal"):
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
        attempt = None
        if batch or small:
            try:
                found = the_find()
            except KeyboardInterrupt:
                raise
            except questionnaire_extract.SavedFindError:
                raise
            except Exception:  # noqa: BLE001 - one flag line, then stop (D14)
                live.close()
                screen.mark("flag", f"The {section} find gave no valid result, so "
                            "no fill ran. Run the command again to retry the find.",
                            whole=True)
                return 1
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
            while True:
                attempt, state = state_of(variable)
                if decided(state):
                    break
                if attempt is None or state is None:
                    raise SectionRunError(f"The {variable} attempt is missing.")
                action = state.next_action
                if action == "proposal":
                    failure = _failure_record(attempt)
                    if failure is not None and failure.get("status") == "failed":
                        unresolved(variable, "fill_failed", failure.get("reason"))
                    else:
                        fill_and_mark([variable], load_review_feedback(
                            attempt, variable=variable,
                            payload_revision=payload.revision))
                    continue
                if action in {"acceptance", "execution", "result", "checker"}:
                    decision = lstatus_pilot._execute_then_review(
                        survey, payload, attempt, screen=screen,
                        execute_and_persist=check,
                        review_attempt=review_card,
                        persist_failed_attempt=persist_failed_attempt,
                        review_failed_attempt=review_failure,
                    )
                elif action == "review" or (action == "complete"
                                            and state.failure_stage is None):
                    decision = review_card(attempt, screen=screen)
                elif action in {"failure_review", "complete"}:
                    decision = review_failure(attempt, screen=screen)
                else:
                    raise SectionRunError(
                        f"The {variable} attempt has an unknown state.")
                if decision.decision in {"approve", "skip"}:
                    break
                if decision.decision == "none":
                    screen.dim(f"The {section} review is waiting for your "
                               "decision. Run the command again to resume.")
                    end_line()
                    return REVIEW_PENDING
                if decision.decision != "retry" or not decision.instructions:
                    raise SectionRunError(
                        f"The {variable} review returned an unknown decision.")
                # [s]: one small fill for this variable with the note. The
                # find is free when it is saved.
                fill_and_mark([variable], decision.instructions)
        attempt = None
        end_line()
        return 0
    except KeyboardInterrupt:
        live.close()
        if screen.asking:
            screen.end_prompt_line()
        screen.mark("flag", f"The {section} run was interrupted. Its completed "
                    "work was kept.", whole=True)
        return INTERRUPTED
    except Exception as error:  # the command must never print a false completion
        live.close()
        screen.mark("fail", lstatus_pilot._safe_error(error, run=section),
                    whole=True)
        if attempt is not None:
            screen.dim(f"Saved work: {lstatus_pilot._durable(attempt)}")
        screen.dim(f"The {section} run stopped safely before review was completed.")
        return 1
    finally:
        live.close()
