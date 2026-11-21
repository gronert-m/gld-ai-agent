"""The screen of harmonization-prep: the vertical blocks.

CHANGED (2026-10-02, screens build): this module prints the vertical
screen of blocks.py for every run of harmonization-prep, by hand and as a
child (GLD_PILOT=1). The owner, 2026-10-02: "can we please make it
minialist sure, but it has to eb organized and colored... i like how we
organized the harmonization console, maybe we can align", and "can we
make this less horizontal, more veritcal.?". Until then a run by hand
printed the long screens of the readiness family, and only GLD_PILOT=1
printed the short form of 2026-09-25. The long screens stay only behind
GLD_SCREEN=long (``long_form``).

The screen of one run, in order:

* the blue title box "GLD PREP · <survey> · <time>" and the back line;
* SIGN-IN, by hand, when the run can make a model call;
* READINESS: the readiness rule's answer, with data and documents;
* PROFILE: the free profile workbook, after its question;
* LABELS: the label check, the variables with no variable label (at most
  15, with their dataset), the label question that says it is billable,
  the proposals and the review, one line for each item;
* DATASETS: a running notice, then the classification table with the
  master reason and the reason of a dataset that GLD does not need;
* KEYS: a running notice, the key, one column a line, and the joins;
* ASSEMBLY: the Stata progress notices, the _merge counts of each merge and
  the keep rule, and the saved dataset;
* the verdict, READY or NOT READY for harmonization, the numbered open
  items, next and details, then the prep agent question.

A step that does not run prints one block with ○ NOT RUN and the reason.
A stop prints its reason on the screen and ends on NOT READY. A run that
used --force keeps the --force point in its closing.

A required classification or key step shows its billable notice and runs
without a launch question. Stata checks and saves also run automatically;
merge keep rules still need the person's choice. Optional billable steps
keep "Type yes to run it (Enter skips):". The label question is one line
that says it is billable (owner, 2026-10-02: "Yes label fill should say
this is billable. Thats it no need to detail."). Every agent question
shows the agent name and "Type yes to open it (Enter skips):" only; the
facts stay in SECURITY.md. A paid step and a Stata save say in one dim
line that back cannot undo them.

The words follow the word table of the mock. No internal name of the
code reaches the screen. The plain form (a pipe, a log, GLD_PLAIN) prints
the same words with no color and no box glyph.

No model call and no network call happens here. The one file write is
the stop reason for a pilot that asks for it (GLD_STOP_FILE), outside the
survey folder.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

# The answer of a run with no person at the keyboard. The same words as
# run_harmonization_prep.NO_KEYBOARD, so the prep log skips it.
NO_KEYBOARD = "no person at the keyboard"

# The questions the prep log keeps for the two profile questions.
PROFILE_QUESTION = "Build the variable profile workbook? It is free."
PROPOSALS_QUESTION = "Add the labels from the documents? It is billable."

# The prompts. One form for a question: "Type yes to <verb> (Enter
# skips):" (option C2).
BILLABLE_PROMPT = "Type yes to run it (Enter skips):"
PROFILE_PROMPT = "Type yes to build it (Enter skips):"
LABELS_PROMPT = "Type yes to add labels (Enter skips):"
CHOICE_PROMPT = "Type all, numbers like 1-3,7, or press Enter to skip:"
WRITE_PROMPT = "Type yes to write them (Enter skips):"
YES_NO_PROMPT = "Type y or n:"
# The one dim line of a paid step and of a Stata save (the back feature).
PAID_KEPT = "Back cannot undo this step: the model calls are spent."
# The one typed yes before the model steps of data prep: the
# classification, the key search and the joins.
DATA_PREP_TITLE = "data prep"
DATA_PREP_QUESTION = "billable step: data prep"
NEEDS_DATA_YES = "It needs the yes to the billable step data prep."
SAVED_KEPT = ("The saved results of an earlier run stay as they are, and "
              "harmonization can use them.")
# The prompts that get no answer when no person is at the keyboard: each
# billable step, the label fill and each agent. "Type yes to open it" is
# the prompt of blocks.AGENT_PROMPT.
NO_KEYBOARD_PROMPTS = (BILLABLE_PROMPT, LABELS_PROMPT,
                       "Type yes to open it (Enter skips):")
SAVE_KEPT = "Back cannot undo the save: Stata replaces the assembled dataset."

# The two lines before an agent opens. The plan page of the harmonization
# command prints them with "planning agent" (harmonize.AGENT_COST). The
# prep agent question of this screen shows the name and the prompt only.
AGENT_COST = ("The prep agent is billable, and some of its answers send "
              "data values.")
AGENT_CAN = "It can explain or change the keys and the joins."

# The role of each dataset position of the classification.
ROLE_WORDS = {"M": "master", "U": "join", "X": "not needed"}

# The Stata time limit of assembly.do, in minutes (stata_run).
STATA_MINUTES = 20
# The number of variables the label preview lists (label_gate.LIST_LIMIT).
PREVIEW_LIMIT = 15
# The environment switch of the long screens of a run by hand.
ENV_SCREEN = "GLD_SCREEN"


# ---------------------------------------------------------------------------
# the modules
# ---------------------------------------------------------------------------


def modules():
    """(progress, child_screen, theme) of Codes/readiness."""
    if str(HERE) not in sys.path:
        sys.path.append(str(HERE))
    import progress  # noqa: PLC0415
    import child_screen  # noqa: PLC0415
    import theme  # noqa: PLC0415

    return progress, child_screen, theme


def _blocks():
    if str(HERE) not in sys.path:
        sys.path.append(str(HERE))
    import blocks  # noqa: PLC0415

    return blocks


def pilot_mode() -> bool:
    """True inside the pilot: progress.quiet(), that is GLD_PILOT=1."""
    try:
        progress = modules()[0]
    except Exception:  # noqa: BLE001 - without the modules, a run by hand
        return False
    return bool(progress.quiet())


def long_form() -> bool:
    """True when a run by hand keeps the long screens: GLD_SCREEN=long.

    CHANGED (2026-10-02, screens build, option A1): the vertical screen is
    the default by hand. The pilot (GLD_PILOT=1) always gets it."""
    if pilot_mode():
        return False
    return os.environ.get(ENV_SCREEN, "").strip().casefold() == "long"


def read_line(shown: str) -> str:
    """One typed line. The keystrokes typed before the question are
    dropped first, as in the other questions of the readiness family."""
    try:
        import ui  # noqa: PLC0415

        ui._drop_pending_input()
    except Exception:  # noqa: BLE001 - dropping is best effort
        pass
    return input(shown)


def took(seconds: float | None) -> str | None:
    """The time of one step: "4.4 s" under a minute, else "3:40"."""
    if seconds is None:
        return None
    seconds = max(float(seconds), 0.0)
    if seconds < 60:
        return f"{seconds:.1f} s"
    return modules()[0].task_clock(seconds)


# The internal words that an error text of the code can carry, and the
# words of the mock for them (the word table of the mock).
_SCREEN_WORDS = (("wb_gateway", "the World Bank gateway"),
                 ("BILLABLE", "billable"))


def screen_words(text: Any) -> str:
    """One text in the words of the screen."""
    said = str(text)
    for old, new in _SCREEN_WORDS:
        said = said.replace(old, new)
    return said


def _cell(value: Any) -> str:
    """The text of one table cell of the readiness family: a text, or a
    (text, style) pair."""
    if isinstance(value, (tuple, list)) and value:
        value = value[0]
    return " ".join(str(value if value is not None else "").split())


def _number(value: Any) -> int | None:
    """The whole number at the start of a cell ("30", "1,140"), or None."""
    text = str(value if value is not None else "").replace(",", "").strip()
    matched = re.match(r"-?\d+", text)
    return int(matched.group(0)) if matched else None


# The rules of the duplicate step in the words of the screen.
_RULE = re.compile(r"^(\d+)\. (\w+)(.*?)(?: \(-(\d+)\))?$")


def rule_words(cell: str) -> str:
    """The rules cell of the duplicates table ("1. drop_exact (-6)") in
    words ("drop the exact copies, which drops 6 rows")."""
    said = []
    for part in str(cell or "").split("; "):
        matched = _RULE.match(part.strip())
        if not matched:
            if part.strip() and part.strip() != "none":
                said.append(part.strip())
            continue
        _, name, rest, dropped = matched.groups()
        rest = rest.strip().lstrip(",").strip()
        if name == "drop_exact":
            text = "drop the exact copies"
        elif name == "add_to_key":
            text = f"add {rest} to the key"
        elif name == "add_sequence":
            text = f"number the rows in {rest or 'dup_seq'}"
        elif name == "keep_most_complete":
            text = "keep the most complete row"
            tie = re.search(r"tie: later (\S+)", rest)
            if tie:
                text += f", and on a tie the later {tie.group(1)}"
        else:
            text = (name + " " + rest).strip()
        if dropped:
            count = int(dropped)
            text += (f", which drops {count:,} "
                     f"{'row' if count == 1 else 'rows'}")
        said.append(text)
    return "; ".join(said)


def and_words(items: Iterable[str]) -> str:
    """"a", "a and b", "a, b and c"."""
    held = [str(item) for item in items if str(item)]
    if len(held) <= 1:
        return "".join(held)
    return ", ".join(held[:-1]) + " and " + held[-1]


_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def _plain(text: str) -> str:
    return _ANSI.sub("", str(text))


# ---------------------------------------------------------------------------
# the view
# ---------------------------------------------------------------------------


class PilotView:
    """The screen of one prep run: the vertical blocks (blocks.Blocks).

    ``survey`` is the survey folder. ``durable_prep`` is the durable
    Work/harmonization-prep. ``ask`` reads one typed line (the tests give
    their own); the default is ``read_line``. The view keeps the open
    items of the closing, the stop reasons, the blocks it printed and the
    plain lines of each block for the prep log.
    """

    def __init__(self, survey: Path | str, durable_prep: Path | str, *,
                 stream: Any = None,
                 ask: Callable[[str], str] | None = None) -> None:
        progress, child_screen, theme = modules()
        self.progress = progress
        self.cs = child_screen
        self.theme = theme
        self.screen = child_screen.Screen(stream)
        self.survey = Path(survey)
        self.durable_prep = Path(durable_prep)
        self._reader = ask
        self.b = _blocks().Blocks(self.screen, ask=self._read,
                                  on_answer=self._answered)
        self.live: Any = None
        # The open items of the closing: (area, text).
        self.items: list[tuple[str, str]] = []
        self.stops: list[str] = []
        self.forced: str = ""
        self.no_model = False
        self.shown: list[str] = []
        self.log: Any = None
        self.asked = 0
        self._lines: list[str] = []
        self._block = ""
        self._detail: list[str] = []
        self._capture()
        # Kept for a caller of the earlier short form.
        self.summary: list[str] = []
        self.points: list[str] = []

    # -- the pieces ----------------------------------------------------

    @property
    def styled(self) -> bool:
        return self.screen.styled

    def c(self, color: str, text: str) -> str:
        return self.screen.c(color, text)

    def count(self, n: int, noun: str, plural: str | None = None) -> str:
        return self.progress.count(int(n), noun, plural)

    def join(self, *parts: str | None) -> str:
        """The parts as sentences on one line (for a log text only)."""
        return " ".join(part for part in parts if part)

    def path_text(self, path: Path | str) -> str:
        """A path from the Work folder, in its durable spelling."""
        try:
            from short_paths import durable_text  # noqa: PLC0415

            path = durable_text(str(path))
        except Exception:  # noqa: BLE001 - the path stays as it is
            path = str(path)
        return self.cs.display_path(path)

    def _capture(self) -> None:
        """Keep the plain text of every line, for the prep log."""
        emit = self.screen.emit

        def capture(text: str = "") -> None:
            for line in str(text).split("\n"):
                self._lines.append(_plain(line))
            emit(text)

        self.screen.emit = capture  # type: ignore[method-assign]

    def _read(self, shown: str) -> str:
        # The questions of the current step, for the back feature of
        # run_harmonization_prep._run_blocks.
        self.asked += 1
        reader = self._reader or read_line
        return reader(shown)

    def _answered(self, question: str, answer: str | None) -> None:
        if self.log is None:
            return
        said = ("(no answer: the input ended)" if answer is None
                else answer if answer else "(Enter)")
        self.log.record("answer", actor="person", question=_plain(question),
                        answer=said, block=self._block or None)

    def attach_log(self, log: Any) -> None:
        """The prep log of this run. The lines printed before it are kept
        and written with the first block entry."""
        self.log = log

    def _flush(self) -> None:
        """Write the plain lines of the block that ends into the log."""
        if self.log is not None and self._block and self._lines:
            lines = [line for line in self._lines if line.strip()
                     and line.strip().strip("-─━═") != ""]
            self.log.record("step", block=self._block, lines=lines,
                            detail=self._detail or None)
        self._lines = []
        self._detail = []

    def detail(self, lines: Iterable[str]) -> None:
        """Lines that left the screen and go to the prep log only."""
        self._detail.extend(str(line) for line in lines)

    def open(self, label: str, text: str = "") -> None:
        """Open a block: its label and its first text."""
        self.stop_live()
        self._flush()
        self._block = label
        if label not in self.shown:
            self.shown.append(label)
        self.b.label(label, screen_words(text))

    def line(self, text: str = "", indent: int = 2) -> None:  # noqa: ARG002
        self.stop_live()
        self.b.line(screen_words(text))

    def dim(self, text: str, indent: int = 2) -> None:  # noqa: ARG002
        self.stop_live()
        self.b.dim(screen_words(text))

    def blank(self) -> None:
        self.stop_live()
        self.b.blank()

    def done(self, text: str, detail: Iterable[str | None] = (), *,
             indent: int = 2) -> None:  # noqa: ARG002
        self.stop_live()
        self.b.done(screen_words(text))
        for part in detail:
            if part:
                self.b.dim(screen_words(part))

    def flag(self, text: str, detail: Iterable[str | None] = (), *,
             indent: int = 2) -> None:  # noqa: ARG002
        self.stop_live()
        if not self._block:
            self.notice(text)
            return
        self.b.flag(screen_words(text))
        for part in detail:
            if part:
                self.b.dim(screen_words(part))

    def fail(self, text: str) -> None:
        self.stop_live()
        self.b.fail(screen_words(text))

    def fact(self, name: str, value: Any, color: str | None = None) -> None:
        self.stop_live()
        self.b.fact(name, screen_words(value), color)

    def state(self, word: str, tail: str = "") -> None:
        self.stop_live()
        self.b.state(word, tail)

    def notice(self, text: str, kind: str = "flag") -> None:
        """A line under the title box, before the first block."""
        self.stop_live()
        said = screen_words(text)
        if kind == "dim":
            self.screen.emit(self.c("dim", "  " + said))
        else:
            self.screen.emit("  " + self.b.mark_text(kind, said))

    def running(self, text: str) -> None:  # noqa: ARG002
        """The "Now running" line of the earlier short form. CHANGED
        (2026-10-02, screens build, section 10 item 6): it prints nothing.
        The live line shows the work, and the result replaces it."""
        self.stop_live()

    def table(self, columns: list[str], rows: list[list[str]], *,
              indent: int = 7, right: Iterable[str] = (),  # noqa: ARG002
              colors: Any = None) -> None:  # noqa: ARG002
        self.stop_live()
        self.b.table(columns, rows, right=right)

    def title(self, stamp: str | None = None) -> None:
        """The title box of the run."""
        stamp = stamp or datetime.now().strftime("%Y-%m-%d %H:%M")
        self.b.title(f"GLD PREP · {self.survey.name} · {stamp}")

    def not_run(self, label: str, reason: str) -> None:
        """One block for a step that does not run."""
        self.open(label, self.b.state_text(_blocks().NOT_RUN))
        self.b.line(screen_words(reason))

    # -- the live lines ------------------------------------------------

    def start_live(self, task: Callable[[Any], list[str]]) -> Any:
        """The live line of a task. In the pilot, live line 1 is the run
        line. The plain form draws nothing."""
        self.stop_live()
        live = self.cs.Live(self.screen, task, survey=self.survey,
                            run_line=pilot_mode())
        self.live = live.start()
        return live

    def stop_live(self) -> None:
        live, self.live = self.live, None
        if live is not None:
            live.finish()

    # -- the questions -------------------------------------------------

    def ask(self, prompt: str, *, back: bool = True,
            why_not: str = "") -> str | None:
        """One typed line, or None at the end of input. The answer
        "back" raises blocks.Back when ``back`` is True."""
        self.stop_live()
        return self.b.prompt(prompt.rstrip(), back=back, why_not=why_not)

    def yes_no(self, prompt: str = YES_NO_PROMPT, *, back: bool = True,
               why_not: str = "") -> tuple[bool, str]:
        """(yes, how) for a y or n question."""
        answer = self.ask(prompt, back=back, why_not=why_not)
        if answer is None:
            return False, NO_KEYBOARD
        return ((True, "confirmed") if self.cs.is_yes(answer)
                else (False, "not confirmed"))

    def typed_yes(self, prompt: str, *, back: bool = True,
                  why_not: str = "") -> tuple[bool, str]:
        """(yes, how) for a "Type yes ... (Enter skips)" prompt. how is
        confirmed, not confirmed, skipped (an Enter) or no keyboard."""
        answer = self.ask(prompt, back=back, why_not=why_not)
        if answer is None:
            return False, NO_KEYBOARD
        if not answer.strip():
            return False, "skipped"
        return ((True, "confirmed") if self.cs.is_yes(answer)
                else (False, "not confirmed"))

    def question(self, text: str, facts: Iterable[str] = (), *,
                 blank: bool = True) -> None:  # noqa: ARG002
        """A question at the bottom of its block, with its dim facts."""
        self.stop_live()
        self.b.question(screen_words(text),
                        [screen_words(fact) for fact in facts])

    def billable(self, title: str, lines: list[str],
                 after: Iterable[str] = (), *, back: bool = True,
                 why_not: str = "") -> tuple[bool, str]:
        """The yellow box of a billable step, its dim lines, the back line
        and its typed yes."""
        self.stop_live()
        self.b.blank()
        self.b.box(title, list(lines)[:3])
        for fact in after:
            self.b.dim(fact)
        self.b.dim(PAID_KEPT)
        self.b._last_question = f"billable step: {title}"
        return self.typed_yes(BILLABLE_PROMPT, back=back, why_not=why_not)

    def data_prep_box(self, datasets: int, sends: int | None
                      ) -> tuple[bool, str]:
        """The DATASETS block and the one box before the model steps of
        data prep. ``sends`` is the most sends of the key search and the
        joins, or None when the number is not known."""
        self.open("DATASETS", self.count(datasets, "dataset"))
        calls = ("It makes 6 model calls and "
                 f"{sends:,} sends at most." if sends is not None
                 else "It makes 6 model calls for the classification.")
        return self.billable(DATA_PREP_TITLE, [
            "It finds the function of each dataset, the keys and the "
            "joins.",
            calls,
            "It sends names, labels and counts. It sends no data value."])

    def no_keyboard(self) -> None:
        """No person is at the keyboard. Each question that starts a model
        call or opens an agent shows its prompt and reads the end of input,
        so it gets no yes, even from a pipe that holds text. A free
        question, such as a keep rule, still reads its line, because a
        batch run gives the keep rules on its input."""
        before = self._reader

        def read(shown: str) -> str:
            if any(prompt in shown for prompt in NO_KEYBOARD_PROMPTS):
                self.screen.emit(shown.rstrip())
                raise EOFError
            return (before or read_line)(shown)

        self._reader = read

    def declined_step(self, area: str, step: str, how: str) -> None:
        """The open item of a step that the person did not run."""
        said = {"skipped": "you skipped it", NO_KEYBOARD: "no person "
                "answered"}.get(how, "you said no")
        self.items.append((area, f"{step} did not run: {said}. Run "
                                 "harmonization-prep again and answer yes."))

    def declined(self, how: str, what: str) -> None:
        """The dim line after a no, an Enter or no answer."""
        if how == "skipped":
            self.dim(f"You skipped it. {what}")
        elif how == NO_KEYBOARD:
            self.dim(f"The run got no answer. {what}")
        else:
            self.dim(f"You said no. {what}")

    def agent(self, name: str = "prep agent") -> bool:
        """The agent question: the name and "Type yes to open it (Enter
        skips):". Owner, 2026-10-02: "just say type yes to open it"."""
        self.stop_live()
        self.open("AGENT", name)
        # The prep log joins this question to the answer. Without it the
        # answer goes under the question before (the Stata save).
        self.b._last_question = f"Open the {name}?"
        answer = self.b.prompt(_blocks().AGENT_PROMPT, back=False,
                               why_not="the run is done")
        return answer is not None and self.cs.is_yes(answer)

    def stop(self, lines: list[Any]) -> None:
        """A stop: each line on the screen in red, and the stop reason for
        a pilot that asks for it (GLD_STOP_FILE).

        CHANGED (2026-10-02, screens build, option F3): the stop lines
        print on the screen. Until then they went only to the stop file,
        so a run by hand ended with no reason."""
        said = [screen_words(line[1] if isinstance(line, tuple) else line)
                for line in lines]
        self.stop_live()
        for index, text in enumerate(said):
            if index == 0:
                self.b.fail(text)
            else:
                self.b.line(text)
        self.stops.extend(said)
        try:
            self.progress.record_stop(said)
        except Exception:  # noqa: BLE001 - the screen already says it
            pass

    # -- the start -----------------------------------------------------

    def long_paths(self) -> None:
        self.notice("Long paths are off in Windows on this machine. The run "
                    "works through a short drive letter, and the files stay "
                    "in " + self.path_text(self.durable_prep) + ".", "dim")

    def no_connection(self) -> None:
        self.no_model = True
        self.notice(self.cs.NO_CONNECTION)
        try:
            # The stop reason for a pilot that asks for it (GLD_STOP_FILE).
            self.progress.record_stop([self.cs.NO_CONNECTION])
        except Exception:  # noqa: BLE001 - the screen already says it
            pass

    def sign_in(self, settle: Callable[..., tuple[str, str]],
                flag: str | None) -> tuple[str, str]:
        """The SIGN-IN block around gateway_sign_in.settle: the method on
        the label line, and the warning as a dim line."""
        return sign_in_block(self.b, settle, flag, self.open)

    @staticmethod
    def _state_word(state: str | None) -> str:
        return _blocks().state_word(state)

    def readiness(self, result: Any, *, forced: bool,
                  recheck: Iterable[str] = ()) -> None:
        """The READINESS block: the rule's answer, with data and documents.

        A gate stop ends the run with the NOT READY verdict, its reasons
        and the next steps (the mock "Prep: the readiness check stops").
        With --force the run goes on, and the --force point stays an open
        item of the closing."""
        b = _blocks()
        details = getattr(result, "details", {}) or {}
        ready = bool(getattr(result, "ready", False))
        data_word = self._state_word(result.data_state)
        doc_word = self._state_word(result.doc_state)
        unclean = getattr(result, "unclean", []) or []
        worst = (b.OK if ready else
                 b.BLOCKED if b.BLOCKED in (data_word, doc_word)
                 else b.REVIEW if b.REVIEW in (data_word, doc_word)
                 else b.NOT_RUN if b.NOT_RUN in (data_word, doc_word)
                 else b.REVIEW)
        self.open("READINESS", self.b.state_text(
            b.READY if ready else worst))
        for name, which, word in (("data", "data", data_word),
                                  ("documents", "doc", doc_word)):
            self.b.fact(name, self.b.state_text(word))
            if which in unclean and details.get(which):
                self.b.fact("", details[which])
        others = [f"{reason[0].upper()}{reason[1:]}"
                  for reason in getattr(result, "other_reasons", []) or []
                  if reason]
        for text in others:
            self.b.fact("", text)
        for index, text in enumerate([t for t in recheck if t]):
            self.b.fact("recheck" if index == 0 else "", text)
        if ready:
            return
        reasons = [f"data-check {data_word}" if "data" in unclean else "",
                   f"doc-review {doc_word}" if "doc" in unclean else ""]
        if forced:
            said = (f"You gave --force. Readiness has not cleared "
                    f"{self.survey.name}, and the run goes on.")
            self.b.flag(said)
            names = [name for which, name in (("data", "data-check"),
                                              ("doc", "doc-review"))
                     if which in unclean]
            self.forced = ("You gave --force. "
                           + (" and ".join(names) + (" was" if len(names) == 1
                                                     else " were")
                              + " not clean." if names else
                              "Readiness had not cleared the survey."))
            return
        steps = list(getattr(result, "next_steps", []) or [])
        self.stops.append(f"Readiness has not cleared {self.survey.name}.")
        try:
            self.progress.record_stop(
                [f"Readiness has not cleared {self.survey.name}.",
                 *[r for r in reasons if r], *others, *steps])
        except Exception:  # noqa: BLE001
            pass
        items = [(step_area(step), step) for step in steps] or [
            ("readiness", "Run harmonization-readiness first.")]
        self.finish_verdict(False, "harmonization-prep", items,
                            next_command=("harmonization-readiness "
                                          + b.survey_argument(self.survey)),
                            lines=["Nothing ran."], more=["or pass --force"])

    def finish_verdict(self, ready: bool, target: str,
                       items: list[tuple[str, str]], *,
                       next_command: str = "", details: str = "",
                       lines: Iterable[str] = (),
                       more: Iterable[str] = ()) -> list[str]:
        """The verdict, its items, next and details. The plain lines go
        into the prep log when the log is open."""
        self.stop_live()
        self._flush()
        plain = self.b.verdict(ready, target, items,
                               next_command=next_command, details=details,
                               lines=lines, more=more)
        if self.log is not None:
            self.log.record("closing", lines=plain, ready=bool(ready))
        self._lines = []
        self._block = ""
        return plain

    # -- the profile ---------------------------------------------------

    def profile_question(self, datasets: int) -> tuple[bool, str]:
        where = ("the dataset" if datasets == 1
                 else f"the {datasets:,} datasets")
        self.open("PROFILE", self.count(datasets, "dataset") + " to profile")
        self.question("Build the variable profile workbook?",
                      [f"It is free. It reads {where} on this machine."])
        return self.typed_yes(PROFILE_PROMPT, back=True)

    def profile_start(self, datasets: int) -> "ProfileEcho":
        """The live line of the profile. Returns the stream for the lines
        of the profile build: it moves the live line to each dataset and
        keeps the other lines off the screen."""
        now = {"index": 0, "name": ""}
        if self._block != "PROFILE":
            self.open("PROFILE", self.count(datasets, "dataset")
                      + " to profile")

        def task(live) -> list[str | None]:
            if not now["index"]:
                return ["profiling " + self.count(datasets, "dataset"),
                        live.clock()]
            return [f"profiling dataset {now['index']} of {datasets}",
                    now["name"], live.clock()]

        live = self.start_live(task)
        return ProfileEcho(now, live)

    def profile_end(self, result: dict | None, seconds: float,
                    reason: str = "") -> None:
        b = _blocks()
        if self._block != "PROFILE":
            self.open("PROFILE", "the variable profile workbook")
        if result and result.get("status") == "built":
            datasets = len(result.get("datasets") or [])
            self.state(b.OK)
            self.fact("datasets", f"{datasets:,}")
            if result.get("workbook"):
                self.fact("workbook", Path(str(result["workbook"])).name)
            self.fact("time", took(seconds))
            self.summary.append("profile workbook: "
                                + self.count(datasets, "dataset"))
            return
        self.state(b.REVIEW)
        self.flag("The profile workbook was not built.")
        if reason:
            self.dim(reason)
        self.dim("The earlier workbook, if any, stays as it is.")
        self.fact("time", took(seconds))

    # -- the label list ------------------------------------------------

    def gate_passed(self, datasets: int) -> None:
        self.open("LABELS", self.b.state_text(_blocks().OK))
        self.fact("datasets", f"{datasets:,}")
        self.fact("no label", "0")

    def gate_unreadable(self, name: str, error: str) -> None:
        if self._block != "LABELS":
            self.open("LABELS")
        self.flag(f"The labels of {name} cannot be read ({error}).")

    def gate_error(self, error: str) -> None:
        self.open("LABELS", self.b.state_text(_blocks().REVIEW))
        self.flag(f"The label list cannot run: {error}.")

    def label_preview(self, names: list[tuple[str, str]], total: int,
                      summary: str = "") -> None:
        """The variables with no variable label, one a line with its
        dataset, at most 15, then "and N more". Owner, 2026-10-02: "I
        completely agree with having a preview of the variables needing
        the label... thats a good idea"."""
        self.stop_live()
        shown = names[:PREVIEW_LIMIT]
        if not shown:
            return
        self.b.blank()
        self.b.table(["variable", "dataset"], [[n, d] for n, d in shown])
        left = max(total - len(shown), 0)
        if left:
            self.b.dim(f"and {left:,} more"
                       + (f" ({summary})" if summary else ""))

    def label_question(self, total: int, values: int = 0
                       ) -> tuple[bool, str]:  # noqa: ARG002
        """The label question: one line that says it is billable, then the
        prompt. Owner, 2026-10-02: "Yes label fill should say this is
        billable. Thats it no need to detail.".

        ``values`` is the number of observed values that the earlier
        proposer sends for each variable (Way B). That path keeps its one
        dim line, because the disclosure of the observed values stays
        (BRAINSTORM section 2, "These items stay"). The label fill sends
        no observed value, so its question has no such line."""
        self.b.blank()
        self.b.line("Add the labels from the documents? It is billable, and "
                    "back cannot undo it.", "y")
        if values:
            self.b.dim(f"It sends each name, its label and up to {values:,} "
                       "observed values.")
        self.b._last_question = PROPOSALS_QUESTION
        return self.typed_yes(LABELS_PROMPT)

    # -- the label check -----------------------------------------------

    def label_check(self, totals: dict, entries: list[dict],
                    seconds: float, summary_path: Path | str,
                    gaps: list[tuple[str, str]] | None = None) -> None:
        """The LABELS block: the counts of the label check and the preview
        of the variables with no variable label."""
        b = _blocks()
        variables = int(totals.get("variables") or 0)
        complete = int(totals.get("complete") or 0)
        open_ = int(totals.get("unresolved") or 0)
        failed = int(totals.get("failed") or 0)
        gaps = list(gaps or [])
        if gaps:
            head = self.b.mark_text(
                "flag", f"{self.count(len(gaps), 'variable')} "
                        f"{'has' if len(gaps) == 1 else 'have'} no variable "
                        "label")
        elif open_ or failed:
            head = self.b.state_text(b.REVIEW)
        else:
            head = self.b.state_text(b.OK)
        self.open("LABELS", head)
        self.fact("variables", f"{variables:,}")
        self.fact("complete", f"{complete:,}")
        if open_:
            self.fact("not complete", f"{open_:,}")
        if failed:
            self.fact("check failed", self.count(failed, "dataset"))
        self.fact("time", took(seconds))
        rows = []
        for entry in entries:
            if entry.get("error"):
                rows.append(f"{entry['dataset']}: the label check failed")
                continue
            rows.append(f"{entry['dataset']}: {entry.get('no_label', 0)} no "
                        f"label, {entry.get('no_value_labels', 0)} no value "
                        f"labels, {entry.get('text_codes', 0)} stored as text")
        self.detail(rows)
        self.label_preview(gaps, len(gaps),
                           Path(str(summary_path)).name)
        if open_:
            self.items.append((
                "labels",
                f"{self.count(open_, 'variable')} "
                f"{'is' if open_ == 1 else 'are'} not complete in the "
                f"profile workbook. {Path(str(summary_path)).name} lists "
                "them."))

    # -- the label proposals -------------------------------------------

    def proposals_box(self, gaps: int, values: int,
                      limit: int | None) -> tuple[bool, str]:  # noqa: ARG002
        """The label question of the label proposals (billable).
        ``values`` is 0 for the label fill, which sends no observed
        value."""
        if self._block != "LABELS":
            self.open("LABELS")
        return self.label_question(gaps, values)

    def proposals_start(self, datasets: int, adapter: Any) -> dict:
        """The live line of the label proposals. Returns the holder that
        ``proposing`` fills."""
        now = {"index": 0, "name": ""}

        def task(live) -> list[str]:
            used = _calls_of(adapter)
            return [f"dataset {max(now['index'], 1)} of {datasets}",
                    now["name"],
                    f"call {max(used, 1)}" if used is not None else None,
                    live.clock()]

        self.start_live(task)
        return now

    def proposals_end(self, sure: int, unsure: int, failed: int,
                      datasets: int, seconds: float, calls: int | None,
                      reasons: list[str], unreadable: int) -> None:
        b = _blocks()
        self.stop_live()
        self.b.blank()
        self.state(b.REVIEW if (unsure or failed or unreadable) else b.OK)
        self.fact("proposed", f"{sure + unsure:,}")
        if unsure:
            self.fact("unsure", f"{unsure:,}", "y")
        if failed:
            self.fact("failed", f"{failed} of "
                      + self.count(datasets, "dataset"))
            for reason in reasons[:1]:
                self.dim("The error: " + reason)
        if unreadable:
            self.fact("no document", self.count(unreadable, "dataset"))
        if calls is not None:
            self.fact("model calls", f"{calls:,}")
        self.fact("time", took(seconds))

    def fill_start(self) -> "LabelFillProgress":
        """The live line of the label fill. Returns its display, which the
        fill reports to.

        CHANGED (2026-10-09, labels progress): the line names the batch,
        the request and the step (LabelFillProgress). Before, it said
        only "waiting for the model" and the time. Owner, 2026-10-09:
        "maybe it should provide update on wahts happening like whats in
        the section agents..."."""
        return LabelFillProgress(self).start()

    def fill_end(self, proposed: int, asked: int, conflicts: int,
                 unresolved: int, seconds: float, failed_text: str = ""
                 ) -> None:
        """The result of the label fill: proposed, conflicts, open."""
        b = _blocks()
        self.stop_live()
        self.b.blank()
        self.state(b.REVIEW if (conflicts or unresolved or failed_text
                                or proposed) else b.OK)
        self.fact("proposed", f"{proposed:,} of {asked:,}")
        if conflicts:
            self.fact("conflicts", f"{conflicts:,}")
        if unresolved:
            self.fact("open", f"{unresolved:,}")
        if failed_text:
            self.fact("batches", failed_text.lstrip("; "))
        self.fact("time", took(seconds))

    # -- the review queue ----------------------------------------------

    def review_items(self, items: list[dict], issues: list[list[str]]
                     ) -> None:
        """One line for each item of the review queue (option A5), then
        one line for each conflict or open variable."""
        self.stop_live()
        rows = []
        for item in items:
            subject = str(item.get("source_variable") or "")
            if item.get("kind") == "category":
                subject += f" = {item.get('raw_value')}"
            page = (f"p.{item['page']}" if item.get("page") is not None
                    else "")
            rows.append([str(item.get("number")),
                         str(item.get("source_dataset") or ""), subject,
                         str(item.get("candidate_text") or ""), page,
                         "exact" if item.get("bulk_exact") else "to review"])
        if rows:
            self.b.blank()
            self.b.table(["#", "dataset", "variable", "label", "page",
                          "check"], rows)
        # A conflict is one line. An open variable is counted in the
        # result above and named in the prep log, so it adds no line.
        for issue in issues:
            dataset, variable, kind = issue[0], issue[1], issue[2]
            if kind == "conflict":
                self.b.line(f"{dataset} / {variable}: the proposals "
                            "disagree. It stays open.")

    def review_ask(self, prompt: str) -> str:
        """One prompt of the review queue, in the one prompt form (option
        C2). The answer "back" raises blocks.Back, which the queue
        handles. The words of each answer stay the words of the queue.

        CHANGED (2026-10-09, approve all): the first question of the queue
        shows as the queue writes it ("Type all to accept all 66, exact to
        accept the 12 exact ones, or Enter to review each label:"). The
        rewrite of the earlier exact question is gone with that question. A
        prompt wider than the block breaks before its last ", or": the
        first part is a yellow line, and the rest is the prompt."""
        said = " ".join(str(prompt).split())
        if said == "Type yes to write these label decisions:":
            self.b.question("Write these label decisions into the profile "
                            "workbook?", ["It is free and local. It fills "
                                          "blank cells only."])
            said = WRITE_PROMPT
        lead, said = self._split_prompt(said)
        if lead:
            for part in lead:
                self.b.line(part, "y")
            self.b._last_question = " ".join(lead)
        answer = self.b.prompt(said)
        if answer is None:
            raise EOFError
        return answer

    def _split_prompt(self, said: str) -> tuple[list[str], str]:
        """(the lines before the prompt, the prompt) of a prompt that is
        wider than the block, with room for a short answer. Added
        (2026-10-09, approve all)."""
        room = max(self.b.width() - 8, 20)
        if len(said) <= room:
            return [], said
        head, sep, tail = said.rpartition(", or ")
        if sep and len(head) < room and len("or " + tail) <= room:
            return [head + ","], "or " + tail
        import textwrap  # noqa: PLC0415

        parts = textwrap.wrap(said, room, break_long_words=False,
                              break_on_hyphens=False) or [said]
        return parts[:-1], parts[-1]

    # -- the chosen labels (the earlier proposer) ------------------------

    def label_groups(self, groups: list[dict],
                     choose: Callable[[str, set[int]], tuple[str, set[int]]]
                     ) -> list[tuple[dict, set[int]]] | None:
        """Show each dataset group and read the numbers. None at the end
        of input."""
        picked: list[tuple[dict, set[int]]] = []
        for group in groups:
            items = group["items"]
            self.b.blank()
            self.b.line(f"{group['dataset']}: "
                        + self.count(len(items), "proposed label"))
            self.b.table(["#", "variable", "label", "check"],
                         [[str(item["n"]), str(item.get("variable") or ""),
                           str(item.get("label") or ""),
                           "unsure" if item.get("word") == "unsure" else ""]
                          for item in items])
            valid = {item["n"] for item in items}
            while True:
                answer = self.ask(CHOICE_PROMPT)
                if answer is None:
                    return None
                meaning, numbers = choose(answer, valid)
                if meaning != "invalid":
                    break
                self.flag(f"The answer is all, numbers from {min(valid)} to "
                          f"{max(valid)} like 1-3,7, or Enter. Type it "
                          "again.")
            picked.append((group, numbers))
        return picked

    def write_question(self, chosen: int) -> tuple[bool, str]:
        self.question(f"Write the {self.count(chosen, 'chosen label')} "
                      "into the profile workbook?",
                      ["It is free and local. It fills blank cells only, "
                       "and the raw datasets stay as they are."])
        return self.typed_yes(WRITE_PROMPT)

    def labels_written(self, written: int, held_back: list[str]) -> None:
        self.done(self.count(written, "label") + " written into the "
                  "profile workbook")
        for held in held_back:
            self.flag(f"The label file holds back one label: {held}")

    # -- the dataset classification ------------------------------------

    def classification_notice(self, datasets: int, profiled: bool) -> None:
        """Explain the required step without offering to skip assembly."""
        reads = ("It reads names, labels, value labels and row counts "
                 "only." if profiled else
                 "It reads file names, row counts, variable names and "
                 "labels only.")
        self.open("DATASETS", "Now running data classification")
        self.line(self.count(datasets, "dataset")
                  + " to describe and choose the master.")
        self.dim("Required for assembly. Model calls are billable.")
        self.dim(reads)
        self.dim("It makes 1 model call, or 6 at most with retries. "
                 "An unchanged saved answer is reused for free.")

    def classification_start(self, adapter: Any) -> None:
        def task(live) -> list[str]:
            used = _calls_of(adapter)
            return ["classifying datasets", self.cs.WAITING,
                    f"call {max(used, 1)}" if used is not None else None,
                    live.clock()]

        self.start_live(task)

    def classification_end(self, result: dict, seconds: float,
                           calls: int | None) -> None:
        """The result, the table, the master reason and the reason of a
        dataset that GLD does not need.

        CHANGED (2026-10-02, screens build, options A3 and A4): the other
        notes and the words outside the GLD vocabulary go to the report
        (dataset-classification.md) and the prep log only. The person has
        no action to take on them."""
        b = _blocks()
        rows = result.get("rows") or []
        self.stop_live()
        if result.get("status") != "classified":
            return
        if self._block != "DATASETS":
            self.open("DATASETS")
        self.b.blank()
        self.state(b.REVIEW if result.get("no_relevant_dataset") else b.OK)
        self.fact("classified", f"{len(rows):,}")
        outside = [row for row in rows if row.get("position") == "X"]
        if outside:
            self.fact("not needed", f"{len(outside):,}")
        if result.get("cache_hits"):
            self.fact("model calls", "0, the saved answer")
        elif calls is not None:
            self.fact("model calls", f"{calls:,}")
        self.fact("time", took(seconds))
        table = [[str(row.get("dataset")),
                  str(row.get("classification") or ""),
                  ROLE_WORDS.get(str(row.get("position")),
                                 str(row.get("position") or ""))]
                 for row in rows]
        if table:
            self.b.blank()
            self.b.table(["dataset", "holds", "role"], table)
        master = result.get("master")
        if master and result.get("master_rule"):
            self.b.blank()
            self.b.line(f"{master}: {result['master_rule']}")
        for gone in result.get("not_relevant") or []:
            reason = " ".join(str(gone.get("reason") or "").split()).rstrip(".")
            self.b.line(f"{gone.get('dataset')}: GLD does not need it"
                        + (f": {reason}." if reason else "."))
        self.detail([f"[{number}] {note}" for number, note in
                     enumerate(result.get("notes") or [], 1) if note])
        if master:
            self.summary.append(f"master {master}")
        elif result.get("no_relevant_dataset"):
            self.flag("No dataset holds GLD data, so the run has no master.")
            self.items.append(("datasets", "No dataset holds GLD data, so "
                               "the run has no master."))

    # -- the key search ------------------------------------------------

    def keys_notice(self, datasets: int, joins: int, not_needed: int,
                    caps: Any) -> None:
        worst = ((caps.REQUESTS_PER_DATASET + caps.MAX_TOOL_ROUNDS_PER_TURN)
                 * datasets + caps.MAX_TOOL_ROUNDS_PER_TURN * joins)
        calls, aim = _cap_sentences(
            worst, caps.REQUESTS_PER_DATASET * datasets,
            int(caps.SECONDS_PER_DATASET) * datasets, self)
        self.open("KEYS", "Now finding dataset IDs and joins")
        self.line(self.count(datasets, "dataset")
                  + (" needs" if datasets == 1 else " need") + " a unique ID.")
        # The aim of the session stays: the owner did not remove it
        # (BRAINSTORM section 9, question 3, is open).
        after = aim + ([f"The key search skips "
                        f"{self.count(not_needed, 'dataset')} that GLD does "
                        "not need."] if not_needed else [])
        self.dim("Required for assembly. Model calls are billable.")
        for line in ["The model proposes keys, and the code measures each key.",
                     "It sends column names, labels and counts. No data value "
                     "is sent.", *calls, *after]:
            self.dim(line)


def sign_in_block(b: Any, settle: Callable[..., tuple[str, str]],
                  flag: str | None,
                  open_block: Callable[[str, str], None] | None = None
                  ) -> tuple[str, str]:
    """The SIGN-IN block of readiness and prep around
    gateway_sign_in.settle.

    With no question (a flag, the answer of the parent launch, or no
    person at the keyboard), the block is "SIGN-IN  Desktop" and the
    reason in one dim line. With the question, the block holds the
    warning, the question and the prompt, then the method."""
    opened = {"done": False}
    said: list[str] = []

    def opening(text: str) -> None:
        if open_block is not None:
            open_block("SIGN-IN", text)
        else:
            b.label("SIGN-IN", text)
        opened["done"] = True

    def say(text: str) -> None:
        if text:
            said.append(str(text))
        if opened["done"] and text:
            b.dim(text)

    def ask(prompt: str) -> str:
        if not opened["done"]:
            opening("App or Desktop")
            for text in said:
                b.dim(text)
        answer = b.prompt(prompt.strip(), back=False,
                          why_not="it is the first question")
        if answer is None:
            raise EOFError
        return answer

    method, stop = settle(flag, ask=ask, say=say)
    names = {"app": "App", "desktop": "Desktop"}
    if not opened["done"]:
        opening(names.get(method, method or "not set"))
        for text in said:
            b.dim(text)
    elif method and not stop:
        b.done(names.get(method, method))
    if stop:
        b.fail(stop)
    return method, stop


def step_area(step: str) -> str:
    """The area of one next step of the readiness rule: data, documents
    or readiness."""
    try:
        import readiness_rule as rule  # noqa: PLC0415
    except Exception:  # noqa: BLE001 - the plain area
        return "readiness"
    data = set(rule.STEP_BY_STOP.values()) | {
        rule.STEP_NO_DTA, rule.STEP_DATA_WAIVERS, rule.STEP_RERUN_DATA}
    docs = {rule.STEP_BLOCKED, rule.STEP_REVIEW, rule.STEP_FILE,
            rule.STEP_RERUN_DOC, rule.STEP_REPAIR_STORE}
    if step in data:
        return "data"
    if step in docs:
        return "documents"
    return "readiness"


# CHANGED (2026-10-09, labels progress): the step of the live line while a
# request is in flight, as in the section agents (run_common.WAITING_GATEWAY).
WAITING_GATEWAY = "waiting for the gateway"


class LabelFillProgress:
    """The live line of the label fill, as the live line of the section
    agents.

    Added (2026-10-09, labels progress). Owner, 2026-10-09: "maybe it
    should provide update on wahts happening like whats in the section
    agents...". Before, the line said only "waiting for the model".

    The fill (questionnaire_label_session.run_questionnaire_label_proposals)
    calls the methods. The live line says "batch 2 of 4 · request 3 ·
    reading pages 12-15 of q.pdf (0:42)": the batch, the request in flight
    or the last request, and the step with its seconds. The steps are those
    of the section sessions: the start steps ("signing in", "preparing the
    request"), "waiting for the gateway" and the tool steps. A styled
    terminal redraws the line in place each second. After each batch one
    mark line stays, and the fill ends with one line. A sign-in that takes
    more than 20 seconds prints the sign-in hint once.

    The plain form (a pipe, a log) draws no live line. It prints one step
    line for each change, with the clock time in front. The lines hold
    names, page numbers, counts and error types only.

    ``clock`` (time.monotonic) and ``stamp`` (the clock time "12:01:10")
    are for the tests.
    """

    def __init__(self, view: "PilotView", *,
                 clock: Callable[[], float] | None = None,
                 stamp: Callable[[], str] | None = None) -> None:
        import threading  # noqa: PLC0415

        self.view = view
        self._clock = clock or time.monotonic
        self._stamp = stamp or (lambda: datetime.now().strftime("%H:%M:%S"))
        self._lock = threading.RLock()
        self.started = self._clock()
        self.number = 0
        self.total = 0
        self.batch_since = self.started
        self.request = 0
        self.replies = 0
        self.action = ""
        self.waiting = False
        # The start of the step on the line, of the action and of the
        # request in flight.
        self.since = self.action_since = self.wait_since = self.started
        self.live: Any = None
        self._printed: tuple | None = None

    # -- the line ------------------------------------------------------

    def _words(self) -> str:
        return WAITING_GATEWAY if self.waiting else self.action

    def parts(self, clock: bool = True) -> list[str]:
        """The parts of the line. The plain line (``clock`` False) has no
        seconds."""
        held = []
        if self.number:
            held.append(f"batch {self.number:,} of {self.total:,}")
        if self.request:
            held.append(f"request {self.request:,}")
        words = self._words()
        if clock:
            seconds = self.view.progress.task_clock(self._clock() - self.since)
            held.append(f"{words} ({seconds})" if words else seconds)
        elif words:
            held.append(words)
        return held

    def text_parts(self, live: Any = None) -> list[str]:  # noqa: ARG002
        """The parts of the styled line, cut to the window: the step gets
        shorter first, as on the live line of the section agents."""
        parts = self.parts()
        if not parts:
            return parts
        room = self.view.screen.columns() - 6
        over = len(" · ".join(parts)) - room
        if over > 0:
            last = parts[-1]
            parts[-1] = last[:max(len(last) - over - 3, 0)] + "..."
        return parts

    def start(self) -> "LabelFillProgress":
        self.live = self.view.start_live(self.text_parts)
        return self

    def _changed(self) -> None:
        if self.view.styled:
            live = self.live
            if live is not None:
                try:
                    live.redraw()
                except Exception:  # noqa: BLE001 - a live line never stops a fill
                    pass
            return
        key = (self.number, self.request, self._words())
        # A batch prints its first line with its first step.
        if key != self._printed and self._words():
            self._printed = key
            self._plain(", ".join(self.parts(clock=False)))

    def _plain(self, text: str) -> None:
        """One line of the plain form, at the column of the block, with
        the clock time in front when the screen does not add it."""
        b = self.view.b
        if self.view.screen.stamp:
            b.emit(" " * _blocks().LABEL + text)
        else:
            b.emit(f"{self._stamp()} ".ljust(_blocks().LABEL) + text)

    def _line(self, text: str, kind: str = "") -> None:
        """A line that stays: above the live line on a styled terminal."""
        b = self.view.b
        if self.view.styled:
            if kind:
                b.mark(kind, text)
            else:
                b.line(text)
            return
        self._plain(b.mark_text(kind, text) if kind else text)

    # -- the tell of the section sessions ------------------------------

    def tell(self, *, action: str | None = None, tokens: int | None = None,
             cached: int | None = None, waiting: int | None = None,
             phase: str | None = None, notice: str | None = None) -> None:
        """The fields of run_common's live line: the action of a tool, the
        tokens of one reply, the request in flight (``waiting`` n, then
        0), a start step (``phase``) and a plain notice line."""
        del cached  # the line counts requests, not tokens
        with self._lock:
            now = self._clock()
            if tokens is not None:
                self.replies += 1
                self.request = max(self.request, self.replies)
            words = " ".join(str(phase or action or "").split())
            if words and words != self.action:
                self.action = words
                self.action_since = now
            ended = False
            if waiting is not None:
                if int(waiting) > 0:
                    self.request = int(waiting)
                    self.waiting = True
                    self.wait_since = now
                elif self.waiting:
                    # The step before the request shows again, with its
                    # seconds from now. The plain form prints no line for
                    # it: the next step follows at once.
                    self.waiting = False
                    self.action_since = now
                    ended = True
            self.since = self.wait_since if self.waiting else self.action_since
            if notice:
                self._line(" ".join(str(notice).split()))
            if ended and not self.view.styled:
                self._printed = (self.number, self.request, self._words())
                return
            self._changed()

    # -- the batches ---------------------------------------------------

    def fill_planned(self, variables: int, batches: int, size: int) -> None:
        with self._lock:
            self.total = int(batches)
            if not batches:
                self._line("No variable needs a label from the documents.")
                return
            count = self.view.count
            need = "needs a label" if variables == 1 else "need labels"
            self._line(f"{count(variables, 'variable')} {need}: "
                       f"{count(batches, 'batch', 'batches')} of up to "
                       f"{int(size):,}.")

    def batch_started(self, number: int, total: int) -> None:
        with self._lock:
            self.number, self.total = int(number), int(total)
            self.batch_since = self.since = self.action_since = self._clock()
            self.request = self.replies = 0
            self.action = ""
            self.waiting = False
            self._changed()

    def _took(self, since: float) -> str:
        return self.view.progress.task_clock(self._clock() - since)

    def batch_ended(self, number: int, total: int, proposed: int,
                    not_found: int, conflicts: int = 0) -> None:
        with self._lock:
            text = (f"batch {number:,} of {total:,}: "
                    f"{self.view.count(proposed, 'label')} proposed, "
                    f"{not_found:,} not found")
            if conflicts:
                text += f", {self.view.count(conflicts, 'conflict')}"
            self._line(f"{text} ({self._took(self.batch_since)})", "done")

    def batch_failed(self, number: int, total: int, reason: str) -> None:
        with self._lock:
            self._line(f"batch {number:,} of {total:,} stopped: {reason} "
                       f"({self._took(self.batch_since)})", "flag")

    def batch_not_run(self, number: int, total: int) -> None:
        with self._lock:
            self._line(f"batch {number:,} of {total:,} did not run: the "
                       "batches before it stopped.", "flag")

    def fill_ended(self, proposed: int, not_found: int, stopped: int,
                   conflicts: int, batches: int, requests: int) -> None:
        with self._lock:
            self.stop()
            count = self.view.count
            text = f"Labels done: {proposed:,} proposed, {not_found:,} not found"
            if conflicts:
                text += f", {count(conflicts, 'conflict')}"
            if stopped:
                text += f", {stopped:,} in stopped batches"
            text += (f", {count(batches, 'batch', 'batches')}, "
                     f"{count(requests, 'request')} ({self._took(self.started)})")
            self._line(text, "flag" if stopped else "done")

    def stop(self) -> None:
        live, self.live = self.live, None
        if live is not None and self.view.live is live:
            self.view.stop_live()


class ProfileEcho:
    """The stream of the profile build. The build prints one line per
    dataset ("Profiling 1/2: name"); the line moves the live line to that
    dataset. The other lines of the build stay off the screen."""

    _DATASET = re.compile(r"Profiling (\d+)/(\d+): (.+)$")

    def __init__(self, holder: dict, live: Any) -> None:
        self.holder = holder
        self.live = live
        self._part = ""

    def write(self, text: str) -> int:
        self._part += str(text)
        while "\n" in self._part:
            line, self._part = self._part.split("\n", 1)
            matched = self._DATASET.search(line.strip())
            if matched:
                self.holder["index"] = int(matched.group(1))
                self.holder["name"] = Path(matched.group(3).strip()).stem
                try:
                    self.live.redraw()
                except Exception:  # noqa: BLE001 - a live line never stops a build
                    pass
        return len(str(text))

    def flush(self) -> None:
        return None

    def isatty(self) -> bool:
        return False


def _cap_sentences(worst: int, aim: int, seconds: int, view: "PilotView"
                   ) -> tuple[list[str], list[str]]:
    """(the box line of the caps, the dim lines under the box).

    The box line is "It makes at most 92 model calls. It aims to stop at
    20 or 240 s." A box line is 64 columns at most, so a longer one keeps
    the first sentence in the box and puts the second one under the box."""
    first = f"It makes at most {view.count(worst, 'model call')}."
    second = f"It aims to stop at {aim:,} model calls or {seconds:,} s."
    both = f"{first} It aims to stop at {aim:,} or {seconds:,} s."
    if len(both) <= 64:
        return [both], []
    return [first], [second]


def _calls_of(adapter: Any) -> int | None:
    """The model calls an adapter made so far, from its call budget, or
    None when the adapter keeps no count."""
    budget = getattr(adapter, "budget", None)
    used = getattr(budget, "used", None)
    return int(used) if isinstance(used, int) else None


# ---------------------------------------------------------------------------
# the key search, the duplicates and Stata: the ui of assembly.run
# ---------------------------------------------------------------------------


_STEP = re.compile(r"^\s*(\d+)\. (merge|append) (.+?) on (.+) \(([^()]*)\)"
                   r"(?:, keep (.+))?$")
_KEEP_HEAD = re.compile(r"^\s*Step (\d+)\. (merge|append) (.+?) on (.+) "
                        r"\(([^()]*)\)\s*$")
_MERGE_LINE = re.compile(r"^\s*_merge == ([123]):\s*(\S*)\s")
_NOT_ONE_OF = re.compile(r"^\s*(?:An empty answer is|'(.*)' is) not one of "
                         r"(.+?)\.(?: Type it again\.)?\s*$")
_NO_JOIN = re.compile(r"^(\S+) has no join to the master: ")
_COUNTED_AGAIN = re.compile(r"The final run counted step\(s\) ([\d, ]+) ")


class KeyMeter:
    """The model calls and the tokens of one model session, from the
    value-free records of its runner. It reads the tool names and the
    numbers only."""

    def __init__(self) -> None:
        self.calls = 0
        self.tokens = 0
        self.measured = 0

    def observe(self, record: Any) -> None:
        try:
            self.calls += 1
            for key in ("input_tokens", "output_tokens"):
                number = record.get(key) if isinstance(record, dict) else None
                if isinstance(number, int):
                    self.tokens += number
            tools = record.get("tool_calls") if isinstance(record, dict) \
                else None
            self.measured += sum(1 for tool in tools or []
                                 if tool == "measure_key")
        except Exception:  # noqa: BLE001 - a count never stops a session
            pass

    def attach(self, runner: Any) -> bool:
        setter = getattr(runner, "set_observer", None)
        if setter is None:
            return False
        try:
            return bool(setter(self.observe))
        except Exception:  # noqa: BLE001 - the counts are left out then
            return False


class AssemblyView:
    """The ``ui`` of assembly.run, with its ``say``, ``ask`` and
    ``confirm`` callbacks.

    assembly.run prints through a ``ui`` object. This object prints the
    KEYS and ASSEMBLY blocks: the key, one column a line, the joins, the
    duplicate box and its result, the Stata progress notices, the _merge
    counts of each merge and the keep rule, and the saved dataset. It
    reads the uniqueness findings that assembly.run writes before the
    duplicate step (unique-id-findings.json), the joins that the key
    session accepted, and the model calls of the runner.
    """

    def __init__(self, view: PilotView, module: Any, prep_dir: Path, *,
                 session: Any = None, runner: Any = None,
                 datasets: int = 0) -> None:
        self.v = view
        self.module = module
        self.prep_dir = Path(prep_dir)
        self.session = session
        self.meter = KeyMeter()
        self.metered = self.meter.attach(runner)
        self.runner = runner
        self.datasets = datasets
        self.started = time.monotonic()
        self.keys_said = False
        self.findings: list[dict] = []
        self.joins: list[tuple[str, str]] = []
        self.flags: list[str] = []
        self.duplicates_ran = False
        self.duplicates_started = 0.0
        self.duplicate_meter: KeyMeter | None = None
        self.stata_kind = ""
        self.stata_started = 0.0
        self.buffer: list[str] = []
        self.kept_duplicates: list[str] = []
        self.assembly_open = False
        self.merge_steps = 0

    # -- the counts ----------------------------------------------------

    def calls(self) -> int | None:
        if self.metered:
            return self.meter.calls
        counter = getattr(self.runner, "request_count", None)
        if counter is None:
            return None
        try:
            return int(counter())
        except Exception:  # noqa: BLE001 - the number is left out
            return None

    def cost_facts(self, since: float) -> None:
        calls = self.calls()
        if calls is not None:
            self.v.fact("model calls", f"{calls:,}")
        if self.meter.tokens:
            self.v.fact("tokens", f"{self.meter.tokens:,}")
        self.v.fact("time", took(time.monotonic() - since))

    # -- the live line of the key search -------------------------------

    def start_keys(self) -> None:
        v = self.v
        count = max(self.datasets, 1)

        def task(live) -> list[str | None]:
            session = self.session
            index = None
            measured = self.meter.measured
            if session is not None:
                focus = getattr(session, "focus", None)
                names = list(getattr(session, "datasets", []) or [])
                if focus in names:
                    index = names.index(focus) + 1
                held = getattr(session, "measurement_count", None)
                if isinstance(held, int):
                    measured = held
            calls = self.calls()
            return ["finding IDs and joins",
                    f"dataset {index} of {count}" if index else None,
                    v.count(measured, "key") + " measured",
                    f"call {calls}" if calls else None,
                    live.clock()]

        v.start_live(task)

    # -- the ui of the readiness family --------------------------------

    def step(self, title: str) -> None:
        if title == "duplicates":
            self.after_keys()
        elif title == "assembly":
            self.after_joins()

    def styled(self, text: Any, style: str = "", wrap: bool = True) -> None:  # noqa: ARG002
        said = " ".join(str(text or "").split())
        if "yellow" in str(style) and said:
            self.flags.append(said)

    def flat_table(self, columns: list[str], rows: list[list[Any]],
                   justify: Any = None) -> None:  # noqa: ARG002
        module = self.module
        if columns == list(module.JOIN_COLUMNS):
            self.joins = [(_cell(row[0]), _cell(row[1])) for row in rows]
        elif columns == list(module.COLUMNS):
            self.stata_counted(rows)
        elif columns == list(module.duplicate_agent.COLUMNS):
            self.duplicates_done(rows)

    def footnotes(self, title: str, notes: list[str]) -> None:  # noqa: ARG002
        return None

    def __getattr__(self, name: str):
        # Any other printer of the readiness family prints nothing here.
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *args, **kwargs: None

    # -- the key search ------------------------------------------------

    def read_findings(self) -> list[dict]:
        path = self.prep_dir / "unique-id-findings.json"
        try:
            held = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        datasets = held.get("datasets") if isinstance(held, dict) else None
        return [item for item in datasets or [] if isinstance(item, dict)]

    def _key_facts(self, unique: int, dups: int) -> None:
        """The key, one column a line, when every dataset shares it; else
        a table of each dataset and its key."""
        v = self.v
        keys = {" ".join(item.get("candidate_key") or [])
                for item in self.findings}
        if len(keys) == 1 and "" not in keys and self.findings:
            columns = list(self.findings[0].get("candidate_key") or [])
            for index, column in enumerate(columns):
                v.fact("key" if index == 0 else "", column)
            v.fact("unique on", f"{unique} of {len(self.findings)} "
                   f"{'dataset' if len(self.findings) == 1 else 'datasets'}")
        else:
            v.fact("unique on", f"{unique} of {len(self.findings)} "
                   f"{'dataset' if len(self.findings) == 1 else 'datasets'}")
        v.fact("duplicates", f"{dups:,}")

    def after_keys(self) -> None:
        """The keys are measured: the duplicate step comes next. With
        duplicates, the key result prints now, so the person sees why the
        duplicate box asks."""
        b = _blocks()
        self.findings = self.read_findings()
        rows = sum(int(item.get("duplicate_rows_on_key") or 0)
                   for item in self.findings)
        if not rows:
            return
        v = self.v
        v.stop_live()
        v.b.blank()
        v.state(b.REVIEW)
        unique = sum(1 for item in self.findings
                     if str(item.get("verdict", "")).startswith("unique"))
        self._key_facts(unique, rows)
        self.cost_facts(self.started)
        v.b.blank()
        v.b.table(["dataset", "best key", "duplicates"],
                  [[str(item.get("dataset")),
                    " ".join(item.get("candidate_key") or []) or "(none)",
                    f"{int(item.get('duplicate_rows_on_key') or 0):,}"]
                   for item in self.findings], right={"duplicates"})
        self.keys_said = True

    def duplicates_box(self, targets: list[str], caps: Any
                       ) -> tuple[bool, str]:
        v = self.v
        count = len(targets)
        worst = (caps.REQUESTS_PER_DATASET
                 + caps.MAX_TOOL_ROUNDS_PER_TURN) * count
        calls, aim = _cap_sentences(
            worst, caps.REQUESTS_PER_DATASET * count,
            int(caps.SECONDS_PER_DATASET) * count, v)
        lines = ["The model proposes rules for the rows that share a key.",
                 "It reads names, labels, value shapes and counts only."]
        return v.billable(
            "resolve the duplicates of " + v.count(count, "dataset"),
            lines + calls, aim, back=True)

    def duplicates_declined(self, how: str) -> None:
        v = self.v
        v.declined(how, "The step made no model call. The ID table marks "
                        "the duplicates.")
        for item in self.findings:
            dups = int(item.get("duplicate_rows_on_key") or 0)
            if dups:
                said = (f"{item.get('dataset')} keeps {dups:,} "
                        f"{'row that shares' if dups == 1 else 'rows that share'}"
                        " its key.")
                self.kept_duplicates.append(said)
                v.flag(said)

    def duplicates_start(self, targets: list[str], runner: Any) -> None:
        v = self.v
        self.duplicates_ran = True
        self.duplicates_started = time.monotonic()
        meter = KeyMeter()
        self.duplicate_meter = meter if meter.attach(runner) else None

        def task(live) -> list[str | None]:
            calls = meter.calls if self.duplicate_meter else None
            return [and_words(targets) if len(targets) <= 2
                    else v.count(len(targets), "dataset"),
                    f"call {calls}" if calls else None, live.clock()]

        v.start_live(task)

    def duplicates_done(self, rows: list[list[Any]]) -> None:
        if not self.duplicates_ran:
            return
        b = _blocks()
        v = self.v
        left = 0
        rules: list[tuple[str, str]] = []
        kept: list[str] = []
        for row in rows:
            name = _cell(row[0])
            held = _number(_cell(row[4])) if len(row) > 4 else None
            left += held or 0
            if held:
                kept.append(f"{name} keeps {held:,} "
                            f"{'row that shares' if held == 1 else 'rows that share'}"
                            " its key.")
            words = rule_words(_cell(row[3])) if len(row) > 3 else ""
            if words:
                rules.append((name, words))
        v.stop_live()
        v.b.blank()
        v.state(b.REVIEW if left else b.OK)
        v.fact("duplicates left", f"{left:,}")
        for name, words in rules:
            v.fact("rule", f"{name}: {words}")
        meter = self.duplicate_meter
        if meter:
            v.fact("model calls", f"{meter.calls:,}")
        v.fact("time", took(time.monotonic() - self.duplicates_started))
        self.kept_duplicates.extend(kept)
        self.start_keys()

    def after_joins(self) -> None:
        """The joins are measured: the plan and Stata come next."""
        b = _blocks()
        v = self.v
        v.stop_live()
        if not self.findings:
            self.findings = self.read_findings()
        joined = dict(self.joins)
        joins = sum(1 for cell in joined.values()
                    if cell and cell != "NO JOIN")
        no_join = [name for name, cell in joined.items() if cell == "NO JOIN"]
        if not self.keys_said:
            unique = sum(1 for item in self.findings
                         if str(item.get("verdict", "")).startswith("unique"))
            dups = sum(int(item.get("duplicate_rows_on_key") or 0)
                       for item in self.findings)
            v.b.blank()
            v.state(b.OK if unique == len(self.findings) and not no_join
                    else b.REVIEW)
            self._key_facts(unique, dups)
            if joined:
                v.fact("joins", f"{joins:,}")
            self.cost_facts(self.started)
            keys = {" ".join(item.get("candidate_key") or [])
                    for item in self.findings}
            table = []
            for item in self.findings:
                name = str(item.get("dataset"))
                cell = joined.get(name) or _position_words(item)
                table.append([name, " ".join(item.get("candidate_key") or [])
                              or "(none)", _join_words(cell)])
            # One key for every dataset and each join on it: the key says
            # it all. Otherwise the table gives each dataset, its key and
            # its join.
            shared = (len(keys) == 1 and "" not in keys and not no_join
                      and all(row[2] in ("master", "")
                              or row[2].startswith(row[1] + " (")
                              for row in table))
            if not shared:
                v.b.blank()
                v.b.table(["dataset", "key", "join"], table)
        elif joined:
            v.fact("joins", f"{joins:,}")
            v.b.table(["dataset", "join"],
                      [[name, _join_words(cell)]
                       for name, cell in joined.items()])
        self.flag_lines()
        for name in no_join:
            v.flag(f"{name} has no join to the master")
            v.items.append(("keys", f"{name} has no join to the master. "
                            "unique-id-findings.md gives the reasons."))
        if no_join:
            v.dim("The measured reasons are in "
                  + v.path_text(Path(v.path_text(self.prep_dir))
                                / "unique-id-findings.md") + ".")

    def flag_lines(self) -> None:
        """The yellow lines of the key search, in short."""
        v = self.v
        shown: list[str] = []
        for text in self.flags:
            if _NO_JOIN.match(text):
                continue
            if text in shown or "duplicate step" in text:
                continue
            shown.append(text)
            if text.startswith("no dataset received a key finding"):
                v.flag("The key search found no key")
                v.items.append(("keys", "The key search found no key."))
            else:
                v.flag(text.rstrip("."))
        self.flags = []

    # -- Stata ---------------------------------------------------------

    def _open_assembly(self, steps: int) -> None:
        if self.assembly_open:
            return
        self.assembly_open = True
        self.merge_steps = steps
        self.v.open("ASSEMBLY", "Now running data assembly")
        self.v.line((self.v.count(steps, "merge") + " to count")
                    if steps else "one dataset")

    def confirm(self, lines: list[str]) -> bool:
        """Show the required Stata run and start it. Keep-rule choices
        still pass through ask; this callback does not choose any rows."""
        v = self.v
        v.stop_live()
        head = str(lines[0]) if lines else ""
        steps = [match.groups() for match in
                 (_STEP.match(str(line)) for line in lines) if match]
        flags = [str(line).strip()[2:] for line in lines
                 if str(line).startswith("    - ")]
        final = head.startswith("RUN the final")
        again = "again" in head
        marker = str(getattr(self.module, "ONE_DATASET", "") or "")
        alone = next((str(line).strip() for line in lines
                      if marker and marker in str(line)), "")
        merges = sum(1 for step in steps if step[1] == "merge")
        self._open_assembly(merges)
        limit = f"Stata stops after {STATA_MINUTES} minutes at most."
        kept = ""
        if final:
            notice = "Saving the assembled dataset with Stata."
            facts = ["It is free and local.",
                     "It replaces " + v.path_text(self.durable_save()) + ".",
                     limit]
            kind = "final run"
            kept = SAVE_KEPT
        elif again:
            notice = ("Running Stata again to count the next merge "
                      "with your keep rules.")
            facts = ["It is free and local. It saves no dataset.",
                     "A keep rule drops rows before this merge, so its "
                     "counts change.", limit]
            kind = "a second check run"
        elif not steps and alone:
            notice = "Running Stata to check the one dataset."
            facts = ["It is free and local. It saves no dataset.", alone,
                     limit]
            kind = "check run"
        else:
            notice = "Running Stata to count the merges."
            if len(steps) == 1:
                _, op, name, key, expected, _ = steps[0]
                what = (f"It merges {name} {expected} on the key."
                        if op == "merge" else
                        f"It appends {name} on the key.")
            else:
                what = f"It runs the {len(steps)} steps of the assembly plan."
            facts = ["It is free and local. It saves no dataset.", what,
                     limit]
            kind = "check run"
        for item in flags:
            v.flag(item.rstrip("."))
        v.blank()
        v.line(notice)
        for fact in facts:
            v.dim(fact)
        if kept:
            v.dim(kept)
        self.stata_kind = kind
        self.stata_started = time.monotonic()
        v.start_live(lambda live: [
            "Stata", kind, f"{live.clock()} of {STATA_MINUTES}:00"])
        return True

    def durable_save(self) -> Path:
        try:
            return (self.module.stata_run.durable_save_dir(self.v.survey)
                    / self.module.DATA_NAME)
        except Exception:  # noqa: BLE001 - the folder name stands in
            return self.v.durable_prep / "assembly" / "assembled.dta"

    def stata_counted(self, rows: list[list[Any]]) -> None:
        v = self.v
        merges = sum(1 for row in rows if len(row) > 1
                     and _cell(row[1]) == "merge")
        appends = sum(1 for row in rows if len(row) > 1
                      and _cell(row[1]) == "append")
        counted = None
        if not merges and not appends and rows and len(rows[0]) > 7 \
                and _cell(rows[0][1]) == "master":
            counted = _number(rows[0][7])
        said = ("Stata counted " + v.count(counted, "row") + " in "
                + _cell(rows[0][2]) if counted is not None else
                "Stata counted " + v.count(merges, "merge"))
        v.done(said)

    def say(self, line: str) -> None:
        """One line of assembly.run_in_stata. The keep question lines wait
        for their prompt; the other lines print in the words of the
        mock."""
        text = str(line or "")
        if not text.strip():
            return
        if _KEEP_HEAD.match(text) or self.buffer:
            self.buffer.append(text)
            return
        matched = _NOT_ONE_OF.match(text)
        if matched:
            typed = matched.group(1)
            first = ("An empty answer" if typed is None else f'"{typed}"')
            self.v.flag(f"{first} is not one of {matched.group(2)}. Type it "
                        "again." if "Type it again" in text else
                        f"{first} is not one of {matched.group(2)}.")
            return
        matched = _COUNTED_AGAIN.search(text)
        if matched:
            self.v.flag("The final Stata run counted step "
                        + matched.group(1).strip()
                        + " differently from the counts of its keep rule. "
                        "The assembly plan names the reason.")
            return

    def keep_block(self) -> None:
        """The counts of one merge and the suggestion, from the lines that
        assembly.ask_keep said (the mock, "Prep: the whole GEO run")."""
        v = self.v
        lines, self.buffer = self.buffer, []
        head = _KEEP_HEAD.match(lines[0]) if lines else None
        if head is None:
            for line in lines:
                v.line(line.strip())
            return
        number, op, name, key, expected = head.groups()
        v.b.blank()
        v.b.line(f"{op} {number}")
        v.b._last_question = f"What to keep after {op} {number}?"
        v.fact("using", name)
        v.fact("join", f"{expected} on {key}")
        counts: dict[str, int | None] = {}
        rest: list[str] = []
        for line in lines[1:]:
            matched = _MERGE_LINE.match(line)
            if matched:
                counts[matched.group(1)] = _number(matched.group(2))
            else:
                rest.append(line.strip())
        meaning = {"1": "master only", "2": "using only", "3": "matched"}
        table = []
        for which in ("1", "2", "3"):
            if which not in counts:
                continue
            n = counts[which]
            table.append([which, f"{n:,}" if n is not None else "?",
                          meaning[which]])
        if table:
            v.b.blank()
            v.b.table(["_merge", "rows", "meaning"], table, right={"rows"})
        for item in rest:
            if item.startswith("- "):
                v.flag(item[2:].rstrip("."))
            elif item.startswith("Suggested:"):
                v.dim(item)
            elif item and not item.startswith("Flagged key columns"):
                v.dim(item)

    def ask(self, prompt: str) -> str:
        """The keep rule that the person types. The end of input is an
        empty answer. The answer "back" raises blocks.Back, which
        assembly.run_in_stata handles."""
        if self.buffer:
            self.v.stop_live()
            self.keep_block()
        text = " ".join(str(prompt).split())
        matched = re.match(r"Type what to keep after step \d+ \((.+)\):", text)
        shown = (f"Type what to keep ({matched.group(1)}):" if matched
                 else text)
        try:
            answer = self.v.ask(shown, back=True)
        except _blocks().Back:
            self.v.b.blank()
            number = re.search(r"after step (\d+)", text)
            self.v.b.undone(
                "back to the check run of Stata"
                if number is None or number.group(1) == "1" else
                "back to the keep rule of the merge before")
            raise
        return "" if answer is None else answer

    # -- the end -------------------------------------------------------

    def finish(self, result: dict) -> None:
        """The last lines of Stata, after assembly.run returned."""
        b = _blocks()
        v = self.v
        v.stop_live()
        status = result.get("status")
        stata = result.get("stata") or {}
        if status == "assembled":
            final = ((stata.get("final_run") or {}).get("final") or {})
            rows = _number(final.get("rows"))
            columns = _number(final.get("columns"))
            v.b.blank()
            v.done("saved " + self.module.DATA_NAME)
            if rows is not None:
                v.fact("rows", f"{rows:,}")
            if columns is not None:
                v.fact("columns", f"{columns:,}")
            if self.stata_started:
                v.fact("time", took(time.monotonic() - self.stata_started))
            v.summary.append("assembled dataset")
        elif self.assembly_open:
            v.b.blank()
            v.state(b.REVIEW)
            v.b.line("Stata saved no assembled dataset.")
            v.items.append(("assembly", "Stata saved no assembled dataset. "
                            "Run harmonization-prep again, or ask the prep "
                            "agent to run assembly.do."))
        for line in self.kept_duplicates:
            v.items.append(("keys", line))


def _position_words(item: dict) -> str:
    position = str(item.get("position") or "")
    if position == "M":
        return "master"
    if position == "appended":
        return "appended to the master"
    return str(item.get("join_to_the_master") or "")


def _join_words(cell: str) -> str:
    if cell == "NO JOIN":
        return "no join"
    return cell


# ---------------------------------------------------------------------------
# the closing
# ---------------------------------------------------------------------------


def closing(view: PilotView, *, done: bool,
            not_run: Iterable[tuple[str, str]] = (),
            open_agent: Callable[[], int] | None = None,
            first: Iterable[tuple[str, str]] = ()) -> int:
    """The verdict of the run, its open items, next and details, and the
    prep agent question. Returns the exit code of the prep agent, or 0.

    ``done`` is progress.prep_done: harmonization can use the run. The
    open items of doc prep and data prep (``first``), the stops of the
    run, the steps that did not run (``not_run``, as (area, reason)
    pairs), the --force point and the open items of the steps are the
    numbered items. The verdict and the items go into the prep log word
    for word."""
    b = _blocks()
    v = view
    v.stop_live()
    v._flush()
    items: list[tuple[str, str]] = []
    for item in first:
        if item not in items:
            items.append(item)
    for text in v.stops:
        items.append(("stop", text))
    for area, reason in not_run:
        items.append((area, reason))
    if v.forced:
        items.append(("readiness", v.forced))
    for item in v.items:
        if item not in items:
            items.append(item)
    # A step that did not run because an earlier step did not run adds no
    # item of its own when the earlier step has one.
    causes = {area for area, _ in items} & {"stop", "model steps", "datasets",
                                            "keys"}
    items = [(area, text) for area, text in items
             if not ("It needs the" in text and causes - {area})]
    v.finish_verdict(
        bool(done), "harmonization", items,
        next_command=("harmonization " + b.survey_argument(v.survey)
                      if done else
                      "harmonization-prep " + b.survey_argument(v.survey)),
        details=b.details_path(v.durable_prep))
    if open_agent is None:
        return 0
    if v.agent("prep agent"):
        return int(open_agent() or 0)
    return 0


def part_done(view: PilotView, *,
              open_agent: Callable[[], int] | None = None) -> int:
    """The closing of a run that the sections can use. The name of the
    earlier "part 1 done" block stays for a caller that knows it."""
    return closing(view, done=True, open_agent=open_agent)


def _run_line(view: PilotView) -> str | None:
    """The run line with the bar, from the tasks on the disk, or None."""
    progress = view.progress
    try:
        tasks = progress.Tasks(view.survey)
        since = progress.run_started_utc()
        tokens = progress.elapsed_tokens(tasks.work, since)
        return progress.run_line(tasks, started_utc=since, tokens=tokens,
                                 plain=not view.styled, with_bar=True,
                                 limit=None)
    except Exception:  # noqa: BLE001 - the line is left out
        return None
