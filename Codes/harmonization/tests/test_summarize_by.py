"""The summary tool summarize_by (2026-10-04).

Owner, 2026-10-04: "so when i asked what is the age of the people with
blank response to the marital source variable, it says it would not
tabulate this continuous field because it has 114 distinct ages, but it
couldnt collect that information at all? just summarize? its so simple".

summarize_by gives the summary numbers of one column that holds numbers
for each group of one categorical column ("by"), and the line of all rows.
A group with at least one number gets its statistics; the SD needs 2
numbers. A group with no number gets its row count and its missing count
only. The tests cover the owner's case, the small groups, the refusals, a
number stored as text, the percentiles and the median against a hand count,
the progress rule, and the offer of the tool in the fill, the lstatus
session and the [s] conversation.

Every column, code and value in here is invented. No model call and no
network call happen. Each rule is tested in both directions.

A one-off check outside this suite compared summary_statistics with
Stata's ``summarize, detail`` (no weight) on 28 invented samples of 10 to
250 numbers. All 252 numbers agreed after the rounding to 2 decimals.

CHANGED (2026-10-04, no 10-person rule): the first build gave a group with
fewer than 10 rows with a number its two counts only, with the note
SMALL_GROUP_NOTE. Asked "Should I drop it too, so every group shows its
full numbers, even a group of 1 person?", the owner answered: "yes remove
that binding". The tests of the rule now assert the statistics of the small
groups, each with a CHANGED note and a hand count:
test_the_other_groups_and_the_line_of_all_rows (the widowed group of 4),
test_the_widowed_group_shows_its_numbers (it was
test_no_value_of_the_widowed_group_is_in_the_answer), the class
TheSmallGroupTests (it was TheTenPersonRuleTests: 9 numbers, a line of all
rows with 9 numbers, and the new test of a group of 1 and a group of 9),
test_free_text_is_refused_and_the_reason_holds_no_value (3 numbers),
test_the_fill_offers_the_tool_and_answers_it (groups of 6 and 5) and
test_s_offers_the_tool_and_a_group_of_2_gets_its_statistics (it was
test_s_offers_the_tool_and_a_small_group_gets_counts_only). No assertion
of another rule changed. The line of all rows keeps its mean, minimum,
maximum and SD in every case, as before.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import section_session  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402

SUMMARY = section_session.SUMMARY_TOOL
NAN = float("nan")
BANDS = [15, 25, 65]
BAND_NAMES = ["below 15", "15 to below 25", "25 to below 65", "65 and over",
              "missing"]

# The owner's case, invented. 40 people. marital is blank for 13 of them.
# Married: 12 ages. Never married: 10 ages and 1 blank age. Widowed: 4
# ages. Blank marital: 12 ages and 1 blank age.
MARRIED = [25, 28, 30, 33, 35, 38, 40, 42, 45, 50, 55, 61]
NEVER = list(range(15, 25))
WIDOWED = [67, 71, 74, 79]
BLANK = [3, 5, 6, 8, 9, 10, 11, 12, 13, 14, 72, 80]
AGE = [*MARRIED, *NEVER, NAN, *WIDOWED, *BLANK, NAN]
MARITAL = [1.0] * 12 + [2.0] * 11 + [3.0] * 4 + [NAN] * 13


def _profiles(extra_columns=(), extra_categories=()):
    """The invented column inventory and categorical profiles."""
    columns = [
        {"variable": "age", "rule_based_type": "continuous"},
        {"variable": "marital", "rule_based_type": "categorical"},
        {"variable": "person_key", "rule_based_type": "continuous"},
        {"variable": "line_id", "rule_based_type": "categorical"},
        {"variable": "pid_code", "rule_based_type": "numeric_id"},
        {"variable": "comment", "rule_based_type": "text_string"},
        {"variable": "district", "rule_based_type": "categorical"},
        *extra_columns,
    ]
    categories = [
        {"variable": "marital", "kind": "numeric", "status": "enumerated",
         "values": [{"raw_value": "1", "value_label": "Married"},
                    {"raw_value": "2", "value_label": "Never married"},
                    {"raw_value": "3", "value_label": "",
                     "effective_value_label": "Widowed"}]},
        {"variable": "line_id", "kind": "numeric", "status": "withheld",
         "withheld_reason": "row_identifier_values_not_enumerated",
         "values": []},
        {"variable": "comment", "kind": "string", "status": "withheld",
         "withheld_reason": "free_text_values_not_enumerated", "values": []},
        {"variable": "district", "kind": "numeric", "status": "withheld",
         "withheld_reason": "more_than_40_distinct_values", "values": []},
        *extra_categories,
    ]
    return section_session.ColumnProfileStore(columns, {"columns": categories})


def _summary(data, *, profiles=None, row_keys=("person_key",), loads=None):
    def loader():
        if loads is not None:
            loads.append(1)
        return data

    tab = section_session.CrossTabulator(profiles or _profiles(), loader,
                                         list(row_keys))
    return section_session.ColumnSummary(tab)


def _owner_data():
    return {"age": AGE, "marital": MARITAL, "person_key": list(range(40)),
            "line_id": [1] * 40, "pid_code": list(range(40)),
            "comment": ["about thirty"] + [""] * 39,
            "district": [1] * 40}


def _numbers(value):
    """Every number of an answer, keys excluded, recursively."""
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [value]
    if isinstance(value, dict):
        return [n for item in value.values() for n in _numbers(item)]
    if isinstance(value, list):
        return [n for item in value for n in _numbers(item)]
    return []


class TheOwnersCaseTests(unittest.TestCase):
    """The age of the people whose marital answer is blank."""

    def setUp(self):
        self.answer = _summary(_owner_data()).summarize(
            {"column": "age", "by": "marital", "bands": BANDS})
        self.groups = {group["label"]: group for group in self.answer["groups"]}

    def test_the_blank_answers_form_the_group_missing_with_its_statistics(self):
        blank = self.groups["missing"]
        self.assertIsNone(blank["code"])
        # Hand count of BLANK, sorted: 3 5 6 8 9 10 11 12 13 14 72 80.
        # The sum is 243, so the mean is 243 / 12 = 20.25. The squared
        # deviations from 20.25 sum to 7,608.25, so the SD is the square
        # root of 7,608.25 / 11 = 26.2994, or 26.3. P = 12 * p / 100:
        # p10 gives 1.2, the 2nd number (5); p25 gives 3, the mean of the
        # 3rd and 4th (6 and 8: 7); p50 gives 6 (10 and 11: 10.5); p75
        # gives 9 (13 and 14: 13.5); p90 gives 10.8, the 11th number (72).
        self.assertEqual({
            "code": None, "label": "missing", "rows": 13, "missing": 1,
            "mean": 20.25, "sd": 26.3, "min": 3, "max": 80, "p10": 5,
            "p25": 7, "median": 10.5, "p75": 13.5, "p90": 72,
            "bands": [{"band": name, "rows": rows} for name, rows in
                      zip(BAND_NAMES, [10, 0, 0, 2, 1])],
        }, blank)

    def test_the_other_groups_and_the_line_of_all_rows(self):
        # Married, by hand: the sum is 482, the mean 40.1667. The squared
        # deviations sum to 1,341.67, so the SD is 11.04. p10: 1.2, the
        # 2nd (28); p25: 3, (30 + 33) / 2; p50: 6, (38 + 40) / 2; p75: 9,
        # (45 + 50) / 2; p90: 10.8, the 11th (55).
        self.assertEqual({
            "code": 1, "label": "Married", "rows": 12, "missing": 0,
            "mean": 40.17, "sd": 11.04, "min": 25, "max": 61, "p10": 28,
            "p25": 31.5, "median": 39, "p75": 47.5, "p90": 55,
            "bands": [{"band": name, "rows": rows} for name, rows in
                      zip(BAND_NAMES, [0, 0, 12, 0, 0])],
        }, self.groups["Married"])
        # Never married has exactly 10 ages and one blank age. By hand:
        # the mean is 19.5, the squared deviations sum to 82.5, the SD is
        # the root of 82.5 / 9 = 3.03. p10: P = 1, (15 + 16) / 2; p25:
        # 2.5, the 3rd (17); p50: 5, (19 + 20) / 2; p75: 7.5, the 8th (22);
        # p90: 9, (23 + 24) / 2.
        self.assertEqual({
            "code": 2, "label": "Never married", "rows": 11, "missing": 1,
            "mean": 19.5, "sd": 3.03, "min": 15, "max": 24, "p10": 15.5,
            "p25": 17, "median": 19.5, "p75": 22, "p90": 23.5,
            "bands": [{"band": name, "rows": rows} for name, rows in
                      zip(BAND_NAMES, [0, 10, 0, 0, 1])],
        }, self.groups["Never married"])
        # CHANGED (2026-10-04, no 10-person rule; owner: "yes remove that
        # binding"): Widowed has 4 people, and it asserted the counts and
        # the note only. Its label is the effective one. By hand: the sum
        # 291 gives the mean 72.75. The squared deviations sum to 76.75, so
        # the SD is the root of 76.75 / 3 = 5.06. P = 4 * p / 100: p10 gives
        # 0.4, the 1st (67); p25: 1, (67 + 71) / 2; p50: 2, (71 + 74) / 2;
        # p75: 3, (74 + 79) / 2; p90: 3.6, the 4th (79).
        self.assertEqual({
            "code": 3, "label": "Widowed", "rows": 4, "missing": 0,
            "mean": 72.75, "sd": 5.06, "min": 67, "max": 79, "p10": 67,
            "p25": 69, "median": 72.5, "p75": 76.5, "p90": 79,
            "bands": [{"band": name, "rows": rows} for name, rows in
                      zip(BAND_NAMES, [0, 0, 0, 4, 0])],
        }, self.groups["Widowed"])
        # The groups come in code order, and "missing" comes last.
        self.assertEqual([1, 2, 3, None],
                         [group["code"] for group in self.answer["groups"]])
        whole = self.answer["all_rows"]
        self.assertEqual(("all rows", 40, 2),
                         (whole["group"], whole["rows"], whole["missing"]))
        self.assertEqual(round(math.fsum([*MARRIED, *NEVER, *WIDOWED, *BLANK])
                               / 38, 2), whole["mean"])
        self.assertEqual([10, 10, 12, 6, 2],
                         [band["rows"] for band in whole["bands"]])
        self.assertEqual(("age", "marital"),
                         (self.answer["column"], self.answer["by"]))

    def test_the_widowed_group_shows_its_numbers(self):
        # CHANGED (2026-10-04, no 10-person rule; owner: "yes remove that
        # binding"): the test asserted that no widowed age is in the answer.
        # The group of 4 now shows its youngest and its oldest age as its
        # minimum and its maximum, as a group of 10 or more does.
        shown = set(_numbers(self.answer))
        self.assertLessEqual({67, 79, 25, 61}, shown)
        # The answer still holds statistics, never a row: the ages 71 and
        # 74 are no statistic, so they appear nowhere.
        text = section_session._canonical_json(self.answer)
        for age in (71, 74):
            self.assertIsNone(re.search(rf"(?<![\d.]){age}(?![\d.])", text), age)

    def test_a_text_by_column_gives_the_same_groups(self):
        text = ["" if math.isnan(code) else str(int(code)) for code in MARITAL]
        profiles = _profiles(
            [{"variable": "marital_text", "rule_based_type": "categorical_string"}],
            [{"variable": "marital_text", "kind": "string", "status": "enumerated",
              "values": [{"raw_value": "1", "value_label": "Married"},
                         {"raw_value": "2", "value_label": "Never married"},
                         {"raw_value": "3", "value_label": "Widowed"}]}])
        answer = _summary({**_owner_data(), "marital_text": text},
                          profiles=profiles).summarize(
            {"column": "age", "by": "marital_text", "bands": BANDS})
        self.assertEqual(["1", "2", "3", None],
                         [group["code"] for group in answer["groups"]])
        self.assertEqual(
            [{key: value for key, value in group.items() if key != "code"}
             for group in self.answer["groups"]],
            [{key: value for key, value in group.items() if key != "code"}
             for group in answer["groups"]])

    def test_no_by_column_gives_the_line_of_all_rows_only(self):
        answer = _summary(_owner_data()).summarize({"column": "age"})
        self.assertNotIn("groups", answer)
        self.assertNotIn("bands", answer["all_rows"])
        self.assertEqual(self.answer["all_rows"]["median"],
                         answer["all_rows"]["median"])
        self.assertIsNone(answer["by"])


class TheSmallGroupTests(unittest.TestCase):
    """CHANGED (2026-10-04, no 10-person rule): the class was
    TheTenPersonRuleTests. Owner: "yes remove that binding"."""

    def answer(self, ages, groups):
        profiles = _profiles(
            [{"variable": "sex", "rule_based_type": "binary"}],
            [{"variable": "sex", "kind": "numeric", "status": "enumerated",
              "values": [{"raw_value": "1", "value_label": "Male"},
                         {"raw_value": "2", "value_label": "Female"}]}])
        return _summary({"age": ages, "sex": groups},
                        profiles=profiles).summarize(
            {"column": "age", "by": "sex", "bands": [30]})

    def test_nine_numbers_and_ten_numbers_both_give_statistics(self):
        # Male: 10 rows, one blank age, so 9 numbers. Female: 10 numbers.
        male = [31, 32, 33, 34, 35, 36, 37, 38, NAN, 39]
        female = [41, 42, 43, 44, 45, 46, 47, 48, 49, 50]
        answer = self.answer([*male, *female], [1] * 10 + [2] * 10)
        first, second = answer["groups"]
        # CHANGED (2026-10-04, no 10-person rule; owner: "yes remove that
        # binding"): the test was
        # test_nine_numbers_give_counts_only_and_ten_give_statistics, and
        # it asserted the counts and the note only for Male. By hand: 31
        # to 39 give the mean 35. The squared deviations sum to 60, so the
        # SD is the root of 60 / 8 = 2.74. P = 9 * p / 100: p10 gives 0.9,
        # the 1st (31); p25: 2.25, the 3rd (33); p50: 4.5, the 5th (35);
        # p75: 6.75, the 7th (37); p90: 8.1, the 9th (39).
        self.assertEqual({
            "code": 1, "label": "Male", "rows": 10, "missing": 1,
            "mean": 35, "sd": 2.74, "min": 31, "max": 39, "p10": 31,
            "p25": 33, "median": 35, "p75": 37, "p90": 39,
            "bands": [{"band": "below 30", "rows": 0},
                      {"band": "30 and over", "rows": 9},
                      {"band": "missing", "rows": 1}]}, first)
        self.assertNotIn("note", second)
        self.assertEqual((10, 0, 45.5, 41, 50),
                         (second["rows"], second["missing"], second["median"],
                          second["min"], second["max"]))
        self.assertEqual([0, 10, 0], [band["rows"] for band in second["bands"]])
        # The line of all rows has 19 numbers, so it has its statistics.
        self.assertEqual(31, answer["all_rows"]["min"])

    def test_the_line_of_all_rows_with_nine_numbers_has_its_statistics(self):
        answer = self.answer([31, 32, NAN, 34, 35, 36, 37, 38, 39, 40],
                             [1] * 10)
        # CHANGED (2026-10-04, no 10-person rule; owner: "yes remove that
        # binding"): the test was test_the_line_of_all_rows_follows_the_rule_too,
        # and it asserted the counts and the note only. By hand: the 9
        # numbers sum to 322, so the mean is 35.78. P = 9 * 50 / 100 = 4.5:
        # the 5th number, 36.
        whole = answer["all_rows"]
        self.assertEqual((10, 1, 35.78, 31, 40, 36),
                         (whole["rows"], whole["missing"], whole["mean"],
                          whole["min"], whole["max"], whole["median"]))
        self.assertNotIn("note", whole)

    def test_a_group_of_1_and_a_group_of_9_get_their_statistics(self):
        # Added (2026-10-04, no 10-person rule). The verifier's probe: A
        # holds 12 people aged 30 to 41, B 1 person aged 99 and C 9 people
        # aged 50 to 58. Owner: "yes remove that binding".
        profiles = _profiles(
            [{"variable": "team", "rule_based_type": "categorical"}],
            [{"variable": "team", "kind": "numeric", "status": "enumerated",
              "values": [{"raw_value": str(code), "value_label": label}
                         for code, label in ((1, "A"), (2, "B"), (3, "C"))]}])
        ages = [*range(30, 42), 99, *range(50, 59)]
        teams = [1] * 12 + [2] + [3] * 9
        answer = _summary({"age": ages, "team": teams},
                          profiles=profiles).summarize(
            {"column": "age", "by": "team"})
        lines = {group["label"]: group for group in answer["groups"]}
        # B: one number is its own mean, minimum, maximum and percentiles.
        # The SD needs 2 numbers, so B has none.
        self.assertEqual({"code": 2, "label": "B", "rows": 1, "missing": 0,
                          "mean": 99, "min": 99, "max": 99, "p10": 99,
                          "p25": 99, "median": 99, "p75": 99, "p90": 99},
                         lines["B"])
        # C, by hand: 50 to 58 give the mean 54. The squared deviations sum
        # to 60, so the SD is the root of 60 / 8 = 2.74. P = 9 * p / 100:
        # p10 gives the 1st (50), p25 the 3rd (52), p50 the 5th (54), p75
        # the 7th (56) and p90 the 9th (58).
        self.assertEqual({"code": 3, "label": "C", "rows": 9, "missing": 0,
                          "mean": 54, "sd": 2.74, "min": 50, "max": 58,
                          "p10": 50, "p25": 52, "median": 54, "p75": 56,
                          "p90": 58}, lines["C"])
        # A, by hand: 30 to 41 give the mean 35.5. The squared deviations
        # sum to 143, so the SD is the root of 143 / 11 = 3.61.
        self.assertEqual((12, 35.5, 3.61, 30, 41),
                         tuple(lines["A"][key] for key in
                               ("rows", "mean", "sd", "min", "max")))
        # The line of all rows keeps every number. The 22 ages sum to 426
        # + 99 + 486 = 1,011, so the mean is 1,011 / 22 = 45.95.
        whole = answer["all_rows"]
        self.assertEqual((22, 0, 45.95, 30, 99),
                         (whole["rows"], whole["missing"], whole["mean"],
                          whole["min"], whole["max"]))
        self.assertIn("sd", whole)
        for line in (whole, *answer["groups"]):
            self.assertNotIn("note", line)


class TheRefusalTests(unittest.TestCase):
    def refused(self, arguments, reason, data=None, profiles=None):
        loads: list = []
        tool = _summary(data or _owner_data(), profiles=profiles, loads=loads)
        # The gate of the cross-tab raises CrossTabRefused, the base class
        # of SummaryRefused. The dispatch catches the base class.
        with self.assertRaises(section_session.CrossTabRefused) as caught:
            tool.summarize(arguments)
        self.assertEqual(reason, str(caught.exception))
        self.assertNotIn("\n", str(caught.exception))
        return loads

    def test_a_row_key_or_an_identifier_is_refused_before_the_data_read(self):
        for arguments, reason in (
            ({"column": "person_key"}, "person_key is refused: it is a row key."),
            ({"column": "line_id"}, "line_id is refused: it identifies rows."),
            ({"column": "pid_code"}, "pid_code is refused: it identifies rows."),
            ({"column": "age", "by": "person_key"},
             "person_key is refused: it is a row key."),
            ({"column": "age", "by": "line_id"},
             "line_id is refused: it identifies rows."),
        ):
            with self.subTest(arguments=arguments):
                self.assertEqual([], self.refused(arguments, reason))

    def test_a_by_column_that_the_cross_tab_withholds_is_refused(self):
        for by, reason in (
            ("district", "district is refused: it has more than 40 distinct values."),
            ("comment", "comment is refused: it holds free text."),
            ("pid_code", "pid_code is refused: it is not a categorical column."),
            ("age", "Name a by column other than the column."),
            ("nowhere", "Name one column of the assembled dataset."),
        ):
            with self.subTest(by=by):
                self.assertEqual([], self.refused({"column": "age", "by": by},
                                                  reason))

    def test_free_text_is_refused_and_the_reason_holds_no_value(self):
        data = _owner_data()
        data["comment"] = ["SECRET_TEXT_8841", "12", "", " 7 "] + [""] * 36
        self.refused({"column": "comment"},
                     "comment is refused: it holds free text, not numbers.", data)
        # The same column with numbers only is accepted.
        data["comment"] = ["3", "12", "", " 7 "] + [""] * 36
        answer = _summary(data).summarize({"column": "comment"})
        # CHANGED (2026-10-04, no 10-person rule; owner: "yes remove that
        # binding"): it asserted the note of a small group. The 3 numbers
        # 3, 12 and 7 sum to 22, so the mean is 7.33.
        self.assertEqual((40, 37, 7.33, 3, 12),
                         tuple(answer["all_rows"].get(key) for key in
                               ("rows", "missing", "mean", "min", "max")))

    def test_more_than_50_groups_are_refused(self):
        def profiles(codes):
            return _profiles(
                [{"variable": "wide", "rule_based_type": "categorical"}],
                [{"variable": "wide", "kind": "numeric", "status": "enumerated",
                  "values": [{"raw_value": str(code), "value_label": ""}
                             for code in range(codes)]}])

        # A real payload enumerates at most 40 codes. This invented profile
        # holds 55, so the limit of the tool itself is tested.
        data = {"age": list(range(55)), "wide": list(range(55))}
        self.refused({"column": "age", "by": "wide"},
                     "wide gives 55 groups. The limit is 50.", data, profiles(55))
        # The other direction: 49 codes and the missing group give 50.
        data = {"age": list(range(50)), "wide": [*range(49), NAN]}
        answer = _summary(data, profiles=profiles(49)).summarize(
            {"column": "age", "by": "wide"})
        self.assertEqual(50, len(answer["groups"]))

    def test_bad_cut_points_are_refused(self):
        reason = "Give 1 to 12 cut points in increasing order."
        for bands in ([], [25, 15], [15, 15], list(range(13)), [True],
                      ["15"], "15", {"cut": 15}):
            with self.subTest(bands=bands):
                self.assertEqual([], self.refused(
                    {"column": "age", "bands": bands}, reason))
        # The other direction: 12 increasing cut points, numbers of any kind.
        answer = _summary(_owner_data()).summarize(
            {"column": "age", "bands": [*range(0, 55, 5), 57.5]})
        self.assertEqual(14, len(answer["all_rows"]["bands"]))
        self.assertEqual("50 to below 57.5", answer["all_rows"]["bands"][11]["band"])

    def test_an_unknown_column_or_no_arguments_are_refused(self):
        reason = "Name one column of the assembled dataset."
        for arguments in ({"column": "nowhere"}, {}, {"column": None}, None):
            with self.subTest(arguments=arguments):
                self.assertEqual([], self.refused(arguments, reason))


class TheNumberAsTextTests(unittest.TestCase):
    def test_numbers_stored_as_text_give_the_same_answer(self):
        numbers = [1200, 950, NAN, 1000, -5, 7.5, 300, 410, 88, 61, 2500, 77]
        texts = ["1200", " 950 ", "", "1e3", "-5", "+7.5", "300", "410.",
                 "88", ".61e2", "2500", "77"]
        profiles = _profiles(
            [{"variable": "income", "rule_based_type": "continuous"},
             {"variable": "income_text", "rule_based_type": "text_string"}])
        tool = _summary({"income": numbers, "income_text": texts},
                        profiles=profiles)
        stored = tool.summarize({"column": "income", "bands": [100, 1000]})
        typed = tool.summarize({"column": "income_text", "bands": [100, 1000]})
        self.assertEqual(stored["all_rows"], typed["all_rows"])
        # Sorted: -5 7.5 61 77 88 300 410 950 1000 1200 2500. P = 11 * 50
        # / 100 = 5.5, so the median is the 6th number, 300.
        self.assertEqual((12, 1, 300), (typed["all_rows"]["rows"],
                                        typed["all_rows"]["missing"],
                                        typed["all_rows"]["median"]))

    def test_one_value_that_is_not_a_number_refuses_the_column(self):
        profiles = _profiles(
            [{"variable": "income_text", "rule_based_type": "text_string"}])
        for word in ("12 GEL", "nan", "inf", "1,200", "twelve"):
            with self.subTest(word=word):
                texts = ["1200", "950", word] + ["300"] * 9
                tool = _summary({"income_text": texts}, profiles=profiles)
                with self.assertRaises(section_session.SummaryRefused) as caught:
                    tool.summarize({"column": "income_text"})
                self.assertEqual(
                    "income_text is refused: it holds free text, not numbers.",
                    str(caught.exception))


class ThePercentileTests(unittest.TestCase):
    """The percentiles and the median against a hand count."""

    def test_ten_eleven_and_twelve_numbers(self):
        # 10 numbers 1..10. P = 10 * p / 100. p10: 1, (1 + 2) / 2; p25:
        # 2.5, the 3rd; p50: 5, (5 + 6) / 2; p75: 7.5, the 8th; p90: 9,
        # (9 + 10) / 2.
        self.assertEqual(
            {"p10": 1.5, "p25": 3, "median": 5.5, "p75": 8, "p90": 9.5},
            self.percentiles(range(1, 11)))
        # 11 numbers 1..11. p10: 1.1, the 2nd; p25: 2.75, the 3rd; p50:
        # 5.5, the 6th; p75: 8.25, the 9th; p90: 9.9, the 10th.
        self.assertEqual(
            {"p10": 2, "p25": 3, "median": 6, "p75": 9, "p90": 10},
            self.percentiles(range(1, 12)))
        # 20 numbers 10, 20, ..., 200 in a shuffled order. p10: 2, (20 +
        # 30) / 2; p25: 5, (50 + 60) / 2; p50: 10, (100 + 110) / 2; p75:
        # 15, (150 + 160) / 2; p90: 18, (180 + 190) / 2.
        shuffled = [70, 200, 10, 130, 40, 160, 100, 190, 20, 150, 80, 110,
                    30, 180, 60, 120, 50, 170, 90, 140]
        self.assertEqual(
            {"p10": 25, "p25": 55, "median": 105, "p75": 155, "p90": 185},
            self.percentiles(shuffled))

    def test_ties_and_decimals(self):
        # 10 numbers with ties: 1 1 1 2 2 2 2 3 3 9. p25: 2.5, the 3rd (1);
        # p50: 5, (2 + 2) / 2; p75: 7.5, the 8th (3); p90: 9, (3 + 9) / 2.
        found = section_session.summary_statistics([2, 1, 3, 2, 9, 1, 2, 3, 1, 2])
        self.assertEqual((1, 1, 2, 3, 6, 2.6, 2.37),
                         (found["p10"], found["p25"], found["median"],
                          found["p75"], found["p90"], found["mean"], found["sd"]))
        # Rounding to 2 decimals: the mean of 0.001 .. 0.010 is 0.0055.
        found = section_session.summary_statistics(
            [number / 1000 for number in range(1, 11)])
        self.assertEqual((0.01, 0.0, 0.01), (found["mean"], found["min"],
                                             found["max"]))

    @staticmethod
    def percentiles(numbers):
        found = section_session.summary_statistics(list(numbers))
        return {key: found[key] for key in ("p10", "p25", "median", "p75", "p90")}


class TheSessionTests(unittest.TestCase):
    """The tool in the fill, the lstatus session and the [s] conversation."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.columns = {
            "income": [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000,
                       1100, NAN],
            "Region": [1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, NAN],
            "Urban_Rural": [1, 2] * 6,
            "hhid": list(range(12)),
            "district_name": ["a"] * 12,
        }

    def fill(self, requests, *, loader=True):
        runners: list = []
        build = geo.write_geo_payload(self)
        self.batches = getattr(self, "batches", 0) + 1
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=["subnatid1", "urban"],
            find=geo.good_find(), batch_id=f"b{self.batches}",
            runner_factory=geo.factory(runners, requests),
            column_loader=(lambda: self.columns) if loader else None)
        return runners[0]

    def test_the_fill_offers_the_tool_and_answers_it(self):
        runner = self.fill([[(SUMMARY, {"column": "income", "by": "Region",
                                        "bands": [500]})]])
        tools = {tool["name"]: tool for tool in runner.tools}
        names = [column["variable"] for column in geo.geo_columns()]
        # CHANGED (2026-10-07, small [s] context): "column" is a string with
        # its short description, and the first message lists the column
        # names once. The assertion was that the enum of "column" held every
        # column name. Owner, 2026-10-06: "no thats fine... we need
        # descriptions".
        column = tools[SUMMARY]["input_schema"]["properties"]["column"]
        self.assertEqual("string", column["type"])
        self.assertNotIn("enum", column)
        self.assertEqual(section_session.COLUMN_DESCRIPTION, column["description"])
        self.assertEqual(names, json.loads(runner.texts[0])["column_names"])
        self.assertIn("Use `summarize_by`", runner.system)
        answer = runner.replies[0][0]
        groups = {group["label"]: group for group in answer["groups"]}
        self.assertEqual(["Alpha", "Beta", "missing"], list(groups))
        # CHANGED (2026-10-04, no 10-person rule; owner: "yes remove that
        # binding"): it asserted the note of Alpha. Alpha has the 6 incomes
        # 100 to 600: the mean 350. Beta has the 5 incomes 700 to 1,100: the
        # mean 900. The one row of "missing" has no income, so it gets its
        # counts only. All rows: 11 numbers.
        self.assertEqual((6, 350, 100, 600),
                         tuple(groups["Alpha"][key] for key in
                               ("rows", "mean", "min", "max")))
        self.assertEqual((5, 900), (groups["Beta"]["rows"],
                                    groups["Beta"]["mean"]))
        self.assertEqual({"code": None, "label": "missing", "rows": 1,
                          "missing": 1}, groups["missing"])
        self.assertEqual((12, 1, 600), (answer["all_rows"]["rows"],
                                        answer["all_rows"]["missing"],
                                        answer["all_rows"]["median"]))
        # The other direction: a fill with no column loader has no tool and
        # no passage.
        runner = self.fill([[("read_column_profiles", {"columns": ["income"]})]],
                           loader=False)
        self.assertNotIn(SUMMARY, [tool["name"] for tool in runner.tools])
        self.assertNotIn("summarize_by", runner.system)

    def test_the_fill_refuses_a_row_identifier_in_one_line(self):
        runner = self.fill([[(SUMMARY, {"column": "hhid"})],
                            [(SUMMARY, {"column": "district_name"})]])
        self.assertEqual({"status": "refused",
                          "reason": "hhid is refused: it identifies rows."},
                         runner.replies[0][0])
        self.assertEqual(
            {"status": "refused", "reason":
             "district_name is refused: it holds free text, not numbers."},
            runner.replies[1][0])

    def test_a_request_is_progress_once_per_new_key(self):
        same = (SUMMARY, {"column": "income", "by": "Region", "bands": [500]})
        runner = self.fill([[same], [same], [same], [same], [same]])
        # The first request is progress, and three repeats stop the fill.
        self.assertEqual(4, runner.requests)
        session = runner.dispatch.__self__
        self.assertEqual(section_session.MAX_CONSECUTIVE_NO_PROGRESS,
                         session.consecutive_no_progress)
        # A refusal is no progress too.
        refused = (SUMMARY, {"column": "hhid"})
        runner = self.fill([[refused], [refused], [refused], [same]])
        self.assertEqual(3, runner.requests)
        # The other direction: each new (column, by, bands) is progress.
        runner = self.fill([
            [(SUMMARY, {"column": "income"})],
            [(SUMMARY, {"column": "income", "bands": [500]})],
            [(SUMMARY, {"column": "income", "bands": [600]})],
            [(SUMMARY, {"column": "income", "by": "Region"})],
            [(SUMMARY, {"column": "income", "by": "Urban_Rural"})],
            [(SUMMARY, {"column": "income", "by": "Region", "bands": [500.0]})],
        ])
        self.assertEqual(6, runner.requests)
        self.assertEqual(0, runner.dispatch.__self__.consecutive_no_progress)

    def lstatus(self, loader):
        holder = {}

        def factory(_provider, system, tools, dispatch, *, observer=None):
            holder.update(system=system, tools=tools, dispatch=dispatch)
            return session_tests.ScriptedRunner(dispatch, observer,
                                                lambda _dispatch: None)

        work = self.root / "Work" / "harmonization"
        section_session.VariableAgentSession(allowed_row_units=section_session.LSTATUS_ROW_UNITS, 
            shared_payload=self.shared, task_payload=self.task,
            questionnaire_paths={"labor-form": self.pdf},
            categorical_profiles=self.categories,
            proposal_path=work / "proposal.json",
            request_log_path=work / "requests.jsonl", attempt_id="attempt-1",
            runner_factory=factory,
            proposal_session_factory=lambda **_kwargs: session_tests.FakeDraft(),
            output_root=work, column_loader=loader)
        return holder

    def test_the_lstatus_session_offers_the_tool(self):
        held = self.lstatus(lambda: {"worked": [1, 2] * 6,
                                     "searched": list(range(12))})
        self.assertIn(SUMMARY, [tool["name"] for tool in held["tools"]])
        # CHANGED (2026-10-05, option B): the lstatus specialist prompt is
        # gone, so this session has the prompt of a variable agent, which
        # has no summarize_by passage. lstatus is in the LS fill, and the
        # fill prompt of an LS session with these tools holds the passage.
        # The assertion was "Use `summarize_by`" in the system prompt of the
        # lstatus session. The owner asked to "move lstatus onto the normal
        # LS fill with the coming routes".
        self.assertIn("Use `summarize_by`", section_session.prompt_for_tools(
            section_session.prompt_for_section(
                section_session.FILL_PROMPT.read_text(encoding="utf-8"), "LS"),
            held["tools"]))
        answer = json.loads(held["dispatch"](SUMMARY, {"column": "searched",
                                                       "by": "worked"}))
        self.assertEqual(["Yes", ""], [group["label"] for group in answer["groups"]])
        self.assertEqual(12, answer["all_rows"]["rows"])
        # The other direction: no column loader, no tool and no passage.
        held = self.lstatus(None)
        self.assertNotIn(SUMMARY, [tool["name"] for tool in held["tools"]])
        self.assertNotIn("summarize_by", held["system"])


class ThePromptTests(unittest.TestCase):
    def test_each_prompt_names_the_tool_only_when_it_is_offered(self):
        prompts = HERE.parent / "prompts"
        # CHANGED (2026-10-05, option B): lstatus-specialist.md is gone with
        # the lstatus session, so it left the list. The fill prompt holds LS
        # section passages, so each text first goes through
        # prompt_for_section for LS, as in an LS session (the passages of
        # every section stay, and no marker line). The owner asked to "move
        # lstatus onto the normal LS fill with the coming routes".
        for name in ("section-fill.md", "card-conversation.md"):
            with self.subTest(prompt=name):
                text = section_session.prompt_for_section(
                    (prompts / name).read_text(encoding="utf-8"), "LS")
                offered = section_session.prompt_for_tools(
                    text, [{"name": SUMMARY}])
                self.assertEqual(1, offered.count("`summarize_by`"))
                self.assertIn("blank", offered)
                # The other direction: with no such tool, no word of it and
                # no marker line.
                bare = section_session.prompt_for_tools(text, [])
                self.assertNotIn("summarize_by", bare)
                self.assertNotIn("<!--", bare)
                self.assertNotIn("<!--", offered)


class _RecordingScript(run_tests.Script):
    """The GEO script that also records the tools and the system prompt of
    each session."""

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        runner = super().factory(_provider, system, tools, dispatch,
                                 observer=observer)
        runner.record["tools"] = [tool["name"] for tool in tools]
        runner.record["system"] = system
        return runner


class TheCardConversationTests(unittest.TestCase):
    """[s] on a GEO card of the planted survey: weight by q_work."""

    QUESTION = "What is the weight of the people who did not work?"

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def test_s_offers_the_tool_and_a_group_of_2_gets_its_statistics(self):
        # CHANGED (2026-10-04, no 10-person rule; owner: "yes remove that
        # binding"): the test was
        # test_s_offers_the_tool_and_a_small_group_gets_counts_only. The
        # stand-in's reply was "Each group has fewer than 10 people.", and
        # the lines of the answer had the counts and the note only.
        script = _RecordingScript()
        script.talk_with = lambda opening, first: [
            (SUMMARY, {"column": "weight", "by": "q_work", "bands": [1]}),
            (SUMMARY, {"column": "respondent_name"}),
            (SUMMARY, {"column": "hhid"}),
            (SUMMARY, {"column": "digit_code"}),
        ]
        script.talk_reply = "The weights of each group are in the answer."
        code, lines = self.case.front_door(script, "yes", "s", self.QUESTION,
                                           "", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        fill = next(item for item in script.sessions
                    if item.get("kind") == "section_fill_task")
        talk = next(item for item in script.sessions
                    if item.get("kind") == "card_conversation_task")
        self.assertIn(SUMMARY, fill["tools"])
        self.assertIn(SUMMARY, talk["tools"])
        self.assertIn('"the age of the people whose answer is blank", call\n'
                      "`summarize_by`", talk["system"])
        answer, name, key, digits = talk["replies"]
        # The planted weights are 1.25, 1.5, 0.75 and 2.0, two in each
        # q_work group: Yes has 1.25 and 0.75, No has 1.5 and 2.0. By hand,
        # each pair is 0.5 apart, so each SD is the root of 2 x 0.25 x 0.25
        # / 1 = 0.35. P = 2 * p / 100: p10 and p25 give the 1st number, p50
        # gives 1, the mean of both, and p75 and p90 give the 2nd number.
        def line(code, label, low, high, below):
            return {"code": code, "label": label, "rows": 2, "missing": 0,
                    "mean": (low + high) / 2, "sd": 0.35, "min": low,
                    "max": high, "p10": low, "p25": low,
                    "median": (low + high) / 2, "p75": high, "p90": high,
                    "bands": [{"band": "below 1", "rows": below},
                              {"band": "1 and over", "rows": 2 - below},
                              {"band": "missing", "rows": 0}]}

        self.assertEqual([line(1, "Yes", 0.75, 1.25, 1),
                          line(2, "No", 1.5, 2, 0)], answer["groups"])
        self.assertEqual((4, 0, 0.75, 2), tuple(answer["all_rows"][key] for key in
                                                ("rows", "missing", "min", "max")))
        self.assertNotIn("note", answer["all_rows"])
        self.assertEqual(
            "respondent_name is refused: it holds free text, not numbers.",
            name["reason"])
        self.assertNotIn("Alice", json.dumps(name))
        self.assertEqual("hhid is refused: it is a row key.", key["reason"])
        # The digit codes "01" and "02" are numbers stored as text.
        self.assertEqual((4, 0), (digits["all_rows"]["rows"],
                                  digits["all_rows"]["missing"]))
        self.assertIn("  │ The weights of each group are in the answer.", lines)


if __name__ == "__main__":
    unittest.main()
