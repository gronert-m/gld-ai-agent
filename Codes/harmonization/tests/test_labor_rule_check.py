"""The rule check of potential_lf and nlfreason (the check labor_rule).

Added (2026-10-04). The check of build D2a found: "No code check enforces
the order of the nlfreason routes or the exclusive-or of potential_lf. If
the model writes 'searched and available -> 1' or puts the search reason
first, every check passes. Only the rule line on the card shows the error."

The route result names its question roles (construction.question_roles):
which bound question is the search question, which is the availability
question, and which are the two reason questions. Code computes the owner's
rule again from their answers and counts the people whose code differs. The
check is a flag with counts on the card, never a fail and never a refusal.
Owner, 2026-10-02: "It should just show me the numbers rather than deny the
coding proposal". The owner's rules: "Potential_lf shoud just be seeking but
not available or those not seeking but available" (2026-10-04), and for
nlfreason "start with why not available to work, if those people who are
available to work are not looking for work, then we go and see what their
reason was" (2026-09-30).

Every test runs in both directions: a correct proposal gets no flag, and a
wrong proposal gets the flag with the count written by hand. Every survey,
question, column, code and count is invented (labor_fixtures).
"""
from __future__ import annotations

import copy
import json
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
import proposal_review as review  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import specialized_checks  # noqa: E402
from test_labor_rules import LaborCase, check, execute  # noqa: E402
from test_schema_catalog import base  # noqa: E402
from test_template_adapter import output_schema  # noqa: E402

RULE = specialized_checks.LABOR_RULE
NONE_WRONG = dict.fromkeys(specialized_checks.ORDER_KINDS, 0)


def rule_finding(variable, proposal, rows, values=None):
    """The labor_rule finding of the checker, or None, and the values of the
    executor (or ``values`` from an outside executor)."""
    columns, approved, _expected = rows
    if values is None:
        values = execute(proposal, rows).result.after[variable]
    found = check(variable, proposal, columns, approved, values)
    return found.get(RULE), values, found


def wrong(**kinds):
    return {**NONE_WRONG, **kinds}


class TheSchemaTests(unittest.TestCase):
    """question_roles is an optional field of the routes of the two."""

    def routes_shape(self, variable):
        schema = output_schema(variable)
        return next(item for item in schema["properties"]["construction"]["oneOf"]
                    if item.get("properties", {}).get("strategy", {}).get("const")
                    == "multi_question_construction")

    def test_the_two_route_shapes_hold_the_optional_roles(self):
        for variable, names in catalog.RULE_ROLES.items():
            with self.subTest(variable=variable):
                shape = self.routes_shape(variable)
                roles = shape["properties"]["question_roles"]
                self.assertEqual(set(names), set(roles["properties"]))
                self.assertEqual(sorted(names), sorted(roles["required"]))
                self.assertNotIn("question_roles", shape["required"])
        # The other direction: another route variable has no roles.
        # CHANGED (2026-10-07, the later list, item i): underemployment has
        # the role wish now (RULE_ROLES, checked by the loop above), so the
        # other direction reads school in its place.
        for variable in ("school", "educat7"):
            with self.subTest(variable=variable):
                self.assertNotIn("question_roles",
                                 self.routes_shape(variable)["properties"])

    def test_the_built_schemas_hold_the_shape_of_the_catalog(self):
        # The committed output schemas and the catalog code agree.
        for variable in catalog.RULE_ROLES:
            with self.subTest(variable=variable):
                self.assertEqual(catalog.question_roles_shape(variable),
                                 self.routes_shape(variable)["properties"]["question_roles"])
                shapes = catalog.strategy_shapes(variable)
                self.assertNotIn("question_roles",
                                 shapes["multi_question_construction"]["required"])
        # CHANGED (2026-10-07, the later list, item i): underemployment has a
        # shape now, so the other direction reads educat7 in its place.
        self.assertIsNone(catalog.question_roles_shape("educat7"))

    def test_a_proposal_with_or_without_roles_is_valid(self):
        for proposal in (lf.potential_lf_routes(), lf.potential_lf_routes(roles=False),
                         lf.nlfreason_routes(), lf.nlfreason_routes(roles=False),
                         lf.nlfreason_routes(status=True)):
            with self.subTest(variable=proposal["variable"]):
                Draft7Validator(output_schema(proposal["variable"])).validate(proposal)
                catalog.validate_proposal(
                    proposal, output_schema=output_schema(proposal["variable"]))

    def test_a_role_without_its_no_codes_fails_the_shape(self):
        proposal = lf.potential_lf_routes()
        del proposal["construction"]["question_roles"]["search"]["no"]
        with self.assertRaises(ValidationError):
            Draft7Validator(output_schema("potential_lf")).validate(proposal)
        # potential_lf needs both questions; nlfreason may have a null one.
        proposal = lf.potential_lf_routes()
        proposal["construction"]["question_roles"]["availability"] = None
        with self.assertRaises(ValidationError):
            Draft7Validator(output_schema("potential_lf")).validate(proposal)

    def test_a_role_on_an_unbound_question_is_no_refusal(self):
        # The flag is on the card; the acceptance does not refuse it.
        proposal = lf.potential_lf_routes()
        proposal["construction"]["question_roles"]["search"]["question_id"] = "P9"
        result = catalog.validate_proposal(proposal,
                                           output_schema=output_schema("potential_lf"))
        self.assertTrue(result["references_valid"])


class ThePotentialLfRuleTests(unittest.TestCase):
    """Code computes the exclusive-or of search and availability again
    within lstatus 3 and counts the people whose code differs."""

    def test_the_owner_rule_routes_get_no_flag(self):
        for rows, people in ((lf.potential_lf_rows, 8), (lf.potential_lf_chain_rows, 12)):
            with self.subTest(rows=rows.__name__):
                finding, values, _found = rule_finding(
                    "potential_lf", lf.potential_lf_routes(), rows())
                self.assertEqual(rows()[2], values)
                self.assertEqual("pass", finding["status"])
                self.assertEqual(0, finding["metrics"]["affected_rows"])
                self.assertEqual([], finding["metrics"]["differences"])
                # The people with lstatus 3, by hand: rows 0-6 and 10 of
                # potential_lf_rows; 11 answers and 1 answered anyway.
                self.assertEqual(people, finding["metrics"]["people"])

    def test_searched_and_available_to_1_gets_the_flag_with_its_count(self):
        # potential_lf_rows: row 3 searched and was available, so 1 person.
        # potential_lf_chain_rows: 2 people searched and were available.
        for rows, count in ((lf.potential_lf_rows, 1), (lf.potential_lf_chain_rows, 2)):
            with self.subTest(rows=rows.__name__):
                finding, values, found = rule_finding(
                    "potential_lf", lf.potential_lf_routes(both_yes=True), rows())
                self.assertEqual("review", finding["status"])
                self.assertEqual(count, finding["metrics"]["affected_rows"])
                self.assertEqual([{"proposed": 1, "rule": 0, "rows": count}],
                                 finding["metrics"]["differences"])
                # A flag, never a fail: the checker status is review.
                self.assertNotIn("fail", {item["status"] for item in found.values()})
                self.assertEqual(count, sum(a != b for a, b in zip(values, rows()[2])))

    def test_a_code_from_a_blank_part_differs_from_the_rule(self):
        finding, values, _found = rule_finding(
            "potential_lf", lf.potential_lf_routes(blank_reads=True), lf.potential_lf_rows())
        self.assertEqual(1, values[4])
        self.assertEqual([{"proposed": 1, "rule": None, "rows": 1}],
                         finding["metrics"]["differences"])

    def test_an_outside_executor_value_is_counted_inside_lstatus_3_only(self):
        rows = lf.potential_lf_rows()
        values = list(execute(lf.potential_lf_routes(), rows).result.after["potential_lf"])
        values[2] = 1   # "neither", lstatus 3: the rule gives 0
        values[7] = 1   # employed: the universe check counts it, not this one
        finding, _values, found = rule_finding("potential_lf", lf.potential_lf_routes(),
                                               rows, values)
        self.assertEqual([{"proposed": 1, "rule": 0, "rows": 1}],
                         finding["metrics"]["differences"])
        # CHANGED (2026-10-09, the lstatus group): the universe checks are
        # review lines with their counts, never a fail. Owner, 2026-10-09:
        # "not add a layer here that would block. Just flag that". The
        # assertion was "fail"; the count still finds the value outside.
        self.assertEqual(("review", 1), (found["labor_status_universe"]["status"],
                                         found["labor_status_universe"]["metrics"]
                                         ["affected_rows"]))

    def test_the_codes_of_the_roles_decide(self):
        # A search role with yes and no swapped turns each known rule value:
        # the 4 people of rows 0-3 differ, by hand.
        proposal = lf.potential_lf_routes()
        proposal["construction"]["question_roles"]["search"].update(yes=[2], no=[1])
        finding, _values, _found = rule_finding("potential_lf", proposal,
                                                lf.potential_lf_rows())
        self.assertEqual(4, finding["metrics"]["affected_rows"])
        self.assertEqual([{"proposed": 0, "rule": 1, "rows": 2},
                          {"proposed": 1, "rule": 0, "rows": 2}],
                         finding["metrics"]["differences"])
        # A mapped code in neither list is no answer: with "no" = [3], the
        # answer No (2) to P2 gives a blank rule. Rows 0 (code 1) and 2 (code
        # 0) have P2 = 2, by hand.
        proposal = lf.potential_lf_routes()
        proposal["construction"]["question_roles"]["availability"]["no"] = [3]
        finding, _values, _found = rule_finding("potential_lf", proposal,
                                                lf.potential_lf_rows())
        self.assertEqual([{"proposed": 0, "rule": None, "rows": 1},
                          {"proposed": 1, "rule": None, "rows": 1}],
                         finding["metrics"]["differences"])

    def test_the_check_never_changes_a_value(self):
        rows = lf.potential_lf_rows()
        for build in (lf.potential_lf_routes, lambda: lf.potential_lf_routes(both_yes=True)):
            proposal = build()
            plain = copy.deepcopy(proposal)
            del plain["construction"]["question_roles"]
            self.assertEqual(execute(plain, rows).result.after["potential_lf"],
                             execute(proposal, rows).result.after["potential_lf"])


class TheNlfreasonOrderTests(unittest.TestCase):
    """Code counts the people whose nlfreason comes from the reason for no
    job search although the rule does not allow it."""

    def test_the_owner_order_gets_no_flag(self):
        rows = lf.nlfreason_status_rows()
        finding, values, _found = rule_finding(
            "nlfreason", lf.nlfreason_routes(status=True, available_only=True), rows)
        self.assertEqual(rows[2], values)
        self.assertEqual("pass", finding["status"])
        self.assertEqual(0, finding["metrics"]["affected_rows"])
        self.assertEqual(NONE_WRONG, finding["metrics"]["wrong_question"])
        self.assertEqual([], finding["metrics"]["unchecked"])

    def test_a_search_reason_placed_first_gets_the_flag_with_its_count(self):
        # nlfreason_rows: only row 1 has both reasons, so 1 person.
        finding, values, _found = rule_finding(
            "nlfreason", lf.nlfreason_routes(search_first=True), lf.nlfreason_rows())
        self.assertEqual(1, values[1])
        self.assertEqual("review", finding["status"])
        self.assertEqual(1, finding["metrics"]["affected_rows"])
        self.assertEqual(wrong(availability_reason=1), finding["metrics"]["wrong_question"])
        # The other direction on the same rows: the availability reason first.
        finding, _values, _found = rule_finding(
            "nlfreason", lf.nlfreason_routes(), lf.nlfreason_rows())
        self.assertEqual(0, finding["metrics"]["affected_rows"])

    def test_the_search_reason_goes_only_to_people_who_could_start(self):
        # Routes that test only "R1 is blank" give the search reason to rows
        # 4-7 of nlfreason_status_rows, by hand: could not start (4), no
        # availability answer (5), looked for work (6), no search answer (7).
        rows = lf.nlfreason_status_rows()
        finding, values, _found = rule_finding("nlfreason",
                                               lf.nlfreason_routes(status=True), rows)
        self.assertEqual([1, 3, 4, 4], values[4:8])
        self.assertEqual(4, finding["metrics"]["affected_rows"])
        self.assertEqual(wrong(not_available=1, no_availability_answer=1, looked=1,
                               no_search_answer=1),
                         finding["metrics"]["wrong_question"])
        # With the search reason first, row 1 (both reasons) counts too, and
        # each person counts once.
        finding, _values, _found = rule_finding(
            "nlfreason", lf.nlfreason_routes(status=True, search_first=True), rows)
        self.assertEqual(5, finding["metrics"]["affected_rows"])
        self.assertEqual(wrong(availability_reason=1, not_available=1,
                               no_availability_answer=1, looked=1, no_search_answer=1),
                         finding["metrics"]["wrong_question"])

    def test_a_route_on_the_column_of_the_search_reason_counts_too(self):
        proposal = lf.nlfreason_routes(search_first=True)
        for route in proposal["construction"]["routes"]:
            test = route["when"]
            if test.get("input") == {"question_id": "R2"}:
                test["input"] = {"source_id": "why_ns"}
        finding, values, _found = rule_finding("nlfreason", proposal, lf.nlfreason_rows())
        self.assertEqual(1, values[1])
        self.assertEqual(wrong(availability_reason=1), finding["metrics"]["wrong_question"])

    def test_a_value_outside_lstatus_3_is_for_the_universe_check(self):
        # Row 10 of nlfreason_status_rows is unemployed with both reasons. The
        # search-first routes give it the search reason, and the template line
        # clears it. An outside executor that keeps it fails the universe
        # check; this check still counts the 5 people with lstatus 3 only.
        rows = lf.nlfreason_status_rows()
        proposal = lf.nlfreason_routes(status=True, search_first=True)
        values = list(execute(proposal, rows).result.after["nlfreason"])
        self.assertIsNone(values[10])
        values[10] = 1
        finding, _values, found = rule_finding("nlfreason", proposal, rows, values)
        self.assertEqual(5, finding["metrics"]["affected_rows"])
        # CHANGED (2026-10-09, the lstatus group): the universe checks are
        # review lines with their counts, never a fail. Owner, 2026-10-09:
        # "not add a layer here that would block. Just flag that". The
        # assertion was "fail"; the count still finds the value outside.
        self.assertEqual(("review", 1), (found["labor_status_universe"]["status"],
                                         found["labor_status_universe"]["metrics"]
                                         ["affected_rows"]))

    def test_the_parts_that_code_cannot_check(self):
        # With R1 and R2 only, the order is checked, and the search and
        # availability parts are named as unchecked.
        finding, _values, _found = rule_finding("nlfreason", lf.nlfreason_routes(),
                                                lf.nlfreason_rows())
        self.assertEqual("review", finding["status"])
        self.assertEqual(["availability", "search"], finding["metrics"]["unchecked"])
        # With no search reason (null), no code can come from it: a pass.
        proposal = lf.nlfreason_routes()
        proposal["construction"]["question_roles"]["search_reason"] = None
        finding, _values, _found = rule_finding("nlfreason", proposal, lf.nlfreason_rows())
        self.assertEqual(("pass", 0, []), (finding["status"],
                                           finding["metrics"]["affected_rows"],
                                           finding["metrics"]["unchecked"]))


class TheMissingRolesTests(unittest.TestCase):
    """Missing roles give the flag that code cannot check the rule."""

    def test_no_roles_give_a_review_with_no_count(self):
        for variable, proposal, rows in (
                ("potential_lf", lf.potential_lf_routes(roles=False), lf.potential_lf_rows()),
                ("nlfreason", lf.nlfreason_routes(roles=False), lf.nlfreason_rows())):
            with self.subTest(variable=variable):
                finding, values, found = rule_finding(variable, proposal, rows)
                self.assertEqual(rows[2], values)
                self.assertEqual("review", finding["status"])
                self.assertEqual({"affected_rows": 0, "roles": "missing", "unbound": []},
                                 finding["metrics"])
                self.assertNotIn("fail", {item["status"] for item in found.values()})

    def test_a_role_on_an_unbound_question(self):
        proposal = lf.potential_lf_routes()
        proposal["construction"]["question_roles"]["search"]["question_id"] = "P9"
        finding, _values, _found = rule_finding("potential_lf", proposal,
                                                lf.potential_lf_rows())
        self.assertEqual({"affected_rows": 0, "roles": "unbound", "unbound": ["P9"]},
                         finding["metrics"])

    def test_a_role_out_of_form_reads_as_missing(self):
        # A hand-edited proposal: the search role of nlfreason is a bare id.
        # The schema refuses it, so the checker stops at the proposal check
        # and the rule check does not run.
        rows = lf.nlfreason_status_rows()
        values = execute(lf.nlfreason_routes(status=True), rows).result.after["nlfreason"]
        proposal = lf.nlfreason_routes(status=True)
        proposal["construction"]["question_roles"]["search"] = "P1"
        finding, _values, found = rule_finding("nlfreason", proposal, rows, values)
        self.assertIsNone(finding)
        self.assertEqual("fail", found["proposal"]["status"])

        # The guard of the check itself reads the role as missing.
        class Bound:
            variable = "nlfreason"

            def question_parts(self, _question):
                return ([{"status": "matched"}], {}, None)

        roles = copy.deepcopy(proposal["construction"]["question_roles"])
        self.assertEqual(("missing", []), specialized_checks._role_problem(Bound(), roles))
        roles["search"] = copy.deepcopy(lf.SEARCH_ROLE)
        self.assertEqual((None, []), specialized_checks._role_problem(Bound(), roles))

    def test_a_recode_has_no_rule_check(self):
        proposal = base("nlfreason")
        proposal["sources"] = [{"id": "why_na", "kind": "raw_answer", "missing_codes": []}]
        proposal["construction"] = {
            "strategy": "recode_or_standardize", "source_id": "why_na",
            "mapping": [{"source_codes": [code], "target": gld, "evidence_refs": ["e1"]}
                        for code, gld in lf.AVAILABILITY_TO_GLD.items()],
            "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
            "explanation": "The invented survey asks one reason question."}
        finding, _values, _found = rule_finding("nlfreason", proposal, lf.nlfreason_rows())
        self.assertIsNone(finding)


class TheCardTests(LaborCase):
    """The flags of the rule check on the route card, counts only."""

    def text(self, proposal, rows, name="a-1"):
        return "\n".join(self.card(self.labor_attempt(proposal, rows, name=name)))

    def test_a_correct_card_has_no_rule_flag(self):
        for proposal, rows in (
                (lf.potential_lf_routes(), lf.potential_lf_rows()),
                (lf.nlfreason_routes(status=True, available_only=True),
                 lf.nlfreason_status_rows())):
            with self.subTest(variable=proposal["variable"]):
                text = self.text(proposal, rows)
                self.assertNotIn("rule check", text)
                self.assertNotIn("code cannot check", text)
                self.assertIn("Ready for your decision", text)

    def test_the_potential_lf_flag_with_its_count(self):
        text = self.text(lf.potential_lf_routes(both_yes=True), lf.potential_lf_chain_rows())
        # CHANGED (2026-11-04, card spacing): the flag wraps at 72 columns,
        # so the test reads the words with one space between two words. It
        # read the card text, where the flag was on one line. Owner,
        # 2026-11-04: "Need more white space in that card. Its all packed
        # text."
        self.assertIn("flag rule check: 2 of 12 people with lstatus 3 have a code that "
                      "differs from the rule", " ".join(text.split()))
        self.assertIn("    potential_lf 1 where the rule gives 0: 2 people", text)
        # A flag, never a fail.
        self.assertIn("Ready for your decision", text)

    def test_the_nlfreason_flag_with_a_count_for_each_kind(self):
        text = self.text(lf.nlfreason_routes(status=True, search_first=True),
                         lf.nlfreason_status_rows())
        self.assertIn("flag rule check: 5 people get the reason for no job search "
                      "against the rule", text)
        for words in ("they gave a reason for no availability: 1 person",
                      "they could not start work: 1 person",
                      "they have no availability answer: 1 person",
                      "they looked for work: 1 person",
                      "they have no job-search answer: 1 person"):
            self.assertIn("    " + words, text)
        self.assertIn("Ready for your decision", text)

    def test_the_flags_that_code_cannot_check(self):
        text = self.text(lf.potential_lf_routes(roles=False), lf.potential_lf_rows())
        # CHANGED (2026-11-04, card spacing): the flag wraps at 72 columns,
        # so the test reads the words with one space between two words.
        self.assertIn("flag code cannot check the rule: the routes name no question "
                      "roles (question_roles)", " ".join(text.split()))
        self.assertIn("Ready for your decision", text)
        text = self.text(lf.nlfreason_routes(), lf.nlfreason_rows())
        # CHANGED (2026-11-04, card spacing): the flag wraps at 72 columns,
        # so the wrap point moved. The test reads the words with one space
        # between two words. It allowed a wrap only after "question_roles".
        self.assertIn("flag code cannot check who could start work and did not look "
                      "for work: question_roles names no availability question and no "
                      "search question", " ".join(text.split()))
        self.assertNotIn("rule check", text)
        proposal = lf.potential_lf_routes()
        proposal["construction"]["question_roles"]["search"]["question_id"] = "P9"
        text = self.text(proposal, lf.potential_lf_rows(), name="a-2")
        # CHANGED (2026-11-04, card spacing): the flag wraps at 72 columns,
        # so the test reads the words with one space between two words. It
        # allowed a wrap only before "binding".
        self.assertIn("flag code cannot check the rule: question_roles names P9, which "
                      "has no matched binding", " ".join(text.split()))

    def test_the_lines_read_the_saved_finding_only(self):
        # No finding (a result saved before the check, or a recode): no line.
        self.assertEqual([], review.rule_check_lines(self.screen()[0],
                                                     lf.potential_lf_routes(),
                                                     {"report": {"findings": []}}))


if __name__ == "__main__":
    unittest.main()
