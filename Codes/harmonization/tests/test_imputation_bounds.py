"""Source bounds, not midpoint coincidence, ground sensitivity statistics."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from imputation_bounds import verify_brackets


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
        for label in (">=500", "≥ 500", "500+", "500 and over", "500 or more", "At least 500"):
            with self.subTest(label=label):
                verify_brackets({"3": [500, None]}, labels={3: label}, question_options=[])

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


if __name__ == '__main__':
    unittest.main()
