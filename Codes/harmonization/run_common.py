"""The helpers that every agent of the harmonization run shares.

Added (2026-10-05, option B, finding F38 of the lstatus review). The helpers
lived in lstatus_pilot.py, the module of the labor-status pilot loop of
2026-09-29. section_run, survey_run, approved_columns, code_built, code_cards
and data_checks used them for every agent. Option B moved lstatus onto the
normal LS fill, so the loop is gone, and its shared helpers live here with
no change to their code. The lstatus review (2026-10-04), section 3: "First
move the shared helpers of lstatus_pilot.py to a module with a neutral name
(F38)." The owner, 2026-10-05: "yes, we have to make that fix, add that...
but please push the whole thing".

The helpers read and check the saved files of one attempt (the current
pointer, the task, the acceptance receipt), load the trusted payload records
and the assembled columns, check a quote against its cited page, run the
free local stages before a card, and show the one live line of the run. No
helper makes a model request or a network call.

All durable files live below ``Work/harmonization``. The approved assembly
is read in memory and is never changed.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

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


_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


class RunError(RuntimeError):
    """The current payload, proposal, or local execution cannot be resumed.

    CHANGED (2026-10-05, option B): the class was
    lstatus_pilot.LstatusPilotError. It is the base class of SectionRunError,
    CodeBuiltError, CodeCardsError, ApprovedColumnsError and the error of
    data_checks, so it names no variable."""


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
    """Return a failure line without model text or data values.

    CHANGED (2026-11-14, card text has no limit): a message of a known type
    stays whole at any length. A message of more than 500 characters gave
    the safe line, so the issue card lost its reason. An error of another
    type still gives the safe line."""
    message = known_error_text(error)
    if message:
        return message
    return f"The {run} run failed safely ({safe_error_name(error)})."


def known_error_text(error: BaseException) -> str | None:
    """The whole message of an error of a known type, or None.

    Added (2026-11-14, card text has no limit). The messages of these types
    hold names and fixed text. An error of another type can hold a data
    value, so it gives None. _safe_error and the COMPARE block use it."""
    known = (
        RunError,
        payload_builder.PayloadBuildError,
        section_session.SectionSessionError,
        proposal_executor.ProposalExecutionError,
        proposal_review.ProposalReviewError,
        proposal_runtime.ProposalRuntimeError,
        file_retry.FileHeldError,
    )
    if isinstance(error, known):
        message = " ".join(str(error).split())
        if message:
            return _durable(message)
    return None


def safe_error_name(error: BaseException) -> str:
    """The type name of an error, or RunFailure for a name of another form."""
    name = type(error).__name__
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name):
        name = "RunFailure"
    return name


def _read_json(path: Path, label: str) -> dict[str, Any]:
    return _read_json_snapshot(path, label)[0]


def _read_json_snapshot(path: Path, label: str) -> tuple[dict[str, Any], str]:
    """Read one exact JSON snapshot and return its byte fingerprint."""
    try:
        content = path.read_bytes()
        value = json.loads(content.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise RunError(f"The {label} is not readable JSON.") from error
    if not isinstance(value, dict):
        raise RunError(f"The {label} must contain one JSON object.")
    return value, hashlib.sha256(content).hexdigest()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _harmonization_root(survey: Path) -> Path:
    """CHANGED (2026-10-18, dataset record): the root is inside the survey
    by file identity or the plain text of the paths (plan_choices.part_below).
    The check compared the text of a strict and a non-strict resolve, which
    Windows can give in two forms of one folder."""
    root = Path(plan_choices.plan_file(survey)).parent.absolute()
    try:
        relative = plan_choices.part_below(root, survey.absolute())
        if relative is None:
            raise ValueError("outside")
        component = root.parents[len(relative.parts) - 1] if relative.parts \
            else root
        for part in relative.parts:
            component = component / part
            if component.exists() and _link_like(component):
                raise RunError(
                    "The survey's Work/harmonization path cannot contain a link."
                )
        if plan_choices.part_below(root.resolve(strict=False),
                                   survey.resolve(strict=True)) is None:
            raise ValueError("outside")
    except (OSError, ValueError):
        raise RunError(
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
        raise RunError(
            "A labor-status path is outside Work/harmonization."
        ) from None
    component = root.absolute()
    for part in relative.parts:
        component = component / part
        if component.exists() and _link_like(component):
            raise RunError(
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
        raise RunError(f"The {label} current pointer cannot be a link.")
    pointer = _read_json(pointer_path, f"{label} current pointer")
    if pointer.get("variable") != variable:
        raise RunError(f"The {label} current pointer names another variable.")
    if pointer.get("payload_revision") != payload.revision:
        return None
    attempt_id = pointer.get("attempt_id")
    attempt_ref = pointer.get("attempt_ref")
    expected_ref = f"variables/{variable}/attempts/{attempt_id}"
    if (not isinstance(attempt_id, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", attempt_id)
            or ".." in attempt_id or attempt_ref != expected_ref):
        raise RunError(f"The {label} current pointer is malformed.")
    attempt = (root / expected_ref).absolute()
    expected_parent = (root / "variables" / variable / "attempts").absolute()
    _reject_link_components(attempt, root)
    if attempt.parent != expected_parent or not attempt.is_dir() or _link_like(attempt):
        raise RunError(f"The {label} current attempt is missing or unsafe.")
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
        raise RunError(f"The {label} attempt task changed after it started.")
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
        raise RunError(str(error)) from None
    return shared, tasks[variable]


def _document_pages(shared: Mapping[str, Any]) -> dict[str, int]:
    holder = shared.get("questionnaires")
    records = holder.get("documents") if isinstance(holder, Mapping) else []
    result: dict[str, int] = {}
    for record in records or []:
        if not isinstance(record, Mapping):
            raise RunError("The questionnaire manifest is malformed.")
        document_id = record.get("id")
        pages = record.get("pages")
        if (not isinstance(document_id, str) or not document_id
                or isinstance(pages, bool) or not isinstance(pages, int)
                or pages < 1 or document_id in result):
            raise RunError("The questionnaire manifest is malformed.")
        result[document_id] = pages
    # A listed file that is not a PDF counts as one page (its citation page).
    files = holder.get("files") if isinstance(holder, Mapping) else None
    for record in files or []:
        document_id = record.get("id") if isinstance(record, Mapping) else None
        if not isinstance(document_id, str) or not document_id \
                or document_id in result:
            raise RunError("The questionnaire manifest is malformed.")
        result[document_id] = 1
    return result


def _column_types(shared: Mapping[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    columns = shared.get("columns")
    if not isinstance(columns, list):
        raise RunError("The shared payload has no column inventory.")
    for record in columns:
        if not isinstance(record, Mapping):
            raise RunError("The shared column inventory is malformed.")
        name = record.get("variable")
        storage = record.get("storage_type")
        if not isinstance(name, str) or not name or not isinstance(storage, str):
            raise RunError("The shared column inventory is malformed.")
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
        raise RunError("The shared payload has no column inventory.")
    for record in columns:
        if not isinstance(record, Mapping):
            raise RunError("The shared column inventory is malformed.")
        name = record.get("variable")
        if not isinstance(name, str) or not name:
            raise RunError("The shared column inventory is malformed.")
        found = record.get("display_format")
        result[name] = found if isinstance(found, str) else ""
    return result


def _load_columns(payload: payload_builder.PayloadBuild) -> dict[str, Any]:
    """Read the confirmed assembly once and expose non-copying column views."""
    dataset = payload.dataset_path
    expected_stat = payload.dataset_stat
    if dataset is None or expected_stat is None:
        raise RunError(
            "The payload did not retain its confirmed dataset identity."
        )
    dataset_record = payload.input_revision.get("assembled_dataset")
    if not isinstance(dataset_record, Mapping):
        raise RunError(
            "The payload did not retain its confirmed dataset fingerprint."
        )
    expected_bytes = dataset_record.get("size")
    expected_sha256 = dataset_record.get("sha256")
    if (isinstance(expected_bytes, bool)
            or not isinstance(expected_bytes, int)
            or expected_bytes < 0
            or not isinstance(expected_sha256, str)
            or not _SHA256.fullmatch(expected_sha256)):
        raise RunError(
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
            raise RunError(changed_message) from None
        except OSError as error:
            raise RunError(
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
                raise RunError(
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
        if isinstance(error, RunError):
            raise
        raise RunError(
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
        raise RunError(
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
        raise RunError(str(error)) from None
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
        raise RunError(str(error)) from None
    except Exception as error:
        raise RunError(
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
    approved_dependencies: Mapping[str, Mapping[str, Any]] | None = None,
    allowed_batch_variables: Sequence[str] | set[str] | frozenset[str] | None = None,
    deferred_dependencies: Sequence[str] | set[str] | frozenset[str] | None = None,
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
    dependencies = (shared.get("approved_dependencies")
                    if approved_dependencies is None
                    else approved_dependencies)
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
        raise RunError(
            f"The trusted {_label(variable)} runtime inputs are incomplete.")
    result = {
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
    if allowed_batch_variables is not None:
        result["allowed_batch_variables"] = tuple(allowed_batch_variables)
    if deferred_dependencies is not None:
        result["deferred_dependencies"] = tuple(deferred_dependencies)
    return result


def _batch_dependency_context(shared: Mapping[str, Any]) -> dict[str, tuple[str, ...]]:
    """Return the trusted same-batch acceptance context of a Tier 1 payload.

    The names come from the hash-checked shared payload, never from a model
    proposal. Variables without an approval when that payload was built are
    the only variables whose saved proposal may carry a ``DRAFT`` pin.

    CHANGED (2026-10-26, cards at the end): the payload of another agent
    gives its ``deferred_dependencies`` (the whole run): the variables of
    the earlier agents with no decision when the payload was built. A
    proposal may name them with a ``DRAFT`` pin. A
    payload with no such field gives {} as before. Owner, 2026-10-26: "all
    the proposals, all the variable cards would just happen in the end".
    """
    if shared.get("section") != "TIER1":
        return _deferred_context(shared)
    assigned = shared.get("assigned_variables")
    approved = shared.get("approved_dependencies")
    if not isinstance(assigned, list) or not assigned \
            or not all(isinstance(name, str) and name for name in assigned) \
            or len(set(assigned)) != len(assigned) \
            or not isinstance(approved, Mapping):
        raise RunError("The trusted Tier 1 dependency context is incomplete.")
    return {
        "allowed_batch_variables": tuple(assigned),
        "deferred_dependencies": tuple(
            name for name in assigned if name not in approved),
    }


def _deferred_context(shared: Mapping[str, Any]) -> dict[str, tuple[str, ...]]:
    """The trusted acceptance context of the deferred dependencies of an
    agent payload, or {} when it has none (Added 2026-10-26, cards at the
    end). Each name must be a variable of an agent before the agent of the
    payload, with no approval and no task in the payload."""
    if "deferred_dependencies" not in shared:
        return {}
    import schema_catalog  # noqa: PLC0415

    names = shared.get("deferred_dependencies")
    assigned = shared.get("assigned_variables")
    approved = shared.get("approved_dependencies")
    codes = [agent.code for agent in schema_catalog.AGENTS]
    section = shared.get("section")
    earlier = {name for agent in schema_catalog.AGENTS[:codes.index(section)]
               for name in agent.variables} if section in codes else set()
    if not isinstance(names, list) or not names \
            or not all(isinstance(name, str) and name in earlier for name in names) \
            or len(set(names)) != len(names) \
            or not isinstance(assigned, list) or not isinstance(approved, Mapping) \
            or any(name in assigned or name in approved for name in names):
        raise RunError("The trusted deferred dependency context is incomplete.")
    return {
        "allowed_batch_variables": (*names, *assigned),
        "deferred_dependencies": tuple(names),
    }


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
        raise RunError(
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
        raise RunError(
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
        raise RunError(
            f"The {_label(variable)} acceptance receipt does not match the "
            "saved proposal."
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
) -> proposal_review.ReviewDecision:
    """Run the free local stages and open the matching human review.

    CHANGED (2026-10-07, later list): the parameter ``revise`` is gone. It
    started the one automatic revision of the old lstatus pilot, and no
    caller passed it after option B (899e49d).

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
    return review_attempt(attempt, screen=screen)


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
        # CHANGED (2026-11-14, sections in parallel): the screen of an agent
        # in a parallel run (``parallel``) gets the plain form, one line for
        # each step with the name of the agent, because more than one agent
        # draws on it.
        self.plain = bool(getattr(screen, "parallel", False))
        self.log = self.plain or (not screen.styled and screen.stamp)
        self.active = False
        # CHANGED (2026-10-03, hotfix): the request in flight and the time
        # it started, or None. Owner, 2026-10-03: "its been checking the
        # find result for 10 minutes now.. whsts goin gon".
        self.waiting: tuple[int, float] | None = None
        # CHANGED (2026-10-08, s-start-speed): the start step of a session
        # and the time it started, or None. Owner report, 2026-10-08: "5
        # minutes later, it just showed EDU educat 7 talk wwaiting for the
        # gateway, request 1". The start steps end at request 1.
        self.phase: tuple[str, float] | None = None
        # CHANGED (2026-10-06, Escape stops one variable): True while the
        # person answers the stop question of a fill (hold). The fill goes
        # on in its worker thread: its replies still count, and the line
        # shows again at release. The lock keeps the worker and the main
        # thread from drawing at the same time.
        self.held = False
        self._lock = threading.RLock()

    def hold(self) -> None:
        """Take the line away for a question while the work goes on. The
        counts go on; release() shows the line again. Added (2026-10-06,
        Escape stops one variable)."""
        with self._lock:
            if self.block is not None:
                self.block.finish(None)
            self.block = self.screen.block = None
            self.held = True

    def release(self) -> None:
        """Show the line again after hold(). Added (2026-10-06, Escape
        stops one variable)."""
        with self._lock:
            self.held = False
            if self.active:
                self.tell()

    def step(self, name: str, action: str) -> None:
        if not self.active:
            # A new stretch of work after a review counts from zero.
            self.started = time.monotonic()
            self.tokens = self.cached = self.requests = 0
            self.waiting = None
            self.active = True
        self.step_name = name
        self.checked = self.checked or name == "checking"
        # CHANGED (2026-10-08, s-start-speed): a new step ends the start
        # steps of the step before.
        self.phase = None
        self.tell(action=action)

    def _now(self) -> float:
        """The clock of the start steps and of the wait line. A test
        replaces it. Added (2026-10-08, s-start-speed)."""
        return time.monotonic()

    def tell(self, *, action: str | None = None, tokens: int | None = None,
             cached: int | None = None, waiting: int | None = None,
             phase: str | None = None, notice: str | None = None,
             notice_style: str | None = None, notice_indent: int = 2) -> None:
        """The current action, or the tokens of one model reply.

        CHANGED (2026-10-08, s-start-speed): ``phase`` names a start step of
        a session (section_session.SIGNING_IN, for example). The action part
        then says "<step> (N s)", with the whole seconds of the step, and
        the styled line updates them each second. An action that comes
        before request 1 is a start step too. The start steps end when
        request 1 goes to the gateway, when a reply comes, and at the next
        step(). An empty ``phase`` ends them. A told step with the name of
        the current one keeps its seconds. ``notice`` prints one plain line
        above the live line (the slow sign-in line), unless the line is held
        for a question.

        CHANGED (2026-09-29, prompt cache): ``cached`` is the cached input
        tokens of the reply. The line shows them when the sum is above zero.

        CHANGED (2026-10-03, hotfix): ``waiting`` is the number of the
        request that went to the gateway, or 0 when its answer or its error
        came back. While a request is in flight, the action part says
        "waiting for the gateway, request N, m:ss", and the timer of the
        styled line updates the time each second. The plain line prints it
        once, with no time.

        CHANGED (2026-10-27, the card agent): ``notice_style`` "dim" paints
        the notice dim, and ``notice_indent`` gives its indent, so a status
        line of the card talk comes under the label "agent" with 4 spaces.
        The defaults keep the plain notice of before.
        """
        with self._lock:
            self._tell(action=action, tokens=tokens, cached=cached,
                       waiting=waiting, phase=phase, notice=notice,
                       notice_style=notice_style, notice_indent=notice_indent)

    def _tell(self, *, action: str | None, tokens: int | None,
              cached: int | None, waiting: int | None,
              phase: str | None = None, notice: str | None = None,
              notice_style: str | None = None, notice_indent: int = 2) -> None:
        """The body of tell, under the lock. CHANGED (2026-10-06, Escape
        stops one variable): a held line counts and does not draw."""
        if tokens is not None:
            self.requests += 1
            self.tokens += max(int(tokens), 0)
            # CHANGED (2026-10-08, s-start-speed): a reply ends the start
            # steps.
            self.phase = None
        if cached is not None:
            self.cached += max(int(cached), 0)
        if action:
            self.action = proposal_review._terminal_text(action).strip()
            # CHANGED (2026-10-08, s-start-speed): an action before request
            # 1 is a start step, with its own seconds.
            if self.phase is not None:
                self._start_step(self.action)
        if phase is not None:
            self._start_step(proposal_review._terminal_text(phase).strip())
        if waiting is not None:
            self.waiting = ((int(waiting), self._now())
                            if int(waiting) > 0 else None)
            if int(waiting) > 0:
                # CHANGED (2026-10-08, s-start-speed): request 1 ends the
                # start steps; the wait line has its own clock.
                self.phase = None
        if self.held:
            return
        if notice:
            said = proposal_review._terminal_text(notice).strip()
            if notice_style == "dim":
                self.screen.dim(said, int(notice_indent))
            else:
                self.screen.line(said, int(notice_indent))
        if self.screen.styled and not self.plain:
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

    def _start_step(self, name: str) -> None:
        """Start the start step ``name``, or end the start steps when it is
        empty. The current step keeps its seconds. Added (2026-10-08,
        s-start-speed)."""
        if not name:
            self.phase = None
        elif self.phase is None or self.phase[0] != name:
            self.phase = (name, self._now())

    def _action_text(self, clock: bool = True) -> str:
        """The action, or the wait line of a request in flight.

        CHANGED (2026-10-08, s-start-speed): a start step shows "<step> (N
        s)", and the plain line (``clock`` False) shows its name only."""
        if self.waiting is None:
            if self.phase is not None:
                name, since = self.phase
                if not clock:
                    return name
                seconds = int(max(self._now() - since, 0.0))
                return f"{name} ({seconds:,} s)"
            return self.action
        number, since = self.waiting
        words = f"{WAITING_GATEWAY}, request {number}"
        if not clock:
            return words
        return f"{words}, {progress.task_clock(self._now() - since)}"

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
        with self._lock:
            if self.block is not None:
                self.block.finish(None)
            self.block = self.screen.block = None
            self.active = False
            self.printed = None
            self.waiting = None
            # CHANGED (2026-10-08, s-start-speed): a closed line has no
            # start step.
            self.phase = None
            # CHANGED (2026-10-06, Escape stops one variable): a closed line
            # is not held.
            self.held = False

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


class _ColumnLoader:
    """Read the confirmed assembly once, when the first cross-tab asks.

    CHANGED (2026-10-07, calculation tool): the loader is an object that
    also carries ``payload``. A fill session and the card conversation
    build run_calculation on the same confirmed dataset from it
    (section_session.calculator_for). A call reads the columns as before.
    """

    def __init__(self, payload: payload_builder.PayloadBuild) -> None:
        self.payload = payload
        self._held: dict[str, dict[str, Any]] = {}

    def __call__(self) -> dict[str, Any]:
        if "columns" not in self._held:
            self._held["columns"] = _load_columns(self.payload)
        return self._held["columns"]


def _column_loader(payload: payload_builder.PayloadBuild) -> Callable[[], dict[str, Any]]:
    """Read the confirmed assembly once, when the first cross-tab asks."""
    return _ColumnLoader(payload)
