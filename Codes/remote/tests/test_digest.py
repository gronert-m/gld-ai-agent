#!/usr/bin/env python3
"""The digest's promises: honest headlines from this run's files
only, an error line when the run failed, and no crash on a refusal
that wrote no console."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import digest


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


class DigestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.result = Path(self._tmp.name) / "20260910-101010-harmonization-readiness"
        self.result.mkdir()
        # A run five minutes ago that took forty seconds.
        self.started = time.time() - 300
        self.finished = self.started + 40

    def write_status(self, **over):
        status = {
            "id": self.result.name,
            "machine": "LAPTOP-1",
            "command": ["python", "run_readiness.py",
                        "C:\\GLD\\THA\\THA_2003_LFS-Q1", "--no-chat"],
            "exit_code": 0,
            "started_at": _iso(self.started),
            "finished_at": _iso(self.finished),
        }
        status.update(over)
        (self.result / "status.json").write_text(
            json.dumps(status), encoding="utf-8")
        return status

    def write_artifact(self, rel: str, payload, mtime: float) -> Path:
        path = self.result / "artifacts" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        text = payload if isinstance(payload, str) else json.dumps(payload)
        path.write_text(text, encoding="utf-8")
        os.utime(path, (mtime, mtime))
        return path

    def test_a_result_folder_digests_to_the_expected_brief(self):
        self.write_status()
        (self.result / "console.log").write_text(
            "Data check for THA_2003_LFS-Q1: OK\n"
            "readiness: data_ready\n", encoding="utf-8")
        fresh = self.started + 10
        # Both completeness layouts: counts at the top (per dataset)
        # and under summary.counts (the flat single-dataset file).
        self.write_artifact("Stata/lfs461/variable_completeness.json",
                            {"counts": {"unresolved": 27}}, fresh)
        self.write_artifact("metadata/variable_completeness.json",
                            {"summary": {"counts": {"unresolved": 5}}},
                            fresh)
        self.write_artifact("docreview/doc_check_screen.json",
                            {"state": "PROCEED"}, fresh)
        self.write_artifact("docreview/proposed_actions.json",
                            {"actions": []}, fresh)
        self.write_artifact("metadata/dataset_relationships.json",
                            {"issues": [{"a": 1}]}, fresh)
        brief = digest.build_brief(self.result)
        self.assertIn("harmonization-readiness on THA_2003_LFS-Q1: "
                      "exit 0 on LAPTOP-1", brief)
        self.assertIn("Data check for THA_2003_LFS-Q1: OK", brief)
        self.assertIn("readiness: data_ready", brief)
        self.assertIn("32 unresolved label(s) across 2 dataset file(s)",
                      brief)
        self.assertIn("Doc check screen state: PROCEED.", brief)
        self.assertIn("0 proposed document action(s).", brief)
        self.assertIn("1 dataset relationship issue(s).", brief)
        self.assertIn("This run wrote:", brief)

    def test_a_failed_runs_brief_carries_the_first_error_line(self):
        self.write_status(exit_code=2)
        (self.result / "console.log").write_text(
            "some screen text\n"
            "--- stderr ---\n"
            "\n"
            "Traceback (most recent call last):\n"
            "  File \"x.py\", line 1\n", encoding="utf-8")
        brief = digest.build_brief(self.result)
        self.assertIn("FAILED with exit code 2", brief)
        self.assertIn("Traceback (most recent call last):", brief)

    def test_a_stale_artifact_is_excluded_from_the_headlines(self):
        self.write_status()
        (self.result / "console.log").write_text("", encoding="utf-8")
        self.write_artifact("Stata/a/variable_completeness.json",
                            {"counts": {"unresolved": 3}},
                            self.started + 10)
        # An earlier run's copy. The whole-tree copy sweeps files by
        # name, so this happens in real results; the digest must not
        # quote its numbers as this run's.
        stale = self.write_artifact(
            "Stata/b/variable_completeness.json",
            {"counts": {"unresolved": 100}}, self.started - 3600)
        brief = digest.build_brief(self.result)
        self.assertIn("3 unresolved label(s) across 1 dataset file(s)",
                      brief)
        self.assertNotIn("103", brief)
        self.assertIn("From an earlier run", brief)
        self.assertIn(stale.relative_to(self.result).as_posix(), brief)

    def test_a_rewritten_date_reads_unknown_not_fresh(self):
        # A git checkout stamps checkout-time dates. A brief rebuilt
        # after a pull must say it cannot judge freshness, not call
        # an old file fresh.
        self.write_status()
        (self.result / "console.log").write_text("", encoding="utf-8")
        self.write_artifact("Stata/a/variable_completeness.json",
                            {"counts": {"unresolved": 9}},
                            self.finished + 600)
        brief = digest.build_brief(self.result)
        self.assertIn("Dates rewritten after the run", brief)
        self.assertNotIn("9 unresolved", brief)

    def test_a_refused_request_digests_with_no_console(self):
        # A refusal never reaches the run, so no console.log exists.
        # That is the normal shape of a refusal, not a fault.
        self.write_status(exit_code=None,
                          refused="'rm -rf /' is not a command "
                                  "requests may run")
        brief = digest.build_brief(self.result)
        self.assertIn("refused", brief)
        self.assertIn("not a command requests may run", brief)
        self.assertIn("there is no console log", brief)

    def test_a_timeout_reports_partial_work_and_preserved_console(self):
        self.write_status(exit_code=None, timed_out=True,
                          error="run exceeded 7200s timeout; stopped before completion")
        (self.result / "console.log").write_text("profiles started\n")
        brief = digest.build_brief(self.result)
        self.assertIn("TIMED OUT", brief)
        self.assertIn("The command started but did not complete", brief)
        self.assertIn("Partial console output is preserved in console.log", brief)
        self.assertNotIn("Why nothing ran", brief)
        self.assertNotIn("refused", brief)

    def test_legacy_timeout_status_does_not_claim_nothing_ran(self):
        self.write_status(exit_code=None,
                          refused="still running after 7200s; killed")
        brief = digest.build_brief(self.result)
        self.assertIn("TIMED OUT", brief)
        self.assertIn("No partial console output was captured", brief)
        self.assertNotIn("before running anything", brief)

    def test_a_runner_error_is_a_failure_without_claiming_no_work(self):
        self.write_status(exit_code=None, error="OSError: runner failed")
        brief = digest.build_brief(self.result)
        self.assertIn("FAILED on LAPTOP-1", brief)
        self.assertIn("Reason: OSError: runner failed", brief)
        self.assertNotIn("Why nothing ran", brief)
        self.assertNotIn("exit code None", brief)

    def test_no_exit_status_is_incomplete(self):
        self.write_status(exit_code=None)
        brief = digest.build_brief(self.result)
        self.assertIn("incomplete on LAPTOP-1", brief)
        self.assertNotIn("exit 0", brief)

    def test_a_half_written_report_is_named_not_trusted(self):
        self.write_status()
        (self.result / "console.log").write_text("", encoding="utf-8")
        self.write_artifact("docreview/doc_check_screen.json",
                            "{ half a fi", self.started + 10)
        brief = digest.build_brief(self.result)
        self.assertIn("did not parse", brief)
        self.assertNotIn("Doc check screen state", brief)

    def test_a_result_without_status_is_named_incomplete(self):
        brief = digest.build_brief(self.result)
        self.assertIn("no readable status.json", brief)

    def test_the_cli_writes_the_brief_and_needs_no_git(self):
        self.write_status()
        (self.result / "console.log").write_text(
            "readiness: data_ready\n", encoding="utf-8")
        script = Path(digest.__file__)
        # PATH is empty, so git (or any other program) cannot run.
        env = {**os.environ, "PATH": ""}
        completed = subprocess.run(
            [sys.executable, str(script), str(self.result)],
            capture_output=True, text=True, env=env)
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertIn("readiness: data_ready",
                      (self.result / "brief.md").read_text(
                          encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
