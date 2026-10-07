"""The raw typology of harmonize-compare (compare_typology.py), in both
directions: each planted change is caught, and a stable pair gets no flag.

Every survey, name and number here is invented (compare_fixtures.py). The
module runs with no model call and no network call.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import compare_fixtures as fx  # noqa: E402
import compare_inventory as inventory  # noqa: E402
import compare_typology as typology  # noqa: E402


class PairCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def compare(self, change=None, **options):
        return fx.run_compare(fx.make_pair(self.root, change, **options))


class StableTests(PairCase):

    def test_a_stable_pair_has_no_flag(self):
        result = self.compare()
        counts = result.comparison.counts()
        self.assertEqual({"SS": 28, "SR": 0, "NS": 0, "NN": 0, "DR": 0}, counts)
        flagged = [item.id for item in result.comparison.records if item.changes]
        self.assertEqual([], flagged)
        # Added (2026-10-07, check round 1): no record of a stable pair has
        # the severity flag.
        self.assertEqual([], [item.id for item in result.comparison.records
                              if item.severity == "flag"])
        noted = {item.name for item in result.comparison.records if item.notes}
        # Only E notes: the ID, time and weight inputs.
        self.assertEqual({"HH_ID", "MemberNo", "Year", "Quarter", "Month",
                          "Weight"}, noted)

    def test_a_small_move_stays_quiet(self):
        """1% of the Education answers move from code 2 to code 3: no flag."""
        def change(frame, labels, values):
            rows = frame.index[frame["Education"] == 2][:20]
            frame.loc[rows, "Education"] = 3.0
            return frame
        result = self.compare(change)
        self.assertEqual([], fx.record(result, "Education").changes)


class MatchCodeTests(PairCase):

    def test_a_rename_with_equal_labels_is_SR(self):
        def change(frame, labels, values):
            labels["Edu_level"] = labels.pop("Education")
            values["Edu_level"] = values.pop("Education")
            return frame.rename(columns={"Education": "Edu_level"})
        result = self.compare(change)
        item = fx.record(result, "Education")
        self.assertEqual("SR", item.match)
        self.assertEqual({"from": "Education", "to": "Edu_level",
                          "tests": ["storage", "label", "codes", "statistics"]},
                         item.rename)
        self.assertEqual(1, result.comparison.counts()["SR"])
        # Added (2026-10-07, check round 1): a rename is a flag (design 2.1),
        # with no change code.
        self.assertEqual([], item.changes)
        self.assertEqual("flag", item.severity)
        self.assertEqual("flag", item.as_dict()["severity"])

    def test_a_rename_with_a_new_label_stays_dropped_and_added(self):
        """Code never pairs two names by statistics alone."""
        def change(frame, labels, values):
            labels.pop("Education")
            labels["Edu_level"] = "Education attainment level"
            values["Edu_level"] = values.pop("Education")
            return frame.rename(columns={"Education": "Edu_level"})
        result = self.compare(change)
        self.assertEqual("DR", fx.record(result, "Education").match)
        self.assertEqual("NN", fx.record(result, "Edu_level").match)

    def test_two_rename_candidates_give_no_pair(self):
        def change(frame, labels, values):
            labels["Edu_a"] = labels["Edu_b"] = labels.pop("Education")
            values["Edu_a"] = values["Edu_b"] = values.pop("Education")
            frame["Edu_b"] = frame["Education"]
            return frame.rename(columns={"Education": "Edu_a"})
        result = self.compare(change)
        item = fx.record(result, "Education")
        self.assertEqual("DR", item.match)
        self.assertEqual(["Edu_a", "Edu_b"],
                         sorted(held["name"] for held in item.rename_candidates))

    def test_a_name_reused_for_a_new_question_is_NS(self):
        """Region holds the urban and rural question in the new year."""
        def change(frame, labels, values):
            frame["Region"] = frame["Urban_Rural"]
            labels["Region"] = labels["Urban_Rural"]
            values["Region"] = dict(values["Urban_Rural"])
            return frame
        result = self.compare(change)
        item = fx.record(result, "Region")
        self.assertEqual("NS", item.match)
        self.assertIn("C1", item.flag_codes())

    def test_a_dropped_and_an_added_variable(self):
        def change(frame, labels, values):
            frame = frame.drop(columns=["Hours"])
            frame["New_q"] = 1.0
            labels["New_q"] = "A new question"
            return frame
        result = self.compare(change)
        self.assertEqual("DR", fx.record(result, "Hours").match)
        self.assertEqual("NN", fx.record(result, "New_q").match)
        counts = result.comparison.counts()
        self.assertEqual((1, 1, 27), (counts["DR"], counts["NN"], counts["SS"]))


class ChangeCodeTests(PairCase):

    def test_a_new_code_with_no_label_is_C1(self):
        """5% of the Firm_size answers get the new code 6, with no label."""
        def change(frame, labels, values):
            frame.loc[frame.index[:100], "Firm_size"] = 6.0
            return frame
        item = fx.record(self.compare(change), "Firm_size")
        self.assertEqual("SS", item.match)
        self.assertIn("C1", item.flag_codes())
        first = item.changes[0]
        self.assertIn("New code 6 with no value label: 5.00%", first.text)
        self.assertEqual({"6": 0.05}, first.values["new_codes"])

    def test_a_changed_value_label_is_C1(self):
        def change(frame, labels, values):
            values["Status"][2] = "Employer with employees in a firm"
            return frame
        item = fx.record(self.compare(change), "Status")
        self.assertEqual(["C1"], item.flag_codes())
        self.assertEqual({"2": ["Employer", "Employer with employees in a firm"]},
                         item.changes[0].values["labels_changed"])

    def test_a_lost_code_is_C1(self):
        def change(frame, labels, values):
            frame.loc[frame["Marital"] == 4, "Marital"] = 3.0
            return frame
        item = fx.record(self.compare(change), "Marital")
        self.assertIn("C1", item.flag_codes())
        self.assertIn("Code 4 had", item.changes[0].text)

    def test_a_sharp_change_in_a_share_is_C4(self):
        """20% of the Education answers move to code 6."""
        def change(frame, labels, values):
            frame.loc[frame.index[:400], "Education"] = 6.0
            return frame
        item = fx.record(self.compare(change), "Education")
        self.assertEqual(["C4"], item.flag_codes())
        texts = " ".join(change.text for change in item.changes)
        self.assertIn("TVD", texts)
        self.assertIn("The share of code", texts)

    def test_the_test_for_each_code_catches_a_shift_under_the_tvd(self):
        """The skeptic's point 3: B26 code 6 halved at a TVD under 0.10."""
        def change(frame, labels, values):
            rows = frame.index[frame["Firm_size"] == 5][:180]
            frame.loc[rows, "Firm_size"] = 4.0
            return frame
        item = fx.record(self.compare(change), "Firm_size")
        self.assertLess(item.move["tvd"], 0.10)
        self.assertEqual(["C4"], item.flag_codes())

    def test_a_moved_missing_share_is_C2(self):
        def change(frame, labels, values):
            frame.loc[frame.index[:200], "Occupation"] = float("nan")
            return frame
        item = fx.record(self.compare(change), "Occupation")
        self.assertEqual("classification", item.kind)
        self.assertEqual(["C2"], item.flag_codes())

    def test_a_doubled_median_is_C3(self):
        def change(frame, labels, values):
            frame["Wage"] = frame["Wage"] * 2
            return frame
        item = fx.record(self.compare(change), "Wage")
        self.assertIn("C3", item.flag_codes())
        self.assertIn("C4", item.flag_codes())

    def test_a_number_that_became_text_is_C3(self):
        def change(frame, labels, values):
            frame["Contract"] = frame["Contract"].map({1.0: "yes", 2.0: "no"})
            values.pop("Contract")
            return frame
        item = fx.record(self.compare(change), "Contract")
        self.assertIn("C3", item.flag_codes())

    def test_a_label_change_alone_is_a_C5_note(self):
        def change(frame, labels, values):
            labels["Marital"] = "Current marital status of the person"
            return frame
        item = fx.record(self.compare(change), "Marital")
        self.assertEqual("SS", item.match)
        self.assertEqual([], item.changes)
        self.assertTrue(item.label_changed())

    def test_a_code_swap_that_keeps_the_labels_is_not_caught(self):
        """A declared limit (the skeptic's point 7): codes 1 and 2 of Sex
        swap in the data, at 52% and 48%, and the labels stay. No test
        catches it. The report says so."""
        def change(frame, labels, values):
            frame["Sex"] = frame["Sex"].map({1.0: 2.0, 2.0: 1.0})
            return frame
        item = fx.record(self.compare(change), "Sex")
        self.assertEqual("SS", item.match)
        self.assertEqual([], item.changes)
        self.assertAlmostEqual(0.04, item.move["tvd"], places=3)


class ExpectedChangeTests(PairCase):

    def test_the_year_moves_by_one_and_stays_quiet(self):
        item = fx.record(self.compare(), "Year")
        self.assertEqual([], item.changes)
        self.assertEqual("E", item.notes[0].code)
        self.assertTrue(all(note.excused == "E" for note in item.notes[1:]))

    def test_a_year_that_moves_by_two_is_flagged(self):
        def change(frame, labels, values):
            frame["Year"] = frame["Year"] + 1
            return frame
        item = fx.record(self.compare(change), "Year")
        self.assertIn("C4", item.flag_codes())

    def test_quarter_codes_that_move_by_a_constant_stay_quiet(self):
        def change(frame, labels, values):
            frame["Quarter"] = frame["Quarter"] + 106
            return frame
        item = fx.record(self.compare(change), "Quarter")
        self.assertEqual([], item.changes)
        self.assertIn("one constant (106)", item.notes[0].text)

    def test_months_recoded_to_the_month_of_the_quarter_are_flagged(self):
        """The skeptic's point 10: E excuses only the expected pattern."""
        def change(frame, labels, values):
            frame["Month"] = (frame["Month"] - 1) % 3 + 1
            return frame
        item = fx.record(self.compare(change), "Month")
        self.assertIn("C4", item.flag_codes())

    def test_the_total_of_the_weights_stays_checked(self):
        def change(frame, labels, values):
            frame["Weight"] = frame["Weight"] * 3
            return frame
        item = fx.record(self.compare(change), "Weight")
        self.assertIn("C4", item.flag_codes())
        self.assertIn("total of the weights moved by 200.0%", item.changes[-1].text)
        self.assertIn("C3", item.flag_codes())

    def test_a_small_move_of_the_weights_is_excused(self):
        def change(frame, labels, values):
            frame["Weight"] = frame["Weight"] * 1.05
            return frame
        item = fx.record(self.compare(change), "Weight")
        self.assertEqual([], item.changes)


class TextTests(unittest.TestCase):

    def test_labels_compare_after_normalization(self):
        self.assertTrue(typology.same_label("Year of the interview, 2023",
                                            "year of the INTERVIEW 2024"))
        self.assertFalse(typology.same_label("Unemployed (ILO strict)",
                                             "Unemployed"))
        self.assertIsNone(typology.same_label("", "Age"))

    def test_a_label_cut_at_80_bytes_matches_its_full_form(self):
        full = "Number of persons employed at the local unit of the enterprise " \
               "or the farm or the organization"
        cut = full[:80]
        self.assertTrue(typology.same_label(cut, full))

    def test_the_code_test_counts_floor_points_and_factor(self):
        limits = typology.Thresholds()
        moves = typology.code_moves({"1": 0.163, "2": 0.01, "3": 0.30},
                                    {"1": 0.077, "2": 0.019, "3": 0.33}, limits)
        self.assertEqual(["1"], [code for code, _, _ in moves])

    def test_the_output_gate_hides_identifiers_text_and_long_code_lists(self):
        dataset = inventory.Dataset(Path("x.dta"), "Stata", 3, ["a"], {}, {},
                                    {"a": "number"})
        facts = inventory.Facts(storage="number", rows=3, answers=3,
                                distinct=3, shares={"1": .3, "2": .3, "3": .4},
                                mean=2.0, sd=1.0, median=2.0, minimum=1.0,
                                maximum=3.0)
        side = typology.Side(dataset, "a", facts, Path("."))
        self.assertNotIn("shares", typology.public_stats(side, "identifier"))
        self.assertNotIn("mean", typology.public_stats(side, "identifier"))
        self.assertNotIn("shares", typology.public_stats(side, "text"))
        facts.distinct = 41
        self.assertNotIn("shares", typology.public_stats(side, "categorical"))


if __name__ == "__main__":
    unittest.main()
