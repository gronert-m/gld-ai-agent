#!/usr/bin/env python3
"""The remote admission of the two agentic prep stages.

--applicability-live and --assemble-live are billable. They live ONLY
in BILLABLE_FLAGS, never in ALLOWED_REQUEST_FLAGS: a request runs one
of them only when the request records the person's consent for that
exact kind. --write-assembly changes files, so it rides file_changes_ok
the way --apply-proposed-labels does. The stage sidecars ride back with
the other artifacts; the agent journal stays on the laptop. No test
runs a real command or makes a model call; the runner is always a fake.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import watch_and_run as watcher


class WatchFlagCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.requests = tmp / "runs" / "requests"
        self.results = tmp / "runs" / "results"
        self.requests.mkdir(parents=True)
        self.results.mkdir(parents=True)
        self.survey = tmp / "THA_2003_LFS"
        self.survey.mkdir()
        for attr, value in (("REQUESTS", self.requests),
                            ("RESULTS", self.results)):
            patcher = mock.patch.object(watcher, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_request(self, run_id="r1", **over):
        request = {"id": run_id, "command": "harmonization-prep",
                   "survey": str(self.survey), "args": []}
        request.update(over)
        (self.requests / f"{run_id}.json").write_text(json.dumps(request))
        return request

    def run_ok(self, request):
        """Run one request with a fake runner. Return status and command."""
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            return mock.Mock(returncode=0, stdout="", stderr="")

        status = watcher.run_request(request, runner=fake_run)
        return status, seen.get("command") or []

    def run_refused(self, request):
        return watcher.run_request(
            request, runner=lambda *a, **k: self.fail("must not run"))

    # ---- the two billable flags -------------------------------------

    def test_the_stage_flags_are_billable_and_never_plain(self):
        self.assertEqual("applicability",
                         watcher.BILLABLE_FLAGS["--applicability-live"])
        self.assertEqual("assembly",
                         watcher.BILLABLE_FLAGS["--assemble-live"])
        for command, flags in watcher.ALLOWED_REQUEST_FLAGS.items():
            for flag in ("--applicability-live", "--assemble-live"):
                self.assertNotIn(
                    flag, flags,
                    f"{command} must not admit {flag} without consent")

    def test_applicability_consent_admits_only_its_own_flag(self):
        status, command = self.run_ok(self.write_request(
            "ok", args=["--applicability-live"],
            billable_ok=["applicability"], requested_by="angelo"))
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--applicability-live", command)
        self.assertEqual(["applicability"], status["billable_ok"])
        self.assertEqual("angelo", status["requested_by"])

        status = self.run_refused(self.write_request(
            "cross", args=["--assemble-live"],
            billable_ok=["applicability"]))
        self.assertIn("look-and-report", status["refused"])

    def test_assembly_consent_admits_only_its_own_flag(self):
        status, command = self.run_ok(self.write_request(
            "ok", args=["--assemble-live"], billable_ok=["assembly"]))
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--assemble-live", command)

        status = self.run_refused(self.write_request(
            "cross", args=["--applicability-live"],
            billable_ok=["assembly"]))
        self.assertIn("look-and-report", status["refused"])

    def test_empty_consent_admits_neither_new_flag(self):
        for index, flag in enumerate(("--applicability-live",
                                      "--assemble-live")):
            for consent in (None, []):
                with self.subTest(flag=flag, consent=consent):
                    over = {} if consent is None else {"billable_ok": consent}
                    status = self.run_refused(self.write_request(
                        f"empty{index}{consent is None}",
                        args=[flag], **over))
                    self.assertIn("look-and-report", status["refused"])
                    self.assertIn("Billable steps require billable_ok",
                                  status["refused"])

    # ---- the file-changes flag --------------------------------------

    def test_write_assembly_rides_file_changes_ok(self):
        self.assertEqual("write-assembly",
                         watcher.WORKBOOK_CHANGE_FLAGS["--write-assembly"])
        status, command = self.run_ok(self.write_request(
            "wa", args=["--write-assembly"],
            file_changes_ok=["write-assembly"], requested_by="angelo"))
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--write-assembly", command)
        self.assertEqual(["write-assembly"], status["file_changes_ok"])
        self.assertEqual("angelo", status["requested_by"])

    def test_write_assembly_without_its_consent_is_refused(self):
        # No consent at all, and billable consent alone, both refuse.
        # A model-call consent never authorizes a file change.
        for run_id, over in (("bare", {}),
                             ("billable", {"billable_ok":
                                           ["applicability", "assembly"]}),
                             ("other", {"file_changes_ok":
                                        ["apply-proposed-labels"]})):
            with self.subTest(over=over):
                status = self.run_refused(self.write_request(
                    run_id, args=["--write-assembly"], **over))
                self.assertIn("file_changes_ok", status["refused"])

    # ---- the artifacts that ride back -------------------------------

    def test_the_stage_sidecars_are_on_the_artifact_list(self):
        for name in ("variable_applicability.json",
                     "variable_applicability.md",
                     "assembly_agent.json",
                     "assembly_agent.md",
                     "agent_hypotheses.json"):
            self.assertIn(name, watcher.ARTIFACT_NAMES)

    def test_the_agent_journal_stays_local(self):
        self.assertNotIn("assembly_agent_journal.json",
                         watcher.ARTIFACT_NAMES)


if __name__ == "__main__":
    unittest.main()
