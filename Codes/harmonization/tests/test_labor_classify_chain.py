"""Classify first and the chain from the data for the three labor variables.

Added (2026-10-04) when build D2a moved onto the routes commit acc6d2e.
nlfreason, potential_lf and underemployment are route variables, so the two
rules of the routes build apply to them as to every route variable.

Addition C, classify first. Owner, 2026-10-04: "The routes -- it should
first classify if this is a multi-varianle of multi-qeuestion resopnse
rather than making all responses assumed to be multi-variable because the
currentset up might work". The fill may use routes only for a variable that
the find marks "several questions". A "one question" variable gets a copy,
a recode or a fixed value.

Addition D, a chain from the data. Owner, 2026-10-04: "if no
questionnaire, then it should imply the route based on the missing, or near
missing responses (bec some people might be responding by mistake that can
be judged by reason) in the variables...".

The rules of the three stay the owner's rules of D2a. Owner, 2026-10-04:
"Potential_lf shoud just be seeking but not available or those not seeking
but available. Underemployment should basically be a question among the
employed, who still want to work more work." Every rule is tested in both
directions. Every survey, question, column, code, count and label is
invented, and each expected code and count is written by hand in
labor_fixtures.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import d2a_run_fixtures as d2a  # noqa: E402
import labor_fixtures as lf  # noqa: E402
import route_chain  # noqa: E402
from test_labor_rules import LaborCase, execute  # noqa: E402

SEVERAL = route_chain.SEVERAL
ONE = route_chain.ONE
# The decision order found no questionnaire and no skip rule in a codebook.
NO_RULE = {"source": "data", "codebook": None, "searches": 0,
           "reason": "the survey has no questionnaire and no codebook"}
QUESTIONNAIRE = {"source": "questionnaire", "codebook": None, "searches": 0,
                 "reason": "Doc/Questionnaires holds a questionnaire"}
ROUTES = {"potential_lf": lf.potential_lf_routes,
          "underemployment": lf.underemployment_routes,
          "nlfreason": lf.nlfreason_routes}


def refusal(variable: str) -> tuple[str, str]:
    return ("The find marked " + variable + " as one question, so routes are "
            "refused. Use a copy, a recode or a fixed value.",
            "/construction/strategy")


class ClassifyFirstTests(unittest.TestCase):
    """The fill check of the routes build (route_chain.route_problems) on
    the routes of the three labor variables."""

    def test_several_questions_lets_the_three_use_routes(self):
        for variable, build in ROUTES.items():
            for chain in (None, QUESTIONNAIRE):
                with self.subTest(variable=variable, chain=chain):
                    self.assertEqual([], route_chain.route_problems(
                        build(), kind=SEVERAL, chain=chain, columns=None))

    def test_one_question_refuses_the_routes_of_the_three(self):
        for variable, build in ROUTES.items():
            with self.subTest(variable=variable):
                self.assertEqual([refusal(variable)], route_chain.route_problems(
                    build(), kind=ONE, chain=None, columns=None))
                # With no classification, the variable is "one question".
                self.assertEqual([refusal(variable)], route_chain.route_problems(
                    build(), kind=None, chain=None, columns=None))
                # In the [s] conversation the person's message is the basis.
                self.assertEqual([], route_chain.route_problems(
                    build(), kind=ONE, chain=None, columns=None, person_basis=True))

    def test_one_question_allows_a_recode(self):
        self.assertEqual([], route_chain.route_problems(
            d2a.underemployment_recode(), kind=ONE, chain=None, columns=None))
        self.assertEqual([], route_chain.route_problems(
            d2a.underemployment_recode(), kind=SEVERAL, chain=None, columns=None))

    def test_the_recode_gives_the_hand_codes(self):
        # underemployment from U1 alone: the same codes as the routes of U1.
        rows = lf.underemployment_rows()
        values = execute(d2a.underemployment_recode(), rows) \
            .result.after["underemployment"]
        self.assertEqual(rows[2], values)


class DataChainTests(LaborCase):
    """potential_lf with a chain from the data, on a survey with no
    questionnaire."""

    def test_code_counts_the_step(self):
        proposal = lf.potential_lf_data_chain()
        columns = lf.potential_lf_chain_rows()[0]
        records = route_chain.step_counts(proposal, columns)
        # The four routes read P2 after P1, so each has the one step.
        self.assertEqual([1, 2, 3, 4], [item["route"] for item in records])
        for record in records:
            self.assertEqual(
                ("P2", "P1", [1, 2], "skip", 71, 60, 1),
                (record["question"], record["given"], record["asked_if"],
                 record["status"], record["rows"], record["outside_rows"],
                 record["answered_anyway"]))
            self.assertEqual(
                [{"answer": 1, "rows": 5, "answered": 5, "percent": 100.0},
                 {"answer": 2, "rows": 6, "answered": 5, "percent": 83.3},
                 {"answer": None, "rows": 60, "answered": 1, "percent": 1.7}],
                record["answers"])

    def test_the_fill_check_takes_the_data_chain_with_no_questionnaire(self):
        columns = lf.potential_lf_chain_rows()[0]
        self.assertEqual([], route_chain.route_problems(
            lf.potential_lf_data_chain(), kind=SEVERAL, chain=NO_RULE,
            columns=columns))
        # The other direction: a printed chain is refused when no document
        # prints a skip rule.
        found = route_chain.route_problems(
            lf.potential_lf_routes(), kind=SEVERAL, chain=NO_RULE, columns=columns)
        self.assertEqual([f"/construction/routes/{index}/chain_source"
                          for index in range(4)], [pointer for _text, pointer in found])
        # nlfreason: the search-reason routes need their data step too.
        self.assertEqual([], route_chain.route_problems(
            lf.nlfreason_data_chain(), kind=SEVERAL, chain=NO_RULE, columns=None))
        found = route_chain.route_problems(
            lf.nlfreason_routes(), kind=SEVERAL, chain=NO_RULE, columns=None)
        self.assertEqual([f"/construction/routes/{index}/chain_source"
                          for index in range(5, 10)],
                         [pointer for _text, pointer in found])
        # "one question" is checked first, also with a chain from the data.
        self.assertEqual([refusal("potential_lf")], route_chain.route_problems(
            lf.potential_lf_data_chain(), kind=ONE, chain=NO_RULE, columns=columns))

    def test_a_step_above_two_percent_is_refused_unless_no_skip(self):
        columns = lf.potential_lf_chain_rows(outside_answered=2)[0]
        found = route_chain.route_problems(
            lf.potential_lf_data_chain(), kind=SEVERAL, chain=NO_RULE, columns=columns)
        self.assertEqual(4, len(found))
        self.assertEqual(
            ("Data step 1 of route 1 is refused: 2 of 60 people outside its "
             "condition answered P2 (3.3%), above 2%. Mark the step no_skip with "
             "a reason, or change asked_if.", "/construction/routes/0/data_steps/0"),
            found[0])
        self.assertEqual([], route_chain.route_problems(
            lf.potential_lf_data_chain(no_skip=True), kind=SEVERAL, chain=NO_RULE,
            columns=columns))

    def test_the_data_chain_gives_the_hand_codes(self):
        rows = lf.potential_lf_chain_rows()
        values = execute(lf.potential_lf_data_chain(), rows) \
            .result.after["potential_lf"]
        self.assertEqual(rows[2], values)
        self.assertEqual([1, 1, 1, 1, 1, 0, 0, 0, 0, 0, None], values[:11])
        self.assertEqual([None] * 60, values[11:])

    def test_the_card_shows_the_chain_and_the_rule_line(self):
        root = self.labor_attempt(lf.potential_lf_data_chain(),
                                  lf.potential_lf_chain_rows())
        lines = self.card(root)
        text = "\n".join(lines)
        words = " ".join(text.split())
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. The result (or the GLD value) comes first on the
        # line of the route number, the condition is a bullet under it, and
        # "then" takes the place of the arrow. The tables with the columns
        # "conclusion" and "GLD map" are gone. The words do not change.
        self.assertRegex(text, r"LOGIC      chain inferred from the data "
                               r"\(no questionnaire\)\n")
        self.assertIn("P2 is asked if look in (1, 2) (from the data; routes 1, 2, 3, 4)",
                      text)
        self.assertIn("look = 1: 5 of 5 answered (100.0%); look = 2: 5 of 6 answered "
                      "(83.3%); blank: 1 of 60 answered (1.7%)", words)
        self.assertIn("answered anyway: 1 of the 60 people outside the condition (1.7%)",
                      text)
        self.assertIn("Check the chain before you approve: 1 step comes from the "
                      "data, not from a printed filter.", words)
        # The owner's rule line and the template lines follow the chain.
        flag = next(index for index, line in enumerate(lines)
                    if "Check the chain before you approve" in line)
        rule = next(index for index, line in enumerate(lines)
                    if "rule: 1 = searched but not available" in line)
        template = next(index for index, line in enumerate(lines)
                        if "template line: potential_lf is blank where lstatus" in line)
        self.assertLess(flag, rule)
        self.assertLess(rule, template)
        self.assertIn("Ready for your decision", text)

    def test_a_questionnaire_survey_shows_no_data_chain(self):
        root = self.labor_attempt(lf.potential_lf_routes(), lf.potential_lf_chain_rows())
        text = "\n".join(self.card(root))
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. The result (or the GLD value) comes first on the
        # line of the route number, the condition is a bullet under it, and
        # "then" takes the place of the arrow. The tables with the columns
        # "conclusion" and "GLD map" are gone. The words do not change.
        self.assertRegex(text, r"LOGIC      questionnaire\n")
        self.assertNotIn("Check the chain", text)
        self.assertNotIn("from the data", text)

    def test_the_stata_block_does_not_change_with_the_chain_source(self):
        # The chain source and the data steps are evidence for the card. The
        # routes that run, and so the Stata block, are the same.
        rows = lf.potential_lf_chain_rows()
        data_root = self.labor_attempt(lf.potential_lf_data_chain(), rows, name="a-data")
        plain_root = self.labor_attempt(lf.potential_lf_routes(), rows, name="a-plain")
        block = (data_root / "rendered-block.do").read_text()
        self.assertEqual((plain_root / "rendered-block.do").read_text(), block)
        self.assertIn("look == 1 & avail == 2", block)


if __name__ == "__main__":
    unittest.main()
