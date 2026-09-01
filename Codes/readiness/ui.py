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

import os
import sys
from typing import Any

_console = None  # None = undecided, False = plain mode decided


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

            _console = Console()
        except Exception:
            _console = False
            return None
    return _console or None


def force_plain() -> None:
    global _console
    _console = False


def banner(text: str) -> None:
    c = _rich()
    if c:
        from rich.panel import Panel  # noqa: PLC0415

        c.print(Panel.fit(f"[bold]{text}[/bold]", border_style="cyan"))
    else:
        print(text)


def step(title: str) -> None:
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
    print(text)


def good(text: str) -> None:
    c = _rich()
    if c:
        c.print(f"[green]{text}[/green]")
    else:
        print(text)


def warn(text: str) -> None:
    c = _rich()
    if c:
        c.print(f"[yellow]{text}[/yellow]")
    else:
        print(text)


# How each outcome is drawn. The marker WORD is what plain mode prints, so a
# reader without colour loses nothing; the style only adds colour on top.
MARKS = {
    "ok": "green",
    "warn": "yellow",
    "skip": "dim",
    "FAIL": "bold red",
}
# The order that decides a row's marker when its sub-lines disagree with it.
# A row is only as good as the worst thing under it, so a green "ok" can
# never sit on top of a held-back file.
_SEVERITY = ["ok", "skip", "warn", "FAIL"]


def worst(*marks: str) -> str:
    """The most severe of the markers given. Empty means ok."""
    seen = [m for m in marks if m in _SEVERITY]
    if not seen:
        return "ok"
    return max(seen, key=_SEVERITY.index)


def step_table(rows: list[tuple[str, str, str, str]]) -> None:
    """The run's status board: one row per step.

    Each row is ``(mark, step, finding, elapsed)``. The mark is one of
    ``ok``, ``warn``, ``skip`` or ``FAIL`` and sits in the left column so the
    whole run reads vertically without reading the words.
    """
    c = _rich()
    if c:
        from rich import box  # noqa: PLC0415
        from rich.table import Table  # noqa: PLC0415

        table = Table(box=box.SIMPLE_HEAD, pad_edge=False, expand=False,
                      padding=(0, 1))
        table.add_column("", width=4, no_wrap=True)
        table.add_column("step", style="bold", width=21, no_wrap=True)
        # One step is one row. A finding too long for the line is cut here
        # and stated in full in that step's own table below, so the board
        # never grows a second line per step.
        table.add_column("what it found", overflow="ellipsis", no_wrap=True)
        table.add_column("time", justify="right", width=6, style="dim")
        for mark, name, finding, elapsed in rows:
            style = MARKS.get(mark, "")
            table.add_row(f"[{style}]{mark}[/{style}]" if style else mark,
                          name, _one_line(finding), elapsed)
        c.print(table)
        return
    print()
    print(f"{'':4} {'step':22} what it found")
    for mark, name, finding, elapsed in rows:
        tail = f"  {elapsed}" if elapsed else ""
        print(f"{mark:4} {name:22} {_one_line(finding)}{tail}")


def detail_table(title: str, columns: list[str], rows: list[list[str]],
                 justify: dict[str, str] | None = None) -> None:
    """One table under a step, for the detail a count cannot carry.

    Plain mode prints the same cells, aligned with spaces and no box-drawing
    characters, because a captured run must stay ASCII.
    """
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
    print()
    print(title)
    widths = [max(len(str(columns[i])),
                  *(len(str(r[i])) for r in rows)) for i in range(len(columns))]
    header = "  ".join(str(columns[i]).ljust(widths[i])
                       for i in range(len(columns)))
    print("  " + header.rstrip())
    print("  " + "  ".join("-" * w for w in widths))
    for row in rows:
        cells = []
        for i in range(len(columns)):
            text = str(row[i])
            cells.append(text.rjust(widths[i])
                         if justify.get(columns[i]) == "right"
                         else text.ljust(widths[i]))
        print("  " + "  ".join(cells).rstrip())


def counts_table(title: str, counts: list[tuple[str, int, bool]]) -> None:
    """A block of named counts, two per line.

    Each entry is ``(name, value, is_a_finding)``. Only a count whose
    non-zero value means WORK TO DO is flagged. Flagging every non-zero
    would put a ``!`` next to "names in total", and a marker that fires on
    good news teaches the reader to ignore it.

    The ``!`` is a CHARACTER, not a colour, so a piped or captured run keeps
    the same warning a person sees on the terminal.
    """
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
    styles = {"ready": "green", "needs_human": "yellow", "not_ready": "red"}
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


def ask(prompt: str) -> str:
    c = _rich()
    if c:
        return c.input(f"[bold magenta]{prompt}[/bold magenta]")
    return input(prompt)


def chat_reply(text: str) -> None:
    """A model reply: markdown-rendered in a panel on a terminal."""
    c = _rich()
    if c:
        from rich.markdown import Markdown  # noqa: PLC0415
        from rich.panel import Panel  # noqa: PLC0415

        c.print(Panel(Markdown(text), border_style="dim"))
    else:
        print(f"\n{text}\n")
