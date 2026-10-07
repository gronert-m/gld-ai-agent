"""The rule check of underemployment (the check labor_rule, 2026-10-07).

Added (2026-10-07, the later list, results group, item i). The later list:
"no code flag for the underemployment rule". The owner, 2026-10-04:
"Underemployment should basically be a question among the employed, who
still want to work more work". The wish alone decides; availability is not
a part of the rule. Only the rule line of the card said so, so routes that
also asked for availability passed every check.

The routes of underemployment now name the question of the wish in
construction.question_roles (the role wish, with the codes of yes and of
no). Code computes the rule again for the people with lstatus 1: 1 when the
person wants more work, 0 when the person does not, blank when the answer
is blank. It counts the people whose code differs. It is a flag with counts
on the card, never a fail and never a refusal, as for potential_lf. Owner,
2026-10-02: "It should just show me the numbers rather than deny the coding
proposal".

Every test runs in both directions. Every survey, question, column, code
and count is invented (labor_fixtures).
"""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import Draft7Validator  # noqa: E402
from jsonschema.exceptions import ValidationError  # noqa: E402

import labor_fixtures as lf  # noqa: E402
import route_fixtures as rf  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import specialized_checks  # noqa: E402
from test_labor_rule_check import rule_finding  # noqa: E402
from test_labor_rules import LaborCase, execute  # noqa: E402
from test_template_adapter import output_schema  # noqa: E402

WISH = {"question_id": "U1", "yes": [1], "no": [2]}


def with_wish(proposal, wish=WISH):
    proposal["construction"]["question_roles"] = {"wish": copy.deepcopy(wish)}
    return proposal


def wish_and_availability():
    """Wrong routes: 1 only when the person wants more hours and could
    start them (U1 Yes and U2 Yes), else 0 when U1 is answered."""
    proposal = lf.underemployment_routes()
    proposal["construction"]["routes"] = [
        rf.route(1, "wants more, available", rf.test("U1", 1), rf.test("U2", 1)),
        rf.route(0, "wants more, not available", rf.test("U1", 1), rf.test("U2", 2)),
        rf.route(0, "does not want more hours", rf.test("U1", 2)),
    ]
    for route in proposal["construction"]["routes"]:
        route["assign"]["variable"] = "underemployment"
    return with_wish(proposal)


class TheSchemaTests(unittest.TestCase):

    def test_the_routes_may_name_the_wish(self):
        self.assertEqual(("wish",), catalog.RULE_ROLES["underemployment"])
        schema = output_schema("underemployment")
        for proposal in (with_wish(lf.underemployment_routes()),
                         lf.underemployment_routes()):
            with self.subTest(roles="question_roles" in proposal["construction"]):
                Draft7Validator(schema).validate(proposal)
                catalog.validate_proposal(proposal, output_schema=schema)

    def test_a_wish_with_no_codes_or_an_extra_role_fails_the_shape(self):
        schema = output_schema("underemployment")
        proposal = with_wish(lf.underemployment_routes())
        del proposal["construction"]["question_roles"]["wish"]["no"]
        with self.assertRaises(ValidationError):
            Draft7Validator(schema).validate(proposal)
        # Availability is not a part of the rule, so it is no role.
        proposal = with_wish(lf.underemployment_routes())
        proposal["construction"]["question_roles"]["availability"] = dict(
            WISH, question_id="U2")
        with self.assertRaises(ValidationError):
            Draft7Validator(schema).validate(proposal)


class TheRuleTests(unittest.TestCase):

    def test_the_wish_alone_gets_no_flag(self):
        rows = lf.underemployment_rows()
        finding, values, _found = rule_finding(
            "underemployment", with_wish(lf.underemployment_routes()), rows)
        self.assertEqual(rows[2], values)
        self.assertEqual("pass", finding["status"])
        self.assertEqual(0, finding["metrics"]["affected_rows"])
        # The people with lstatus 1, by hand: rows 0-4 and 7 of
        # underemployment_rows.
        self.assertEqual(6, finding["metrics"]["people"])

    def test_routes_that_need_availability_get_the_flag_with_its_count(self):
        # underemployment_rows: row 0 wants more hours and could not start
        # them. The rule gives 1, the wrong routes give 0: 1 person.
        rows = lf.underemployment_rows()
        finding, values, found = rule_finding("underemployment",
                                              wish_and_availability(), rows)
        self.assertEqual(0, values[0])
        self.assertEqual("review", finding["status"])
        self.assertEqual(1, finding["metrics"]["affected_rows"])
        self.assertEqual([{"proposed": 0, "rule": 1, "rows": 1}],
                         finding["metrics"]["differences"])
        self.assertNotIn("fail", {item["status"] for item in found.values()})

    def test_the_check_never_changes_a_value(self):
        rows = lf.underemployment_rows()
        proposal = wish_and_availability()
        plain = copy.deepcopy(proposal)
        del plain["construction"]["question_roles"]
        self.assertEqual(execute(plain, rows).result.after["underemployment"],
                         execute(proposal, rows).result.after["underemployment"])

    def test_no_wish_role_gives_the_review_that_code_cannot_check(self):
        finding, _values, _found = rule_finding(
            "underemployment", lf.underemployment_routes(), lf.underemployment_rows())
        self.assertEqual(("review", "missing", 0),
                         (finding["status"], finding["metrics"]["roles"],
                          finding["metrics"]["affected_rows"]))
        self.assertEqual(specialized_checks.LABOR_RULE_UNCHECKED["missing"],
                         finding["message"])

    def test_a_wish_on_an_unbound_question_cannot_be_checked(self):
        finding, _values, _found = rule_finding(
            "underemployment", with_wish(lf.underemployment_routes(),
                                         dict(WISH, question_id="U9")),
            lf.underemployment_rows())
        self.assertEqual(("unbound", ["U9"]),
                         (finding["metrics"]["roles"], finding["metrics"]["unbound"]))


class TheCardTests(LaborCase):

    def text(self, proposal, rows):
        return "\n".join(self.card(self.labor_attempt(proposal, rows)))

    def test_the_flag_with_its_count(self):
        text = self.text(wish_and_availability(), lf.underemployment_rows())
        self.assertIn("flag rule check: 1 of 6 people with lstatus 1 has a code that "
                      "differs from the rule", text)
        self.assertIn("    underemployment 0 where the rule gives 1: 1 person", text)
        self.assertIn("Ready for your decision", text)

    def test_a_correct_card_has_no_rule_flag(self):
        text = self.text(with_wish(lf.underemployment_routes()),
                         lf.underemployment_rows())
        self.assertNotIn("rule check", text)
        self.assertNotIn("code cannot check", text)
        self.assertIn("Ready for your decision", text)


if __name__ == "__main__":
    unittest.main()
