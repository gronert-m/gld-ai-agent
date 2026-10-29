"""The open top band of firmsize_u gets a route that gives a blank (2026-10-07).

Added (2026-10-07, the later list, results group, item g). The later list:
"Number routes: the open top band of firmsize_u has no route." The contract
of firmsize_u says "Open top intervals have a missing upper bound unless a
real cap is documented". A route gave a fixed number or the value of a
column, so the people of an open top band such as "50 or more" fell to "no
route fits" on the card. The route assign of firmsize_u now has a third
form, a blank (value null). firmsize_l keeps the lower bound of the band,
and wage_no_compen keeps its numbers.

The proposal goes through the real schema check, the real executor, the
real runtime with the checker and the real persistence step, and Python
and Stata give the same rows (the Stata class runs only with
GLD_STATA_EXE). Every question, column, code, label and value is invented
(number_route_fixtures). Each rule is tested in both directions.
"""
from __future__ import annotations

import copy
import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import ValidationError  # noqa: E402

import checker_layer  # noqa: E402
import number_route_fixtures as nf  # noqa: E402
import route_fixtures as rf  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import template_adapter  # noqa: E402
import test_number_routes as numbers  # noqa: E402

OPEN_BAND = "50 or more workers"


def open_band(variable="firmsize_u"):
    """The firm-size routes with a last route for the open top band (F3 = 4)
    that gives a blank."""
    proposal = nf.firm_routes(variable)
    route = rf.route(None, OPEN_BAND, rf.test("F1", 2), rf.test("F3", 4))
    route["assign"]["variable"] = variable
    proposal["construction"]["routes"].append(route)
    return proposal


class TheSchemaTests(unittest.TestCase):

    def test_a_blank_route_of_firmsize_u_validates(self):
        catalog.validate_proposal(open_band(), available_columns={"f1", "f2", "f3"})
        self.assertEqual(("firmsize_u",), catalog.BLANK_ROUTE_VARIABLES)
        # The contract lets the route value of firmsize_u be blank.
        contract = checker_layer.contract("firmsize_u")
        guard = contract["properties"]["construction"]["properties"]["routes"]
        value = guard["items"]["properties"]["assign"]["properties"]["value"]
        self.assertIn({"type": "null"}, value["anyOf"])

    def test_a_blank_route_of_the_other_numbers_is_refused(self):
        # The other direction: firmsize_l gives the lower bound of the band,
        # and wage_no_compen gives a number, so a blank route fails.
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(open_band("firmsize_l"))
        wage = nf.wage_routes()
        wage["construction"]["routes"][-1]["assign"]["value"] = None
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(wage)
        for variable in ("firmsize_l", "wage_no_compen"):
            with self.subTest(variable=variable):
                contract = checker_layer.contract(variable)
                guard = contract["properties"]["construction"]["properties"]["routes"]
                value = guard["items"]["properties"]["assign"]["properties"]["value"]
                self.assertEqual({"$ref": "#/$defs/value"}, value)


class TheExecutorTests(unittest.TestCase):

    def test_the_open_band_is_blank_and_counted_in_its_route(self):
        values, display = numbers.values_of(open_band(), numbers.firm_columns())
        self.assertEqual([12.0, None, None, 9, None, None, None, -2.0], values)
        counts = [(item["assigned_value"], item["count"])
                  for item in display["route_counts"]]
        self.assertEqual((None, 1), counts[-1])
        # The person of the open band no longer falls to "no route fits".
        self.assertEqual(2, display["no_true_route_rows"])
        _values, before = numbers.values_of(nf.firm_routes("firmsize_u"),
                                            numbers.firm_columns())
        self.assertEqual(3, before["no_true_route_rows"])

    def test_the_checker_replay_agrees(self):
        proposal = open_band()
        values, _display = numbers.values_of(proposal, numbers.firm_columns())
        case = numbers.TheExecutorTests()
        found = case.check(proposal, numbers.firm_columns(), values, outside=True)
        self.assertEqual(0, found["metrics"]["affected_rows"], found)
        # The other direction: a number for the open band fails the replay.
        wrong = list(values)
        wrong[4] = 50
        found = case.check(proposal, numbers.firm_columns(), wrong, outside=True)
        self.assertEqual(1, found["metrics"]["affected_rows"], found)

    def test_the_readable_block_names_the_blank(self):
        block = numbers.render(open_band(), column_types=nf.TYPES,
                               available_columns={"f1", "f2", "f3"})
        self.assertIn(f"* Route 5: {OPEN_BAND}", block)
        self.assertIn("replace firmsize_u = . if", block)


class TheCardTests(numbers.NumberCardCase):

    def test_the_card_shows_the_blank_route(self):
        rows = nf.firm_rows(40)
        approved = {"lstatus": numbers.lstatus_of(rows)}
        self.number_attempt(nf.firm_routes("firmsize_l"), rows, approved)
        lower = self.done.result.after["firmsize_l"]
        root = self.number_attempt(open_band(), rows,
                                   {**approved, "firmsize_l": lower})
        text = self.text(root)
        self.assertIn(f"{OPEN_BAND} (blank)", text)
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. The result (or the GLD value) comes first on the
        # line of the route number, the condition is a bullet under it, and
        # "then" takes the place of the arrow. The tables with the columns
        # "conclusion" and "GLD map" are gone. The words do not change.
        self.assertRegex(text, r"5   firmsize_u = \.\n +\* f1 == 2 & f3 == 4\n")
        self.assertRegex(text, r"50 - blank +1\n")
        self.assertNotIn("50 or more to F3, but no route fits", text)
        self.assertIn("Ready for your decision", text)

    def test_without_the_route_the_card_flags_the_band(self):
        # The other direction: with no route for the band, the person falls
        # to "no route fits", as before.
        rows = nf.firm_rows(40)
        approved = {"lstatus": numbers.lstatus_of(rows)}
        self.number_attempt(nf.firm_routes("firmsize_l"), rows, approved)
        lower = self.done.result.after["firmsize_l"]
        root = self.number_attempt(nf.firm_routes("firmsize_u"), rows,
                                   {**approved, "firmsize_l": lower})
        self.assertIn("1 person said No to F1 and 50 or more to F3, but no route fits",
                      self.text(root))


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class OpenBandStataParityTests(unittest.TestCase):
    """The readable and the compiled block give the Python rows. The do-file
    helpers are those of test_number_routes."""

    run_stata = numbers.NumberRouteStataParityTests.run_stata
    lines = numbers.NumberRouteStataParityTests.lines
    CASES = [("firmsize_u: the open top band gives a blank", open_band,
              lambda: nf.firm_rows(numbers.ROWS, seed=41))]

    def test_python_and_stata_give_the_same_rows(self):
        proposal, columns = open_band(), nf.firm_rows(numbers.ROWS, seed=41)
        values, display = numbers.values_of(proposal, columns)
        self.assertTrue(display["route_counts"][-1]["count"])
        self.assertIn(None, values)
        output = self.run_stata(self.lines(self.CASES))
        self.assertIn(f"\n{numbers.PASSED}\n", output, output[-6000:])

    def test_a_number_for_the_open_band_fails_in_stata(self):
        # The other direction: Python rows that give the open band 50 stop
        # the do-file at its assertion.
        proposal, columns = open_band(), nf.firm_rows(numbers.ROWS, seed=41)
        values, _display = numbers.values_of(proposal, columns)
        band = [row for row, (f1, f3) in enumerate(zip(columns["f1"], columns["f3"]))
                if f1 == 2 and f3 == 4]
        self.assertTrue(band)

        def change(held):
            held = list(held)
            held[band[0]] = 50
            return held

        output = self.run_stata(self.lines(self.CASES, change=change))
        self.assertNotIn(f"\n{numbers.PASSED}\n", output)
        self.assertIn("assertion is false", output)


if __name__ == "__main__":
    unittest.main()
