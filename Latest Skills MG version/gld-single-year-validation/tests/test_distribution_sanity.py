"""W2-D. The wage family winsorizes 1/99 before it looks, so it cannot see a tail.

``checks_wage.run_wage_checks`` applies ``_winsor_trim(0.01, 0.99)`` at checks_wage.py:125
and only then computes anything. A mis-keyed 999999, or a winsorization that was declared
in the mapping and never applied by the Stata, is therefore thrown away by the validator
*before* the validator looks for it. The fixtures below carry exactly that fault and the
shipped wage family reports NOTHING on them -- which is the point of this module.

The checks here FLAG. Every run in this file that flags must still advance to Step 6 and
exit 0: a fat right tail is often real, and an inference drawn from an effect does not get
to stop a run.
"""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import pandas as pd

import support_survey as S

from gld_validation import checks_distribution as D
from gld_validation.checks_wage import _hourly_wage, _weighted_median, _winsor_trim, run_wage_checks

NAN = float("nan")

#: Weights that vary, so the weight guard neither blocks nor flags: a uniform 1.0 is a
#: BLOCKING finding (``weight_all_unit_constant``) and would mask every result here.
WEIGHTS = [float(10 + index) for index in range(14)]

#: ``support_survey.PEOPLE`` rows whose ``lstatus`` is 1. Wages and hours exist for these
#: and are missing everywhere else, so the frame is internally consistent and no other
#: family has anything to say about it.
EMPLOYED = [index for index, (_, lstatus, _) in enumerate(S.PEOPLE) if lstatus == 1]

#: A plausible hourly wage per employed row: 14, 18, 22 by education. Raw max / weighted
#: median is about 1.2, far under ``WAGE_MAX_TO_MEDIAN``.
PLAUSIBLE_WAGES = {2: 14.0, 4: 18.0, 5: 22.0, 6: 18.0, 7: 22.0, 10: 18.0}


def _column(values: dict[int, float], default: float = NAN) -> list[float]:
    return [values.get(index, default) for index in range(len(S.PEOPLE))]


def wage_frame(
    wages: dict[int, float] | None = None,
    hours: dict[int, float] | None = None,
) -> pd.DataFrame:
    """14 rows carrying an hourly wage (``unitwage`` 9) and 40-hour weeks for the employed."""
    wage_values = dict(PLAUSIBLE_WAGES)
    wage_values.update(wages or {})
    hour_values = {index: 40.0 for index in EMPLOYED}
    hour_values.update(hours or {})
    return S.frame_with(
        WEIGHTS,
        wage_no_compen=_column(wage_values),
        unitwage=_column({index: 9.0 for index in EMPLOYED}),
        whours=_column(hour_values),
        empstat=_column({index: 1.0 for index in EMPLOYED}),
    )


#: The same frame with one mis-keyed wage: 22 became 22000. Nothing else changes.
MIS_KEYED = {5: 22000.0}


class RawWageTailTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        S.no_network(self)

    def _run(self, frame: pd.DataFrame) -> dict:
        return S.run_validation(S.survey_root_with(self.base, frame))

    def test_a_mis_keyed_wage_flags_on_the_raw_series(self) -> None:
        """THE EFFECT PROOF. One 1000x value, and the check says so."""
        summary = self._run(wage_frame(MIS_KEYED))
        row = S.record(summary, D.CHECK_ID)
        self.assertEqual(row["status"], "flagged")

        found = S.findings(summary)
        tail = found[found["check_id"] == "wage_extreme_tail"]
        self.assertEqual(len(tail), 1, found.to_dict("records"))
        self.assertGreater(float(tail.iloc[0]["observed"]), D.WAGE_MAX_TO_MEDIAN)
        self.assertIn("22000", str(tail.iloc[0]["expected"]))
        self.assertEqual(tail.iloc[0]["block"], "9. Distribution")

    def test_a_plausible_wage_distribution_does_not_flag(self) -> None:
        """THE FALSE-FLAG PROOF. The same fixture, winsorized by hand, is clean."""
        summary = self._run(wage_frame())
        self.assertEqual(S.record(summary, D.CHECK_ID)["status"], "passed")
        found = S.findings(summary)
        self.assertEqual(list(found[found["block"] == "9. Distribution"]["check_id"]), [])

    def test_the_flag_does_not_stop_the_run(self) -> None:
        """FLAG ONLY. A real high earner must not fail a correct survey."""
        summary = self._run(wage_frame(MIS_KEYED))
        self.assertTrue(summary["advance_to_step_6"])
        self.assertFalse(summary["content_block"])
        self.assertFalse(summary["execution_failed"])
        completed = S.run_cli(S.survey_root_with(self.base, wage_frame(MIS_KEYED), "TST_2025_CLI"))
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_the_shipped_wage_family_sees_nothing_on_the_same_data(self) -> None:
        """THE BLINDNESS PROOF, at run level: two ledger rows over one dataset."""
        summary = self._run(wage_frame(MIS_KEYED))
        self.assertEqual(S.record(summary, "wage_plausibility")["status"], "passed")
        self.assertEqual(S.record(summary, D.CHECK_ID)["status"], "flagged")

    def test_the_winsorized_series_would_have_missed_it(self) -> None:
        """THE BLINDNESS PROOF, at series level: the trim removes the evidence.

        This test is the only place ``_winsor_trim`` is imported. It exists to show what
        ``checks_distribution`` would have measured had it used the trimmed series that
        checks_wage.py:125 builds -- a ratio of about 1.2, nowhere near the threshold.
        """
        frame = wage_frame(MIS_KEYED)
        raw = _hourly_wage(frame, "wage_no_compen", "unitwage", "whours")
        median = _weighted_median(raw, frame["weight"])
        self.assertIsNotNone(median)

        raw_ratio = float(raw.max()) / float(median)
        trimmed = _winsor_trim(raw, 0.01, 0.99)
        trimmed_ratio = float(trimmed.max()) / float(median)

        self.assertGreater(raw_ratio, D.WAGE_MAX_TO_MEDIAN)
        self.assertLess(trimmed_ratio, D.WAGE_MAX_TO_MEDIAN)
        self.assertTrue(math.isnan(float(trimmed.iloc[5])), "the trim ate the mis-key")

        self.assertEqual(run_wage_checks(frame), [])
        emitted = [
            item.check_id
            for item in D.run_distribution_checks(frame, self.base, {}, [])
        ]
        self.assertEqual(emitted, ["wage_extreme_tail"])

    def test_zero_and_negative_hourly_wages_flag(self) -> None:
        summary = self._run(wage_frame({4: 0.0, 6: -5.0}))
        found = S.findings(summary)
        zero = found[found["check_id"] == "wage_implausible_zero_or_negative"]
        self.assertEqual(len(zero), 1, found.to_dict("records"))
        self.assertEqual(int(zero.iloc[0]["observed"]), 2)
        self.assertTrue(summary["advance_to_step_6"])


class RawHoursTailTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        S.no_network(self)

    def test_hours_in_the_band_no_shipped_rule_watches(self) -> None:
        """150 hours is impossible, under 168, and invisible to both shipped hours rules.

        ``hours_over_168`` runs only when ``whours_2`` is present (checks_contract.py:182)
        and tests primary PLUS secondary hours; ``normal_hours_share_low`` is a 70 percent
        share that one value cannot move. Both report clean here.
        """
        frame = wage_frame(hours={5: 150.0})
        summary = S.run_validation(S.survey_root_with(self.base, frame))
        found = S.findings(summary)
        tail = found[found["check_id"] == "hours_extreme_tail"]
        self.assertEqual(len(tail), 1, found.to_dict("records"))
        self.assertEqual(int(tail.iloc[0]["observed"]), 1)
        self.assertIn("'also_above_168': 0", str(tail.iloc[0]["expected"]))

        self.assertEqual(list(found[found["check_id"] == "hours_over_168"]["check_id"]), [])
        self.assertEqual(list(found[found["check_id"] == "normal_hours_share_low"]["check_id"]), [])
        # DECLARED CONTRACT CHANGE D2 (Wave 2b, C2), landed by S1. This assertion used to
        # read "passed" and the comment above it recorded that as a gap belonging to
        # another owner's rule: ``hours_over_168``'s body needs ``whours_2`` and this
        # survey has none, while its rule's ``requires_any`` is satisfied by ``whours``
        # alone, so the ledger claimed a check that never executed. C2 closed it -- the row
        # now reads ``not_applicable``, declared by ``checks_contract.EVENTS``. The BODY was
        # deliberately not widened: ``hours_extreme_tail`` above already covers the
        # single-column extreme case at 112h, stricter than 168. Everything this test
        # asserts about ``hours_extreme_tail`` is unchanged, which is the point -- the
        # finding still must not defer to that rule for the upper tail.
        self.assertNotIn("whours_2", frame.columns)
        self.assertEqual(S.record(summary, "hours_over_168")["status"], "not_applicable")
        self.assertTrue(summary["advance_to_step_6"])

    def test_a_normal_working_week_does_not_flag(self) -> None:
        summary = S.run_validation(S.survey_root_with(self.base, wage_frame()))
        found = S.findings(summary)
        self.assertEqual(list(found[found["check_id"] == "hours_extreme_tail"]["check_id"]), [])


class DegradationTests(unittest.TestCase):
    """The check must be silent on a survey that carries nothing for it to measure."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        S.no_network(self)

    def test_no_wage_and_no_hours_columns_are_not_applicable(self) -> None:
        summary = S.validate(self.base, WEIGHTS)
        self.assertEqual(S.record(summary, D.CHECK_ID)["status"], "not_applicable")

    def test_an_hours_column_with_no_usable_value_is_not_applicable(self) -> None:
        """The rule's ``requires_any`` is satisfied, so only the check itself can say this.

        Without the ``CheckEvents`` declaration the ledger would record ``passed`` -- a
        claim that a check ran when there was nothing to run it on.
        """
        frame = S.frame_with(WEIGHTS, whours=[NAN] * 14)
        summary = S.run_validation(S.survey_root_with(self.base, frame))
        self.assertEqual(S.record(summary, D.CHECK_ID)["status"], "not_applicable")

    def test_a_wage_column_without_its_unit_is_not_applicable(self) -> None:
        """No ``unitwage`` means no hourly wage exists to have a tail."""
        frame = S.frame_with(WEIGHTS, wage_no_compen=_column(PLAUSIBLE_WAGES))
        D.reset_check_events()
        issues = D.run_distribution_checks(frame, self.base, {}, [])
        self.assertEqual(issues, [])
        self.assertEqual(
            D.get_check_events(), [{"check_id": D.CHECK_ID, "status": "not_applicable"}]
        )


if __name__ == "__main__":
    unittest.main()
