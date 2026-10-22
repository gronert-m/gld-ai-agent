"""A folder supplied to compare pins that version, including its raw data."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import compare_inventory as inventory  # noqa: E402


class ReferenceSelectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.country = self.root / "XYZ"
        self.container = self.country / "XYZ_2030_LFS"
        self.old_master = self.folder("XYZ_2030_LFS_V01_M")
        self.new_master = self.folder("XYZ_2030_LFS_V02_M")
        self.old_gld = self.folder("XYZ_2030_LFS_V01_M_V01_A_GLD")
        self.old_master_latest_gld = self.folder("XYZ_2030_LFS_V01_M_V09_A_GLD")
        self.new_gld = self.folder("XYZ_2030_LFS_V02_M_V02_A_GLD")
        for gld in (self.old_gld, self.old_master_latest_gld, self.new_gld):
            programs = gld / "Programs"
            programs.mkdir()
            (programs / (gld.name + "_ALL.do")).write_text(gld.name)

    def folder(self, name):
        folder = self.container / name
        folder.mkdir(parents=True)
        return folder

    def survey(self, path):
        survey = inventory.resolve_survey(path)
        self.assertIsNotNone(survey)
        return survey

    def test_container_keeps_newest_master_then_a_version_default(self):
        survey = self.survey(self.container)
        self.assertEqual(self.new_gld, inventory.newest_gld(survey))
        self.assertEqual(self.new_master, inventory.newest_master(survey))
        self.assertEqual(self.new_master,
                         inventory.reference_master(survey, self.new_gld))

    def test_explicit_gld_selects_its_exact_do_file_and_raw_master(self):
        survey = self.survey(self.old_gld)
        selected = inventory.newest_gld(survey)
        self.assertEqual(self.old_gld, selected)
        self.assertEqual(self.old_gld.name,
                         inventory.reference_do_file(selected).read_text())
        self.assertEqual(self.old_master,
                         inventory.reference_master(survey, selected))

    def test_explicit_master_selects_latest_a_version_for_only_that_master(self):
        survey = self.survey(self.old_master)
        selected = inventory.newest_gld(survey)
        self.assertEqual(self.old_master_latest_gld, selected)
        self.assertEqual(self.old_master_latest_gld.name,
                         inventory.reference_do_file(selected).read_text())
        self.assertEqual(self.old_master,
                         inventory.reference_master(survey, selected))

    def test_target_master_is_not_upgraded_to_newer_raw_data(self):
        survey = self.survey(self.old_master)
        self.assertEqual(self.old_master, inventory.newest_master(survey))

    def test_target_gld_selects_matching_raw_master(self):
        survey = self.survey(self.old_gld)
        self.assertEqual(self.old_master, inventory.newest_master(survey))

    def test_explicit_master_with_no_harmonization_does_not_use_another(self):
        master = self.folder("XYZ_2030_LFS_V03_M")
        survey = self.survey(master)
        self.assertIsNone(inventory.newest_gld(survey))
        self.assertEqual(master, inventory.newest_master(survey))

    def test_explicit_gld_without_matching_raw_does_not_use_another_master(self):
        gld = self.folder("XYZ_2030_LFS_V03_M_V01_A_GLD")
        survey = self.survey(gld)
        self.assertEqual(gld, inventory.newest_gld(survey))
        self.assertIsNone(inventory.reference_master(survey, gld))
        self.assertIsNone(inventory.newest_master(survey))

    def test_explicit_master_refuses_incompatible_gld_argument(self):
        survey = self.survey(self.old_master)
        self.assertIsNone(inventory.reference_master(survey, self.new_gld))

    def test_explicit_gld_refuses_a_different_gld_argument(self):
        survey = self.survey(self.old_gld)
        self.assertIsNone(inventory.reference_master(survey, self.new_gld))

    def test_no_do_file_in_selected_gld_does_not_fall_back(self):
        for path in (self.old_gld / "Programs").iterdir():
            path.unlink()
        survey = self.survey(self.old_gld)
        selected = inventory.newest_gld(survey)
        self.assertEqual(self.old_gld, selected)
        self.assertIsNone(inventory.reference_do_file(selected))

    def test_foreign_version_child_is_not_accepted_as_its_parent_survey(self):
        for name in ("ABC_2030_LFS_V01_M", "ABC_2030_LFS_V01_M_V01_A_GLD"):
            with self.subTest(name=name):
                self.assertIsNone(inventory.resolve_survey(self.folder(name)))

    def test_malformed_version_folders_are_rejected(self):
        for name in ("XYZ_2030_LFS_V1_M", "XYZ_2030_LFS_V01_M_A_GLD",
                     "XYZ_2030_LFS_V01_M_V1_A_GLD"):
            with self.subTest(name=name):
                self.assertIsNone(inventory.resolve_survey(self.folder(name)))

    def test_root_and_country_paths_do_not_guess_a_survey(self):
        for path in (self.root, self.country, self.old_gld / "Programs"):
            with self.subTest(path=path):
                self.assertIsNone(inventory.resolve_survey(path))

    def test_alias_to_selected_gld_preserves_the_resolved_version(self):
        alias = self.root / "reference-year"
        try:
            alias.symlink_to(self.old_gld, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"Directory aliases are unavailable: {error}")
        survey = self.survey(alias)
        self.assertEqual(self.container, survey.container)
        self.assertEqual(self.old_gld, inventory.newest_gld(survey))

    def test_alias_to_country_does_not_select_a_survey(self):
        alias = self.root / "country-alias"
        try:
            alias.symlink_to(self.country, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"Directory aliases are unavailable: {error}")
        self.assertIsNone(inventory.resolve_survey(alias))


if __name__ == "__main__":
    unittest.main()
