#!/usr/bin/env python3
"""Python profile classification, source preservation, and default execution.

The historical Stata statistics comparison lives in test_engine_equivalence.py.
All tests run without launching Stata.
"""
from __future__ import annotations

import math
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import build_profiles as bp  # noqa: E402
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

    def test_string_label_lookup_preserves_whitespace_identity(self) -> None:
        meta = types.SimpleNamespace(
            readstat_variable_types={"code": "string"},
            column_names_to_labels={"code": "Response code"},
            variable_value_labels={
                "code": {"M": "No leading space", " M": "Leading space"}
            },
        )
        rows = pp.categorical_rows_for_variable(
            ["M", " M", "M", " M"], meta, "code", "survey.dta"
        )
        self.assertEqual(
            {"M": "No leading space", " M": "Leading space"},
            {row["raw_value"]: row["value_label"] for row in rows},
        )

    def test_a_string_category_has_no_label_of_its_own_value(self) -> None:
        """The value is not a label. A string category with no label in
        the file reads as unlabelled."""
        labels = {r["value_label"] for r in self.rows_for("yesno")}
        self.assertEqual({""}, labels)

    def test_a_long_value_label_is_complete(self) -> None:
        rows = {r["raw_value"]: r for r in self.rows_for("region")}
        self.assertEqual(self.meta.variable_value_labels["region"][13], rows["13.0"]["value_label"])

    def test_the_final_sort_orders_codes_as_strings(self) -> None:
        rows = [{"source_dataset": "d", "variable": "v",
                 "variable_label": "", "raw_value": v,
                 "value_label": v, "n_obs": 1.0, "value_kind": "string"}
                for v in ("2", "10", "1", "11")]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cat.csv"
            pp.write_categorical_csv(rows, out)
            body = out.read_text(encoding="utf-8").splitlines()[1:]
        self.assertEqual(["1", "10", "11", "2"],
                         [line.split(",")[3] for line in body])


class TestTheTwinBuild(unittest.TestCase):
    """bp.build with engine='python', end to end on the fixtures."""

    def make_survey(self, letter: str, name: str) -> tuple[Path, Path]:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        survey = tmp / name
        stata_dir = survey / "Data" / "Stata"
        stata_dir.mkdir(parents=True)
        for dta in sorted((FIXTURES / "dta" / letter).glob("*.dta")):
            shutil.copy2(dta, stata_dir / dta.name)
        return survey, tmp / "out"

    def test_the_default_engine_is_python(self) -> None:
        """All ordinary callers build without discovering or launching Stata."""
        survey, out = self.make_survey("A", "TWINFIX_2021_LFS")
        result = bp.build(survey, out, "")
        self.assertEqual("built", result["status"], result["reason"])
        self.assertEqual("python", result["engine"])

    def test_an_unknown_engine_is_refused(self) -> None:
        survey, out = self.make_survey("A", "TWINFIX_2021_LFS")
        result = bp.build(survey, out, "", engine="excel")
        self.assertEqual("failed", result["status"])
        self.assertIn("engine", result["reason"])

    def test_auto_without_stata_builds_with_the_twin(self) -> None:
        survey, out = self.make_survey("A", "TWINFIX_2021_LFS")
        result = bp.build(survey, out, "", engine="auto")
        self.assertEqual("built", result["status"], result["reason"])
        self.assertEqual("python", result["engine"])
        self.assertTrue(Path(result["workbook"]).is_file())

    def test_auto_with_stata_still_uses_python(self) -> None:
        """Installed Stata does not change the profiling engine."""
        survey, out = self.make_survey("A", "TWINFIX_2021_LFS")
        calls = []

        def runner(cmd, **kwargs):
            calls.append(cmd)
            import types
            return types.SimpleNamespace(returncode=0)
        result = bp.build(survey, out, "/somewhere/stata-mp",
                          runner=runner, engine="auto")
        self.assertEqual("python", result["engine"])
        self.assertEqual("built", result["status"], result["reason"])
        self.assertEqual([], calls)

    def test_the_result_dict_keeps_its_shape(self) -> None:
        """run_harmonization_prep prints from these keys; the twin
        must fill the same ones."""
        survey, out = self.make_survey("A", "TWINFIX_2021_LFS")
        result = bp.build(survey, out, "", engine="python")
        for key in ("status", "workbook", "returncode", "reason", "log",
                    "engine", "datasets"):
            self.assertIn(key, result)
        self.assertIsNone(result["returncode"])
        self.assertTrue(Path(result["log"]).is_file())

    def output_alias(self, durable):
        durable.mkdir(parents=True, exist_ok=True)
        alias = durable.with_name("temporary-output-alias")
        try:
            alias.symlink_to(durable, target_is_directory=True)
        except OSError:
            self.skipTest("Directory aliases are unavailable on this test host")
        return alias

    def test_public_result_paths_and_saved_log_survive_alias_removal(self):
        survey, durable = self.make_survey("A", "TWINFIX_2021_LFS")
        alias = self.output_alias(durable)
        result = bp.build(survey, alias, durable_out_root=durable)
        self.assertEqual("built", result["status"], result["reason"])
        alias.unlink()
        for field in ("workbook", "log", "receipt"):
            self.assertTrue(Path(result[field]).is_relative_to(durable))
            self.assertTrue(Path(result[field]).is_file(), result[field])
        log = Path(result["log"]).read_text()
        self.assertNotIn(str(alias), log)
        self.assertIn(str(durable), log)
        self.assertIn("Done. Workbook:", log)
        self.assertNotIn(str(alias), Path(result["receipt"]).read_text())

    def test_failed_child_stdout_and_errors_keep_durable_locations_after_cleanup(self):
        survey, durable = self.make_survey("A", "TWINFIX_2021_LFS")
        for raises in (False, True):
            with self.subTest(raises=raises):
                alias = self.output_alias(durable)
                def failed_child(python_exe, script, arguments, log_lines):
                    self.assertTrue(script.is_relative_to(alias))
                    log_lines.append("Child output: " + str(script))
                    message = "Could not build " + repr(str(script.parent / "review.xlsx"))
                    if raises:
                        raise OSError(message)
                    return message
                with mock.patch.object(pp, "_run_script", side_effect=failed_child):
                    result = bp.build(survey, alias, durable_out_root=durable)
                self.assertEqual("failed", result["status"])
                alias.unlink()
                self.assertTrue(Path(result["log"]).is_file())
                self.assertNotIn(str(alias), result["reason"])
                self.assertIn(str(durable), result["reason"])
                log = Path(result["log"]).read_text()
                self.assertNotIn(str(alias), log)
                self.assertIn("Child output: " + str(durable), log)
                self.assertIn("FAILED:", log)

    def test_a_survey_with_no_categoricals_gets_an_empty_sheet(self) -> None:
        """An empty categorical result is valid when all variables are other kinds."""
        survey, out = self.make_survey("C", "TWINC_2023_TEST")
        result = bp.build(survey, out, "", engine="python")
        from openpyxl import load_workbook
        self.assertEqual("built", result["status"], result["reason"])
        book = load_workbook(result["workbook"])
        self.addCleanup(book.close)
        self.assertEqual(1, book["categorical_values"].max_row)

    def test_numeric_code_cells_are_lossless_text_with_explicit_kind(
            self) -> None:
        """One string categorical anywhere turns the whole raw_value
        column into text; fixture B has none, so the codes must be
        int cells, as in the live workbook."""
        from openpyxl import load_workbook
        survey, out = self.make_survey("B", "TWINB_2022_TEST")
        result = bp.build(survey, out, "", engine="python")
        self.assertEqual("built", result["status"], result["reason"])
        sheet = load_workbook(result["workbook"])["categorical_values"]
        codes = [row[3].value for row in sheet.iter_rows(min_row=2)]
        self.assertTrue(codes)
        self.assertTrue(all(isinstance(code, str) for code in codes),
                        codes)

    def test_no_candidates_keeps_the_degraded_column_order(self) -> None:
        """With no strong or moderate candidate the profile sheet
        keeps the 16 postfile columns in postfile order and appends
        the 8 hint columns after review_flag."""
        from openpyxl import load_workbook
        survey, out = self.make_survey("D", "TWIND_2024_TEST")
        result = bp.build(survey, out, "", engine="python")
        self.assertEqual("built", result["status"], result["reason"])
        sheet = load_workbook(result["workbook"])["raw_variable_profile"]
        header = [cell.value for cell in next(sheet.iter_rows())]
        self.assertEqual(pp.PROFILE_COLUMNS, header[:16])
        self.assertEqual("review_flag", header[15])
        self.assertEqual(["harmonizer_note", "label_source"], header[-2:])

    def test_the_workbook_carries_its_verified_build_marker(self) -> None:
        from openpyxl import load_workbook
        survey, out = self.make_survey("B", "TWINB_2022_TEST")
        result = bp.build(survey, out, "", engine="python")
        book = load_workbook(result["workbook"], read_only=True)
        self.addCleanup(book.close)
        self.assertEqual(
            ["instructions", "column_dictionary", "raw_variable_profile",
             "categorical_values", pp.BUILD_MARKER_SHEET],
            book.sheetnames,
        )
        marker = book[pp.BUILD_MARKER_SHEET]
        self.assertEqual("veryHidden", marker.sheet_state)
        self.assertEqual(
            [("key", "value"), ("schema_version", "1"),
             ("build_id", result["build_id"])],
            list(marker.values),
        )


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
