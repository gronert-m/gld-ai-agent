"""The screen of one step: what a child prints in the pilot and by hand.

The pilot starts each step as a child process. Inside the pilot
(progress.quiet(), GLD_PILOT=1) a child prints no consent block and no
developer echo. It prints its live lines and one result line. A step
that a person runs by hand prints its consent screen of the mock
(version 3, section 18) and asks its own yes.

The pieces here follow the mock:

* ``Screen`` prints the lines: the status marks (done, flag, fail),
  the dim details, the cyan start line, the yellow billable box, a
  free question with its dim facts, and the bold prompts. The styled
  form needs a terminal with VT processing. The plain form (a pipe, a
  log, GLD_PLAIN, GLD_THEME=plain) prints the same words with the mark
  words ok, FAIL and flag, and no color and no glyph. Inside the
  pilot, each plain line starts with the clock time, as the pilot's
  own plain lines do.
* ``Live`` draws the live lines of one task. Inside the pilot, live
  line 1 is the run line (the bar, the run percentage, the position,
  the run clock and the elapsed model tokens) and live line 2 is the
  task line. By hand, only the task line shows. The plain form draws
  no live line. A step prints one ordinary line per event there.
* ``follow`` chains a live line to the turn watch of a model session.
  The watch gets one value-free record per model request (the tool
  names and the token numbers, never the arguments or the model's
  text), so the live line shows the action, the model calls and the
  time.
* ``session_sentence`` and ``input_sentence`` give the sentence a
  person reads for a reason that the code records (the mock, 14.2 and
  14.3).
* ``env_try`` and ``try_started`` read the try of a variable session
  (GLD_TRY) and the start of its try 1 (GLD_TRY_STARTED, when the
  pilot sets it). ``skipped`` tells an Enter from a typed no.

The token numbers come from the request-log records that the session
gets. A missing number is left out. No number is invented.

No model call, no network call and no file write happens here.
"""
from __future__ import annotations

import os
import re
import sys
import textwrap
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import progress  # noqa: E402
import theme  # noqa: E402

# The words a person reads for the tool that the model called last.
# The live line shows these words, never the arguments of the call.
ACTION_WORDS = {
    "submit_candidate_batch": "submitting the sources",
    "read_page": "reading a questionnaire page",
    "read_gld_variable": "reading a GLD variable page",
    "submit_classification": "submitting the case",
    "try_block": "testing Stata code",
    "crosstab": "comparing two codings",
    "read_question": "reading a question",
    "search_variables": "searching the variable names",
    "read_manual": "reading the GLD page",
    "submit_coding": "submitting the card",
    "variable_stats": "counting a variable",
    "universe_check": "checking a universe",
    "submit_audit": "submitting the review",
    "submit_email": "writing the email draft",
}
WAITING = "waiting for the model"
# The action words while a step reads its inputs, before its first
# model call. The live line starts at the start of the step, so the
# screen never looks frozen and the time covers the whole step.
SETUP = "loading the survey data"

# The sentence for a machine with no team name (the mock, screen 1).
# Inside the pilot a step prints it on its result line. By hand the
# step keeps the longer sentence of wb_auth.
NO_CONNECTION = ("The model connection is not set up on this machine. "
                 "Run harmonization-readiness --configure.")

# The sections a person reads, by the variable that the check of
# weight and lstatus needs.
CRITICAL_SECTIONS = {"weight": "survey", "lstatus": "labor"}

_MARK_COLORS = {"done": "g", "flag": "y", "fail": "r"}

# The live lines on screen now, so Ctrl-C can remove them.
_ACTIVE: list["Live"] = []


def action_words(tool: Any) -> str:
    """The words for one tool name. An unknown tool reads "running a
    tool"."""
    return ACTION_WORDS.get(str(tool or ""), "running a tool")


def section_words(code: Any) -> str:
    """The section name a person reads, for a code or a name."""
    text = str(code or "").strip()
    held = progress.SECTION_NAMES.get(text.upper())
    return held or text.casefold()


def and_words(names: Iterable[str]) -> str:
    """"a", "a and b", "a, b and c"."""
    held = [str(name) for name in names if str(name)]
    if len(held) <= 1:
        return "".join(held)
    return ", ".join(held[:-1]) + " and " + held[-1]


def names_or_count(names: list[str], noun: str, limit: int = 5) -> str:
    """The names when there are ``limit`` or fewer, else the count."""
    if len(names) <= limit:
        return ", ".join(names)
    return progress.count(len(names), noun)


def display_path(path: Path | str) -> str:
    """A path from the folder that holds Work, as the mock prints it.
    A path outside a Work folder stays whole."""
    held = Path(str(path))
    parts = held.parts
    if "Work" in parts:
        return str(Path(*parts[parts.index("Work"):]))
    return str(held)


def cost_parts(seconds: float | None, calls: int | None = None,
               tokens: int | None = None) -> list[str]:
    """The cost details of one task: the time, the model calls and the
    tokens. A missing number is left out, and 0 tokens count as
    missing, because a real model call always has tokens."""
    parts: list[str] = []
    if seconds is not None:
        parts.append(progress.task_clock(seconds))
    if calls is not None:
        parts.append(progress.count(int(calls), "model call"))
    if tokens:
        parts.append(progress.count(int(tokens), "token"))
    return parts


def is_yes(answer: Any) -> bool:
    """The yes words of the readiness screens (yes, y, yeah)."""
    try:
        import ui  # noqa: PLC0415

        return bool(ui.is_yes(answer))
    except Exception:  # noqa: BLE001 - the words stay the same
        text = str(answer or "").strip().lower().rstrip(".!, ")
        return text in {"yes", "y", "yeah"}


def skipped(answer: Any) -> bool:
    """True for an Enter or the end of input: the person skipped the
    question and did not type a no."""
    return not str(answer or "").strip()


def _drop_pending_input() -> None:
    try:
        import ui  # noqa: PLC0415

        ui._drop_pending_input()
    except Exception:  # noqa: BLE001 - flushing is best effort
        pass


# ---------------------------------------------------------------------------
# the screen
# ---------------------------------------------------------------------------


class Screen:
    """The one output channel of a child step.

    ``say`` (a test, or a caller that collects the lines) gets the
    plain lines with no clock time. ``plain`` forces the plain form.
    ``stamp`` puts the clock time before each plain line; the default
    is True inside the pilot, so a log keeps the run order.
    """

    def __init__(self, stream: Any = None, *, say: Callable | None = None,
                 plain: bool | None = None, stamp: bool | None = None,
                 clock: Callable[[], str] | None = None,
                 width: int | None = None) -> None:
        self.stream = stream if stream is not None else sys.stdout
        self.width = width
        self._say = say
        if say is not None or plain:
            self.styled = False
        else:
            self.styled = theme.active(self.stream)
        self.glyph_set = (theme.glyph_set(self.stream) if self.styled
                          else "plain")
        self.marks = theme.GLYPH_SETS[self.glyph_set]
        if stamp is None:
            stamp = progress.quiet()
        self.stamp = bool(stamp) and not self.styled and say is None
        self._clock = clock or (lambda: datetime.now().strftime("%H:%M:%S"))
        self.block: Any = None

    # -- the pieces ----------------------------------------------------

    def c(self, color: str, text: str) -> str:
        return theme.paint(color, text) if self.styled else str(text)

    @property
    def sep(self) -> str:
        return (" " + self.c("dim", "·") + " ") if self.styled else ", "

    def join(self, *parts: str | None) -> str:
        return self.sep.join(part for part in parts if part)

    def columns(self) -> int:
        """The width of the window: the ``width`` of the caller, then
        COLUMNS, then the size of the terminal of the stream, then the
        100 columns of the mock."""
        if self.width:
            return int(self.width)
        try:
            held = int(os.environ.get("COLUMNS", ""))
            if held > 0:
                return held
        except ValueError:
            pass
        try:
            return os.get_terminal_size(self.stream.fileno()).columns
        except (AttributeError, OSError, ValueError):
            return 100

    def fits(self, text: str, indent: int = 2) -> bool:
        """True when a styled line fits in the window width minus 1.
        A wrapped line breaks the layout of the columns, and in the
        Windows console it also breaks the rewrite of the live lines."""
        return indent + progress.visible_length(text) <= self.columns() - 1

    # -- the output ----------------------------------------------------

    def emit(self, text: str = "") -> None:
        for line in str(text).split("\n"):
            if self._say is not None:
                self._say(line)
                continue
            if self.stamp and line.strip() and not line.startswith("--"):
                line = f"{self._clock()} {line}"
            if self.block is not None and self.block.vt:
                # A line above the live lines: the block clears them,
                # writes the line and draws them again.
                self.block.note(line)
                continue
            try:
                self.stream.write(line + "\n")
                self.stream.flush()
            except (OSError, ValueError):
                pass

    def blank(self) -> None:
        self.emit("")

    def line(self, text: str = "", indent: int = 2) -> None:
        if not text:
            self.emit("")
            return
        pad = indent if self.styled else max(indent - 2, 0)
        self.emit(" " * pad + str(text))

    def dim(self, text: str, indent: int = 2) -> None:
        self.line(self.c("dim", text), indent)

    def bold(self, text: str) -> str:
        return self.c("b", text)

    def running(self, text: str) -> None:
        """The cyan "Now running ..." line."""
        self.line(self.c("c", text))

    def mark(self, kind: str, text: str,
             detail: str | Iterable[str] | None = None, *,
             whole: bool = False, indent: int = 2,
             color: str | None = None) -> None:
        """One status line: done (✓, green), flag (⚑, yellow) or fail
        (✗, red). ``detail`` is the dim cost detail: the styled form
        joins it with " · ", the plain form puts it in parentheses.
        ``whole`` paints the text in the mark's color too. ``color``
        replaces the mark's color: a missing critical variable is a
        red flag (the design note, section 6).

        A styled line that is wider than the window width minus 1 puts
        the detail on a second dim line, under the text of the mark.
        The plain form keeps one line, because a log has no window."""
        parts = ([detail] if isinstance(detail, str)
                 else [part for part in (detail or []) if part])
        if self.styled:
            color = color or _MARK_COLORS[kind]
            glyph = self.marks[kind]
            body = (self.c(color, glyph + " " + text) if whole
                    else self.c(color, glyph) + " " + text)
            tail = (" " + self.c("dim", "· " + " · ".join(parts))
                    if parts else "")
            if tail and not self.fits(body + tail, indent):
                self.line(body, indent)
                self.dim(" · ".join(parts), indent + 2)
                return
            self.line(body + tail, indent)
            return
        word = self.marks[kind]
        tail = (" (" + ", ".join(parts) + ")") if parts else ""
        self.line(f"{word:<6}{text}{tail}", indent)

    def box(self, title: str, lines: list[str]) -> None:
        """The yellow box of a billable step (the owner's ruling of
        2026-09-25). A path never goes inside the box."""
        self.emit("")
        self.emit(theme.billable_box(title, lines,
                                     glyph_set_name=self.glyph_set))

    def question(self, text: str, facts: Iterable[str] = ()) -> None:
        """A free step's question: one bold line and its dim facts."""
        self.emit("")
        self.line(self.bold(text))
        # Each fact fits 99 columns (``fit``).
        for fact in facts:
            for part in fit(fact, 2):
                self.dim(part)

    def ask(self, prompt: str, ask: Callable | None = None) -> str | None:
        """One typed line. None at the end of input. The prompt is bold
        and indented like the other lines."""
        pad = "  " if self.styled else ""
        shown = pad + (self.bold(prompt) if self.styled else prompt)
        if ask is None:
            _drop_pending_input()
            ask = input
        try:
            return str(ask(shown) or "")
        except EOFError:
            return None


# ---------------------------------------------------------------------------
# the live lines
# ---------------------------------------------------------------------------


class _RunLine:
    """Live line 1 inside the pilot: the run bar, the run percentage,
    the position, the run clock and the elapsed model tokens."""

    REREAD_SECONDS = 5.0

    def __init__(self, survey: Path | str, where: str | None) -> None:
        self.where = where
        self.since = progress.run_started_utc()
        self.tasks: progress.Tasks | None = None
        self.work: Path | None = None
        try:
            self.tasks = progress.Tasks(survey)
            self.work = self.tasks.work
        except Exception:  # noqa: BLE001 - the line leaves the bar out
            try:
                import question_index  # noqa: PLC0415

                self.work = question_index.harmonization_folder(survey)
            except Exception:  # noqa: BLE001 - no tokens then
                self.work = None
        self.tokens: int | None = None
        self._read_at = 0.0
        self.refresh(force=True)

    def refresh(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._read_at < self.REREAD_SECONDS:
            return
        self._read_at = now
        if self.work is None:
            return
        try:
            self.tokens = progress.elapsed_tokens(self.work, self.since)
        except Exception:  # noqa: BLE001 - a missing number is left out
            self.tokens = None

    def text(self) -> str:
        self.refresh()
        return "  " + progress.run_line(self.tasks, where=self.where,
                                        started_utc=self.since,
                                        tokens=self.tokens, plain=False)


class Live:
    """The live lines of one task.

    ``task(live)`` returns the parts of the task line; the screen
    joins them with " · ". Inside the pilot, ``survey`` adds live line
    1, the run line, with ``where`` in place of the task count (for
    example "survey 20 of 23"). The clock redraws both lines each
    second on a VT terminal. The plain form draws nothing.

    ``calls``, ``tokens`` and ``action`` hold what the session's
    records said so far (``record``).

    ``started`` is the start of the clock (a ``time.monotonic`` value).
    A child gives the time when its process began, so the time on its
    result line covers the whole child. With no ``started`` the clock
    starts at ``start``. ``action`` is the first action words; a step
    that reads its inputs first gives SETUP and calls
    ``model_starts`` before its first model call.
    """

    def __init__(self, screen: Screen, task: Callable[["Live"], list[str]],
                 *, survey: Path | str | None = None,
                 where: str | None = None, run_line: bool | None = None,
                 started: float | None = None, action: str = WAITING
                 ) -> None:
        self.screen = screen
        self._task = task
        self.calls = 0
        self.tokens: int | None = None
        self.action = action
        self._origin = started
        self.started = started if started is not None else time.monotonic()
        if run_line is None:
            run_line = progress.quiet()
        self._survey = survey
        self._where = where
        self._want_run = bool(run_line) and survey is not None
        self._run: _RunLine | None = None
        self._block: Any = None
        self._drawn: list[str] = []

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def clock(self) -> str:
        return progress.task_clock(self.elapsed())

    @property
    def setup(self) -> bool:
        """True while the step reads its inputs, before the model."""
        return self.action == SETUP

    def model_starts(self) -> None:
        """The inputs are read, and the first model call goes out."""
        if self.action == SETUP:
            self.action = WAITING
            self.redraw()

    def start(self) -> "Live":
        if self._origin is None:
            self.started = time.monotonic()
        if not self.screen.styled:
            return self
        if self._want_run:
            self._run = _RunLine(self._survey, self._where)
        lines = 2 if self._run is not None else 1
        self._block = progress.LiveBlock(lines).start(
            self.screen.stream, tick=self._texts)
        if not self._block.vt:
            self._block = None
            return self
        self.screen.block = self._block
        _ACTIVE.append(self)
        self.redraw()
        return self

    def _task_text(self) -> str:
        s = self.screen
        try:
            parts = [part for part in self._task(self) if part]
        except Exception:  # noqa: BLE001 - a live line never stops a task
            parts = [self.clock()]
        return "  " + s.c("c", s.marks["live"]) + " " + s.join(*parts)

    def _texts(self) -> list[str]:
        held = []
        if self._run is not None:
            held.append(self._run.text())
        held.append(self._task_text())
        return held

    def redraw(self) -> None:
        """Draw the lines again now. A line that did not change is not
        rewritten, so an event draws once."""
        if self._block is None:
            return
        texts = self._texts()
        if texts == self._drawn:
            return
        for index, text in enumerate(texts):
            if index >= len(self._drawn) or self._drawn[index] != text:
                self._block.update(index, text)
        self._drawn = texts

    def record(self, record: Any) -> None:
        """The observer of one model request: the count, the tokens and
        the action words of the last tool call. Value-free: it reads
        the tool names and the numbers only."""
        try:
            import request_log  # noqa: PLC0415

            clean = request_log.clean_record(record)
            self.calls += 1
            for key in ("input_tokens", "output_tokens"):
                number = clean.get(key)
                if isinstance(number, int):
                    self.tokens = (self.tokens or 0) + number
            tools = clean.get("tool_calls") or []
            self.action = action_words(tools[-1]) if tools else WAITING
            if self._run is not None:
                self._run.refresh(force=True)
            self.redraw()
        except Exception:  # noqa: BLE001 - a live line never stops a session
            pass

    def finish(self) -> None:
        if self._block is not None:
            self._block.finish(None)
        self._block = None
        if self.screen.block is not None:
            self.screen.block = None
        if self in _ACTIVE:
            _ACTIVE.remove(self)

    def __enter__(self) -> "Live":
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.finish()


def follow(watch: Any, live: Live) -> None:
    """Chain the live line to one session's turn watch. The watch
    writes the request log first; the live line then reads the same
    value-free record."""
    original = watch.observe

    def observe(record: Any) -> None:
        original(record)
        live.record(record)

    watch.observe = observe


# ---------------------------------------------------------------------------
# the reasons (the mock, 14.2 and 14.3)
# ---------------------------------------------------------------------------

_QUESTIONNAIRE_NOT_READY = (
    "A questionnaire is not encoded in full, or its PDF is missing. The "
    "source search needs each saved questionnaire complete, and at least "
    "one.")
_PART_ONE_NOT_DONE = (
    "Part 1 is not complete: the assembled dataset does not match its "
    "approved plan. The next run prepares the data again.")
_GATE = ("The run cannot code this section yet. It needs your decision on "
         "weight or lstatus.")

# Each row: the words that must all be in the recorded reason, and the
# sentence on screen. The order matters: a specific row comes first.
_INPUT_REASONS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("finish encoding the questionnaire",), _QUESTIONNAIRE_NOT_READY),
    (("encode the questionnaire before",), _QUESTIONNAIRE_NOT_READY),
    (("the questionnaire index is stale",),
     "The PDF of a questionnaire changed after the run encoded it. "
     "Encode it again by hand with --replace-index."),
    (("the current candidates result is stale",),
     "The source list is out of date after a code update. The next run "
     "searches again."),
    (("the current candidates result for", "is absent"),
     "The source list of this section has no finished search. The next "
     "run searches again (billable)."),
    (("the current candidates result for", "is failed"),
     "The source list of this section has no finished search. The next "
     "run searches again (billable)."),
    (("the survey context", "does not exist"),
     "The survey context is missing. The next run makes it again."),
    (("survey_context.json is not readable JSON",),
     "The run cannot read the survey context, "
     + os.path.join("Work", "harmonization", "survey_context.json")
     + ". Move it out of " + os.path.join("Work", "harmonization")
     + ", and the next run makes it again."),
    (("the approved assembly receipt names a different saved dataset",),
     "The saved dataset is not the one that part 1 approved. The survey "
     "folder moved, or its Work folder came from another copy of the "
     "survey. Prepare the data again, or move the folder back."),
    (("requires a completed, approved assembly save",), _PART_ONE_NOT_DONE),
    (("the assembly was saved for an older plan",), _PART_ONE_NOT_DONE),
    (("the assembly do-file no longer matches",), _PART_ONE_NOT_DONE),
    (("an assembly merge has no approved keep rule",), _PART_ONE_NOT_DONE),
    (("assembly keep decisions do not match",), _PART_ONE_NOT_DONE),
    (("the approved assembly differs from the coding input",),
     "The assembled dataset changed after the run coded this card. The "
     "next run codes the card again (billable)."),
    (("questionnaire or candidate evidence changed since coding",),
     "The questionnaire or the source list changed after the run coded "
     "this card. The next run codes the card again (billable)."),
    (("source metadata changed since coding",),
     "The raw data changed after the run coded this card. The next run "
     "codes the card again (billable)."),
    (("the approved crosswalk inventory changed since coding",),
     "A crosswalk file changed after the run coded this card. The next "
     "run codes the card again (billable)."),
    (("the approved crosswalk inputs changed since coding",),
     "A crosswalk file changed after the run coded this card. The next "
     "run codes the card again (billable)."),
    (("weight and lstatus must both be assessed",), _GATE),
    (("still needs a human gate decision",), _GATE),
    (("the assembled dataset", "does not exist"),
     "The assembled dataset is missing. The next run prepares the data "
     "again (part 1)."),
    (("the assembled dataset is missing",),
     "The assembled dataset is missing. The next run prepares the data "
     "again (part 1)."),
    (("the assembly plan", "does not exist"),
     "The assembled dataset is missing. The next run prepares the data "
     "again (part 1)."),
    (("the candidates file is unreadable",),
     "The run cannot read the source list of this section."),
    (("WB_TEAM_NAME is not set",), NO_CONNECTION),
)


def input_sentence(reason: Any) -> str | None:
    """The sentence for a reason about a missing or changed input (the
    mock, 14.3), or None when the table does not know it."""
    text = str(reason or "")
    for needles, sentence in _INPUT_REASONS:
        if all(needle in text for needle in needles):
            return sentence
    return None


# The reasons that say that a source list changed outside the run: a
# hand edit, or a copy from another folder. The run cannot use it, and
# only a new search (billable) can replace it (the mock, 14.5).
_SOURCE_CHANGED = ("the current candidates artifact changed outside "
                   "section state",
                   "the candidates file is not the current section-agent "
                   "result",
                   "the managed section-agent candidates file was "
                   "downgraded or modified")

# The words in front of a recorded reason that name the check, never
# the problem. They stay off the screen.
_REASON_HEADS = ("the section-agent preflight refused: ",
                 "the candidates preflight failed: ",
                 "the audit preflight failed: ")


# The widest line of a stop block, in columns. A console of 100
# columns wraps a line of 100 in the middle of a word.
STOP_COLUMNS = 99
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'])")


def fit(text: Any, indent: int = 2, width: int = STOP_COLUMNS
        ) -> list[str]:
    """One stop sentence as lines that fit ``width`` columns after
    ``indent`` spaces. A text that is too wide breaks between its
    sentences first, then at the spaces. A word longer than the line,
    for example a path, stays whole."""
    text = str(text)
    room = max(width - indent, 20)
    if progress.visible_length(text) <= room:
        return [text]
    lines: list[str] = []
    for sentence in _SENTENCE_END.split(text):
        lines.extend(textwrap.wrap(sentence, room, break_long_words=False,
                                   break_on_hyphens=False) or [""])
    return lines


def print_lines(screen: Any, lines: Iterable[Any], indent: int = 4) -> None:
    """Print stop lines: a sentence, or a ("dim", text) pair. Each line
    fits the stop width (``fit``)."""
    for line in lines:
        if isinstance(line, (tuple, list)):
            for part in fit(line[1], indent):
                screen.dim(part, indent)
        else:
            for part in fit(line, indent):
                screen.line(part, indent)


def stopped_head(variable: str, has_card: bool) -> str:
    """The first line of the stop of a variable step that stopped before
    its first model call. A variable with a current card keeps it."""
    if has_card:
        return (f"The step of {variable} stopped before it called the "
                "model. The saved card stays.")
    return (f"{variable} has no card. The step stopped before it called "
            "the model.")


# "the current candidates result for DEM is absent": a source list with
# no finished search that section_state records (fix4 round 3).
_NO_FINISHED_SEARCH = re.compile(
    r"the current candidates result for ([A-Za-z][A-Za-z0-9_-]*) is "
    r"(?:absent|failed|running)")


def source_changed(reason: Any) -> bool:
    """True when a recorded reason says that a source list changed
    outside the run."""
    text = str(reason or "")
    return any(needle in text for needle in _SOURCE_CHANGED)


def source_list_lines(name: str, path: Path | str) -> list[Any]:
    """The lines of the mock (14.5) for a source list that changed
    outside the run: what happened, the file, and the action. A new
    search replaces the file, and it is billable."""
    where = display_path(Path(str(path)).parent)
    return [f"The source list of {name} changed outside the run.",
            ("dim", display_path(path)),
            "Nothing changed.",
            f"To search the {name} sources again, move this file out of "
            f"{where}.",
            "Then run harmonization again. The new search is billable."]


def gate_lines(error: Any) -> list[str]:
    """Why the check of weight and lstatus could not run after a source
    search saved its list, in plain words. The recorded error text
    stays off the screen."""
    text = str(error or "")
    if ("stale for these inputs" in text
            or "the current candidates result for" in text
            or "gate is stale" in text):
        return ["The source list of survey or labor is not current yet."]
    held = input_sentence(text)
    if held:
        return [held]
    return ["The check stopped with an error."]


def reason_lines(reason: Any, *, error: Any = None,
                 section_name: str | None = None,
                 candidates: Path | str | None = None,
                 variable: str | None = None) -> list[Any]:
    """The plain lines for a step that stopped before its first model
    call: the problem and the action, in the words of the mock (14.3
    and 14.5). ``error`` is the exception, when it carries its own plain
    lines (a blocked label workbook). A reason that no table knows
    prints a general sentence, and the error text in dim with no check
    name in front of it."""
    held = getattr(error, "lines", None)
    if held:
        return list(held)
    text = str(reason or "").strip()
    found = _NO_FINISHED_SEARCH.search(text)
    if found:
        return [f"The source list of {section_words(found.group(1))} has "
                "no finished search.",
                "The next run of harmonization searches again "
                "(billable)."]
    if source_changed(text) and candidates is not None:
        return source_list_lines(section_name or "this section", candidates)
    if "the critical variables gate is stale" in text:
        return ["A source list changed after the check of weight and "
                "lstatus.",
                "The next run checks weight and lstatus again."]
    sentence = input_sentence(text) or session_sentence(text,
                                                          variable=variable)
    if sentence:
        return [sentence]
    inner = text
    for head in _REASON_HEADS:
        if inner.startswith(head):
            inner = inner[len(head):]
    if inner.startswith(_COULD_NOT_FINISH):
        inner = inner[len(_COULD_NOT_FINISH):]
        inner = inner.partition(": ")[2] or inner
    inner = inner.removesuffix(" Nothing was written.").rstrip(".")
    lines: list[Any] = ["The step stopped with an error before it called "
                        "the model."]
    if inner:
        lines.append(("dim", "The error: " + inner + "."))
    return lines


_REPEAT = "the agent repeated the same call three times"
_COULD_NOT_FINISH = "the variable run could not finish: "


def session_sentence(reason: Any, *, variable: str | None = None
                     ) -> str | None:
    """The sentence for the recorded reason of a model session (the
    mock, 14.2), or None when no table knows it.

    The repeat guard names the action words of the repeated tool. A
    variable run that could not finish names the input sentence when
    the error is a reason of 14.3.
    """
    text = str(reason or "").strip()
    if not text:
        return None
    if text.startswith(_COULD_NOT_FINISH):
        inner = text[len(_COULD_NOT_FINISH):]
        kind, _, rest = inner.partition(": ")
        held = input_sentence(rest or inner)
        if held:
            return held
        who = f"The session of {variable}" if variable else "The session"
        return f"{who} stopped with an error: {rest or inner}"
    held = input_sentence(text)
    if held and not text.startswith("the model call failed"):
        return held
    try:
        import request_log  # noqa: PLC0415

        clean = request_log.value_free_reason(text)
    except Exception:  # noqa: BLE001 - the table reads the raw text then
        clean = text
    sentence = progress.reason_sentence(clean)
    if sentence and clean and clean.startswith(_REPEAT):
        tool = clean.partition(": ")[2].strip()
        if tool:
            sentence = (sentence.rstrip(".")
                        + f" ({action_words(tool)}).")
    return sentence


# ---------------------------------------------------------------------------
# Ctrl-C
# ---------------------------------------------------------------------------


def guarded(main: Callable[[], Any]) -> Any:
    """Run one step's main. On Ctrl-C the step prints nothing more and
    exits 130, so the pilot prints the one stop block. What the step
    saved before the Ctrl-C stays saved."""
    try:
        return main()
    except KeyboardInterrupt:
        for live in list(_ACTIVE):
            try:
                live.finish()
            except Exception:  # noqa: BLE001 - the exit comes first
                pass
        raise SystemExit(130) from None


def env_try() -> int | None:
    """The try of a variable session that the pilot set (GLD_TRY), or
    None by hand."""
    raw = os.environ.get(progress.ENV_TRY, "").strip()
    return int(raw) if raw.isdigit() else None


# The start of try 1 of a variable, ISO UTC. The pilot can set it for
# both tries of a variable. The last try then prints the time of the
# whole variable, with the load of the survey data in try 1.
ENV_TRY_STARTED = "GLD_TRY_STARTED"


def parse_utc(text: Any) -> datetime | None:
    """One ISO time as an aware UTC moment, or None. A time with no
    zone is UTC, as the request log and the revisions write it."""
    raw = str(text or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def try_started() -> datetime | None:
    """The start of try 1 that the pilot set (GLD_TRY_STARTED), or
    None."""
    return parse_utc(os.environ.get(ENV_TRY_STARTED))
