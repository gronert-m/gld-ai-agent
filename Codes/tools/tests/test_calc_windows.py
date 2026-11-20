"""run_calculation on a WB laptop: the Windows parts that a Mac cannot prove.

Skipped off Windows. Run it on a WB laptop from the repository root:

    set PYTHONDONTWRITEBYTECODE=1
    python -m pytest -q -p no:cacheprovider Codes/tools/tests/test_calc_windows.py -s

Every dataset and value is invented. No test makes a network call or a
model call. The first test prints sys.version, because the audit events
differ by Python version.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import calc  # noqa: E402
import runlog  # noqa: E402

# Added (2026-11-19, a frozen start on Windows): a program that starts a
# calculation that waits, prints the process id of the child, and waits.
HELPER = """
import sys, threading, time
sys.path.insert(0, {tools!r})
import calc
tool = calc.Calculator({root!r}, scratch={scratch!r}, log_dir={log!r},
                       ask=lambda lines: True, time_limit=300)
threading.Thread(target=lambda: tool.run("Data/Stata/persons.dta",
                                         "import time\\ntime.sleep(600)"),
                 daemon=True).start()
while not calc._LIVE_PROCS:
    time.sleep(0.05)
print(next(iter(calc._LIVE_PROCS)).pid, flush=True)
time.sleep(600)
"""


def _running(pid: str) -> bool:
    listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"],
                            capture_output=True, text=True).stdout
    return f" {pid} " in listed


@unittest.skipUnless(os.name == "nt", "Windows only (a WB laptop)")
class WindowsCalculation(unittest.TestCase):

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "FAKE_2024_LFS"
        stata = self.root / "Data" / "Stata"
        stata.mkdir(parents=True)
        pd.DataFrame({"age": [10, 20, 30], "sex": [1, 2, 1]}).to_stata(
            stata / "persons.dta", write_index=False)
        self.scratch = self.root / "Work" / "calc_scratch"
        self.log_dir = self.root / "Work" / "log"

    def tool(self, **options) -> calc.Calculator:
        return calc.Calculator(self.root, scratch=self.scratch,
                               log_dir=self.log_dir, **options)

    def test_the_python_version(self):
        print(f"\nPython {sys.version}")
        answer = self.tool().run("Data/Stata/persons.dta", "df.age.sum()")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("60", answer.text)

    def test_the_time_limit_kills_the_tree(self):
        tool = self.tool(ask=lambda lines: True, time_limit=3)
        answer = tool.run("Data/Stata/persons.dta",
                          "import os\nprint(os.getpid(), flush=True)\n"
                          "while True:\n    pass")
        self.assertEqual("timed_out", answer.status, answer.text)
        pid = answer.text.splitlines()[1].strip()
        time.sleep(1)
        listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"],
                                capture_output=True, text=True).stdout
        self.assertNotIn(f" {pid} ", listed)

    def test_a_program_is_blocked_after_a_yes(self):
        tool = self.tool(ask=lambda lines: True)
        for code in ("import subprocess\n"
                     "subprocess.run(['cmd', '/c', 'echo', 'x'])",
                     "import os\nos.startfile('x.txt')"):
            with self.subTest(code=code):
                answer = tool.run("Data/Stata/persons.dta", code)
                self.assertEqual("blocked", answer.status, answer.text)
                self.assertIn("a new process", answer.text)

    def test_a_long_path_and_the_drive_alias_load(self):
        deep = self.root / "Data" / "Stata" / ("d" * 60) / ("e" * 60) / (
            "f" * 60) / ("g" * 60)
        os.makedirs("\\\\?\\" + str(deep), exist_ok=True)
        source = self.root / "Data" / "Stata" / "persons.dta"
        target = deep / "persons.dta"
        shutil.copyfile(source, "\\\\?\\" + str(target))
        self.assertGreater(len(str(target)), 260)
        rel = str(target.relative_to(self.root))
        answer = self.tool().run(rel, "df.shape")
        self.assertEqual("ok", answer.status, answer.text)
        sys.path.insert(0, str(calc.READINESS))
        import short_paths  # noqa: PLC0415

        with short_paths.short_output_path(self.root) as alias:
            tool = calc.Calculator(alias, scratch=Path(alias) / "Work"
                                   / "calc_scratch", log_dir=self.log_dir)
            answer = tool.run("Data/Stata/persons.dta", "df.shape")
            self.assertEqual("ok", answer.status, answer.text)

    def test_two_runs_start_and_give_their_result(self):
        # Added (2026-11-19): with a stdin pipe the child froze in an import
        # on a laptop. With no pipe, each run must give its result.
        tool = self.tool()
        for code, value in (("int(df.age.sum())", "60"),
                            ("int(df.sex.max())", "2")):
            started = time.monotonic()
            answer = tool.run("Data/Stata/persons.dta", code)
            print(f"\nrun: {answer.status} in "
                  f"{time.monotonic() - started:.1f} s")
            self.assertEqual("ok", answer.status, answer.text)
            self.assertIn(value, answer.text)

    def test_the_child_ends_when_its_program_is_killed(self):
        # Added (2026-11-19): the child waits on a process handle of the
        # program, and it ends when the program is gone.
        script = self.root / "helper.py"
        script.write_text(HELPER.format(
            tools=str(Path(calc.__file__).parent), root=str(self.root),
            scratch=str(self.scratch), log=str(self.log_dir)),
            encoding="utf-8")
        helper = subprocess.Popen(
            [sys.executable, "-B", str(script)], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.addCleanup(helper.kill)
        child = helper.stdout.readline().decode().strip()
        time.sleep(3)
        self.assertTrue(_running(child), "the child ended too early")
        helper.kill()
        helper.wait(timeout=20)
        helper.stdout.close()
        deadline = time.monotonic() + 10
        while _running(child) and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertFalse(_running(child), "the child still runs after 10 s")

    def test_the_log_appends(self):
        tool = self.tool()
        tool.run("Data/Stata/persons.dta", "1")
        tool.run("Data/Stata/persons.dta", "2")
        entries = list(runlog.read_entries(self.log_dir / "calc_log.jsonl"))
        self.assertEqual(2, len(entries))


if __name__ == "__main__":
    unittest.main()
