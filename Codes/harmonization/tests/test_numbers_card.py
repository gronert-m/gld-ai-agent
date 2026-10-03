"""The numbers card (build B2, spec S6).

Added (2026-10-01, B2 new constructions, stage 3). The owner approved the B2
spec on 2026-09-30: "Yes approve". Spec S6: "NUMBERS for a number: the
counts in the bands of CARD-RULES.md section 4 where the variable has bands,
then the summary statistics mean, median, min, max and SD. Min and max are
the approved exception to the data rule." "A lower and upper pair ... shows
the survey's own pairs with their counts, in one table, with no predefined
bands." "whours flags 112 to 167 as implausible and 168 or more as
impossible." "A number with 12 values or fewer, for example int_month,
shows one count for each value, like a categorical variable (decision E2)."
Owner: "Yes, move the whole number card to B2."

Every number, code and value in here is invented. No model call and no
network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import math
from pathlib import Path
import re
import statistics
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import specialized_checks  # noqa: E402
from test_checker_layer import handler_result  # noqa: E402
from test_schema_catalog import base  # noqa: E402

NAN = float("nan")
ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def finding(result, check):
    return next(item for item in result["findings"] if item["check"] == check)


def rows_of(summary, part):
    return {item["label"]: item["rows"] for item in summary[part]}


def screen():
    return plan_page.Screen(say=lambda _line: None)


def numbers_lines(variable, values, checker=None):
    """The NUMBERS lines of an invented result with no scope."""
    summary = executor.result_summary(variable, values)
    result = {"summary": summary,
              "diagnostics": {"out_of_scope_rows": 0, "scope_unknown_rows": 0,
                              "unmapped_rows": 0, "answered_anyway_rows": 0}}
    lines = review._variable_number_lines(screen(), base(variable), result,
                                          checker=checker)
    return [ESCAPE.sub("", line) for line in lines]


class TheNumbersFormTests(unittest.TestCase):
    def test_twelve_values_give_one_row_for_each_value(self):
        values = [float(month) for month in range(1, 13)] + [12.0, None, NAN]
        summary = executor.result_summary("int_month", values)
        self.assertEqual("numbers", summary["form"])
        self.assertEqual(12, summary["distinct_values"])
        self.assertEqual(2, summary["missing_rows"])
        self.assertEqual([{"value": month, "rows": 2 if month == 12 else 1}
                          for month in range(1, 13)], summary["values"])
        self.assertIsNone(summary["bands"])
        self.assertIsNone(summary["stats"])
        # The value is a plain number: 12 and not 12.0.
        self.assertIsInstance(summary["values"][-1]["value"], int)

    def test_thirteen_values_give_the_bands_and_the_statistics(self):
        values = [float(year) for year in range(2001, 2014)]
        summary = executor.result_summary("int_year", values)
        self.assertIsNone(summary["values"])
        # int_year has no bands: one band for every value.
        self.assertEqual({"with a value": 13}, rows_of(summary, "bands"))
        self.assertEqual([], summary["flags"])
        stats = summary["stats"]
        self.assertEqual((2007, 2001, 2013), (stats["median"], stats["min"], stats["max"]))
        self.assertAlmostEqual(2007.0, stats["mean"])
        self.assertAlmostEqual(statistics.stdev(values), stats["sd"])

    def test_the_whours_bands_and_flags_add_up(self):
        # Each invented value tests one edge of a half-open band.
        values = [0, 0.5, 14.9, 15, 29.9, 30, 39, 40, 48.5, 49, 60, 61, 84,
                  85, 111.9, 112, 167.5, 168, 200, -1, None]
        summary = executor.result_summary("whours", values)
        self.assertEqual({"0": 1, "1-14": 2, "15-29": 2, "30-39": 2, "40-48": 2,
                          "49-60": 2, "61-84": 2, "85-111": 2},
                         rows_of(summary, "bands"))
        self.assertEqual([{"label": "112-167", "kind": "implausible", "rows": 2},
                          {"label": "168+", "kind": "impossible", "rows": 2},
                          {"label": "below 0", "kind": "impossible", "rows": 1}],
                         summary["flags"])
        counted = sum(rows_of(summary, "bands").values()) \
            + sum(item["rows"] for item in summary["flags"]) + summary["missing_rows"]
        self.assertEqual(len(values), counted)

    def test_the_age_bands_and_flags(self):
        # CHANGED (2026-10-02, domain flag): the cap is 200, so the edge
        # values are 200 and 200.5 (they were 120 and 120.5), and the flag
        # rows have the kind "outside". Owner, 2026-10-02: "Dont restrict the
        # age!! Use 200 as the age cap".
        values = [-0.5, 0, 14.5, 15, 24, 25, 64, 65, 200, 200.5, 30, 31, 32]
        summary = executor.result_summary("age", values)
        self.assertEqual({"0-14": 2, "15-24": 2, "25-64": 5, "65+": 2},
                         rows_of(summary, "bands"))
        self.assertEqual([{"label": "below 0", "kind": "outside", "rows": 1},
                          {"label": "above 200", "kind": "outside", "rows": 1}],
                         summary["flags"])

    def test_the_wage_flag_below_zero(self):
        values = [float(amount) for amount in range(100, 1300, 100)] + [-5.0, 0.0]
        summary = executor.result_summary("wage_no_compen", values)
        self.assertEqual({"0 or above": 13}, rows_of(summary, "bands"))
        self.assertEqual([{"label": "below 0", "kind": "impossible", "rows": 1}],
                         summary["flags"])
        self.assertEqual(-5, summary["stats"]["min"])

    def test_the_statistics_are_exact(self):
        values = [1.0, 2.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 50.0, 13.5]
        stats = executor.result_summary("whours", values)["stats"]
        self.assertAlmostEqual(statistics.mean(values), stats["mean"])
        self.assertEqual(statistics.median(values), stats["median"])
        self.assertEqual((1, 50), (stats["min"], stats["max"]))
        self.assertAlmostEqual(statistics.stdev(values), stats["sd"])
        # One value has no sample SD.
        self.assertIsNone(executor.number_stats([4.0])["sd"])
        self.assertEqual(dict.fromkeys(executor.NUMBER_STATS),
                         executor.number_stats([]))

    def test_other_results_keep_their_form(self):
        # A string result keeps the counts form (hhid, pid, industrycat_isic).
        self.assertEqual("counts", executor.result_summary(
            "industrycat_isic", ["4500"])["form"])
        # A number with contract value labels keeps the codes form.
        self.assertEqual("codes", executor.result_summary("industrycat10", [1])["form"])
        # weight keeps the weights form, and a categorical code with no labels
        # (relationcs) keeps the counts form.
        self.assertEqual("weights", executor.result_summary("weight", [1.0])["form"])
        self.assertEqual("counts", executor.result_summary("relationcs", [1, 2])["form"])

    def test_the_saved_form_is_checked(self):
        proposal = base("whours")
        values = [float(hours) for hours in range(20, 60, 3)] + [None]
        good = executor.result_summary("whours", values)
        review._check_variable_summary(good, "whours", proposal)
        e2 = executor.result_summary("int_month", [1.0, 2.0, None])
        review._check_variable_summary(e2, "int_month", base("int_month"))
        broken = [
            {**good, "missing_rows": 2},
            {**good, "stats": {**good["stats"], "sd": math.inf}},
            {**good, "stats": {"mean": 1.0}},
            {**good, "values": [{"value": 1, "rows": 1}]},
            {**e2, "values": e2["values"] * 7},
            {**e2, "stats": good["stats"]},
            {**good, "flags": [{"label": "168+", "kind": "odd", "rows": 0}]},
        ]
        for summary in broken:
            with self.subTest(summary=summary):
                with self.assertRaises(review.ProposalReviewError):
                    review._check_variable_summary(summary, "whours", proposal)
        # The other direction: a numbers form for a string variable is refused,
        # and the counts form of a number saved before B2 is still read.
        with self.assertRaises(review.ProposalReviewError):
            review._check_variable_summary(good, "industrycat_isic",
                                           base("industrycat_isic"))
        old = {"form": "counts", "total_rows": 2, "distinct_values": 1,
               "missing_rows": 1}
        review._check_variable_summary(old, "whours", proposal)


class TheNumbersLinesTests(unittest.TestCase):
    def test_the_value_rows_of_a_short_number(self):
        lines = numbers_lines("int_month", [1.0, 1.0, 2.0, None])
        # CHANGED (2026-10-02, one fact a line): the universe line is two
        # fact lines, so the value rows start at line 3, not line 2. Before,
        # lines[0] was "universe: everyone, 4 people asked". Owner,
        # 2026-10-02: "Card universe line two lines yes".
        self.assertEqual(["universe       everyone", "people asked   4"], lines[:2])
        self.assertRegex(lines[2], r"^1 +2   50\.0%$")
        self.assertRegex(lines[3], r"^2 +1   25\.0%$")
        self.assertRegex(lines[4], r"^Blank +1   25\.0%$")
        self.assertFalse(any(line.startswith("mean") for line in lines))

    def test_the_bands_the_flags_and_the_statistics(self):
        values = [10.0, 20.0, 35.0, 40.0, 45.0, 50.0, 55.0, 70.0, 90.0, 120.0,
                  168.0, 41.0, 42.0, None]
        lines = numbers_lines("whours", values)
        text = "\n".join(lines)
        self.assertRegex(text, r"\n40-48 +4   28\.6%")
        self.assertRegex(text, r"\n112-167 \(implausible\) +1    7\.1%")
        self.assertRegex(text, r"\n168\+ \(impossible\) +1    7\.1%")
        # CHANGED (2026-10-01, B3 short fixes, F5): "1 rows" became "1 row".
        # Owner: "On the short-fix: yes do them". Reason: F5, one row, one code.
        # CHANGED (2026-10-02, lighter checks): the mark is a flag, not FAIL,
        # because weekly_hours is a review with its count now. Owner,
        # 2026-10-02: "It should just show me the numbers rather than deny
        # the coding proposal." The line and its count stay.
        self.assertIn("flag 168+ (impossible): 1 row", text)
        self.assertNotIn("FAIL 168+", text)
        self.assertIn("flag 112-167 (implausible): 1 row", text)
        self.assertNotIn("1 rows", text)
        # CHANGED (2026-10-02, one fact a line): one statistic a line, in
        # place of "mean 60.46, median 45, min 10, max 168, SD 43.23" on one
        # line. Owner, 2026-10-02: "Card universe line two lines yes".
        self.assertIn("\n".join(["mean           60.46", "median         45",
                                 "min            10", "max            168",
                                 "SD             43.23"]), text)
        self.assertNotIn("mean 60.46,", text)
        # No flag line for a flag with no row.
        self.assertNotIn("below 0 (impossible):", text)


class TheHoursCheckTests(unittest.TestCase):
    def test_168_is_a_review_and_112_to_below_168_is_a_review_line(self):
        # CHANGED (2026-10-02, lighter checks): the name said "168 fails".
        # weekly_hours is a plausibility check, so 168 and -1 give 'review'
        # with their count, never 'fail'. Owner, 2026-10-02: "It should just
        # show me the numbers rather than deny the coding proposal." The
        # counts are still checked in both directions below.
        def hours(value):
            return handler_result("whours", "work_time",
                                  {"whours": [value], "lstatus": [1]})

        for value in (168, -1):
            with self.subTest(value=value):
                result = finding(hours(value), "weekly_hours")
                self.assertEqual(("review", 1),
                                 (result["status"], result["metrics"]["affected_rows"]))
        for value in (167.5, 112):
            with self.subTest(value=value):
                result = hours(value)
                self.assertEqual("pass", finding(result, "weekly_hours")["status"])
                self.assertEqual("review",
                                 finding(result, "weekly_hours_implausible")["status"])
        # The other direction: 111.9 and 0 pass both lines.
        for value in (111.9, 0):
            with self.subTest(value=value):
                result = hours(value)
                self.assertEqual("pass", finding(result, "weekly_hours")["status"])
                self.assertEqual("pass",
                                 finding(result, "weekly_hours_implausible")["status"])


class ThePairTableTests(unittest.TestCase):
    def pair(self, lower, upper):
        return handler_result("firmsize_u", "interval_bounds",
                              {"firmsize_l": lower, "firmsize_u": upper,
                               "lstatus": [1] * len(lower)})

    def test_the_second_card_has_the_pairs_sorted_by_lower(self):
        result = self.pair([10, 1, 1, 5, None, None], [49, 4, 4, 9, None, 3])
        metrics = finding(result, "paired_interval")["metrics"]
        self.assertEqual({"pair_count": 4, "pairs": [
            {"lower": 1, "upper": 4, "rows": 2}, {"lower": 5, "upper": 9, "rows": 1},
            {"lower": 10, "upper": 49, "rows": 1},
            {"lower": None, "upper": 3, "rows": 1}]}, metrics["pairs"])
        lines = [ESCAPE.sub("", line) for line in review._pair_lines(
            screen(), "firmsize_u", {"report": result})]
        self.assertRegex(lines[0], r"^pairs of firmsize_l and firmsize_u +rows$")
        self.assertRegex(lines[1], r"^  1 - 4 +2$")
        self.assertRegex(lines[4], r"^  blank - 3 +1$")
        # Lower above upper stays the fail paired_interval.
        bad = self.pair([9, 1], [5, 4])
        self.assertEqual(("fail", 1), (finding(bad, "paired_interval")["status"],
                                       finding(bad, "paired_interval")["metrics"]
                                       ["affected_rows"]))

    def test_thirteen_pairs_are_exact_values_and_give_the_count_only(self):
        lower = list(range(13))
        result = self.pair(lower, [value + 1 for value in lower])
        self.assertEqual({"pair_count": 13},
                         finding(result, "paired_interval")["metrics"]["pairs"])
        lines = review._pair_lines(screen(), "firmsize_u", {"report": result})
        self.assertEqual(["13 distinct pairs of firmsize_l and firmsize_u "
                          "(exact values)"], lines)
        self.assertEqual(12, specialized_checks.PAIR_LIMIT)

    def test_the_first_card_has_no_pair_table(self):
        result = handler_result("firmsize_l", "interval_bounds",
                                {"firmsize_l": [1, 5], "lstatus": [1, 1]})
        self.assertEqual(("review", review.schema_catalog.PAIRS["firmsize_u"]),
                         (finding(result, "paired_interval")["status"], "firmsize_l"))
        self.assertNotIn("pairs", finding(result, "paired_interval")["metrics"])
        self.assertEqual([], review._pair_lines(screen(), "firmsize_l",
                                                {"report": result}))


class TheWageByUnitTests(unittest.TestCase):
    def test_the_unitwage_card_has_the_wage_of_each_pay_period(self):
        after = {"unitwage": [5, 5, 5, 1, None, 5],
                 "wage_no_compen": [100.0, 300.0, 200.0, 50.0, 70.0, None],
                 "lstatus": [1] * 6}
        result = handler_result("unitwage", "wage", after)
        units = finding(result, "wage_unit_pair")["metrics"]["wage_by_unit"]
        self.assertEqual([{"code": 1, "rows": 1, "mean": 50.0, "median": 50,
                           "min": 50, "max": 50, "sd": None},
                          {"code": 5, "rows": 3, "mean": 200.0, "median": 200,
                           "min": 100, "max": 300, "sd": 100.0}], units)
        lines = review._wage_unit_lines({"report": result})
        self.assertRegex(lines[0], r"^wage_no_compen by unitwage +rows +mean +median")
        self.assertRegex(lines[2], r"^  5 \(Monthly\) +3 +200 +200 +100 +300 +100$")
        self.assertRegex(lines[1], r"^  1 \(Daily\) +1 +50 +50 +50 +50 +-$")
        # The other direction: the first card of the pair has no table.
        first = handler_result("wage_no_compen", "wage",
                               {"wage_no_compen": [100.0], "lstatus": [1]})
        self.assertNotIn("wage_by_unit", finding(first, "wage_unit_pair")
                         .get("metrics", {}))
        self.assertEqual([], review._wage_unit_lines({"report": first}))


if __name__ == "__main__":
    unittest.main()
