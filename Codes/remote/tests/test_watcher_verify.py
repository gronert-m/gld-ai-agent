#!/usr/bin/env python3
"""The remote side of the assembly verification.

--verify-assembly is an allowed request flag for harmonization-prep
only, and it is not billable: the run is free and writes only reports
under Work. The watcher tells the child its time budget through the
environment, and the verification sidecars ride back with the other
artifacts.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import watch_and_run as watcher


class VerifyFlagCase(unittest.TestCase):
    def setUp(self):
        import tempfile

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

    def test_verify_assembly_runs_for_prep_without_billable_consent(self):
        """The flag is free, so a plain request carries it: no
        billable_ok, no refusal."""
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            return mock.Mock(returncode=0, stdout="", stderr="")

        status = watcher.run_request(
            self.write_request(args=["--verify-assembly"]), runner=fake_run)
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--verify-assembly", seen["command"])

    def test_verify_assembly_is_refused_for_readiness(self):
        status = watcher.run_request(
            self.write_request(command="harmonization-readiness",
                               args=["--verify-assembly"]),
            runner=lambda *a, **k: self.fail("must not run"))
        self.assertIn("look-and-report", status["refused"])

    def test_the_child_learns_the_watcher_budget(self):
        seen = {}

        def fake_run(command, **kwargs):
            seen["env"] = kwargs.get("env")
            return mock.Mock(returncode=0, stdout="", stderr="")

        watcher.run_request(self.write_request(), runner=fake_run)
        self.assertIsNotNone(seen["env"])
        self.assertEqual(str(watcher.RUN_TIMEOUT_SECONDS),
                         seen["env"]["GLD_RUN_TIMEOUT_SECONDS"])

    def test_the_sidecars_are_on_the_artifact_list(self):
        self.assertIn("assembly_verification.json", watcher.ARTIFACT_NAMES)
        self.assertIn("assembly_verification.md", watcher.ARTIFACT_NAMES)

    def test_the_investigation_files_are_on_the_artifact_list(self):
        self.assertIn("merge_investigations.json", watcher.ARTIFACT_NAMES)
        self.assertIn("merge_investigations.md", watcher.ARTIFACT_NAMES)
        self.assertIn("DatasetAssembly_VERIFY.do", watcher.ARTIFACT_NAMES)

    def test_the_investigation_files_ride_back_with_the_result(self):
        metadata = self.survey / "Work" / "gld_readiness" / "metadata"
        metadata.mkdir(parents=True)
        (metadata / "merge_investigations.json").write_text("{}")
        (metadata / "merge_investigations.md").write_text("# record\n")
        (metadata / "DatasetAssembly_VERIFY.do").write_text("* twin\n")

        status = watcher.run_request(
            self.write_request(args=["--assemble-live"], billable_ok=["assembly"]),
            runner=lambda *a, **k: mock.Mock(returncode=0, stdout="",
                                             stderr=""))
        self.assertEqual(0, status["exit_code"])
        artifacts = self.results / "r1" / "artifacts"
        names = [p.name for p in artifacts.rglob("*") if p.is_file()]
        self.assertIn("merge_investigations.json", names)
        self.assertIn("merge_investigations.md", names)
        self.assertIn("DatasetAssembly_VERIFY.do", names)

    def test_the_sidecars_ride_back_with_the_result(self):
        metadata = self.survey / "Work" / "gld_readiness" / "metadata"
        metadata.mkdir(parents=True)
        (metadata / "assembly_verification.json").write_text("{}")
        (metadata / "assembly_verification.md").write_text("# ok\n")

        status = watcher.run_request(
            self.write_request(args=["--assemble-live", "--verify-assembly"], billable_ok=["assembly"]),
            runner=lambda *a, **k: mock.Mock(returncode=0, stdout="",
                                             stderr=""))
        self.assertEqual(0, status["exit_code"])
        artifacts = self.results / "r1" / "artifacts"
        names = [p.name for p in artifacts.rglob("*") if p.is_file()]
        self.assertIn("assembly_verification.json", names)
        self.assertIn("assembly_verification.md", names)


if __name__ == "__main__":
    unittest.main()
