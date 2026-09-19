#!/usr/bin/env python3
"""Tests for findings C15 to C18 in run_readiness.

C15: the doc-review decline lands in the data log as a consent entry.
C16: doc-review is launched with a unique run id, so one run's audit
file never overwrites another's.
C17: the conversion receipt never credits a failed run with files it
did not write.
C18: a Nesstar failure is named as the Python conversion's failure, and
a failed conversion still gets its verifying data-check.

The unit tests call the pure functions. The two subprocess tests run
the real command on a synthetic survey with no model backend or with a
backend that is never called, so nothing here spends money.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_readiness


def days_ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def failed_history(*, target_exists: list[bool]) -> dict:
    """A history whose last run failed. The converter records the planned
    files under "converted" even then, with target_exists per file."""
    return {"runs": [{
        "at_utc": days_ago(3), "status": "conversion_failed",
        "returncode": 1,
        "converted": [{"source": f"s{i}.sav", "target": f"s{i}.dta",
                       "target_exists": exists}
                      for i, exists in enumerate(target_exists)],
        "already_present_count": 0, "held_back_count": 0,
    }]}


CLEAN_PLAN = {"to_convert": [], "already_present": ["s0.sav", "s1.sav"],
              "held_back": []}


class TestFailedRunGetsNoCredit(unittest.TestCase):
    """C17. The receipt line describes real work only."""

    def test_a_failed_run_with_nothing_written_is_named_as_failed(self):
        needs, notes = run_readiness.conversion_prompt_state(
            CLEAN_PLAN, failed_history(target_exists=[False, False]))
        self.assertFalse(needs)
        text = " ".join(notes)
        self.assertIn("failed", text)
        self.assertIn("made outside that run", text)
        self.assertNotIn("file(s) converted", text)

    def test_a_failed_run_is_credited_only_with_what_it_wrote(self):
        needs, notes = run_readiness.conversion_prompt_state(
            CLEAN_PLAN, failed_history(target_exists=[True, False]))
        self.assertFalse(needs)
        text = " ".join(notes)
        self.assertIn("failed", text)
        self.assertIn("wrote 1 file(s)", text)
        self.assertNotIn("2 file(s)", text)

    def test_a_clean_run_is_still_credited(self):
        """The other direction: the fix must not silence a real receipt."""
        history = {"runs": [{
            "at_utc": days_ago(7), "status": "stata_created",
            "returncode": 0,
            "converted": [{"source": "s0.sav", "target": "s0.dta",
                           "target_exists": True}],
            "already_present_count": 0, "held_back_count": 0,
        }]}
        needs, notes = run_readiness.conversion_prompt_state(
            CLEAN_PLAN, history)
        self.assertFalse(needs)
        self.assertIn("1 file(s) converted 7 days ago", " ".join(notes))


class TestConversionFailureFinding(unittest.TestCase):
    """C18. The failure line names the converter that failed."""

    def test_a_nesstar_failure_is_not_blamed_on_stata(self):
        prep = {"returncode": 0, "converted_count": 1,
                "nesstar_errors": ["bad.nesstar: boom"]}
        finding = run_readiness.conversion_failure_finding(1, prep)
        self.assertIn("Python (nesstar-converter) failed on 1 container(s)",
                      finding)
        self.assertIn("Stata itself exited 0", finding)
        self.assertNotIn("Stata exited with code", finding)

    def test_a_nesstar_only_run_does_not_mention_stata(self):
        prep = {"returncode": 0, "converted_count": 0,
                "nesstar_errors": ["bad.nesstar: boom"]}
        finding = run_readiness.conversion_failure_finding(1, prep)
        self.assertIn("Python (nesstar-converter)", finding)
        self.assertNotIn("Stata", finding)

    def test_a_stata_failure_is_still_named_as_stata(self):
        prep = {"returncode": 2, "converted_count": 1, "nesstar_errors": []}
        self.assertEqual("Stata exited with code 2",
                         run_readiness.conversion_failure_finding(2, prep))

    def test_both_failures_are_both_named(self):
        prep = {"returncode": 2, "converted_count": 1,
                "nesstar_errors": ["a: x", "b: y"]}
        finding = run_readiness.conversion_failure_finding(2, prep)
        self.assertIn("Stata exited with code 2", finding)
        self.assertIn("failed on 2 container(s)", finding)

    def test_no_fresh_summary_blames_neither_converter(self):
        finding = run_readiness.conversion_failure_finding(1, None)
        self.assertEqual("the conversion exited with code 1", finding)


class TestDocReviewRunId(unittest.TestCase):
    """C16. Each doc-review run gets its own audit file name."""

    def test_the_command_carries_a_fresh_run_id(self):
        cmd = run_readiness.doc_review_command(
            Path("Doc"), Path("out"), Path("meta"), Path("cfg.yaml"))
        self.assertIn("--run-id", cmd)
        run_id = cmd[cmd.index("--run-id") + 1]
        self.assertNotEqual("RUN_LOCAL", run_id)
        self.assertRegex(run_id, r"^\d{8}-\d{6}$")

    def test_the_command_still_routes_the_logs(self):
        cmd = run_readiness.doc_review_command(
            Path("Doc"), Path("out"), Path("meta"), Path("cfg.yaml"))
        self.assertIn("--metadata-dir", cmd)
        self.assertIn("--doc-dir", cmd)
        self.assertIn("--out", cmd)
        self.assertIn("--model-config", cmd)


def build_survey(tmp: Path, *, doc_file: bool, source_file: bool) -> Path:
    survey = tmp / "TST_2020_LFS"
    raw = survey / "TST_2020_LFS_V01_M"
    (raw / "Data" / "Original").mkdir(parents=True)
    (survey / "TST_2020_LFS_V01_A_GLD").mkdir(parents=True)
    if doc_file:
        (raw / "Doc").mkdir()
        (raw / "Doc" / "readme.txt").write_text("A note.\n")
    if source_file:
        (raw / "Data" / "Original" / "income.csv").write_text("a,b\n1,2\n")
    return survey


def base_env(tmp: Path) -> dict[str, str]:
    """A neutral environment: no backend, no user config, plain output."""
    env = dict(os.environ)
    for name in ("ANTHROPIC_API_KEY", "WB_TEAM_NAME", "STATA_EXE"):
        env.pop(name, None)
    env["GLD_READINESS_CONFIG"] = str(tmp / "no_config.json")
    env["GLD_PLAIN"] = "1"
    return env


def run_pipeline(survey: Path, env: dict[str, str], answers: str,
                 *extra: str) -> subprocess.CompletedProcess:
    script = Path(run_readiness.__file__).resolve()
    return subprocess.run(
        [sys.executable, str(script), str(survey), "--no-chat",
         "--no-install", *extra],
        input=answers, capture_output=True, text=True, env=env, timeout=300)


class TestTheDocReviewDeclineIsLogged(unittest.TestCase):
    """C15. The billable decline reaches the data log, like the
    conversion and agent declines. EOF on stdin means no."""

    def test_the_decline_lands_as_a_consent_entry(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        survey = build_survey(tmp, doc_file=True, source_file=False)
        env = base_env(tmp)
        # A backend must exist for the question to be asked. The decline
        # means no call is ever made, so the team name never signs in.
        # CHANGED (2026-09-18, gateway only): the backend was an
        # ANTHROPIC_API_KEY. The World Bank gateway is the only backend
        # now, and WB_TEAM_NAME is what makes it exist.
        env["WB_TEAM_NAME"] = "gld-test-never-signs-in"
        result = run_pipeline(survey, env, "")
        self.assertIn("skipped: not confirmed", result.stdout)
        log_path = (survey / "TST_2020_LFS_V01_A_GLD" / "Work"
                    / "harmonization-readiness" / "metadata"
                    / "data_log.jsonl")
        self.assertTrue(log_path.is_file(), result.stdout + result.stderr)
        entries = [json.loads(line) for line in
                   log_path.read_text().splitlines() if line.strip()]
        declines = [e for e in entries
                    if e.get("kind") == "consent"
                    and e.get("outcome") == "declined"
                    and e.get("question") == "billable model calls: doc-review"]
        self.assertEqual(1, len(declines), entries)
        self.assertEqual("person", declines[0].get("actor"))
        self.assertEqual("no", declines[0].get("answer"))


class TestAFailedConversionStillGetsItsRecheck(unittest.TestCase):
    """C18, the wiring. A conversion that exits nonzero must still be
    followed by the verifying data-check, and the failure line must come
    from the run's own summary."""

    def test_the_verifying_data_check_runs_after_a_failure(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        survey = build_survey(tmp, doc_file=False, source_file=True)
        env = base_env(tmp)
        # /usr/bin/false stands in for a Stata that runs and fails.
        env["STATA_EXE"] = "/usr/bin/false"
        result = run_pipeline(survey, env, "yes\n", "--no-docs")
        out = result.stdout
        self.assertIn("conversion exited with code 1", out)
        self.assertIn("data-check (verifying the conversion)", out)
        self.assertLess(out.index("conversion exited with code 1"),
                        out.index("data-check (verifying the conversion)"))
        # Here Stata really failed, so the board names Stata, read from
        # the fresh summary rather than assumed from the exit code.
        self.assertIn("Stata exited with code 1", out)
        meta = (survey / "TST_2020_LFS_V01_A_GLD" / "Work"
                / "harmonization-readiness" / "metadata")
        report = meta / "data_check.json"
        prep = meta / "stata_input_preparation.json"
        self.assertTrue(report.is_file(), out + result.stderr)
        self.assertTrue(prep.is_file(), out + result.stderr)
        self.assertGreaterEqual(report.stat().st_mtime,
                                prep.stat().st_mtime)


class TestTheSourcePins(unittest.TestCase):
    """The call sites that live inside main and cannot run without a
    survey and a keyboard, pinned at source level like the suite's
    other consent pins."""

    def test_the_doc_review_decline_is_a_data_consent_call(self):
        source = Path(run_readiness.__file__).read_text()
        self.assertIn(
            'data_consent("billable model calls: doc-review", False)',
            source)

    def test_doc_review_is_launched_through_the_run_id_builder(self):
        source = Path(run_readiness.__file__).read_text()
        self.assertIn("doc_cmd = doc_review_command(", source)


if __name__ == "__main__":
    unittest.main()
