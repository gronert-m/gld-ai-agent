#!/usr/bin/env python3
"""The remote harmonization run through the mailbox (2026-09-25).

A "harmonization" request launches the front door headless. The
consent flag rides ONLY when the request recorded the harmonization
billable consent. The chain-status screen rides back as status.txt.
No test runs a real command; the runner is always a fake.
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


class HarmonizationRequestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.requests = tmp / "runs" / "requests"
        self.results = tmp / "runs" / "results"
        self.requests.mkdir(parents=True)
        self.results.mkdir(parents=True)
        self.survey = tmp / "GEO_2024_LFS"
        self.survey.mkdir()
        for attr, value in (("REQUESTS", self.requests),
                            ("RESULTS", self.results)):
            patcher = mock.patch.object(watcher, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_request(self, run_id="r1", **over):
        request = {"id": run_id, "command": "harmonization",
                   "survey": str(self.survey), "args": []}
        request.update(over)
        (self.requests / f"{run_id}.json").write_text(json.dumps(request))
        return request

    def run_ok(self, request):
        """Run one request with a fake runner. Return status and the
        recorded commands, in call order."""
        commands: list[list[str]] = []

        def fake_run(command, **kwargs):
            commands.append(list(command))
            return mock.Mock(returncode=0, stdout="chain status here",
                             stderr="")

        status = watcher.run_request(request, runner=fake_run)
        return status, commands

    # ---- the command mapping ----------------------------------------

    def test_the_watcher_launches_the_front_door_headless(self):
        status, commands = self.run_ok(self.write_request())
        self.assertEqual(0, status["exit_code"])
        main = commands[0]
        self.assertTrue(main[1].endswith("harmonize.py"))
        self.assertIn("--headless", main)
        self.assertNotIn("--no-chat", main)

    def test_the_consent_flag_rides_only_with_the_recorded_label(self):
        status, commands = self.run_ok(self.write_request(
            "yes", billable_ok=["harmonization"],
            requested_by="angelo"))
        self.assertIn("--consent-recorded", commands[0])
        self.assertEqual(["harmonization"], status["billable_ok"])
        self.assertEqual("angelo", status["requested_by"])

    def test_without_the_label_the_consent_flag_is_absent(self):
        for over in ({}, {"billable_ok": []},
                     {"billable_ok": ["labels"]}):
            with self.subTest(over=over):
                _, commands = self.run_ok(
                    self.write_request("n" + str(len(over)), **over))
                self.assertIn("--headless", commands[0])
                self.assertNotIn("--consent-recorded", commands[0])

    def test_a_spending_flag_is_still_refused(self):
        status = watcher.run_request(
            self.write_request("bad", args=["--labels-live"],
                               billable_ok=["harmonization"]),
            runner=lambda *a, **k: self.fail("must not run"))
        self.assertIn("look-and-report", status["refused"])

    # ---- status.txt ---------------------------------------------------

    def test_the_chain_status_rides_back_as_status_txt(self):
        status, commands = self.run_ok(self.write_request("st"))
        self.assertEqual(2, len(commands))
        capture = commands[1]
        self.assertTrue(capture[1].endswith("harmonize.py"))
        self.assertIn("--status", capture)
        self.assertIn("--plain", capture)
        text = (self.results / "st" / "status.txt").read_text(
            encoding="utf-8")
        self.assertIn("chain status here", text)

    def test_status_only_writes_no_status_txt(self):
        commands: list[list[str]] = []

        def fake_run(command, **kwargs):
            commands.append(list(command))
            return mock.Mock(returncode=0, stdout="", stderr="")

        watcher.run_request(self.write_request("local"),
                            runner=fake_run, push_logs=False)
        self.assertEqual(1, len(commands))
        self.assertFalse(
            (self.results / "local" / "status.txt").exists())

    # ---- the request side ---------------------------------------------

    def request_main(self, argv):
        with mock.patch.object(request_run, "REPO",
                               Path(self._tmp.name)), \
                mock.patch.object(request_run, "REQUESTS",
                                  self.requests):
            return request_run.main(argv)

    def test_request_run_accepts_the_command_and_records_the_label(self):
        code = self.request_main([str(self.survey),
                                  "--command", "harmonization",
                                  "--allow-billable", "harmonization",
                                  "--no-push"])
        self.assertEqual(0, code)
        written = sorted(self.requests.glob("*-harmonization.json"))
        self.assertEqual(1, len(written))
        request = json.loads(written[0].read_text(encoding="utf-8"))
        self.assertEqual("harmonization", request["command"])
        self.assertEqual(["harmonization"], request["billable_ok"])

    def test_request_run_refuses_an_unknown_label(self):
        with self.assertRaises(SystemExit) as held:
            self.request_main([str(self.survey),
                               "--command", "harmonization",
                               "--allow-billable", "everything",
                               "--no-push"])
        self.assertEqual(2, held.exception.code)
        self.assertFalse(list(self.requests.glob("*.json")))


if __name__ == "__main__":
    unittest.main()
