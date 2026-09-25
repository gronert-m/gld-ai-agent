"""The autopilot of the harmonization block: one command, one yes.

    python3 Codes/harmonization/harmonize.py <survey folder>

The pilot drives the run to its end. It reads the survey folder,
shows the plan, and asks for one typed yes. That yes is the run
consent (see GLOSSARY.md): it covers the billable steps of the run.
After the yes, the pilot starts each step's proven CLI as a child
process with the consent flag that the step accepts (--encode, --run
or --yes). The questions of the data preparation, the questionnaire
choice, the check of weight and lstatus, and the review keys stay
interactive: the child inherits stdin and stdout, so its prompts
reach the person. The pilot never answers a question of a step.

The run has four parts:

1. Prepare the data (run_harmonization_prep.py).
2. Encode the questionnaires. The person answers yes or no for each
   one (the owner's rule of 2026-09-25).
3. Find the sources. The source search of every section runs first,
   then the check of weight and lstatus. Variable coding refuses until
   the source lists assessed weight (survey) and lstatus (labor), so
   the check stands between the source search and the first variable.
4. Code the sections, one at a time: every variable of the source
   list, the Stata check, the comparison with the benchmark rates, and
   the review of the section.

The screens follow the mock of 2026-09-25 (version 3) and the owner's
rulings: the run percentage counts the finished tasks over all tasks
(progress.py), the section stop is [Enter] go on and [q] stop, the
run line shows the elapsed time and the elapsed model tokens with no
time-left estimate, and the billable box border is yellow. The plain
form (a pipe, a log, GLD_PLAIN, --plain, a console without VT) prints
the same words with no color, no box glyphs and no live lines, and
each line starts with the clock time.

Before the plan the pilot makes its read-only checks (the mock, screen
1). The survey folder and the GLD Schema folder must exist. The model
connection (WB_TEAM_NAME) must be set when a billable task waits.
Stata must be on the machine when part 1 or a Stata check waits.
Readiness must have cleared the survey when part 1 waits. A check that
fails prints its lines, and the run exits 1 with "Nothing ran.".

The pilot also finds the saved results whose inputs changed (the mock,
screen 3). A source list that is out of date goes back on the list of
work: the run searches again and codes its variables again. A card
whose questionnaire, source list, raw data or crosswalk changed goes
back on the list too, so the Stata check never refuses it later. The
stale marks travel to each child in GLD_STALE (progress.py). An
approved card that got a new flag after its approval opens again
before the review of its section, and the review shows it first
(decision 3 of the mock).

The pilot sets GLD_PILOT=1, GLD_RUN_STARTED and the theme decision in
the environment of every child (progress.py lists them). A child in
the pilot prints no consent block and no developer echo.

The failure rule: a step that exits nonzero stops the run with one
stop block. The block names the step and the reason, gives the
command that goes on, and prints the by-hand command. The next run
starts at that step. The pilot reads the reason from a record: the
stop file of the child (GLD_STOP_FILE, progress.record_stop), the
request log of a model session, the receipt of the encoder with the
saved questionnaire, the reports of the data preparation, or the
Stata log of a Stata check. The two free context steps run with their
output held back, and their last line is the reason. The exit code
shows, in dim, only when no record names a reason. A variable gets one
rerun. A second failure moves on, and the section stop names the
variable. When two variables in a row both fail their rerun, the pilot
stops and names the likely cause: the connection to the World Bank
gateway. The row runs across the sections, and any zero exit of a step
ends it.

A variable step that stops before its first model call refused its
inputs (the mock, 14.3, and the rule of 19.2 item 8: never rerun a
refusal that came before a model call). The pilot does not try it
again and does not count it toward the outage stop. It stops the run
with the reason, because each later variable would stop for the same
reason. The pilot knows such a refusal from the records of the step:
the step wrote a stop reason (GLD_STOP_FILE), or it began no attempt
(a model session always begins one before its first call), or its
attempt failed with a reason of 14.3 and the request log holds no
model call of that attempt.

Before the plan, the pilot checks that the saved dataset of part 1
belongs to this survey folder. A survey folder that moved, or a Work
folder from another copy of the survey, stops the run before the plan
with the sentence of 14.3, and no card is marked for coding again.

A review that the person leaves unfinished stops the run cleanly,
because review.py exits 0 also then. The section stop waits for one
key: Enter goes on, q stops, and the end of input counts as q. A
headless run has no keyboard, so it asks nothing and leaves the
review for the laptop.

Ctrl-C stops the child and the pilot. The pilot waits for the child
to save what it can, prints the stop block and exits 130.

The pilot imports no model adapter and fetches nothing. It starts the
proven CLIs and reads the files they write. The benchmark comparison
runs in this process, and it reads local files only.
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import harmonize  # noqa: E402
import progress  # noqa: E402
import section_state  # noqa: E402
import theme  # noqa: E402

ROOT = harmonize.ROOT

SECTION_NAMES = progress.SECTION_NAMES
PARTS = progress.PARTS

CONSENT_PROMPT = "Type yes to start {name}: "
PART_ONE_PROMPT = "Type yes to run part 1 only: "
REVIEW_ONLY_PROMPT = "Type yes to open the review (free): "
QUESTIONNAIRE_PROMPT = ('Encode questionnaire {position} of {total}, '
                        '"{name}"? yes or no: ')

TOKEN_SENTENCE = ("The token numbers are estimates. They show the size "
                  "of the work.")
SESSION_SENTENCE = ("A model session has no time limit. It ends when "
                    "the model submits or the session fails.")
OUTAGE_SENTENCE = ("This often means that the connection to the World "
                   "Bank gateway is down.")
WINDOWS_HINT = ('If Windows asks "Terminate batch job (Y/N)?", type y. '
                "The run has already stopped.")
PREP_AGAIN = ("The next run starts part 1 again and asks each question "
              "again.")
# The sentence of the mock (14.3) for a saved dataset that part 1 did
# not approve for this survey folder, in its three lines.
MOVED_LINES = ("The saved dataset is not the one that part 1 approved.",
               "The survey folder moved, or its Work folder came from "
               "another copy of the survey.",
               "Prepare the data again, or move the folder back.")
STATA_AGAIN = "The next run starts at this Stata check."

# The words for a dataset classification that did not finish, by the
# status that dataset-classification.json records.
# The name of an exception type at the start of an error text, as the
# encoder receipt records it ("TimeoutError: ..."). The screen shows
# the text after it.
_ERROR_TYPE = re.compile(r"^[A-Z][A-Za-z0-9_.]*: ")

_CLASSIFICATION_WORDS = {
    "model_call_failed": "the model call failed",
    "model_output_invalid": "the model answered in a form that the run "
                            "cannot read",
    "answer_refused": "the run refused the answer of the model",
    "no_datasets": "the survey holds no .dta file"}

# The exit codes of a child that the person stopped with Ctrl-C: 130
# (the shell rule), -2 (killed by SIGINT) and STATUS_CONTROL_C_EXIT of
# Windows.
INTERRUPT_CODES = frozenset({130, -2, 3221225786})

# The critical gate states that let variable coding start, as
# section_state defines them. "resolved" means that a person recorded
# a decision for each missing critical variable.
GATE_OPEN_STATES = {"clear", "resolved"}

# The variables that the check of weight and lstatus reads, as
# section_agent.CRITICAL_VARIABLES names them. Each variable step
# passes this check, so the source lists of their sections must be
# current whenever the run codes a variable.
CRITICAL_VARIABLES = frozenset({"weight", "lstatus"})

# The words for a check of weight and lstatus that is not open. The
# pilot shows the state only, never the evidence text of the check.
_GATE_WORDS = {"absent": "no check is saved yet",
               "stale": "a source list changed after the check",
               "unreadable": "the saved check cannot be read",
               "needs_confirmation": "a missing variable needs a "
                                     "person's decision"}

# The encoder's token estimate (question_index.py). Both numbers are
# scale numbers, and the plan says so.
_PAGE_TOKENS = 3000
_CALL_TOKENS = 3000


def _on_windows() -> bool:
    return os.name == "nt"


# ---------------------------------------------------------------------------
# the checks of the machine before the plan (the mock, screen 1)
# ---------------------------------------------------------------------------


def _readiness_modules() -> None:
    """Put Codes/readiness on the import path. The settings, the Stata
    finder and the readiness logs live there."""
    folder = str(harmonize.CODES / "readiness")
    if folder not in sys.path:
        sys.path.insert(0, folder)


def _team_name() -> str:
    """The team name of the model connection (WB_TEAM_NAME), from the
    environment or the settings file, or "". The model steps read the
    same setting (wb_auth.team_name)."""
    _readiness_modules()
    import wb_auth  # noqa: PLC0415

    return str(wb_auth.team_name() or "").strip()


def _find_stata() -> str:
    """The Stata program (stata_exec.find_stata_exe), or ""."""
    _readiness_modules()
    import stata_exec  # noqa: PLC0415

    return str(stata_exec.find_stata_exe() or "")


def _readiness_lines(work_folder: Path) -> list[str] | None:
    """The state of data-check and doc-review, one text each, or None
    when both are clean. The rule and the logs are the ones of
    run_harmonization_prep.py: the last recorded run of data-check
    must say OK, and the last recorded run of doc-review must say
    PROCEED."""
    _readiness_modules()
    import run_harmonization_prep as prep  # noqa: PLC0415
    import runlog  # noqa: PLC0415

    metadata = Path(work_folder) / prep.OUT_DIRNAME / "metadata"
    texts: list[str] = []
    clean = True
    for which, label in (("data", "data-check"), ("doc", "doc-review")):
        wanted = prep.CLEAN_STATE[which]
        try:
            runs = [entry for entry in runlog.History(metadata, which).runs()
                    if entry.get("check") == prep.CHECK_NAME[which]]
        except Exception:  # noqa: BLE001 - an unreadable log is no run
            runs = []
        last = runs[-1] if runs else None
        state = str(last.get("state") or "") if last else ""
        if not state:
            texts.append(f"{label}: never run")
            clean = False
        elif state == wanted:
            texts.append(f"{label}: {state}")
        else:
            day = str(last.get("at") or "")[:10]
            when = f" on {day}" if day else ""
            texts.append(f"{label}: the last run{when} said {state}. It "
                         f"must say {wanted}.")
            clean = False
    return None if clean else texts


def _default_spawn(command: str) -> int:
    """Run one printed command from the repository root. The child
    inherits stdin and stdout, so its screens and prompts reach the
    person. On Ctrl-C the child gets the same signal; the pilot waits
    for it to save what it can, then stops."""
    child = subprocess.Popen(shlex.split(command), cwd=str(ROOT))
    try:
        return int(child.wait())
    except KeyboardInterrupt:
        try:
            child.wait()
        except KeyboardInterrupt:
            child.kill()
            child.wait()
        raise


def _captured_spawn(command: str) -> tuple[int, str]:
    """Run one short free command and keep its output. The context
    files are instant, and the pilot prints their one result line."""
    done = subprocess.run(shlex.split(command), cwd=str(ROOT),
                          check=False, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return int(done.returncode), (done.stdout or "") + (done.stderr or "")


def _default_sweep(survey: Path, gld_schema: Path, section: str,
                   cards_dir: Path) -> dict[str, Any]:
    import benchmarks  # noqa: PLC0415

    return benchmarks.sweep_section(survey, gld_schema, section,
                                    cards_dir=cards_dir)


def section_order(gld_schema: Path | str) -> list[str]:
    """The schema's section codes in the review loop's section order."""
    return progress.section_codes(gld_schema)


def _review_takes_no_sweep() -> bool:
    """True when review.py accepts --no-sweep. The pilot compared the
    benchmark rates just before the review, so the review need not
    compare them again."""
    try:
        return '"--no-sweep"' in (HERE / "review.py").read_text(
            encoding="utf-8")
    except OSError:
        return False


def _gate_state(survey: Path) -> str:
    """The state of the check of weight and lstatus, as section_state
    reads it: clear, resolved, needs_confirmation, absent or
    unreadable."""
    try:
        gate = section_state.load_critical_gate(survey, required=False)
    except Exception:  # noqa: BLE001 - an unreadable gate is not open
        return "unreadable"
    if gate is None:
        return "absent"
    state = str(gate.get("state") or "unreadable")
    if state in GATE_OPEN_STATES:
        # A new source search of survey or labor changes the source
        # lists that the check read. The variable step then refuses the
        # check ("the critical variables gate is stale"), so the run
        # must check again. A check of the state that fails keeps the
        # saved state: the variable step names that problem.
        try:
            import section_agent  # noqa: PLC0415

            _, receipts = section_agent._critical_candidate_receipts(survey)
            if (receipts and section_state.fingerprint(receipts)
                    != gate.get("candidate_revision")):
                return "stale"
        except Exception:  # noqa: BLE001 - see above
            pass
    return state


def _names(names: list[str], limit: int = 5) -> str:
    if len(names) > limit:
        return ", ".join(names[:limit]) + f" and {len(names) - limit} more"
    return ", ".join(names)


def _and(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _waits(n: int) -> str:
    return progress.count(n, "card") + (" waits" if n == 1 else " wait")


# ---------------------------------------------------------------------------
# the stops
# ---------------------------------------------------------------------------


class _Halt(Exception):
    """A stop block: the run did not reach its end. Exit 1.

    ``lines`` are the reason sentences. A line can be a (color, text)
    pair. ``actions`` are plain lines after a blank line: what the
    person does next, when the front-door command is not the answer.
    ``go_on`` is the sentence before the front-door command, or None.
    ``after`` are dim lines under the command, and ``by_hand`` is the
    step's own command.
    """

    code = 1

    def __init__(self, title: str | None, lines: list[Any], *,
                 go_on: str | None = "To try again, run:",
                 after: Iterable[str] = (), by_hand: str | None = None,
                 calls_since: str | None = None,
                 status: bool = True,
                 actions: Iterable[Any] = ()) -> None:
        super().__init__(str(lines[0]) if lines else "the run stopped")
        self.title = title
        self.lines = list(lines)
        self.go_on = go_on
        self.after = list(after)
        self.by_hand = by_hand
        self.calls_since = calls_since
        self.status = status
        self.actions = list(actions)


class _CleanStop(_Halt):
    """A stop that is not a failure: the person stopped, or a headless
    run reached a step that needs the laptop. Exit 0."""

    code = 0


class _Interrupted(Exception):
    """A child exited with the code of a Ctrl-C."""


class _Refused(Exception):
    """A read-only check before the plan failed (the mock, screen 1).
    ``lines`` are the red first line and the lines under it. The run
    prints them and exits 1."""

    def __init__(self, lines: Iterable[str]) -> None:
        self.lines = list(lines)
        super().__init__(self.lines[0] if self.lines else "refused")


# ---------------------------------------------------------------------------
# the screen
# ---------------------------------------------------------------------------


class _Screen:
    """The one output channel of the pilot.

    On a terminal that takes VT processing the screen is styled: the
    colors, the box, the rules and the glyphs of the mock. Otherwise
    it is plain: the same words, no color, the mark words ok, FAIL and
    flag, and the clock time before each line. An injected ``say``
    (the tests) gets the plain lines with no clock time.
    """

    def __init__(self, *, say: Callable | None = None,
                 ask: Callable | None = None, stream: Any = None,
                 plain: bool = False,
                 clock: Callable[[], str] | None = None) -> None:
        self._say = say
        self._ask = ask or input
        self.stream = stream if stream is not None else sys.stdout
        if say is not None or plain:
            self.styled = False
        else:
            self.styled = (theme.stream_wants(self.stream)
                           and theme.enable_vt())
        self.glyph_set = (theme.glyph_set(self.stream) if self.styled
                          else "plain")
        self.marks = theme.GLYPH_SETS[self.glyph_set]
        self.stamp = (not self.styled) and say is None
        self._clock = clock or (lambda: datetime.now().strftime("%H:%M:%S"))
        self.asking = False

    # -- the pieces ----------------------------------------------------

    def c(self, color: str, text: str) -> str:
        return theme.paint(color, text) if self.styled else str(text)

    @property
    def sep(self) -> str:
        return (" " + self.c("dim", "·") + " ") if self.styled else ", "

    def join(self, *parts: str | None) -> str:
        return self.sep.join(part for part in parts if part)

    def front(self, survey_argument: str, *extra: str) -> str:
        return self.c("b", progress.front_door(survey_argument, *extra))

    # -- the output ----------------------------------------------------

    def emit(self, text: str = "") -> None:
        for line in str(text).split("\n"):
            if self._say is not None:
                self._say(line)
                continue
            if self.stamp and line.strip() and not line.startswith("--"):
                line = f"{self._clock()} {line}"
            try:
                self.stream.write(line + "\n")
                self.stream.flush()
            except (OSError, ValueError):
                pass

    def line(self, text: str = "", indent: int = 2) -> None:
        if not text:
            self.emit("")
            return
        pad = indent if self.styled else max(indent - 2, 0)
        self.emit(" " * pad + str(text))

    def dim(self, text: str, indent: int = 2) -> None:
        self.line(self.c("dim", text), indent)

    def mark(self, kind: str, text: str, detail: str | None = None, *,
             whole: bool = False, indent: int = 2) -> None:
        """One status line: done (✓, green), flag (⚑, yellow) or fail
        (✗, red). ``whole`` paints the text too."""
        color = {"done": "g", "flag": "y", "fail": "r"}[kind]
        if self.styled:
            glyph = self.marks[kind]
            body = (self.c(color, glyph + " " + text) if whole
                    else self.c(color, glyph) + " " + text)
            tail = (" " + self.c("dim", "· " + detail)) if detail else ""
            self.line(body + tail, indent)
            return
        word = self.marks[kind]
        tail = (", " + detail) if detail else ""
        self.line(f"{word:<6}{text}{tail}", indent)

    def blank(self) -> None:
        self.emit("")

    def rule(self, title: str) -> None:
        self.emit("")
        self.emit(theme.rule(title) if self.styled
                  else theme.plain_rule(title))

    def stop_rule(self, title: str, *, by_you: bool = False) -> None:
        """One blank line, then the stop rule (the mock, 15 and 16: a
        blank line comes before each rule)."""
        self.emit("")
        self.emit(theme.stop_rule(title, by_you=by_you,
                                  glyph_set_name=self.glyph_set))

    def end_prompt_line(self) -> None:
        """End the line of a prompt that a Ctrl-C cut: the cursor is
        still after the prompt. The lines of ``say`` are whole."""
        if self._say is not None:
            return
        try:
            self.stream.write("\n")
            self.stream.flush()
        except (OSError, ValueError):
            pass

    def box(self, title: str) -> None:
        self.emit("")
        self.emit(theme.box(title) if self.styled
                  else theme.plain_box(title))

    def ask(self, prompt: str) -> str | None:
        """One typed line. None at the end of input."""
        shown = self.c("b", prompt) if self.styled else prompt
        self.asking = True
        try:
            answer = str(self._ask(shown) or "")
        except EOFError:
            answer = None
        self.asking = False
        return answer

    @contextlib.contextmanager
    def live(self, render: Callable[[float], str],
             run_text: Callable[[], str] | None = None):
        """The live region of a task that the pilot runs itself, on a
        styled screen only. ``render(seconds)`` gives the task line.
        ``run_text()`` gives live line 1, the run line (the mock: where
        the screen shows only the task line, live line 1 is the run
        line with the run clock)."""
        if not self.styled:
            yield None
            return
        started = time.monotonic()

        def texts() -> list[str]:
            task = render(time.monotonic() - started)
            return [run_text(), task] if run_text is not None else [task]

        held = progress.LiveBlock(2 if run_text is not None else 1)
        held.start(self.stream, tick=texts)
        held.show(texts())
        try:
            yield held
        except BaseException as exc:
            # A Ctrl-C keeps the live lines on the screen and only ends
            # the last one (progress.LiveBlock).
            held.finish(None,
                        interrupted=isinstance(exc, KeyboardInterrupt))
            raise
        held.finish(None)


# ---------------------------------------------------------------------------
# the pilot
# ---------------------------------------------------------------------------


class _Pilot:
    """One run of the pilot. The methods follow the run order."""

    def __init__(self, survey: Path, survey_argument: str, schema: Path,
                 screen: _Screen, spawn: Callable, sweep: Callable, *,
                 headless: bool, consent_recorded: bool) -> None:
        self.survey = survey
        self.arg = survey_argument
        self.schema = schema
        self.screen = screen
        self._spawn = spawn
        self.sweep = sweep
        self.headless = headless
        self.consent_recorded = consent_recorded
        self.started_utc = progress.now_utc()
        self.skipped_docs: list[str] = []
        self.failed_row = 0
        self.last_failed: str | None = None
        self.doing: tuple[str, str] | None = None
        self.sweep_needs: dict[str, list[str]] = {}
        self.section_clock: dict[str, dict[str, Any]] = {}
        # The stale marks (progress.Tasks) and the reasons that the
        # plan prints, found once before the plan.
        self.stale: dict[str, dict[str, str]] = {"sources": {},
                                                 "cards": {}}
        self.stale_notes: dict[str, dict[str, Any]] = {}
        # The approved cards that got a new flag, by section code.
        self.reopen_view: dict[str, dict[str, Any]] = {}
        # The stop reason that the last child wrote (record_stop).
        self.stop_lines: list[Any] | None = None
        # The line "The run checks weight and lstatus after the last
        # source search." prints one time in a run.
        self.gate_later_said = False
        held = progress.Tasks(self.survey, self.schema, skipped=(),
                              stale=self.stale)
        self.work = held.work
        self.cards_dir = held.cards_dir

    # -- the shared pieces ---------------------------------------------

    def tasks(self, *, strict: bool = True) -> progress.Tasks:
        """The tasks, read from the disk now. ``strict`` stops the run
        when the saved cards cannot be read: the run would otherwise
        see no card and code every variable again (billable)."""
        held = progress.Tasks(self.survey, self.schema,
                              skipped=self.skipped_docs, stale=self.stale)
        if strict and held.cards_problem:
            raise _Halt("the saved cards", [
                "The run cannot read the saved cards in "
                + self.display_path(held.cards_dir) + ".",
                ("dim", held.cards_problem),
                "Nothing changed. Check the file that the error names, "
                "then run harmonization again."],
                go_on=None, status=False)
        return held

    @contextlib.contextmanager
    def environment(self):
        """The environment of every child, restored at the end."""
        values = {progress.ENV_PILOT: "1",
                  progress.ENV_RUN_STARTED: self.started_utc,
                  progress.ENV_SCHEMA: str(self.schema),
                  progress.ENV_SKIPPED: json.dumps([]),
                  progress.ENV_STALE: json.dumps(self.stale),
                  "GLD_THEME": "styled" if self.screen.styled else "plain",
                  "GLD_GLYPHS": self.screen.glyph_set}
        if not self.screen.styled:
            values["GLD_PLAIN"] = "1"
        keys = list(values) + [progress.ENV_TRY, progress.ENV_TRY_STARTED]
        held = {key: os.environ.get(key) for key in keys}
        os.environ.update(values)
        os.environ.pop(progress.ENV_TRY, None)
        os.environ.pop(progress.ENV_TRY_STARTED, None)
        try:
            yield
        finally:
            for key, value in held.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    @contextlib.contextmanager
    def stop_file(self):
        """The file for the stop reason of one child (GLD_STOP_FILE,
        progress.record_stop). It lives in the temporary folder of the
        machine, outside the survey folder. After the child ends, the
        pilot keeps the lines in ``stop_lines`` and removes the file."""
        self.stop_lines = None
        target: Path | None = None
        try:
            handle, name = tempfile.mkstemp(prefix="gld-stop-",
                                            suffix=".json")
            os.close(handle)
            target = Path(name)
            os.environ[progress.ENV_STOP_FILE] = str(target)
        except OSError:
            os.environ.pop(progress.ENV_STOP_FILE, None)
        try:
            yield
        finally:
            os.environ.pop(progress.ENV_STOP_FILE, None)
            if target is not None:
                self.stop_lines = progress.read_stop(target)
                try:
                    target.unlink()
                except OSError:
                    pass

    def spawn(self, command: str, *, doing: tuple[str, str] | None = None,
              attempt: int | None = None) -> int:
        """Start one child. A zero exit ends the row of failed
        variables. A Ctrl-C exit code stops the run. The child's stop
        reason, if it wrote one, is in ``stop_lines`` after."""
        self.doing = doing
        if attempt is None:
            os.environ.pop(progress.ENV_TRY, None)
        else:
            os.environ[progress.ENV_TRY] = str(attempt)
        with self.stop_file():
            held = int(self._spawn(command))
        os.environ.pop(progress.ENV_TRY, None)
        if held in INTERRUPT_CODES:
            raise _Interrupted()
        self.doing = None
        if held == 0:
            self.failed_row = 0
        return held

    def spawn_captured(self, command: str) -> tuple[int, str]:
        with self.stop_file():
            if self._spawn is _default_spawn:
                held, text = _captured_spawn(command)
            else:
                held, text = int(self._spawn(command)), ""
        if held in INTERRUPT_CODES:
            raise _Interrupted()
        if held == 0:
            self.failed_row = 0
        return held, text

    def run_status(self, tasks: progress.Tasks | None = None, *,
                   bar: bool = True) -> str:
        """The run line that stays on the screen: the full bar."""
        tasks = tasks or self.tasks(strict=False)
        tokens = progress.elapsed_tokens(self.work, self.started_utc)
        return progress.run_line(tasks, started_utc=self.started_utc,
                                 tokens=tokens,
                                 plain=not self.screen.styled,
                                 with_bar=bar, limit=None)

    def live_run_text(self) -> Callable[[], str]:
        """Live line 1 of a task that the pilot runs itself: the run
        line, within the width of a live line. The tasks are read once;
        the token count is read again every 5 seconds."""
        tasks = self.tasks(strict=False)
        held = {"tokens": None, "read": -math.inf}

        def text() -> str:
            now = time.monotonic()
            if now - held["read"] >= 5.0:
                held["read"] = now
                try:
                    held["tokens"] = progress.elapsed_tokens(
                        self.work, self.started_utc)
                except Exception:  # noqa: BLE001 - the number is left out
                    held["tokens"] = None
            return "  " + progress.run_line(
                tasks, started_utc=self.started_utc,
                tokens=held["tokens"], plain=False)

        return text

    def approved_line(self, tasks: progress.Tasks) -> str:
        approved, of = tasks.approved()
        share = (100 * approved) // of if of else 0
        return f"approved {approved:,} of {of:,} variables ({share}%)"

    def label(self, tasks: progress.Tasks, sp: progress.Section) -> str:
        """The section label of the cards, which the Stata check and
        the review take."""
        for name in sp.coded:
            held = str(tasks.cards[name].get("section") or "")
            if held:
                return held
        return sp.name

    @staticmethod
    def reason_words(reason: Any, variable: str | None = None) -> str | None:
        """The sentence for one recorded reason (the mock, 14.2 and
        14.3), from the one table of the child screens, or None."""
        try:
            import child_screen  # noqa: PLC0415

            held = child_screen.session_sentence(reason, variable=variable)
        except Exception:  # noqa: BLE001 - the short table stands in
            held = None
        return held or progress.reason_sentence(reason)

    def failure_reason(self, variable: str) -> str | None:
        import request_log  # noqa: PLC0415

        try:
            rows = request_log.failed_variable_cards(self.work)
        except Exception:  # noqa: BLE001 - a missing reason is omitted
            return None
        for row in rows:
            if row.get("variable") == variable:
                return self.reason_words(row.get("reason"), variable)
        return None

    def section_reason(self, code: str) -> str | None:
        import request_log  # noqa: PLC0415

        try:
            rows = request_log.failed_section_attempts(self.work)
        except Exception:  # noqa: BLE001 - a missing reason is omitted
            return None
        for row in rows:
            if (str(row.get("section") or "").casefold()
                    == code.casefold() and row.get("kind") == "candidates"):
                return self.reason_words(row.get("reason"))
        return None

    def display_path(self, path: Path) -> str:
        """A path from the folder that holds Work, as the mock prints."""
        base = self.work.parent.parent
        try:
            return str(Path(path).relative_to(base))
        except ValueError:
            return str(path)

    # -- the whole run -------------------------------------------------

    def run(self) -> int:
        try:
            tasks = self.tasks()
            self.find_stale(tasks)
            tasks = self.tasks()
            self.reopen_view = self.preview_reopen(tasks)
            if not tasks.work_left() and not self.reopen_view:
                self.finished_form(tasks)
                return 0
            if self.machine_refused(tasks):
                return 1
            self.plan(tasks)
            if not self.consent(tasks):
                return 0
            self.part_prepare()
            self.part_questionnaires()
            self.part_sources()
            self.part_sections()
            self.end_box()
            return 0
        except (KeyboardInterrupt, _Interrupted):
            self.interrupted()
            return 130
        except _Refused as refused:
            self.refuse(refused.lines)
            return 1
        except _Halt as halt:
            self.show_stop(halt)
            return halt.code

    def refuse(self, lines: list[str]) -> None:
        """The lines of a check before the plan that failed (the mock,
        screen 1): the red first line, the lines under it, and
        "Nothing ran." at the end."""
        s = self.screen
        if not lines:
            return
        s.mark("fail", lines[0], whole=True)
        rest = list(lines[1:])
        if rest:
            rest[-1] = rest[-1] + " Nothing ran."
        else:
            rest = ["Nothing ran."]
        for text in rest:
            s.line(text, 4)

    # -- screen 1: nothing to do ---------------------------------------

    def finished_form(self, tasks: progress.Tasks) -> None:
        s = self.screen
        s.box(f"GLD HARMONIZATION · {self.survey.name}")
        s.line(progress.run_line(tasks, plain=not s.styled))
        s.blank()
        if self.complete(tasks):
            _, of = tasks.approved()
            s.mark("done", "The survey is complete.", whole=True)
            s.line(f"All {of:,} variables have an approved card, and "
                   "Stata agrees on each card.", 4)
        s.dim("The run has nothing to do. To see the status, run: "
              + progress.front_door(self.arg, "--status"))

    def complete(self, tasks: progress.Tasks) -> bool:
        approved, of = tasks.approved()
        if not of or approved != of:
            return False
        return all(not sp.differs and not sp.unstamped
                   for sp in tasks.sections())

    # -- screen 1: the checks of the machine ---------------------------

    def stata_waits(self, tasks: progress.Tasks) -> bool:
        """Part 1 or a Stata check waits: a section has a variable to
        code or a card with no Stata result."""
        return (not tasks.prep_done
                or any(sp.uncoded or sp.unstamped
                       for sp in tasks.sections()))

    def model_waits(self, tasks: progress.Tasks) -> bool:
        """A billable task waits, and the run may do it. A requested
        run with no billable consent does the free steps only."""
        if self.headless and not self.consent_recorded and tasks.prep_done:
            return False
        return not tasks.prep_done or self.billable_left(tasks)

    def machine_refused(self, tasks: progress.Tasks) -> bool:
        """The three read-only checks of the machine before the plan:
        the model connection, Stata and readiness. Each check runs
        only when its work waits. The first check that fails prints
        its lines, and the run exits 1."""
        s = self.screen
        again = f"Then run {progress.front_door(self.arg)} again. Nothing ran."
        if self.model_waits(tasks) and not _team_name():
            s.mark("fail", "The model connection is not set up on this "
                           "machine.", whole=True)
            s.line("WB_TEAM_NAME is empty. Run harmonization-readiness "
                   "--configure.", 4)
            s.line(again, 4)
            return True
        if self.stata_waits(tasks) and not _find_stata():
            need = ("The data preparation and the Stata checks need it."
                    if not tasks.prep_done else "The Stata checks need it.")
            s.mark("fail", "Stata was not found on this machine.",
                   whole=True)
            s.line(need, 4)
            s.line("Set STATA_EXE with harmonization-readiness --configure.",
                   4)
            s.line(again, 4)
            return True
        if not tasks.prep_done:
            states = _readiness_lines(self.work.parent)
            if states is not None:
                s.mark("fail", f"Readiness has not cleared "
                               f"{self.survey.name}.", whole=True)
                short = all(len(text) < 30 for text in states)
                if short:
                    s.line(s.sep.join(states), 4)
                else:
                    for text in states:
                        s.line(text, 4)
                s.line(f"Run harmonization-readiness \"{self.arg}\" first. "
                       "Nothing ran.", 4)
                s.dim("harmonization-prep --force skips this check.", 4)
                return True
        return False

    # -- screen 3: the saved results whose inputs changed --------------

    def find_stale(self, tasks: progress.Tasks) -> None:
        """Find the saved results whose inputs changed, one time before
        the plan. It reads files only. A source list that is out of
        date puts its section back on the list: the run searches again
        and codes each variable again. A card whose inputs changed
        goes back on the list too, so the Stata check never refuses it
        later. A check that cannot run marks nothing.

        The saved dataset comes first. When the survey folder moved,
        or its Work folder came from another copy of the survey, every
        input record of a card names the old folder, so every card
        would look changed. The run then stops before the plan with
        the sentence of the mock (14.3), and it marks no card."""
        marks: dict[str, dict[str, str]] = {"sources": {}, "cards": {}}
        notes: dict[str, dict[str, Any]] = {}
        if tasks.prep_done and self.saved_dataset_moved():
            raise _Refused(MOVED_LINES)
        self.source_changed_stop(tasks)
        if tasks.prep_done:
            sections = tasks.sections()
            for sp in sections:
                for name in sp.coded:
                    card = tasks.cards[name]
                    reason = self.card_stale_reason(card)
                    held = progress.card_mark(card) if reason else None
                    if held is None:
                        continue
                    marks["cards"][name] = held
                    notes.setdefault(sp.code, {}).setdefault(
                        "cards", {})[name] = reason
            # A source list matters only to a variable that the run
            # codes: the variable step refuses a source list that is
            # out of date, and so does the check of weight and lstatus
            # that each variable passes. A section whose variables all
            # have a card keeps its cards: a new search would make each
            # of them stale, and each new coding is billable.
            coding = {sp.code for sp in sections
                      if sp.uncoded or any(name in marks["cards"]
                                           for name in sp.coded)}
            if coding:
                coding |= {sp.code for sp in sections
                           if set(sp.targets) & CRITICAL_VARIABLES}
            for sp in sections:
                path = progress.candidates_path(self.work, sp.code)
                if progress.source_entries(path) is None:
                    continue
                # A list whose last search failed or did not end is not
                # current. The variable step and the check of weight and
                # lstatus refuse it, so the run searches again, also in a
                # section with every card (fix4 round 2).
                record = self.source_record(sp.code)
                if record == "not_current":
                    reason = ("The last source search did not finish. The "
                              "saved list is not current.")
                elif record == "none":
                    # A list from before 2026-09-22 (e09b698), or from a
                    # copied Work folder, has no record of its search. The
                    # variable step and the check of weight and lstatus
                    # refuse it, so the run searches again (fix4 round 3).
                    reason = ("The run has no record of the search that "
                              "saved this source list.")
                elif sp.code not in coding:
                    continue
                else:
                    reason = self.source_stale_reason(sp.code)
                mark = progress.file_mark(path) if reason else None
                if mark is None:
                    continue
                marks["sources"][sp.code] = mark
                notes.setdefault(sp.code, {})["source"] = reason
                # The new search changes the source list, and each card
                # of the section records the old one: each is coded
                # again.
                for name in sp.coded:
                    held = progress.card_mark(tasks.cards[name])
                    if held:
                        marks["cards"][name] = held
        self.stale = marks
        self.stale_notes = notes
        os.environ[progress.ENV_STALE] = json.dumps(marks)

    def source_changed_stop(self, tasks: progress.Tasks) -> None:
        """Stop before the plan when a saved source list changed outside
        the run (the mock, 14.5). section_state keeps the hash of each
        source list that a search saved. A hand edit, or a copy from
        another folder, breaks it. The variable step and the check of
        weight and lstatus refuse such a list, so the run could not code
        a variable of the section. Only a new search replaces the file,
        and it is billable, so the person decides. A list that was saved
        again with the same content still matches (the hash is of the
        content). It reads files only."""
        sections = tasks.sections()
        for index, sp in enumerate(sections, 1):
            path = progress.candidates_path(self.work, sp.code)
            if not path.is_file() or progress.source_problem(path):
                continue
            try:
                status = section_state.current_status(self.survey, sp.code,
                                                      "candidates")
                if not status or status.get("status") != "succeeded":
                    continue
                section_state.load_current(self.survey, sp.code,
                                           "candidates")
            except Exception as exc:  # noqa: BLE001 - the reason decides
                import child_screen  # noqa: PLC0415

                if not child_screen.source_changed(str(exc)):
                    continue
                where = self.display_path(self.work)
                raise _Halt(f"section {index} of {len(sections)}, "
                            f"{sp.name}", [
                    f"The source list of {sp.name} changed outside the "
                    "run.",
                    ("dim", self.display_path(path)),
                    "Nothing changed."],
                    actions=[f"To search the {sp.name} sources again, move "
                             f"this file out of {where}."],
                    go_on="Then run:",
                    after=["The new search is billable."], status=False)

    def saved_dataset_moved(self) -> bool:
        """True when the assembly plan of part 1 names a saved dataset
        other than the one in this survey folder. The check is the one
        of execution_context._approved_plan ("the approved assembly
        receipt names a different saved dataset"), which each variable
        step makes before its first model call. It reads files only. A
        plan that cannot be read, or that names no saved dataset,
        answers False: the other checks name that problem."""
        try:
            import execution_context  # noqa: PLC0415

            paths = execution_context.default_paths(self.survey)
            report = progress.read_json(paths["assembly_plan"])
            if not report:
                return False
            here = Path(paths["assembled"]).resolve()
            final = ((report.get("stata") or {}).get("final_run") or {})
            for saved in (report.get("saved"), final.get("saved")):
                if saved and Path(str(saved)).resolve() != here:
                    return True
        except Exception:  # noqa: BLE001 - a check that fails marks nothing
            return False
        return False

    def source_stale_reason(self, code: str) -> str | None:
        """Why the saved source list of one section is out of date, or
        None. The check compares the inputs that the search recorded
        with the files now: the search prompt and its answer form, the
        GLD variable pages, the questionnaires, the survey context,
        the list of crosswalk files and the assembled data."""
        try:
            status = section_state.current_status(self.survey, code,
                                                  "candidates")
        except Exception:  # noqa: BLE001 - an unreadable record marks nothing
            return None
        if not status or status.get("status") != "succeeded":
            return None
        saved = (status.get("input_receipt") or {}).get("inputs")
        if not isinstance(saved, dict) or not saved:
            return None
        try:
            now = self.search_inputs_now(code, saved)
        except Exception:  # noqa: BLE001 - a check that fails marks nothing
            return None
        # A JSON input that was saved again with the same content is
        # not a change (section_state.same_inputs).
        changed = {key for key, value in now.items()
                   if key in saved
                   and not section_state.same_inputs(saved[key], value)}
        assembly = saved.get("assembly")
        if isinstance(assembly, dict) and self.card_stale_reason(
                {"provenance": {"input_revision": assembly}}):
            changed.add("assembly")
        for keys, sentence in (
                ({"schema", "prompt"}, "The source list is out of date "
                                       "after a code update."),
                ({"question_index", "questionnaire_pdf"},
                 "The source list is out of date. A questionnaire changed "
                 "after the search."),
                ({"gld_targets"}, "The source list is out of date. The GLD "
                                  "variable pages changed after the search."),
                ({"assembly"}, "The source list is out of date. The "
                               "assembled dataset changed after the "
                               "search."),
                ({"survey_context"}, "The source list is out of date. The "
                                     "survey context changed after the "
                                     "search."),
                ({"crosswalk_inventory"}, "The source list is out of date. "
                                          "The list of crosswalk files "
                                          "changed after the search.")):
            if keys & changed:
                return sentence
        return None

    def search_inputs_now(self, code: str, saved: dict) -> dict[str, Any]:
        """The inputs of the source search as the files are now, for
        the keys that the saved record holds. The fingerprints come
        from section_agent.py, the step that records them."""
        import execution_context  # noqa: PLC0415
        import section_agent  # noqa: PLC0415

        fingerprint = section_agent._file_fingerprint
        paths = execution_context.default_paths(self.survey)
        now: dict[str, Any] = {}
        if "schema" in saved:
            now["schema"] = fingerprint(section_agent.CANDIDATE_SCHEMA_PATH)
        if "prompt" in saved:
            now["prompt"] = fingerprint(section_agent.CANDIDATE_PROMPT_PATH)
        if "gld_targets" in saved:
            now["gld_targets"] = {
                target["variable"]: target["fingerprint"]
                for target in section_agent.load_targets(self.schema, code)}
        if "question_index" in saved or "questionnaire_pdf" in saved:
            try:
                _, documents, files = section_agent._load_index(
                    paths["question_index"])
            except ValueError:
                # A questionnaire that is not complete stops part 2.
                documents, files = None, None
            if files is not None:
                now["question_index"] = {slug: fingerprint(files[slug])
                                         for slug in sorted(files)}
                now["questionnaire_pdf"] = {
                    slug: fingerprint(documents[slug])
                    for slug in sorted(documents)}
        if "survey_context" in saved and paths["survey_context"].is_file():
            now["survey_context"] = fingerprint(paths["survey_context"])
        if "crosswalk_inventory" in saved:
            now["crosswalk_inventory"] = (
                fingerprint(paths["crosswalks"])
                if paths["crosswalks"].is_file() else None)
        return now

    # The reasons of execution_context.validate_receipt that mean an
    # input changed after the run coded the card (the mock, 14.3).
    _CARD_CHANGES = (
        ("questionnaire or candidate evidence changed",
         "The questionnaire or the source list changed"),
        ("source metadata changed", "The raw data changed"),
        ("the approved assembly differs", "The assembled dataset changed"),
        ("the approved crosswalk", "A crosswalk file changed"))

    def card_stale_reason(self, card: dict) -> str | None:
        """What changed after the run coded this card, as the start of a
        sentence, or None. A card with no input record, or a check that
        fails for another reason, marks nothing: the other checks of
        the run name those problems."""
        receipt = (card.get("provenance") or {}).get("input_revision")
        if not isinstance(receipt, dict) or receipt.get("schema_version") != 1:
            return None
        try:
            import execution_context  # noqa: PLC0415

            execution_context.validate_receipt(receipt, self.survey)
        except Exception as exc:  # noqa: BLE001 - the reason decides
            text = str(exc)
            for head, sentence in self._CARD_CHANGES:
                if text.startswith(head):
                    return sentence
        return None

    # -- screen 3: the approved cards that got a new flag ----------------

    def preview_reopen(self, tasks: progress.Tasks) -> dict[str, dict]:
        """The approved cards that got a new flag after the approval
        (decision 3 of the mock), by section code. It reads files
        only: the review opens the cards again after the yes."""
        approved = [(sp.code, name) for sp in tasks.sections()
                    for name in sp.approved]
        if not approved:
            return {}
        try:
            review = harmonize._review_module()
            loop = review.ReviewLoop(self.survey, cards_dir=self.cards_dir,
                                     say=lambda _text: None, no_sweep=True,
                                     quiet=True)
            loop._cards = dict(tasks.cards)
        except Exception:  # noqa: BLE001 - the preview is optional
            return {}
        held: dict[str, dict] = {}
        for code, name in approved:
            try:
                found = loop._new_flag(tasks.cards[name])
            except Exception:  # noqa: BLE001 - an undated card stays
                found = None
            if found:
                entry = held.setdefault(code, {"names": [], "kinds": set()})
                entry["names"].append(name)
                entry["kinds"].add(found[0])
        return held

    def reopen(self, label: str | None = None) -> None:
        """Open again each approved card that got a new flag, so the
        review shows it first. ``label`` limits it to one section. A
        failure never stops the run: the review finds the cards too."""
        try:
            review = harmonize._review_module()
            review.reopen_new_flags(self.survey, cards_dir=self.cards_dir,
                                    section=label)
        except Exception:  # noqa: BLE001 - the review opens them itself
            pass

    # -- screen 2 and 3: the plan --------------------------------------

    def plan(self, tasks: progress.Tasks) -> None:
        s = self.screen
        s.box(f"GLD HARMONIZATION · {self.survey.name} · plan")
        docs = tasks.questionnaires()
        resume = tasks.prep_done and docs and all(q.encoded for q in docs)
        if resume:
            self.plan_resume(tasks)
        else:
            self.plan_fresh(tasks)
        if self.billable_left(tasks):
            self.plan_leaves(tasks)
        self.plan_needs(tasks, estimates=not resume)
        if self.headless:
            s.blank()
            if self.consent_recorded:
                s.line("Remote run: the run asks no question. The request "
                       "allows the billable steps. Your review waits for "
                       "the laptop.")
            else:
                s.line("Remote run: the run asks no question. The request "
                       "allows only the free steps.")

    def billable_left(self, tasks: progress.Tasks) -> bool:
        return (any(not q.encoded for q in tasks.questionnaires())
                or any(not sp.has_sources or sp.uncoded
                       for sp in tasks.sections()))

    def _plan_row(self, number: int, label: str, text: str) -> None:
        s = self.screen
        s.line(f"{s.c('c', str(number))}  {label:<28}{text}")

    def _detail(self, head: str, parts: list[str]) -> str:
        """The head word, then the dim facts: "billable · 23 pages"."""
        s = self.screen
        if s.styled:
            return head + " " + s.c("dim", "· " + " · ".join(parts))
        return head + ", " + ", ".join(parts)

    def plan_fresh(self, tasks: progress.Tasks) -> None:
        s = self.screen
        sections = tasks.sections()
        docs = tasks.questionnaires()
        s.rule("what runs, in order")
        done = s.c("g", s.marks["done"] + " done") if s.styled \
            else "done"
        bill = s.c("y", "billable")
        self._plan_row(1, "prepare the data", done if tasks.prep_done
                       else s.c("dim", "free, with billable steps that "
                                       "ask their own yes"))
        pending = [q for q in docs if not q.encoded]
        if not docs:
            self._plan_row(2, "encode the questionnaires",
                           s.c("y", s.marks["flag"] + " none found"))
            s.dim("doc-review filed none, and "
                  + os.path.join("Doc", "Questionnaires")
                  + " holds no PDF.", 9)
        elif not pending:
            self._plan_row(2, "encode the questionnaires", done)
        else:
            label = "encode " + progress.count(len(pending),
                                               "questionnaire")
            pages = [len(q.unread_pages) if q.partial else q.pages
                     for q in pending]
            if all(pages):
                calls = sum(q.calls - q.calls_done for q in pending)
                tokens = calls * _CALL_TOKENS + sum(pages) * _PAGE_TOKENS
                text = self._detail(bill, [
                    progress.count(sum(pages), "page"),
                    progress.count(calls, "model call"),
                    f"about {tokens:,} tokens"])
            else:
                text = bill
            self._plan_row(2, label, text)
            if not tasks.filed_by_doc_review:
                s.dim(f"doc-review filed none. The run uses the "
                      f"{progress.count(len(docs), 'PDF')} under "
                      + os.path.join("Doc", "Questionnaires") + ".", 9)
        waits = s.c("dim", "waits for a questionnaire")
        search = [sp for sp in sections if not sp.has_sources]
        if not docs:
            self._plan_row(3, "find the sources", waits)
        elif not search:
            self._plan_row(3, "find the sources", done)
        else:
            what = (progress.count(len(sections), "section")
                    if len(search) == len(sections)
                    else f"{len(search)} of "
                         f"{progress.count(len(sections), 'section')}")
            self._plan_row(3, "find the sources", self._detail(
                bill, [what, "one model session each"]))
        variables = sum(len(sp.targets) for sp in sections)
        label = "code " + progress.count(len(sections), "section")
        if not docs:
            self._plan_row(4, label, waits)
        else:
            # The row stays within 99 columns: "a second after a failure"
            # prints on the dim line under the section names.
            self._plan_row(4, label, self._detail(bill, [
                progress.count(variables, "variable"),
                "one model session each"]))
        row: list[str] = []
        for sp in sections:
            row.append(f"{sp.name} {len(sp.targets)}")
            if len(row) == 4:
                s.line(" · ".join(row) if s.styled else ", ".join(row), 9)
                row = []
        if row:
            s.line(" · ".join(row) if s.styled else ", ".join(row), 9)
        if docs:
            s.dim("A variable that fails gets a second session.", 9)
        s.dim("In each section, the run codes each variable and checks "
              "the numbers in Stata.")
        s.dim("Then you review the cards.")
        s.blank()
        s.line(f"The run has {progress.count(tasks.total(), 'task')}. "
               "The percentage counts the finished tasks.")
        kinds = tasks.breakdown()
        words = {"data preparation": ("data preparation",
                                      "data preparations"),
                 "questionnaire call": ("questionnaire call",
                                        "questionnaire calls"),
                 "benchmark fetch": ("benchmark fetch",
                                     "benchmark fetches"),
                 "source search": ("source search", "source searches"),
                 "variable": ("variable", "variables"),
                 "Stata check": ("Stata check", "Stata checks")}
        parts = [progress.count(n, *words[kind]) for kind, n in
                 kinds.items()]
        # One dim span per line: a painted separator inside it would
        # reset the color.
        glue = " · " if s.styled else ", "
        s.dim(glue.join(parts[:4]))
        if parts[4:]:
            s.dim(glue.join(parts[4:]))

    def glyph(self, kind: str) -> str:
        """The glyph of a mark inside a line, with its space. The plain
        form has none: the words carry the meaning."""
        return self.screen.marks[kind] + " " if self.screen.styled else ""

    def plan_resume(self, tasks: progress.Tasks) -> None:
        s = self.screen
        s.rule("what is left")
        for sp in tasks.sections():
            rows = self.resume_rows(sp)
            s.line(f"{sp.name:<14}" + rows[0])
            for row in rows[1:]:
                s.line(" " * 14 + row)
        search = [sp for sp in tasks.sections() if not sp.has_sources]
        if search:
            # The order of the fresh plan: the sources of every section
            # first, then each section in turn.
            s.blank()
            s.dim("First the run finds the sources of "
                  + progress.count(len(search), "section")
                  + ". Then it codes the sections, one at a time.")
        s.blank()
        # The plan comes before the yes, so its run line has no clock.
        s.line(progress.run_line(tasks, plain=not s.styled))
        s.line(self.approved_line(tasks))

    def resume_rows(self, sp: progress.Section) -> list[str]:
        """The lines of one section in the resume plan (the mock,
        screen 3): the first line, then the lines under it."""
        s = self.screen
        bill = s.c("y", "(billable)")
        note = self.stale_notes.get(sp.code) or {}
        reopen = self.reopen_view.get(sp.code) or {}
        # A card that the run codes again does not come back to the
        # review: its new card does.
        reopened = [name for name in reopen.get("names") or []
                    if name not in sp.redo]
        kind = ("benchmark flag" if reopen.get("kinds") == {"benchmark"}
                else "flag")
        verb = "has" if len(reopened) == 1 else "have"
        flag_text = (self.glyph("flag")
                     + progress.count(len(reopened), "approved card")
                     + f" {verb} a new {kind}")
        back = (("It comes" if len(reopened) == 1 else "They come")
                + f" back first in the review of {sp.name} "
                + s.c("dim", "(free)") + ".")
        if sp.stale_source and note.get("source"):
            return [s.c("y", self.glyph("flag") + note["source"]),
                    "The run searches again, then codes "
                    + progress.count(len(sp.targets), "variable")
                    + f" {bill}."]
        cards = [name for name in sp.redo
                 if name in (note.get("cards") or {})]
        if cards:
            reasons = {note["cards"][name] for name in cards}
            them = "it" if len(cards) == 1 else "them"
            reason = (f"{reasons.pop()} after the run coded {them}."
                      if len(reasons) == 1 else
                      f"Their inputs changed after the run coded {them}.")
            # The reason prints on its own line, so each line stays
            # within 99 columns.
            rows = [s.c("y", self.glyph("flag")
                        + f"{progress.count(len(cards), 'card')} must be "
                          "coded again."), reason]
            others = len(sp.uncoded) - len(cards)
            again = (f"The run searches again, then codes {them} again"
                     if not sp.has_sources else
                     f"The run codes {them} again")
            if others > 0:
                again += (", then "
                          + progress.count(others, "more variable",
                                           "more variables"))
            rows.append(f"{again} {bill}.")
            if reopened:
                rows.append(s.c("y", flag_text + ".") + " " + back)
            return rows
        parts: list[str] = []
        if not sp.has_sources:
            parts.append(progress.count(len(sp.targets), "variable")
                         + f" to code {bill}")
        elif sp.uncoded:
            parts.append(progress.count(len(sp.uncoded), "variable")
                         + f" to code {bill}")
            parts.append(s.c("dim", "sources found"))
        if sp.has_sources and not sp.uncoded and sp.unstamped:
            parts.append(_waits(len(sp.unstamped))
                         + " for the Stata check " + s.c("dim", "(free)"))
        review = len(sp.waiting) + len(sp.skipped)
        if review:
            parts.append(progress.count(review, "card") + " to review "
                         + s.c("dim", "(free)"))
        if reopened:
            if not parts:
                parts.append(s.c("g", self.glyph("done")
                                 + f"{len(sp.approved)} approved"))
            parts.append(s.c("y", flag_text))
        if not parts:
            parts.append(s.c("g", self.glyph("done")
                             + f"{len(sp.approved)} of {len(sp.targets)} "
                               "approved"))
        rows = [s.sep.join(parts)]
        if reopened:
            rows.append(back)
        return rows

    def _country_year(self) -> tuple[str | None, str | None]:
        context = self.work / "survey_context.json"
        try:
            held = json.loads(context.read_text(encoding="utf-8"))
            country = str(held.get("country") or "").strip() or None
            year = str(held.get("year") or "").strip() or None
            if country and year:
                return country, year
        except (OSError, ValueError, AttributeError):
            pass
        import re  # noqa: PLC0415

        match = re.match(r"([A-Za-z]{3})_(\d{4})_", self.survey.name)
        if match:
            return match.group(1).upper(), match.group(2)
        return None, None

    def plan_leaves(self, tasks: progress.Tasks) -> None:
        s = self.screen
        s.rule("what leaves this machine")
        s.line("Variable names, labels, counts, question text and "
               "questionnaire pages go")
        if tasks.prep_done:
            s.line("to the model on the World Bank gateway. The model gets "
                   "no data row.")
            s.line("The saved files hold no data value.")
        else:
            s.line("to the model on the World Bank gateway. The model gets "
                   "no data row, except")
            s.line("in two optional steps that ask their own yes: the "
                   "label proposals and the")
            s.line("prep agent. The saved files hold no data value.")
        if not tasks.benchmarks_fetched:
            country, year = self._country_year()
            if country and year:
                s.line(f"The benchmark fetch sends the country code "
                       f"{country} and the year {year} to WDI")
                s.line("and ILOSTAT.")
            else:
                s.line("The benchmark fetch sends the country code and "
                       "the year of the survey to WDI")
                s.line("and ILOSTAT.")

    def plan_needs(self, tasks: progress.Tasks, *, estimates: bool) -> None:
        s = self.screen
        s.rule("what needs you")
        if any(not q.encoded for q in tasks.questionnaires()):
            s.line("You answer yes or no for each questionnaire, and you "
                   "review each section.")
        else:
            s.line("You review each section.")
        s.line("The run stops after each section. Press Enter to go on, "
               "or type q to stop.")
        if self.billable_left(tasks):
            s.dim(SESSION_SENTENCE)
        if estimates and any(not q.encoded for q in tasks.questionnaires()):
            s.dim(TOKEN_SENTENCE)

    def consent(self, tasks: progress.Tasks) -> bool:
        if self.headless:
            return True
        docs = tasks.questionnaires()
        if not docs and tasks.prep_done:
            # Nothing can run: the stop of part 2 follows the plan.
            return True
        if not docs:
            prompt = PART_ONE_PROMPT
        elif not self.billable_left(tasks) and tasks.prep_done:
            prompt = REVIEW_ONLY_PROMPT
        else:
            prompt = CONSENT_PROMPT.format(name=self.survey.name)
        self.screen.blank()
        answer = self.screen.ask(prompt)
        if answer is None or answer.strip().casefold() != "yes":
            self.screen.dim("Nothing ran. To see the status, run: "
                            + progress.front_door(self.arg, "--status"))
            return False
        return True

    # -- part 1: prepare the data --------------------------------------

    def part_heading(self, number: int, title: str | None = None, *,
                     status: bool = True) -> None:
        s = self.screen
        s.rule(f"part {number} of {len(PARTS)}: {title or PARTS[number - 1]}")
        if status:
            s.line(self.run_status())

    def part_prepare(self) -> None:
        tasks = self.tasks()
        if tasks.prep_done:
            return
        self.part_heading(1)
        # The data preparation runs with no chat. The prep agent is
        # billable, so it opens only on the [a] key after part 1 (the
        # mock, 4.1 and decision 25).
        command = harmonize._command(harmonize.PREP_MODULE, self.survey,
                                     "--no-chat")
        since = progress.now_utc()
        held = self.spawn(command, doing=("prepared the data", PREP_AGAIN))
        # The sections need the classification and the assembled
        # dataset (the mock, 4.3). With both, the run goes on, also
        # after a later step of the preparation failed: its lines are
        # above, and the sections do not need it.
        if self.tasks().prep_done:
            self.prep_agent_pause()
            return
        raise self.prep_stop(held, since, command)

    def after_part_one(self) -> str:
        """What the run does after part 1, for the key row of the prep
        agent pause. With no questionnaire, the run offered part 1 only,
        and it ends after the pause."""
        tasks = self.tasks()
        docs = tasks.questionnaires(with_skipped=True)
        if not docs:
            return "end the run"
        if any(not q.encoded for q in docs):
            return "go on to the questionnaires"
        if not self.sources_ready(tasks):
            return "go on to the source search"
        return "go on to the sections"

    def prep_agent_pause(self) -> None:
        """The pause at the end of part 1 (the mock, 4.1). [Enter] or
        the end of input goes on. [a] prints the two warnings and the
        instruction, then opens the prep agent. After the chat, the run
        goes on. A headless run has no keyboard, so it does not pause."""
        if self.headless:
            return
        s = self.screen
        go_on = self.after_part_one()
        s.blank()
        s.line(self.run_status())
        s.blank()
        s.line(s.c("y", "The prep agent is billable, and some of its "
                        "answers send data values."))
        s.line("It can explain or change the keys and the joins.")
        agent = "open the prep agent first"
        hint = f"Press Enter to {go_on}, or type a to {agent}."
        if s.styled:
            s.line(f"{s.c('b', '[Enter]')} {go_on}   "
                   f"{s.c('b', '[a]')} {agent}")
        while True:
            if s.styled:
                answer = s.ask(s.marks["live"] + " ")
            else:
                answer = s.ask(hint[:-1] + ": ")
            key = None if answer is None else answer.strip().casefold()
            if key is None or key == "":
                return
            if key == "a":
                break
            s.dim(hint)
        s.line(s.c("y", "Some answers send data values, for example a "
                        "preview of rows.") + " Each change asks for its "
               "own yes.")
        # 40,000 is MAX_REPORT_CHARS of readiness_chat.py.
        s.line(s.c("y", "Answers can send report text, up to 40,000 "
                        "characters for each file."))
        s.line("Ask about the datasets, the keys or the joins.")
        s.line(f"Type exit to {go_on}.")
        command = harmonize._command(harmonize.PREP_MODULE, self.survey,
                                     "--chat-only")
        held = self.spawn(command, doing=(
            "had the prep agent open",
            "Part 1 is done. The next run starts after part 1."))
        if held != 0:
            s.dim(f"The prep agent ended with exit code {held}.")

    def prep_stop(self, held: int, since: str, command: str) -> _Halt:
        """The stop block of part 1, with the cause that the reports of
        the data preparation name (the mock, 4.3). With no named cause
        the block says what is missing, and the exit code is dim."""
        title = f"part 1 of {len(PARTS)}, prepare the data"
        if self.stop_lines:
            return _Halt(title, self.stop_lines, go_on="To go on, run:",
                         after=[PREP_AGAIN], status=False)
        cause = self.prep_cause(held, since)
        if cause is not None:
            lines, after = cause
            return _Halt(title, lines, go_on="To go on, run:",
                         after=after or [PREP_AGAIN], status=False)
        if held == 0:
            lines: list[Any] = ["The data preparation ended, but the "
                                "assembled dataset is still missing."]
        else:
            lines = ["The data preparation stopped with an error, and the "
                     "assembled dataset is missing."]
        lines.append("The lines above show the step that did not run.")
        if held != 0:
            lines.append(("dim", f"exit code {held}"))
        return _Halt(title, lines, by_hand=command, status=False)

    def prep_gate_declined(self, since: str) -> bool:
        """True when the person said no at the label gate of this run:
        the prep log records the answer (runlog, kind "consent")."""
        path = progress.prep_folder(self.work) / "prep_log.jsonl"
        start = progress._parse_utc(since)
        try:
            rows = path.read_text(encoding="utf-8",
                                  errors="replace").splitlines()
        except OSError:
            return False
        for row in rows:
            try:
                entry = json.loads(row)
            except ValueError:
                continue
            if not isinstance(entry, dict) or entry.get("kind") != "consent":
                continue
            moment = progress._parse_utc(entry.get("at"))
            if start is None or moment is None or moment < start:
                continue
            if (entry.get("outcome") == "declined"
                    and "profile is necessary" in str(entry.get("question"))):
                return True
        return False

    def prep_cause(self, held: int, since: str
                   ) -> tuple[list[Any], list[str]] | None:
        """The cause of a part 1 that ended without the assembled
        dataset, from the reports of the data preparation: the lines
        of the stop block and its dim lines. None when the reports name
        no cause."""
        prep = progress.prep_folder(self.work)
        shown = self.display_path(prep)
        classification = progress.read_json(
            prep / progress.CLASSIFICATION_NAME)
        if classification is None:
            if self.prep_gate_declined(since):
                return (["A dataset has no variable labels, and you said "
                         "no to the profile.",
                         "The dataset classification and every later step "
                         "need the profile."],
                        ["Then answer y to the profile workbook. It is "
                         "free."])
            if held == 0:
                return (["You said no to the dataset classification. The "
                         "sections need it."], [])
            return None
        status = classification.get("status")
        if status not in (None, "classified"):
            words = _CLASSIFICATION_WORDS.get(str(status))
            first = ("The dataset classification did not finish: "
                     + words + "." if words else
                     "The dataset classification did not finish.")
            return ([first, "The sections need it."], [])
        if classification.get("no_relevant_dataset"):
            note = os.path.join(shown, "dataset-classification.md")
            return (["The dataset classification found no dataset with GLD "
                     "data, so the run has nothing to assemble.",
                     f"The key search did not run. Check the notes in "
                     f"{note}."], [])
        plan = progress.read_json(prep / progress.ASSEMBLY_PLAN_NAME)
        if plan is None:
            if held == 0:
                return (["You said no to the search for ID keys and joins.",
                         "The sections need the assembled dataset, and the "
                         "run cannot build it without the keys."], [])
            return None
        status = plan.get("status")
        stata = plan.get("stata") if isinstance(plan.get("stata"),
                                                dict) else {}
        step = stata.get("stopped_at_step") or "?"
        if status == "planned" and stata.get("status") == "no_stata":
            return (["Stata was not found on this machine. The run wrote "
                     "assembly.do and did not run it.",
                     "Set STATA_EXE with harmonization-readiness "
                     "--configure."], [])
        if status == "planned":
            return (["You skipped the Stata check run of assembly.do, so the "
                     "run has no assembled dataset.",
                     "The sections need it."], [])
        if status == "keep_not_chosen" and stata.get("recount_declined"):
            return ([f"You skipped the new Stata count of step {step}. "
                     "Stata did not save the assembled dataset."], [])
        if status == "keep_not_chosen":
            return ([f"You typed no valid keep rule for step {step}. Stata "
                     "did not save the assembled dataset."], [])
        if status == "keep_chosen":
            return (["You skipped the final Stata run. Stata did not save "
                     "the assembled dataset."], [])
        if status == "stata_failed":
            errors = [str(e) for e in plan.get("errors") or [] if str(e)]
            lines: list[Any] = ["Stata stopped while it ran assembly.do. "
                                "The run has no assembled dataset."]
            if errors:
                lines.append(("dim", errors[-1]))
            lines.append("The log is in "
                         + os.path.join(shown, "stata_scratch") + ".")
            return (lines, [])
        if status == "incomplete":
            names = [str(item.get("dataset") if isinstance(item, dict)
                         else item) for item in plan.get("no_join") or []]
            first = (f"The key search found no join for {_names(names)}."
                     if names else "The key search did not join every "
                                   "dataset.")
            return ([first, "Stata did not start, so the run has no "
                            "assembled dataset."], [])
        if status == "no_plan":
            reason = str(plan.get("reason") or "").strip().rstrip(".")
            first = ("The run has no assembly plan: " + reason + "."
                     if reason else "The run has no assembly plan.")
            return ([first, "The sections need the assembled dataset."], [])
        if status == "assembled":
            return (["The assembled dataset is missing. The next run "
                     "prepares the data again (part 1)."], [])
        return None

    # -- part 2: the questionnaires ------------------------------------

    def part_questionnaires(self) -> None:
        tasks = self.tasks()
        docs = tasks.questionnaires(with_skipped=True)
        title = f"part 2 of {len(PARTS)}, the questionnaires"
        where = os.path.join("Doc", "Questionnaires")
        if not docs:
            raise _Halt(title, [
                f"The run found no questionnaire. doc-review filed none, "
                f"and {where} holds no PDF.",
                "The source search needs at least one questionnaire."],
                go_on=f"Put the questionnaire PDFs under {where}. Then run:")
        pending = [q for q in docs if not q.encoded]
        if not pending:
            return
        if self.headless and not self.consent_recorded:
            self.free_steps()
            raise self.billable_stop(2)
        s = self.screen
        self.part_heading(2)
        self.facts_table(pending)
        module = HERE / "question_index.py"
        for position, q in enumerate(pending, 1):
            s.blank()
            if not self.headless:
                answer = s.ask(QUESTIONNAIRE_PROMPT.format(
                    position=position, total=len(pending), name=q.name))
                if answer is None or answer.strip().casefold() \
                        not in ("yes", "y"):
                    self.skipped_docs.append(q.name)
                    os.environ[progress.ENV_SKIPPED] = json.dumps(
                        self.skipped_docs)
                    continue
            s.line(s.c("c", "Now running questionnaire text encoding for "
                            f'"{q.name}"...'))
            command = (f'"{sys.executable}" "{module}" "{self.survey}" '
                       f'--document "{q.path}" --encode')
            since = progress.now_utc()
            held = self.spawn(command, doing=(
                f'encoded "{q.name}"',
                "The run saved each page that it read. The next run sends "
                "the pages that are left."))
            after = self.find_questionnaire(q.name)
            if held != 0:
                raise self.questionnaire_stop(q.name, held, since, command)
            if after is not None and after.index_path is not None:
                s.dim("The questionnaire json can be found here: "
                      f"{after.index_path}")
        self.questionnaire_summary(docs)

    def questionnaire_stop(self, name: str, held: int, since: str,
                           command: str) -> _Halt:
        """The stop block of a questionnaire that the encoder did not
        finish (the mock, 5.2). The reason comes from the receipt of
        the failed model call, and the saved pages from the saved
        questionnaire file. With no receipt, the exit code is dim."""
        title = f"part 2 of {len(PARTS)}, the questionnaires"
        lines: list[Any]
        if self.stop_lines:
            lines = list(self.stop_lines)
        else:
            failure = self.encoder_failure(since)
            if failure is None:
                lines = [f'The encoding of "{name}" stopped with an error.',
                         ("dim", f"exit code {held}")]
            else:
                pages = progress.page_ranges(failure["pages"]) or "?"
                if failure["kind"] == "form":
                    lines = [f'The model answered pages {pages} of "{name}" '
                             "twice in a form that the run cannot read."]
                else:
                    lines = [f'The model call for pages {pages} of "{name}" '
                             "failed 3 times."]
                if failure["error"]:
                    lines.append(("dim", "The error: " + failure["error"]))
        after = self.find_questionnaire(name)
        if after is not None and after.pages and after.unread_pages:
            read = [page for page in range(1, after.pages + 1)
                    if page not in set(after.unread_pages)]
            if read:
                lines.append(f"The run saved pages "
                             f"{progress.page_ranges(read)}. The next run "
                             "sends pages "
                             f"{progress.page_ranges(after.unread_pages)} "
                             "only.")
            else:
                lines.append("The run saved no page. The next run sends "
                             "every page.")
        return _Halt(title, lines, go_on="To go on, run:",
                     by_hand=command, status=False)

    def encoder_failure(self, since: str) -> dict[str, Any] | None:
        """The failed model call of the encoder since ``since``, from
        its receipts (question_index.write_receipt): {"kind":
        "transport" or "form", "pages": [...], "error": text}. None when
        no receipt of this run records a failure."""
        import question_index  # noqa: PLC0415

        path = (self.work / question_index.ENCODE_DIRNAME
                / question_index.RECEIPTS_NAME)
        start = progress._parse_utc(since)
        try:
            rows = path.read_text(encoding="utf-8",
                                  errors="replace").splitlines()
        except OSError:
            return None
        found: dict[str, Any] | None = None
        for row in rows:
            try:
                record = json.loads(row)
            except ValueError:
                continue
            if not isinstance(record, dict):
                continue
            moment = progress._parse_utc(record.get("when"))
            if start is None or moment is None or moment < start:
                continue
            pages = [int(page) for page in record.get("pages_sent") or []
                     if str(page).isdigit()]
            if record.get("error"):
                found = {"kind": "transport", "pages": pages,
                         "error": _ERROR_TYPE.sub("", str(record["error"]))}
            elif record.get("valid") is False:
                errors = [str(e) for e in record.get("errors") or [] if e]
                found = {"kind": "form", "pages": pages,
                         "error": errors[0] if errors else ""}
        return found

    def find_questionnaire(self, name: str):
        for held in self.tasks().questionnaires(with_skipped=True):
            if held.name == name:
                return held
        return None

    def facts_table(self, pending: list) -> None:
        s = self.screen
        width = max([len(q.name) for q in pending] + [30]) + 3
        s.blank()
        s.line(" " * 5 + f"{'file':<{width}}{'pages':>8}{'model calls':>14}"
               f"{'at most':>10}   tokens", 2)
        for position, q in enumerate(pending, 1):
            if q.pages:
                left_pages = len(q.unread_pages) if q.partial else q.pages
                calls = q.calls - q.calls_done
                pages = (f"{left_pages} of {q.pages} left" if q.partial
                         else str(q.pages))
                estimate = calls * _CALL_TOKENS + left_pages * _PAGE_TOKENS
                tokens = f"about {estimate:,}"
                at_most = str(calls * progress.CALL_TRIES_AT_MOST)
                calls_text = str(calls)
            else:
                pages = calls_text = at_most = tokens = "-"
            s.line(f"{position:>3}  {q.name:<{width}}{pages:>8}"
                   f"{calls_text:>14}{at_most:>10}   {tokens}", 2)
        s.line(s.c("y", "The model calls are billable.") + " " + s.c(
            "dim", "The run sends a failed call again, up to the count "
                   'under "at most".'))
        s.dim("The token numbers are estimates.")

    def questionnaire_summary(self, docs: list) -> None:
        s = self.screen
        tasks = self.tasks()
        held = tasks.questionnaires(with_skipped=True)
        encoded = [q for q in held if q.encoded]
        partial = [q for q in held if q.partial]
        s.blank()
        if encoded:
            detail = None
            if all(q.questions is not None for q in encoded):
                questions = sum(q.questions or 0 for q in encoded)
                unsure = sum(q.unsure or 0 for q in encoded)
                unsure_text = f"{unsure} marked unsure"
                if unsure and s.styled:
                    unsure_text = s.c("y", unsure_text)
                detail = s.join(progress.count(questions, "question"),
                                unsure_text)
            text = f"{len(encoded)} of {len(held)} questionnaires encoded"
            if detail:
                text += s.sep + detail
            s.mark("done", text)
        skipped = [name for name in self.skipped_docs
                   if not any(q.name == name and q.encoded for q in held)]
        if skipped:
            s.dim(f"The run skips {_and(skipped)} this time. The next run "
                  "asks again.")
            s.dim(f"The run now has {progress.count(tasks.total(), 'task')}.")
        title = f"part 2 of {len(PARTS)}, the questionnaires"
        if not encoded:
            raise _Halt(title, [
                "You said no to all "
                f"{progress.count(len(held), 'questionnaire')}. The source "
                "search needs at least one.",
                "The run saved part 1."],
                go_on="To go on, run:",
                after=["The next run asks about each questionnaire again."])
        for q in partial:
            if q.name in self.skipped_docs and q.pages:
                read = q.pages - len(q.unread_pages)
                raise _Halt(title, [
                    f"{q.name} is half encoded. The run saved {read} of its "
                    f"{q.pages} pages.",
                    "The source search needs each saved questionnaire "
                    "complete, and you said no to it."],
                    go_on="To go on, run:",
                    after=[f"Then answer yes for {q.name}. The run sends only "
                           f"the {len(q.unread_pages)} pages that are left."])

    def billable_stop(self, part: int) -> _CleanStop:
        return _CleanStop(
            f"before part {part} of {len(PARTS)}, {PARTS[part - 1]}", [
                f"The run stopped before part {part}. Part {part} is the "
                "first billable step.",
                f"To run it, start {progress.front_door(self.arg)} on the "
                "laptop,",
                "or send the request again with --allow-billable "
                "harmonization."], go_on=None, status=False)

    def free_steps(self) -> None:
        """The free steps of a headless run with no billable consent:
        the context files and the benchmark fetch."""
        self.screen.rule("the free steps only")
        self.ensure_context()
        self.benchmark_fetch()

    # -- part 3: find the sources --------------------------------------

    def part_sources(self) -> None:
        tasks = self.tasks()
        sections = tasks.sections()
        if self.sources_ready(tasks):
            return
        self.part_heading(3, f"{PARTS[2]}, "
                             f"{progress.count(len(sections), 'section')}")
        self.ensure_context()
        self.benchmark_fetch()
        for index, sp in enumerate(sections, 1):
            self.source_search(index, len(sections), sp)
        self.gate()

    def sources_ready(self, tasks: progress.Tasks) -> bool:
        """Part 3 has nothing to do: the context files, the benchmark
        rates, the sources of each section and an open gate exist."""
        context_missing = any(not (self.work / name).is_file() for name in
                              ("survey_context.json", "crosswalks.json"))
        return (not context_missing and tasks.benchmarks_fetched
                and all(sp.has_sources
                        and self.source_record(sp.code) == "current"
                        for sp in tasks.sections())
                and _gate_state(self.survey) in GATE_OPEN_STATES)

    def ensure_context(self) -> None:
        """The two free context files that the source search needs."""
        s = self.screen
        ran = False
        for name, module, what in (
                ("survey_context.json", "survey_context.py",
                 "the survey context"),
                ("crosswalks.json", "crosswalk_inventory.py",
                 "the list of crosswalk files")):
            if (self.work / name).is_file():
                continue
            command = f'"{sys.executable}" "{HERE / module}" "{self.survey}"'
            self.doing = (f"wrote {what}", "The next run writes it again.")
            held, text = self.spawn_captured(command)
            self.doing = None
            ran = True
            if held != 0:
                lines: list[Any] = [f"The run could not write {what}."]
                last = [row for row in text.splitlines() if row.strip()]
                if self.stop_lines:
                    lines = list(self.stop_lines)
                elif last:
                    lines.append(("dim", last[-1].strip()))
                else:
                    lines.append(("dim", f"exit code {held}"))
                raise _Halt(f"part 3 of {len(PARTS)}, {PARTS[2]}", lines,
                            by_hand=command)
        if not ran:
            return
        datasets = crosswalks = None
        try:
            held = json.loads((self.work / "survey_context.json")
                              .read_text(encoding="utf-8"))
            datasets = len(held.get("datasets") or {})
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        try:
            held = json.loads((self.work / "crosswalks.json")
                              .read_text(encoding="utf-8"))
            crosswalks = len(held.get("crosswalks") or [])
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        text = "survey context ready"
        counts = [progress.count(datasets, "dataset")
                  if datasets is not None else None,
                  progress.count(crosswalks, "crosswalk file")
                  if crosswalks is not None else None]
        counts = [part for part in counts if part]
        if counts:
            text += ": " + ", ".join(counts)
        s.mark("done", text)

    def benchmark_fetch(self) -> None:
        """The free web fetch of the benchmark rates, one time."""
        tasks = self.tasks()
        if tasks.benchmarks_fetched:
            return
        if not (self.work / "survey_context.json").is_file():
            return
        s = self.screen
        s.line(s.c("c", "Now running the benchmark fetch from WDI and "
                        "ILOSTAT (free)..."))
        module = HERE / "benchmarks.py"
        command = f'"{sys.executable}" "{module}" "{self.survey}" --yes'
        held = self.spawn(command, doing=("fetched the benchmark rates",
                                          "The next run fetches them again."))
        if held != 0:
            s.mark("flag", "benchmark rates: the fetch stopped with an "
                           "error. No rates are saved, so the cards show a "
                           "dash.", whole=True)

    def source_line(self, sp: progress.Section) -> None:
        s = self.screen
        summary = progress.source_summary(
            progress.candidates_path(self.work, sp.code))
        if summary is None:
            return
        unsure = f"{summary['unsure']} unsure"
        if summary["unsure"] and s.styled:
            unsure = s.c("y", unsure)
        text = s.join(f"{sp.name} sources: {summary['in_data']} of "
                      f"{summary['total']} in the data",
                      f"{summary['not_in_data']} not in the data", unsure)
        # The line fits 99 columns: "✓ " and the indent take 4, the
        # detail " · found in an earlier run" takes 26. A wider line puts
        # the detail on a dim line under it.
        detail = "found in an earlier run"
        if progress.visible_length(text) + 4 + len(" · " + detail) > 99:
            s.mark("done", text)
            s.dim(detail, 4)
        else:
            s.mark("done", text, detail=detail)

    def source_search(self, index: int, total: int,
                      sp: progress.Section) -> None:
        # "found in an earlier run" only for a list that section_state
        # holds as current. A list whose last search failed, or a list
        # with no record, needs a new search, or the check of weight and
        # lstatus loops on it.
        if sp.has_sources and self.source_record(sp.code) == "current":
            self.source_line(sp)
            return
        path = progress.candidates_path(self.work, sp.code)
        problem = progress.source_problem(path)
        if problem is not None:
            # A new search would be billable, and the file may hold
            # paid work, so the run changes nothing (the mock, 14.5).
            where = self.display_path(self.work)
            raise _Halt(f"section {index} of {total}, {sp.name}", [
                f"The run cannot read the source list of {sp.name}.",
                ("dim", f"{self.display_path(path)}: {problem}"),
                "Nothing changed."],
                go_on=f"To search the {sp.name} sources again, move this "
                      f"file out of {where}. Then run:",
                after=["The new search is billable."], status=False)
        if self.headless and not self.consent_recorded:
            raise self.billable_stop(3)
        s = self.screen
        s.line(s.c("c", f"Now running the source search for {sp.name} "
                        f"({progress.count(len(sp.targets), 'variable')})..."))
        command = harmonize._command(
            harmonize.SECTION_MODULE, self.survey, "candidates",
            "--section", sp.code, "--gld-schema", self.schema) + " --run"
        since = progress.now_utc()
        before = self.search_attempt(sp.code)
        held = self.spawn(command, doing=(
            f"searched the sources of {sp.name}",
            f"The search saved nothing for {sp.name}. The next run starts "
            "at this search."))
        path = progress.candidates_path(self.work, sp.code)
        if held == 0 and path.is_file():
            return
        if held != 0 and self.search_saved(sp.code, before, path):
            # The search saved its source list in this try, and only a
            # later part of the step failed: the check of weight and
            # lstatus. That check runs again after the last search
            # (``gate``), so the run goes on with the next section. The
            # line says so one time in the run.
            if not self.gate_later_said:
                self.gate_later_said = True
                self.screen.dim("The run checks weight and lstatus after "
                                "the last source search.")
            return
        reasons: list[Any] = list(self.stop_lines or [])
        if not reasons:
            reason = self.section_reason(sp.code)
            if reason is not None:
                reasons = [reason]
            elif held != 0:
                reasons = [f"The source search of {sp.name} stopped with an "
                           "error.", ("dim", f"exit code {held}")]
            else:
                reasons = [f"The source search of {sp.name} ended, but it "
                           "saved no source list."]
        kept = ([f"The run keeps the source list of the earlier search of "
                 f"{sp.name}."]
                if path.is_file() and self.source_record(sp.code) == "current"
                else [])
        raise _Halt(f"section {index} of {total}, {sp.name}, source search",
                    reasons + [f"The search saved nothing for {sp.name}. The "
                               "run saved each approved card."] + kept,
                    after=["The next run starts at this search."],
                    by_hand=command, calls_since=since)

    def search_attempt(self, code: str) -> str | None:
        """The id of the current source-search attempt of one section,
        or None."""
        try:
            status = section_state.current_status(self.survey, code,
                                                  "candidates")
        except Exception:  # noqa: BLE001 - no record is known then
            return None
        held = (status or {}).get("attempt_id")
        return str(held) if held else None

    def search_saved(self, code: str, before: str | None,
                     path: Path) -> bool:
        """True when the search of this try saved the source list: the
        current attempt is new, section_state records it as succeeded,
        and the file matches the record."""
        try:
            status = section_state.current_status(self.survey, code,
                                                  "candidates")
            if (not status or status.get("status") != "succeeded"
                    or status.get("attempt_id") == before
                    or not path.is_file()):
                return False
            return section_state.load_current(
                self.survey, code, "candidates") is not None
        except Exception:  # noqa: BLE001 - an unreadable record is no proof
            return False

    def source_record(self, code: str) -> str:
        """The state of the saved source list of one section, as
        section_state records it: "none" (no record, for example a list
        from an older release), "current" (load_current returns the
        list) or "not_current" (the last search failed or did not end,
        or the list does not match its record). The check of weight and
        lstatus and the variable step use only a current list, so a list
        that is not current needs a new search."""
        try:
            status = section_state.current_status(self.survey, code,
                                                  "candidates")
        except Exception:  # noqa: BLE001 - an unreadable record
            return "not_current"
        if status is None:
            return "none"
        if status.get("status") != "succeeded":
            return "not_current"
        try:
            held = section_state.load_current(self.survey, code,
                                              "candidates")
        except Exception:  # noqa: BLE001 - see above
            return "not_current"
        return "current" if held is not None else "not_current"

    def gate(self) -> None:
        """The check of weight and lstatus, between the source search
        and the first variable. variable_agent.py refuses every
        variable until weight and lstatus were both assessed and the
        check is clear or resolved. The check step is interactive: it
        asks the person about a missing variable."""
        state = _gate_state(self.survey)
        if state in GATE_OPEN_STATES:
            self.gate_line(state)
            return
        command = harmonize._command(harmonize.SECTION_MODULE, self.survey,
                                     "critical", "--gld-schema", self.schema)
        word = _GATE_WORDS.get(state, state)
        title = f"part 3 of {len(PARTS)}, {PARTS[2]}"
        if self.headless:
            # The check can ask a question, and its screen shows the
            # search evidence. A headless run has no keyboard, so the
            # check waits for the laptop.
            raise _CleanStop(title, [
                f"The check of weight and lstatus needs a person ({word}). "
                "The run stops before it codes a variable.",
                "Run the check on the laptop:",
                ("b", progress.by_hand(command))],
                go_on=None, status=False)
        s = self.screen
        s.line(s.c("c", f"Now running the check of weight and lstatus "
                        f"({word})..."))
        held = self.spawn(command, doing=("checked weight and lstatus",
                                          "The next run starts at this "
                                          "check."))
        state = _gate_state(self.survey)
        if state in GATE_OPEN_STATES:
            self.gate_line(state)
            return
        lines: list[Any] = []
        if self.stop_lines:
            lines += self.stop_lines
        elif held != 0:
            lines += ["The check of weight and lstatus stopped with an "
                      "error.", ("dim", f"exit code {held}")]
        lines += ["The check of weight and lstatus is not clear yet "
                  f"({_GATE_WORDS.get(state, state)}).",
                  "The run cannot code a variable before the check clears."]
        raise _Halt(title + ", the check of weight and lstatus", lines,
                    go_on="To go on, run:",
                    after=["The next run starts at this check."],
                    by_hand=command)

    def gate_line(self, state: str) -> None:
        s = self.screen
        if state == "clear":
            s.mark("done", "weight and lstatus have a source in the data.")
            return
        try:
            gate = section_state.load_critical_gate(self.survey,
                                                    required=False) or {}
        except Exception:  # noqa: BLE001 - the line needs no detail
            gate = {}
        decisions = gate.get("decisions") or []
        shown = False
        for finding in gate.get("findings") or []:
            variable = str((finding or {}).get("variable") or "")
            if not variable:
                continue
            actions = [str(d.get("action")) for d in decisions
                       if isinstance(d, dict)
                       and d.get("variable") == variable]
            if "waive" in actions:
                text = f"You waived {variable}."
                if variable == "weight":
                    text += (' Every card that shows a rate says '
                             '"unweighted".')
            elif "draft_email" in actions:
                text = (f"{variable} has no source in the data. The run "
                        "saved an email draft for the NSO.")
            else:
                text = (f"{variable} has no source in the data. You "
                        "confirmed it.")
            s.mark("flag", text, whole=True)
            shown = True
        if not shown:
            s.mark("flag", "weight and lstatus: you decided about the "
                           "missing source.", whole=True)

    # -- part 4: the sections ------------------------------------------

    def part_sections(self) -> None:
        # An approved card that got a new flag opens again first, so
        # its section has review work (decision 3 of the mock).
        if self.reopen_view:
            self.reopen()
        tasks = self.tasks()
        sections = tasks.sections()
        if not any(sp.has_work for sp in sections):
            return
        # Each section frame prints the run line, so the part heading
        # prints the rule only.
        self.part_heading(4, status=False)
        for index, sp in enumerate(sections, 1):
            if sp.has_work:
                self.section(index, len(sections), sp.code)

    def section(self, index: int, total: int, code: str) -> None:
        s = self.screen
        tasks = self.tasks()
        sp = tasks.section(code)
        s.rule(f"section {index} of {total}: {sp.name}"
               + (" · " if s.styled else ", ")
               + progress.count(len(sp.targets), "variable"))
        s.line(self.run_status(tasks))
        s.blank()
        clock = {"utc": progress.now_utc(), "start": time.monotonic(),
                 "work": 0.0}
        self.section_clock[code] = clock
        if not sp.targets:
            s.dim(f"{sp.name}: the source list names no variable, so the "
                  "run codes nothing here.")
        todo = sp.uncoded
        if todo:
            if self.headless and not self.consent_recorded:
                raise self.billable_stop(4)
            many = progress.count(len(todo), "variable")
            one = len(todo) == 1
            if len(todo) == len(sp.targets):
                text = (f"Now coding the {many} of {sp.name}, one model "
                        "session each...")
            elif sp.redo:
                text = (f"Now coding the {many} of {sp.name} that "
                        + ("needs" if one else "need")
                        + " a new card, one model session each...")
            else:
                text = (f"Now coding the {many} of {sp.name} that "
                        + ("has" if one else "have")
                        + " no card yet, one model session each...")
            s.line(s.c("c", text))
            for variable in todo:
                self.code_variable(index, total, sp, variable)
        self.stata_check(index, total, code, gap=bool(todo))
        self.compare(code)
        # The comparison can give an approved card a new benchmark
        # flag. The review then shows that card first.
        sp = self.tasks().section(code)
        if sp.approved:
            self.reopen(self.label(self.tasks(), sp))
        clock["work"] = time.monotonic() - clock["start"]
        self.review(index, total, code)
        self.section_stop(index, total, code)

    def code_variable(self, index: int, total: int, sp: progress.Section,
                      variable: str, *, tries: int = 2) -> bool:
        """Code one variable: one child for each try, at most ``tries``.

        The child prints the one result line of the variable (the mock,
        9.1). After a failed try that the pilot tries again, the child
        prints nothing, and live line 2 of the next try shows "try 2".
        GLD_TRY_STARTED holds the start of try 1 for every try, so the
        last result line gives the time of the whole variable, with the
        load of the survey data in try 1. A try that stopped before
        its first model call is not tried again, and the run stops with
        the reason (``refused_before_call``).
        """
        candidates = progress.candidates_path(self.work, sp.code)
        command = harmonize._command(
            harmonize.VARIABLE_MODULE, self.survey, variable,
            "--gld-schema", self.schema, "--candidates", candidates) \
            + " --run"
        doing = (f"coded {variable}",
                 f"{variable} has no card yet. The next run codes it again.")
        os.environ[progress.ENV_TRY_STARTED] = progress.now_utc()
        try:
            for attempt in range(1, max(int(tries), 1) + 1):
                before = self.attempt_state(variable)
                held = self.spawn(command, doing=doing, attempt=attempt)
                if held == 0:
                    return True
                if self.stop_lines:
                    # The step wrote the reason of its stop (the
                    # contract of progress.record_stop).
                    raise self.refusal_stop(index, total, sp, variable,
                                            list(self.stop_lines), command,
                                            head=False)
                reasons = self.refused_before_call(variable, sp, before)
                if reasons is not None:
                    raise self.refusal_stop(index, total, sp, variable,
                                            reasons, command)
        finally:
            os.environ.pop(progress.ENV_TRY_STARTED, None)
        self.failed_row += 1
        previous = self.last_failed
        self.last_failed = variable
        if self.failed_row >= 2:
            both = [name for name in (previous, variable) if name]
            lines: list[Any] = [
                f"Two variables in a row have no card after 2 tries: "
                f"{_and(both)}.", OUTAGE_SENTENCE]
            reason = self.failure_reason(variable)
            if reason:
                lines.append(("dim", "The last reason: " + reason))
            lines.append("Check the internet connection. The run saved each "
                         "approved card.")
            raise _Halt(f"section {index} of {total}, {sp.name}", lines,
                        go_on="To go on, run:",
                        after=[f"The next run codes {_and(both)} again "
                               "(billable)."])
        # The child printed the ✗ line and the reason; the run goes on.
        return False

    # -- a variable step that stopped before its first model call ------

    _ATTEMPT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")

    def attempt_state(self, variable: str) -> tuple[bool, str | None]:
        """(readable, the id of the current attempt of the variable or
        None). A model session begins an attempt before its first
        model call (revisions.begin)."""
        import revisions  # noqa: PLC0415

        try:
            current = revisions.current_status(self.cards_dir, variable)
        except Exception:  # noqa: BLE001 - the records cannot decide
            return False, None
        held = (current or {}).get("attempt_id")
        return True, (str(held) if held else None)

    def refused_before_call(self, variable: str, sp: progress.Section,
                            before: tuple[bool, str | None]
                            ) -> list[Any] | None:
        """The reason lines when the failed try stopped before its first
        model call, or None when the try reached the model (or the
        records cannot tell). Such a try refused its inputs, so a new
        try refuses again (the mock, 19.2 item 8).

        The records: no new attempt of the variable, because the step
        stopped in its checks before the model session; or a new
        attempt with no model call in the request log whose recorded
        reason is a reason of the mock's 14.3 table. A new attempt with
        another reason, for example a failed sign-in at the World Bank
        gateway, is a model failure: the rerun and the outage stop
        apply."""
        readable, now = self.attempt_state(variable)
        if not (readable and before[0]):
            return None
        if now is None or now == before[1]:
            return [self.preflight_reason(sp, variable)]
        if self.attempt_calls(variable, now):
            return None
        sentence = self.input_sentence(self.attempt_reason(variable, now))
        return [sentence] if sentence else None

    def attempt_calls(self, variable: str, attempt_id: str) -> bool:
        """True when the request log holds a model call of this attempt
        (a failed call too). A log that cannot be read answers True, so
        the rule of a model failure holds."""
        try:
            records = progress.request_records(
                self.work, self.started_utc, step="variable",
                variable=variable)
        except Exception:  # noqa: BLE001 - the records cannot decide
            return True
        return any(record.get("attempt_id") == attempt_id
                   for record in records)

    def attempt_reason(self, variable: str, attempt_id: str) -> str:
        """The recorded reason of one failed attempt, or "". The pilot
        only matches it against the table of 14.3; the screen never
        shows the recorded text."""
        import revisions  # noqa: PLC0415

        if not self._ATTEMPT_ID.fullmatch(attempt_id):
            return ""
        try:
            _, root = revisions._paths(self.cards_dir, variable)
            card = json.loads((root / attempt_id / "card.json")
                              .read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - no reason is known then
            return ""
        return str(card.get("reason") or "") if isinstance(card, dict) \
            else ""

    @staticmethod
    def input_sentence(reason: str) -> str | None:
        """The sentence of the mock's 14.3 table for a recorded reason,
        from the one table of the child screens, or None."""
        if not reason:
            return None
        try:
            import child_screen  # noqa: PLC0415

            return child_screen.input_sentence(reason)
        except Exception:  # noqa: BLE001 - the table is not readable
            return None

    def preflight_reason(self, sp: progress.Section, variable: str) -> str:
        """Why the variable step stopped in its checks. The step printed
        nothing, because it expected a second try. The pilot makes the
        same read-only checks: the source list, the saved dataset and
        the check of the source list (section_agent). It shows the
        sentence of 14.3, or says how to see the reason."""
        path = progress.candidates_path(self.work, sp.code)
        if progress.source_problem(path):
            return f"The run cannot read the source list of {sp.name}."
        if self.saved_dataset_moved():
            return " ".join(MOVED_LINES)
        try:
            import section_agent  # noqa: PLC0415

            section_agent.validate_generated_candidates(
                self.survey, path, self.schema)
        except Exception as exc:  # noqa: BLE001 - the reason decides
            held = self.input_sentence(str(exc))
            if held:
                return held
        return (f"The run did not find the reason. Run the step of "
                f"{variable} by hand to see it.")

    def refusal_stop(self, index: int, total: int, sp: progress.Section,
                     variable: str, reasons: list[Any], command: str, *,
                     head: bool = True) -> _Halt:
        """The stop block for a variable step that stopped before its
        first model call, or that wrote the reason of its stop. Each
        later variable would stop for the same reason, so the run stops
        here. ``head`` adds the line that names the variable; the lines
        that a step wrote come first without it."""
        import child_screen  # noqa: PLC0415

        has_card = variable in self.tasks(strict=False).cards
        lines: list[Any] = ([child_screen.stopped_head(variable, has_card)]
                            if head else [])
        lines += reasons
        lines.append("The run saved each approved card.")
        return _Halt(f"section {index} of {total}, {sp.name}", lines,
                     go_on="To go on, run:", by_hand=command)

    def stata_check(self, index: int, total: int, code: str, *,
                    gap: bool = True) -> None:
        """The free Stata check of one section. ``gap`` prints one blank
        line before its start line, after the lines of the variables (the
        mock, screen 7). The section frame already ends with a blank line
        when the run coded no variable here."""
        s = self.screen
        tasks = self.tasks()
        sp = tasks.section(code)
        if not sp.coded:
            s.dim("Stata check: not run. The section has no card.")
            return
        if not sp.unstamped:
            return
        label = self.label(tasks, sp)
        cards = self.section_cards(tasks, label)
        facts = [progress.count(len(cards), "card")]
        statistics = self.statistics(cards)
        if statistics is not None:
            facts.append(progress.count(statistics, "statistic"))
        if gap:
            s.blank()
        s.line(s.c("c", f"Now running the Stata check for {sp.name} "
                        f"({', '.join(facts)}, free)..."))
        clock = self.section_clock.get(code)
        if clock is not None:
            clock["stata"] = True
        command = harmonize._command(harmonize.FIDELITY_MODULE, self.survey,
                                     "--section", label) + " --yes"
        started = (time.time(), time.monotonic())
        held = self.spawn(command, doing=(
            f"ran the Stata check of {sp.name}",
            f"Stata stopped. The Stata check of {sp.name} runs again on "
            "the next run."))
        if held != 0:
            raise self.stata_stop(
                f"section {index} of {total}, {sp.name}, Stata check",
                sp, cards, held, started[0],
                time.monotonic() - started[1], command)

    def stata_stop(self, title: str, sp: progress.Section,
                   cards: list[dict], held: int, since: float,
                   seconds: float, command: str) -> _Halt:
        """The stop block of a Stata check that refused (the mock,
        14.4). The reason comes from the Stata log of this check. With
        no log, the check stopped before Stata started. The exit code
        is dim only when no reason is found."""
        name = sp.name
        nothing = (f"Stata saved nothing, and the {name} cards have no "
                   "Stata result yet.")
        if self.stop_lines:
            return _Halt(title, self.stop_lines, go_on=None,
                         actions=[STATA_AGAIN], by_hand=command,
                         status=False)
        kind, found = self.stata_cause(cards, since, seconds)
        log = found.get("log")
        log_line = (("dim", "log: " + self.display_path(log))
                    if log else None)
        actions: list[Any] = [STATA_AGAIN]
        if kind == "r_code" and found.get("variable"):
            variable = found["variable"]
            lines: list[Any] = [f"Stata stopped with error r({found['code']}) "
                                f"in the block of {variable}."]
            if found.get("error_line"):
                lines.append(("dim", found["error_line"]))
            lines.append(nothing)
            actions = [f"The Stata code of the {variable} card must change "
                       "before this check can pass.",
                       "Keep the log for the fix. " + STATA_AGAIN]
        elif kind == "r_code":
            lines = ["Stata could not open the assembled dataset: error "
                     f"r({found['code']}).", nothing]
        elif kind == "timed_out":
            lines = [f"Stata ran for {found['limit']} minutes, the time "
                     "limit, and the run stopped it.",
                     "The run did not read the log.", nothing]
        elif kind == "markers":
            lines = ["Stata ended, but its log has no result for "
                     f"{_and(found['missing'])}.",
                     "The run did not read the log.", nothing]
        elif kind == "no_stata":
            lines = ["Stata was not found on this machine. Set STATA_EXE "
                     "with harmonization-readiness --configure.", nothing]
        elif kind == "no_assembled":
            lines = ["The assembled dataset is missing. The next run "
                     "prepares the data again (part 1).", nothing]
            actions = []
        else:
            when = "after Stata ran" if log else "before Stata started"
            lines = [f"The Stata check of {name} stopped {when}.",
                     "The lines above show the reason.",
                     ("dim", f"exit code {held}"), nothing]
        if log_line is not None:
            lines.append(log_line)
        return _Halt(title, lines, go_on=None, actions=actions,
                     by_hand=command, status=False)

    def stata_cause(self, cards: list[dict], since: float,
                    seconds: float) -> tuple[str, dict[str, Any]]:
        """Why a Stata check refused, from the Stata log that it wrote
        after ``since`` (a time.time value), read-only.

        The kinds: "r_code" (with the code, the variable of the block
        and the first error line), "timed_out", "markers" (with the
        variables that have no result), "after" (the log shows no
        cause), "no_stata", "no_assembled" and "before" (no log: Stata
        did not start). The details hold the log path when a log
        exists. Only the marker lines and the error lines of the log
        are read, as fidelity.parse_fidelity_log reads them.
        """
        try:
            import fidelity  # noqa: PLC0415
            import stata_exec  # noqa: PLC0415
            import stata_run  # noqa: PLC0415
        except Exception:  # noqa: BLE001 - the block gives no cause then
            return "before", {}
        scratch = stata_exec.scratch_folder(self.survey)
        try:
            logs = [path for path in scratch.glob("guarded_*.log")
                    if path.stat().st_mtime >= since - 1]
        except OSError:
            logs = []
        if logs:
            log = max(logs, key=lambda path: path.stat().st_mtime)
            try:
                text = log.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            found: dict[str, Any] = {"log": log}
            parsed = fidelity.parse_fidelity_log(text)
            if parsed["r_codes"]:
                found.update(code=str(parsed["r_codes"][0]),
                             variable=parsed["error_variable"],
                             error_line=(parsed["error_lines"] or [""])[0])
                return "r_code", found
            limit = stata_run.TIME_LIMIT_MINUTES
            if seconds >= limit * 60 - 5:
                found["limit"] = limit
                return "timed_out", found
            try:
                missing = fidelity.missing_markers(parsed, cards)
            except Exception:  # noqa: BLE001 - no cause then
                missing = []
            if missing:
                found["missing"] = sorted({item.split()[0]
                                           for item in missing})
                return "markers", found
            return "after", found
        if not stata_exec.find_stata_exe():
            return "no_stata", {}
        assembled = progress.prep_folder(self.work).joinpath(
            *progress.ASSEMBLED_PATH)
        if not assembled.is_file():
            return "no_assembled", {}
        return "before", {}

    def section_cards(self, tasks: progress.Tasks, label: str) -> list[dict]:
        """The current cards of one section label, as the Stata check
        selects them (fidelity.py --section)."""
        return [card for card in tasks.cards.values()
                if str(card.get("section")) == label]

    def statistics(self, cards: list[dict]) -> int | None:
        """The statistics that Stata computes for these cards, from
        fidelity.statistics_count, the count that the Stata check by
        hand prints. None when a card cannot give its count: a missing
        number is left out."""
        if not cards:
            return None
        try:
            import fidelity  # noqa: PLC0415

            return int(fidelity.statistics_count(cards))
        except Exception:  # noqa: BLE001 - a missing number is omitted
            return None

    def compare(self, code: str) -> None:
        """The comparison with the benchmark rates, in this process,
        so the cards are complete before the review. A failure prints
        one warning and never blocks."""
        s = self.screen
        tasks = self.tasks()
        sp = tasks.section(code)
        if not sp.coded:
            return
        label = self.label(tasks, sp)
        live = (lambda seconds: f"  {s.c('c', s.marks['live'])} comparing "
                f"the {sp.name} cards with the benchmark rates "
                f"{s.c('dim', '·')} {progress.task_clock(seconds)}")
        self.doing = (f"compared the {sp.name} cards with the benchmark "
                      "rates", "The next run compares them again.")
        try:
            with s.live(live, self.live_run_text() if s.styled else None):
                report = self.sweep(self.survey, self.schema, label,
                                    self.cards_dir) or {}
        except (KeyboardInterrupt, _Interrupted):
            raise
        except Exception as exc:  # noqa: BLE001 - the run goes on
            self.doing = None
            s.mark("flag", "benchmarks: the comparison failed. The "
                           f"{sp.name} cards keep the benchmark rows that "
                           "they had.", whole=True)
            s.dim(f"The error: {exc}", 4)
            s.dim("The next run compares them again.", 4)
            return
        self.doing = None
        needs: set[str] = set()
        for status in (report.get("skipped") or {}).values():
            text = str(status)
            if text.startswith("missing_columns:"):
                needs.update(part.strip() for part in
                             text.split(":", 1)[1].split(",") if part.strip())
        self.sweep_needs[code] = sorted(needs)
        self.benchmark_line(code, stop=False)

    def benchmark_counts(self, code: str) -> dict[str, Any] | None:
        import benchmarks  # noqa: PLC0415

        tasks = self.tasks()
        sp = tasks.section(code)
        cards = [tasks.cards[name] for name in sp.coded]
        cache = self.work / benchmarks.CACHE_NAME
        if not cache.is_file():
            cache = benchmarks.cache_path(self.survey)
        try:
            declared = [card for card in cards if benchmarks.declared_rows(
                str(card.get("variable") or ""), self.schema)]
            states = benchmarks.card_states(cache, self.cards_dir,
                                            self.schema, declared)
            band = benchmarks.BAND
            if cache.is_file():
                band = (benchmarks.read_cache(cache) or {}).get("band", band)
        except Exception:  # noqa: BLE001 - the line is left out
            return None
        breaches = [str(card.get("variable")) for card in declared
                    if any(isinstance(flag, dict)
                           and flag.get("kind") == "benchmark"
                           for flag in (card.get("checker") or {})
                           .get("flags") or [])]
        over = [name for name in breaches if name in sp.approved]
        return {"declared": len(declared),
                "compared": int(states.get("attached") or 0),
                "breaches": breaches, "over": over,
                "cache": cache.is_file(), "band": band,
                "needs": self.sweep_needs.get(code, [])}

    def benchmark_line(self, code: str, *, stop: bool) -> None:
        s = self.screen
        sp = self.tasks().section(code)
        held = self.benchmark_counts(code)
        if held is None:
            return
        name = "" if stop else sp.name + " "
        declared = held["declared"]
        if not declared:
            s.dim("benchmarks: none for this section" if stop else
                  f"benchmarks: no {sp.name} card declares a benchmark rate.")
            return
        compared = held["compared"]
        head = f"benchmarks: {compared} of {declared} {name}cards compared"
        if not held["cache"]:
            s.mark("flag", s.join(head, "the run has no benchmark rates"))
            return
        if compared < declared:
            left = declared - compared
            tail = f"{left} not compared yet"
            if held["needs"]:
                tail += f": they need {_and(held['needs'])}"
            s.mark("flag", s.join(head, tail))
            if held["needs"] and not stop:
                verb = "has" if len(held["needs"]) == 1 else "have"
                s.dim(f"{_and(held['needs'])} {verb} no card yet. The next "
                      "run compares them after those cards exist.", 4)
            return
        band = f"{float(held['band']):g}"
        breaches = held["breaches"]
        if breaches:
            verb = "has" if len(breaches) == 1 else "have"
            s.mark("flag", s.join(head, f"{len(breaches)} {verb} a rate more "
                                        f"than {band} points from the "
                                        "benchmark"))
            if stop and held["over"]:
                if len(held["over"]) == len(breaches):
                    s.dim(f"You approved all {len(breaches)} over the flag."
                          if len(breaches) > 1 else
                          "You approved it over the flag.", 4)
                else:
                    s.dim(f"You approved {len(held['over'])} of them over "
                          "the flag.", 4)
            return
        s.mark("done", s.join(head, f"each rate is within {band} points of "
                                    "the benchmark"))

    def review(self, index: int, total: int, code: str) -> None:
        s = self.screen
        tasks = self.tasks()
        sp = tasks.section(code)
        waiting = sp.waiting + sp.skipped
        if not waiting:
            return
        if self.headless:
            # A headless run has no keyboard. The review keys are the
            # person's act, so the cards wait for the laptop.
            s.dim(f"{sp.name}: {_waits(len(waiting))} for your review on "
                  "the laptop.")
            return
        self.open_review(index, total, tasks, sp)

    def open_review(self, index: int, total: int, tasks: progress.Tasks,
                    sp: progress.Section) -> None:
        command = harmonize._command(harmonize.REVIEW_MODULE, self.survey,
                                     "--section", self.label(tasks, sp))
        if _review_takes_no_sweep():
            command += " --no-sweep"
        held = self.spawn(command, doing=(f"showed the review of {sp.name}",
                                          "The review saved each answer "
                                          "so far."))
        if held != 0:
            first: list[Any] = (list(self.stop_lines) if self.stop_lines
                                else [f"The review of {sp.name} stopped with "
                                      "an error.",
                                      ("dim", f"exit code {held}")])
            raise _Halt(
                f"section {index} of {total}, {sp.name}, your review",
                first + ["The review saved each answer so far."],
                go_on="To go on, run:", by_hand=command)
        after = self.tasks().section(sp.code)
        if after.waiting:
            # review.py exits 0 also when the person stops in the middle
            # of a section. A card the person has not reached stops the
            # run cleanly, before the paid work of the next section.
            raise _CleanStop(None, [
                f"The review of {sp.name} is not finished. "
                f"{_waits(len(after.waiting))} for your review.",
                "The run saved each answer. To go on with the review, run:  "
                + self.screen.front(self.arg)],
                go_on=None, status=False)

    # -- the section stop ----------------------------------------------

    def next_section(self, index: int):
        sections = self.tasks().sections()
        for position in range(index, len(sections)):
            if sections[position].has_work:
                return position + 1, sections[position]
        return None, None

    def section_stop(self, index: int, total: int, code: str) -> None:
        while True:
            keys = self.print_stop(index, total, code)
            if self.headless:
                return
            while True:
                answer = self.ask_key(keys)
                if answer is None or answer == "q":
                    raise self.q_stop(index, code)
                if answer == "":
                    return
                if answer == "r" and "r" in keys:
                    tasks = self.tasks()
                    self.open_review(index, total, tasks,
                                     tasks.section(code))
                    break
                if answer == "t" and "t" in keys:
                    sp = self.tasks().section(code)
                    for variable in sp.uncoded:
                        self.code_variable(index, total, sp, variable,
                                           tries=1)
                    self.stata_check(index, total, code)
                    self.compare(code)
                    self.review(index, total, code)
                    break
                self.screen.dim(self.key_hint(keys))

    def key_hint(self, keys: dict[str, str]) -> str:
        if "r" in keys and "t" in keys:
            return ("Press Enter to go on, type q to stop, r to review, or "
                    "t to try again.")
        if "r" in keys:
            return "Press Enter to go on, type q to stop, or r to review."
        if "t" in keys:
            return "Press Enter to go on, type q to stop, or t to try again."
        return "Press Enter to go on, or type q to stop."

    def ask_key(self, keys: dict[str, str]) -> str | None:
        s = self.screen
        if s.styled:
            answer = s.ask(s.marks["live"] + " ")
        else:
            answer = s.ask(self.key_hint(keys)[:-1] + ": ")
        return None if answer is None else answer.strip().casefold()

    def q_stop(self, index: int, code: str) -> _CleanStop:
        sp = self.tasks().section(code)
        position, nxt = self.next_section(index)
        lines = [f"The run stopped after section {index}, {sp.name}. The "
                 "run saved each approved card."]
        if nxt is not None:
            lines.append(f"To go on at section {position}, {nxt.name}, "
                         "run:  " + self.screen.front(self.arg))
        else:
            lines.append("To see the status, run:  "
                         + self.screen.front(self.arg, "--status"))
        return _CleanStop(None, lines, go_on=None, status=False)

    def print_stop(self, index: int, total: int, code: str) -> dict[str, str]:
        s = self.screen
        tasks = self.tasks()
        sp = tasks.section(code)
        s.rule(f"section {index} of {total} done: {sp.name}")
        failed = sp.uncoded if sp.has_sources else []
        flags = [name for name in sp.flagged if name not in sp.approved]
        coded_text = f"{len(sp.coded)} of {len(sp.targets)} coded"
        if s.styled:
            parts = [s.c("r", s.marks["fail"] + " " + coded_text)
                     if sp.targets and not sp.coded
                     else s.c("g", s.marks["done"] + " " + coded_text)]
            parts.append(s.c("g", f"{s.marks['done']} {len(sp.approved)} "
                                  "approved") if sp.approved
                         else s.c("dim", "0 approved"))
            quiet_parts = []
            for number, word, color, glyph in (
                    (len(sp.skipped), "skipped", "y", "flag"),
                    (len(failed), "failed", "r", "fail"),
                    (len(flags), "flags" if len(flags) != 1 else "flag",
                     "y", "flag")):
                if number:
                    parts.append(s.c(color,
                                     f"{s.marks[glyph]} {number} {word}"))
                else:
                    quiet_parts.append(f"0 {word}")
            if quiet_parts:
                parts.append(s.c("dim", " · ".join(quiet_parts)))
            s.line("   ".join(parts))
        else:
            flag_word = "flag" if len(flags) == 1 else "flags"
            text = ", ".join([coded_text, f"{len(sp.approved)} approved",
                              f"{len(sp.skipped)} skipped",
                              f"{len(failed)} failed",
                              f"{len(flags)} {flag_word}"])
            s.mark("fail" if failed else "done", text)
        if not sp.coded:
            s.dim("Stata check: not run. The section has no card.")
        elif sp.differs:
            s.mark("fail", f"Stata differs on {len(sp.differs)} of "
                           f"{len(sp.coded)} cards: {_names(sp.differs)}",
                   whole=True)
        elif sp.unstamped:
            s.mark("flag", f"Stata check: {len(sp.unstamped)} of "
                           f"{len(sp.coded)} cards have no Stata result yet")
        else:
            statistics = self.statistics(
                self.section_cards(tasks, self.label(tasks, sp)))
            s.mark("done", f"Stata agrees on {len(sp.agrees)} of "
                           f"{len(sp.coded)} cards",
                   detail=(progress.count(statistics, "statistic")
                           if statistics is not None else None))
        self.sources_line(sp)
        if sp.coded:
            self.benchmark_line(code, stop=True)
        self.cost_line(code)
        self.template_line(tasks, dim=True)
        s.blank()
        s.line(self.run_status(tasks))
        s.line(self.approved_line(tasks))
        s.blank()
        notes: list[str] = []
        if sp.skipped:
            notes.append(s.c("y", "skipped:") + " " + _names(sp.skipped))
        if failed:
            if len(failed) == len(sp.targets) and len(failed) > 5:
                shown = f"all {len(failed)} {sp.name} variables"
            else:
                shown = _names(failed)
            notes.append(s.c("r", "no card:") + " " + shown)
        if notes:
            s.line("   ".join(notes))
        position, nxt = self.next_section(index)
        if nxt is not None:
            if not nxt.has_sources or nxt.uncoded:
                what = (progress.count(len(nxt.uncoded or nxt.targets),
                                       "variable")
                        + " " + s.c("y", "(billable)"))
            elif nxt.unstamped:
                what = (progress.count(len(nxt.unstamped), "card")
                        + " for the Stata check " + s.c("dim", "(free)"))
            else:
                what = (progress.count(len(nxt.waiting) + len(nxt.skipped),
                                       "card") + " to review "
                        + s.c("dim", "(free)"))
            s.line(f"next: section {position} of {total}, {nxt.name}, {what}")
        else:
            s.line("next: the summary of the run")
        keys = {"": "go on" if nxt is not None else "show the summary",
                "q": "stop here"}
        review_names = sorted(set(sp.skipped) | set(flags))
        if sp.skipped or flags:
            keys["r"] = ("review " + review_names[0]
                         if len(review_names) == 1
                         else f"review the {len(review_names)} cards")
        if failed:
            keys["t"] = ((f"try {failed[0]} again" if len(failed) == 1
                          else f"try the {len(failed)} variables again")
                         + " " + s.c("y", "(billable)"))
        if not self.headless and (s.styled or len(keys) > 2):
            first = [f"{s.c('b', '[Enter]')} {keys['']}",
                     f"{s.c('b', '[q]')} {keys['q']}"]
            if "r" in keys:
                first.append(f"{s.c('b', '[r]')} {keys['r']}")
            s.line("   ".join(first))
            if "t" in keys:
                s.line(f"{s.c('b', '[t]')} {keys['t']}")
        return keys

    def sources_line(self, sp: progress.Section) -> None:
        """The dim line of the source list at a section stop (the mock,
        screens 8 and 11). The source search ran in part 3, so the stop
        repeats its counts beside the result of the section."""
        if not sp.has_sources:
            return
        summary = progress.source_summary(
            progress.candidates_path(self.work, sp.code))
        if summary is None:
            return
        parts = [f"sources: {summary['in_data']} of {summary['total']} in "
                 "the data", f"{summary['not_in_data']} not in the data",
                 f"{summary['unsure']} unsure"]
        # The whole line is dim, so the separator takes no color of its
        # own.
        self.screen.dim(" · ".join(parts) if self.screen.styled
                        else ", ".join(parts))

    def cost_line(self, code: str) -> None:
        clock = self.section_clock.get(code)
        if not clock:
            return
        seconds = clock["work"] or (time.monotonic() - clock["start"])
        calls = progress.elapsed_calls(self.work, clock["utc"])
        tokens = progress.elapsed_tokens(self.work, clock["utc"])
        if not calls and seconds < 1:
            return
        # The words name Stata only when the Stata check ran here.
        what = "model and Stata time" if clock.get("stata") else "model time"
        parts = [progress.duration_words(seconds) + " of " + what]
        if calls:
            parts.append(progress.count(calls, "model call"))
        if tokens is not None:
            parts.append(progress.tokens_text(tokens))
        self.screen.dim(" · ".join(parts) if self.screen.styled
                        else ", ".join(parts))

    def template_line(self, tasks: progress.Tasks, *, dim: bool) -> None:
        s = self.screen
        path = self.work / f"{self.survey.name}_ALL.do"
        if not path.is_file():
            return
        held = harmonize.template_count(path)
        _, of = tasks.approved()
        # The template holds each approved card, a stale card too. The
        # run line counts a stale card as not approved, so the line says
        # how many of the template cards must be coded again (fix4
        # round 3).
        again = sum(1 for sp in tasks.sections() for name in sp.redo
                    if str((tasks.cards.get(name, {}).get("review") or {})
                           .get("state")) == "approved")
        tail = (f" ({held} of {progress.count(of, 'variable')})"
                if held is not None else "")
        shown = self.display_path(path)
        if dim:
            s.dim(f"template: {shown}{tail}")
        else:
            s.line(f"template: {shown}" + s.c("dim", tail))
        if held is not None and again:
            # A line of its own, so the template line stays within 99
            # columns.
            s.dim(f"{again} of the {held} template cards must be coded "
                  "again.", 4)

    # -- screen 12: the end --------------------------------------------

    def end_box(self) -> None:
        s = self.screen
        tasks = self.tasks()
        sections = tasks.sections()
        s.box(f"GLD HARMONIZATION · {self.survey.name} · run finished")
        s.blank()
        tokens = progress.elapsed_tokens(self.work, self.started_utc)
        parts = [f"run {tasks.percent()}%",
                 f"{tasks.done():,} of "
                 f"{progress.count(tasks.total(), 'task')}",
                 progress.duration_words(progress.seconds_since(
                     self.started_utc))]
        if tokens is not None:
            parts.append(progress.tokens_text(tokens))
        if s.styled:
            s.line(s.c("c", progress.bar(tasks.done(), tasks.total(),
                                         plain=False))
                   + "  " + s.join(*parts))
        else:
            s.line(", ".join(parts))
        s.blank()
        approved, of = tasks.approved()
        where = {name: sp.name for sp in sections for name in sp.targets}
        skipped = [name for sp in sections for name in sp.skipped]
        failed = [name for sp in sections if sp.has_sources
                  for name in sp.uncoded]
        waiting = [name for sp in sections for name in sp.waiting]
        coded = sum(len(sp.coded) for sp in sections)
        agrees = sum(len(sp.agrees) for sp in sections)
        differs = [name for sp in sections for name in sp.differs]
        over = [name for sp in sections for name in sp.approved
                if name in sp.flagged]
        complete = self.complete(tasks)
        if complete:
            s.mark("done", "The survey is complete.", whole=True)
            s.line(f"All {of:,} variables have an approved card, and Stata "
                   "agrees on each card.", 4)
        else:
            s.mark("done" if approved else "flag",
                   f"{approved:,} of {of:,} variables approved", whole=True)

            def named(names: list[str]) -> str:
                return _names([f"{n} ({where.get(n, '?')})" for n in names])

            if skipped:
                s.mark("flag", f"{len(skipped)} skipped: {named(skipped)}",
                       whole=True)
            if failed:
                verb = "variable has" if len(failed) == 1 else "variables have"
                s.mark("fail", f"{len(failed)} {verb} no card: "
                               f"{named(failed)}", whole=True)
                if len(failed) == 1:
                    reason = self.failure_reason(failed[0])
                    if reason:
                        s.line(reason, 4)
            if coded and differs:
                s.mark("fail", f"Stata differs on {len(differs)} of {coded} "
                               f"cards: {_names(differs)}", whole=True)
            elif coded:
                s.mark("done", f"Stata agrees on {agrees} of {coded} cards")
            if waiting and not self.headless:
                s.mark("flag", f"{_waits(len(waiting))} for your review.")
        if over:
            s.mark("flag", f"{len(over)} approved over a benchmark flag: "
                           f"{_names(over)}")
        calls = progress.elapsed_calls(self.work, self.started_utc)
        if calls:
            cost = [progress.count(calls, "model call")]
            if tokens is not None:
                cost.append(progress.tokens_text(tokens))
            s.dim("this run: " + (" · ".join(cost) if s.styled
                                  else ", ".join(cost)))
        path = self.work / f"{self.survey.name}_ALL.do"
        if path.is_file():
            s.blank()
            self.template_line(tasks, dim=False)
        if complete:
            return
        s.blank()
        if self.headless and waiting:
            s.line(f"{_waits(len(waiting))} for your review.")
            s.line("Open them on the laptop: run "
                   + progress.front_door(self.arg, "--status")
                   + ", then press Enter.")
            return
        s.line("next: run " + s.front(self.arg) + " again.")
        what: list[str] = []
        if failed:
            what.append(f"It codes {_names(failed)} "
                        + s.c("y", "(billable)"))
        if skipped or waiting:
            what.append("opens the review of the cards that wait")
        if what:
            s.line(" and ".join(what) + ".", 8)

    # -- the stops -----------------------------------------------------

    def show_stop(self, halt: _Halt) -> None:
        s = self.screen
        if isinstance(halt, _CleanStop):
            if halt.title:
                s.rule("stopped: " + halt.title)
            else:
                s.blank()
        else:
            s.stop_rule(halt.title or "the run")
        import child_screen  # noqa: PLC0415

        # Each reason line fits 99 columns: a wider sentence breaks
        # between its sentences, then at the spaces (child_screen.fit).
        # A command (bold, or a line with the front door) stays whole,
        # so a person can copy it.
        def parts(text: str) -> list[str]:
            if progress.FRONT_DOOR + ' "' in text:
                return [text]
            return child_screen.fit(text)

        for line in halt.lines:
            if isinstance(line, tuple):
                for part in ([line[1]] if line[0] == "b"
                             else parts(line[1])):
                    s.line(s.c(line[0], part))
            else:
                for part in parts(line):
                    s.line(part)
        if halt.status:
            parts = [self.run_status(bar=False)]
            if halt.calls_since:
                calls = progress.elapsed_calls(self.work, halt.calls_since)
                if calls:
                    parts.append(progress.count(calls, "model call")
                                 + " in this try")
            s.dim(" · ".join(_strip(p) for p in parts) if s.styled
                  else ", ".join(parts))
        if halt.go_on or halt.actions:
            s.blank()
        for line in halt.actions:
            if isinstance(line, tuple):
                s.line(s.c(line[0], line[1]))
            else:
                s.line(line)
        if halt.go_on:
            s.line(f"{halt.go_on}  " + s.front(self.arg))
        for line in halt.after:
            s.dim(line)
        if halt.by_hand:
            s.dim("By hand: " + progress.by_hand(halt.by_hand))

    def interrupted(self) -> None:
        """The stop block after a Ctrl-C (the mock, 15). The live lines
        of the step stay on the screen with the "^C" of the terminal,
        and one blank line comes before the stop rule. A Ctrl-C at a
        question leaves the cursor after the prompt, so that line ends
        first."""
        s = self.screen
        if s.asking:
            s.end_prompt_line()
        s.stop_rule("(Ctrl-C)", by_you=True)
        if self.doing is not None:
            s.line(f"You stopped the run while it {self.doing[0]}.")
            s.line(self.doing[1])
        else:
            s.line("You stopped the run at a question." if s.asking
                   else "You stopped the run between two steps.")
            s.line("The run saved each finished step.")
        try:
            s.dim(_strip(self.run_status(bar=False)))
        except Exception:  # noqa: BLE001 - the status line is optional
            pass
        s.blank()
        s.line("To go on, run:  " + s.front(self.arg))
        if _on_windows():
            s.dim(WINDOWS_HINT)


def _strip(text: str) -> str:
    """The text without its ANSI codes, so it can take one dim color."""
    import re  # noqa: PLC0415

    return re.sub(r"\x1b\[[0-9;]*m", "", text)


# ---------------------------------------------------------------------------
# the entry
# ---------------------------------------------------------------------------


def run(survey_dir: Path | str, *, gld_schema: Path | str | None = None,
        ask: Callable | None = None, say: Callable | None = None,
        spawn: Callable | None = None,
        sweep: Callable | None = None,
        headless: bool = False,
        consent_recorded: bool = False,
        plain: bool = False, stream: Any = None,
        clock: Callable[[], str] | None = None) -> int:
    """Drive the run of one survey to its end behind one yes.

    ``ask`` reads one typed line: the consent, the choice for each
    questionnaire, and the section stop. ``say`` takes one plain line
    (the tests); without it the pilot writes to ``stream``, styled on
    a terminal and plain otherwise. ``spawn`` runs one printed command
    and returns its exit code, and ``sweep`` compares one section with
    the benchmark rates. The return value is the exit code: 0 at the
    end or at a clean stop, 1 at a stop block, 130 after Ctrl-C.

    ``headless`` means a requested run with no keyboard. The plan
    prints and no question is asked. With ``consent_recorded`` True
    the run goes on as after a typed yes, but the review of each
    section waits for the laptop. With ``consent_recorded`` False only
    the free steps run, and the run stops before the first billable
    step with a clean exit 0.
    """
    screen = _Screen(say=say, ask=ask, stream=stream, plain=plain,
                     clock=clock)
    survey_argument = str(survey_dir)
    survey = Path(survey_dir)
    if not survey.is_dir():
        first, second = harmonize.missing_folder_text(survey)
        screen.mark("fail", first, whole=True)
        screen.line(second, 4)
        return 1
    survey = survey.resolve()
    schema = (Path(gld_schema).resolve() if gld_schema
              else ROOT / harmonize.GLD_SCHEMA)
    if not section_order(schema):
        screen.mark("fail", "The GLD Schema folder has no VAR page.",
                    whole=True)
        screen.dim(str(schema), 4)
        screen.line("The run reads the list of GLD variables from these "
                    "pages. Update the repository folder, then run "
                    + progress.front_door(survey_argument)
                    + " again. Nothing ran.", 4)
        return 1
    pilot = _Pilot(survey, survey_argument, schema, screen,
                   spawn or _default_spawn, sweep or _default_sweep,
                   headless=headless, consent_recorded=consent_recorded)
    with pilot.environment():
        return pilot.run()
