"""Exact source lineage for the dataset that assembly.do saves."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import column_lineage as lineage  # noqa: E402


def contributor(dataset: str, variable: str) -> dict[str, str]:
    return {"dataset": dataset, "variable": variable}


class ExactColumnLineageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = {
            "master": "persons_jan.dta",
            "steps": [
                {"n": 1, "operation": "append",
                 "input": "persons_feb.dta",
                 "left_key": ["hhid", "pid", "month"],
                 "right_key": ["hhid", "pid", "month"]},
                {"n": 2, "operation": "merge", "input": "household.dta",
                 "left_key": ["hhid"], "right_key": ["house_id"],
                 "using_columns_dropped": ["hhid"],
                 "columns_in_both": ["weight"],
                 "columns_not_filled": [
                     {"column": "sex", "dtype_master": "byte",
                      "dtype_using": "str1"}],
                 "keep": [1, 2, 3]},
            ],
            "left_out": [{"dataset": "unused.dta"}],
            "no_join": [{"dataset": "orphan.dta"}],
        }
        self.inventory = {
            "persons_jan.dta": ["hhid", "pid", "month", "sex", "weight"],
            "persons_feb.dta": ["hhid", "pid", "month", "sex", "weight",
                                "feb_only"],
            "household.dta": ["house_id", "hhid", "sex", "weight", "region"],
            # Same names in files outside the executable plan are irrelevant.
            "unused.dta": ["region", "unused_only"],
            "orphan.dta": ["sex", "orphan_only"],
        }
        self.final = ["hhid", "pid", "month", "sex", "weight",
                      "feb_only", "region"]

    def test_master_append_merge_and_exact_exclusions(self):
        found = lineage.build_column_lineage(
            self.plan, self.inventory, self.final)

        self.assertEqual([
            contributor("persons_jan.dta", "hhid"),
            contributor("persons_feb.dta", "hhid"),
            contributor("household.dta", "house_id"),
        ], found["hhid"])
        self.assertEqual([
            contributor("persons_jan.dta", "sex"),
            contributor("persons_feb.dta", "sex"),
        ], found["sex"])
        self.assertEqual([
            contributor("persons_jan.dta", "weight"),
            contributor("persons_feb.dta", "weight"),
            contributor("household.dta", "weight"),
        ], found["weight"])
        self.assertEqual([contributor("household.dta", "region")],
                         found["region"])
        text = repr(found)
        self.assertNotIn("unused.dta", text)
        self.assertNotIn("orphan.dta", text)
        self.assertNotIn("household.dta', 'variable': 'hhid", text)
        self.assertNotIn("household.dta', 'variable': 'sex", text)

    def test_shared_using_column_is_not_a_contributor_when_merge2_is_dropped(self):
        self.plan["steps"][1]["keep"] = [1, 3]
        found = lineage.build_column_lineage(
            self.plan, self.inventory, self.final)
        self.assertEqual([
            contributor("persons_jan.dta", "weight"),
            contributor("persons_feb.dta", "weight"),
        ], found["weight"])
        # A right key is still an exact documented counterpart of the final
        # key, even when using-only rows are dropped.
        self.assertIn(contributor("household.dta", "house_id"),
                      found["hhid"])

    def test_profile_rows_and_explicit_execution_mapping_are_supported(self):
        plan = {"master": "source.dta", "steps": []}
        rows = [
            {"source_dataset": "source.dta", "execution_variable": "_v1",
             "variable": "1 original heading"},
            {"source_dataset": "source.dta", "variable": "age"},
        ]
        found = lineage.build_column_lineage(plan, rows, ["age", "_v1"])
        self.assertEqual([contributor("source.dta", "1 original heading")],
                         found["_v1"])
        self.assertEqual([contributor("source.dta", "age")], found["age"])

    def test_output_is_stable_when_final_columns_arrive_in_another_order(self):
        first = lineage.build_column_lineage(
            self.plan, self.inventory, list(reversed(self.final)))
        second = lineage.build_column_lineage(
            self.plan, self.inventory, self.final)
        self.assertEqual(first, second)
        self.assertEqual(sorted(self.final), list(first))

    def test_type_fix_keeps_column_lineage_but_marks_codes_transformed(self):
        self.plan["steps"][1]["fixes"] = [{
            "column": "hhid", "type_mismatch": True,
            "leading_zero_mismatch": True, "width": 5,
        }]
        found = lineage.build_column_lineage(
            self.plan, self.inventory, self.final)
        self.assertEqual([
            {**contributor("persons_jan.dta", "hhid"),
             "value_identity": "transformed"},
            {**contributor("persons_feb.dta", "hhid"),
             "value_identity": "transformed"},
            {**contributor("household.dta", "house_id"),
             "value_identity": "transformed"},
        ], found["hhid"])


class ColumnLineageRefusals(unittest.TestCase):
    def test_conflicting_inventory_mapping_is_reported_and_strict_api_refuses(self):
        rows = [
            {"source_dataset": "one.dta", "execution_variable": "x",
             "source_variable": "raw_x"},
            {"source_dataset": "one.dta", "execution_variable": "x",
             "source_variable": "other_x"},
        ]
        result = lineage.inspect_column_lineage(
            {"master": "one.dta", "steps": []}, rows, ["x"])
        self.assertIn("conflicting_source_mapping",
                      {issue.code for issue in result.issues})
        with self.assertRaises(lineage.ColumnLineageError) as caught:
            lineage.build_column_lineage(
                {"master": "one.dta", "steps": []}, rows, ["x"])
        self.assertEqual(result.issues, caught.exception.issues)

    def test_rename_collision_is_refused(self):
        plan = {
            "master": "master.dta",
            "steps": [{"operation": "merge", "input": "using.dta",
                       "left_key": ["hhid"], "right_key": ["house_id"]}],
        }
        result = lineage.inspect_column_lineage(
            plan,
            {"master.dta": ["hhid"],
             "using.dta": ["house_id", "hhid"]},
            ["hhid"])
        self.assertIn("rename_target_conflict",
                      {issue.code for issue in result.issues})

    def test_undeclared_shared_column_is_refused(self):
        plan = {
            "master": "master.dta",
            "steps": [{"operation": "merge", "input": "using.dta",
                       "left_key": ["id"], "right_key": ["id"]}],
        }
        result = lineage.inspect_column_lineage(
            plan,
            {"master.dta": ["id", "weight"],
             "using.dta": ["id", "weight"]},
            ["id", "weight"])
        self.assertIn("undeclared_shared_column",
                      {issue.code for issue in result.issues})

    def test_missing_or_extra_final_columns_are_refused(self):
        result = lineage.inspect_column_lineage(
            {"master": "master.dta", "steps": []},
            {"master.dta": ["id", "age"]},
            ["id", "invented"])
        self.assertEqual(
            {"source_column_missing_from_final", "unexplained_final_column"},
            {issue.code for issue in result.issues})

    def test_only_exact_dataset_identity_is_used(self):
        result = lineage.inspect_column_lineage(
            {"master": "folder/master.dta", "steps": []},
            {"master.dta": ["id"]}, ["id"])
        self.assertEqual(
            {"missing_included_inventory", "unexplained_final_column"},
            {issue.code for issue in result.issues})


if __name__ == "__main__":
    unittest.main()
