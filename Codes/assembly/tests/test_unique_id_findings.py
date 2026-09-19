"""Tests for the standalone unique-ID reports written by prep."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import assembly  # noqa: E402


class TestUniqueIdFindings(unittest.TestCase):
    def setUp(self):
        self.result = {
            "survey": "TST_2026_LFS",
            "keys": [{
                "dataset": "persons.dta",
                "key": ["psu", "hhid", "line"],
                "status": "unique_primary_key_found",
                "unique": True,
                "rows": 100,
                "distinct": 100,
                "duplicates": 0,
                "rows_with_a_missing_key_value": 0,
                "dtypes": {"psu": "int64", "hhid": "int64",
                           "line": "int64"},
                "rejected": [{
                    "key": ["hhid"], "rows": 100, "distinct": 40,
                    "duplicates": 60,
                    "rows_with_a_missing_key_value": 0,
                }],
                "path": [
                    {"step": 1, "tool": "measure_key",
                     "columns": ["hhid"], "reason": "start small",
                     "outcome": "100 rows, 40 distinct, 60 duplicates"},
                    {"step": 2, "tool": "explain_duplicates",
                     "columns": ["hhid"], "reason": "explain",
                     "outcome": "line splits the duplicates"},
                    {"step": 3, "tool": "measure_key",
                     "columns": ["psu", "hhid", "line"],
                     "reason": "person identifier",
                     "outcome": "100 rows, 100 distinct, 0 duplicates"},
                    {"step": 4, "tool": "submit_key",
                     "columns": ["psu", "hhid", "line"],
                     "reason": "person identifier", "outcome": "recorded"},
                ],
                "universe": [
                    {"variable": "psu", "role": "sampling unit",
                     "reason": "primary sampling unit", "may_key": True,
                     "flags": [], "block": ""},
                    {"variable": "hhid", "role": "household",
                     "reason": "household identifier", "may_key": True,
                     "flags": [], "block": ""},
                    {"variable": "line", "role": "person line",
                     "reason": "line in household", "may_key": True,
                     "flags": [], "block": ""},
                    {"variable": "month", "role": "period",
                     "reason": "interview month", "may_key": True,
                     "flags": [], "block": ""},
                ],
            }],
        }

    def test_counts_distinct_candidate_combinations_before_selection(self):
        report = assembly.unique_id_findings(self.result)
        finding = report["datasets"][0]
        self.assertEqual(1,
                         finding["candidate_combinations_explored_before_selection"])
        self.assertEqual(2, finding["candidate_combinations_explored_total"])
        self.assertEqual([["hhid"], ["psu", "hhid", "line"]],
                         [row["key"] for row in finding["candidate_combinations"]])
        self.assertEqual([False, True],
                         [row["selected"] for row in
                          finding["candidate_combinations"]])
        self.assertEqual(100, finding["candidate_combinations"][1]["rows"])
        self.assertEqual(100,
                         finding["candidate_combinations"][1]["distinct"])

    def test_report_has_the_requested_summary_and_every_universe_variable(self):
        report = assembly.unique_id_findings(self.result)
        finding = report["datasets"][0]
        self.assertEqual("unique primary key confirmed", finding["verdict"])
        self.assertEqual(100, finding["rows"])
        self.assertEqual(100, finding["distinct_key_combinations"])
        self.assertEqual(0, finding["duplicate_rows_on_key"])
        self.assertEqual(0, finding["rows_with_a_missing_key_component"])
        self.assertEqual(["psu", "hhid", "line", "month"],
                         [row["variable"] for row in finding["variables"]])
        self.assertFalse(finding["variables"][-1]["in_selected_id"])

    def test_write_reports_writes_markdown_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            written = assembly.write_reports(self.result, Path(tmp))
            self.assertTrue(written["unique_id_json"].is_file())
            self.assertTrue(written["unique_id_md"].is_file())
            blob = json.loads(written["unique_id_json"].read_text())
            self.assertEqual("persons.dta", blob["datasets"][0]["dataset"])
            text = written["unique_id_md"].read_text()
            self.assertIn("# Unique-ID findings", text)
            self.assertIn("| Dataset name | Duplicate cases | Unique ID |", text)
            self.assertIn("| persons.dta | 0 | `psu hhid line` |", text)
            self.assertIn("| Candidate key | `psu hhid line` |", text)
            self.assertIn("| Candidate combinations explored before selection | 1 |",
                          text)
            self.assertIn("| `month` | no | period | yes |", text)

    def test_screen_table_colors_zero_green_and_marks_duplicates(self):
        report = assembly.unique_id_findings(self.result)
        duplicate = dict(report["datasets"][0])
        duplicate.update({"dataset": "visits.dta",
                          "duplicate_rows_on_key": 1})
        report["datasets"].append(duplicate)
        rows = assembly.unique_id_table_cells(report)
        self.assertEqual(("persons.dta", "green"), rows[0][0])
        self.assertEqual(("0", "green"), rows[0][1])
        self.assertEqual(("psu hhid line", "green"), rows[0][2])
        self.assertEqual(("visits.dta", "yellow"), rows[1][0])
        self.assertEqual(("1 FLAGGED", "yellow"), rows[1][1])
        self.assertEqual(("psu hhid line", "yellow"), rows[1][2])

    def test_repeated_measurement_of_same_candidate_counts_once(self):
        repeated = dict(self.result)
        repeated["keys"] = [dict(self.result["keys"][0])]
        repeated["keys"][0]["path"] = [
            self.result["keys"][0]["path"][0],
            self.result["keys"][0]["path"][0],
            *self.result["keys"][0]["path"][2:],
        ]
        finding = assembly.unique_id_findings(repeated)["datasets"][0]
        self.assertEqual(1,
                         finding["candidate_combinations_explored_before_selection"])
        self.assertEqual(2, finding["candidate_combinations_explored_total"])


if __name__ == "__main__":
    unittest.main()
