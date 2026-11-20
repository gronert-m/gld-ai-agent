"""The start and the end of the calculation process (2026-11-19).

On a laptop with Windows, the child of run_calculation froze in an import
in 4 of 4 calls. It had a stdin pipe, and a thread of the child read that
pipe to see the end of the program. With no pipe and no read, the imports
took about 6 s in 4 of 4 calls. So the child now gets no stdin pipe, and
it watches the program by its process id (calc_child.own_end).

Every dataset and number in this file is INVENTED. No test calls a model.
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import calc  # noqa: E402
import calc_child  # noqa: E402

# A program that starts a calculation that waits, prints the process id
# of the child and the path of its job file, and then waits itself.
HELPER = """
import sys, threading, time
sys.path.insert(0, {tools!r})
import calc
calc.LOCAL_BASE = {base!r}
tool = calc.Calculator({root!r}, scratch={scratch!r}, log_dir={log!r},
                       ask=lambda lines: True, time_limit=120)
threading.Thread(target=lambda: tool.run("persons.dta",
                                         "import time\\ntime.sleep(600)"),
                 daemon=True).start()
while not calc._LIVE_PROCS:
    time.sleep(0.05)
print(next(iter(calc._LIVE_PROCS)).pid, flush=True)
time.sleep(600)
"""


def gone(pid: int) -> bool:
    """True when no process has the id ``pid`` (macOS and Linux)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


def stop_group(pid: int) -> None:
    """Stop a child that a failed test left running."""
    try:
        os.killpg(pid, signal.SIGKILL)
    except OSError:
        pass


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="calc_start_"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = self.dir / "INV_2025_LFS"
        self.root.mkdir()
        pd.DataFrame({"age": [21, 34, 45, 52, 60],
                      "sex": [1, 2, 1, 2, 2]}).to_stata(
            self.root / "persons.dta", write_index=False)
        self.scratch = self.dir / "scratch"
        self.log_dir = self.dir / "logs"

    def tool(self, **options) -> calc.Calculator:
        return calc.Calculator(self.root, scratch=self.scratch,
                               log_dir=self.log_dir, survey_id="INV",
                               **options)

    def job(self, code: str, **extra) -> Path:
        """A job file as run_python writes it, with ``extra`` keys."""
        self.scratch.mkdir(parents=True, exist_ok=True)
        number = len(list(self.scratch.iterdir()))
        path = self.scratch / f"calc_job_start_{number}.json"
        path.write_text(json.dumps({
            "dataset": str(self.root / "persons.dta"), "columns": None,
            "code": code, "scratch": str(self.scratch), "read_roots": [],
            "mask": [], "masked": False, "root": str(self.root),
            "readiness": str(calc.READINESS),
            "output_cap": calc.CHILD_OUTPUT_CAP, "child_limit": 60,
            **extra}), encoding="utf-8")
        return path

    def run_child(self, job: Path) -> tuple[int, str, str]:
        proc = subprocess.Popen(
            [sys.executable, "-B", str(calc.CHILD), str(job)],
            cwd=str(self.scratch), env=calc._child_env(),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, start_new_session=os.name != "nt")
        self.addCleanup(proc.kill)
        out, err = proc.communicate(timeout=60)
        return (proc.returncode, out.decode("utf-8", "replace"),
                err.decode("utf-8", "replace"))


class TheStart(_Base):

    def test_the_child_gets_no_stdin_pipe_and_a_run_gives_its_result(self):
        seen: list[dict] = []
        real = subprocess.Popen

        def spy(*args, **kwargs):
            seen.append(kwargs)
            return real(*args, **kwargs)

        with mock.patch.object(calc.subprocess, "Popen", spy):
            answer = self.tool().run("persons.dta", "int(df.age.sum())")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("212", answer.text)
        self.assertEqual(1, len(seen))
        self.assertIs(subprocess.DEVNULL, seen[0]["stdin"])

    def test_the_job_file_holds_the_parent_pid(self):
        seen: list[dict] = []
        real_dump = json.dump

        def spy(value, handle, *args, **kwargs):
            if isinstance(value, dict) and "code" in value:
                seen.append(dict(value))
            return real_dump(value, handle, *args, **kwargs)

        with mock.patch.object(calc.json, "dump", spy):
            answer = self.tool().run("persons.dta", "len(df)")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertEqual(os.getpid(), seen[0]["parent_pid"])
        self.assertNotIn("watch_parent", seen[0])

    def test_no_code_of_the_child_reads_stdin(self):
        source = calc.CHILD.read_text(encoding="utf-8")
        self.assertNotIn("os.read(0", source)
        tree = ast.parse(source)
        reads = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(
                    node.func, ast.Attribute) and node.func.attr in (
                    "read", "readline", "readlines", "readinto"):
                inner = node.func.value
                if isinstance(inner, ast.Name) and inner.id == "os":
                    reads.append(ast.unparse(node))
                if "stdin" in ast.unparse(inner):
                    reads.append(ast.unparse(node))
            if isinstance(node, ast.Attribute) and node.attr in (
                    "stdin", "__stdin__") and isinstance(node.ctx, ast.Load):
                reads.append(ast.unparse(node))
        self.assertEqual([], reads)

    def test_code_that_calls_input_stops_at_once(self):
        answer = self.tool(ask=lambda lines: True, time_limit=30).run(
            "persons.dta", "input()")
        self.assertEqual("error", answer.status, answer.text)
        self.assertIn("EOFError", answer.text)


class TheParentWatch(_Base):

    WATCHES = ("import threading\n"
               "print(sorted(t.name for t in threading.enumerate()))")

    def test_a_job_with_no_parent_pid_runs_with_no_watch(self):
        code, out, err = self.run_child(self.job(self.WATCHES))
        self.assertEqual(0, code, err)
        self.assertIn('CALC_STATUS {"status": "ok"', err)
        self.assertNotIn("calc-parent-watch", out)

    def test_a_job_with_the_parent_pid_runs_with_the_watch(self):
        code, out, err = self.run_child(self.job(self.WATCHES,
                                                 parent_pid=os.getpid()))
        self.assertEqual(0, code, err)
        self.assertIn('CALC_STATUS {"status": "ok"', err)
        self.assertIn("calc-parent-watch", out)

    @unittest.skipIf(os.name == "nt", "the signals of macOS and Linux")
    def test_the_child_ends_when_its_program_is_killed(self):
        script = self.dir / "helper.py"
        script.write_text(HELPER.format(
            tools=str(Path(calc.__file__).parent), root=str(self.root),
            scratch=str(self.scratch), log=str(self.log_dir),
            base=str(self.dir / "local")),
            encoding="utf-8")
        helper = subprocess.Popen(
            [sys.executable, "-B", str(script)], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.addCleanup(helper.kill)
        child = int(helper.stdout.readline())
        self.addCleanup(stop_group, child)
        # CHANGED (2026-11-20, one process for each dataset): the job file
        # is in the folder of the process, outside the scratch folder, and
        # the process deletes it when it reads it. Before, this test read
        # the parent pid from the job file in the scratch folder.
        # test_the_job_file_holds_the_parent_pid shows that pid now. Here
        # the session folder of the copy names the helper as its owner.
        self.assertEqual([], list(self.scratch.glob("*job*.json")))
        owners = list((self.dir / "local").rglob("owner.json"))
        self.assertEqual(1, len(owners))
        self.assertEqual(helper.pid, json.loads(
            owners[0].read_text(encoding="utf-8"))["pid"])
        time.sleep(1.5)
        self.assertFalse(gone(child), "the child ended too early")
        helper.send_signal(signal.SIGKILL)
        self.assertEqual(-signal.SIGKILL, helper.wait(timeout=20))
        helper.stdout.close()
        deadline = time.monotonic() + 10
        while not gone(child) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertTrue(gone(child), "the child still runs after 10 s")


class FakeKernel:
    """An INVENTED kernel32 for the Windows wait. ``handle`` is what
    OpenProcess gives, and ``result`` is what the wait gives after
    ``release`` is set."""

    def __init__(self, handle=77, result=calc_child.WAIT_OBJECT_0,
                 fails: bool = False) -> None:
        self.handle = handle
        self.result = result
        self.fails = fails
        self.calls: list[tuple] = []
        self.release = threading.Event()

    def OpenProcess(self, access, inherit, pid):  # noqa: N802 - the API
        self.calls.append(("OpenProcess", access, inherit, pid))
        if self.fails:
            raise OSError("an INVENTED failure")
        return self.handle

    def WaitForSingleObject(self, handle, limit):  # noqa: N802 - the API
        self.calls.append(("WaitForSingleObject", handle, limit))
        self.release.wait(10)
        return self.result


class TheWindowsWait(unittest.TestCase):

    def test_the_end_of_the_parent_ends_the_child(self):
        kernel, ended = FakeKernel(), []
        thread = calc_child.watch_windows_parent(4242, kernel, ended.append)
        self.assertIsNotNone(thread)
        # Changed (2026-11-19): the function returns after the thread
        # starts, and the thread then calls the wait. The test waits up to
        # 5 s for that call, and then compares the full list of calls.
        deadline = time.monotonic() + 5
        while len(kernel.calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual([("OpenProcess", calc_child.SYNCHRONIZE, False,
                           4242),
                          ("WaitForSingleObject", 77, calc_child.INFINITE)],
                         kernel.calls)
        self.assertEqual([], ended)
        kernel.release.set()
        thread.join(5)
        self.assertEqual([calc_child.OWN_END_EXIT], ended)

    def test_a_handle_that_does_not_open_gives_no_watch(self):
        for kernel in (FakeKernel(handle=0), FakeKernel(handle=None),
                       FakeKernel(fails=True)):
            ended: list = []
            self.assertIsNone(calc_child.watch_windows_parent(
                4242, kernel, ended.append))
            self.assertEqual(1, len(kernel.calls))
            self.assertEqual([], ended)

    def test_a_failed_wait_does_not_end_the_child(self):
        kernel, ended = FakeKernel(result=0xFFFFFFFF), []
        thread = calc_child.watch_windows_parent(4242, kernel, ended.append)
        kernel.release.set()
        thread.join(5)
        self.assertEqual([], ended)


class ThePosixWatch(unittest.TestCase):

    def test_a_new_parent_ends_the_child(self):
        values = iter([500, 500, 500, 1, 1, 1])
        ended: list = []
        thread = calc_child.watch_posix_parent(500, every=0.01,
                                               end=ended.append,
                                               parent=lambda: next(values))
        thread.join(5)
        self.assertEqual([calc_child.OWN_END_EXIT], ended)

    def test_the_same_parent_keeps_the_child(self):
        ended: list = []
        now = [500]
        thread = calc_child.watch_posix_parent(500, every=0.01,
                                               end=ended.append,
                                               parent=lambda: now[0])
        time.sleep(0.2)
        self.assertTrue(thread.is_alive())
        self.assertEqual([], ended)
        # The end of the test ends the thread.
        now[0] = 1
        thread.join(5)
        self.assertEqual([calc_child.OWN_END_EXIT], ended)

    def test_a_parent_gone_before_the_start_ends_the_child_at_once(self):
        ended: list = []
        calc_child.watch_posix_parent(500, every=60, end=ended.append,
                                      parent=lambda: 1)
        self.assertEqual([calc_child.OWN_END_EXIT], ended)


if __name__ == "__main__":
    unittest.main()
