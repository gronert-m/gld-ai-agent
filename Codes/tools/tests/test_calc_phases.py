"""The steps of a calculation and the watched run (2026-11-14).

Every dataset and value in this file is INVENTED. A fake child replaces
calc_child.py in two tests. It reads two numbers from the code of the
call: ``before`` (seconds before the result) and ``after`` (seconds after
the status line).
"""
from __future__ import annotations

import json
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import calc  # noqa: E402

FAKE_CHILD = textwrap.dedent('''
    import json, sys, time
    job = json.load(open(sys.argv[1], encoding="utf-8"))
    names = {}
    exec(job["code"], names)
    if names.get("report", True):
        # One processor report at the start, as the real child gives.
        sys.stderr.write("CALC_CPU 0.050\\n")
        sys.stderr.flush()
    def phase(name, **counts):
        line = dict(phase=name, seconds=0.1, **counts)
        sys.stderr.write("CALC_PHASE " + json.dumps(line) + "\\n")
        sys.stderr.flush()
    phase("started")
    phase("loaded", rows=5, columns=2)
    # CHANGED (2026-11-20, a load is not a stall): the real child writes
    # this step when the code starts. A run before it is still loading.
    phase("armed")
    time.sleep(names.get("before", 0))
    print("count: 7", flush=True)
    phase("finished")
    sys.stderr.write("CALC_STATUS " + json.dumps(
        {"status": "ok", "rows": 5, "columns": 2, "printed_chars": 9}) + "\\n")
    sys.stderr.flush()
    time.sleep(names.get("after", 0))
''')
# A child whose import of numpy never ends: the real child behind a finder
# that sleeps. It shows a hang at an import, as on a laptop. INVENTED.
SLOW_IMPORT_CHILD = textwrap.dedent('''
    import runpy, sys, time
    class SlowNumpy:
        def find_spec(self, name, path=None, target=None):
            if name == "numpy":
                time.sleep(600)
            return None
    sys.meta_path.insert(0, SlowNumpy())
    runpy.run_path(REAL, run_name="__main__")
''')


class _Base(unittest.TestCase):

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="calc_phases_"))
        self.root = self.dir / "survey"
        self.root.mkdir()
        self.dataset = self.root / "assembled.dta"
        pd.DataFrame({"age": [21, 34, 45, 52, 60],
                      "sex": [1, 2, 1, 2, 2]}).to_stata(self.dataset,
                                                         write_index=False)
        self.fake = self.dir / "fake_child.py"
        self.fake.write_text(FAKE_CHILD, encoding="utf-8")
        self.lines: list[str] = []

    def tool(self, **kwargs) -> calc.Calculator:
        return calc.Calculator(self.root, scratch=self.dir / "scratch",
                               log_dir=self.dir / "logs", survey_id="INV",
                               dataset=self.dataset, show=self.lines.append,
                               **kwargs)


class TheSteps(_Base):

    def test_the_real_child_gives_its_last_step_to_the_log(self):
        tool = self.tool()
        answer = tool.run(None, "print(int(df['age'].sum()))")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("212", answer.text)
        logs = list((self.dir / "logs").rglob("*.jsonl"))
        entries = [json.loads(line) for path in logs
                   for line in path.read_text(encoding="utf-8").splitlines()]
        phase = entries[-1]["phase"]
        print("logged step:", phase)
        self.assertTrue(phase.startswith("data loaded (5 rows, "), phase)
        self.assertTrue(phase.endswith("calculation done"), phase)

    def test_the_answer_comes_when_the_result_is_ready(self):
        # No check_seconds: the run of the wba workspace.
        tool = self.tool()
        started = time.monotonic()
        with mock.patch.object(calc, "CHILD", self.fake):
            answer = tool.run(None, "after = 30")
        took = time.monotonic() - started
        print(f"answer after {took:.1f} s: {answer.status}")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("count: 7", answer.text)
        self.assertLess(took, 10)


class TheWatchedRun(_Base):
    """CHANGED (2026-11-14, no hard limit). The owner decided that the card
    talk sets no time limit. Every check prints an update line, and the
    call returns at the result, an error, a stall or Escape. Short scaled
    times: a check every second, a processor report every 0.1 s."""

    BUSY = ("import time\nend = time.monotonic() + {seconds}\nn = 0\n"
            "while time.monotonic() < end:\n    n += 1\n"
            "print(int(df['age'].sum()))")

    def setUp(self):
        super().setUp()
        for name, value in (("CPU_REPORT_SECONDS", 0.1),
                            ("STACK_DUMP_SECONDS", 0.5)):
            patch = mock.patch.object(calc, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def watched(self, **kwargs) -> calc.Calculator:
        # time_limit=1 shows that the watched run keeps no time limit. The
        # person types yes to the flagged imports of time and threading.
        return self.tool(check_seconds=1, time_limit=1,
                         ask=lambda lines: True, **kwargs)

    def test_work_longer_than_any_limit_returns_its_result(self):
        tool = self.watched()
        seen = []
        answer = tool.call({"code": self.BUSY.format(seconds=3.5)},
                           progress=lambda *args: seen.append(args))
        updates = [line for line in self.lines if "running for" in line]
        print("status:", answer.status, "| updates:", updates)
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("212", answer.text)
        # CHANGED (2026-11-20): a check that comes before the code starts
        # ends with "The data is loading.", the line of a run that still
        # loads. On a busy machine the first check of 1 s can come before
        # the load ends, and the test failed there on the tree before this
        # change too (1 of 9 runs, with a load average above 60). So a line
        # of the load step must end with the loading words, and each later
        # line must name the code. At least two lines must name the code,
        # as before, so the assert of the code lines stays as strict.
        loading = [line for line in updates
                   if "calculation started" not in line]
        working = [line for line in updates if line not in loading]
        # Each line of the load step comes before the first line of the code.
        self.assertEqual(updates, loading + working)
        self.assertGreaterEqual(len(working), 2, self.lines)
        for line in loading:
            self.assertRegex(line, r"^calculation: running for \d+ s, python "
                                   r"on .+\. Last step: .+\. The data is "
                                   r"loading\.$")
        for line in working:
            self.assertRegex(line, r"^calculation: running for \d+ s, python "
                                   r"on .+\. Last step: .+\. The code ")
        self.assertTrue(any("The code is working." in line
                            for line in working[1:]), updates)
        self.assertTrue(seen, "no live progress")
        self.assertEqual(1, tool.calls)
        self.assertIsNone(tool._pending)

    def test_no_report_counts_as_work(self):
        # After its first report the fake child writes no processor report,
        # as a library call that holds the interpreter. It sleeps 3 s,
        # longer than two checks.
        tool = self.watched()
        with mock.patch.object(calc, "CHILD", self.fake):
            answer = tool.run(None, "before = 3")
            print("status:", answer.status)
            self.assertEqual("ok", answer.status, answer.text)
            self.assertIn("count: 7", answer.text)
            # A child with no report at all did not start its Python code.
            # It is stalled after two checks.
            answer = tool.run(None, "before = 30\nreport = False")
            print("no report at all:", answer.status)
            self.assertEqual("stalled", answer.status, answer.text)
            self.assertEqual("stopped",
                             tool.stop_call().status)

    def test_sleep_and_a_lock_are_stalled_after_two_checks(self):
        for name, code, line in (
                ("sleep", "import time\ntime.sleep(600)", 2),
                ("lock", "import threading\nlock = threading.Lock()\n"
                         "lock.acquire()\nlock.acquire()", 4)):
            tool = self.watched()
            started = time.monotonic()
            answer = tool.call({"code": code})
            took = time.monotonic() - started
            print(f"{name}: {answer.status} after {took:.1f} s:",
                  answer.text)
            self.assertEqual("stalled", answer.status, answer.text)
            self.assertIn("Status: stalled.", answer.text)
            self.assertIn("Last step: data loaded (5 rows", answer.text)
            self.assertNotIn("still running", answer.text)
            self.assertLess(took, 20)
            self.assertIn("calculation: stalled after", self.lines[-1])
            # The last stack dump names the place in the code, in the
            # answer and on the screen of the person.
            place = f'"<calculation>", line {line} in <module>'
            self.assertIn(calc.TEXTS["stack"], answer.text)
            self.assertIn(place, answer.text)
            self.assertIn(f"Place: <calculation>, line {line} in <module>",
                          self.lines[-1])
            idle = [line for line in self.lines
                    if "no processor time since the last check" in line]
            self.assertTrue(idle, self.lines)
            # The child waits for the decision of the agent.
            self.assertIsNotNone(tool._pending)
            stopped = tool.stop_call()
            self.assertEqual("stopped", stopped.status, stopped.text)
            # CHANGED (2026-11-14): the assert on the text of the stop
            # answer is restored. The rewrite for the watched run dropped it.
            self.assertIn("The agent stopped", stopped.text)
            self.assertEqual(set(), calc._LIVE_PROCS)
            self.lines.clear()

    def test_a_hang_at_an_import_is_loading_and_named(self):
        # CHANGED (2026-11-20, a load is not a stall): the owner decided
        # that a run that still loads is not a stall. Before, this test
        # asserted a stalled answer with the stack dump in its text. Now
        # the run gives no stalled answer, each update line says that the
        # data is loading and names the place of the hang, and Escape ends
        # the run. The log keeps the last dump, as before.
        slow = self.dir / "slow_import_child.py"
        slow.write_text(f"REAL = {str(calc.CHILD)!r}\n" + SLOW_IMPORT_CHILD,
                        encoding="utf-8")
        tool = self.watched()
        began = time.monotonic()
        with mock.patch.object(calc, "CHILD", slow):
            answer = tool.call({"code": "print(len(df))"},
                               cancelled=lambda: time.monotonic() - began > 5)
        updates = [line for line in self.lines if "running for" in line]
        print("import hang:", answer.status, "|", updates[-1:])
        self.assertEqual("cancelled", answer.status, answer.text)
        self.assertFalse(any("stalled" in line for line in self.lines),
                         self.lines)
        self.assertGreaterEqual(len(updates), 2, self.lines)
        for line in updates:
            self.assertTrue(line.endswith("The data is loading."), line)
        self.assertIn("Last step: Python started (", answer.text)
        self.assertTrue(any("in find_spec" in line for line in updates),
                        updates)
        self.assertIsNone(tool._pending)
        # The run log keeps the last dump too.
        logged = "".join(path.read_text(encoding="utf-8")
                         for path in (self.dir / "logs").rglob("*")
                         if path.is_file())
        self.assertIn("in find_spec", logged)
        self.assertIn('calc_child.py\\", line', logged)
        # The stack file goes with the run.
        self.assertEqual([], list((self.dir / "scratch").rglob("*_stack*")))

    def test_stop_escape_and_new_code_end_the_child(self):
        tool = self.watched()
        sleep = "import time\ntime.sleep(600)"
        self.assertEqual("stalled", tool.call({"code": sleep}).status)
        # New code ends the stalled child first.
        again = tool.call({"code": self.BUSY.format(seconds=0)})
        self.assertEqual("ok", again.status, again.text)
        self.assertEqual("stalled", tool.call({"code": sleep}).status)
        escaped = tool.stop()
        self.assertEqual("cancelled", escaped.status, escaped.text)
        # Escape during the run.
        began = time.monotonic()
        cut = tool.call({"code": self.BUSY.format(seconds=600)},
                        cancelled=lambda: time.monotonic() - began > 2)
        print("escape during the run:", cut.status)
        self.assertEqual("cancelled", cut.status, cut.text)
        self.assertIsNone(tool._pending)
        self.assertEqual(set(), calc._LIVE_PROCS)
        self.assertEqual("refused", tool.stop_call().status)
        # CHANGED (2026-11-18, the stop tool): the stop is the separate tool
        # stop_calculation. run_calculation requires code and has no action.
        # Before, this assert read the enum ["stop"] of the action property.
        schema = tool.schema()["input_schema"]
        self.assertEqual(["code"], schema["required"])
        self.assertNotIn("action", schema["properties"])
        self.assertEqual(calc.STOP_TOOL_NAME, tool.stop_schema()["name"])
        self.assertEqual({}, tool.stop_schema()["input_schema"]["properties"])


if __name__ == "__main__":
    unittest.main()
