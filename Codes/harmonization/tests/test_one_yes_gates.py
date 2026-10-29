"""Tests for the one yes rule at the yes questions of harmonization.

Added (2026-10-15, reply style, item 5). Owner, 2026-10-15: "make sure that
yes, y, yeah, yup, etc. is recognized". Each question of this file read
only "yes" (or "y" and "yes") and now calls ui.is_yes: the questionnaire
question, the rebuild question and the retry question of run_start, the
stop question of one variable (section_run.ask_stop), the token question of
the stored comparison and the fetch question of the benchmarks. The plan
page question is in test_harmonize_entry.py. Each test goes both ways: a
yes word goes on, and "no", "nope", "yes no" and the end of input stop.
Every name, count and reason is invented. No model call and no network call
happens.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools as bt  # noqa: E402
import plan_page  # noqa: E402
import resume_scan  # noqa: E402
import run_start  # noqa: E402
import section_run  # noqa: E402
import stored_compare  # noqa: E402
import test_benchmark_tools as tbt  # noqa: E402

YES = ("yes", "y", "Yeah", "yup", "yep", "sure", "ok", "Okay.", "yes please")
NO = ("no", "nope", "yes no", "maybe")


def screen_of(*answers):
    """A plan_page.Screen that keeps its lines and answers from a list;
    no answer left is the end of input (None)."""
    lines: list[str] = []
    queue = list(answers)

    def ask(prompt):
        answer = queue.pop(0) if queue else None
        lines.append(prompt + ("" if answer is None else answer))
        return answer

    return plan_page.Screen(say=lines.append, ask=ask), lines


class TheRunStartQuestionsTests(unittest.TestCase):

    def scan(self):
        stale = SimpleNamespace(text="the payload changed")
        agent = SimpleNamespace(code="DEM", first_stale=lambda: stale,
                                stale_decided=0)
        return SimpleNamespace(stale_agents=lambda: [agent])

    def test_the_rebuild_question(self):
        for word in YES:
            with self.subTest(word=word):
                screen, _ = screen_of(word)
                self.assertTrue(run_start.confirm_rebuild(self.scan(), screen))
        for word in NO + (None,):
            with self.subTest(word=word):
                screen, _ = screen_of(word)
                self.assertFalse(run_start.confirm_rebuild(self.scan(), screen))

    def test_the_questionnaire_question(self):
        held = SimpleNamespace(count=2, pages=12, duplicates=[], folders=[])
        view = SimpleNamespace(listed=False)
        with mock.patch.object(run_start.questionnaire_set, "read_set",
                               lambda _survey: held), \
                mock.patch.object(run_start.document_access, "plan_view",
                                  lambda _survey, _held: view):
            for word in YES:
                with self.subTest(word=word):
                    screen, _ = screen_of(word)
                    self.assertTrue(run_start.confirm_questionnaires(
                        Path("GEO_2024_LFS"), screen))
            for word in NO + (None,):
                with self.subTest(word=word):
                    screen, _ = screen_of(word)
                    self.assertFalse(run_start.confirm_questionnaires(
                        Path("GEO_2024_LFS"), screen))

    def test_the_retry_question(self):
        # CHANGED (2026-10-27, from the comparison to the run): the retry
        # asks no question, because the yes at the start of the run covers
        # it (the owner's answer of 2026-10-26). Every word, a yes or not,
        # gives the agent, and no prompt shows. The test asserted that a
        # word other than yes gave no agent.
        failed = (resume_scan.FailedFind(code="DEM", reason="no submission",
                                         variables=("age",)),)
        with mock.patch.object(run_start.resume_scan, "failed_finds",
                               lambda _survey, _scan: failed):
            for word in YES + NO + ("", None):
                with self.subTest(word=word):
                    screen, lines = screen_of(word)
                    self.assertEqual(frozenset({"DEM"}), run_start.confirm_retry(
                        Path("GEO_2024_LFS"), None, screen))
                    self.assertNotIn(run_start.RETRY_PROMPT, "\n".join(lines))


class TheStopQuestionTests(unittest.TestCase):

    def test_one_open_variable_stops_on_a_yes_word(self):
        for word in YES:
            with self.subTest(word=word):
                screen, _ = screen_of(word)
                self.assertEqual("educat", section_run.ask_stop(screen, ["educat"]))
        for word in NO + ("", None):
            with self.subTest(word=word):
                screen, _ = screen_of(word)
                self.assertIsNone(section_run.ask_stop(screen, ["educat"]))


class TheTokenQuestionTests(unittest.TestCase):

    def test_the_stored_comparison_question(self):
        for word in YES:
            with self.subTest(word=word):
                screen, _ = screen_of(word)
                self.assertTrue(stored_compare.question(screen, 4000))
        for word in NO + ("", None):
            with self.subTest(word=word):
                screen, _ = screen_of(word)
                self.assertFalse(stored_compare.question(screen, 4000))


class TheFetchQuestionTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        bt.clear()
        self.addCleanup(bt.clear)

    def start(self, word):
        survey = tbt.survey_folder(tempfile.mkdtemp(dir=self._tmp.name))
        opener = tbt.Opener(wdi=tbt.FULL_FETCH.wdi,
                            ilostat=tbt.FULL_FETCH.ilostat)
        held = tbt.Lines(word)
        bt.start(survey, held.screen, opener=opener)
        return bt.benchmarks.cache_path(survey).is_file()

    def test_a_yes_word_fetches_and_a_no_does_not(self):
        for word in ("y", "sure", "ok", "yes please"):
            with self.subTest(word=word):
                self.assertTrue(self.start(word), word)
        for word in ("nope", "yes no"):
            with self.subTest(word=word):
                self.assertFalse(self.start(word), word)


if __name__ == "__main__":
    unittest.main()
