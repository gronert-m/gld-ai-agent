#!/usr/bin/env python3
"""The free harmonization diagnosis through the mailbox (2026-09-25).

A "harmonization-diagnose" request runs Codes/harmonization/
request_log.py with --diagnose. It needs no consent: the module only
reads and prints, and the console rides back through git like the
other commands. No test runs a real command; the runner is a fake.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import request_run
import watch_and_run as watcher


class DiagnoseRequestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.requests = tmp / "runs" / "requests"
        self.results = tmp / "runs" / "results"
        self.requests.mkdir(parents=True)
        self.results.mkdir(parents=True)
        self.survey = tmp / "THA_2003_LFS-Q1"
        self.survey.mkdir()
        for attr, value in (("REQUESTS", self.requests),
                            ("RESULTS", self.results)):
            patcher = mock.patch.object(watcher, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def request(self, run_id="d1", **over):
        request = {"id": run_id, "command": "harmonization-diagnose",
                   "survey": str(self.survey), "args": []}
        request.update(over)
        return request

    def run_ok(self, request):
        commands: list[list[str]] = []

        def fake_run(command, **kwargs):
            commands.append(list(command))
            return mock.Mock(returncode=0, stdout="diagnosis printed",
                             stderr="")

        status = watcher.run_request(request, runner=fake_run)
        return status, commands

    def test_the_watcher_runs_the_diagnosis_with_no_consent_flag(self):
        status, commands = self.run_ok(self.request())
        self.assertEqual(0, status["exit_code"])
        self.assertNotIn("refused", status)
        # One command: no chain-status capture and no report copy.
        self.assertEqual(1, len(commands))
        command = commands[0]
        self.assertTrue(command[1].endswith(
            str(Path("harmonization") / "request_log.py")))
        self.assertEqual([str(self.survey), "--diagnose"], command[2:])
        for flag in ("--no-chat", "--headless", "--consent-recorded"):
            self.assertNotIn(flag, command)
        self.assertNotIn("billable_ok", status)
        console = (self.results / "d1" / "console.log").read_text(
            encoding="utf-8")
        self.assertIn("diagnosis printed", console)
        self.assertFalse((self.results / "d1" / "artifacts").exists())
        self.assertFalse((self.results / "d1" / "status.txt").exists())

    def test_the_diagnosis_takes_no_request_flag(self):
        for flag in ("--labels-live", "--consent-recorded", "--headless"):
            with self.subTest(flag=flag):
                status = watcher.run_request(
                    self.request("f" + flag.strip("-"), args=[flag],
                                 billable_ok=["harmonization"]),
                    runner=lambda *a, **k: self.fail("must not run"))
                self.assertIn("look-and-report", status["refused"])

    def test_the_command_lists_agree(self):
        self.assertIn("harmonization-diagnose", request_run.COMMANDS)
        self.assertIn("harmonization-diagnose", watcher._launchers())
        self.assertIn("harmonization-diagnose", watcher.NO_CHAT_EXEMPT)
        self.assertIn("harmonization-diagnose", watcher.NO_ARTIFACT_COPY)
        self.assertEqual(frozenset(),
                         watcher.ALLOWED_REQUEST_FLAGS[
                             "harmonization-diagnose"])
        self.assertNotIn("harmonization-diagnose",
                         set(watcher.BILLABLE_FLAGS.values()))

    def test_request_run_writes_the_request_without_consent(self):
        with mock.patch.object(request_run, "REPO", Path(self._tmp.name)), \
                mock.patch.object(request_run, "REQUESTS", self.requests):
            code = request_run.main([str(self.survey), "--command",
                                     "harmonization-diagnose", "--no-push"])
        self.assertEqual(0, code)
        written = sorted(self.requests.glob("*-harmonization-diagnose.json"))
        self.assertEqual(1, len(written))
        saved = json.loads(written[0].read_text(encoding="utf-8"))
        self.assertEqual("harmonization-diagnose", saved["command"])
        self.assertEqual([], saved["billable_ok"])
        self.assertEqual([], saved["args"])


if __name__ == "__main__":
    unittest.main()
