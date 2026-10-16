"""Tests for the one yes rule (ui.is_yes) and its copies.

Added (2026-10-15, reply style, item 5). Owner, 2026-10-15: "make sure that
yes, y, yeah, yup, etc. is recognized. No need to mention that in the
console". ui.YES_WORDS now holds "sure", "ok", "okay" and "yes please" too.
A module that cannot import ui keeps a copy of the set, and these tests keep
every copy equal to ui.YES_WORDS. Each rule is tested in both directions: a
yes word is a yes at every copy, and "no", "nope", an empty line and "yes
no" stay a no. No model call and no network call happens.
"""
from __future__ import annotations

import builtins
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE.parent, CODES / "tools", CODES / "docreview"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import blocks  # noqa: E402
import child_screen  # noqa: E402
import shortcut  # noqa: E402
import ui  # noqa: E402

# The words that the owner named, and the words of this build.
NAMED = ("yes", "y", "yeah", "yup", "yep", "ye", "yea", "yeh", "yah")
ADDED = ("sure", "ok", "okay", "yes please")
# The forms of a typed yes: case, the end spaces, the end marks, a comma
# and a run of spaces inside.
FORMS = ("YES", "  Yes  ", "Yes.", "y!", "OK", "Okay.", "Sure!",
         "yes, please", "Yes  please", "YES PLEASE.")
# The answers that stay a no.
NOS = ("no", "n", "nope", "", "   ", "yes no", "no yes", "yesterday",
       "ok no", "not ok", "sure not", "maybe", "later", "please",
       "yes please no", "nah", None)


def _no_ui():
    """A block where ``import ui`` fails, as on a machine where
    Codes/readiness is not importable."""
    real = builtins.__import__

    def refuse(name, *args, **kwargs):
        if name == "ui":
            raise ImportError("no ui here (test)")
        return real(name, *args, **kwargs)

    return mock.patch.object(builtins, "__import__", refuse)


class TheYesWordsTests(unittest.TestCase):

    def test_every_named_and_added_word_is_a_yes(self):
        for word in NAMED + ADDED + FORMS:
            with self.subTest(word=word):
                self.assertTrue(ui.is_yes(word), word)

    def test_every_word_of_the_set_is_a_yes(self):
        for word in sorted(ui.YES_WORDS):
            with self.subTest(word=word):
                self.assertTrue(ui.is_yes(word.upper() + "."), word)

    def test_a_no_an_empty_line_and_a_mixed_answer_stay_a_no(self):
        for answer in NOS:
            with self.subTest(answer=answer):
                self.assertFalse(ui.is_yes(answer), answer)


class TheCopiesTests(unittest.TestCase):
    """Each copy of the set is the set, and each fallback path gives the
    same answer as ui.is_yes."""

    def test_the_copies_of_the_set_are_equal(self):
        self.assertEqual(ui.YES_WORDS, child_screen.FALLBACK_YES_WORDS)
        self.assertEqual(ui.YES_WORDS, blocks.FALLBACK_YES_WORDS)

    def check_fallback(self, name, function):
        for answer in NAMED + ADDED + FORMS + NOS:
            with self.subTest(copy=name, answer=answer):
                expected = ui.is_yes(answer)
                with _no_ui():
                    self.assertEqual(expected, bool(function(answer)), answer)

    def test_the_fallback_of_child_screen(self):
        self.check_fallback("child_screen", child_screen.is_yes)

    def test_the_fallback_of_blocks(self):
        self.check_fallback("blocks", blocks._is_yes)

    def test_the_fallback_of_shortcut(self):
        self.check_fallback("shortcut", shortcut._is_yes)

    def test_the_fallback_of_the_tool_registry(self):
        import registry  # noqa: PLC0415

        self.check_fallback("registry", registry._yes)

    def test_the_fallback_of_the_doc_check(self):
        import doc_check  # noqa: PLC0415

        with mock.patch.object(doc_check, "_ui", lambda: None):
            for answer in NAMED + ADDED + FORMS + NOS:
                with self.subTest(answer=answer):
                    self.assertEqual(ui.is_yes(answer),
                                     doc_check._yes(answer), answer)

    def test_the_fallback_path_runs_without_ui(self):
        # The proof that _no_ui() takes ui away: the import fails in it.
        with _no_ui(), self.assertRaises(ImportError):
            import ui as _again  # noqa: F401, PLC0415


class TheGatePromptTests(unittest.TestCase):
    """The words of a question never list the yes words."""

    def test_gate_confirm_asks_type_yes_and_takes_every_word(self):
        for word in ADDED + ("y", "yup"):
            asked: list[str] = []

            def confirm(prompt, word=word):
                asked.append(prompt)
                return word

            with self.subTest(word=word), \
                    mock.patch.object(ui, "confirm_panel", lambda *a: None):
                self.assertTrue(ui.gate_confirm("rename a file", ["x"],
                                                confirm))
                self.assertEqual(["  Type yes to rename a file: "], asked)
        for word in ("no", "nope", "", "yes no"):
            with self.subTest(word=word), \
                    mock.patch.object(ui, "confirm_panel", lambda *a: None):
                self.assertFalse(ui.gate_confirm("rename a file", ["x"],
                                                 lambda _p, w=word: w))


if __name__ == "__main__":
    unittest.main()
