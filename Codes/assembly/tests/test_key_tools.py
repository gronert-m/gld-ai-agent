"""Tests for the two measurements. Counts only, and no model anywhere.

The point of these tools is that they answer a key question without ever
handing a value to anything. So the first test greps every answer for the
fixture's sentinels, and the rest prove the counts are the real ones.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import assembly_fixtures as fixtures  # noqa: E402
import key_tools  # noqa: E402


class TestMeasureKey(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.survey = fixtures.build(Path(cls._tmp.name))
        cls.reader = key_tools.DatasetReader(fixtures.stata_dir(cls.survey))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def measure(self, dataset, columns):
        return key_tools.measure_key(self.reader, dataset, columns)

    def test_a_unique_key_reports_no_duplicate(self):
        found = self.measure("hh.dta", ["hhid"])
        self.assertTrue(found["unique"])
        self.assertEqual(50, found["rows"])
        self.assertEqual(50, found["distinct"])
        self.assertEqual(0, found["duplicates"])

    def test_a_key_that_is_not_unique_counts_the_repeats(self):
        found = self.measure("persons_jan.dta", ["hhid"])
        self.assertFalse(found["unique"])
        self.assertEqual(150, found["rows"])
        self.assertEqual(60, found["distinct"])
        self.assertEqual(90, found["duplicates"])

    def test_two_columns_make_the_person_file_unique(self):
        found = self.measure("persons_jan.dta", ["hhid", "pid"])
        self.assertTrue(found["unique"])
        self.assertEqual(0, found["duplicates"])

    def test_the_answer_carries_no_value_at_all(self):
        """Every field is a count, a name or a type. A leak here would
        put survey data into a model request."""
        text = json.dumps(self.measure("persons_jan.dta", ["hhid", "pid"]))
        self.assertNotIn(fixtures.SENTINEL_TEXT, text)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), text)
        self.assertNotIn("1001", text)
        self.assertEqual({"dataset", "key", "rows", "distinct", "duplicates",
                          "rows_with_a_missing_key_value", "unique",
                          "dtypes"},
                         set(self.measure("hh.dta", ["hhid"])))

    def test_a_missing_key_value_is_counted(self):
        import pandas as pd

        frame = pd.DataFrame({"hhid": [1, 2, None, 4],
                              "pid": [1, 1, 1, None]})
        found = key_tools.measure_frame(frame, ["hhid", "pid"])
        self.assertEqual(2, found["rows_with_a_missing_key_value"])

    def test_a_blank_string_counts_as_missing(self):
        """A text key delivered with "" matches nothing on a merge, and
        a count that calls it present hides the loss."""
        import pandas as pd

        frame = pd.DataFrame({"hhid": ["01", "  ", "03", ""]})
        found = key_tools.measure_frame(frame, ["hhid"])
        self.assertEqual(2, found["rows_with_a_missing_key_value"])

    def test_a_column_the_dataset_does_not_hold_is_named(self):
        with self.assertRaises(KeyError) as caught:
            self.measure("hh.dta", ["hhid", "ghost"])
        self.assertIn("ghost", str(caught.exception))

    def test_the_reader_opens_each_dataset_once(self):
        reader = key_tools.DatasetReader(fixtures.stata_dir(self.survey))
        opened = []
        real = key_tools._read_dta

        def counted(path):
            opened.append(Path(path).name)
            return real(path)

        key_tools._read_dta = counted
        try:
            key_tools.measure_key(reader, "hh.dta", ["hhid"])
            key_tools.measure_key(reader, "hh.dta", ["hhid", "psu"])
            key_tools.measure_key(reader, "hh.dta", ["psu"])
        finally:
            key_tools._read_dta = real
        self.assertEqual(["hh.dta"], opened)


class TestCompareColumns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.plain = fixtures.build(Path(cls._tmp.name))
        cls.mixed = fixtures.build_type_mismatch(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_two_columns_that_line_up_say_so(self):
        reader = key_tools.DatasetReader(fixtures.stata_dir(self.plain))
        found = key_tools.compare_columns(reader, "persons_jan.dta",
                                          "hh.dta", "hhid")
        self.assertFalse(found["one_side_is_text_and_the_other_a_number"])
        self.assertFalse(found["leading_zeros_a"])
        self.assertEqual(50, found["distinct_values_shared"])

    def test_text_against_a_number_is_named_and_the_overlap_is_shown(self):
        """The whole reason this tool exists. The raw overlap is zero and
        the merge would report every row unmatched, while the codes are
        the same on both sides."""
        stata = (self.mixed / "TYP_2026_LFS_V01_M" / "Data" / "Stata")
        reader = key_tools.DatasetReader(stata)
        found = key_tools.compare_columns(reader, "hh.dta", "persons.dta",
                                          "hhid")
        self.assertTrue(found["one_side_is_text_and_the_other_a_number"])
        self.assertTrue(found["leading_zeros_b"])
        self.assertFalse(found["leading_zeros_a"])
        self.assertEqual(5, found["leading_zero_width"])
        self.assertEqual(0, found["distinct_values_shared"])
        self.assertEqual(20, found["distinct_values_shared_as_text"])

    def test_the_answer_carries_no_value(self):
        stata = (self.mixed / "TYP_2026_LFS_V01_M" / "Data" / "Stata")
        reader = key_tools.DatasetReader(stata)
        text = json.dumps(key_tools.compare_columns(reader, "hh.dta",
                                                    "persons.dta", "hhid"))
        for value in ("1001", "01001"):
            self.assertNotIn(value, text)


if __name__ == "__main__":
    unittest.main()
