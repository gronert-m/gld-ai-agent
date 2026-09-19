#!/usr/bin/env python3
"""Python profile classification and source preservation.

CHANGED (2026-09-18, no workbook). TestTheTwinBuild (11 tests of
build_profiles.build and the workbook it published) and
test_the_final_sort_orders_codes_as_strings (write_categorical_csv) are
gone with the workbook step. The historical Stata statistics comparison
lives in Codes/readiness/tests/test_variable_profile.py now. All tests
run without launching Stata.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import python_profiles as pp  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
RICH = FIXTURES / "dta" / "A" / "B_upper.dta"


class TestTextRendering(unittest.TestCase):
    """The CSV text Stata writes, reproduced digit for digit."""

    def test_doubles_render_like_export_delimited(self) -> None:
        self.assertEqual("150", pp.g16(150.0))
        self.assertEqual("46.70666666666666", pp.g16(7006 / 150))
        self.assertEqual("2168.253333333334", pp.g16(325238 / 150))

    def test_the_leading_zero_is_dropped(self) -> None:
        """Stata writes .5, not 0.5, in exports and in %g. Verified
        against a real export delimited of a 0/1 mean."""
        self.assertEqual(".5", pp.g16(0.5))
        self.assertEqual("-.5", pp.g16(-0.5))

    def test_missing_is_an_empty_field(self) -> None:
        self.assertEqual("", pp.g16(None))
        self.assertEqual("", pp.g16(float("nan")))



class TestClassification(unittest.TestCase):
    """Every branch of the cascade, on the committed rich fixture."""

    @classmethod
    def setUpClass(cls) -> None:
        rows = pp.profile_dataset(RICH, "B_upper.dta")
        cls.by_var = {row["variable"]: row for row in rows}

    def expect(self, variable: str, rule: str, flag: str = "none") -> dict:
        row = self.by_var[variable]
        self.assertEqual(rule, row["rule_based_type"], row)
        self.assertEqual(flag, row["review_flag"], row)
        return row

    def test_string_id(self) -> None:
        self.expect("hhid", "string_id")

    def test_numeric_id_by_name(self) -> None:
        self.expect("pid", "numeric_id")

    def test_numeric_id_by_uniqueness_is_flagged(self) -> None:
        self.expect("serialnum", "numeric_id", "check_unique_numeric")

    def test_categorical_with_value_label(self) -> None:
        self.expect("sex", "categorical")
        self.expect("region", "categorical")

    def test_categorical_without_value_label(self) -> None:
        self.expect("answer", "categorical")

    def test_fractional_binary(self) -> None:
        row = self.expect("halfbin", "binary")
        self.assertEqual(0.5, row["min"])
        self.assertEqual(1.5, row["max"])

    def test_high_cardinality_integer_is_continuous_and_flagged(
            self) -> None:
        self.expect("age", "continuous",
                    "check_high_cardinality_integer")

    def test_fractional_continuous_is_not_flagged(self) -> None:
        self.expect("wage", "continuous")

    def test_all_missing(self) -> None:
        row = self.expect("allmiss", "all_missing")
        self.assertEqual(0.0, row["nonmissing"])
        self.assertIsNone(row["mean"])

    def test_special_missings_count_as_missing(self) -> None:
        """.a and .b are missing to Stata's missing(); pyreadstat's
        default read agrees. 24 obs, one ., one .a, one .b."""
        row = self.expect("specmiss", "binary")
        self.assertEqual(21.0, row["nonmissing"])
        self.assertEqual(3.0, row["missing"])

    def test_constant_has_no_mean_min_max(self) -> None:
        row = self.expect("quarter", "constant")
        self.assertIsNone(row["mean"])
        self.assertIsNone(row["min"])
        self.assertIsNone(row["max"])

    def test_text_string_is_flagged(self) -> None:
        self.expect("comment", "text_string", "check_text_string")

    def test_binary_string(self) -> None:
        self.expect("yesno", "binary_string")

    def test_categorical_string(self) -> None:
        self.expect("longcat", "categorical_string")

    def test_storage_types_match_stata_type(self) -> None:
        """pyreadstat's storage width is one MORE than Stata's str
        width; the mapping subtracts the terminator byte."""
        expected = {"hhid": "str5", "pid": "long", "serialnum": "int",
                    "sex": "byte", "halfbin": "float", "wage": "double",
                    "longcat": "str100"}
        for variable, stype in expected.items():
            self.assertEqual(stype,
                             self.by_var[variable]["storage_type"])

    def test_the_mean_renders_to_the_stata_digits(self) -> None:
        """wage is sum(1000 + 17n)/3 over n=1..24; the CSV text must
        carry Stata's 16 significant digits, not Python repr's 17."""
        row = self.by_var["wage"]
        total = sum((1000 + 17 * n) / 3 for n in range(1, 25))
        self.assertEqual(pp.g16(total / 24), pp.g16(row["mean"]))


class TestCategoricalRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        frame, meta = pp.read_dta(RICH)
        cls.frame, cls.meta = frame, meta

    def rows_for(self, variable: str) -> list[dict]:
        return pp.categorical_rows_for_variable(
            self.frame[variable], self.meta, variable, "B_upper.dta")

    def test_an_unlabeled_code_under_a_label_set_decodes_blank(
            self) -> None:
        """sexlbl labels 1 and 2; observed code 3 decodes to the empty
        string, which is NOT the same as repeating the code."""
        by_value = {r["raw_value"]: r["value_label"]
                    for r in self.rows_for("sex")}
        self.assertEqual({"1.0": "Male", "2.0": "Female", "3.0": ""}, by_value)

    def test_no_label_set_leaves_labels_missing(self) -> None:
        by_value = {r["raw_value"]: r["value_label"]
                    for r in self.rows_for("answer")}
        self.assertEqual({"1.0": "", "2.0": "", "4.0": ""}, by_value)

    def test_fractional_codes_keep_round_trip_text(self) -> None:
        values = sorted(r["raw_value"] for r in self.rows_for("halfbin"))
        self.assertEqual(["0.5", "1.5"], values)

    def test_quotes_remain_exact(self) -> None:
        values = {r["raw_value"] for r in self.rows_for("yesno")}
        self.assertEqual({"yes", 'said "no"'}, values)

    def test_long_string_raw_value_is_complete(self) -> None:
        """A 100-character string value reaches the row whole.

        The assertion reads raw_value. It used to read value_label,
        because the label was a copy of the value. The profiler no
        longer copies a value into its label, so the label is blank and
        only raw_value can carry this evidence.
        """
        values = [r["raw_value"] for r in self.rows_for("longcat")]
        self.assertTrue(any(len(v) == 100 for v in values))

    def test_a_string_category_has_no_label_of_its_own_value(self) -> None:
        """The value is not a label. A string category with no label in
        the file reads as unlabelled."""
        labels = {r["value_label"] for r in self.rows_for("yesno")}
        self.assertEqual({""}, labels)

    def test_a_long_value_label_is_complete(self) -> None:
        rows = {r["raw_value"]: r for r in self.rows_for("region")}
        self.assertEqual(self.meta.variable_value_labels["region"][13], rows["13.0"]["value_label"])


class TestMeanAccumulation(unittest.TestCase):
    def test_the_sum_is_sequential_not_pairwise(self) -> None:
        """The declared order is left to right in doubles. This input
        distinguishes sequential from pairwise summation."""
        values = [1e16, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]
        sequential = 0.0
        for value in values:
            sequential += value
        self.assertEqual(sequential, pp._sequential_sum(values))


if __name__ == "__main__":
    unittest.main(verbosity=2)
