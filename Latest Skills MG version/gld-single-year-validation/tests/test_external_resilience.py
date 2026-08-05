from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from gld_validation import checks_external
from gld_validation.results import build_check_ledger


class ExternalResilienceTests(unittest.TestCase):
    def test_wage_calculations_initialize_float_missing_values(self) -> None:
        frame = pd.DataFrame({
            "empstat": [1] * 10,
            "wage_no_compen": [100.0] * 10,
            "unitwage": [2] * 10,
            "whours": [40.0] * 10,
            "weight": [1.0] * 10,
        })
        self.assertIsInstance(checks_external._gld_hourly_wage(frame), float)
        self.assertIsInstance(checks_external._gld_monthly_wage(frame), float)

    def test_external_subcheck_failure_does_not_stop_later_groups(self) -> None:
        checks_external.reset_check_events()
        later_called = []
        with (
            patch.object(checks_external, "_check_demographics", side_effect=TypeError("broken")),
            patch.object(checks_external, "_check_lf_size", side_effect=lambda *args: later_called.append(True)),
            patch.object(checks_external, "_check_lfpr", return_value=None),
            patch.object(checks_external, "_check_employment", return_value=None),
            patch.object(checks_external, "_check_etp", return_value=None),
            patch.object(checks_external, "_check_unemployment", return_value=None),
            patch.object(checks_external, "_check_sector_shares", return_value=[]),
            patch.object(checks_external, "_check_icat10_shares", return_value=[]),
            patch.object(checks_external, "_check_empstat_shares", return_value=[]),
            patch.object(checks_external, "_check_external_wages", return_value=[]),
            patch.object(checks_external, "_run_universe_check", return_value=[]),
        ):
            checks_external.run_external_checks(pd.DataFrame(), {"countrycode": "TST", "year": 2025})
        self.assertTrue(later_called)
        failures = checks_external.get_check_failures()
        self.assertIn("external_total_population", failures)
        self.assertNotIn("external_lf_size", failures)

    def test_check_specific_failure_does_not_fail_whole_family(self) -> None:
        rules = [
            {"check_id": "a", "family": "external", "description": "a"},
            {"check_id": "b", "family": "external", "description": "b"},
        ]
        records = build_check_ledger(rules, [], set(), {"a": "TypeError: broken"})
        self.assertEqual([record.status for record in records], ["failed", "passed"])


if __name__ == "__main__":
    unittest.main()
