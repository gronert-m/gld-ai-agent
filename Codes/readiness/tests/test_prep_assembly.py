#!/usr/bin/env python3
"""Tests for the assembly step inside harmonization-prep.

The step itself is tested in Codes/assembly/tests. These tests cover the
wiring: the consent shape, the board row, the place in the run, and the
screen a person really sees. No model and no network: a fake adapter
answers the classification, a scripted fake runner drives the key agent
through the real tools, and a test that expects no model hands over a
runner that raises if it is reached.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "assembly"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "assembly"
                       / "tests"))

import agent_fakes  # noqa: E402
import assembly  # noqa: E402
import assembly_fixtures as fixtures  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402


class FakeOutcome:
    def __init__(self, obj):
        self.obj, self.valid, self.errors = obj, True, ()


class FakeAdapter:
    def __init__(self, obj=None):
        self.obj = obj if obj is not None else fixtures.CLASSIFICATION_ANSWER
        self.calls = 0

    def classify(self, packet):
        self.calls += 1
        return FakeOutcome(json.loads(json.dumps(self.obj)))

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


def greedy_runner(provider, tools, dispatch):
    """The fake the pipeline gets instead of a chat runner.

    ``dispatch`` is the session's own bound method, so the fake drives
    the real session, the real tools and the real caps.
    """
    return agent_fakes.GreedySearch(dispatch.__self__)


class RefusingRunner:
    def run_turn(self, text):
        raise AssertionError("no model session was allowed here")

    def request_count(self):
        return 0


class TestThePlan(unittest.TestCase):
    """Pure. No survey, no model, no terminal."""

    def plan(self, **kwargs):
        options = {"enabled": True, "explicit": False, "backend": "anthropic",
                   "datasets": 4, "classified": True}
        options.update(kwargs)
        return prep.assembly_plan(**options)

    def test_the_default_asks_because_the_calls_are_billable(self):
        action, lines, _ = self.plan()
        self.assertEqual("ask", action)
        self.assertTrue(any("BILLABLE" in line for line in lines))

    def test_the_flag_is_the_consent_so_it_does_not_ask(self):
        self.assertEqual("run", self.plan(explicit=True)[0])

    def test_no_assemble_skips_and_names_its_own_flag(self):
        action, lines, short = self.plan(enabled=False)
        self.assertEqual("skip", action)
        self.assertIn("--no-assemble", short)
        self.assertIn("--no-assemble", lines[0])

    def test_no_backend_skips(self):
        action, _, short = self.plan(backend=None)
        self.assertEqual("skip", action)
        self.assertEqual("no model backend", short)

    def test_no_dataset_skips_and_asks_nothing(self):
        action, _, short = self.plan(datasets=0)
        self.assertEqual("skip", action)
        self.assertIn("no .dta", short)

    def test_no_classification_skips_because_there_is_no_master(self):
        action, _, short = self.plan(classified=False)
        self.assertEqual("skip", action)
        self.assertIn("no master", short)

    def test_the_plan_states_the_worst_case_number_of_sends(self):
        """A person approves a number. The number has to be the worst
        case, which is the request cap plus the tool rounds of the turn
        that crosses it, not the comfortable case."""
        _, lines, _ = self.plan()
        text = " ".join(lines)
        self.assertIn("The worst case is 64 sends", text)
        self.assertIn("no repair call and no transport retry", text)
        self.assertIn("at most 40 model requests", text)
        self.assertIn("at most 120 key measurements", text)

    def test_the_plan_says_no_data_value_is_sent(self):
        _, lines, _ = self.plan()
        self.assertTrue(any("No data value is sent" in line
                            for line in lines))

    def test_the_plan_says_the_second_question_spends_nothing(self):
        _, lines, _ = self.plan()
        self.assertTrue(any("spends nothing" in line for line in lines))


class TestTheBoardRow(unittest.TestCase):
    """Pure. One row, one mark, from the result the step returns."""

    def test_a_clean_run_is_ok_and_names_the_master_and_the_steps(self):
        mark, finding = prep.assembly_row({
            "status": "assembled", "steps": [1, 2, 3],
            "master": "persons_jan.dta", "review_reason": "",
            "run": {"rows": 300}})
        self.assertEqual("ok", mark)
        self.assertIn("3 step(s)", finding)
        self.assertIn("persons_jan.dta", finding)
        self.assertIn("300 rows assembled", finding)

    def test_unmatched_rows_make_it_review(self):
        mark, finding = prep.assembly_row({
            "status": "assembled", "steps": [1], "master": "a.dta",
            "review_reason": "1 step(s) with unmatched rows",
            "run": {"rows": 10}})
        self.assertEqual("review", mark)
        self.assertIn("unmatched rows", finding)

    def test_a_declined_run_says_the_plan_was_not_run(self):
        mark, finding = prep.assembly_row({
            "status": "planned", "steps": [1, 2], "master": "a.dta",
            "review_reason": ""})
        self.assertEqual("ok", mark)
        self.assertIn("planned, not run", finding)

    def test_no_plan_is_a_review_with_the_reason(self):
        mark, finding = prep.assembly_row({
            "status": "no_plan", "reason": "no key was found for the master"})
        self.assertEqual("review", mark)
        self.assertIn("no key was found", finding)

    def test_no_plan_carries_the_uniqueness_finding_as_well(self):
        """The board is the only line a person reads when no plan was
        built. The duplicates that remain after the best key are what
        Angelo asked to see, so the row has to carry them."""
        mark, finding = prep.assembly_row({
            "status": "no_plan",
            "reason": "the survey holds one dataset, so there is nothing "
                      "to assemble",
            "review_reason": "1 dataset(s) still duplicated after the best "
                             "key"})
        self.assertEqual("review", mark)
        self.assertIn("nothing to assemble", finding)
        self.assertIn("still duplicated after the best key", finding)

    def test_no_dataset_and_no_classification_are_skips(self):
        self.assertEqual("skip", prep.assembly_row(
            {"status": "no_datasets"})[0])
        self.assertEqual("skip", prep.assembly_row(
            {"status": "no_classification"})[0])

    def test_a_failed_save_is_a_fail(self):
        mark, finding = prep.assembly_row({
            "status": "save_failed", "steps": [1], "master": "a.dta",
            "errors": ["the disk is full"]})
        self.assertEqual("FAIL", mark)
        self.assertIn("the disk is full", finding)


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
        self.metadata = self.survey / "Work" / prep.OUT_DIRNAME / "metadata"
        for name in (assembly.OUTPUT_NAMES + dc.OUTPUT_NAMES
                     + (dc.CACHE_NAME,)):
            (self.metadata / name).unlink(missing_ok=True)

    def run_prep(self, extra: list[str], *, runner=greedy_runner,
                 backend="fake", answers=("yes",),
                 classify: str = "--classify-live"):
        adapter = FakeAdapter()
        replies = iter(answers)
        output = io.StringIO()
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "build_the_profiles"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value=backend), \
                mock.patch.object(dc, "build_adapter",
                                  side_effect=lambda which: adapter), \
                mock.patch.object(key_agent, "build_runner",
                                  side_effect=runner), \
                mock.patch.object(prep.ui, "ask",
                                  side_effect=lambda prompt: next(replies)), \
                contextlib.redirect_stdout(output):
            code = prep.main([str(self.survey), "--force", "--no-labels",
                              "--no-chat", "--no-install", "--no-short-paths",
                              classify, *extra])
        return code, output.getvalue()

    def plan_json(self) -> dict:
        return json.loads((self.metadata / assembly.JSON_NAME).read_text())

    def test_the_flag_runs_the_step_and_prints_the_table(self):
        code, screen = self.run_prep(["--assemble-live"])
        self.assertEqual(0, code)
        self.assertIn("=== assembly ===", screen)
        for column in ("step", "operation", "input", "key", "result", "note"):
            self.assertIn(column, screen)
        self.assertIn("persons_feb.dta", screen)
        self.assertIn("found no match in hh.dta", screen)

    def test_the_step_runs_after_the_classification_and_before_the_board(self):
        _, screen = self.run_prep(["--assemble-live"])
        self.assertLess(screen.index("=== dataset classification ==="),
                        screen.index("=== assembly ==="))
        self.assertLess(screen.index("=== assembly ==="),
                        screen.index("=== summary ==="))
        board = screen.split("=== summary ===", 1)[1]
        self.assertIn("assembly", board)
        self.assertIn("master persons_jan.dta", board)

    def test_the_step_lands_one_row_on_the_board(self):
        _, screen = self.run_prep(["--assemble-live"])
        board = screen.split("=== summary ===", 1)[1]
        self.assertEqual(1, sum(1 for line in board.splitlines()
                                if line.strip().split("  ")[-1:] and
                                " assembly " in f" {line.strip()} "))

    def test_every_file_is_written_beside_the_other_prep_outputs(self):
        self.run_prep(["--assemble-live"])
        for name in assembly.OUTPUT_NAMES:
            self.assertTrue((self.metadata / name).is_file(), name)
        self.assertEqual("persons_jan.dta", self.plan_json()["master"])

    def test_the_saved_dataset_appears_only_after_the_yes(self):
        code, screen = self.run_prep(["--assemble-live"], answers=("no",))
        self.assertEqual(0, code)
        self.assertFalse((self.metadata / assembly.DATA_NAME).exists())
        self.assertTrue((self.metadata / assembly.DO_NAME).is_file())
        self.assertIn("planned, not run", screen)
        self.assertEqual("planned", self.plan_json()["status"])

    def test_no_assemble_starts_no_session_and_says_so(self):
        code, screen = self.run_prep(["--no-assemble"],
                                     runner=lambda *a: RefusingRunner(),
                                     answers=())
        self.assertEqual(0, code)
        self.assertIn("--no-assemble was given", screen)
        self.assertFalse((self.metadata / assembly.JSON_NAME).exists())

    def test_no_backend_skips_without_asking(self):
        code, screen = self.run_prep([], runner=lambda *a: RefusingRunner(),
                                     backend=None, answers=(),
                                     classify="--no-classify")
        self.assertEqual(0, code)
        self.assertIn("no model backend", screen)

    def test_the_flag_with_no_backend_is_a_failed_step(self):
        code, screen = self.run_prep(["--assemble-live"],
                                     runner=lambda *a: RefusingRunner(),
                                     backend=None, answers=(),
                                     classify="--no-classify")
        self.assertEqual(1, code)
        self.assertIn("assembly", screen)

    def test_a_skipped_step_removes_the_plan_an_earlier_run_wrote(self):
        """A plan left on disk reads as today's plan, and the assembled
        dataset beside it reads as today's data."""
        self.run_prep(["--assemble-live"])
        self.assertTrue((self.metadata / assembly.DATA_NAME).is_file())
        code, _ = self.run_prep(["--no-assemble"],
                                runner=lambda *a: RefusingRunner(),
                                answers=())
        self.assertEqual(0, code)
        for name in assembly.OUTPUT_NAMES:
            self.assertFalse((self.metadata / name).exists(), name)

    def test_a_declined_step_removes_the_plan_an_earlier_run_wrote(self):
        self.run_prep(["--assemble-live"])
        with mock.patch.object(prep, "step_consent", return_value=False):
            code, _ = self.run_prep([], runner=lambda *a: RefusingRunner(),
                                    answers=())
        self.assertEqual(0, code)
        for name in assembly.OUTPUT_NAMES:
            self.assertFalse((self.metadata / name).exists(), name)

    def test_a_broken_module_is_one_row_and_never_a_crash(self):
        with mock.patch.object(prep, "assembly_module", return_value=None):
            code, screen = self.run_prep(["--assemble-live"],
                                         runner=lambda *a: RefusingRunner(),
                                         answers=())
        self.assertEqual(1, code)
        self.assertIn("could not be imported", screen)

    def test_a_failed_classification_leaves_the_step_with_no_master(self):
        with mock.patch.object(prep, "classify_the_datasets",
                               return_value=None):
            code, screen = self.run_prep(["--assemble-live"],
                                         runner=lambda *a: RefusingRunner(),
                                         answers=())
        self.assertEqual(0, code)
        self.assertIn("no master", screen)

    def test_prep_removes_exactly_the_files_the_step_writes(self):
        """Prep names the files itself, so it can remove them when the
        module will not import. This test catches the two lists
        drifting."""
        self.assertEqual(tuple(assembly.OUTPUT_NAMES),
                         tuple(prep.ASSEMBLY_OUTPUTS))

    def test_profiles_only_never_reaches_the_step(self):
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "build_the_profiles"), \
                mock.patch.object(key_agent, "build_runner",
                                  side_effect=AssertionError("no runner")), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            prep.main([str(self.survey), "--profiles-only", "--no-chat",
                       "--no-install", "--no-short-paths"])
        self.assertNotIn("=== assembly ===", output.getvalue())

    def test_profiles_only_refuses_the_flag(self):
        with self.assertRaises(SystemExit):
            prep.main([str(self.survey), "--profiles-only", "--assemble-live"])


if __name__ == "__main__":
    unittest.main()
