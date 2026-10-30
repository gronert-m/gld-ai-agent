"""The questions after the plan page's yes and before any paid step.

Added (2026-10-01, B4a item 6). harmonize.continue_with_run and
harmonize.continue_with_section call ``check`` after the yes of the plan
page. A direct call of survey_run.run or section_run.run (the tests)
asks nothing.

The questionnaire question. Owner, 2026-10-01: "Can we add a
questionnaire checker -- that if there is multiple questionnaires, we
should flag that in the beginning of harmonization and say, there are
multiple questionnaires, please confirm they will be used?", and
"separate prompt". With two or more questionnaire files
(questionnaire_set.read_set), the run names the count and the pages,
names each copy that it attaches once, and asks for a typed yes. "yes"
in any case goes on. Any other answer and the end of input stop the run
before any paid step, and the page says how to leave a file out. An
empty line shows the prompt again. CHANGED (2026-10-27, check audit): the
run saves a yes for the exact set of files, so the question comes again
only when the set changes, and the answer "leave out <file name>" moves
that file into the Archive folder of its Doc/Questionnaires folder. Before,
the run kept no memory of an earlier yes, so the question came on every run
of a command. Owner, 2026-10-26: "Stop being so anal".

CHANGED (2026-10-01, B4a item 3): the rebuild question. Owner (the
investigation fix 3, approved with "yes approve"): "when a saved payload
no longer loads (a code update, a new file in Doc/Questionnaires, a new
prep run), the run names the agent and the cause before any paid find",
and "asks for a typed yes". The approved default: "no carry-over of
approvals after a code update". After the questionnaire question, the
check reads the saved run (resume_scan.scan). Each agent whose saved
payload no longer loads gets one line with its cause and the number of
decided cards that the rebuild does not reuse. "yes" goes on, and the run
rebuilds those agents only. Any other answer and the end of input stop
the run before any paid step and keep the saved work. ``StartCheck`` then
holds the agents to rebuild and the scan, so the run can say "replaying,
free" (item 1) and can stop when another payload stops loading during the
run (decision D8).

CHANGED (2026-10-02, document access): a survey whose questionnaire PDFs
are not attached (the attach rule of document_access) gets the words
QUESTIONNAIRE_LEAD_LISTED. The typed yes stays, because a questionnaire of
another survey still misleads the agent when it is only listed.
CHANGED (2026-10-27, check audit): a bad GLD_ATTACH_MAX_PAGES gives one
flag line here, and the run uses the default of 25 pages. It stopped the
run before. Owner, 2026-10-26: "Stop being so anal".

CHANGED (2026-10-02, benchmarks): after the rebuild question, the benchmark
questions of benchmark_tools.start. Owner, 2026-10-02: "we need to give the
agent a WDI agent tool, like it can use the ILOStat and WDI to look up values
for population, etc...unemployment rates for a given year, etc.." and "ok do
it". When Work/harmonization/benchmarks.json is missing or holds no
population, the run asks the fetch question and fetches on a yes (a free web
call, which writes benchmarks.json). A no, the end of input and a failed
fetch print one line, and the run goes on. Then the look-up question comes
once. Neither question stops the run.

CHANGED (2026-10-03, compare): the look-up question is gone. Owner,
2026-10-03: "ok pls remove the part where it asys "agents may look up WDI and
ILOSTAT values for GHA" we dont care no need for permission". The fetch
question also comes when the last fetch had a failed request.

CHANGED (2026-10-03, retry question): after the benchmark questions, the
retry question. Owner, 2026-10-03, to the question "should a run ask 'The
DEM find failed. Run it again? (billable)' at the start, so a failed find
can be retried without --fresh?": "yes". Since the hotfix (600b290), a
rerun fills the cards of a failed find only from a saved find, and [s]
runs no find. So a find that failed with no saved result had no retry
except --section <agent> --fresh. confirm_retry lists each agent of
resume_scan.failed_finds with the reason that its card holds, then one
billable line, then "Type yes to run these finds again (Enter skips): ".
A yes puts the agents in ``StartCheck.retry``, and the pre-pass of each
agent runs its find (for LS, the questionnaire read) and fills the cards.
Enter, any other answer and the end of input print one dim line; nothing
runs, the cards stay, and the run goes on.

CHANGED (2026-10-27, from the comparison to the run): the retry asks no
question. The owner's answer of 2026-10-26: a failed find runs again with
no second question, because the one yes at the start of the run covers it.
confirm_retry shows the same lines with one dim line in place of the
prompt (RETRY_COVERED), and every listed find runs again.

CHANGED (2026-10-16, resume change): the rebuild question is the resume
question. Owner, 2026-10-15: "when i stop the harmoization run... small
things would stop it from resuming... It should not make that decision,
instead, it should flag and say, something has changed... mention what file
changed exactly... Then, ask the human user... should we still continue from
where we left off?". He approved the screen: "Yes that looks good, but its
nice to have some white space though... Like the action ones should have a
yellow? like type to conitnue shouldnt be white, but consistent non-white
color across all". The action color is theme.QUESTION_COLOR (cyan), the one
color of every question. The screen (confirm_rebuild) starts with one flag
block in yellow. The block names each change exactly (resume_change.detect):
the file, the prep run with its date and row counts, or the variables of the
labels or of the rules. Then it counts the decided cards. The question and
the Type line follow in the action color, with the blank lines of the
approved screen. The answers:

* yes (ui.is_yes): code builds the inputs again for free and keeps every
  decided card. The run checks each decided card again for free
  (section_run, the carry of saved work). No model call.
* fresh: the rebuild of before, for the stale agents only, with the
  billable notice of before (REBUILD_LEAD and rebuild_lines).
* any other answer, an empty line and the end of input: the run stops
  before any paid step and keeps the saved work. A run with no keyboard
  (the mailbox) gets the end of input, so it stops.

Each answer goes in the start log (runlog kind "start", start_log.jsonl in
Work/harmonization) with its list of changes, and in one card event
resume_answer (card_log.append_event). Before, no record kept the answer
(the restriction audit, IN-14).

No model call happens here. The only network call is the benchmark fetch
after its yes. The file writes are that fetch, the start log and the card
log.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import textwrap
from typing import Any, Iterable

import benchmark_tools
import document_access
import payload_builder
import plan_page
import progress
import questionnaire_set
import resume_scan
import session_limits
# CHANGED (2026-10-15, reply style): every yes question takes the one
# yes rule of ui.is_yes (y, yes, yeah, sure, ok and the others). Owner,
# 2026-10-15: "make sure that yes, y, yeah, yup, etc. is recognized".
import ui  # Codes/readiness, through plan_page
# CHANGED (2026-10-16, resume change): the exact changes of the resume
# question, and the records of its answer.
import card_log
import resume_change
import runlog  # Codes/readiness, through plan_page

QUESTIONNAIRE_LEAD = ("{count} questionnaire files go to every find ({pages}). "
                      "Confirm that they all belong to {survey}.")
QUESTIONNAIRE_LEAD_LISTED = ("{count} questionnaire files are listed for every "
                             "agent ({pages}). Confirm that they all belong to "
                             "{survey}.")
# CHANGED (2026-10-27, check audit): the questionnaire question remembers
# its yes for the same files, and "leave out <file name>" sets one file
# aside. Before, the question came on every run, a run with no keyboard (the
# mailbox) stopped here each time, and a file left the set only when the
# person moved it. Owner, 2026-10-26: "Stop being so anal", and his rule
# "checks flag, never block".
QUESTIONNAIRE_PROMPT = ("Type yes to use all {count} files, or leave out <file "
                        "name> to set one aside; any other answer stops the "
                        "run. ")
STOPPED = "The run stopped before any paid step."
LEAVE_OUT = ("To leave a file out, type leave out <file name>, or move the file "
             "out of these folders and run the command again:")
# The record of the yes, in Work/harmonization. It holds the survey-relative
# path and the sha256 of each kept file, never a file's content.
CONFIRMED_NAME = "questionnaires_confirmed.json"
QUESTIONNAIRES_KEPT = ("You confirmed these {count} questionnaire files on {day}, "
                       "so no question comes.")
LEAVE_OUT_WORDS = "leave out"
# The answer "leave out <file name>", in any case and with any spaces.
_LEAVE_OUT = re.compile(r"^\s*leave\s+out\s+(?P<name>\S.*?)\s*$", re.I)
LEFT_OUT = "{name} moved to {folder}. The run leaves it out."
LEAVE_OUT_UNKNOWN = ("No questionnaire file has the name {name}. Type a name "
                     "from the list of the plan page.")
LEAVE_OUT_FAILED = "{name} could not move ({reason}), so nothing changed."
ARCHIVE_FOLDER = "Archive"
# CHANGED (2026-10-01, B4a item 3): the texts of the rebuild question.
# CHANGED (2026-10-16, resume change): REBUILD_LEAD and rebuild_lines are
# the billable notice after the answer fresh. The prompt "Type yes to
# rebuild and run them again; any other answer stops the run." is gone: the
# resume question asks with resume_change.prompt.
REBUILD_LEAD = ("The saved work of {agents} no longer loads, so {its} find "
                "and fill run again (billable):")
STOPPED_KEPT = ("The run stopped before any paid step. The saved work was "
                "kept.")
# CHANGED (2026-10-16, resume change): REBUILD_PROMPT is the fixed start of
# the prompt of the resume question (resume_change.PROMPT), so a check that
# the question came, or did not come, still finds it. It was "Type yes to
# rebuild and run them again; any other answer stops the run. ".
REBUILD_PROMPT = resume_change.PROMPT.split("{what}")[0]
# CHANGED (2026-10-16, resume change): the first line of the flag block of
# the resume question, and its three answers.
RESUME_FLAG = "Something changed since you stopped."
YES, FRESH, STOP = "yes", "fresh", "stop"
RESUME_QUESTION = "resume"
# CHANGED (2026-10-03, retry question): the billable line, the prompt (the
# form "Type yes to <verb> (Enter skips):" of the prep screens) and the one
# dim line of an answer other than yes. The lead line and the agent lines
# come from resume_scan (retry_lead, FailedFind.line).
RETRY_COST = ("Billable: {sessions} of at most {limit} requests{each}, then "
              "the fill of {its} cards.")
RETRY_PROMPT = "Type yes to run these finds again (Enter skips): "
RETRY_SKIPPED = "No find runs again. The cards of the failed finds stay."
# CHANGED (2026-10-27, from the comparison to the run): the retry asks no
# question. The yes at the start of the run covers it, and this line says
# so in place of RETRY_PROMPT. Owner, 2026-10-26, on the retry question: a
# failed find runs again with no second question, because the one yes at
# the start of the run covers it. RETRY_PROMPT and RETRY_SKIPPED stay for
# the tests that check that the question no longer comes.
RETRY_COVERED = ("{these} {verb} again now with no question. The yes at the "
                 "start of the run covers {it}.")


@dataclass(frozen=True)
class StartCheck:
    """What the person confirmed before the run starts.

    CHANGED (2026-10-01, B4a items 1 and 3): ``rebuild`` holds the codes
    of the agents whose saved payload the person agreed to rebuild, and
    ``scan`` is the saved run (resume_scan.ResumeScan). None keeps the
    old behavior of a direct call.

    CHANGED (2026-10-03, retry question): ``retry`` holds the codes of the
    agents whose failed find the person agreed to run again."""

    rebuild: frozenset[str] | None = None
    scan: Any = None
    retry: frozenset[str] = frozenset()
    # CHANGED (2026-10-16, resume change): ``carry`` holds the stale agents
    # whose saved work the run keeps after a yes to the resume question
    # (section_run, the carry). Empty after fresh: the rebuild of before.
    # ``old_rules`` names the variables whose GLD rules changed, so their
    # kept cards get the note "made under the old rules".
    carry: frozenset[str] = frozenset()
    old_rules: frozenset[str] = frozenset()


def _answer(screen: plan_page.Screen, prompt: str) -> str | None:
    """One answer without its end spaces, or None at the end of input.
    An empty line shows the prompt again."""
    while True:
        # CHANGED (2026-10-15, reply style): the question color of
        # theme.py (cyan). It was bold, the default of Screen.ask.
        answer = screen.ask(prompt, color=plan_page.theme.QUESTION_COLOR)
        if answer is None:
            screen.end_prompt_line()
            screen.asking = False
            return None
        if answer.strip():
            return answer.strip()


def _flag(screen: Any, text: str, *, kind: str = "flag") -> None:
    """One flag line (or a done line), folded under its first letter
    (Screen.mark_wrapped). A screen of a test with only mark() gets the
    whole text on one line. Added (2026-10-27, check audit)."""
    folded = getattr(screen, "mark_wrapped", None)
    if callable(folded):
        folded(kind, text, whole=kind == "flag")
    else:
        screen.mark(kind, text, whole=kind == "flag")


def _stop(screen: plan_page.Screen, folders: Iterable[Path]) -> None:
    """The stop lines of the questionnaire question."""
    screen.mark("flag", STOPPED, whole=True)
    screen.line(LEAVE_OUT)
    for folder in folders:
        screen.dim(plan_page.durable(str(folder)), 4)


def _set_identity(held: Any) -> list[dict[str, str]]:
    """The kept files of a questionnaire set, as the record of a yes holds
    them: the survey-relative path and the sha256 of each file."""
    return sorted(({"ref": str(item.ref), "sha256": str(item.sha256)}
                   for item in held.files),
                  key=lambda item: item["ref"].casefold())


def confirmed_path(survey: Path | str) -> Path:
    """Work/harmonization/questionnaires_confirmed.json of the survey.
    Nothing is created here."""
    return card_log.harmonization_root(survey) / CONFIRMED_NAME


def confirmed_day(survey: Path | str, held: Any) -> str | None:
    """The day of the yes for exactly this set of files ("2026-10-27"), or
    None when no yes holds these files. A record that cannot be read
    counts as no yes. Added (2026-10-27, check audit)."""
    try:
        import json  # noqa: PLC0415

        record = json.loads(confirmed_path(survey).read_text(encoding="utf-8"))
        same = isinstance(record, dict) and record.get("files") == _set_identity(held)
    except Exception:  # noqa: BLE001 - no readable yes means the question comes
        return None
    if not same:
        return None
    day = str(record.get("confirmed_at_utc") or "")[:10]
    return day or "an earlier run"


def _remember_yes(survey: Path, held: Any) -> None:
    """Save the record of a yes for this set of files. A write that fails
    never stops the run: the question comes again on the next run."""
    import json  # noqa: PLC0415
    import os  # noqa: PLC0415
    from datetime import datetime, timezone  # noqa: PLC0415

    try:
        target = confirmed_path(survey)
    except Exception:  # noqa: BLE001 - no Work folder: the question comes again
        return
    temporary = target.with_name(f".{CONFIRMED_NAME}.{os.getpid()}.tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(json.dumps({
            "schema_version": "1.0",
            "survey": Path(survey).resolve().name,
            "confirmed_at_utc": datetime.now(timezone.utc).isoformat(),
            "files": _set_identity(held),
        }, indent=2), encoding="utf-8")
        os.replace(temporary, target)
    except Exception:  # noqa: BLE001 - a record that can stop a run is worse than none
        try:
            temporary.unlink()
        except OSError:
            pass


def _free_target(folder: Path, name: str) -> Path:
    """``folder/name``, or ``folder/<stem>-2<suffix>`` and so on when the
    name is taken. A file is never overwritten."""
    target = folder / name
    number = 2
    while target.exists() or target.is_symlink():
        target = folder / f"{Path(name).stem}-{number}{Path(name).suffix}"
        number += 1
    return target


def leave_out(held: Any, name: str) -> tuple[list[tuple[str, Path]], str | None]:
    """Move the questionnaire file ``name`` into the Archive folder of its
    own Doc/Questionnaires folder, with each copy of it that the set
    attaches once and each file of the same name in the other
    Doc/Questionnaires folders of the survey. No check and no find reads an
    Archive folder. A name that is taken there gets a number, and no file
    is deleted or overwritten.

    It returns each moved name with its archive folder, and the problem
    when no file moved (an unknown name, or a move that failed). Added
    (2026-10-27, check audit)."""
    import file_retry  # noqa: PLC0415

    wanted = " ".join(str(name).split()).strip().strip("\"'").casefold()
    chosen = next((item for item in held.files
                   if item.name.casefold() == wanted
                   or str(item.ref).casefold() == wanted), None)
    if chosen is None:
        return [], LEAVE_OUT_UNKNOWN.format(name=name)
    names = {chosen.name.casefold()} | {
        copy.name.casefold() for copy in held.duplicates
        if copy.kept_ref == chosen.ref}
    moved: list[tuple[str, Path]] = []
    for folder in held.folders:
        try:
            files = sorted(path for path in Path(folder).iterdir() if path.is_file())
        except OSError:
            continue
        for path in files:
            if path.name.casefold() not in names:
                continue
            archive = path.parent / ARCHIVE_FOLDER
            try:
                archive.mkdir(exist_ok=True)
                file_retry.rename(path, _free_target(archive, path.name))
            except OSError as error:
                reason = " ".join(str(getattr(error, "strerror", None)
                                      or type(error).__name__).split())
                if not moved:
                    return [], LEAVE_OUT_FAILED.format(name=path.name, reason=reason)
                continue
            moved.append((path.name, archive))
    if not moved:
        return [], LEAVE_OUT_UNKNOWN.format(name=name)
    return moved, None


def confirm_questionnaires(survey: Path, screen: plan_page.Screen) -> bool:
    """The questionnaire question. True when the run goes on: one file or
    none, a set that an earlier yes holds, or a typed yes.

    CHANGED (2026-10-27, check audit): a yes is saved for the exact set of
    files (questionnaires_confirmed.json in Work/harmonization), so the
    question comes again only when a file is new, gone or changed. The
    answer "leave out <file name>" moves that file into the Archive folder
    of its Doc/Questionnaires folder (leave_out), and the question shows
    again for the files that stay. With fewer than two files left, the run
    goes on. Any other answer and the end of input stop the run, as before.
    Owner, 2026-10-26: "Stop being so anal"."""
    survey = Path(survey)
    while True:
        held = questionnaire_set.read_set(survey)
        if held.count < 2:
            return True
        day = confirmed_day(survey, held)
        if day is not None:
            screen.blank()
            screen.dim(QUESTIONNAIRES_KEPT.format(count=held.count, day=day))
            return True
        view = document_access.plan_view(survey, held)
        lead = QUESTIONNAIRE_LEAD_LISTED if view.listed else QUESTIONNAIRE_LEAD
        screen.blank()
        screen.mark("flag", lead.format(
            count=held.count, pages=progress.count(held.pages, "page"),
            survey=Path(survey).name), whole=True)
        copy_line = plan_page.COPY_LINE_LISTED if view.listed else plan_page.COPY_LINE
        for copy in held.duplicates:
            screen.dim(copy_line.format(
                name=copy.name, kept=copy.kept_name, how=copy.how), 4)
        answer = _answer(screen, QUESTIONNAIRE_PROMPT.format(count=held.count))
        if answer is not None and ui.is_yes(answer):
            _remember_yes(survey, held)
            return True
        asked = _LEAVE_OUT.match(answer or "")
        if asked is not None:
            moved, problem = leave_out(held, asked.group("name"))
            if problem is not None:
                _flag(screen, problem)
            for name, folder in moved:
                _flag(screen, LEFT_OUT.format(
                    name=name, folder=plan_page.durable(str(folder))), kind="done")
            continue
        _stop(screen, held.folders)
        return False


def rebuild_lines(scan: resume_scan.ResumeScan) -> list[str]:
    """One line per stale agent: its cause, and the decided cards that
    the rebuild does not reuse."""
    lines: list[str] = []
    for agent in scan.stale_agents():
        stale = agent.first_stale()
        line = f"{agent.code}: {stale.text if stale is not None else resume_scan.cause_text(None)}"
        held = agent.stale_decided
        if held > 0:
            line += (f"; {progress.count(held, 'decided card')} "
                     f"{'is' if held == 1 else 'are'} not reused")
        lines.append(line)
    return lines


def _wrapped(screen: plan_page.Screen, text: str, indent: int,
             color: str | None = None) -> None:
    """One line of the resume question, folded at the line limit. A path
    stays whole."""
    pieces = textwrap.wrap(text, plan_page.LINE_LIMIT - indent,
                           break_long_words=False, break_on_hyphens=False) or [text]
    for piece in pieces:
        screen.line(screen.c(color, piece) if color else piece, indent)


def choice_of(answer: str | None) -> str:
    """yes (ui.is_yes), fresh, or stop for any other answer, an empty line
    and the end of input (None)."""
    if answer is None or not answer.strip():
        return STOP
    if ui.is_yes(answer):
        return YES
    if ui.yes_text(answer) == FRESH:
        return FRESH
    return STOP


def record_answer(survey: Path | None, choice: str, answer: str | None,
                  changes: resume_change.ChangeSet,
                  screen: plan_page.Screen | None = None) -> None:
    """One entry in the start log and one card event resume_answer, with
    the answer and the changes (Added 2026-10-16, resume change). The
    records hold the answer word, the typed answer, the agents, the counts,
    the files and the variable names, never a data value. A record that
    cannot be written never stops the run: the card log gives one dim line."""
    if survey is None:
        return
    survey = Path(survey)
    records = changes.records()
    typed = None if answer is None else answer.strip()[:200]
    run_id = None
    try:
        log = runlog.RunLog(card_log.harmonization_root(survey), "start",
                            survey.resolve().name)
        run_id = log.run_id
        log.record("start_answer", actor="person" if answer is not None else "pipeline",
                   outcome="done" if choice != STOP else "declined",
                   question=RESUME_QUESTION, answer=choice, typed=typed,
                   agents=list(changes.agents), decided=changes.decided,
                   left_off=changes.left_off, old_rules=list(changes.old_rules),
                   changes=records)
    except Exception:  # noqa: BLE001 - a log that can stop a run is worse than none
        pass
    variable = changes.left_off
    agent = None
    try:
        if variable is None and changes.agents:
            variable = resume_scan.payload_variables(changes.agents[0])[0]
        agent = next((code for code in changes.agents
                      if variable in resume_scan.payload_variables(code)), None)
    except Exception:  # noqa: BLE001 - the event names the first agent
        agent = None
    if not variable:
        return
    event = card_log.make_event(
        survey_id=card_log.survey_id(survey),
        run_id=run_id or runlog.new_run_id(),
        agent=agent or (changes.agents[0] if changes.agents else card_log.UNKNOWN_AGENT),
        variable=variable, event="resume_answer", actor="person",
        payload={"answer": choice, "how": "typed" if answer is not None else "no answer",
                 "agents": list(changes.agents), "decided": changes.decided,
                 "changes": records})
    if not card_log.append_event(survey, event) and screen is not None:
        screen.dim(card_log.FAILED_LINE)


def record_dataset(survey: Path | str, change: dict[str, Any]) -> None:
    """One start-log entry for a yes that wrote the record of the assembled
    dataset again (Added 2026-10-18, dataset record). The entry holds the
    reason ("changed", "missing" or "moved") and the old and new sha256 and
    bytes, never a data value. A record that cannot be written never stops
    the run."""
    try:
        survey = Path(survey)
        log = runlog.RunLog(card_log.harmonization_root(survey), "start",
                            survey.resolve().name)
        log.record("dataset_record", why=change.get("why"),
                   old=change.get("old"), new=change.get("new"))
    except Exception:  # noqa: BLE001 - a log that can stop a run is worse than none
        pass


def ask_resume(scan: resume_scan.ResumeScan, screen: plan_page.Screen, *,
               survey: Path | str | None = None, confirmation: Any = None
               ) -> tuple[str, resume_change.ChangeSet | None]:
    """The resume question (Added 2026-10-16, resume change). (yes, None)
    with no stale agent. Else the answer (yes, fresh or stop) and the
    changes.

    The layout of the approved screen: a blank line, the flag line, a blank
    line, the flag block (each change on its own line, then the decided
    cards), a blank line, the question and its lines, a blank line, the
    Type line. The flag block is yellow, the question and the Type line are
    in the action color (theme.QUESTION_COLOR). A plain screen prints the
    same lines with no color. With ``survey`` the changes are exact
    (resume_change.detect); a scan alone gives the cause of each agent
    (resume_change.from_scan)."""
    stale = scan.stale_agents()
    if not stale:
        return YES, None
    try:
        changes = (resume_change.detect(survey, scan, confirmation=confirmation)
                   if survey is not None else resume_change.from_scan(scan))
    except Exception:  # noqa: BLE001 - the words of each cause
        changes = resume_change.from_scan(scan)
    flags, question, prompt = resume_change.screen_lines(changes)
    color = plan_page.theme.QUESTION_COLOR
    screen.blank()
    screen.mark("flag", RESUME_FLAG, whole=True)
    screen.blank()
    for line in flags:
        _wrapped(screen, line, 4, "y")
    screen.blank()
    for number, line in enumerate(question):
        _wrapped(screen, line, 2, color if number == 0 else None)
    screen.blank()
    answer = screen.ask(("  " if screen.styled else "") + prompt, color=color)
    if answer is None:
        screen.end_prompt_line()
        screen.asking = False
    choice = choice_of(answer)
    record_answer(Path(survey) if survey is not None else None, choice, answer,
                  changes, screen)
    if choice == FRESH:
        count = len(stale)
        screen.blank()
        screen.mark("flag", REBUILD_LEAD.format(
            agents=progress.count(count, "agent"),
            its="its" if count == 1 else "their"), whole=True)
        for line in rebuild_lines(scan):
            screen.line(line, 4)
    elif choice == STOP:
        screen.mark("flag", STOPPED_KEPT, whole=True)
    return choice, changes


def confirm_rebuild(scan: resume_scan.ResumeScan,
                    screen: plan_page.Screen, *,
                    survey: Path | str | None = None,
                    confirmation: Any = None) -> str | None:
    """The resume question. "yes" when the run goes on with the saved work
    (no stale agent, or a yes), "fresh" when the stale agents run again
    (billable), and None when the run stops.

    CHANGED (2026-10-16, resume change): it returned True for a yes and
    False for a stop, and a yes rebuilt the stale agents and ran their
    finds and fills again (billable). The rebuild of before is the answer
    fresh now; see ask_resume."""
    choice, _changes = ask_resume(scan, screen, survey=survey,
                                  confirmation=confirmation)
    return None if choice == STOP else choice


def retry_cost(failed: Iterable[resume_scan.FailedFind]) -> str:
    """The billable line of the retry question: the finds (for LS, the
    questionnaire read), their request ceiling, and the fill after them.

    CHANGED (2026-10-05, option B): LS counts as a questionnaire read only
    when it has a document (FailedFind.read). With no document, its find is
    a model find."""
    failed = list(failed)
    codes = [item.code for item in failed]
    reads = sum(bool(getattr(item, "read", False)) for item in failed)
    finds = len(codes) - reads
    parts = []
    if finds:
        parts.append(progress.count(finds, "find"))
    if reads:
        parts.append(progress.count(reads, "questionnaire read"))
    # CHANGED (2026-10-20, find limit): the highest find limit of the failed
    # finds (session_limits.find_requests), 200 for a tier 1 find and 20 for
    # the others. It was MAX_READ_REQUESTS (10) for every find.
    return RETRY_COST.format(sessions=" and ".join(parts),
                             limit=max((session_limits.find_requests(code)
                                        for code in codes),
                                       default=session_limits.MAX_READ_REQUESTS),
                             each=" each" if len(codes) > 1 else "",
                             its="their" if len(codes) > 1 else "its")


def retry_covered(failed: Iterable[resume_scan.FailedFind]) -> str:
    """The line that says that the failed finds run again with no question
    (Added 2026-10-27, from the comparison to the run)."""
    many = len(list(failed)) != 1
    return RETRY_COVERED.format(these="These finds" if many else "This find",
                                verb="run" if many else "runs",
                                it="them" if many else "it")


def confirm_retry(survey: Path, scan: resume_scan.ResumeScan,
                  screen: plan_page.Screen) -> frozenset[str]:
    """The failed finds that run again (Added 2026-10-03, retry question).
    The codes of the agents of resume_scan.failed_finds. With no failed
    find, it prints nothing.

    CHANGED (2026-10-27, from the comparison to the run): it asks no
    question. The flag line, one line per agent and the billable line show
    as before, then one line that says that the yes at the start of the run
    covers the retry (retry_covered). Every listed find runs again. Before,
    the prompt RETRY_PROMPT asked, and an answer other than yes ran nothing.
    Owner, 2026-10-26: a failed find runs again with no second question,
    because the one yes at the start of the run covers it."""
    failed = resume_scan.failed_finds(survey, scan)
    if not failed:
        return frozenset()
    screen.blank()
    screen.mark("flag", resume_scan.retry_lead(failed), whole=True)
    for item in failed:
        screen.line(item.line, 4)
    screen.line(screen.c("y", retry_cost(failed)))
    screen.dim(retry_covered(failed))
    return frozenset(item.code for item in failed)


# CHANGED (2026-10-27, check audit): the start check has the switch of the
# run that leaves an unreadable questionnaire PDF out of the manifest.
@payload_builder.leaving_out_unreadable()
def check(survey: Path | str, screen: plan_page.Screen, confirmation: Any,
          *, codes: Iterable[str], variables: Iterable[str] | None = None
          ) -> StartCheck | None:
    """The questions before any paid step. None stops the run (exit 0).

    Current attempts of ``variables`` can come from a different run mode.
    Their source modes join the rebuild check, but only ``codes`` execute
    finds. Omitted variables default to every variable of those codes.

    CHANGED (2026-10-02, benchmarks): the benchmark questions come last
    (benchmark_tools.start). They never stop the run.

    CHANGED (2026-10-01, B4a item 3): after the questionnaire question,
    the rebuild question names each agent of ``codes`` whose saved
    payload no longer loads, with its cause. The returned StartCheck
    holds those agents and the scan.

    CHANGED (2026-10-03, retry question): the retry question comes after
    the benchmark questions (confirm_retry). It never stops the run. The
    StartCheck holds the agents of its yes.

    CHANGED (2026-10-16, resume change): the rebuild question is the resume
    question (ask_resume). After yes, StartCheck.carry holds the stale
    agents, so the run keeps their saved work; after fresh it is empty, so
    the run rebuilds them as before.

    CHANGED (2026-10-30, datasets left out with no join): when
    assembled.dta leaves datasets out with no join, the first lines give
    one flag line that names them (payload_builder.no_join_flag). It never
    stops the run."""
    survey = Path(survey)
    # CHANGED (2026-10-27, check audit): a bad GLD_ATTACH_MAX_PAGES gives one
    # flag line, and the run uses the default. It stopped the run here with a
    # fail line and STOPPED. Owner, 2026-10-26: "Stop being so anal".
    attach = session_limits.attach_flag()
    if attach is not None:
        _flag(screen, attach)
    # CHANGED (2026-10-30, datasets left out with no join): prep saves
    # assembled.dta when a relevant dataset has no join, and leaves that
    # dataset out. The run names those datasets in one flag line here and
    # goes on. Before, the payload build stopped on such a plan.
    left_out = payload_builder.no_join_flag(survey)
    if left_out:
        _flag(screen, left_out)
    if not confirm_questionnaires(survey, screen):
        return None
    codes = tuple(str(code).upper() for code in codes)
    names = tuple(variables) if variables is not None else tuple(
        name for code in codes for name in resume_scan.payload_variables(code))
    source_codes = resume_scan.source_codes(survey, names)
    scan = resume_scan.scan(survey, confirmation=confirmation,
                            codes=tuple(dict.fromkeys((*codes, *source_codes))),
                            variables=names)
    # CHANGED (2026-10-16, resume change): the resume question, with the
    # exact changes of the survey.
    choice, changes = ask_resume(scan, screen, survey=survey,
                                 confirmation=confirmation)
    if choice == STOP:
        return None
    # CHANGED (2026-10-02, benchmarks): the fetch question and the look-up
    # question. They print at most one line each, and the run goes on.
    # CHANGED (2026-10-03, compare): only the fetch question is left.
    benchmark_tools.start(survey, screen)
    # CHANGED (2026-10-03, retry question): the last question before the
    # first paid step. Owner: "yes".
    # A source mode can require a rebuild warning without being executed:
    # switching to Tier 1 does not rerun an old DEM find, or vice versa.
    executing = resume_scan.ResumeScan(
        tuple(agent for agent in scan.agents if agent.code in codes),
        scan.left_off, scan.all_decided)
    retry = confirm_retry(survey, executing, screen)
    stale = frozenset(item.code for item in scan.stale_agents())
    keep = choice == YES and changes is not None
    return StartCheck(rebuild=stale, scan=scan, retry=retry,
                      carry=stale if keep else frozenset(),
                      old_rules=frozenset(changes.old_rules) if keep else frozenset())


__all__ = [
    "CONFIRMED_NAME",
    "LEAVE_OUT",
    "LEFT_OUT",
    "QUESTIONNAIRES_KEPT",
    "confirmed_day",
    "confirmed_path",
    "leave_out",
    "QUESTIONNAIRE_LEAD",
    "QUESTIONNAIRE_LEAD_LISTED",
    "QUESTIONNAIRE_PROMPT",
    "FRESH",
    "REBUILD_LEAD",
    "REBUILD_PROMPT",
    "RESUME_FLAG",
    "STOP",
    "YES",
    "RETRY_COST",
    "RETRY_COVERED",
    "RETRY_PROMPT",
    "RETRY_SKIPPED",
    "STOPPED",
    "STOPPED_KEPT",
    "StartCheck",
    "ask_resume",
    "check",
    "choice_of",
    "confirm_questionnaires",
    "confirm_rebuild",
    "confirm_retry",
    "rebuild_lines",
    "record_answer",
    "record_dataset",
    "retry_cost",
    "retry_covered",
]
