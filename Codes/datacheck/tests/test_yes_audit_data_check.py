#!/usr/bin/env python3
"""Tests for finding C14: a converted dataset the disk has stays quiet.

The converter records the target path relative to the raw *_M folder.
The CLI passes the survey container to the screen report. history_lines
must find the file under either root, because a file the disk has must
never be reported as missing.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import data_check


class TestHistoryLinesWithTheSurveyContainer(unittest.TestCase):
    """The production call shape: main passes the container, not the raw
    folder, and the log's target is relative to the raw folder."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.meta = self.tmp / "meta"
        self.container = self.tmp / "TST_2020_LFS"
        self.raw = self.container / "TST_2020_LFS_V01_M"
        (self.raw / "Data" / "Stata").mkdir(parents=True)
        (self.container / "TST_2020_LFS_V01_A_GLD").mkdir(parents=True)
        sys.path.insert(0, str(Path(data_check.__file__).resolve().parents[1]
                               / "readiness"))
        import runlog  # noqa: PLC0415

        self.runlog = runlog

    def record_conversion(self) -> None:
        log = self.runlog.RunLog(self.meta, "data", "TST_2020_LFS",
                                 run_id="r1")
        log.record("converted_dataset",
                   **{"from": "Data/Original/income.sav",
                      "to": "Data/Stata/income.dta"})

    def test_a_dta_the_raw_folder_has_is_not_reported_missing(self) -> None:
        (self.raw / "Data" / "Stata" / "income.dta").write_text("x")
        self.record_conversion()
        self.assertEqual([], data_check.history_lines(self.meta,
                                                      self.container))

    def test_a_dta_the_disk_lost_is_still_reported(self) -> None:
        """The other direction. The fix must not silence a real loss."""
        self.record_conversion()
        lines = data_check.history_lines(self.meta, self.container)
        self.assertEqual(1, len(lines))
        self.assertIn("Data/Stata/income.dta", lines[0])
        self.assertIn("the disk is right", lines[0])

    def test_the_raw_folder_still_works_as_the_root(self) -> None:
        """The unit tests and older callers pass the raw folder itself."""
        (self.raw / "Data" / "Stata" / "income.dta").write_text("x")
        self.record_conversion()
        self.assertEqual([], data_check.history_lines(self.meta, self.raw))

    def test_a_second_run_stays_quiet_too(self) -> None:
        """The log is append-only, so the same entry is re-read on every
        later run. The file on disk must silence it every time."""
        (self.raw / "Data" / "Stata" / "income.dta").write_text("x")
        self.record_conversion()
        data_check.history_lines(self.meta, self.container)
        self.assertEqual([], data_check.history_lines(self.meta,
                                                      self.container))


if __name__ == "__main__":
    unittest.main()
