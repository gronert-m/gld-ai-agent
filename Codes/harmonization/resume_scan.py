"""What a saved run can reuse, and why a saved payload no longer loads.

Added (2026-10-01, B4a items 1 and 3). The plan page of the whole run and
the start check (run_start.py) read the saved run with ``scan``. The scan
loads each saved payload pointer once and reads the decision of each
variable. It never builds a payload, writes no file and makes no request.

Item 1, the resume prompt. Owner, 2026-10-01: "The idea is that after
harmonization, there should be a check if previous runs have been done to
see where it is left off... then it should ask: continue where you left
off at [variable]. If no previous run, no need to mention anything..."
``ResumeScan.left_off`` is the first agent variable, in run order and card
order, with no decision that the run can reuse.

Item 3, no silent rebuild. Owner (the investigation fix 3, approved with
"yes approve"): "when a saved payload no longer loads (a code update, a new
file in Doc/Questionnaires, a new prep run), the run names the agent and
the cause before any paid find". A stale payload keeps the cause of its
load error (payload_builder.PayloadBuildError.cause), and CAUSES gives
its text.

The scan decides as the run decides (section_run.py). The decision of
every variable uses the revision of its agent's own payload. The task check
compares the task names in order.

CHANGED (2026-10-05, option B): lstatus is a task of the LS payload, so the
LAB payload of lstatus is no longer scanned. A decision of lstatus that the
LAB payload of before holds counts as a decided card that the rebuild of LS
does not reuse (_legacy_lstatus). The saved find of LS is its find file or
the questionnaire extract of the LS payload.

CHANGED (2026-10-05, check round 1): with no LS payload, any lstatus
attempt under the LAB payload of before makes LS stale (_legacy_attempt),
so the rebuild question comes before the LS fill replaces it. The brief:
"A saved lstatus approval, attempt, extract or find from before this build
must replay, or get the rebuild question".

CHANGED (2026-10-03, retry question): ``failed_finds`` names each agent
whose current find_failed cards wait for a decision and whose find has no
saved file for the current payload revision (for LS: no saved find and no
saved extract of the current LS payload). The start check (run_start.confirm_retry) asks
whether to run those finds again, and --plan-only lists them. Owner,
2026-10-03, to the question "should a run ask 'The DEM find failed. Run it
again? (billable)' at the start?": "yes".

This module imports payload_builder, plan_choices, proposal_review and
schema_catalog only. It imports no model module, so the plan page can use
it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Iterable, Sequence

import payload_builder
import plan_choices
import proposal_review
import schema_catalog

# The text of each cause of a stale payload (B4a item 3).
CAUSES = {
    "code": "a code update changed its GLD contracts or variables",
    "format": "a code update changed the payload format",
    "questionnaires": "the files in Doc/Questionnaires changed",
    "assembly": ("the assembled dataset changed (a new prep run or a moved "
                 "survey folder)"),
    "labels": "the reviewed labels changed",
    "prep": "the period keys of harmonization-prep changed",
    "other": "a saved payload file does not pass its checks",
}
# The detail of a payload whose tasks differ from the agent table.
VARIABLES_CHANGED = "the variable list of the agent changed"
# The stop of the run when a saved payload stops loading after the start
# check, for an agent that the start question did not name (decision D8).
REBUILD_MIDRUN = ("The saved {code} payload stopped loading during the run: "
                  "{cause}. Nothing was rebuilt. Run the command again to "
                  "confirm the rebuild.")
# The folders of a saved find and of the saved lstatus extract. A drift test
# compares them with questionnaire_extract.find_path and extract_path, which
# this module cannot import (questionnaire_extract imports a model module).
SECTIONS_FOLDER = "sections"
FIND_FOLDER = "find"
EXTRACT_VARIABLE = "lstatus"
EXTRACT_FOLDER = "questionnaire-extracts"
_SAFE_ATTEMPT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
# CHANGED (2026-10-03, retry question): the origin of the card of a failed
# find, the start of its issue text (section_run.find_failed writes "The
# <agent> find gave no valid result: <reason>."), the reason of a card that
# holds none, and the lead line of the list.
FIND_FAILED = "find_failed"
FAILED_ISSUE = "The {code} find gave no valid result"
NO_REASON = "the find gave no valid result"
RETRY_LEAD_ONE = "The find of 1 agent failed, and no result was saved:"
RETRY_LEAD_MANY = "The finds of {count} agents failed, and no result was saved:"


def cause_text(cause: str | None, detail: str | None = None) -> str:
    """The CAUSES text, then " (<detail>)" when a detail exists. An
    unknown cause is "other"."""
    text = CAUSES.get(str(cause), CAUSES["other"]) if cause else CAUSES["other"]
    return f"{text} ({detail})" if detail else text


def _agent(code: str) -> schema_catalog.Agent:
    import run_selection

    return run_selection.agent_for(code)


def payload_variables(code: str) -> tuple[str, ...]:
    """The variables of the payload of one agent: its variables in card
    order (the rule of section_run.payload_variables).

    CHANGED (2026-10-05, option B): every variable of the agent. The route
    variable (lstatus) had its own payload."""
    return tuple(_agent(str(code).upper()).variables)


def _work(survey: Path) -> Path:
    return payload_builder._harmonization_output_root(survey)


def pointer_exists(survey: Path | str, section: str) -> bool:
    """Whether the current pointer file of one section exists. An error
    gives False."""
    try:
        path = (_work(Path(survey).resolve()) / payload_builder.PAYLOAD_FOLDER
                / payload_builder.current_name(section))
        return path.is_file()
    except Exception:  # noqa: BLE001 - no Work folder means no saved pointer
        return False


def _pointer_revision(survey: Path, section: str) -> str | None:
    """The revision that the saved pointer names, or None."""
    try:
        path = (_work(survey) / payload_builder.PAYLOAD_FOLDER
                / payload_builder.current_name(section))
        revision = json.loads(path.read_text(encoding="utf-8")).get("revision")
    except Exception:  # noqa: BLE001 - an unreadable pointer names no revision
        return None
    return revision if isinstance(revision, str) and _SHA256.fullmatch(revision) \
        else None


def _source_records(survey: Path | str, variables: Iterable[str]
                    ) -> dict[str, tuple[str, str]]:
    """Find each current attempt's owning mode and payload revision.

    The immutable attempt task supplies the section even when its payload is
    stale. Only known variable names and confined, hash-checked task pointers
    are read; an old attempt elsewhere in its folder is never selected.
    """
    survey = Path(survey).resolve()
    agents = (*schema_catalog.AGENTS, _agent("TIER1"))
    owners = {agent.code: set(agent.variables) for agent in agents}
    names = set(variables) & {name for members in owners.values() for name in members}
    found: dict[str, tuple[str, str]] = {}
    try:
        work = _work(survey)
    except (OSError, ValueError):
        return {}
    for variable in sorted(names):
        try:
            pointer_path = work / "variables" / variable / "current.json"
            payload_builder._assert_output_path(pointer_path, work)
            pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
            revision = pointer.get("payload_revision")
            attempt_id = pointer.get("attempt_id")
            if pointer.get("variable") != variable \
                    or not isinstance(revision, str) or not _SHA256.fullmatch(revision) \
                    or not isinstance(attempt_id, str) \
                    or not _SAFE_ATTEMPT.fullmatch(attempt_id) or ".." in attempt_id:
                continue
            expected = f"variables/{variable}/attempts/{attempt_id}"
            task_pointer = pointer.get("task")
            if pointer.get("attempt_ref") != expected \
                    or not isinstance(task_pointer, dict) \
                    or task_pointer.get("ref") != f"{expected}/task.json":
                continue
            task_path = work / expected / "task.json"
            payload_builder._assert_output_path(task_path, work)
            if task_pointer.get("sha256") != _sha256(task_path):
                continue
            task = json.loads(task_path.read_text(encoding="utf-8"))
            code = task.get("section")
            if code in owners and variable in owners[code] \
                    and task.get("variable") == variable \
                    and task.get("payload_revision") == revision:
                found[variable] = (code, revision)
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return found


def source_codes(survey: Path | str, variables: Iterable[str]) -> tuple[str, ...]:
    """Return current source modes in run order, including stale payloads."""
    found = {code for code, _revision in _source_records(survey, variables).values()}
    return tuple(code for code in (*schema_catalog.AGENT_CODES, "TIER1") if code in found)


@dataclass(frozen=True)
class PayloadState:
    """The state of one saved payload pointer: "none", "current" or
    "stale". A stale payload keeps its cause and detail."""

    section: str
    state: str
    cause: str | None = None
    detail: str | None = None
    revision: str | None = None
    payload: Any = None

    @property
    def text(self) -> str:
        """The cause text of a stale payload."""
        return cause_text(self.cause, self.detail)


def payload_status(survey: Path | str, section: str, *,
                   confirmation: Any = None,
                   variables: Sequence[str] | None = None,
                   needs: str | None = None,
                   confirmation_error: bool = False) -> PayloadState:
    """Load the saved pointer of one section once and say what the run
    will do with it. No pointer gives "none". A load error gives "stale"
    with the cause of the error. ``variables`` (an agent payload) must
    equal the task names in order; ``needs`` (LAB) must be a task name.
    ``confirmation_error`` makes a saved pointer stale with the cause
    "assembly" (the confirmed dataset cannot be read)."""
    survey = Path(survey).resolve()
    section = str(section).upper()
    if not pointer_exists(survey, section):
        return PayloadState(section, "none")
    revision = _pointer_revision(survey, section)
    if confirmation_error:
        return PayloadState(section, "stale", "assembly", None, revision)
    try:
        current = payload_builder.load_current_payload(
            survey, confirmation=confirmation, section=section)
    except payload_builder.PayloadBuildError as error:
        return PayloadState(section, "stale", getattr(error, "cause", None) or "other",
                            getattr(error, "detail", None), revision)
    except Exception:  # noqa: BLE001 - any other load error is "other"
        return PayloadState(section, "stale", "other", None, revision)
    if variables is not None and tuple(current.task_paths) != tuple(variables):
        return PayloadState(section, "stale", "code", VARIABLES_CHANGED,
                            current.revision)
    if needs is not None and needs not in current.task_paths:
        return PayloadState(section, "stale", "code", VARIABLES_CHANGED,
                            current.revision)
    return PayloadState(section, "current", None, None, current.revision, current)


@dataclass(frozen=True)
class AgentResume:
    """What one agent reuses for free. ``payloads`` holds its own payload.
    ``decided`` names the variables decided under a current payload.
    ``stale_decided`` counts the decided variables of a stale payload, which
    the rebuild does not reuse (decision D10).
    ``selected_variables`` narrows card counts and failed-find retries when
    a section supplies only a few prerequisite variables.

    CHANGED (2026-10-05, option B): ``payloads`` held the LAB payload too,
    for the agent with a route (LS).

    CHANGED (2026-10-26, cards at the end): ``filled`` names the variables
    with no decision whose card needs no fill on a resume (filled), so the
    maximum of a resume after the fills of the whole run counts no fill for
    them."""

    code: str
    payloads: tuple[PayloadState, ...]
    decided: tuple[str, ...] = ()
    saved_find: bool = False
    stale_decided: int = 0
    stale_variables: tuple[str, ...] = field(default=())
    selected_variables: tuple[str, ...] | None = None
    filled: tuple[str, ...] = ()

    @property
    def stale(self) -> bool:
        return any(item.state == "stale" for item in self.payloads)

    @property
    def saved(self) -> bool:
        return any(item.state != "none" for item in self.payloads)

    @property
    def wholly_stale(self) -> bool:
        """Every saved payload of the agent is stale."""
        held = [item for item in self.payloads if item.state != "none"]
        return bool(held) and all(item.state == "stale" for item in held)

    def first_stale(self) -> PayloadState | None:
        for item in self.payloads:
            if item.state == "stale":
                return item
        return None


@dataclass(frozen=True)
class ResumeScan:
    """The saved run: one AgentResume per scanned agent, the variable
    where the run left off (None when every variable is decided)."""

    agents: tuple[AgentResume, ...]
    left_off: str | None
    all_decided: bool

    def stale_agents(self) -> tuple[AgentResume, ...]:
        return tuple(item for item in self.agents if item.stale)

    def agent(self, code: str) -> AgentResume | None:
        for item in self.agents:
            if item.code == str(code).upper():
                return item
        return None


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _current_attempt(survey: Path | str, variable: str,
                     revision: str) -> Path | None:
    """The attempt folder that the pointer of the variable names under
    ``revision``, or None. The checks are those of
    run_common._current_attempt: the pointer names the variable and the
    revision, the attempt id is one safe segment, and the task is
    unchanged. A read error goes up to the caller.

    CHANGED (2026-10-03, retry question): the checks moved here from
    ``decided`` with no change, so failed_finds reads the same attempt."""
    work = _work(Path(survey).resolve())
    pointer_path = work / "variables" / variable / "current.json"
    if not pointer_path.is_file():
        return None
    pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
    if pointer.get("variable") != variable \
            or pointer.get("payload_revision") != revision:
        return None
    attempt_id = pointer.get("attempt_id")
    expected_ref = f"variables/{variable}/attempts/{attempt_id}"
    if (not isinstance(attempt_id, str) or not _SAFE_ATTEMPT.fullmatch(attempt_id)
            or ".." in attempt_id or pointer.get("attempt_ref") != expected_ref):
        return None
    attempt = work / expected_ref
    task = pointer.get("task")
    task_path = attempt / "task.json"
    if not attempt.is_dir() or not isinstance(task, dict) \
            or not task_path.is_file() or task.get("sha256") != _sha256(task_path):
        return None
    return attempt


def decided(survey: Path | str, variable: str, revision: str | None) -> str | None:
    """"approve" or "skip" when the current attempt of the variable holds
    that decision under ``revision``, else None.

    The checks are those of run_common._current_attempt (_current_attempt)
    and of the decision rule of section_run: the attempt is approved with
    nothing left to do, or skipped. Any read error means not decided.

    CHANGED (2026-10-06, Escape stops one variable): the card of a variable
    that the person stopped during the fill, with no decision, is "skip": a
    rerun treats it as a skipped card (proposal_review.stopped_by_person).

    CHANGED (2026-10-26, set to missing): "missing" for a card that the
    person set to missing ([m])."""
    if not revision:
        return None
    try:
        attempt = _current_attempt(survey, variable, revision)
        if attempt is None:
            return None
        state = proposal_review.inspect_attempt(attempt)
    except Exception:  # noqa: BLE001 - a read error means not decided
        return None
    if state.decision == "approve" and state.next_action == "complete":
        return "approve"
    # CHANGED (2026-10-26, set to missing): a card that the person set to
    # missing is decided, as an approved card is.
    if state.decision == "missing" and state.next_action == "complete":
        return "missing"
    if state.decision == "skip":
        return "skip"
    if state.decision is None and proposal_review.stopped_by_person(attempt):
        return "skip"
    return None


def filled(survey: Path | str, variable: str, revision: str | None) -> bool:
    """True when the card of a variable with no decision needs no fill on a
    resume: code makes the variable at its card (a version or hsize), or its
    current attempt under ``revision`` is past the proposal stage and is no
    failed-find card, which can get its fill again. Any read error means
    not filled, so the maximum counts the fill. Added (2026-10-26, cards at
    the end)."""
    if variable in schema_catalog.CODE_DERIVED or variable in schema_catalog.CODE_COUNTED:
        return True
    if not revision:
        return False
    try:
        attempt = _current_attempt(survey, variable, revision)
        if attempt is None:
            return False
        state = proposal_review.inspect_attempt(attempt)
        task = json.loads((attempt / "task.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - a read error means not filled
        return False
    return state.next_action != "proposal" and isinstance(task, dict) \
        and task.get("origin") != "find_failed"


def find_path(work: Path, section: str, revision: str) -> Path:
    """The saved find of one section and payload revision."""
    return work / SECTIONS_FOLDER / section / FIND_FOLDER / f"{revision}.json"


def extract_path(work: Path, revision: str) -> Path:
    """The saved lstatus extract of one payload revision (the LS payload;
    before option B, the LAB payload)."""
    return (work / "variables" / EXTRACT_VARIABLE / EXTRACT_FOLDER
            / f"{revision}.json")


@dataclass(frozen=True)
class FailedFind:
    """One agent of the retry question (Added 2026-10-03, retry question):
    its code, the reason that its first find_failed card holds, and the
    variables whose current card is find_failed with no decision.

    CHANGED (2026-10-05, option B): ``read`` is True when the find of the
    agent is a questionnaire read (LS with a document). LS with no document
    makes a model find, as every other agent does."""

    code: str
    reason: str
    variables: tuple[str, ...]
    read: bool = False

    @property
    def line(self) -> str:
        """The line of the agent, for example "DEM: the agent sent no
        submission in 1 request"."""
        return f"{self.code}: {self.reason}"


def card_reason(issue: Any, code: str) -> str:
    """The reason in the issue text of a find_failed card, with no end
    period. An issue with no reason (a card written before the hotfix of
    2026-10-03) gives NO_REASON."""
    text = " ".join(str(issue or "").split())
    head = FAILED_ISSUE.format(code=code) + ": "
    if not text.startswith(head):
        return NO_REASON
    reason = text[len(head):]
    if reason.endswith("."):
        reason = reason[:-1]
    return reason.strip() or NO_REASON


def _failed_card(survey: Path, variable: str, revision: str,
                 code: str) -> str | None:
    """The reason of the current card of the variable when it is a
    find_failed card with no decision, else None.

    The rule is the rule of the pre-pass of section_run.run_agent: the
    origin is find_failed, the card has no decision, and its next step is
    not a new proposal. Any read error of the card gives None. A card
    whose reason cannot be read gives NO_REASON."""
    try:
        attempt = _current_attempt(survey, variable, revision)
        if attempt is None:
            return None
        task = json.loads((attempt / "task.json").read_text(encoding="utf-8"))
        if not isinstance(task, dict) or task.get("origin") != FIND_FAILED:
            return None
        state = proposal_review.inspect_attempt(attempt)
        if state.decision is not None or state.next_action == "proposal":
            return None
    except Exception:  # noqa: BLE001 - a read error means no card to list
        return None
    try:
        proposal = json.loads((attempt / "proposal.json").read_text(encoding="utf-8"))
        issue = proposal["limitations"][0]["issue"]
    except Exception:  # noqa: BLE001 - the card is listed with no reason
        issue = None
    return card_reason(issue, code)


def _route_documents(survey: Path, payload: Any) -> bool:
    """True when the document list of the LS payload holds a document: a
    file of Doc/Questionnaires, a file of Doc/Technical or a DDI codebook
    (Added 2026-10-04, lstatus fix A2, F12; CHANGED 2026-10-05, option B:
    the LS payload, which holds lstatus; it was the LAB payload). It is the
    rule of
    questionnaire_extract.has_documents, which this module cannot import.
    document_access makes no model call, so the plan page can still use
    this module. A payload that does not load raises.

    CHANGED (2026-10-07, cost): True only when the list holds a document
    that is not a codebook by its name (route_chain.needs_read), the rule of
    questionnaire_extract.read_or_load. A list of codebooks only gets no
    read, so its find is a model find. route_chain makes no model call.

    CHANGED (2026-10-08, doc hash once, round 1): the document set saves
    no document hashes (save_hashes False), so the scan writes no file.
    The plan page runs the scan before the yes."""
    import document_access  # noqa: PLC0415 - no model module
    import route_chain  # noqa: PLC0415 - no model module

    shared, _tasks = payload_builder.load_verified_payload_records(
        payload, ("lstatus",))
    manifest = document_access.document_set(survey, shared,
                                            save_hashes=False).manifest
    return route_chain.needs_read(manifest)


def _extract_has_questions(path: Path) -> bool:
    """True when the saved extract holds a question with an id, the rule of
    section_run.run_agent (has_questions) for a find built from the extract.
    The saved record holds the extract under "extract"
    (questionnaire_extract.saved_extract). A file that does not read as such
    a record counts as holding questions, so the run meets it and stops on
    it (SavedExtractError), as before.

    Added (2026-10-07, the later list, item f)."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    extract = record.get("extract") if isinstance(record, dict) else None
    if not isinstance(extract, dict):
        return True
    return any(isinstance(item, dict) and item.get("id")
               for item in extract.get("questions") or [])


def failed_finds(survey: Path | str, found: ResumeScan) -> tuple[FailedFind, ...]:
    """The agents of the retry question, in run order (Added 2026-10-03,
    retry question).

    An agent is listed when its own payload is current, at least one of
    its variables has a current find_failed card with no decision, and its
    find has no saved file for the current payload revision. For the agent
    of the extract find (LS), the saved file is its find file or the
    extract of the current LS payload. A saved find or extract is left to
    the refill of the pre-pass, which needs no question. A stale own payload
    is left to the rebuild question. The list reads files only. Any error
    of the saved-file check leaves the agent out, so no question comes.

    CHANGED (2026-10-05, option B): LS with no document is listed too, with
    ``read`` False: its find is a model find from the column index, which
    can run. Before, LS with no document was never listed, because its read
    could not run.

    CHANGED (2026-10-07, the later list, item f): for LS, a saved extract
    counts only when it holds a question (_extract_has_questions). An
    extract with no question gives the model find, and when that find
    fails, LS is listed with ``read`` False."""
    survey = Path(survey).resolve()
    try:
        work = _work(survey)
    except Exception:  # noqa: BLE001 - no Work folder means no card
        return ()
    listed: list[FailedFind] = []
    for resumed in found.agents:
        own = resumed.payloads[0] if resumed.payloads else None
        if own is None or own.state != "current" or not own.revision:
            continue
        agent = _agent(resumed.code)
        # CHANGED (2026-10-07, the later list, item f): a saved extract with
        # no question does not count as saved. The run builds no LS find
        # from it: its find is the model find, which can fail. Before, such
        # an extract left LS out of the list, and its cards had no retry.
        empty_extract = False
        try:
            saved = find_path(work, agent.code, own.revision).is_file()
            if agent.extract_find and not saved:
                path = extract_path(work, own.revision)
                if path.is_file():
                    empty_extract = not _extract_has_questions(path)
                    saved = not empty_extract
        except Exception:  # noqa: BLE001 - an unknown state asks nothing
            continue
        if saved:
            continue
        names: list[str] = []
        reasons: list[str] = []
        for variable in (resumed.selected_variables if resumed.selected_variables is not None
                         else agent.variables):
            reason = _failed_card(survey, variable, own.revision, agent.code)
            if reason is not None:
                names.append(variable)
                reasons.append(reason)
        if not names:
            continue
        read = False
        if agent.extract_find and not empty_extract:
            # CHANGED (2026-10-05, option B): with a document, the find of LS
            # is the questionnaire read; with none, a model find. An error of
            # the check asks nothing.
            # CHANGED (2026-10-07, the later list, item f): with a saved
            # extract that holds no question, the read does not run again;
            # the retry is the model find, so ``read`` stays False.
            try:
                read = _route_documents(survey, own.payload)
            except Exception:  # noqa: BLE001 - an unknown state asks nothing
                continue
        listed.append(FailedFind(agent.code, reasons[0], tuple(names), read))
    return tuple(listed)


def retry_lead(failed: Sequence[FailedFind]) -> str:
    """The lead line of the list of failed finds."""
    if len(failed) == 1:
        return RETRY_LEAD_ONE
    return RETRY_LEAD_MANY.format(count=len(failed))


# CHANGED (2026-10-05, option B): the variable of the LAB payload of before.
LEGACY_VARIABLE = "lstatus"


def _legacy_revision(survey: Path, agent: schema_catalog.Agent) -> str | None:
    """The revision of the LAB payload of before for the agent of lstatus
    (LS), or None (Added 2026-10-05, check round 1)."""
    if not agent.extract_find or LEGACY_VARIABLE not in agent.variables:
        return None
    return _pointer_revision(survey, payload_builder.POINTER_SECTION)


def _legacy_lstatus(survey: Path, agent: schema_catalog.Agent) -> bool:
    """True when lstatus holds a decision under the LAB payload of before
    (Added 2026-10-05, option B). Before option B, lstatus had its own LAB
    payload (payloads/current.json). The LS rebuild does not reuse that
    decision, so the rebuild question counts it."""
    revision = _legacy_revision(survey, agent)
    return bool(revision and decided(survey, LEGACY_VARIABLE, revision))


def _legacy_attempt(survey: Path, agent: schema_catalog.Agent) -> bool:
    """True when lstatus has a current attempt under the LAB payload of
    before: an attempt with a decision, a proposal that waits for a
    decision, or a failed attempt (Added 2026-10-05, check round 1).

    The LS fill does not reuse that attempt. It buys a new lstatus
    proposal, so the rebuild question must come first. Before this fix, only
    a decided attempt counted, and a proposal that waited for a decision was
    replaced with no question. The checks are those of ``_current_attempt``.
    A read error counts as no attempt, as in ``decided``."""
    revision = _legacy_revision(survey, agent)
    if not revision:
        return False
    try:
        return _current_attempt(survey, LEGACY_VARIABLE, revision) is not None
    except Exception:  # noqa: BLE001 - a read error means no attempt
        return False


def _agent_resume(survey: Path, agent: schema_catalog.Agent, *,
                  confirmation: Any, confirmation_error: bool,
                  variables: set[str] | None = None) -> AgentResume:
    names = tuple(name for name in agent.variables
                  if variables is None or name in variables)
    own = payload_status(survey, agent.code, confirmation=confirmation,
                         variables=payload_variables(agent.code),
                         confirmation_error=confirmation_error)
    # CHANGED (2026-10-05, option B): one payload for every agent. The agent
    # with a route (LS) had the LAB payload of lstatus too.
    # An LS with no payload of its own and an lstatus decision under the LAB
    # payload of before (the labor-status command of before) counts as
    # stale, so the rebuild question says that the decision is not reused.
    # A yes builds the LS payload. The revision stays None: the decision
    # counts once, below.
    # CHANGED (2026-10-05, check round 1): any lstatus attempt under the LAB
    # payload makes LS stale (_legacy_attempt): a decision, a proposal that
    # waits for a decision, or a failed attempt. Only a decision counts as a
    # decided card. Before, a proposal with no decision gave no question, and
    # the LS fill replaced it with a new paid proposal.
    if LEGACY_VARIABLE in names and own.state == "none" and _legacy_attempt(survey, agent):
        own = PayloadState(agent.code, "stale", "code", VARIABLES_CHANGED)
    states = [own]
    held: list[str] = []
    done: list[str] = []
    stale_count = 0
    stale_names: list[str] = []
    sources = _source_records(survey, names)
    older_revisions: set[str] = set()
    for variable in names:
        source = sources.get(variable)
        if source is not None and source[0] == agent.code and source[1] != own.revision:
            stale_names.append(variable)
            if decided(survey, variable, source[1]):
                stale_count += 1
            if source[1] not in older_revisions:
                states.append(PayloadState(
                    agent.code, "stale", "code",
                    "current cards use an earlier payload revision", source[1]))
                older_revisions.add(source[1])
        elif own.state == "current":
            if decided(survey, variable, own.revision):
                held.append(variable)
            elif filled(survey, variable, own.revision):
                # CHANGED (2026-10-26, cards at the end): an open card
                # whose fill is saved.
                done.append(variable)
        elif own.state == "stale":
            stale_names.append(variable)
            if decided(survey, variable, own.revision):
                stale_count += 1
    if LEGACY_VARIABLE in names and own.state == "stale" and _legacy_lstatus(survey, agent):
        stale_count += 1
    saved_find = False
    try:
        work = _work(survey)
        if own.state == "current" and own.revision:
            saved_find = find_path(work, agent.code, own.revision).is_file()
            if agent.extract_find:
                saved_find = saved_find or extract_path(
                    work, own.revision).is_file()
    except Exception:  # noqa: BLE001 - no Work folder means no saved find
        saved_find = False
    return AgentResume(agent.code, tuple(states), tuple(held), saved_find,
                       stale_count, tuple(stale_names), names if variables is not None else None,
                       tuple(done))


# CHANGED (2026-10-27, check audit): the scan has the switch of the run that
# leaves an unreadable questionnaire PDF out of the manifest, so the scan and
# the run see the same documents.
@payload_builder.leaving_out_unreadable()
def scan(survey: Path | str, *, confirmation: Any = None,
         codes: Iterable[str] = schema_catalog.AGENT_CODES,
         variables: Iterable[str] | None = None) -> ResumeScan:
    """Read the saved run of the agents of ``codes``, in run order.

    ``variables`` narrows the inspected cards, while each agent's full
    payload still has to validate. Cards tied to an older payload revision
    are stale even if that agent already has a newer, current payload.

    Without a confirmation, the scan reads the confirmed dataset once
    (plan_choices.confirmed_dataset_confirmation). A dataset that cannot
    be confirmed makes every saved pointer stale with the cause
    "assembly". It never builds a payload and never writes a file."""
    survey = Path(survey).resolve()
    wanted = {str(code).upper() for code in codes}
    selected = set(variables) if variables is not None else None
    confirmation_error = False
    if confirmation is None:
        try:
            confirmation = plan_choices.confirmed_dataset_confirmation(survey)
        except plan_choices.DatasetError:
            confirmation_error = True
    agents: list[AgentResume] = []
    left_off: str | None = None
    for agent in (*schema_catalog.AGENTS, _agent("TIER1")):
        if agent.code not in wanted:
            continue
        found = _agent_resume(survey, agent, confirmation=confirmation,
                              confirmation_error=confirmation_error, variables=selected)
        agents.append(found)
        if left_off is None:
            for variable in agent.variables:
                if selected is not None and variable not in selected:
                    continue
                if variable not in found.decided:
                    left_off = variable
                    break
    return ResumeScan(tuple(agents), left_off, left_off is None and bool(agents))


__all__ = [
    "AgentResume",
    "CAUSES",
    "FailedFind",
    "NO_REASON",
    "PayloadState",
    "REBUILD_MIDRUN",
    "RETRY_LEAD_MANY",
    "RETRY_LEAD_ONE",
    "ResumeScan",
    "VARIABLES_CHANGED",
    "card_reason",
    "cause_text",
    "decided",
    "failed_finds",
    "payload_status",
    "payload_variables",
    "pointer_exists",
    "retry_lead",
    "scan",
    "source_codes",
]
