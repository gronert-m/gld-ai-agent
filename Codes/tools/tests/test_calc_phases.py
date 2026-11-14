"""The steps of a calculation and the run that waits (2026-11-14).

Every dataset and value in this file is INVENTED. A fake child replaces
calc_child.py in four tests. It reads two numbers from the code of the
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

# CHANGED (2026-11-14, the output check): the real child now sends
# "scanned" after the check of the output, so the fake child does too.
FAKE_CHILD = textwrap.dedent('''
    import json, sys, time
    job = json.load(open(sys.argv[1], encoding="utf-8"))
    names = {}
    exec(job["code"], names)
    def phase(name, **counts):
        line = dict(phase=name, seconds=0.1, **counts)
        sys.stderr.write("CALC_PHASE " + json.dumps(line) + "\\n")
        sys.stderr.flush()
    phase("started")
    phase("loaded", rows=5, columns=2)
    time.sleep(names.get("before", 0))
    print("count: 7", flush=True)
    phase("finished")
    sys.stderr.write("CALC_STATUS " + json.dumps(
        {"status": "ok", "rows": 5, "columns": 2, "printed_chars": 9,
         "scanned": True, "held_rows": 0, "held_values": []}) + "\\n")
    sys.stderr.flush()
    time.sleep(names.get("after", 0))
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

    def follow(self, tool, answer, progress=None):
        """Send wait calls until the run gives its final answer."""
        for _ in range(20):
            if answer.status != "running":
                return answer
            answer = tool.call({"action": "wait"}, progress=progress)
        self.fail("the run never ended")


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
        # No wait_seconds: the run of the wba workspace.
        tool = self.tool()
        started = time.monotonic()
        with mock.patch.object(calc, "CHILD", self.fake):
            answer = tool.run(None, "after = 30")
        took = time.monotonic() - started
        print(f"answer after {took:.1f} s: {answer.status}")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("count: 7", answer.text)
        self.assertLess(took, 10)


class TheRunThatWaits(_Base):

    def test_still_running_then_the_result_and_waits_do_not_count(self):
        tool = self.tool(wait_seconds=1, time_limit=20)
        seen = []
        with mock.patch.object(calc, "CHILD", self.fake):
            first = tool.run(None, "before = 3")
            self.assertEqual("running", first.status, first.text)
            self.assertIn("Status: running.", first.text)
            self.assertIn("still running after", self.lines[-1])
            self.assertIn("Last step: data loaded (5 rows, 0.1 s)",
                          self.lines[-1])
            final = self.follow(tool, first,
                                lambda *args: seen.append(args))
        print("line:", self.lines[0])
        self.assertEqual("ok", final.status, final.text)
        self.assertIn("count: 7", final.text)
        self.assertEqual(1, tool.calls)
        self.assertTrue(seen and seen[-1][1] == 20, seen)
        self.assertIsNone(tool._pending)

    def test_the_hard_limit_blocks_the_message_until_new_turn(self):
        tool = self.tool(wait_seconds=1, time_limit=3)
        with mock.patch.object(calc, "CHILD", self.fake):
            final = self.follow(tool, tool.run(None, "before = 1000"))
            self.assertEqual("timed_out", final.status, final.text)
            self.assertIn("time limit of 3 seconds", final.text)
            self.assertIn("Last step: data loaded", final.text)
            blocked = tool.run(None, "before = 0")
            self.assertEqual("refused", blocked.status)
            self.assertIn("stopped at the time limit (last step: data "
                          "loaded", blocked.text)
            # CHANGED (2026-11-14, the line of the person names the step)
            print("lines:", self.lines)
            self.assertTrue(any("timed_out" in line and "last step: data "
                                "loaded" in line for line in self.lines))
            self.assertIn("refused (time limit earlier in this message)",
                          self.lines[-1])
            tool.new_turn()
            again = self.follow(tool, tool.run(None, "before = 0"))
        print("after new_turn:", again.status)
        self.assertEqual("ok", again.status, again.text)

    def test_stop_and_escape_end_the_child(self):
        tool = self.tool(wait_seconds=1, time_limit=60)
        with mock.patch.object(calc, "CHILD", self.fake):
            self.assertEqual("running",
                             tool.run(None, "before = 1000").status)
            stopped = tool.call({"action": "stop"})
            self.assertEqual("stopped", stopped.status, stopped.text)
            self.assertIn("The agent stopped", stopped.text)
            self.assertEqual("running",
                             tool.run(None, "before = 1000").status)
            escaped = tool.stop()
        print("stop:", stopped.status, "escape:", escaped.status)
        self.assertEqual("cancelled", escaped.status, escaped.text)
        self.assertIsNone(tool._pending)
        self.assertEqual(set(), calc._LIVE_PROCS)
        self.assertEqual("refused", tool.call({"action": "wait"}).status)


if __name__ == "__main__":
    unittest.main()
