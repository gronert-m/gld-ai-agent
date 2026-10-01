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
lstatus uses the revision of the LAB payload, and the decision of every
other variable uses the revision of its agent's own payload. The task
check compares the task names in order, and the LAB check needs lstatus.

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


def cause_text(cause: str | None, detail: str | None = None) -> str:
    """The CAUSES text, then " (<detail>)" when a detail exists. An
    unknown cause is "other"."""
    text = CAUSES.get(str(cause), CAUSES["other"]) if cause else CAUSES["other"]
    return f"{text} ({detail})" if detail else text


def _agent(code: str) -> schema_catalog.Agent:
    for agent in schema_catalog.AGENTS:
        if agent.code == code:
            return agent
    raise ValueError(f"The agent {code} is not in the agent table.")


def payload_variables(code: str) -> tuple[str, ...]:
    """The variables of the payload of one agent: its variables in card
    order, without its route variable (the rule of
    section_run.payload_variables)."""
    agent = _agent(str(code).upper())
    return tuple(name for name in agent.variables if name != agent.route)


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
    """What one agent reuses for free. ``payloads`` holds its own payload
    and, for the agent with a route (LS), the LAB payload. ``decided``
    names the variables decided under a current payload. ``stale_decided``
    counts the decided variables of a stale payload, which the rebuild
    does not reuse (decision D10)."""

    code: str
    payloads: tuple[PayloadState, ...]
    decided: tuple[str, ...] = ()
    saved_find: bool = False
    stale_decided: int = 0
    stale_variables: tuple[str, ...] = field(default=())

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


def decided(survey: Path | str, variable: str, revision: str | None) -> str | None:
    """"approve" or "skip" when the current attempt of the variable holds
    that decision under ``revision``, else None.

    The checks are those of lstatus_pilot._current_attempt and of the
    decision rule of section_run: the pointer names the variable and the
    revision, the attempt id is one safe segment, the task is unchanged,
    and the attempt is approved with nothing left to do, or skipped. Any
    read error means not decided."""
    if not revision:
        return None
    try:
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
        state = proposal_review.inspect_attempt(attempt)
    except Exception:  # noqa: BLE001 - a read error means not decided
        return None
    if state.decision == "approve" and state.next_action == "complete":
        return "approve"
    if state.decision == "skip":
        return "skip"
    return None


def find_path(work: Path, section: str, revision: str) -> Path:
    """The saved find of one section and payload revision."""
    return work / SECTIONS_FOLDER / section / FIND_FOLDER / f"{revision}.json"


def extract_path(work: Path, revision: str) -> Path:
    """The saved lstatus extract of one LAB payload revision."""
    return (work / "variables" / EXTRACT_VARIABLE / EXTRACT_FOLDER
            / f"{revision}.json")


def _agent_resume(survey: Path, agent: schema_catalog.Agent, *,
                  confirmation: Any, confirmation_error: bool) -> AgentResume:
    own = payload_status(survey, agent.code, confirmation=confirmation,
                         variables=payload_variables(agent.code),
                         confirmation_error=confirmation_error)
    states = [own]
    route: PayloadState | None = None
    if agent.route is not None:
        route = payload_status(survey, payload_builder.POINTER_SECTION,
                               confirmation=confirmation, needs=agent.route,
                               confirmation_error=confirmation_error)
        states.append(route)
    held: list[str] = []
    stale_count = 0
    stale_names: list[str] = []
    for variable in agent.variables:
        holder = route if variable == agent.route and route is not None else own
        if holder.state == "current":
            if decided(survey, variable, holder.revision):
                held.append(variable)
        elif holder.state == "stale":
            stale_names.append(variable)
            if decided(survey, variable, holder.revision):
                stale_count += 1
    saved_find = False
    try:
        work = _work(survey)
        if own.state == "current" and own.revision:
            saved_find = find_path(work, agent.code, own.revision).is_file()
        if route is not None and route.state == "current" and route.revision:
            saved_find = saved_find or extract_path(work, route.revision).is_file()
    except Exception:  # noqa: BLE001 - no Work folder means no saved find
        saved_find = False
    return AgentResume(agent.code, tuple(states), tuple(held), saved_find,
                       stale_count, tuple(stale_names))


def scan(survey: Path | str, *, confirmation: Any = None,
         codes: Iterable[str] = schema_catalog.AGENT_CODES) -> ResumeScan:
    """Read the saved run of the agents of ``codes``, in run order.

    Without a confirmation, the scan reads the confirmed dataset once
    (plan_choices.confirmed_dataset_confirmation). A dataset that cannot
    be confirmed makes every saved pointer stale with the cause
    "assembly". It never builds a payload and never writes a file."""
    survey = Path(survey).resolve()
    wanted = {str(code).upper() for code in codes}
    confirmation_error = False
    if confirmation is None:
        try:
            confirmation = plan_choices.confirmed_dataset_confirmation(survey)
        except plan_choices.DatasetError:
            confirmation_error = True
    agents: list[AgentResume] = []
    left_off: str | None = None
    for agent in schema_catalog.AGENTS:
        if agent.code not in wanted:
            continue
        found = _agent_resume(survey, agent, confirmation=confirmation,
                              confirmation_error=confirmation_error)
        agents.append(found)
        if left_off is None:
            for variable in agent.variables:
                if variable not in found.decided:
                    left_off = variable
                    break
    return ResumeScan(tuple(agents), left_off, left_off is None and bool(agents))


__all__ = [
    "AgentResume",
    "CAUSES",
    "PayloadState",
    "REBUILD_MIDRUN",
    "ResumeScan",
    "VARIABLES_CHANGED",
    "cause_text",
    "decided",
    "payload_status",
    "payload_variables",
    "pointer_exists",
    "scan",
]
