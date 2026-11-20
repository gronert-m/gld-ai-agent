#!/usr/bin/env python3
"""The remote lists of the one harmonization-prep.

A remote run has no keyboard. The watcher admits --no-docs and --no-convert
with no consent, because each of them only removes a step. It admits the two
flags that start the model steps of the data prep, --classify-live and
--assemble-live, only when the request records the consent data-prep. It
never admits --no-stages, --docs-live or --duplicates-live. The old name
harmonization-readiness has a launcher that prints a notice, and the sender
writes no request for it.

No test runs a real command, calls a model or uses git. The runner is a fake.
The sender runs with --no-push, or a patch stops it before its git calls.
Each survey name, user name and note in this file is INVENTED.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import request_run
import watch_and_run as watcher

# The two lines that the old name prints. The words are written out here,
# so a change of the words in the code fails the test.
OLD_NAME_NOTICE = [
    "harmonization-readiness is now a part of harmonization-prep. "
    "No request was sent.",
    'Send: request_run.py "<survey folder on the laptop>" '
    "--command harmonization-prep",
]
LIVE_FLAGS = ("--classify-live", "--assemble-live")
NEVER_ADMITTED_FLAGS = ("--no-stages", "--docs-live", "--duplicates-live")
EVERY_CONSENT = {"billable_ok": ["labels", "data-prep"],
                 "file_changes_ok": ["fresh-workbook",
                                     "apply-proposed-labels"]}


class PrepRequestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.requests = self.root / "runs" / "requests"
        self.results = self.root / "runs" / "results"
        self.results.mkdir(parents=True)
        self.survey = self.root / "THA_2003_LFS"
        self.survey.mkdir()
        for module, attr, value in (
                (watcher, "REQUESTS", self.requests),
                (watcher, "RESULTS", self.results),
                (request_run, "REPO", self.root),
                (request_run, "REQUESTS", self.requests)):
            patcher = mock.patch.object(module, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(request_run.getpass, "getuser",
                                    return_value="tester")
        patcher.start()
        self.addCleanup(patcher.stop)

    # ---- helpers -------------------------------------------------------

    def request(self, run_id="r1", **over):
        request = {"id": run_id, "command": "harmonization-prep",
                   "survey": str(self.survey), "args": []}
        request.update(over)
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

    def send(self, *argv):
        """One call of the sender. Return the exit code and the stdout."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = request_run.main([str(self.survey), *argv])
        return code, out.getvalue()

    def written(self):
        """The request files that the sender wrote."""
        if not self.requests.is_dir():
            return []
        return sorted(self.requests.glob("*.json"))

    def sent_request(self):
        files = self.written()
        self.assertEqual(1, len(files))
        return json.loads(files[0].read_text(encoding="utf-8"))

    # ---- the flags that remove a step ----------------------------------

    def test_no_docs_and_no_convert_pass_with_no_consent(self):
        prep = watcher.ALLOWED_REQUEST_FLAGS["harmonization-prep"]
        self.assertTrue({"--no-docs", "--no-convert"} <= prep)
        for flags in (["--no-docs"], ["--no-convert"],
                      ["--no-docs", "--no-convert"]):
            with self.subTest(flags=flags):
                status, command = self.run_ok(self.request(args=flags))
                self.assertEqual(0, status["exit_code"])
                self.assertNotIn("refused", status)
                for flag in flags:
                    self.assertIn(flag, command)

    # ---- the consent data-prep -----------------------------------------

    def test_the_live_flags_are_billable_and_never_plain(self):
        for flag in LIVE_FLAGS:
            self.assertEqual("data-prep", watcher.BILLABLE_FLAGS[flag])
            for command, flags in watcher.ALLOWED_REQUEST_FLAGS.items():
                self.assertNotIn(
                    flag, flags,
                    f"{command} must not admit {flag} without consent")

    def test_the_data_prep_consent_admits_the_live_flags(self):
        for flags in (["--classify-live"], ["--assemble-live"],
                      list(LIVE_FLAGS)):
            with self.subTest(flags=flags):
                status, command = self.run_ok(self.request(
                    args=flags, billable_ok=["data-prep"],
                    requested_by="angelo"))
                self.assertEqual(0, status["exit_code"])
                for flag in flags:
                    self.assertIn(flag, command)
                self.assertEqual(["data-prep"], status["billable_ok"],
                                 "the result echoes the consent")
                self.assertEqual("angelo", status["requested_by"])

    def test_a_live_flag_with_no_consent_is_refused(self):
        for flag in LIVE_FLAGS:
            for over in ({}, {"billable_ok": []}, {"billable_ok": None}):
                for spelling in (flag, flag + "=1"):
                    with self.subTest(flag=spelling, over=over):
                        status = self.run_refused(
                            self.request(args=[spelling], **over))
                        self.assertIn("look-and-report", status["refused"])
                        self.assertIn("Billable steps require billable_ok",
                                      status["refused"])

    def test_a_consent_of_another_kind_does_not_admit_a_live_flag(self):
        others = (["labels"], ["labels", "applicability", "assembly"],
                  ["unrelated"], ["data_prep"], ["Data-Prep"], [True],
                  "data-prep", {"data-prep": True})
        for flag in LIVE_FLAGS:
            for consent in others:
                with self.subTest(flag=flag, consent=consent):
                    status = self.run_refused(self.request(
                        args=[flag], billable_ok=consent,
                        file_changes_ok=["fresh-workbook"]))
                    self.assertIn("look-and-report", status["refused"])

    def test_the_data_prep_consent_admits_no_other_flag_that_spends(self):
        for flag in ("--labels-live", "--profile"):
            with self.subTest(flag=flag):
                status = self.run_refused(self.request(
                    args=[flag], billable_ok=["data-prep"]))
                self.assertIn("look-and-report", status["refused"])
        for flag in ("--fresh-workbook", "--apply-proposed-labels"):
            with self.subTest(flag=flag):
                status = self.run_refused(self.request(
                    args=[flag], billable_ok=["data-prep"]))
                self.assertIn("file_changes_ok", status["refused"])

    def test_both_billable_consents_admit_both_kinds_of_flag(self):
        flags = ["--profile", "--labels-live", *LIVE_FLAGS]
        status, command = self.run_ok(self.request(
            args=flags, billable_ok=["labels", "data-prep"]))
        self.assertEqual(0, status["exit_code"])
        for flag in flags:
            self.assertIn(flag, command)
        self.assertEqual(["labels", "data-prep"], status["billable_ok"])

    # ---- the flags that stay off every list ----------------------------

    def test_no_stages_docs_live_and_duplicates_live_are_on_no_list(self):
        for flag in NEVER_ADMITTED_FLAGS:
            with self.subTest(flag=flag):
                for command, flags in watcher.ALLOWED_REQUEST_FLAGS.items():
                    self.assertNotIn(flag, flags, command)
                self.assertNotIn(flag, watcher.BILLABLE_FLAGS)
                self.assertNotIn(flag, watcher.WORKBOOK_CHANGE_FLAGS)

    def test_those_flags_are_refused_with_no_consent(self):
        for flag in NEVER_ADMITTED_FLAGS:
            with self.subTest(flag=flag):
                status = self.run_refused(self.request(args=[flag]))
                self.assertIn("look-and-report", status["refused"])

    def test_those_flags_are_refused_with_every_consent(self):
        for command in ("harmonization-prep", "harmonization-readiness"):
            for flag in NEVER_ADMITTED_FLAGS:
                for spelling in (flag, flag + "=1"):
                    with self.subTest(command=command, flag=spelling):
                        status = self.run_refused(self.request(
                            command=command, args=[spelling],
                            **EVERY_CONSENT))
                        self.assertIn("look-and-report", status["refused"])

    def test_every_consent_still_admits_the_flags_that_it_names(self):
        # The other direction of the test above: the same request, with
        # the same consents, runs when it names only admitted flags.
        flags = ["--profile", "--labels-live", *LIVE_FLAGS,
                 "--fresh-workbook", "--apply-proposed-labels",
                 "--no-docs", "--no-convert", "--force"]
        status, command = self.run_ok(self.request(
            args=flags, requested_by="angelo", **EVERY_CONSENT))
        self.assertEqual(0, status["exit_code"])
        for flag in flags:
            self.assertIn(flag, command)

    # ---- the old name on the laptop ------------------------------------

    def test_the_old_name_launches_the_notice_script(self):
        notice = watcher.REPO / "Codes" / "readiness" / "readiness_notice.py"
        self.assertEqual([sys.executable, str(notice)],
                         watcher._launchers()["harmonization-readiness"])

    def test_a_request_for_the_old_name_runs_the_notice_launcher(self):
        status, command = self.run_ok(self.request(
            command="harmonization-readiness", args=["--no-docs"]))
        self.assertEqual(0, status["exit_code"])
        notice = watcher.REPO / "Codes" / "readiness" / "readiness_notice.py"
        self.assertEqual(str(notice), command[1])
        self.assertIn("--no-docs", command)

    def test_a_request_for_prep_keeps_the_launcher_of_prep(self):
        status, command = self.run_ok(self.request())
        self.assertEqual(0, status["exit_code"])
        script = (watcher.REPO / "Codes" / "readiness"
                  / "run_harmonization_prep.py")
        self.assertEqual(str(script), command[1])
        self.assertIn("--no-chat", command)

    # ---- the sender ----------------------------------------------------

    def test_the_default_command_of_the_sender_is_prep(self):
        code, _ = self.send("--no-push")
        self.assertEqual(0, code)
        request = self.sent_request()
        self.assertEqual("harmonization-prep", request["command"])
        self.assertTrue(request["id"].endswith("-harmonization-prep"))

    def test_the_sender_records_the_data_prep_consent(self):
        code, out = self.send("--no-push", "--arg=--classify-live",
                              "--arg=--assemble-live",
                              "--allow-billable", "data-prep")
        self.assertEqual(0, code)
        self.assertIn("AUTHORIZES billable model calls for: data-prep", out)
        request = self.sent_request()
        self.assertEqual(["data-prep"], request["billable_ok"])
        self.assertEqual(["--classify-live", "--assemble-live"],
                         request["args"])
        # The watcher admits the request that the sender wrote.
        status, command = self.run_ok(request)
        self.assertEqual(0, status["exit_code"])
        for flag in LIVE_FLAGS:
            self.assertIn(flag, command)

    def test_the_sender_still_records_the_label_consent(self):
        code, _ = self.send("--no-push", "--arg=--profile",
                            "--allow-billable", "labels")
        self.assertEqual(0, code)
        request = self.sent_request()
        self.assertEqual(["labels"], request["billable_ok"])
        status, command = self.run_ok(request)
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--profile", command)

    def test_a_live_flag_from_the_sender_with_no_consent_is_refused(self):
        code, _ = self.send("--no-push", "--arg=--classify-live")
        self.assertEqual(0, code)
        request = self.sent_request()
        self.assertEqual([], request["billable_ok"])
        status = self.run_refused(request)
        self.assertIn("look-and-report", status["refused"])

    def test_the_sender_refuses_a_consent_kind_that_does_not_exist(self):
        with contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit) as raised:
            self.send("--no-push", "--allow-billable", "assembly")
        self.assertEqual(2, raised.exception.code)
        self.assertEqual([], self.written())

    def test_the_old_name_sends_no_request_and_prints_the_two_lines(self):
        # No call has --no-push. If the sender went on, it would reach its
        # git calls, and the patch would stop it.
        calls = (["--command", "harmonization-readiness"],
                 ["--command=harmonization-readiness", "--arg=--no-docs",
                  "--note", "old habit", "--allow-billable", "data-prep"])
        with mock.patch.object(
                request_run.subprocess, "run",
                side_effect=AssertionError("the sender must not use git")
        ) as git:
            for argv in calls:
                with self.subTest(argv=argv):
                    code, out = self.send(*argv)
                    self.assertEqual(2, code)
                    self.assertEqual(OLD_NAME_NOTICE, out.splitlines())
                    self.assertEqual([], self.written())
            git.assert_not_called()

    def test_the_old_name_is_still_a_command_that_the_watcher_knows(self):
        # An older copy of the sender can still write a request for the
        # old name. The watcher must answer it with the notice.
        self.assertIn("harmonization-readiness", request_run.COMMANDS)
        self.assertIn("harmonization-readiness", watcher._launchers())

    def test_the_help_of_the_consent_names_the_new_kind(self):
        seen = {}

        def stop(parser, *args, **kwargs):
            seen["parser"] = parser
            raise SystemExit(0)

        with mock.patch("argparse.ArgumentParser.parse_args",
                        autospec=True, side_effect=stop), \
                contextlib.redirect_stdout(io.StringIO()):
            with contextlib.suppress(SystemExit):
                request_run.main(["x"])
        help_of = {flag: " ".join((action.help or "").split())
                   for action in seen["parser"]._actions
                   for flag in action.option_strings}
        text = help_of["--allow-billable"]
        for part in ("'data-prep' admits --classify-live and "
                     "--assemble-live", "no data value",
                     "up to 40 distinct observed values"):
            self.assertIn(part, text)
        self.assertIn("harmonization-prep", help_of["--command"])


if __name__ == "__main__":
    unittest.main()
