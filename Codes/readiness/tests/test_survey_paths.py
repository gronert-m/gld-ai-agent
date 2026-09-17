"""Pipeline and chat resolve the same raw files without leaving the survey."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from survey_paths import find_stata_dir, survey_folder_of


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


class SurveyFolderOfCase(unittest.TestCase):
    """A path whose NAME is the master or harmonized folder climbs one
    level to the survey folder; every other path is left alone."""

    def test_a_master_name_climbs_to_the_parent(self):
        given = Path("/x/IND_1999_EUS/IND_1999_EUS_V01_M")
        self.assertEqual(Path("/x/IND_1999_EUS"), survey_folder_of(given))

    def test_a_harmonized_name_climbs_to_the_parent(self):
        given = Path("/x/IND_1999_EUS/IND_1999_EUS_V01_M_V01_A_GLD")
        self.assertEqual(Path("/x/IND_1999_EUS"), survey_folder_of(given))

    def test_a_plain_survey_name_is_unchanged(self):
        given = Path("/x/IND_1999_EUS")
        self.assertEqual(given, survey_folder_of(given))

    def test_a_name_that_merely_contains_M_is_unchanged(self):
        given = Path("/x/SOME_Model")
        self.assertEqual(given, survey_folder_of(given))

    def test_a_name_with_extra_text_after_the_pattern_is_unchanged(self):
        # fullmatch, not search: "..._V01_M_backup" is not the master folder.
        given = Path("/x/IND_1999_EUS/IND_1999_EUS_V01_M_backup")
        self.assertEqual(given, survey_folder_of(given))

    def test_a_string_input_is_accepted(self):
        self.assertEqual(Path("/x/IND_1999_EUS"),
                         survey_folder_of("/x/IND_1999_EUS/IND_1999_EUS_V01_M"))


if __name__ == "__main__":
    unittest.main()
