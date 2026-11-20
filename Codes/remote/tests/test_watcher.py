#!/usr/bin/env python3
"""The watcher's promises: only allowlisted commands, no keyboard, an
honest status either way."""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import watch_and_run as watcher


class WatcherCase(unittest.TestCase):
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

    def test_a_request_with_a_result_is_not_pending(self):
        self.write_request("done")
        (self.results / "done").mkdir()
        (self.results / "done" / "status.json").write_text("{}")
        self.write_request("fresh")
        self.assertEqual(["fresh"],
                         [r["id"] for r in watcher.pending_requests()])

    def test_the_run_has_no_keyboard_and_no_chat(self):
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            seen["stdin"] = kwargs.get("stdin")
            return mock.Mock(returncode=0, stdout="screen text", stderr="")

        status = watcher.run_request(self.write_request(), runner=fake_run)
        self.assertEqual(0, status["exit_code"])
        self.assertEqual(subprocess.DEVNULL, seen["stdin"],
                         "no keyboard: every consent answers itself no")
        self.assertIn("--no-chat", seen["command"],
                      "a chat with no keyboard is a hang")
        self.assertEqual(
            "screen text",
            (self.results / "r1" / "console.log").read_text())

    def test_an_unknown_command_is_refused_not_run(self):
        called = []
        status = watcher.run_request(
            self.write_request(command="rm -rf /"),
            runner=lambda *a, **k: called.append(a))
        self.assertEqual([], called, "the allowlist is the whole point")
        self.assertIn("not a command", status["refused"])
        self.assertTrue((self.results / "r1" / "status.json").exists(),
                        "a refusal is still an answered request")

    def test_the_removed_harmonization_commands_are_refused(self):
        # harmonization-2 (2026-09-25) removed the harmonization pipeline,
        # so its two mailbox commands are unknown now. Prep still runs.
        for name in ("harmonization", "harmonization-diagnose"):
            called = []
            status = watcher.run_request(
                self.write_request(run_id=name, command=name,
                                   billable_ok=["harmonization"]),
                runner=lambda *a, **k: called.append(a))
            self.assertEqual([], called, name)
            self.assertIn("not a command", status["refused"], name)
        seen = []
        status = watcher.run_request(
            self.write_request(run_id="prep", command="harmonization-prep"),
            runner=lambda command, **k: seen.append(command) or mock.Mock(
                returncode=0, stdout="", stderr=""))
        self.assertEqual(0, status["exit_code"])
        self.assertTrue(seen[0][1].endswith("run_harmonization_prep.py"))

    def test_a_missing_survey_is_refused_with_the_path(self):
        status = watcher.run_request(
            self.write_request(survey=str(self.survey / "nope")),
            runner=lambda *a, **k: self.fail("must not run"))
        self.assertIn("no folder at", status["refused"])

    def test_a_spending_flag_is_refused(self):
        # The default command is harmonization-prep. It admits --force,
        # because --force spends nothing, so --force is not in this list.
        # The old name still refuses it (the next test).
        for flag in ("--labels-live", "--live", "--labels-live=1"):
            status = watcher.run_request(
                self.write_request(args=[flag]),
                runner=lambda *a, **k: self.fail("must not run"))
            self.assertIn("look-and-report", status["refused"], flag)

    def test_the_old_name_refuses_the_same_flags_and_force(self):
        for flag in ("--labels-live", "--live", "--force",
                     "--labels-live=1"):
            status = watcher.run_request(
                self.write_request(command="harmonization-readiness",
                                   args=[flag]),
                runner=lambda *a, **k: self.fail("must not run"))
            self.assertIn("look-and-report", status["refused"], flag)

    def test_a_billable_flag_needs_recorded_consent(self):
        status = watcher.run_request(
            self.write_request(args=["--labels-live"]),
            runner=lambda *a, **k: self.fail("must not run"))
        self.assertIn("look-and-report", status["refused"])

    def test_recorded_consent_admits_the_billable_flag(self):
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            return mock.Mock(returncode=0, stdout="", stderr="")

        status = watcher.run_request(
            self.write_request(command="harmonization-prep",
                               args=["--labels-live"],
                               billable_ok=["labels"],
                               requested_by="angelo"),
            runner=fake_run)
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--labels-live", seen["command"])
        self.assertEqual(["labels"], status["billable_ok"],
                         "the result echoes the consent it ran under")
        self.assertEqual("angelo", status["requested_by"])

    def test_an_allowed_flag_still_runs(self):
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            return mock.Mock(returncode=0, stdout="", stderr="")

        status = watcher.run_request(
            self.write_request(args=["--no-docs", "--no-convert"]),
            runner=fake_run)
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--no-docs", seen["command"])
        self.assertIn("--no-convert", seen["command"])

    def test_the_old_name_still_admits_no_docs(self):
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            return mock.Mock(returncode=0, stdout="", stderr="")

        status = watcher.run_request(
            self.write_request(command="harmonization-readiness",
                               args=["--no-docs"]), runner=fake_run)
        self.assertEqual(0, status["exit_code"])
        self.assertIn("--no-docs", seen["command"])

    def test_workbook_flags_require_separate_specific_consent(self):
        for flag, kind in watcher.WORKBOOK_CHANGE_FLAGS.items():
            for consent in (None, [], kind, {kind: True}, ["unrelated"], [True]):
                with self.subTest(flag=flag, consent=consent):
                    status = watcher.run_request(self.write_request(
                        command="harmonization-prep", args=[flag],
                        billable_ok=["labels"], file_changes_ok=consent),
                        runner=lambda *a, **k: self.fail("must not run"))
                    self.assertIn("file_changes_ok", status["refused"])
            seen = []
            def run(command, **kwargs):
                seen.extend(command)
                return mock.Mock(returncode=0, stdout="", stderr="")
            status = watcher.run_request(self.write_request(
                command="harmonization-prep", args=[flag], file_changes_ok=[kind],
                requested_by="angelo"), runner=run)
            self.assertEqual(0, status["exit_code"])
            self.assertIn(flag, seen)
            self.assertEqual([kind], status["file_changes_ok"])
            self.assertEqual("angelo", status["requested_by"])

    def test_workbook_consent_does_not_admit_flags_for_other_commands(self):
        request = self.write_request(command="harmonization-readiness",
            args=["--fresh-workbook"], file_changes_ok=["fresh-workbook"])
        status = watcher.run_request(request, runner=lambda *a, **k: self.fail("must not run"))
        self.assertIn("refused", status)

    def test_a_non_flag_arg_is_refused(self):
        status = watcher.run_request(
            self.write_request(args=["; del *"]),
            runner=lambda *a, **k: self.fail("must not run"))
        self.assertIn("must be flags", status["refused"])

    def test_status_only_keeps_the_console_local(self):
        status = watcher.run_request(
            self.write_request(),
            runner=lambda *a, **k: mock.Mock(returncode=0,
                                             stdout="secret-ish",
                                             stderr=""),
            push_logs=False)
        self.assertFalse((self.results / "r1" / "console.log").exists())
        self.assertTrue((self.results / "r1" / "console.local.log").exists())
        self.assertIn("stays on this machine", status["note"])

    def test_a_crashing_run_still_writes_an_honest_status(self):
        def boom(*a, **k):
            raise OSError("the disk fell over")

        status = watcher.run_request(self.write_request(), runner=boom)
        self.assertIsNone(status["exit_code"])
        self.assertIn("disk fell over", status["error"])
        self.assertNotIn("refused", status)

    def test_a_timeout_preserves_partial_output_and_is_not_a_refusal(self):
        for stdout, stderr in ((b"profiles started\n", b"last warning\xff"),
                               ("profiles started\n", "last warning")):
            with self.subTest(output_type=type(stdout).__name__):
                def timeout(*args, **kwargs):
                    raise subprocess.TimeoutExpired(
                        args[0], 7200, output=stdout, stderr=stderr)

                status = watcher.run_request(self.write_request(), runner=timeout)
                self.assertTrue(status["timed_out"])
                self.assertIsNone(status["exit_code"])
                self.assertEqual(watcher.RUN_TIMEOUT_SECONDS,
                                 status["timeout_seconds"])
                self.assertNotIn("refused", status)
                console = (self.results / "r1" / "console.log").read_text()
                self.assertIn("profiles started", console)
                self.assertIn("--- stderr ---\nlast warning", console)

    def test_a_timeout_with_no_output_still_keeps_status_only_private(self):
        def timeout(*args, **kwargs):
            raise subprocess.TimeoutExpired(args[0], 7200)

        status = watcher.run_request(self.write_request(), runner=timeout,
                                     push_logs=False)
        self.assertTrue(status["timed_out"])
        self.assertFalse((self.results / "r1" / "console.log").exists())
        self.assertEqual("", (self.results / "r1" / "console.local.log").read_text())

    def test_artifacts_ride_back_with_the_console(self):
        deep = self.survey / "Work" / "harmonization-readiness" / "metadata"
        deep.mkdir(parents=True)
        (deep / "data_log.md").write_text("# the log")
        (deep / "review_table.md").write_text("# the evidence")
        watcher.run_request(
            self.write_request(),
            runner=lambda *a, **k: mock.Mock(returncode=0, stdout="",
                                             stderr=""))
        copies = list((self.results / "r1" / "artifacts").rglob("data_log.md"))
        self.assertEqual(1, len(copies))
        evidence = list((self.results / "r1" / "artifacts").rglob("review_table.md"))
        self.assertEqual(1, len(evidence),
                         "the classifier's evidence rides back too")
        self.assertEqual("# the log", copies[0].read_text())

    def test_a_maintenance_command_gets_no_chat_flag_and_no_artifacts(self):
        deep = self.survey / "Work" / "metadata"
        deep.mkdir(parents=True)
        (deep / "data_log.md").write_text("# a report that must stay put")
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            return mock.Mock(returncode=0, stdout="added the managed block",
                             stderr="")

        status = watcher.run_request(
            self.write_request(command="setup-shortcuts"), runner=fake_run)
        self.assertEqual(0, status["exit_code"])
        self.assertNotIn("--no-chat", seen["command"])
        self.assertTrue(str(seen["command"][1]).endswith(
            "setup_shortcuts.py"))
        self.assertFalse((self.results / "r1" / "artifacts").exists(),
                         "machine setup carries no survey reports back")

    def test_set_watch_interval_is_a_maintenance_command(self):
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            return mock.Mock(returncode=0, stderr="",
                             stdout="The watcher now runs every 1 minute(s).")

        status = watcher.run_request(
            self.write_request(command="set-watch-interval",
                               args=["--minutes=1"]), runner=fake_run)
        self.assertEqual(0, status["exit_code"])
        self.assertTrue(str(seen["command"][1]).endswith(
            "set_watch_interval.py"))
        self.assertEqual("--minutes=1", seen["command"][-1])
        self.assertNotIn("--no-chat", seen["command"])
        self.assertFalse((self.results / "r1" / "artifacts").exists(),
                         "machine setup carries no survey reports back")

    def test_set_watch_interval_refuses_any_other_flag(self):
        called = []
        status = watcher.run_request(
            self.write_request(command="set-watch-interval",
                               args=["--delete"]),
            runner=lambda *a, **k: called.append(a))
        self.assertIsNone(status["exit_code"])
        self.assertIn("refused", status)
        self.assertEqual([], called, "a refused request never runs")

    def _patch_tick_files(self):
        tmp = Path(self._tmp.name)
        patcher = mock.patch.object(watcher, "REPO", tmp)
        patcher.start()
        self.addCleanup(patcher.stop)
        for attr, name in (("LOCK", ".watcher.lock"),
                           ("HEARTBEAT", ".last_tick.txt")):
            patcher = mock.patch.object(watcher, attr,
                                        tmp / "runs" / name)
            patcher.start()
            self.addCleanup(patcher.stop)
        return tmp / "runs" / ".last_tick.txt"

    def test_an_empty_tick_writes_the_heartbeat(self):
        beat_file = self._patch_tick_files()
        self.assertEqual(0, watcher.main(["--no-git"]))
        beat = beat_file.read_text()
        self.assertIn("last tick:", beat)
        self.assertIn("nothing to run.", beat)

    def test_a_working_tick_writes_what_ran(self):
        beat_file = self._patch_tick_files()
        self.write_request("r1")
        with mock.patch.object(watcher, "run_request",
                               return_value={"exit_code": 0}):
            self.assertEqual(0, watcher.main(["--no-git"]))
        self.assertIn("processed r1: exit 0", beat_file.read_text())

    def test_a_failed_pull_writes_the_heartbeat(self):
        beat_file = self._patch_tick_files()
        with mock.patch.object(watcher, "_git", return_value=1):
            self.assertEqual(1, watcher.main([]))
        self.assertIn("git pull failed", beat_file.read_text())

    def test_a_failed_child_makes_the_tick_unsuccessful(self):
        beat_file = self._patch_tick_files()
        self.write_request("r1")
        for status, word in (({"exit_code": 2}, "exit 2"),
                             ({"exit_code": None, "timed_out": True,
                               "error": "timeout"}, "timed out: timeout"),
                             ({"exit_code": None, "error": "launch failed"},
                              "failed: launch failed")):
            with self.subTest(status=status), \
                    mock.patch.object(watcher, "run_request", return_value=status), \
                    mock.patch.object(watcher, "_write_brief"):
                self.assertEqual(1, watcher.main(["--no-git"]))
            self.assertIn(f"processed r1: {word}", beat_file.read_text())
            self.assertNotIn("refused", beat_file.read_text())

    def test_a_crashing_tick_still_writes_the_heartbeat(self):
        beat_file = self._patch_tick_files()
        self.write_request("r1")
        with mock.patch.object(watcher, "run_request",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                watcher.main(["--no-git"])
        self.assertIn("tick crashed: OSError: boom",
                      beat_file.read_text())
        self.assertFalse(watcher.LOCK.exists(),
                         "a crash must still release the lock")

    def test_a_fresh_lock_leaves_the_heartbeat_alone(self):
        beat_file = self._patch_tick_files()
        watcher.LOCK.write_text("held by a live tick")
        beat_file.write_text("the holder's words")
        self.assertEqual(0, watcher.main(["--no-git"]))
        self.assertEqual("the holder's words", beat_file.read_text(),
                         "the running tick owns the heartbeat")

    def test_an_abandoned_lock_is_removed_and_the_tick_runs(self):
        import os
        import time

        beat_file = self._patch_tick_files()
        watcher.LOCK.write_text("left by a dead tick")
        old = time.time() - (watcher.RUN_TIMEOUT_SECONDS + 700)
        os.utime(watcher.LOCK, (old, old))
        self.assertEqual(0, watcher.main(["--no-git"]))
        self.assertIn("nothing to run.", beat_file.read_text())
        self.assertFalse(watcher.LOCK.exists())

    def test_survey_board_runs_without_chat_and_with_out_routed(self):
        seen = {}

        def fake_run(command, **kwargs):
            seen["command"] = command
            return mock.Mock(returncode=0, stdout="3 survey(s)",
                             stderr="")

        status = watcher.run_request(
            self.write_request(command="survey-board"), runner=fake_run)
        self.assertEqual(0, status["exit_code"])
        self.assertTrue(str(seen["command"][1]).endswith(
            "survey_board.py"))
        self.assertNotIn("--no-chat", seen["command"],
                         "the board has no chat; the flag would be "
                         "an unknown argument")
        out_value = seen["command"][seen["command"].index("--out") + 1]
        self.assertEqual(str(self.results / "r1" / "board"), out_value,
                         "the board's own output rides back inside "
                         "the result")

    def test_survey_board_copies_nothing_from_the_contributor_tree(self):
        # The request's survey path is a contributor root holding
        # many surveys. The by-name artifact sweep would push every
        # survey's reports and collapse same-named files onto one
        # target path, so the board must skip the copy entirely.
        for name in ("THA_2003_LFS-Q1", "THA_2004_LFS-Q2"):
            deep = (self.survey / "THA" / name / "Work"
                    / "harmonization-readiness" / "metadata")
            deep.mkdir(parents=True)
            (deep / "data_log.md").write_text("# one survey's log")
        watcher.run_request(
            self.write_request(command="survey-board"),
            runner=lambda *a, **k: mock.Mock(returncode=0, stdout="",
                                             stderr=""))
        self.assertFalse((self.results / "r1" / "artifacts").exists(),
                         "only the board's own --out files ride back")

    def test_request_run_and_the_watcher_agree_on_commands(self):
        import request_run

        self.assertIn("survey-board", request_run.COMMANDS)
        self.assertEqual(set(request_run.COMMANDS),
                         set(watcher._launchers()),
                         "a command a request may name must be one "
                         "the watcher can launch")

    def _main_with_fake_runner(self, stdout: str):
        """run_request with a fake runner, for main() tests.

        main() calls run_request without a runner argument, and the
        default runner is the real subprocess.run, bound at function
        definition. Patching the subprocess module cannot reach that
        bound default, so the wrapper injects the fake explicitly.
        """
        real = watcher.run_request

        def fake_runner(command, **kwargs):
            return mock.Mock(returncode=0, stdout=stdout, stderr="")

        def wrapped(request, push_logs=True):
            return real(request, runner=fake_runner,
                        push_logs=push_logs)

        return mock.patch.object(watcher, "run_request", wrapped)

    def test_the_watcher_writes_a_brief_into_each_result(self):
        self._patch_tick_files()
        self.write_request("r1")
        with self._main_with_fake_runner("readiness: data_ready\n"):
            self.assertEqual(0, watcher.main(["--no-git"]))
        brief = (self.results / "r1" / "brief.md").read_text(
            encoding="utf-8")
        self.assertIn("readiness: data_ready", brief)
        self.assertIn("exit 0", brief)

    def test_status_only_writes_no_brief(self):
        # --status-only keeps the console and the reports local, and
        # a brief quotes both, so it must stay local too (it is
        # simply not written).
        self._patch_tick_files()
        self.write_request("r1")
        with self._main_with_fake_runner("secret-ish"):
            self.assertEqual(0, watcher.main(["--no-git",
                                              "--status-only"]))
        self.assertFalse((self.results / "r1" / "brief.md").exists())

    def test_a_broken_digest_does_not_stop_the_tick(self):
        self._patch_tick_files()
        self.write_request("r1")
        # None in sys.modules makes "import digest" raise, the same
        # way a missing or broken module would.
        with self._main_with_fake_runner(""), \
                mock.patch.dict(sys.modules, {"digest": None}):
            self.assertEqual(0, watcher.main(["--no-git"]))
        self.assertTrue(
            (self.results / "r1" / "status.json").exists(),
            "the result still answers even when the digest breaks")
        self.assertFalse((self.results / "r1" / "brief.md").exists())


if __name__ == "__main__":
    unittest.main()
