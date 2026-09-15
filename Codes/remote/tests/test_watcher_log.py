#!/usr/bin/env python3
"""The watcher's own log: the local log, the per-result log, the
machine log that rides to the other machine, and the rules that stop
a broken push from making a commit per tick.

The tests in RealGit* use a real git remote in a scratch folder. Set
WATCHER_LOG_GIT_DIR to keep those folders for a look after the run.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import watch_and_run as watcher

REPO_GITIGNORE = Path(__file__).resolve().parents[3] / ".gitignore"
GIT = shutil.which("git")
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2} ")
MACHINE = "test-laptop"


def texts(path: Path) -> list[str]:
    """The text of each log line, after the time stamp."""
    return [line.split(" ", 1)[1] if " " in line else line
            for line in path.read_text(encoding="utf-8").splitlines()]


class FakeGit:
    """Stands in for _git_capture. Records each call."""

    DEFAULTS = {
        "pull": (0, "Already up to date.\n", ""),
        "rev-list": (0, "0\n", ""),
        "commit": (0, "[main 1234abc] a message\n 1 file changed\n", ""),
        "push": (0, "", "To origin\n   1234abc..5678def  main -> main\n"),
    }

    def __init__(self, **answers):
        self.calls: list[tuple[str, ...]] = []
        self.answers = {**self.DEFAULTS, **answers}
        self.overrides = set(answers)
        self.state = {"files": {}, "ahead": 0}

    def _relative(self, value):
        path = Path(value)
        return path.relative_to(watcher.REPO).as_posix() if path.is_absolute() else path.as_posix()

    def _paths(self, args):
        return [self._relative(value) for value in args[args.index("--") + 1:]] if "--" in args else []

    def _status(self, args):
        prefixes = self._paths(args)
        files = self.state["files"]
        present = set(files)
        for prefix in prefixes:
            path = watcher.REPO / prefix
            if path.is_dir():
                present.update(item.relative_to(watcher.REPO).as_posix()
                               for item in path.rglob("*") if item.is_file())
            elif path.is_file():
                present.add(prefix)
        records = []
        for name in sorted(present):
            if not any(name == prefix or name.startswith(prefix + "/") for prefix in prefixes):
                continue
            if Path(name).name in {"console.local.log", "watcher.local.log", "progress.local.json", ".status.json.tmp"} or "local_reports" in Path(name).parts:
                continue
            path = watcher.REPO / name
            content = path.read_bytes() if path.is_file() else None
            if content != files.get(name):
                state = " D" if content is None else (" M" if name in files else "??")
                records.append(f"{state} {name}\0")
        return "".join(records)

    def __call__(self, *args):
        self.calls.append(args)
        sub = next(a for a in args if not a.startswith("-"))
        if sub not in self.overrides:
            if sub == "status":
                return subprocess.CompletedProcess(["git", *args], 0, self._status(args), "")
            if sub == "rev-list":
                return subprocess.CompletedProcess(["git", *args], 0, f"{self.state['ahead']}\n", "")
            if sub == "ls-tree":
                names = [name for name in self._paths(args) if name in self.state["files"]]
                return subprocess.CompletedProcess(["git", *args], 0, "\n".join(names), "")
            if sub == "show":
                name = args[-1].removeprefix("HEAD:./")
                content = self.state["files"].get(name)
                return subprocess.CompletedProcess(["git", *args], 0 if content is not None else 1,
                                                   content.decode("utf-8") if content else "", "")
        answer = self.answers.get(sub, (0, "", ""))
        if callable(answer):
            answer = answer(args)
        code, out, err = answer
        if code == 0 and sub == "commit":
            for name in self._paths(args):
                path = watcher.REPO / name
                if path.is_file():
                    self.state["files"][name] = path.read_bytes()
                else:
                    self.state["files"].pop(name, None)
            self.state["ahead"] += 1
        elif code == 0 and sub == "push":
            self.state["ahead"] = 0
        return subprocess.CompletedProcess(["git", *args], code, out, err)

    def subs(self) -> list[str]:
        return [next(a for a in args if not a.startswith("-"))
                for args in self.calls]

    def commits(self) -> list[tuple[str, ...]]:
        return [args[args.index("commit"):] for args in self.calls
                if next(a for a in args if not a.startswith("-")) == "commit"]


class LogCase(unittest.TestCase):
    """A scratch runs/ folder with every watcher path pointed into it."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.git_state = {"files": {}, "ahead": 0}
        self.runs = tmp / "runs"
        self.requests = self.runs / "requests"
        self.results = self.runs / "results"
        self.requests.mkdir(parents=True)
        self.results.mkdir(parents=True)
        self.survey = tmp / "THA 2003 LFS"
        self.survey.mkdir()
        self.local_log = self.runs / "watcher.log"
        self.machine_dir = self.runs / "watcher"
        self.machine_log = self.machine_dir / f"{MACHINE}.log"
        for attr, value in (
                ("REPO", tmp),
                ("REQUESTS", self.requests), ("RESULTS", self.results),
                ("LOCK", self.runs / ".watcher.lock"),
                ("HEARTBEAT", self.runs / ".last_tick.txt"),
                ("WATCHER_LOG", self.local_log),
                ("SHIPPED_MARKER", self.runs / ".watcher.shipped"),
                ("MACHINE_LOG_DIR", self.machine_dir)):
            patcher = mock.patch.object(watcher, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(watcher, "_machine_name",
                                    return_value=MACHINE)
        patcher.start()
        self.addCleanup(patcher.stop)
        # These tests prove the ship rules one tick at a time. The limit
        # on log-only commits has its own tests, so it is off here.
        patcher = mock.patch.object(watcher, "LOG_ONLY_MIN_SECONDS", 0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_request(self, run_id="r1", **over):
        request = {"id": run_id, "command": "harmonization-readiness",
                   "survey": str(self.survey), "args": []}
        request.update(over)
        (self.requests / f"{run_id}.json").write_text(
            json.dumps(request), encoding="utf-8")
        return request

    def fake_runner(self, stdout="", returncode=0):
        """run_request with a fake child, for main() tests."""
        real = watcher.run_request

        def child(command, **kwargs):
            return mock.Mock(returncode=returncode, stdout=stdout,
                             stderr="")

        def wrapped(request, push_logs=True):
            return real(request, runner=child, push_logs=push_logs)

        return mock.patch.object(watcher, "run_request", wrapped)

    def tick(self, argv, git: FakeGit | None = None, stdout="",
             returncode=0):
        """One main() call. Returns (exit code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(self.fake_runner(stdout, returncode))
            if git is not None:
                git.state = self.git_state
                stack.enter_context(
                    mock.patch.object(watcher, "_git_capture", git))
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            code = watcher.main(argv)
        return code, out.getvalue(), err.getvalue()


class LocalLogCase(LogCase):
    def test_every_say_line_lands_in_the_local_log_and_reaches_stdout(self):
        code, out, _ = self.tick(["--no-git"])
        self.assertEqual(0, code)
        self.assertIn("nothing to run.", out,
                      "the PowerShell window still shows the line")
        lines = self.local_log.read_text(encoding="utf-8").splitlines()
        self.assertTrue(lines)
        for line in lines:
            self.assertRegex(line, STAMP)
        said = texts(self.local_log)
        self.assertEqual("=== tick start ===", said[0])
        self.assertEqual("=== tick end: nothing to run. ===", said[-1])
        self.assertIn("nothing to run.", said)

    def test_an_error_line_goes_to_stderr_and_to_the_log(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            watcher._say("the disk is full", err=True)
        self.assertEqual("", out.getvalue())
        self.assertIn("the disk is full", err.getvalue())
        self.assertEqual(["the disk is full"], texts(self.local_log))

    def test_the_log_is_append_only(self):
        self.tick(["--no-git"])
        first = self.local_log.read_text(encoding="utf-8")
        self.tick(["--no-git"])
        second = self.local_log.read_text(encoding="utf-8")
        self.assertTrue(second.startswith(first))
        self.assertEqual(2, texts(self.local_log).count("=== tick start ==="))

    def test_a_bounced_tick_logs_why_it_left(self):
        (self.runs / ".watcher.lock").write_text("held", encoding="utf-8")
        code, out, _ = self.tick(["--no-git"])
        self.assertEqual(0, code)
        self.assertIn("another tick is still running", out)
        self.assertEqual(["another tick is still running; leaving."],
                         texts(self.local_log))

    def test_an_unpatched_log_sits_beside_the_heartbeat(self):
        with mock.patch.object(watcher, "WATCHER_LOG", None), \
                mock.patch.object(watcher, "SHIPPED_MARKER", None), \
                mock.patch.object(watcher, "MACHINE_LOG_DIR", None):
            self.assertEqual(self.runs / "watcher.log",
                             watcher._local_log())
            self.assertEqual(self.runs / ".watcher.shipped",
                             watcher._shipped_marker())
            self.assertEqual(self.machine_log, watcher._machine_log())


class GitOutputCase(LogCase):
    def test_git_output_is_captured_echoed_and_logged(self):
        seen = {}

        def fake_run(argv, **kwargs):
            seen["argv"], seen["kwargs"] = argv, kwargs
            return subprocess.CompletedProcess(
                argv, 0, "Already up to date.\n", "From origin\n")

        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(watcher.subprocess, "run", fake_run), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = watcher._git("pull", "--ff-only")
        self.assertEqual(0, code)
        self.assertEqual(["git", "-c", "gc.auto=0", "pull", "--ff-only"],
                         seen["argv"])
        kwargs = seen["kwargs"]
        self.assertEqual("false", kwargs["env"]["GIT_ASK_YESNO"])
        self.assertEqual("0", kwargs["env"]["GIT_TERMINAL_PROMPT"])
        self.assertEqual(watcher.REPO, kwargs["cwd"])
        self.assertTrue(kwargs["capture_output"])
        self.assertTrue(kwargs["text"])
        self.assertEqual("utf-8", kwargs["encoding"])
        self.assertEqual("replace", kwargs["errors"])
        self.assertIn("Already up to date.", out.getvalue())
        self.assertIn("From origin", err.getvalue())
        self.assertEqual(["git pull: Already up to date.",
                          "git pull: From origin"], texts(self.local_log))

    def test_a_failing_git_logs_its_exit_code_and_returns_it(self):
        git = FakeGit(status=(128, "", "fatal: not a git repository\n"))
        with mock.patch.object(watcher, "_git_capture", git), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(128, watcher._git("status"))
        self.assertEqual(["git status: fatal: not a git repository",
                          "git status exited 128"], texts(self.local_log))

    @unittest.skipUnless(GIT, "git is not installed")
    def test_real_git_output_is_logged_both_ways(self):
        repo = Path(self._tmp.name) / "a repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        with mock.patch.object(watcher, "REPO", repo), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            good = watcher._git("rev-parse", "--is-inside-work-tree")
            bad = watcher._git("no-such-subcommand-xyz")
        self.assertEqual(0, good)
        self.assertNotEqual(0, bad)
        said = texts(self.local_log)
        self.assertIn("git rev-parse: true", said)
        self.assertFalse(any(t.startswith("git rev-parse exited")
                             for t in said))
        self.assertTrue(any(t.startswith("git no-such-subcommand-xyz: ")
                            for t in said), said)
        self.assertIn(f"git no-such-subcommand-xyz exited {bad}", said)


class RedactionCase(LogCase):
    TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0" * 2
    PAT = "github_pat_" + "11ABCDEFG0123456789_abcdefghijklmnop"

    def test_url_userinfo_is_removed(self):
        self.assertEqual(
            "fatal: unable to access 'https://***@github.com/wb/repo.git/'",
            watcher._redact("fatal: unable to access "
                            f"'https://wb510859:{self.TOKEN}@github.com/"
                            "wb/repo.git/'"))
        self.assertEqual("ssh://***@host.example/x",
                         watcher._redact("ssh://git@host.example/x"))

    def test_both_token_shapes_are_removed(self):
        for prefix in ("ghp_", "gho_", "ghu_", "ghs_", "ghr_"):
            token = prefix + "Z" * 30
            self.assertEqual("token ***", watcher._redact(f"token {token}"))
        self.assertEqual("header *** end",
                         watcher._redact(f"header {self.PAT} end"))

    def test_an_ordinary_url_and_short_words_stay(self):
        for text in ("To https://github.com/wb/gld-ai-agent.git",
                     "git@github.com:wb/gld-ai-agent.git",
                     "see https://github.com/a/b@c",
                     "ghp_short and github_pat_short",
                     "   1234abc..5678def  main -> main"):
            self.assertEqual(text, watcher._redact(text))

    def test_a_password_with_a_slash_is_removed(self):
        line = ("fatal: unable to access 'http://gldbot:AbCdEf/"
                "SeCrEtToKeN0123@127.0.0.1:9/x.git/': URL rejected")
        self.assertEqual("fatal: unable to access "
                         "'http://***@127.0.0.1:9/x.git/': URL rejected",
                         watcher._redact(line))

    def test_a_url_with_a_port_and_no_userinfo_stays(self):
        for text in ("To https://github.com:443/wb/gld-ai-agent.git",
                     "fatal: unable to access 'http://127.0.0.1:9/x.git/'"):
            self.assertEqual(text, watcher._redact(text))

    def test_no_log_holds_the_secret(self):
        git = FakeGit(pull=(1, "", f"fatal: https://u:{self.TOKEN}@github."
                                   "com/wb/x.git not found\n"))
        self.tick([], git=git)
        self.tick([], git=FakeGit())
        with contextlib.redirect_stdout(io.StringIO()):
            watcher._say(f"token {self.PAT}")
        for path in (self.local_log, self.machine_log):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(self.TOKEN, text)
            self.assertNotIn("ghp_", text)
            self.assertIn("https://***@github.com/wb/x.git", text)
        self.assertNotIn(self.PAT, self.local_log.read_text(encoding="utf-8"))


class PerResultLogCase(LogCase):
    def test_the_result_log_holds_the_header_and_its_own_lines_only(self):
        self.write_request("r1")
        self.write_request("r2")
        existed_at_add = []

        def add(args):
            existed_at_add.append(
                (self.results / "r1" / "watcher.log").exists())
            return (0, "", "")

        git = FakeGit(pull=(0, "Updating 1234abc..5678def\nFast-forward\n",
                            ""), add=add)
        code, _, _ = self.tick([], git=git, stdout="CHILD-OUTPUT-MARKER\n")
        self.assertEqual(0, code)
        self.assertTrue(existed_at_add and all(existed_at_add),
                        "the result log is written before git add")
        r1 = texts(self.results / "r1" / "watcher.log")
        r2 = texts(self.results / "r2" / "watcher.log")
        for said in (r1, r2):
            self.assertEqual("=== tick start ===", said[0])
            self.assertIn("git pull: Fast-forward", said)
            self.assertFalse(any(t.startswith(("git commit", "git push",
                                               "git add")) for t in said))
            self.assertNotIn("CHILD-OUTPUT-MARKER", "\n".join(said))
        self.assertIn("running r1 ...", r1)
        self.assertIn("  exit 0", r1)
        self.assertNotIn("running r2 ...", r1)
        self.assertIn("running r2 ...", r2)
        self.assertNotIn("running r1 ...", r2)
        self.assertIn("CHILD-OUTPUT-MARKER",
                      (self.results / "r1" / "console.log").read_text(
                          encoding="utf-8"),
                      "the child output stays in console.log")

    def test_status_only_writes_watcher_local_log_and_no_watcher_log(self):
        self.write_request("r1")
        code, _, _ = self.tick(["--no-git", "--status-only"])
        self.assertEqual(0, code)
        local = self.results / "r1" / "watcher.local.log"
        self.assertTrue(local.exists())
        self.assertIn("running r1 ...", texts(local))
        self.assertFalse((self.results / "r1" / "watcher.log").exists())

    def test_a_brief_failure_line_lands_in_the_result_log(self):
        self.write_request("r1")
        with mock.patch.dict(sys.modules, {"digest": None}):
            code, _, err = self.tick(["--no-git"])
        self.assertEqual(0, code)
        self.assertIn("could not write brief.md", err)
        said = texts(self.results / "r1" / "watcher.log")
        self.assertTrue(any(t.startswith("could not write brief.md")
                            for t in said), said)


class ShippingCase(LogCase):
    def test_a_quiet_tick_ships_nothing(self):
        git = FakeGit()
        for _ in range(3):
            self.assertEqual(0, self.tick([], git=git)[0])
        self.assertEqual([], git.commits())
        self.assertNotIn("push", git.subs())
        self.assertFalse(self.machine_dir.exists())

    def test_a_failed_pull_ships_its_lines_on_the_next_pushing_tick(self):
        broken = FakeGit(pull=(1, "", "fatal: unable to access origin\n"))
        self.assertEqual(1, self.tick([], git=broken)[0])
        # The stale-rebase check runs before the pull, and the ahead
        # check runs after a failed pull. A branch that is not ahead
        # does not rebase, so the tick exits as before.
        self.assertLess(broken.subs().index("rev-parse"), broken.subs().index("pull"))
        self.assertLess(broken.subs().index("pull"), broken.subs().index("rev-list"))
        for sub in ("add", "commit", "push"):
            self.assertNotIn(sub, broken.subs())
        self.assertFalse(self.machine_log.exists())

        git = FakeGit()
        self.assertEqual(0, self.tick([], git=git)[0])
        self.assertEqual(
            [("commit", "-m", f"Watcher log: {MACHINE}", "--",
              str(self.machine_log))], git.commits())
        self.assertIn(("add", "--", str(self.machine_log)), git.calls)
        self.assertEqual("push", git.subs()[-1])
        shipped = texts(self.machine_log)
        self.assertIn("git pull failed; not running anything on a stale "
                      "tree.", shipped)
        self.assertIn("git pull exited 1", shipped)
        self.assertIn("=== tick end: git pull failed; did not run. ===",
                      shipped)
        self.assertEqual(1, shipped.count("=== tick start ==="),
                         "the quiet tick that shipped is not copied")

        later = FakeGit()
        self.tick([], git=later)
        self.assertEqual([], later.commits(),
                         "the log commit's own output makes no new commit")

    def test_a_results_tick_carries_the_machine_log_in_its_commit(self):
        self.write_request("r1")
        git = FakeGit()
        self.assertEqual(0, self.tick([], git=git)[0])
        commits = git.commits()
        self.assertEqual(1, len(commits))
        self.assertEqual("Run results: r1", commits[0][commits[0].index("-m") + 1])
        self.assertIn("--only", commits[0])
        add_machine = next(index for index, args in enumerate(git.calls)
                           if "add" in args and f"runs/watcher/{MACHINE}.log" in args)
        commit_index = next(index for index, args in enumerate(git.calls) if "commit" in args)
        self.assertLess(add_machine, commit_index)
        self.assertIn("runs/results/r1/status.json", git.calls[add_machine])
        shipped = texts(self.machine_log)
        self.assertIn("running r1 ...", shipped)
        self.assertIn("  exit 0", shipped)

        later = FakeGit()
        self.tick([], git=later)
        self.assertEqual([], later.commits(),
                         "the tail of a results tick is quiet")

    def test_an_ahead_branch_retries_the_push_and_makes_no_commit(self):
        self.tick([], git=FakeGit(pull=(1, "", "fatal: offline\n")))
        stuck = FakeGit(**{"rev-list": (0, "1\n", ""),
                           "push": (1, "", "rejected\n")})
        for _ in range(3):
            self.assertEqual(1, self.tick([], git=stuck)[0])
        self.assertEqual([], stuck.commits())
        self.assertIn("push", stuck.subs())
        self.assertFalse(self.machine_log.exists(),
                         "the lines wait in the local log")

    def test_no_upstream_makes_no_commit(self):
        self.tick([], git=FakeGit(pull=(1, "", "fatal: offline\n")))
        git = FakeGit(**{"rev-list": (128, "", "fatal: no upstream\n")})
        self.assertEqual(1, self.tick([], git=git)[0])
        self.assertEqual([], git.commits())
        self.assertNotIn("push", git.subs())

    def test_a_failed_commit_takes_the_lines_back_out(self):
        self.tick([], git=FakeGit(pull=(1, "", "fatal: offline\n")))
        refused = FakeGit(commit=(1, "", "error: index.lock exists\n"))
        self.tick([], git=refused)
        self.assertFalse(self.machine_log.exists())
        git = FakeGit()
        self.tick([], git=git)
        shipped = texts(self.machine_log)
        self.assertEqual(1, shipped.count("git pull exited 1"),
                         "the lines ship once, not once per try")

    def test_no_git_commits_nothing(self):
        self.tick([], git=FakeGit(pull=(1, "", "fatal: offline\n")))
        git = FakeGit()
        self.write_request("r1")
        self.assertEqual(0, self.tick(["--no-git"], git=git)[0])
        self.assertEqual([], git.calls)
        self.assertFalse(self.machine_log.exists())

    def test_the_machine_log_keeps_the_newest_2000_lines(self):
        self.assertEqual(2000, watcher.MAX_MACHINE_LOG_LINES)
        path = self.machine_log
        path.parent.mkdir(parents=True)
        path.write_text("".join(f"old {i}\n" for i in range(1995)),
                        encoding="utf-8")
        watcher._append_machine_log(path, [f"new {i}" for i in range(10)])
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(2000, len(lines))
        self.assertEqual("old 5", lines[0])
        self.assertEqual("new 9", lines[-1])

    def test_a_log_under_the_cap_keeps_every_line(self):
        path = self.machine_log
        path.parent.mkdir(parents=True)
        path.write_text("".join(f"old {i}\n" for i in range(1990)),
                        encoding="utf-8")
        watcher._append_machine_log(path, [f"new {i}" for i in range(10)])
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(2000, len(lines))
        self.assertEqual("old 0", lines[0])


class MachineNameCase(unittest.TestCase):
    def test_the_machine_name_keeps_only_safe_characters(self):
        with mock.patch.object(watcher.platform, "node",
                               return_value="WB 510859/Laptop:1.corp_x-y"):
            self.assertEqual("WB510859Laptop1.corp_x-y",
                             watcher._machine_name())
        with mock.patch.object(watcher.platform, "node", return_value="///"):
            self.assertEqual("unknown-machine", watcher._machine_name())


class QuietRuleCase(unittest.TestCase):
    def test_a_file_git_could_not_remove_is_not_quiet(self):
        for text in (
                "git pull: warning: unable to unlink 'runs/lockdir/x.txt': "
                "Permission denied",
                "git pull: warning: unable to rmdir 'runs/old': "
                "Directory not empty",
                "git pull: error: unable to unlink old 'runs/x.txt': "
                "Invalid argument",
                "git pull: warning: failed to remove runs/x.txt"):
            self.assertFalse(watcher._quiet(text), text)

    def test_ordinary_and_repeating_git_lines_stay_quiet(self):
        for text in (
                "git pull: Already up to date.",
                "git pull:  delete mode 100644 runs/lockdir/x.txt",
                "git push:    1234abc..5678def  main -> main",
                "git pull: warning: redirecting to "
                "https://github.com/wb/gld-ai-agent.git/",
                "git pull: warning: auto-detection of host provider took "
                "too long (>2000ms)"):
            self.assertTrue(watcher._quiet(text), text)
        self.assertFalse(watcher._quiet("git pull exited 1"))


class StatusOnlyReportsCase(LogCase):
    def test_status_only_sends_the_out_folder_to_local_reports(self):
        def child(command, **kwargs):
            return mock.Mock(returncode=0, stdout="", stderr="")

        for command, subdir in (("dataset-relationships", "relationships"),
                                ("survey-board", "board")):
            with self.subTest(command=command):
                local_id, pushed_id = f"{command}-local", f"{command}-pushed"
                status = watcher.run_request(
                    self.write_request(local_id, command=command),
                    runner=child, push_logs=False)
                out = status["command"][status["command"].index("--out") + 1]
                self.assertEqual(str(self.results / local_id
                                     / watcher.LOCAL_REPORTS / subdir), out)
                self.assertIn("reports stay at", status["note"])
                status = watcher.run_request(
                    self.write_request(pushed_id, command=command),
                    runner=child)
                out = status["command"][status["command"].index("--out") + 1]
                self.assertEqual(str(self.results / pushed_id / subdir), out,
                                 "a normal run still sends its reports")


class BadRequestCase(LogCase):
    def test_a_request_the_watcher_cannot_read_gets_an_error_status(self):
        self.write_request("r1-bad", billable_ok=True)
        self.write_request("r2-good")
        code, _, err = self.tick(["--no-git"])
        self.assertEqual(1, code, "the bad request fails the tick")
        bad = json.loads((self.results / "r1-bad" / "status.json").read_text(
            encoding="utf-8"))
        self.assertIsNone(bad["exit_code"])
        self.assertIn("could not process this request: TypeError",
                      bad["error"])
        good = json.loads((self.results / "r2-good" / "status.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual(0, good["exit_code"], "the queue goes on")
        said = texts(self.results / "r1-bad" / "watcher.log")
        self.assertIn("Traceback (most recent call last):", said)
        self.assertIn("Traceback (most recent call last):", err)
        code, out, _ = self.tick(["--no-git"])
        self.assertEqual(0, code)
        self.assertIn("nothing to run.", out,
                      "the bad request does not run again")


class BestEffortCase(LogCase):
    def test_a_local_log_write_failure_keeps_the_exit_code(self):
        self.local_log.mkdir()  # a folder where the log file should be
        code, out, err = self.tick(["--no-git"])
        self.assertEqual(0, code)
        self.assertIn("nothing to run.", out)
        self.assertEqual(1, err.count("could not write the watcher log"),
                         "one sentence per tick")
        self.assertIn("nothing to run.",
                      (self.runs / ".last_tick.txt").read_text(
                          encoding="utf-8"))
        self.write_request("r1")
        code, _, _ = self.tick(["--no-git"], returncode=2)
        self.assertEqual(1, code, "a failed child still fails the tick")

    def test_a_broken_local_log_with_git_reports_delivery_failure(self):
        self.local_log.mkdir()
        git = FakeGit()
        self.assertEqual(1, self.tick([], git=git)[0])
        self.assertEqual([], git.commits())

    def test_a_result_log_failure_keeps_the_exit_code(self):
        self.write_request("r1")
        (self.results / "r1" / "watcher.log").mkdir(parents=True)
        code, _, err = self.tick(["--no-git"])
        self.assertEqual(0, code)
        self.assertIn("could not write watcher.log for r1", err)
        self.assertTrue((self.results / "r1" / "status.json").exists())

    def test_results_can_ship_but_a_later_log_only_failure_is_nonzero(self):
        self.write_request("r1")
        git = FakeGit()
        with mock.patch.object(watcher, "_unshipped",
                               side_effect=RuntimeError("scan broke")):
            code, _, err = self.tick([], git=git)
            self.assertEqual(0, code)
            self.assertEqual(1, len(git.commits()),
                             "the results still commit")
            self.assertIn("scan broke", err)
            quiet_git = FakeGit()
            code, _, err = self.tick([], git=quiet_git)
            self.assertEqual(1, code)
            self.assertIn("could not ship the watcher log", err)


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    if done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed in {cwd}:\n"
                             f"{done.stdout}{done.stderr}")
    return done.stdout


def identify(clone: Path) -> None:
    git(clone, "config", "user.name", "Watcher Test")
    git(clone, "config", "user.email", "watcher-test@example.invalid")
    git(clone, "config", "commit.gpgsign", "false")


@unittest.skipUnless(GIT, "git is not installed")
class StatusOnlyLeakCase(unittest.TestCase):
    """git add of the results folder must not stage a local log."""

    def staged_with(self, ignore_text: str,
                    ids: tuple[str, ...] = ("r1",)) -> list[str]:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)
        git(repo, "init", "-q")
        (repo / ".gitignore").write_text(ignore_text, encoding="utf-8")
        for run_id in ids:
            result = repo / "runs" / "results" / run_id
            result.mkdir(parents=True)
            for name in ("status.json", "console.log", "watcher.log",
                         "console.local.log", "watcher.local.log"):
                (result / name).write_text("x\n", encoding="utf-8")
            for folder in (result / "relationships",
                           result / watcher.LOCAL_REPORTS / "relationships"):
                folder.mkdir(parents=True)
                (folder / "dataset_relationships.md").write_text(
                    "x\n", encoding="utf-8")
        git(repo, "add", str(repo / "runs" / "results"))
        return git(repo, "diff", "--cached", "--name-only").split()

    def test_a_nested_request_id_does_not_stage_the_local_files(self):
        staged = self.staged_with(REPO_GITIGNORE.read_text(encoding="utf-8"),
                                  ids=("r1", "THA/r1"))
        for run_id in ("r1", "THA/r1"):
            for name in ("status.json", "console.log", "watcher.log",
                         "relationships/dataset_relationships.md"):
                self.assertIn(f"runs/results/{run_id}/{name}", staged)
            for name in ("console.local.log", "watcher.local.log"):
                self.assertNotIn(f"runs/results/{run_id}/{name}", staged)
            self.assertEqual([], [path for path in staged if path.startswith(
                f"runs/results/{run_id}/{watcher.LOCAL_REPORTS}/")])

    def test_one_level_patterns_miss_a_nested_request_id(self):
        text = REPO_GITIGNORE.read_text(encoding="utf-8").replace(
            "runs/results/**/", "runs/results/*/")
        staged = self.staged_with(text, ids=("THA/r1",))
        self.assertIn("runs/results/THA/r1/console.local.log", staged,
                      "the nested check has teeth")

    def test_without_the_local_reports_line_the_reports_are_staged(self):
        lines = REPO_GITIGNORE.read_text(encoding="utf-8").splitlines()
        stripped = "\n".join(line for line in lines
                             if watcher.LOCAL_REPORTS not in line) + "\n"
        staged = self.staged_with(stripped)
        self.assertIn(f"runs/results/r1/{watcher.LOCAL_REPORTS}/"
                      "relationships/dataset_relationships.md", staged,
                      "the reports check has teeth")

    def test_git_add_of_the_results_folder_skips_the_local_logs(self):
        staged = self.staged_with(REPO_GITIGNORE.read_text(encoding="utf-8"))
        for name in ("status.json", "console.log", "watcher.log"):
            self.assertIn(f"runs/results/r1/{name}", staged)
        for name in ("console.local.log", "watcher.local.log"):
            self.assertNotIn(f"runs/results/r1/{name}", staged)

    def test_without_the_ignore_lines_the_local_logs_are_staged(self):
        lines = REPO_GITIGNORE.read_text(encoding="utf-8").splitlines()
        stripped = "\n".join(line for line in lines
                             if "local.log" not in line) + "\n"
        staged = self.staged_with(stripped)
        for name in ("console.local.log", "watcher.local.log"):
            self.assertIn(f"runs/results/r1/{name}", staged,
                          "the check has teeth")

    def test_the_local_log_and_marker_are_ignored_but_the_machine_log_is_not(
            self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)
        git(repo, "init", "-q")
        shutil.copy(REPO_GITIGNORE, repo / ".gitignore")
        (repo / "runs" / "watcher").mkdir(parents=True)
        for rel in ("runs/watcher.log", "runs/.watcher.shipped",
                    "runs/.watcher.shipped.tmp",
                    f"runs/watcher/{MACHINE}.log"):
            (repo / rel).write_text("x\n", encoding="utf-8")
        git(repo, "add", "runs")
        staged = git(repo, "diff", "--cached", "--name-only").split()
        self.assertEqual([f"runs/watcher/{MACHINE}.log"], staged)


@unittest.skipUnless(GIT, "git is not installed")
class RealGitShippingCase(unittest.TestCase):
    """The shipping rules against a real bare remote."""

    def setUp(self):
        keep = os.environ.get("WATCHER_LOG_GIT_DIR")
        if keep:
            base = Path(keep) / self._testMethodName
            if base.exists():
                shutil.rmtree(base)
            base.mkdir(parents=True)
        else:
            tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
            self.addCleanup(tmp.cleanup)
            base = Path(tmp.name)
        self.base = base
        self.bare = base / "remote.git"
        self.mac = base / "mac"
        self.laptop = base / "laptop"
        self.survey = base / "THA 2003 LFS"
        self.survey.mkdir()
        git(base, "init", "-q", "--bare", str(self.bare))
        git(self.bare, "symbolic-ref", "HEAD", "refs/heads/main")
        git(base, "clone", "-q", str(self.bare), str(self.mac))
        identify(self.mac)
        git(self.mac, "symbolic-ref", "HEAD", "refs/heads/main")
        shutil.copy(REPO_GITIGNORE, self.mac / ".gitignore")
        for folder in ("requests", "results"):
            (self.mac / "runs" / folder).mkdir(parents=True)
            (self.mac / "runs" / folder / ".gitkeep").write_text(
                "", encoding="utf-8")
        git(self.mac, "add", "-A")
        git(self.mac, "commit", "-q", "-m", "Seed the mailbox")
        git(self.mac, "push", "-q", "-u", "origin", "main")
        git(base, "clone", "-q", str(self.bare), str(self.laptop))
        identify(self.laptop)
        runs = self.laptop / "runs"
        for attr, value in (
                ("REPO", self.laptop),
                ("REQUESTS", runs / "requests"),
                ("RESULTS", runs / "results"),
                ("LOCK", runs / ".watcher.lock"),
                ("HEARTBEAT", runs / ".last_tick.txt"),
                ("WATCHER_LOG", runs / "watcher.log"),
                ("SHIPPED_MARKER", runs / ".watcher.shipped"),
                ("MACHINE_LOG_DIR", runs / "watcher")):
            patcher = mock.patch.object(watcher, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(watcher, "_machine_name",
                                    return_value=MACHINE)
        patcher.start()
        self.addCleanup(patcher.stop)
        # These tests prove the ship rules one tick at a time. The limit
        # on log-only commits has its own tests, so it is off here.
        patcher = mock.patch.object(watcher, "LOG_ONLY_MIN_SECONDS", 0)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.log_path = f"runs/watcher/{MACHINE}.log"

    def mac_request(self, run_id: str, **extra) -> None:
        git(self.mac, "pull", "-q", "--ff-only")
        request = {"id": run_id, "command": "harmonization-readiness",
                   "survey": str(self.survey), "args": []}
        request.update(extra)
        (self.mac / "runs" / "requests" / f"{run_id}.json").write_text(
            json.dumps(request), encoding="utf-8")
        git(self.mac, "add", "-A")
        git(self.mac, "commit", "-q", "-m", f"Request {run_id}")
        git(self.mac, "push", "-q")

    def tick(self, *argv: str, child=None, run=None) -> int:
        """One main() call. child replaces the pipeline command, and
        run replaces run_request itself."""
        real = watcher.run_request

        def hello(command, **kwargs):
            return mock.Mock(returncode=0, stdout="child says hello\n",
                             stderr="")

        def wrapped(request, push_logs=True):
            return real(request, runner=child or hello,
                        push_logs=push_logs)

        with mock.patch.object(watcher, "run_request", run or wrapped), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            return watcher.main(list(argv))

    def count(self, repo: Path, ref: str = "HEAD") -> int:
        return int(git(repo, "rev-list", "--count", ref).strip())

    def remote_file(self, rel: str) -> str:
        return git(self.bare, "show", f"main:{rel}")

    def break_pull(self) -> None:
        git(self.laptop, "remote", "set-url", "origin",
            str(self.base / "missing.git"))
        self.assertEqual(1, self.tick())
        git(self.laptop, "remote", "set-url", "origin", str(self.bare))

    def test_an_ahead_branch_recovers_after_the_mac_pushes(self):
        self.mac_request("r1")
        hook = self.bare / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8",
                        newline="\n")
        hook.chmod(0o755)
        self.assertEqual(1, self.tick())
        self.assertEqual("1", git(self.laptop, "rev-list", "--count",
                                  "@{u}..HEAD").strip(),
                         "the results commit did not push")
        hook.unlink()

        # The Mac pushes, so a fast-forward pull on the laptop fails.
        self.mac_request("r2")
        self.assertEqual(0, self.tick())
        files = git(self.bare, "ls-tree", "-r", "--name-only",
                    "main").split()
        self.assertIn("runs/results/r1/status.json", files)
        self.assertIn("runs/results/r2/status.json", files)
        self.assertEqual("0", git(self.laptop, "rev-list", "--count",
                                  "@{u}..HEAD").strip())

    def test_failed_result_commit_recovers_on_next_tick_without_rerunning_prep(self):
        self.mac_request("r1", command="harmonization-prep",
                         args=["--labels-live"], billable_ok=["labels"])
        hook = self.laptop / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        child = mock.Mock(return_value=mock.Mock(returncode=0,
                                                stdout="finished prep output\n", stderr=""))
        self.assertEqual(1, self.tick(child=child))
        result = self.laptop / "runs/results/r1"
        self.assertEqual("finished prep output\n", (result / "console.log").read_text())
        self.assertEqual([], watcher.pending_requests())
        self.assertNotIn("runs/results/r1/status.json",
                         git(self.bare, "ls-tree", "-r", "--name-only", "main").split())

        hook.unlink()
        self.assertEqual(0, self.tick(child=child))
        self.assertEqual(1, child.call_count, "recovery must deliver saved work without another billable run")
        self.assertEqual("finished prep output\n", self.remote_file("runs/results/r1/console.log"))
        self.assertEqual("", git(self.laptop, "diff", "--cached", "--name-only").strip())

    def test_a_rebase_that_conflicts_is_aborted_and_the_tick_fails(self):
        (self.laptop / "shared.txt").write_text("laptop\n", encoding="utf-8")
        git(self.laptop, "add", "shared.txt")
        git(self.laptop, "commit", "-q", "-m", "laptop edit")
        git(self.mac, "pull", "-q", "--ff-only")
        (self.mac / "shared.txt").write_text("mac\n", encoding="utf-8")
        git(self.mac, "add", "shared.txt")
        git(self.mac, "commit", "-q", "-m", "mac edit")
        git(self.mac, "push", "-q")

        self.assertEqual(1, self.tick())
        rebase_dir = git(self.laptop, "rev-parse", "--git-path",
                         "rebase-merge").strip()
        self.assertFalse((self.laptop / rebase_dir).exists(),
                         "no rebase may stay open")
        self.assertEqual("laptop edit", git(self.laptop, "log", "-1",
                                            "--format=%s").strip())
        self.assertEqual("laptop\n", (self.laptop / "shared.txt").read_text(
            encoding="utf-8"))

    def test_results_and_log_only_ticks_and_quiet_ticks(self):
        # (i) The results and the machine log ride in one commit.
        self.mac_request("r1")
        before = self.count(self.bare, "main")
        self.assertEqual(0, self.tick())
        self.assertEqual(before + 1, self.count(self.bare, "main"))
        self.assertEqual("Run results: r1",
                         git(self.bare, "log", "-1", "--format=%s",
                             "main").strip())
        files = git(self.bare, "show", "--name-only", "--format=",
                    "main").split()
        self.assertIn("runs/results/r1/status.json", files)
        self.assertIn("runs/results/r1/watcher.log", files)
        self.assertIn(self.log_path, files)
        shipped = self.remote_file(self.log_path)
        self.assertIn("running r1 ...", shipped)
        self.assertNotIn("child says hello", shipped)

        # The tail of the results tick is quiet: no commit.
        count = self.count(self.bare, "main")
        self.assertEqual(0, self.tick())
        self.assertEqual(count, self.count(self.bare, "main"))

        # A failed pull commits nothing.
        self.break_pull()
        self.assertEqual(count, self.count(self.bare, "main"))

        # (ii) The next tick commits only the machine log, and pushes.
        self.assertEqual(0, self.tick())
        self.assertEqual(count + 1, self.count(self.bare, "main"))
        self.assertEqual(f"Watcher log: {MACHINE}",
                         git(self.bare, "log", "-1", "--format=%s",
                             "main").strip())
        self.assertEqual([self.log_path],
                         git(self.bare, "show", "--name-only", "--format=",
                             "main").split())
        shipped = self.remote_file(self.log_path)
        self.assertIn("git pull failed; not running anything on a stale "
                      "tree.", shipped)
        self.assertEqual(
            "0", git(self.laptop, "rev-list", "--count",
                     "@{u}..HEAD").strip())

        # A quiet tick after the log commit makes no commit.
        self.assertEqual(0, self.tick())
        self.assertEqual(count + 1, self.count(self.bare, "main"))

    def test_a_broken_push_makes_at_most_one_commit_then_recovers(self):
        self.break_pull()  # something worth shipping
        hook = self.bare / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho 'the test hook refuses the push' "
                        ">&2\nexit 1\n", encoding="utf-8", newline="\n")
        hook.chmod(0o755)
        laptop_before = self.count(self.laptop)
        bare_before = self.count(self.bare, "main")

        # (iii) Three ticks against a remote that rejects every push.
        for _ in range(3):
            self.assertEqual(1, self.tick())
        self.assertLessEqual(self.count(self.laptop) - laptop_before, 1)
        self.assertEqual(bare_before, self.count(self.bare, "main"))
        self.assertEqual("", git(self.laptop, "status", "--porcelain",
                                 "--", "runs/watcher").strip(),
                         "no line waits in the working machine log")

        # (iv) The remote accepts again: the next tick pushes.
        hook.unlink()
        self.assertEqual(0, self.tick())
        self.assertEqual(
            "0", git(self.laptop, "rev-list", "--count",
                     "@{u}..HEAD").strip())
        shipped = self.remote_file(self.log_path)
        self.assertIn("git pull failed; not running anything on a stale "
                      "tree.", shipped)
        self.assertIn("git push exited 1", shipped,
                      "the lines of the failed pushes arrive too")
        self.assertIn("git push: remote: the test hook refuses the push",
                      shipped)

    def test_a_status_only_tick_pushes_no_local_log(self):
        self.mac_request("r1")
        self.assertEqual(0, self.tick("--status-only"))
        files = git(self.bare, "show", "--name-only", "--format=",
                    "main").split()
        self.assertIn("runs/results/r1/status.json", files)
        self.assertNotIn("runs/results/r1/console.local.log", files)
        self.assertNotIn("runs/results/r1/watcher.local.log", files)
        local = self.laptop / "runs" / "results" / "r1"
        self.assertTrue((local / "console.local.log").exists())
        self.assertTrue((local / "watcher.local.log").exists())

    PULL_FAILED = "git pull failed; not running anything on a stale tree."

    def shipped_count(self, text: str) -> int:
        return self.remote_file(self.log_path).count(text)

    @staticmethod
    def next_second() -> None:
        """Wait for the next whole second.

        The scan for a lost marker looks for the lines that the machine
        log already holds. Two ticks in one second can write the same
        stamped lines, and then the scan can take the wrong copy. A
        real watcher ticks minutes apart, so the test also keeps each
        failed tick in its own second.
        """
        time.sleep(1.01 - time.time() % 1)

    def test_a_status_only_tick_keeps_the_out_reports_local(self):
        def writer(command, **kwargs):
            if "--out" in command:
                out = Path(command[command.index("--out") + 1])
                out.mkdir(parents=True, exist_ok=True)
                (out / "dataset_relationships.md").write_text(
                    "| a.dta | 10 rows |\n", encoding="utf-8")
            return mock.Mock(returncode=0, stdout="child says hello\n",
                             stderr="")

        self.mac_request("r1", command="dataset-relationships")
        self.assertEqual(0, self.tick("--status-only", child=writer))
        files = git(self.bare, "ls-tree", "-r", "--name-only",
                    "main").split()
        self.assertIn("runs/results/r1/status.json", files)
        self.assertEqual([], [f for f in files
                              if f.endswith("dataset_relationships.md")])
        self.assertTrue((self.laptop / "runs" / "results" / "r1"
                         / watcher.LOCAL_REPORTS / "relationships"
                         / "dataset_relationships.md").exists())

        # A normal tick still pushes the reports.
        self.mac_request("r2", command="dataset-relationships")
        self.assertEqual(0, self.tick(child=writer))
        files = git(self.bare, "ls-tree", "-r", "--name-only",
                    "main").split()
        self.assertIn("runs/results/r2/relationships/"
                      "dataset_relationships.md", files)

    def test_a_marker_that_cannot_be_replaced_makes_no_commit(self):
        self.break_pull()
        self.assertEqual(0, self.tick())
        self.assertEqual(1, self.shipped_count(self.PULL_FAILED))
        self.break_pull()
        real_replace = os.replace

        def replace(src, dst, *args, **kwargs):
            if Path(dst).name == ".watcher.shipped":
                raise PermissionError(13, "Access is denied", str(dst))
            return real_replace(src, dst, *args, **kwargs)

        bare_before = self.count(self.bare, "main")
        laptop_before = self.count(self.laptop)
        with mock.patch.object(watcher.os, "replace", replace):
            for _ in range(3):
                self.assertEqual(1, self.tick())
        self.assertEqual(bare_before, self.count(self.bare, "main"))
        self.assertEqual(laptop_before, self.count(self.laptop),
                         "no commit while the marker is stuck")
        self.assertEqual("", git(self.laptop, "status", "--porcelain",
                                 "--", "runs/watcher").strip())

        # The marker works again: the waiting lines ship one time.
        self.assertEqual(0, self.tick())
        self.assertEqual(bare_before + 1, self.count(self.bare, "main"))
        self.assertEqual(2, self.shipped_count(self.PULL_FAILED))

    def test_a_bad_request_gets_an_error_result_and_the_queue_goes_on(self):
        self.mac_request("r1-bad", billable_ok=True)
        self.mac_request("r2-good")
        before = self.count(self.bare, "main")
        self.assertEqual(1, self.tick())
        self.assertEqual(before + 2, self.count(self.bare, "main"))
        bad = json.loads(self.remote_file("runs/results/r1-bad/status.json"))
        self.assertIn("could not process this request: TypeError",
                      bad["error"])
        good = json.loads(self.remote_file(
            "runs/results/r2-good/status.json"))
        self.assertEqual(0, good["exit_code"])
        self.assertEqual(1, self.shipped_count(
            "Traceback (most recent call last):"))

        # The bad request does not crash later ticks.
        self.assertEqual(0, self.tick())
        self.assertEqual(before + 2, self.count(self.bare, "main"))

    def test_a_crashed_tick_ships_its_traceback_in_the_same_tick(self):
        self.mac_request("r1")
        before = self.count(self.bare, "main")
        with self.assertRaises(OSError):
            self.tick(run=mock.Mock(side_effect=OSError("boom")))
        self.assertEqual(before + 1, self.count(self.bare, "main"))
        self.assertEqual(f"Watcher log: {MACHINE}",
                         git(self.bare, "log", "-1", "--format=%s",
                             "main").strip())
        self.assertEqual(1, self.shipped_count(
            "=== tick end: tick crashed: OSError: boom ==="))
        self.assertEqual(1, self.shipped_count(
            "Traceback (most recent call last):"))

        # The next tick runs the request. The tick after it is quiet.
        self.assertEqual(0, self.tick())
        self.assertEqual(before + 2, self.count(self.bare, "main"))
        self.assertEqual(0, self.tick())
        self.assertEqual(before + 2, self.count(self.bare, "main"))

    def test_lines_left_by_a_killed_tick_ship_once(self):
        working = self.laptop / self.log_path
        for shipped_before in (0, 1):
            with self.subTest(shipped_before=shipped_before):
                self.break_pull()
                # A tick that dies after it adds the lines and before its
                # commit leaves them in the working file.
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertIsNotNone(watcher._stage_machine_log())
                self.assertEqual(shipped_before + 1, working.read_text(
                    encoding="utf-8").count(self.PULL_FAILED))
                self.assertEqual(0, self.tick())
                self.assertEqual(shipped_before + 1,
                                 self.shipped_count(self.PULL_FAILED))

    def test_a_lost_marker_or_a_shortened_log_ships_no_line_twice(self):
        marker = self.laptop / "runs" / ".watcher.shipped"
        local = self.laptop / "runs" / "watcher.log"
        for _ in range(2):
            self.next_second()
            self.break_pull()
            self.assertEqual(0, self.tick())
        self.assertEqual(2, self.shipped_count(self.PULL_FAILED))

        marker.unlink()
        self.next_second()
        self.break_pull()
        self.assertEqual(0, self.tick())
        self.assertEqual(3, self.shipped_count(self.PULL_FAILED))

        # Keep only the last 12 lines, as "Get-Content -Tail 12" does.
        tail = local.read_text(encoding="utf-8").splitlines()[-12:]
        with local.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write("".join(line + "\n" for line in tail))
        self.assertGreater(int(marker.read_text(encoding="utf-8")),
                           local.stat().st_size)
        self.next_second()
        self.break_pull()
        self.assertEqual(0, self.tick())
        self.assertEqual(4, self.shipped_count(self.PULL_FAILED))

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid")
                                         and os.geteuid() == 0),
                     "needs a folder that this user cannot change")
    def test_a_file_git_could_not_remove_ships_its_warning(self):
        folder = self.mac / "runs" / "lockdir"
        folder.mkdir(parents=True)
        (folder / "x.txt").write_text("x\n", encoding="utf-8")
        git(self.mac, "add", "runs/lockdir")
        git(self.mac, "commit", "-q", "-m", "Add a file")
        git(self.mac, "push", "-q")
        before = self.count(self.bare, "main")
        self.assertEqual(0, self.tick())
        self.assertEqual(before, self.count(self.bare, "main"),
                         "a clean pull is quiet")

        held = self.laptop / "runs" / "lockdir"
        held.chmod(0o555)  # stands in for a file that a scanner holds
        self.addCleanup(held.chmod, 0o755)
        git(self.mac, "rm", "-q", "runs/lockdir/x.txt")
        git(self.mac, "commit", "-q", "-m", "Remove the file")
        git(self.mac, "push", "-q")
        before = self.count(self.bare, "main")
        self.assertEqual(0, self.tick())
        self.assertEqual(before + 1, self.count(self.bare, "main"))
        self.assertEqual(1, self.shipped_count("unable to unlink"))

        held.chmod(0o755)
        self.assertEqual(0, self.tick())
        self.assertEqual(before + 1, self.count(self.bare, "main"),
                         "the tick after the warning is quiet")


class LogCommitLimitCase(LogCase):
    """At most one log-only commit in LOG_ONLY_MIN_SECONDS."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(watcher, "LOG_ONLY_MIN_SECONDS", 900)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.stamp = self.runs / ".watcher.last_log_commit"

    def test_a_second_log_commit_waits_for_the_limit(self):
        self.tick([], git=FakeGit(pull=(1, "", "fatal: boom one\n")))
        first = FakeGit()
        self.tick([], git=first)
        self.assertEqual(1, len(first.commits()), "the first ship commits")
        self.assertTrue(self.stamp.is_file())

        self.tick([], git=FakeGit(pull=(1, "", "fatal: boom two\n")))
        second = FakeGit()
        self.tick([], git=second)
        self.assertEqual([], second.commits(),
                         "inside the limit the tick makes no commit")
        self.assertIn("fatal: boom two",
                      self.local_log.read_text(encoding="utf-8"))

        self.stamp.write_text(f"{time.time() - 901:.0f}\n",
                              encoding="utf-8")
        third = FakeGit()
        self.tick([], git=third)
        self.assertEqual(1, len(third.commits()),
                         "after the limit the waiting lines ship")
        self.assertIn("fatal: boom two",
                      self.machine_log.read_text(encoding="utf-8"))

    def test_an_ahead_branch_still_retries_the_push_inside_the_limit(self):
        self.stamp.write_text(f"{time.time():.0f}\n", encoding="utf-8")
        self.tick([], git=FakeGit(pull=(1, "", "fatal: boom\n")))
        git = FakeGit(**{"rev-list": (0, "1\n", "")})
        self.tick([], git=git)
        self.assertIn("push", git.subs())
        self.assertEqual([], git.commits())

    def test_a_results_commit_ignores_the_limit(self):
        self.stamp.write_text(f"{time.time():.0f}\n", encoding="utf-8")
        self.write_request("r1")
        git = FakeGit()
        self.tick([], git=git)
        self.assertEqual(1, len(git.commits()))

    def test_a_record_in_the_future_does_not_stop_the_log(self):
        self.stamp.write_text(f"{time.time() + 7200:.0f}\n",
                              encoding="utf-8")
        self.assertTrue(watcher._log_commit_due())

    def test_a_record_a_little_ahead_still_blocks(self):
        # A stamp written a fraction of a second ago can read as ahead
        # of the clock. It must still count as recent.
        for ahead in (0.4, 30.0):
            self.stamp.write_text(f"{1000.0 + ahead}\n", encoding="utf-8")
            self.assertFalse(watcher._log_commit_due(now=1000.0), ahead)

    def test_the_record_keeps_sub_second_precision(self):
        watcher._note_log_commit()
        text = self.stamp.read_text(encoding="utf-8").strip()
        self.assertIn(".", text)
        self.assertLess(abs(float(text) - time.time()), 5)

    def test_an_unreadable_record_allows_the_commit(self):
        self.stamp.write_text("not a number\n", encoding="utf-8")
        self.assertTrue(watcher._log_commit_due())


class MalformedRequestCase(LogCase):
    """A request file that is not a JSON object gets one refusal."""

    def status_of(self, run_id):
        return json.loads((self.results / run_id / "status.json").read_text(
            encoding="utf-8"))

    def test_a_file_that_is_not_an_object_is_refused_once(self):
        (self.requests / "bad1.json").write_text("[1, 2]", encoding="utf-8")
        code, out, _ = self.tick(["--no-git"])
        self.assertEqual(1, code)
        self.assertIn("not a JSON object", self.status_of("bad1")["refused"])
        self.assertIn("refused: the request file is not a JSON object", out)
        self.assertEqual([], watcher.pending_requests())

    def test_a_file_that_is_not_json_is_refused_once(self):
        (self.requests / "bad2.json").write_text("{not json",
                                                 encoding="utf-8")
        self.tick(["--no-git"])
        self.assertIn("not valid JSON", self.status_of("bad2")["refused"])
        self.assertEqual([], watcher.pending_requests())

    def test_a_good_request_beside_a_bad_one_still_runs(self):
        (self.requests / "a-bad.json").write_text("[]", encoding="utf-8")
        self.write_request("b-good")
        self.tick(["--no-git"])
        self.assertIn("refused", self.status_of("a-bad"))
        self.assertEqual(0, self.status_of("b-good")["exit_code"])


class StaleRebaseCase(LogCase):
    """A rebase that an earlier tick left open is aborted first."""

    def test_an_open_rebase_is_aborted_before_the_pull(self):
        stale = self.runs / "fake-git" / "rebase-merge"
        stale.mkdir(parents=True)

        def rev_parse(args):
            if "rebase-merge" in args:
                return (0, f"{stale}\n", "")
            return (0, "", "")

        git = FakeGit(**{"rev-parse": rev_parse})
        self.tick([], git=git)
        subs = git.subs()
        self.assertIn("rebase", subs)
        self.assertLess(subs.index("rebase"), subs.index("pull"))

    def test_no_open_rebase_means_no_abort(self):
        git = FakeGit()
        self.tick([], git=git)
        self.assertNotIn("rebase", git.subs())

    def test_a_failed_pull_on_a_branch_that_is_not_ahead_does_not_rebase(self):
        git = FakeGit(pull=(1, "", "fatal: boom\n"))
        code, _, _ = self.tick([], git=git)
        self.assertEqual(1, code)
        self.assertEqual(1, git.subs().count("pull"))


if __name__ == "__main__":
    unittest.main()
