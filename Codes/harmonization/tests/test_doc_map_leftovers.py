"""The small changes that waited for the doc map files.

Added (2026-10-17, later list of 2026-10-15). Each change was approved
before; the doc map build makes them because it owns plan_page.py and
document_access.py:

* plan_page.Screen.ask asks in theme.QUESTION_COLOR by default (it was
  bold), and a caller that names another color keeps it;
* the question of document_access (the data-export question) has the
  question color, and ui.is_yes reads its answer;
* plan_page.Screen.reads_terminal is public, and
  card_conversation.terminal_screen reads it in place of the private
  fields ``_reads_input`` and ``_say``.

The resume change of the plan page is tested in test_resume_prompt.py.
Every text is invented. No model call and no network call happens. Each
rule is tested in both directions.
"""
from __future__ import annotations

import inspect
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import document_access  # noqa: E402
import plan_page  # noqa: E402
import test_document_access as access_tests  # noqa: E402
import theme  # noqa: E402

CYAN = "\x1b[36m"
BOLD = "\x1b[1m"


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


class _Pipe(io.StringIO):
    def isatty(self) -> bool:
        return False


def styled(ask):
    with mock.patch.dict(os.environ, {"GLD_PLAIN": "", "GLD_THEME": "",
                                      "GLD_GLYPHS": "unicode"}):
        screen = plan_page.Screen(stream=_Terminal(), ask=ask)
    assert screen.styled
    return screen


class TheDefaultQuestionColorTests(unittest.TestCase):
    def test_the_default_is_the_question_color(self):
        default = inspect.signature(plan_page.Screen.ask).parameters["color"].default
        self.assertEqual(theme.QUESTION_COLOR, default)
        shown: list[str] = []
        screen = styled(lambda prompt: shown.append(prompt) or "yes")
        screen.ask("Type yes to go on: ")
        self.assertTrue(shown[-1].startswith(CYAN), shown[-1])

    def test_a_named_color_stays(self):
        shown: list[str] = []
        screen = styled(lambda prompt: shown.append(prompt) or "yes")
        screen.ask("subnatid1 > ", color="b")
        self.assertTrue(shown[-1].startswith(BOLD), shown[-1])
        self.assertFalse(shown[-1].startswith(CYAN), shown[-1])


class TheExportQuestionTests(unittest.TestCase):
    def test_a_yes_word_is_a_yes_and_the_question_is_cyan(self):
        for answer in ("y", "yes", "Yes.", "sure", "ok"):
            with self.subTest(answer=answer):
                screen = access_tests.FakeScreen([answer])
                self.assertTrue(document_access._yes_no(screen, "Include them? (y/n)"))
                self.assertEqual([theme.QUESTION_COLOR], screen.colors)

    def test_any_other_answer_and_the_end_of_input_are_no(self):
        for answers in (["n"], ["no"], ["nope"], ["yes no"], []):
            with self.subTest(answers=answers):
                screen = access_tests.FakeScreen(answers)
                self.assertFalse(document_access._yes_no(screen, "Include them? (y/n)"))

    def test_an_empty_line_asks_again(self):
        screen = access_tests.FakeScreen(["", "sure"])
        self.assertTrue(document_access._yes_no(screen, "Include them? (y/n)"))
        self.assertEqual(2, len(screen.asked))


class TheTerminalPropertyTests(unittest.TestCase):
    def screen(self, **options):
        options.setdefault("stream", _Terminal())
        with mock.patch.dict(os.environ, {"GLD_PLAIN": "1"}):
            return plan_page.Screen(**options)

    def test_a_run_screen_on_a_terminal_reads_the_terminal(self):
        with mock.patch.object(plan_page.sys, "stdin", _Terminal()):
            screen = self.screen()
            self.assertTrue(screen.reads_terminal)
            self.assertTrue(card_conversation.terminal_screen(screen))

    def test_a_scripted_or_piped_screen_does_not(self):
        with mock.patch.object(plan_page.sys, "stdin", _Terminal()):
            for options in ({"ask": lambda prompt: ""},
                            {"say": lambda line: None},
                            {"stream": _Pipe()}):
                with self.subTest(options=sorted(options)):
                    screen = self.screen(**options)
                    self.assertFalse(screen.reads_terminal)
                    self.assertFalse(card_conversation.terminal_screen(screen))
        with mock.patch.object(plan_page.sys, "stdin", _Pipe()):
            self.assertFalse(self.screen().reads_terminal)

    def test_the_private_fields_alone_no_longer_count(self):
        # An object with the two private fields of before and no property
        # is no terminal screen: terminal_screen reads the property only.
        class Old:
            _reads_input = True
            _say = None
            stream = _Terminal()

        with mock.patch.object(plan_page.sys, "stdin", _Terminal()):
            self.assertFalse(card_conversation.terminal_screen(Old()))
            self.assertFalse(card_conversation.terminal_screen(object()))
        source = inspect.getsource(card_conversation.terminal_screen)
        self.assertNotIn('"_reads_input"', source)
        self.assertNotIn('"_say"', source)


if __name__ == "__main__":
    unittest.main()
