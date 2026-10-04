"""Run the first connected harmonization review: labor-status routing.

The plan-page confirmation authorizes one labor-status model proposal. The
model returns structured data only. This controller interprets that proposal
with the restricted local Python executor, runs the deterministic checker,
prints the result, and asks the person to approve it, ask the agent to try
again, or skip it for now.  Until reviewed ``age`` and ``minlaborage`` outputs
exist, the result covers labor-status routing while the labor-age rule remains
explicitly pending.

All durable files live below ``Work/harmonization``. Reopening the command
resumes an accepted proposal or an unfinished review without repeating a paid
model request. The approved assembly is read in memory and is never changed.

CHANGED (2026-09-30, B1 run loop): labor status is one step of the
harmonization run (survey_run.py, the labor-status agent). The module has no
direct command now. Its main() could start a paid session with no plan page,
so it is gone, as the direct command of section_run.py is. The run starts
only from the plan page of harmonize.py and its one yes. Spec R3: "Remove the
direct command of lstatus_pilot.py (its main()), which can start a paid
session with no plan page, as we did for section_run.py."

CHANGED (2026-10-04, lstatus fix A1 and A2). Owner, 2026-10-04: "the spawn
agent still ask what should the agent change, you need to do a deep review
of lstatus somethings wrong there". In the run, [s] on the lstatus card
opens the card conversation (section_run passes the review with its
``converse``). A revised proposal ("revised") is the current attempt: run()
shows its card and starts no session, and no automatic revision follows a
change of the person (_revision_context). The session of the run gets the
held or saved extract and never reads the questionnaire; with none it gets
the questionnaire set and one flag line (NO_EXTRACT_MESSAGE).
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import textwrap
import time
from typing import Any, Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import child_screen  # noqa: E402
import document_access  # noqa: E402
import file_retry  # noqa: E402
import payload_builder  # noqa: E402
import plan_choices  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
import proposal_runtime  # noqa: E402
import progress  # noqa: E402
import questionnaire_extract  # noqa: E402
import section_session  # noqa: E402


INTERRUPTED = 130
REVIEW_PENDING = 2
STOPPED_MESSAGE = "The labor-status run was interrupted. Its completed work was kept."
FAILED_MESSAGE = "The labor-status run stopped safely before review was completed."
FINISHED_MESSAGE = "Labor-status result review finished. No other GLD variable ran."
ROUTING_FINISHED_MESSAGE = (
    "Labor-status routing review finished; the labor-age rule remains pending. "
    "No other GLD variable ran."
)
PAUSED_MESSAGE = "Labor-status review is waiting for your decision. No other GLD variable ran."
SKIPPED_MESSAGE = ("Labor-status review was skipped for now. The result remains "
                   "unapproved, and no other GLD variable ran.")
FAILED_SKIPPED_MESSAGE = (
    "The failed labor-status attempt was skipped for now. No checked result was "
    "approved, and no other GLD variable ran."
)
# CHANGED (2026-09-29, card keys): the revision line says why it runs
# (``_revision_message``). This is its fixed end.
REVISION_MESSAGE = "so the agent revises it once (billable)."
REVISION_FAILED_MESSAGE = (
    "The agent revision gave no valid proposal. The first proposal is shown "
    "for review."
)
# CHANGED (2026-09-29, questionnaire read): the one flag line when the read
# gives no valid extract. The agent then gets the full questionnaire.
READ_FAILED_MESSAGE = (
    "The questionnaire extract failed, so the full questionnaire is attached."
)
# CHANGED (2026-10-02, document access): the flag line when the read fails
# and a questionnaire PDF is not attached (the attach rule).
READ_FAILED_LISTED_MESSAGE = (
    "The questionnaire extract failed. The labor-status agent reads the pages "
    "that it needs."
)
# CHANGED (2026-10-04, lstatus fix A2): the flag lines when no extract is
# saved for the LAB payload and the run may not read the questionnaire (a
# read runs only in the pre-pass of the agent, or after a yes to the retry
# question). The session then gets the questionnaire set of document access.
NO_EXTRACT_MESSAGE = (
    "No questionnaire extract is saved, so the full questionnaire is attached."
)
NO_EXTRACT_LISTED_MESSAGE = (
    "No questionnaire extract is saved. The labor-status agent reads the pages "
    "that it needs."
)
# CHANGED (2026-10-04, lstatus fix A3, F26): the lstatus lines name the
# variable as the other cards do ("minlaborage approved"). They were
# "Labor-status proposal received" and "Revised labor-status proposal
# received".
RECEIVED_MESSAGE = "lstatus proposal received"
REVISED_MESSAGE = "Revised lstatus proposal received"
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


class LstatusPilotError(RuntimeError):
    """The current payload, proposal, or local execution cannot be resumed."""


def _durable(text: object) -> str:
    readiness = HERE.parent / "readiness"
    if str(readiness) not in sys.path:
        sys.path.insert(0, str(readiness))
    try:
        import short_paths  # noqa: PLC0415
    except ImportError:
        return str(text)
    return short_paths.durable_text(str(text))


def _label(variable: str) -> str:
    """The name of one variable in a message: labor-status for lstatus.

    CHANGED (2026-09-30, GEO section run): the helpers below take the
    variable as a keyword with the lstatus default, so the section run can
    use them. The lstatus texts do not change."""
    return "labor-status" if variable == "lstatus" else variable


def _safe_error(error: BaseException, *, run: str = "labor-status") -> str:
    """Return a bounded failure line without model text or data values."""
    known = (
        LstatusPilotError,
        payload_builder.PayloadBuildError,
        section_session.SectionSessionError,
        proposal_executor.ProposalExecutionError,
        proposal_review.ProposalReviewError,
        proposal_runtime.ProposalRuntimeError,
        file_retry.FileHeldError,
    )
    if isinstance(error, known):
        message = " ".join(str(error).split())
        if message and len(message) <= 500:
            return _durable(message)
    name = type(error).__name__
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name):
        name = "RunFailure"
    return f"The {run} run failed safely ({name})."


def _read_json(path: Path, label: str) -> dict[str, Any]:
    return _read_json_snapshot(path, label)[0]


def _read_json_snapshot(path: Path, label: str) -> tuple[dict[str, Any], str]:
    """Read one exact JSON snapshot and return its byte fingerprint."""
    try:
        content = path.read_bytes()
        value = json.loads(content.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise LstatusPilotError(f"The {label} is not readable JSON.") from error
    if not isinstance(value, dict):
        raise LstatusPilotError(f"The {label} must contain one JSON object.")
    return value, hashlib.sha256(content).hexdigest()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _harmonization_root(survey: Path) -> Path:
    root = Path(plan_choices.plan_file(survey)).parent.absolute()
    try:
        relative = root.relative_to(survey.absolute())
        component = survey.absolute()
        for part in relative.parts:
            component = component / part
            if component.exists() and _link_like(component):
                raise LstatusPilotError(
                    "The survey's Work/harmonization path cannot contain a link."
                )
        root.resolve(strict=False).relative_to(survey.resolve(strict=True))
    except (OSError, ValueError):
        raise LstatusPilotError(
            "The survey's Work/harmonization folder is outside the survey."
        ) from None
    return root


def _link_like(path: Path) -> bool:
    junction = getattr(path, "is_junction", None)
    return path.is_symlink() or bool(junction and junction())


def _reject_link_components(path: Path, root: Path) -> None:
    """Reject any existing symlink or junction below a trusted root."""
    try:
        relative = path.absolute().relative_to(root.absolute())
    except ValueError:
        raise LstatusPilotError(
            "A labor-status path is outside Work/harmonization."
        ) from None
    component = root.absolute()
    for part in relative.parts:
        component = component / part
        if component.exists() and _link_like(component):
            raise LstatusPilotError(
                "A labor-status path cannot contain a link."
            )


def _current_attempt(survey: Path, payload: payload_builder.PayloadBuild, *,
                     variable: str = "lstatus") -> Path | None:
    """Return the current same-payload attempt after checking its pointer."""
    label = _label(variable)
    root = _harmonization_root(survey)
    pointer_path = root / "variables" / variable / "current.json"
    _reject_link_components(pointer_path, root)
    if not pointer_path.exists():
        return None
    if _link_like(pointer_path):
        raise LstatusPilotError(f"The {label} current pointer cannot be a link.")
    pointer = _read_json(pointer_path, f"{label} current pointer")
    if pointer.get("variable") != variable:
        raise LstatusPilotError(f"The {label} current pointer names another variable.")
    if pointer.get("payload_revision") != payload.revision:
        return None
    attempt_id = pointer.get("attempt_id")
    attempt_ref = pointer.get("attempt_ref")
    expected_ref = f"variables/{variable}/attempts/{attempt_id}"
    if (not isinstance(attempt_id, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", attempt_id)
            or ".." in attempt_id or attempt_ref != expected_ref):
        raise LstatusPilotError(f"The {label} current pointer is malformed.")
    attempt = (root / expected_ref).absolute()
    expected_parent = (root / "variables" / variable / "attempts").absolute()
    _reject_link_components(attempt, root)
    if attempt.parent != expected_parent or not attempt.is_dir() or _link_like(attempt):
        raise LstatusPilotError(f"The {label} current attempt is missing or unsafe.")
    task_pointer = pointer.get("task")
    task_path = attempt / "task.json"
    _reject_link_components(task_path, root)
    expected_task_ref = f"{expected_ref}/task.json"
    if (not isinstance(task_pointer, Mapping)
            or task_pointer.get("ref") != expected_task_ref
            or not isinstance(task_pointer.get("sha256"), str)
            or not _SHA256.fullmatch(task_pointer["sha256"])
            or not task_path.is_file()
            or _sha256(task_path) != task_pointer["sha256"]):
        raise LstatusPilotError(f"The {label} attempt task changed after it started.")
    return attempt


def _payload_records(
    payload: payload_builder.PayloadBuild,
    *,
    variable: str = "lstatus",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load post-model inputs only after rechecking their manifest hashes."""
    try:
        shared, tasks = payload_builder.load_verified_payload_records(
            payload, (variable,)
        )
    except payload_builder.PayloadBuildError as error:
        raise LstatusPilotError(str(error)) from None
    return shared, tasks[variable]


def _load_or_build_payload(
    survey: Path,
    *,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    rebuild: bool = True,
) -> payload_builder.PayloadBuild:
    """Reuse a verified packet while hashing the large dataset at most once.

    CHANGED (2026-10-01, B4a item 3): with ``rebuild`` False (the person did
    not agree to rebuild LS at the start check), a saved LAB pointer that
    does not load, or a payload without lstatus, stops the run with its
    cause (decision D8). Nothing is rebuilt. Owner (the investigation fix 3,
    approved with "yes approve"): "the run names the agent and the cause
    before any paid find"."""
    import resume_scan  # noqa: PLC0415

    if confirmation is None:
        try:
            confirmation = plan_choices.confirmed_dataset_confirmation(survey)
        except plan_choices.DatasetError as error:
            raise LstatusPilotError(str(error)) from None
    try:
        current = payload_builder.load_current_payload(
            survey, confirmation=confirmation
        )
        if "lstatus" in current.task_paths:
            return current
        problem = payload_builder.PayloadBuildError(
            "The payload has no lstatus task.", cause="code",
            detail=resume_scan.VARIABLES_CHANGED)
    except payload_builder.PayloadBuildError as error:
        problem = error
    if not rebuild and resume_scan.pointer_exists(
            survey, payload_builder.POINTER_SECTION):
        raise LstatusPilotError(resume_scan.REBUILD_MIDRUN.format(
            code="LS", cause=resume_scan.cause_text(
                getattr(problem, "cause", None), getattr(problem, "detail", None))))
    return payload_builder.build_and_persist_lstatus_payload(
        survey, confirmation=confirmation
    )


def _document_pages(shared: Mapping[str, Any]) -> dict[str, int]:
    holder = shared.get("questionnaires")
    records = holder.get("documents") if isinstance(holder, Mapping) else []
    result: dict[str, int] = {}
    for record in records or []:
        if not isinstance(record, Mapping):
            raise LstatusPilotError("The questionnaire manifest is malformed.")
        document_id = record.get("id")
        pages = record.get("pages")
        if (not isinstance(document_id, str) or not document_id
                or isinstance(pages, bool) or not isinstance(pages, int)
                or pages < 1 or document_id in result):
            raise LstatusPilotError("The questionnaire manifest is malformed.")
        result[document_id] = pages
    # A listed file that is not a PDF counts as one page (its citation page).
    files = holder.get("files") if isinstance(holder, Mapping) else None
    for record in files or []:
        document_id = record.get("id") if isinstance(record, Mapping) else None
        if not isinstance(document_id, str) or not document_id \
                or document_id in result:
            raise LstatusPilotError("The questionnaire manifest is malformed.")
        result[document_id] = 1
    return result


def _column_types(shared: Mapping[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    columns = shared.get("columns")
    if not isinstance(columns, list):
        raise LstatusPilotError("The shared payload has no column inventory.")
    for record in columns:
        if not isinstance(record, Mapping):
            raise LstatusPilotError("The shared column inventory is malformed.")
        name = record.get("variable")
        storage = record.get("storage_type")
        if not isinstance(name, str) or not name or not isinstance(storage, str):
            raise LstatusPilotError("The shared column inventory is malformed.")
        result[name] = "string" if storage.casefold().startswith("str") else "numeric"
    return result


def _column_formats(shared: Mapping[str, Any]) -> dict[str, str]:
    """The trusted display format of each column of the shared payload.

    Added (2026-10-01, B2 new constructions). The date operations read the
    format, so a Stata daily date (%td) and a datetime (%tc) are known from
    the data and not from the model. A column with no format gives ""."""
    result: dict[str, str] = {}
    columns = shared.get("columns")
    if not isinstance(columns, list):
        raise LstatusPilotError("The shared payload has no column inventory.")
    for record in columns:
        if not isinstance(record, Mapping):
            raise LstatusPilotError("The shared column inventory is malformed.")
        name = record.get("variable")
        if not isinstance(name, str) or not name:
            raise LstatusPilotError("The shared column inventory is malformed.")
        found = record.get("display_format")
        result[name] = found if isinstance(found, str) else ""
    return result


def _load_columns(payload: payload_builder.PayloadBuild) -> dict[str, Any]:
    """Read the confirmed assembly once and expose non-copying column views."""
    dataset = payload.dataset_path
    expected_stat = payload.dataset_stat
    if dataset is None or expected_stat is None:
        raise LstatusPilotError(
            "The payload did not retain its confirmed dataset identity."
        )
    dataset_record = payload.input_revision.get("assembled_dataset")
    if not isinstance(dataset_record, Mapping):
        raise LstatusPilotError(
            "The payload did not retain its confirmed dataset fingerprint."
        )
    expected_bytes = dataset_record.get("size")
    expected_sha256 = dataset_record.get("sha256")
    if (isinstance(expected_bytes, bool)
            or not isinstance(expected_bytes, int)
            or expected_bytes < 0
            or not isinstance(expected_sha256, str)
            or not _SHA256.fullmatch(expected_sha256)):
        raise LstatusPilotError(
            "The payload did not retain its confirmed dataset fingerprint."
        )

    def verified(
        signature: plan_choices.FileStatSignature,
        changed_message: str,
    ) -> plan_choices.FileStatSignature:
        try:
            return plan_choices.verified_dataset_signature(
                dataset,
                expected_bytes=expected_bytes,
                expected_sha256=expected_sha256,
                expected_signature=signature,
            )
        except (plan_choices.DatasetChangedDuringRead,
                plan_choices.DatasetContentChanged):
            raise LstatusPilotError(changed_message) from None
        except OSError as error:
            raise LstatusPilotError(
                "The confirmed assembly could not be read "
                f"({type(error).__name__})."
            ) from None

    varprofile = HERE.parent / "varprofile"
    if str(varprofile) not in sys.path:
        sys.path.insert(0, str(varprofile))
    try:
        import python_profiles  # noqa: PLC0415

        before = verified(
            expected_stat,
            "The confirmed assembly changed immediately before it was read.",
        )
        for attempt in range(2):
            frame, _ = python_profiles.read_dta(Path(dataset))
            current = plan_choices.dataset_stat_signature(dataset)
            if current == before:
                break
            after = verified(
                before,
                "The confirmed assembly changed while it was read.",
            )
            if attempt:
                raise LstatusPilotError(
                    "The confirmed assembly metadata kept changing while it "
                    "was read."
                )
            # Identical bytes with changed metadata are safe, but repeat the
            # parse from the refreshed snapshot rather than trusting a frame
            # that was produced while the file's metadata moved.
            before = after
        else:  # pragma: no cover - the bounded loop always breaks or raises
            raise AssertionError("unreachable assembled-data retry")
    except Exception as error:
        if isinstance(error, LstatusPilotError):
            raise
        raise LstatusPilotError(
            f"The confirmed assembly could not be read ({type(error).__name__})."
        ) from None
    columns: dict[str, Any] = {}
    for name in frame.columns:
        view = frame[name].to_numpy(copy=False)
        # The trusted executor is read-only over assembly inputs.  A read-only
        # view keeps that contract without duplicating every large column.
        try:
            view.setflags(write=False)
        except (AttributeError, ValueError):
            pass
        columns[str(name)] = view
    if tuple(columns) != tuple(payload.available_columns):
        raise LstatusPilotError(
            "The confirmed assembly columns differ from the verified payload."
        )
    return columns


def _questionnaire_text(
    survey: Path,
    shared: Mapping[str, Any],
    proposal: Mapping[str, Any],
    extract: Mapping[str, Any] | None = None,
) -> dict[Any, Any]:
    """Extract cited pages from manifest-verified, cached PDF bytes.

    CHANGED (2026-09-29, questionnaire read): with a saved extract, a cited
    page gives a list: its page text first, then the extract texts of that
    page. The checker counts a quote that matches only the extract.

    CHANGED (2026-10-02, document access): the pages, the paths and the
    provider come from the document list (document_access.holder), so a
    quote on a cited page of a Doc/Technical file counts.
    """
    try:
        holder = document_access.holder(survey, shared)
    except section_session.SectionSessionError as error:
        raise LstatusPilotError(str(error)) from None
    pages = _document_pages(holder)
    requested: dict[str, set[int]] = {}
    references: list[tuple[str, str, int]] = []
    for evidence in proposal.get("evidence") or []:
        if not isinstance(evidence, Mapping) or evidence.get("kind") != "questionnaire":
            continue
        reference = evidence.get("reference")
        page = evidence.get("page")
        if not isinstance(reference, str) or not isinstance(page, int):
            continue
        document_id = next(
            (item for item in pages
             if reference == item or reference.startswith(item + ":")),
            None,
        )
        if document_id is not None and 1 <= page <= pages[document_id]:
            requested.setdefault(document_id, set()).add(page)
            references.append((reference, document_id, page))
    if not requested:
        return {}
    try:
        paths = section_session.resolve_questionnaire_paths(survey, holder)
        held = holder.get("questionnaires")
        manifest = held.get("documents") if isinstance(held, Mapping) else None
        if not isinstance(manifest, list):
            raise section_session.SectionSessionError(
                "The questionnaire manifest is malformed"
            )
        provider = section_session.QuestionnaireToolProvider(holder, paths)
        extracted: dict[tuple[str, int], str] = {}
        for document_id, selected in requested.items():
            for page in selected:
                extracted[(document_id, page)] = \
                    provider.page_text(document_id, page) or ""
    except section_session.SectionSessionError as error:
        raise LstatusPilotError(str(error)) from None
    except Exception as error:
        raise LstatusPilotError(
            f"A cited questionnaire page could not be checked ({type(error).__name__})."
        ) from None
    result: dict[Any, Any] = {}
    for reference, document_id, page in references:
        text = extracted[(document_id, page)]
        more = questionnaire_extract.page_texts(extract, document_id, page)
        value = [text, *more] if more else text
        result[(reference, page)] = value
        result.setdefault(reference, value)
    return result


def _validation_inputs(
    payload: payload_builder.PayloadBuild,
    proposal: Mapping[str, Any],
    shared: Mapping[str, Any],
    task: Mapping[str, Any],
    *,
    variable: str = "lstatus",
) -> dict[str, Any]:
    """Build the trusted, value-free inputs for proposal acceptance.

    The lstatus task needs the row unit person or person_period. Another
    variable takes the four row units of the variable session."""
    units = ({"person", "person_period"} if variable == "lstatus"
             else {"person", "person_period", "household", "survey"})
    output = task.get("output")
    schema = output.get("schema") if isinstance(output, Mapping) else None
    shared_pointer = task.get("shared_payload")
    shared_sha = (shared_pointer.get("sha256")
                  if isinstance(shared_pointer, Mapping) else None)
    scope = shared.get("scope")
    dependencies = shared.get("approved_dependencies")
    survey_record = shared.get("survey")
    survey_id = survey_record.get("id") if isinstance(survey_record, Mapping) else None
    row_count = scope.get("row_count") if isinstance(scope, Mapping) else None
    if (not isinstance(schema, Mapping)
            or not isinstance(shared_sha, str) or not _SHA256.fullmatch(shared_sha)
            or not isinstance(scope, Mapping)
            or scope.get("row_unit") not in units
            or not isinstance(scope.get("row_key"), list)
            or isinstance(row_count, bool) or not isinstance(row_count, int)
            or row_count < 1
            or not isinstance(dependencies, Mapping)
            or not isinstance(survey_id, str) or not survey_id):
        raise LstatusPilotError(
            f"The trusted {_label(variable)} runtime inputs are incomplete.")
    return {
        "expected_variable": variable,
        "available_columns": payload.available_columns,
        "expected_survey_id": survey_id,
        "expected_row_unit": str(scope["row_unit"]),
        "expected_input_revision": payload.input_revision,
        "expected_shared_payload_sha256": shared_sha,
        "proposal_schema": schema,
        "approved_dependencies": dict(dependencies),
        "questionnaire_documents": _document_pages(shared),
    }


def _runtime_inputs(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    proposal: Mapping[str, Any],
    shared: Mapping[str, Any],
    task: Mapping[str, Any],
    *,
    approved_names: Sequence[str] = (),
) -> dict[str, Any]:
    """Add fallible dataset and cited-page reads after proposal acceptance.

    CHANGED (2026-09-30, B1 run loop): the refusal of a dependency is gone.
    Spec R5: "Remove the two refusals (section_run.py:216,
    lstatus_pilot.py:527) and pass the dependency columns and revisions to
    both executors." ``approved_names`` are the approved columns that the
    executor takes outside the declared dependencies (decision D1: age and
    minlaborage). The checker reads only these names as trusted columns
    (the context key ``approved_columns``)."""
    inputs = _validation_inputs(payload, proposal, shared, task)
    scope = shared["scope"]
    row_count = scope["row_count"]
    before = _load_columns(payload)
    try:
        extract = questionnaire_extract.saved_extract(
            survey, payload, shared, task)
    except (section_session.SectionSessionError, OSError, ValueError,
            AttributeError, TypeError, KeyError):
        # A quote then matches the page text only, as before.
        extract = None
    inputs.update({
        "before": before,
        "checker_context": {
            "actual_revision": payload.input_revision,
            "row_keys": list(scope["row_key"]),
            "row_key_receipt": {
                "input_revision": payload.input_revision,
                "row_keys": list(scope["row_key"]),
                "row_count": row_count,
            },
            "evidence_documents": _questionnaire_text(
                survey, shared, proposal, extract),
            "approved_columns": sorted(str(name) for name in approved_names),
        },
        "column_types": _column_types(shared),
    })
    return inputs


def _recover_acceptance(
    attempt: Path,
    validation: Mapping[str, Any],
    *,
    proposal_sha256: str,
    variable: str = "lstatus",
) -> None:
    """Recreate a missing machine receipt after full local revalidation."""
    proposal_path = attempt / "proposal.json"
    if not _SHA256.fullmatch(proposal_sha256) \
            or _sha256(proposal_path) != proposal_sha256:
        raise LstatusPilotError(
            f"The saved {_label(variable)} proposal changed while acceptance "
            "was recovered."
        )
    acceptance_path = attempt / section_session.ACCEPTANCE_RECEIPT
    proposal_review._write_json_immutable(
        acceptance_path,
        {
            "schema_version": "1.0",
            "status": "accepted",
            "variable": variable,
            "proposal": {"ref": "proposal.json", "sha256": proposal_sha256},
            "validation": dict(validation),
            "accepted_at_utc": datetime.now(timezone.utc).isoformat(),
        },
    )
    if _sha256(proposal_path) != proposal_sha256:
        raise LstatusPilotError(
            f"The saved {_label(variable)} proposal changed while acceptance "
            "was recovered."
        )


def _verify_acceptance(attempt: Path, proposal_sha256: str, *,
                       variable: str = "lstatus") -> None:
    """Bind an existing acceptance receipt to the exact proposal snapshot."""
    receipt = _read_json(
        attempt / section_session.ACCEPTANCE_RECEIPT,
        f"{_label(variable)} acceptance receipt",
    )
    if (receipt.get("status") != "accepted"
            or receipt.get("variable") != variable
            or receipt.get("proposal") != {
                "ref": "proposal.json", "sha256": proposal_sha256,
            }):
        raise LstatusPilotError(
            f"The {_label(variable)} acceptance receipt does not match the "
            "saved proposal."
        )


def _execute_and_persist(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    attempt: Path,
    *,
    status: Callable[..., None] | None = None,
    approved: Any = None,
) -> proposal_review.ResumeState:
    """Validate, execute and check one saved proposal, then persist aggregates.

    ``status(action=...)`` gets the two local actions for the live line.

    CHANGED (2026-09-30, B1 run loop): ``approved`` is the store of the
    approved columns of the run (approved_columns.ApprovedColumns). The
    executor takes the approved age and minlaborage, and the run applies the
    labor-age rule in Python and in the Stata block. Decision D1: "after age
    (DEM) and minlaborage are approved, the run applies the GLD labor-age
    rule to lstatus". The store keeps the result column for [a]."""
    shared, task = _payload_records(payload)
    proposal, proposal_sha256 = _read_json_snapshot(
        attempt / "proposal.json", "labor-status proposal"
    )
    acceptance_path = attempt / section_session.ACCEPTANCE_RECEIPT
    if not acceptance_path.exists():
        validation_inputs = _validation_inputs(payload, proposal, shared, task)
        validated, validation = proposal_runtime.validate_submission(
            {"variable": "lstatus", "proposal": proposal},
            **validation_inputs,
        )
        if validated != proposal:
            raise LstatusPilotError(
                "Local validation returned a different labor-status proposal."
            )
        _recover_acceptance(
            attempt, validation, proposal_sha256=proposal_sha256
        )
    else:
        _verify_acceptance(attempt, proposal_sha256)
    chosen = (approved.inputs_for("lstatus", proposal) if approved is not None
              else None)
    dependency_columns = dict(chosen.dependency_columns) if chosen else {}
    approved_columns = dict(chosen.approved_columns) if chosen else {}
    inputs = _runtime_inputs(survey, payload, proposal, shared, task,
                             approved_names=tuple(approved_columns))
    # CHANGED (2026-10-01, B1 run loop, verifier round 1): the approved age
    # takes the place of a raw column age, as in the do-file after the age
    # block (`clonevar age_orig = age`, `drop age`, `rename ... age`). The
    # executor and the checker read the same columns.
    # CHANGED (2026-10-01, B1 run loop, verifier round 2): a declared
    # dependency takes that place too.
    inputs["before"] = proposal_executor.columns_for_block(
        inputs["before"], approved_columns,
        dependency_columns=dependency_columns)
    executor = proposal_executor.LstatusRuntimeExecutor(
        proposal, inputs["before"], copy_inputs=False,
        dependency_columns=dependency_columns,
        dependency_revisions=dict(chosen.dependency_revisions) if chosen else {},
        approved_columns=approved_columns,
    )
    labor_age_rule = {"age", "minlaborage"} <= {*dependency_columns,
                                                 *approved_columns}
    tell = status or (lambda **_: None)

    def run_routes(block: str) -> Any:
        tell(action=f"applying routes to {shared['scope']['row_count']:,} rows")
        execution = executor(block)
        tell(action="running checks")
        return execution

    # CHANGED (2026-09-29, check cleanup): the Stata template may not write
    # every route. The labor-status executor ignores the block, so the run
    # continues and the card shows the reason as one note.
    checked = proposal_runtime.run_submission(
        {"variable": "lstatus", "proposal": proposal},
        executor=run_routes,
        defensive_copy_before=False,
        render_required=False,
        labor_age_rule=labor_age_rule,
        **inputs,
    )
    if executor.last_execution is None:
        raise LstatusPilotError(
            "The restricted labor-status executor returned no result."
        )
    result = executor.last_execution.result
    if approved is not None:
        approved.hold(attempt, "lstatus", result.after["lstatus"],
                      result.result_revision)
    return proposal_review.persist_checked_attempt(
        attempt,
        checked,
        execution_display=executor.last_execution.display,
        approved_inputs=dict(chosen.pins) if chosen else None,
    )


def _execute_then_review(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    attempt: Path,
    *,
    screen: plan_page.Screen,
    execute_and_persist: Callable,
    review_attempt: Callable,
    persist_failed_attempt: Callable,
    review_failed_attempt: Callable,
    revise: Callable[[Path], Path | None] | None = None,
) -> proposal_review.ReviewDecision:
    """Run the free local stages and open the matching human review.

    ``revise`` may start the one automatic revision after the check. It
    returns the revised attempt, or None when no revision ran.

    A proposal/runtime incompatibility needs a different proposal, so it gets a
    durable, value-free failure screen.  Infrastructure and persistence errors
    still propagate to the command's nonzero failure path; another model call
    would not repair those errors.
    """
    try:
        execute_and_persist(survey, payload, attempt)
    except (proposal_executor.ProposalExecutionError,
            proposal_runtime.ProposalConstructionError) as error:
        persist_failed_attempt(
            attempt, stage="execution", error=error
        )
        return review_failed_attempt(attempt, screen=screen)
    if revise is not None:
        # One revision per attempt: the revised attempt gets no revise step.
        revised = revise(attempt)
        if revised is not None:
            return _execute_then_review(
                survey, payload, revised,
                screen=screen,
                execute_and_persist=execute_and_persist,
                review_attempt=review_attempt,
                persist_failed_attempt=persist_failed_attempt,
                review_failed_attempt=review_failed_attempt,
            )
    return review_attempt(attempt, screen=screen)


def _decision_outcome(
    screen: plan_page.Screen,
    decision: proposal_review.ReviewDecision,
) -> tuple[str | None, int | None]:
    """Return retry feedback or the truthful terminal status for a review.

    CHANGED (2026-10-04, lstatus fix A1): "revised" (the card conversation
    gave a revised proposal, which is now the current attempt) gives (None,
    None) with no line. The loop of run() then shows the new card."""
    if decision.decision == "revised":
        return None, None
    if decision.decision == "retry":
        if not decision.instructions:
            raise LstatusPilotError(
                "The requested agent revision has no review instructions."
            )
        return decision.instructions, None
    if decision.decision == "none":
        screen.dim(PAUSED_MESSAGE)
        return None, REVIEW_PENDING
    if decision.decision == "skip":
        screen.dim(
            FAILED_SKIPPED_MESSAGE if decision.failed_attempt else SKIPPED_MESSAGE
        )
        return None, 0
    if decision.decision == "approve":
        if decision.approval_scope == proposal_review.LSTATUS_ROUTING_PENDING_AGE:
            screen.dim(ROUTING_FINISHED_MESSAGE)
        else:
            screen.dim(FINISHED_MESSAGE)
        return None, 0
    raise LstatusPilotError("The labor-status review returned an unknown decision.")


def _run_outcome(
    decision: proposal_review.ReviewDecision,
) -> tuple[str | None, int | None]:
    """The outcome of a review inside the harmonization run, with no line.

    Added (2026-09-30, B1 run loop). An approval and a skip are decisions
    (0), a pause gives 2, and [s] gives the feedback of the next attempt.

    CHANGED (2026-10-04, lstatus fix A1): [s] on the lstatus card opens the
    card conversation. "revised" gives (None, None): the revised proposal is
    the current attempt, and run() shows its card with no new session.
    Before, "revised" stopped the run with "The labor-status review returned
    an unknown decision." Owner, 2026-10-04: "the spawn agent still ask what
    should the agent change"."""
    if decision.decision == "revised":
        return None, None
    if decision.decision == "retry":
        if not decision.instructions:
            raise LstatusPilotError(
                "The requested agent revision has no review instructions."
            )
        return decision.instructions, None
    if decision.decision == "none":
        return None, REVIEW_PENDING
    if decision.decision in {"skip", "approve"}:
        return None, 0
    raise LstatusPilotError("The labor-status review returned an unknown decision.")


def _show_completed(
    screen: plan_page.Screen,
    attempt: Path,
    state: proposal_review.ResumeState,
) -> int:
    # CHANGED (2026-09-29, lstatus MVP): a finished review prints one line,
    # not the card again. The card stays in the attempt's saved files.
    if state.decision == "approve":
        if state.decision_path is None:
            raise LstatusPilotError("The saved approval has no record path.")
        approval = _read_json(state.decision_path, "saved approval")
        scope = approval.get("approval_scope")
        if scope == proposal_review.LSTATUS_ROUTING_PENDING_AGE:
            screen.mark(
                "done",
                "Labor-status routing was already approved; the labor-age rule remains pending",
                whole=True,
            )
            screen.dim(ROUTING_FINISHED_MESSAGE)
        elif scope == proposal_review.COMPLETE_LSTATUS_RESULT:
            screen.mark("done", "Labor status was already approved", whole=True)
            screen.dim(FINISHED_MESSAGE)
        else:
            raise LstatusPilotError("The saved approval has an unknown approval scope.")
    else:
        screen.mark("flag", "Labor status was already skipped for now", whole=True)
        screen.dim(SKIPPED_MESSAGE)
    return 0


def _revision_of(attempt: Path) -> Path | None:
    """The prior attempt that this attempt revises, from its task.json."""
    try:
        task = _read_json(attempt / "task.json", "attempt task")
    except LstatusPilotError:
        return None
    name = task.get("revision_of")
    if not isinstance(name, str) \
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", name) \
            or ".." in name:
        return None
    prior = attempt.parent / name
    return prior if prior.is_dir() and not _link_like(prior) else None


def _revision_context(attempt: Path, build: Callable) -> dict[str, Any] | None:
    """The context of the one automatic revision, or None.

    An attempt that is itself a revision gets no revision. ``build`` returns
    None when the checker passed and the proposal is not partial.

    CHANGED (2026-10-04, lstatus fix A1): an attempt that holds a change
    that the person asked for gets no revision either: a revised proposal
    of the card conversation (task.json ``conversation_of``) and a session
    with a note (``human_review_feedback``). Before, a failed check or a
    partial proposal of such an attempt started a second paid session with
    no key press. The owner's decision of 2026-10-04 ("yes" to "stop the
    automatic revision after your change"). The partial trigger itself does
    not change: the owner set partial proposals aside on 2026-09-29.
    """
    if _revision_of(attempt) is not None:
        return None
    try:
        task = _read_json(attempt / "task.json", "attempt task")
        if task.get("revision_of") is not None:
            return None
        if task.get("conversation_of") is not None \
                or task.get("human_review_feedback") is not None:
            return None
        return build(attempt)
    except (LstatusPilotError, proposal_review.ProposalReviewError, OSError):
        return None


def _revision_message(context: Mapping[str, Any]) -> str:
    """Why the one automatic revision runs, from its revision context."""
    reasons: list[str] = []
    if context.get("checker_status") == "fail":
        names = sorted({proposal_review._words(item.get("check")) or "a check"
                        for item in context.get("checker_findings") or []
                        if isinstance(item, Mapping)
                        and item.get("status") in {"fail", "blocked"}})
        reasons.append("The checker failed on " + (", ".join(names) or "a check"))
    proposal = context.get("proposal")
    proposal = proposal if isinstance(proposal, Mapping) else {}
    if proposal.get("status") == "partial" or not reasons:
        diagnostics = context.get("diagnostics")
        diagnostics = diagnostics if isinstance(diagnostics, Mapping) else {}
        count = sum(proposal_review._count(diagnostics.get(name)) for name in
                    ("unresolved_route_rows", "no_true_route_rows"))
        people = proposal_review._people(count, proposal)
        reasons.append(("the" if reasons else "The") + f" proposal is partial "
                       f"({people} {'has' if count == 1 else 'have'} no labor status)")
    return ", and ".join(reasons) + ", " + REVISION_MESSAGE


# CHANGED (2026-10-03, hotfix): the words of the live line while a model
# request is in flight.
WAITING_GATEWAY = "waiting for the gateway"


class _LiveLine:
    """The one live line of the run: step, action, elapsed time, tokens.

    A VT terminal redraws it in place, and the timer thread of
    progress.LiveBlock ticks the time each second. The plain form with a
    clock (a pipe, GLD_PLAIN or --plain) prints one line per change and
    never redraws. A screen with an injected ``say`` shows no live line.
    The line holds names and counts only, never a data value.
    """

    def __init__(self, screen: plan_page.Screen, *,
                 label: str = "labor status") -> None:
        self.screen = screen
        # CHANGED (2026-09-30, GEO section run): the first part of the line
        # and the words of the done line. The section run sets its own.
        self.label = label
        self.checked_words = "proposal checked"
        self.started = time.monotonic()
        self.step_name = ""
        self.action = ""
        self.tokens = 0
        self.cached = 0
        self.requests = 0
        self.checked = False
        self.block: progress.LiveBlock | None = None
        self.printed: tuple[str, str] | None = None
        self.log = not screen.styled and screen.stamp
        self.active = False
        # CHANGED (2026-10-03, hotfix): the request in flight and the time
        # it started, or None. Owner, 2026-10-03: "its been checking the
        # find result for 10 minutes now.. whsts goin gon".
        self.waiting: tuple[int, float] | None = None

    def step(self, name: str, action: str) -> None:
        if not self.active:
            # A new stretch of work after a review counts from zero.
            self.started = time.monotonic()
            self.tokens = self.cached = self.requests = 0
            self.waiting = None
            self.active = True
        self.step_name = name
        self.checked = self.checked or name == "checking"
        self.tell(action=action)

    def tell(self, *, action: str | None = None, tokens: int | None = None,
             cached: int | None = None, waiting: int | None = None) -> None:
        """The current action, or the tokens of one model reply.

        CHANGED (2026-09-29, prompt cache): ``cached`` is the cached input
        tokens of the reply. The line shows them when the sum is above zero.

        CHANGED (2026-10-03, hotfix): ``waiting`` is the number of the
        request that went to the gateway, or 0 when its answer or its error
        came back. While a request is in flight, the action part says
        "waiting for the gateway, request N, m:ss", and the timer of the
        styled line updates the time each second. The plain line prints it
        once, with no time.
        """
        if tokens is not None:
            self.requests += 1
            self.tokens += max(int(tokens), 0)
        if cached is not None:
            self.cached += max(int(cached), 0)
        if action:
            self.action = proposal_review._terminal_text(action).strip()
        if waiting is not None:
            self.waiting = ((int(waiting), time.monotonic())
                            if int(waiting) > 0 else None)
        if self.screen.styled:
            if self.block is None:
                block = progress.LiveBlock(1).start(
                    self.screen.stream, tick=lambda: [self.text()])
                if not block.vt:
                    return
                self.block = self.screen.block = block
            self.block.update(0, self.text())
        elif self.log and (self.step_name, self._action_text(False)) != self.printed:
            self.printed = (self.step_name, self._action_text(False))
            self.screen.line(", ".join(self.parts(clock=False)))

    def _action_text(self, clock: bool = True) -> str:
        """The action, or the wait line of a request in flight."""
        if self.waiting is None:
            return self.action
        number, since = self.waiting
        words = f"{WAITING_GATEWAY}, request {number}"
        if not clock:
            return words
        return f"{words}, {progress.task_clock(time.monotonic() - since)}"

    def parts(self, clock: bool = True) -> list[str]:
        total = progress.task_clock(time.monotonic() - self.started)
        return [self.label, self.step_name, self._action_text(clock), total,
                *([progress.tokens_text(self.tokens)] if self.tokens else []),
                *([f"{self.cached:,} cached"] if self.cached > 0 else [])]

    def text(self) -> str:
        """The styled line, cut to the window: the action gets shorter first."""
        parts = self.parts()
        over = len(" · ".join(parts)) - (progress.live_columns() - 4)
        if over > 0:
            parts[2] = parts[2][:max(len(parts[2]) - over - 3, 0)] + "..."
        glyph = "▸" if self.screen.glyph_set == "unicode" \
            else self.screen.marks["live"]
        return "  " + self.screen.c("c", glyph) + " " + self.screen.sep.join(parts)

    def close(self) -> None:
        """End the line and stop its timer. After a Ctrl-C the line stays."""
        if self.block is not None:
            self.block.finish(None)
        self.block = self.screen.block = None
        self.active = False
        self.printed = None
        self.waiting = None

    def done(self) -> None:
        """At the review card: replace the line once with the done line."""
        self.close()
        if self.checked and (self.screen.styled or self.log):
            clock = progress.task_clock(time.monotonic() - self.started)
            self.screen.mark("done", self.screen.sep.join([
                self.label, self.checked_words,
                progress.count(self.requests, "request"), clock,
                *([progress.tokens_text(self.tokens)] if self.tokens else [])]))
        self.checked = False


def _column_loader(payload: payload_builder.PayloadBuild) -> Callable[[], dict[str, Any]]:
    """Read the confirmed assembly once, when the first cross-tab asks."""
    held: dict[str, dict[str, Any]] = {}

    def load() -> dict[str, Any]:
        if "columns" not in held:
            held["columns"] = _load_columns(payload)
        return held["columns"]

    return load


def run(
    survey_dir: Path | str,
    *,
    screen: plan_page.Screen | None = None,
    say: Callable[[str], None] = print,
    ask: Callable[[str], str | None] | None = None,
    build_payload: Callable = _load_or_build_payload,
    run_session: Callable = section_session.run_lstatus_pilot,
    execute_and_persist: Callable = _execute_and_persist,
    inspect_attempt: Callable = proposal_review.inspect_attempt,
    review_attempt: Callable = proposal_review.review_attempt,
    persist_failed_attempt: Callable = proposal_review.persist_failed_attempt,
    review_failed_attempt: Callable = proposal_review.review_failed_attempt,
    load_review_feedback: Callable = section_session.load_review_feedback,
    revision_context: Callable = proposal_review.revision_context,
    runner_factory: Callable | None = None,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    read_questionnaire: Callable = questionnaire_extract.read_or_load,
    in_run: bool = False,
    usage: dict[str, int] | None = None,
    approved: Any = None,
) -> int:
    """Run or resume the one-variable labor-status vertical slice.

    CHANGED (2026-09-29, lstatus MVP): after the first check, one automatic
    revision runs when the checker failed or the proposal is partial.
    The default session gets cross_tabulate_columns.

    CHANGED (2026-09-29, questionnaire read): before the first model session,
    the default session reads the questionnaire once. The labor-status
    session and its revision get the extract and not the full PDFs. A read
    that gives no valid extract shows one flag line, and the session gets
    the full PDFs as before.

    CHANGED (2026-09-30, B1 run loop): with ``in_run`` labor status is one
    step of the harmonization run. The function then prints none of its end
    texts. A skipped card is a decision, so it is not shown again (one rule
    for every variable). A pause returns 2 with no line. A Ctrl-C or an
    error goes up to the run after the live line closes. ``usage`` gets the
    requests and the tokens of each model reply, so one counter serves the
    whole run. Without ``in_run`` the function does not change.

    CHANGED (2026-09-30, B1 run loop): ``approved`` is the store of the
    approved columns of the run. The default check passes it to
    _execute_and_persist, so the labor-age rule runs with the approved age
    and minlaborage (decision D1). A partial of _execute_and_persist would
    stop the live status line, because the default check compares identity.
    """
    survey = Path(survey_dir).resolve()
    screen = screen or plan_page.Screen(say=say, ask=ask)
    attempt: Path | None = None
    default_session = run_session is section_session.run_lstatus_pilot
    default_checks = execute_and_persist is _execute_and_persist
    live = _LiveLine(screen)

    def tell(**fields: Any) -> None:
        """The live line, and the run counter of the model replies."""
        tokens = fields.get("tokens")
        if usage is not None and tokens is not None:
            usage["requests"] = usage.get("requests", 0) + 1
            usage["tokens"] = usage.get("tokens", 0) + max(int(tokens), 0)
        live.tell(**fields)

    def outcome(decision: proposal_review.ReviewDecision
                ) -> tuple[str | None, int | None]:
        if not in_run:
            return _decision_outcome(screen, decision)
        return _run_outcome(decision)

    def before_review(review: Callable, finish: Callable[[], None]) -> Callable:
        def call(root: Path, *, screen: plan_page.Screen):
            finish()
            return review(root, screen=screen)
        return call

    review_attempt = before_review(review_attempt, live.done)
    review_failed_attempt = before_review(review_failed_attempt, live.close)

    def check_attempt(survey: Path, payload: Any, root: Path) -> Any:
        live.step("checking", "reading the assembled dataset")
        if default_checks:
            return execute_and_persist(survey, payload, root, status=tell,
                                       approved=approved)
        return execute_and_persist(survey, payload, root)

    extract_state: dict[str, Any] = {}

    def extract_for_session() -> Mapping[str, Any] | None:
        """The questionnaire extract, read at most once in this run."""
        if "value" not in extract_state:
            extract_state["value"] = None
            try:
                extract_state["value"] = read_questionnaire(
                    survey, payload, runner_factory=runner_factory,
                    status=tell,
                    before_read=lambda: live.step(
                        "reading the questionnaire", child_screen.WAITING),
                    **({"say": lambda text: screen.mark("flag", text,
                                                        whole=True)}
                       if read_questionnaire is questionnaire_extract.read_or_load
                       else {}),
                )
            except questionnaire_extract.SavedExtractError:
                raise
            except questionnaire_extract.NoSavedExtract:
                # CHANGED (2026-10-04, lstatus fix A2): in the run, the
                # lstatus session never reads the questionnaire. With no
                # saved extract it gets the questionnaire set, and one flag
                # line says so.
                screen.mark("flag", read_failed_line(failed=False), whole=True)
            except Exception as error:  # noqa: BLE001 - the full PDFs replace it
                # CHANGED (2026-10-01, B4a item 2): a gateway error stops
                # the run (decision D5). The approved default: "a gateway
                # error in a find stops the run". The read of LS is its find.
                if section_session.gateway_fault(error) is not None:
                    raise
                screen.mark("flag", read_failed_line(), whole=True)
        return extract_state["value"]

    def read_failed_line(*, failed: bool = True) -> str:
        """READ_FAILED_MESSAGE when the set is attached, else the line of a
        listed questionnaire PDF (document access). CHANGED (2026-10-04,
        lstatus fix A2): with ``failed`` False, the lines of a missing
        extract (NO_EXTRACT_MESSAGE, NO_EXTRACT_LISTED_MESSAGE)."""
        attached, listed_line = ((READ_FAILED_MESSAGE, READ_FAILED_LISTED_MESSAGE)
                                 if failed else
                                 (NO_EXTRACT_MESSAGE, NO_EXTRACT_LISTED_MESSAGE))
        try:
            shared, _task = _payload_records(payload)
            documents = document_access.document_set(survey, shared)
        except Exception:  # noqa: BLE001 - the line of before
            return attached
        listed = [item for item in documents.listed_pdfs
                  if item in documents.questionnaire_ids]
        return listed_line if listed else attached

    def session_options(feedback: str | None) -> dict[str, Any]:
        options: dict[str, Any] = {}
        if runner_factory is not None:
            options["runner_factory"] = runner_factory
        if feedback is not None:
            options["review_feedback"] = feedback
        if default_session:
            options["column_loader"] = _column_loader(payload)
            options["status"] = tell
            options["questionnaire_extract"] = extract_for_session()
        return options

    def start_revision(prior: Path, context: Mapping[str, Any],
                       feedback: str | None) -> Path | None:
        pieces = textwrap.wrap(_revision_message(context), 91)
        screen.mark("flag", pieces[0], whole=True)
        for piece in pieces[1:]:
            screen.line(screen.c("y", piece), 4 if screen.styled else 8)
        options = session_options(feedback)
        live.step("revising", child_screen.WAITING)
        try:
            result = run_session(survey, payload, **options,
                                 revision_of=prior.name, prior_attempt=context)
        except section_session.SectionSessionError:
            section_session.restore_current_attempt(
                survey, "lstatus", prior, payload.revision)
            screen.mark("flag", REVISION_FAILED_MESSAGE, whole=True)
            return None
        revised = Path(result.proposal_path).parent
        current = _current_attempt(survey, payload)
        if current is None or current.resolve() != revised.resolve():
            raise LstatusPilotError(
                "The revised proposal does not match the current labor-status attempt."
            )
        screen.mark("done", REVISED_MESSAGE, whole=True)
        return revised

    def execute_review(root: Path, feedback: str | None):
        def revise(checked: Path) -> Path | None:
            context = _revision_context(checked, revision_context)
            if context is None:
                return None
            return start_revision(checked, context, feedback)

        return _execute_then_review(
            survey, payload, root,
            screen=screen,
            execute_and_persist=check_attempt,
            review_attempt=review_attempt,
            persist_failed_attempt=persist_failed_attempt,
            review_failed_attempt=review_failed_attempt,
            revise=revise,
        )

    try:
        # CHANGED (2026-10-02, document access): a bad GLD_ATTACH_MAX_PAGES
        # stops the run before any request.
        import session_limits  # noqa: PLC0415

        try:
            session_limits.attach_max_pages()
        except ValueError:
            raise LstatusPilotError(session_limits.ATTACH_ERROR) from None
        live.step("building the payload", "reading the assembled dataset")
        if confirmation is None:
            payload = build_payload(survey)
        else:
            payload = build_payload(survey, confirmation=confirmation)
        # CHANGED (2026-10-02, document access): before the first request,
        # the one question about the Doc/Technical tables that look like
        # data exports, and the flag lines of the document list. In a whole
        # run, section_run asked it already in this process.
        if default_session:
            try:
                shared_records = _payload_records(payload)[0]
            except Exception:  # noqa: BLE001 - the session gives the real error
                shared_records = None
            if shared_records is not None:
                document_access.confirm_exports(survey, shared_records, screen,
                                                before_ask=live.close)
        # CHANGED (2026-09-29, check cleanup): no line about the stored
        # labels. The run uses them when no reviewed labels exist.
        feedback: str | None = None
        while True:
            attempt = _current_attempt(survey, payload)
            prior_context: tuple[Path, dict[str, Any]] | None = None
            if attempt is not None:
                state = inspect_attempt(attempt)
                # CHANGED (2026-10-04, lstatus fix A1): a "revised" decision
                # (the card conversation gave a revised proposal) starts no
                # session. The loop reads the current attempt again, so the
                # free local stages and the new card follow.
                if state.next_action == "complete":
                    if state.decision != "retry":
                        if in_run:
                            return 0
                        return _show_completed(screen, attempt, state)
                    if state.failure_stage is None:
                        decision = review_attempt(attempt, screen=screen)
                    else:
                        decision = review_failed_attempt(attempt, screen=screen)
                    feedback, code = outcome(decision)
                    if code is not None:
                        return code
                    if decision.decision == "revised":
                        continue
                    attempt = None
                elif state.next_action == "review":
                    if in_run and state.decision == "skip":
                        return 0
                    decision = review_attempt(attempt, screen=screen)
                    feedback, code = outcome(decision)
                    if code is not None:
                        return code
                    if decision.decision == "revised":
                        continue
                    attempt = None
                elif state.next_action == "failure_review":
                    if in_run and state.decision == "skip":
                        return 0
                    decision = review_failed_attempt(attempt, screen=screen)
                    feedback, code = outcome(decision)
                    if code is not None:
                        return code
                    if decision.decision == "revised":
                        continue
                    attempt = None
                elif state.next_action in {"acceptance", "execution", "result", "checker"}:
                    decision = execute_review(attempt, feedback)
                    feedback, code = outcome(decision)
                    if code is not None:
                        return code
                    if decision.decision == "revised":
                        continue
                    attempt = None
                elif state.next_action == "proposal":
                    feedback = load_review_feedback(
                        attempt,
                        variable="lstatus",
                        payload_revision=payload.revision,
                    )
                    # A revision that stopped before its proposal starts again
                    # from the same prior attempt.
                    prior = _revision_of(attempt)
                    if prior is not None:
                        try:
                            context = revision_context(prior)
                        except proposal_review.ProposalReviewError:
                            context = None
                        if context is not None:
                            prior_context = (prior, context)
                    attempt = None
                else:
                    attempt = None

            options = session_options(feedback)
            if prior_context is not None:
                options["revision_of"] = prior_context[0].name
                options["prior_attempt"] = prior_context[1]
            live.step("revising" if prior_context else "model",
                      child_screen.WAITING)
            result = run_session(survey, payload, **options)
            attempt = Path(result.proposal_path).parent
            current = _current_attempt(survey, payload)
            if current is None or current.resolve() != attempt.resolve():
                raise LstatusPilotError(
                    "The saved proposal does not match the current labor-status attempt."
                )
            screen.mark("done", RECEIVED_MESSAGE, whole=True)
            if prior_context is not None:
                decision = _execute_then_review(
                    survey, payload, attempt,
                    screen=screen,
                    execute_and_persist=check_attempt,
                    review_attempt=review_attempt,
                    persist_failed_attempt=persist_failed_attempt,
                    review_failed_attempt=review_failed_attempt,
                )
            else:
                decision = execute_review(attempt, feedback)
            feedback, code = outcome(decision)
            if code is not None:
                return code
            # CHANGED (2026-10-04, lstatus fix A1): the next pass of the loop
            # reads the current attempt, which is the revised attempt after
            # "revised"; no session starts for it.
            attempt = None
    except KeyboardInterrupt:
        live.close()
        if in_run:
            raise
        if screen.asking:
            screen.end_prompt_line()
        screen.mark("flag", STOPPED_MESSAGE, whole=True)
        return INTERRUPTED
    except Exception as error:  # the command must never print a false completion
        # The red line of the error replaces the live line.
        live.close()
        if in_run:
            raise
        screen.mark("fail", _safe_error(error), whole=True)
        if attempt is not None:
            screen.dim(f"Saved work: {_durable(attempt)}")
        screen.dim(FAILED_MESSAGE)
        return 1
    finally:
        live.close()
