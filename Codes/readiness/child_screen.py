"""The screen of one step: what a step prints, quiet and by hand.

A step that another command starts runs quiet (progress.quiet(),
GLD_PILOT=1). It prints no consent block and no developer echo, only
its live lines and one result line. A step that a person runs by hand
prints its consent screen of the mock (version 3, section 18) and asks
its own yes.

The pieces here follow the mock:

* ``Screen`` prints the lines: the status marks (done, flag, fail),
  the dim details, the cyan start line, the yellow billable box, a
  free question with its dim facts, and the prompts in the question
  color of theme.py (cyan, since 2026-10-15; bold before). The styled
  form needs a terminal with VT processing. The plain form (a pipe, a
  log, GLD_PLAIN, GLD_THEME=plain) prints the same words with the mark
  words ok, FAIL and flag, and no color and no glyph. In the quiet
  form, each plain line starts with the clock time.
* ``Live`` draws the live lines of one task. In the quiet form, live
  line 1 is the run line (the bar, the run percentage, the position,
  the run clock and the elapsed model tokens) and live line 2 is the
  task line. By hand, only the task line shows. The plain form draws
  no live line. A step prints one ordinary line per event there.
* ``guarded`` runs the main of a step and turns a Ctrl-C into exit
  130 with the live lines removed.

This module moved from Codes/harmonization to Codes/readiness on the
harmonization-2 branch (2026-09-25). The parts that only the removed
pipeline used (the stop reasons of the agent sessions, the tool words
of the live line, the try of a variable session) were removed with it.

No model call, no network call and no file write happens here.
"""
from __future__ import annotations

import os
import re
import sys
import textwrap
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import progress  # noqa: E402
import theme  # noqa: E402

# The action words of the task line while a step waits for the model.
WAITING = "waiting for the model"

# The sentence for a machine with no team name (the mock, screen 1).
# In the quiet form a step prints it on its result line. By hand the
# step keeps the longer sentence of wb_auth.
NO_CONNECTION = ("The model connection is not set up on this machine. "
                 "Run harmonization-readiness --configure.")

_MARK_COLORS = {"done": "g", "flag": "y", "fail": "r"}

# The live lines on screen now, so Ctrl-C can remove them.
_ACTIVE: list["Live"] = []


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


# The yes words when ui cannot be imported: a copy of ui.YES_WORDS.
# Added (2026-10-15, reply style). A test keeps the two equal.
FALLBACK_YES_WORDS = frozenset({
    "y", "ye", "yes", "yeas", "yess", "yesss", "ys", "yse", "yes'",
    "yea", "yeah", "yeh", "yep", "yup", "yah", "yuh",
    "sure", "ok", "okay", "yes please",
})


def is_yes(answer: Any) -> bool:
    """The yes words of the readiness screens (ui.is_yes)."""
    try:
        import ui  # noqa: PLC0415

        return bool(ui.is_yes(answer))
    except Exception:  # noqa: BLE001 - the words stay the same
        # CHANGED (2026-10-15, reply style): the copy of
        # ui.YES_WORDS and of ui.yes_text. It held only yes, y and
        # yeah. A test keeps the copy equal to ui.YES_WORDS.
        text = " ".join(str(answer or "").lower().replace(",", " ")
                        .split()).rstrip(".!, ")
        return text in FALLBACK_YES_WORDS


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
    is True in the quiet form, so a log keeps the run order.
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
        """One typed line. None at the end of input. The prompt is
        indented like the other lines.

        CHANGED (2026-10-15, reply style): the prompt has the question
        color of theme.py (cyan). It was bold."""
        pad = "  " if self.styled else ""
        shown = pad + (self.c(theme.QUESTION_COLOR, prompt) if self.styled
                       else prompt)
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
    """Live line 1 in the quiet form: the run bar, the run percentage,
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
                progress._on_path("questionnaire_index")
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
    joins them with " · ". In the quiet form, ``survey`` adds live line
    1, the run line, with ``where`` in place of the task count (for
    example "survey 20 of 23"). The clock redraws both lines each
    second on a VT terminal. The plain form draws nothing.

    ``started`` is the start of the clock (a ``time.monotonic`` value).
    A step gives the time when its process began, so the time on its
    result line covers the whole step. With no ``started`` the clock
    starts at ``start``.
    """

    def __init__(self, screen: Screen, task: Callable[["Live"], list[str]],
                 *, survey: Path | str | None = None,
                 where: str | None = None, run_line: bool | None = None,
                 started: float | None = None) -> None:
        self.screen = screen
        self._task = task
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

# ---------------------------------------------------------------------------
# the width of a line
# ---------------------------------------------------------------------------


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

# ---------------------------------------------------------------------------
# Ctrl-C
# ---------------------------------------------------------------------------


def guarded(main: Callable[[], Any]) -> Any:
    """Run one step's main. On Ctrl-C the step prints nothing more and
    exits 130. What the step saved before the Ctrl-C stays saved."""
    try:
        return main()
    except KeyboardInterrupt:
        for live in list(_ACTIVE):
            try:
                live.finish()
            except Exception:  # noqa: BLE001 - the exit comes first
                pass
        raise SystemExit(130) from None
