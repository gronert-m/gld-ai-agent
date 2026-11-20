"""The language list: languages.yaml must be the workbook, made by the script.

The workbook language_schema.xlsx is the source. make_languages.py turns its
sheet Language_Codes_Simple into languages.yaml. This test runs the same
conversion in memory and fails when the committed yaml differs, so a person
who changes the workbook must run the script again, and a hand edit of the
yaml fails here.

The counts and codes below come from the workbook of the naming convention
(404 languages, 401 codes). The small invented workbooks in the last class are
INVENTED, to show that the check catches a difference.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import _support  # noqa: F401  (puts the module dir on sys.path)

import yaml

import make_languages
from contracts import load_contracts


class TestTheYamlIsTheWorkbook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = make_languages.read_rows(make_languages.WORKBOOK)
        cls.text = make_languages.convert(make_languages.WORKBOOK)
        cls.data = yaml.safe_load(make_languages.LANGUAGES_YAML.read_text(encoding="utf-8"))

    def test_the_committed_yaml_equals_the_conversion(self):
        committed = make_languages.LANGUAGES_YAML.read_text(encoding="utf-8")
        self.assertEqual(
            committed, self.text,
            "languages.yaml differs from language_schema.xlsx. "
            "Run Codes/docreview/make_languages.py.")

    def test_the_sheet_has_404_languages(self):
        self.assertEqual(len(self.rows), 404)
        names = [name for entry in self.data["languages"] for name in entry["names"]]
        self.assertEqual(len(names), 404)

    def test_the_yaml_has_401_codes(self):
        codes = [entry["code"] for entry in self.data["languages"]]
        self.assertEqual(len(codes), 401)
        self.assertEqual(len(set(codes)), 401)
        for code in codes:
            self.assertIsInstance(code, str)
            self.assertRegex(code, r"^[a-z]{3}$")

    def test_a_row_with_two_codes_keeps_the_first(self):
        raw = {name: code for name, code in self.rows}
        self.assertEqual(raw["Persian"], "per/fas")
        self.assertEqual(raw["Slovak"], "slo/slk")
        self.assertEqual(raw["Welsh"], "wel/cym")
        by_code = {entry["code"]: entry for entry in self.data["languages"]}
        for kept, dropped, name in (("per", "fas", "Persian"),
                                    ("slo", "slk", "Slovak"),
                                    ("wel", "cym", "Welsh")):
            with self.subTest(code=kept):
                self.assertEqual(by_code[kept]["names"], [name])
                self.assertEqual(by_code[kept]["suffix"], f"-{kept.upper()}")
                self.assertNotIn(dropped, by_code)
        self.assertEqual(sum("/" in code for _, code in self.rows), 3)

    def test_a_shared_code_is_one_entry_with_both_names(self):
        by_code = {entry["code"]: entry for entry in self.data["languages"]}
        self.assertEqual(by_code["bin"]["names"], ["Bini", "Edo"])
        self.assertEqual(by_code["nde"]["names"], ["Ndebele, North", "North Ndebele"])
        self.assertEqual(by_code["nbl"]["names"], ["Ndebele, South", "South Ndebele"])

    def test_the_suffix_is_the_uppercase_code(self):
        for entry in self.data["languages"]:
            with self.subTest(code=entry["code"]):
                self.assertEqual(entry["suffix"], "-" + entry["code"].upper())
        by_code = {entry["code"]: entry for entry in self.data["languages"]}
        self.assertEqual(by_code["eng"]["suffix"], "-ENG")
        self.assertEqual(by_code["mon"]["suffix"], "-MON")

    def test_the_contracts_load_the_list(self):
        contracts = load_contracts()
        self.assertEqual(contracts.language_count(), 401)
        self.assertEqual(contracts.language_suffix("eng"), "-ENG")
        self.assertEqual(contracts.version_of("languages"), make_languages.VERSION)


class TestTheCheckCatchesADifference(unittest.TestCase):
    """The other direction: a changed workbook or a hand edit must fail."""

    def _workbook(self, folder: Path, rows: list[tuple[str, str]]) -> Path:
        import openpyxl  # noqa: PLC0415

        book = openpyxl.Workbook()
        sheet = book.active
        sheet.title = make_languages.SHEET
        sheet.append([make_languages.NAME_HEADER, make_languages.CODE_HEADER])
        for row in rows:
            sheet.append(list(row))
        path = folder / "invented.xlsx"
        book.save(path)
        return path

    def test_a_new_row_in_the_workbook_changes_the_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = self._workbook(Path(tmp), [("English", "eng")])
            text_one = make_languages.convert(one)
            two = self._workbook(Path(tmp), [("English", "eng"), ("Mongolian", "mon")])
            self.assertNotEqual(text_one, make_languages.convert(two))

    def test_check_mode_fails_on_a_hand_edit_and_passes_on_the_made_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            book = self._workbook(folder, [("English", "eng"), ("Persian", "per/fas")])
            out = folder / "languages.yaml"
            self.assertEqual(make_languages.main(["--workbook", str(book), "--out", str(out)]), 0)
            self.assertEqual(
                make_languages.main(["--workbook", str(book), "--out", str(out), "--check"]), 0)
            out.write_text(out.read_text(encoding="utf-8").replace("-PER", "-FAS"),
                           encoding="utf-8")
            self.assertEqual(
                make_languages.main(["--workbook", str(book), "--out", str(out), "--check"]), 1)

    def test_a_code_that_is_not_three_letters_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = self._workbook(Path(tmp), [("English", "en")])
            with self.assertRaises(make_languages.LanguageListError):
                make_languages.convert(book)


if __name__ == "__main__":
    unittest.main()
