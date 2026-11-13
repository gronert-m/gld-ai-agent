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


# Added (2026-10-07, the later list, item i, round 1). The check found that
# correct routes of a survey with two wish questions (U1 more hours, U3
# another job) got the flag, because the role named only one of them. The
# contract (wish_alone: "more hours, more work or another job"), the rule
# line of the card and test_labor_rules.py accept such routes. wish can now
# name a list: 1 when one answer is yes, 0 when every answer is no, else
# blank.
WISHES = [WISH, dict(WISH, question_id="U3")]


def two_wish_rows():
    """(inputs, approved columns, expected underemployment), by hand, for
    lf.underemployment_routes(other_job=True): 1 when U1 or U3 is Yes, 0
    when both are No."""
    nan = lf.NAN
    rows = [
        # lstatus, age, minlaborage, more_hours, avail_more, other_job -> value
        (1, 30, 15, 1, 2, nan, 1),       # U1 Yes, U3 blank: one yes gives 1
        (1, 30, 15, 2, 1, 1, 1),         # U1 No, U3 Yes: 1
        (1, 45, 15, 2, nan, 2, 0),       # both No: 0
        (1, 45, 15, 2, nan, nan, None),  # U1 No, U3 blank: blank
        (1, 45, 15, nan, nan, nan, None),  # employed, no answer
        (2, 30, 15, 1, 1, 1, None),      # unemployed
        (1, 14, 15, 1, 1, 1, None),      # below the labor age
    ]
    columns = {name: [row[index] for row in rows] for index, name in enumerate(
        ("lstatus", "age", "minlaborage", "more_hours", "avail_more", "other_job"))}
    expected = [row[6] for row in rows]
    approved = {name: columns.pop(name) for name in lf.APPROVED}
    return columns, approved, expected


def u1_only():
    """Wrong routes for a survey with two wish questions: they read U1 and
    leave out U3 (another job)."""
    proposal = lf.underemployment_routes(other_job=True)
    proposal["construction"]["routes"] = [
        rf.route(1, "wants more hours", rf.test("U1", 1)),
        rf.route(0, "does not want more hours", rf.test("U1", 2)),
    ]
    for route in proposal["construction"]["routes"]:
        route["assign"]["variable"] = "underemployment"
    return with_wish(proposal, WISHES)


class TheTwoWishTests(unittest.TestCase):

    def test_the_schema_takes_a_list_of_wish_questions(self):
        schema = output_schema("underemployment")
        proposal = with_wish(lf.underemployment_routes(other_job=True), WISHES)
        Draft7Validator(schema).validate(proposal)
        catalog.validate_proposal(proposal, output_schema=schema)
        # The other direction: an empty list and an item with no codes fail.
        for wish in ([], [WISH, {"question_id": "U3", "yes": [1]}]):
            with self.subTest(wish=wish), self.assertRaises(ValidationError):
                Draft7Validator(schema).validate(
                    with_wish(lf.underemployment_routes(other_job=True), wish))

    def test_correct_routes_with_two_wish_questions_get_no_flag(self):
        rows = two_wish_rows()
        finding, values, _found = rule_finding(
            "underemployment",
            with_wish(lf.underemployment_routes(other_job=True), WISHES), rows)
        self.assertEqual(rows[2], values)
        self.assertEqual(("pass", 0), (finding["status"],
                                       finding["metrics"]["affected_rows"]))
        # The people with lstatus 1, by hand: rows 0-4 and 6.
        self.assertEqual(6, finding["metrics"]["people"])

    def test_routes_that_leave_out_one_wish_question_get_the_flag(self):
        # Row 1 (U1 No, U3 Yes): the routes give 0, the rule gives 1. Row 3
        # (U1 No, U3 blank): the routes give 0, the rule gives blank.
        rows = two_wish_rows()
        finding, values, _found = rule_finding("underemployment", u1_only(), rows)
        self.assertEqual([0, 0], [values[1], values[3]])
        self.assertEqual(("review", 2), (finding["status"],
                                         finding["metrics"]["affected_rows"]))
        self.assertEqual([{"proposed": 0, "rule": 1, "rows": 1},
                          {"proposed": 0, "rule": None, "rows": 1}],
                         finding["metrics"]["differences"])

    def test_a_list_with_an_unbound_question_cannot_be_checked(self):
        finding, _values, _found = rule_finding(
            "underemployment",
            with_wish(lf.underemployment_routes(other_job=True),
                      [WISH, dict(WISH, question_id="U9")]),
            two_wish_rows())
        self.assertEqual(("unbound", ["U9"]),
                         (finding["metrics"]["roles"], finding["metrics"]["unbound"]))

    def test_only_wish_takes_a_list(self):
        # The schema refuses a list in a role of potential_lf, and the check
        # reads it as out of form.
        proposal = lf.potential_lf_routes()
        roles = proposal["construction"]["question_roles"]
        search = roles["search"]
        roles["search"] = [search]
        with self.assertRaises(ValidationError):
            Draft7Validator(output_schema("potential_lf")).validate(proposal)
        self.assertFalse(specialized_checks._role_form("search", [search]))
        self.assertTrue(specialized_checks._role_form("search", search))
        self.assertTrue(specialized_checks._role_form("wish", WISHES))
        self.assertFalse(specialized_checks._role_form("wish", []))


class TheCardTests(LaborCase):

    def text(self, proposal, rows):
        return "\n".join(self.card(self.labor_attempt(proposal, rows)))

    def test_a_correct_two_wish_card_has_no_rule_flag(self):
        # Added (2026-10-07, the later list, item i, round 1).
        text = self.text(with_wish(lf.underemployment_routes(other_job=True),
                                   WISHES), two_wish_rows())
        self.assertNotIn("rule check", text)
        self.assertNotIn("code cannot check", text)
        self.assertIn("Ready for your decision", text)
        # The other direction: the routes that leave out U3 get the flag.
        text = "\n".join(self.card(self.labor_attempt(u1_only(), two_wish_rows(),
                                                       name="a-2")))
        # CHANGED (2026-11-04, card spacing): the flag wraps at 72 columns,
        # so the test reads the words with one space between two words. It
        # read the card text, where the flag was on one line. Owner,
        # 2026-11-04: "Need more white space in that card. Its all packed
        # text."
        self.assertIn("flag rule check: 2 of 6 people with lstatus 1 have a code "
                      "that differs from the rule", " ".join(text.split()))
        self.assertIn("    underemployment 0 where the rule gives 1: 1 person", text)

    def test_the_flag_with_its_count(self):
        text = self.text(wish_and_availability(), lf.underemployment_rows())
        # CHANGED (2026-11-04, card spacing): the flag wraps at 72 columns,
        # so the test reads the words with one space between two words.
        self.assertIn("flag rule check: 1 of 6 people with lstatus 1 has a code that "
                      "differs from the rule", " ".join(text.split()))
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
