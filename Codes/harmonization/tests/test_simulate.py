"""Tests for the simulator: one headless end-to-end run with a
scripted keyboard, a socket guard that proves no network call, the
gate and the banners on screen, and the scratch-only footprint.

The fidelity step inside the run uses real Stata when this machine
has one, and the in-process fake otherwise; the test accepts both and
asserts that the run says which it used.
"""
from __future__ import annotations

import contextlib
import io
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import simulate  # noqa: E402


class _NoNetwork:
    """A socket constructor that refuses every call."""

    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("the simulator opened a network socket")


class Keyboard:
    def __init__(self, answers: list[str], out: io.StringIO) -> None:
        self.answers = list(answers)
        self.out = out

    def __call__(self, prompt: str) -> str:
        self.out.write(prompt + "\n")
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)


def run_simulation(scratch: Path, answers: list[str],
                   opener=None) -> tuple[dict, str]:
    out = io.StringIO()
    keys = Keyboard(answers, out)
    with contextlib.redirect_stdout(out):
        result = simulate.run(scratch, review_ask=keys,
                              review_opener=opener, stream=out)
    return result, out.getvalue()


class TestSimulator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.scratch = Path(cls._tmp.name) / "simulation"
        cls.cwd_before = os.getcwd()
        cls.outside = Path(cls._tmp.name) / "outside-cwd"
        cls.outside.mkdir()
        os.chdir(cls.outside)
        held = socket.socket
        socket.socket = _NoNetwork
        cls.opened = []
        try:
            # The review keys press p on the lstatus card, whose SOURCE
            # rows point into the two different questionnaires. The
            # fake opener records the file the key opens.
            cls.result, cls.screen = run_simulation(
                cls.scratch,
                ["a", "k", "y", "a", "s exclude persons under 15",
                 "a", "a", "p", "a"], opener=cls.opened.append)
        finally:
            socket.socket = held
            os.chdir(cls.cwd_before)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_banner_says_what_is_real_and_what_is_scripted(self):
        self.assertIn("SIMULATED: scripted model, real engine,",
                      self.screen)
        self.assertIn("no call leaves this machine.", self.screen)

    def test_the_run_says_which_fidelity_it_used(self):
        self.assertIn(self.result["fidelity"], ("stata", "fake"))
        if self.result["fidelity"] == "stata":
            self.assertIn("fidelity: real Stata", self.screen)
        else:
            self.assertIn("fidelity: the in-process fake", self.screen)

    def test_the_gate_fires_once_for_the_missing_weight(self):
        # CHANGED (2026-09-25): the mock (screen 7) prints the red flag
        # line "The variable weight is not available in the data." in
        # place of "RED: the variable weight ...".
        self.assertEqual(
            self.screen.count("The variable weight is not available in "
                              "the data."), 1)
        self.assertIn("Type the waiver reason:", self.screen)

    def test_the_consents_show_with_simulated_answers(self):
        # CHANGED (2026-09-25): each billable step shows the box of the
        # mock (section 18) with "billable step: ..." in its title, in
        # place of the sentence "The calls are BILLABLE.".
        self.assertIn("billable step: encode the questionnaire", self.screen)
        self.assertIn("billable step: find the sources of section labor",
                      self.screen)
        self.assertNotIn("BILLABLE", self.screen)
        self.assertIn("yes   [simulated]", self.screen)

    def test_the_screen_holds_at_least_three_cards(self):
        headers = [line for line in self.screen.split("\n")
                   if line.startswith("-- ") and "]--[card " in line]
        self.assertGreaterEqual(len(set(headers)), 3)

    def test_the_review_loop_really_ran(self):
        # CHANGED (2026-09-25): the mock's section line and approve
        # line (section 9.2). The counts are the approved counts of the
        # section and of the run. The labor source list of the
        # simulation names 4 variables, so labor has 4 and the run 6.
        self.assertIn("ok    demography: 2 of 2 approved", self.screen)
        self.assertIn("approved -> template  (labor 1 of 4; "
                      "total 3 of 6)", self.screen)
        self.assertIn("re-run after your note: exclude persons "
                      "under 15", self.screen)
        self.assertIn("flag cleared", self.screen)
        self.assertEqual(self.result["review"]["approved"], 5)

    def test_p_opens_the_right_document_for_a_mixed_source_card(self):
        # The lstatus card's first SOURCE row cites the Demographic
        # form, so [p] must open that document's page, not the Main
        # form's.
        self.assertEqual(1, len(self.opened))
        opened = Path(self.opened[0])
        self.assertEqual(
            f"{simulate.DEMOGRAPHIC_SLUG}-page-001.pdf", opened.name)
        self.assertTrue(opened.is_file())
        self.assertTrue(opened.read_bytes().startswith(b"%PDF"))

    def test_the_two_questionnaires_are_both_encoded(self):
        import question_index  # noqa: PLC0415

        survey = self.scratch / simulate.SURVEY_ID
        indexes = question_index.load_indexes(survey)
        self.assertEqual({simulate.DEMOGRAPHIC_SLUG, simulate.MAIN_SLUG},
                         set(indexes))
        manifest = (survey / "Work" / "harmonization"
                    / question_index.INDEX_DIRNAME
                    / question_index.MANIFEST_NAME)
        self.assertTrue(manifest.is_file())

    def test_nothing_lands_outside_the_scratch_folder(self):
        self.assertEqual(list(self.outside.iterdir()), [],
                         "the run wrote into its working directory")
        self.assertTrue((self.scratch / simulate.SURVEY_ID).is_dir())

    def test_the_screen_stays_plain_without_a_terminal(self):
        self.assertNotIn("\x1b", self.screen)


class TestRerun(unittest.TestCase):
    def test_rerunning_resets_the_scratch(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp) / "simulation"
            _, first = run_simulation(scratch, ["a"])
            result, second = run_simulation(scratch, ["a", "a", "a",
                                                      "a", "a"])
            # CHANGED (2026-09-25): the mock's box line and section
            # frame. A reset scratch starts a fresh review, so the box
            # says "starting" and not "resuming".
            self.assertIn("GLD HARMONIZATION - SIM_2026_LFS - starting",
                          second)
            self.assertNotIn("SIM_2026_LFS - resuming", second)
            self.assertIn("-- section 1 of 2: demography, your review",
                          second)
            self.assertEqual(result["review"]["approved"], 5)


if __name__ == "__main__":
    unittest.main()
