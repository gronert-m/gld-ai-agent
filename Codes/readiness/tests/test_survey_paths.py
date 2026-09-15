"""Pipeline and chat resolve the same raw files without leaving the survey."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from survey_paths import find_stata_dir


class SurveyPathsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "TST_2024_LFS"
        self.root.mkdir()

    def populate(self, raw):
        stata = raw / "Data" / "Stata"
        stata.mkdir(parents=True)
        (stata / "person.dta").touch()
        return stata

    def test_raw_and_container_inputs_resolve_the_same_folder(self):
        raw = self.root / "TST_2024_LFS_V01_M"
        stata = self.populate(raw)
        self.assertEqual(stata, find_stata_dir(raw))
        self.assertEqual(stata, find_stata_dir(self.root))

    def test_empty_candidates_do_not_hide_the_populated_folder(self):
        empty = self.root / "A_V01_M" / "Data" / "Stata"
        empty.mkdir(parents=True)
        (empty / "directory.dta").mkdir()
        stata = self.populate(self.root / "B_V01_M")
        self.assertEqual(stata, find_stata_dir(self.root))

    def test_several_raw_folders_keep_the_pipeline_selection(self):
        self.populate(self.root / "B_V01_M")
        first = self.populate(self.root / "A_V01_M")
        self.assertEqual(first, find_stata_dir(self.root))

    def test_external_data_directory_is_not_selected(self):
        outside = self.populate(Path(self.tmp.name) / "outside")
        (self.root / "Data").mkdir()
        try:
            (self.root / "Data" / "Stata").symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable on this machine")
        self.assertIsNone(find_stata_dir(self.root))

    def test_external_dataset_in_a_candidate_is_not_read(self):
        stata = self.populate(self.root)
        outside = Path(self.tmp.name) / "outside.dta"
        outside.touch()
        try:
            (stata / "household.dta").symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable on this machine")
        self.assertIsNone(find_stata_dir(self.root))

    def test_no_datasets_returns_none(self):
        self.assertIsNone(find_stata_dir(self.root))


if __name__ == "__main__":
    unittest.main()
