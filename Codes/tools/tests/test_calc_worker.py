"""One open calculation process for each dataset and mask (2026-11-20).

The calculation process stays open. It imports the libraries and loads the
data one time, and each later calculation runs in it. The data file is
copied one time to a local folder, and the process loads the copy. A run
that still loads is not a stall, and a finished result is never dropped.

Every dataset, name and number in this file is INVENTED. No test calls a
model. The tests use short scaled times: a check every second and a
processor report every 0.1 s.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import pyreadstat  # noqa: E402

import calc  # noqa: E402
import runlog  # noqa: E402

# An INVENTED survey of five persons in three households.
AGES = [21, 34, 45, 52, 60]
AGE_SUM = sum(AGES)  # 212

# A child whose import of numpy takes SLOW seconds, one time: the real
# child behind a finder that sleeps. It shows a slow load. INVENTED.
SLOW_LOAD_CHILD = textwrap.dedent('''
    import runpy, sys, time
    class SlowNumpy:
        done = False
        def find_spec(self, name, path=None, target=None):
            if name == "numpy" and not SlowNumpy.done:
                SlowNumpy.done = True
                time.sleep(SLOW)
            return None
    sys.meta_path.insert(0, SlowNumpy())
    runpy.run_path(REAL, run_name="__main__")
''')

# A program that runs one calculation, prints the process id of the open
# calculation process, and waits.
HELPER = """
import sys, time
sys.path.insert(0, {tools!r})
import calc
calc.LOCAL_BASE = {base!r}
tool = calc.Calculator({root!r}, scratch={scratch!r}, log_dir={log!r})
answer = tool.run("persons.dta", "len(df)")
print(answer.status, calc._POOL[0].proc.pid, flush=True)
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


def write_survey(path: Path, ages: list[int]) -> None:
    rows = len(ages)
    frame = pd.DataFrame({
        "hhid": [101.0 + i // 2 for i in range(rows)],
        "pid": [float(i % 2 + 1) for i in range(rows)],
        "age": [float(a) for a in ages],
        "sex": [float(i % 2 + 1) for i in range(rows)]})
    pyreadstat.write_dta(
        frame, str(path),
        column_labels=["household id", "person line", "Age in years",
                       "Sex"],
        variable_value_labels={"sex": {1: "Male", 2: "Female"}})


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="calc_worker_"))
        self.root = self.dir / "INV_2025_LFS"
        self.root.mkdir()
        self.dataset = self.root / "persons.dta"
        write_survey(self.dataset, AGES)
        self.scratch = self.dir / "scratch"
        self.log_dir = self.dir / "logs"
        self.local = self.dir / "local"
        self.lines: list[str] = []
        self.starts: list[list] = []
        real = subprocess.Popen

        def spy(*args, **kwargs):
            self.starts.append(list(args[0]))
            return real(*args, **kwargs)

        for target, name, value in (
                (calc, "LOCAL_BASE", self.local),
                (calc, "_SWEPT", False),
                (calc, "CPU_REPORT_SECONDS", 0.1),
                (calc, "STACK_DUMP_SECONDS", 0.5),
                (calc.subprocess, "Popen", spy)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        # The cleanups run in reverse order: the processes end before the
        # folder goes.
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(calc.close_processes)

    def tool(self, **options) -> calc.Calculator:
        options.setdefault("per_turn", 1000)
        return calc.Calculator(self.root, scratch=self.scratch,
                               log_dir=self.log_dir, survey_id="INV",
                               show=self.lines.append, **options)

    def fixed(self, **options) -> calc.Calculator:
        return self.tool(dataset=self.dataset, **options)

    def watched(self, **options) -> calc.Calculator:
        return self.fixed(check_seconds=1, ask=lambda lines: True,
                          **options)

    def entries(self) -> list[dict]:
        return list(runlog.read_entries(self.log_dir / "calc_log.jsonl"))

    def sessions(self) -> list[Path]:
        return sorted(self.local.glob("INV_2025_LFS/*-*"))


class OneProcessAndOneLoad(_Base):

    def test_twenty_calls_use_one_process_and_one_load(self):
        reads = []
        for number in range(20):
            live: dict = {}
            result = calc.run_python(self.dataset,
                                     f"int(df.age.sum()) + {number}",
                                     self.scratch, root=self.root, live=live)
            self.assertEqual("ok", result["status"], result)
            self.assertEqual(f"{AGE_SUM + number}\n", result["output"])
            self.assertIsNone(result["exit"])
            reads.append(live["loaded"]["read"])
        print("process starts:", len(self.starts), "| reads:", reads[:3])
        self.assertEqual(1, len(self.starts))
        # Only the first job read the file. Each later job read nothing.
        self.assertGreater(reads[0], 0)
        self.assertEqual([0.0] * 19, reads[1:])

    def test_two_calculators_share_and_another_mask_does_not(self):
        first = self.fixed(mask=["hhid"], person=False)
        second = self.fixed(mask=["hhid"], person=False)
        for tool in (first, second, first):
            answer = tool.call({"code": "int(df.age.sum())"})
            self.assertEqual("ok", answer.status, answer.text)
            self.assertIn(str(AGE_SUM), answer.text)
        self.assertEqual(1, len(self.starts))
        # The other direction: another mask and no mask start their own
        # process, so a masked frame is never shared.
        other = self.fixed(mask=["hhid", "pid"], person=False)
        self.assertEqual("ok", other.call({"code": "len(df)"}).status)
        self.assertEqual(2, len(self.starts))
        plain = self.tool()
        answer = plain.run("persons.dta", "sorted(df.hhid.unique().tolist())")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("[101.0, 102.0, 103.0]", answer.text)
        self.assertEqual(3, len(self.starts))
        masked = first.call({"code": "sorted(df.hhid.unique().tolist())"})
        self.assertIn("[1, 2, 3]", masked.text)
        # At most MAX_PROCESSES stay open.
        self.assertLessEqual(len(calc._POOL), calc.MAX_PROCESSES)

    def test_fifty_runs_give_fifty_exact_outputs(self):
        for number in range(50):
            end = "" if number % 3 == 0 else "\n"
            code = (f"print('run {number}')\n"
                    f"print(int(df.age.sum()) + {number}, end={end!r})")
            result = calc.run_python(self.dataset, code, self.scratch,
                                     root=self.root)
            self.assertEqual("ok", result["status"], result)
            self.assertEqual(f"run {number}\n{AGE_SUM + number}{end}",
                             result["output"])
        self.assertEqual(1, len(self.starts))

    def test_a_missing_column_fails_that_job_only(self):
        tool = self.tool()
        answer = tool.run("persons.dta", "len(df)", ["age", "nosuch"])
        self.assertEqual("load_error", answer.status, answer.text)
        self.assertIn("no column named nosuch. The columns are: hhid, pid, "
                      "age, sex", answer.text)
        answer = tool.run("persons.dta", "list(df.columns)", ["sex", "age"])
        self.assertEqual("ok", answer.status, answer.text)
        # The columns keep the order of the file, as a read with usecols.
        self.assertIn("['age', 'sex']", answer.text)
        self.assertIn("5 rows, 2 columns", answer.text)
        self.assertEqual(1, len(self.starts))


class TheLocalCopy(_Base):

    def test_the_copy_is_in_the_session_folder_and_close_deletes_it(self):
        answer = self.tool().run("persons.dta", "len(df)")
        self.assertEqual("ok", answer.status, answer.text)
        sessions = self.sessions()
        self.assertEqual(1, len(sessions))
        owner = json.loads((sessions[0] / "owner.json").read_text())
        self.assertEqual(os.getpid(), owner["pid"])
        copies = list(sessions[0].glob("*-persons.dta"))
        self.assertEqual(1, len(copies))
        self.assertEqual(self.dataset.read_bytes(), copies[0].read_bytes())
        # The job file and the stack file are in the session folder, and
        # nothing of the process is in the scratch folder or the survey.
        process = calc._POOL[0]
        self.assertEqual(sessions[0], process.folder.parent)
        self.assertEqual(copies[0], process.load_path)
        self.assertTrue(process.stack_path.is_file())
        self.assertEqual([], [p.name for p in self.scratch.iterdir()])
        self.assertEqual(["persons.dta"],
                         [p.name for p in self.root.iterdir()])
        pid = process.proc.pid
        calc.close_processes()
        self.assertEqual([], self.sessions())
        self.assertEqual([], calc._POOL)
        self.assertTrue(gone(pid))
        # The other direction: a later call starts again and gives the
        # right result.
        answer = self.tool().run("persons.dta", "int(df.age.sum())")
        self.assertIn(str(AGE_SUM), answer.text)
        self.assertEqual(1, len(self.sessions()))

    def test_the_folder_of_a_dead_owner_goes_at_the_next_start(self):
        ended = subprocess.Popen([sys.executable, "-B", "-c", "pass"])
        ended.wait(timeout=30)
        dead = self.local / "INV_2025_LFS" / f"{ended.pid}-20261120000000"
        dead.mkdir(parents=True)
        (dead / "owner.json").write_text(json.dumps({"pid": ended.pid}))
        (dead / "1-persons.dta").write_bytes(b"INVENTED")
        alive = self.local / "OTHER" / f"{os.getpid()}-20261120000000"
        alive.mkdir(parents=True)
        (alive / "owner.json").write_text(json.dumps({"pid": os.getpid()}))
        self.starts.clear()
        answer = self.tool().run("persons.dta", "len(df)")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertFalse(dead.exists())
        # The other direction: the folder of a living owner stays.
        self.assertTrue(alive.is_dir())

    def test_a_changed_source_gives_a_new_copy_and_the_new_rows(self):
        tool = self.tool()
        self.assertIn("\n5", tool.run("persons.dta", "len(df)").text)
        first = list(self.sessions()[0].glob("*-persons.dta"))
        first_pid = calc._POOL[0].proc.pid
        write_survey(self.dataset, AGES + [70, 80])
        info = self.dataset.stat()
        os.utime(self.dataset, ns=(info.st_atime_ns,
                                   info.st_mtime_ns + 2_000_000_000))
        answer = tool.run("persons.dta", "len(df), int(df.age.sum())")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn(f"(7, {AGE_SUM + 150})", answer.text)
        self.assertEqual(2, len(self.starts))
        self.assertTrue(gone(first_pid))
        copies = list(self.sessions()[0].glob("*-persons.dta"))
        self.assertEqual(1, len(copies))
        self.assertNotEqual(first, copies)
        # The other direction: with no change the process stays.
        tool.run("persons.dta", "len(df)")
        self.assertEqual(2, len(self.starts))


class EachRunIsSeparate(_Base):

    def test_a_run_cannot_change_the_data_of_the_next_run(self):
        tool = self.tool()
        change = ("df['age'] = 0\n"
                  "df.drop(columns=['hhid'], inplace=True)\n"
                  "labels['sex'][1] = 'CHANGED'\n"
                  "varlabels['age'] = 'CHANGED'\n"
                  "pd.set_option('display.max_rows', 3)\n"
                  "secret = 7\n"
                  "int(df.age.sum())")
        answer = tool.run("persons.dta", change)
        self.assertEqual("ok", answer.status, answer.text)
        self.assertTrue(answer.text.endswith("\n0"), answer.text)
        check = ("print(int(df.age.sum()), list(df.columns), labels['sex'][1],"
                 " varlabels['age'], pd.get_option('display.max_rows'),"
                 " 'secret' in dir())")
        answer = tool.run("persons.dta", check)
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn(f"{AGE_SUM} ['hhid', 'pid', 'age', 'sex'] Male "
                      "Age in years 60 False", answer.text)
        self.assertEqual(1, len(self.starts))

    def test_the_guard_holds_in_each_run(self):
        tool = self.tool(ask=lambda lines: True)
        outside = self.root / "written.txt"
        answer = tool.run("persons.dta",
                          f"open({str(outside)!r}, 'w').write('x')")
        self.assertEqual("blocked", answer.status, answer.text)
        self.assertIn("a write outside the scratch folder", answer.text)
        self.assertFalse(outside.exists())
        # The next run is ok, and a write in the scratch folder works.
        answer = tool.run("persons.dta", "int(df.age.sum())")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn(str(AGE_SUM), answer.text)
        answer = tool.run("persons.dta",
                          "open('note.txt', 'w').write('x')\n'written'")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertTrue((self.scratch / "note.txt").is_file())
        self.assertEqual(1, len(self.starts))

    def test_a_masked_mount_reads_neither_the_dataset_nor_the_copy(self):
        tool = self.fixed(mask=["hhid"], ask=lambda lines: True)
        self.assertEqual("ok", tool.call({"code": "len(df)"}).status)
        copy = next(self.local.rglob("*-persons.dta"))
        for path in (self.dataset, copy):
            with self.subTest(path=path.name):
                answer = tool.call(
                    {"code": f"pd.read_stata({str(path)!r}).hhid.tolist()"})
                self.assertEqual("blocked", answer.status, answer.text)
                self.assertIn("a reread of the masked dataset", answer.text)
                self.assertNotIn("101", answer.text)
        # The other direction: a chat tool with no mask may read its
        # dataset again after a yes.
        chat = self.tool(ask=lambda lines: True)
        answer = chat.run("persons.dta",
                          f"pd.read_stata({str(self.dataset)!r}).shape")
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("(5, 4)", answer.text)


class TheStallRuleAndTheResult(_Base):

    SLEEP = "import time\ntime.sleep({seconds})\nprint('done', len(df))"

    def stalled(self, tool, seconds: float) -> calc.Answer:
        answer = tool.call({"code": self.SLEEP.format(seconds=seconds)})
        self.assertEqual("stalled", answer.status, answer.text)
        return answer

    def wait_for_end(self, tool) -> None:
        tool._pending["thread"].join(30)
        self.assertFalse(tool._pending["thread"].is_alive())

    def test_stop_ends_a_waiting_run_and_the_next_call_is_right(self):
        tool = self.watched()
        self.stalled(tool, 600)
        stopped = tool.stop_call()
        self.assertEqual("stopped", stopped.status, stopped.text)
        self.assertEqual(set(), calc._LIVE_PROCS)
        answer = tool.call({"code": "int(df.age.sum())"})
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn(str(AGE_SUM), answer.text)
        self.assertEqual(2, len(self.starts))

    def test_a_slow_load_is_no_stall_and_a_wait_after_the_load_is(self):
        slow = self.dir / "slow_load_child.py"
        slow.write_text(f"REAL = {str(calc.CHILD)!r}\nSLOW = 4\n"
                        + SLOW_LOAD_CHILD, encoding="utf-8")
        tool = self.watched()
        with mock.patch.object(calc, "CHILD", slow):
            answer = tool.call({"code": "int(df.age.sum())"})
            updates = [line for line in self.lines if "running for" in line]
            print("slow load:", answer.status, "|", updates)
            self.assertEqual("ok", answer.status, answer.text)
            self.assertIn(str(AGE_SUM), answer.text)
            self.assertGreaterEqual(len(updates), 2, self.lines)
            for line in updates:
                self.assertTrue(line.endswith("The data is loading."), line)
            self.assertFalse(any("stalled" in line for line in self.lines))
            # The other direction: code that waits after the load stalls.
            self.stalled(tool, 600)
            self.assertEqual("stopped", tool.stop_call().status)

    def test_a_stop_after_the_end_gives_the_result(self):
        tool = self.watched()
        self.stalled(tool, 5)
        self.wait_for_end(tool)
        answer = tool.stop_call()
        print("stop after the end:", answer.text.splitlines()[:2])
        self.assertEqual("ok", answer.status, answer.text)
        self.assertEqual(calc.TEXTS["ended_before_stop"],
                         answer.text.splitlines()[0])
        self.assertIn("done 5", answer.text)
        self.assertEqual("ok", self.entries()[-1]["status"])
        self.assertIsNone(tool._pending)
        # The other direction: a run that still goes on ends as before.
        self.stalled(tool, 600)
        answer = tool.stop_call()
        self.assertEqual("stopped", answer.status, answer.text)
        self.assertNotIn(calc.TEXTS["ended_before_stop"], answer.text)

    def test_new_code_after_the_end_gives_the_result_and_does_not_run(self):
        tool = self.watched()
        self.stalled(tool, 5)
        self.wait_for_end(tool)
        calls = tool.calls
        answer = tool.call({"code": "print('new code ran')"})
        self.assertEqual("ok", answer.status, answer.text)
        self.assertEqual(calc.TEXTS["ended_itself"],
                         answer.text.splitlines()[0])
        self.assertIn("done 5", answer.text)
        self.assertNotIn("new code ran", answer.text)
        self.assertIsNotNone(answer.key)
        self.assertEqual(calls, tool.calls)
        codes = [entry.get("code") for entry in self.entries()]
        self.assertNotIn("print('new code ran')", codes)
        # The other direction: new code after a stall that goes on ends
        # the stalled run, and the new code runs.
        self.stalled(tool, 600)
        answer = tool.call({"code": "print('new code ran')"})
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("new code ran", answer.text)
        self.assertEqual("stopped", self.entries()[-2]["status"])

    def test_a_new_turn_and_the_end_of_the_message_keep_the_status(self):
        tool = self.watched()
        self.stalled(tool, 5)
        self.wait_for_end(tool)
        self.lines.clear()
        tool.new_turn()
        self.assertEqual("ok", self.entries()[-1]["status"])
        self.assertTrue(any(", ok, " in line for line in self.lines),
                        self.lines)
        # The end of the message (card_conversation._stop_calc) calls
        # stop with no argument. A run that still goes on is cancelled.
        self.stalled(tool, 600)
        self.lines.clear()
        tool.stop()
        self.assertEqual("cancelled", self.entries()[-1]["status"])
        self.assertTrue(any(", cancelled, " in line for line in self.lines),
                        self.lines)


@unittest.skipIf(os.name == "nt", "the signals of macOS and Linux")
class TheEndOfTheParent(_Base):

    def test_a_kill_of_the_parent_ends_the_open_process(self):
        script = self.dir / "helper.py"
        script.write_text(HELPER.format(
            tools=str(Path(calc.__file__).parent), root=str(self.root),
            scratch=str(self.scratch), log=str(self.log_dir),
            base=str(self.local)), encoding="utf-8")
        helper = subprocess.Popen(
            [sys.executable, "-B", str(script)], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.addCleanup(helper.kill)
        status, pid = helper.stdout.readline().decode().split()
        child = int(pid)
        self.addCleanup(lambda: _stop_group(child))
        self.assertEqual("ok", status)
        time.sleep(1.5)
        self.assertFalse(gone(child), "the open process ended too early")
        helper.send_signal(signal.SIGKILL)
        self.assertEqual(-signal.SIGKILL, helper.wait(timeout=20))
        helper.stdout.close()
        deadline = time.monotonic() + 10
        while not gone(child) and time.monotonic() < deadline:
            threading.Event().wait(0.1)
        self.assertTrue(gone(child), "the process still runs after 10 s")


def _stop_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except OSError:
        pass


if __name__ == "__main__":
    unittest.main()
