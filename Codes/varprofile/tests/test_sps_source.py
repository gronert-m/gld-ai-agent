#!/usr/bin/env python3
"""SPSS syntax (.sps) as an exact label source, both directions."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import completeness
import label_sources


class SPSCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "GEO_2024_LFS_V01_M"
        (self.root / "Data" / "Stata").mkdir(parents=True)
        self.dataset = self.root / "Data" / "Stata" / "person.dta"
        pd.DataFrame({"sex": [1, 2] * 30,
                      "region": [1, 2, 3] * 20}).to_stata(self.dataset,
                                                          write_index=False)

    def write_sps(self, text: str, name: str = "labels.sps",
                  encoding: str = "utf-8") -> Path:
        path = self.root / name
        path.write_bytes(text.encode(encoding))
        return path

    def record(self, name: str) -> dict:
        summary = completeness.check(self.root, self.dataset)
        return next(v for v in summary["variables"] if v["variable"] == name)


class TestSPSApplies(SPSCase):
    def test_labels_close_the_gaps(self) -> None:
        self.write_sps(
            "VARIABLE LABELS sex 'Sex of the person'\n"
            "  / region 'Region of residence'.\n"
            "VALUE LABELS sex 1 'Male' 2 'Female'\n"
            "  / region 1 'North' 2 'South' 3 'East'.\n")
        record = self.record("sex")
        self.assertEqual("Sex of the person",
                         record["proposed_variable_label"])
        self.assertEqual("Male", record["proposed_value_labels"]["1"])
        self.assertIn("(SPSS syntax)", record["variable_label_source"])

    def test_truncated_commands_and_doubled_quotes(self) -> None:
        self.write_sps(
            "VAR LAB sex 'Don''t know why'.\n"
            "VAL LAB sex 1 'Male' 2 'Female'.\n")
        record = self.record("sex")
        self.assertEqual("Don't know why",
                         record["proposed_variable_label"])

    def test_a_period_inside_a_quote_does_not_terminate(self) -> None:
        self.write_sps(
            "VARIABLE LABELS sex 'Sex. As recorded.'\n"
            " region 'Region of the household'.\n")
        self.assertEqual("Sex. As recorded.",
                         self.record("sex")["proposed_variable_label"])
        self.assertEqual("Region of the household",
                         self.record("region")["proposed_variable_label"])

    def test_plus_joins_long_labels_across_lines(self) -> None:
        self.write_sps(
            "VARIABLE LABELS region 'Region of '\n"
            "  + 'usual residence'.\n")
        self.assertEqual("Region of usual residence",
                         self.record("region")["proposed_variable_label"])

    def test_add_value_labels_merges_and_plain_replaces(self) -> None:
        text = ("VALUE LABELS sex 1 'Male'.\n"
                "ADD VALUE LABELS sex 2 'Female'.\n")
        self.write_sps(text)
        harvest, _ = label_sources.read_sps(self.root / "labels.sps")
        self.assertEqual({"1": "Male", "2": "Female"}, harvest.values["sex"])
        # And the other direction: a later plain statement starts over.
        self.write_sps(text + "VALUE LABELS sex 9 'Not stated'.\n")
        harvest, _ = label_sources.read_sps(self.root / "labels.sps")
        self.assertEqual({"9": "Not stated"}, harvest.values["sex"])

    def test_cp1252_labels_survive(self) -> None:
        self.write_sps("VARIABLE LABELS region 'Région'.\n",
                       encoding="cp1252")
        self.assertEqual("Région",
                         self.record("region")["proposed_variable_label"])

    def test_the_do_file_still_wins(self) -> None:
        (self.root / "prep.do").write_text(
            'label variable sex "From the do-file"\n', encoding="utf-8")
        self.write_sps("VARIABLE LABELS sex 'From the sps'.\n")
        self.assertEqual("From the do-file",
                         self.record("sex")["proposed_variable_label"])


class TestSPSRefuses(SPSCase):
    def test_to_ranges_are_skipped_whole_never_read_as_a_name(self) -> None:
        self.write_sps("VALUE LABELS q1 TO q10 1 'Yes' 0 'No'\n"
                       " / sex 1 'Male' 2 'Female'.\n")
        harvest, _ = label_sources.read_sps(self.root / "labels.sps")
        self.assertNotIn("to", harvest.values)
        self.assertEqual(1, harvest.skipped_groups)
        # The clean group beside it still lands.
        self.assertEqual({"1": "Male", "2": "Female"}, harvest.values["sex"])

    def test_a_sps_without_label_statements_contributes_nothing(self) -> None:
        self.write_sps("GET FILE='person.sav'.\nCOMPUTE x = 1.\nEXECUTE.\n")
        harvest, reason = label_sources.read_sps(self.root / "labels.sps")
        self.assertIsNone(harvest)
        self.assertIn("no label statements", reason)

    def test_a_string_code_stays_out_of_the_integer_map(self) -> None:
        self.write_sps("VALUE LABELS sex 'M' 'Male' 'F' 'Female'.\n")
        harvest, _ = label_sources.read_sps(self.root / "labels.sps")
        self.assertEqual({}, harvest.values.get("sex") or {})
        self.assertEqual({"M": "Male", "F": "Female"},
                         harvest.string_values["sex"])

    def test_a_comment_swallows_to_its_terminator(self) -> None:
        self.write_sps("* a comment without a period on this line\n"
                       "VARIABLE LABELS sex 'Swallowed'.\n"
                       "VARIABLE LABELS region 'Region of the household'.\n")
        record = self.record("sex")
        self.assertIsNone(record["proposed_variable_label"],
                          "the unterminated comment consumed the command")
        self.assertEqual("Region of the household",
                         self.record("region")["proposed_variable_label"])


if __name__ == "__main__":
    unittest.main()
