#!/usr/bin/env python3
"""The remote admission of prep's billable and file-changing flags.

--labels-live is billable. It lives ONLY in BILLABLE_FLAGS, never in
ALLOWED_REQUEST_FLAGS: a request runs it only when the request records
the person's consent for that exact kind. --apply-proposed-labels and
--fresh-workbook change files, so they ride file_changes_ok. The prep
reports ride back with the other artifacts. No test runs a real command
or makes a model call; the runner is always a fake.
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

    def test_the_marks_of_an_automatic_run_do_not_reach_the_command(self):
        # GLD_AUTO=1 answers yes to a billable question. A watcher that
        # starts in a shell with the mark must not pass it on.
        seen = {}

        def fake_run(command, **kwargs):
            seen.update(kwargs["env"])
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.dict("os.environ", {"GLD_AUTO": "1",
                                            "GLD_AUTO_POINTS": "points"}):
            status = watcher.run_request(self.write_request("marks"),
                                         runner=fake_run)
        self.assertEqual(0, status["exit_code"])
        self.assertIn("GLD_RUN_TIMEOUT_SECONDS", seen)
        self.assertNotIn("GLD_AUTO", seen)
        self.assertNotIn("GLD_AUTO_POINTS", seen)

    def run_refused(self, request):
        return watcher.run_request(
            request, runner=lambda *a, **k: self.fail("must not run"))

    # ---- the billable flag ------------------------------------------

    def test_the_label_flag_is_billable_and_never_plain(self):
        self.assertEqual("labels", watcher.BILLABLE_FLAGS["--labels-live"])
        for command, flags in watcher.ALLOWED_REQUEST_FLAGS.items():
            self.assertNotIn(
                "--labels-live", flags,
                f"{command} must not admit --labels-live without consent")

    def test_label_consent_admits_the_flag_and_records_the_author(self):
        status, command = self.run_ok(self.write_request(
            "ok", args=["--labels-live"],
            billable_ok=["labels"], requested_by="angelo"))
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--labels-live", command)
        self.assertEqual(["labels"], status["billable_ok"])
        self.assertEqual("angelo", status["requested_by"])

    def test_empty_consent_admits_no_billable_flag(self):
        for index, consent in enumerate((None, [])):
            with self.subTest(consent=consent):
                over = {} if consent is None else {"billable_ok": consent}
                status = self.run_refused(self.write_request(
                    f"empty{index}", args=["--labels-live"], **over))
                self.assertIn("look-and-report", status["refused"])
                self.assertIn("Billable steps require billable_ok",
                              status["refused"])

    def test_a_removed_step_flag_is_refused_with_any_consent(self):
        """The assembly and applicability steps are gone. Their flags are
        not admitted, whatever a request claims to consent to."""
        for index, flag in enumerate(("--applicability-live",
                                      "--assemble-live", "--classify-live",
                                      "--interpret-live", "--write-assembly",
                                      "--verify-assembly")):
            with self.subTest(flag=flag):
                status = self.run_refused(self.write_request(
                    f"gone{index}", args=[flag],
                    billable_ok=["labels", "applicability", "assembly"],
                    file_changes_ok=["fresh-workbook", "write-assembly"]))
                self.assertIn("look-and-report", status["refused"])

    # ---- the profile question (NEW, 2026-09-19) ----------------------

    def test_profile_is_billable_and_rides_the_label_consent(self):
        """--profile answers yes to the question before the profile, and
        that yes covers the billable label proposals. It needs the same
        recorded consent as --labels-live, and nothing admits it plain."""
        self.assertEqual("labels", watcher.BILLABLE_FLAGS["--profile"])
        for command, flags in watcher.ALLOWED_REQUEST_FLAGS.items():
            self.assertNotIn("--profile", flags, command)
        status, command = self.run_ok(self.write_request(
            "prof", args=["--profile"], billable_ok=["labels"],
            requested_by="angelo"))
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--profile", command)
        self.assertEqual(["labels"], status["billable_ok"])

    def test_profile_without_the_label_consent_is_refused(self):
        for index, over in enumerate(({}, {"billable_ok": []},
                                      {"file_changes_ok":
                                       ["apply-proposed-labels"]})):
            with self.subTest(over=over):
                status = self.run_refused(self.write_request(
                    f"noprof{index}", args=["--profile"], **over))
                self.assertIn("look-and-report", status["refused"])
        # The other direction: the recorded consent is the one door.
        status, command = self.run_ok(self.write_request(
            "withconsent", args=["--profile"], billable_ok=["labels"]))
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--profile", command)

    def test_no_profile_runs_without_any_consent(self):
        """--no-profile spends nothing and changes nothing: it says no to
        the question a run with no keyboard already answers no."""
        status, command = self.run_ok(self.write_request(
            "noprofile", args=["--no-profile"]))
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--no-profile", command)
        self.assertNotIn("--profile", command)

    def test_the_profile_flags_are_prep_flags_only(self):
        request = self.write_request(
            "readiness", command="harmonization-readiness",
            args=["--no-profile"], billable_ok=["labels"])
        status = self.run_refused(request)
        self.assertIn("look-and-report", status["refused"])
        self.assertIn("--no-profile", watcher._allowed_flags(
            {"command": "harmonization-prep"}))
        self.assertNotIn("--no-profile", watcher._allowed_flags(
            {"command": "harmonization-readiness"}))

    # ---- the file-changes flags -------------------------------------

    def test_apply_proposed_labels_rides_file_changes_ok(self):
        self.assertEqual(
            "apply-proposed-labels",
            watcher.WORKBOOK_CHANGE_FLAGS["--apply-proposed-labels"])
        status, command = self.run_ok(self.write_request(
            "apl", args=["--apply-proposed-labels"],
            file_changes_ok=["apply-proposed-labels"], requested_by="angelo"))
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--apply-proposed-labels", command)
        self.assertEqual(["apply-proposed-labels"], status["file_changes_ok"])
        self.assertEqual("angelo", status["requested_by"])

    def test_a_file_change_without_its_consent_is_refused(self):
        # No consent at all, and billable consent alone, both refuse.
        # A model-call consent never authorizes a file change.
        for run_id, over in (("bare", {}),
                             ("billable", {"billable_ok": ["labels"]}),
                             ("other", {"file_changes_ok":
                                        ["fresh-workbook"]})):
            with self.subTest(over=over):
                status = self.run_refused(self.write_request(
                    run_id, args=["--apply-proposed-labels"], **over))
                self.assertIn("file_changes_ok", status["refused"])

    # ---- the artifacts that ride back -------------------------------

    def test_the_prep_reports_are_on_the_artifact_list(self):
        for name in ("variable_completeness.json", "variable_completeness.md",
                     "document_label_proposals.json",
                     "document_label_proposals.md",
                     "apply_labels_FROM_DOCS_PROPOSED.do",
                     "label-summary.md"):
            self.assertIn(name, watcher.ARTIFACT_NAMES)

    def test_a_removed_step_report_never_rides_back(self):
        for name in ("variable_applicability.json", "assembly_agent.json",
                     "dataset_relationships.json", "assembly_verification.json",
                     "dataset_interpretation.json",
                     "relationship-classification.json",
                     "assembly-manifest.json"):
            self.assertNotIn(name, watcher.ARTIFACT_NAMES)


if __name__ == "__main__":
    unittest.main()
