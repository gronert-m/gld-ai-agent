"""Run the agents on one copied survey, with code at the keyboard.

Added (2026-10-29, evaluation). Owner, 2026-10-28: "for harmonization prep,
I only want to do the assembly... harmonization... I just want it a
proposal... I don't want it to have so much blockers. I want to test how
capable it is currently", and then "propose the do file then compare the do
file then evaluate… that should be simple".

    python Codes/harmonization/eval_run.py <copy> --results <results> --requests-left R

The evaluation batch starts this file once for each survey, after prep.
<copy> is copies/<SURVEY>: the raw master and a GLD folder with only Work, so
no agent sees the team's do-file. The steps, in this order:

1. The guard. <copy> must be a folder inside a folder named copies.
2. The prep check. Prep must have assembled the dataset of the copy.
3. The start check of the run, with the answer screen (eval_screen.py).
4. The fit check. The doc map and the run must fit in R requests.
5. The doc map, as the plan page and its yes make it.
6. The 10 agents with the second look. Code answers each card ("a", and "k"
   after a refusal), and the run shows no end review.
7. The files. The export writes the do-file of the approved blocks with no
   paid repair, and <results>/proposed.do is a copy of it. Each agent
   variable with no approval and a proposal gets its block in
   <results>/drafts/<variable>.do. Then run-index.json and eval.json.

No paid call happens before step 5. The exit codes: 0 the run ended, 1 the
run stopped or an error, 3 the fit check failed, 4 the guard or the prep
check refused the copy, 130 Ctrl-C. eval.json names the cause of a stop.

eval.json holds survey, started_utc, ended_utc, exit, stop (null or kind and
line), requests (doc_map and run, each reserved and used), tokens (input and
output), decisions (approved and skipped), unknown_prompts, proposed_do (the
file name, or null) and export (the export status in words). run-index.json
holds one entry for each agent variable and each automatic variable, by
name: variable, agent, kind ("agent", or "code" for a result that code
makes), fill_attempt, current_attempt, second_look, decision (approved,
skipped or none), reason (the checker status, unresolved, waits_for or
no_card), checks, waits_for, draft (the file name under drafts, or null) and
draft_reason (why an agent variable with no approval has no draft).
The files hold names, codes, counts, statuses, times and Stata code, and no
value of a respondent. The command reads only the copy, and it writes only
the copy and the results folder.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "readiness", CODES / "questionnaire_index"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_cards  # noqa: E402
import constructions  # noqa: E402
import doc_map_step  # noqa: E402
import eval_screen  # noqa: E402
import export_do  # noqa: E402
import export_run  # noqa: E402
import file_retry  # noqa: E402
import payload_builder  # noqa: E402
import plan_choices  # noqa: E402
import progress  # noqa: E402
import proposal_review  # noqa: E402
import question_index  # noqa: E402
import run_common  # noqa: E402
import run_start  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import session_limits  # noqa: E402
import survey_run  # noqa: E402

DONE, STOPPED, LIMIT, REFUSED, INTERRUPTED = 0, 1, 3, 4, 130
COPIES = "copies"
EVAL_FILE = "eval.json"
INDEX_FILE = "run-index.json"
PROPOSED_FILE = "proposed.do"
DRAFTS = "drafts"
# The screen lines and the stop lines of eval.json.
GUARD_LINE = ("{folder} is not a folder inside a folder named copies. The "
              "evaluation runs only on a copy, so nothing ran.")
PREP_LINE = ("Prep did not assemble the dataset of {survey}, so the agents cannot "
             "run. Nothing ran.")
LIMIT_LINE = ("The doc map and the run can use up to {need:,} requests, and "
              "{left:,} are left. Nothing ran.")
START_LINE = "The start check stopped the run before any paid step."
ERROR_LINE = "The evaluation stopped with an error ({name})."
INTERRUPTED_LINE = "The evaluation was interrupted. The saved work stays in the copy."
RUN_LINES = {
    survey_run.REVIEW_PENDING: "A card got no answer, so the run paused.",
    survey_run.STOPPED: "The run stopped at the resume question.",
    1: "The run stopped.",
}
NOT_EXPORTED = "The run did not end, so the export did not run."
EXPORT_WORDS = {
    "published": "The do-file passed Stata and is in Programs of the copy.",
    "pending_review": ("The do-file passed Stata. It stays in Work, because some "
                       "variables have no approval."),
    "name_kept_in_work": ("The do-file passed Stata. It stays in Work, because the "
                          "folder names give no standard file name."),
    "needs_attention": ("Stata did not pass the do-file, and the evaluation starts no "
                        "repair. The draft stays in Work."),
    "unavailable": ("Stata did not run, so the do-file has no check. The draft stays "
                    "in Work."),
}
EXPORT_STOPPED = "The export stopped, so there is no do-file: {line}"
EXPORT_NO_FILE = "The export made no do-file."
# The words of a second export of a copy, when Programs of the copy already
# holds a do-file with the name of the new one.
EXPORT_HELD_SAME = ("The do-file passed Stata. Programs of the copy already holds "
                    "the same do-file from an earlier start, and proposed.do is a "
                    "copy of it.")
EXPORT_HELD_OTHER = ("The do-file passed Stata. Programs of the copy holds another "
                     "do-file with this name from an earlier start, so the new "
                     "do-file stays in Work, and proposed.do is a copy of it.")
# A date in a do-file (export_do writes the date of the export).
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
# The draft reasons of run-index.json.
NO_PROPOSAL = "no proposal"
RENDER_FAILED = "the render failed ({name})"
# The result revision of a parent that has no approval, for the render of a
# draft only. The render needs a revision for each parent, and the Stata
# block names the parent with no revision.
DRAFT_PARENT = "0" * 64


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _flag(screen: Any, kind: str, text: str) -> None:
    screen.mark_wrapped(kind, text)


# ---------------------------------------------------------------------------
# the steps before the run
# ---------------------------------------------------------------------------


def in_copies(copy: Path) -> bool:
    """True when ``copy`` is a folder and its parent folder is named copies."""
    return copy.is_dir() and copy.parent.name.casefold() == COPIES


def prep_done(copy: Path) -> bool:
    """The prep check of the batch: prep assembled the dataset of the copy."""
    return progress.prep_done(question_index.harmonization_folder(copy))


def run_reservation() -> int:
    """The most requests of one run: every session of the 10 agents, and one
    find again for each agent."""
    agents = schema_catalog.AGENTS
    return session_limits.max_requests(agents) + sum(
        session_limits.find_requests(agent.code) for agent in agents)


def map_reservation(plan: Any, step: doc_map_step.Step) -> int:
    """The most sends of the paid doc map of ``plan``, with its retries. 0
    when the plan has no paid map or there is no model connection."""
    if plan is None or not plan.groups or not step.has_backend():
        return 0
    return int(plan.max_calls) * (1 + doc_map_step._mapper().SERVER_RETRIES)


def counted_step(step: doc_map_step.Step) -> list[Any]:
    """Keep each adapter that ``step`` builds, so the run can count its
    sends. It returns the list of the adapters."""
    built: list[Any] = []
    build = step.adapter

    def keep(limit: int) -> Any:
        made = build(limit)
        built.append(made)
        return made

    step.adapter = keep
    return built


def new_map_step() -> doc_map_step.Step:
    """The live doc map step of the command. A test that calls main() puts
    a step with a scripted adapter in its place."""
    return doc_map_step.Step()


# The model runner of main(). None is the gateway runner of a real run. A
# test that calls main() puts a scripted runner here.
RUNNER_FACTORY: Callable | None = None


# ---------------------------------------------------------------------------
# the counts of the run
# ---------------------------------------------------------------------------


def run_usage(copy: Path, started: str) -> dict[str, int]:
    """The requests and the tokens of the request log of the copy since
    ``started``: one line for each request."""
    folder = question_index.harmonization_folder(copy) / "request-log"
    counts = {"requests": 0, "input": 0, "output": 0}
    if not folder.is_dir():
        return counts
    for path in sorted(folder.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict) \
                    or str(entry.get("recorded_at_utc") or "") < started:
                continue
            counts["requests"] += 1
            counts["input"] += int(entry.get("input_tokens") or 0)
            counts["output"] += int(entry.get("output_tokens") or 0)
    return counts


# ---------------------------------------------------------------------------
# run-index.json and the drafts
# ---------------------------------------------------------------------------


def _task(attempt: Path) -> dict[str, Any]:
    try:
        found = json.loads((attempt / "task.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _sibling(attempt: Path, name: Any) -> Path | None:
    """The attempt ``name`` of the same variable, or None."""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}",
                                                     name):
        return None
    found = attempt.parent / name
    return found if found.is_dir() else None


def _earlier(attempt: Path) -> Path | None:
    """The attempt that ``attempt`` came from: the model attempt of a card
    from code, the attempt of a copy, or the fill of a second look."""
    task = _task(attempt)
    for key in ("model_attempt", "copied_from", "revision_of"):
        found = _sibling(attempt, task.get(key))
        if found is not None:
            return found
    return None


def chain(attempt: Path | None) -> list[Path]:
    """``attempt`` and the attempts that it came from, newest first."""
    found: list[Path] = []
    while attempt is not None and attempt not in found and len(found) < 8:
        found.append(attempt)
        attempt = _earlier(attempt)
    return found


def fill_attempt(attempt: Path | None) -> Path | None:
    """The attempt of the fill: the first model attempt of the chain that is
    not a second look."""
    for item in chain(attempt):
        task = _task(item)
        if task.get("origin") is None and not task.get("second_look"):
            return item
    return None


def second_look(attempt: Path | None) -> str | None:
    """The outcome that the second look saved in the chain, or None."""
    for item in chain(attempt):
        record = proposal_review.second_look_record(item)
        if record is not None:
            return str(record.get("outcome"))
    return None


def proposal_attempt(attempt: Path | None) -> Path | None:
    """The attempt that holds the last proposal of the agents: the current
    attempt, or the model attempt of a card from code. None when there is
    no such proposal, for example for a variable with no source."""
    for item in chain(attempt):
        if _task(item).get("origin") == proposal_review.CODE_BUILT:
            return None
        try:
            proposal = json.loads((item / "proposal.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(proposal, dict) and proposal.get("status") != "unresolved" \
                and proposal.get("construction") is not None:
            return item
    return None


def _checker(attempt: Path) -> dict[str, Any]:
    try:
        found = json.loads((attempt / proposal_review.CHECKER_RECORD)
                           .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def fault_checks(checker: Mapping[str, Any]) -> list[str]:
    """The names of the checks of a checker record with a fault: each
    finding of the report with the status fail or blocked."""
    report = checker.get("report")
    report = report if isinstance(report, Mapping) else checker
    names: list[str] = []
    for item in report.get("findings") or []:
        if isinstance(item, Mapping) and isinstance(item.get("check"), str) \
                and item.get("status") in ("fail", "blocked"):
            names.append(item["check"])
    return list(dict.fromkeys(names))


def _waits(text: Any) -> list[str]:
    if not isinstance(text, str):
        return []
    return [name for name in re.split(r", | and ", text.strip()) if name]


class RenderParents:
    """The parents that the render of a draft binds. A parent with an
    approval gives its approved identity. A parent with no approval gives
    an identity made for this render only, with DRAFT_PARENT as its result.
    The Stata block names the parent the same way, and no file keeps the
    made identity."""

    def __init__(self, approved: Any, made: Mapping[str, Any]) -> None:
        self.approved = approved
        self.made = dict(made)

    def identity(self, name: str) -> dict[str, Any] | None:
        found = self.approved.identity(name)
        return dict(found) if found is not None else dict(self.made)


def draft_block(copy: Path, variable: str, attempt: Path, approved: Any,
                inputs: Any) -> str:
    """The tagged Stata block of the proposal of ``attempt``, rendered as the
    export renders an approved block (export_do._render_again). It writes
    no file."""
    task = _task(attempt)
    payload, shared, variable_task = export_do._payload(
        copy, variable, {"payload_revision": task.get("payload_revision")}, inputs)
    proposal = json.loads((attempt / "proposal.json").read_text(encoding="utf-8"))
    validation = run_common._validation_inputs(
        payload, proposal, shared, variable_task, variable=variable,
        **run_common._batch_dependency_context(shared))
    render = {key: validation[key] for key in (
        "available_columns", "expected_survey_id", "expected_input_revision",
        "expected_shared_payload_sha256", "proposal_schema")}
    render["column_types"] = run_common._column_types(shared)
    record = export_do.ExportRecord(variable, attempt, payload, str(shared["section"]),
                                    proposal, {}, "", "", render=render)
    # CHANGED (2026-11-04, rotation panel): the drafts of pid, hsize and
    # relationharm get the time parts of a rotation panel, as the export
    # gives them (export_do._with_period). Before, the draft of hsize
    # grouped by hhid alone, and the draft of pid had no check line. Owner,
    # 2026-11-03: "if rotation panel, we need to code hhid and pid without
    # the time component." When code cannot read the assembled columns, the
    # draft has no time part, as before.
    if variable in export_do.PERIOD_BLOCKS:
        try:
            columns = run_common._load_columns(payload)
        except (OSError, ValueError, run_common.RunError):
            columns = None
        if columns is not None:
            record = export_do._with_period(copy, record, columns)
    parents = RenderParents(approved, {
        "survey_id": render["expected_survey_id"],
        "input_revision": render["expected_input_revision"],
        "shared_payload_sha256": render["expected_shared_payload_sha256"],
        "result_revision": DRAFT_PARENT, "approval_scope": "complete"})
    block = export_do._render_again(record, parents)
    if f"*<_{variable}_>" not in block or f"*</_{variable}_>" not in block:
        raise ValueError("The block has no tags of its variable")
    return block


def _state(copy: Path, confirmation: Any) -> section_run.RunState:
    """The approvals of the copy (section_run.replay_saved, with no model
    call and no write), and the current payload of each agent variable."""
    state = section_run.RunState()
    section_run.replay_saved(copy, state=state, confirmation=confirmation)
    for agent in schema_catalog.AGENTS:
        try:
            payload = payload_builder.load_current_payload(
                copy, section=agent.code, confirmation=confirmation)
        except Exception:  # noqa: BLE001 - an agent with no payload has no card
            continue
        for variable in agent.variables:
            if variable in payload.task_paths:
                state.payloads.setdefault(variable, payload)
    return state


def _decision(copy: Path, state: section_run.RunState, variable: str) -> str:
    counts = section_run.count_outcomes(copy, state, [variable])
    kind = next((name for name, count in counts.items() if count), "open")
    return {"approved": "approved", "skipped": "skipped", "unresolved": "skipped",
            "missing": "missing"}.get(kind, "none")


def _current(copy: Path, state: section_run.RunState, variable: str) -> Path | None:
    payload = state.payloads.get(variable)
    if payload is None:
        return None
    try:
        return run_common._current_attempt(copy, payload, variable=variable)
    except Exception:  # noqa: BLE001 - an unreadable pointer has no card
        return None


def agent_entry(copy: Path, state: section_run.RunState, variable: str) -> dict[str, Any]:
    """The run-index entry of one agent variable, with no draft yet."""
    attempt = _current(copy, state, variable)
    task = _task(attempt) if attempt is not None else {}
    origin = task.get("origin")
    entry: dict[str, Any] = {
        "variable": variable,
        "agent": schema_catalog.agent_of(variable),
        "kind": "code" if origin == proposal_review.CODE_BUILT else "agent",
        "fill_attempt": None, "current_attempt": None, "second_look": None,
        "decision": _decision(copy, state, variable), "reason": "no_card",
        "checks": [], "waits_for": [], "draft": None, "draft_reason": None,
    }
    if attempt is None:
        return entry
    found = fill_attempt(attempt)
    entry["fill_attempt"] = found.name if found is not None else None
    entry["current_attempt"] = attempt.name
    entry["second_look"] = second_look(attempt)
    checker = _checker(attempt)
    entry["checks"] = fault_checks(checker)
    try:
        proposal = json.loads((attempt / "proposal.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        proposal = {}
    if origin == section_run.WAITS_FOR:
        entry["reason"] = "waits_for"
        entry["waits_for"] = _waits(task.get(section_run.WAITS_FOR))
    elif isinstance(proposal, dict) and proposal.get("status") == "unresolved":
        entry["reason"] = "unresolved"
    elif checker.get("status"):
        entry["reason"] = str(checker["status"])
    elif proposal_review._read_local_failure(attempt) is not None:
        entry["reason"] = "unresolved"
    return entry


def automatic_entry(copy: Path, state: section_run.RunState,
                    variable: str) -> dict[str, Any]:
    """The run-index entry of one automatic variable, which code makes from
    its parent."""
    parent = constructions.AUTOMATIC_PARENT.get(variable)
    entry: dict[str, Any] = {
        "variable": variable,
        "agent": schema_catalog.agent_of(variable) or schema_catalog.agent_of(parent),
        "kind": "code", "fill_attempt": None, "current_attempt": None,
        "second_look": None, "decision": _decision(copy, state, variable),
        "reason": "no_card", "checks": [], "waits_for": [], "draft": None,
        "draft_reason": None,
    }
    try:
        found = section_run.parent_state(copy, state, parent)
    except Exception:  # noqa: BLE001 - an unreadable parent has no card
        found = None
    if found is None:
        return entry
    if found.decision != "approved":
        entry["reason"] = "waits_for"
        entry["waits_for"] = [parent]
        return entry
    try:
        folder = code_cards.record_folder(copy, variable, found)
        checker = json.loads((folder / code_cards.CHECKER).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - no record means no card
        return entry
    if isinstance(checker, dict) and checker.get("status"):
        entry["reason"] = str(checker["status"])
        entry["checks"] = fault_checks(checker)
    return entry


def build_index(copy: Path, confirmation: Any, results: Path) -> dict[str, dict[str, Any]]:
    """run-index.json: one entry for each agent variable and each automatic
    variable, by name. It also writes the drafts."""
    state = _state(copy, confirmation)
    names = survey_run.agent_variables()
    index: dict[str, dict[str, Any]] = {}
    for variable in [*names, *section_run.automatic_names(names)]:
        entry = automatic_entry if variable in constructions.AUTOMATIC_PARENT \
            else agent_entry
        try:
            index[variable] = entry(copy, state, variable)
        except Exception as error:  # noqa: BLE001 - one entry, then go on
            index[variable] = _empty_entry(variable, ERROR_LINE.format(
                name=type(error).__name__))
    write_drafts(copy, state, index, results)
    return index


def _empty_entry(variable: str, reason: str) -> dict[str, Any]:
    """The entry of a variable whose saved state could not be read."""
    automatic = variable in constructions.AUTOMATIC_PARENT
    return {"variable": variable, "agent": schema_catalog.agent_of(variable),
            "kind": "code" if automatic else "agent", "fill_attempt": None,
            "current_attempt": None, "second_look": None, "decision": "none",
            "reason": "no_card", "checks": [], "waits_for": [], "draft": None,
            "draft_reason": None if automatic else reason}


def clear_drafts(folder: Path) -> None:
    """Remove the .do files of an earlier start from the drafts folder."""
    if folder.is_dir():
        for path in folder.glob("*.do"):
            file_retry.remove(path)


def write_drafts(copy: Path, state: section_run.RunState,
                 index: dict[str, dict[str, Any]], results: Path) -> None:
    """The draft of each agent variable with no approval and a proposal:
    <results>/drafts/<variable>.do. A draft that cannot be rendered gets no
    file and its reason in the index.

    CHANGED (2026-10-29, evaluation landing): the step first removes the
    drafts of an earlier start, so a variable that is approved now keeps
    no old draft."""
    folder = results / DRAFTS
    clear_drafts(folder)
    inputs = None
    for variable, entry in index.items():
        if entry["kind"] != "agent" or entry["decision"] == "approved":
            continue
        attempt = proposal_attempt(_current(copy, state, variable))
        if attempt is None:
            entry["draft_reason"] = NO_PROPOSAL
            continue
        try:
            if inputs is None:
                inputs = payload_builder._assembly_inputs(copy)
            block = draft_block(copy, variable, attempt, state.approved, inputs)
        except Exception as error:  # noqa: BLE001 - one draft, then go on
            entry["draft_reason"] = RENDER_FAILED.format(name=type(error).__name__)
            continue
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{variable}.do").write_text(block.rstrip("\n") + "\n",
                                               encoding="utf-8")
        entry["draft"] = f"{variable}.do"


# ---------------------------------------------------------------------------
# the export
# ---------------------------------------------------------------------------


def _export_runs(copy: Path) -> set[str]:
    folder = question_index.harmonization_folder(copy) / "full-test-run"
    return {path.name for path in folder.iterdir() if path.is_dir()} \
        if folder.is_dir() else set()


def _events(folder: Path) -> list[dict[str, Any]]:
    path = folder / "run.jsonl"
    if not path.is_file():
        return []
    found = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            found.append(item)
    return found


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
    except (OSError, ValueError):
        return False
    return path.is_file()


def _held_program(candidate: Path, copy: Path) -> Path | None:
    """The do-file in Programs of the copy whose name stopped the
    publication of ``candidate`` (export_verify.publish_export publishes
    no file over a file of the same name). None when there is none."""
    try:
        manifest = json.loads((candidate.parent / "export.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    target = manifest.get("programs_path") if isinstance(manifest, dict) else None
    if not isinstance(target, str) or not target:
        return None
    target = Path(target)
    if not target.parent.is_dir():
        return None
    return next((path for path in target.parent.iterdir()
                 if path.name.casefold() == target.name.casefold() and _inside(path, copy)),
                None)


def _undated(path: Path) -> str:
    """The text of a do-file with each date as one mark. Two exports of the
    same approvals on two days differ only in their dates."""
    return DATE.sub("[date]", path.read_text(encoding="utf-8", errors="replace"))


def export(copy: Path, screen: Any, results: Path, *,
           stata_exe: str | None = None) -> tuple[str | None, str]:
    """The export of the approved blocks with no repair, and its copy in
    <results>/proposed.do. It gives (the file name or None, the export
    status in words).

    CHANGED (2026-10-29, evaluation landing): the proposed.do of an earlier
    start goes first, so a failed export leaves no old proposal for the
    judge. When Stata passes the do-file and the publication stops because
    Programs of the copy already holds a do-file of that name from an
    earlier start, proposed.do is that do-file when it is the same (its
    dates aside), else the new do-file in Work. The export words say so.
    Before, a second export of a copy gave no proposed.do."""
    file_retry.remove(results / PROPOSED_FILE)
    before = _export_runs(copy)
    status = export_run.run(copy, screen, stata_exe=stata_exe, repair=False)
    if status == INTERRUPTED:
        # export_run keeps its drafts and gives 130 after a Ctrl-C.
        raise KeyboardInterrupt
    new = sorted(_export_runs(copy) - before)
    events = _events(question_index.harmonization_folder(copy) / "full-test-run"
                     / new[-1]) if new else []
    source = None
    for item in events:
        for key in ("path", "candidate"):
            found = item.get(key)
            if isinstance(found, str) and _inside(Path(found), copy):
                source = Path(found)
    published = next((Path(item["path"]) for item in events
                      if item.get("event") == "published"
                      and isinstance(item.get("path"), str)
                      and _inside(Path(item["path"]), copy)), None)
    source = published or source
    checked = next((item.get("status") for item in reversed(events)
                    if item.get("event") == "verification_finished"), None)
    held = (_held_program(source, copy)
            if status == 1 and source is not None and checked == "passed" else None)
    if held is not None:
        same = _undated(held) == _undated(source)
        results.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(held if same else source, results / PROPOSED_FILE)
        return PROPOSED_FILE, EXPORT_HELD_SAME if same else EXPORT_HELD_OTHER
    if status == 1 or source is None:
        line = screen.last_stop or EXPORT_NO_FILE
        return None, (EXPORT_STOPPED.format(line=line) if status == 1 else EXPORT_NO_FILE)
    results.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, results / PROPOSED_FILE)
    last = next((item["event"] for item in reversed(events)
                 if item.get("event") in EXPORT_WORDS), None)
    if last == "needs_attention" and checked == "unavailable":
        last = "unavailable"
    return PROPOSED_FILE, EXPORT_WORDS.get(last or "", EXPORT_NO_FILE)


# ---------------------------------------------------------------------------
# the driver
# ---------------------------------------------------------------------------


def _record(survey: str, started: str) -> dict[str, Any]:
    return {
        "survey": survey, "started_utc": started, "ended_utc": None,
        "exit": None, "stop": None,
        "requests": {"doc_map": {"reserved": 0, "used": 0},
                     "run": {"reserved": 0, "used": 0}},
        "tokens": {"input": 0, "output": 0},
        "decisions": {"approved": 0, "skipped": 0},
        "unknown_prompts": [], "proposed_do": None, "export": None,
    }


def _stop(record: dict[str, Any], kind: str, line: str) -> None:
    record["stop"] = {"kind": kind, "line": line}


def run(copy: Path | str, results: Path | str, requests_left: int, *,
        screen: Any = None, runner_factory: Callable | None = None,
        map_step: doc_map_step.Step | None = None,
        stata_exe: str | None = None) -> int:
    """The steps of one survey. It gives the exit code and writes eval.json
    (and run-index.json after a run) into ``results``. ``runner_factory``
    and ``map_step`` are the model runner and the doc map step of a test;
    None gives the live ones."""
    copy = Path(copy).absolute()
    results = Path(results).absolute()
    screen = screen if screen is not None else eval_screen.AnswerScreen()
    record = _record(copy.name, _now())
    code = STOPPED
    try:
        with payload_builder.leaving_out_unreadable():
            code = _steps(copy, results, int(requests_left), screen, record,
                          runner_factory=runner_factory, map_step=map_step,
                          stata_exe=stata_exe)
    except KeyboardInterrupt:
        code = INTERRUPTED
        _stop(record, "interrupted", INTERRUPTED_LINE)
        screen.mark("flag", INTERRUPTED_LINE, whole=True)
    except Exception as error:  # noqa: BLE001 - one survey, then the batch goes on
        code = STOPPED
        line = ERROR_LINE.format(name=type(error).__name__)
        _stop(record, "error", line)
        screen.mark("fail", line, whole=True)
    record["exit"] = code
    record["unknown_prompts"] = list(getattr(screen, "unknown", []))
    record["ended_utc"] = _now()
    _write_json(results / EVAL_FILE, record)
    return code


def _steps(copy: Path, results: Path, left: int, screen: Any, record: dict[str, Any],
           *, runner_factory: Callable | None, map_step: doc_map_step.Step | None,
           stata_exe: str | None) -> int:
    # 1. The guard.
    if not in_copies(copy):
        line = GUARD_LINE.format(folder=copy)
        _flag(screen, "fail", line)
        _stop(record, "refused", line)
        return REFUSED
    # 2. Prep.
    if not prep_done(copy):
        line = PREP_LINE.format(survey=copy.name)
        _flag(screen, "fail", line)
        _stop(record, "refused", line)
        return REFUSED
    screen.box(f"GLD HARMONIZATION · {copy.name} · evaluation")
    # 3. The start check, as after the yes of the plan page
    # (harmonize._confirm_yes and continue_with_run).
    try:
        confirmation, change = plan_choices.save_current_dataset(copy)
    except plan_choices.DatasetError as error:
        line = " ".join(str(error).split())
        _flag(screen, "fail", line)
        _stop(record, "error", line)
        return STOPPED
    if change is not None:
        run_start.record_dataset(copy, change)
    start = run_start.check(copy, screen, confirmation,
                            codes=schema_catalog.AGENT_CODES)
    if start is None:
        _stop(record, "answer", screen.last_stop or START_LINE)
        return STOPPED
    # 4. The fit check. The preview writes no file.
    step = map_step if map_step is not None else new_map_step()
    built = counted_step(step)
    plan = doc_map_step.preview(copy)
    reserved_map, reserved_run = map_reservation(plan, step), run_reservation()
    record["requests"]["doc_map"]["reserved"] = reserved_map
    record["requests"]["run"]["reserved"] = reserved_run
    if reserved_map + reserved_run > left:
        line = LIMIT_LINE.format(need=reserved_map + reserved_run, left=left)
        _flag(screen, "flag", line)
        _stop(record, "limit", line)
        return LIMIT
    # 5. The doc map: the lines of the plan page name the paid map
    # (Step.named), then the map runs before the first find.
    for text, _paid in doc_map_step.page_lines(copy, step):
        screen.line(text)
    doc_map_step.before_finds(copy, screen, step)
    record["requests"]["doc_map"]["used"] = sum(
        int(getattr(getattr(adapter, "budget", None), "used", 0) or 0)
        for adapter in built)
    # 6. The run.
    started = _now()
    status = survey_run.run(copy, screen=screen, ask=screen.answer,
                            confirmation=confirmation, start=start,
                            runner_factory=runner_factory, end_review=False)
    usage = run_usage(copy, started)
    record["requests"]["run"]["used"] = usage["requests"]
    record["tokens"] = {"input": usage["input"], "output": usage["output"]}
    if status == survey_run.INTERRUPTED:
        _stop(record, "interrupted", INTERRUPTED_LINE)
    elif status == 1 and screen.gateway is not None:
        _stop(record, "gateway", screen.gateway)
    elif status == survey_run.REVIEW_PENDING:
        _stop(record, "pause", screen.last_stop or RUN_LINES[status])
    elif status == survey_run.STOPPED:
        _stop(record, "answer", screen.last_stop or RUN_LINES[status])
    elif status != 0:
        _stop(record, "error", screen.last_stop or RUN_LINES[1])
    # 7. The files: the export, the drafts, run-index.json.
    if status == 0:
        # A fault of the export never changes the exit code of the run.
        try:
            record["proposed_do"], record["export"] = export(copy, screen, results,
                                                             stata_exe=stata_exe)
        except Exception as error:  # noqa: BLE001 - the run ended, so exit 0 stays
            record["export"] = EXPORT_STOPPED.format(
                line=ERROR_LINE.format(name=type(error).__name__))
    else:
        record["export"] = NOT_EXPORTED
    index = build_index(copy, confirmation, results)
    _write_json(results / INDEX_FILE, index)
    record["decisions"] = {
        "approved": sum(entry["decision"] == "approved" for entry in index.values()),
        "skipped": sum(entry["decision"] == "skipped" for entry in index.values())}
    if status == survey_run.INTERRUPTED:
        return INTERRUPTED
    return DONE if status == 0 else STOPPED


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("copy", type=Path, help="the copy of the survey, in copies")
    parser.add_argument("--results", type=Path, required=True,
                        help="the results folder of the survey")
    parser.add_argument("--requests-left", type=int, required=True,
                        help="the requests that the batch has left")
    parser.add_argument("--plain", action="store_true",
                        help="the plain screen (always on here)")
    args = parser.parse_args(argv)
    # The batch sends the screen to a log file. On Windows the pipe has the
    # code page of the system, so a character that it lacks is replaced and
    # no line is lost.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure):
        try:
            reconfigure(errors="replace")
        except (OSError, ValueError):
            pass
    return run(args.copy, args.results, args.requests_left,
               runner_factory=RUNNER_FACTORY)


__all__ = ["DONE", "INTERRUPTED", "LIMIT", "REFUSED", "STOPPED", "build_index",
           "draft_block", "export", "main", "run", "run_reservation"]


if __name__ == "__main__":
    sys.exit(main())
