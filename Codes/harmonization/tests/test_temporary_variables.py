"""Temporary variables and the named groups (2026-10-04).

Owner, 2026-10-04: "also, it should be able to create a temporary variable,
say i asked the agent to crate an age variable by 0 - 14, 15 - 19 and 20
and above, but it cannot do that". On the cross-tab: "well im not saying
create bands automatically, wha ti want is if i specify the age groups to
tabullate, it can do that".

make_variable makes a temporary variable (tmp_<name>) from the bands of a
number column or the groups of the codes of a column. It lives in the
memory of one session. cross_tabulate_columns takes it as a column, and
summarize_by takes it as "by". cross_tabulate_columns also takes the bands
or groups of a column in the same call ("groupings"). A column of numbers
with more than 40 values and no grouping gets a one-line hint.

The first band label shows the observed minimum when it is 0 or more,
whatever the size of the band. summarize_by gives the statistics of each
group with a number, also a group of 1, and the line of all rows keeps its
mean, minimum, maximum and SD. The owner cancelled the small-group fix
("Regarding the privacy gap, that's fine! All the information is sandboxed
anyway, so forget about that... dont make it too binding") and removed the
10-person rule ("yes remove that binding"), both on 2026-10-04.

Every column, code and value in here is invented. No model call and no
network call happen. Each rule is tested in both directions. The [s] tests
of the data questions are in test_data_questions.py.
"""
from __future__ import annotations

import json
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
import test_section_session as session_tests  # noqa: E402

MAKE = section_session.MAKE_TOOL
CROSSTAB = section_session.CROSSTAB_TOOL
SUMMARY = section_session.SUMMARY_TOOL
NAN = float("nan")
HINT = ("age has 114 values. Name the groups, for example 0-14, 15-19 and 20 "
        "and over.")

# The owner's case, invented. 40 people in this row order: 12 children aged
# 0 to 14, 10 teenagers aged 15 to 19, 16 adults aged 20 to 80, and 2
# people with a blank age. The children have a blank marital answer. The
# first 20 rows are men and the last 20 are women.
CHILDREN = [0, 1, 2, 4, 5, 7, 8, 9, 10, 11, 13, 14]
TEENS = [15, 15, 16, 16, 17, 17, 18, 18, 19, 19]
ADULTS = [20, 22, 25, 28, 30, 33, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80]
AGE = [*CHILDREN, *TEENS, *ADULTS, NAN, NAN]
# marital: 1 married, 2 living together, 3 never married, 4 widowed.
MARITAL = ([NAN] * 12 + [3.0] * 8 + [2.0] * 2
           + [1.0] * 9 + [2.0] * 2 + [3.0] * 3 + [4.0] * 2 + [1.0, NAN])
SEX = [1.0] * 20 + [2.0] * 20
# Weekly hours: none for the children, 10 to 19 for the teenagers, 20 to 50
# in steps of 2 for the adults, and 40 and blank for the two blank ages.
HOURS = [NAN] * 12 + list(range(10, 20)) + list(range(20, 51, 2)) + [40, NAN]
OWNER_BANDS = {"bands": [15, 20]}


def _profiles(extra_columns=(), extra_categories=()):
    """The invented column inventory and categorical profiles."""
    columns = [
        {"variable": "age", "rule_based_type": "continuous",
         "storage_type": "double", "distinct_nonmissing": 114},
        {"variable": "hours", "rule_based_type": "continuous",
         "storage_type": "double", "distinct_nonmissing": 27},
        {"variable": "marital", "rule_based_type": "categorical",
         "storage_type": "byte", "distinct_nonmissing": 4},
        {"variable": "sex", "rule_based_type": "binary",
         "storage_type": "byte", "distinct_nonmissing": 2},
        {"variable": "person_key", "rule_based_type": "continuous",
         "storage_type": "long", "distinct_nonmissing": 40},
        {"variable": "line_id", "rule_based_type": "categorical",
         "storage_type": "byte", "distinct_nonmissing": 40},
        {"variable": "pid_code", "rule_based_type": "numeric_id",
         "storage_type": "long", "distinct_nonmissing": 40},
        {"variable": "comment", "rule_based_type": "text_string",
         "storage_type": "str40", "distinct_nonmissing": 2},
        {"variable": "remark", "rule_based_type": "categorical_string",
         "storage_type": "str30", "distinct_nonmissing": 45},
        {"variable": "district", "rule_based_type": "categorical",
         "storage_type": "int", "distinct_nonmissing": 60},
        *extra_columns,
    ]
    categories = [
        {"variable": "marital", "kind": "numeric", "status": "enumerated",
         "values": [{"raw_value": "1", "value_label": "Married"},
                    {"raw_value": "2", "value_label": "Living together"},
                    {"raw_value": "3", "value_label": "Never married"},
                    {"raw_value": "4", "value_label": "Widowed"}]},
        {"variable": "sex", "kind": "numeric", "status": "enumerated",
         "values": [{"raw_value": "1", "value_label": "Male"},
                    {"raw_value": "2", "value_label": "Female"}]},
        {"variable": "line_id", "kind": "numeric", "status": "withheld",
         "withheld_reason": "row_identifier_values_not_enumerated",
         "values": []},
        {"variable": "comment", "kind": "string", "status": "withheld",
         "withheld_reason": "free_text_values_not_enumerated", "values": []},
        {"variable": "remark", "kind": "string", "status": "withheld",
         "distinct_nonmissing": 45,
         "withheld_reason": "more_than_40_distinct_values", "values": []},
        {"variable": "district", "kind": "numeric", "status": "withheld",
         "distinct_nonmissing": 60,
         "withheld_reason": "more_than_40_distinct_values", "values": []},
        *extra_categories,
    ]
    return section_session.ColumnProfileStore(columns, {"columns": categories})


def _data(**extra):
    data = {"age": list(AGE), "hours": list(HOURS), "marital": list(MARITAL),
            "sex": list(SEX), "person_key": list(range(40)),
            "line_id": list(range(40)), "pid_code": list(range(40)),
            "comment": ["SECRET_TEXT_5521"] + [""] * 39,
            "remark": [f"note {index}" for index in range(40)],
            "district": [index % 60 for index in range(40)]}
    data.update(extra)
    return data


def _tools(data=None, *, profiles=None, loads=None):
    """A cross-tab and a summary tool that share one session memory."""
    data = _data() if data is None else data

    def loader():
        if loads is not None:
            loads.append(1)
        return data

    tab = section_session.CrossTabulator(profiles or _profiles(), loader,
                                         ["person_key"])
    return tab, section_session.ColumnSummary(tab)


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


def _cells(answer):
    """The rows of each cell of a cross-tab, by its tuple of labels."""
    return {tuple(cell["labels"]): cell["rows"] for cell in answer["cells"]}


def _categories(variable):
    return [(line["label"], line["rows"]) for line in
            variable.described()["categories"]]


class TheOwnersAgeBandsTests(unittest.TestCase):
    """The owner's example: age 0 to 14, 15 to 19 and 20 and over."""

    def test_the_cut_points_15_and_20_give_the_owners_groups(self):
        tab, _summary = _tools()
        variable = section_session.make_temporary(
            tab, {"name": "agegroup", "from": "age", "bands": [15, 20]})
        self.assertEqual("tmp_agegroup", variable.name)
        self.assertIs(variable, tab.temporary["tmp_agegroup"])
        # Hand count: 12 children, 10 teenagers, 16 adults, 2 blank ages.
        # The youngest child is 0 and the first band holds 12 people, so
        # the first label starts at 0.
        self.assertEqual([("0 to 14", 12), ("15 to 19", 10),
                          ("20 and over", 16), ("missing", 2)],
                         _categories(variable))
        described = variable.described()
        self.assertEqual([30.0, 25.0, 40.0, 5.0],
                         [line["percent"] for line in described["categories"]])
        self.assertEqual((40, [15, 20], "age", "bands"),
                         (described["total_rows"], described["cuts"],
                          described["from"], described["kind"]))
        # The answer holds the codes, the counts, the percents and the cut
        # points, and no other number: no age of a row.
        self.assertEqual({1, 2, 3, 12, 10, 16, 2, 30.0, 25.0, 40.0, 5.0, 40,
                          15, 20}, set(_numbers(described)))

    def test_the_first_label_follows_the_minimum(self):
        def first(ages):
            tab, _summary = _tools(_data(age=ages + [30.0] * (40 - len(ages))))
            return section_session.make_temporary(
                tab, {"name": "x", "from": "age", "bands": [15]}).labels[1]

        # The brief, item 1: "use the observed minimum for the first label
        # when it is 0 or more; otherwise below 15". The size of the band
        # does not count. 10 people under 15 with the youngest aged 3.
        self.assertEqual("3 to 14", first([3, 4, 5, 6, 7, 8, 9, 10, 11, 12]))
        # The verifier's probe: 3 people aged 4, 8 and 12 give "4 to 14".
        self.assertEqual("4 to 14", first([4, 8, 12]))
        # One person aged 14 gives the one age "14".
        self.assertEqual("14", first([14]))
        # The other direction: a negative minimum gives "below 15".
        self.assertEqual("below 15", first([-1, 4, 5, 6, 7, 8, 9, 10, 11, 12]))
        # Nobody under 15 gives "below 15" too, because no minimum is in
        # the band.
        self.assertEqual("below 15", first([]))
        # A number that is not whole gives "to below".
        self.assertEqual("3 to below 15",
                         first([3, 4, 5, 6, 7, 8, 9, 10, 11, 12.5]))

    def test_the_person_can_name_the_bands(self):
        tab, _summary = _tools()
        variable = section_session.make_temporary(tab, {
            "name": "tmp_agegroup", "from": "age", "bands": [15, 20],
            "labels": ["child", "teen", "adult"]})
        self.assertEqual([("child", 12), ("teen", 10), ("adult", 16),
                          ("missing", 2)], _categories(variable))


class TheGroupsOfCodesTests(unittest.TestCase):
    def test_marital_1_and_2_in_union_and_the_rest_other(self):
        tab, _summary = _tools()
        variable = section_session.make_temporary(tab, {
            "name": "union", "from": "marital", "groups": [
                {"codes": [1, 2], "label": "in union"},
                {"codes": ["3"], "label": "never married"}]})
        # Hand count: married 9 + 1 and living together 2 + 2 give 14; never
        # married 8 + 3 give 11; widowed 2 goes to "other"; 12 children and
        # 1 adult have a blank answer.
        self.assertEqual([("in union", 14), ("never married", 11),
                          ("other", 2), ("missing", 13)], _categories(variable))
        self.assertEqual([[1, 2], [3], [4]],
                         [line["codes"] for line in
                          variable.described()["categories"][:3]])

    def test_every_code_named_gives_no_other_group(self):
        tab, _summary = _tools()
        variable = section_session.make_temporary(tab, {
            "name": "union", "from": "marital", "groups": [
                {"codes": [1, 2], "label": "in union"},
                {"codes": [3, 4], "label": "not in union"}]})
        self.assertEqual([("in union", 14), ("not in union", 13),
                          ("missing", 13)], _categories(variable))

    def test_text_codes_of_an_enumerated_text_column(self):
        profiles = _profiles(
            [{"variable": "work_code", "rule_based_type": "categorical_string",
              "storage_type": "str2", "distinct_nonmissing": 3}],
            [{"variable": "work_code", "kind": "string", "status": "enumerated",
              "values": [{"raw_value": "01", "value_label": "Paid"},
                         {"raw_value": "02", "value_label": "Unpaid"},
                         {"raw_value": "03", "value_label": "None"}]}])
        codes = ["01"] * 15 + ["02"] * 5 + ["03"] * 10 + [""] * 10
        tab, _summary = _tools(_data(work_code=codes), profiles=profiles)
        made = section_session.make_temporary(tab, {
            "name": "worked", "from": "work_code",
            "groups": [{"codes": ["01", "02"], "label": "worked"}]})
        self.assertEqual([("worked", 20), ("other", 10), ("missing", 10)],
                         _categories(made))
        self.assertEqual(["03"], made.described()["categories"][1]["codes"])
        # The other direction: the number 1 is not the text code "01".
        with self.assertRaises(section_session.GroupingRefused) as caught:
            section_session.make_temporary(tab, {
                "name": "again", "from": "work_code",
                "groups": [{"codes": [1], "label": "worked"}]})
        self.assertEqual("work_code has no code 1.", str(caught.exception))

    def test_codes_of_a_column_with_many_values(self):
        # district is withheld for its 60 values. Its codes are numbers, so
        # a group of codes is admitted; "other" lists no code.
        tab, _summary = _tools()
        variable = section_session.make_temporary(tab, {
            "name": "north", "from": "district",
            "groups": [{"codes": list(range(10)), "label": "north"}]})
        self.assertEqual([("north", 10), ("other", 30), ("missing", 0)],
                         _categories(variable))
        self.assertNotIn("codes", variable.described()["categories"][1])


class TheCrossTabTests(unittest.TestCase):
    def test_the_new_variable_with_two_other_columns(self):
        tab, _summary = _tools()
        section_session.make_temporary(
            tab, {"name": "agegroup", "from": "age", "bands": [15, 20]})
        answer = tab.table(["tmp_agegroup", "marital", "sex"])
        # Hand count from the row order of the fixture.
        self.assertEqual({
            ("0 to 14", "missing", "Male"): 12,
            ("15 to 19", "Never married", "Male"): 8,
            ("15 to 19", "Living together", "Female"): 2,
            ("20 and over", "Married", "Female"): 9,
            ("20 and over", "Living together", "Female"): 2,
            ("20 and over", "Never married", "Female"): 3,
            ("20 and over", "Widowed", "Female"): 2,
            ("missing", "Married", "Female"): 1,
            ("missing", "missing", "Female"): 1,
        }, _cells(answer))
        self.assertEqual(40, answer["total_rows"])
        self.assertNotIn("groupings", answer)

    def test_the_owners_case_in_one_call_with_the_blank_group(self):
        tab, _summary = _tools()
        answer = tab.table(["age", "marital"], {"age": OWNER_BANDS})
        self.assertEqual({
            ("0 to 14", "missing"): 12,
            ("15 to 19", "Never married"): 8,
            ("15 to 19", "Living together"): 2,
            ("20 and over", "Married"): 9,
            ("20 and over", "Living together"): 2,
            ("20 and over", "Never married"): 3,
            ("20 and over", "Widowed"): 2,
            ("missing", "Married"): 1,
            ("missing", "missing"): 1,
        }, _cells(answer))
        grouping = answer["groupings"]["age"]
        self.assertEqual(["0 to 14", "15 to 19", "20 and over", "missing"],
                         [line["label"] for line in grouping["categories"]])
        # A grouping in one call keeps nothing in the session.
        self.assertEqual({}, tab.temporary)

    def test_groups_of_codes_in_one_call(self):
        tab, _summary = _tools()
        answer = tab.table(["marital", "sex"], {"marital": {"groups": [
            {"codes": [1, 2], "label": "in union"},
            {"codes": [3, 4], "label": "not in union"}]}})
        # Men: 8 never married and 12 blank. Women: 9 + 1 married and 2 + 2
        # living together, 3 never married and 2 widowed, and 1 blank.
        self.assertEqual({("in union", "Female"): 14,
                          ("not in union", "Male"): 8,
                          ("not in union", "Female"): 5,
                          ("missing", "Male"): 12,
                          ("missing", "Female"): 1}, _cells(answer))

    def test_no_grouping_gives_the_one_line_hint(self):
        tab, _summary = _tools()
        for names, reason in (
            (["age", "marital"], HINT),
            (["district", "sex"], "district has 60 values. Name the groups, "
                                  "for example 0-14, 15-19 and 20 and over."),
        ):
            with self.subTest(names=names):
                with self.assertRaises(section_session.CrossTabRefused) as caught:
                    tab.table(names)
                self.assertEqual(reason, str(caught.exception))
                self.assertNotIn("\n", str(caught.exception))
        # The other direction: a text column, a row key and an identifier
        # get their own refusal and no hint.
        for names, reason in (
            (["remark", "sex"], "remark is refused: it has more than 40 "
                                "distinct values."),
            (["person_key", "sex"], "person_key is refused: it is a row key."),
            (["line_id", "sex"], "line_id is refused: it identifies rows."),
            (["comment", "sex"], "comment is refused: it holds free text."),
        ):
            with self.subTest(names=names):
                with self.assertRaises(section_session.CrossTabRefused) as caught:
                    tab.table(names)
                self.assertEqual(reason, str(caught.exception))

    def test_a_grouped_identifier_row_key_or_free_text_is_refused(self):
        loads: list = []
        tab, _summary = _tools(loads=loads)
        for column, grouping, reason in (
            ("line_id", {"bands": [5]}, "line_id is refused: it identifies rows."),
            ("pid_code", {"groups": [{"codes": [1], "label": "a"}]},
             "pid_code is refused: it identifies rows."),
            ("person_key", {"bands": [5]}, "person_key is refused: it is a row key."),
            ("comment", {"groups": [{"codes": ["x"], "label": "a"}]},
             "comment is refused: it holds free text."),
        ):
            with self.subTest(column=column):
                with self.assertRaises(section_session.CrossTabRefused) as caught:
                    tab.table([column, "sex"], {column: grouping})
                self.assertEqual(reason, str(caught.exception))
        # Each of these refusals comes before the data read.
        self.assertEqual([], loads)
        # Free text with no categorical profile is refused after the read,
        # and the reason holds no value.
        with self.assertRaises(section_session.CrossTabRefused) as caught:
            tab.table(["remark", "sex"], {"remark": {"bands": [5]}})
        self.assertEqual("remark is refused: it holds free text, not numbers.",
                         str(caught.exception))

    def test_the_cell_limit_still_holds_for_groupings(self):
        tab, _summary = _tools()
        # (19 + 1 + 1) x (4 + 1) x (2 + 1) = 315 cells: refused.
        with self.assertRaises(section_session.CrossTabRefused) as caught:
            tab.table(["age", "marital", "sex"],
                      {"age": {"bands": list(range(5, 100, 5))}})
        self.assertEqual("The table could have 315 cells. The limit is 200. "
                         "Name fewer columns.", str(caught.exception))
        # The other direction: 11 cut points give 12 bands, so the table can
        # have (12 + 1) x 5 x 3 = 195 cells.
        answer = tab.table(["age", "marital", "sex"],
                           {"age": {"bands": list(range(5, 60, 5))}})
        self.assertEqual(40, sum(cell["rows"] for cell in answer["cells"]))

    def test_a_grouping_names_a_column_of_the_table(self):
        tab, _summary = _tools()
        with self.assertRaises(section_session.GroupingRefused) as caught:
            tab.table(["marital", "sex"], {"age": OWNER_BANDS})
        self.assertEqual("Name each grouped column in columns.",
                         str(caught.exception))


class TheSummaryByTests(unittest.TestCase):
    def test_summarize_by_takes_the_new_variable_as_by(self):
        tab, summary = _tools()
        section_session.make_temporary(
            tab, {"name": "agegroup", "from": "age", "bands": [15, 20]})
        answer = summary.summarize({"column": "hours", "by": "tmp_agegroup"})
        groups = {group["label"]: group for group in answer["groups"]}
        self.assertEqual(["0 to 14", "15 to 19", "20 and over", "missing"],
                         list(groups))
        # The children have no hours, so their group has no number and
        # gets its counts only.
        self.assertEqual({"code": 1, "label": "0 to 14", "rows": 12,
                          "missing": 12}, groups["0 to 14"])
        # Hand count of the teenagers' hours 10 to 19: the mean is 14.5,
        # the squared deviations sum to 82.5, so the SD is the root of
        # 82.5 / 9 = 3.03. p10: P = 1, (10 + 11) / 2; p25: 2.5, the 3rd
        # (12); p50: 5, (14 + 15) / 2; p75: 7.5, the 8th (17); p90: 9,
        # (18 + 19) / 2.
        self.assertEqual({
            "code": 2, "label": "15 to 19", "rows": 10, "missing": 0,
            "mean": 14.5, "sd": 3.03, "min": 10, "max": 19, "p10": 10.5,
            "p25": 12, "median": 14.5, "p75": 17, "p90": 18.5},
            groups["15 to 19"])
        self.assertEqual((16, 35, 20, 50),
                         tuple(groups["20 and over"][key]
                               for key in ("rows", "mean", "min", "max")))
        # The two blank ages have the hours 40 and blank: one number. A
        # group of 1 gets its statistics, with no SD (owner, 2026-10-04:
        # "yes remove that binding").
        self.assertEqual({"code": None, "label": "missing", "rows": 2,
                          "missing": 1, "mean": 40, "min": 40, "max": 40,
                          "p10": 40, "p25": 40, "median": 40, "p75": 40,
                          "p90": 40}, groups["missing"])
        # The line of all rows keeps every number. The 27 hours: 10 to 19
        # (sum 145), 20 to 50 in steps of 2 (sum 560) and 40, so the sum
        # is 745 and the mean 745 / 27 = 27.59. Sorted, P = 27 * 50 / 100 =
        # 13.5, so the median is the 14th number, 26.
        whole = answer["all_rows"]
        self.assertEqual((40, 13, 26, 27.59, 10, 50),
                         (whole["rows"], whole["missing"], whole["median"],
                          whole["mean"], whole["min"], whole["max"]))
        self.assertIn("sd", whole)
        self.assertNotIn("note", whole)

    def test_an_unknown_temporary_by_is_refused_in_one_line(self):
        tab, summary = _tools()
        with self.assertRaises(section_session.CrossTabRefused) as caught:
            summary.summarize({"column": "hours", "by": "tmp_agegroup"})
        self.assertEqual("tmp_agegroup does not exist in this session. Make "
                         "it with make_variable first.", str(caught.exception))
        with self.assertRaises(section_session.CrossTabRefused) as caught:
            tab.table(["tmp_agegroup", "sex"])
        self.assertEqual("tmp_agegroup does not exist in this session. Make "
                         "it with make_variable first.", str(caught.exception))


class TheSmallGroupTests(unittest.TestCase):
    """Every group with a number gets its statistics, and the line of all
    rows keeps its mean, minimum, maximum and SD.

    The owner cancelled the small-group fix on 2026-10-04: "Regarding the
    privacy gap, that's fine! All the information is sandboxed anyway, so
    forget about that... dont make it too binding". He removed the 10-person
    rule: "yes remove that binding". The verifier's probe: A holds 12 people
    aged 30 to 41, B 1 person aged 99 and C 9 people aged 50 to 58."""

    def answer(self, ages, groups):
        tab, summary = _tools({"age": ages, "sex": groups})
        return summary.summarize({"column": "age", "by": "sex"})

    def test_the_line_of_all_rows_keeps_its_numbers_next_to_a_group_of_1(self):
        answer = self.answer([*range(30, 42), 99], [1.0] * 12 + [2.0])
        whole = answer["all_rows"]
        self.assertNotIn("note", whole)
        # 13 numbers: 30 to 41 sum to 426, and 99 gives 525, so the mean is
        # 525 / 13 = 40.38. P = 13 * 50 / 100 = 6.5: the 7th number, 36.
        self.assertEqual((13, 0, 40.38, 30, 99, 36),
                         (whole["rows"], whole["missing"], whole["mean"],
                          whole["min"], whole["max"], whole["median"]))
        self.assertIn("sd", whole)
        # The group of 1 gives its one age as the mean, min and max, and no
        # SD, because the SD needs 2 numbers.
        self.assertEqual({"code": 2, "label": "Female", "rows": 1,
                          "missing": 0, "mean": 99, "min": 99, "max": 99,
                          "p10": 99, "p25": 99, "median": 99, "p75": 99,
                          "p90": 99}, answer["groups"][1])

    def test_a_temporary_variable_as_by_gives_each_group_its_numbers(self):
        tab, summary = _tools({"age": [*range(30, 42), 99, *range(50, 59)]})
        made = section_session.make_temporary(
            tab, {"name": "band", "from": "age", "bands": [50, 60]})
        # The first band holds 12 people and starts at the minimum, 30.
        self.assertEqual([("30 to 49", 12), ("50 to 59", 9),
                          ("60 and over", 1), ("missing", 0)],
                         _categories(made))
        answer = summary.summarize({"column": "age", "by": "tmp_band"})
        lines = {group["label"]: group for group in answer["groups"]}
        # The group of 9, aged 50 to 58: the mean 54, the min 50, the max
        # 58. The squared deviations sum to 60, so the SD is the root of
        # 60 / 8 = 2.74.
        self.assertEqual((9, 54, 50, 58, 2.74),
                         tuple(lines["50 to 59"][key] for key in
                               ("rows", "mean", "min", "max", "sd")))
        self.assertEqual((1, 99, 99, 99),
                         tuple(lines["60 and over"][key] for key in
                               ("rows", "mean", "min", "max")))
        self.assertNotIn("sd", lines["60 and over"])
        self.assertEqual((30, 99), (answer["all_rows"]["min"],
                                    answer["all_rows"]["max"]))


class TheRefusalTests(unittest.TestCase):
    def refused(self, arguments, reason, *, tab=None, before_read=True):
        """One refusal: its one line, no data read when ``before_read``, and
        the variables of the session as before."""
        loads: list = []
        if tab is None:
            tab, _summary = _tools(loads=loads)
        before = dict(tab.temporary)
        with self.assertRaises(section_session.CrossTabRefused) as caught:
            section_session.make_temporary(tab, arguments)
        self.assertEqual(reason, str(caught.exception))
        self.assertNotIn("\n", str(caught.exception))
        if before_read:
            self.assertEqual([], loads)
        self.assertEqual(before, tab.temporary)

    def test_a_row_key_an_identifier_or_free_text_is_refused(self):
        for source, spec, reason in (
            ("person_key", {"bands": [5]}, "person_key is refused: it is a row key."),
            ("line_id", {"bands": [5]}, "line_id is refused: it identifies rows."),
            ("pid_code", {"groups": [{"codes": [1], "label": "a"}]},
             "pid_code is refused: it identifies rows."),
            ("comment", {"groups": [{"codes": ["x"], "label": "a"}]},
             "comment is refused: it holds free text."),
            ("nowhere", {"bands": [5]}, "Name one column of the assembled dataset."),
        ):
            with self.subTest(source=source):
                self.refused({"name": "x", "from": source, **spec}, reason)

    def test_free_text_found_in_the_data_is_refused_with_no_value(self):
        # remark has no free-text status in its profile (it is withheld for
        # its 45 values), so the data read finds the text.
        data = _data(remark=["SECRET_TEXT_5521"] + ["12"] * 39)
        self.refused({"name": "x", "from": "remark", "bands": [5]},
                     "remark is refused: it holds free text, not numbers.",
                     tab=_tools(data)[0], before_read=False)
        # The other direction: the same column with numbers only is
        # admitted, as in summarize_by.
        tab, _summary = _tools(_data(remark=["3"] + ["12"] * 39))
        made = section_session.make_temporary(
            tab, {"name": "x", "from": "remark", "bands": [5]})
        # The minimum 3 is 0 or more, so the first band starts at it.
        self.assertEqual([("3 to 4", 1), ("5 and over", 39), ("missing", 0)],
                         _categories(made))

    def test_more_than_20_categories_are_refused(self):
        self.refused({"name": "x", "from": "age", "bands": list(range(1, 21))},
                     "The new variable would have 21 categories. The limit is 20.")
        groups = [{"codes": [code], "label": f"g{code}"} for code in range(21)]
        self.refused({"name": "x", "from": "district", "groups": groups},
                     "The new variable would have 21 categories. The limit is 20.")
        # 20 named groups and an "other" group give 21: refused after the
        # read.
        self.refused({"name": "x", "from": "district", "groups": groups[:20]},
                     "The new variable would have 21 categories. The limit is 20.",
                     before_read=False)
        # The other direction: 19 cut points give 20 categories, and 20
        # groups that name every code give no "other".
        tab, _summary = _tools()
        made = section_session.make_temporary(
            tab, {"name": "x", "from": "age", "bands": list(range(1, 20))})
        self.assertEqual(20, len(made.labels))
        data = _data(district=[index % 20 for index in range(40)])
        tab, _summary = _tools(data)
        made = section_session.make_temporary(
            tab, {"name": "y", "from": "district", "groups": groups[:20]})
        self.assertEqual(20, len(made.labels))

    def test_the_shape_of_the_request(self):
        for arguments, reason in (
            ({"name": "Age Group", "from": "age", "bands": [15]},
             "Name the variable with a lowercase letter, then lowercase "
             "letters, digits or _, for example agegroup."),
            ({"name": "x", "from": "age"}, "Give either bands or groups for age."),
            ({"name": "x", "from": "age", "bands": [15],
              "groups": [{"codes": [1], "label": "a"}]},
             "Give either bands or groups for age."),
            ({"name": "x", "from": "age", "bands": [20, 15]},
             "Give 1 to 19 cut points in increasing order."),
            ({"name": "x", "from": "age", "bands": [15], "labels": ["a"]},
             "Give 2 labels of 1 to 60 characters, one for each band."),
            ({"name": "x", "from": "marital",
              "groups": [{"codes": [7], "label": "a"}]},
             "marital has no code 7."),
            ({"name": "x", "from": "marital",
              "groups": [{"codes": [1], "label": "a"},
                         {"codes": [1.0], "label": "b"}]},
             "The code 1 is in two groups."),
            ({"name": "x", "from": "marital",
              "groups": [{"codes": [1], "label": "two\nlines"}]},
             "Give each group a label of 1 to 60 characters."),
            ({"name": "x", "from": "marital",
              "groups": [{"codes": ["one"], "label": "a"}]},
             "Each code of marital is a number."),
            (None, "Name the variable and the column that it comes from."),
        ):
            with self.subTest(arguments=arguments):
                self.refused(arguments, reason)

    def test_a_name_is_replaced_only_when_the_request_says_so(self):
        tab, _summary = _tools()
        first = section_session.make_temporary(
            tab, {"name": "agegroup", "from": "age", "bands": [15, 20]})
        self.refused({"name": "tmp_agegroup", "from": "age", "bands": [30]},
                     "tmp_agegroup exists in this session. Send replace true "
                     "to replace it.", tab=tab)
        self.assertIs(first, tab.temporary["tmp_agegroup"])
        second = section_session.make_temporary(tab, {
            "name": "tmp_agegroup", "from": "age", "bands": [30],
            "replace": True})
        self.assertIs(second, tab.temporary["tmp_agegroup"])
        self.assertEqual([("0 to 29", 26), ("30 and over", 12), ("missing", 2)],
                         _categories(second))

    def test_a_dataset_column_or_a_temporary_source_is_refused(self):
        profiles = _profiles([{"variable": "tmp_old",
                               "rule_based_type": "continuous"}])
        tab, _summary = _tools(_data(tmp_old=[1] * 40), profiles=profiles)
        self.refused({"name": "old", "from": "age", "bands": [15]},
                     "tmp_old is a column of the assembled dataset. Choose "
                     "another name.", tab=tab)
        section_session.make_temporary(
            tab, {"name": "agegroup", "from": "age", "bands": [15]})
        self.refused({"name": "again", "from": "tmp_agegroup", "bands": [1]},
                     "tmp_agegroup is a temporary variable. Make the new "
                     "variable from its source column.", tab=tab)


def _geo_case(test):
    """A SectionSessionCase whose GEO payload also holds an invented age,
    marital and sex column, and the loader of its 40 rows."""
    session_tests.SectionSessionCase.setUp(test)
    shared = geo.geo_shared(test)
    for name, label, storage, distinct, kind in (
            ("age", "Age in years", "double", 114, "continuous"),
            ("marital", "Marital status", "byte", 4, "categorical"),
            ("sex", "Sex", "byte", 2, "binary")):
        column = geo._column(name, label, storage, distinct, kind=kind)
        column["has_categorical_profile"] = kind != "continuous"
        shared["columns"].append(column)
    categories = geo.geo_categories()
    for name, labels in (("marital", ["Married", "Living together",
                                      "Never married", "Widowed"]),
                         ("sex", ["Male", "Female"])):
        categories["columns"].append({
            "variable": name, "kind": "numeric",
            "distinct_nonmissing": len(labels), "status": "enumerated",
            "withheld_reason": None,
            "values": [{"raw_value": str(code), "value_label": label,
                        "effective_value_label": label, "n_obs": 1,
                        "value_kind": "numeric"}
                       for code, label in enumerate(labels, start=1)]})
    test.build = geo.write_geo_payload(test, shared=shared, categories=categories)
    test.columns = {
        "hhid": list(range(40)), "pid": [1] * 40,
        "Region": [1, 2] * 20, "Urban_Rural": [1] * 40,
        "district_name": ["Other place"] * 40, "income": list(HOURS),
        "age": list(AGE), "marital": list(MARITAL), "sex": list(SEX)}


class TheSessionTests(unittest.TestCase):
    """The tool in the fill and the lstatus session, its memory and files."""

    def setUp(self):
        _geo_case(self)
        self.lines: list = []

    def fill(self, requests, *, loader=True, batch=None):
        runners: list = []
        self.batches = getattr(self, "batches", 0) + 1
        section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=["subnatid1", "urban"],
            find=geo.good_find(), batch_id=batch or f"b{self.batches}",
            runner_factory=geo.factory(runners, requests),
            column_loader=(lambda: self.columns) if loader else None,
            status=lambda **fields: self.lines.append(fields))
        return runners[0]

    def test_the_fill_offers_the_tool_and_the_variable_works_in_both_tools(self):
        runner = self.fill([
            [(MAKE, {"name": "agegroup", "from": "age", "bands": [15, 20]})],
            [(CROSSTAB, {"columns": ["tmp_agegroup", "marital", "sex"]})],
            [(SUMMARY, {"column": "income", "by": "tmp_agegroup"})],
            [(CROSSTAB, {"columns": ["age", "marital"],
                         "groupings": {"age": OWNER_BANDS}})],
        ])
        tools = {tool["name"]: tool for tool in runner.tools}
        names = [column["variable"] for column in geo.geo_columns()] + [
            "age", "marital", "sex"]
        # CHANGED (2026-10-07, small [s] context): "from" and the cross-tab
        # columns are strings with their short descriptions, and the first
        # message lists the column names once. The assertions were that the
        # enum of "from" and the first "anyOf" branch of the cross-tab held
        # every column name. Owner, 2026-10-06: "no thats fine... we need
        # descriptions".
        made = tools[MAKE]["input_schema"]["properties"]["from"]
        items = tools[CROSSTAB]["input_schema"]["properties"]["columns"]["items"]
        self.assertNotIn("enum", json.dumps([made, items]))
        self.assertEqual(section_session.COLUMN_DESCRIPTION, made["description"])
        self.assertEqual(section_session.TEMPORARY_DESCRIPTION,
                         items["description"])
        self.assertEqual(names, json.loads(runner.texts[0])["column_names"])
        self.assertIn("Use `make_variable`", runner.system)
        self.assertIn("0-14, 15-19 and 20 and over", runner.system)
        made, table, summary, grouped = (reply[0] for reply in runner.replies)
        self.assertEqual(("made", "tmp_agegroup"), (made["status"], made["name"]))
        self.assertEqual([12, 10, 16, 2],
                         [line["rows"] for line in made["categories"]])
        self.assertEqual(9, _cells(table)[("20 and over", "Married", "Female")])
        self.assertEqual(14.5, summary["groups"][1]["mean"])
        self.assertEqual(12, _cells(grouped)[("0 to 14", "missing")])
        actions = [fields.get("action") for fields in self.lines
                   if fields.get("action")]
        self.assertIn("making tmp_agegroup from age", actions)
        self.assertIn("cross-tabulating tmp_agegroup × marital × sex", actions)
        self.assertIn("summarizing income by tmp_agegroup", actions)
        # The other direction: a fill with no column loader has no tool and
        # no passage.
        runner = self.fill([[("read_column_profiles", {"columns": ["age"]})]],
                           loader=False)
        self.assertNotIn(MAKE, [tool["name"] for tool in runner.tools])
        self.assertNotIn("make_variable", runner.system)

    def test_the_variable_is_gone_in_a_new_session(self):
        first = self.fill([[(MAKE, {"name": "agegroup", "from": "age",
                                    "bands": [15, 20]})],
                           [(CROSSTAB, {"columns": ["tmp_agegroup", "sex"]})]])
        self.assertEqual(40, first.replies[1][0]["total_rows"])
        second = self.fill([[(CROSSTAB, {"columns": ["tmp_agegroup", "sex"]})],
                            [(SUMMARY, {"column": "income",
                                        "by": "tmp_agegroup"})]])
        refusal = ("tmp_agegroup does not exist in this session. Make it with "
                   "make_variable first.")
        self.assertEqual([{"status": "refused", "reason": refusal}] * 2,
                         [reply[0] for reply in second.replies])

    def test_nothing_about_the_variable_is_written_to_a_file(self):
        before = {path: path.read_bytes() for path in self.root.rglob("*")
                  if path.is_file()}
        self.fill([
            [(MAKE, {"name": "agegroup", "from": "age", "bands": [15, 20],
                     "labels": ["LABEL_KID_7731", "LABEL_TEEN_7731",
                                "LABEL_ADULT_7731"]})],
            [(MAKE, {"name": "unionmark", "from": "marital", "groups": [
                {"codes": [1, 2], "label": "LABEL_UNION_7731"}]})],
            [(CROSSTAB, {"columns": ["tmp_agegroup", "tmp_unionmark"]})],
            [(CROSSTAB, {"columns": ["age", "sex"], "groupings": {
                "age": {"bands": [15], "labels": ["LABEL_ONE_7731",
                                                   "LABEL_TWO_7731"]}}})],
            [(SUMMARY, {"column": "income", "by": "tmp_unionmark"})],
        ], batch="b-files")
        written = {path: path.read_bytes() for path in self.root.rglob("*")
                   if path.is_file()}
        changed = [path for path in written if before.get(path) != written[path]]
        self.assertTrue(any(path.suffix == ".jsonl" for path in changed))
        for path in changed:
            text = path.read_bytes().decode("utf-8", "replace")
            with self.subTest(path=path.name):
                self.assertNotIn("tmp_agegroup", text)
                self.assertNotIn("tmp_unionmark", text)
                self.assertNotIn("7731", text)
                self.assertNotIn("0 to 14", text)
        # The request log keeps the tool names only.
        rows = [json.loads(line) for path in changed if path.suffix == ".jsonl"
                for line in path.read_text().splitlines()]
        self.assertEqual([[MAKE], [MAKE], [CROSSTAB], [CROSSTAB], [SUMMARY]],
                         [row["tool_calls"] for row in rows][:5])

    def test_a_request_is_progress_once_per_new_definition(self):
        same = (MAKE, {"name": "agegroup", "from": "age", "bands": [15, 20],
                       "replace": True})
        runner = self.fill([[same], [same], [same], [same], [same]])
        # The first request is progress, and three repeats stop the fill.
        self.assertEqual(4, runner.requests)
        self.assertEqual("replaced", runner.replies[1][0]["status"])
        # The other direction: each new definition, a new grouping and a
        # replaced variable in the cross-tab are progress.
        runner = self.fill([
            [(MAKE, {"name": "agegroup", "from": "age", "bands": [15, 20]})],
            [(CROSSTAB, {"columns": ["tmp_agegroup", "sex"]})],
            [(MAKE, {"name": "agegroup", "from": "age", "bands": [30],
                     "replace": True})],
            [(CROSSTAB, {"columns": ["tmp_agegroup", "sex"]})],
            [(CROSSTAB, {"columns": ["age", "sex"],
                         "groupings": {"age": {"bands": [30]}}})],
            [(CROSSTAB, {"columns": ["age", "sex"],
                         "groupings": {"age": {"bands": [40]}}})],
        ])
        self.assertEqual(6, runner.requests)
        self.assertEqual(0, runner.dispatch.__self__.consecutive_no_progress)
        # Each new definition of one name is progress, so five replacements
        # in a row do not stop the fill.
        runner = self.fill([[(MAKE, {"name": "agegroup", "from": "age",
                                     "bands": [cut], "replace": True})]
                            for cut in (15, 20, 25, 30, 35)])
        self.assertEqual(5, runner.requests)
        self.assertEqual(["made", "replaced", "replaced", "replaced", "replaced"],
                         [reply[0]["status"] for reply in runner.replies])
        self.assertEqual(0, runner.dispatch.__self__.consecutive_no_progress)
        # A refusal is no progress.
        refused = (MAKE, {"name": "x", "from": "hhid", "bands": [5]})
        runner = self.fill([[refused], [refused], [refused], [same]])
        self.assertEqual(3, runner.requests)
        self.assertEqual("hhid is refused: it identifies rows.",
                         runner.replies[0][0]["reason"])

    def test_the_lstatus_session_offers_the_tool(self):
        holder = {}

        def factory(_provider, system, tools, dispatch, *, observer=None):
            holder.update(system=system, tools=tools, dispatch=dispatch)
            return session_tests.ScriptedRunner(dispatch, observer,
                                                lambda _dispatch: None)

        def lstatus(loader):
            holder.clear()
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
            return dict(holder)

        held = lstatus(lambda: {"worked": [1, 2] * 6,
                                "searched": list(range(12))})
        self.assertIn(MAKE, [tool["name"] for tool in held["tools"]])
        # CHANGED (2026-10-05, option B): the lstatus specialist prompt is
        # gone, so this session has the prompt of a variable agent, which
        # has no passage of these tools. lstatus is in the LS fill, and the
        # fill prompt of an LS session with these tools holds the passages.
        # The assertions were on the system prompt of the lstatus session.
        # The owner asked to "move lstatus onto the normal LS fill with the
        # coming routes".
        fill = section_session.prompt_for_tools(
            section_session.prompt_for_section(
                section_session.FILL_PROMPT.read_text(encoding="utf-8"), "LS"),
            held["tools"])
        self.assertIn("Use `make_variable`", fill)
        made = json.loads(held["dispatch"](MAKE, {
            "name": "searchgroup", "from": "searched", "bands": [6]}))
        # The minimum 0 is 0 or more, so the first band starts at it.
        self.assertEqual([("0 to 5", 6), ("6 and over", 6), ("missing", 0)],
                         [(line["label"], line["rows"])
                          for line in made["categories"]])
        table = json.loads(held["dispatch"](CROSSTAB, {
            "columns": ["tmp_searchgroup", "worked"]}))
        self.assertEqual(12, table["total_rows"])
        held = lstatus(None)
        self.assertNotIn(MAKE, [tool["name"] for tool in held["tools"]])
        self.assertNotIn("make_variable", held["system"])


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
                    text, [{"name": MAKE}, {"name": SUMMARY}])
                self.assertEqual(1, offered.count("`make_variable`"))
                self.assertIn("0-14, 15-19 and 20 and over", offered)
                self.assertIn("the cut points 15 and 20", offered)
                bare = section_session.prompt_for_tools(text, [])
                self.assertNotIn("make_variable", bare)
                self.assertNotIn("<!--", bare)
                self.assertNotIn("<!--", offered)

    def test_the_conversation_asks_for_the_groups_and_never_picks_them(self):
        text = (HERE.parent / "prompts" / "card-conversation.md").read_text(
            encoding="utf-8")
        offered = " ".join(section_session.prompt_for_tools(
            text, [{"name": MAKE}]).split())
        self.assertIn("use the groups that the person named in the message, "
                      "or ask the person for the groups", offered)
        self.assertIn("Never choose the groups yourself.", offered)

    def test_the_schemas_name_the_temporary_variables(self):
        names = ["age", "marital"]
        crosstab = section_session._crosstab_schema(names)
        items = crosstab["input_schema"]["properties"]["columns"]["items"]
        # CHANGED (2026-10-07, small [s] context): a column of the cross-tab
        # and "by" of summarize_by are strings whose description names the
        # temporary variables (tmp_<name>). The assertions were the "anyOf"
        # of the enum of ``names`` and TEMPORARY_PATTERN. The tools still
        # refuse an unknown name (test_card_modes.py). Owner, 2026-10-06:
        # "no thats fine... we need descriptions".
        self.assertEqual({"type": "string", "minLength": 1,
                          "description": section_session.TEMPORARY_DESCRIPTION},
                         items)
        self.assertIn("tmp_<name>", items["description"])
        self.assertIn("groupings", crosstab["input_schema"]["properties"])
        by = section_session._summary_schema(names)["input_schema"][
            "properties"]["by"]
        self.assertEqual(["string", "null"], by["type"])
        self.assertIn("tmp_<name>", by["description"])
        self.assertTrue(re.fullmatch(section_session.TEMPORARY_PATTERN[1:-1],
                                     "tmp_agegroup"))
        self.assertIsNone(re.fullmatch(section_session.TEMPORARY_PATTERN[1:-1],
                                       "agegroup"))


if __name__ == "__main__":
    unittest.main()
