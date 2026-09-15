#!/usr/bin/env python3
"""Tests for set_watch_interval.py. Every schtasks call is faked.

The tests prove both directions: a change that Windows accepts and
reads back is reported as done, and every other path changes nothing
or reports the change as not proven.
"""
from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import set_watch_interval as swi  # noqa: E402


def task_xml(interval: str = "PT5M", battery: str = "true",
             enabled: str = "true") -> str:
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers>
    <TimeTrigger>
      <Repetition>
        <Interval>{interval}</Interval>
        <StopAtDurationEnd>false</StopAtDurationEnd>
      </Repetition>
      <StartBoundary>2026-09-08T09:00:00</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>{battery}</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>{battery}</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT72H</ExecutionTimeLimit>
    <Enabled>{enabled}</Enabled>
    <WakeToRun>false</WakeToRun>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>cmd</Command>
      <Arguments>/c cd /d C:\\repo &amp;&amp; python watch_and_run.py</Arguments>
    </Exec>
  </Actions>
</Task>
"""


def utf16(text: str) -> bytes:
    return text.encode("utf-16")


class FakeSchtasks:
    """Answers /Query from a list of XML texts and records every call."""

    def __init__(self, queries, change_code=0, change_out=b"",
                 query_code=0):
        self.queries = list(queries)
        self.change_code = change_code
        self.change_out = change_out
        self.query_code = query_code
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append(list(argv))
        if "/Query" in argv:
            if self.query_code:
                return SimpleNamespace(returncode=self.query_code,
                                       stdout=b"",
                                       stderr=b"ERROR: The system cannot "
                                              b"find the file specified.")
            return SimpleNamespace(returncode=0,
                                   stdout=utf16(self.queries.pop(0)),
                                   stderr=b"")
        return SimpleNamespace(returncode=self.change_code,
                               stdout=self.change_out, stderr=b"")

    def changes(self):
        return [c for c in self.calls if "/Change" in c]


def run(argv, runner, os_name="nt"):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = swi.main(argv, runner=runner, os_name=os_name)
    return code, out.getvalue()


class TestTheChange(unittest.TestCase):
    def test_an_accepted_and_verified_change_reports_done(self):
        fake = FakeSchtasks([task_xml("PT5M"), task_xml("PT1M")],
                            change_out=b"SUCCESS: The parameters of "
                                       b"scheduled task changed.")
        code, text = run(["C:\\repo", "--minutes=1"], fake)
        self.assertEqual(0, code, text)
        self.assertEqual([["schtasks", "/Change", "/TN", "GLD watcher",
                           "/RI", "1"]], fake.changes())
        self.assertIn("repeats every 5 minute(s)", text)
        self.assertIn("repeats every 1 minute(s)", text)
        self.assertIn("The watcher now runs every 1 minute(s).", text)

    def test_a_refused_change_changes_nothing_and_names_the_command(self):
        fake = FakeSchtasks([task_xml("PT5M")], change_code=1,
                            change_out=b"ERROR: The parameter is incorrect.")
        code, text = run(["--minutes=1"], fake)
        self.assertEqual(1, code)
        self.assertIn("refused the change", text)
        self.assertIn("The parameter is incorrect.", text)
        self.assertIn('schtasks /Change /TN "GLD watcher" /RI 1', text)
        self.assertEqual(1, len(fake.changes()), "no second attempt")
        self.assertNotIn("now runs every", text)

    def test_an_accepted_change_that_does_not_read_back_is_not_proven(self):
        fake = FakeSchtasks([task_xml("PT5M"), task_xml("PT5M")])
        code, text = run(["--minutes=1"], fake)
        self.assertEqual(1, code)
        self.assertIn("did not take effect", text)
        self.assertNotIn("now runs every", text)

    def test_a_missing_task_changes_nothing(self):
        fake = FakeSchtasks([], query_code=1)
        code, text = run(["--minutes=1"], fake)
        self.assertEqual(1, code)
        self.assertIn('could not read the task "GLD watcher"', text)
        self.assertEqual([], fake.changes())


class TestTheGuards(unittest.TestCase):
    def test_not_windows_changes_nothing_and_calls_nothing(self):
        fake = FakeSchtasks([task_xml()])
        code, text = run(["--minutes=1"], fake, os_name="posix")
        self.assertEqual(2, code)
        self.assertIn("not Windows", text)
        self.assertEqual([], fake.calls)

    def test_an_out_of_range_interval_changes_nothing(self):
        for bad in ("0", "61"):
            fake = FakeSchtasks([task_xml()])
            code, text = run([f"--minutes={bad}"], fake)
            self.assertEqual(2, code, bad)
            self.assertEqual([], fake.calls, bad)

    def test_minutes_or_check_is_required(self):
        fake = FakeSchtasks([task_xml()])
        code, _ = run(["C:\\repo"], fake)
        self.assertEqual(2, code)
        self.assertEqual([], fake.calls)

    def test_check_reads_and_changes_nothing(self):
        fake = FakeSchtasks([task_xml("PT5M", battery="true")])
        code, text = run(["C:\\repo", "--check"], fake)
        self.assertEqual(0, code)
        self.assertEqual([], fake.changes())
        self.assertIn("repeats every 5 minute(s)", text)
        self.assertIn("does not start while the laptop runs on battery",
                      text)

    def test_a_disabled_task_says_so(self):
        fake = FakeSchtasks([task_xml(enabled="false")])
        _, text = run(["--check"], fake)
        self.assertIn("DISABLED", text)

    def test_battery_lines_are_absent_when_battery_is_allowed(self):
        fake = FakeSchtasks([task_xml(battery="false")])
        _, text = run(["--check"], fake)
        self.assertNotIn("battery", text)


class TestTheHelpers(unittest.TestCase):
    def test_durations(self):
        self.assertEqual(1, swi.minutes_of("PT1M"))
        self.assertEqual(5, swi.minutes_of("PT5M"))
        self.assertEqual(60, swi.minutes_of("PT1H"))
        self.assertEqual(90, swi.minutes_of("PT1H30M"))
        self.assertEqual(1440, swi.minutes_of("P1D"))
        self.assertIsNone(swi.minutes_of(""))
        self.assertIsNone(swi.minutes_of("PT"))
        self.assertIsNone(swi.minutes_of("five minutes"))

    def test_decoding(self):
        text = "<Task>é</Task>"
        self.assertEqual(text, swi.decode_output(text.encode("utf-16")))
        self.assertEqual(text, swi.decode_output(text.encode("utf-16-le")))
        self.assertEqual(text, swi.decode_output(text.encode("utf-8")))
        self.assertEqual("", swi.decode_output(b""))
        self.assertEqual("x", swi.decode_output("x"))


if __name__ == "__main__":
    unittest.main()
