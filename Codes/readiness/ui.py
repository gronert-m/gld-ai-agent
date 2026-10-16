"""The presentation layer: rich styling when a human is watching.

Every function here has two behaviours. On a real terminal, output is styled
with the rich library: colored step banners, panels, highlighted confirmation
prompts, markdown-rendered chat replies. Everywhere else - piped output, log
capture, tests, --plain, or a machine without rich - the SAME text prints
plainly, byte-for-byte what the tooling always printed. Styling is never
allowed to change what the words say.

Plain mode triggers when any of these hold:
  * stdout is not a terminal (subprocess capture, redirection, pytest)
  * the GLD_PLAIN environment variable or config key is set
  * rich is not installed
"""
from __future__ import annotations

import builtins
import contextlib
import os
import re
import shutil
import sys
import textwrap
import warnings
from typing import Any

_console = None  # None = undecided, False = plain mode decided
# The builtin input as it was at the import. A tool that takes
# confirm=input binds this function when Python reads its def line, so
# gate_confirm knows it by this name too. Added (2026-10-15, reply style).
_BUILTIN_INPUT = builtins.input


def _rich():
    global _console
    if _console is False:
        return None
    if _console is None:
        try:
            if os.environ.get("GLD_PLAIN", "").strip():
                _console = False
                return None
            try:
                import gld_settings  # noqa: PLC0415

                if str(gld_settings.load().get("GLD_PLAIN", "")).strip():
                    _console = False
                    return None
            except Exception:
                pass
            if not sys.stdout.isatty():
                _console = False
                return None
            from rich.console import Console  # noqa: PLC0415

            # CHANGED (2026-10-10, kb-c7-win2): the console takes
            # reply_theme(), so chat_reply looks the same with every rich
            # version.
            _console = Console(theme=reply_theme())
        except Exception:
            _console = False
            return None
    return _console or None


def force_plain() -> None:
    global _console
    _console = False


# The live line of a chat message (chat_status.ChatStatus), or None. Added
# (2026-10-15, reply style). Every output of this module takes the line
# away first (hold_live), so a reply box, a confirmation box or a question
# never sits under it, and ask() shows it again after the typed answer.
_LIVE: Any = None


def set_live(line: Any) -> None:
    """Make ``line`` the live line that the output takes away; None for
    no line."""
    global _LIVE
    _LIVE = line


def hold_live() -> None:
    """Take the live line away, if there is one."""
    line = _LIVE
    if line is not None:
        try:
            line.hold()
        except Exception:  # noqa: BLE001 - a live line is only a display
            pass


def _resume_live() -> None:
    line = _LIVE
    if line is not None:
        try:
            line.resume()
        except Exception:  # noqa: BLE001 - a live line is only a display
            pass


# The markdown styles of a reply: the defaults of rich 13.7.1, the version
# of the approved screens. Added (2026-10-10, kb-c7-win2). rich is not
# pinned, and newer versions changed these defaults. For example, the list
# bullet was bold yellow and is now bold. So on the owner's Windows laptop
# (K4 run 7, request 20261010-103252-kb-dry-run) the golden file
# talk-screen-styled.txt failed. The keys that only newer versions have
# (the markdown tables and kbd) keep the default of each version.
REPLY_STYLES = {
    "markdown.paragraph": "none",
    "markdown.text": "none",
    "markdown.em": "italic",
    "markdown.emph": "italic",
    "markdown.strong": "bold",
    "markdown.code": "bold cyan on black",
    "markdown.code_block": "cyan on black",
    "markdown.block_quote": "magenta",
    "markdown.list": "cyan",
    "markdown.item": "none",
    "markdown.item.bullet": "bold yellow",
    "markdown.item.number": "bold yellow",
    "markdown.hr": "yellow",
    "markdown.h1.border": "none",
    "markdown.h1": "bold",
    "markdown.h2": "bold underline",
    "markdown.h3": "bold",
    "markdown.h4": "bold dim",
    "markdown.h5": "underline",
    "markdown.h6": "italic",
    "markdown.h7": "dim italic",
    "markdown.link": "bright_blue",
    "markdown.link_url": "underline blue",
    "markdown.s": "strike",
}


def reply_theme():
    """The rich theme of each console that shows reply_panel: REPLY_STYLES
    over the defaults of the installed rich."""
    from rich.theme import Theme  # noqa: PLC0415

    return Theme(REPLY_STYLES)


def banner(text: str) -> None:
    hold_live()
    c = _rich()
    if c:
        from rich.panel import Panel  # noqa: PLC0415

        c.print(Panel.fit(f"[bold]{text}[/bold]", border_style="cyan"))
    else:
        print(text)


def step(title: str) -> None:
    hold_live()
    c = _rich()
    if c:
        c.print(f"\n[bold cyan]═══ {title} ═══[/bold cyan]")
    else:
        print(f"\n=== {title} ===")
    # A child process prints next. Without the flush its output lands above
    # this banner whenever stdout is a pipe or a file.
    sys.stdout.flush()


def _one_line(cell: Any) -> str:
    """A cell as one line: newlines and runs of spaces become one space.

    Model-written text can carry an inner newline, and a newline inside a
    table cell would split a plain-mode row in two.
    """
    return " ".join(str(cell).split())


def say(text: str = "") -> None:
    hold_live()
    print(text)


def good(text: str) -> None:
    hold_live()
    c = _rich()
    if c:
        c.print(f"[green]{text}[/green]")
    else:
        print(text)


def warn(text: str) -> None:
    hold_live()
    c = _rich()
    if c:
        c.print(f"[yellow]{text}[/yellow]")
    else:
        print(text)


# How each outcome is drawn. The marker WORD is what plain mode prints, so a
# reader without colour loses nothing; the style only adds colour on top.
# One ladder for the whole run. data-check's headline, doc-check's headline
# and this column all use these words, so a reader carries one meaning from
# the first screen to the last.
MARKS = {
    "ok": "green",
    "review": "yellow",
    "skip": "dim",
    "FAIL": "bold red",
}
# The order that decides a row's marker when its sub-lines disagree with it.
# A row is only as good as the worst thing under it, so a green "ok" can
# never sit on top of a held-back file.
_SEVERITY = ["ok", "skip", "review", "FAIL"]


def worst(*marks: str) -> str:
    """The most severe of the markers given. Empty means ok."""
    seen = [m for m in marks if m in _SEVERITY]
    if not seen:
        return "ok"
    return max(seen, key=_SEVERITY.index)


def step_table(rows: list[tuple[str, str, str, str]]) -> None:
    """The run's status board: one row per step.

    Each row is ``(mark, step, finding, elapsed)``. The mark is one of
    ``ok``, ``review``, ``skip`` or ``FAIL`` and sits in the left column so
    the whole run reads vertically without reading the words.

    Drawn through flat_table, which floors every column and takes the
    excess from the widest one. The board used to build its own table with
    fixed widths, and rich emptied those from the left: at 80 columns the
    mark column was blank on every row, so a FAILED step looked exactly
    like a clean one, and the column that carries the whole signal was the
    first thing lost.
    """
    hold_live()
    if not rows:
        return
    cells = [[(mark, MARKS.get(mark, "")), name, _one_line(finding), elapsed]
             for mark, name, finding, elapsed in rows]
    flat_table(["state", "step", "what it found", "time"], cells,
               justify={"time": "right"})


def detail_table(title: str, columns: list[str], rows: list[list[str]],
                 justify: dict[str, str] | None = None) -> None:
    """One table under a step, for the detail a count cannot carry.

    Plain mode prints the same cells, aligned with spaces and no box-drawing
    characters, because a captured run must stay ASCII.
    """
    hold_live()
    if not rows:
        return
    rows = [[_one_line(cell) for cell in row] for row in rows]
    justify = justify or {}
    c = _rich()
    if c:
        from rich import box  # noqa: PLC0415
        from rich.table import Table  # noqa: PLC0415

        table = Table(title=title, box=box.SIMPLE_HEAD, title_justify="left",
                      title_style="bold", pad_edge=False, expand=False)
        for name in columns:
            table.add_column(name, justify=justify.get(name, "left"),
                             overflow="fold")
        for row in rows:
            table.add_row(*[str(cell) for cell in row])
        c.print(table)
        return
    _plain_table(title, columns, rows, justify)


def _cell_width(text: str) -> int:
    """The width of a string on the screen, in terminal cells.

    A wide character (CJK, for one) takes two cells. len() counts one,
    and a column sized by len() cuts such a name and misaligns the rest.
    """
    try:
        from rich.cells import cell_len  # noqa: PLC0415

        return cell_len(text)
    except Exception:
        return len(text)


def _pad(text: str, width: int, right: bool = False) -> str:
    gap = " " * max(0, width - _cell_width(text))
    return gap + text if right else text + gap


def _plain_table(title: str | None, columns: list[str], rows: list[list[str]],
                 justify: dict[str, str]) -> None:
    """The plain-mode table: cells aligned with spaces, no box characters."""
    print()
    if title:
        print(title)
    widths = [max(_cell_width(str(columns[i])),
                  *(_cell_width(str(r[i])) for r in rows)) for i in range(len(columns))]
    header = "  ".join(_pad(str(columns[i]), widths[i])
                       for i in range(len(columns)))
    print("  " + header.rstrip())
    print("  " + "  ".join("-" * w for w in widths))
    for row in rows:
        cells = []
        for i in range(len(columns)):
            text = str(row[i])
            cells.append(_pad(text, widths[i], justify.get(columns[i]) == "right"))
        print("  " + "  ".join(cells).rstrip())


# A cell of flat_table is the text, or a (text, style) pair. The style only
# colours the text on a terminal and never changes the words.
def _cell_text(cell: Any) -> str:
    return _one_line(cell[0] if isinstance(cell, tuple) else cell)


def _cell_style(cell: Any) -> str:
    return cell[1] if isinstance(cell, tuple) else ""


def flat_table(columns: list[str], rows: list[list[Any]],
               justify: dict[str, str] | None = None,
               title: str | None = None) -> None:
    """A table where one row of data is one line on the screen, always.

    Each cell is a string or a ``(text, style)`` pair. A column takes the
    width of its widest cell. When the table is wider than the console,
    the widest column shrinks first until the table fits, and a cut cell
    ends in an ellipsis. No cell ever wraps. The long text a cell cannot
    hold belongs in footnotes() under the table. Plain mode prints the
    same cells aligned with spaces.
    """
    hold_live()
    if not rows:
        return
    texts = [[_cell_text(cell) for cell in row] for row in rows]
    justify = justify or {}
    c = _rich()
    if c:
        from rich import box  # noqa: PLC0415
        from rich.table import Table  # noqa: PLC0415
        from rich.text import Text  # noqa: PLC0415

        # Widths in terminal cells, the unit rich lays the table out in.
        widths = [max(_cell_width(name), *(_cell_width(row[i]) for row in texts))
                  for i, name in enumerate(columns)]
        # A column never shrinks below its header, so the header and the
        # short cells stay readable while a long cell is cut.
        floors = [max(_cell_width(name), 4) for name in columns]

        def build() -> Table:
            table = Table(title=title, box=box.SIMPLE_HEAD, title_justify="left",
                          title_style="bold", pad_edge=False, expand=False,
                          padding=(0, 1))
            for i, name in enumerate(columns):
                table.add_column(name, justify=justify.get(name, "left"),
                                 no_wrap=True, overflow="ellipsis", width=widths[i])
            for row, text_row in zip(rows, texts):
                # Text objects, so a cell such as "[1]" is printed as written
                # and never read as rich markup.
                table.add_row(*[Text(text, style=_cell_style(cell))
                                for cell, text in zip(row, text_row)])
            return table

        def natural_width(table: Table) -> int:
            # The width the table wants. console.measure() clamps to the
            # console, so it cannot report an overflow; the column widths
            # at an unlimited width can. Add the separators and the edges.
            unlimited = c.options.update_width(10_000)
            column_widths = table._calculate_column_widths(c, unlimited)
            edges = 2 if table.show_edge else 0
            return sum(column_widths) + (len(column_widths) - 1) + edges

        table = build()
        # rich shrinks an over-wide table by cropping whole columns from the
        # right, which loses the last column. Fit the table here instead:
        # take the excess from the widest column that is still above its
        # floor, then measure again.
        while True:
            excess = natural_width(table) - c.width
            if excess <= 0:
                break
            open_cols = [i for i in range(len(widths)) if widths[i] > floors[i]]
            if not open_cols:
                break
            i = max(open_cols, key=lambda k: widths[k])
            widths[i] -= min(excess, widths[i] - floors[i])
            table = build()
        c.print(table)
        return
    _plain_table(title, columns, texts, justify)


def pairs(rows: list[tuple[str, Any]], indent: str = "  ") -> None:
    """A headerless two-column block: a label and its answer, one per line.

    Each answer is a string or a ``(text, style)`` pair. The label column
    takes the width of its widest label, so the answers line up. Nothing
    wraps: an answer too long for the line is cut with an ellipsis, and
    whatever it could not say belongs in a footnote.
    """
    hold_live()
    if not rows:
        return
    labels = [str(label) for label, _ in rows]
    width = max(_cell_width(label) for label in labels)
    c = _rich()
    if c:
        from rich.table import Table  # noqa: PLC0415
        from rich.text import Text  # noqa: PLC0415

        grid = Table.grid(padding=(0, 2))
        grid.add_column(no_wrap=True, width=width)
        grid.add_column(no_wrap=True, overflow="ellipsis")
        for label, answer in rows:
            grid.add_row(indent + label,
                         Text(_cell_text(answer), style=_cell_style(answer)))
        c.print(grid)
        return
    for label, answer in rows:
        print(f"{indent}{_pad(label, width)}  {_cell_text(answer)}")


def styled_pair(label: str, value: str, style: str = "") -> None:
    """``label: value`` on one line, with only the value coloured.

    The label is the question and the value is the answer, so the colour
    belongs to the answer alone. Plain mode prints the same words.
    """
    hold_live()
    c = _rich()
    if c:
        from rich.text import Text  # noqa: PLC0415

        line = Text(f"{label}: ")
        line.append(value, style=style)
        c.print(line)
    else:
        print(f"{label}: {value}")


def numbered(items: list[tuple[str, str, str]], indent: str = "  ") -> None:
    """Numbered items where the action carries the colour and the reason
    does not.

    Each item is ``(action, style, detail)``. The action is what will
    happen, coloured so the eye lands on it; the detail explains why and
    stays plain. A long item wraps under its own text, so the number keeps
    the margin to itself. Plain mode prints the same words.
    """
    hold_live()
    if not items:
        return
    c = _rich()
    if c:
        from rich.table import Table  # noqa: PLC0415
        from rich.text import Text  # noqa: PLC0415

        grid = Table.grid(padding=(0, 1))
        grid.add_column(no_wrap=True, justify="right")
        grid.add_column(overflow="fold")
        for i, (action, style, detail) in enumerate(items, 1):
            line = Text(_one_line(action), style=style)
            if detail:
                line.append(" " + _one_line(detail), style="")
            grid.add_row(f"{indent}({i})", line)
        c.print(grid)
        return
    for i, (action, _style, detail) in enumerate(items, 1):
        text = _one_line(action) + (f" {_one_line(detail)}" if detail else "")
        print(f"{indent}({i}) {text}")


def footnotes(title: str, notes: list[str]) -> None:
    """Numbered notes under a table, ``[1]`` to ``[n]`` in the order given.

    A table cell holds a number; the note holds the words. On a terminal a
    note longer than the line wraps under its own text, so the number stays
    in the margin. Plain mode prints one note per line.
    """
    hold_live()
    if not notes:
        return
    c = _rich()
    if c:
        from rich.table import Table  # noqa: PLC0415
        from rich.text import Text  # noqa: PLC0415

        grid = Table.grid(padding=(0, 1))
        grid.add_column(no_wrap=True, justify="right")
        grid.add_column(overflow="fold")
        for i, note in enumerate(notes, 1):
            grid.add_row(f"  [{i}]", Text(_one_line(note)))
        # Text, not markup: the default highlighter would colour the count
        # in "Issues (3)" and a number in a note.
        c.print(Text(title, style="bold"))
        c.print(grid)
        return
    print(title)
    for i, note in enumerate(notes, 1):
        print(f"  [{i}] {_one_line(note)}")


def styled(text: str, style: str = "", wrap: bool = True) -> None:
    """One line, coloured on a terminal, the same words everywhere.

    The text is printed as written: a bracket in it is never markup.

    ``wrap=False`` hands the line to the terminal whole. Use it for a file
    path: rich would otherwise break it at an arbitrary character, and a
    path split mid-token cannot be selected or copied.
    """
    hold_live()
    c = _rich()
    if c:
        from rich.text import Text  # noqa: PLC0415

        c.print(Text(text, style=style), soft_wrap=not wrap)
    else:
        print(text)


def counts_table(title: str, counts: list[tuple[str, int, bool]]) -> None:
    """A block of named counts, two per line.

    Each entry is ``(name, value, is_a_finding)``. Only a count whose
    non-zero value means WORK TO DO is flagged. Flagging every non-zero
    would put a ``!`` next to "names in total", and a marker that fires on
    good news teaches the reader to ignore it.

    The ``!`` is a CHARACTER, not a colour, so a piped or captured run keeps
    the same warning a person sees on the terminal.
    """
    hold_live()
    if not counts:
        return

    def cells(entry: tuple[str, int, bool]) -> list[str]:
        name, value, is_finding = entry
        return [name, str(value), "!" if (is_finding and value) else ""]

    rows: list[list[str]] = []
    for i in range(0, len(counts), 2):
        row = cells(counts[i])
        row += cells(counts[i + 1]) if i + 1 < len(counts) else ["", "", ""]
        rows.append(row)

    c = _rich()
    if c:
        from rich import box  # noqa: PLC0415
        from rich.table import Table  # noqa: PLC0415

        table = Table(title=title, box=box.SIMPLE_HEAD, title_justify="left",
                      title_style="bold", show_header=False, pad_edge=False,
                      padding=(0, 1))
        for _ in range(2):
            table.add_column(overflow="fold")
            table.add_column(justify="right", width=4)
            table.add_column(width=1, style="bold yellow")
        for row in rows:
            table.add_row(*row)
        c.print(table)
        return
    print()
    print(title)
    widths = [max((len(r[i]) for r in rows), default=0) for i in range(6)]
    for row in rows:
        left = f"{row[0].ljust(widths[0])} {row[1].rjust(widths[1])} {row[2]:1}"
        right = f"{row[3].ljust(widths[3])} {row[4].rjust(widths[4])} {row[5]:1}"
        print(f"  {left}   {right}".rstrip())


def verdict_panel(verdict: str, lines: list[str]) -> None:
    """The end-of-run readiness box. Plain mode prints the same words."""
    hold_live()
    # The data-scoped names are what run_readiness passes now, so the word
    # in the box says which half of the run it judged.
    styles = {"ready": "green", "needs_human": "yellow", "not_ready": "red",
              "data_ready": "green", "data_needs_human": "yellow",
              "data_not_ready": "red"}
    style = styles.get(verdict, "cyan")
    c = _rich()
    if c:
        from rich.panel import Panel  # noqa: PLC0415

        body = f"[bold {style}]{verdict.upper().replace('_', ' ')}[/bold {style}]"
        for line in lines:
            body += f"\n{line}"
        c.print(Panel(body, title="readiness", border_style=style))
    else:
        print(f"readiness: {verdict}")
        for line in lines:
            print(f"  {line}")


def confirm_panel(action: str, lines: list[str]) -> None:
    """The box around a gated action, drawn so it cannot be missed.

    The words are identical to plain mode; only the frame is added.
    """
    hold_live()
    c = _rich()
    if c:
        from rich.panel import Panel  # noqa: PLC0415
        from rich.text import Text  # noqa: PLC0415

        body = Text()
        for i, line in enumerate(lines):
            if i:
                body.append("\n")
            body.append(line)
        c.print(Panel(body, title=f"confirmation required: {action}",
                      border_style="red"))
    else:
        for line in lines:
            print(line)


def gate_confirm(action: str, lines: list[str], confirm) -> bool:
    """Draw the red box for one gated action and wait for a typed yes.

    Show the REAL characters, not a sanitized rendering. A newline is a shell
    separator, so hiding it would let a second command ride in under one
    innocent-looking line. Control characters are made visible as escapes
    rather than deleted, and a multi-line value is shown across several lines,
    so the person sees exactly what runs.
    """
    shown: list[str] = []
    for line in lines:
        safe = []
        for ch in line:
            if ch == "\t" or ch.isprintable():
                safe.append(ch)
            elif ch == "\n":
                safe.append("\u21b5\n      ")  # visible return + wrap
            else:
                safe.append(repr(ch)[1:-1])  # \x1b etc., shown literally
        shown.append("".join(safe))
    confirm_panel(action, shown)
    prompt = f"  Type yes to {action}: "
    # CHANGED (2026-10-15, reply style): a gate that gives the builtin input
    # (the prep tools, for example) asks through ask(), so its question has
    # the question color of theme.py (cyan), like every other question.
    # Owner, 2026-10-15: "they should be all consistent". A gate that gives
    # its own function keeps it.
    if confirm is _BUILTIN_INPUT or confirm is builtins.input:
        return is_yes(ask(prompt))
    return is_yes(confirm(prompt))


# What counts as yes. ONE set, used by every gate in the pipeline, because
# a person who learns that "y" works at one prompt will type it at the next
# one, and a gate that quietly reads that as no is a trap.
#
# Strict matching was never a safety property. Saying yes and being told
# nothing happened costs a whole run; the risk it guarded against, a stray
# keystroke that happens to spell an affirmative, is not a real one. What
# IS a safety property is that silence, an empty line and anything
# unrecognised all still mean no.
#
# CHANGED (2026-10-15, reply style): "sure", "ok", "okay" and "yes please"
# are a yes too. Owner, 2026-10-15: "make sure that yes, y, yeah, yup, etc.
# is recognized". The screens keep "Type yes to ..." and never list the
# words. Every gate of the pipeline calls is_yes; a module that cannot
# import this one keeps a copy of the set, and a test keeps the copies
# equal.
YES_WORDS = frozenset({
    "y", "ye", "yes", "yeas", "yess", "yesss", "ys", "yse", "yes'",
    "yea", "yeah", "yeh", "yep", "yup", "yah", "yuh",
    "sure", "ok", "okay", "yes please",
})


def is_yes(answer: Any) -> bool:
    """Whether a typed answer is a yes.

    Case and surrounding space do not matter, and trailing punctuation is
    ignored, so "Yes." and " y " are both a yes. Everything else is a no,
    including an empty line, which is what a run with no keyboard gives.

    CHANGED (2026-10-15, reply style): a comma or a run of spaces inside
    the answer counts as one space, so "yes, please" is a yes. "yes no"
    is not in the set, so it stays a no.
    """
    return yes_text(answer) in YES_WORDS


def yes_text(answer: Any) -> str:
    """The typed answer as is_yes compares it: lower case, each comma and
    each run of spaces one space, no trailing ".", "!" or ",". Added
    (2026-10-15, reply style)."""
    return " ".join(str(answer or "").lower().replace(",", " ").split()
                    ).rstrip(".!, ")


def _drop_pending_input() -> None:
    """Throw away keystrokes typed before the question existed.

    A long free stage invites a stray Enter, and a buffered empty line
    would answer the next consent question the instant it appears. That
    is how a person watches a prompt say "not opened" with no chance to
    type. Only a real keyboard is flushed; a piped or scheduled stdin is
    left alone so tests and scripted runs can still feed answers.
    """
    try:
        if not sys.stdin.isatty():
            return
        if os.name == "nt":
            import msvcrt  # noqa: PLC0415
            while msvcrt.kbhit():
                msvcrt.getwch()
        else:
            import termios  # noqa: PLC0415
            termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)
    except Exception:  # noqa: BLE001 - flushing is best effort, never fatal
        pass


def ask(prompt: str) -> str:
    """One typed answer after the prompt.

    CHANGED (2026-10-02, screens build, option F5): the styled prompt
    escapes rich markup. rich read "[a]ccept, [e]dit, [r]eject" as three
    markup tags, so the label review showed "ccept, dit, eject".

    CHANGED (2026-10-15, reply style): the prompt is the question color of
    theme.py (cyan). It was bold magenta. Every question to the person has
    that one color. The live line of a chat message goes away before the
    prompt and comes back after the answer, so it never covers a
    question."""
    hold_live()
    _drop_pending_input()
    c = _rich()
    try:
        if c:
            from rich.markup import escape  # noqa: PLC0415

            style = _question_style()
            return c.input(f"[{style}]{escape(prompt)}[/{style}]")
        return input(prompt)
    finally:
        _resume_live()


def _question_style() -> str:
    """The rich style of a question: theme.QUESTION_STYLE, or cyan when
    theme cannot be imported. Added (2026-10-15, reply style)."""
    try:
        import theme  # noqa: PLC0415

        return str(theme.QUESTION_STYLE)
    except Exception:  # noqa: BLE001 - the color is only a display
        return "cyan"


# A chat message of several lines. Added (2026-10-16, multi-line messages).
# Owner, 2026-10-16: "What if i want to do another line? like i want to
# write a code and show it but the code has multiple lines", and "yes, i
# want that alt + enter for a new line that makes sense". Windows Terminal
# and the old console use Alt+Enter for full screen by default, so Ctrl+J
# gives a new line too. Ctrl+J works in every terminal.
MULTILINE_HINT = "Enter sends. Alt+Enter or Ctrl+J starts a new line."
MULTILINE_FAILED = ("The multi-line input stopped ({error}). Each message is "
                    "one line from now on.")
# True after an error inside prompt_toolkit. The later messages then read
# one line with ask().
_MULTILINE_OFF = False
# Ctrl+Z ends the input on Windows, as with input(). Elsewhere it stops the
# program, as in a shell.
_WINDOWS = os.name == "nt"
# The messages of this run, so the up arrow gives an earlier message as the
# console of the old input() did. None until the first message.
_MESSAGE_HISTORY: Any = None
# The color names of rich that prompt_toolkit knows with "ansi" in front.
_ANSI_COLORS = frozenset({
    "black", "red", "green", "yellow", "blue", "magenta", "cyan", "white",
    "gray", "brightblack", "brightred", "brightgreen", "brightyellow",
    "brightblue", "brightmagenta", "brightcyan"})
_TOOLKIT_WORDS = frozenset({"bold", "italic", "underline", "reverse"})


def _tty(stream: Any) -> bool:
    """True when the stream is a terminal."""
    try:
        return bool(stream.isatty())
    except Exception:  # noqa: BLE001 - a closed or fake stream is no terminal
        return False


def _toolkit() -> Any:
    """The prompt_toolkit module of ask_message, or None.

    None when stdin or stdout is not a terminal (a pipe, the mailbox, the
    tests), after an error inside prompt_toolkit, or when prompt_toolkit
    cannot be imported. A pipe never imports prompt_toolkit."""
    if _MULTILINE_OFF or not (_tty(sys.stdin) and _tty(sys.stdout)):
        return None
    try:
        import prompt_toolkit  # noqa: PLC0415
    except Exception:  # noqa: BLE001 - not installed or broken: one line
        return None
    return prompt_toolkit


def multiline_ready() -> bool:
    """True when ask_message reads a message of several lines."""
    return _toolkit() is not None


def multiline_hint() -> None:
    """The one dim line of the keys of a message, for the opening banner of
    a chat. Nothing when ask_message reads one line, because the keys then
    do nothing."""
    if multiline_ready():
        styled(MULTILINE_HINT, "dim")


def _toolkit_style(color: bool | None = None) -> str:
    """The question color of theme.py in the words of prompt_toolkit:
    "cyan" is "ansicyan". Empty on a plain screen, as ask() shows it.
    ``color`` None follows this module (_rich); True or False is the
    choice of the caller's screen."""
    if not (_rich() if color is None else color):
        return ""
    words = []
    for word in _question_style().split():
        name = word.replace("_", "")
        if name in _ANSI_COLORS:
            words.append("ansi" + name)
        elif word in _TOOLKIT_WORDS:
            words.append(word)
    return " ".join(words)


def continuation_indent(width: int, columns: int) -> str:
    """The start of a continuation line: spaces under the start of the
    text. A prompt wider than half of the screen (the [s] question) gives
    no spaces, so each line keeps the width of the screen."""
    return " " * width if 0 < width and 2 * width <= columns else ""


def _message_session(toolkit: Any) -> Any:
    """A prompt_toolkit session for one message. Enter sends it. Alt+Enter
    (Escape then Enter) and Ctrl+J give a new line. The Windows console
    gives Ctrl+J and Ctrl+Enter as Escape then Ctrl+J. No key is bound to
    that pair, so prompt_toolkit drops the Escape, and Ctrl+J gives the new
    line (a test keeps it). A paste keeps its line breaks and does not
    send: the default binding of a bracketed paste, and the paste of the
    Windows console, inserts the text. Tab inserts a tab, as in input(),
    because prompt_toolkit drops it with no completer, and a tab shows as
    spaces, not as "^I". Ctrl+C raises
    KeyboardInterrupt,
    and Ctrl+D in an empty message raises EOFError. On Windows, Ctrl+Z in
    an empty message raises EOFError, as Ctrl+Z and Enter did for
    input()."""
    global _MESSAGE_HISTORY
    from prompt_toolkit.application import get_app  # noqa: PLC0415
    from prompt_toolkit.history import InMemoryHistory  # noqa: PLC0415
    from prompt_toolkit.key_binding import KeyBindings  # noqa: PLC0415
    from prompt_toolkit.layout.processors import TabsProcessor  # noqa: PLC0415

    keys = KeyBindings()

    @keys.add("enter")
    def _send(event: Any) -> None:
        event.current_buffer.validate_and_handle()

    @keys.add("escape", "enter")
    @keys.add("c-j")
    def _new_line(event: Any) -> None:
        event.current_buffer.insert_text("\n")

    @keys.add("tab")
    def _tab(event: Any) -> None:
        event.current_buffer.insert_text("\t")

    if _WINDOWS:
        @keys.add("c-z")
        def _end(event: Any) -> None:
            if not event.current_buffer.text:
                event.app.exit(exception=EOFError)

    def _continuation(width: int, _line: int, _wrap: int) -> str:
        try:
            columns = get_app().output.get_size().columns
        except Exception:  # noqa: BLE001 - the screen width of the os
            columns = shutil.get_terminal_size().columns
        return continuation_indent(width, columns)

    if _MESSAGE_HISTORY is None:
        _MESSAGE_HISTORY = InMemoryHistory()
    return toolkit.PromptSession(
        multiline=True, key_bindings=keys, prompt_continuation=_continuation,
        history=_MESSAGE_HISTORY, reserve_space_for_menu=0,
        enable_suspend=not _WINDOWS,
        input_processors=[TabsProcessor(char1=" ", char2=" ")])


@contextlib.contextmanager
def _toolkit_notes_hidden() -> Any:
    """Hide the two notes of Python that a failed start of prompt_toolkit
    leaves: "Exception ignored in BaseEventLoop.__del__" with its
    traceback, and "coroutine ... was never awaited". asyncio leaves them
    when it cannot make its event loop, for example when every socket is
    refused. The person then sees only the one dim line of ask_message. A
    note of another module still shows."""
    previous = sys.unraisablehook

    def hook(unraisable: Any) -> None:
        module = str(getattr(unraisable.object, "__module__", "") or "")
        if not module.startswith(("asyncio", "prompt_toolkit")):
            previous(unraisable)

    sys.unraisablehook = hook
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", category=RuntimeWarning,
                                    message="coroutine .* was never awaited")
            yield
    finally:
        sys.unraisablehook = previous


def ask_message(prompt: str, *, color: bool | None = None) -> str:
    """One chat message after the prompt. The message can hold several
    lines, and it keeps its line breaks.

    Added (2026-10-16, multi-line messages). Use it only for a free-text
    chat message: the "you> " prompt of the readiness, prep, plan and
    doc-check chats, the "wba> " prompt and the [s] talk. A yes question, a
    card key, a number choice and every other short answer read one line
    with ask().

    On a terminal with prompt_toolkit, Enter sends the message, and
    Alt+Enter, Ctrl+J or a paste give a new line (_message_session). The
    prompt has the question color, as in ask(). Each continuation line
    starts under the start of the text. The live line goes away before the
    prompt and comes back after it, and the keys typed before the question
    go away. These include the keys that prompt_toolkit read with the Enter
    of the last message, for example the later lines of a paste with no
    paste marks. Everywhere else the message is ask(prompt), as before: a pipe,
    the mailbox, the tests, no prompt_toolkit, or an error inside
    prompt_toolkit. That error gives one dim line and no traceback
    (_toolkit_notes_hidden), and the later messages then read one line.
    ``color`` False shows the prompt with no color, as
    the plain screen of the [s] talk does (_toolkit_style)."""
    global _MULTILINE_OFF
    toolkit = _toolkit()
    if toolkit is None:
        return ask(prompt)
    hold_live()
    _drop_pending_input()
    with _toolkit_notes_hidden():
        try:
            from prompt_toolkit.input.typeahead import (  # noqa: PLC0415
                clear_typeahead)

            session = _message_session(toolkit)
            # prompt_toolkit keeps the keys that came in with the Enter of
            # the last message and gives them to the next read. Those keys
            # came before this question, so they go away too.
            clear_typeahead(session.input)
            return session.prompt([(_toolkit_style(color), prompt)])
        except (EOFError, KeyboardInterrupt):
            raise
        except Exception as error:  # noqa: BLE001 - read with ask()
            failure = type(error).__name__
        finally:
            _resume_live()
    _MULTILINE_OFF = True
    styled(MULTILINE_FAILED.format(error=failure), "dim")
    return ask(prompt)


# The width of a reply on the plain screen: the width of the [s] reply lines
# (proposal_review.LINE_LIMIT - 6). Added (2026-10-15, reply style).
REPLY_WIDTH = 93
# The markdown marks of a reply line. Added (2026-10-15, reply style). A
# mark is a mark only with a space after it, so ">15 years: 4,512 people"
# and "#3 is the code" stay as they are.
_FENCE = re.compile(r"^\s{0,3}(?:```|~~~)")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d{1,9}[.)])\s")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")
_BARE_QUOTE = re.compile(r"^(\s{0,3})>(?=\S)")
_HEADING_MARK = re.compile(r"^(\s{0,3})#{1,6} (?=\S)")
_QUOTE_MARK = re.compile(r"^(\s{0,3})> ")
_BOLD_MARK = re.compile(r"\*\*")
_CODE_MARK = re.compile(r"`([^`\n]*)`")


def _printable(line: str) -> str:
    """The line with each control character as one space, as
    proposal_review._terminal_text makes it."""
    return "".join(ch if ch >= " " and ch != "\x7f" else " " for ch in line)


def keep_lines(text: str) -> str:
    """The reply with each of its lines kept as its own line in markdown.

    Added (2026-10-15, reply style). Markdown joins two lines that have no
    blank line between them, so a reply with one fact on each line showed
    as one dense paragraph, and a line after a bullet joined that bullet.
    A blank line now goes between two lines of text. Two items of one list,
    the rows of a table and the lines of a code block stay together. A line
    that starts with ">" and no space, such as ">15 years: 4,512 people", is
    not a quote, so its ">" is escaped."""
    out: list[str] = []
    previous = ""
    fence = False
    table = False
    for line in str(text).split("\n"):
        if fence:
            out.append(line)
            fence = not _FENCE.match(line)
            previous = line
            continue
        line = _BARE_QUOTE.sub(r"\1\\>", line)
        if not line.strip():
            table = False
        elif _TABLE_RULE.match(line) and "|" in line and "|" in previous:
            table = True
        together = (not line.strip() or not previous.strip()
                    or (_ITEM.match(line) and _ITEM.match(previous))
                    or (table and "|" in line)
                    or (line.lstrip().startswith("|")
                        and previous.lstrip().startswith("|")))
        if not together:
            out.append("")
            table = False
        out.append(line)
        fence = bool(_FENCE.match(line))
        previous = line
    return "\n".join(out)


_REPLY_MARKDOWN: dict[str, Any] = {}


def _reply_markdown_class():
    """The markdown renderable of a reply: rich's Markdown, with table
    columns that fold a long word in place of cutting it with an ellipsis.

    Added (2026-10-15, reply style). The owner's rule is no cut on the
    screens ("we don't like trunctation"). A rich without the table
    element of 13.7.1 gets the plain Markdown, because the laptop may have
    a newer rich."""
    if "class" in _REPLY_MARKDOWN:
        return _REPLY_MARKDOWN["class"]
    from rich.markdown import Markdown  # noqa: PLC0415

    chosen = Markdown
    try:
        from rich.markdown import TableElement  # noqa: PLC0415
        from rich.table import Table  # noqa: PLC0415

        class FoldTableElement(TableElement):
            def __rich_console__(self, console, options):
                for part in super().__rich_console__(console, options):
                    if isinstance(part, Table):
                        for column in part.columns:
                            column.overflow = "fold"
                    yield part

        class ReplyMarkdown(Markdown):
            elements = {**Markdown.elements, "table_open": FoldTableElement}

        chosen = ReplyMarkdown
    except Exception:  # noqa: BLE001 - another rich keeps its Markdown
        chosen = Markdown
    _REPLY_MARKDOWN["class"] = chosen
    return chosen


def reply_panel(text: str):
    """The renderable of a model reply: the markdown in a dim panel.

    Added (2026-10-02, conversation reply). The readiness chat, the prep
    chat and the [s] card conversation of harmonization show a reply with
    this one renderer. Owner, 2026-10-02: "I thought i have already fixed
    this with the previous chats where the responses are more formatted
    see readiness and prep chats".

    CHANGED (2026-10-15, reply style): each line of the reply stays its own
    line (keep_lines), and a table folds a long word in place of cutting
    it (_reply_markdown_class)."""
    from rich.panel import Panel  # noqa: PLC0415

    return Panel(_reply_markdown_class()(keep_lines(text)),
                 border_style="dim")


def plain_reply_lines(text: str, width: int = REPLY_WIDTH) -> list[str]:
    """The reply as the plain screen shows it: one paragraph for each line
    of the reply, folded at words to ``width``, with no blank line at the
    two ends.

    Added (2026-10-15, reply style), from card_conversation.reply_lines.
    Control characters become spaces. The marks "**" and the backticks of
    inline code go, and so do "# " and "> " at the start of a line, but a
    mark with no space after it stays (">15 years: 4,512 people"). A folded
    item of a list continues two spaces in. A word longer than the line,
    such as a path, stays whole on its line. The lines of a code block keep
    their characters and are not folded, and each fence line is a blank
    line."""
    lines: list[str] = []
    fence = False
    for raw in str(text).splitlines():
        line = _printable(raw).rstrip()
        if _FENCE.match(line):
            fence = not fence
            lines.append("")
            continue
        if fence:
            lines.append(line)
            continue
        line = _QUOTE_MARK.sub(r"\1", _HEADING_MARK.sub(r"\1", line))
        line = _CODE_MARK.sub(r"\1", _BOLD_MARK.sub("", line)).rstrip()
        indent = "  " if _ITEM.match(line) else ""
        # A word longer than the line, such as a path, stays whole, so it
        # can be copied and a drive alias in it can still be shown as the
        # durable folder (short_paths.durable_screen).
        lines += (textwrap.wrap(line, width=max(int(width), 20),
                                subsequent_indent=indent,
                                break_long_words=False,
                                break_on_hyphens=False)
                  if line.strip() else [""])
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def _plain_width() -> int:
    """REPLY_WIDTH, or the width of a narrower terminal minus one."""
    try:
        if sys.stdout.isatty():
            return max(min(REPLY_WIDTH,
                           shutil.get_terminal_size((100, 24)).columns - 1), 20)
    except Exception:  # noqa: BLE001 - a stream with no terminal
        pass
    return REPLY_WIDTH


def chat_reply(text: str) -> None:
    """A model reply: markdown-rendered in a panel on a terminal.

    CHANGED (2026-10-15, reply style): the plain screen folds the reply at
    words (plain_reply_lines). It printed the raw text, and one line could
    hold 740 characters."""
    hold_live()
    c = _rich()
    if c:
        c.print(reply_panel(text))
    else:
        print()
        for line in plain_reply_lines(text, _plain_width()):
            print(line)
        print()
