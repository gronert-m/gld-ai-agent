#!/usr/bin/env python3
"""Tests for the conversion plan JSON and the conversion history.

Runs under pytest and also standalone (prints a PASS/FAIL summary). No
Stata: every scenario here either has nothing to convert (so the converter
never reaches Stata) or runs with --dry-run.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ensure_stata_inputs


def build_survey(tmp: Path, *, sources: list[str], dtas: list[str]) -> Path:
    """A minimal GEO_2024_LFS-shaped folder. The files hold no data: the
    name-match guard settles a plan without opening anything."""
    survey = tmp / "GEO_2024_LFS"
    raw = survey / "GEO_2024_LFS_V01_M"
    (raw / "Data" / "Original").mkdir(parents=True)
    (raw / "Data" / "Stata").mkdir(parents=True)
    (survey / "GEO_2024_LFS_V01_M_V01_A_GLD").mkdir(parents=True)
    for name in sources:
        (raw / "Data" / "Original" / name).write_bytes(b"x")
    for name in dtas:
        (raw / "Data" / "Stata" / name).write_bytes(b"x")
    return survey


def run_main(argv: list[str]) -> None:
    with mock.patch.object(sys, "argv", ["ensure_stata_inputs.py", *argv]):
        ensure_stata_inputs.main()


class TestPlanJson(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_dry_run_writes_the_plan_and_nothing_else(self):
        survey = build_survey(self.tmp, sources=["hh.sav", "person.sav"],
                              dtas=["hh.dta"])
        plan_path = self.tmp / "out" / "conversion_plan.json"
        run_main([str(survey), "--dry-run", "--plan-json", str(plan_path)])
        plan = json.loads(plan_path.read_text())
        self.assertEqual([Path(p).name for p in plan["to_convert"]],
                         ["person.sav"])
        self.assertEqual(len(plan["already_present"]), 1)
        self.assertEqual(plan["status_if_run"], "stata_created_partial")
        # --dry-run still writes nothing anywhere else: no do-file, no
        # metadata outputs, no history.
        harm = survey / "GEO_2024_LFS_V01_M_V01_A_GLD"
        self.assertFalse((harm / "Work").exists())
        self.assertFalse(
            (survey / "GEO_2024_LFS_V01_M" / "Programs").exists())

    def test_a_clean_plan_reports_nothing_to_convert(self):
        survey = build_survey(self.tmp, sources=["hh.sav"], dtas=["hh.dta"])
        plan_path = self.tmp / "plan.json"
        run_main([str(survey), "--dry-run", "--plan-json", str(plan_path)])
        plan = json.loads(plan_path.read_text())
        self.assertEqual(plan["to_convert"], [])
        self.assertEqual(plan["status_if_run"], "already_stata_available")


class TestConversionHistory(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_each_real_run_appends_one_record(self):
        # Nothing to convert, so no Stata is needed; the run still leaves
        # its record, which is what lets a later run prove the state.
        survey = build_survey(self.tmp, sources=["hh.sav"], dtas=["hh.dta"])
        metadata = self.tmp / "metadata"
        run_main([str(survey), "--metadata-dir", str(metadata)])
        run_main([str(survey), "--metadata-dir", str(metadata)])
        history = json.loads(
            (metadata / "conversion_history.json").read_text())
        self.assertEqual(len(history["runs"]), 2)
        entry = history["runs"][-1]
        self.assertEqual(entry["status"], "already_stata_available")
        self.assertEqual(entry["converted"], [])
        self.assertEqual(entry["already_present_count"], 1)
        self.assertIn("at_utc", entry)

    def test_metadata_dir_option_redirects_the_reports(self):
        survey = build_survey(self.tmp, sources=["hh.sav"], dtas=["hh.dta"])
        metadata = self.tmp / "elsewhere"
        run_main([str(survey), "--metadata-dir", str(metadata)])
        for name in ("stata_input_preparation.json",
                     "stata_input_preparation.md",
                     "stata_input_preparation.csv",
                     "conversion_history.json"):
            self.assertTrue((metadata / name).exists(), name)
        default = (survey / "GEO_2024_LFS_V01_M_V01_A_GLD" / "Work"
                   / "ai_run" / "metadata")
        self.assertFalse(default.exists())

    def test_a_converted_file_is_recorded_with_its_target(self):
        survey = build_survey(self.tmp, sources=["person.sav"], dtas=[])
        metadata = self.tmp / "metadata"
        stata_dir = (survey / "GEO_2024_LFS_V01_M" / "Data" / "Stata")

        def fake_stata(cmd, **kwargs):
            # Stand in for Stata: create the .dta the do-file would save.
            (stata_dir / "person.dta").write_bytes(b"y")
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(ensure_stata_inputs.subprocess, "run",
                               side_effect=fake_stata):
            run_main([str(survey), "--metadata-dir", str(metadata)])
        history = json.loads(
            (metadata / "conversion_history.json").read_text())
        entry = history["runs"][-1]
        self.assertEqual(entry["status"], "stata_created")
        self.assertEqual(len(entry["converted"]), 1)
        record = entry["converted"][0]
        self.assertTrue(record["source"].endswith("person.sav"))
        self.assertTrue(record["target"].endswith("person.dta"))
        self.assertTrue(record["target_exists"])
        self.assertIn("target_mtime_utc", record)


if __name__ == "__main__":
    unittest.main()
