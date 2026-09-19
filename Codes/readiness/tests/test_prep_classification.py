#!/usr/bin/env python3
"""Tests for the dataset classification step inside harmonization-prep.

The step itself is tested in Codes/assembly/tests. These tests cover the
wiring: the consent shape, the board row, and the run that prints the
table on the real screen. No model and no network: a fake adapter answers
every call, and a test that expects no call hands over an adapter that
raises if it is reached.
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "assembly"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "assembly" / "tests"))

import classification_fixtures as fixtures  # noqa: E402
import dataset_classification as dc  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402


ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "educ.dta", "classification": "educ",
     "concepts": ["years of education", "education level",
                  "current school attendance", "vocational training",
                  "household and person keys"],
     "note": "The education module."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "hh.dta", "classification": "demog household-only",
     "concepts": ["sampling design", "household weight", "area of residence",
                  "household size", "household income"],
     "note": "One row per household, with the sampling design."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "persons_feb.dta", "classification": "labor february-only",
     "concepts": ["labor status", "secondary activities", "age", "sex",
                  "wage payment"],
     "note": "The labor module for February."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "persons_jan.dta", "classification": "labor january-only",
     "concepts": ["labor status", "secondary activities", "age", "sex",
                  "wage payment"],
     "note": "The labor module for January."},
]}


class FakeOutcome:
    def __init__(self, obj, valid=True, errors=()):
        self.obj = obj
        self.valid = valid
        self.errors = tuple(errors)


class FakeAdapter:
    def __init__(self, obj=None):
        self.obj = obj if obj is not None else ANSWER
        self.calls = 0

    def classify(self, packet):
        self.calls += 1
        return FakeOutcome(json.loads(json.dumps(self.obj)))

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


class RefusingAdapter:
    """The same model as FakeAdapter, and it refuses to be called.

    The attribution matches on purpose. The cache key carries the model
    id, so a different id would be a different question and a legitimate
    second call; a test about the cache has to hold the model still.
    """

    def classify(self, packet):
        raise AssertionError("no model call was allowed here")

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


class TestThePlan(unittest.TestCase):
    """Pure. No survey, no model, no terminal."""

    def plan(self, **kwargs):
        options = {"enabled": True, "explicit": False, "backend": "anthropic",
                   "datasets": 4}
        options.update(kwargs)
        return prep.classification_plan(**options)

    def test_the_default_asks_because_the_call_is_billable(self):
        action, lines, _ = self.plan()
        self.assertEqual("ask", action)
        self.assertTrue(any("BILLABLE" in line for line in lines))

    def test_the_flag_is_the_consent_so_it_does_not_ask(self):
        self.assertEqual("run", self.plan(explicit=True)[0])

    def test_no_classify_skips_and_names_its_own_flag(self):
        action, lines, short = self.plan(enabled=False)
        self.assertEqual("skip", action)
        self.assertIn("--no-classify", short)
        self.assertIn("--no-classify", lines[0])

    def test_no_backend_skips(self):
        action, _, short = self.plan(backend=None)
        self.assertEqual("skip", action)
        self.assertEqual("no model backend", short)

    def test_no_dataset_skips_and_asks_nothing(self):
        action, _, short = self.plan(datasets=0)
        self.assertEqual("skip", action)
        self.assertIn("no .dta", short)

    def test_the_plan_says_one_call_covers_the_whole_survey(self):
        _, lines, _ = self.plan()
        self.assertTrue(any("ONE call for the whole survey" in line
                            for line in lines))

    def test_the_plan_says_no_data_value_is_sent(self):
        _, lines, _ = self.plan()
        self.assertTrue(any("No data value is sent" in line for line in lines))

    def test_the_plan_names_the_worst_case_cost(self):
        """One call is the question. A reply the schema refuses costs a
        second, so the box must say two before a person approves it."""
        _, lines, _ = self.plan()
        text = " ".join(lines)
        self.assertIn("repair", text)
        # The box must state the worst case the adapter can spend: two
        # repair rounds, each sent up to three times on a transport
        # failure. "at most two calls" understated it.
        self.assertIn("six sends", text)
        self.assertNotIn("at most two", text)

    def test_the_plan_says_a_repeat_run_is_free(self):
        _, lines, _ = self.plan()
        self.assertTrue(any("costs nothing" in line for line in lines))


class TestTheBoardRow(unittest.TestCase):
    """Pure. One row, one mark, from the result the step returns."""

    def test_a_clean_run_is_ok_and_names_the_master(self):
        mark, finding = prep.classification_row({
            "status": "classified", "rows": [1, 2, 3, 4],
            "master": "persons_jan.dta", "review_reason": ""})
        self.assertEqual("ok", mark)
        self.assertIn("persons_jan.dta", finding)
        self.assertIn("4 dataset(s)", finding)

    def test_a_word_outside_the_vocabulary_makes_it_review(self):
        mark, finding = prep.classification_row({
            "status": "classified", "rows": [1], "master": "a.dta",
            "review_reason": "1 word(s) outside the vocabulary: fishing"})
        self.assertEqual("review", mark)
        self.assertIn("fishing", finding)

    def test_a_cached_answer_says_it_cost_nothing(self):
        _, finding = prep.classification_row({
            "status": "classified", "rows": [1], "master": "a.dta",
            "review_reason": "", "cache_hits": 1})
        self.assertIn("no call", finding)

    def test_no_dataset_is_a_skip(self):
        self.assertEqual("skip", prep.classification_row(
            {"status": "no_datasets"})[0])

    def test_every_failure_is_a_fail(self):
        for status in ("model_call_failed", "model_output_invalid",
                       "answer_refused"):
            with self.subTest(status=status):
                mark, _ = prep.classification_row(
                    {"status": status, "errors": ["because"]})
                self.assertEqual("FAIL", mark)


class TestTheRun(unittest.TestCase):
    """The whole command line against the four-dataset fixture."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.survey = fixtures.build(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def setUp(self):
        # CHANGED (2026-09-19, one folder for prep). The classification
        # table and its kept answers are in the prep folder,
        # Work/harmonization-prep, where they were in
        # Work/harmonization-readiness/metadata. Every assertion on
        # self.metadata reads that folder now.
        self.metadata = self.survey / "Work" / prep.PREP_DIRNAME
        for name in dc.OUTPUT_NAMES + (dc.CACHE_NAME,):
            (self.metadata / name).unlink(missing_ok=True)

    def run_prep(self, extra: list[str], adapter=None, backend="fake",
                 answer=None):
        adapter = adapter or FakeAdapter(answer)
        output = io.StringIO()
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value=backend), \
                mock.patch.object(dc, "build_adapter",
                                  side_effect=lambda which: adapter), \
                mock.patch.object(prep.ui, "ask",
                                  side_effect=AssertionError("no keyboard")), \
                contextlib.redirect_stdout(output):
            # --no-profile (2026-09-19): the profile question comes
            # before this step, and these tests are about the
            # classification. The fixture's datasets carry their labels,
            # so the label gate lets the run through.
            code = prep.main([str(self.survey), "--force", "--no-labels",
                              "--no-profile",
                              "--no-chat", "--no-install", "--no-short-paths",
                              # The assembly step runs after this one and
                              # asks its own question. These tests are
                              # about the classification step, and a run
                              # with no keyboard must not answer for it.
                              "--no-assemble", *extra])
        return code, output.getvalue(), adapter

    def test_the_flag_runs_the_step_and_prints_the_table(self):
        code, screen, adapter = self.run_prep(["--classify-live"])
        self.assertEqual(0, code)
        self.assertEqual(1, adapter.calls)
        self.assertIn("dataset classification", screen)
        for column in ("dataset", "classification", "position", "note"):
            self.assertIn(column, screen)
        self.assertIn("persons_jan.dta", screen)
        self.assertIn("[4]", screen)
        self.assertIn("It is the master because", screen)

    def test_the_step_lands_on_the_board_before_the_summary_ends(self):
        _, screen, _ = self.run_prep(["--classify-live"])
        board = screen.split("=== summary ===", 1)[1]
        self.assertIn("dataset classification", board)
        self.assertIn("master persons_jan.dta", board)

    def test_both_files_are_written_beside_the_other_prep_outputs(self):
        self.run_prep(["--classify-live"])
        for name in dc.OUTPUT_NAMES:
            self.assertTrue((self.metadata / name).is_file(), name)
        data = json.loads((self.metadata / dc.JSON_NAME).read_text())
        self.assertEqual("persons_jan.dta", data["master"])

    def test_no_classify_makes_no_call_and_says_so(self):
        code, screen, _ = self.run_prep(["--no-classify"],
                                        adapter=RefusingAdapter())
        self.assertEqual(0, code)
        self.assertIn("--no-classify was given", screen)
        self.assertFalse((self.metadata / dc.JSON_NAME).exists())

    def test_no_backend_skips_without_asking(self):
        code, screen, _ = self.run_prep([], adapter=RefusingAdapter(),
                                        backend=None)
        self.assertEqual(0, code)
        self.assertIn("no model backend", screen)

    def test_the_flag_with_no_backend_is_a_failed_step(self):
        code, screen, _ = self.run_prep(["--classify-live"],
                                        adapter=RefusingAdapter(),
                                        backend=None)
        self.assertEqual(1, code)
        self.assertIn("dataset classification", screen)

    def test_the_second_run_makes_no_call_and_says_it_cost_nothing(self):
        _, _, first = self.run_prep(["--classify-live"])
        code, screen, second = self.run_prep(["--classify-live"],
                                             adapter=RefusingAdapter())
        self.assertEqual(1, first.calls)
        self.assertEqual(0, code)
        self.assertIn("came from the cache", screen)
        self.assertIn("from the cache, no call", screen)

    def test_an_answer_about_the_wrong_files_fails_the_run(self):
        wrong = {"datasets": [dict(ANSWER["datasets"][0], file="ghost.dta")]}
        code, screen, _ = self.run_prep(["--classify-live"], answer=wrong)
        self.assertEqual(1, code)
        self.assertIn("ghost.dta", screen)
        self.assertIn("does not hold", screen)

    def test_a_broken_module_is_one_row_and_never_a_crash(self):
        with mock.patch.object(prep, "classification_module",
                               return_value=None):
            code, screen, _ = self.run_prep(["--classify-live"],
                                            adapter=RefusingAdapter())
        self.assertEqual(1, code)
        self.assertIn("could not be imported", screen)

    def test_a_skipped_step_removes_the_table_an_earlier_run_wrote(self):
        """The files are NOT cleared before this test runs its second
        command. A report from an earlier run reads as today's table, and
        it can name datasets the survey no longer holds."""
        self.run_prep(["--classify-live"])
        self.assertTrue((self.metadata / dc.JSON_NAME).is_file())
        stata = fixtures.stata_dir(self.survey)
        extra = stata / "zz_new_module.dta"
        shutil.copy(stata / "educ.dta", extra)
        try:
            code, _, _ = self.run_prep(["--no-classify"],
                                       adapter=RefusingAdapter())
        finally:
            extra.unlink(missing_ok=True)
        self.assertEqual(0, code)
        for name in dc.OUTPUT_NAMES:
            self.assertFalse((self.metadata / name).exists(), name)
        self.assertTrue((self.metadata / dc.CACHE_NAME).is_file(),
                        "the answer cache is money already spent and stays")

    def test_a_declined_step_removes_the_table_an_earlier_run_wrote(self):
        self.run_prep(["--classify-live"])
        self.assertTrue((self.metadata / dc.MD_NAME).is_file())
        with mock.patch.object(prep, "step_consent", return_value=False):
            code, _, _ = self.run_prep([], adapter=RefusingAdapter())
        self.assertEqual(0, code)
        for name in dc.OUTPUT_NAMES:
            self.assertFalse((self.metadata / name).exists(), name)

    def test_a_broken_module_removes_the_table_an_earlier_run_wrote(self):
        """The removal happens before the module is imported, so a broken
        environment cannot leave yesterday's table standing."""
        self.run_prep(["--classify-live"])
        with mock.patch.object(prep, "classification_module",
                               return_value=None):
            self.run_prep(["--classify-live"], adapter=RefusingAdapter())
        for name in dc.OUTPUT_NAMES:
            self.assertFalse((self.metadata / name).exists(), name)

    def test_a_locked_file_is_said_once_and_never_stops_the_run(self):
        """The removal can fail on a locked folder. The run says so and
        goes on. This test also holds the message itself upright: it is
        printed from a place that cannot see the helper the rest of the
        file uses."""
        real = prep._remove_current_outputs

        def refuse(path, names):
            if tuple(names) == tuple(prep.CLASSIFICATION_OUTPUTS):
                raise PermissionError(13, "denied",
                                      str(self.metadata / dc.JSON_NAME))
            return real(path, names)

        with mock.patch.object(prep, "_remove_current_outputs",
                               side_effect=refuse):
            code, screen, _ = self.run_prep(["--no-classify"],
                                            adapter=RefusingAdapter())
        self.assertEqual(0, code)
        self.assertIn("could not be removed", screen)
        self.assertIn("PermissionError", screen)
        self.assertIn(dc.JSON_NAME, screen)

    def test_prep_removes_exactly_the_two_files_the_step_writes(self):
        """Prep names the two files itself, so it can remove them when the
        module will not import. This test catches the two lists drifting."""
        self.assertEqual(tuple(dc.OUTPUT_NAMES),
                         tuple(prep.CLASSIFICATION_OUTPUTS))

    # RESTORED (2026-09-19, the profile is back). --profiles-only runs
    # again, so the test is the version before commit ac23170: the
    # profile step is replaced, the command returns, and the step is
    # never reached.
    def test_profiles_only_never_reaches_the_step(self):
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "build_the_profiles"), \
                mock.patch.object(dc, "build_adapter",
                                  side_effect=AssertionError("no adapter")), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            prep.main([str(self.survey), "--profiles-only", "--no-chat",
                       "--no-install", "--no-short-paths"])
        self.assertNotIn("dataset classification", output.getvalue())


if __name__ == "__main__":
    unittest.main()
