#!/usr/bin/env python3
"""Tests for the assembly step inside harmonization-prep.

The step itself is tested in Codes/assembly/tests. These tests cover the
wiring: the consent shape, the board row, the place in the run, and the
screen a person really sees. No model and no network: a fake adapter
answers the classification, a scripted fake runner drives the key agent
through the real tools, and a test that expects no model hands over a
runner that raises if it is reached.

Stata is the fake of ``stata_fakes``, started by the real guard, so the
typed yes answers, the keep questions and the save path are the real
ones on every machine. One class runs the command with real Stata and is
skipped where Stata is not installed.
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
import key_tools  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402
import stata_run  # noqa: E402

REAL_STATA = stata_exec.find_stata_exe()

# The counts real Stata writes for the four-dataset fixture with every
# row kept (Codes/assembly/tests/test_assembly.py, FOUR_COUNTS).
FOUR_COUNTS = {
    "master_rows": 150,
    "counts": {"1": {"APPEND": 150, "ROWS": 300},
               "2": {"MERGE1": 50, "MERGE2": 0, "MERGE3": 250, "ROWS": 300,
                     "KEPT": 300},
               "3": {"MERGE1": 0, "MERGE2": 0, "MERGE3": 300, "ROWS": 300,
                     "KEPT": 300}},
    "final": [300, 17],
}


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
        that crosses it, not the comfortable case.

        CHANGED (2026-09-19, a budget for each dataset). The box stated
        one survey cap, 40 requests and 120 measurements, and a worst
        case of 40 + 24 = 64 sends. Each dataset has its own share now,
        and the survey cap is the share times the number of datasets. For
        4 datasets: 10 requests and 24 measurements each, 40 and 96 for
        the survey. The worst case adds one turn of 24 tool rounds for
        each dataset and one extra turn for each of the at most 3 U
        datasets: (10 + 24) x 4 + 24 x 3 = 208 sends."""
        _, lines, _ = self.plan()
        text = " ".join(lines)
        self.assertIn("The worst case is 208 sends", text)
        self.assertIn("no repair call and no transport retry", text)
        self.assertIn("its own share of at most 10 model requests, at most "
                      "24 key measurements and 120 seconds", text)
        self.assertIn("at most 40 model requests, at most 96 key "
                      "measurements and 480 seconds", text)
        self.assertIn("gets one more turn", text)

    def test_the_plan_says_no_data_value_is_sent(self):
        _, lines, _ = self.plan()
        self.assertTrue(any("No data value is sent" in line
                            for line in lines))

    def test_the_plan_says_the_stata_questions_spend_nothing(self):
        """CHANGED. The panel said the second question, run and save,
        "spends nothing". There are two Stata questions now, the check
        run and the final run, and the panel says they "spend nothing"."""
        _, lines, _ = self.plan()
        self.assertTrue(any("Stata runs assembly.do" in line
                            and "spend nothing" in line for line in lines))


class TestTheBoardRow(unittest.TestCase):
    """Pure. One row, one mark, from the result the step returns."""

    def test_clean_uniqueness_is_ok_and_duplicates_need_review(self):
        mark, finding = prep.uniqueness_row({"keys": [
            {"unique": True, "duplicates": 0},
            {"unique": True, "duplicates": 0},
        ]})
        self.assertEqual("ok", mark)
        self.assertIn("2 unique ID(s) confirmed", finding)
        self.assertIn("0 duplicate case(s)", finding)
        mark, finding = prep.uniqueness_row({"keys": [
            {"unique": False, "duplicates": 1},
        ]})
        self.assertEqual("review", mark)
        self.assertIn("1 duplicate case(s)", finding)

    def test_a_clean_run_is_ok_and_names_the_master_and_the_steps(self):
        """CHANGED. The row read "300 rows assembled" from the pandas
        run. It reads the rows and columns Stata saved now."""
        mark, finding = prep.assembly_row({
            "status": "assembled", "steps": [1, 2, 3],
            "master": "persons_jan.dta", "review_reason": "",
            "stata": {"final_run": {"final": {"rows": 300,
                                              "columns": 17}}}})
        self.assertEqual("ok", mark)
        self.assertIn("3 step(s)", finding)
        self.assertIn("persons_jan.dta", finding)
        self.assertIn("Stata saved 300 rows and 17 columns", finding)

    def test_a_one_dataset_plan_says_nothing_to_merge(self):
        """NEW (2026-10-01, build P1). The owner's go-ahead: "Yes! please
        prioritize that one... thats super important". A one-file survey
        is assembled with no step, and the row says so in plain words."""
        mark, finding = prep.assembly_row({
            "status": "assembled", "steps": [], "master": "everything.dta",
            "review_reason": "",
            "stata": {"final_run": {"final": {"rows": 150,
                                              "columns": 16}}}})
        self.assertEqual("ok", mark)
        self.assertEqual("one dataset, nothing to merge: master "
                         "everything.dta; Stata saved 150 rows and 16 "
                         "columns", finding)
        _, finding = prep.assembly_row({
            "status": "planned", "steps": [], "master": "everything.dta",
            "stata": {"status": "no_stata"}})
        self.assertTrue(finding.startswith("one dataset, nothing to merge: "
                                           "master everything.dta; Stata was "
                                           "not found"), finding)

    def test_a_plan_with_steps_still_counts_them(self):
        _, finding = prep.assembly_row({
            "status": "planned", "steps": [1, 2], "master": "a.dta",
            "stata": {"status": "declined"}})
        self.assertTrue(finding.startswith("2 step(s), master a.dta"),
                        finding)
        self.assertNotIn("nothing to merge", finding)

    def test_unmatched_rows_make_it_review(self):
        mark, finding = prep.assembly_row({
            "status": "assembled", "steps": [1], "master": "a.dta",
            "review_reason": "1 step(s) with unmatched rows",
            "run": {"rows": 10}})
        self.assertEqual("review", mark)
        self.assertIn("unmatched rows", finding)

    def test_a_declined_run_says_stata_did_not_run(self):
        """CHANGED. "planned, not run" became "planned, Stata did not
        run", because Stata is what runs the plan."""
        mark, finding = prep.assembly_row({
            "status": "planned", "steps": [1, 2], "master": "a.dta",
            "review_reason": "", "stata": {"status": "declined"}})
        self.assertEqual("ok", mark)
        self.assertIn("planned, Stata did not run", finding)

    def test_no_stata_says_so(self):
        _, finding = prep.assembly_row({
            "status": "planned", "steps": [1], "master": "a.dta",
            "stata": {"status": "no_stata"}})
        self.assertIn("Stata was not found", finding)

    def test_a_keep_rule_not_typed_says_which_step(self):
        _, finding = prep.assembly_row({
            "status": "keep_not_chosen", "steps": [1, 2], "master": "a.dta",
            "stata": {"status": "keep_not_chosen", "stopped_at_step": 2}})
        self.assertIn("no keep rule was typed for step 2, nothing saved",
                      finding)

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

    def test_a_failed_stata_run_is_a_fail(self):
        """CHANGED. The status was save_failed, from the pandas save.
        Stata saves now, and a failed Stata run is stata_failed, with
        the sentence that says why."""
        mark, finding = prep.assembly_row({
            "status": "stata_failed", "steps": [1], "master": "a.dta",
            "errors": ["Stata stopped at step 1 (merge b.dta) with r(459): "
                       "the key is not unique in b.dta, so the merge is not "
                       "appropriate."]})
        self.assertEqual("FAIL", mark)
        self.assertIn("the merge is not appropriate", finding)


class TestAOneFileSurvey(unittest.TestCase):
    """NEW (2026-10-01, build P1). The whole command line on a survey of
    one dataset, with the fake Stata behind the real guard. The owner's
    go-ahead: "Yes! please prioritize that one... thats super
    important". Prep saves assembled.dta after two typed yes, with no
    keep question."""

    ANSWER = {"datasets": [{
        "file": "everything.dta", "relevant": True,
        "relevance_reason": "A GLD variable can come from it.",
        "classification": "all-in-one",
        "concepts": ["age", "wage payment", "household and person keys"],
        "note": "The whole survey."}]}

    def setUp(self):
        import classification_fixtures as cf  # noqa: PLC0415

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.survey = cf.build_one_file(self.root)
        self.prep_dir = self.survey / "Work" / prep.PREP_DIRNAME
        self.saved = stata_run.durable_save_dir(self.survey) / \
            assembly.DATA_NAME
        self.fake = str(stata_fakes.fake_exe(
            self.root / "fake", {"master_rows": 150, "final": [150, 16]}))

    def run_prep(self, answers, exe):
        adapter = FakeAdapter(self.ANSWER)
        replies = iter(answers)
        prompts: list[str] = []

        def ask(prompt):
            prompts.append(str(prompt))
            return next(replies, "")

        output = io.StringIO()
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value="fake"), \
                mock.patch.object(dc, "build_adapter",
                                  side_effect=lambda which: adapter), \
                mock.patch.object(key_agent, "build_runner",
                                  side_effect=greedy_runner), \
                mock.patch.object(stata_exec, "find_stata_exe",
                                  return_value=exe), \
                mock.patch.object(prep.ui, "ask", side_effect=ask), \
                contextlib.redirect_stdout(output):
            code = prep.main([str(self.survey), "--force", "--no-labels",
                              "--no-profile", "--no-chat", "--no-install",
                              "--no-short-paths", "--classify-live",
                              "--assemble-live"])
        return code, output.getvalue(), prompts

    def plan_json(self) -> dict:
        return json.loads((self.prep_dir / assembly.JSON_NAME).read_text())

    def test_two_yes_save_the_one_dataset(self):
        code, screen, prompts = self.run_prep(("yes", "yes"), self.fake)
        self.assertEqual(0, code, screen)
        self.assertEqual(2, len(prompts), prompts)
        plan = self.plan_json()
        self.assertEqual("assembled", plan["status"])
        self.assertEqual([], plan["steps"])
        self.assertTrue(self.saved.is_file())
        self.assertIn(assembly.ONE_DATASET, screen)
        self.assertNotIn("no plan:", screen)
        board = screen.split("=== summary ===", 1)[1]
        self.assertIn("one dataset, nothing to merge: master everything.dta; "
                      "Stata saved 150 rows and 16 columns", board)

    def test_without_stata_the_do_file_is_written_and_not_run(self):
        code, screen, prompts = self.run_prep((), "")
        self.assertEqual(0, code, screen)
        self.assertEqual([], prompts)
        self.assertEqual("planned", self.plan_json()["status"])
        self.assertIn("Stata was not found on this machine, so assembly.do "
                      "was written and not run.", screen)
        self.assertIn(stata_run.FINAL_SAVE,
                      (self.prep_dir / assembly.DO_NAME).read_text())
        self.assertFalse(self.saved.exists())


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
        # CHANGED (2026-09-19, one folder for prep). The plan, the reports
        # and assembly.do are in the prep folder, Work/harmonization-prep,
        # where they were in Work/harmonization-readiness/metadata. Every
        # assertion on self.metadata reads that folder now.
        self.metadata = self.survey / "Work" / prep.PREP_DIRNAME
        self.saved = stata_run.durable_save_dir(self.survey) / \
            assembly.DATA_NAME
        for name in (assembly.OUTPUT_NAMES + dc.OUTPUT_NAMES
                     + (dc.CACHE_NAME,)):
            (self.metadata / name).unlink(missing_ok=True)
        self.saved.unlink(missing_ok=True)
        fakes = tempfile.TemporaryDirectory()
        self.addCleanup(fakes.cleanup)
        self.fake = str(stata_fakes.fake_exe(Path(fakes.name), FOUR_COUNTS))

    def run_prep(self, extra: list[str], *, runner=greedy_runner,
                 backend="fake", answers=("yes", "1 3", "1 3", "yes"),
                 classify: str = "--classify-live", stata=None):
        adapter = FakeAdapter()
        replies = iter(answers)
        output = io.StringIO()
        exe = self.fake if stata is None else stata
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value=backend), \
                mock.patch.object(dc, "build_adapter",
                                  side_effect=lambda which: adapter), \
                mock.patch.object(key_agent, "build_runner",
                                  side_effect=runner), \
                mock.patch.object(stata_exec, "find_stata_exe",
                                  return_value=exe), \
                mock.patch.object(prep.ui, "ask",
                                  side_effect=lambda prompt: next(replies,
                                                                  "")), \
                contextlib.redirect_stdout(output):
            # --no-profile (2026-09-19): the profile question comes
            # first, and these tests are about the assembly. The typed
            # answers are for the Stata runs. The fixture's datasets carry
            # their labels, so the label gate lets the run through.
            code = prep.main([str(self.survey), "--force", "--no-labels",
                              "--no-profile",
                              "--no-chat", "--no-install", "--no-short-paths",
                              classify, *extra])
        return code, output.getvalue()

    def plan_json(self) -> dict:
        return json.loads((self.metadata / assembly.JSON_NAME).read_text())

    def test_the_flag_runs_the_step_and_prints_the_table(self):
        """CHANGED. The table had a result column with "found no match in
        hh.dta" from the pandas run. It now has the three _merge counts
        from Stata's log, and the 50 rows of the master with no
        household stand in the _merge==1 cell."""
        code, screen = self.run_prep(["--assemble-live"])
        self.assertEqual(0, code)
        self.assertIn("=== assembly ===", screen)
        for column in ("step", "operation", "input", "key", "_merge==1",
                       "_merge==2", "_merge==3", "rows after", "keep",
                       "note"):
            self.assertIn(column, screen)
        self.assertIn("persons_feb.dta", screen)
        hh = next(line for line in screen.splitlines()
                  if line.split()[:3] == ["2", "merge", "hh.dta"])
        self.assertEqual(["50", "0", "250"], hh.split()[4:7])

    def test_the_keep_question_shows_the_counts_and_takes_the_typed_rule(self):
        """NEW. After the check run the command asks what to keep after
        each merge, shows the three counts and a suggestion, and writes
        the typed rule into assembly.do."""
        code, screen = self.run_prep(["--assemble-live"],
                                     answers=("yes", "3 1", "1,2,3", "yes"))
        self.assertEqual(0, code)
        self.assertIn("RUN assembly.do IN STATA as a check run", screen)
        self.assertIn("_merge == 1:  50  row(s) of the master with no match",
                      screen)
        self.assertIn("Suggested: 1 3.", screen)
        self.assertIn("RUN the final assembly.do IN STATA and SAVE", screen)
        text = (self.metadata / assembly.DO_NAME).read_text()
        self.assertIn("keep if inlist(_merge, 1, 3)", text)
        self.assertIn("keep if inlist(_merge, 1, 2, 3)", text)
        self.assertEqual("assembled", self.plan_json()["status"])
        self.assertTrue(self.saved.is_file())

    def test_two_empty_keep_answers_stop_without_saving(self):
        """NEW. An empty answer is asked again once, then the command
        stops, and Stata does not run again."""
        code, screen = self.run_prep(["--assemble-live"],
                                     answers=("yes", "", ""))
        self.assertEqual(0, code)
        self.assertIn("An empty answer is not one of 3, 1 3, 2 3 or 1 2 3.",
                      screen)
        self.assertIn("no keep rule was typed for step 2, nothing saved",
                      screen)
        self.assertFalse(self.saved.exists())
        self.assertEqual("keep_not_chosen", self.plan_json()["status"])

    def test_uniqueness_runs_after_classification_and_before_assembly(self):
        _, screen = self.run_prep(["--assemble-live"])
        self.assertLess(screen.index("=== dataset classification ==="),
                        screen.index("=== uniqueness ==="))
        self.assertLess(screen.index("=== uniqueness ==="),
                        screen.index("=== assembly ==="))
        self.assertLess(screen.index("=== assembly ==="),
                        screen.index("=== summary ==="))
        for column in ("dataset name", "duplicate cases", "unique ID"):
            self.assertIn(column, screen)
        self.assertIn("persons_jan.dta", screen)
        board = screen.split("=== summary ===", 1)[1]
        self.assertIn("assembly", board)
        self.assertIn("master persons_jan.dta", board)

    def test_the_step_lands_one_row_on_the_board(self):
        _, screen = self.run_prep(["--assemble-live"])
        board = screen.split("=== summary ===", 1)[1]
        self.assertEqual(1, sum(1 for line in board.splitlines()
                                if line.strip().split("  ")[-1:] and
                                " assembly " in f" {line.strip()} "))

    def test_the_reports_go_beside_the_other_prep_outputs(self):
        """CHANGED. Every name of OUTPUT_NAMES was asked for in the
        metadata folder, assembled.dta included. The reports and the
        do-file are there; the dataset is not, because Stata saves it in
        the durable Work folder and Python saves none.

        CHANGED (2026-09-19, one folder for prep). The save folder was
        Work/harmonization-readiness/assembly. It is the assembly folder
        of the prep folder, Work/harmonization-prep/assembly."""
        self.run_prep(["--assemble-live"])
        for name in (assembly.JSON_NAME, assembly.MD_NAME,
                     assembly.UNIQUE_ID_JSON_NAME, assembly.UNIQUE_ID_MD_NAME,
                     assembly.DO_NAME):
            self.assertTrue((self.metadata / name).is_file(), name)
        self.assertFalse((self.metadata / assembly.DATA_NAME).exists())
        self.assertTrue(self.saved.is_file())
        self.assertEqual((self.survey / "Work" / prep.PREP_DIRNAME
                          / "assembly" / assembly.DATA_NAME).resolve(),
                         self.saved.resolve())
        self.assertEqual("persons_jan.dta", self.plan_json()["master"])

    def test_the_saved_dataset_appears_only_after_the_yes(self):
        """CHANGED. A no now declines the Stata check run, so nothing
        runs and no dataset is saved anywhere, and the board says
        "planned, Stata did not run"."""
        code, screen = self.run_prep(["--assemble-live"], answers=("no",))
        self.assertEqual(0, code)
        self.assertFalse((self.metadata / assembly.DATA_NAME).exists())
        self.assertFalse(self.saved.exists())
        self.assertTrue((self.metadata / assembly.DO_NAME).is_file())
        self.assertIn("planned, Stata did not run", screen)
        self.assertEqual("planned", self.plan_json()["status"])

    def test_without_stata_the_do_file_is_written_and_not_run(self):
        code, screen = self.run_prep(["--assemble-live"], stata="",
                                     answers=())
        self.assertEqual(0, code)
        self.assertIn("Stata was not found on this machine", screen)
        self.assertTrue((self.metadata / assembly.DO_NAME).is_file())
        self.assertFalse(self.saved.exists())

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
        # CHANGED. The dataset of the earlier run is Stata's, in the
        # durable Work folder, and not the pandas run's in metadata.
        self.assertTrue(self.saved.is_file())
        code, _ = self.run_prep(["--no-assemble"],
                                runner=lambda *a: RefusingRunner(),
                                answers=())
        self.assertEqual(0, code)
        for name in assembly.OUTPUT_NAMES:
            self.assertFalse((self.metadata / name).exists(), name)
        self.assertFalse(self.saved.exists())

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

    @unittest.skipUnless(REAL_STATA, "Stata is not installed here")
    def test_real_stata_runs_the_command_end_to_end(self):
        """NEW. The command with real Stata: the check run, two typed
        keep rules, the final run, and 300 rows saved in the durable Work
        folder."""
        code, screen = self.run_prep(["--assemble-live"], stata=REAL_STATA,
                                     answers=("yes", "1 3", "1 3", "yes"))
        self.assertEqual(0, code)
        self.assertIn("Stata ran assembly.do and saved the assembled "
                      "dataset: 300 row(s)", screen)
        frame, _ = key_tools._read_dta(self.saved)
        self.assertEqual(300, len(frame))
        final = self.plan_json()["stata"]["final_run"]
        self.assertEqual(50, assembly.run_counts(final, 2)["merge1"])

    def test_prep_removes_exactly_the_files_the_step_writes(self):
        """Prep names the files itself, so it can remove them when the
        module will not import. This test catches the two lists
        drifting."""
        self.assertEqual(tuple(assembly.OUTPUT_NAMES),
                         tuple(prep.ASSEMBLY_OUTPUTS))

    # RESTORED (2026-09-19, the profile is back). --profiles-only runs
    # again, so the test is the version before commit ac23170: the
    # profile step is replaced, the command returns, and the step is
    # never reached.
    def test_profiles_only_never_reaches_the_step(self):
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "build_the_profiles"), \
                mock.patch.object(key_agent, "build_runner",
                                  side_effect=AssertionError("no runner")), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            prep.main([str(self.survey), "--profiles-only", "--no-chat",
                       "--no-install", "--no-short-paths"])
        self.assertNotIn("=== assembly ===", output.getvalue())

    # RESTORED (2026-09-19): the SystemExit comes from the conflict of
    # --profiles-only with --assemble-live again.
    def test_profiles_only_refuses_the_flag(self):
        with self.assertRaises(SystemExit):
            prep.main([str(self.survey), "--profiles-only", "--assemble-live"])


if __name__ == "__main__":
    unittest.main()
