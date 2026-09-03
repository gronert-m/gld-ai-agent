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
    answer = confirm(f"  Type yes to {action}: ").strip().lower()
    return answer == "yes"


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
