"""Tests for the reply of [s] on each screen.

Added (2026-10-15, reply style, item 2). The styled screen with the
unicode glyphs shows the reply in the dim panel of ui.reply_panel, with each
line of the reply on its own line. The old Windows console (the cp437
glyphs) and the plain screen show the same folded text,
card_conversation.reply_lines, which is ui.plain_reply_lines: the marks "# "
and "> " go, and ">15 years: 4,512 people" stays. Every reply here is
invented. No model call and no network call happens.
"""
from __future__ import annotations

import io
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402

ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
REPLY = ("# Route 1\n"
         "Route 1 (employed, worked) takes 4,512 people.\n"
         "Route 2 (employed, absent) takes 120 people.\n"
         ">15 years: 4,512 people\n"
         "> The questionnaire says so.\n"
         "- a bullet stays\n"
         + "A long invented line about the routes of the card. " * 4)


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def shown(glyphs: str | None) -> list[str]:
    """The reply lines of _show_reply on a styled screen with ``glyphs``,
    or on a plain screen (None), with no color code, no indent and no bar."""
    env = {"GLD_PLAIN": "", "GLD_THEME": "", "GLD_GLYPHS": glyphs or ""}
    stream = _Terminal() if glyphs else io.StringIO()
    with mock.patch.dict(os.environ, env):
        screen = plan_page.Screen(stream=stream, plain=glyphs is None,
                                  clock=lambda: "11:23:45")
        card_conversation._show_reply(screen, REPLY)
    lines = []
    for line in stream.getvalue().splitlines()[1:]:
        line = ESCAPE.sub("", line)
        line = re.sub(r"^(?:\d\d:\d\d:\d\d )?\s*│ ?", "", line)
        lines.append(line.rstrip())
    return lines


class TheReplyOnEachScreenTests(unittest.TestCase):

    def test_the_old_windows_console_shows_the_plain_text(self):
        old = shown("cp437")
        self.assertEqual(old, shown(None))
        self.assertEqual(card_conversation.reply_lines(REPLY), old)
        self.assertEqual("Route 1", old[0])
        self.assertIn(">15 years: 4,512 people", old)
        self.assertIn("The questionnaire says so.", old)
        self.assertFalse(any(line.startswith("# ") for line in old))
        self.assertTrue(all(len(line) <= proposal_review.LINE_LIMIT - 6
                            for line in old))

    def test_the_unicode_screen_shows_each_line_in_the_panel(self):
        lines = card_conversation.panel_lines(REPLY, proposal_review.LINE_LIMIT - 4)
        rows = [ESCAPE.sub("", line).strip("│ ").rstrip() for line in lines]
        for fact in ("Route 1 (employed, worked) takes 4,512 people.",
                     "Route 2 (employed, absent) takes 120 people.",
                     ">15 years: 4,512 people"):
            self.assertIn(fact, rows)

    def test_reply_lines_is_the_shared_plain_method(self):
        import ui  # noqa: PLC0415

        self.assertEqual(ui.plain_reply_lines(REPLY, proposal_review.LINE_LIMIT - 6),
                         card_conversation.reply_lines(REPLY))
        self.assertEqual([], card_conversation.reply_lines(
            card_conversation.FINISHED))


if __name__ == "__main__":
    unittest.main()
