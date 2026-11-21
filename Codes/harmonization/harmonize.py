"""The entry command of the harmonization block (harmonization-2).

    python3 Codes/harmonization/harmonize.py <survey folder>
    python3 Codes/harmonization/harmonize.py <survey folder> --plain
    python3 Codes/harmonization/harmonize.py <survey folder> --plan-only
    python3 Codes/harmonization/harmonize.py <survey folder> --section <code>
    python3 Codes/harmonization/harmonize.py <survey folder> --fresh
    python3 Codes/harmonization/harmonize.py <survey folder> --export-do
    python3 Codes/harmonization/harmonize.py evaluate --list <file> --requests N

The entry page follows the owner's rulings of 2026-09-26. The command
shows the plan page (plan_page.py) and asks the owner's prompt: "Type
yes to start <survey>, any other responses spawns an agent. ".

CHANGED (2026-09-30, B1 run loop): with no flag, the command runs the whole
survey. Spec R3: "With no flag, `harmonization "<folder>"` runs the whole
survey. The lstatus-only default goes." The plan page shows the run page
(PlanPage with whole_run), and the yes starts survey_run.run().

* Yes (in any case, with the spaces at its ends removed): the command saves
  the assembled dataset shown on the page in
  <Work>/harmonization/plan.json. The same yes then runs the 10 agents of the
  agent table in order (survey_run.py). Each agent builds or loads its
  payload, runs its find (billable, within its request limit) and one fill
  (billable, within its request limit), and shows one card per variable. The
  labor-status agent reads the questionnaire once, builds its find from the
  extract, and fills minlaborage, lstatus and icls_v in one fill (CHANGED
  2026-10-05, option B: with no document, its find is a model find from the
  column index; lstatus had its own model session and one automatic
  revision). Three consecutive no-progress responses stop any session. [a] and [k] move to the next card, end-of-input pauses the review,
  and [s] on a model card opens a conversation with its agent (B4b item 13).
  One summary line ends the run.
  CHANGED (2026-10-26, cards at the end): the 9 agents run their finds and
  fills one after the other with no stop, and all cards come after the last
  agent, in agent order. A later agent uses the proposals of the earlier
  agents where it used their approvals. Each card executes and checks with
  the approvals of the cards before it. Owner, 2026-10-26: "all the
  proposals, all the variable cards would just happen in the end".
  ``--plan-only`` previews this scope, confirms the dataset on yes, and
  stops before building a payload or starting a model. Without an assembled
  dataset on the page, the command prints NO_DATASET, saves nothing and
  exits 1. When prep assembled the dataset but the file is missing, it
  prints MISSING_DATASET (the file and the step to run) in place of
  NO_DATASET.
* An empty line: the prompt shows again. Nothing else happens.
* Any other text: the planning agent opens as a child process, and the
  command waits for it. The planning agent is the prep agent's program
  (readiness_chat.py) with the stage "plan": the prep tools, the prep
  prompt and a note on its role. Its first question is the page in the
  plain form, then the typed text. A Ctrl-C while it runs goes to the
  agent. When the agent ends, the command reads the survey folder
  again, and it shows the page and the prompt again.
* The end of input (a closed pipe): "Nothing ran." before any agent starts.
  After the planning agent ran, it says the harmonization run did not start
  and any completed planning work was kept. Both cases exit 0.
* On Windows, Ctrl-C is reserved for the terminal's copy shortcut and does
  not stop the command. Ctrl-Break is the deliberate stop shortcut. When
  Windows refuses the reservation, one flag line says that Ctrl-C can stop
  the run, and the command starts (CHANGED 2026-10-27, check audit). On other
  systems, Ctrl-C at the initial prompt says "Nothing ran." and exits 130
  with no traceback. After yes, an interruption says that any completed work
  was kept.
* A survey folder that does not exist: the two lines of c104cea, and
  exit 1. A GLD Schema folder with no VAR page: the lines of c104cea,
  and exit 1.

CHANGED (2026-10-01, B4a item 6): after yes, the questionnaire question
comes before any paid step (run_start.py). With two or more files in
Doc/Questionnaires, the run names the count and the pages and asks for a
typed yes. Any other answer and the end of input stop the run with "The
run stopped before any paid step." and exit 0. Owner, 2026-10-01: "please
confirm they will be used?" and "separate prompt". CHANGED (2026-10-27,
check audit): the run keeps the yes for the same files, so the question
comes again only when the files change, and the answer "leave out <file
name>" moves one file into the Archive of its folder.

CHANGED (2026-10-01, B4a items 1 to 3): the page of the whole run lists the
saved work that the run reuses for free and asks "Continue where you left
off at <variable>?". After the questionnaire question, the rebuild question
names each agent whose saved payload no longer loads, with its cause, and
asks for a typed yes before any paid step. A gateway error (HTTP 429, 500,
502, 503 or 504, a connection error or a timeout) stops the run with one
line that names the agent, the step and the status, and the rerun repeats
the interrupted step. Owner (the investigation fixes 1 to 3, approved with
"yes approve"): "Run the command again to retry it."

CHANGED (2026-10-02, benchmarks): after the questionnaire question and the
rebuild question, and before any paid step, run_start asks the benchmark
fetch question (when Work/harmonization/benchmarks.json is missing or holds
no population) and the lookup question of the agents (benchmark_tools.py).
Neither question stops the run. Owner, 2026-10-02: "we need to give the
agent a WDI agent tool" and "ok do it". CHANGED (2026-10-03, compare): the
lookup question is gone (owner: "we dont care no need for permission"), and
the fetch question also comes after a fetch with a failed request.

CHANGED (2026-10-03, retry question): after the benchmark questions,
run_start asks whether to run a failed find again, when an agent has
find_failed cards with no decision and no saved find (for LS, no saved
lstatus extract). One line per agent gives the reason that its card holds,
one line says that it is billable, and the prompt is "Type yes to run these
finds again (Enter skips): ". A yes runs each listed find once (for LS, the
questionnaire read) and fills its cards. Enter, another answer and the end
of input run nothing and keep the cards. With ``--section`` only that agent
counts. ``--plan-only`` lists the agents and asks nothing. Owner,
2026-10-03, to the question "should a run ask 'The DEM find failed. Run it
again? (billable)' at the start, so a failed find can be retried without
--fresh?": "yes".

CHANGED (2026-09-30, GEO section run): ``--section GEO`` runs one section
after the same plan page and the same yes: the GEO payload, one find
session, the trim, one fill session, then one card per GEO variable in
catalog order (section_run.py). CHANGED (2026-10-27, check audit):
``--section`` with ``--plan-only`` shows the page of the section with the
plan-only prompt.

CHANGED (2026-09-30, B1 run loop): ``--section <code>`` runs one agent of
the agent table (SUR, DEM, GEO, EDU, LS, JOB, IND, OCC, WAGE or SEC), for tests
and reruns. ``--section LS`` shows the labor-status page. (CHANGED
2026-10-05, option B: the page of every agent, with the questionnaire read
of LS in its find row.)

--plain, GLD_PLAIN=1 and output to a pipe give the plain form. It has
the same words with no color and no box glyph, and the clock time
before each line.

This path stays Codes/harmonization/harmonize.py, because the launcher
on the laptop calls this file with the full Python path.

The default command may open billable model sessions after yes: the find
and the fill of each agent (for LS, the questionnaire read and the fill),
each within its request limit. (CHANGED 2026-10-05, option B: the lstatus
session is gone.) A session stops after three consecutive no-progress responses. A saved
proposal is executed by the restricted local Python interpreter during
variable review. Final export may test constrained model repairs in guarded
Stata, always against the approved results. The result and checker findings are printed
before the person approves, asks the agent to start another attempt, or
skips. ``--plan-only`` makes no model or network call unless a response other
than yes opens the planning agent.

CHANGED (2026-10-01, gateway sign-in): the command asks which sign-in the
gateway uses before the plan page: "This run will use model tokens. Choose
the sign-in to the gateway: [a] App or [d] Desktop.", after the warning
"App works only on the World Bank network. It does not work outside the
World Bank network, even on the VPN." (Codes/readiness/gateway_sign_in.py).
Owner, 2026-10-01: "it should ask everytime we launch the
harmonization-readiness or prep or harmonization". ``--sign-in app`` or
``--sign-in desktop`` answers with no prompt. With no person at the
keyboard, the setting WB_AUTH_METHOD answers. The answer reaches the
planning agent and every model session through GLD_GATEWAY_SIGN_IN. A
launch with no team name asks nothing, because it cannot make a model call.
``--plan-only`` asks nothing at the start. When an answer other than yes
opens the planning agent, the question comes once, before the agent.

CHANGED (2026-10-02, the fresh run): ``--fresh`` starts the run from
scratch (fresh_run.py). Owner, 2026-10-02: "is there an option to start
harminization from scratch? like repeat the full process", and his go-ahead
"yes --fresh would be good.. put that in the pipeline". Before the sign-in
question and before anything paid, the command shows what it sets aside,
per agent (the approved cards, the saved finds, the saved fills and the
lstatus attempts), and the most requests of a first run. Then it asks:
"Type yes to set the saved run aside and start from scratch". On yes, it
moves the saved run (the folders payloads, sections and variables of
Work/harmonization) to Work/harmonization/archive/<YYYYMMDD-HHMMSS>/ and
says how to undo it. Nothing is deleted, and the request log stays.
CHANGED (2026-10-03, compare): it also moves benchmarks.json, so the fresh
run asks the benchmark fetch question (owner: "when i did the --fresh, the
question of fetching the bencharm rates and population was not asked");
``--section <code> --fresh`` keeps it. Then the run is a first run: the
sign-in question, the plan page, and every find and fill paid again. Any
other answer and the end of input stop with nothing moved (exit 0). ``--section <code>
--fresh`` sets aside the saved work of that agent only, and names the
approved cards of other agents that use its results (decision D4).
``--plan-only --fresh`` shows the same list and moves nothing. At the resume
prompt and at the replay prompt of the whole run, the answer "start fresh"
shows the same list and asks the same typed yes; after the move, the page
shows again as the page of a first run.

CHANGED (2026-10-17, doc map before the find): after the start check and
before the first find or fill, the run makes a missing document map
(doc_map_step.before_finds), once per command, also for --section and
--tier. Owner, 2026-10-17: "ok so before the fill agent starts, it should
check if there is a doc map and if not it runs". The free maps are made at
once. The plan page names a paid map with its most calls, and the yes of the
page covers it, so no other question comes. ``--plan-only`` shows the same
line and runs nothing. main() gives the step (run's ``doc_map``); a direct
call of run() with no step has no map step.

CHANGED (2026-10-27, from the comparison to the run): harmonize-compare
ends on the run page of the target (begin_from_compare). Owner, 2026-10-26:
"running harmonized compare should give me like options to progress to
create a harmonization code for the target survey". The page of the whole
run shows the reuse block of plan_page and asks BEGIN_PROMPT. A yes starts
the whole run in the same process, other text opens the planning agent and
the page shows again, and Enter or the end of input prints NOT_STARTED (exit
0). The sign-in question comes after the yes only when the comparison did
not ask it, so the person answers it at most once. A survey with a saved
run shows the resume page of today. The retry of a failed find asks no
question now (run_start.confirm_retry): the yes of the page covers it, as
the owner decided on 2026-10-26.

CHANGED (2026-11-21, the card list of a finished survey): with no flag, a
survey whose Programs folder holds its do-file with the standard GLD name
is harmonized. This is the only test, and the cards need no decision. Then
the command opens the list of all cards at once, with no plan page, no
question about the questionnaires or the benchmarks, and no model request.
A name or a number opens a card. Enter with no changed decision ends with
exit code 0, and the do-file stays. After a changed decision, Enter runs the
export of today, which replaces the do-file and the data. The answer fresh
asks the typed yes of "start fresh", and after the move the plan page
opens. ``--section``, ``--tier``, ``--plan-only``, ``--fresh`` and
``--export-do`` keep their pages. Owner, 2026-11-16: the command on a
finished survey opens the variable card list at once. Owner, 2026-11-19:
"when a do file has been created is the only requirement, not every
variable card decided", and "dont use again use fresh".

Added (2026-10-29, evaluation): ``evaluate --list <file> --requests N`` runs
the evaluation batch (evaluation_batch.py) on the surveys of the list. It
works on copies of the surveys, so nothing goes into a real survey folder.
For each survey it runs prep (the assembly only), the agents, and a judge
that compares the proposed do-file with the team's do-file. Owner,
2026-10-28: "propose the do file then compare the do file then evaluate…
that should be simple".
"""
from __future__ import annotations

import argparse
import functools
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import plan_choices  # noqa: E402
import plan_page  # noqa: E402
import prep_screen  # noqa: E402  (Codes/readiness, through plan_page)
# CHANGED (2026-10-15, reply style): every yes question takes the one
# yes rule of ui.is_yes (y, yes, yeah, sure, ok and the others). Owner,
# 2026-10-15: "make sure that yes, y, yeah, yup, etc. is recognized".
import ui  # noqa: E402  (Codes/readiness, through plan_page)

GLD_SCHEMA = plan_page.GLD_SCHEMA

# The exit code after a Ctrl-C (the shell rule).
INTERRUPTED = 130
INTERRUPTED_AFTER_CONFIRMATION = (
    "The harmonization run was interrupted. Any completed work was kept."
)
# CHANGED (2026-09-30, B1 run loop): the two texts name the harmonization
# run, not labor status. Spec R8: "Change every text that names one payload
# or labor status as the run."
PLANNING_ONLY = (
    "The harmonization run did not start. Any completed planning-agent work "
    "was kept."
)
INTERRUPTED_AFTER_PLANNING = (
    "The command was interrupted before the harmonization run started. Any "
    "completed planning-agent work was kept."
)

NOTHING_RAN = "Nothing ran."
WINDOWS_HINT = ('If Windows asks "Terminate batch job (Y/N)?", type y. '
                "The run has already stopped.")
# CHANGED (2026-10-27, check audit): the one flag line when Windows does not
# reserve Ctrl-C for copying. The command starts. Before, it ended with
# "harmonization did not start." Owner, 2026-10-26: "Stop being so anal",
# and his rule "checks flag, never block".
CTRL_C_FLAG = ("Windows could not reserve Ctrl-C for copying, so Ctrl-C can "
               "stop this run.")

# The line of a yes when the page shows no assembled dataset.
NO_DATASET = ("There is no assembled dataset to confirm, so nothing was "
              "saved.")

# Added (2026-10-18, dataset record): the one flag line of a yes that wrote
# the record of the assembled dataset again (plan_choices.save_current_dataset).
# Owner, 2026-10-17: "The record should just be automatically created from
# there." The resume question names the new prep run, so no question comes.
DATASET_CHANGED = ("The assembled dataset changed since your last run (now "
                   "{size}). The run uses the new one.")
DATASET_RECORD_MADE = ("The record of the assembled dataset was missing. The "
                       "run made it again ({size}).")
DATASET_MOVED = ("The record of the assembled dataset named another place. "
                 "The run uses {path} ({size}).")

# Added (2026-10-27, from the comparison to the run): the question of the
# run page at the end of the paid harmonize-compare (begin_from_compare),
# and the line of Enter or the end of input. Owner, 2026-10-26: "running
# harmonized compare should give me like options to progress to create a
# harmonization code for the target survey".
BEGIN_PROMPT = ("Do you want to begin harmonization of {survey}? Type yes to "
                "start. Any other text opens the planning agent. Press Enter "
                "to stop: ")
NOT_STARTED = ('Harmonization did not start. To start it later, run '
               'harmonization "{target}".')

# Added (2026-11-21, the card list of a finished survey): the title word and
# the status line of the card list of a harmonized survey.
CARDS_TITLE = "GLD HARMONIZATION · {survey} · cards"
HARMONIZED = "{survey} is harmonized. Programs holds {name}."

# Added (2026-10-29, evaluation): the first word of the batch command
# "harmonization evaluate --list <file> --requests N" (evaluation_batch.py).
EVALUATE = "evaluate"

# The sign-in values of --sign-in (Codes/readiness/gateway_sign_in.CHOICES).
# Written here, so the parser needs no import of the gateway modules.
SIGN_IN_CHOICES = ("app", "desktop")
# The --sign-in answer of this launch, for the question before a planning
# agent of --plan-only. main() sets it.
_SIGN_IN_FLAG: str | None = None
# CHANGED (2026-10-17, doc map before the find): the doc map step of the
# command (doc_map_step.Step) while the stage after the yes runs, or None.
# run() sets it for that call only, so it never outlives one command.
_DOC_MAP: Any = None

# The two lines before the planning agent opens: the lines of prep
# (prep_screen.part_done), with "planning agent".
AGENT_COST = prep_screen.AGENT_COST.replace("prep agent", "planning agent")
AGENT_CAN = prep_screen.AGENT_CAN


class ConfirmationStatus(int):
    """An ordinary exit status that also carries one in-process hash token."""

    confirmation: plan_choices.DatasetConfirmation | None

    def __new__(
        cls,
        status: int,
        confirmation: plan_choices.DatasetConfirmation | None = None,
    ) -> "ConfirmationStatus":
        value = int.__new__(cls, status)
        value.confirmation = confirmation
        return value


def _on_windows() -> bool:
    return os.name == "nt"


def reserve_windows_ctrl_c_for_copying(
    *,
    os_name: str | None = None,
    set_console_ctrl_handler: Callable[[Any, bool], Any] | None = None,
    set_signal_handler: Callable[[Any, Any], Any] | None = None,
    sigbreak: Any = None,
) -> bool:
    """Make Ctrl-C harmless for the Windows command and its children.

    Windows normally broadcasts Ctrl-C to every console process.  The
    documented ``SetConsoleCtrlHandler(NULL, TRUE)`` form marks this process
    as ignoring that event, and Windows passes the same setting to child
    processes.  Ctrl-Break remains a signal, so it is still the explicit way
    to stop a run.

    Ctrl-Break is bound to Python's ordinary interrupt handler so the existing
    save-and-stop path still runs. If Windows refuses the Ctrl-C policy, the
    function raises OSError, so it never claims to be copy-safe.

    CHANGED (2026-10-27, check audit): main() catches that OSError, shows one
    flag line (CTRL_C_FLAG) and starts the command. Before, the command did
    not start. Owner, 2026-10-26: "Stop being so anal".

    Return ``True`` when the Windows policy was installed and ``False`` on
    other systems. The injectable arguments keep the Windows-only calls
    testable without pretending that a Unix signal is a Windows console
    event.
    """
    platform = os.name if os_name is None else os_name
    if platform != "nt":
        return False

    setter = set_console_ctrl_handler
    if setter is None:
        import ctypes  # noqa: PLC0415 - Windows-only standard library path
        from ctypes import wintypes  # noqa: PLC0415

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        setter = kernel32.SetConsoleCtrlHandler
        setter.argtypes = [ctypes.c_void_p, wintypes.BOOL]
        setter.restype = wintypes.BOOL

    signal_writer = signal.signal if set_signal_handler is None \
        else set_signal_handler
    if not setter(None, True):
        raise OSError("Windows could not reserve Ctrl-C for copying.")

    break_signal = getattr(signal, "SIGBREAK", None) \
        if sigbreak is None else sigbreak
    if break_signal is not None:
        signal_writer(break_signal, signal.default_int_handler)
    return True


def missing_folder_text(survey: Path | str) -> tuple[str, str]:
    """The two lines for a survey folder that does not exist (the mock,
    screen 1)."""
    return (plan_page.durable(f"The survey folder {survey} does not "
                              "exist."),
            "Check the path and the quotes. Nothing ran.")


def dataset_size_text(facts: dict, size: int) -> str:
    """"474,514 rows and 103 columns" from the counts of the plan page
    (plan_page.assembly_facts: the Stata result of prep or the .dta
    header), or "48,213,377 bytes" when a count is missing. No data value
    is read. Added 2026-10-18 (dataset record)."""
    rows, columns = facts.get("rows"), facts.get("columns")
    if isinstance(rows, int) and isinstance(columns, int):
        return f"{rows:,} rows and {columns:,} columns"
    return f"{size:,} bytes"


def _confirm_yes(
    screen: plan_page.Screen,
    page: plan_page.PlanPage,
) -> tuple[int, plan_choices.DatasetConfirmation | None]:
    """The answer was yes. Save the assembled dataset that the page
    showed as the confirmed dataset, and print nothing more. Without an
    assembled dataset, print NO_DATASET and save nothing.

    CHANGED (2026-10-18, dataset record): the yes saves the canonical file
    (plan_choices.save_current_dataset). When the earlier record of
    plan.json is missing, or names other bytes or another place, the yes
    shows one flag line and writes one value-free entry in the start log
    (run_start.record_dataset). The first yes of a survey shows nothing.
    When prep assembled the dataset but the file is missing now, the yes
    prints MISSING_DATASET, which names the file and says to run
    harmonization-prep. NO_DATASET stays for a survey that prep did not
    assemble."""
    facts = page.facts or {}
    state = facts.get("state")
    dataset = Path(facts["path"]) if state == "assembled" else None
    if dataset is None or not dataset.is_file():
        if state in ("assembled", "missing"):
            canonical = plan_choices.canonical_dataset(page.tasks.survey)
            screen.line(plan_choices.MISSING_DATASET.format(
                path=plan_page.durable(str(canonical))))
        else:
            screen.line(NO_DATASET)
        return 1, None
    try:
        confirmation, change = plan_choices.save_current_dataset(
            page.tasks.survey)
    except plan_choices.DatasetError as error:
        screen.line(str(error))
        return 1, None
    if not isinstance(confirmation, plan_choices.DatasetConfirmation):
        screen.line("The assembled dataset confirmation could not be retained.")
        return 1, None
    if change is not None:
        import run_start  # noqa: PLC0415

        size = dataset_size_text(facts, confirmation.bytes)
        words = {"changed": DATASET_CHANGED, "missing": DATASET_RECORD_MADE,
                 "moved": DATASET_MOVED}[change["why"]]
        screen.mark("flag", words.format(
            size=size, path=plan_page.durable(str(confirmation.path))),
            whole=True)
        run_start.record_dataset(page.tasks.survey, change)
    return 0, confirmation


def on_yes(screen: plan_page.Screen, page: plan_page.PlanPage) -> int:
    """Compatibility wrapper for the plan-only confirmation action."""
    status, confirmation = _confirm_yes(screen, page)
    return ConfirmationStatus(status, confirmation)


def nothing_ran(screen: plan_page.Screen, *, cut: bool) -> None:
    """Print "Nothing ran." (the end of input and Ctrl-C). ``cut`` means
    that the cursor is still after the prompt, so that line ends
    first."""
    if cut:
        screen.end_prompt_line()
    screen.asking = False
    screen.dim(NOTHING_RAN)


def planning_only(screen: plan_page.Screen, *, cut: bool,
                  interrupted: bool = False) -> None:
    """End truthfully after at least one planning-agent conversation."""
    if cut:
        screen.end_prompt_line()
    screen.asking = False
    message = INTERRUPTED_AFTER_PLANNING if interrupted else PLANNING_ONLY
    if interrupted:
        screen.mark("flag", message, whole=True)
    else:
        screen.dim(message)


def ask_until_answer(screen: plan_page.Screen,
                     prompt: str) -> str | None:
    """One answer that is not an empty line, without its end spaces, or
    None at the end of input. An empty line shows the prompt again."""
    while True:
        # CHANGED (2026-10-15, reply style): the question color of
        # theme.py (cyan). It was bold, the default of Screen.ask.
        answer = screen.ask(prompt, color=plan_page.theme.QUESTION_COLOR)
        if answer is None:
            return None
        if answer.strip():
            return answer.strip()


# ---------------------------------------------------------------------------
# the planning agent
# ---------------------------------------------------------------------------


def opening(page: plan_page.PlanPage, answer: str) -> str:
    """The first question of the planning agent: the page in the plain
    form, then the typed text. The page prints no data value."""
    lines: list[str] = []
    plan_page.PlanPage(plan_page.Screen(say=lines.append), page.tasks,
                       page.survey_name,
                       proposal_only=page.proposal_only,
                       confirmation_only=page.confirmation_only,
                       section=getattr(page, "section", None),
                       whole_run=getattr(page, "whole_run", False),
                       doc_map=getattr(page, "doc_map", None)).show()
    shown = "\n".join(lines).strip("\n")
    return (f"The person sees this plan page:\n{shown}\n\n"
            f"The person typed:\n{answer}")


def agent_command(survey: Path, first: str) -> list[str]:
    """The command line of the planning agent: the prep agent's command
    (run_harmonization_prep.build_chat_command) with the stage "plan"
    and the durable prep folder, then --ask with the first question."""
    import prep_paths  # noqa: PLC0415
    import run_harmonization_prep as prep  # noqa: PLC0415

    prep_dir = prep_paths.prep_folder(survey)
    readiness = prep_dir.parent / prep.OUT_DIRNAME
    return prep.build_chat_command(readiness / "metadata",
                                   readiness / "docreview", survey,
                                   stage="plan", prep_dir=prep_dir) \
        + ["--ask", first]


def _agent_has_ctrl_c(signum: int, frame: Any) -> None:
    """The SIGINT handler while the planning agent runs: the Ctrl-C
    belongs to the agent, so the page does nothing."""


def run_agent(command: list[str]) -> int:
    """Run the planning agent and wait for its end. The return value is
    its exit code.

    On Unix, a Ctrl-C while it runs stops the agent's turn or the agent,
    and the page stays. The temporary parent handler is a function and not
    SIG_IGN, because a child keeps an ignored signal. On Windows, the CLI's
    separate console ignore flag stays in force and is inherited by the
    child; Ctrl-Break is the deliberate stop shortcut there.
    """
    held = signal.signal(signal.SIGINT, _agent_has_ctrl_c)
    try:
        return subprocess.run(command).returncode
    finally:
        signal.signal(signal.SIGINT, held)


def _sign_in_module():
    """gateway_sign_in, or None when it cannot be imported (then no
    model call can be made either)."""
    try:
        import gateway_sign_in  # noqa: PLC0415 - Codes/readiness
    except ImportError:
        return None
    return gateway_sign_in


def settle_sign_in(survey_dir: Path | str, flag: str | None) -> int | None:
    """The sign-in question at the start of a launch.

    Asks nothing when the survey folder does not exist (run() says so)
    or when no team name is set (no model call can be made). Returns the
    exit code when the launch must stop, else None.
    """
    if not Path(survey_dir).is_dir():
        return None
    sign_in = _sign_in_module()
    if sign_in is None or not sign_in.model_route():
        return None
    _, stop = sign_in.settle(flag)
    if stop:
        print(stop)
        return 1
    return None


def agent_sign_in(screen: plan_page.Screen) -> bool:
    """The sign-in question before a planning agent, when the launch did
    not ask it (``--plan-only``). False when the agent must not open.

    A launch that asked already holds the answer in GLD_GATEWAY_SIGN_IN,
    so nothing is asked again. Without a team name the agent says so
    itself and makes no model call.
    """
    sign_in = _sign_in_module()
    if sign_in is None or not sign_in.model_route():
        return True
    if sign_in.chosen():
        return True
    _, stop = sign_in.settle(_SIGN_IN_FLAG, ask=screen.ask, say=screen.line)
    if stop:
        screen.mark("flag", stop, whole=True)
        return False
    return True


def open_agent(screen: plan_page.Screen, page: plan_page.PlanPage,
               answer: str) -> None:
    """The two lines of prep, then the planning agent with the page and
    the typed text. The sign-in question comes first when the launch did
    not ask it."""
    if not agent_sign_in(screen):
        return
    screen.blank()
    screen.line(screen.c("y", AGENT_COST))
    screen.line(AGENT_CAN)
    run_agent(agent_command(page.tasks.survey, opening(page, answer)))


def fresh_start(survey_dir: Path | str, *, section: str | None = None,
                plan_only: bool = False, plain: bool = False,
                ask: Callable | None = None, say: Callable | None = None,
                stream: Any = None,
                clock: Callable[[], str] | None = None) -> int | None:
    """``--fresh``, before the sign-in question and the plan page.

    Added (2026-10-02, the fresh run). It shows what a fresh run sets aside
    and asks for a typed yes (fresh_run.confirm). With ``plan_only`` it shows
    the list and moves nothing (fresh_run.preview). The return value is the
    exit code when the command must stop: 0 after an answer other than yes,
    1 when the saved run cannot be read or moved, and 130 after a Ctrl-C.
    None goes on to the sign-in question and the plan page. A survey folder
    that does not exist goes on too, so run() names it."""
    survey = Path(survey_dir)
    if not survey.is_dir():
        return None
    import fresh_run  # noqa: PLC0415

    screen = plan_page.Screen(say=say, ask=ask, stream=stream, plain=plain,
                              clock=clock)
    try:
        screen.box(f"GLD HARMONIZATION · {survey.resolve().name} · fresh run")
        if plan_only:
            outcome = fresh_run.preview(survey, screen, section=section)
        else:
            outcome = fresh_run.confirm(survey, screen, section=section)
    except KeyboardInterrupt:
        nothing_ran(screen, cut=screen.asking)
        if _on_windows():
            screen.dim(WINDOWS_HINT)
        return INTERRUPTED
    if outcome.status == "failed":
        return 1
    if outcome.status == "kept" and not plan_only:
        return 0
    return None


def fresh_answer(screen: plan_page.Screen, survey: Path) -> int | None:
    """The answer "start fresh" at the resume prompt.

    Added (2026-10-02, the fresh run). The brief: "The resume prompt ("Continue
    where you left off at <variable>?") gets a third answer, "start fresh",
    with the same list and the same typed yes as --fresh." None means that
    the saved run moved, so the page shows again as the page of a first run.
    Otherwise it is the exit code: 0 after an answer other than yes (nothing
    moved), 1 when the saved run cannot be read or moved."""
    import fresh_run  # noqa: PLC0415

    outcome = fresh_run.confirm(survey, screen)
    if outcome.goes_on:
        return None
    return 1 if outcome.status == "failed" else 0


def programs_do_file(survey: Path | str) -> Path | None:
    """The do-file of the survey in Programs, with its standard GLD name,
    or None when the folder names give no standard name.

    Added (2026-11-21, the card list of a finished survey). The path is the
    path that the export writes (export_do: the locals of sections 1.1 and
    1.2, output_name, and the Programs folder next to path_output). Code
    reads folder names only. It reads no file and writes nothing."""
    try:
        import export_do  # noqa: PLC0415
        import survey_paths  # noqa: PLC0415
        import template_locals  # noqa: PLC0415

        survey = Path(survey).resolve()
        stata_dir = survey_paths.find_stata_dir(survey)
        if stata_dir is None:
            return None
        save_dir = plan_choices.canonical_dataset(survey).parent
        locals_ = export_do.setup_locals(template_locals.lines(stata_dir, save_dir)[0])
        name, flag = export_do.output_name(locals_, survey)
        output = locals_.get("path_output", "")
    except Exception:  # noqa: BLE001 - no standard name, so no finished survey
        return None
    if flag or not output:
        return None
    return Path(output).parent.parent / "Programs" / name


def finished_survey(survey: Path, screen: plan_page.Screen) -> int | None:
    """The card list of a harmonized survey, before the plan page.

    Added (2026-11-21, the card list of a finished survey). A survey is
    harmonized when Programs holds its do-file with the standard GLD name
    (programs_do_file). The check is free, and it does not count the card
    decisions. For a harmonized survey, the box with the word "cards" and
    the status line show, and the list of all cards opens at once
    (survey_run.cards). None goes on to the plan page of today: the survey
    is not harmonized, its assembled dataset cannot be read, the saved
    cards of an agent do not load, or the answer fresh moved the saved run.
    Otherwise it is the exit code: 0 after Enter with no changed decision,
    the code of the export after a changed decision, 0 after a no to the
    fresh question and Enter, 1 for a failure and 130 after a Ctrl-C."""
    program = programs_do_file(survey)
    if program is None or not program.is_file():
        return None
    try:
        confirmation = plan_choices.confirmed_dataset_confirmation(survey)
    except plan_choices.DatasetError:
        return None
    import fresh_run  # noqa: PLC0415
    import survey_run  # noqa: PLC0415

    screen.box(CARDS_TITLE.format(survey=survey.name))
    screen.blank()
    screen.mark("done", HARMONIZED.format(survey=survey.name, name=program.name),
                whole=True)

    def fresh() -> str:
        # The list and the typed yes of "start fresh" on the plan page.
        return fresh_run.confirm(survey, screen).status

    found = survey_run.cards(survey, screen=screen, confirmation=confirmation,
                             fresh=fresh)
    if found in (survey_run.NOT_LOADED, survey_run.FRESH):
        return None
    if found == survey_run.UNCHANGED:
        return 0
    if found != 0:
        return int(found)
    # After a changed decision the export of today replaces the do-file
    # and the data. No plan page named the documents step of the preamble,
    # so the step asks before it.
    return export_command(survey, screen, ask_documents=True)


def continue_with_run(
    survey: Path,
    screen: plan_page.Screen,
    confirmation: plan_choices.DatasetConfirmation,
) -> int:
    """The whole harmonization run after one ``yes`` (the ordinary command).

    Added (2026-09-30, B1 run loop).

    CHANGED (2026-10-01, B4a item 6): the start check asks the
    questionnaire question first. A stop there returns 0 and starts no
    paid step. Owner, 2026-10-01: "separate prompt".

    CHANGED (2026-10-26, cards at the end): survey_run.run runs the finds
    and fills of the 10 agents first, then all cards. The code here does not
    change."""
    import run_start  # noqa: PLC0415
    import schema_catalog  # noqa: PLC0415
    import survey_run  # noqa: PLC0415

    start = run_start.check(survey, screen, confirmation,
                            codes=schema_catalog.AGENT_CODES)
    if start is None:
        return 0
    # CHANGED (2026-10-17, doc map before the find): a missing map is made
    # before the first find. A stop at the start check makes no map.
    _make_doc_map(survey, screen)
    # CHANGED (2026-10-01, B4a items 1 and 3): the run gets the start check,
    # so it rebuilds only the agents that the person named and replays the
    # saved work for free.
    status = survey_run.run(survey, screen=screen, confirmation=confirmation,
                            start=start)
    # CHANGED (2026-10-27, check audit): the answer stop to the resume
    # question during the run stops the command. It gives the exit code 0,
    # as a stop at the start check, and starts no do-file step. Before the
    # question, this place stopped the run with exit 1. Owner, 2026-10-26:
    # "Stop being so anal".
    if status == survey_run.STOPPED:
        return 0
    if status == 0:
        return finish_export(survey, screen)
    return status


def _leaving_out_unreadable(function: Callable) -> Callable:
    """Run ``function`` with the switch of the harmonization run on
    (payload_builder.leaving_out_unreadable): an unreadable questionnaire
    PDF stays out of the manifest, and the run goes on.

    Added (2026-10-27, check audit). The import waits for the call, so the
    command loads payload_builder only when it runs, after main() reserved
    Ctrl-C on Windows. Prep keeps the error for the same PDF, because its
    label fill needs it. Owner, 2026-10-26: "Stop being so anal"."""
    @functools.wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        import payload_builder  # noqa: PLC0415

        with payload_builder.leaving_out_unreadable():
            return function(*args, **kwargs)

    return wrapper


@_leaving_out_unreadable
def export_command(survey: Path, screen: plan_page.Screen, *,
                   stata_exe: str | None = None,
                   ask_documents: bool = True) -> int:
    """Finalize saved approvals, with bounded repair when Stata checks fail.

    CHANGED (2026-11-12, preamble): the preamble step (preamble.step) comes
    before the draft do-file. It fills the preamble, shows it and saves
    Work/harmonization/preamble.json. With ``ask_documents`` it asks one
    question before its paid documents step. Owner, 2026-11-12: "a stage
    where it autofills the preamble"."""
    import export_run
    import preamble

    try:
        preamble.step(survey, screen, ask_first=ask_documents)
    except KeyboardInterrupt:
        screen.mark("flag", preamble.INTERRUPTED_LINE, whole=True)
        return INTERRUPTED
    return export_run.run(survey, screen, stata_exe=stata_exe)


def finish_export(survey: Path, screen: plan_page.Screen) -> int:
    """Finalize the do-file after all whole-survey variable cards are done.

    CHANGED (2026-11-12, preamble): the run page named the documents step
    of the preamble (plan_page.EXPORT_PLAN), so the step asks no question
    before it."""
    screen.blank()
    screen.line("You have reached the last GLD variable.")
    return export_command(survey, screen, ask_documents=False)


# CHANGED (2026-10-05, option B): continue_with_lstatus is gone. It ran the
# labor-status pilot loop (lstatus_pilot.run) after one yes; main() had not
# used it since 2026-09-30, and only the tests of the pilot front door called
# it. lstatus is a variable of the LS agent (continue_with_section and
# continue_with_run).


def continue_with_section(
    survey: Path,
    screen: plan_page.Screen,
    confirmation: plan_choices.DatasetConfirmation,
    *,
    section: str,
) -> int:
    """The section run (for example GEO) after one ``yes``.

    CHANGED (2026-10-01, B4a item 6): the start check asks the
    questionnaire question first, as for the whole run."""
    import run_start  # noqa: PLC0415
    import section_run  # noqa: PLC0415
    import run_selection  # noqa: PLC0415

    saved = section_run.RunState()
    section_run.replay_saved(survey, state=saved, confirmation=confirmation)
    selection = run_selection.plan(tier=1) if section == "TIER1" \
        else run_selection.plan(section=section, approved=saved.approved.complete())
    start = run_start.check(survey, screen, confirmation,
                            codes=tuple(group.section for group in selection.groups),
                            variables=selection.variables)
    if start is None:
        return 0
    # CHANGED (2026-10-17, doc map before the find): as for the whole run.
    _make_doc_map(survey, screen)
    return section_run.run(
        survey, section=section, screen=screen, confirmation=confirmation,
        start=start, with_prerequisites=True)


def _make_doc_map(survey: Path, screen: plan_page.Screen) -> None:
    """The doc map step of the command, when it has one (doc_map_step).
    Added (2026-10-17, doc map before the find)."""
    if _DOC_MAP is None:
        return
    import doc_map_step  # noqa: PLC0415

    doc_map_step.before_finds(survey, screen, _DOC_MAP)


def _after_yes(after_confirmation: Callable, survey: Path,
               screen: plan_page.Screen,
               confirmation: plan_choices.DatasetConfirmation,
               doc_map: Any) -> int:
    """The stage after the yes, with ``doc_map`` as the step of this
    command for the call only (Added 2026-10-17, doc map before the find)."""
    global _DOC_MAP
    held, _DOC_MAP = _DOC_MAP, doc_map
    try:
        return after_confirmation(survey, screen, confirmation)
    finally:
        _DOC_MAP = held


def begin_from_compare(survey: Path | str, screen: plan_page.Screen) -> int:
    """The run page at the end of the paid harmonize-compare.

    Added (2026-10-27, from the comparison to the run). The page of the
    whole run with the reuse block (plan_page.PlanPage.reuse_block), on the
    screen of the comparison, and the question BEGIN_PROMPT. A yes saves
    the assembled dataset, asks the sign-in once when this process has no
    answer yet (agent_sign_in), and starts the whole run in the same
    process (continue_with_run). Other text opens the planning agent, and
    then the page shows again. Enter or the end of input prints NOT_STARTED,
    and the exit code is 0. A survey with a saved run shows the resume page
    of today and its prompt. Owner, 2026-10-26: "running harmonized compare
    should give me like options to progress to create a harmonization code
    for the target survey"."""
    import doc_map_step  # noqa: PLC0415

    return run(survey, screen=screen, after_confirmation=continue_with_run,
               proposal_only=True, whole_run=True, doc_map=doc_map_step.Step(),
               begin=True)


@_leaving_out_unreadable
def run(survey_dir: Path | str, *, gld_schema: Path | str | None = None,
        ask: Callable | None = None, say: Callable | None = None,
        plain: bool = False, stream: Any = None,
        clock: Callable[[], str] | None = None,
        after_confirmation: Callable[
            [Path, plan_page.Screen, plan_choices.DatasetConfirmation], int
        ]
        | None = None,
        proposal_only: bool | None = None,
        confirmation_only: bool = False,
        section: str | None = None,
        whole_run: bool = False,
        doc_map: Any = None,
        screen: plan_page.Screen | None = None,
        begin: bool = False,
        card_list: bool = False) -> int:
    """Show the plan page of one survey and ask the owner's prompt.

    ``ask`` reads one typed line (``input`` by default). ``say`` takes
    one plain line (the tests); without it the page goes to ``stream``,
    styled on a terminal and plain otherwise. ``clock`` gives the clock
    time of the plain form. ``after_confirmation`` is an optional next
    stage called after the confirmed dataset is saved.
    ``whole_run`` shows the page of the whole harmonization run.
    The return value is the exit code.

    CHANGED (2026-10-02, the fresh run): when the page shows the saved run,
    the answer "start fresh" sets it aside after a typed yes (fresh_answer),
    and the page shows again as the page of a first run.

    CHANGED (2026-10-17, doc map before the find): ``doc_map`` is the doc
    map step of the command (doc_map_step.Step), or None. The page names
    the maps that the run makes, and the stage after the yes makes them
    before the first find.

    CHANGED (2026-10-27, from the comparison to the run): ``screen`` is a
    screen to use in place of a new one (the screen of harmonize-compare).
    ``begin`` makes the page the run page of begin_from_compare: when the
    page shows no saved run, the prompt is BEGIN_PROMPT, and Enter or the
    end of input stops with NOT_STARTED (exit 0). After a yes, the sign-in
    question comes once when this process has no answer (agent_sign_in),
    because main() did not ask it.

    CHANGED (2026-11-21, the card list of a finished survey): ``card_list``
    checks first whether the survey is harmonized (finished_survey), on
    the page of the whole run with a next stage. A harmonized survey opens
    the list of all cards, and the plan page shows only after the answer
    fresh moved the saved run. main() sets it with no flag of a page.
    """
    if screen is None:
        screen = plan_page.Screen(say=say, ask=ask, stream=stream, plain=plain,
                                  clock=clock)
    survey_argument = str(survey_dir)
    confirmation_started = False
    planning_agent_started = False
    try:
        survey = Path(survey_dir)
        if not survey.is_dir():
            first, second = missing_folder_text(survey)
            screen.mark("fail", first, whole=True)
            screen.line(second, 4)
            return 1
        survey = survey.resolve()
        schema = (Path(gld_schema).resolve() if gld_schema
                  else plan_page.DEFAULT_SCHEMA)
        if not plan_page.section_codes(schema):
            screen.mark("fail", "The GLD Schema folder has no VAR page.",
                        whole=True)
            screen.dim(str(schema), 4)
            screen.line("The run reads the list of GLD variables from "
                        "these pages. Update the repository folder, then "
                        "run " + plan_page.front_door(survey_argument)
                        + " again. Nothing ran.", 4)
            return 1
        # CHANGED (2026-11-21, the card list of a finished survey): a
        # harmonized survey opens its card list before the plan page. The
        # check comes once, so after the answer fresh the plan page of a
        # first run shows, also with the do-file still in Programs.
        if card_list and whole_run and not confirmation_only and not begin \
                and section is None and after_confirmation is not None:
            stopped = finished_survey(survey, screen)
            if stopped is not None:
                return stopped
        while True:
            # The page reads the disk each time it shows: the planning
            # agent can change the assembly.
            tasks = plan_page.PlanTasks(survey, schema)
            page = plan_page.PlanPage(
                screen, tasks, survey.name,
                proposal_only=(after_confirmation is not None
                               if proposal_only is None else proposal_only),
                confirmation_only=confirmation_only,
                section=section,
                whole_run=whole_run,
                doc_map=doc_map,
            )
            page.show()
            screen.blank()
            # CHANGED (2026-10-27, from the comparison to the run): the run
            # page after harmonize-compare asks BEGIN_PROMPT, and Enter or
            # the end of input stops. A page that shows a saved run keeps
            # the resume prompt of before.
            if begin and page.scan is None:
                typed = screen.ask(BEGIN_PROMPT.format(survey=survey.name),
                                   color=plan_page.theme.QUESTION_COLOR)
                if typed is None or not typed.strip():
                    if typed is None:
                        screen.end_prompt_line()
                    screen.asking = False
                    # The line wraps at words, and the path stays whole.
                    for piece in plan_page._wrapped(
                            NOT_STARTED.format(target=survey_argument),
                            plan_page.LINE_LIMIT - 2):
                        screen.dim(piece)
                    return 0
                answer = typed.strip()
            else:
                answer = ask_until_answer(screen, page.prompt())
            if answer is None:
                if planning_agent_started:
                    planning_only(screen, cut=True)
                else:
                    nothing_ran(screen, cut=True)
                return 0
            if ui.is_yes(answer):
                confirmation_started = True
                status = on_yes(screen, page)
                confirmation = getattr(status, "confirmation", None)
                if status or after_confirmation is None:
                    return int(status)
                if not isinstance(
                    confirmation, plan_choices.DatasetConfirmation
                ):
                    screen.line(
                        "The assembled dataset confirmation could not be retained."
                    )
                    return 1
                # CHANGED (2026-10-27, from the comparison to the run): the
                # run page asks the sign-in after its yes, once, when the
                # comparison did not ask it.
                if begin and not agent_sign_in(screen):
                    return 1
                return int(_after_yes(after_confirmation, survey, screen,
                                      confirmation, doc_map))
            # CHANGED (2026-10-02, the fresh run): the third answer of the
            # resume prompt. The page holds a scan only when it showed the
            # saved run of the whole run.
            if whole_run and not confirmation_only \
                    and getattr(page, "scan", None) is not None:
                import fresh_run  # noqa: PLC0415

                if fresh_run.is_answer(answer):
                    stopped = fresh_answer(screen, survey)
                    if stopped is not None:
                        return stopped
                    continue
            planning_agent_started = True
            open_agent(screen, page, answer)
    except KeyboardInterrupt:
        if confirmation_started:
            if screen.asking:
                screen.end_prompt_line()
            screen.asking = False
            screen.mark("flag", INTERRUPTED_AFTER_CONFIRMATION, whole=True)
        elif planning_agent_started:
            planning_only(screen, cut=screen.asking, interrupted=True)
        else:
            nothing_ran(screen, cut=screen.asking)
        if _on_windows():
            screen.dim(WINDOWS_HINT)
        return INTERRUPTED


def main(argv: list[str] | None = None) -> None:
    # Install this before argument parsing so Ctrl-C cannot stop any part of
    # the Windows command. Ctrl-Break and closing the terminal remain escape
    # routes for a genuinely stuck run.
    # CHANGED (2026-10-27, check audit): a refusal of Windows gives one flag
    # line after the parse (CTRL_C_FLAG), and the command starts. Before, it
    # printed "harmonization did not start." and ended with exit code 1.
    # Owner, 2026-10-26: "Stop being so anal".
    try:
        reserve_windows_ctrl_c_for_copying()
        ctrl_c_refused = False
    except OSError:
        ctrl_c_refused = True

    # Added (2026-10-29, evaluation): the word evaluate starts the batch of
    # the evaluation before the normal parse. Every other command keeps its
    # parse. Owner, 2026-10-28: "propose the do file then compare the do file
    # then evaluate… that should be simple".
    words = sys.argv[1:] if argv is None else list(argv)
    if words[:1] == [EVALUATE]:
        if ctrl_c_refused:
            print(CTRL_C_FLAG)
        import evaluation_batch  # noqa: PLC0415

        sys.exit(evaluation_batch.main(words[1:]))

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder the run works on")
    parser.add_argument("--plain", action="store_true",
                        help="show the plain screen: no color and no box "
                             "glyphs")
    parser.add_argument("--export-do", action="store_true",
                        help="export saved approved code, verify it in Stata, "
                             "and copy a complete verified do-file to Programs; "
                             "failed checks may trigger bounded billable repair")
    parser.add_argument("--stata-exe", default=None,
                        help="Stata executable for --export-do (otherwise use "
                             "the saved setting or automatic discovery)")
    parser.add_argument("--gld-schema", type=Path,
                        default=plan_page.DEFAULT_SCHEMA,
                        help="the GLD Schema folder with the VAR "
                             "pages (default: the repository's own)")
    parser.add_argument(
        "--plan-only", action="store_true",
        help="show and confirm the plan without starting the run",
    )
    import schema_catalog  # noqa: PLC0415

    codes = list(schema_catalog.AGENT_CODES)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--section", choices=codes, default=None,
        help="run one section and harmonize its missing prerequisites first ("
             + ", ".join(codes) + ")",
    )
    selection.add_argument("--tier", type=int, choices=(1,),
                           help="run tier 1 with one shared find and two fills, then review each variable")
    # Keep the old switch as a harmless compatibility alias. It no longer
    # changes behavior: with no flag, the command runs the whole survey.
    # CHANGED (2026-10-05, option B): the pilot loop that it named is gone.
    parser.add_argument("--lstatus-pilot", action="store_true",
                        help=argparse.SUPPRESS)
    # CHANGED (2026-10-02, the fresh run): start from scratch. Owner,
    # 2026-10-02: "yes --fresh would be good.. put that in the pipeline".
    parser.add_argument(
        "--fresh", action="store_true",
        help="set the saved run aside after a typed yes (moved to "
             "Work/harmonization/archive, nothing is deleted) and start from "
             "scratch; with --section only that agent; with --plan-only show "
             "what would be set aside and move nothing")
    parser.add_argument(
        "--sign-in", dest="sign_in", choices=SIGN_IN_CHOICES, default=None,
        help="answer the sign-in question with no prompt: app (client "
             "credentials; World Bank network only, not on the VPN) or "
             "desktop (the bank's desktop sign-in)")
    args = parser.parse_args(argv)
    if args.tier == 1:
        args.section = "TIER1"
    if ctrl_c_refused:
        plan_page.Screen(plain=args.plain).mark("flag", CTRL_C_FLAG, whole=True)

    if args.stata_exe and not args.export_do:
        parser.error("--stata-exe requires --export-do")
    if args.export_do:
        if args.fresh or args.section or args.plan_only or args.lstatus_pilot:
            parser.error("--export-do cannot be combined with run or plan options")
        if args.gld_schema.resolve() != plan_page.DEFAULT_SCHEMA.resolve():
            parser.error("--export-do uses the pinned GLD template and schemas")
        screen = plan_page.Screen(plain=args.plain)
        sys.exit(export_command(args.survey_dir.resolve(), screen,
                                stata_exe=args.stata_exe))

    if not args.plan_only \
            and args.gld_schema.resolve() != plan_page.DEFAULT_SCHEMA.resolve():
        parser.error(
            "--gld-schema cannot be combined with the harmonization run; it "
            "uses the repository's pinned GLD contracts and output schemas"
        )

    # CHANGED (2026-10-27, check audit): --section and --plan-only go
    # together. The page of the section shows with the plan-only prompt, and
    # a yes confirms the dataset and stops. Before, the pair was refused, so
    # the person could not preview one agent before its paid run. Owner,
    # 2026-10-26: "Stop being so anal."

    global _SIGN_IN_FLAG
    _SIGN_IN_FLAG = args.sign_in
    # CHANGED (2026-10-02, the fresh run): the fresh question comes before
    # the sign-in question, so a no asks nothing more.
    if args.fresh:
        stopped = fresh_start(args.survey_dir, section=args.section,
                              plan_only=args.plan_only, plain=args.plain)
        if stopped is not None:
            sys.exit(stopped)
    # The sign-in question, before the plan page. --plan-only asks it only
    # when a planning agent opens (agent_sign_in).
    if not args.plan_only:
        stopped = settle_sign_in(args.survey_dir, args.sign_in)
        if stopped is not None:
            sys.exit(stopped)

    if args.plan_only:
        after_confirmation = None
    elif args.section:
        after_confirmation = functools.partial(continue_with_section,
                                               section=args.section)
    else:
        after_confirmation = continue_with_run

    # CHANGED (2026-10-17, doc map before the find): the live doc map step.
    import doc_map_step  # noqa: PLC0415

    sys.exit(run(args.survey_dir, plain=args.plain,
                 gld_schema=args.gld_schema,
                 after_confirmation=after_confirmation,
                 proposal_only=True,
                 confirmation_only=args.plan_only,
                 section=args.section,
                 whole_run=not args.section,
                 doc_map=doc_map_step.Step(),
                 # CHANGED (2026-11-21, the card list of a finished survey):
                 # a harmonized survey opens its card list. --fresh starts
                 # from scratch, so it shows the plan page of today.
                 card_list=not args.fresh))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        # A Ctrl-C outside the page (for example during the argument
        # parse) exits the same way, with no traceback.
        sys.exit(INTERRUPTED)
