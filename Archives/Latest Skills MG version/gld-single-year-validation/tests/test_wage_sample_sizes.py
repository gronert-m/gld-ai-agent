from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from gld_validation.checks_wage import _group_weighted_statistics, run_wage_checks
from run_single_year_validation import _report_markdown


class WageSampleSizeTests(unittest.TestCase):
    def test_group_statistics_count_only_observations_used_by_weighted_median(self) -> None:
        frame = pd.DataFrame({
            "group": [1, 1, 1, 1, 2],
            "value": [10.0, 20.0, np.nan, 30.0, 40.0],
            "weight": [1.0, 2.0, 1.0, 0.0, 1.0],
        })
        medians, sample_sizes = _group_weighted_statistics(frame, "group", "value", "weight")
        self.assertEqual(medians.to_dict(), {1: 20.0, 2: 40.0})
        self.assertEqual(sample_sizes, {1: 2, 2: 1})

    def test_age_finding_stores_and_renders_sample_sizes(self) -> None:
        rows = []
        for age, hourly in [(20, 20.0), (35, 30.0), (60, 40.0), (75, 50.0)]:
            for _ in range(30):
                rows.append({
                    "age": age,
                    "empstat": 1,
                    "wage_no_compen": hourly * 4.33 * 40.0,
                    "unitwage": 5,
                    "whours": 40.0,
                    "weight": 1.0,
                })
        issues = run_wage_checks(pd.DataFrame(rows))
        finding = next(item for item in issues if item.check_id == "wage_age_profile_unexpected")
        self.assertEqual(finding.expected["sample_sizes"], {2: 30, 3: 30, 4: 30, 5: 30})

        summary = {
            "status": "completed_with_findings",
            "advance_to_step_6": True,
            "check_count": 1,
            "issue_count": 1,
            "status_counts": {"flagged": 1},
            "metadata": {"countrycode": "TST", "year": 2025, "survname": "LFS", "data_file": "test.dta"},
            "outputs": {},
        }
        report = _report_markdown(summary, [], [finding], [])
        self.assertIn("| Group | Median hourly wage | Sample size |", report)
        self.assertIn("| 71-120 | 50.00 | 30 |", report)


if __name__ == "__main__":
    unittest.main()
