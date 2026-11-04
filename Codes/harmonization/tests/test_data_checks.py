"""count_where and household_check, the two check tools (2026-10-04).

The owner asked "what other tools do you expect the agent to need but not
there? think like a harmonizer". Of the four tools that came back, he
answered "ok do 1 and 2":

1. count_where counts the rows that meet a condition of the scope language,
   with the three-valued logic of the proposals. The answer gives the
   count, its percent of all rows and of the "among" rows, the unknown
   rows, and with "by" the same for each group.
2. household_check checks the households of the approved hhid, or of the
   prep key when hhid is not approved yet: "constant", "size" and
   "composition". It gives counts only.

Every column, code, value and household in here is invented, and each
count was made by hand from the rows written below. No model call and no
network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import card_conversation  # noqa: E402
import code_built  # noqa: E402
import data_checks  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_choices  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_data_questions as questions  # noqa: E402
import test_section_session as session_tests  # noqa: E402

COUNT = data_checks.COUNT_TOOL
HOUSEHOLD = data_checks.HOUSEHOLD_TOOL
N = float("nan")


def eq(reference, value):
    return {"input": reference, "operator": "eq", "value": value}


def gld(name):
    return {"gld_variable": name}


def src(name):
    return {"source_id": name}


# ---------------------------------------------------------------------------
# the invented labor survey of 20 people (count_where)
# ---------------------------------------------------------------------------
#
# row  lstatus industrycat10 whours age urban   row  lstatus industrycat10 whours age urban
#  0     1        3           40    30   1      10     3        .            .    60   1
#  1     1        .           35    25   1      11     3        .            .    70   1
#  2     1        .           20    45   0      12     3        .            .    16   0
#  3     1        5            .    50   0      13     .        .            .    10   1
#  4     1        7           10    19   1      14     .        .            .     8   0
#  5     1        .            .    33   0      15     1        2           30    13   1
#  6     2        .            0    22   1      16     3        .            .    12   1
#  7     2        .           15    28   1      17     .        .            .     .   0
#  8     2        .            .    31   0      18     2        .            .     .   1
#  9     2        .            5    40   0      19     1        .           25    14   .
#
# minlaborage is 15 in every row. q_work (an assembled column) is 1 where
# lstatus is 1, 2 where lstatus is 2 or 3, and blank where lstatus is
# blank. branch (an assembled industry code) is blank where industrycat10
# is blank. age_src (an assembled column) holds the ages.
LSTATUS = [1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, N, N, 1, 3, N, 2, 1]
INDUSTRY = [3, N, N, 5, 7, N, N, N, N, N, N, N, N, N, N, 2, N, N, N, N]
WHOURS = [40, 35, 20, N, 10, N, 0, 15, N, 5, N, N, N, N, N, 30, N, N, N, 25]
AGE = [30, 25, 45, 50, 19, 33, 22, 28, 31, 40, 60, 70, 16, 10, 8, 13, 12, N, N, 14]
URBAN = [1, 1, 0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1, 0, 1, 1, 0, 1, N]
Q_WORK = [1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, N, N, 1, 2, N, 2, 1]
BRANCH = [1010, N, N, 4100, 4920, N, N, N, N, N, N, N, N, N, N, 111, N, N, N, N]
DISTRICT = ["North", "South"] * 10
REMARK = ["SECRET_REMARK_8812"] + [""] * 19
# The brief's examples, in the condition language of a scope.
EMPLOYED = eq(gld("lstatus"), 1)
NO_INDUSTRY = {"all": [EMPLOYED, eq(gld("industrycat10"), None)]}
UNEMPLOYED_WITH_HOURS = {"all": [
    eq(gld("lstatus"), 2),
    {"input": gld("whours"), "operator": "gt", "value": 0}]}
BELOW_MINLABORAGE = {"all": [
    {"left": gld("age"), "operator": "lt", "right": gld("minlaborage")},
    {"input": gld("lstatus"), "operator": "ne", "value": None}]}


def _identity(index: int) -> dict:
    return {"survey_id": "TST_2024_LFS", "input_revision": "invented",
            "shared_payload_sha256": "0" * 64,
            "result_revision": f"{index + 1:064x}", "approval_scope": "complete"}


def store_of(columns: dict) -> approved_columns.ApprovedColumns:
    """A real store of approved columns that holds these invented results."""
    store = approved_columns.ApprovedColumns()
    for index, (name, values) in enumerate(columns.items()):
        store.add(name, list(values), _identity(index))
    return store


def labor_store() -> approved_columns.ApprovedColumns:
    return store_of({"lstatus": LSTATUS, "industrycat10": INDUSTRY,
                     "whours": WHOURS, "age": AGE, "minlaborage": [15] * 20,
                     "urban": URBAN})


def _record(name, kind, storage, distinct):
    return {"variable": name, "rule_based_type": kind, "storage_type": storage,
            "distinct_nonmissing": distinct}


def labor_profiles():
    columns = [
        _record("q_work", "categorical", "byte", 2),
        _record("branch", "continuous", "int", 60),
        _record("age_src", "continuous", "double", 18),
        _record("line_no", "categorical", "byte", 20),
        _record("person_code", "numeric_id", "long", 20),
        _record("remark", "text_string", "str40", 1),
        _record("district", "categorical_string", "str20", 2),
    ]
    categories = [
        {"variable": "q_work", "kind": "numeric", "status": "enumerated",
         "values": [{"raw_value": "1", "value_label": "Yes"},
                    {"raw_value": "2", "value_label": "No"}]},
        {"variable": "branch", "kind": "numeric", "status": "withheld",
         "distinct_nonmissing": 60,
         "withheld_reason": "more_than_40_distinct_values", "values": []},
        {"variable": "remark", "kind": "string", "status": "withheld",
         "withheld_reason": "free_text_values_not_enumerated", "values": []},
        {"variable": "district", "kind": "string", "status": "enumerated",
         "values": [{"raw_value": "North", "value_label": ""},
                    {"raw_value": "South", "value_label": ""}]},
    ]
    return columns, section_session.ColumnProfileStore(columns, {"columns": categories})


def labor_data():
    return {"q_work": list(Q_WORK), "branch": list(BRANCH), "age_src": list(AGE),
            "line_no": list(range(1, 21)), "person_code": list(range(101, 121)),
            "remark": list(REMARK), "district": list(DISTRICT)}


class _Case(unittest.TestCase):
    """An invented survey folder, the binding of its run, and the tools."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.survey = Path(temporary.name) / "TST_2024_LFS"
        self.survey.mkdir()
        self.folder = Path(plan_choices.plan_file(self.survey)).parent
        data_checks.clear()
        self.addCleanup(data_checks.clear)
        self.loads: list = []

    def tools(self, data, profiles, columns, *, store=None, bind=True,
              row_keys=("line_no",)):
        def loader():
            self.loads.append(1)
            return data

        self.tab = section_session.CrossTabulator(profiles, loader, list(row_keys))
        if bind:
            data_checks.bind_run(self.survey, store)
        return data_checks.DataChecks(self.tab, {"columns": columns}, self.folder)

    def labor(self, *, store=True, bind=True):
        columns, profiles = labor_profiles()
        return self.tools(labor_data(), profiles, columns,
                          store=labor_store() if store else None, bind=bind)

    def refused(self, call, reason, *, read=False):
        """The call is refused with this one line. ``read`` False: the
        refusal comes before the data read."""
        self.loads.clear()
        with self.assertRaises((data_checks.CheckRefused,
                                section_session.CrossTabRefused)) as caught:
            call()
        self.assertEqual(reason, str(caught.exception))
        self.assertNotIn("\n", str(caught.exception))
        if not read:
            self.assertEqual([], self.loads, "the data was read before the refusal")


def _line(answer):
    return answer["all_rows"]


class TheBriefExamplesTests(_Case):
    """The three examples of the brief, on approved GLD results."""

    def test_the_employed_with_no_industry_among_the_employed(self):
        checks = self.labor()
        answer, _key = checks.count({"condition": NO_INDUSTRY, "among": EMPLOYED})
        # By hand: lstatus 1 in rows 0-5, 15 and 19 (8 people); industrycat10
        # is blank in rows 1, 2, 5 and 19. Rows 13, 14 and 17 have no
        # lstatus and no industry, so the condition is open there.
        self.assertEqual({"rows": 20, "count": 4, "percent": 20.0, "unknown": 3,
                          "among": {"rows": 8, "unknown_rows": 3, "count": 4,
                                    "percent": 50.0, "unknown": 0}},
                         _line(answer))
        self.assertEqual(data_checks.COUNT_RULE, answer["rule"])
        # The other direction: the employed with an industry.
        answer, _key = checks.count({"condition": {"all": [
            EMPLOYED, {"input": gld("industrycat10"), "operator": "ne",
                       "value": None}]}, "among": EMPLOYED})
        self.assertEqual((4, 50.0), (_line(answer)["among"]["count"],
                                     _line(answer)["among"]["percent"]))

    def test_the_groups_of_by_urban(self):
        checks = self.labor()
        answer, _key = checks.count({"condition": NO_INDUSTRY, "among": EMPLOYED,
                                     "by": gld("urban")})
        self.assertEqual(gld("urban"), answer["by"])
        groups = {group["label"]: group for group in answer["groups"]}
        self.assertEqual(["Rural", "Urban", "missing"],
                         [group["label"] for group in answer["groups"]])
        # By hand: urban 1 is rows 0, 1, 4, 6, 7, 10, 11, 13, 15, 16, 18;
        # urban 0 is rows 2, 3, 5, 8, 9, 12, 14, 17; row 19 has no urban.
        self.assertEqual({"code": 1, "label": "Urban", "rows": 11, "count": 1,
                          "percent": 9.1, "unknown": 1,
                          "among": {"rows": 4, "unknown_rows": 1, "count": 1,
                                    "percent": 25.0, "unknown": 0}},
                         groups["Urban"])
        self.assertEqual({"code": 0, "label": "Rural", "rows": 8, "count": 2,
                          "percent": 25.0, "unknown": 2,
                          "among": {"rows": 3, "unknown_rows": 2, "count": 2,
                                    "percent": 66.7, "unknown": 0}},
                         groups["Rural"])
        self.assertEqual({"code": None, "label": "missing", "rows": 1, "count": 1,
                          "percent": 100.0, "unknown": 0,
                          "among": {"rows": 1, "unknown_rows": 0, "count": 1,
                                    "percent": 100.0, "unknown": 0}},
                         groups["missing"])
        # The groups add up to the line of all rows.
        self.assertEqual((20, 4, 3), tuple(
            sum(group[key] for group in answer["groups"])
            for key in ("rows", "count", "unknown")))

    def test_the_unemployed_with_hours_above_zero(self):
        answer, _key = self.labor().count({"condition": UNEMPLOYED_WITH_HOURS})
        # By hand: lstatus 2 in rows 6 (0 hours), 7 (15), 8 (blank), 9 (5)
        # and 18 (blank). The count is rows 7 and 9. A blank whours leaves
        # rows 8 and 18 open, and a blank lstatus leaves rows 13, 14 and 17
        # open, since their whours is blank too.
        self.assertEqual({"rows": 20, "count": 2, "percent": 10.0, "unknown": 5},
                         _line(answer))

    def test_the_people_below_minlaborage_with_a_labor_status(self):
        answer, _key = self.labor().count({"condition": BELOW_MINLABORAGE})
        # By hand: ages below 15 in rows 13, 14, 15, 16 and 19; rows 15, 16
        # and 19 have a labor status. Row 18 has a labor status and no age,
        # so it is open; row 17 has neither, so its condition is false.
        self.assertEqual({"rows": 20, "count": 3, "percent": 15.0, "unknown": 1},
                         _line(answer))
        # The other direction: at or above minlaborage.
        answer, _key = self.labor().count({"condition": {"all": [
            {"left": gld("age"), "operator": "ge", "right": gld("minlaborage")},
            {"input": gld("lstatus"), "operator": "ne", "value": None}]}})
        # Rows 0 to 12 have an age of 15 or more and a labor status.
        self.assertEqual((13, 1), (_line(answer)["count"], _line(answer)["unknown"]))

    def test_ne_on_a_blank_is_in_the_count_and_unknown(self):
        answer, _key = self.labor().count({"condition": {"all": [
            EMPLOYED, {"input": gld("industrycat10"), "operator": "ne",
                       "value": 3}]}})
        # A scope selects rows 1 to 5, 15 and 19: ne is true on a blank. Of
        # them, rows 1, 2, 5 and 19 have no industry, so they are unknown,
        # and rows 13, 14 and 17 are unknown too.
        self.assertEqual({"rows": 20, "count": 7, "percent": 35.0, "unknown": 7,
                          "unknown_in_count": 4}, _line(answer))
        # The other direction: with no blank in the test, no unknown row is
        # in the count.
        answer, _key = self.labor().count({"condition": eq(gld("lstatus"), 3)})
        self.assertNotIn("unknown_in_count", _line(answer))
        self.assertEqual((4, 3), (_line(answer)["count"], _line(answer)["unknown"]))

    def test_the_count_is_the_selection_of_a_scope(self):
        """The count is what proposal_executor's interpreter selects with the
        same condition, row by row."""
        import proposal_executor

        approved = {"lstatus": LSTATUS, "industrycat10": INDUSTRY,
                    "whours": WHOURS, "age": AGE, "minlaborage": [15] * 20}
        reader = proposal_executor._Interpreter({"sources": []}, {}, approved)
        for condition in (NO_INDUSTRY, UNEMPLOYED_WITH_HOURS, BELOW_MINLABORAGE,
                          {"not": UNEMPLOYED_WITH_HOURS},
                          {"any": [EMPLOYED, eq(gld("whours"), None)]}):
            with self.subTest(condition=json.dumps(condition)):
                selected = sum(reader.condition(condition, row) is True
                               for row in range(20))
                answer, _key = self.labor().count({"condition": condition})
                self.assertEqual(selected, _line(answer)["count"])


class TheInputsTests(_Case):
    """Assembled columns, temporary variables and "by"."""

    def test_assembled_columns_give_the_same_counts(self):
        checks = self.labor()
        answer, _key = checks.count({
            "condition": {"all": [eq(src("q_work"), 1), eq(src("branch"), None)]},
            "among": eq(src("q_work"), 1)})
        self.assertEqual({"rows": 20, "count": 4, "percent": 20.0, "unknown": 3,
                          "among": {"rows": 8, "unknown_rows": 3, "count": 4,
                                    "percent": 50.0, "unknown": 0}},
                         _line(answer))
        # A range on a column with many values works: branch above 1000.
        answer, _key = checks.count({"condition": {
            "input": src("branch"), "operator": "gt", "value": 1000}})
        self.assertEqual((3, 16), (_line(answer)["count"], _line(answer)["unknown"]))
        # An enumerated text column takes a value test.
        answer, _key = checks.count({"condition": eq(src("district"), "North")})
        self.assertEqual((10, 0), (_line(answer)["count"], _line(answer)["unknown"]))

    def test_by_a_source_column(self):
        answer, _key = self.labor().count({"condition": UNEMPLOYED_WITH_HOURS,
                                           "by": src("q_work")})
        self.assertEqual(
            [("Yes", 8, 0, 0), ("No", 9, 2, 2), ("missing", 3, 0, 3)],
            [(group["label"], group["rows"], group["count"], group["unknown"])
             for group in answer["groups"]])

    def test_a_temporary_variable_as_a_column_and_as_by(self):
        checks = self.labor()
        section_session.make_temporary(
            self.tab, {"name": "ageband", "from": "age_src", "bands": [15]})
        answer, key = checks.count({"condition": NO_INDUSTRY,
                                    "by": src("tmp_ageband")})
        # By hand: below 15 is rows 13, 14, 15, 16 and 19 (ages 10, 8, 13,
        # 12 and 14, so the label is "8 to 14"); 15 and over is rows 0 to
        # 12; rows 17 and 18 have no age.
        # CHANGED (2026-10-05, join): the label was "below 15". This test
        # came from the first make_variable build, where the first label
        # showed the minimum only for a band of 10 people or more. The
        # make_variable build that the join keeps (ec528fe) starts the
        # first label at the observed minimum when it is 0 or more, whatever
        # the size of the band (owner: "yes remove that binding").
        self.assertEqual(
            [("8 to 14", 5, 1, 2), ("15 and over", 13, 3, 0), ("missing", 2, 0, 1)],
            [(group["label"], group["rows"], group["count"], group["unknown"])
             for group in answer["groups"]])
        # The band as a column: the same rows as the example of minlaborage.
        answer, _ = checks.count({"condition": {"all": [
            eq(src("tmp_ageband"), 1),
            {"input": gld("lstatus"), "operator": "ne", "value": None}]}})
        self.assertEqual((3, 1), (_line(answer)["count"], _line(answer)["unknown"]))
        # A new definition of the variable gives a new progress key.
        section_session.make_temporary(
            self.tab, {"name": "ageband", "from": "age_src", "bands": [20],
                       "replace": True})
        _answer, again = checks.count({"condition": NO_INDUSTRY,
                                       "by": src("tmp_ageband")})
        self.assertNotEqual(key, again)

    def test_a_blank_test_of_withheld_text_is_allowed(self):
        answer, _key = self.labor().count({"condition": eq(src("remark"), None)})
        self.assertEqual((19, 0), (_line(answer)["count"], _line(answer)["unknown"]))
        answer, _key = self.labor().count({"condition": {
            "input": src("remark"), "operator": "ne", "value": None}})
        self.assertEqual(1, _line(answer)["count"])

    def test_the_answer_holds_counts_only(self):
        checks = self.labor()
        answer, _key = checks.count({"condition": BELOW_MINLABORAGE,
                                     "among": EMPLOYED, "by": src("q_work")})
        text = json.dumps(answer)
        self.assertNotIn("SECRET_REMARK_8812", text)
        numbers = []

        def walk(value):
            if isinstance(value, bool):
                return
            if isinstance(value, (int, float)):
                numbers.append(value)
            elif isinstance(value, dict):
                for item in value.values():
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        walk({key: value for key, value in answer.items() if key != "rule"})
        # Each number is a count, a percent or a code of q_work (1, 2): no
        # age of a row (for example 13, 14, 16, 19, 22 or 70) appears.
        self.assertFalse({13, 14, 16, 19, 22, 70} & set(numbers), numbers)


class TheCountRefusalTests(_Case):
    """Each refusal of count_where is one line, before the data read."""

    def test_each_refusal(self):
        checks = self.labor()
        names = ("lstatus, industrycat10, whours, age, minlaborage and urban")
        for arguments, reason in (
            ({"condition": eq(src("line_no"), 1)},
             "line_no is refused: it is a row key."),
            ({"condition": eq(src("person_code"), 101)},
             "person_code is refused: it identifies rows."),
            ({"condition": eq(gld("hhid"), "X")},
             "hhid is refused: it identifies rows."),
            ({"condition": eq(gld("pid"), "X")},
             "pid is refused: it identifies rows."),
            ({"condition": eq(src("nothing"), 1)},
             "nothing is not a column of the assembled dataset."),
            ({"condition": eq(src("tmp_gone"), 1)},
             "tmp_gone does not exist in this session. Make it with "
             "make_variable first."),
            ({"condition": eq(gld("empstat"), 1)},
             f"empstat has no approved result in this run. The approved "
             f"results are: {names}."),
            ({"condition": eq(src("remark"), "SECRET")},
             "remark is refused in this test: it holds text whose values the "
             "profile withholds. Test it for a blank only (eq null or ne null)."),
            ({"condition": {"left": src("remark"), "operator": "eq",
                            "right": src("district")}},
             "remark is refused in this test: it holds text whose values the "
             "profile withholds. Test it for a blank only (eq null or ne null)."),
            ({"condition": {"input": src("q_work"), "operator": "contains_any",
                            "value": [1]}},
             "The condition does not follow the condition language of a scope."),
            ({"condition": {"all": [{"input": src("q_work"), "operator": "zz",
                                     "value": 1}]}},
             "The condition does not follow the condition language of a scope "
             "(at all/0)."),
            ({"condition": {"always": True}},
             "The condition does not follow the condition language of a scope."),
            ({"condition": {"all": [eq(src("q_work"), 1)] * 41}},
             "The condition has 41 tests. The limit is 40."),
            ({"condition": {"not": {"not": {"not": {"not": {"not": {"not": {
                "not": {"not": eq(src("q_work"), 1)}}}}}}}}},
             "The condition nests all, any and not deeper than 8 levels."),
            ({"condition": EMPLOYED, "among": {"all": []}},
             "The among condition does not follow the condition language of a "
             "scope (at all)."),
            ({"condition": EMPLOYED, "by": src("person_code")},
             "person_code is refused: it identifies rows."),
            ({"condition": EMPLOYED, "by": gld("age")},
             "age is refused as by: it is not a coded GLD variable."),
            ({"condition": EMPLOYED, "by": src("branch")},
             "branch is refused: it has more than 40 distinct values."),
            ({"condition": EMPLOYED, "weight": gld("age")},
             "Give a condition, and an among condition and a by column when you "
             "need them."),
            ({"among": EMPLOYED},
             "Give a condition, and an among condition and a by column when you "
             "need them."),
        ):
            with self.subTest(reason=reason):
                self.refused(lambda arguments=arguments: checks.count(arguments),
                             reason)

    def test_with_no_approved_result_the_line_says_so(self):
        checks = self.labor(store=False)
        self.refused(lambda: checks.count({"condition": EMPLOYED}),
                     "lstatus has no approved result in this run. No GLD result "
                     "is approved yet.")
        # The other direction: the assembled columns still work.
        answer, _key = checks.count({"condition": eq(src("q_work"), 1)})
        self.assertEqual(8, _line(answer)["count"])

    def test_more_than_50_groups_are_refused(self):
        columns, profiles = labor_profiles()
        store = store_of({"lstatus": [1] * 60, "industrycat10": list(range(60))})
        data = {name: [N] * 60 for name in labor_data()}
        checks = self.tools(data, profiles, columns, store=store)
        self.refused(lambda: checks.count({"condition": EMPLOYED,
                                           "by": gld("industrycat10")}),
                     "industrycat10 gives 60 groups. The limit is 50.", read=True)
        # The other direction: 50 groups are allowed.
        store = store_of({"lstatus": [1] * 60,
                          "industrycat10": [index % 50 for index in range(60)]})
        checks = self.tools(data, profiles, columns, store=store)
        answer, _key = checks.count({"condition": EMPLOYED,
                                     "by": gld("industrycat10")})
        self.assertEqual(50, len(answer["groups"]))

    def test_the_condition_schema_takes_the_brief_examples(self):
        from jsonschema import Draft7Validator

        validator = Draft7Validator(data_checks.condition_schema())
        for condition in (NO_INDUSTRY, UNEMPLOYED_WITH_HOURS, BELOW_MINLABORAGE,
                          {"any": [EMPLOYED, {"not": EMPLOYED}]},
                          {"input": src("q_work"), "operator": "in",
                           "value": [1, None]}):
            self.assertEqual([], list(validator.iter_errors(condition)))
        for condition in ({"always": True}, {"unresolved": True, "reason": "x"},
                          {"input": src("q_work"), "operator": "contains_all",
                           "value": [1]},
                          {"input": {"question_id": "Q1"}, "operator": "eq",
                           "value": 1},
                          {"input": src("q_work"), "operator": "lt", "value": "5"}):
            self.assertNotEqual([], list(validator.iter_errors(condition)))


# ---------------------------------------------------------------------------
# the invented households (household_check)
# ---------------------------------------------------------------------------
#
# Each household is one tuple of rows: (relationharm, age, urban, month).
# relationharm: 1 head, 2 spouse, 3 child, 4 parent, 5 other relative.
HOUSEHOLDS = [
    # H1: a clean household of 4.
    [(1, 40, 1, 4), (2, 38, 1, 4), (3, 10, 1, 4), (3, 8, 1, 4)],
    # H2: a spouse of 11 and a child older than the head; urban 1 and 0;
    # month 5 and 6.
    [(1, 30, 1, 5), (2, 11, 0, 5), (3, 35, 1, 6)],
    # H3: no head; one urban and one blank urban.
    [(2, 50, 0, 7), (3, 20, N, 7)],
    # H4: two heads (the parent check needs one head); month 1, 2 and 3.
    [(1, 60, 0, 1), (1, 58, 0, 2), (4, 40, 0, 3)],
    # H5: a head of 14 and a parent younger than the head.
    [(1, 14, 1, 7), (4, 12, 1, 7)],
    # H6: a head with no age; one urban and two blank urbans.
    [(1, N, 1, 7), (3, 5, N, 7), (5, 70, N, 7)],
    # H7: no relation value and no urban.
    [(N, 33, N, 7), (N, 31, N, 7)],
    # H8: one person.
    [(1, 25, 0, 7)],
    # H9: a head of 12 with two older children; urban 0 and 1.
    [(1, 12, 0, 7), (3, 13, 1, 7), (3, 14, 0, 7)],
    # H10: no head.
    [(3, 30, 1, 7), (5, 60, 1, 7)],
    # H11: a child older than the head.
    [(1, 45, 0, 7), (3, 50, 0, 7)],
    # H12: the edges, which no check counts: a head of 15, a spouse of 12,
    # and a child and a parent of the age of the head.
    [(1, 15, 1, 7), (2, 12, 1, 7), (3, 15, 1, 7), (4, 15, 1, 7)],
]
# One more row has a blank hhid. It is a head of 99 with urban 1.
BLANK_KEY_ROW = (1, 99, 1, 7)


def household_columns():
    """The rows of HOUSEHOLDS, then the row with a blank hhid."""
    rows = [(f"HHSECRET-{number:02d}", *row)
            for number, members in enumerate(HOUSEHOLDS, start=1) for row in members]
    rows.append(("", *BLANK_KEY_ROW))
    assert len(rows) == 32
    hhid, relation, age, urban, month = (list(column) for column in zip(*rows))
    return {"hhid": hhid, "relationharm": relation, "age": age, "urban": urban,
            "month": month}


def household_profiles():
    columns = [
        _record("rel_cs", "categorical", "byte", 5),
        _record("age_src", "continuous", "double", 25),
        _record("month", "categorical", "byte", 7),
        _record("hh_part", "continuous", "long", 3),
        _record("qtr", "categorical", "byte", 2),
        _record("line", "categorical", "byte", 4),
        _record("note", "text_string", "str40", 3),
    ]
    categories = [
        {"variable": "rel_cs", "kind": "numeric", "status": "enumerated",
         "values": [{"raw_value": str(code), "value_label": label}
                    for code, label in ((11, "Head"), (12, "Wife or husband"),
                                        (13, "Son or daughter"), (14, "Parent"),
                                        (15, "Other"))]},
        {"variable": "note", "kind": "string", "status": "withheld",
         "withheld_reason": "free_text_values_not_enumerated", "values": []},
    ]
    return columns, section_session.ColumnProfileStore(columns, {"columns": categories})


class _HouseholdCase(_Case):
    def households(self, *, approved=("hhid", "relationharm", "age", "urban"),
                   bind=True):
        built = household_columns()
        data = {"rel_cs": [N if math.isnan(value) else value + 10
                           for value in built["relationharm"]],
                "age_src": list(built["age"]), "month": list(built["month"]),
                "hh_part": [1] * 32, "qtr": [1] * 32, "line": list(range(32)),
                "note": ["SECRET_NOTE_2207"] * 32}
        store = store_of({name: built[name] for name in approved}) \
            if approved else None
        columns, profiles = household_profiles()
        return self.tools(data, profiles, columns, store=store, bind=bind,
                          row_keys=("line",))


COMPOSITION = {"no_head": 2, "two_or_more_heads": 1, "head_younger_than_15": 2,
               "head_age_missing": 1, "spouse_younger_than_12": 1,
               "child_older_than_head": 3, "parent_younger_than_head": 1}


class TheHouseholdTests(_HouseholdCase):

    def test_size(self):
        answer, _key = self.households().household({"kind": "size"})
        # By hand: 12 households of 31 people, and one row with a blank
        # hhid. Sizes: one of 1 (H8), five of 2, four of 3 and two of 4. The
        # mean is 31 / 12 = 2.583; the median of 12 sizes is the mean of the
        # 6th (2) and the 7th (3), as Stata's summarize gives it.
        self.assertEqual({"kind": "size", "key": "the approved hhid",
                          "households": 12, "people": 31, "rows_without_key": 1,
                          "sizes": [{"size": 1, "households": 1},
                                    {"size": 2, "households": 5},
                                    {"size": 3, "households": 4},
                                    {"size": 4, "households": 2}],
                          "mean": 2.58, "median": 2.5, "largest": 4,
                          "rule": data_checks.SIZE_RULE}, answer)

    def test_constant_of_an_approved_result_and_of_a_column(self):
        checks = self.households()
        answer, _key = checks.household({"kind": "constant",
                                         "column": gld("urban")})
        # By hand: H2 and H9 have urban 0 and 1 (6 people); H3 and H6 have
        # one value and 3 blank members; H7 has no urban.
        self.assertEqual({"households": 2, "people": 6,
                          "patterns": [{"values": 2, "households": 2}]},
                         answer["differ"])
        self.assertEqual({"households": 2, "blank_people": 3},
                         answer["one_value_and_blanks"])
        self.assertEqual(1, answer["all_blank_households"])
        self.assertEqual((gld("urban"), "the approved hhid", 12, 31, 1),
                         (answer["column"], answer["key"], answer["households"],
                          answer["people"], answer["rows_without_key"]))
        # month: H2 has 5 and 6, H4 has 1, 2 and 3.
        answer, _key = checks.household({"kind": "constant",
                                         "column": src("month")})
        self.assertEqual({"households": 2, "people": 6,
                          "patterns": [{"values": 2, "households": 1},
                                       {"values": 3, "households": 1}]},
                         answer["differ"])
        self.assertEqual({"households": 0, "blank_people": 0},
                         answer["one_value_and_blanks"])
        self.assertEqual(0, answer["all_blank_households"])

    def test_composition_with_relationharm_and_the_approved_age(self):
        answer, _key = self.households().household({"kind": "composition"})
        self.assertEqual(COMPOSITION, answer["checks"])
        self.assertEqual(1, answer["no_relation_value"])
        self.assertEqual((gld("relationharm"), gld("age")),
                         (answer["relation"], answer["age"]))
        self.assertEqual({"head": [1], "spouse": [2], "child": [3], "parent": [4]},
                         answer["codes"])
        self.assertNotIn("not_checked", answer)
        self.assertEqual(data_checks.COMPOSITION_RULE, answer["rule"])

    def test_composition_with_a_source_column_and_the_agents_map(self):
        checks = self.households(approved=("hhid",))
        codes = {"head": [11], "spouse": [12], "child": [13], "parent": [14]}
        answer, _key = checks.household({"kind": "composition",
                                         "relation": src("rel_cs"),
                                         "age": src("age_src"), "codes": codes})
        self.assertEqual(COMPOSITION, answer["checks"])
        self.assertEqual(1, answer["no_relation_value"])
        # A map with no parent code leaves that check out and says so.
        answer, _key = checks.household({
            "kind": "composition", "relation": src("rel_cs"),
            "age": src("age_src"),
            "codes": {"head": [11], "spouse": [12], "child": [13]}})
        self.assertNotIn("parent_younger_than_head", answer["checks"])
        self.assertEqual("no codes for parent, so the checks of these roles "
                         "did not run", answer["not_checked"])
        # Parents count as other members then: H4 and H5 keep their head
        # counts.
        self.assertEqual(2, answer["checks"]["head_younger_than_15"])

    def test_a_clean_survey_gives_zeros(self):
        built = {"hhid": ["A", "A", "A", "B", "B", "C"],
                 "relationharm": [1, 2, 3, 1, 4, 1],
                 "age": [40, 38, 12, 30, 60, 22], "urban": [1, 1, 1, 0, 0, 1]}
        columns, profiles = household_profiles()
        data = {name: [N] * 6 for name in ("rel_cs", "age_src", "month", "hh_part",
                                           "qtr", "line", "note")}
        checks = self.tools(data, profiles, columns, store=store_of(built),
                            row_keys=("line",))
        answer, _key = checks.household({"kind": "composition"})
        self.assertEqual({name: 0 for name in COMPOSITION}, answer["checks"])
        self.assertEqual(0, answer["no_relation_value"])
        answer, _key = checks.household({"kind": "constant", "column": gld("urban")})
        self.assertEqual({"households": 0, "people": 0, "patterns": []},
                         answer["differ"])
        answer, _key = checks.household({"kind": "size"})
        self.assertEqual(([{"size": 1, "households": 1},
                           {"size": 2, "households": 1},
                           {"size": 3, "households": 1}], 2, 2, 3, 0),
                         (answer["sizes"], answer["mean"], answer["median"],
                          answer["largest"], answer["rows_without_key"]))

    def test_no_household_id_in_any_answer(self):
        checks = self.households()
        texts = [json.dumps(checks.household(arguments)[0]) for arguments in (
            {"kind": "size"}, {"kind": "constant", "column": gld("urban")},
            {"kind": "constant", "column": src("note")},
            {"kind": "composition"})]
        for text in texts:
            self.assertNotIn("HHSECRET", text)
            self.assertNotIn("SECRET_NOTE_2207", text)
            self.assertNotIn("99", text)

    def test_the_prep_key_when_hhid_is_not_approved(self):
        columns, profiles = household_profiles()
        # Three households of the prep key (hh_part, qtr): (1, 1) with 3
        # people, (2, 1) with 2 and (1, 2) with 2, so household 1 in two
        # quarters counts twice, as in hhid. line is the person line.
        data = {"hh_part": [1, 1, 1, 2, 2, 1, 1], "qtr": [1, 1, 1, 1, 1, 2, 2],
                "line": [1, 2, 3, 1, 2, 1, 2], "rel_cs": [N] * 7,
                "age_src": [N] * 7, "month": [3, 3, 4, 5, 5, 6, 6], "note": [""] * 7}
        record = {"dataset": "persons.dta", "candidate_key": ["hh_part", "qtr", "line"],
                  "position": "M", "status": code_built.UNIQUE_KEY,
                  "candidate_combinations": [{"key": ["hh_part", "qtr", "line"],
                                              "selected": True}],
                  "variables": [{"variable": "hh_part", "role": "household"},
                                {"variable": "qtr", "role": "period"},
                                {"variable": "line", "role": "person line"}]}
        checks = self.tools(data, profiles, columns, store=store_of({}),
                            row_keys=("hh_part", "line"))
        with mock.patch.object(code_built, "findings_masters",
                               return_value=[record]) as masters:
            answer, key = checks.household({"kind": "size"})
            constant, _ = checks.household({"kind": "constant",
                                            "column": src("month")})
        self.assertEqual(self.survey.resolve(), masters.call_args[0][0])
        self.assertEqual(("the prep key (hh_part and qtr)", 3, 7,
                          [{"size": 2, "households": 2},
                           {"size": 3, "households": 1}]),
                         (answer["key"], answer["households"], answer["people"],
                          answer["sizes"]))
        self.assertEqual(["hh_part", "qtr"], list(key[2]))
        # Household (1, 1) has the months 3 and 4.
        self.assertEqual(1, constant["differ"]["households"])

    def test_the_approved_hhid_and_the_time_part_of_a_rotation_panel(self):
        """Added (2026-11-04, rotation panel). In a rotation panel hhid has
        no time part, so the tool groups by the approved hhid and the time
        part of the record of the run, as hsize counts the households. It
        still reads no prep file. The other direction: with no record, it
        groups by the approved hhid alone. Every value is invented."""
        import rotation_panel  # noqa: PLC0415

        columns, profiles = household_profiles()
        data = {"hh_part": [1, 1, 1, 2, 2, 1, 1], "qtr": [1, 1, 1, 1, 1, 2, 2],
                "line": [1, 2, 3, 1, 2, 1, 2], "rel_cs": [N] * 7,
                "age_src": [N] * 7, "month": [3, 3, 4, 5, 5, 6, 6], "note": [""] * 7}
        hhid = ["1", "1", "1", "2", "2", "1", "1"]
        checks = self.tools(data, profiles, columns, store=store_of({"hhid": hhid}),
                            row_keys=("hh_part", "line"))
        record = {"verdict": "rotation_panel", "time_part_in_ids": "leave_out",
                  "household_grain": ["hhid", "qtr"],
                  "columns": [{"column": "qtr", "width": 1}]}
        with mock.patch.object(rotation_panel, "read_record", return_value=record), \
                mock.patch.object(code_built, "findings_masters",
                                  side_effect=AssertionError("prep was read")):
            answer, key = checks.household({"kind": "size"})
        self.assertEqual(("the approved hhid and qtr", 3, 7),
                         (answer["key"], answer["households"], answer["people"]))
        self.assertEqual("qtr", key[2][-1])
        with mock.patch.object(rotation_panel, "read_record", return_value=None):
            answer, _key = checks.household({"kind": "size"})
        self.assertEqual(("the approved hhid", 2), (answer["key"], answer["households"]))

    def test_the_refusal_without_a_key(self):
        # No binding: the session knows no prep key, and no data is read.
        checks = self.households(bind=False)
        self.refused(lambda: checks.household({"kind": "size"}),
                     "The household key is not known yet: hhid has no approved "
                     "result, and this session knows no prep key.")
        # A binding with no hhid and no clear prep key gives the reason of
        # the key plan.
        checks = self.households(approved=("age",))
        with mock.patch.object(code_built, "findings_masters", return_value=None):
            self.refused(lambda: checks.household({"kind": "size"}),
                         "The household key is not known yet: hhid has no "
                         "approved result, and prep wrote no readable "
                         "unique-id-findings.json.", read=True)
        # The other direction: the approved hhid needs no prep file.
        checks = self.households(approved=("hhid",))
        with mock.patch.object(code_built, "findings_masters",
                               side_effect=AssertionError("prep was read")):
            answer, _key = checks.household({"kind": "size"})
        self.assertEqual(12, answer["households"])

    def test_each_household_refusal(self):
        checks = self.households(approved=("hhid", "urban"))
        for arguments, reason in (
            ({"kind": "everything"}, "Give kind constant, size or composition."),
            ({"kind": "size", "column": gld("urban")},
             "kind size takes nothing else, not column."),
            ({"kind": "constant"}, "kind constant needs the column to check."),
            ({"kind": "constant", "column": gld("urban"), "codes": {}},
             "kind constant takes column, not codes."),
            ({"kind": "constant", "column": src("line")},
             "line is refused: it is a row key."),
            ({"kind": "constant", "column": gld("pid")},
             "pid is refused: it identifies rows."),
            ({"kind": "composition"},
             "Name the relation column: relationharm has no approved result in "
             "this run. Give relationcs or the source column, with the codes "
             "of each role."),
            ({"kind": "composition", "relation": src("rel_cs"),
              "age": src("age_src")},
             "Give the codes of rel_cs for head, and for spouse, child and "
             "parent when it has them."),
            ({"kind": "composition", "relation": src("rel_cs"),
              "codes": {"head": [11], "spouse": [12]}},
             "Name the age column: age has no approved result in this run."),
            ({"kind": "composition", "relation": src("rel_cs"),
              "age": src("age_src"), "codes": {"head": [19]}},
             "rel_cs has no code 19."),
            ({"kind": "composition", "relation": src("rel_cs"),
              "age": src("age_src"), "codes": {"head": [11], "child": [11]}},
             "The code 11 is in two roles."),
            ({"kind": "composition", "relation": src("note"),
              "age": src("age_src"), "codes": {"head": ["x"]}},
             "note is refused as relation: it holds text whose values the "
             "profile withholds."),
            ({"kind": "composition", "relation": src("rel_cs"),
              "age": src("note"), "codes": {"head": [11]}},
             "note is refused as age: it holds text."),
        ):
            with self.subTest(reason=reason):
                self.refused(lambda arguments=arguments: checks.household(arguments),
                             reason)
        checks = self.households()
        self.refused(lambda: checks.household({
            "kind": "composition", "codes": {"head": [1]}}),
            "relationharm has the GLD codes 1 head, 2 spouse, 3 children and 4 "
            "parents. Leave out codes.")


# ---------------------------------------------------------------------------
# the sessions: the fill, the lstatus session and [s]
# ---------------------------------------------------------------------------


def _fill_case(test):
    """A SectionSessionCase whose GEO payload also holds an invented emp and
    branch column, and 40 rows. The approved lstatus, industrycat10 and
    hhid of the run come from a bound store."""
    session_tests.SectionSessionCase.setUp(test)
    shared = geo.geo_shared(test)
    for name, label, storage, distinct, kind in (
            ("emp", "Employed last week", "byte", 2, "binary"),
            ("branch", "Industry code", "int", 60, "continuous")):
        column = geo._column(name, label, storage, distinct, kind=kind)
        column["has_categorical_profile"] = kind != "continuous"
        shared["columns"].append(column)
    categories = geo.geo_categories()
    categories["columns"].append({
        "variable": "emp", "kind": "numeric", "distinct_nonmissing": 2,
        "status": "enumerated", "withheld_reason": None,
        "values": [{"raw_value": str(code), "value_label": label,
                    "effective_value_label": label, "n_obs": 1,
                    "value_kind": "numeric"}
                   for code, label in ((1, "Yes"), (2, "No"))]})
    test.build = geo.write_geo_payload(test, shared=shared, categories=categories)
    # 40 people: 16 employed (the first 10 with an industry), 8 unemployed,
    # 12 outside the labor force and 4 with no labor status. hhid groups the
    # rows by 4, so there are 10 households of 4.
    test.lstatus = [1] * 16 + [2] * 8 + [3] * 12 + [N] * 4
    test.industry = [3] * 10 + [N] * 30
    test.columns = {
        "hhid": list(range(40)), "pid": [1] * 40, "Region": [1, 2] * 20,
        "Urban_Rural": [1] * 40, "district_name": ["Other place"] * 40,
        "income": [1.0] * 40,
        "emp": [1 if value == 1 else N if isinstance(value, float) else 2
                for value in test.lstatus],
        "branch": [1010] * 10 + [N] * 30}
    data_checks.clear()
    test.addCleanup(data_checks.clear)
    data_checks.bind_run(test.root, store_of({
        "lstatus": test.lstatus, "industrycat10": test.industry,
        "hhid": [f"HHSECRET-{1 + row // 4:02d}" for row in range(40)]}))


NO_INDUSTRY_ARGS = {"condition": NO_INDUSTRY, "among": EMPLOYED}


class TheSessionTests(unittest.TestCase):

    def setUp(self):
        _fill_case(self)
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

    def test_the_fill_offers_both_tools_and_reads_the_approved_results(self):
        before = {path: path.read_bytes() for path in self.root.rglob("*")
                  if path.is_file()}
        runner = self.fill([
            [(COUNT, NO_INDUSTRY_ARGS)],
            [(COUNT, {"condition": {"all": [eq(src("emp"), 1),
                                            eq(src("branch"), None)]},
                      "among": eq(src("emp"), 1), "by": src("Region")})],
            [(HOUSEHOLD, {"kind": "size"})],
            [(HOUSEHOLD, {"kind": "constant", "column": src("Region")})],
        ], batch="b-checks")
        names = [tool["name"] for tool in runner.tools]
        self.assertIn(COUNT, names)
        self.assertIn(HOUSEHOLD, names)
        self.assertIn("Use `count_where`", runner.system)
        self.assertIn("Use `household_check`", runner.system)
        self.assertNotIn("<!--", runner.system)
        count, by_region, size, constant = (reply[0] for reply in runner.replies)
        # By hand: 6 of the 16 employed have no industry; the 4 people with
        # no labor status are open.
        self.assertEqual({"rows": 40, "count": 6, "percent": 15.0, "unknown": 4,
                          "among": {"rows": 16, "unknown_rows": 4, "count": 6,
                                    "percent": 37.5, "unknown": 0}},
                         count["all_rows"])
        # The same question on the assembled columns, by Region (1 in the
        # even rows): the 6 are rows 10 to 15, 3 in each region.
        self.assertEqual([("Alpha", 20, 3), ("Beta", 20, 3)],
                         [(group["label"], group["rows"], group["count"])
                          for group in by_region["groups"]])
        self.assertEqual(("the approved hhid", 10, [{"size": 4, "households": 10}]),
                         (size["key"], size["households"], size["sizes"]))
        # Region is 1, 2, 1, 2 in each household of 4.
        self.assertEqual({"households": 10, "people": 40,
                          "patterns": [{"values": 2, "households": 10}]},
                         constant["differ"])
        actions = [fields.get("action") for fields in self.lines
                   if fields.get("action")]
        self.assertIn("counting rows of lstatus and industrycat10", actions)
        self.assertIn("counting rows of emp and branch", actions)
        self.assertIn("checking household sizes", actions)
        self.assertIn("checking that Region is constant in each household", actions)
        # No file holds a household id or an answer; the request log keeps
        # the tool names only.
        written = {path: path.read_bytes() for path in self.root.rglob("*")
                   if path.is_file()}
        changed = [path for path in written if before.get(path) != written[path]]
        self.assertTrue(any(path.suffix == ".jsonl" for path in changed))
        for path in changed:
            text = path.read_bytes().decode("utf-8", "replace")
            with self.subTest(path=path.name):
                self.assertNotIn("HHSECRET", text)
                self.assertNotIn("37.5", text)
                self.assertNotIn("industrycat10", text)
        rows = [json.loads(line) for path in changed if path.suffix == ".jsonl"
                for line in path.read_text().splitlines()]
        self.assertEqual([[COUNT], [COUNT], [HOUSEHOLD], [HOUSEHOLD]],
                         [row["tool_calls"] for row in rows][:4])

    def test_a_fill_with_no_column_loader_has_no_tool_and_no_passage(self):
        runner = self.fill([[("read_column_profiles", {"columns": ["emp"]})]],
                           loader=False)
        names = [tool["name"] for tool in runner.tools]
        self.assertNotIn(COUNT, names)
        self.assertNotIn(HOUSEHOLD, names)
        self.assertNotIn("count_where", runner.system)
        self.assertNotIn("household_check", runner.system)

    def test_a_request_is_progress_once_and_a_refusal_never(self):
        same = (COUNT, NO_INDUSTRY_ARGS)
        runner = self.fill([[same], [same], [same], [same], [same]])
        # The first request is progress; three repeats stop the fill.
        self.assertEqual(4, runner.requests)
        refused = (COUNT, {"condition": eq(src("hhid"), 1)})
        runner = self.fill([[refused], [refused], [refused], [same]])
        self.assertEqual(3, runner.requests)
        self.assertEqual({"status": "refused",
                          "reason": "hhid is refused: it identifies rows."},
                         runner.replies[0][0])
        # The other direction: each new request is progress.
        runner = self.fill([
            [same], [(COUNT, {"condition": UNEMPLOYED_WITH_HOURS_LOCAL})],
            [(HOUSEHOLD, {"kind": "size"})],
            [(HOUSEHOLD, {"kind": "constant", "column": src("Region")})],
            [(HOUSEHOLD, {"kind": "constant", "column": src("Urban_Rural")})]])
        self.assertEqual(5, runner.requests)
        self.assertEqual(0, runner.dispatch.__self__.consecutive_no_progress)

    def test_the_lstatus_session_offers_both_tools(self):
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

        held = lstatus(lambda: {"worked": [1, 2] * 20, "searched": list(range(40))})
        names = [tool["name"] for tool in held["tools"]]
        self.assertIn(COUNT, names)
        self.assertIn(HOUSEHOLD, names)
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
        self.assertIn("Use `count_where`", fill)
        self.assertIn("Use `household_check`", fill)
        answer = json.loads(held["dispatch"](COUNT, {
            "condition": {"all": [eq(src("worked"), 1), EMPLOYED]}}))
        # worked is 1 in the even rows; the bound lstatus is 1 in rows 0-15.
        self.assertEqual((40, 8), (answer["all_rows"]["rows"],
                                   answer["all_rows"]["count"]))
        size = json.loads(held["dispatch"](HOUSEHOLD, {"kind": "size"}))
        self.assertEqual((10, 40), (size["households"], size["people"]))
        held = lstatus(None)
        names = [tool["name"] for tool in held["tools"]]
        self.assertNotIn(COUNT, names)
        self.assertNotIn(HOUSEHOLD, names)
        self.assertNotIn("count_where", held["system"])
        self.assertNotIn("household_check", held["system"])


UNEMPLOYED_WITH_HOURS_LOCAL = {"all": [eq(src("emp"), 2),
                                       {"input": src("branch"), "operator": "gt",
                                        "value": 0}]}


class TheConversationTests(unittest.TestCase):
    """[s] on the minlaborage card of the invented 30-person LS survey of
    test_data_questions. The run approved age (DEM) before the LS run, and
    section_run binds its store, so count_where reads the approved age."""

    answers = questions.TheMinlaborageQuestionTests.answers

    def setUp(self):
        questions.TheMinlaborageQuestionTests.setUp(self)
        self.addCleanup(data_checks.clear)

    def talk(self, calls, message="how many employed have no industry?"):
        script = questions._RecordingScript()
        script.talk_with = lambda opening, first: list(calls)
        script.talk_reply = "The counts are in the tool answers."
        ask, lines, held = self.answers("s", message, "", "a", "a", "a")
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], held)
        return next(item for item in script.sessions
                    if item.get("kind") == "card_conversation_task"), lines

    def test_s_offers_both_tools_and_counts_with_the_approved_age(self):
        talk, _lines = self.talk([
            (COUNT, {"condition": {"all": [
                eq(src("s4aq1"), 1),
                {"input": gld("age"), "operator": "ge", "value": 15}]},
                "among": {"input": gld("age"), "operator": "ge", "value": 15},
                "by": src("Urban_Rural")}),
            (HOUSEHOLD, {"kind": "size"})])
        offered = {tool["name"] for tool in talk["tools"]}
        self.assertLessEqual({COUNT, HOUSEHOLD}, offered)
        # CHANGED (2026-10-08, no word triggers): every message offers the
        # document tools now, and the agent decides whether to read. The test
        # asserted that the count question offered none
        # (assertFalse(offered & DOCUMENT_TOOLS)).
        self.assertTrue(offered & set(card_conversation.DOCUMENT_TOOLS))
        system = " ".join(talk["system"].split())
        self.assertIn('A question that asks "how many", for example "how many '
                      'employed have no industry?", asks for a count. Answer it '
                      "with `count_where`", system)
        self.assertIn("asks for `household_check` with the kind constant, size "
                      "or composition", system)
        count, size = talk["replies"]
        # By hand: s4aq1 is 1 for the 12 people aged 15 to 63, 2 for the 10
        # aged 17 to 70, and blank for the 8 children aged 3 to 14. So 12 of
        # the 22 people aged 15 and over answered Yes.
        self.assertEqual({"rows": 30, "count": 12, "percent": 40.0, "unknown": 0,
                          "among": {"rows": 22, "unknown_rows": 0, "count": 12,
                                    "percent": 54.5, "unknown": 0}},
                         count["all_rows"])
        # Urban_Rural is 1, 2, 1, 2, ...: 6 Yes in each group.
        self.assertEqual([("Urban", 15, 6), ("Rural", 15, 6)],
                         [(group["label"], group["rows"], group["count"])
                          for group in count["groups"]])
        # The fixture has no approved hhid and no prep key file.
        self.assertEqual({"status": "refused", "reason": (
            "The household key is not known yet: hhid has no approved result, "
            "and prep wrote no readable unique-id-findings.json.")}, size)

    def test_s_checks_the_households_of_the_prep_key(self):
        record = {"dataset": "persons.dta", "candidate_key": ["hhid", "pid"],
                  "position": "M", "status": code_built.UNIQUE_KEY,
                  "candidate_combinations": [{"key": ["hhid", "pid"],
                                              "selected": True}],
                  "variables": [{"variable": "hhid", "role": "household"},
                                {"variable": "pid", "role": "person line"}]}
        prep = self.case.prep
        prep.mkdir(parents=True, exist_ok=True)
        (prep / "unique-id-findings.json").write_text(
            json.dumps({"survey": "TST", "datasets": [record]}), encoding="utf-8")
        talk, _lines = self.talk([(HOUSEHOLD, {"kind": "size"})],
                                 message="how big are the households?")
        # hhid holds 1 + row // 2: 15 households of 2.
        self.assertEqual({"kind": "size", "key": "the prep key (hhid)",
                          "households": 15, "people": 30, "rows_without_key": 0,
                          "sizes": [{"size": 2, "households": 15}], "mean": 2,
                          "median": 2, "largest": 2,
                          "rule": data_checks.SIZE_RULE}, talk["replies"][0])


class ThePromptTests(unittest.TestCase):

    def test_each_prompt_names_each_tool_only_when_it_is_offered(self):
        prompts = HERE.parent / "prompts"
        # CHANGED (2026-10-05, option B): lstatus-specialist.md is gone with
        # the lstatus session, so it left the list. The fill prompt holds LS
        # section passages, so each text first goes through
        # prompt_for_section for LS, as in an LS session (the passages of
        # every section stay, and no marker line). The owner asked to "move
        # lstatus onto the normal LS fill with the coming routes".
        for name in ("section-fill.md", "card-conversation.md"):
            text = section_session.prompt_for_section(
                (prompts / name).read_text(encoding="utf-8"), "LS")
            for tool in (COUNT, HOUSEHOLD):
                with self.subTest(prompt=name, tool=tool):
                    offered = section_session.prompt_for_tools(text, [{"name": tool}])
                    self.assertEqual(1, offered.count(f"`{tool}`"))
                    bare = section_session.prompt_for_tools(text, [])
                    self.assertNotIn(tool, bare)
                    self.assertNotIn("<!--", offered)

    def test_the_passages_say_when_a_harmonizer_uses_the_tools(self):
        prompts = HERE.parent / "prompts"
        both = [{"name": COUNT}, {"name": HOUSEHOLD}]

        def text(name):
            return " ".join(section_session.prompt_for_tools(
                (prompts / name).read_text(encoding="utf-8"), both).split())

        fill = text("section-fill.md")
        self.assertIn("for example the employed with no industry. Write that "
                      "condition as lstatus 1 and industrycat10 missing, among "
                      "lstatus 1.", fill)
        self.assertIn("urban, subnatid1, a household weight, int_month or wave",
                      fill)
        # CHANGED (2026-10-05, option B): lstatus-specialist.md is gone, and
        # its sentence "the people younger than minlaborage who answered the
        # work question" with it. lstatus is in the LS fill, whose count
        # passage names the same check.
        self.assertIn("the people younger than minlaborage who have a labor "
                      "status", fill)
        talk = text("card-conversation.md")
        self.assertIn('"how many employed have no industry?"', talk)
        self.assertIn("never a household id", talk)

    def test_the_document_refusal_is_gone(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_the_document_refusal_names_the_checks. It asserted that the
        # refusal NOT_ASKED (a document tool in a message with no look-up
        # word) named the data tools and the checks. The refusal is gone,
        # because every message offers the document tools. The prompt still
        # names the checks (test_the_prompts_name_the_checks above).
        self.assertFalse(hasattr(card_conversation, "NOT_ASKED"))

    def test_the_schemas(self):
        count = data_checks.count_schema(["emp"])
        self.assertEqual(COUNT, count["name"])
        self.assertEqual(["condition"], count["input_schema"]["required"])
        self.assertIn("industrycat10", count["description"])
        household = data_checks.household_schema()
        self.assertEqual(["constant", "size", "composition"],
                         household["input_schema"]["properties"]["kind"]["enum"])
        self.assertIn("never a household id", household["description"])


if __name__ == "__main__":
    unittest.main()
