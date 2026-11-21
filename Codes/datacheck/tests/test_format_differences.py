#!/usr/bin/env python3
"""Tests for the check of the formats that disagree (format_differences.py).

Code reads both files of a pair that data-check calls "disagrees" and
explains three small kinds of difference: a type only, leading zeros and
spaces at the end. Each test checks one direction: a small difference
makes a pair negligible, and one other value makes the pair a review.

Each dataset, file name, column name and value in these tests is INVENTED.
The files are small .dta and .csv files that each test writes in a
temporary folder. No test needs Stata, a model or a network.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import data_check  # noqa: E402
import format_differences as fd  # noqa: E402

# INVENTED values. Each one is long and odd, so a test can look for it in
# a result and not find a count by chance.
NAMES = ["Ruvolaxen", "Kesteralim", "Ombrinvoq"]
WAGES = [1500.75, 2250.5, 3100.25]
WRONG_WAGE = 9876.125
AGES = [47, 58, 69]


def survey(root: Path) -> tuple[Path, Path, Path]:
    """An INVENTED survey folder: (the survey, Data/Original, Data/Stata)."""
    folder = Path(root) / "INV_2024_LFS"
    master = folder / "INV_2024_LFS_V01_M"
    original = master / "Data" / "Original"
    stata = master / "Data" / "Stata"
    for path in (original, stata, folder / "INV_2024_LFS_V01_M_V01_A_GLD"
                 / "Work"):
        path.mkdir(parents=True, exist_ok=True)
    return folder, original, stata


def write_dta(path: Path, columns: dict) -> None:
    pd.DataFrame(columns).to_stata(path, write_index=False)


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    lines = [",".join(header)] + [",".join(str(cell) for cell in row)
                                  for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def report_of(folder: Path, root: Path) -> dict:
    return data_check.run_data_check(folder, metadata_dir_override=root / "meta")


def by_dataset(results: list[fd.PairDifference]) -> dict[str, fd.PairDifference]:
    return {result.dataset: result for result in results}


class Folder(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)
        self.folder, self.original, self.stata = survey(self.root)


class TestTheSmallKinds(Folder):
    def test_the_text_018_against_the_number_18_is_negligible(self):
        write_dta(self.stata / "pid.dta",
                  {"pid": ["018", "019", "020"], "age": AGES})
        write_csv(self.original / "pid.csv", ["pid", "age"],
                  [[18, AGES[0]], [19, AGES[1]], [20, AGES[2]]])
        report = report_of(self.folder, self.root)
        self.assertEqual("disagrees", report["names"][0]["comparisons"][0]
                         ["verdict"])
        [result] = fd.examine(report)
        self.assertEqual(fd.NEGLIGIBLE, result.status)
        self.assertTrue(result.negligible)
        self.assertEqual({fd.TYPE: {"columns": 1, "rows": 3},
                          fd.LEADING_ZEROS: {"columns": 1, "rows": 3}},
                         result.small)
        self.assertEqual({}, result.left)
        [column] = result.columns
        self.assertEqual(("pid", fd.TEXT, fd.NUMBER, 3),
                         (column.name_a, column.type_a, column.type_b,
                          column.rows))

    def test_text_with_spaces_at_the_end_is_negligible(self):
        write_dta(self.stata / "names.dta", {"name": NAMES, "age": AGES})
        write_csv(self.original / "names.csv", ["name", "age"],
                  [[NAMES[0] + "   ", AGES[0]], [NAMES[1], AGES[1]],
                   [NAMES[2] + "  ", AGES[2]]])
        report = report_of(self.folder, self.root)
        [result] = fd.examine(report)
        self.assertEqual(fd.NEGLIGIBLE, result.status)
        self.assertEqual({fd.TRAILING_SPACES: {"columns": 1, "rows": 2}},
                         result.small)
        self.assertEqual({}, result.left)

    def test_one_other_value_makes_the_pair_a_review(self):
        write_dta(self.stata / "wage.dta",
                  {"wage": WAGES, "pid": ["018", "019", "020"]})
        write_csv(self.original / "wage.csv", ["wage", "pid"],
                  [[WAGES[0], 18], [WRONG_WAGE, 19], [WAGES[2], 20]])
        report = report_of(self.folder, self.root)
        [result] = fd.examine(report)
        self.assertEqual(fd.REVIEW, result.status)
        self.assertFalse(result.negligible)
        self.assertEqual({fd.OTHER_VALUES: {"columns": 1, "rows": 1}},
                         result.left)
        # The small kinds of the other column still count.
        self.assertEqual({fd.TYPE: {"columns": 1, "rows": 3},
                          fd.LEADING_ZEROS: {"columns": 1, "rows": 3}},
                         result.small)
        wage = next(column for column in result.columns
                    if column.name_a == "wage")
        self.assertEqual((1, {fd.OTHER_VALUES: 1}), (wage.rows, wage.kinds))
        self.assertEqual((3, 3, 2, 2, 3, 2),
                         (result.rows_a, result.rows_b, result.columns_a,
                          result.columns_b, result.rows_compared,
                          result.columns_compared))

    def test_a_value_that_one_file_lacks_is_left(self):
        write_dta(self.stata / "wage.dta", {"wage": WAGES, "age": AGES})
        write_csv(self.original / "wage.csv", ["wage", "age"],
                  [[WAGES[0], AGES[0]], ["", AGES[1]], [WAGES[2], AGES[2]]])
        report = report_of(self.folder, self.root)
        [result] = fd.examine(report)
        self.assertEqual(fd.REVIEW, result.status)
        self.assertEqual({fd.MISSING_IN_ONE: {"columns": 1, "rows": 1}},
                         result.left)

    def test_a_column_that_only_one_file_holds_is_left(self):
        write_dta(self.stata / "hh.dta", {"wage": WAGES, "age": AGES})
        write_csv(self.original / "hh.csv", ["wage", "age", "extra"],
                  [[WAGES[i], AGES[i], i] for i in range(3)])
        [result] = fd.examine(report_of(self.folder, self.root))
        self.assertEqual(fd.REVIEW, result.status)
        self.assertEqual(["extra"], result.only_in_b)
        self.assertEqual([], result.only_in_a)
        self.assertEqual([], result.columns)


class TestEqualFiles(unittest.TestCase):
    def test_equal_tables_give_no_difference(self):
        frame = pd.DataFrame({"name": NAMES, "wage": WAGES})
        table = fd.Table(frame.copy(), {"name": fd.TEXT, "wage": fd.NUMBER})
        other = fd.Table(frame.copy(), {"name": fd.TEXT, "wage": fd.NUMBER})
        result = fd.compare_tables(table, other, fd.PairDifference(
            "inv", "a.dta", "Stata", "a.csv", "Original", Path("a.dta"),
            Path("a.csv")))
        self.assertEqual(fd.SAME, result.status)
        self.assertTrue(result.negligible)
        self.assertEqual([], result.columns)
        self.assertEqual({}, result.small)
        self.assertEqual({}, result.left)

    def test_equal_files_give_no_difference(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        write_dta(root / "a.dta", {"name": NAMES, "wage": WAGES})
        write_csv(root / "a.csv", ["name", "wage"],
                  [[NAMES[i], WAGES[i]] for i in range(3)])
        result = fd.examine_pair(fd.PairDifference(
            "a", "a.dta", "Stata", "a.csv", "Original", root / "a.dta",
            root / "a.csv"))
        self.assertEqual(fd.SAME, result.status)
        self.assertEqual([], result.columns)

    def test_a_number_against_the_same_number_as_text_is_the_type_only(self):
        kinds, rows = fd.compare_columns(
            pd.Series([18.0, 19.0, float("nan")]), fd.NUMBER,
            pd.Series(["18", "19", ""], dtype=object), fd.TEXT)
        self.assertEqual({fd.TYPE: 2}, kinds)
        self.assertEqual(2, rows)

    def test_a_space_at_the_start_is_not_a_small_kind(self):
        kinds, _ = fd.compare_columns(
            pd.Series([18.0]), fd.NUMBER,
            pd.Series([" 18"], dtype=object), fd.TEXT)
        self.assertEqual({fd.OTHER_VALUES: 1}, kinds)

    def test_an_empty_column_takes_the_type_of_the_other(self):
        kinds, rows = fd.compare_columns(
            pd.Series([float("nan")] * 2), fd.NUMBER,
            pd.Series(["", ""], dtype=object), fd.TEXT)
        self.assertEqual(({}, 0), (kinds, rows))


class TestNoValueLeaves(Folder):
    def test_the_result_holds_no_cell_value(self):
        write_dta(self.stata / "wage.dta", {"wage": WAGES, "name": NAMES})
        write_csv(self.original / "wage.csv", ["wage", "name"],
                  [[WAGES[0], NAMES[0] + "  "], [WRONG_WAGE, NAMES[1]],
                   [WAGES[2], "0" + NAMES[2]]])
        report = report_of(self.folder, self.root)
        [result] = fd.examine(report)
        payload = json.dumps(result.payload())
        held = json.dumps(asdict(result), default=str)
        for value in [*NAMES, *WAGES, WRONG_WAGE]:
            self.assertNotIn(str(value), payload)
            self.assertNotIn(str(value), held)
        # The payload holds no path of this machine either.
        self.assertNotIn(str(self.root), payload)
        self.assertNotIn("path", payload)

    def test_a_file_that_does_not_read_gives_a_code_word(self):
        (self.stata / "bad.dta").write_bytes(b"INVENTED not a Stata file")
        write_csv(self.original / "bad.csv", ["wage", "age"],
                  [[WAGES[i], AGES[i]] for i in range(3)])
        result = fd.examine_pair(fd.PairDifference(
            "bad", "bad.dta", "Stata", "bad.csv", "Original",
            self.stata / "bad.dta", self.original / "bad.csv"))
        self.assertEqual(fd.NOT_READ, result.status)
        self.assertFalse(result.negligible)
        self.assertTrue(result.problem.startswith("read_failed:"),
                        result.problem)
        self.assertNotIn("INVENTED", result.problem)


class TestThePairsOfAReport(Folder):
    def test_file_a_is_the_dta_of_data_stata(self):
        write_dta(self.stata / "pid.dta",
                  {"pid": ["018", "019", "020"], "age": AGES})
        write_csv(self.original / "pid.csv", ["pid", "age"],
                  [[18, AGES[0]], [19, AGES[1]], [20, AGES[2]]])
        [pair] = fd.disagreeing_pairs(report_of(self.folder, self.root))
        self.assertEqual(("pid.dta", "Stata", "pid.csv", "Original"),
                         (pair.file_a, pair.folder_a, pair.file_b,
                          pair.folder_b))
        self.assertEqual(self.stata / "pid.dta", pair.path_a)

    def test_a_pair_that_agrees_is_not_a_pair(self):
        write_dta(self.stata / "ok.dta", {"wage": WAGES, "age": AGES})
        write_csv(self.original / "ok.csv", ["wage", "age"],
                  [[WAGES[i], AGES[i]] for i in range(3)])
        self.assertEqual([], fd.examine(report_of(self.folder, self.root)))

    def test_a_file_that_is_gone_gives_no_pair(self):
        write_dta(self.stata / "pid.dta",
                  {"pid": ["018", "019", "020"], "age": AGES})
        write_csv(self.original / "pid.csv", ["pid", "age"],
                  [[18, AGES[0]], [19, AGES[1]], [20, AGES[2]]])
        report = report_of(self.folder, self.root)
        (self.original / "pid.csv").unlink()
        self.assertEqual([], fd.disagreeing_pairs(report))

    def test_no_report_gives_no_pair(self):
        self.assertEqual([], fd.examine(None))
        self.assertEqual([], fd.examine({"status": "no_source_datasets"}))


if __name__ == "__main__":
    unittest.main()
