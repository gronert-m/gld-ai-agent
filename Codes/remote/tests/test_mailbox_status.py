#!/usr/bin/env python3
"""The mailbox status's promises: ages for pending requests, the
brief's verdict for arrived results, truthful heartbeat words on a
machine with no watcher, and no git command anywhere."""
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

import mailbox_status


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


class MailboxStatusCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        self.requests = self.repo / "runs" / "requests"
        self.results = self.repo / "runs" / "results"
        self.requests.mkdir(parents=True)
        self.results.mkdir(parents=True)
        # A whole second: a fractional epoch loses a microsecond in
        # the isoformat round trip and turns 2h into 1h 59m.
        self.now = float(int(time.time()))

    def write_request(self, run_id: str, age_seconds: float,
                      who: str = "angelo"):
        (self.requests / f"{run_id}.json").write_text(json.dumps({
            "id": run_id,
            "requested_at": _iso(self.now - age_seconds),
            "requested_by": who,
        }), encoding="utf-8")

    def write_result(self, run_id: str, exit_code=0, refused=None,
                     brief_line=None, age_seconds: float = 60, **extra):
        folder = self.results / run_id
        folder.mkdir()
        status = {"id": run_id, "exit_code": exit_code,
                  "finished_at": _iso(self.now - age_seconds)}
        if refused:
            status["refused"] = refused
        status.update(extra)
        (folder / "status.json").write_text(json.dumps(status),
                                            encoding="utf-8")
        if brief_line:
            (folder / "brief.md").write_text(
                f"# Brief: {run_id}\n\n{brief_line}\n",
                encoding="utf-8")

    def text(self) -> str:
        return mailbox_status.status_text(self.repo, now=self.now)

    def test_a_pending_request_shows_its_age(self):
        self.write_request("r1", age_seconds=2 * 3600)
        text = self.text()
        self.assertIn("- r1: waiting for 2h 0m (requested by angelo)",
                      text)
        self.assertIn("Pending requests (as of the last pull)", text)

    def test_a_request_with_a_result_is_not_pending(self):
        self.write_request("r1", age_seconds=60)
        self.write_result("r1")
        text = self.text()
        self.assertNotIn("waiting", text)
        self.assertIn("(none)", text)

    def test_an_arrived_result_quotes_the_brief_verdict(self):
        self.write_result("20260910-101010-x", exit_code=0,
                          brief_line="x on THA: exit 0 on LAPTOP-1.",
                          age_seconds=3 * 60)
        text = self.text()
        self.assertIn("- 20260910-101010-x: exit 0, 3m ago", text)
        self.assertIn("x on THA: exit 0 on LAPTOP-1.", text)
        self.assertIn("as of the last pull", text)

    def test_a_result_without_a_brief_says_so(self):
        self.write_result("20260910-101010-x")
        self.assertIn("(no brief.md in this result)", self.text())

    def test_a_refused_result_reads_refused(self):
        self.write_result("20260910-101010-x", exit_code=None,
                          refused="no folder at X")
        self.assertIn("20260910-101010-x: refused", self.text())

    def test_current_and_legacy_timeouts_override_old_misleading_briefs(self):
        for run_id, extra in (("current", {"timed_out": True,
                                           "error": "time limit exceeded"}),
                              ("legacy", {"refused":
                                          "still running after 7200s; killed"})):
            self.write_result(run_id, exit_code=None,
                              brief_line="refused before running anything",
                              **extra)
        text = self.text()
        self.assertIn("current: timed out", text)
        self.assertIn("legacy: timed out", text)
        self.assertIn("The run is incomplete", text)
        self.assertNotIn("refused before running anything", text)

    def test_runner_errors_are_failures(self):
        self.write_result("failed", exit_code=None, error="OSError: failed")
        self.assertIn("failed: failed", self.text())

    def test_no_heartbeat_names_the_laptop(self):
        # The heartbeat is local to the machine that runs the
        # watcher. Its absence here means "no watcher on this
        # machine", never "the watcher is dead".
        text = self.text()
        self.assertIn("No heartbeat on this machine; the watcher and "
                      "its heartbeat live on the laptop.", text)

    def test_a_heartbeat_shows_its_age_and_words(self):
        beat = self.repo / "runs" / ".last_tick.txt"
        beat.write_text("last tick: 2026-09-10\nnothing to run.\n",
                        encoding="utf-8")
        old = self.now - 3 * 60
        os.utime(beat, (old, old))
        text = self.text()
        self.assertIn("Written 3m ago:", text)
        self.assertIn("nothing to run.", text)

    def test_fetch_age_comes_from_fetch_head_without_git(self):
        git_dir = self.repo / ".git"
        git_dir.mkdir()
        fetched = git_dir / "FETCH_HEAD"
        fetched.write_text("abc\n", encoding="utf-8")
        old = self.now - 10 * 60
        os.utime(fetched, (old, old))
        self.assertIn("Last git fetch on this machine: 10m ago.",
                      self.text())

    def test_a_worktree_gitdir_file_is_followed(self):
        real = self.repo / "elsewhere" / "worktrees" / "wt"
        real.mkdir(parents=True)
        fetched = real / "FETCH_HEAD"
        fetched.write_text("abc\n", encoding="utf-8")
        old = self.now - 60
        os.utime(fetched, (old, old))
        (self.repo / ".git").write_text(f"gitdir: {real}\n",
                                        encoding="utf-8")
        self.assertIn("Last git fetch on this machine: 1m ago.",
                      self.text())

    def test_no_fetch_record_is_said_plainly(self):
        self.assertIn("No git fetch is recorded on this machine.",
                      self.text())

    def test_the_cli_runs_with_no_git(self):
        script = Path(mailbox_status.__file__)
        # PATH is empty, so git (or any other program) cannot run.
        env = {**os.environ, "PATH": ""}
        completed = subprocess.run(
            [sys.executable, str(script), "--repo", str(self.repo)],
            capture_output=True, text=True, env=env)
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertIn("# Mailbox status", completed.stdout)


if __name__ == "__main__":
    unittest.main()
