"""Tests for the one color of a question to the person (theme.py).

Added (2026-10-15, reply style, item 4). Owner, 2026-10-15: "they should be
all consistent, when asking spawn agent, there is a color right?... make
sure we do that". Every line that asks the person to type an answer has
theme.QUESTION_COLOR (cyan): the chat prompts of ui.ask, the prompts of the
readiness screens (child_screen.Screen.ask and blocks.Blocks) and, in
Codes/harmonization/tests/test_question_color.py, the questions of the plan
page, the run start, the cards and [s]. A plain screen shows the same words
with no color. Billable boxes and flags keep yellow. Every text is invented.
No model call and no network call happens.
"""
from __future__ import annotations

import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import blocks  # noqa: E402
import child_screen  # noqa: E402
import theme  # noqa: E402
import ui  # noqa: E402

CYAN = "\x1b[36m"
YELLOW = "\x1b[33m"
BOLD = "\x1b[1m"
STYLED = {"GLD_PLAIN": "", "GLD_THEME": "", "GLD_GLYPHS": "unicode"}


class _Terminal(io.StringIO):
    """A captured stream that says it is a terminal."""

    def isatty(self) -> bool:
        return True


class TheConstantTests(unittest.TestCase):

    def test_the_question_color_is_cyan(self):
        self.assertEqual("c", theme.QUESTION_COLOR)
        self.assertEqual("cyan", theme.QUESTION_STYLE)
        self.assertEqual(CYAN + "q" + "\x1b[0m",
                         theme.paint(theme.QUESTION_COLOR, "q"))

    def test_a_billable_box_keeps_yellow(self):
        box = theme.billable_box("title", ["one line"],
                                 glyph_set_name="unicode")
        self.assertTrue(box.startswith(YELLOW), box)
        self.assertNotIn(CYAN, box)


class TheChatPromptTests(unittest.TestCase):

    def test_ui_ask_paints_the_prompt_cyan(self):
        try:
            from rich.console import Console  # noqa: PLC0415
        except ImportError:
            self.skipTest("rich is needed")
        buffer = io.StringIO()
        console = Console(file=buffer, force_terminal=True, width=80,
                          color_system="standard", highlight=False)
        with mock.patch.object(ui, "_console", console), \
                mock.patch("builtins.input", lambda *a: "yes"):
            self.assertEqual("yes", ui.ask("you> "))
        shown = buffer.getvalue()
        self.assertIn(CYAN + "you> ", shown)
        self.assertNotIn("\x1b[1;35m", shown)  # the bold magenta of before

    def test_a_plain_ui_ask_has_no_color(self):
        asked = []
        with mock.patch.object(ui, "_console", False), \
                mock.patch("builtins.input",
                           lambda prompt="": asked.append(prompt) or "no"):
            self.assertEqual("no", ui.ask("you> "))
        self.assertEqual(["you> "], asked)


class TheScreenPromptTests(unittest.TestCase):

    def test_the_child_screen_question_is_cyan(self):
        asked: list[str] = []
        with mock.patch.dict(os.environ, STYLED):
            screen = child_screen.Screen(_Terminal())
            self.assertTrue(screen.styled)
            screen.ask("Type yes to run it (Enter skips): ",
                       lambda shown: asked.append(shown) or "")
        self.assertIn(CYAN + "Type yes to run it", asked[0])
        self.assertNotIn(BOLD + "Type yes", asked[0])

    def test_the_block_prompt_is_cyan_and_no_longer_yellow(self):
        asked: list[str] = []
        with mock.patch.dict(os.environ, STYLED):
            view = blocks.Blocks(child_screen.Screen(_Terminal()),
                                 ask=lambda shown: asked.append(shown) or "y")
            self.assertEqual("y", view.prompt("Type yes to run it (Enter skips):",
                                              back=False))
        self.assertIn(CYAN + "Type yes to run it", asked[0])
        self.assertNotIn(YELLOW + "Type yes", asked[0])

    def test_the_plain_prompts_hold_the_same_words_and_no_color(self):
        asked: list[str] = []
        with mock.patch.dict(os.environ, {"GLD_PLAIN": "1"}):
            screen = child_screen.Screen(io.StringIO())
            screen.ask("Type yes to run it (Enter skips): ",
                       lambda shown: asked.append(shown) or "")
            view = blocks.Blocks(child_screen.Screen(io.StringIO()),
                                 ask=lambda shown: asked.append(shown) or "")
            view.prompt("Type yes to run it (Enter skips):", back=False)
        for shown in asked:
            self.assertNotIn("\x1b", shown)
            self.assertIn("Type yes to run it (Enter skips):", shown)


if __name__ == "__main__":
    unittest.main()
