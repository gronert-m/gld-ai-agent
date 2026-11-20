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


# ---------------------------------------------------------------------------
# the old row-by-row tools, kept to compare the answers (2026-11-20)
# ---------------------------------------------------------------------------
#
# count_where, summarize_by and the cross-tab now test each distinct value
# one time and count with numpy. The three functions below are copies of
# the code before that change, with "self" as an argument. Each test below
# runs the old copy and the new tool on the same request and asserts the
# same answer, or the same refusal. The data is INVENTED.


def _old_count_line(indices, readings):
    rows = list(indices)
    scope, strict = readings["scope"], readings["strict"]
    count = sum(1 for row in rows if scope[row] is True)
    line = {
        "rows": len(rows), "count": count,
        "percent": data_checks._percent(count, len(rows)),
        "unknown": sum(1 for row in rows if strict[row] is None)}
    held = sum(1 for row in rows if scope[row] is True and strict[row] is None)
    if held:
        line["unknown_in_count"] = held
    if "among" in readings:
        among = [row for row in rows if readings["among"][row] is True]
        meet = sum(1 for row in among if scope[row] is True)
        line["among"] = {
            "rows": len(among),
            "unknown_rows": sum(1 for row in rows
                                if readings["among_strict"][row] is None),
            "count": meet, "percent": data_checks._percent(meet, len(among)),
            "unknown": sum(1 for row in among if strict[row] is None)}
    return line


def old_count(self, arguments):
    """DataChecks.count before the change."""
    import collections.abc as abc
    import proposal_executor

    if not isinstance(arguments, abc.Mapping) or "condition" not in arguments \
            or set(arguments) - {"condition", "among", "by"}:
        raise data_checks.CheckRefused("Give a condition, and an among condition "
                                       "and a by column when you need them.")
    condition, columns = self._condition(arguments["condition"], "condition")
    among = arguments.get("among")
    if among is not None:
        among, more = self._condition(among, "among condition")
        columns += [column for column in more if column not in columns]
    by_column, labels = (self._by(arguments["by"])
                         if arguments.get("by") is not None else (None, {}))
    data = self._loader()
    values = {column.name if column.kind != "gld" else "gld:" + column.name:
              self._values(column, data) for column in columns}
    by_values = None
    if by_column is not None:
        by_values = [self.crosstab._code(value)
                     for value in self._values(by_column, data)]
    lengths = dict(values)
    if by_values is not None:
        lengths["by"] = by_values
    rows = self._same_length(lengths)
    before = {column.name: values[column.name] for column in columns
              if column.kind != "gld"}
    approved = {column.name: values["gld:" + column.name] for column in columns
                if column.kind == "gld"}
    proposal = {"sources": [{"id": name, "kind": "raw_answer",
                             "missing_codes": []} for name in before]}
    scope = proposal_executor._Interpreter(proposal, before, approved)
    strict = data_checks._strict_class()(proposal, before, approved)
    readings = {"scope": [scope.condition(condition, row) for row in range(rows)],
                "strict": [strict.condition(condition, row) for row in range(rows)]}
    if among is not None:
        readings["among"] = [scope.condition(among, row) for row in range(rows)]
        readings["among_strict"] = [strict.condition(among, row)
                                    for row in range(rows)]
    answer = {"rule": data_checks.COUNT_RULE,
              "all_rows": _old_count_line(range(rows), readings)}
    if by_column is not None:
        groups = {}
        for row, code in enumerate(by_values):
            groups.setdefault(code, []).append(row)
        if len(groups) > data_checks.MAX_BY_GROUPS:
            raise data_checks.CheckRefused(
                f"{by_column.name} gives {len(groups)} groups. "
                f"The limit is {data_checks.MAX_BY_GROUPS}.")
        answer["by"] = by_column.reference
        answer["groups"] = [
            {"code": code,
             "label": "missing" if code is None else labels.get(code, ""),
             **_old_count_line(groups[code], readings)}
            for code in sorted(groups, key=data_checks._code_order)]
    key = (data_checks.COUNT_TOOL, data_checks._canonical(dict(arguments)),
           self._key([*columns, *([by_column] if by_column else [])]))
    return answer, key


def _old_summary_line(numbers, cuts):
    present = [number for number in numbers if number is not None]
    line = {"rows": len(numbers), "missing": len(numbers) - len(present)}
    if not present:
        return line
    line.update(section_session.summary_statistics(present))
    if cuts:
        counts = [0] * (len(cuts) + 1)
        for number in present:
            counts[sum(1 for cut in cuts if number >= cut)] += 1
        line["bands"] = [
            {"band": band, "rows": count} for band, count in zip(
                section_session.summary_band_names(cuts), [*counts, line["missing"]])]
    return line


def old_summarize(self, arguments):
    """ColumnSummary.summarize before the change."""
    import collections.abc as abc

    refused = section_session.SummaryRefused
    if not isinstance(arguments, abc.Mapping):
        raise refused("Name one column of the assembled dataset.")
    column = arguments.get("column")
    by = arguments.get("by")
    self._admit(column)
    cuts = self._cuts(arguments.get("bands"))
    labels = {}
    temporary = self.crosstab.temporary.get(by) if isinstance(by, str) else None
    if temporary is not None:
        labels = dict(temporary.labels)
    elif by is not None:
        if not isinstance(by, str) or by not in self.profiles.names:
            if isinstance(by, str) and section_session._TEMPORARY_NAME.fullmatch(by):
                raise refused(f"{by} does not exist in this session. Make it with "
                              "make_variable first.")
            raise refused("Name one column of the assembled dataset.")
        if by == column:
            raise refused("Name a by column other than the column.")
        labels = self.crosstab.labels(by)
    data = self.crosstab.loader()
    numbers = self._numbers(column, data[column])
    result = {
        "column": column, "by": by,
        "rule": ("A group with no number gets its row and missing counts "
                 "only. The SD needs 2 numbers. The statistics count "
                 "rows, with no weight."),
        "all_rows": {"group": "all rows", **_old_summary_line(numbers, cuts)},
    }
    if by is None:
        return result
    groups = {}
    codes = temporary.codes if temporary is not None else (
        self.crosstab._code(value) for value in data[by])
    for code, number in zip(codes, numbers):
        groups.setdefault(code, []).append(number)
    if len(groups) > section_session.MAX_SUMMARY_GROUPS:
        raise refused(f"{by} gives {len(groups)} groups. The limit is "
                      f"{section_session.MAX_SUMMARY_GROUPS}.")

    def order(code):
        if code is None:
            return (1, 0, 0.0, "")
        if isinstance(code, (int, float)):
            return (0, 0, float(code), "")
        return (0, 1, 0.0, str(code))

    result["groups"] = [
        {"code": code,
         "label": "missing" if code is None else labels.get(code, ""),
         **_old_summary_line(groups[code], cuts)}
        for code in sorted(groups, key=order)]
    return result


def old_table(self, names, groupings=None):
    """CrossTabulator.table before the change."""
    from collections.abc import Mapping as _Mapping, Sequence as _Sequence

    s = section_session
    if (not isinstance(names, _Sequence) or isinstance(names, (str, bytes))
            or not 2 <= len(names) <= 4 or len(set(names)) != len(names)
            or not all(isinstance(name, str) for name in names)):
        raise s.CrossTabRefused("Name 2 to 4 different assembled columns.")
    if groupings is None:
        groupings = {}
    if not isinstance(groupings, _Mapping) \
            or any(key not in names for key in groupings):
        raise s.GroupingRefused("Name each grouped column in columns.")
    labels = []
    plans = {}
    cells = 1
    for name in names:
        if name in groupings:
            if name in self.temporary:
                raise s.GroupingRefused(
                    f"{name} is a temporary variable. Group its source "
                    "column instead.")
            plans[name] = s.plan_grouping(self, name, groupings[name])
            labels.append({})
            cells *= plans[name].most + 1
            continue
        try:
            held = self.labels(name)
        except s.CrossTabRefused:
            hint = None if name in self.temporary else self._many_values(name)
            if hint is not None:
                raise s.CrossTabRefused(hint) from None
            if s._TEMPORARY_NAME.fullmatch(name) and name not in self.profiles.names:
                raise s.CrossTabRefused(
                    f"{name} does not exist in this session. Make it "
                    "with make_variable first.") from None
            raise
        labels.append(held)
        cells *= len(held) + 1
    if cells > s.MAX_CROSSTAB_CELLS:
        raise s.CrossTabRefused(
            f"The table could have {cells} cells. The limit is "
            f"{s.MAX_CROSSTAB_CELLS}. Name fewer columns.")
    columns = self.loader()
    data = []
    shown_groupings = {}
    for index, name in enumerate(names):
        if name in plans:
            variable = s.build_grouping(self, plans[name], columns[name])
            labels[index] = dict(variable.labels)
            shown_groupings[name] = variable.described()
            data.append(variable.codes)
        elif name in self.temporary:
            data.append(self.temporary[name].codes)
        else:
            data.append([self._code(value) for value in columns[name]])
    total = len(data[0]) if data else 0
    if any(len(column) != total for column in data):
        raise s.CrossTabRefused("The columns of the table differ in length.")
    counts = {}
    for row in range(total):
        key = tuple(column[row] for column in data)
        counts[key] = counts.get(key, 0) + 1
    result = []
    for key in sorted(counts, key=lambda item: [
            (value is None, str(value)) for value in item]):
        count = counts[key]
        result.append({
            "codes": list(key),
            "labels": [
                "missing" if code is None else held.get(code, "")
                for code, held in zip(key, labels)
            ],
            "rows": count,
            "percent": round(100.0 * count / total, 1) if total else 0.0,
        })
    answer = {"columns": list(names), "total_rows": total, "cells": result}
    if shown_groupings:
        answer["groupings"] = shown_groupings
    return answer


def _outcome(call):
    """The answer of a call as exact JSON text, or its refusal."""
    try:
        answer = call()
    except Exception as error:  # noqa: BLE001 - the refusal is the answer
        return ("refused", type(error).__name__, str(error))
    # repr keeps a numpy number apart from a Python number.
    return ("answer", json.dumps(answer, default=repr))


# INVENTED values with each kind of blank: None, NaN (two NaN objects and a
# numpy NaN), an empty and a blank text, pandas NA, and codes as int, float,
# numpy number, bool and text.
_NP = __import__("numpy")
_PD = __import__("pandas")
_NAN_A, _NAN_B = float("nan"), float("nan")
BLANKS_GLD = [1, 1.0, None, _NAN_A, _NAN_B, _NP.float64("nan"), 2, _NP.int64(1),
              True, 3.5, "", "  ", "1", _PD.NA, 2.0, None, 1, _NAN_A, -0.0, 0]
BLANKS_OTHER = [None, _NAN_B, 1, 2, "", 1, _NP.float64(2.0), 0.0, False, "x",
                _NAN_A, 1, None, 7, -0.0, 15, 15.0, _PD.NA, " ", 3]
BLANKS_AGE = [30, "12", " 7.5 ", None, _NAN_A, "", float("inf"), 14, 14.0,
              _NP.float64(16), _NP.int64(16), "  ", 60, -0.0, 0, 8, _PD.NA,
              _NAN_B, 1e3, 22]
BLANKS_CODE = [1, 2, None, _NAN_A, 1.0, "", 2, _NP.float64(1), "2", 1, None,
               " ", 2, True, _NP.nan, 1, 2, 2.0, _PD.NA, 1]
BLANKS_TEXT = ["North", "", None, "South", " ", "North", _NAN_A, "South",
               "North", "", "South", None, "North", "  ", "South", "North",
               "South", _PD.NA, "North", "North"]


class TheOldAndNewAnswersTests(_Case):
    """The new tools give the answers of the old row-by-row code."""

    def same(self, old, new):
        self.assertEqual(_outcome(old), _outcome(new))

    def blank_tools(self, *, numpy_columns=False):
        """The tools on the blank and missing values above. With
        ``numpy_columns`` the assembled columns are numpy columns, as the
        loader of a run gives them."""
        columns, profiles = labor_profiles()
        data = {"q_work": list(BLANKS_CODE), "branch": list(BLANKS_OTHER),
                "age_src": list(BLANKS_AGE), "line_no": list(range(1, 21)),
                "person_code": list(range(101, 121)), "remark": list(REMARK),
                "district": list(BLANKS_TEXT)}
        if numpy_columns:
            nan = _NP.nan
            data.update(
                q_work=_NP.array([1, 2, nan, nan, 1, nan, 2, 1, 2, 1, nan, nan, 2,
                                  1, nan, 1, 2, 2, nan, 1], dtype=_NP.float64),
                branch=_NP.array([nan, nan, 1, 2, nan, 1, 2, 0, 0, 9, nan, 1,
                                  nan, 7, -0.0, 15, 15, nan, nan, 3],
                                 dtype=_NP.float64),
                age_src=_NP.array([30, 12, 7.5, nan, nan, nan, _NP.inf, 14, 14,
                                   16, 16, nan, 60, -0.0, 0, 8, nan, nan, 1e3,
                                   22], dtype=_NP.float64),
                line_no=_NP.arange(1, 21, dtype=_NP.int64),
                district=_NP.array(BLANKS_TEXT, dtype=object))
        store = store_of({"lstatus": BLANKS_GLD, "industrycat10": BLANKS_OTHER,
                          "whours": BLANKS_AGE, "age": BLANKS_AGE,
                          "minlaborage": [15] * 19 + [None], "urban": BLANKS_CODE})
        return self.tools(data, profiles, columns, store=store)

    def requests(self):
        ne_blank = {"input": gld("industrycat10"), "operator": "ne", "value": None}
        listed = {"input": gld("lstatus"), "operator": "in", "value": [1, None, "1"]}
        unlisted = {"input": gld("lstatus"), "operator": "not_in", "value": [2, 3.5]}
        ranged = {"input": gld("whours"), "operator": "ge", "value": 14}
        pair = {"left": gld("age"), "operator": "lt", "right": gld("minlaborage")}
        mixed_pair = {"left": src("age_src"), "operator": "le", "right": gld("age")}
        same_pair = {"left": gld("lstatus"), "operator": "eq", "right": gld("lstatus")}
        return [
            {"condition": EMPLOYED},
            {"condition": NO_INDUSTRY, "among": EMPLOYED},
            {"condition": BELOW_MINLABORAGE},
            {"condition": UNEMPLOYED_WITH_HOURS, "by": src("district")},
            {"condition": NO_INDUSTRY, "among": EMPLOYED, "by": gld("urban")},
            {"condition": {"not": UNEMPLOYED_WITH_HOURS}, "by": src("q_work")},
            {"condition": {"any": [EMPLOYED, eq(gld("whours"), None)]},
             "among": {"not": ne_blank}},
            {"condition": {"all": [listed, unlisted, {"not": ranged}]}},
            {"condition": {"any": [pair, mixed_pair, same_pair]}, "by": gld("urban")},
            {"condition": eq(gld("lstatus"), 1.0), "among": eq(gld("lstatus"), "1")},
            {"condition": eq(gld("lstatus"), True)},
            {"condition": eq(src("district"), "North"), "by": src("district")},
            {"condition": eq(src("remark"), None)},
            {"condition": {"input": src("branch"), "operator": "gt", "value": 0},
             "among": ne_blank, "by": src("q_work")},
        ]

    def check_all(self, checks):
        summary = section_session.ColumnSummary(self.tab)
        for request in self.requests():
            with self.subTest(request=json.dumps(request, default=repr)):
                self.same(lambda: old_count(checks, request),
                          lambda: checks.count(request))
        for request in ({"column": "age_src"},
                        {"column": "age_src", "bands": [10, 15, 30]},
                        {"column": "age_src", "by": "q_work"},
                        {"column": "age_src", "by": "district", "bands": [15]},
                        {"column": "branch", "by": "q_work"},
                        {"column": "q_work", "by": "district"}):
            with self.subTest(request=request):
                self.same(lambda: old_summarize(summary, request),
                          lambda: summary.summarize(request))
        for names, groupings in ((["q_work", "district"], None),
                                 (["district", "q_work"], None),
                                 (["q_work", "district", "age_src"],
                                  {"age_src": {"bands": [15, 30]}})):
            with self.subTest(names=names):
                self.same(lambda: old_table(self.tab, names, groupings),
                          lambda: self.tab.table(names, groupings))

    def test_the_20_person_survey(self):
        checks = self.labor()
        self.check_all(checks)
        section_session.make_temporary(
            self.tab, {"name": "ageband", "from": "age_src", "bands": [15, 30]})
        for request in ({"condition": NO_INDUSTRY, "by": src("tmp_ageband")},
                        {"condition": eq(src("tmp_ageband"), 1), "among": EMPLOYED}):
            with self.subTest(request=json.dumps(request)):
                self.same(lambda: old_count(checks, request),
                          lambda: checks.count(request))
        summary = section_session.ColumnSummary(self.tab)
        self.same(lambda: old_summarize(summary, {"column": "age_src",
                                                  "by": "tmp_ageband"}),
                  lambda: summary.summarize({"column": "age_src", "by": "tmp_ageband"}))
        self.same(lambda: old_table(self.tab, ["q_work", "tmp_ageband"]),
                  lambda: self.tab.table(["q_work", "tmp_ageband"]))
        # The other direction: the comparison finds a changed answer.
        answer, _key = checks.count({"condition": EMPLOYED})
        answer["all_rows"]["count"] += 1
        self.assertNotEqual(_outcome(lambda: old_count(checks, {"condition": EMPLOYED})),
                            _outcome(lambda: answer))

    def test_the_blank_and_missing_values(self):
        self.check_all(self.blank_tools())

    def test_the_blank_and_missing_values_in_numpy_columns(self):
        self.check_all(self.blank_tools(numpy_columns=True))

    def test_no_rows(self):
        columns, profiles = labor_profiles()
        data = {name: [] for name in ("q_work", "branch", "age_src", "line_no",
                                      "person_code", "remark", "district")}
        store = store_of({"lstatus": [], "industrycat10": [], "whours": [], "age": [],
                          "minlaborage": [], "urban": []})
        self.check_all(self.tools(data, profiles, columns, store=store))

    def test_the_refusals_after_the_read_are_the_same(self):
        checks = self.blank_tools()
        summary = section_session.ColumnSummary(self.tab)
        # Free text in the summarized column.
        self.same(lambda: old_summarize(summary, {"column": "district"}),
                  lambda: summary.summarize({"column": "district"}))
        # Columns of a different length: 2 approved rows and 20 assembled rows.
        store = store_of({"lstatus": [1, 2], "urban": [1, 2]})
        data_checks.bind_run(self.survey, store)
        request = {"condition": EMPLOYED, "by": src("district")}
        self.same(lambda: old_count(checks, request), lambda: checks.count(request))
        self.assertEqual("refused", _outcome(lambda: checks.count(request))[0])

    def test_more_than_50_groups_are_refused_in_both(self):
        columns, profiles = labor_profiles()
        rows = 60
        data = {"q_work": [1] * rows, "branch": list(range(rows)),
                "age_src": list(range(rows)), "line_no": list(range(rows)),
                "person_code": list(range(rows)), "remark": [""] * rows,
                "district": [f"D{index}" for index in range(rows)]}
        profiles._categories["district"] = {
            "variable": "district", "kind": "string", "status": "enumerated",
            "values": [{"raw_value": f"D{index}", "value_label": ""}
                       for index in range(rows)]}
        checks = self.tools(data, profiles, columns,
                            store=store_of({"lstatus": [1] * rows}))
        request = {"condition": EMPLOYED, "by": src("district")}
        self.same(lambda: old_count(checks, request), lambda: checks.count(request))
        self.assertEqual("refused", _outcome(lambda: checks.count(request))[0])
        summary = section_session.ColumnSummary(self.tab)
        self.same(lambda: old_summarize(summary, {"column": "age_src", "by": "district"}),
                  lambda: summary.summarize({"column": "age_src", "by": "district"}))

    def test_a_value_that_is_no_dict_key_keeps_the_row_loop(self):
        columns, profiles = labor_profiles()
        data = labor_data()
        data["branch"] = [[1], None, [2]] + list(BRANCH[3:])
        checks = self.tools(data, profiles, columns, store=labor_store())
        self.assertIsNone(data_checks.distinct_rows(data["branch"]))
        request = {"condition": eq(src("branch"), None), "among": EMPLOYED}
        self.same(lambda: old_count(checks, request), lambda: checks.count(request))
        self.assertEqual("answer", _outcome(lambda: checks.count(request))[0])

    def test_random_conditions(self):
        """300 INVENTED random conditions on random columns with blanks."""
        import random

        chooser = random.Random(20261120)
        pool = [None, _NAN_A, float("nan"), _NP.nan, "", " ", "1", "a", 0, 1, 2,
                1.0, 2.5, -0.0, True, False, _NP.int64(2), _NP.float64(1), _PD.NA]
        numbers = [0, 1, 2, 2.5, -1, 15]
        scalars = [None, 0, 1, 2, 1.0, 2.5, "1", "a", True, ""]
        names = ["lstatus", "industrycat10", "whours", "age", "minlaborage", "urban"]
        sources = ["q_work", "branch", "age_src", "district"]
        rows = 40

        def reference():
            if chooser.random() < 0.6:
                return gld(chooser.choice(names))
            return src(chooser.choice(sources))

        def test():
            shape = chooser.random()
            if shape < 0.2:
                return {"left": reference(), "operator": chooser.choice(
                    data_checks._PAIR_OPERATORS), "right": reference()}
            if shape < 0.5:
                return {"input": reference(), "operator": chooser.choice(
                    data_checks._RANGE_OPERATORS), "value": chooser.choice(numbers)}
            if shape < 0.75:
                return {"input": reference(), "operator": chooser.choice(["eq", "ne"]),
                        "value": chooser.choice(scalars)}
            listed = list(dict.fromkeys(json.dumps(item) for item in
                                        chooser.sample(scalars, chooser.randint(1, 3))))
            return {"input": reference(), "operator": chooser.choice(["in", "not_in"]),
                    "value": [json.loads(item) for item in listed]}

        def condition(depth=0):
            shape = chooser.random()
            if depth >= 3 or shape < 0.4:
                return test()
            if shape < 0.55:
                return {"not": condition(depth + 1)}
            return {chooser.choice(["all", "any"]): [
                condition(depth + 1) for _ in range(chooser.randint(1, 3))]}

        columns, profiles = labor_profiles()
        for trial in range(10):
            column = lambda: [chooser.choice(pool) for _ in range(rows)]  # noqa: E731
            data = {"q_work": [chooser.choice([1, 2, None, _NAN_A, 1.0, ""])
                               for _ in range(rows)],
                    "branch": column(), "age_src": column(),
                    "line_no": list(range(rows)), "person_code": list(range(rows)),
                    "remark": [""] * rows,
                    "district": [chooser.choice(["North", "South", "", None])
                                 for _ in range(rows)]}
            if trial % 2:
                data["branch"] = _NP.array([chooser.choice([1.0, 2.0, _NP.nan, -0.0])
                                            for _ in range(rows)])
            store = store_of({name: column() for name in names})
            checks = self.tools(data, profiles, columns, store=store)
            for _ in range(30):
                request = {"condition": condition()}
                if chooser.random() < 0.4:
                    request["among"] = condition()
                if chooser.random() < 0.4:
                    request["by"] = chooser.choice([src("q_work"), src("district"),
                                                    gld("urban"), gld("lstatus")])
                with self.subTest(trial=trial, request=json.dumps(request, default=repr)):
                    self.same(lambda: old_count(checks, request),
                              lambda: checks.count(request))

    def test_random_summaries_and_tables(self):
        """INVENTED random columns: many distinct numbers, repeated numbers,
        0.0 and -0.0, numbers as text and blanks."""
        import random

        chooser = random.Random(1120)
        columns, profiles = labor_profiles()
        for trial in range(12):
            rows = chooser.choice([1, 2, 3, 57, 400])
            spread = chooser.choice([3, 50, 10 ** 6])

            def number():
                pick = chooser.random()
                if pick < 0.1:
                    return chooser.choice([None, _NAN_A, "", " ", _PD.NA])
                if pick < 0.2:
                    return chooser.choice([0.0, -0.0, 0, "-0", " 12.5 "])
                if pick < 0.3:
                    return _NP.float64(chooser.randint(0, spread) / 7)
                return chooser.randint(0, spread) / chooser.choice([1, 3, 10])

            data = {"q_work": [chooser.choice([1, 2, None, 1.0, _NAN_A, "", 2])
                               for _ in range(rows)],
                    "branch": [number() for _ in range(rows)],
                    "age_src": [number() for _ in range(rows)],
                    "line_no": list(range(rows)), "person_code": list(range(rows)),
                    "remark": [""] * rows,
                    "district": [chooser.choice(["North", "South", "", None, " "])
                                 for _ in range(rows)]}
            if trial % 3 == 1:
                data["age_src"] = _NP.array(
                    [chooser.choice([_NP.nan, -0.0, 0.0, 1.5])
                     if chooser.random() < 0.3 else chooser.randint(0, spread) / 3
                     for _ in range(rows)], dtype=_NP.float64)
            self.tools(data, profiles, columns, store=labor_store())
            summary = section_session.ColumnSummary(self.tab)
            for request in ({"column": "age_src"},
                            {"column": "age_src", "bands": [0, 10, 1000]},
                            {"column": "branch", "by": "q_work"},
                            {"column": "age_src", "by": "district", "bands": [1]}):
                with self.subTest(trial=trial, request=request):
                    self.same(lambda: old_summarize(summary, request),
                              lambda: summary.summarize(request))
            for names, groupings in ((["q_work", "district"], None),
                                     (["district", "q_work", "branch"],
                                      {"branch": {"bands": [1, 100]}})):
                with self.subTest(trial=trial, names=names):
                    self.same(lambda: old_table(self.tab, names, groupings),
                              lambda: self.tab.table(names, groupings))

    def test_distinct_rows(self):
        inverse, first, rows = data_checks.distinct_rows(
            [2, 1, 2, 1.0, True, _NAN_A, _NAN_B, None, 2])
        # 1, 1.0 and True stay apart; the two NaN objects join one value.
        self.assertEqual([0, 1, 0, 2, 3, 4, 4, 5, 0], inverse.tolist())
        self.assertEqual([0, 1, 3, 4, 5, 7], first)
        inverse, first, _rows = data_checks.distinct_rows(
            _NP.array([3.0, _NP.nan, 1.0, 3.0, _NP.nan]))
        self.assertEqual([0, 1, 2, 0, 1], inverse.tolist())
        self.assertEqual([0, 1, 2], first)
        inverse, first, _rows = data_checks.distinct_rows([])
        self.assertEqual(([], []), (inverse.tolist(), first))


if __name__ == "__main__":
    unittest.main()
