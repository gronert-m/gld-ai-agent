"""The vertical screens of harmonization-readiness and harmonization-prep.

The owner, 2026-10-02: "can we please make it minialist sure, but it has
to eb organized and colored... i like how we organized the harmonization
console, maybe we can align", and "can we make this less horizontal, more
veritcal.? Because sometimes you use dots to separate ideas but i would
rather have it vertical, just like how we did it with the harmonization
console...". The layout follows scratchpad/minimal/mockups-vertical.html
of session 9c95aadc:

* A blue title box of three lines, then one dim line about back.
* One block for each step. The block label is blue, in a left column of
  12. The first line of a block holds the mark and the word of its
  state: ✓ OK, ⚑ REVIEW, ✗ BLOCKED or ○ NOT RUN. The facts follow, one a
  line, as an aligned "name  value" list. No " · " joins two facts.
* A thin dim rule between two blocks.
* A question sits at the bottom of its block: the yellow question line,
  its dim facts, and the prompt, with the answer on its line. The prompt
  has the question color of theme.py (cyan, since 2026-10-15).
* A blue heavy rule, the verdict (READY or NOT READY), the numbered open
  items, "next" and one dim "details" pointer to the report folder.

Yellow marks a cost or a decision, red a stop, and blue the labels and
the box (owner, 2026-10-02: "no i like the blue"). Green marks ✓.
CHANGED (2026-10-02, landing of the screens build): the blue is the theme
color "c" of the harmonization card (the title box, the block labels and
the verdict rule), so the screens and the cards have one blue. The screens
build had its own "bl" (ANSI 94), and it is gone. Owner, 2026-10-02: "i
like how we organized the harmonization console, maybe we can align".

The plain form (a pipe, a log, GLD_PLAIN) prints the same words with no
color and no box glyph. The words of the states stay: OK, REVIEW,
BLOCKED, NOT RUN. The stored words of the logs do not change.

THE BACK FEATURE. The owner, 2026-10-02: "we need a back feature so if we
make a mistake, we can go back." At a question, the answer "back" raises
``Back``. The code that asked the question catches it, undoes what the
question before did when it can, and asks that question again. A question
where back cannot go further says so in one dim line, and asks again.

No model call, no network call and no file write happens here.
"""
from __future__ import annotations

import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import auto_run  # noqa: E402
import progress  # noqa: E402
import theme  # noqa: E402

# The width of the left column of the block labels.
LABEL = 12
# The width of the name column of a fact.
NAME = 16
# The width of the title box and of each rule.
RULE = 66
# The width of a billable box inside a block. It starts at column 12, so
# it ends at column 68, as the box of the earlier screens.
BOX = 56

# The words of the states (the word ladder, option C1). The stored words
# of the logs (PROCEED, needs_human and the others) stay as they are.
OK, REVIEW, BLOCKED, NOT_RUN = "OK", "REVIEW", "BLOCKED", "NOT RUN"
READY, NOT_READY = "READY", "NOT READY"
# The mark and the color of each state.
STATE_MARKS = {OK: ("done", "g"), REVIEW: ("flag", "y"),
               BLOCKED: ("fail", "r"), NOT_RUN: ("off", "dim"),
               READY: ("done", "g"), NOT_READY: ("fail", "r")}

# The one dim line under the title box.
BACK_HINT = "Type back at any question to return to the previous one."
# The answer that goes back.
BACK_WORD = "back"
# The prompt of every agent question. Owner, 2026-10-02: "ok no need semd
# cost gateway, sends, can change...  just say type yes to open it....".
# SECURITY.md keeps the facts.
AGENT_PROMPT = "Type yes to open it (Enter skips):"


class Back(BaseException):
    """The person typed back at a question.

    ``question`` is the question where the person typed it. ``first`` is
    True when it was the first question of its step. It derives from
    BaseException, as KeyboardInterrupt does, so a handler that catches
    Exception around a step does not stop it: only the code that knows
    how to go back catches it.
    """

    def __init__(self, question: str = "", *, first: bool = False) -> None:
        super().__init__(question)
        self.question = question
        self.first = first


def is_back(answer: Any) -> bool:
    """True for the answer "back", in any capitals and spacing."""
    return str(answer or "").strip().casefold() == BACK_WORD


def state_word(state: str | None) -> str:
    """The word of the ladder for a stored state word.

    data-check stores OK and REVIEW, the doc check stores PROCEED,
    REVIEW, BLOCKED and NOT RUN. PROCEED reads OK on the screen. A state
    that was never recorded reads NOT RUN."""
    text = str(state or "").strip().upper()
    if text in ("OK", "PROCEED", "READY", "CLEAN"):
        return OK
    if text in ("BLOCKED", "FAIL", "FAILED"):
        return BLOCKED
    if not text or text in ("NOT RUN", "NEVER RUN", "SKIPPED", "SKIP"):
        return NOT_RUN
    return REVIEW


@dataclass
class Asked:
    """One answered question of the journal.

    ``undo`` puts back what the answer did, and returns the line that
    says so, or "" when there was nothing to undo. ``kept`` is the line
    that says why back cannot undo the answer, for a paid step or a Stata
    save."""

    question: str
    answer: str
    undo: Callable[[], str] | None = None
    kept: str = ""


@dataclass
class Journal:
    """The questions of one run, in the order the person answered them."""

    asked: list[Asked] = field(default_factory=list)

    def add(self, question: str, answer: str, *,
            undo: Callable[[], str] | None = None, kept: str = "") -> Asked:
        held = Asked(question, answer, undo, kept)
        self.asked.append(held)
        return held

    def last(self) -> Asked | None:
        return self.asked[-1] if self.asked else None


class Blocks:
    """The vertical screen on one ``child_screen.Screen``.

    ``ask`` reads one typed line (the tests give their own); the default
    is ``input`` after the keystrokes typed before the question are
    dropped. ``on_answer(question, answer)`` sees each answer, for the
    prep log. The screen keeps whether a block was opened, so the thin
    rule goes between two blocks and never before the first.
    """

    def __init__(self, screen: Any, *, ask: Callable[[str], str] | None = None,
                 on_answer: Callable[[str, str], None] | None = None) -> None:
        self.screen = screen
        self._reader = ask
        self.on_answer = on_answer
        self.opened = False
        self.journal = Journal()
        self._last_question = ""

    # -- the pieces ----------------------------------------------------

    @property
    def styled(self) -> bool:
        return bool(self.screen.styled)

    @property
    def marks(self) -> dict[str, str]:
        return self.screen.marks

    def c(self, color: str, text: str) -> str:
        return self.screen.c(color, text)

    def emit(self, text: str = "") -> None:
        self.screen.emit(text)

    def width(self) -> int:
        """The text width of a line after the label column."""
        return max(min(self.screen.columns(), 100) - 1 - LABEL, 40)

    def mark_text(self, kind: str, text: str, color: str | None = None
                  ) -> str:
        """A mark and its text: "✓ converted". The plain form puts the
        mark word first: "ok converted"."""
        glyph = self.marks.get(kind, "")
        if not self.styled:
            return f"{glyph} {text}".strip() if glyph else str(text)
        tint = color or {"done": "g", "flag": "y", "fail": "r",
                         "off": "dim", "undo": "dim"}.get(kind, "")
        return (self.c(tint, glyph) + " " + text) if glyph else str(text)

    def state_text(self, state: str, tail: str = "") -> str:
        """The mark and the word of a state, with an optional tail:
        "⚑ REVIEW". The plain form prints the word only."""
        kind, color = STATE_MARKS.get(state, ("flag", "y"))
        if not self.styled:
            return (state + (" " + tail if tail else "")).strip()
        head = self.c(color, self.marks.get(kind, "") + " " + state)
        return head + (" " + tail if tail else "")

    # -- the title -----------------------------------------------------

    def title(self, text: str, *, back: bool = True) -> None:
        """The title box: "GLD READINESS · <survey> · <time>"."""
        if self.styled:
            corners = self.marks.get("corners") or "╭╮╰╯"
            hline = self.marks.get("hline") or "─"
            vline = self.marks.get("vline") or "│"
            body = "  " + str(text)
            inner = max(RULE - 2, len(body) + 2)
            self.emit(self.c("c", corners[0] + hline * inner + corners[1]))
            self.emit(self.c("c", vline + body.ljust(inner) + vline))
            self.emit(self.c("c", corners[2] + hline * inner + corners[3]))
        else:
            self.emit(theme.plain_box(text))
        if back and not auto_run.on():
            # A run with --auto has no question to go back to.
            self.emit(self.c("dim", "  " + BACK_HINT))
        self.opened = False

    # -- the blocks ----------------------------------------------------

    def rule(self) -> None:
        hline = self.marks.get("hline") or "-"
        self.emit(self.c("dim", hline * RULE))

    def label(self, name: str, text: str = "") -> None:
        """Open a block: the rule (or a blank line for the first block),
        then the blue label and the first text of the block."""
        if self.opened:
            self.rule()
        else:
            self.emit("")
        self.opened = True
        head = self.c("c", f"{name:<{LABEL}}") if self.styled \
            else f"{name:<{LABEL}}"
        self.emit((head + str(text)).rstrip())

    def line(self, text: str = "", color: str | None = None, *,
             hang: int = 0) -> None:
        """One line inside the block, at the column of the facts. A long
        line wraps under itself, ``hang`` spaces in (a numbered note)."""
        if not text:
            self.emit("")
            return
        for part in self._wrap(text, hang):
            shown = self.c(color, part) if color else part
            self.emit(" " * LABEL + shown)

    def dim(self, text: str) -> None:
        self.line(text, "dim")

    def blank(self) -> None:
        self.emit("")

    def fact(self, name: str, value: Any, color: str | None = None) -> None:
        """One fact: "datasets        4". A long value wraps under the
        value column. ``color`` paints the value."""
        value = str(value if value is not None else "")
        room = max(self.width() - NAME, 20)
        parts = (textwrap.wrap(value, room, break_long_words=False,
                               break_on_hyphens=False) or [""])
        for index, part in enumerate(parts):
            head = f"{name:<{NAME}}" if index == 0 else " " * NAME
            shown = self.c(color, part) if color else part
            self.emit((" " * LABEL + head + shown).rstrip())

    def facts(self, pairs: Iterable[tuple[str, Any]]) -> None:
        for name, value in pairs:
            self.fact(name, value)

    def state(self, state: str, tail: str = "") -> None:
        """The state of a result inside a block, on its own line."""
        self.emit(" " * LABEL + self.state_text(state, tail))

    def mark(self, kind: str, text: str, color: str | None = None) -> None:
        """A mark line inside the block: "✓ filed"."""
        first, *rest = self._wrap(text, hang=2) or [""]
        self.emit(" " * LABEL + self.mark_text(kind, first, color))
        for part in rest:
            self.emit(" " * LABEL + part)

    def done(self, text: str) -> None:
        self.mark("done", text)

    def flag(self, text: str) -> None:
        self.mark("flag", text)

    def fail(self, text: str) -> None:
        self.mark("fail", text)

    def off(self, text: str) -> None:
        self.mark("off", text)

    def undone(self, text: str) -> None:
        self.mark("undo", text)

    def table(self, columns: list[str], rows: list[list[Any]], *,
              right: Iterable[str] = ()) -> None:
        """A table inside the block: a dim header, then one row a line.
        The columns are 2 spaces apart, as the rows of the card.

        A cell is a text, or a (text, color) pair. The color paints the
        text and not the padding, so the columns stay aligned (added
        2026-10-26, for the colored equivalence of the DATA block)."""
        if not rows:
            return
        right = set(right)
        plain = [[cell[0] if isinstance(cell, tuple) else cell for cell in row]
                 for row in rows]
        widths = [max([len(str(col))] + [len(str(row[i])) for row in plain])
                  for i, col in enumerate(columns)]

        def fmt(cells: list[Any]) -> str:
            parts = []
            for i, cell in enumerate(cells):
                text, color = cell if isinstance(cell, tuple) else (cell, None)
                text = str(text)
                gap = " " * (widths[i] - len(text))
                shown = self.c(color, text) if color else text
                if columns[i] in right:
                    shown = gap + shown
                elif i < len(cells) - 1:
                    shown = shown + gap
                parts.append(shown)
            return "  ".join(parts).rstrip()

        self.emit(" " * LABEL + self.c("dim", fmt(columns)))
        for row in rows:
            self.emit(" " * LABEL + fmt(list(row)))

    def box(self, title: str, lines: list[str]) -> None:
        """The yellow box of a billable step, inside the block."""
        drawn = theme.billable_box(title, list(lines)[:3],
                                   glyph_set_name=self.screen.glyph_set,
                                   width=BOX)
        for part in drawn.split("\n"):
            self.emit(" " * LABEL + part)

    def _wrap(self, text: str, hang: int = 0) -> list[str]:
        room = self.width()
        if progress.visible_length(str(text)) <= room:
            return [str(text)]
        return textwrap.wrap(str(text), room, subsequent_indent=" " * hang,
                             break_long_words=False,
                             break_on_hyphens=False) or [str(text)]

    # -- the questions -------------------------------------------------

    def question(self, text: str, facts: Iterable[str] = ()) -> None:
        """A question at the bottom of its block: the yellow line, then
        its dim facts, one a line."""
        self.blank()
        self.line(text, "y")
        for fact in facts:
            if fact:
                self.dim(fact)
        self._last_question = str(text)

    def prompt(self, prompt: str, *, back: bool = True,
               first: bool = False, why_not: str = "") -> str | None:
        """The prompt in the question color (cyan) and the typed answer.
        None at the end of input.

        The answer "back" raises ``Back`` when ``back`` is True. When it
        is False, one dim line says why back cannot go further
        (``why_not``), and the prompt asks again. ``first`` marks the
        first question of a step."""
        while True:
            answer = self._read(prompt)
            if answer is not None and is_back(answer):
                if back:
                    raise Back(self._last_question or prompt, first=first)
                reason = str(why_not or "").strip().rstrip(".")
                self.dim("Back cannot go before this question"
                         + (f": {reason}." if reason else "."))
                continue
            if self.on_answer is not None:
                try:
                    self.on_answer(" ".join(
                        part for part in (self._last_question, prompt)
                        if part), answer)
                except Exception:  # noqa: BLE001 - a log never stops a run
                    pass
            return answer

    def _read(self, prompt: str) -> str | None:
        # CHANGED (2026-10-15, reply style): the prompt has the question
        # color of theme.py (cyan). It was yellow, the color of a flag.
        shown = " " * LABEL + (self.c(theme.QUESTION_COLOR, prompt.rstrip())
                               if self.styled else prompt.rstrip()) + " "
        if auto_run.on():
            # A run with --auto: the question prints with its automatic
            # answer, and no read waits (auto_run).
            answer, said = auto_run.answer(prompt, self._last_question)
            self.emit(shown + said)
            return answer
        reader = self._reader
        if reader is None:
            try:
                import ui  # noqa: PLC0415

                ui._drop_pending_input()
            except Exception:  # noqa: BLE001 - dropping is best effort
                pass
            reader = input
        try:
            return str(reader(shown) or "")
        except EOFError:
            return None

    def agent(self, name: str, *, back: bool = True, first: bool = False,
              about: str = "") -> bool:
        """An agent question: the agent name and one prompt line. Owner,
        2026-10-02: "just say type yes to open it". The typed-yes rule is
        the rule of the readiness screens (yes, y, yeah)."""
        self.blank()
        self.line(f"{name} about {about}" if about else name, "y")
        self._last_question = f"Open the {name}?"
        answer = self.prompt(AGENT_PROMPT, back=back, first=first)
        return answer is not None and _is_yes(answer)

    # -- the verdict ---------------------------------------------------

    def verdict(self, ready: bool, target: str,
                items: list[tuple[str, str]] = (), *,
                next_command: str = "", details: str = "",
                lines: Iterable[str] = (), more: Iterable[str] = ()) -> list[str]:
        """The heavy rule, the verdict, the numbered open items, ``next``
        and ``details``. ``items`` are (area, text) pairs. ``lines`` are
        dim lines under the verdict, for example "Nothing ran.". ``more``
        are lines after ``next``, for example "or pass --force". Returns
        the plain lines of the verdict, for the prep log."""
        heavy = self.marks.get("heavy") or "="
        self.emit(self.c("c", heavy * RULE))
        word = READY if ready else NOT_READY
        head = self.state_text(word) + f" for {target}"
        self.emit(self.c("b", head) if self.styled else head)
        plain = [f"{word} for {target}"]
        for text in lines:
            self.emit(self.c("dim", "  " + text))
            plain.append("  " + text)
        if items:
            self.emit("")
            area = max([len(a) for a, _ in items] + [10]) + 2
            room = max(min(self.screen.columns(), 100) - 1 - 5 - area, 30)
            for number, (where, text) in enumerate(items, 1):
                parts = textwrap.wrap(str(text), room, break_long_words=False,
                                      break_on_hyphens=False) or [""]
                first_line = f"  {number:<3}{where:<{area}}{parts[0]}"
                self.emit(first_line.rstrip())
                plain.append(first_line.rstrip())
                for part in parts[1:]:
                    text_line = " " * (5 + area) + part
                    self.emit(text_line)
                    plain.append(text_line)
        if next_command or details:
            self.emit("")
        if next_command:
            self.emit(f"  {'next':<9}{next_command}")
            plain.append(f"  {'next':<9}{next_command}")
        for text in more:
            self.emit(self.c("dim", " " * 11 + text))
            plain.append(" " * 11 + text)
        if details:
            self.emit(self.c("dim", f"  {'details':<9}{details}"))
            plain.append(f"  {'details':<9}{details}")
        return plain


# The yes words when ui cannot be imported: a copy of ui.YES_WORDS.
# Added (2026-10-15, reply style). A test keeps the two equal.
FALLBACK_YES_WORDS = frozenset({
    "y", "ye", "yes", "yeas", "yess", "yesss", "ys", "yse", "yes'",
    "yea", "yeah", "yeh", "yep", "yup", "yah", "yuh",
    "sure", "ok", "okay", "yes please",
})


def _is_yes(answer: Any) -> bool:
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


def details_path(path: Path | str) -> str:
    """A report folder from the _A_GLD folder: "X_A_GLD/Work/<folder>/".
    A path with no _A_GLD folder keeps its tail from Work."""
    held = Path(str(path))
    parts = held.parts
    for index, part in enumerate(parts):
        if part.endswith("_A_GLD"):
            return str(Path(*parts[index:])) + "/"
    if "Work" in parts:
        return str(Path(*parts[parts.index("Work"):])) + "/"
    return str(held) + "/"


def survey_argument(survey: Path | str) -> str:
    """The survey argument of a next command: the folder name in quotes."""
    return f'"{Path(str(survey)).name}"'
