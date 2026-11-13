"""The weighted checks use the weight only (2026-11-04).

The owner asked on 2026-11-04: "Remove that validaton skill saying 1. only
when weight is missing." The checks gave each row a weight of 1.0 when the
column weight was absent or blank, and labelled the count of rows
"weighted". Each test runs both directions: a weight in every row keeps the
weighted figure, and no weight gives no weighted figure and one review issue.

Every row, weight and external figure here is INVENTED. No test opens the
network: the external fetches are patched.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from gld_validation import checks_bivariate, checks_external, checks_wage, weights  # noqa: E402


def lstatus_frame(weight: list | None) -> pd.DataFrame:
    """INVENTED: 40 employed of weight 46,015, 40 unemployed of weight 3,197.5
    and 40 outside the labor force of weight 25,165, all aged 30. A count of
    rows gives an unemployment rate of 50.0% and a labour force of 80. The
    weights give 127,900 / 1,968,500 = 6.5% and a labour force of 1,968,500."""
    frame = pd.DataFrame({"lstatus": [1] * 40 + [2] * 40 + [3] * 40, "age": [30] * 120})
    if weight is not None:
        frame["weight"] = weight
    return frame


WEIGHT = [46_015.0] * 40 + [3_197.5] * 40 + [25_165.0] * 40


def ilostat_frame(*_args, **_kwargs) -> pd.DataFrame:
    """INVENTED external figure: 6.5 for every series and year."""
    return pd.DataFrame({"year": [2024], "value": [6.5]})


class TheExternalTests(unittest.TestCase):

    def test_a_weight_in_every_row_keeps_the_weighted_figures(self) -> None:
        frame = lstatus_frame(WEIGHT)
        self.assertAlmostEqual(6.497, checks_external._gld_unemp_rate(frame), places=3)
        self.assertEqual(1_968_500.0, checks_external._gld_lf_size(frame))
        self.assertEqual(("full", 0), weights.weight_state(frame))

    def test_no_weight_gives_no_figure_and_one_review_issue(self) -> None:
        for frame in (lstatus_frame(None), lstatus_frame([np.nan] * 120)):
            with self.subTest(columns=list(frame.columns)):
                with patch.object(checks_external, "fetch_wdi", side_effect=ilostat_frame), \
                        patch.object(checks_external, "fetch_ilostat",
                                     side_effect=ilostat_frame), \
                        patch.object(checks_external, "_run_universe_check", return_value=[]):
                    issues = checks_external.run_external_checks(
                        frame, {"countrycode": "TST", "year": 2024})
                ids = [item.check_id for item in issues]
                # (C) One review issue, and no row count labelled "weighted":
                # the external figure 6.5 against a count of rows (50.0)
                # gave a finding before.
                self.assertEqual(["external_weight_missing"], ids)
                self.assertEqual("review", issues[0].severity)
                self.assertIn("The weight is missing", issues[0].message)
                self.assertIn("did not compare", issues[0].message)
                statuses = {event["status"] for event in checks_external.get_check_events()
                            if event["check_id"] == "external_unemployment_rate"}
                self.assertEqual({"not_applicable"}, statuses)
                self.assertEqual({}, checks_external.get_check_failures())

    def test_a_helper_with_no_weight_column_raises_instead_of_counting_rows(self) -> None:
        with self.assertRaises(weights.WeightMissing):
            checks_external._gld_lf_size(lstatus_frame(None))

    def test_a_weight_blank_in_some_rows_uses_the_rows_with_a_weight(self) -> None:
        weight = list(WEIGHT)
        weight[40] = np.nan
        frame = lstatus_frame(weight)
        # (W) 39 unemployed of weight 3,197.5: 124,702.5 / 1,965,302.5 = 6.35%.
        # A weight of 1.0 for the blank row gave 124,703.5.
        self.assertAlmostEqual(6.345, checks_external._gld_unemp_rate(frame), places=3)
        with patch.object(checks_external, "fetch_wdi", side_effect=ilostat_frame), \
                patch.object(checks_external, "fetch_ilostat", side_effect=ilostat_frame), \
                patch.object(checks_external, "_run_universe_check", return_value=[]):
            issues = checks_external.run_external_checks(
                frame, {"countrycode": "TST", "year": 2024})
        blank = [item for item in issues if item.check_id == "external_weight_partly_blank"]
        self.assertEqual(1, len(blank))
        self.assertEqual(1, blank[0].observed)
        self.assertEqual("1 row has a blank weight. The weighted figures use only the rows "
                         "with a weight.", blank[0].message)
        self.assertNotIn("external_weight_missing", [item.check_id for item in issues])


class TheBivariateTests(unittest.TestCase):

    @staticmethod
    def frame(weight: list | None) -> pd.DataFrame:
        """INVENTED: 100 adults aged 30. 60 rows outside the labour force of
        weight 1 and 40 rows in the labour force of weight 100. A count of
        rows gives 40% in the labour force; the weights give 98.5%."""
        frame = pd.DataFrame({"lstatus": [3] * 60 + [1] * 40, "age": [30] * 100})
        if weight is not None:
            frame["weight"] = weight
        return frame

    def test_a_weight_keeps_the_weighted_shares(self) -> None:
        issues = checks_bivariate.run_bivariate_checks(self.frame([1.0] * 60 + [100.0] * 40))
        ids = [item.check_id for item in issues]
        # (W) 98.5% of the adults are in the labour force: no finding of a low
        # share, and no weight issue.
        self.assertNotIn("adults_lf_share_low", ids)
        self.assertNotIn("bivariate_weight_missing", ids)

    def test_no_weight_gives_one_review_issue_and_no_share_of_rows(self) -> None:
        issues = checks_bivariate.run_bivariate_checks(self.frame(None))
        ids = [item.check_id for item in issues]
        # (C) Before, the rows gave 40% and the finding adults_lf_share_low.
        self.assertEqual(["bivariate_weight_missing"], ids)
        self.assertIn("The weight is missing", issues[0].message)

    def test_a_partly_blank_weight_keeps_the_first_finding_on_the_ledger_row(self) -> None:
        """Added 2026-11-04 (check round 1). The checks CSV shows the first
        finding of the family. The issue of a partly blank weight comes last,
        so it does not hide a plausibility finding."""
        import json  # noqa: PLC0415

        from gld_validation import results  # noqa: PLC0415

        rules = json.loads((SCRIPTS.parent / "references" / "validation_rules.json")
                           .read_text(encoding="utf-8"))["rules"]
        # INVENTED: the 40 rows in the labour force weigh 1 and the 60 rows
        # outside weigh 100, so 0.7% of the adults are in the labour force.
        weight = [100.0] * 60 + [1.0] * 40
        weight[0] = np.nan
        frame = self.frame(weight)
        issues = checks_bivariate.run_bivariate_checks(frame)
        ids = [item.check_id for item in issues]
        # (W) The weighted finding comes first, and the weight issue last.
        self.assertEqual("adults_lf_share_low", ids[0])
        self.assertEqual("bivariate_weight_partly_blank", ids[-1])
        ledger = {record.check_id: record for record in results.build_check_ledger(
            rules, issues, set(frame.columns))}
        row = ledger["bivariate_plausibility"]
        self.assertEqual("Adults (age 25-54) should have >=50% in LF", row.message)
        self.assertEqual(len(issues), row.finding_count)
        # (C) No weight: the one review issue says that the checks did not run.
        issues = checks_bivariate.run_bivariate_checks(self.frame(None))
        ledger = {record.check_id: record for record in results.build_check_ledger(
            rules, issues, set(self.frame(None).columns))}
        self.assertIn("The weight is missing", ledger["bivariate_plausibility"].message)

    def test_the_share_helper_raises_with_no_weight_column(self) -> None:
        with self.assertRaises(weights.WeightMissing):
            checks_bivariate._wtd_share(self.frame(None), "age", "lstatus", None)


class TheWageTests(unittest.TestCase):

    @staticmethod
    def frame(weight: list | None) -> pd.DataFrame:
        """INVENTED paid employees: 30 aged 20 at 10.0 an hour, 30 aged 35 at
        20.0 an hour and 30 aged 35 at 5.0 an hour. With a weight of 10 for
        the wage of 20.0 and 1 for the others, the median of the 25-54 group
        is 20.0, above 10.0. A count of rows gives 5.0, below 10.0."""
        rows = []
        for age, hourly, count in [(20, 10.0, 30), (35, 20.0, 30), (35, 5.0, 30)]:
            rows += [{"age": age, "empstat": 1, "wage_no_compen": hourly * 4.33 * 40.0,
                      "unitwage": 5, "whours": 40.0}] * count
        frame = pd.DataFrame(rows)
        if weight is not None:
            frame["weight"] = weight
        return frame

    def test_a_weight_keeps_the_weighted_medians(self) -> None:
        issues = checks_wage.run_wage_checks(self.frame([1.0] * 30 + [10.0] * 30
                                                        + [1.0] * 30))
        ids = [item.check_id for item in issues]
        self.assertNotIn("wage_weight_missing", ids)
        # (W) The weighted median of 25-54 is 20.0, so the age profile has no
        # fall from 15-24 to 25-54.
        self.assertNotIn("wage_age_profile_unexpected", ids)

    def test_no_weight_gives_one_review_issue(self) -> None:
        issues = checks_wage.run_wage_checks(self.frame(None))
        self.assertEqual(["wage_weight_missing"], [item.check_id for item in issues])
        self.assertEqual("review", issues[0].severity)

    def test_a_weight_blank_in_some_rows_flags_the_count(self) -> None:
        weight = [1.0] * 30 + [10.0] * 30 + [1.0] * 30
        weight[0] = np.nan
        issues = checks_wage.run_wage_checks(self.frame(weight))
        blank = [item for item in issues if item.check_id == "wage_weight_partly_blank"]
        self.assertEqual([1], [item.observed for item in blank])
        # Added 2026-11-04 (check round 1): the weight issue comes last, so the
        # checks CSV still shows the first wage finding of the family.
        self.assertEqual("wage_weight_partly_blank", issues[-1].check_id)

    def test_a_partly_blank_weight_comes_after_a_wage_finding(self) -> None:
        # INVENTED: a weight of 1 for every row gives the 25-54 median 5.0,
        # below the 10.0 of 15-24, so the age profile gives a finding.
        weight = [1.0] * 90
        weight[0] = np.nan
        issues = checks_wage.run_wage_checks(self.frame(weight))
        ids = [item.check_id for item in issues]
        # (W) The wage finding comes first, and the weight issue last.
        self.assertIn("wage_age_profile_unexpected", ids)
        self.assertNotEqual("wage_weight_partly_blank", ids[0])
        self.assertEqual("wage_weight_partly_blank", ids[-1])


if __name__ == "__main__":
    unittest.main()
