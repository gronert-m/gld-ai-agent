#!/usr/bin/env python3
"""The Mac reads the laptop's watcher logs.

mailbox_status shows each committed machine log with the age of its
last tick start and its last lines, and it still runs no git. The
brief quotes the last 40 lines of a result's watcher.log when the run
went wrong, and it gives one pointer line when the run was clean. The
fixtures follow the watcher's log formats. Every line is "<local ISO
time to seconds> <text>", and a tick starts with "=== tick start ===".
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import digest
import mailbox_status

TICK_START = "=== tick start ==="
POINTER = "The watcher log for this run is in watcher.log."
MISSING = ("The result folder held no watcher.log when this brief was "
           "written.")


def _stamp(epoch: float) -> str:
    """A watcher line time: local ISO time to seconds, with its offset."""
    return datetime.fromtimestamp(epoch, timezone.utc).astimezone() \
        .isoformat(timespec="seconds")


def _iso(epoch: float) -> str:
    """A status.json time."""
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def _tick(start: float, texts: list[str], heartbeat: str) -> list[str]:
    """One tick in the watcher's format, one second per line."""
    body = [TICK_START, *texts, f"=== tick end: {heartbeat} ==="]
    return [f"{_stamp(start + i)} {text}" for i, text in enumerate(body)]


class MachineLogCase(unittest.TestCase):
    """The watcher log section of mailbox_status."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        (self.repo / "runs" / "requests").mkdir(parents=True)
        (self.repo / "runs" / "results").mkdir(parents=True)
        self.now = float(int(time.time()))

    def write_machine_log(self, machine: str, entries: list[str]) -> Path:
        folder = self.repo / "runs" / "watcher"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{machine}.log"
        path.write_text("".join(f"{e}\n" for e in entries),
                        encoding="utf-8")
        return path

    def laptop_entries(self) -> list[str]:
        """Six failed pulls, hourly from 7h to 2h ago, then a run 12m ago.

        The log has 35 lines. The last tick start is 12 minutes old,
        and five older tick starts sit before it.
        """
        entries: list[str] = []
        for number, hours in enumerate((7, 6, 5, 4, 3, 2), start=1):
            entries += _tick(
                self.now - hours * 3600,
                [f"git pull: fatal: unable to access "
                 f"'https://***@github.com/wb/gld.git/': could not "
                 f"resolve host (try {number})",
                 "git pull exited 1",
                 "git pull failed; not running anything on a stale tree."],
                "git pull failed; did not run.")
        entries += _tick(
            self.now - 12 * 60,
            ["git pull: Already up to date.",
             "running 20260915-101010-harmonization-readiness ...",
             "  exit 0"],
            "processed 20260915-101010-harmonization-readiness: exit 0")
        self.assertEqual(35, len(entries))
        return entries

    def text(self, **kwargs) -> str:
        return mailbox_status.status_text(self.repo, now=self.now, **kwargs)

    def run_main(self, *args: str) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = mailbox_status.main(["--repo", str(self.repo), *args])
        self.assertEqual(0, code)
        return out.getvalue()

    def shown_entries(self, text: str, entries: list[str]) -> list[str]:
        """The log entries the report printed, in report order."""
        wanted = set(entries)
        return [line[2:] for line in text.splitlines()
                if line.startswith("  ") and line[2:] in wanted]

    def test_each_machine_log_shows_its_name_age_and_last_15_lines(self):
        laptop = self.laptop_entries()
        self.write_machine_log("LAPTOP-1", laptop)
        other = _tick(self.now - 3 * 3600, ["git pull: Already up to date.",
                                            "git push exited 1"],
                      "nothing to run.")
        self.write_machine_log("WB-PC_2.x", other)
        text = self.text()

        self.assertIn("## Watcher log (laptop, as of its last push)", text)
        self.assertIn("Machine LAPTOP-1: the last tick start was 12m ago.",
                      text)
        self.assertIn("Machine WB-PC_2.x: the last tick start was 3h 0m "
                      "ago.", text)
        self.assertIn("Last 15 of 35 line(s):", text)
        self.assertIn("Last 4 of 4 line(s):", text)
        self.assertEqual(laptop[-15:] + other,
                         self.shown_entries(text, laptop + other))
        self.assertNotIn(laptop[-16], text)

    def test_the_section_sits_between_the_results_and_the_heartbeat(self):
        self.write_machine_log("LAPTOP-1", self.laptop_entries())
        text = self.text()
        results = text.index("## Arrived results")
        section = text.index("## Watcher log (laptop, as of its last push)")
        heartbeat = text.index("## Watcher heartbeat")
        self.assertLess(results, section)
        self.assertLess(section, heartbeat)
        self.assertLess(section, text.index("Machine LAPTOP-1"))
        self.assertLess(text.index("Machine LAPTOP-1"), heartbeat)

    def test_the_age_comes_from_the_last_tick_start_line(self):
        # Five older tick starts sit before the last one, and three
        # later lines follow it. Neither kind sets the age.
        self.write_machine_log("LAPTOP-1", self.laptop_entries())
        text = self.text()
        self.assertIn("was 12m ago.", text)
        for hours in (7, 6, 5, 4, 3, 2):
            self.assertNotIn(f"was {hours}h 0m ago", text)

    def test_the_watcher_flag_shows_n_lines(self):
        laptop = self.laptop_entries()
        self.write_machine_log("LAPTOP-1", laptop)

        three = self.run_main("--watcher", "3")
        self.assertIn("Last 3 of 35 line(s):", three)
        self.assertEqual(laptop[-3:], self.shown_entries(three, laptop))

        everything = self.run_main("--watcher", "100")
        self.assertIn("Last 35 of 35 line(s):", everything)
        self.assertEqual(laptop, self.shown_entries(everything, laptop))

        default = self.run_main()
        self.assertEqual(laptop[-15:], self.shown_entries(default, laptop))

    def test_watcher_zero_keeps_the_age_and_shows_no_lines(self):
        laptop = self.laptop_entries()
        self.write_machine_log("LAPTOP-1", laptop)
        text = self.run_main("--watcher", "0")
        self.assertIn("Machine LAPTOP-1: the last tick start was", text)
        self.assertEqual([], self.shown_entries(text, laptop))
        self.assertNotIn("line(s):", text)

    def test_a_bad_watcher_count_is_refused(self):
        for bad in ("-1", "abc", "2.5"):
            with self.subTest(value=bad):
                with contextlib.redirect_stderr(io.StringIO()), \
                        contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaises(SystemExit) as caught:
                        mailbox_status.main(["--repo", str(self.repo),
                                             "--watcher", bad])
                self.assertEqual(2, caught.exception.code)

    def test_no_watcher_folder_prints_the_exact_sentence(self):
        text = self.text()
        self.assertIn("## Watcher log (laptop, as of its last push)\n"
                      "No watcher log has arrived yet. It appears after "
                      "the laptop runs the new watcher and pushes.\n",
                      text)

    def test_a_folder_with_no_log_file_prints_the_same_sentence(self):
        folder = self.repo / "runs" / "watcher"
        folder.mkdir(parents=True)
        (folder / "notes.txt").write_text("not a log\n", encoding="utf-8")
        (folder / "old.log").mkdir()
        self.assertIn("No watcher log has arrived yet. It appears after "
                      "the laptop runs the new watcher and pushes.",
                      self.text())

    def test_the_other_sections_still_show_beside_a_machine_log(self):
        self.write_machine_log("LAPTOP-1", self.laptop_entries())
        (self.repo / "runs" / "requests" / "r1.json").write_text(
            json.dumps({"id": "r1", "requested_at": _iso(self.now - 120),
                        "requested_by": "angelo"}), encoding="utf-8")
        text = mailbox_status.status_text(self.repo, self.now)
        self.assertIn("- r1: waiting for 2m (requested by angelo)", text)
        self.assertIn("No heartbeat on this machine; the watcher and its "
                      "heartbeat live on the laptop.", text)
        self.assertIn("No git fetch is recorded on this machine.", text)

    def test_a_log_without_a_tick_start_says_so(self):
        entries = [f"{_stamp(self.now - 60)} git push exited 1"]
        self.write_machine_log("LAPTOP-1", entries)
        text = self.text()
        self.assertIn("Machine LAPTOP-1: the log holds no tick start line.",
                      text)
        self.assertIn(f"  {entries[0]}", text)

    def test_an_empty_log_says_so(self):
        self.write_machine_log("LAPTOP-1", [])
        self.assertIn("Machine LAPTOP-1: the log file is empty.", self.text())

    def test_a_stamp_without_a_zone_names_the_assumption(self):
        naive = datetime.fromtimestamp(self.now - 10 * 60).isoformat(
            timespec="seconds")
        self.write_machine_log("LAPTOP-1", [f"{naive} {TICK_START}"])
        self.assertIn("the last tick start was 10m ago (the log records no "
                      "time zone, so the age uses this machine's zone).",
                      self.text())

    def test_a_stamp_ahead_of_this_clock_is_named(self):
        self.write_machine_log(
            "LAPTOP-1", [f"{_stamp(self.now + 3600)} {TICK_START}"])
        self.assertIn("the last tick start is dated 1h 0m after this "
                      "machine's clock; the two clocks disagree.",
                      self.text())

    def test_the_cli_with_a_machine_log_runs_with_no_git(self):
        self.write_machine_log("LAPTOP-1", self.laptop_entries())
        script = Path(mailbox_status.__file__)
        # PATH is empty, so git (or any other program) cannot run.
        env = {**os.environ, "PATH": ""}
        completed = subprocess.run(
            [sys.executable, str(script), "--repo", str(self.repo),
             "--watcher", "5"],
            capture_output=True, text=True, env=env)
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertIn("Last 5 of 35 line(s):", completed.stdout)

    def test_the_report_starts_no_process(self):
        # A git binary named by a full path would not need PATH. So the
        # process calls themselves fail here, and the report must still
        # complete.
        self.write_machine_log("LAPTOP-1", self.laptop_entries())
        stop = AssertionError("mailbox_status started a process")
        with mock.patch.object(subprocess, "Popen", side_effect=stop), \
                mock.patch.object(os, "system", side_effect=stop):
            text = self.run_main("--watcher", "5")
        self.assertIn("Last 5 of 35 line(s):", text)


class BriefWatcherLogCase(unittest.TestCase):
    """The watcher log lines of digest.build_brief."""

    PROBLEMS = {
        "timed out": ({"exit_code": None, "timed_out": True,
                       "error": "run exceeded 7200s timeout; stopped "
                                "before completion"}, "TIMED OUT"),
        "failed": ({"exit_code": None, "error": "OSError: runner failed"},
                   "FAILED on LAPTOP-1"),
        "refused": ({"exit_code": None,
                     "refused": "'rm' is not a command requests may run"},
                    "refused on LAPTOP-1"),
        "nonzero exit": ({"exit_code": 2},
                         "FAILED with exit code 2 on LAPTOP-1"),
        "no exit code": ({"exit_code": None}, "incomplete on LAPTOP-1"),
    }

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.started = time.time() - 300
        self.finished = self.started + 40

    def make_result(self, name: str, console: str | None = None,
                    **status_over) -> Path:
        folder = self.root / name / "20260915-101010-harmonization-readiness"
        folder.mkdir(parents=True)
        status = {
            "id": folder.name,
            "machine": "LAPTOP-1",
            "command": ["python", "run_readiness.py",
                        "C:\\GLD\\THA\\THA_2003_LFS-Q1", "--no-chat"],
            "exit_code": 0,
            "started_at": _iso(self.started),
            "finished_at": _iso(self.finished),
        }
        status.update(status_over)
        (folder / "status.json").write_text(json.dumps(status),
                                            encoding="utf-8")
        if console is not None:
            (folder / "console.log").write_text(console, encoding="utf-8")
        return folder

    def write_watcher_log(self, folder: Path, count: int = 50,
                          name: str = "watcher.log") -> list[str]:
        """A per-result log: the tick header, then the run's own lines."""
        texts = [TICK_START, "git pull: Already up to date.",
                 f"running {folder.name} ..."]
        texts += [f"note {i:03d} while running" for i in
                  range(len(texts) + 1, count + 1)]
        entries = [f"{_stamp(self.started + i)} {text}"
                   for i, text in enumerate(texts[:count])]
        (folder / name).write_text("".join(f"{e}\n" for e in entries),
                                   encoding="utf-8")
        return entries

    def write_artifact(self, folder: Path) -> None:
        path = folder / "artifacts" / "Stata" / "a" / \
            "variable_completeness.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"counts": {"unresolved": 3}}),
                        encoding="utf-8")
        fresh = self.started + 10
        os.utime(path, (fresh, fresh))

    def quoted_block(self, brief: str) -> list[str]:
        """The lines inside the fence under the watcher log heading."""
        lines = brief.splitlines()
        start = lines.index("## Watcher log for this run")
        fence = lines[start + 2]
        self.assertTrue(fence.startswith("```"), fence)
        end = lines.index(fence, start + 3)
        return lines[start + 3:end]

    def test_a_problem_result_quotes_the_last_40_lines(self):
        for kind, (over, verdict) in self.PROBLEMS.items():
            with self.subTest(kind=kind):
                console = None if kind == "refused" else \
                    "profiles started\n--- stderr ---\nboom\n"
                folder = self.make_result(kind.replace(" ", "_"),
                                          console=console, **over)
                entries = self.write_watcher_log(folder, 50)
                brief = digest.build_brief(folder)

                self.assertIn(verdict, brief)
                self.assertIn("## Watcher log for this run", brief)
                self.assertIn("The last 40 of 50 lines of watcher.log",
                              brief)
                self.assertEqual(entries[-40:], self.quoted_block(brief))
                self.assertNotIn(entries[-41], brief)
                self.assertNotIn(TICK_START, brief)
                self.assertNotIn(POINTER, brief)

    def test_the_verdict_stays_the_first_line_mailbox_status_quotes(self):
        folder = self.make_result("verdict", console="x\n", exit_code=2)
        self.write_watcher_log(folder, 50)
        digest.write_brief(folder)
        self.assertEqual(
            "harmonization-readiness on THA_2003_LFS-Q1: FAILED with exit "
            "code 2 on LAPTOP-1.",
            mailbox_status._brief_verdict(folder))

    def test_a_short_log_is_quoted_whole(self):
        folder = self.make_result("short", console="x\n", exit_code=1)
        entries = self.write_watcher_log(folder, 12)
        brief = digest.build_brief(folder)
        self.assertIn("All 12 line(s) of watcher.log", brief)
        self.assertEqual(entries, self.quoted_block(brief))

    def test_a_clean_result_gets_only_the_pointer_line(self):
        folder = self.make_result("clean",
                                  console="readiness: data_ready\n")
        entries = self.write_watcher_log(folder, 50)
        brief = digest.build_brief(folder)
        self.assertIn("exit 0 on LAPTOP-1. (readiness: data_ready)", brief)
        mentions = [line for line in brief.splitlines()
                    if "watcher" in line.lower()]
        self.assertEqual([POINTER], mentions)
        self.assertNotIn("```", brief)
        for entry in entries:
            self.assertNotIn(entry, brief)

    def test_watcher_logs_never_show_as_carried_files(self):
        for name, over in (("clean", {}), ("broken", {"exit_code": 2})):
            with self.subTest(result=name):
                folder = self.make_result(name, console="x\n", **over)
                self.write_watcher_log(folder, 5)
                self.write_watcher_log(folder, 5, name="watcher.local.log")
                self.write_artifact(folder)
                brief = digest.build_brief(folder)
                listed = [line for line in brief.splitlines()
                          if line.startswith("- ")]
                # The real artifact is still listed, so the exclusion
                # does not hide the files that rode back.
                self.assertIn("- artifacts/Stata/a/"
                              "variable_completeness.json", listed)
                self.assertNotIn("- watcher.log", listed)
                self.assertNotIn("- watcher.local.log", listed)
                carried = {p.name for p in digest._carried_files(folder)}
                self.assertNotIn("watcher.log", carried)
                self.assertNotIn("watcher.local.log", carried)

    def test_a_missing_watcher_log_is_named(self):
        broken = self.make_result("broken", console="x\n", exit_code=2)
        brief = digest.build_brief(broken)
        self.assertIn("## Watcher log for this run\n" + MISSING, brief)
        self.assertIn("FAILED with exit code 2", brief)

        clean = self.make_result("clean", console="readiness: ok\n")
        brief = digest.build_brief(clean)
        self.assertIn(MISSING, brief)
        self.assertNotIn(POINTER, brief)
        self.assertNotIn("## Watcher log for this run", brief)

    def test_the_local_log_is_never_quoted(self):
        # A --status-only result keeps watcher.local.log on the laptop.
        # A brief that quoted it would push it with the next commit.
        folder = self.make_result("local", console="x\n", exit_code=2)
        entries = self.write_watcher_log(folder, 10,
                                         name="watcher.local.log")
        brief = digest.build_brief(folder)
        self.assertIn(MISSING, brief)
        for entry in entries:
            self.assertNotIn(entry, brief)

    def test_an_empty_watcher_log_says_so(self):
        folder = self.make_result("empty", console="x\n", exit_code=2)
        (folder / "watcher.log").write_text("", encoding="utf-8")
        self.assertIn("watcher.log is empty.", digest.build_brief(folder))

    def test_a_backtick_line_cannot_close_the_fence(self):
        folder = self.make_result("ticks", console="x\n", exit_code=2)
        entries = [f"{_stamp(self.started)} {TICK_START}",
                   f"{_stamp(self.started + 1)} git commit: ```` odd"]
        (folder / "watcher.log").write_text(
            "".join(f"{e}\n" for e in entries), encoding="utf-8")
        brief = digest.build_brief(folder)
        self.assertEqual(2, brief.splitlines().count("`````"))
        self.assertEqual(entries, self.quoted_block(brief))


if __name__ == "__main__":
    unittest.main()
