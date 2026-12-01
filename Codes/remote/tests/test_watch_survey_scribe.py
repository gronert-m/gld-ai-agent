#!/usr/bin/env python3
"""The mailbox admission of the paid survey-scribe batch.

The batch runs only when the request records the consent survey-scribe.
No test runs a real command; the runner is a fake.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.dont_write_bytecode = True

import watch_and_run as watcher


class SurveyScribeRequestTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.results = tmp / "runs" / "results"
        self.results.mkdir(parents=True)
        self.folder = tmp / "Questionnaire_compilation"
        self.folder.mkdir()
        patcher = mock.patch.object(watcher, "RESULTS", self.results)
        patcher.start()
        self.addCleanup(patcher.stop)

    def request(self, run_id, **over):
        request = {"id": run_id, "command": "survey-scribe",
                   "survey": str(self.folder), "args": []}
        request.update(over)
        return request

    def test_without_consent_the_watcher_refuses(self):
        for over in ({}, {"billable_ok": ["labels"]}, {"billable_ok": ["harmonization"]}):
            with self.subTest(over=over):
                status = watcher.run_request(
                    self.request("n" + str(len(over)), **over),
                    runner=lambda *a, **k: self.fail("must not run"))
                self.assertIn("survey-scribe is paid", status["refused"])
                self.assertEqual("failed", status["state"])

    def test_with_consent_the_batch_runs_with_its_flags(self):
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            return mock.Mock(returncode=0, stdout="", stderr="")

        status = watcher.run_request(self.request(
            "yes", billable_ok=["survey-scribe"], requested_by="angelo",
            args=["--workers=4", "--deadline=23:40", "--limit=10",
                  "--max-output-tokens=32768", "--redo"]), runner=fake_run)
        command = seen["command"]
        self.assertTrue(command[1].endswith("batch_survey_scribe.py"))
        self.assertIn("--consent-recorded", command)
        self.assertNotIn("--no-chat", command)
        self.assertEqual(str(self.results / "yes" / "artifacts"),
                         command[command.index("--out") + 1])
        self.assertEqual("completed", status["state"])
        self.assertEqual(["survey-scribe"], status["billable_ok"])

    def test_an_unknown_flag_is_refused(self):
        status = watcher.run_request(self.request(
            "bad", billable_ok=["survey-scribe"], args=["--consent-recorded"]),
            runner=lambda *a, **k: self.fail("must not run"))
        self.assertIn("look-and-report", status["refused"])

    def test_the_progress_snapshot_carries_the_out_folder(self):
        out = self.results / "p"
        live = out / "artifacts" / "AFG" / "2013" / "a"
        live.mkdir(parents=True)
        (live / "status.json").write_text(json.dumps({"status": "success"}))
        (out / "status.json").write_text("{}")
        calls = []
        tick = mock.Mock(publish_progress=True, progress_git=False)
        with mock.patch.object(watcher, "_tick", tick), \
                mock.patch.object(watcher, "_commits_ahead", return_value=0), \
                mock.patch.object(watcher, "_git", side_effect=lambda *a: calls.append(a) or 0):
            watcher._publish_progress(out, True, out / "artifacts")
        added = next(c for c in calls if c[0] == "add")
        self.assertIn(str(out / "artifacts"), added)
        calls.clear()
        with mock.patch.object(watcher, "_tick", tick), \
                mock.patch.object(watcher, "_commits_ahead", return_value=0), \
                mock.patch.object(watcher, "_git", side_effect=lambda *a: calls.append(a) or 0):
            watcher._publish_progress(out, True)
        added = next(c for c in calls if c[0] == "add")
        self.assertNotIn(str(out / "artifacts"), added)


if __name__ == "__main__":
    unittest.main()
