"""The terminal theme of the step screens: colors, glyphs, rules, boxes.

The owner approved the look in "Environment Prepping/
harmonization_theme_mock.md" on 2026-09-23 and the billable box on
2026-09-25. The prep screens (prep_screen.py), the questionnaire
encoder and the benchmark fetch print through it.

The design rules:

* Cyan is structure only: the section rules. Yellow, green and red
  keep their judgment meanings. The border of a billable box is
  yellow, because the box asks for a judgment about cost (the owner's
  ruling of 2026-09-25).
* The box and rule characters need a modern console. A pipe, a log,
  GLD_PLAIN, GLD_THEME=plain and a console that refuses VT processing
  all get the plain form.
* The glyph set follows the console: Windows Terminal (which sets
  WT_SESSION) and every other platform get the Unicode set, the older
  Windows console gets the code page 437 set, and the plain form gets
  words (ok, FAIL, flag). GLD_GLYPHS names the set when it is set.

This module moved from Codes/harmonization to Codes/readiness on the
harmonization-2 branch (2026-09-25). The card transformer of the
removed pipeline stayed behind and was removed. Milestone 1 of
harmonization-2 (2026-09-26) brought back the run box (``box`` and
``plain_box``) as it was at c104cea, because the plan page of
``harmonization "<folder>"`` prints it.

No model call, no network call and no file write happens here.
"""
from __future__ import annotations

import os
import sys
from typing import Any

# The width of a rule and of a billable box, in columns. It was the
# card width of the removed pipeline (card.WIDTH), and it stays 68.
WIDTH = 68

# The colors. The judgment colors (yellow, green, red) are the ANSI
# codes that card.colorize used.
_CYAN = "\x1b[36m"
_DIM = "\x1b[2m"
_BOLD = "\x1b[1m"
_RESET = "\x1b[0m"
_YELLOW = "\x1b[33m"
_GREEN = "\x1b[32m"
_RED = "\x1b[31m"

# The color tags of the mock: one role for each color.
# CHANGED (2026-10-01, B4b item 22): "m" (magenta) was the block label of a
# harmonization card (WHAT, SOURCE, UNIVERSE, LOGIC and the others). Owner,
# 2026-10-01: "magenta!".
# CHANGED (2026-10-02, blue labels): "m" is gone. The block labels are the
# cyan "c" of the title box and the rules again, which the console shows as
# blue. Owner, 2026-10-02: "no i like the blue". Only the cards used "m".
# CHANGED (2026-10-02, landing of the screens build): the readiness and
# prep screens paint their title box, block labels and heavy rule with "c"
# too, so the screens and the harmonization cards have one blue. The screens
# build had its own "bl" (ANSI 94), and it is gone. Owner, 2026-10-02: "no i
# like the blue" and "i like how we organized the harmonization console,
# maybe we can align".
COLORS = {"c": _CYAN, "y": _YELLOW, "g": _GREEN, "r": _RED,
          "dim": _DIM, "b": _BOLD}

# The one color of a line that asks the person to type an answer: the
# readiness, prep, plan, run start, card and doc-check questions, the chat
# prompts and the [s] question. QUESTION_COLOR is the tag of paint(), and
# QUESTION_STYLE is the same color as a rich style. Billable boxes, flags and
# warnings keep yellow. Added (2026-10-15, reply style). Owner, 2026-10-15:
# "they should be all consistent, when asking spawn agent, there is a color
# right?... make sure we do that". The [s] question was cyan since
# 2026-10-02 (card_conversation.QUESTION_COLOR).
QUESTION_COLOR = "c"
QUESTION_STYLE = "cyan"

# The three glyph sets of the mock. "unicode" is for Windows Terminal
# and every other platform, "cp437" for the older Windows console,
# and "plain" for a pipe, a log and GLD_PLAIN.
# CHANGED (2026-10-02, screens build): three glyphs of the vertical
# screens: "off" marks NOT RUN, "undo" marks a step that back undid, and
# "heavy" draws the rule before the verdict.
# CHANGED (2026-10-26, screen layout): "bullet" marks a point and "sub"
# marks a point under a point. Owner, 2026-10-26: "use bullet points ...
# and, you know, dashes or whatever ... just to make distinctions across
# different points." The old Windows console cannot print "•", so its set
# uses "∙".
GLYPH_SETS: dict[str, dict[str, str]] = {
    "unicode": {"done": "✓", "fail": "✗", "flag": "⚑", "live": "▶",
                "arrow": "→", "breach": "⚠", "sep": "·",
                "corners": "╭╮╰╯", "hline": "─", "vline": "│",
                "bar_full": "█", "bar_empty": "░",
                "off": "○", "undo": "↩", "heavy": "━",
                "bullet": "•", "sub": "-"},
    "cp437": {"done": "√", "fail": "x", "flag": "!", "live": "►",
              "arrow": "->", "breach": "!", "sep": "·",
              "corners": "┌┐└┘", "hline": "─", "vline": "│",
              "bar_full": "█", "bar_empty": "░",
              "off": "o", "undo": "<", "heavy": "═",
              "bullet": "∙", "sub": "-"},
    "plain": {"done": "ok", "fail": "FAIL", "flag": "flag", "live": "",
              "arrow": "->", "breach": "⚠", "sep": ",",
              "corners": "", "hline": "-", "vline": "",
              "bar_full": "#", "bar_empty": ".",
              "off": "-", "undo": "<-", "heavy": "=",
              "bullet": "*", "sub": "-"},
}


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
# the chrome builders: colors, glyphs, rules and boxes
# ---------------------------------------------------------------------------


def rule(title: str = "") -> str:
    """One cyan section rule, padded to WIDTH. With a title the rule
    reads "── title ──...", without one it is dashes only."""
    head = "── " + str(title) + " " if str(title) else ""
    return _CYAN + head + "─" * max(4, WIDTH - len(head)) + _RESET


def paint(color: str, text: str) -> str:
    """The text in one color of the mock: c (cyan), y (yellow), g
    (green), r (red), dim, or b (bold). An unknown color leaves the text
    as it is."""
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


def box(title: str) -> str:
    """The run box, three lines, cyan. ``title`` is chrome the caller
    builds from what it knows, for example the survey name. The box is
    the one of c104cea.

    CHANGED (2026-10-27, card no cuts): a title with line ends gives one
    row for each line, so a long card title wraps inside the box
    (proposal_review.title_lines). A title of one line gives the box of
    before."""
    bodies = ["  " + line for line in str(title).split("\n")]
    inner = max(WIDTH - 2, *(len(body) + 2 for body in bodies))
    top = "╔" + "═" * inner + "╗"
    rows = ["║" + body.ljust(inner) + "║" for body in bodies]
    bottom = "╚" + "═" * inner + "╝"
    return "\n".join(_CYAN + line + _RESET for line in (top, *rows, bottom))


def plain_box(title: str) -> str:
    """The plain form of the run box: one line, " - " for " · ".

    CHANGED (2026-10-27, card no cuts): a title with line ends keeps its
    lines, as the styled box does."""
    return "\n".join(line.replace(" · ", " - ") for line in str(title).split("\n"))


def billable_box(title: str, lines: list[str], *,
                 glyph_set_name: str | None = None,
                 width: int = WIDTH) -> str:
    """The yellow box of a billable step (the owner's ruling of
    2026-09-25), 68 columns wide.

    The title reads "billable step: <title>". The box holds at most
    three lines; a longer line wraps inside the box. The plain form is
    an ASCII rule with the same title and the same lines under it.

    CHANGED (2026-10-02, screens build): ``width`` sets the width of the
    box. A box inside a block of the vertical screens starts at column 12,
    so it is 56 columns wide and ends at column 68 too.
    """
    import textwrap  # noqa: PLC0415

    width = max(int(width), 30)
    name = glyph_set_name or glyph_set()
    head = "billable step: " + str(title)
    body: list[str] = []
    for line in lines:
        body += textwrap.wrap(str(line), width - 4) or [""]
    if name == "plain":
        rule_line = (plain_rule(head) if width == WIDTH else
                     head + " " + "-" * max(4, width - len(head) - 1))
        return "\n".join([rule_line] + ["  " + line for line in body])
    marks = glyphs(name)
    top_left, top_right, bottom_left, bottom_right = marks["corners"]
    hline, vline = marks["hline"], marks["vline"]
    top = top_left + hline + " " + head + " "
    top += hline * max(1, width - len(top) - 1) + top_right
    rows = [_YELLOW + top + _RESET]
    for line in body:
        rows.append(_YELLOW + vline + _RESET + " "
                    + line.ljust(width - 3) + _YELLOW + vline + _RESET)
    rows.append(_YELLOW + bottom_left + hline * (width - 2)
                + bottom_right + _RESET)
    return "\n".join(rows)
