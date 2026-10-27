#!/usr/bin/env python3
"""Tests for two gates of the check audit in data-check (2026-10-27).

The owner, 2026-10-26: "checks flag, never block". Two rules of
data-check stopped correct work and protected nothing:

  * A survey with no *_A_GLD folder stopped data-check, also when
    --metadata-dir named the place of the reports. The check reads only the
    _M folder, so the folder is optional when --metadata-dir is given.
  * A file whose name held crosswalk, lookup, codelist, code_list or helper
    carried a likely_helper flag from a list of words. The owner's rule of
    2026-10-08 is against word rules, so the flag is gone, and the file is
    counted like any other source.

Each rule is tested in both directions. data-check runs for real. The
survey TST_2021_LFS, its files and its values are invented.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import pandas as pd  # noqa: E402

import data_check  # noqa: E402

SCRIPT = HERE.parent / "data_check.py"
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "NO_COLOR": "1"}


class Case(unittest.TestCase):
    def setUp(self) -> None:
        # Resolved, because the script resolves the survey folder.
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.survey = self.tmp / "TST_2021_LFS"
        self.raw = self.survey / "TST_2021_LFS_V01_M"
        (self.raw / "Data" / "Original").mkdir(parents=True)
        (self.raw / "Data" / "Stata").mkdir(parents=True)
        pd.DataFrame({"hhid": [1, 2, 3], "age": [30, 41, 52]}).to_stata(
            self.raw / "Data" / "Stata" / "hh.dta", write_index=False)
        self.meta = self.survey / "Work" / "metadata"

    def run_check(self, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.survey), *extra],
            capture_output=True, text=True, env=ENV, timeout=300)


class TestNoHarmonizedFolder(Case):

    def test_metadata_dir_makes_the_harmonized_folder_optional(self):
        done = self.run_check("--metadata-dir", str(self.meta))
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        report = json.loads((self.meta / "data_check.json").read_text())
        self.assertIsNone(report["harmonized_folder"])
        self.assertTrue(report["harmonization_can_begin"])
        # The check wrote nothing into the _M folder.
        self.assertFalse((self.raw / "Work").exists())
        self.assertEqual(["Data"], sorted(p.name for p in self.raw.iterdir()))

    def test_with_no_metadata_dir_the_check_still_stops(self):
        # No place for the reports is known: the run stops and says how
        # to give one.
        done = self.run_check()
        self.assertEqual(1, done.returncode)
        said = done.stdout + done.stderr
        self.assertIn("No harmonized *_A_GLD folder found", said)
        self.assertIn("--metadata-dir", said)
        self.assertFalse(self.meta.exists())

    def test_a_survey_with_the_folder_keeps_its_default_report_place(self):
        harmonized = self.survey / "TST_2021_LFS_V01_M_V01_A_GLD"
        harmonized.mkdir()
        done = self.run_check()
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        report = json.loads((harmonized / "Work" / "ai_run" / "metadata"
                             / "data_check.json").read_text())
        self.assertEqual(str(harmonized), report["harmonized_folder"])


class TestNoWordRuleForHelperTables(Case):

    def test_a_lookup_table_is_a_source_like_any_other(self):
        (self.raw / "Data" / "Original" / "region_lookup.csv").write_text(
            "region_code,region_name\n1,North\n2,South\n", encoding="utf-8")
        summary = data_check.run_data_check(self.survey, self.meta)
        text = json.dumps(summary)
        self.assertNotIn("likely_helper", text)
        self.assertEqual(1, summary["counts"]["conversions_needed"])
        self.assertIn("region_lookup.csv", text)

    def test_a_lookup_table_with_its_dta_needs_no_conversion(self):
        frame = pd.DataFrame({"region_code": [1, 2],
                              "region_name": ["North", "South"]})
        frame.to_csv(self.raw / "Data" / "Original" / "region_lookup.csv",
                     index=False)
        frame.to_stata(self.raw / "Data" / "Stata" / "region_lookup.dta",
                       write_index=False)
        summary = data_check.run_data_check(self.survey, self.meta)
        self.assertEqual(0, summary["counts"]["conversions_needed"])


if __name__ == "__main__":
    unittest.main()
