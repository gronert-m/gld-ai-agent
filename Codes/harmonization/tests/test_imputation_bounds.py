"""Source bounds, not midpoint coincidence, ground sensitivity statistics."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from imputation_bounds import open_lower_bound, verify_brackets


class TestPrintedBounds(unittest.TestCase):
    LABELS = {1.0: "Bracket 20-100", 2: "Bracket 100-500", 3: "Bracket 500 and over"}
    BOUNDS = {"1": [20, 100], "2": [100, 500], "3": [500, None]}

    def test_real_fixture_bounds_are_grounded(self):
        verify_brackets(self.BOUNDS, labels=self.LABELS, question_options=[])

    def test_invented_bounds_with_same_midpoint_are_refused(self):
        bounds = {**self.BOUNDS, "1": [50, 70]}
        with self.assertRaisesRegex(ValueError, "code '1'.*disagree"):
            verify_brackets(bounds, labels=self.LABELS, question_options=[])

    def test_question_options_can_ground_unlabeled_raw_codes(self):
        options = [{"code": "1.0", "label": "20–100"},
                   {"code": 2, "label": "100—500"},
                   {"code": "3", "label": "500 or more"}]
        verify_brackets(self.BOUNDS, labels={1: "First bracket"}, question_options=options)

    def test_open_bracket_spellings(self):
        for label in (">=500", "≥ 500", "500+", "500 and over",
                      "500 or more", "500 and above", "At least 500",
                      "500 years and older", "500 years or older"):
            with self.subTest(label=label):
                verify_brackets({"3": [500, None]}, labels={3: label}, question_options=[])

    def test_open_lower_spellings_are_recognized_for_contract_refusal(self):
        for label in ("Under 5", "Below 5 years", "Less than 5",
                      "Younger than 5", "<5", "<= 5", "≤5",
                      "At most 5", "Up to 5", "No more than 5",
                      "5 years and under", "5 or younger"):
            with self.subTest(label=label):
                self.assertEqual(open_lower_bound(label), 5)

    def test_thousands_separators_and_decimals(self):
        verify_brackets({1: [1000.5, 2500]}, labels={1: "Bracket 1,000.50–2,500"}, question_options=[])

    def test_conflicting_question_and_raw_bounds_refuse(self):
        with self.assertRaisesRegex(ValueError, "disagree"):
            verify_brackets({1: [20, 100]}, labels={1: "20-100"},
                            question_options=[{"code": 1, "label": "30-100"}])

    def test_unknown_or_ambiguous_wording_needs_clarification(self):
        for label in ("Low earnings", "twenty through one hundred", "20-100 or 200-300", "20-100 and over"):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, "code.*clarify"):
                verify_brackets({1: [20, 100]}, labels={1: label}, question_options=[])

    def test_undeclared_source_code_cannot_be_invented(self):
        with self.assertRaisesRegex(ValueError, "cannot verify bracket code '4'"):
            verify_brackets({"4": [100, 500]}, labels=self.LABELS, question_options=[])

    def test_open_and_closed_bounds_are_not_interchangeable(self):
        with self.assertRaisesRegex(ValueError, "disagree"):
            verify_brackets({3: [500, 1000]}, labels={3: "500+"}, question_options=[])

    def test_duplicate_numeric_codes_refuse(self):
        with self.assertRaisesRegex(ValueError, "more than once"):
            verify_brackets({"1": [20, 100], "1.0": [20, 100]},
                            labels=self.LABELS, question_options=[])

    def test_nonfinite_bounds_refuse(self):
        with self.assertRaisesRegex(ValueError, "finite ordered"):
            verify_brackets({"1": [20, float('inf')]}, labels=self.LABELS, question_options=[])

    def test_only_the_highest_bracket_may_be_open(self):
        with self.assertRaisesRegex(ValueError, "only one open upper"):
            verify_brackets({1: [20, None], 2: [40, None]},
                            labels={1: "20+", 2: "40+"},
                            question_options=[])
        with self.assertRaisesRegex(ValueError, "not the highest"):
            verify_brackets({1: [20, None], 2: [40, 80]},
                            labels={1: "20+", 2: "40-80"},
                            question_options=[])

    def test_observed_ambiguous_or_open_lower_band_cannot_disappear(self):
        with self.assertRaisesRegex(ValueError, "ambiguous interval"):
            verify_brackets(
                {1: [0, 4]}, labels={1: "0-4", 2: "5-9 or 10-14"},
                question_options=[], observed_codes=[1, 2])
        with self.assertRaisesRegex(ValueError, "missing from"):
            verify_brackets(
                {1: [5, 9]}, labels={1: "5-9", 2: "Under 5"},
                question_options=[], observed_codes=[1, 2])

    def test_every_observed_parseable_interval_must_be_declared(self):
        with self.assertRaisesRegex(ValueError,
                                    "observed source interval.*3"):
            verify_brackets({"1": [20, 100], "2": [100, 500]},
                            labels=self.LABELS, question_options=[],
                            observed_codes=[1, 2, 3])

    def test_observed_interval_from_question_option_must_be_declared(self):
        options = [
            {"code": 1, "label": "20-100"},
            {"code": 2, "label": "100-500"},
            {"code": 3, "label": "500 and above"},
        ]
        with self.assertRaisesRegex(ValueError,
                                    "observed source interval.*3"):
            verify_brackets({"1": [20, 100], "2": [100, 500]},
                            labels={}, question_options=options,
                            observed_codes=[1, 2, 3])

    def test_observed_unknown_and_nonresponse_codes_are_not_bands(self):
        verify_brackets(self.BOUNDS,
                        labels={**self.LABELS, 98: "Don't know",
                                99: "No response"},
                        question_options=[],
                        observed_codes=[1, 2, 3, 98, 99])

    def test_exact_string_codes_are_grounded_by_question_options(self):
        bounds = {"25-34": [25, 34], "85+": [85, None]}
        options = [
            {"code": "25-34", "label": "25 to 34 years"},
            {"code": "85+", "label": "85 years and older"},
            {"code": "DK", "label": "Don't know"},
        ]
        verify_brackets(
            bounds, labels={}, question_options=options,
            observed_codes=["25-34", "85+", "DK"], source_kind="str")

    def test_a_string_category_does_not_ground_its_own_bounds(self):
        with self.assertRaisesRegex(ValueError, "cannot verify bracket"):
            verify_brackets(
                {"25-34": [25, 34]}, labels={}, question_options=[],
                observed_codes=["25-34"], source_kind="str")

    def test_string_and_numeric_code_identity_cannot_be_mixed(self):
        with self.assertRaisesRegex(ValueError, "cannot verify bracket"):
            verify_brackets(
                {"1": [25, 34]}, labels={1: "25-34"},
                question_options=[], observed_codes=["1"],
                source_kind="str")

    def test_every_observed_string_interval_category_must_be_declared(self):
        options = [
            {"code": "25-34", "label": "25-34"},
            {"code": "35-44", "label": "35-44"},
        ]
        with self.assertRaisesRegex(ValueError, "observed source interval.*35-44"):
            verify_brackets(
                {"25-34": [25, 34]}, labels={},
                question_options=options,
                observed_codes=["25-34", "35-44"], source_kind="str")

    def test_undeclared_interval_looking_string_cannot_hide_without_metadata(self):
        with self.assertRaisesRegex(ValueError,
                                    "observed source interval.*85"):
            verify_brackets(
                {"25-34": [25, 34]}, labels={},
                question_options=[
                    {"code": "25-34", "label": "25 to 34 years"}],
                observed_codes=["25-34", "85+"], source_kind="str")

    def test_ambiguous_interval_looking_string_cannot_hide_without_metadata(self):
        with self.assertRaisesRegex(ValueError,
                                    "ambiguous interval metadata"):
            verify_brackets(
                {"25-34": [25, 34]}, labels={},
                question_options=[
                    {"code": "25-34", "label": "25 to 34 years"}],
                observed_codes=["25-34", "5-9 or 10-14"],
                source_kind="str")


if __name__ == '__main__':
    unittest.main()
