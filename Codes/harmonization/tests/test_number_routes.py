"""The routes that give a number (2026-10-05).

Owner, 2026-10-05: "The executable strategies for educat7 does not include
multi_question_construction...", then "we should dadd that fo rall
variables taht allow multi_question_construction", and the choice "Two
steps": the category variables first (the hotfix bb2b593), then the routes
that give a number for firmsize_l, firmsize_u and wage_no_compen, in the
same push as option B.

A route of these three gives a fixed number (for example a bound of a
firm-size band) or the value of a named number column (source_id, for
example the wage amount of the question that applies). A blank value or a
declared missing code gives a blank, and no later route runs for that
person. The three share the route walk, the classify-first rule, the chain
from the data and the strategy list of the category variables.

Each attempt goes through the real executor, the real runtime with the
checker and the real persistence step, and the fill test goes through the
real fill session with a scripted runner: no model call and no network
call. Every survey, question, column, code, label and value is invented
(number_route_fixtures). Each rule is tested in both directions. The Stata
class runs only with GLD_STATA_EXE.
"""
from __future__ import annotations

import copy
import json
import math
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import ValidationError  # noqa: E402

import checker_layer  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import number_route_fixtures as nf  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import route_chain  # noqa: E402
import route_fixtures as rf  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import template_adapter  # noqa: E402
import test_category_routes as route_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402
from test_template_adapter import output_schema, render  # noqa: E402
from test_variable_card import pointer, write_json  # noqa: E402

NUMBERS = ("firmsize_l", "firmsize_u", "wage_no_compen")
ROUTES = section_session.ROUTE_STRATEGY
NAN = nf.NAN

_HELD_CONNECT = None


def _no_network(*_args, **_kwargs):
    raise AssertionError("a test of the number routes opened a network socket")


def setUpModule() -> None:
    global _HELD_CONNECT
    _HELD_CONNECT = socket.socket.connect
    socket.socket.connect = _no_network


def tearDownModule() -> None:
    socket.socket.connect = _HELD_CONNECT


def values_of(proposal, columns):
    run = executor.execute_variable(proposal, columns, column_types=nf.TYPES)
    return run.result.after[proposal["variable"]], run.display


def firm_columns():
    """Eight invented people: an exact count, the declared missing code, a
    blank count, the band 5 to 9, the open top band, an unlisted band code,
    no answer to F1, and an exact count below 0."""
    return {"f1": [1.0, 1.0, 1.0, 2.0, 2.0, 2.0, NAN, 1.0],
            "f2": [12.0, 9999.0, NAN, NAN, NAN, NAN, NAN, -2.0],
            "f3": [NAN, NAN, NAN, 2.0, 4.0, 7.0, NAN, NAN]}


# ---------------------------------------------------------------------------
# the lists
# ---------------------------------------------------------------------------


class TheListTests(unittest.TestCase):
    def test_the_number_route_variables_are_the_numbers_that_allow_routes(self):
        # CHANGED (2026-11-12, section 10): wage_no_compen_2 is a number
        # route variable too, as its primary counterpart. The list held the
        # three names of NUMBERS only.
        numbers = (*NUMBERS, "wage_no_compen_2")
        self.assertEqual(numbers, catalog.NUMBER_ROUTE_VARIABLES)
        self.assertEqual(numbers, catalog.check_number_route_variables())
        for name in numbers:
            with self.subTest(variable=name):
                self.assertIn(name, catalog.ROUTE_VARIABLES)
                self.assertIn(name, catalog.CHAIN_VARIABLES)
                self.assertIn(name, catalog.QUESTION_INPUT_VARIABLES)
                self.assertNotIn(name, catalog.CATEGORY_VARIABLES)
        # CHANGED (2026-11-12, section 10): 26. It was 20. The second job
        # adds 5 category variables and wage_no_compen_2.
        self.assertEqual(26, len(catalog.CHAIN_VARIABLES))

    def test_the_check_finds_a_drift(self):
        # The other direction: a list that leaves one variable out fails.
        with mock.patch.object(catalog, "NUMBER_ROUTE_VARIABLES",
                               ("firmsize_l", "firmsize_u")):
            with self.assertRaises(ValueError):
                catalog.check_number_route_variables()

    def test_the_fill_lists_the_routes_for_a_number_route_variable(self):
        self.assertEqual(["firmsize_l", "wage_no_compen", "unitwage"],
                         section_session.route_variables(
                             ["whours", "firmsize_l", "unempldur_l",
                              "wage_no_compen", "unitwage"]))
        self.assertEqual([*section_session.EXECUTABLE_STRATEGIES, ROUTES],
                         section_session.executable_strategies(["firmsize_u"]))
        # The other direction: a number whose policy allows no routes.
        self.assertEqual(list(section_session.EXECUTABLE_STRATEGIES),
                         section_session.executable_strategies(
                             ["whours", "unempldur_l", "unempldur_u"]))


# ---------------------------------------------------------------------------
# the output schema
# ---------------------------------------------------------------------------


class TheSchemaTests(unittest.TestCase):
    def test_each_number_schema_has_the_route_shape_and_two_assign_forms(self):
        category = output_schema("educat7")["$defs"]["route"]
        for name in NUMBERS:
            with self.subTest(variable=name):
                schema = output_schema(name)
                route = schema["$defs"]["route"]
                self.assertEqual(set(category["properties"]), set(route["properties"]))
                self.assertEqual(category["required"], route["required"])
                self.assertIn("data_step", schema["$defs"])
                self.assertIn("questionnaire_condition", schema["$defs"])
                forms = route["properties"]["assign"]["oneOf"]
                # CHANGED (2026-10-07, the later list, item g): firmsize_u has a
                # third form, a blank (value null), for the open top band of a
                # firm-size question. Its contract: "Open top intervals have a
                # missing upper bound unless a real cap is documented". The
                # other two variables keep the two forms.
                expected = [{"variable", "value"}, {"variable", "source_id"}]
                if name == "firmsize_u":
                    expected.append({"variable", "value"})
                    self.assertEqual("null", forms[2]["properties"]["value"]["type"])
                self.assertEqual(expected, [set(form["required"]) for form in forms])
                self.assertNotIn("expression", json.dumps(route["properties"]["assign"]))
        # The other direction: a number with no routes keeps the plain route
        # shape, and a category keeps one GLD code.
        plain = output_schema("whours")["$defs"]["route"]
        self.assertNotIn("questionnaire_when", plain["properties"])
        self.assertNotIn("source_id", json.dumps(category["properties"]["assign"]))

    def test_a_column_route_validates_and_a_wrong_column_is_refused(self):
        catalog.validate_proposal(nf.firm_routes(), available_columns={"f1", "f2", "f3"})
        catalog.validate_proposal(nf.wage_routes(),
                                  available_columns={"w1", "w_month", "w_week", "w4"})
        unknown = nf.firm_routes()
        unknown["construction"]["routes"][0]["assign"]["source_id"] = "f9"
        with self.assertRaises(catalog.ProposalReferenceError) as raised:
            catalog.validate_proposal(unknown)
        self.assertIn("/construction/routes/0/assign/source_id",
                      raised.exception.locations)
        provided = nf.firm_routes()
        provided["sources"][1]["kind"] = "provided_classification"
        with self.assertRaises(catalog.ProposalReferenceError) as raised:
            catalog.validate_proposal(provided)
        self.assertIn("A route column must be a raw_answer source",
                      str(raised.exception))

    def test_an_expression_and_a_column_of_a_category_are_refused(self):
        expression = nf.firm_routes()
        expression["construction"]["routes"][0]["assign"] = {
            "variable": "firmsize_l", "expression": {"input": {"source_id": "f2"}}}
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(expression)
        category = route_tests.mockup_proposal()
        category["construction"]["routes"][0]["assign"] = {
            "variable": "educat7", "source_id": "e1"}
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(category)

    def test_a_number_with_no_routes_reads_no_question(self):
        # firmsize_l may read a question now (QUESTION_INPUT_VARIABLES).
        # The other direction: whours allows no routes and reads none.
        proposal = rf.routes_proposal("whours", [], [], [], sources=("f1",))
        proposal["construction"] = {
            "strategy": "direct_copy", "source_id": "f1", "conversion": "identity",
            "evidence_refs": ["e1"], "explanation": "The invented hours."}
        proposal["scope"]["applies_if"] = {"input": {"question_id": "F1"},
                                           "operator": "eq", "value": 1}
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(proposal)


# ---------------------------------------------------------------------------
# the executor and the checker replay
# ---------------------------------------------------------------------------


class TheExecutorTests(unittest.TestCase):
    def test_the_firm_routes_give_the_count_or_the_bound(self):
        values, display = values_of(nf.firm_routes("firmsize_l"), firm_columns())
        self.assertEqual([12.0, None, None, 5, 50, None, None, -2.0], values)
        self.assertEqual([2, 0, 1, 0, 1],
                         [item["count"] for item in display["route_counts"]])
        self.assertEqual([{"route": 1, "rows": 2}], display["route_blank_rows"])
        self.assertEqual(2, display["no_true_route_rows"])
        upper, display = values_of(nf.firm_routes("firmsize_u"), firm_columns())
        # The open top band has no route for firmsize_u, so it stays blank.
        self.assertEqual([12.0, None, None, 9, None, None, None, -2.0], upper)
        self.assertEqual(3, display["no_true_route_rows"])

    def test_a_blank_column_stops_the_later_routes(self):
        proposal = nf.firm_routes("firmsize_l")
        proposal["construction"]["routes"].append(
            rf.route(0, "anyone else", {"always": True}))
        proposal["construction"]["routes"][-1]["assign"]["variable"] = "firmsize_l"
        values, display = values_of(proposal, firm_columns())
        # The people of route 1 with no count stay blank. The people whom no
        # other route fits take the last route.
        self.assertEqual([12.0, None, None, 5, 50, 0, 0, -2.0], values)
        self.assertEqual([{"route": 1, "rows": 2}], display["route_blank_rows"])

    def test_the_wage_routes_take_the_amount_of_the_question_that_applies(self):
        columns = {"w1": [1.0, 1.0, 2.0, 3.0, 3.0, 5.0, 1.0],
                   "w_month": [1200.0, 99999.0, NAN, NAN, NAN, NAN, -50.0],
                   "w_week": [NAN, NAN, 300.0, NAN, NAN, NAN, NAN],
                   "w4": [NAN, NAN, NAN, 2.0, NAN, NAN, NAN],
                   "emp": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 2.0]}
        values, display = values_of(nf.wage_routes(scope=nf.EMPLOYED), columns)
        self.assertEqual([1200.0, None, 300.0, 1500, None, None, None], values)
        self.assertEqual([{"route": 1, "rows": 1}, {"route": 2, "rows": 0}],
                         display["route_blank_rows"])
        self.assertEqual(1, display["out_of_scope_rows"])
        # The person outside the universe has a monthly amount.
        self.assertEqual(1, display["answered_anyway_rows"])

    def test_a_category_result_has_no_blank_rows(self):
        display = executor.execute_variable(
            route_tests.mockup_proposal(), route_tests.mockup_rows(),
            column_types=rf.TYPES).display
        self.assertNotIn("route_blank_rows", display)

    def test_a_text_column_is_refused_by_python_and_by_stata(self):
        proposal = nf.wage_routes()
        proposal["sources"].append(rf.source("w_text"))
        proposal["construction"]["routes"][1]["assign"]["source_id"] = "w_text"
        columns = {"w1": [2.0], "w_month": [NAN], "w_week": [NAN], "w4": [NAN],
                   "w_text": ["300"]}
        with self.assertRaises(executor.ProposalExecutionError) as raised:
            executor.execute_variable(proposal, columns, column_types=nf.TYPES)
        self.assertIn("w_text, which is not a number column", str(raised.exception))
        with self.assertRaises(template_adapter.UnsupportedConstruction):
            render(proposal, column_types=nf.TYPES, available_columns=set(columns))
        # The other direction: the number column w_week runs.
        proposal = nf.wage_routes()
        self.assertEqual([300.0], values_of(proposal, {
            "w1": [2.0], "w_month": [NAN], "w_week": [300.0], "w4": [NAN]})[0])

    def check(self, proposal, columns, values, *, outside):
        variable = proposal["variable"]
        rows = len(values)
        context = {"expected_revision": copy.deepcopy(proposal["input_revision"]),
                   "actual_revision": copy.deepcopy(proposal["input_revision"]),
                   "row_ids_before": list(range(rows)),
                   "row_ids_after": list(range(rows))}
        if outside:
            context["outside_executor"] = True
        report = checker_layer.check_result(
            variable, columns, {**columns, variable: values}, proposal=proposal,
            context=context)
        return next(item for item in report["findings"] if item["check"] == "mapping")

    def test_the_checker_replay_takes_the_column(self):
        proposal = nf.firm_routes("firmsize_l")
        values, _display = values_of(proposal, firm_columns())
        found = self.check(proposal, firm_columns(), values, outside=True)
        self.assertEqual(0, found["metrics"]["affected_rows"], found)
        # The other direction: a wrong count fails the replay.
        wrong = list(values)
        wrong[0] = 13.0
        found = self.check(proposal, firm_columns(), wrong, outside=True)
        self.assertEqual(1, found["metrics"]["affected_rows"], found)

    def test_a_route_with_an_expression_of_before_cannot_run(self):
        # A route of before with an expression (the old assign form) fails
        # the schema check, so its card is the failure card, not a crash.
        proposal = nf.firm_routes("firmsize_l")
        proposal["construction"]["routes"][0]["assign"] = {
            "variable": "firmsize_l", "expression": {"input": {"source_id": "f2"}}}
        with self.assertRaises(executor.ProposalExecutionError):
            executor.execute_variable(proposal, firm_columns(), column_types=nf.TYPES)


# ---------------------------------------------------------------------------
# the run: the gate, the classification and the chain from the data
# ---------------------------------------------------------------------------


def firm_data_chain():
    """The firm routes with a chain from the data: no question prints a
    filter, and F3 is asked if f1 = 2, from the data."""
    proposal = nf.firm_routes("firmsize_l")
    for item in proposal["questions"]:
        item["applies_if"] = {"always": True}
        item["routing"] = None
    for item in proposal["construction"]["routes"][1:]:
        item["chain_source"] = "data"
        item["data_steps"] = [{"question": "F3", "given": "F1", "asked_if": [2],
                               "reason": "F3 is blank when F1 is not No."}]
    return proposal


class TheRunTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def attempt(self, proposal, name):
        folder = Path(self.folder.name) / name
        folder.mkdir()
        (folder / "proposal.json").write_text(json.dumps(proposal))
        return folder

    def test_the_routes_of_a_number_route_variable_run(self):
        self.assertIsNone(section_run._cannot_run(self.attempt(nf.wage_routes(), "w")))
        self.assertIsNone(section_run._cannot_run(
            self.attempt(nf.firm_routes("firmsize_u"), "f")))
        # The other direction: the routes of a number with no routes in its
        # policy still get the cannot_run card.
        proposal = nf.firm_routes("firmsize_l")
        proposal["variable"] = "whours"
        strategy, _sources, _logic = section_run._cannot_run(self.attempt(proposal, "h"))
        self.assertEqual(ROUTES, strategy)

    # CHANGED (2026-10-27, check audit): the route rules take no columns now
    # (the counts of the data steps are on the card). The assertions stay.
    def test_the_classification_comes_first(self):
        proposal = nf.firm_routes("firmsize_l")
        found = route_chain.route_problems(proposal, kind=route_chain.ONE,
                                           chain=None)
        self.assertEqual("/construction/strategy", found[0][1])
        self.assertEqual([], route_chain.route_problems(
            proposal, kind=route_chain.SEVERAL, chain=None))

    def test_a_chain_from_the_data_is_counted(self):
        proposal = firm_data_chain()
        catalog.validate_proposal(proposal)
        self.assertEqual([], route_chain.chain_problems(proposal, {"source": "data"}))
        # The other direction: a route with a printed chain on a survey with
        # no document gets a flag (it was refused before 2026-10-27).
        printed = nf.firm_routes("firmsize_l")
        self.assertEqual("/construction/routes/1/chain_source",
                         route_chain.chain_problems(printed, {"source": "data"})[0][1])
        _values, display = values_of(proposal, firm_columns())
        steps = display["chain_steps"]
        self.assertEqual([2, 3, 4, 5], [item["route"] for item in steps])
        self.assertEqual({"skip"}, {item["status"] for item in steps})


# ---------------------------------------------------------------------------
# the card
# ---------------------------------------------------------------------------


class NumberCardCase(route_tests.RouteCase):
    """Attempts of number route proposals in an invented Work/harmonization,
    with the approved lstatus (and the approved firmsize_l of the pair)."""

    def number_attempt(self, proposal, before, approved, *, name="a-1",
                       display=None):
        variable = proposal["variable"]
        root = self.harmonization / "variables" / variable / "attempts" / name
        write_json(root / "task.json", {
            "schema_version": "1.0", "variable": variable, "attempt_id": name,
            "shared_payload": pointer(self.shared, self.shared.relative_to(
                self.harmonization).as_posix())})
        write_json(root / "proposal.json", proposal)
        write_json(root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": variable,
            "proposal": pointer(root / "proposal.json"),
            "validation": {"schema_valid": True},
            "accepted_at_utc": "2026-10-05T12:00:00+00:00"})
        rows = len(next(iter(before.values())))
        before = {**before, "hhid": list(range(rows)), "pid": [1] * rows}
        types = {**nf.TYPES, "hhid": "numeric", "pid": "numeric"}
        runner = executor.VariableRuntimeExecutor(proposal, before, column_types=types,
                                                  approved_columns=approved)
        checked = runtime.run_submission(
            {"variable": variable, "proposal": proposal},
            expected_variable=variable, before=before, available_columns=set(before),
            expected_survey_id=proposal["survey_id"], expected_row_unit="person",
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            proposal_schema=output_schema(variable), approved_dependencies={},
            questionnaire_documents={},
            checker_context={
                "actual_revision": copy.deepcopy(proposal["input_revision"]),
                "row_keys": ["hhid", "pid"],
                "row_key_receipt": {
                    "input_revision": copy.deepcopy(proposal["input_revision"]),
                    "row_keys": ["hhid", "pid"], "row_count": rows},
                "approved_columns": sorted(approved)},
            executor=runner, column_types=types)
        shown = dict(runner.last_execution.display)
        if display is not None:
            shown = display(shown)
        review.persist_checked_attempt(root, checked, execution_display=shown)
        self.done = runner.last_execution
        return root

    def text(self, root) -> str:
        return "\n".join(self.card(root))


def lstatus_of(columns):
    """The invented approved lstatus: employed when emp is 1."""
    return [1.0 if value == 1 else 2.0 for value in columns["emp"]]


class TheCardTests(NumberCardCase):
    def test_the_firmsize_l_card(self):
        rows = nf.firm_rows(40)
        root = self.number_attempt(nf.firm_routes("firmsize_l"), rows,
                                   {"lstatus": lstatus_of(rows)})
        text = self.text(root)
        self.assertIn("Labour (JOB) 4/11 - firmsize_l", text)
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. The result (or the GLD value) comes first on the
        # line of the route number, the condition is a bullet under it, and
        # "then" takes the place of the arrow. The tables with the columns
        # "conclusion" and "GLD map" are gone. The words do not change.
        self.assertRegex(text, r"1   exact count \(value of f2\)\n +\* F1 = Yes\n")
        self.assertRegex(text, r"3   5 to 9 workers \(5\)\n +\* F1 = No, then F3 = 5 to 9\n")
        self.assertRegex(text, r"otherwise   no firm size")
        self.assertRegex(text, r"1   firmsize_l = f2\n +\* f1 == 1\n")
        self.assertRegex(text, r"4   firmsize_l = 10\n +\* f1 == 2 & f3 == 3\n")
        # CHANGED (2026-10-08, the GLD column of the route table): each row of
        # the route table shows the GLD value after the result: "value of f2"
        # for the route column and ". missing" for the rows with no value. The
        # header names "GLD firmsize_l". Owner, 2026-10-08: "tehre is the route
        # in numbers, but we need to also show how this maps to the GLD
        # variable", and "Yes".
        # CHANGED (2026-10-08, the lstatus universe): the universe is the
        # employed (lstatus = 1), so the 12 invented people with lstatus 2
        # are outside the universe. Before, 9 of them were the row
        # "template line: lstatus is not 1" and 3 were in "no route fits"
        # (10, now 7), and the people asked were 40 (now 28). The flag of
        # the people with no answer to F3 counts the employed only (5, now
        # 3). The shares follow the people asked. Owner, 2026-10-08: "the
        # universe for potential_lf and nlfreason should be the out of
        # labor force", and the brief applies it to each variable with
        # "replace <var> = . if lstatus != 1".
        self.assertIn("universe       employed (lstatus = 1)", text)
        self.assertIn("people asked   28", text)
        self.assertRegex(text, r"\n {11}-2 +2 +7\.1%\n")
        self.assertRegex(text, r"Blank +12 +42\.9%")
        self.assertRegex(text, r"not asked \(outside the universe\) +12\n")
        self.assertRegex(text, r"route\s+result\s+GLD firmsize_l\s+people")
        self.assertRegex(text, r"1      exact count +value of f2 +9\n")
        self.assertRegex(text, r"-      outside the universe \(lstatus != 1\) +\. missing +12\n")
        self.assertNotIn("template line: lstatus is not 1", text)
        self.assertRegex(text, r"-      route 1: no value in f2 +\. missing +5\n")
        self.assertRegex(text, r"-      no route fits +\. missing +7\n")
        self.assertIn("3 people said No to F1 but have no answer to F3", text)
        # A count below 0 is a flag with its count, never a fail.
        self.assertIn("flag below 0: 2 people", text)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the NOTES mockup).
        self.assertIn("NOTES      * routes  5 from 2 questions (F1, F3)", text)
        self.assertIn("Ready for your decision", text)
        # The route rows, the blank rows and the people whom no route fits
        # add up to the people asked.
        # CHANGED (2026-10-08, the lstatus universe): the people asked are
        # the 28 employed people. No template line clears a person, and the
        # 12 people outside the group are in template_universe and in
        # out_of_scope_rows. The assertion was 40 with the template line
        # rows.
        diagnostics = json.loads((root / "result.json").read_text())["diagnostics"]
        self.assertNotIn("template_cleared", diagnostics)
        self.assertEqual(28, sum(item["rows"] for item in diagnostics["route_counts"])
                         + sum(item["rows"] for item in diagnostics["route_blank_rows"])
                         + diagnostics["no_true_route_rows"])
        # CHANGED (2026-10-09, the lstatus group): and "answered", the 9
        # people of lstatus 2 whom a route gives a value (the 9 of the old
        # row "template line: lstatus is not 1"). The record was {"rule",
        # "rows"}.
        self.assertEqual({"rule": ["ne", "lstatus", 1], "rows": 12, "answered": 9},
                         diagnostics["template_universe"])
        self.assertEqual(12, diagnostics["out_of_scope_rows"])

    def test_the_firmsize_u_card_has_the_pairs(self):
        rows = nf.firm_rows(40)
        approved = {"lstatus": lstatus_of(rows)}
        self.number_attempt(nf.firm_routes("firmsize_l"), rows, approved)
        lower = self.done.result.after["firmsize_l"]
        root = self.number_attempt(nf.firm_routes("firmsize_u"), rows,
                                   {**approved, "firmsize_l": lower})
        text = self.text(root)
        self.assertRegex(text, r"pairs of firmsize_l and firmsize_u +rows")
        self.assertRegex(text, r"5 - 9 +3\n")
        self.assertRegex(text, r"50 - blank +1\n")
        # The open top band has no route for firmsize_u: the card flags it.
        self.assertIn("1 person said No to F1 and 50 or more to F3, but no route fits",
                      text)
        self.assertIn("Ready for your decision", text)

    def test_the_wage_card(self):
        rows = nf.wage_rows(40)
        root = self.number_attempt(nf.wage_routes(scope=nf.EMPLOYED), rows,
                                   {"lstatus": [1.0] * 40})
        text = self.text(root)
        self.assertIn("Labour (WAGE) 1/2 - wage_no_compen", text)
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. The result (or the GLD value) comes first on the
        # line of the route number, the condition is a bullet under it, and
        # "then" takes the place of the arrow. The tables with the columns
        # "conclusion" and "GLD map" are gone. The words do not change.
        self.assertRegex(text, r"2   weekly amount \(value of w_week\)\n +\* W1 = By the "
                               r"week\n")
        self.assertRegex(text, r"4   band 1,000 to 1,999 \(1500\)\n +\* W1 = Cannot say, "
                               r"then W4 = 1,000 to 1,999\n")
        self.assertRegex(text, r"1   wage_no_compen = w_month\n +\* w1 == 1\n")
        # CHANGED (2026-10-08, the GLD column of the route table): each row of
        # the route table shows the GLD value after the result: ". missing" for
        # the rows with no value. The header names "GLD wage_no_compen". Owner,
        # 2026-10-08: "tehre is the route in numbers, but we need to also show
        # how this maps to the GLD variable", and "Yes".
        # CHANGED (2026-10-08, the lstatus universe): the universe is the
        # employed and the scope, so the row of the people outside it names
        # both. Everyone has lstatus 1 here, so the count stays 5. The
        # assertion was "outside the universe (emp != 1)". With the GLD
        # column, the row wraps after "lstatus == 1".
        self.assertIn("universe       employed (lstatus = 1) and column emp = 1", text)
        self.assertRegex(text, r"-      outside the universe \(not \(lstatus == 1 +"
                               r"\. missing +5\n +& emp == 1\)\)\n")
        self.assertRegex(text, r"-      route 1: no value in w_month +\. missing +4\n")
        self.assertRegex(text, r"-      route 2: no value in w_week +\. missing +1\n")
        self.assertIn("flag below 0: 1 person", text)
        self.assertIn("Ready for your decision", text)
        block = (root / "rendered-block.do").read_text()
        self.assertIn("gen double wage_no_compen = .", block)
        self.assertIn("replace wage_no_compen = w_month if wage_no_compen == . & "
                      "w1 == 1 ///", block)
        self.assertIn("replace wage_no_compen = . if !(emp == 1)", block)
        self.assertNotIn("tempvar", block)

    def test_many_amounts_give_the_wage_band_and_the_statistics(self):
        columns = {"w1": [1.0] * 15, "w_month": [float(100 * item) for item in range(14)]
                   + [-50.0], "w_week": [NAN] * 15, "w4": [NAN] * 15}
        root = self.number_attempt(nf.wage_routes(), columns, {"lstatus": [1.0] * 15})
        text = self.text(root)
        self.assertRegex(text, r"0 or above +14")
        self.assertRegex(text, r"flag below 0 \(impossible\): 1 row")
        self.assertRegex(text, r"median +600")
        # CHANGED (2026-10-08, the GLD column of the route table): each row of
        # the route table shows the GLD value after the result: "value of
        # w_month" for the route column. The header names "GLD wage_no_compen".
        # Owner, 2026-10-08: "tehre is the route in numbers, but we need to
        # also show how this maps to the GLD variable", and "Yes".
        self.assertRegex(text, r"1      monthly amount +value of w_month +15\n")
        self.assertIn("Ready for your decision", text)

    def test_the_card_names_the_questions_of_the_find(self):
        # The run adds the classification of the saved find to the display
        # of a route variable (section_run); the number routes are route
        # variables, so the card shows it.
        def classified(display):
            return {**display, review.CLASSIFICATION: {
                "kind": "several questions", "questions": ["F1", "F2", "F3"],
                "reason": "firmsize_l needs F1, F2 and F3.", "by": "find"}}

        rows = nf.firm_rows(40)
        root = self.number_attempt(nf.firm_routes("firmsize_l"), rows,
                                   {"lstatus": lstatus_of(rows)}, display=classified)
        self.assertIn("built from 3 questions (F1, F2, F3)", self.text(root))
        # The other direction: a category classification on a variable that
        # is not a route variable is refused.
        with self.assertRaises(review.ProposalReviewError):
            review._check_classification(
                {review.CLASSIFICATION: {"kind": "one question", "questions": [],
                                         "reason": None, "by": "find"}}, "whours")

    def test_an_unreachable_number_route_gives_a_flag(self):
        # F3 is asked only if F1 is No, so a route "F1 = Yes -> F3 = 1 to
        # 4" cannot be reached.
        proposal = nf.firm_routes("firmsize_l")
        proposal["construction"]["routes"].append(
            rf.route(3, "never asked", rf.test("F1", 1), rf.test("F3", 1)))
        proposal["construction"]["routes"][-1]["assign"]["variable"] = "firmsize_l"
        rows = nf.firm_rows(40)
        root = self.number_attempt(proposal, rows, {"lstatus": lstatus_of(rows)})
        report = json.loads((root / "checker.json").read_text())["report"]
        finding = next(item for item in report["findings"]
                       if item["check"] == "route_reach")
        self.assertEqual("review", finding["status"])
        text = self.text(root)
        self.assertIn("route 6 cannot be reached: F3 is not asked after the "
                      "answers before it", text)
        self.assertIn("Ready for your decision", text)
        # The other direction: every route of the fixtures can be reached.
        self.assertEqual([], checker_layer.unreachable_routes(nf.firm_routes()))
        self.assertEqual([], checker_layer.unreachable_routes(nf.wage_routes()))

    def test_a_chain_from_the_data_shows_its_steps(self):
        root = self.number_attempt(firm_data_chain(), nf.firm_rows(40),
                                   {"lstatus": [1.0] * 40})
        text = self.text(root)
        self.assertIn("chain inferred from the data (no questionnaire)", text)
        self.assertIn("F3 is asked if f1 = 2 (from the data; routes 2, 3, 4, 5)", text)

    def test_tampered_blank_rows_cannot_be_saved(self):
        rows = nf.firm_rows(40)

        def tamper(display):
            display = copy.deepcopy(display)
            display["route_blank_rows"][0]["route"] = 2
            return display

        with self.assertRaises(review.ProposalReviewError):
            self.number_attempt(nf.firm_routes("firmsize_l"), rows,
                                {"lstatus": lstatus_of(rows)}, display=tamper)

        # The other direction: a category result with blank rows is refused.
        def add(display):
            return {**display, "route_blank_rows": []}

        with self.assertRaises(review.ProposalReviewError):
            self.attempt(route_tests.mockup_proposal(), route_tests.mockup_rows(),
                         display=add)


# ---------------------------------------------------------------------------
# the fill check, through the real fill session
# ---------------------------------------------------------------------------

SEVERAL = {"kind": "several questions", "chain": "questionnaire",
           "reason": "firmsize_l needs F1, F2 and F3: F2 or F3 by the F1 answer."}
ONE = {"kind": "one question", "reason": "F3 alone gives the firm size."}


def firm_find(classification):
    """The invented find of firmsize_l. The questions are on the two pages
    of the invented labor form."""
    proposal = firm_on_form()
    entry = {"columns": ["f1", "f2", "f3"], "question_ids": ["F1", "F2", "F3"]}
    if classification is not None:
        entry["classification"] = classification
    return {"questions": copy.deepcopy(proposal["questions"]),
            "shortlist": {"firmsize_l": entry}}


def firm_on_form():
    """The firm routes with the questions on the invented labor form."""
    proposal = nf.firm_routes("firmsize_l")
    for item in proposal["questions"]:
        item["document_id"] = "labor-form"
        item["page"] = 1 if item["id"] == "F1" else 2
    return proposal


class TheFillTests(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        shared = geo.geo_shared(self, variables=["firmsize_l"])
        shared["columns"] = geo.geo_columns() + [
            geo._column("f1", "Knows the number of workers", "byte", 2,
                        value_labels="yes_no"),
            geo._column("f2", "Number of workers", "int", 30, mean=40.0,
                        kind="continuous"),
            geo._column("f3", "Band of workers", "byte", 4, value_labels="band")]
        categories = geo.geo_categories()

        def enumerated(name, pairs):
            return {"variable": name, "kind": "numeric",
                    "distinct_nonmissing": len(pairs), "status": "enumerated",
                    "withheld_reason": None,
                    "values": [{"raw_value": str(code), "value_label": label,
                                "effective_value_label": label, "n_obs": 10,
                                "value_kind": "numeric"} for code, label in pairs]}

        categories["columns"] += [enumerated("f1", nf.YES_NO),
                                  enumerated("f3", nf.FIRM_BANDS)]
        self.build = geo.write_geo_payload(self, variables=["firmsize_l"],
                                           shared=shared, categories=categories)

    def fill(self, classification, requests):
        self.runners: list = []
        return section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=["firmsize_l"],
            find=firm_find(classification), batch_id="b1",
            runner_factory=geo.factory(self.runners, requests))

    def replies(self):
        return [reply for request in self.runners[0].replies for reply in request]

    def test_a_several_question_firm_size_gets_its_routes(self):
        result = self.fill(SEVERAL, [[geo.call("firmsize_l", firm_on_form())]])
        self.assertEqual("accepted", self.replies()[0]["status"], self.replies())
        self.assertEqual(ROUTES, result.accepted["firmsize_l"].proposal[
            "construction"]["strategy"])
        runtime_part = json.loads(self.runners[0].texts[0])["runtime"]
        self.assertEqual([*section_session.EXECUTABLE_STRATEGIES, ROUTES],
                         runtime_part["executable_strategies"])
        self.assertEqual(["firmsize_l"], runtime_part["route_variables"])

    # CHANGED (2026-10-27, check audit): the test asserted that the
    # classify-first rule refuses the routes. The audit made the rule a flag
    # of the card (item PC-10, owner: "checks flag, never block"), so the
    # routes are accepted with one flag limitation.
    def test_a_one_question_firm_size_gets_a_flag(self):
        result = self.fill(ONE, [[geo.call("firmsize_l", firm_on_form())]])
        reply = self.replies()[0]
        self.assertEqual("accepted", reply["status"])
        self.assertIn("The find marked firmsize_l as one question, but the proposal "
                      "uses routes.", [item["issue"] for item in result.accepted[
                          "firmsize_l"].proposal["limitations"]])

    def test_the_fill_prompt_names_the_number_assign(self):
        text = " ".join((HERE.parent / "prompts" / "section-fill.md")
                        .read_text(encoding="utf-8").split())
        self.assertIn("- `assign`: one GLD code. A number (firmsize_l, firmsize_u, "
                      "wage_no_compen) takes a fixed `value` or the `source_id` of "
                      "the number column that gives the value.", text)
        self.assertNotIn("\u2014", text)


# ---------------------------------------------------------------------------
# Python and Stata give the same rows
# ---------------------------------------------------------------------------

PASSED = "NUMBER_ROUTE_PARITY_PASSED"
ROWS = 300


def with_last_route():
    proposal = nf.firm_routes("firmsize_l")
    proposal["construction"]["routes"].append(rf.route(0, "anyone else", {"always": True}))
    proposal["construction"]["routes"][-1]["assign"]["variable"] = "firmsize_l"
    return proposal


def filtered_column_first():
    """A route column whose condition tests F3, a question with a printed
    filter (F1 = No), comes first. The later routes then test that its
    condition is false, with the filter of F3 inside."""
    proposal = nf.firm_routes("firmsize_l")
    first = nf.column_route("f2", "top band count", rf.test("F1", 2), rf.test("F3", 4))
    first["assign"]["variable"] = "firmsize_l"
    proposal["construction"]["routes"].insert(0, first)
    return proposal


# (name, proposal, rows)
CASES = [
    ("a route column with a filtered question comes first",
     filtered_column_first, lambda: nf.firm_rows(ROWS, seed=59)),
    ("firmsize_l: the exact count or the lower bound",
     lambda: nf.firm_routes("firmsize_l"), lambda: nf.firm_rows(ROWS)),
    ("firmsize_u: the open top band has no route",
     lambda: nf.firm_routes("firmsize_u"), lambda: nf.firm_rows(ROWS, seed=41)),
    ("firmsize_l with a universe",
     lambda: nf.firm_routes("firmsize_l", scope=nf.EMPLOYED),
     lambda: nf.firm_rows(ROWS, seed=43)),
    ("a blank count stops a later route that is always true",
     with_last_route, lambda: nf.firm_rows(ROWS, seed=47)),
    ("wage_no_compen: the amount of the question that applies, or a band",
     lambda: nf.wage_routes(scope=nf.EMPLOYED), lambda: nf.wage_rows(ROWS)),
    ("firmsize_l with a chain from the data", firm_data_chain,
     lambda: nf.firm_rows(ROWS, seed=53)),
]


def literal(value) -> str:
    """A Stata number literal that gives the same double as the value."""
    number = float(value)
    return str(int(number)) if number.is_integer() else repr(number)


def setup_lines(columns: dict) -> list[str]:
    """Stata lines that make the number columns exactly, row by row, as
    doubles."""
    rows = len(next(iter(columns.values())))
    lines = ["clear", f"set obs {rows}"]
    for name, values in columns.items():
        lines.append(f"gen double {name} = .")
        for row, value in enumerate(values, start=1):
            if not math.isnan(value):
                lines.append(f"replace {name} = {literal(value)} in {row}")
    return lines


def assertion_lines(variable: str, values: list) -> list[str]:
    lines = [f"confirm numeric variable {variable}"]
    for row, value in enumerate(values, start=1):
        lines.append(f"assert missing({variable}) in {row}" if value is None
                     else f"assert {variable} == {literal(value)} in {row}")
    return lines


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class NumberRouteStataParityTests(unittest.TestCase):
    def run_stata(self, text: str) -> str:
        with tempfile.TemporaryDirectory(prefix="gld-number-parity-") as directory:
            folder = Path(directory)
            dofile = folder / "parity.do"
            dofile.write_text(text, encoding="utf-8")
            subprocess.run([os.environ["GLD_STATA_EXE"], "-b", "do", str(dofile)],
                           cwd=folder, check=True, timeout=120, capture_output=True)
            log = folder / "parity.log"
            deadline = time.monotonic() + 60
            output = ""
            while time.monotonic() < deadline:
                if log.exists():
                    output = log.read_text(errors="replace")
                    if f"\n{PASSED}\n" in output or "end of do-file" in output:
                        break
                time.sleep(.1)
            return output

    def lines(self, cases, *, change=None):
        """The do-file lines of the cases: the readable block, then the
        compiled block, each with the assertions of the Python values.
        ``change`` changes the Python values of the first case."""
        text = ["clear all", "set more off"]
        for number, (name, build, rows) in enumerate(cases):
            proposal, columns = build(), rows()
            variable = proposal["variable"]
            execution = executor.execute_variable(proposal, columns,
                                                  column_types=nf.TYPES)
            values = list(execution.result.after[variable])
            # Each case meets every outcome: a value from a column, a fixed
            # value, a blank column and a person whom no route fits (or the
            # last route).
            self.assertTrue(any(isinstance(value, float) for value in values), name)
            self.assertTrue(any(isinstance(value, int) for value in values), name)
            self.assertTrue(execution.display["route_blank_rows"][0]["rows"], name)
            if change is not None and number == 0:
                values = change(values)
            block = render(proposal, column_types=nf.TYPES,
                           available_columns=set(columns))
            self.assertNotIn("tempvar", block, name)
            with mock.patch.object(template_adapter, "_number_route_lines",
                                   return_value=None):
                compiled = render(proposal, column_types=nf.TYPES,
                                  available_columns=set(columns))
            self.assertIn("tempvar", compiled, name)
            # The template block clears people with lstatus != 1, so lstatus
            # is 1 here: the parity is of the routes.
            text += [f"* case: {name}", *setup_lines(columns),
                     "gen byte lstatus = 1", block.rstrip("\n"),
                     *assertion_lines(variable, values),
                     f"* case: {name}, the compiled block", f"drop {variable}",
                     compiled.rstrip("\n"), *assertion_lines(variable, values)]
        text.append(f'display "{PASSED}"')
        return "\n".join(text) + "\n"

    def test_python_and_stata_give_the_same_rows(self):
        output = self.run_stata(self.lines(CASES))
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_a_wrong_python_value_fails_in_stata(self):
        # The other direction: one changed value of the first case stops the
        # do-file at its assertion.
        def change(values):
            values = list(values)
            row = next(index for index, value in enumerate(values)
                       if isinstance(value, float))
            values[row] = values[row] + 1
            return values

        output = self.run_stata(self.lines(CASES[:1], change=change))
        self.assertNotIn(f"\n{PASSED}\n", output)
        self.assertIn("assertion is false", output)


if __name__ == "__main__":
    unittest.main()
