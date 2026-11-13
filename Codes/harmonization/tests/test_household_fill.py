"""The household fill of subnatid1 and urban (2026-09-30).

The owner ruled on 2026-09-30: "As for subnatid and urban, you are right
that it should be coded at the household level, so if the same member dont
have it then we should impute it." A member with no value takes the one
value that the other members of the household share.

Every survey, column, code and value in here is invented. The expected rows
are written by hand, because the executor and the checker share one rule
(checker_layer.household_fill). No model call happens. The Stata runs are
in test_geo_stata_parity.py.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

from jsonschema import ValidationError

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import schema_catalog  # noqa: E402
import section_session  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import test_variable_card as card_tests  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402
from test_variable_executor import copy_proposal  # noqa: E402

NAN = float("nan")
# A respondent value of a text column. It must never reach a display, a
# saved file or a message.
# CHANGED (2026-09-30, B1 run loop): the old name and text of this test
# value had the shape of a secret, and the secret scan of the readiness
# suite refused the line. Spec R9: "Rename the test value ... to
# SENTINEL". The value stays a respondent value that must never reach a
# display, a summary or a saved file.
# CHANGED (2026-10-02, short text table). Owner, 2026-10-02: "For wave it
# should tabulate it not do this". A text result with at most 12 values of at
# most 30 characters now shows each value on the card. The old sentinel had
# 29 characters, so the card showed it. The sentinel now has 39 characters,
# more than the 30 of the rule, so it stays a free text that the display,
# the summary and the saved files must never hold. The assertions of the
# tests do not change.
SENTINEL = "SENTINEL_HOUSEHOLD_PLACE_7713_FREE_TEXT"
TYPES = {"Region": "numeric", "Urban_Rural": "numeric",
         "Region_name": "string", "hhid": "numeric", "hhtext": "string",
         "pid": "numeric", "Age": "numeric"}
FILL_ONE = "then fill from the household (hhid): a member with no value takes"


def with_fill(proposal, keys=("hhid",)):
    """The proposal with a household fill on the invented keys."""
    proposal = copy.deepcopy(proposal)
    known = {item["id"] for item in proposal["sources"]}
    for key in keys:
        if key not in known:
            proposal["sources"].append(source(key))
    proposal["construction"]["household_fill"] = {
        "key_source_ids": list(keys), "rule": "single_household_value"}
    return proposal


def recode(keys=("hhid",)):
    return with_fill(geo.subnatid1_recode(), keys)


def data(**extra):
    """Invented rows. The households of hhid:

    1: a value and a blank member. 2: two members with one value and a
    blank member. 3: two values and a blank member. 4: one blank member.
    5: two blank members. 6: an unmapped code and a value. The last two
    rows have a blank hhid.
    """
    columns = {
        "hhid":   [1,   1,   2,   2,   2,   3,   3,   3,   4,   5,   5,   6,    6,   NAN, NAN],
        "Region": [1.0, NAN, 2.0, 2.0, NAN, 1.0, 2.0, NAN, NAN, NAN, NAN, 99.0, 3.0, NAN, 2.0],
    }
    columns.update(extra)
    return columns


EXPECTED = ["1 - Alpha", "1 - Alpha", "2 - Beta", "2 - Beta", "2 - Beta",
            "1 - Alpha", "2 - Beta", None, None, None, None,
            "3 - Gamma", "3 - Gamma", None, "2 - Beta"]


def run(proposal, before=None):
    return executor.execute_variable(
        proposal, data() if before is None else before, column_types=TYPES)


def check(proposal, before, after_values=None, *, outside=False):
    """The checker findings by name, for the executor's result.

    CHANGED (2026-10-02, lighter checks, verifier round 2): with ``outside``
    the context holds outside_executor=True, as the runtime sets it for an
    outside executor, so the checker replays the mapping. Without it the
    checker takes the path of the trusted in-process executor."""
    result = run(proposal, before)
    after = dict(result.result.after)
    if after_values is not None:
        after[proposal["variable"]] = after_values
    context = {"expected_revision": copy.deepcopy(proposal["input_revision"]),
               "actual_revision": copy.deepcopy(proposal["input_revision"])}
    if outside:
        context["outside_executor"] = True
    report = checker_layer.check_result(
        proposal["variable"], before, after, proposal=proposal, context=context)
    found: dict[str, list[dict]] = {}
    for item in report["findings"]:
        found.setdefault(item["check"], []).append(item)
    return found


class SchemaTests(unittest.TestCase):
    def test_a_fill_validates_on_a_marked_copy_or_recode(self):
        schema_catalog.validate_proposal(recode(), available_columns=set(data()))
        urban = with_fill(copy_proposal("urban", "Urban_Rural", "identity"))
        schema_catalog.validate_proposal(
            urban, available_columns={"Urban_Rural", "hhid"})
        two = recode(("hhid", "hhtext"))
        schema_catalog.validate_proposal(
            two, available_columns={"Region", "hhid", "hhtext"})

    def test_a_fill_elsewhere_is_refused_by_the_schema(self):
        male = base("male")
        male["construction"]["household_fill"] = {
            "key_source_ids": ["raw_value"], "rule": "single_household_value"}
        lstatus = copy.deepcopy(male)
        lstatus["variable"] = "lstatus"
        lstatus["domain"] = {"own_use_production": {"treatment": "Invented."}}
        retained = base("urban")
        retained["sources"] = [source("urban", "provided_classification"),
                               source("hhid")]
        retained["construction"] = {
            "strategy": "verified_gld_variable_retained", "source_id": "urban",
            "alignment": {name: {"evidence_refs": ["e1"], "finding": "Aligned."}
                          for name in ("definition", "universe",
                                       "reference_period", "codes_and_units")},
            "evidence_refs": ["e1"], "explanation": "Invented.",
            "household_fill": {"key_source_ids": ["hhid"],
                               "rule": "single_household_value"}}
        other_rule = recode()
        other_rule["construction"]["household_fill"]["rule"] = "most_common"
        empty = recode()
        empty["construction"]["household_fill"]["key_source_ids"] = []
        for name, proposal in (("male", male), ("lstatus", lstatus),
                               ("retained", retained), ("rule", other_rule),
                               ("empty keys", empty)):
            with self.subTest(case=name), self.assertRaises(ValidationError):
                schema_catalog.validate_proposal(proposal)
        # The same male and urban proposals without the step validate.
        del male["construction"]["household_fill"]
        schema_catalog.validate_proposal(male)
        del retained["construction"]["household_fill"]
        schema_catalog.validate_proposal(retained)

    def test_a_key_must_be_a_declared_assembled_raw_answer(self):
        outside = geo.subnatid1_recode()
        outside["construction"]["household_fill"] = {
            "key_source_ids": ["hhid"], "rule": "single_household_value"}
        with self.assertRaises(schema_catalog.ProposalReferenceError) as caught:
            schema_catalog.validate_proposal(outside)
        self.assertIn("Unknown source list: hhid", str(caught.exception))
        self.assertIn("/construction/household_fill/key_source_ids",
                      caught.exception.locations)
        with self.assertRaises(schema_catalog.ProposalReferenceError) as caught:
            schema_catalog.validate_proposal(recode(),
                                             available_columns={"Region"})
        self.assertIn("/sources/1/id", caught.exception.locations)
        provided = recode()
        provided["sources"][1]["kind"] = "provided_classification"
        derived = recode()
        derived["sources"][1] = source("age", "derived_source")
        derived["construction"]["household_fill"]["key_source_ids"] = ["age"]
        derived["dependencies"] = ["age"]
        derived["dependency_revisions"] = {"age": "f" * 64}
        for name, proposal in (("provided", provided), ("derived", derived)):
            with self.subTest(kind=name):
                with self.assertRaises(schema_catalog.ProposalReferenceError) as caught:
                    schema_catalog.validate_proposal(proposal)
                self.assertTrue(str(caught.exception).startswith(
                    "A household key must be a raw_answer source"))
                self.assertEqual(("/sources/1/kind",), caught.exception.locations)
        # The raw_answer key validates.
        schema_catalog.validate_proposal(recode(), available_columns=set(data()))

    def test_only_the_two_marked_variables_have_the_step(self):
        folder = schema_catalog.ROOT
        marked = set()
        with_step = {}
        for path in sorted((folder / "contract schema").glob("contract_*.json")):
            variable = path.stem.removeprefix("contract_")
            knowledge = json.loads(path.read_text())["x-gld"]
            if "household_level" in knowledge:
                self.assertIs(True, knowledge["household_level"])
                marked.add(variable)
            output = json.loads((folder / "output schema" /
                                 f"output_{variable}.json").read_text())
            shapes = output["properties"]["construction"]["oneOf"][1:]
            with_step[variable] = {
                shape["properties"]["strategy"]["const"] for shape in shapes
                if "household_fill" in shape["properties"]}
        self.assertEqual({"subnatid1", "urban"}, marked)
        # CHANGED (2026-09-30, B1 run loop): the owner deferred 15 variables:
        # "lets ignore panel for now", "Lets not code secondary employment for
        # now" and "can we remove t_hours_total and t_hours-others here and
        # njobs?" 51 output schemas.
        # CHANGED (2026-11-12, section 10): 62 output schemas. It was 51. The
        # owner added the 11 second-job variables.
        self.assertEqual(62, len(with_step))
        self.assertEqual({"direct_copy", "recode_or_standardize"},
                         with_step["subnatid1"])
        self.assertEqual({"direct_copy", "recode_or_standardize"},
                         with_step["urban"])
        self.assertEqual(set(), set().union(*(
            strategies for variable, strategies in with_step.items()
            if variable not in {"subnatid1", "urban"})))


class ExecutorTests(unittest.TestCase):
    def test_the_fill_gives_the_hand_written_rows(self):
        result = run(recode())
        self.assertEqual(EXPECTED, result.result.after["subnatid1"])
        # Rows 2, 5 and 12 are filled. Household 3 keeps its blank member.
        self.assertEqual({"keys": ["hhid"], "filled_rows": 3,
                          "conflict_households": 1, "conflict_blank_rows": 1,
                          "key_unique": False},
                         result.display["household_fill"])
        # The unmapped code 99 counts before the fill.
        self.assertEqual(1, result.display["unmapped_rows"])
        self.assertEqual(executor._result_revision(EXPECTED, "subnatid1"),
                         result.result.result_revision)

    def test_without_a_fill_the_rows_are_the_recode(self):
        result = run(geo.subnatid1_recode())
        self.assertEqual(["1 - Alpha", None, "2 - Beta", "2 - Beta", None,
                          "1 - Alpha", "2 - Beta", None, None, None, None,
                          None, "3 - Gamma", None, "2 - Beta"],
                         result.result.after["subnatid1"])
        self.assertNotIn("household_fill", result.display)

    def test_a_unique_key_fills_nothing(self):
        before = data(pid=list(range(1, 16)))
        result = run(recode(("pid",)), before)
        self.assertEqual({"keys": ["pid"], "filled_rows": 0,
                          "conflict_households": 0, "conflict_blank_rows": 0,
                          "key_unique": True},
                         result.display["household_fill"])
        self.assertEqual(run(geo.subnatid1_recode(), before).result.after["subnatid1"],
                         result.result.after["subnatid1"])

    def test_a_key_with_only_blank_parts_is_not_unique(self):
        before = data(hhid=[NAN] * 15)
        counts = run(recode(), before).display["household_fill"]
        self.assertEqual((0, False), (counts["filled_rows"], counts["key_unique"]))

    def test_rows_outside_or_undecided_are_neither_filled_nor_counted(self):
        # Household 1: an adult with a value, a child with no value.
        # Household 2: a child with a value, an adult with no value.
        # Household 3: a child that the scope cannot decide, with no value.
        before = {"hhid": [1, 1, 2, 2, 3, 3],
                  "Region": [1.0, NAN, 2.0, NAN, NAN, 3.0],
                  "Age": [30, 9, 8, 40, 7, 50]}
        proposal = recode()
        proposal["sources"].append(source("Age"))
        proposal["scope"]["applies_if"] = {
            "input": {"source_id": "Age"}, "operator": "ge", "value": 15}
        result = run(proposal, before)
        self.assertEqual(["1 - Alpha", None, None, None, None, "3 - Gamma"],
                         result.result.after["subnatid1"])
        self.assertEqual(0, result.display["household_fill"]["filled_rows"])
        undecided = copy.deepcopy(proposal)
        undecided["scope"]["applies_if"] = {"any": [
            proposal["scope"]["applies_if"],
            {"unresolved": True, "reason": "Invented."}]}
        result = run(undecided, before)
        self.assertEqual(3, result.display["scope_unknown_rows"])
        self.assertEqual(["1 - Alpha", None, None, None, None, "3 - Gamma"],
                         result.result.after["subnatid1"])
        # Everyone in the scope: the child of household 1 is filled.
        everyone = run(recode(), before)
        self.assertEqual(["1 - Alpha", "1 - Alpha", "2 - Beta", "2 - Beta",
                          "3 - Gamma", "3 - Gamma"],
                         everyone.result.after["subnatid1"])

    def test_number_keys_join_by_value_and_text_keys_exactly(self):
        before = {"hhid": [1, 1.0, 2], "hhtext": ["a", "a", "a "],
                  "Region": [2.0, NAN, NAN]}
        self.assertEqual(["2 - Beta", "2 - Beta", None],
                         run(recode(), before).result.after["subnatid1"])
        before = {"hhid": [7, 8, 8], "hhtext": ["a", "a", "a "],
                  "Region": [2.0, NAN, NAN]}
        self.assertEqual(["2 - Beta", "2 - Beta", None],
                         run(recode(("hhtext",)), before).result.after["subnatid1"])
        # Two key columns: the rows must agree on both.
        self.assertEqual(["2 - Beta", None, None],
                         run(recode(("hhid", "hhtext")), before)
                         .result.after["subnatid1"])

    def test_a_text_of_spaces_is_a_value(self):
        proposal = with_fill(copy_proposal(column="Region_name",
                                           conversion="identity"))
        before = {"hhid": [1, 1, 2, 2, 2],
                  "Region_name": [" ", "", " ", "Alpha", ""]}
        result = run(proposal, before)
        # Household 1: the blank member takes " ". Household 2 holds " " and
        # "Alpha", so its blank member stays blank.
        self.assertEqual([" ", " ", " ", "Alpha", None],
                         result.result.after["subnatid1"])
        self.assertEqual({"keys": ["hhid"], "filled_rows": 1,
                          "conflict_households": 1, "conflict_blank_rows": 1,
                          "key_unique": False},
                         result.display["household_fill"])

    def test_the_urban_recode_fills_a_number(self):
        proposal = with_fill(geo.urban_recode())
        before = {"hhid": [1, 1, 2], "Urban_Rural": [2.0, NAN, 1.0]}
        self.assertEqual([0, 0, 1], run(proposal, before).result.after["urban"])

    def test_the_display_holds_counts_and_names_only(self):
        proposal = with_fill(copy_proposal(column="Region_name",
                                           conversion="identity"))
        before = {"hhid": [1, 1, 2], "Region_name": [SENTINEL, "", "Other"]}
        result = run(proposal, before)
        self.assertEqual([SENTINEL, SENTINEL, "Other"], result.result.after["subnatid1"])
        self.assertNotIn(SENTINEL, json.dumps(result.display))
        absent = {"Region_name": [SENTINEL, "", "Other"]}
        with self.assertRaises(executor.ProposalExecutionError) as caught:
            run(proposal, absent)
        self.assertNotIn(SENTINEL, str(caught.exception))

    def test_the_helper_leaves_its_inputs_unchanged(self):
        values = ["x", None]
        keys = {"hhid": [1, 1]}
        filled, counts = checker_layer.household_fill(values, keys, [True, True])
        self.assertEqual(["x", "x"], filled)
        self.assertEqual(["x", None], values)
        self.assertEqual({"hhid": [1, 1]}, keys)
        self.assertEqual(1, counts["filled_rows"])
        with self.assertRaises(ValueError):
            checker_layer.household_fill(values, keys, [True])


class CheckerTests(unittest.TestCase):
    def test_the_replay_passes_on_the_executor_result(self):
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not replay the recode and the household fill (the mapping
        # replay) for the trusted in-process executor of the run. The
        # approved plan of the lighter checks (owner: "Ok") removes that
        # second computation, so the trusted path asserts the executor
        # values. An outside executor (context key outside_executor=True)
        # keeps the replay, so the test also asserts the replay verdict of
        # 50e84e0 on that path.
        # The trusted path also asserts the message of the executor line
        # (added assertion).
        self.assertEqual(EXPECTED, list(run(recode()).result.after["subnatid1"]))
        found = check(recode(), data())
        self.assertEqual(("pass", checker_layer.MAPPING_BY_EXECUTOR),
                         (found["mapping"][0]["status"],
                          found["mapping"][0]["message"]))
        found = check(recode(), data(), outside=True)
        self.assertEqual("pass", found["mapping"][0]["status"])
        self.assertEqual(0, found["mapping"][0]["metrics"]["affected_rows"])

    def test_the_executor_fills_right_and_an_outside_replay_fails_on_a_wrong_fill(self):
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the name
        # was test_the_replay_fails_on_a_wrong_fill. The test asserts the
        # executor and the replay of an outside executor now, and the new
        # name says both. The rename weakens no assertion.
        cases = {
            # A conflict member (row 8) is filled.
            "conflict filled": {7: "1 - Alpha"},
            # A fillable member (row 2) stays blank.
            "fillable blank": {1: None},
            # A member's own value (row 6) changes.
            "own value": {6: "1 - Alpha"},
        }
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not replay the recode and the household fill (the mapping
        # replay) for the trusted in-process executor of the run. The
        # approved plan of the lighter checks (owner: "Ok") removes that
        # second computation, so the trusted path asserts the executor
        # values. An outside executor (context key outside_executor=True)
        # keeps the replay, so the test also asserts the replay verdict of
        # 50e84e0 on that path.
        values = list(run(recode()).result.after["subnatid1"])
        for name, changes in cases.items():
            with self.subTest(case=name):
                wrong = list(EXPECTED)
                for row, value in changes.items():
                    self.assertNotEqual(value, values[row])
                    self.assertEqual(EXPECTED[row], values[row])
                    wrong[row] = value
                found = check(recode(), data(), wrong, outside=True)
                self.assertEqual("fail", found["mapping"][0]["status"])
                self.assertEqual(1, found["mapping"][0]["metrics"]["affected_rows"])

    def test_a_copy_with_spaces_gives_no_false_failure(self):
        proposal = with_fill(copy_proposal(column="Region_name",
                                           conversion="identity"))
        before = {"hhid": [1, 1, 2, 2, 2],
                  "Region_name": [" ", "", " ", "Alpha", ""]}
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the test
        # runs on both paths (added path). The trusted in-process executor
        # gets no mapping replay, and an outside executor (context key
        # outside_executor=True) keeps it. The assertions of 50e84e0 hold
        # on each path.
        for outside in (False, True):
            with self.subTest(outside=outside):
                self.assertEqual("pass", check(proposal, before, outside=outside)[
                    "mapping"][0]["status"])

    def test_the_filled_unmapped_member_passes_the_replay_and_gets_the_coverage_review(self):
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the test
        # runs on both paths (added path). The trusted in-process executor
        # gets no mapping replay, and an outside executor (context key
        # outside_executor=True) keeps it. The assertions of 50e84e0 hold
        # on each path.
        for outside in (False, True):
            with self.subTest(outside=outside):
                found = check(recode(), data(), outside=outside)
                self.assertEqual("pass", found["mapping"][0]["status"])
                self.assertEqual(1, found["unmapped_codes"][0]["metrics"]["affected_rows"])
                coverage = found["geography_code_coverage"][0]
                # CHANGED (2026-10-27, check audit): review with the count;
                # it was "fail" (item CF-01, owner: "checks flag, never
                # block").
                self.assertEqual("review", coverage["status"])
                self.assertEqual(1, coverage["metrics"]["affected_rows"])

    def test_an_absent_key_column_blocks_the_mapping_check(self):
        proposal = recode()
        before = data()
        result = run(proposal, before)
        after = dict(result.result.after)
        del before["hhid"]
        report = checker_layer.check_result(
            "subnatid1", before, {k: v for k, v in after.items() if k != "hhid"},
            proposal=proposal, context={})
        mapping = [item for item in report["findings"] if item["check"] == "mapping"]
        # The proposal check fails first: the key column is not assembled.
        self.assertEqual([], mapping)
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not replay the recode and the household fill (the mapping
        # replay) for the trusted in-process executor of the run. The
        # approved plan of the lighter checks (owner: "Ok") removes that
        # second computation, so the trusted path asserts the executor
        # values. An outside executor (context key outside_executor=True)
        # keeps the replay, so the test also asserts the replay verdict of
        # 50e84e0 on that path.
        # The executor refuses an absent key column: its local validation
        # stops first, as the proposal check of the checker does.
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "failed local validation"):
            run(proposal, before)
        # The replay of an outside executor alone blocks an absent key column.
        run_state = checker_layer.Run("subnatid1", before, after, proposal,
                                      {"outside_executor": True})
        run_state.scope_states = [True] * len(after["subnatid1"])
        checker_layer._mapping(run_state, run_state.scope_states)
        self.assertEqual(("blocked", "A household key column is unavailable.",
                          ["hhid"]),
                         (run_state.findings[0]["status"],
                          run_state.findings[0]["message"],
                          run_state.findings[0]["metrics"]["columns"]))

    def test_a_replay_error_row_stays_one_error_and_is_not_filled(self):
        proposal = recode()
        # The code 3 now matches two recode rows, so its row is an error.
        proposal["construction"]["mapping"].append(
            {"source_codes": [3], "target": "3 - Other", "evidence_refs": ["e1"]})
        before = {"hhid": [1, 1], "Region": [3.0, NAN]}
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not replay the recode and the household fill (the mapping
        # replay) for the trusted in-process executor of the run. The
        # approved plan of the lighter checks (owner: "Ok") removes that
        # second computation, so the trusted path asserts the executor
        # values. An outside executor (context key outside_executor=True)
        # keeps the replay, so the test also asserts the replay verdict of
        # 50e84e0 on that path.
        # The executor refuses a code that matches two recode rows, so no
        # result of the error row reaches the checker or the household fill.
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "more than one"):
            run(proposal, before)
        after = {**before, "subnatid1": ["3 - Gamma", None]}

        def mapping(values):
            state = checker_layer.Run("subnatid1", before,
                                      {**after, "subnatid1": values}, proposal,
                                      {"outside_executor": True})
            checker_layer._mapping(state, [True, True])
            return state.findings[0]["metrics"]["affected_rows"]

        # The replay of an outside executor: the error row gives no
        # household value, so the blank member stays.
        self.assertEqual(1, mapping(["3 - Gamma", None]))
        self.assertEqual(2, mapping(["3 - Gamma", "3 - Gamma"]))


class CardTests(unittest.TestCase):
    def setUp(self):
        card_tests.VariableCardTests.setUp(self)

    def attempt(self, proposal, name="a-1"):
        return card_tests.VariableCardTests.attempt(self, proposal, name=name)

    def card(self, root):
        return card_tests.VariableCardTests.card(self, root)

    screen = staticmethod(card_tests.VariableCardTests.screen)

    def test_the_card_shows_the_fill_line_and_its_counts(self):
        # The invented hhid of the card fixture: 1, 1, 2, 2, 3. Household 1
        # holds two values; household 2 fills its unmapped member.
        root = self.attempt(recode())
        text = "\n".join(self.card(root))
        self.assertIn(FILL_ONE, text)
        self.assertIn("filled from the household: 1", text)
        self.assertIn("households with two values: 1 (0 members left blank)", text)
        self.assertNotIn("is unique for every row", text)
        saved = json.loads((root / review.RESULT_RECORD).read_text())
        self.assertEqual({"keys": ["hhid"], "filled_rows": 1,
                          "conflict_households": 1, "conflict_blank_rows": 0,
                          "key_unique": False},
                         saved["diagnostics"]["household_fill"])

    def test_a_card_without_a_conflict_has_no_conflict_line(self):
        # The invented key household: rows 3 and 4 share one household, one
        # member with Urban and one blank member.
        before = {**card_tests.columns(), "household": [1, 2, 3, 3, 4]}
        root = card_tests.VariableCardTests.attempt(
            self, with_fill(geo.urban_recode(), ("household",)), before=before)
        text = "\n".join(self.card(root))
        self.assertIn("filled from the household: 1", text)
        self.assertNotIn("households with two values", text)
        plain = "\n".join(self.card(self.attempt(geo.urban_recode(), name="a-2")))
        self.assertNotIn("fill from the household", plain)
        self.assertNotIn("filled from the household", plain)

    def test_a_unique_key_gives_its_flag_line(self):
        text = "\n".join(self.card(self.attempt(recode(("pid", "hhid")))))
        self.assertIn("filled from the household: 0", text)
        # CHANGED (2026-11-04, card spacing): the flag wraps at 72 columns,
        # so the test reads the words with one space between two words. It
        # read the card text, where the flag was on one line. Owner,
        # 2026-11-04: "Need more white space in that card. Its all packed
        # text."
        self.assertIn("the household key (pid, hhid) is unique for every row, "
                      "so no member was filled", " ".join(text.split()))

    def test_the_reader_needs_valid_fill_counts(self):
        root = self.attempt(recode())
        path = root / review.RESULT_RECORD
        good = json.loads(path.read_text())
        self.assertEqual(good, review._read_result(root))
        faults = {
            "missing": lambda d: d.pop("household_fill"),
            "other keys": lambda d: d["household_fill"].update(extra=1),
            "negative": lambda d: d["household_fill"].update(filled_rows=-1),
            "key list": lambda d: d["household_fill"].update(keys=["pid"]),
            "not a bool": lambda d: d["household_fill"].update(key_unique=0),
        }
        for name, change in faults.items():
            with self.subTest(fault=name):
                bad = copy.deepcopy(good)
                change(bad["diagnostics"])
                path.write_text(json.dumps(bad))
                with self.assertRaises(review.ProposalReviewError):
                    review._read_result(root)
        path.write_text(json.dumps(good))
        # A result without a fill refuses the counts.
        other = self.attempt(geo.subnatid1_recode(), name="a-3")
        path = other / review.RESULT_RECORD
        plain = json.loads(path.read_text())
        plain["diagnostics"]["household_fill"] = good["diagnostics"]["household_fill"]
        path.write_text(json.dumps(plain))
        with self.assertRaises(review.ProposalReviewError):
            review._read_result(other)

    def test_the_saved_files_hold_no_value(self):
        proposal = with_fill(copy_proposal(column="Region_name",
                                           conversion="identity"))
        before = card_tests.columns()
        before["Region_name"] = [SENTINEL, "", "Other", SENTINEL, ""]
        root = card_tests.VariableCardTests.attempt(self, proposal, before=before)
        text = "\n".join(self.card(root))
        self.assertIn(FILL_ONE, text)
        self.assertNotIn(SENTINEL, text)
        for path in root.iterdir():
            self.assertNotIn(SENTINEL, path.read_text(), path.name)


class PromptTests(unittest.TestCase):
    def test_the_fill_prompt_holds_the_household_rule(self):
        text = " ".join(section_session.FILL_PROMPT.read_text(
            encoding="utf-8").split())
        self.assertIn("A variable whose contract knowledge has `household_level` "
                      "true is coded at the household level.", text)
        self.assertIn("`shared_payload.scope.row_key`", text)
        self.assertIn("add `household_fill` to the construction", text)
        self.assertNotIn("\u2014", text)
        find = qx.FIND_PROMPT.read_text(encoding="utf-8")
        self.assertIn("When the brief marks a variable `household_level`", find)
        self.assertNotIn("\u2014", find)

    def test_the_find_brief_marks_the_household_variables(self):
        tasks = {}
        for variable in ("subnatid1", "urban", "survey"):
            contract = json.loads((schema_catalog.ROOT / "contract schema" /
                                   f"contract_{variable}.json").read_text())
            tasks[variable] = {"contract": {"knowledge": contract["x-gld"]}}
        brief = {entry["variable"]: entry for entry in
                 qx.section_brief(tasks, list(tasks))}
        self.assertIs(True, brief["subnatid1"]["household_level"])
        self.assertIs(True, brief["urban"]["household_level"])
        self.assertNotIn("household_level", brief["survey"])


if __name__ == "__main__":
    unittest.main()
