from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()

import intake
from contracts import load_contracts


class TestFolderParser(unittest.TestCase):
    def test_master(self):
        self.assertEqual(
            intake.parse_folder_name("GEO_2024_LFS_V01_M"),
            ("GEO_2024_LFS", "master"),
        )

    def test_harmonized(self):
        self.assertEqual(
            intake.parse_folder_name("GEO_2024_LFS_V01_M_V01_A_GLD"),
            ("GEO_2024_LFS", "harmonized"),
        )

    def test_no_match(self):
        self.assertEqual(intake.parse_folder_name("not a survey folder"), (None, None))


class TestScan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()
        cls.manifest = intake.scan(_support.DOC_DIR, cls.contracts.readme_filename())

    def test_intake_file_count(self):
        # The enumerated fixture cases require 13 files: case 7 needs TWO files
        # to create a duplicate collision. See QUESTIONS.md (the spec's "12" is a
        # miscount of the same enumerated set).
        self.assertEqual(len(self.manifest.files), 13)

    def test_survey_identity(self):
        self.assertEqual(self.manifest.survey_id, "GEO_2024_LFS")
        self.assertTrue(self.manifest.survey_identifier_ok)
        self.assertEqual(self.manifest.folder_context, "master")

    def test_files_sorted_and_direct_only(self):
        names = [f.name for f in self.manifest.files]
        self.assertEqual(names, sorted(names))
        # Subfolder files must NOT be in the intake set.
        self.assertNotIn("Where is this data from - ReadMe.txt", names)
        self.assertNotIn("GEO_2024_LFS_ISCO-2008-OccupationCodes.pdf", names)

    def test_file_record_fields(self):
        rec = self.manifest.files[0]
        self.assertTrue(rec.name and rec.sha256 and rec.path)
        self.assertGreaterEqual(rec.size, 0)
        self.assertTrue(rec.ext.startswith(".") or rec.ext == "")

    def test_readme_present(self):
        self.assertTrue(self.manifest.readme_present)

    def test_subfolder_target_present(self):
        tech = self.manifest.subfolder_files["Doc/Technical"]
        self.assertIn("GEO_2024_LFS_ISCO-2008-OccupationCodes.pdf", tech)
        self.assertIn("Where is this data from - ReadMe.txt", tech)

    def test_bad_parent_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = _support.copy_survey_with_parent(Path(tmp), "not_a_survey_folder")
            manifest = intake.scan(doc, self.contracts.readme_filename())
            self.assertFalse(manifest.survey_identifier_ok)
            self.assertIsNone(manifest.survey_id)


if __name__ == "__main__":
    unittest.main()
