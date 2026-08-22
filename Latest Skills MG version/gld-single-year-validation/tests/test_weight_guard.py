"""T1. A survey with no usable weights must stop, not quietly become an unweighted one.

Every weighted helper in this skill used to substitute ``1.0`` for an absent or missing
survey weight. The result was not a missing answer, it was an *unweighted* answer that
still satisfied the ILO plausibility bands, so a file with no usable weights read as a
clean survey. The three fallbacks are gone and the degenerate cases now block.

The block is paired with its false-block test throughout: a single constant NONZERO
weight is a legitimate self-weighting design and is flagged, never blocked.
"""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

import support_survey as S

from gld_validation import checks_external
from gld_validation.checks_bivariate import _wtd_share
from gld_validation.checks_wage import _weight_series
from gld_validation.checks_weight import run_weight_checks, usable_weight

VARYING = [100.0, 100.0, 100.0, 100.0, 130.0, 130.0, 130.0, 130.0,
           130.0, 130.0, 160.0, 160.0, 160.0, 160.0]


class WeightBlockRunTests(unittest.TestCase):
    """Executed runs of the real entry point, end to end."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        S.no_network(self)

    def _blocked(self, weights, expected_finding: str) -> dict:
        summary = S.validate(self.base, weights)
        self.assertTrue(summary["content_block"], summary["content_blocking_checks"])
        self.assertEqual(summary["content_blocking_checks"], ["survey_weight_usable"])
        self.assertFalse(
            summary["execution_failed"],
            "a degenerate weight is a CONTENT fault; calling it an execution failure is the "
            "mislabel the content-block channel exists to prevent",
        )
        self.assertFalse(summary["advance_to_step_6"])
        self.assertEqual(summary["status"], "completed_with_findings")
        self.assertEqual(S.record(summary, "survey_weight_usable")["status"], "flagged")
        self.assertIn(expected_finding, set(S.findings(summary)["check_id"]))
        return summary

    def test_an_absent_weight_column_blocks(self) -> None:
        self._blocked(None, "weight_column_absent")

    def test_an_all_missing_weight_blocks(self) -> None:
        self._blocked([None] * 14, "weight_all_missing")

    def test_a_non_numeric_weight_column_blocks(self) -> None:
        self._blocked(["n/a"] * 14, "weight_all_missing")

    def test_a_single_negative_weight_blocks(self) -> None:
        weights = list(VARYING)
        weights[3] = -3.0
        self._blocked(weights, "weight_nonpositive")

    def test_a_single_zero_weight_blocks(self) -> None:
        weights = list(VARYING)
        weights[7] = 0.0
        self._blocked(weights, "weight_nonpositive")

    def test_an_all_exactly_one_weight_blocks(self) -> None:
        """The fingerprint of the imputation this task removed."""
        self._blocked([1.0] * 14, "weight_all_unit_constant")

    # ------------------------------------------------------------------ #
    # The paired false-block tests                                        #
    # ------------------------------------------------------------------ #

    def test_a_constant_nonunit_weight_is_flagged_but_does_not_block(self) -> None:
        """A self-weighting survey is CORRECT. Blocking it would false-fail a good file."""
        summary = S.validate(self.base, [42.0] * 14)
        self.assertFalse(summary["content_block"])
        self.assertEqual(summary["content_blocking_checks"], [])
        self.assertTrue(summary["advance_to_step_6"])
        self.assertFalse(summary["execution_failed"])
        self.assertEqual(S.record(summary, "survey_weight_usable")["status"], "passed")
        self.assertEqual(S.record(summary, "survey_weight_advisory")["status"], "flagged")
        self.assertIn("weight_constant_nonunit", set(S.findings(summary)["check_id"]))

    def test_a_normally_weighted_survey_passes_untouched(self) -> None:
        summary = S.validate(self.base, VARYING)
        self.assertFalse(summary["content_block"])
        self.assertFalse(summary["execution_failed"])
        self.assertTrue(summary["advance_to_step_6"])
        self.assertEqual(S.record(summary, "survey_weight_usable")["status"], "passed")
        self.assertEqual(S.record(summary, "survey_weight_advisory")["status"], "passed")
        weight_findings = S.findings(summary)["check_id"].astype(str)
        self.assertEqual([], [item for item in weight_findings if item.startswith("weight_")])

    def test_a_partially_missing_weight_reports_the_dropped_count_and_does_not_block(self) -> None:
        weights = list(VARYING)
        weights[2] = None
        weights[9] = None
        summary = S.validate(self.base, weights)
        self.assertFalse(summary["content_block"])
        self.assertTrue(summary["advance_to_step_6"])
        dropped = S.findings(summary)
        row = dropped[dropped["check_id"] == "weight_missing_rows_dropped"]
        self.assertEqual(len(row), 1)
        self.assertEqual(int(row.iloc[0]["observed"]), 2)
        self.assertEqual(int(row.iloc[0]["denominator"]), 14)

    # ------------------------------------------------------------------ #
    # Placement (the correction the build plan calls C4)                  #
    # ------------------------------------------------------------------ #

    def test_the_guard_fires_on_a_survey_whose_metadata_stops_the_external_family(self) -> None:
        """``run_external_checks`` returns [] before it reaches any of its own slots when
        countrycode or year is missing. A guard placed inside that family would be
        silently skipped on exactly the malformed surveys that need it most."""
        self.assertEqual(
            checks_external.run_external_checks(S.frame(None), {"countrycode": None, "year": None}),
            [],
        )
        summary = S.validate(self.base, None)
        self.assertIsNone(summary["metadata"]["countrycode"])
        self.assertIsNone(summary["metadata"]["year"])
        self.assertTrue(summary["content_block"])


class WeightUnitTests(unittest.TestCase):
    def test_the_guard_reports_every_degenerate_shape(self) -> None:
        cases = {
            "weight_column_absent": pd.DataFrame({"age": [1, 2]}),
            "weight_all_missing": pd.DataFrame({"weight": [np.nan, np.nan]}),
            "weight_nonpositive": pd.DataFrame({"weight": [5.0, -1.0]}),
            "weight_all_unit_constant": pd.DataFrame({"weight": [1.0, 1.0]}),
            "weight_constant_nonunit": pd.DataFrame({"weight": [42.0, 42.0]}),
        }
        for expected, frame in cases.items():
            with self.subTest(expected):
                self.assertIn(expected, {item.check_id for item in run_weight_checks(frame)})

    def test_an_infinite_weight_is_unusable_rather_than_enormous(self) -> None:
        frame = pd.DataFrame({"weight": [5.0, np.inf, 7.0]})
        self.assertTrue(pd.isna(usable_weight(frame).iloc[1]))
        self.assertIn(
            "weight_missing_rows_dropped", {item.check_id for item in run_weight_checks(frame)},
        )

    def test_a_zero_weight_is_named_as_non_positive_not_as_missing(self) -> None:
        frame = pd.DataFrame({"weight": [5.0, 0.0]})
        found = {item.check_id: item for item in run_weight_checks(frame)}
        self.assertIn("weight_nonpositive", found)
        self.assertEqual(found["weight_nonpositive"].observed["count"], 1)


class NoSubstitutionTests(unittest.TestCase):
    """Numeric proof, not a grep: a dropped row contributes NOTHING, not 1.0."""

    def test_external_weighted_totals_drop_nan_rows_instead_of_counting_them_as_one(self) -> None:
        frame = pd.DataFrame({
            "lstatus": [1, 1, 1],
            "age": [30, 30, 30],
            "weight": [10.0, np.nan, 30.0],
        })
        self.assertEqual(checks_external._gld_lf_size(frame), 40.0)
        self.assertNotEqual(checks_external._gld_lf_size(frame), 41.0)  # the old fillna(1.0)

    def test_an_absent_weight_column_yields_no_weighted_total_rather_than_a_headcount(self) -> None:
        frame = pd.DataFrame({"lstatus": [1, 1, 1], "age": [30, 30, 30]})
        self.assertEqual(checks_external._gld_lf_size(frame), 0.0)
        self.assertIsNone(checks_external._gld_lfpr(frame))  # den == 0, so no comparison

    def test_the_bivariate_crosstab_drops_nan_weight_rows(self) -> None:
        frame = pd.DataFrame({
            "grp": [1, 1, 1],
            "cat": [1, 2, 2],
            "weight": [10.0, np.nan, 30.0],
        })
        share = _wtd_share(frame, "grp", "cat", "weight")
        self.assertAlmostEqual(float(share.loc[1, 1]), 25.0)   # 10 / 40
        self.assertAlmostEqual(float(share.loc[1, 2]), 75.0)   # 30 / 40
        # under the old fallback the NaN row entered with weight 1.0: 10/41 and 31/41
        self.assertNotAlmostEqual(float(share.loc[1, 1]), 100.0 * 10 / 41)

    def test_the_bivariate_crosstab_is_empty_rather_than_unweighted(self) -> None:
        frame = pd.DataFrame({"grp": [1, 1], "cat": [1, 2]})
        self.assertTrue(_wtd_share(frame, "grp", "cat", None).empty)

    def test_the_wage_weight_series_never_fabricates(self) -> None:
        self.assertTrue(_weight_series(pd.DataFrame({"age": [1, 2]})).isna().all())
        series = _weight_series(pd.DataFrame({"weight": [3.0, np.nan]}))
        self.assertEqual(series.iloc[0], 3.0)
        self.assertTrue(pd.isna(series.iloc[1]))

    def test_no_unit_weight_fallback_survives_in_any_weighted_module(self) -> None:
        pattern = re.compile(r"fillna\(\s*1(\.0)?\s*\)|Series\(\s*1(\.0)?\s*,\s*index=")
        for name in ("checks_external.py", "checks_wage.py", "checks_bivariate.py",
                     "checks_weight.py"):
            with self.subTest(name):
                text = (S.SCRIPTS / "gld_validation" / name).read_text(encoding="utf-8")
                code = "\n".join(
                    line for line in text.splitlines() if not line.strip().startswith("#")
                )
                self.assertIsNone(pattern.search(code), f"unit-weight fallback still in {name}")


if __name__ == "__main__":
    unittest.main()
