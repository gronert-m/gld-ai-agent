#!/usr/bin/env python3
"""The assembly verification pass: a merge verdict earned by running.

The parser, the board row and the watcher-budget rule are pure and are
tested without Stata. The pass itself is tested with a fake stata_exec
module injected through sys.modules, because the real runner is built
in parallel and must stay optional: a machine without it skips with the
honest sentence, and the pipeline goes on.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_harmonization_prep as prep
import runlog


CLEAN_LOG = """
. use master.dta
VERIFY set=hh_person step=1 matched=1200 master=3 using=0
. append using q2.dta
VERIFY set=quarters step=2 matched=0 master=800 using=650
"""

FAILED_LOG = """
VERIFY set=hh_person step=1 matched=1200 master=3 using=0
variable hhid does not uniquely identify observations in the using data
r(459);
"""


class TestTheParser(unittest.TestCase):
    """Pure. No Stata, no survey, no terminal."""

    def test_sentinel_lines_parse_exactly(self) -> None:
        parsed = prep.parse_verify_log(CLEAN_LOG)
        self.assertIsNone(parsed["failure"])
        self.assertEqual(2, len(parsed["steps"]))
        first = parsed["steps"][0]
        self.assertEqual("hh_person", first["set"])
        self.assertEqual(1, first["step"])
        self.assertEqual(1200, first["matched"])
        self.assertEqual(3, first["master_only"])
        self.assertEqual(0, first["using_only"])

    def test_a_near_miss_sentinel_is_ordinary_text(self) -> None:
        """A VERIFY line without all three counts is log text, not a
        measurement. Parsing it loosely would invent numbers."""
        parsed = prep.parse_verify_log(
            "VERIFY set=hh_person step=1 matched=12 master=3\n"
            "VERIFY set=hh_person step=one matched=12 master=3 using=0\n"
            "VERIFY hh_person 1 matched=12 master=3 using=0\n")
        self.assertEqual([], parsed["steps"])

    def test_a_failure_carries_the_stata_error_line(self) -> None:
        parsed = prep.parse_verify_log(FAILED_LOG)
        self.assertEqual(1, len(parsed["steps"]),
                         "the step before the failure still counts")
        failure = parsed["failure"]
        self.assertEqual(459, failure["r_code"])
        self.assertIn("uniquely identify", failure["line"])
        self.assertIn("keys", failure["meaning"])

    def test_the_three_expected_codes_have_meanings(self) -> None:
        for code, word in ((9, "assert"), (106, "type"), (459, "keys")):
            parsed = prep.parse_verify_log(f"boom\nr({code});\n")
            self.assertIn(word, parsed["failure"]["meaning"], code)

    def test_an_unknown_code_is_reported_by_number_alone(self) -> None:
        parsed = prep.parse_verify_log("boom\nr(601);\n")
        self.assertEqual(601, parsed["failure"]["r_code"])
        self.assertIsNone(parsed["failure"]["meaning"])
        self.assertIn("r(601)", prep.failure_words(parsed["failure"]))


class TestTheBoardRow(unittest.TestCase):
    """The counts are additive: verified steps keep their number even
    when a later step failed or the run timed out."""

    def test_a_clean_run_is_ok(self) -> None:
        mark, finding = prep.verification_row(
            {"outcome": "verified", "steps": [{}, {}]})
        self.assertEqual("ok", mark)
        self.assertEqual("2 step(s) verified", finding)

    def test_a_failure_keeps_the_verified_count(self) -> None:
        parsed = prep.parse_verify_log(FAILED_LOG)
        mark, finding = prep.verification_row(
            {"outcome": "failed", "steps": parsed["steps"],
             "failure": parsed["failure"]})
        self.assertEqual("FAIL", mark)
        self.assertIn("1 verified, 1 failed", finding)
        self.assertIn("r(459)", finding)

    def test_a_timeout_says_the_honest_words(self) -> None:
        mark, finding = prep.verification_row(
            {"outcome": "timed_out", "steps": []})
        self.assertEqual("FAIL", mark)
        self.assertIn("not verified: timed out", finding)

    def test_a_timeout_after_some_steps_counts_both(self) -> None:
        _, finding = prep.verification_row(
            {"outcome": "timed_out", "steps": [{}]})
        self.assertIn("1 verified", finding)
        self.assertIn("not verified: timed out", finding)

    def test_a_runner_fault_is_a_fail_row(self) -> None:
        mark, finding = prep.verification_row(
            {"outcome": "error", "steps": [], "error": "OSError: boom"})
        self.assertEqual("FAIL", mark)
        self.assertIn("OSError: boom", finding)


class TestTheWatcherBudgetRule(unittest.TestCase):
    """A remote run must fit the watcher's window; a local run has none."""

    def test_a_local_run_is_never_refused_for_time(self) -> None:
        self.assertEqual("", prep.watcher_budget_refusal(
            time.perf_counter() - 100000, environ={}))

    def test_a_fresh_remote_run_fits(self) -> None:
        self.assertEqual("", prep.watcher_budget_refusal(
            time.perf_counter(),
            environ={prep.WATCHER_BUDGET_ENV: "7200"}))

    def test_a_nearly_spent_window_refuses_with_the_numbers(self) -> None:
        reason = prep.watcher_budget_refusal(
            time.perf_counter() - 6500,
            environ={prep.WATCHER_BUDGET_ENV: "7200"})
        self.assertIn("7200s window", reason)
        self.assertIn("does not fit", reason)

    def test_a_window_smaller_than_the_budget_always_refuses(self) -> None:
        reason = prep.watcher_budget_refusal(
            time.perf_counter(), environ={prep.WATCHER_BUDGET_ENV: "100"})
        self.assertIn("does not fit", reason)

    def test_a_garbage_budget_reads_as_no_budget(self) -> None:
        self.assertEqual("", prep.watcher_budget_refusal(
            time.perf_counter() - 100000,
            environ={prep.WATCHER_BUDGET_ENV: "soon"}))


class PassCase(unittest.TestCase):
    """Shared scaffolding for the pass itself."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "SVY_2020_LFS"
        self.metadata = self.survey / "Work" / "gld_readiness" / "metadata"
        self.metadata.mkdir(parents=True)
        self.rows: list[tuple] = []
        for patcher in (
                mock.patch.object(prep, "board_row",
                                  lambda *row: self.rows.append(row)),
                mock.patch.object(prep, "find_stata",
                                  lambda: ("/fake/stata", "")),
                mock.patch.dict("os.environ", clear=False)):
            patcher.start()
            self.addCleanup(patcher.stop)
        import os
        os.environ.pop(prep.WATCHER_BUDGET_ENV, None)

    def write_verify_do(self, text: str = "* twin\n") -> Path:
        path = self.metadata / prep.VERIFY_DO_NAME
        path.write_text(text, encoding="utf-8")
        return path

    def run_pass(self, *, flag: bool = True, runner=None) -> str:
        module = mock.Mock()
        module.run_guarded = runner or mock.Mock(
            side_effect=AssertionError("the runner must not be called"))
        self.fake_stata_exec = module
        out = io.StringIO()
        with mock.patch.dict(sys.modules, {"stata_exec": module}), \
                contextlib.redirect_stdout(out):
            prep.verify_assembly_pass(self.survey, self.metadata,
                                      consented_by_flag=flag,
                                      run_started=time.perf_counter())
        return out.getvalue()

    def data_log_entries(self) -> list[dict]:
        return list(runlog.read_entries(self.metadata / "data_log.jsonl"))


class TestTheHonestSkips(PassCase):
    def test_a_skip_invalidates_previous_success_sidecars(self):
        for name in (prep.VERIFICATION_JSON, prep.VERIFICATION_MD):
            (self.metadata / name).write_text("old verified result")
        self.run_pass()
        for name in (prep.VERIFICATION_JSON, prep.VERIFICATION_MD):
            self.assertFalse((self.metadata / name).exists(), name)

    def test_no_proposal_skips_and_says_so(self) -> None:
        screen = self.run_pass()
        self.assertIn("no proposed assembly to verify", screen)
        self.assertEqual("skip", self.rows[-1][0])
        self.assertIn(prep.VERIFY_DO_NAME, self.rows[-1][2])

    def test_requested_verification_without_stata_fails(self) -> None:
        self.write_verify_do()
        with mock.patch.object(prep, "find_stata", lambda: (None, "why")):
            screen = self.run_pass()
        self.assertIn("Stata was not found", screen)
        self.assertEqual("FAIL", self.rows[-1][0])

    def test_requested_verification_without_runner_fails(self) -> None:
        self.write_verify_do()
        out = io.StringIO()
        with mock.patch.dict(sys.modules, {"stata_exec": None}), \
                contextlib.redirect_stdout(out):
            prep.verify_assembly_pass(self.survey, self.metadata,
                                      consented_by_flag=True,
                                      run_started=time.perf_counter())
        self.assertIn("not available yet", out.getvalue())
        self.assertEqual("FAIL", self.rows[-1][0])

    def test_requested_verification_without_budget_fails(self) -> None:
        import os
        self.write_verify_do()
        os.environ[prep.WATCHER_BUDGET_ENV] = "100"
        screen = self.run_pass()
        self.assertIn("does not fit", screen)
        self.assertEqual("FAIL", self.rows[-1][0])

    def test_a_declined_question_runs_nothing(self) -> None:
        self.write_verify_do()
        with mock.patch.object(prep, "ask_to", lambda *a, **k: False):
            screen = self.run_pass(flag=False)
        self.assertIn("not confirmed", screen)
        self.assertEqual(("skip", prep.VERIFY_STEP, "not confirmed"),
                         self.rows[-1][:3])


class TestTheConsent(PassCase):
    def test_the_flag_is_the_consent_and_nothing_is_asked(self) -> None:
        self.write_verify_do()
        runner = mock.Mock(return_value={"log_tail": CLEAN_LOG,
                                         "timed_out": False, "exit": 0})
        with mock.patch.object(prep.ui, "ask",
                               side_effect=AssertionError("must not ask")):
            screen = self.run_pass(flag=True, runner=runner)
        self.assertIn("the flag is the consent", screen)
        self.assertEqual(1, runner.call_count)

    def test_the_runner_gets_the_survey_the_do_and_the_budget(self) -> None:
        """The call matches stata_exec.run_guarded's real signature:
        (survey_root, code_or_path, stata_exe, timeout_seconds=...)."""
        do_path = self.write_verify_do()
        runner = mock.Mock(return_value={"log_tail": CLEAN_LOG,
                                         "timed_out": False, "exit": 0})
        self.run_pass(runner=runner)
        args, kwargs = runner.call_args
        self.assertEqual((self.survey, do_path, "/fake/stata"), args)
        self.assertEqual(prep.VERIFY_TIMEOUT_SECONDS,
                         kwargs["timeout_seconds"])


class TestTheOutcomes(PassCase):
    def read_sidecar(self) -> dict:
        return json.loads((self.metadata / prep.VERIFICATION_JSON)
                          .read_text(encoding="utf-8"))

    def test_held_joins_are_reviewed_without_hiding_stata_failures(self):
        self.write_verify_do()
        held = [{"set": "persons", "kind": "dataset", "dataset": "activity.dta",
                 "reason": "many-to-many cardinality needs a decision"}]
        (self.metadata / "dataset_relationships.json").write_text(
            json.dumps({"assembly_skipped": held}))
        for log_text, code, expected, mark in (
                (CLEAN_LOG, 0, "partial", "review"),
                ("end of do-file", 0, "partial", "review"),
                (FAILED_LOG, 1, "failed", "FAIL")):
            with self.subTest(outcome=expected, log=log_text):
                self.run_pass(runner=mock.Mock(return_value={
                    "log_tail": log_text, "exit": code, "timed_out": False}))
                sidecar = self.read_sidecar()
                self.assertEqual(expected, sidecar["outcome"])
                self.assertEqual(held, sidecar["assembly_skipped"])
                self.assertEqual(mark, self.rows[-1][0])
                self.assertIn("many-to-many cardinality", (
                    self.metadata / prep.VERIFICATION_MD).read_text())

    def test_a_clean_run_writes_both_sidecars_and_the_log(self) -> None:
        import hashlib
        do_path = self.write_verify_do("* the twin\n")
        runner = mock.Mock(return_value={"log_tail": CLEAN_LOG,
                                         "timed_out": False, "exit": 0})
        self.run_pass(runner=runner)
        sidecar = self.read_sidecar()
        self.assertEqual("verified", sidecar["outcome"])
        self.assertEqual(2, len(sidecar["steps"]))
        self.assertEqual(hashlib.sha256(do_path.read_bytes()).hexdigest(),
                         sidecar["do_sha256"])
        self.assertTrue(sidecar["generated_at"])
        text = (self.metadata / prep.VERIFICATION_MD).read_text(
            encoding="utf-8")
        self.assertIn(sidecar["do_sha256"], text)
        self.assertIn("1200 matched, 3 master-only, 0 using-only", text)
        kinds = [e["kind"] for e in self.data_log_entries()]
        self.assertEqual(["merge_verified", "merge_verified"], kinds)
        self.assertEqual(("ok", prep.VERIFY_STEP, "2 step(s) verified"),
                         self.rows[-1][:3])

    def test_a_failed_run_logs_merge_failed_with_the_r_line(self) -> None:
        self.write_verify_do()
        runner = mock.Mock(return_value={"log_tail": FAILED_LOG,
                                         "timed_out": False, "exit": 1})
        self.run_pass(runner=runner)
        sidecar = self.read_sidecar()
        self.assertEqual("failed", sidecar["outcome"])
        self.assertEqual(459, sidecar["failure"]["r_code"])
        failed = [e for e in self.data_log_entries()
                  if e["kind"] == "merge_failed"]
        self.assertEqual(1, len(failed))
        self.assertEqual(459, failed[0]["r_code"])
        self.assertEqual("failed", failed[0]["outcome"])
        self.assertIn("uniquely identify", failed[0]["error"])
        self.assertEqual("FAIL", self.rows[-1][0])

    def test_a_timeout_is_marked_and_the_pass_returns(self) -> None:
        self.write_verify_do()
        runner = mock.Mock(return_value={
            "log_tail": "VERIFY set=hh_person step=1 matched=5 master=0 "
                        "using=0\n",
            "timed_out": True})
        screen = self.run_pass(runner=runner)
        self.assertIn("not verified: timed out", screen)
        sidecar = self.read_sidecar()
        self.assertEqual("timed_out", sidecar["outcome"])
        self.assertEqual(1, len(sidecar["steps"]),
                         "the steps before the kill still count")
        mark, _, finding = self.rows[-1][:3]
        self.assertEqual("FAIL", mark)
        self.assertIn("1 verified", finding)

    def test_a_runner_fault_is_recorded_and_does_not_crash(self) -> None:
        self.write_verify_do()
        runner = mock.Mock(side_effect=OSError("boom"))
        self.run_pass(runner=runner)
        sidecar = self.read_sidecar()
        self.assertEqual("error", sidecar["outcome"])
        self.assertIn("boom", sidecar["error"])
        self.assertEqual("FAIL", self.rows[-1][0])

    def test_a_returned_startup_error_counts_as_a_failed_attempt(self):
        self.write_verify_do()
        runner = mock.Mock(return_value={"error": "Stata did not start",
                                         "exit": None, "log_tail": ""})
        self.run_pass(runner=runner)
        sidecar = self.read_sidecar()
        self.assertEqual("error", sidecar["outcome"])
        self.assertEqual("Stata did not start", sidecar["error"])
        self.assertEqual("FAIL", self.rows[-1][0])

    def test_nonzero_process_exit_preserves_measurements_but_fails_the_run(self):
        self.write_verify_do()
        partial_log = "VERIFY set=A step=1 matched=10 master=0 using=0\n"
        for exit_code in (-9, 2):
            with self.subTest(exit_code=exit_code):
                runner = mock.Mock(return_value={"exit": exit_code,
                                                 "timed_out": False,
                                                 "log_tail": partial_log})
                self.run_pass(runner=runner)
                sidecar = self.read_sidecar()
                self.assertEqual("error", sidecar["outcome"])
                self.assertEqual(exit_code, sidecar["exit_code"])
                self.assertEqual(10, sidecar["steps"][0]["matched"])
                self.assertIn(f"code {exit_code}", sidecar["error"])
                self.assertEqual("FAIL", self.rows[-1][0])

    def test_measurements_without_process_completion_cannot_verify_the_run(self):
        self.write_verify_do()
        for completion in ({}, {"exit": None}):
            with self.subTest(completion=completion):
                runner = mock.Mock(return_value={**completion,
                                                 "log_tail": CLEAN_LOG})
                self.run_pass(runner=runner)
                sidecar = self.read_sidecar()
                self.assertEqual("error", sidecar["outcome"])
                self.assertEqual(2, len(sidecar["steps"]))
                self.assertIn("process completion", sidecar["error"])
                self.assertEqual("FAIL", self.rows[-1][0])

    def test_the_full_log_file_wins_over_the_capped_tail(self) -> None:
        """log_path holds the whole streamed log; the tail is capped
        and can miss early sentinels. The pass reads the file."""
        self.write_verify_do()
        log_file = self.metadata / "scratch.log"
        log_file.write_text(FAILED_LOG, encoding="utf-8")
        runner = mock.Mock(return_value={"log_tail": "r(459);",
                                         "log_path": str(log_file),
                                         "timed_out": False})
        self.run_pass(runner=runner)
        sidecar = self.read_sidecar()
        self.assertEqual("failed", sidecar["outcome"])
        self.assertEqual(1, len(sidecar["steps"]),
                         "the sentinel outside the tail was read")

    def test_a_guard_refusal_is_a_fail_row_not_a_crash(self) -> None:
        self.write_verify_do()
        runner = mock.Mock(return_value={
            "exit": None, "log_tail": "", "log_path": None,
            "timed_out": False, "refused": True,
            "flagged_lines": [{"line": 3, "why": "shell escape"}]})
        self.run_pass(runner=runner)
        sidecar = self.read_sidecar()
        self.assertEqual("refused", sidecar["outcome"])
        self.assertEqual(1, sidecar["flagged"])
        mark, _, finding = self.rows[-1][:3]
        self.assertEqual("FAIL", mark)
        self.assertIn("guard refused", finding)


class TestTheRealRunnerSeam(unittest.TestCase):
    """The pass and stata_exec are built in parallel. This binds the
    pass's call to the real signature, so a drift fails here first."""

    def test_the_call_binds_to_the_real_signature(self) -> None:
        import importlib
        import inspect
        try:
            stata_exec = importlib.import_module("stata_exec")
        except Exception:
            self.skipTest("stata_exec is not built on this machine yet")
        signature = inspect.signature(stata_exec.run_guarded)
        signature.bind(Path("SVY"), Path("DatasetAssembly_VERIFY.do"),
                       "/fake/stata",
                       timeout_seconds=prep.VERIFY_TIMEOUT_SECONDS)


class TestTheLogSentences(unittest.TestCase):
    """The two new kinds render as sentences with their numbers."""

    def test_merge_verified(self) -> None:
        text = runlog.sentence({
            "kind": "merge_verified", "set": "hh_person", "step": 1,
            "do_file": "DatasetAssembly_VERIFY.do",
            "matched": 1200, "master_only": 3, "using_only": 0})
        self.assertIn("hh_person", text)
        self.assertIn("1200 matched", text)
        self.assertIn("3 master-only", text)

    def test_merge_failed(self) -> None:
        text = runlog.sentence({
            "kind": "merge_failed", "r_code": 459,
            "meaning": "the keys do not uniquely identify the observations",
            "error": "variable hhid does not uniquely identify observations"})
        self.assertIn("r(459)", text)
        self.assertIn("uniquely identify", text)


if __name__ == "__main__":
    unittest.main()
