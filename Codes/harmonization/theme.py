"""The styled terminal theme of the review screens (print time only).

The owner approved the mock in "Environment Prepping/
harmonization_theme_mock.md" on 2026-09-23. This module draws that
look. It is a print-time transformer over the plain renderer: the
renderer, the goldens, the log files and the saved cards keep the
plain form.

``themed(text, stream)`` takes one plain rendered text and returns
the themed form. The theme only adds chrome: ANSI colors, the box
header, the cyan section rules, the flag glyph, the bar, and the dim
second key line. It never adds, drops, reorders or truncates a word
of content. Strip the ANSI codes and the added chrome lines, and the
plain text comes back line for line.

The design rules the mock fixes:

* Cyan is structure only: the box header, the section rules, the
  block labels, the case chip. Yellow, green and red keep their
  judgment meanings from ``card.colorize``. The theme never changes
  which lines are red, yellow or green. One exception is chrome by
  the owner's ruling of 2026-09-25: the border of a billable box is
  yellow, because the box asks for a judgment about cost. A stop rule
  stays cyan, and only its "stopped" mark is red.
* The flag carries the glyph, so a flagged card differs in shape: on
  the checker line and on the flags summary.
* The bar answers how much is left. Its counts come from explicit
  arguments, never from a parse of the text. Without the counts, the
  theme leaves the bar out.
* Rare keys sit on a dim second line under the approve row.
* The box and bar characters need a modern console. A pipe, a log,
  GLD_PLAIN, GLD_THEME=plain, --plain, and a console that refuses VT
  processing all get the plain form, byte for byte.

The run screens of the pilot use the chrome builders below: the run
box, the rules, the stop rule, the billable box, ``paint`` and the
three glyph sets. The glyph set follows the console: Windows Terminal
(which sets WT_SESSION) and every other platform get the Unicode set,
the older Windows console gets the code page 437 set, and the plain
form gets words (ok, FAIL, flag). The pilot decides the set one time
and passes it to each child in GLD_GLYPHS.

No model call, no network call and no file write happens here.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import card as card_mod  # noqa: E402

WIDTH = card_mod.WIDTH

# The chrome colors. The judgment colors stay card.colorize's.
_CYAN = "\x1b[36m"
_DIM = "\x1b[2m"
_BOLD = "\x1b[1m"
_RESET = "\x1b[0m"
_YELLOW = card_mod._ANSI_YELLOW
_GREEN = card_mod._ANSI_GREEN
_RED = card_mod._ANSI_RED

# The color tags of the mock: one role for each color.
COLORS = {"c": _CYAN, "y": _YELLOW, "g": _GREEN, "r": _RED,
          "dim": _DIM, "b": _BOLD}

# The three glyph sets of the mock. "unicode" is for Windows Terminal
# and every other platform, "cp437" for the older Windows console,
# and "plain" for a pipe, a log and GLD_PLAIN.
GLYPH_SETS: dict[str, dict[str, str]] = {
    "unicode": {"done": "✓", "fail": "✗", "flag": "⚑", "live": "▶",
                "arrow": "→", "breach": "⚠", "sep": "·",
                "corners": "╭╮╰╯", "hline": "─", "vline": "│",
                "bar_full": "█", "bar_empty": "░"},
    "cp437": {"done": "√", "fail": "x", "flag": "!", "live": "►",
              "arrow": "->", "breach": "!", "sep": "·",
              "corners": "┌┐└┘", "hline": "─", "vline": "│",
              "bar_full": "█", "bar_empty": "░"},
    "plain": {"done": "ok", "fail": "FAIL", "flag": "flag", "live": "",
              "arrow": "->", "breach": "⚠", "sep": ",",
              "corners": "", "hline": "-", "vline": "",
              "bar_full": "#", "bar_empty": "."},
}

GLYPH = "⚑"
BAR_FULL = "█"
BAR_EMPTY = "░"
BAR_SLOTS = 22

# The rare keys, one dim line under the approve row.
SECOND_KEY_LINE = "  [u]ndo last · [p] open the cited page"

# One card header line, as card._header draws it.
_HEADER = re.compile(r"^-- \S+ \d+ of \d+: \S+ -+\[ .+ \]--\[card \d+\]--$")

# One block label line, as card._label draws it.
_LABEL = re.compile(
    r"^(  )(AGENT NOTES|BENCHMARK|CHECKER|LOGIC|MAP|NUMBERS|SOURCE"
    r"|TRANSFORM|UNIVERSE|WHAT)(\s)")

# A table rule line: dashes and spaces only, at least two dashes.
_TABLE_RULE = re.compile(r"^\s+-[-\s]*-\s*$")

# The loop's section lines and summaries.
_SECTION_START = re.compile(r"^reviewing section (\S+) \(\d+ cards?\)$")
_FLAGS_SUMMARY = re.compile(r"^section checker: \d+ flags? \(")
_KEY_ROW = re.compile(r"^  \[a\]pprove")


def enable_vt() -> bool:
    """Enable VT processing once. True when ANSI is safe to print.

    On this platform family (not Windows) the answer is True. On
    Windows the console mode gets ENABLE_VIRTUAL_TERMINAL_PROCESSING
    (0x0004) through ctypes. Any refusal or any exception answers
    False, and the caller stays plain.
    """
    if os.name != "nt":
        return True
    try:
        import ctypes  # noqa: PLC0415

        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def stream_wants(stream: Any) -> bool:
    """True when the stream is a terminal and GLD_PLAIN is not set.

    This check is cheap and runs on every call. ``enable_vt`` is the
    one-time part; ``active`` combines both for the loop start.
    """
    if os.environ.get("GLD_PLAIN", "").strip():
        return False
    if os.environ.get("GLD_THEME", "").strip().casefold() == "plain":
        return False
    try:
        return bool(stream.isatty())
    except Exception:
        return False


def active(stream: Any) -> bool:
    """The one loop-start decision: theme on or plain.

    On for a terminal without GLD_PLAIN whose console takes VT
    processing. Off otherwise. Call it once per session; a failed
    ``enable_vt`` means the whole session stays plain.
    """
    return stream_wants(stream) and enable_vt()


# ---------------------------------------------------------------------------
# the chrome builders (arguments in, styled text out)
# ---------------------------------------------------------------------------


def box(title: str) -> str:
    """The box header, three lines, cyan. ``title`` is chrome the
    caller builds from what it knows, for example the survey name."""
    body = "  " + str(title)
    inner = max(WIDTH - 2, len(body) + 2)
    top = "╔" + "═" * inner + "╗"
    mid = "║" + body.ljust(inner) + "║"
    bottom = "╚" + "═" * inner + "╝"
    return "\n".join(_CYAN + line + _RESET for line in (top, mid, bottom))


def rule(title: str = "") -> str:
    """One cyan section rule, padded to WIDTH. With a title the rule
    reads "── title ──...", without one it is dashes only."""
    head = "── " + str(title) + " " if str(title) else ""
    return _CYAN + head + "─" * max(4, WIDTH - len(head)) + _RESET


def bar(done: Any, of: Any, survey_done: Any = None,
        survey_of: Any = None) -> str:
    """The progress bar line, or the empty string.

    The counts come from the caller's own state, never from a parse
    of the screen text. A missing or unusable count leaves the bar
    (or its survey tail) out.
    """
    if isinstance(done, bool) or isinstance(of, bool):
        return ""
    if not isinstance(done, int) or not isinstance(of, int) or of <= 0:
        return ""
    held = min(max(done, 0), of)
    filled = round(BAR_SLOTS * held / of)
    cells = BAR_FULL * filled + BAR_EMPTY * (BAR_SLOTS - filled)
    line = f"  {_CYAN}[{cells}]{_RESET}  {done} of {of}"
    if (isinstance(survey_done, int) and not isinstance(survey_done, bool)
            and isinstance(survey_of, int)
            and not isinstance(survey_of, bool) and survey_of > 0):
        line += f" {_DIM}·{_RESET} survey {survey_done} of {survey_of}"
    return line


# ---------------------------------------------------------------------------
# the run screens: colors, glyphs, rules and boxes
# ---------------------------------------------------------------------------


def paint(color: str, text: str) -> str:
    """The text in one color of the mock: c (cyan), y (yellow), g
    (green), r (red), dim, or b (bold). An unknown color leaves the
    text as it is."""
    code = COLORS.get(color)
    return f"{code}{text}{_RESET}" if code and text else str(text)


def glyph_set(stream: Any = None) -> str:
    """The glyph set for a stream: "unicode", "cp437" or "plain".

    A stream that stays plain (a pipe, GLD_PLAIN, GLD_THEME=plain)
    gets "plain". Otherwise GLD_GLYPHS decides when the pilot set it.
    Without it, the older Windows console (no WT_SESSION) gets
    "cp437", and every other console gets "unicode".
    """
    if stream is None:
        stream = sys.stdout
    if not stream_wants(stream):
        return "plain"
    named = os.environ.get("GLD_GLYPHS", "").strip().casefold()
    if named in GLYPH_SETS:
        return named
    if os.name == "nt" and not os.environ.get("WT_SESSION"):
        return "cp437"
    return "unicode"


def glyphs(name: str | None = None) -> dict[str, str]:
    """One glyph set by name; the default is ``glyph_set()``."""
    return GLYPH_SETS.get(name or glyph_set(), GLYPH_SETS["plain"])


def plain_rule(title: str = "") -> str:
    """The ASCII rule of the plain form: "-- title ------"."""
    head = "-- " + str(title) + " " if str(title) else ""
    return head + "-" * max(4, WIDTH - len(head))


def plain_box(title: str) -> str:
    """The plain form of the run box: one line, " - " for " · "."""
    return str(title).replace(" · ", " - ")


def stop_rule(title: str, *, by_you: bool = False,
              glyph_set_name: str | None = None) -> str:
    """The rule of a stop block.

    The rule is cyan, and only the "✗ stopped" mark is red. A stop by
    the person reads "✗ stopped by you (Ctrl-C)". The plain form is
    "-- FAIL stopped: title ---".
    """
    marks = glyphs(glyph_set_name)
    mark = marks["fail"] + " stopped" + (" by you" if by_you else "")
    tail = (" " + str(title) if by_you else ": " + str(title)) + " "
    if (glyph_set_name or glyph_set()) == "plain":
        head = "-- " + mark + tail
        return head + "-" * max(4, WIDTH - len(head))
    fill = "─" * max(4, WIDTH - len("── " + mark + tail))
    return (_CYAN + "── " + _RESET + _RED + mark + _RESET
            + _CYAN + tail + fill + _RESET)


def billable_box(title: str, lines: list[str], *,
                 glyph_set_name: str | None = None) -> str:
    """The yellow box of a billable step (the owner's ruling of
    2026-09-25), 68 columns wide.

    The title reads "billable step: <title>". The box holds at most
    three lines; a longer line wraps inside the box. The plain form is
    an ASCII rule with the same title and the same lines under it.
    """
    import textwrap  # noqa: PLC0415

    name = glyph_set_name or glyph_set()
    head = "billable step: " + str(title)
    body: list[str] = []
    for line in lines:
        body += textwrap.wrap(str(line), WIDTH - 4) or [""]
    if name == "plain":
        return "\n".join([plain_rule(head)] + ["  " + line for line in body])
    marks = glyphs(name)
    top_left, top_right, bottom_left, bottom_right = marks["corners"]
    hline, vline = marks["hline"], marks["vline"]
    top = top_left + hline + " " + head + " "
    top += hline * max(1, WIDTH - len(top) - 1) + top_right
    rows = [_YELLOW + top + _RESET]
    for line in body:
        rows.append(_YELLOW + vline + _RESET + " "
                    + line.ljust(WIDTH - 3) + _YELLOW + vline + _RESET)
    rows.append(_YELLOW + bottom_left + hline * (WIDTH - 2)
                + bottom_right + _RESET)
    return "\n".join(rows)


# ---------------------------------------------------------------------------
# the transformer
# ---------------------------------------------------------------------------


def _theme_header(line: str) -> str:
    """The card header: the dash runs and the chips turn cyan. The
    words stay exactly where they are."""
    line = re.sub(r"-{2,}", lambda m: _CYAN + m.group(0) + _RESET, line)
    return re.sub(r"\[ .+? \]|\[card \d+\]",
                  lambda m: _CYAN + m.group(0) + _RESET, line)


def _theme_key_row(line: str) -> str:
    """The approve row: the key letters turn bold, and the rare keys
    land on one added dim line."""
    styled = re.sub(r"\[(a|s|k)\]",
                    lambda m: _BOLD + m.group(0) + _RESET, line)
    return styled + "\n" + _DIM + SECOND_KEY_LINE + _RESET


def _theme_line(line: str) -> str:
    """One plain line to its themed form (one or more lines)."""
    colored = card_mod._colorize_line(line)
    if colored != line:
        # A judgment line. The colorizer owns its color; the theme
        # only adds the glyph to a checker FLAG line, and the rule
        # above the section-complete summary.
        if "FLAG (" in line:
            glyphed = line.replace("FLAG (", GLYPH + " FLAG (", 1)
            return card_mod._colorize_line(glyphed)
        if card_mod._GREEN_LINE.match(line):
            return rule() + "\n" + colored
        return colored
    if _FLAGS_SUMMARY.match(line):
        return card_mod._ANSI_YELLOW + GLYPH + _RESET + " " + line
    if _HEADER.match(line):
        return _theme_header(line)
    matched = _SECTION_START.match(line)
    if matched:
        return rule("section: " + matched.group(1)) + "\n" + line
    matched = _LABEL.match(line)
    if matched:
        return (matched.group(1) + _CYAN + matched.group(2) + _RESET
                + line[len(matched.group(1)) + len(matched.group(2)):])
    if _TABLE_RULE.match(line):
        return _DIM + line + _RESET
    if _KEY_ROW.match(line):
        return _theme_key_row(line)
    if line.startswith("keys: "):
        return _DIM + line + _RESET
    return line


def themed(text: str, stream: Any = None) -> str:
    """The plain text in its themed form, or unchanged.

    A stream that is not a terminal, or GLD_PLAIN, returns the text
    byte for byte. The VT check of ``enable_vt`` is not repeated
    here; the loop runs it once at session start through ``active``.
    """
    if stream is None:
        stream = sys.stdout
    if not stream_wants(stream):
        return text
    return "\n".join(_theme_line(line) for line in text.split("\n"))
