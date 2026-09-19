"""The rule that says when a category label is not a label.

A label that repeats its own value must count as MISSING. A real label
must keep counting as present. Both directions are tested here, on the
rule itself and on a real Stata file the test writes.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import category_labels  # noqa: E402
import completeness  # noqa: E402
import python_profiles as pp  # noqa: E402


class TestTheRule(unittest.TestCase):
    def test_the_same_text_is_not_a_label(self) -> None:
        self.assertTrue(category_labels.is_value_as_label("01", "01"))

    def test_white_space_at_the_ends_is_ignored(self) -> None:
        self.assertTrue(category_labels.is_value_as_label("01", "  01 "))

    def test_capitals_are_ignored(self) -> None:
        self.assertTrue(category_labels.is_value_as_label("M", "m"))

    def test_a_leading_zero_difference_still_counts_as_equal(self) -> None:
        self.assertTrue(category_labels.is_value_as_label("01", "1"))
        self.assertTrue(category_labels.is_value_as_label(1, "01"))

    def test_a_trailing_zero_difference_still_counts_as_equal(self) -> None:
        self.assertTrue(category_labels.is_value_as_label(1.0, "1"))

    def test_a_real_label_is_a_label(self) -> None:
        self.assertFalse(category_labels.is_value_as_label("01", "Primary"))
        self.assertFalse(category_labels.is_value_as_label(1, "Male"))

    def test_a_label_that_starts_with_its_code_is_a_label(self) -> None:
        self.assertFalse(category_labels.is_value_as_label("01", "01 Primary"))

    def test_an_empty_label_is_left_alone(self) -> None:
        self.assertFalse(category_labels.is_value_as_label("01", ""))
        self.assertFalse(category_labels.is_value_as_label("01", None))

    def test_keep_real_labels_drops_only_the_repeats(self) -> None:
        kept = category_labels.keep_real_labels(
            {1: "01", 2: "2", 3: "Tertiary", 4: "None"})
        self.assertEqual({3: "Tertiary", 4: "None"}, kept)


class TestOnARealStataFile(unittest.TestCase):
    """One written .dta, read back through the profiler and the check."""

    @classmethod
    def setUpClass(cls) -> None:
        import pandas as pd
        import pyreadstat

        cls.tmp = Path(tempfile.mkdtemp())
        cls.survey = cls.tmp / "XXX_2024_LFS"
        stata_dir = cls.survey / "Data" / "Stata"
        stata_dir.mkdir(parents=True)
        cls.dataset = stata_dir / "codes.dta"
        frame = pd.DataFrame({"educ": ["01", "02", "01", "03"],
                              "grade": [1, 2, 1, 3],
                              "sex": [1, 2, 1, 2]})
        pyreadstat.write_dta(
            frame, str(cls.dataset),
            column_labels=["Education level", "Grade reached",
                           "Sex of the person"],
            variable_value_labels={
                # 1 and 2 carry their own code back as a label; 3 carries
                # a real one.
                "grade": {1: "01", 2: "2", 3: "Tertiary"},
                "sex": {1: "Male", 2: "Female"}})
        cls.frame, cls.meta = pp.read_dta(cls.dataset)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def rows_for(self, variable: str) -> dict:
        rows = pp.categorical_rows_for_variable(
            self.frame[variable], self.meta, variable, self.dataset.name)
        return {row["raw_value"]: row["value_label"] for row in rows}

    def test_a_string_coded_category_has_no_label(self) -> None:
        self.assertEqual({"01": "", "02": "", "03": ""},
                         self.rows_for("educ"))

    def test_a_code_labelled_with_its_own_code_reads_as_missing(self) -> None:
        self.assertEqual({"1.0": "", "2.0": "", "3.0": "Tertiary"},
                         self.rows_for("grade"))

    def test_real_value_labels_are_unchanged(self) -> None:
        self.assertEqual({"1.0": "Male", "2.0": "Female"},
                         self.rows_for("sex"))

    def test_the_check_counts_the_repeats_as_unlabelled(self) -> None:
        summary = completeness.check(self.survey, self.dataset)
        records = {r["variable"]: r for r in summary["variables"]}
        self.assertEqual([1, 2], records["grade"]["unlabelled_values"])
        self.assertEqual({"3": "Tertiary"}, records["grade"]["value_labels"])
        self.assertEqual(completeness.STATUS_PARTIAL_VALUE_LABELS,
                         records["grade"]["status"])

    def test_the_check_leaves_a_real_label_set_complete(self) -> None:
        summary = completeness.check(self.survey, self.dataset)
        records = {r["variable"]: r for r in summary["variables"]}
        self.assertEqual(completeness.STATUS_COMPLETE,
                         records["sex"]["status"])
        self.assertEqual({"1": "Male", "2": "Female"},
                         records["sex"]["value_labels"])


if __name__ == "__main__":
    unittest.main()
