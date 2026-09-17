#!/usr/bin/env python3
"""The remote side of the interpretation step.

--interpret-live is billable. It lives ONLY in BILLABLE_FLAGS, never in
ALLOWED_REQUEST_FLAGS: a request runs it only when the request itself
records the person's consent for "interpretation". The sidecars ride
back with the other artifacts, and the brief counts the measured
results with one line. No test runs a real command or makes a model
call; the runner is always a fake.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import digest
import request_run
import watch_and_run as watcher


class InterpretFlagCase(unittest.TestCase):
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

    def test_interpret_live_is_billable_and_never_a_plain_flag(self):
        self.assertEqual("interpretation",
                         watcher.BILLABLE_FLAGS["--interpret-live"])
        for command, flags in watcher.ALLOWED_REQUEST_FLAGS.items():
            self.assertNotIn(
                "--interpret-live", flags,
                f"{command} must not admit the flag without consent")

    def test_recorded_consent_admits_the_flag(self):
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            return mock.Mock(returncode=0, stdout="", stderr="")

        status = watcher.run_request(
            self.write_request(args=["--interpret-live"],
                               billable_ok=["interpretation"],
                               requested_by="angelo"),
            runner=fake_run)
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--interpret-live", seen["command"])
        self.assertEqual(["interpretation"], status["billable_ok"])
        self.assertEqual("angelo", status["requested_by"])

    def test_no_consent_refuses_with_the_honest_sentence(self):
        status = watcher.run_request(
            self.write_request(args=["--interpret-live"]),
            runner=lambda *a, **k: self.fail("must not run"))
        self.assertIsNone(status["exit_code"])
        self.assertIn("look-and-report", status["refused"])
        self.assertIn("Billable steps require billable_ok",
                      status["refused"])

    def test_labels_consent_does_not_admit_the_interpretation_flag(self):
        status = watcher.run_request(
            self.write_request(args=["--interpret-live"],
                               billable_ok=["labels"]),
            runner=lambda *a, **k: self.fail("must not run"))
        self.assertIn("look-and-report", status["refused"])

    def test_the_interpretation_sidecars_are_on_the_artifact_list(self):
        self.assertIn("dataset_interpretation.json",
                      watcher.ARTIFACT_NAMES)
        self.assertIn("dataset_interpretation.md", watcher.ARTIFACT_NAMES)

    def test_the_sidecars_ride_back_with_the_result(self):
        metadata = self.survey / "Work" / "gld_readiness" / "metadata"
        metadata.mkdir(parents=True)
        (metadata / "relationship-classification.json").write_text("{}")
        (metadata / "relationship-classification.md").write_text("# roles\n")

        status = watcher.run_request(
            self.write_request(args=["--interpret-live"],
                               billable_ok=["interpretation"]),
            runner=lambda *a, **k: mock.Mock(returncode=0, stdout="",
                                             stderr=""))
        self.assertEqual(0, status["exit_code"])
        artifacts = self.results / "r1" / "artifacts"
        names = [p.name for p in artifacts.rglob("*") if p.is_file()]
        self.assertIn("relationship-classification.json", names)
        self.assertIn("relationship-classification.md", names)


class RequestConsentCase(unittest.TestCase):
    """request_run records the consent; without the choice no request
    could ever carry it."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.requests = tmp / "runs" / "requests"
        for attr, value in (("REPO", tmp), ("REQUESTS", self.requests)):
            patcher = mock.patch.object(request_run, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_interpretation_is_a_recordable_consent(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            # The value starts with a dash, so it rides as --arg=...,
            # the way a person types it.
            code = request_run.main([
                "C:/GLD/THA_2003_LFS", "--command", "harmonization-prep",
                "--arg=--interpret-live",
                "--allow-billable", "interpretation", "--no-push"])
        self.assertEqual(0, code)
        self.assertIn("AUTHORIZES billable model calls for: "
                      "interpretation", out.getvalue())
        written = list(self.requests.glob("*.json"))
        self.assertEqual(1, len(written))
        request = json.loads(written[0].read_text(encoding="utf-8"))
        self.assertEqual(["interpretation"], request["billable_ok"])
        self.assertEqual(["--interpret-live"], request["args"])

    def test_an_unknown_billable_kind_is_refused(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                request_run.main([
                    "C:/GLD/THA_2003_LFS",
                    "--allow-billable", "coffee", "--no-push"])
        self.assertFalse(self.requests.exists())


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


class InterpretationBriefCase(unittest.TestCase):
    """The brief counts the sidecar's measured results, both
    directions: a real record gets its line, an empty one gets none."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.result = (Path(self._tmp.name)
                       / "20260912-101010-harmonization-prep")
        self.result.mkdir()
        self.started = time.time() - 300
        self.finished = self.started + 40
        (self.result / "status.json").write_text(json.dumps({
            "id": self.result.name,
            "machine": "LAPTOP-1",
            "command": ["python", "run_harmonization_prep.py",
                        "C:\\GLD\\IND\\IND_2023_PLFS", "--no-chat"],
            "exit_code": 0,
            "started_at": _iso(self.started),
            "finished_at": _iso(self.finished),
        }), encoding="utf-8")
        (self.result / "console.log").write_text("done\n",
                                                 encoding="utf-8")

    def write_sidecar(self, payload) -> None:
        path = (self.result / "artifacts" / "metadata"
                / "dataset_interpretation.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")
        fresh = self.started + 10
        os.utime(path, (fresh, fresh))

    def test_the_sidecar_is_a_headline_source(self):
        self.assertIn("dataset_interpretation.json",
                      digest.HEADLINE_JSON_NAMES)

    def test_the_brief_counts_the_measured_results(self):
        self.write_sidecar({"hypotheses": [
            {"kind": "merge", "outcome": "confirmed"},
            {"kind": "merge", "outcome": "rejected"},
            {"kind": "append", "outcome": "rejected"},
        ]})
        brief = digest.build_brief(self.result)
        self.assertIn("Interpretation: 3 proposal(s), 1 confirmed by "
                      "measurement, 2 rejected.", brief)

    def test_an_empty_record_adds_no_line(self):
        self.write_sidecar({"status": "nothing_proposed",
                            "hypotheses": [], "roles": []})
        brief = digest.build_brief(self.result)
        self.assertNotIn("Interpretation:", brief)


if __name__ == "__main__":
    unittest.main()
