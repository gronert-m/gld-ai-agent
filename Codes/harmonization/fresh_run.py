"""Set the saved harmonization run aside and start from scratch.

Added (2026-10-02, the fresh run). Owner, 2026-10-02: "is there an option
to start harminization from scratch? like repeat the full process maybe add
somethign like harmoniztaion {file} --override". In prep, --force and
"override" already mean "skip the readiness gate", so the switch is
--fresh. His go-ahead: "yes --fresh would be good.. put that in the
pipeline".

Three things start a fresh run (harmonize.py):

* ``harmonization <survey> --fresh`` sets the whole saved run aside.
* ``harmonization <survey> --section <code> --fresh`` sets aside the saved
  work of that agent only.
* The answer "start fresh" at the resume prompt of the whole run.

Before anything moves, ``show`` prints what the move sets aside, per agent:
the approved cards, the saved finds, the saved fills and the lstatus
attempts. It also prints the most requests of a first run
(session_limits.max_requests). ``confirm`` asks for a typed yes. Any other
answer and the end of input move nothing. ``--plan-only`` shows the same
list and moves nothing.

``move`` moves the saved run into Work/harmonization/archive/<stamp>/, with
the same layout below it. For the whole run, the saved run is the folders
payloads, sections and variables. They hold the payloads and their current
pointers, the finds, the fills, the attempts, the approvals and the lstatus
extracts. The current pointers are the resume state. Nothing is deleted.
The request log, plan.json, the archive folder and the files of other
tools stay. To undo the move, move what is in the archive folder back to
the same place in Work/harmonization.

CHANGED (2026-10-03, compare): the whole run also moves benchmarks.json
(FRESH_FILES), so the fresh run asks the benchmark fetch question again.
Owner, 2026-10-03: "when i did the --fresh, the question of fetching the
bencharm rates and population was not asked". The list on the screen names
the file. ``--section <code> --fresh`` keeps benchmarks.json.

For one agent, the move takes its payload pointer and its payload
revisions (LS also takes the LAB payload of lstatus), its section folder of
finds, and the folders of its variables and of their automatic variables.
The approved cards of other agents stay. When one of them uses a result of
the agent, its result.json pins the result revision of that input. When the
agent gets new approvals with other results, the next run checks the card
again with the dependency rule of build B1 (decision D4): a card whose
result stays the same counts as stale, and any other card becomes
unresolved. ``SetAside.dependents`` names these cards, and the screen shows
them before the question.

CHANGED (2026-10-05, option B): lstatus is a task of the LS payload now,
and the run builds no LAB payload. A saved run of before can still hold the
LAB payload of lstatus, its extracts and the attempts of the lstatus
session, so ``--section LS --fresh`` still moves them (the agent with the
extract find, schema_catalog.Agent.extract_find), and the list still counts
the old "lstatus attempts" (LSTATUS_AGENT, the agent name of those attempts).

CHANGED (2026-10-20, held folder): a variable folder that a program holds
no longer stops the whole move. ``move`` asks Windows which programs hold
a file in it (file_retry.holders), names them, and asks for a typed yes to
try again. After any other answer, or a second failure, the folder stays in
place and only its reuse files move to the archive folder: its current
pointer, the decisions of its automatic cards and the lstatus extracts
(``_reuse_files``). The variable then starts from scratch, and one flag line
says so. A held reuse file, the payloads, the sections and benchmarks.json
still stop the move, and everything goes back. In the whole run a held
``variables`` folder moves child by child. Owner, 2026-10-19: "If that
error occurs can we just ignore it and just restart like not keep them as
archive", then "Yes" to the flow; 2026-10-20: "Yes do this".

This module imports no model module and makes no model call and no network
call. Only ``move`` changes files, and it only moves them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
import textwrap
from typing import Any, Callable, Iterable

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import file_retry  # noqa: E402
import payload_builder  # noqa: E402
import plan_page  # noqa: E402
import progress  # noqa: E402
import proposal_review  # noqa: E402
import resume_scan  # noqa: E402
import schema_catalog  # noqa: E402
import session_limits  # noqa: E402
# CHANGED (2026-10-15, reply style): the fresh-run question takes the one
# yes rule of ui.is_yes (y, yes, yeah, sure, ok and the others). Owner,
# 2026-10-15: "make sure that yes, y, yeah, yup, etc. is recognized".
import ui  # noqa: E402 - Codes/readiness

# The folder of the archives, below Work/harmonization.
ARCHIVE_FOLDER = "archive"
VARIABLES_FOLDER = "variables"
# The folders of the saved run. The request log and plan.json are outside
# them, so they stay.
RUN_FOLDERS = (payload_builder.PAYLOAD_FOLDER, resume_scan.SECTIONS_FOLDER,
               VARIABLES_FOLDER)
# CHANGED (2026-10-03, compare): the files that a fresh run of the whole run
# also moves. benchmarks.json holds the benchmark rates, the population and
# the saved lookups; without it the fresh run asks the fetch question.
BENCHMARKS_FILE = "benchmarks.json"
FRESH_FILES = (BENCHMARKS_FILE,)
# The agent names in task.json. section_session imports a model module, so
# this module cannot import its constants. A drift test compares them.
# CHANGED (2026-10-05, option B): LSTATUS_AGENT is the agent name of the
# attempts of the lstatus session of before. No session writes it now.
FILL_AGENT = "section-fill"
LSTATUS_AGENT = "lstatus-specialist"
TALK_AGENT = proposal_review.CONVERSATION_AGENT
# The answer at the resume prompt.
ANSWER = "start fresh"
# CHANGED (2026-10-20, held folder): the current pointer of a variable and
# the folder of the records of its automatic cards. code_cards imports a
# model module, so this module copies the folder name. A drift test compares
# them.
POINTER_NAME = "current.json"
AUTOMATIC_FOLDER = "automatic"

RULE = "set aside for a fresh run"
LEAD = "A fresh run sets this saved work aside:"
LEAD_AGENT = "A fresh {code} run sets this saved work aside:"
NO_SAVED_WORK = "No saved work for {names}."
NOTHING_SAVED = "There is no saved run to set aside, so the run starts as a first run."
NOTHING_SAVED_AGENT = ("There is no saved {code} work to set aside, so {code} starts "
                       "as a first run.")
# CHANGED (2026-10-03, compare): the whole run moves benchmarks.json, so
# WHERE names only the request log; one agent keeps it (WHERE_AGENT).
WHERE = ("The move puts it in a new folder of the archive below. Nothing is "
         "deleted, and the request log stays.")
WHERE_AGENT = ("The move puts it in a new folder of the archive below. Nothing "
               "is deleted, and the request log and benchmarks.json stay.")
BENCHMARKS_LINE = ("benchmarks.json  the benchmark rates and the population; the "
                   "fresh run asks the fetch question again")
FIRST_RUN = ("Then the run starts as a first run. Every find and fill is paid "
             "again: at most {count} requests.")
FIRST_RUN_AGENT = ("Then {code} starts as a first run. Its find and fill are paid "
                   "again: at most {count} requests.")
DEPENDENTS = "These approved cards of other agents use its results:"
# CHANGED (2026-10-15, no plan labels): the rule names no decision of the
# plan. It said "(decision D4)" after "again". Owner, 2026-10-15: "Please
# make sure that nothing says (build D) or somethign int he runs".
DEPENDENTS_RULE = ("When {code} gets new approvals with other results, the next "
                   "run checks these cards again. A card whose "
                   "result stays the same counts as stale. Any other card "
                   "becomes unresolved.")
PROMPT = ("Type yes to set the saved run aside and start from scratch; any "
          "other answer stops the run. ")
PROMPT_AGENT = ("Type yes to set the saved {code} work aside and start {code} "
                "from scratch; any other answer stops the run. ")
PLAN_ONLY = ("Plan-only mode: nothing was moved. Run the command without "
             "--plan-only to set it aside.")
KEPT = "Nothing was moved. The saved run was kept."
MOVED = "The saved run was set aside in this folder:"
MOVED_AGENT = "The saved {code} work was set aside in this folder:"
UNDO = ("To undo it, move the folders in it back into Work/harmonization, "
        "before a new run writes new ones.")
UNDO_AGENT = ("To undo it, move what is in its folders payloads, sections and "
              "variables back into the same folders of Work/harmonization, "
              "before a new {code} run writes new ones.")
NOT_MOVED = "The saved run could not be moved: {error} Nothing was moved."
PART_MOVED = ("The saved run could not be moved: {error} A part of it is in "
              "the folder below. Move it back before the next run.")
# CHANGED (2026-10-20, held folder): the question and the flag of a held
# variable folder, and the line that names the programs of any other held
# entry. Owner, 2026-10-19: "please close VS Code or Notepad, which could
# hold... Before suggesting that, please make sure that otherwise, please
# yes to continue".
HELD_BY = "{entry} could not move to the archive. {names} {has} a file in it open."
HELD_UNKNOWN = ("{entry} could not move to the archive. {system} did not say "
                "which program holds it. OneDrive or an antivirus may hold it.")
HELD_PROMPT_BY = ("Close {them}, then type yes to try again. Any other answer "
                  "goes on without this folder. ")
HELD_PROMPT = ("Type yes to try again. Any other answer goes on without this "
               "folder. ")
HELD_FLAG = ("{path} stayed in place, because a program holds it. Its saved card "
             "moved to the archive folder, so {name} starts from scratch. The run "
             "does not use the old attempts that stay in the folder.")
HELD_FLAG_NONE = ("{path} stayed in place, because a program holds it. It held no "
                  "saved card, so {name} starts from scratch.")
HELD_REUSE = ("A program holds {path}, so {name} cannot start from scratch. Close "
              "the program that uses this file, or pause OneDrive, and run the "
              "command again.")
HELD_ENTRY_BY = "{names} {has} a file in it open. Close {them}, then run the command again."

_SAFE_ATTEMPT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_REVISION = re.compile(r"[0-9a-f]{64}")
# The widest line, in columns.
LINE_LIMIT = plan_page.LINE_LIMIT


class FreshRunError(RuntimeError):
    """The saved run cannot be read or moved. The message holds no data
    value."""


class PartlyMoved(FreshRunError):
    """A move failed, and a part of the saved run could not go back."""

    def __init__(self, message: str, folder: Path) -> None:
        super().__init__(message)
        self.folder = folder


class HeldEntry(FreshRunError):
    """A program holds an entry that never stays behind (a payload, a
    section folder, benchmarks.json or a file). ``path`` is the entry and
    ``holders`` names the programs that Windows gave. Added (2026-10-20,
    held folder)."""

    def __init__(self, message: str, path: Path, holders: Iterable[str] = ()) -> None:
        super().__init__(message)
        self.path = path
        self.holders = tuple(holders)


class HeldReuseFile(FreshRunError):
    """A program holds a reuse file of a held variable folder, so that
    variable cannot start from scratch. Added (2026-10-20, held folder)."""


@dataclass(frozen=True)
class AgentWork:
    """The saved work of one agent that a fresh run sets aside.

    ``entries`` are the paths below Work/harmonization that hold it, in
    POSIX form. ``approved``, ``skipped`` and ``unresolved`` count the
    decisions of its variables, as the summary line counts them
    (proposal_review.outcome). ``fills`` and ``talks`` count sessions (one fill batch or
    one card conversation each); ``lstatus`` counts lstatus attempts.

    CHANGED (2026-10-28, set to missing): ``missing`` counts the cards that
    the person set to missing ([m]), and the row says "N set to missing"
    after the approved cards, as the summary line does. The row of an agent
    with no such card does not change."""

    code: str
    entries: tuple[str, ...] = ()
    approved: int = 0
    skipped: int = 0
    unresolved: int = 0
    finds: int = 0
    fills: int = 0
    lstatus: int = 0
    talks: int = 0
    missing: int = 0

    @property
    def saved(self) -> bool:
        return bool(self.entries)

    def row(self) -> str:
        """"SUR   14 approved cards, 2 saved finds, 3 saved fills"."""
        parts = [progress.count(self.approved, "approved card")]
        if self.missing:
            parts.append(f"{self.missing:,} set to missing")
        if self.skipped:
            parts.append(f"{self.skipped:,} skipped")
        if self.unresolved:
            parts.append(f"{self.unresolved:,} unresolved")
        if self.finds:
            parts.append(progress.count(self.finds, "saved find"))
        if self.fills:
            parts.append(progress.count(self.fills, "saved fill"))
        if self.lstatus:
            parts.append(progress.count(self.lstatus, "lstatus attempt"))
        if self.talks:
            parts.append(progress.count(self.talks, "card conversation"))
        return f"{self.code:<5} " + ", ".join(parts)


@dataclass(frozen=True)
class SetAside:
    """What one fresh run moves. ``section`` is None for the whole run.
    ``entries`` are the paths that move, below ``work``. ``dependents``
    holds (agent code, variable) for each approved card of another agent
    that uses a result of the agent, directly or through another card."""

    work: Path
    section: str | None
    agents: tuple[AgentWork, ...]
    entries: tuple[str, ...]
    requests: int
    dependents: tuple[tuple[str, str], ...] = field(default=())

    @property
    def empty(self) -> bool:
        return not self.entries


@dataclass(frozen=True)
class Outcome:
    """The end of a fresh question: "moved" (with the archive folder),
    "nothing" (no saved work), "kept" (no yes) or "failed".

    CHANGED (2026-10-20, held folder): ``held`` names the variable folders
    that stayed in place after "moved" (paths below Work/harmonization)."""

    status: str
    archive: Path | None = None
    held: tuple[str, ...] = ()

    @property
    def goes_on(self) -> bool:
        return self.status in {"moved", "nothing"}


def is_answer(text: str | None) -> bool:
    """Whether a typed line is the answer "start fresh" (any case, any
    spaces between the words)."""
    return " ".join(str(text or "").split()).casefold() == ANSWER


def _agent(code: str) -> schema_catalog.Agent:
    import run_selection

    try:
        return run_selection.agent_for(code)
    except ValueError as error:
        raise FreshRunError(str(error)) from None


def _automatic(names: Iterable[str]) -> list[str]:
    return [child for name in names
            for child in schema_catalog.AUTOMATIC_AFTER.get(name, ())]


def agent_variables(code: str) -> tuple[str, ...]:
    """The variable folders of one agent: its variables in card order,
    then the automatic variables of its parents."""
    agent = _agent(code)
    return (*agent.variables, *_automatic(agent.variables))


def _payload_sections(code: str) -> tuple[str, ...]:
    """The payload sections of one agent: its own, and LAB for the agent
    with the extract find (LS).

    CHANGED (2026-10-05, option B): the LAB payload is the payload of
    lstatus of before; the run no longer builds it, but a saved run can hold
    it. It was "the agent with a route (lstatus keeps its own payload)"."""
    agent = _agent(code)
    return (agent.code, payload_builder.POINTER_SECTION) \
        if agent.extract_find else (agent.code,)


def work_folder(survey: Path | str) -> Path:
    """Work/harmonization of the survey. A path with a link, or a path
    outside the survey, raises FreshRunError."""
    try:
        return payload_builder._harmonization_output_root(Path(survey).resolve())
    except Exception as error:  # noqa: BLE001 - one value-free message
        raise FreshRunError(str(error) or type(error).__name__) from None


def _exists(path: Path) -> bool:
    return path.exists() or path.is_symlink()


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - an unreadable record counts as none
        return None
    return value if isinstance(value, dict) else None


def current_attempt(work: Path, variable: str) -> Path | None:
    """The attempt that the current pointer of one variable names, after
    the checks of resume_scan.decided, or None. It does not compare the
    payload revision, because the move takes the attempt either way."""
    pointer = _read_json(work / VARIABLES_FOLDER / variable / "current.json")
    if pointer is None or pointer.get("variable") != variable:
        return None
    attempt_id = pointer.get("attempt_id")
    expected = f"{VARIABLES_FOLDER}/{variable}/attempts/{attempt_id}"
    if (not isinstance(attempt_id, str) or not _SAFE_ATTEMPT.fullmatch(attempt_id)
            or ".." in attempt_id or pointer.get("attempt_ref") != expected):
        return None
    attempt = work / expected
    return attempt if attempt.is_dir() and not attempt.is_symlink() else None


def _outcome(work: Path, variable: str) -> str:
    attempt = current_attempt(work, variable)
    if attempt is None:
        return "open"
    try:
        return proposal_review.outcome(attempt)
    except Exception:  # noqa: BLE001 - a record that does not load is open
        return "open"


def _attempts(work: Path, variable: str) -> list[tuple[str, dict[str, Any]]]:
    """(attempt id, task.json) of each attempt of one variable."""
    folder = work / VARIABLES_FOLDER / variable / "attempts"
    if not folder.is_dir():
        return []
    found = []
    for attempt in sorted(folder.iterdir()):
        task = _read_json(attempt / "task.json") if attempt.is_dir() else None
        if task is not None:
            found.append((attempt.name, task))
    return found


def _batch(attempt_id: str, variable: str) -> str:
    """The session part of an attempt id: "<batch>-<variable>" gives the
    batch."""
    suffix = f"-{variable}"
    return attempt_id[:-len(suffix)] if attempt_id.endswith(suffix) else attempt_id


def _json_files(folder: Path) -> int:
    return sum(1 for path in folder.glob("*.json") if path.is_file()) \
        if folder.is_dir() else 0


def _revision_section(folder: Path) -> str | None:
    """The section of one payload revision folder, from its shared
    payload, or None when it cannot be read."""
    shared = _read_json(folder / payload_builder.SHARED_NAME)
    section = shared.get("section") if shared is not None else None
    return section if isinstance(section, str) else None


def _agent_entries(work: Path, code: str) -> list[str]:
    """The paths of the saved work of one agent, below Work/harmonization."""
    entries: list[str] = []
    payloads = work / payload_builder.PAYLOAD_FOLDER
    sections = _payload_sections(code)
    for section in sections:
        name = payload_builder.current_name(section)
        if _exists(payloads / name):
            entries.append(f"{payload_builder.PAYLOAD_FOLDER}/{name}")
    if payloads.is_dir():
        for folder in sorted(payloads.iterdir()):
            if folder.is_dir() and not folder.is_symlink() \
                    and _REVISION.fullmatch(folder.name) \
                    and _revision_section(folder) in sections:
                entries.append(f"{payload_builder.PAYLOAD_FOLDER}/{folder.name}")
    if _exists(work / resume_scan.SECTIONS_FOLDER / code):
        entries.append(f"{resume_scan.SECTIONS_FOLDER}/{code}")
    for variable in agent_variables(code):
        if _exists(work / VARIABLES_FOLDER / variable):
            entries.append(f"{VARIABLES_FOLDER}/{variable}")
    return entries


def agent_work(work: Path, code: str) -> AgentWork:
    """What one agent has saved: its entries and its counts."""
    agent = _agent(code)
    approved = skipped = unresolved = fills = lstatus = talks = missing = 0
    batches: set[str] = set()
    conversations: set[str] = set()
    for variable in agent.variables:
        kind = _outcome(work, variable)
        approved += kind == "approved"
        # CHANGED (2026-10-28, set to missing): a card set to missing counts
        # too. It counted nowhere, so a decided card looked like no card.
        missing += kind == "missing"
        skipped += kind == "skipped"
        unresolved += kind == "unresolved"
        for attempt_id, task in _attempts(work, variable):
            owner = task.get("agent")
            if owner == FILL_AGENT:
                batches.add(_batch(attempt_id, variable))
            elif owner == TALK_AGENT:
                conversations.add(_batch(attempt_id, variable))
            elif owner == LSTATUS_AGENT:
                lstatus += 1
    fills = len(batches)
    talks = len(conversations)
    finds = _json_files(work / resume_scan.SECTIONS_FOLDER / agent.code
                        / resume_scan.FIND_FOLDER)
    if agent.extract_find:
        finds += _json_files(work / VARIABLES_FOLDER / resume_scan.EXTRACT_VARIABLE
                             / resume_scan.EXTRACT_FOLDER)
    return AgentWork(agent.code, tuple(_agent_entries(work, agent.code)),
                     approved, skipped, unresolved, finds, fills, lstatus, talks,
                     missing)


def dependents(work: Path, code: str) -> tuple[tuple[str, str], ...]:
    """The approved cards of the other agents that use a result of one
    agent, directly or through another approved card, in run order.

    The approved inputs come from result.json (proposal_review
    .approved_inputs), the record of the dependency rule (decision D4)."""
    names = set(agent_variables(code))
    held: list[tuple[str, str, set[str]]] = []
    for agent in schema_catalog.AGENTS:
        if agent.code == str(code).upper():
            continue
        for variable in agent.variables:
            attempt = current_attempt(work, variable)
            if attempt is None:
                continue
            try:
                if proposal_review.outcome(attempt) != "approved":
                    continue
                used = set(proposal_review.approved_inputs(attempt))
            except Exception:  # noqa: BLE001 - a record that does not load
                continue
            held.append((agent.code, variable, used))
    found: set[str] = set()
    grew = True
    while grew:
        grew = False
        for _code, variable, used in held:
            if variable not in found and used & (names | found):
                found.add(variable)
                grew = True
    return tuple((owner, variable) for owner, variable, _used in held
                 if variable in found)


def scan(survey: Path | str, *, section: str | None = None) -> SetAside:
    """What a fresh run of the whole run (``section`` None) or of one agent
    sets aside. It reads the saved run and writes nothing."""
    work = work_folder(survey)
    codes = [section.upper()] if section else list(schema_catalog.AGENT_CODES)
    agents = tuple(agent_work(work, code) for code in codes)
    # CHANGED (2026-10-28, second look): the maximum holds the user lens and
    # the second look after each fill (session_limits.max_requests), so the
    # whole run shows 418 and --section EDU shows 42. Owner, 2026-10-28:
    # "Yes, good Lets try to do everything".
    if section:
        entries = agents[0].entries
        found = dependents(work, codes[0]) if entries else ()
        requests = session_limits.max_requests([_agent(codes[0])])
    else:
        entries = tuple(name for name in (*RUN_FOLDERS, *FRESH_FILES)
                        if _exists(work / name))
        found = ()
        requests = session_limits.max_requests(schema_catalog.AGENTS)
    return SetAside(work, codes[0] if section else None, agents, tuple(entries),
                    requests, found)


def _names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _fold(items: list[str], width: int) -> list[str]:
    """Join the items with ", " into lines of at most ``width`` columns. An
    item is never cut, so "LS icls_v" stays on one line."""
    lines: list[str] = []
    for index, item in enumerate(items):
        part = item + ("," if index < len(items) - 1 else "")
        if lines and len(lines[-1]) + 1 + len(part) <= width:
            lines[-1] += " " + part
        else:
            lines.append(part)
    return lines


def _wrap(screen: plan_page.Screen, text: str, *, dim: bool = False,
          indent: int = 2) -> None:
    for piece in textwrap.wrap(text, LINE_LIMIT - indent - 2):
        (screen.dim if dim else screen.line)(piece, indent)


def show(screen: plan_page.Screen, plan: SetAside, *, plan_only: bool = False) -> None:
    """The list of what a fresh run sets aside, per agent, and the most
    requests of a first run. No line holds a data value."""
    screen.rule(RULE)
    if plan.empty:
        _wrap(screen, NOTHING_SAVED_AGENT.format(code=plan.section) if plan.section
              else NOTHING_SAVED)
        return
    screen.line(LEAD_AGENT.format(code=plan.section) if plan.section else LEAD)
    for agent in plan.agents:
        if agent.saved:
            for piece in textwrap.wrap(agent.row(), LINE_LIMIT - 4,
                                       subsequent_indent="      "):
                screen.line(piece, 4)
    if not plan.section and BENCHMARKS_FILE in plan.entries:
        _wrap(screen, BENCHMARKS_LINE, indent=4)
    missing = [agent.code for agent in plan.agents if not agent.saved]
    if missing and not plan.section:
        _wrap(screen, NO_SAVED_WORK.format(names=_names(missing)), dim=True)
    if plan.dependents:
        screen.line(DEPENDENTS)
        for piece in _fold([f"{owner} {variable}"
                            for owner, variable in plan.dependents], LINE_LIMIT - 6):
            screen.line(piece, 4)
        _wrap(screen, DEPENDENTS_RULE.format(code=plan.section))
    _wrap(screen, WHERE_AGENT if plan.section else WHERE)
    screen.dim(plan_page.durable(str(plan.work / ARCHIVE_FOLDER)), 4)
    _wrap(screen, (FIRST_RUN_AGENT.format(code=plan.section, count=f"{plan.requests:,}")
                   if plan.section else FIRST_RUN.format(count=f"{plan.requests:,}")),
          dim=True)
    if plan_only:
        screen.mark("flag", PLAN_ONLY, whole=True)


def _answer(screen: plan_page.Screen, prompt: str) -> str | None:
    """One answer without its end spaces, or None at the end of input. An
    empty line shows the prompt again."""
    while True:
        # CHANGED (2026-10-15, reply style): the question color of
        # theme.py (cyan).
        answer = screen.ask(prompt, color=plan_page.theme.QUESTION_COLOR)
        if answer is None:
            screen.end_prompt_line()
            screen.asking = False
            return None
        if answer.strip():
            return answer.strip()


def _stamp_folder(work: Path, now: Callable[[], datetime]) -> Path:
    """A new folder archive/<YYYYMMDD-HHMMSS>; a second one in the same
    second gets "-2", "-3" and so on."""
    archive = work / ARCHIVE_FOLDER
    if archive.is_symlink():
        raise FreshRunError("Work/harmonization/archive cannot be a link.")
    archive.mkdir(exist_ok=True)
    stamp = now().strftime("%Y%m%d-%H%M%S")
    for number in range(1, 1000):
        folder = archive / (stamp if number == 1 else f"{stamp}-{number}")
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        return folder
    raise FreshRunError("The archive folder has no free name for this second.")


def _prune(folder: Path, stop: Path) -> None:
    """Remove the empty folders that the move made, from ``folder`` up to
    ``stop``. A folder with anything in it stays."""
    current = folder
    while current != stop and stop in current.parents:
        try:
            current.rmdir()
        except OSError:
            return
        current = current.parent


def _shown(entry: str) -> str:
    """An entry below Work/harmonization in the form of the system, for
    example variables\\age on Windows."""
    return str(Path(entry))


def _variable_folder(work: Path, entry: str) -> bool:
    """Whether ``entry`` is the folder of one variable, the only entry that
    can stay in place."""
    parts = entry.split("/")
    source = work / entry
    return len(parts) == 2 and parts[0] == VARIABLES_FOLDER \
        and source.is_dir() and not source.is_symlink()


def _reuse_files(work: Path, entry: str) -> list[Path]:
    """The files that make a run reuse the saved work of one variable
    folder: its current pointer, the approval and skip records of its
    automatic cards, and the saved lstatus extracts. Every run reader of a
    saved card starts at one of them. The attempts are not in the list.

    Added (2026-10-20, held folder), from the trace of the held folder."""
    base = work / entry
    found: list[Path] = []
    pointer = base / POINTER_NAME
    if pointer.is_file() or pointer.is_symlink():
        found.append(pointer)
    automatic = base / AUTOMATIC_FOLDER
    if automatic.is_dir() and not automatic.is_symlink():
        for record in sorted(automatic.iterdir()):
            if record.is_dir() and not record.is_symlink():
                for name in (proposal_review.APPROVAL_RECORD,
                             proposal_review.SKIP_RECORD):
                    if (record / name).is_file():
                        found.append(record / name)
    extracts = base / resume_scan.EXTRACT_FOLDER
    if extracts.is_dir() and not extracts.is_symlink():
        found.extend(path for path in sorted(extracts.glob("*.json"))
                     if path.is_file())
    return found


def _rename(source: Path, target: Path, done: list[tuple[Path, Path]]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    file_retry.rename(source, target)
    done.append((source, target))


def _move_entry(work: Path, folder: Path, entry: str,
                done: list[tuple[Path, Path]], held: list[str],
                ask: Callable[[str, list[str]], bool] | None) -> None:
    """Move one entry into the archive folder, or keep a held variable
    folder in place and move its reuse files. Added (2026-10-20, held
    folder)."""
    source = work / entry
    target = folder / entry
    try:
        _rename(source, target, done)
        return
    except file_retry.FileHeldError as error:
        if entry == VARIABLES_FOLDER and source.is_dir() and not source.is_symlink():
            # The whole run: a held variables folder moves child by child.
            for child in sorted(source.iterdir()):
                _move_entry(work, folder, f"{VARIABLES_FOLDER}/{child.name}",
                            done, held, ask)
            _prune(target, folder)
            return
        if not _variable_folder(work, entry):
            raise HeldEntry(str(error), source, file_retry.holders(source)) from None
    if ask is not None and ask(entry, file_retry.holders(source)):
        try:
            _rename(source, target, done)
            return
        except file_retry.FileHeldError:
            pass
    name = entry.split("/")[1]
    for reuse in _reuse_files(work, entry):
        relative = reuse.relative_to(work).as_posix()
        try:
            _rename(reuse, folder / relative, done)
        except file_retry.FileHeldError:
            raise HeldReuseFile(HELD_REUSE.format(
                path=_shown(f"Work/harmonization/{relative}"), name=name)) from None
    _prune(target.parent, folder)
    held.append(entry)


def move(plan: SetAside, *, now: Callable[[], datetime] = datetime.now,
         ask: Callable[[str, list[str]], bool] | None = None,
         held: list[str] | None = None) -> Path:
    """Move the saved run into a new archive folder and return it.

    Each entry keeps its place below the archive folder. Nothing is
    deleted. When one move fails, the entries that moved go back, and
    FreshRunError says so. When they cannot go back, the error is
    ``PartlyMoved`` and names the archive folder.

    CHANGED (2026-10-20, held folder): a held variable folder calls ``ask``
    with the entry and the names of the programs that hold it; True tries
    the move again. After False, no ``ask`` or a second failure, the folder
    stays in place, its reuse files move, and the entry goes into ``held``.
    A held reuse file raises HeldReuseFile, and any other held entry raises
    HeldEntry. Both put every moved entry back, as before."""
    if plan.empty:
        raise FreshRunError("There is no saved run to move.")
    folder = _stamp_folder(plan.work, now)
    done: list[tuple[Path, Path]] = []
    stayed: list[str] = []
    try:
        for entry in plan.entries:
            _move_entry(plan.work, folder, entry, done, stayed, ask)
    except BaseException as error:
        stuck = False
        for source, target in reversed(done):
            try:
                file_retry.rename(target, source)
                _prune(target.parent, folder)
            except OSError:
                stuck = True
        if not stuck:
            # CHANGED (2026-10-20, held folder): the empty folders that a
            # failed move made below the archive folder go too.
            for below in sorted(folder.rglob("*"), reverse=True):
                if below.is_dir() and not below.is_symlink():
                    _prune(below, folder)
            _prune(folder, plan.work / ARCHIVE_FOLDER)
        if isinstance(error, (KeyboardInterrupt, SystemExit)) and not stuck:
            raise
        message = str(error) if isinstance(error, (OSError, FreshRunError)) \
            and str(error) else type(error).__name__
        if stuck:
            raise PartlyMoved(message, folder) from None
        if isinstance(error, FreshRunError):
            raise error from None
        raise FreshRunError(message) from None
    if held is not None:
        held.extend(stayed)
    _set_values_aside(plan, folder)
    return folder


def _set_values_aside(plan: SetAside, folder: Path) -> None:
    """Move the saved values of the variables that a fresh run set aside to
    the archive folder, after the move of the saved run.

    Added (2026-11-12, saved approved values). An approval saves the values
    of its variable in approved-values (approved_values.py). The approval
    moved to the archive, so its values file moves there too, to
    <archive>/approved-values. The whole run moves every file of the
    folder, and one agent moves the files of its variables. Nothing is
    deleted, as in move(). A values file that does not move stays in place
    and stops nothing: no export uses it."""
    import approved_values  # noqa: PLC0415 - it imports modules that import this one

    approved_values.set_aside(
        plan.work, folder,
        None if plan.section is None else agent_variables(plan.section))


def set_aside_file(work: Path, path: Path, *,
                   now: Callable[[], datetime] = datetime.now) -> Path:
    """Move one saved file of the run into a new archive folder, at its own
    place below that folder, and return the archive folder.

    Added (2026-10-27, check audit) for a saved find or extract that does
    not pass the check of this run. Before, the run stopped and said to
    delete the file. Nothing is deleted, and a link at the archive place is
    refused, as in move(). The file must be below ``work``. An empty archive
    folder that a failed move made goes again. Owner, 2026-10-26: "Stop
    being so anal"."""
    work = Path(work)
    source = Path(path)
    try:
        relative = source.resolve().relative_to(work.resolve())
    except (OSError, ValueError):
        raise FreshRunError("The file is not below Work/harmonization.") from None
    if source.is_symlink() or not source.is_file():
        raise FreshRunError("The saved file is not a regular file.")
    folder = _stamp_folder(work, now)
    target = folder / relative
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        file_retry.rename(source, target)
    except OSError as error:
        _prune(target.parent, folder)
        _prune(folder, work / ARCHIVE_FOLDER)
        raise FreshRunError(str(error) or type(error).__name__) from None
    return folder


def _have(names: list[str]) -> dict[str, str]:
    return {"names": _names(names), "has": "has" if len(names) == 1 else "have",
            "them": "it" if len(names) == 1 else "them"}


def _held_question(screen: plan_page.Screen) -> Callable[[str, list[str]], bool]:
    """The question of a held variable folder: True for a typed yes."""
    def ask(entry: str, names: list[str]) -> bool:
        if names:
            screen.mark("flag", HELD_BY.format(entry=_shown(entry), **_have(names)),
                        whole=True)
            prompt = HELD_PROMPT_BY.format(**_have(names))
        else:
            system = "Windows" if os.name == "nt" else "The system"
            screen.mark("flag", HELD_UNKNOWN.format(entry=_shown(entry), system=system),
                        whole=True)
            prompt = HELD_PROMPT
        answer = _answer(screen, prompt)
        return answer is not None and ui.is_yes(answer)
    return ask


def confirm(survey: Path | str, screen: plan_page.Screen, *,
            section: str | None = None,
            now: Callable[[], datetime] = datetime.now) -> Outcome:
    """Show what a fresh run sets aside, ask for a typed yes, and move it.

    "nothing" when there is no saved work (no question), "kept" for an
    answer that is not a yes (ui.is_yes) and for the end of input,
    "moved" after the move, and "failed" when the move failed."""
    try:
        plan = scan(survey, section=section)
    except FreshRunError as error:
        screen.mark("fail", f"The saved run cannot be read: {error}", whole=True)
        return Outcome("failed")
    show(screen, plan)
    if plan.empty:
        return Outcome("nothing")
    prompt = PROMPT_AGENT.format(code=plan.section) if plan.section else PROMPT
    answer = _answer(screen, prompt)
    if answer is None or not ui.is_yes(answer):
        screen.mark("flag", KEPT, whole=True)
        return Outcome("kept")
    stayed: list[str] = []
    try:
        folder = move(plan, now=now, ask=_held_question(screen), held=stayed)
    except PartlyMoved as error:
        screen.mark("fail", PART_MOVED.format(error=_sentence(error)), whole=True)
        screen.dim(plan_page.durable(str(error.folder)), 4)
        return Outcome("failed", error.folder)
    except FreshRunError as error:
        screen.mark("fail", NOT_MOVED.format(error=_sentence(error)), whole=True)
        # CHANGED (2026-10-20, held folder): the whole path of the held
        # entry, and the programs that Windows names.
        if isinstance(error, HeldEntry):
            screen.dim(plan_page.durable(str(error.path)), 4)
            if error.holders:
                _wrap(screen, HELD_ENTRY_BY.format(**_have(list(error.holders))))
        return Outcome("failed")
    screen.mark("done", MOVED_AGENT.format(code=plan.section) if plan.section
                else MOVED, whole=True)
    screen.dim(plan_page.durable(str(folder)), 4)
    for entry in stayed:
        flag = HELD_FLAG if (folder / entry).exists() else HELD_FLAG_NONE
        screen.mark("flag", flag.format(
            path=_shown(f"Work/harmonization/{entry}"), name=entry.split("/")[1]),
            whole=True)
    _wrap(screen, UNDO_AGENT.format(code=plan.section) if plan.section else UNDO)
    return Outcome("moved", folder, tuple(stayed))


def preview(survey: Path | str, screen: plan_page.Screen, *,
            section: str | None = None) -> Outcome:
    """``--plan-only`` with ``--fresh``: the same list, and nothing moves."""
    try:
        plan = scan(survey, section=section)
    except FreshRunError as error:
        screen.mark("fail", f"The saved run cannot be read: {error}", whole=True)
        return Outcome("failed")
    show(screen, plan, plan_only=not plan.empty)
    return Outcome("nothing" if plan.empty else "kept")


def _sentence(error: BaseException) -> str:
    text = " ".join(str(error).split()) or type(error).__name__
    return text if text.endswith(".") else text + "."


__all__ = [
    "ANSWER",
    "ARCHIVE_FOLDER",
    "AgentWork",
    "BENCHMARKS_FILE",
    "FRESH_FILES",
    "FreshRunError",
    "HeldEntry",
    "HeldReuseFile",
    "Outcome",
    "PROMPT",
    "PartlyMoved",
    "RUN_FOLDERS",
    "SetAside",
    "agent_work",
    "confirm",
    "current_attempt",
    "dependents",
    "is_answer",
    "move",
    "preview",
    "set_aside_file",
    "scan",
    "show",
    "work_folder",
]
