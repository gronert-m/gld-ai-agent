"""Tests for the one color of a question in harmonization.

Added (2026-10-15, reply style, item 4). Owner, 2026-10-15: "they should be
all consistent, when asking spawn agent, there is a color right?... make
sure we do that". plan_page.Screen.ask paints a prompt bold by default, and
the [s] question was cyan. Every question of harmonization now passes
theme.QUESTION_COLOR (cyan): the plan page question, the run start
questions, the stop question, the token question, the card keys and [s].
plan_page.py and document_access.py belong to the doc map build, so their
default and their question stay as they are (the report lists the change).
The plain screen shows the same words with no color. Every text is
invented. No model call and no network call happens.
"""
from __future__ import annotations

import ast
import io
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import harmonize  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import run_start  # noqa: E402
import section_run  # noqa: E402
import stored_compare  # noqa: E402
import theme  # noqa: E402

CYAN = "\x1b[36m"
BOLD = "\x1b[1m"
# The files of the doc map build, which this build does not change.
# CHANGED (2026-10-17, later list): the doc map build gave the question
# color to plan_page.Screen.ask (its default) and to the question of
# document_access, so the scan covers these files now. The set is empty.
DOC_MAP_FILES: set[str] = set()


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def styled_screen(*answers):
    """A styled plan_page.Screen on a fake terminal, with typed answers.
    It keeps each prompt as the screen shows it."""
    shown: list[str] = []
    queue = list(answers)

    def ask(prompt):
        shown.append(prompt)
        return queue.pop(0) if queue else None

    with mock.patch.dict(os.environ, {"GLD_PLAIN": "", "GLD_THEME": "",
                                      "GLD_GLYPHS": "unicode"}):
        screen = plan_page.Screen(stream=_Terminal(), ask=ask)
    assert screen.styled
    return screen, shown


class TheSharedConstantTests(unittest.TestCase):

    def test_the_card_question_and_the_theme_have_one_color(self):
        self.assertEqual(theme.QUESTION_COLOR, card_conversation.QUESTION_COLOR)
        self.assertEqual(theme.QUESTION_COLOR, proposal_review.QUESTION_COLOR)
        self.assertEqual("c", theme.QUESTION_COLOR)


class TheCallSiteTests(unittest.TestCase):
    """Every screen.ask call of harmonization names the question color."""

    def test_every_screen_ask_passes_the_question_color(self):
        missing = []
        for path in sorted(HERE.parent.glob("*.py")):
            if path.name in DOC_MAP_FILES:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "ask"
                        and isinstance(node.func.value, ast.Name)
                        and node.func.value.id == "screen"
                        and not any(k.arg == "color" for k in node.keywords)):
                    missing.append(f"{path.name}:{node.lineno}")
        self.assertEqual([], missing)

    def test_the_scan_finds_a_call_with_no_color(self):
        # The other direction: the scan above sees a call without color.
        node = ast.parse("screen.ask(prompt)").body[0].value
        self.assertFalse(any(k.arg == "color" for k in node.keywords))


class TheStyledQuestionTests(unittest.TestCase):

    def assert_cyan(self, shown, words):
        self.assertTrue(shown, "no question was asked")
        self.assertTrue(shown[-1].startswith(CYAN), shown[-1])
        self.assertIn(words, shown[-1])
        self.assertFalse(shown[-1].startswith(BOLD), shown[-1])

    def test_the_plan_page_question(self):
        screen, shown = styled_screen("yes")
        self.assertEqual("yes", harmonize.ask_until_answer(
            screen, "Type yes to start GEO_2024_LFS: "))
        self.assert_cyan(shown, "Type yes to start GEO_2024_LFS")

    def test_the_rebuild_question(self):
        stale = SimpleNamespace(text="the payload changed")
        agent = SimpleNamespace(code="DEM", first_stale=lambda: stale,
                                stale_decided=0)
        screen, shown = styled_screen("no")
        run_start.confirm_rebuild(SimpleNamespace(stale_agents=lambda: [agent]),
                                  screen)
        self.assert_cyan(shown, run_start.REBUILD_PROMPT.strip())

    def test_the_stop_question(self):
        screen, shown = styled_screen("no")
        section_run.ask_stop(screen, ["educat"])
        self.assert_cyan(shown, "Stop educat?")

    def test_the_token_question(self):
        screen, shown = styled_screen("")
        stored_compare.question(screen, 4000)
        self.assert_cyan(shown, "Type yes to use tokens")

    def test_a_plain_screen_has_no_color(self):
        lines: list[str] = []
        shown: list[str] = []
        screen = plan_page.Screen(say=lines.append,
                                  ask=lambda p: shown.append(p) or "no")
        section_run.ask_stop(screen, ["educat"])
        self.assertTrue(shown)
        self.assertNotIn("\x1b", shown[-1])


if __name__ == "__main__":
    unittest.main()
