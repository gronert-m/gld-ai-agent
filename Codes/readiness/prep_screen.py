"""The data preparation inside the pilot: the short form of part 1.

The harmonization-2 branch removed the pilot on 2026-09-25. The short
form stays: GLD_PILOT=1 still selects it, and the words below still
say "the pilot" for the caller that sets it. The screen modules
(progress, child_screen, theme) are in this folder now.

The pilot starts harmonization-prep as a child with GLD_PILOT=1
(progress.quiet()). The child then prints the short form of part 1 in
the mock of the redesigned run (version 3, screens 4.1 to 4.3), which
the owner approved on 2026-09-25:

* A free step asks one bold question with at most two dim facts. It
  gets no box. The Stata runs of assembly.do are free questions.
* A billable step shows the yellow box of theme.billable_box (the
  owner's ruling 4), with at most three lines, and asks "Type yes to
  run it (Enter skips):".
* The profile is two questions: the free workbook first, then the
  billable label proposals in their own box.
* Each step prints the cyan "Now running ..." line, its live lines and
  one result line. The label check, the dataset classification and the
  key search print their tables in the words of the mock.
* The end of part 1 prints the "part 1 done" block. The pilot starts
  the data preparation with --no-chat and prints the run line and the
  choice of the prep agent after the block. With --chat-only, the
  child opens the prep agent and prints no text of its own before it.

The words follow the word table of the mock. No internal name of the
code reaches the screen: the text says "the World Bank gateway",
"billable" and "model call". The counts use the one plural helper
(progress.count). The plain form (a pipe, a log, GLD_PLAIN) prints the
same words with the mark words ok, FAIL and flag, no color, no box
glyph and no live line.

When part 1 stops, the pilot prints the stop block, so the child prints
nothing more. For a cause that the reports of the data preparation do
not name, the child writes the stop reason for the pilot
(progress.record_stop).

A run by hand (no GLD_PILOT) keeps the screens of the readiness family.

No model call and no network call happens here. The one file write is
the stop reason, outside the survey folder.
"""
from __future__ import annotations

import json
import re
import sys
import textwrap
import time
from pathlib import Path
from typing import Any, Callable, Iterable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

# The answer of a run with no person at the keyboard. The same words as
# run_harmonization_prep.NO_KEYBOARD, so the prep log skips it.
NO_KEYBOARD = "no person at the keyboard"

# The questions the prep log keeps for the two profile questions of the
# pilot. The question of the label gate keeps its old words, because
# the pilot finds a no at the gate by the words "profile is necessary".
PROFILE_QUESTION = "Build the variable profile workbook? It is free."
PROPOSALS_QUESTION = "Propose the missing labels? It is billable."

# The prompts of the mock.
BILLABLE_PROMPT = "Type yes to run it (Enter skips):"
STATA_PROMPT = "Type yes to run Stata (Enter skips):"
CHOICE_PROMPT = "Type all, numbers like 1-3,7, or press Enter to skip:"
WRITE_PROMPT = "Type yes to write them (Enter skips):"
YES_NO_PROMPT = "Type y or n:"

# The last lines of the "part 1 done" block. The assembly plan keeps
# the sha256 of each do-file that Stata ran (stata_run, do_sha256).
REPORTS_LINES = ("The reports are in {folder}.",
                 "The assembly plan keeps the sha256 of each do-file that "
                 "Stata ran.")

# The two lines before the prep agent opens. The plan page of the
# harmonization command prints them too, with "planning agent".
AGENT_COST = ("The prep agent is billable, and some of its answers send "
              "data values.")
AGENT_CAN = "It can explain or change the keys and the joins."

# The phrases of the classification notes that the screen says in the
# words of the mock. The report keeps the words of the code.
_NOTE_WORDS = (("It is not relevant to GLD (X): ", "GLD does not need it: "),)

# The role of each dataset position of the classification.
ROLE_WORDS = {"M": "master", "U": "to join", "X": "not needed"}

# The Stata time limit of assembly.do, in minutes (stata_run).
STATA_MINUTES = 20


# ---------------------------------------------------------------------------
# the modules of the pilot
# ---------------------------------------------------------------------------


def modules():
    """(progress, child_screen, theme) of Codes/readiness.

    The three modules moved here from Codes/harmonization on the
    harmonization-2 branch (2026-09-25)."""
    if str(HERE) not in sys.path:
        sys.path.append(str(HERE))
    import progress  # noqa: PLC0415
    import child_screen  # noqa: PLC0415
    import theme  # noqa: PLC0415

    return progress, child_screen, theme


def pilot_mode() -> bool:
    """True inside the pilot: progress.quiet(), that is GLD_PILOT=1."""
    try:
        progress = modules()[0]
    except Exception:  # noqa: BLE001 - without the modules, a run by hand
        return False
    return bool(progress.quiet())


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
    """One text in the words of the screen: an internal word of an error
    text becomes the word of the mock."""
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
    """The whole number at the start of a cell ("30", "30 FLAGGED",
    "1,140"), or None."""
    text = str(value if value is not None else "").replace(",", "").strip()
    matched = re.match(r"-?\d+", text)
    return int(matched.group(0)) if matched else None


# The rules of the duplicate step in the words of the screen. The
# reports keep the rule names of the code.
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


# ---------------------------------------------------------------------------
# the view
# ---------------------------------------------------------------------------


class PilotView:
    """The screen of part 1 inside the pilot.

    ``survey`` is the survey folder. ``durable_prep`` is the durable
    Work/harmonization-prep. ``ask`` reads one typed line (the tests
    give their own); the default is ``read_line``. The view collects the
    lines of the "part 1 done" block while the steps run.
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
        self.live: Any = None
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
        return self.screen.join(*parts)

    def path_text(self, path: Path | str) -> str:
        """A path from the Work folder, in its durable spelling."""
        try:
            from short_paths import durable_text  # noqa: PLC0415

            path = durable_text(str(path))
        except Exception:  # noqa: BLE001 - the path stays as it is
            path = str(path)
        return self.cs.display_path(path)

    def line(self, text: str = "", indent: int = 2) -> None:
        self.stop_live()
        self.screen.line(screen_words(text), indent)

    def dim(self, text: str, indent: int = 2) -> None:
        self.stop_live()
        self.screen.dim(screen_words(text), indent)

    def blank(self) -> None:
        self.stop_live()
        self.screen.blank()

    def done(self, text: str, detail: Iterable[str | None] = (), *,
             indent: int = 2) -> None:
        self.stop_live()
        self.screen.mark("done", text, [part for part in detail if part],
                         indent=indent)

    def flag(self, text: str, detail: Iterable[str | None] = (), *,
             indent: int = 2) -> None:
        self.stop_live()
        self.screen.mark("flag", screen_words(text),
                         [part for part in detail if part], indent=indent)

    def running(self, text: str) -> None:
        self.stop_live()
        self.screen.running(text)

    def wrapped(self, text: str, indent: int = 5, hang: int = 0) -> None:
        """One long sentence, wrapped to the window, with a hanging
        indent for the lines after the first."""
        self.stop_live()
        width = max(self.screen.columns() - 1 - indent, 30)
        lines = textwrap.wrap(str(text), width,
                              subsequent_indent=" " * hang) or [""]
        for line in lines:
            self.screen.line(line, indent)

    def table(self, columns: list[str], rows: list[list[str]], *,
              indent: int = 7, right: Iterable[str] = (),
              colors: list[list[str | None]] | None = None) -> None:
        """A table with no rule: the header, then one line per row. The
        columns are 3 spaces apart. ``colors`` paints a cell."""
        self.stop_live()
        if not rows:
            return
        right = set(right)
        widths = [max([len(col)] + [len(row[i]) for row in rows])
                  for i, col in enumerate(columns)]

        def fmt(cells: list[str], paints: list[str | None] | None) -> str:
            parts = []
            last = len(cells) - 1
            for i, cell in enumerate(cells):
                if columns[i] in right:
                    text = cell.rjust(widths[i])
                elif i == last:
                    text = cell
                else:
                    text = cell.ljust(widths[i])
                paint = paints[i] if paints and i < len(paints) else None
                if paint and text.strip():
                    # Only the words take the color, not the padding.
                    start = len(text) - len(text.lstrip())
                    end = len(text.rstrip())
                    text = (text[:start] + self.c(paint, text[start:end])
                            + text[end:])
                parts.append(text)
            return "   ".join(parts).rstrip()

        self.screen.line(fmt(columns, None), indent)
        for index, row in enumerate(rows):
            paints = colors[index] if colors and index < len(colors) else None
            self.screen.line(fmt(row, paints), indent)

    def rule(self, title: str) -> None:
        self.stop_live()
        self.screen.blank()
        self.screen.emit(self.theme.rule(title) if self.styled
                         else self.theme.plain_rule(title))

    # -- the live lines ------------------------------------------------

    def start_live(self, task: Callable[[Any], list[str]]) -> Any:
        """Live line 1 is the run line, live line 2 the task line. The
        plain form draws nothing."""
        self.stop_live()
        live = self.cs.Live(self.screen, task, survey=self.survey,
                            run_line=True)
        self.live = live.start()
        return live

    def stop_live(self) -> None:
        live, self.live = self.live, None
        if live is not None:
            live.finish()

    # -- the questions -------------------------------------------------

    def ask(self, prompt: str) -> str | None:
        """One typed line, or None at the end of input. The prompt ends
        with one space, so the answer does not touch it."""
        self.stop_live()
        reader = self._reader or read_line
        return self.screen.ask(prompt.rstrip() + " ", ask=reader)

    def yes_no(self, prompt: str = YES_NO_PROMPT) -> tuple[bool, str]:
        """(yes, how) for a y or n question."""
        answer = self.ask(prompt)
        if answer is None:
            return False, NO_KEYBOARD
        return ((True, "confirmed") if self.cs.is_yes(answer)
                else (False, "not confirmed"))

    def typed_yes(self, prompt: str) -> tuple[bool, str]:
        """(yes, how) for a "Type yes ... (Enter skips)" prompt. how is
        confirmed, not confirmed, skipped (an Enter) or no keyboard."""
        answer = self.ask(prompt)
        if answer is None:
            return False, NO_KEYBOARD
        if not answer.strip():
            return False, "skipped"
        return ((True, "confirmed") if self.cs.is_yes(answer)
                else (False, "not confirmed"))

    def question(self, text: str, facts: Iterable[str] = (), *,
                 blank: bool = True) -> None:
        """A free question: one bold line and at most two dim facts.
        ``blank`` puts a blank line before it."""
        self.stop_live()
        if blank:
            self.screen.question(text, list(facts)[:2])
            return
        self.screen.line(self.screen.bold(text))
        for fact in list(facts)[:2]:
            self.screen.dim(fact)

    def billable(self, title: str, lines: list[str],
                 after: Iterable[str] = ()) -> tuple[bool, str]:
        """The yellow box of a billable step and its typed yes."""
        self.stop_live()
        self.screen.box(title, list(lines)[:3])
        for fact in after:
            self.screen.dim(fact)
        return self.typed_yes(BILLABLE_PROMPT)

    def declined(self, how: str, what: str) -> None:
        """The dim line after a no, an Enter or no answer."""
        if how == "skipped":
            self.dim(f"You skipped it. {what}")
        elif how == NO_KEYBOARD:
            self.dim(f"The run got no answer. {what}")
        else:
            self.dim(f"You said no. {what}")

    def stop(self, lines: list[Any]) -> None:
        """The stop reason for the pilot's stop block (value-free)."""
        try:
            self.progress.record_stop(
                [(line[0], screen_words(line[1]))
                 if isinstance(line, tuple) else screen_words(line)
                 for line in lines])
        except Exception:  # noqa: BLE001 - the pilot then names the cause
            pass

    # -- the start of part 1 -------------------------------------------

    def long_paths(self) -> None:
        self.dim("Long paths are off in Windows on this machine. The run "
                 "works through a short drive letter,")
        self.dim("and the files stay in "
                 + self.path_text(self.durable_prep) + ".")

    @staticmethod
    def _state_words(which: str, state: str | None, clean: str) -> str:
        if not state:
            return f"{which}: never run"
        return f"{which}: the last run said {state}. It must say {clean}."

    def readiness(self, result: Any, *, forced: bool) -> None:
        """The readiness rule's answer, in the words of screen 1.

        ``result`` is readiness_rule.Readiness. Each check that is not
        clean keeps its state words, with the rule's detail after them.
        The other reasons and the next steps follow, one line each.
        """
        details = getattr(result, "details", {}) or {}
        unclean = getattr(result, "unclean", []) or []
        states = []
        for which, name, clean, state in (
                ("data", "data-check", "OK", result.data_state),
                ("doc", "doc-review", "PROCEED", result.doc_state)):
            if which not in unclean:
                continue
            words = self._state_words(name, state, clean)
            if details.get(which):
                words += f" {details[which]}."
            states.append(words)
        others = [f"{reason[0].upper()}{reason[1:]}."
                  for reason in getattr(result, "other_reasons", [])
                  if reason]
        steps = list(getattr(result, "next_steps", []) or [])
        if forced:
            self.flag("You gave --force, so the run goes on. "
                      + self.join(*states, *others))
            return
        self.screen.mark("fail", f"Readiness has not cleared "
                                 f"{self.survey.name}.", whole=True)
        for text in (*states, *others, *steps):
            self.line(text, 4)
        self.line(f'Run harmonization-readiness "{self.survey.name}" first. '
                  "Nothing ran.", 4)
        self.stop([f"Readiness has not cleared {self.survey.name}.",
                   *states, *others, *steps,
                   f'Run harmonization-readiness "{self.survey.name}" '
                   "first. Nothing ran."])

    def no_connection(self) -> None:
        self.flag(self.cs.NO_CONNECTION)

    # -- the profile ---------------------------------------------------

    def profile_question(self, datasets: int) -> tuple[bool, str]:
        where = ("the dataset" if datasets == 1
                 else f"the {datasets:,} datasets")
        self.question("Build the variable profile workbook?",
                      [f"It is free. It reads {where} on this machine."])
        return self.yes_no()

    def profile_start(self, datasets: int) -> "ProfileEcho":
        """The running line and the live line of the profile. Returns
        the stream for the lines of the profile build: it moves the live
        line to each dataset and keeps the other lines off the screen."""
        now = {"index": 0, "name": ""}
        self.running(f"Now running the variable profile "
                     f"({self.count(datasets, 'dataset')})...")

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
        if result and result.get("status") == "built":
            datasets = len(result.get("datasets") or [])
            text = "profile workbook: " + self.count(datasets, "dataset")
            self.done(text, [took(seconds)])
            if result.get("workbook"):
                self.dim(self.path_text(result["workbook"]), 4)
            self.summary.append(text)
            return
        self.flag("The profile workbook was not built.",
                  [took(seconds)])
        if reason:
            self.dim(reason, 4)
        self.dim("The earlier workbook, if any, stays as it is.", 4)

    # -- the label gate ------------------------------------------------

    def gate_passed(self, datasets: int) -> None:
        if datasets == 1:
            self.done("label gate: the dataset carries its variable labels")
        else:
            self.done(f"label gate: the {datasets:,} datasets carry their "
                      "variable labels")

    def gate_unreadable(self, name: str, error: str) -> None:
        self.flag(f"label gate: the labels of {name} cannot be read "
                  f"({error}).")

    def gate_error(self, error: str) -> None:
        self.flag(f"label gate: the check cannot run: {error}.")

    def gate_question(self, unlabelled: list[dict], counted: int
                      ) -> tuple[bool, str]:
        """The gate's flag, one line per dataset, and the question."""
        self.gate_question_lines(unlabelled, counted)
        self.question("The dataset classification needs the profile. "
                      "Build the profile workbook now?",
                      ["It is free. A no stops the data preparation before "
                       "the classification."], blank=False)
        return self.yes_no()

    def gate_question_lines(self, unlabelled: list[dict],
                            counted: int) -> None:
        """The gate's flag and one line per dataset with no labels."""
        verb = "has" if len(unlabelled) == 1 else "have"
        self.flag(f"label gate: {len(unlabelled)} of "
                  f"{self.count(counted, 'dataset')} {verb} no variable "
                  "labels")
        rows = []
        for item in unlabelled:
            without = int(item.get("without_label") or 0)
            rows.append([str(item.get("file")),
                         f"{without:,} of "
                         + self.count(int(item.get("variables") or 0),
                                      "variable")
                         + (" has no label" if without == 1
                            else " have no label")])
        width = max(len(row[0]) for row in rows)
        for name, said in rows:
            self.line(name.ljust(width) + "   " + said, 7)

    # -- the label check -----------------------------------------------

    def label_check(self, totals: dict, entries: list[dict],
                    seconds: float, summary_path: Path | str) -> None:
        """The label check line and its table (the mock, 4.1)."""
        variables = int(totals.get("variables") or 0)
        complete = int(totals.get("complete") or 0)
        open_ = int(totals.get("unresolved") or 0)
        failed = int(totals.get("failed") or 0)
        need = (self.c("y", f"{open_:,} need a label, a value label or a "
                            "code mapping") if open_ else None)
        self.done(self.join("label check: " + self.count(variables,
                                                          "variable"),
                            f"{complete:,} complete", need),
                  [took(seconds)])
        rows, colors = [], []
        for entry in entries:
            if entry.get("error"):
                rows.append([entry["dataset"], "-", "-", "-"])
                colors.append([None, None, None, None])
                continue
            counts = [int(entry.get(key) or 0) for key in
                      ("no_label", "no_value_labels", "text_codes")]
            rows.append([entry["dataset"]] + [f"{n:,}" for n in counts])
            colors.append([None] + ["y" if n else None for n in counts])
        if open_ or failed:
            self.table(["dataset", "no label", "no value labels",
                        "text codes"], rows,
                       right={"no label", "no value labels", "text codes"},
                       colors=colors)
            self.dim("A variable can count in two columns. Text codes need "
                     "a review of their code mapping.", 4)
        if failed:
            self.flag(f"The label check failed on "
                      f"{self.count(failed, 'dataset')}. A dash marks "
                      "each one.", indent=4)
        self.dim("Details: " + self.path_text(summary_path), 4)
        if open_:
            self.points.append(f"{self.count(open_, 'variable')} "
                               f"{'needs' if open_ == 1 else 'need'} a "
                               "label, a value label or a code mapping.")

    # -- the label proposals -------------------------------------------

    def proposals_box(self, gaps: int, values: int,
                      limit: int | None) -> tuple[bool, str]:
        first = (f"{self.count(gaps, 'variable')} "
                 + ("has no label. The model proposes a label for it."
                    if gaps == 1 else
                    "have no label. The model proposes a label for each."))
        calls = (f"It makes at most {self.count(limit, 'model call')}."
                 if limit else
                 "It makes one model call or more for each dataset.")
        return self.billable("propose the missing labels", [
            first,
            f"It gets each name, its label and up to {values:,} observed "
            "values.", calls])

    def proposals_start(self, datasets: int, adapter: Any) -> dict:
        """The running line and the live line of the label proposals.
        Returns the holder that ``proposing`` fills."""
        now = {"index": 0, "name": ""}
        self.running(f"Now running the label proposals "
                     f"({self.count(datasets, 'dataset')})...")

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
        said = self.join(self.count(sure + unsure, "label") + " proposed",
                         self.c("y", f"{unsure:,} unsure") if unsure
                         else None)
        cost = [took(seconds),
                self.count(calls, "model call") if calls is not None
                else None]
        if failed:
            self.flag(said, cost)
            self.dim(f"The step failed on {failed} of "
                     f"{self.count(datasets, 'dataset')}.", 4)
            for reason in reasons[:1]:
                self.dim("The error: " + reason, 4)
            return
        self.done(said, cost)
        if unreadable:
            self.dim(f"The step found no readable document for "
                     f"{self.count(unreadable, 'dataset')}.", 4)

    # -- the chosen labels ---------------------------------------------

    def label_groups(self, groups: list[dict],
                     choose: Callable[[str, set[int]], tuple[str, set[int]]]
                     ) -> list[tuple[dict, set[int]]] | None:
        """Show each dataset group and read the numbers. ``choose`` reads
        one answer (run_harmonization_prep.read_group_choice). None at
        the end of input."""
        picked: list[tuple[dict, set[int]]] = []
        for group in groups:
            items = group["items"]
            unsure = [str(item["n"]) for item in items
                      if item.get("word") == "unsure"]
            head = (f"{group['dataset']}: "
                    + self.count(len(items), "proposed label"))
            if unsure:
                head += ", " + self.c("y", f"{len(unsure)} unsure "
                                           f"({and_words(unsure)})")
            self.blank()
            self.line(head)
            width = max(len(str(item.get("variable") or "")) for item in items)
            for item in items:
                name = str(item.get("variable") or "")
                self.line(f"{item['n']:>2}  {name.ljust(width)}   "
                          f"{item.get('label') or ''}".rstrip(), 5)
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
            self.flag(f"The label file holds back one label: {held}",
                      indent=4)

    # -- the dataset classification ------------------------------------

    def classification_box(self, datasets: int,
                           profiled: bool) -> tuple[bool, str]:
        title = ("describe the dataset" if datasets == 1
                 else f"describe the {datasets:,} datasets")
        reads = ("It reads names, labels, value labels and row counts "
                 "only." if profiled else
                 "It reads file names, row counts, variable names and "
                 "labels only.")
        return self.billable(title, [
            "The model says what each dataset holds, and if GLD needs it.",
            reads, "It makes 1 model call, or 6 at most with retries."])

    def classification_start(self, adapter: Any) -> None:
        self.running("Now running the dataset classification...")

        def task(live) -> list[str]:
            used = _calls_of(adapter)
            return [self.cs.WAITING,
                    f"call {max(used, 1)}" if used is not None else None,
                    live.clock()]

        self.start_live(task)

    def classification_end(self, result: dict, seconds: float,
                           calls: int | None) -> None:
        """The result line, the table and the notes (the mock, 4.1)."""
        rows = result.get("rows") or []
        if result.get("status") != "classified":
            self.stop_live()
            return
        cost = ([took(seconds), "the saved answer, no model call"]
                if result.get("cache_hits") else
                [took(seconds), self.count(calls, "model call")
                 if calls is not None else None])
        text = self.count(len(rows), "dataset") + " described"
        self.done(text, cost)
        table, colors = [], []
        for row in rows:
            role = ROLE_WORDS.get(str(row.get("position")),
                                  str(row.get("position") or ""))
            table.append([str(row.get("dataset")),
                          str(row.get("classification") or ""),
                          role, f"[{row.get('note')}]"])
            colors.append([None, None, "dim" if role == "not needed"
                           else None, "dim"])
        self.table(["dataset", "holds", "role", ""], table, colors=colors)
        notes = list(result.get("notes") or [])
        own = result.get("own_words") or []
        for number, note in enumerate(notes, 1):
            note = _screen_note(note, own)
            if not note:
                continue
            self.wrapped(f"[{number}] {note}", indent=7,
                         hang=len(f"[{number}] "))
        words = sorted({str(item.get("word")) for item in own
                        if item.get("word")})
        if words:
            self.dim(f"{self.count(len(words), 'word')} that "
                     f"{'describes' if len(words) == 1 else 'describe'} the "
                     "datasets "
                     f"{'is' if len(words) == 1 else 'are'} outside the GLD "
                     f"vocabulary: {', '.join(words)}.", 7)
            self.points.append(
                f"{self.count(len(words), 'word')} that "
                f"{'describes' if len(words) == 1 else 'describe'} the "
                f"datasets {'is' if len(words) == 1 else 'are'} outside the "
                "GLD vocabulary.")
        master = result.get("master")
        if master:
            self.summary.append(self.join(text, f"master {master}"))
        elif result.get("no_relevant_dataset"):
            self.flag("No dataset holds GLD data, so the run has no master.")

    # -- the key search ------------------------------------------------

    def keys_box(self, datasets: int, joins: int, not_needed: int,
                 caps: Any) -> tuple[bool, str]:
        title = ("find the ID key of the dataset" if datasets == 1
                 else "find the ID key and the join of each dataset")
        worst = ((caps.REQUESTS_PER_DATASET + caps.MAX_TOOL_ROUNDS_PER_TURN)
                 * datasets + caps.MAX_TOOL_ROUNDS_PER_TURN * joins)
        calls, aim = _cap_sentences(
            worst, caps.REQUESTS_PER_DATASET * datasets,
            int(caps.SECONDS_PER_DATASET) * datasets, self)
        after = aim + ([f"The key search skips "
                        f"{self.count(not_needed, 'dataset')} that GLD does "
                        "not need."] if not_needed else [])
        return self.billable(title, [
            "The model proposes keys, and the code measures each key.",
            "It reads column names, labels and counts, and no data value.",
            *calls], after)


class ProfileEcho:
    """The stream of the profile build inside the pilot. The build prints
    one line per dataset ("Profiling 1/2: name"); the line moves the
    live line to that dataset. The other lines of the build are the
    developer echo, so they stay off the screen."""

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
    20 or 240 s." (the mock, 4.1). A box line is 64 columns at most, so
    a longer one keeps the first sentence in the box and puts the second
    one under the box."""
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


def _screen_note(note: Any, own_words: list[dict]) -> str:
    """One classification note in the words of the screen. The sentences
    about the words outside the vocabulary go into one dim line under
    the notes, so they leave the note."""
    text = " ".join(str(note or "").split())
    for item in own_words:
        word = str(item.get("word") or "")
        text = text.replace(f'The word "{word}" is the model\'s own; the '
                            "vocabulary does not hold it.", "")
    for old, new in _NOTE_WORDS:
        text = text.replace(old, new)
    return " ".join(text.split())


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
    """The ``ui`` of assembly.run inside the pilot, with its ``say``,
    ``ask`` and ``confirm`` callbacks.

    assembly.run prints through a ``ui`` object: the step titles, the
    tables and the dim lines of the readiness family. Inside the pilot
    this object prints the short form of the mock instead: the result
    line and the table of the key search, the duplicate box and its
    result, the free Stata questions and their result lines, and the
    keep questions. It reads the uniqueness findings that assembly.run
    writes before the duplicate step (unique-id-findings.json), the
    joins that the key session accepted, and the model calls of the
    runner. It prints no step title and no developer table.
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

    def cost(self, since: float) -> list[str | None]:
        calls = self.calls()
        return [took(time.monotonic() - since),
                self.v.count(calls, "model call") if calls is not None
                else None,
                self.v.count(self.meter.tokens, "token")
                if self.meter.tokens else None]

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
            return [f"dataset {index} of {count}" if index else None,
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

    def styled(self, text: Any, style: str = "", wrap: bool = True) -> None:
        said = " ".join(str(text or "").split())
        if "yellow" in str(style) and said:
            self.flags.append(said)

    def flat_table(self, columns: list[str], rows: list[list[Any]],
                   justify: Any = None) -> None:
        module = self.module
        if columns == list(module.JOIN_COLUMNS):
            self.joins = [(_cell(row[0]), _cell(row[1])) for row in rows]
        elif columns == list(module.COLUMNS):
            self.stata_counted(rows)
        elif columns == list(module.duplicate_agent.COLUMNS):
            self.duplicates_done(rows)

    def footnotes(self, title: str, notes: list[str]) -> None:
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

    def after_keys(self) -> None:
        """The keys are measured: the duplicate step comes next. With
        duplicates, the key line and its table print now, so the person
        sees why the duplicate box asks."""
        self.findings = self.read_findings()
        rows = sum(int(item.get("duplicate_rows_on_key") or 0)
                   for item in self.findings)
        if not rows:
            return
        v = self.v
        v.stop_live()
        v.done(v.join(v.count(len(self.findings), "key") + " found",
                      v.c("y", f"{v.screen.marks['flag']} {rows:,} "
                               f"{'row shares' if rows == 1 else 'rows share'}"
                               " a key")),
               self.cost(self.started))
        table, colors = [], []
        for item in self.findings:
            dups = int(item.get("duplicate_rows_on_key") or 0)
            table.append([str(item.get("dataset")),
                          " ".join(item.get("candidate_key") or [])
                          or "(none)",
                          f"{v.screen.marks['flag']} {dups:,}" if dups
                          else "0"])
            colors.append([None, None, "y" if dups else None])
        v.table(["dataset", "best key", "duplicates"], table,
                right={"duplicates"}, colors=colors)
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
            lines + calls, aim)

    def duplicates_declined(self, how: str) -> None:
        v = self.v
        for item in self.findings:
            dups = int(item.get("duplicate_rows_on_key") or 0)
            if dups:
                said = (f"{item.get('dataset')} keeps {dups:,} "
                        f"{'row that shares' if dups == 1 else 'rows that share'}"
                        " its key.")
                self.kept_duplicates.append(said)
                v.flag(("You skipped it. " if how == "skipped" else
                        "You said no. ") + said)
        v.dim("The step made no model call. The ID table marks the "
              "duplicates.", 4)

    def duplicates_start(self, targets: list[str], runner: Any) -> None:
        v = self.v
        self.duplicates_ran = True
        self.duplicates_started = time.monotonic()
        meter = KeyMeter()
        self.duplicate_meter = meter if meter.attach(runner) else None
        v.running("Now running the duplicate rules "
                  f"({v.count(len(targets), 'dataset')})...")

        def task(live) -> list[str | None]:
            calls = meter.calls if self.duplicate_meter else None
            return [and_words(targets) if len(targets) <= 2
                    else v.count(len(targets), "dataset"),
                    f"call {calls}" if calls else None, live.clock()]

        v.start_live(task)

    def duplicates_done(self, rows: list[list[Any]]) -> None:
        if not self.duplicates_ran:
            return
        v = self.v
        left = 0
        rules: list[str] = []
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
        meter = self.duplicate_meter
        cost = [took(time.monotonic() - self.duplicates_started),
                v.count(meter.calls, "model call") if meter else None]
        said = v.count(left, "duplicate") + " left"
        if len(rules) == 1 and len(rows) == 1:
            cost = ["rule: " + rules[0][1], *cost]
            rules = []
        if left:
            v.flag(said, cost)
        else:
            v.done(said, cost)
        for name, words in rules:
            v.dim(f"{name}: {words}", 4)
        for line in kept:
            self.kept_duplicates.append(line)
        self.start_keys()

    def after_joins(self) -> None:
        """The joins are measured: the plan and Stata come next."""
        v = self.v
        v.stop_live()
        if not self.findings:
            self.findings = self.read_findings()
        joined = dict(self.joins)
        joins = sum(1 for cell in joined.values()
                    if cell and cell != "NO JOIN")
        # A dataset with no join is a doubt, so its line is a flag.
        mark = (v.flag if any(cell == "NO JOIN" for cell in joined.values())
                else v.done)
        if not self.keys_said:
            unique = sum(1 for item in self.findings
                         if str(item.get("verdict", "")).startswith("unique"))
            dups = sum(int(item.get("duplicate_rows_on_key") or 0)
                       for item in self.findings)
            parts = [v.count(unique, "unique ID")]
            if unique < len(self.findings):
                parts.append(v.c("y", f"{len(self.findings) - unique:,} "
                                      "without a unique ID"))
            parts.append(v.count(dups, "duplicate"))
            if joined:
                parts.append(v.count(joins, "join"))
            if unique < len(self.findings):
                mark = v.flag
            mark(v.join(*parts), self.cost(self.started))
            all_unique = unique == len(self.findings)
            table, colors = [], []
            for item in self.findings:
                name = str(item.get("dataset"))
                cell = joined.get(name) or _position_words(item)
                table.append([name, " ".join(item.get("candidate_key") or [])
                              or "(none)", _join_words(cell)])
                colors.append([None, None if all_unique else "y",
                               "y" if cell == "NO JOIN" else None])
            v.table(["dataset", "unique ID" if all_unique else "best key",
                     "join to the master"], table, colors=colors)
            keys = {" ".join(item.get("candidate_key") or [])
                    for item in self.findings}
            if (all_unique and len(keys) == 1 and len(self.findings) > 1
                    and "" not in keys):
                where = ("both datasets" if len(self.findings) == 2
                         else f"all {len(self.findings)} datasets")
                v.summary.append(v.join(
                    f"unique ID {next(iter(keys))} on {where}",
                    v.count(dups, "duplicate")))
            else:
                v.summary.append(v.join(v.count(unique, "unique ID"),
                                        v.count(dups, "duplicate")))
        elif joined:
            mark(v.count(joins, "join"), self.cost(self.started))
            v.table(["dataset", "join to the master"],
                    [[name, _join_words(cell)]
                     for name, cell in joined.items()],
                    colors=[[None, "y" if cell == "NO JOIN" else None]
                            for cell in joined.values()])
        self.flag_lines()

    def flag_lines(self) -> None:
        """The yellow lines of the key search, in short. A dataset with
        no join gets one flag line, and one dim line names the report
        that holds the measured reasons. The reason of a duplicate step
        that did not run printed with its box."""
        v = self.v
        shown: list[str] = []
        no_join: list[str] = []
        for text in self.flags:
            matched = _NO_JOIN.match(text)
            if matched:
                if matched.group(1) not in no_join:
                    no_join.append(matched.group(1))
                continue
            if text in shown or "duplicate step" in text:
                continue
            shown.append(text)
            if text.startswith("no dataset received a key finding"):
                v.flag("The key search found no key")
            else:
                v.flag(text.rstrip("."))
        self.flags = []
        for name in no_join:
            v.flag(f"{name} has no join to the master")
        if no_join:
            v.dim("The measured reasons are in "
                  + v.path_text(Path(v.path_text(self.prep_dir))
                                / "unique-id-findings.md") + ".", 4)

    # -- Stata ---------------------------------------------------------

    def confirm(self, lines: list[str]) -> bool:
        """A free Stata question (the mock, 4.1). ``lines`` are the panel
        lines of assembly.stata_run_lines."""
        v = self.v
        v.stop_live()
        head = str(lines[0]) if lines else ""
        steps = [match.groups() for match in
                 (_STEP.match(str(line)) for line in lines) if match]
        flags = [str(line).strip()[2:] for line in lines
                 if str(line).startswith("    - ")]
        final = head.startswith("RUN the final")
        again = "again" in head
        # The one-dataset line of the panel, read by the words of the
        # assembly module, so the two never drift.
        marker = str(getattr(self.module, "ONE_DATASET", "") or "")
        alone = next((str(line).strip() for line in lines
                      if marker and marker in str(line)), "")
        limit = f"Stata stops after {STATA_MINUTES} minutes at most."
        if final:
            keeps = [f"Step {n} keeps {keep}." for n, op, _, _, _, keep
                     in steps if op == "merge" and keep]
            said = " ".join(["It is free and local.", *keeps[:3], limit])
            question = "Run assembly.do in Stata to save the assembled dataset?"
            facts = [said, "Stata replaces "
                     + v.path_text(self.durable_save()) + "."]
            kind = "final run"
        elif again:
            question = ("Run assembly.do in Stata again to count the next "
                        "merge with your keep rules?")
            facts = ["It is free and local. A keep rule drops rows before "
                     "this merge, so its counts change.",
                     f"This run saves no dataset. {limit}"]
            kind = "a second check run"
        elif not steps and alone:
            # A one-dataset plan: nothing to merge, so nothing to count.
            question = ("Run assembly.do in Stata to check the one "
                        "dataset?")
            facts = [f"It is free and local. {alone}",
                     f"This run saves no dataset. {limit}"]
            kind = "check run"
        else:
            question = "Run assembly.do in Stata to count the merges?"
            if len(steps) == 1:
                n, op, name, key, expected, _ = steps[0]
                what = (f"Stata merges {name} on {key} ({expected})."
                        if op == "merge" else
                        f"Stata appends {name} on {key} ({expected}).")
            else:
                what = (f"Stata runs the {len(steps)} steps of the "
                        "assembly plan.")
            facts = [f"It is free and local. {what}",
                     f"This run saves no dataset. {limit}"]
            kind = "check run"
        for item in flags:
            v.flag(item.rstrip("."), indent=2)
        v.question(question, facts)
        approved, how = v.typed_yes(STATA_PROMPT)
        if not approved:
            v.declined(how, "Stata did not run.")
            return False
        self.stata_kind = kind
        self.stata_started = time.monotonic()
        v.running(f"Now running assembly.do in Stata ({kind})...")
        v.start_live(lambda live: [
            "Stata", kind,
            f"{live.clock()} of {STATA_MINUTES}:00"])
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
            # A one-dataset plan: Stata counted the rows of the master.
            counted = _number(rows[0][7])
        said = ("Stata counted " + v.count(counted, "row") + " in "
                + _cell(rows[0][2]) if counted is not None else
                "Stata counted " + v.count(merges, "merge"))
        v.done(said, [took(time.monotonic() - self.stata_started)
                      if self.stata_started else None])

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
            first = ("An empty answer" if typed is None
                     else f'"{typed}"')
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
        # The other lines say what the pilot's stop block says, or what
        # the do-file holds. They stay off the screen.

    def keep_block(self) -> None:
        """The counts of one merge and the suggestion, from the lines
        that assembly.ask_keep said (the mock, 4.1)."""
        v = self.v
        lines, self.buffer = self.buffer, []
        head = _KEEP_HEAD.match(lines[0]) if lines else None
        if head is None:
            for line in lines:
                v.line(line.strip(), 5)
            return
        number, op, name, key, expected = head.groups()
        v.line(f"step {number}: {op} {name} on {key} ({expected})", 5)
        counts: dict[str, int | None] = {}
        rest: list[str] = []
        for line in lines[1:]:
            matched = _MERGE_LINE.match(line)
            if matched:
                counts[matched.group(1)] = _number(matched.group(2))
            else:
                rest.append(line.strip())
        said = {"1": "rows of the master have no match",
                "2": f"rows of {name} have no match",
                "3": "rows match"}
        width = max([len(f"{n:,}") for n in counts.values()
                     if n is not None] or [1])
        text_width = max(len(said[k]) for k in counts) if counts else 0
        for which in ("1", "2", "3"):
            if which not in counts:
                continue
            n = counts[which]
            number = f"{n:,}" if n is not None else "?"
            shown = " " * (width - len(number)) + (
                v.c("y", number) if n and which in ("1", "2") else number)
            words = said[which]
            if n == 1:
                words = words.replace("rows of", "row of").replace(
                    "rows match", "row matches").replace(
                    "have no match", "has no match")
            v.line(f"{shown} {words.ljust(text_width)}   "
                   + v.c("dim", f"_merge == {which}"), 7)
        for item in rest:
            if item.startswith("- "):
                v.flag(item[2:].rstrip("."), indent=5)
            elif item.startswith("Suggested:"):
                v.wrapped(item, indent=5)
            elif item and not item.startswith("Flagged key columns"):
                v.wrapped(item, indent=5)

    def ask(self, prompt: str) -> str:
        """The keep rule that the person types. The end of input is an
        empty answer."""
        if self.buffer:
            self.v.stop_live()
            self.keep_block()
        answer = self.v.ask(str(prompt).strip())
        return "" if answer is None else answer

    # -- the end -------------------------------------------------------

    def finish(self, result: dict) -> None:
        """The last lines of the key search and Stata, after
        assembly.run returned."""
        v = self.v
        v.stop_live()
        status = result.get("status")
        stata = result.get("stata") or {}
        if status == "assembled":
            final = ((stata.get("final_run") or {}).get("final") or {})
            rows = _number(final.get("rows"))
            columns = _number(final.get("columns"))
            said = ("assembled dataset: "
                    + (f"{v.count(rows, 'row')}, "
                       f"{v.count(columns, 'column')}"
                       if rows is not None and columns is not None
                       else "saved"))
            v.done(said, [took(time.monotonic() - self.stata_started)
                          if self.stata_started else None])
            v.summary.append(said)
        for step in result.get("steps") or []:
            if step.get("operation") != "merge":
                continue
            keep = step.get("keep") or []
            counts = step.get("keep_counts") or {}
            unmatched = _number(counts.get("merge1"))
            if 1 in keep and unmatched:
                v.points.append(
                    f"{v.count(unmatched, 'row')} of the master "
                    f"{'has' if unmatched == 1 else 'have'} no match in "
                    f"{step.get('input')}.")
        v.points.extend(self.kept_duplicates)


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
# the end of part 1
# ---------------------------------------------------------------------------


def part_done(view: PilotView, *,
              open_agent: Callable[[], int] | None = None) -> int:
    """The "part 1 done" block (the mock, 4.1). Returns the exit code of
    the prep agent, or 0.

    The pilot starts the data preparation with --no-chat, and it prints
    the run line and the choice of the prep agent itself, after this
    block. A child with no --no-chat (``open_agent`` given) prints the
    run line and the choice here."""
    v = view
    v.rule("part 1 done: prepare the data")
    for line in v.summary:
        v.done(line)
    points = [point for index, point in enumerate(v.points)
              if point not in v.points[:index]]
    if points:
        # "⚑ Check 3 points." in yellow, then the points on the same
        # line, wrapped under it (the mock, 4.1).
        head = ("Check 1 point." if len(points) == 1
                else f"Check {len(points)} points.")
        mark = v.screen.marks["flag"]
        lead = f"{mark} {head}" if v.styled else f"{mark:<6}{head}"
        width = max(v.screen.columns() - 1 - 4, 30)
        lines = textwrap.wrap(lead + " " + " ".join(points), width) or [lead]
        v.stop_live()
        first = lines[0]
        if first.startswith(lead) and v.styled:
            first = v.c("y", lead) + first[len(lead):]
        v.screen.line(first)
        for line in lines[1:]:
            v.screen.line(line, 4)
    for line in REPORTS_LINES:
        v.dim(line.format(folder=v.path_text(v.durable_prep)))
    if open_agent is None:
        return 0
    run_line = _run_line(v)
    if run_line:
        v.blank()
        v.line(run_line)
    v.blank()
    v.line(v.c("y", AGENT_COST))
    v.line(AGENT_CAN)
    if v.styled:
        v.line(f"{v.c('b', '[Enter]')} go on to the questionnaires   "
               f"{v.c('b', '[a]')} open the prep agent first")
        answer = v.ask(v.screen.marks["live"] + " ")
    else:
        answer = v.ask("Press Enter to go on to the questionnaires, or "
                       "type a to open the prep agent first:")
    if answer is None or answer.strip().casefold() != "a":
        return 0
    v.line(v.c("y", "Some answers send data values, for example a preview "
                    "of rows.") + " Each change asks for its own yes.")
    v.line(v.c("y", "Answers can send report text, up to 40,000 characters "
                    "for each file."))
    v.line("Ask about the datasets, the keys or the joins. Type tools to "
           "see what the agent can do.")
    v.line("Type exit to go on to the questionnaires.")
    return int(open_agent() or 0)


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
