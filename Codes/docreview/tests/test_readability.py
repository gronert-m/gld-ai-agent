from __future__ import annotations

import unittest

import _support
_support.ensure_fixtures()

import readability
from contracts import load_contracts

DOC = _support.DOC_DIR


class TestReadability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()

    def test_machine_readable(self):
        self.assertEqual(readability.rate(DOC / "GEO_2024_LFS_household_questionnaire.pdf"), "machine_readable")
        self.assertEqual(readability.rate(DOC / "GEO_2024_LFS_annual_report_2024.pdf"), "machine_readable")

    def test_image_scan(self):
        self.assertEqual(readability.rate(DOC / "scanned_form.pdf"), "image_scan")

    def test_corrupted(self):
        self.assertEqual(readability.rate(DOC / "broken.pdf"), "corrupted")

    def test_encrypted(self):
        self.assertEqual(readability.rate(DOC / "encrypted.pdf"), "encrypted")

    def test_empty(self):
        self.assertEqual(readability.rate(DOC / "empty.pdf"), "empty")

    def test_unsupported(self):
        self.assertEqual(readability.rate(DOC / "notes.xyz"), "unsupported")

    def test_unreadable_set_recognized(self):
        for name in ("broken.pdf", "encrypted.pdf", "empty.pdf", "notes.xyz"):
            status = readability.rate(DOC / name)
            self.assertTrue(self.contracts.is_unreadable_status(status), f"{name} -> {status}")


if __name__ == "__main__":
    unittest.main()
