"""The data minimum reads the state of the proposal and flags an attainment
column (2026-10-07).

Added (2026-10-07, the later list, results group, item c). The data-minimum
step of the run started only when a limitation issue of the unresolved
proposal started with "the questionnaire states no minimum age" or "no
document states a minimum age". An agent that wrote other words got no value
from the data, and its card said "the agent found no construction that runs
today". The owner chose "Use the data minimum" on 2026-10-05. The step now
reads the state of the proposal: a minlaborage or ed_mod_age proposal that
is unresolved and holds no value. A documented age still wins.

Added (2026-10-07, the later list, results group, item b). The rule "never
the educational attainment question" of ed_mod_age was only in the prompt
and the contract. Code now flags the data-minimum column when a proposal of
educat7 or educat_orig lists it and the school proposal does not. It is a
flag, not a refusal: the value does not change. Owner, 2026-10-02: "It
should just show me the numbers rather than deny the coding proposal".

Each rule is tested in both directions. Every column, code, label and value
is invented. No model call and no network call happen.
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

import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import run_fixtures  # noqa: E402
import section_run  # noqa: E402
from test_minimum_ages import (  # noqa: E402
    FromTheDataCase, fixed_age, no_stated_age, rows, unresolved_minimum,
    with_missing_code)

OTHER_WORDS = "The labour module prints no age filter"


def other_words(proposal):
    """The same unresolved proposal with a limitation in other words."""
    proposal = copy.deepcopy(proposal)
    proposal["limitations"] = [{"affected_refs": [], "issue": OTHER_WORDS,
                                "needed_evidence": "A printed age filter."}]
    return proposal


class TheStateTests(unittest.TestCase):

    def test_an_unresolved_proposal_with_no_value_gives_no_age(self):
        for variable in ("minlaborage", "ed_mod_age"):
            with self.subTest(variable=variable):
                self.assertTrue(review.minimum_age_unstated(no_stated_age(variable)))
                self.assertTrue(review.minimum_age_unstated(
                    other_words(no_stated_age(variable))))

    def test_a_documented_age_or_another_variable_is_not_read(self):
        # The other direction: a documented age is the value.
        self.assertFalse(review.minimum_age_unstated(fixed_age("ed_mod_age", 6)))
        unresolved_with_value = fixed_age("ed_mod_age", 6)
        unresolved_with_value["status"] = "unresolved"
        self.assertFalse(review.minimum_age_unstated(unresolved_with_value))
        other = no_stated_age("ed_mod_age")
        other["variable"] = "school"
        self.assertFalse(review.minimum_age_unstated(other))

    def test_the_card_gives_a_reason_for_other_words(self):
        proposal = other_words(no_stated_age("minlaborage"))
        self.assertIsNone(review.minimum_age_reason(proposal))
        self.assertEqual((review.NO_STATED_AGE, False),
                         review.unresolved_logic(proposal, {}))
        # The matching words keep their own line.
        self.assertEqual((review.NO_MINIMUM_AGE, False),
                         review.unresolved_logic(no_stated_age("minlaborage"), {}))


class OtherWordsRunTests(FromTheDataCase):
    """minlaborage in the LS run, as in FromTheDataRunTests: the invented ages
    are 12, 15, 30 and 48, and q_work has the declared missing code 1, so the
    people with an answer are aged 15 and 48."""

    EXTRA = {"age": [12, 15, 30, 48]}
    TITLE = "Labour (LS) 1/3 - minlaborage"

    def script(self, proposal):
        script = run_fixtures.RunScript()
        script.proposals["minlaborage"] = lambda _opening: copy.deepcopy(proposal)
        return script

    def test_other_words_give_the_data_minimum(self):
        run_fixtures.approve_age(self)
        proposal = other_words(unresolved_minimum("minlaborage", ["q_work"],
                                                  missing={"q_work": [1]}))
        code, text, held = self.run_section("LS", self.script(proposal), "a", "a", "k")
        self.assertEqual((0, []), (code, held), text)
        card = self.card(text, self.TITLE, "minlaborage")
        flat = " ".join(card.split())
        self.assertIn("youngest age with an answer to q_work: 15", card)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("basis the proposal gives no minimum age, so code took the "
                      "youngest approved age with an answer to q_work", flat)
        self.assertEqual(1, len(self.code_attempts("minlaborage")))
        attempt = self.current("minlaborage")
        self.assertEqual("approved", review.outcome(attempt))
        proposal = json.loads((attempt / "proposal.json").read_text())
        self.assertEqual("data_minimum", proposal["construction"]["operation"])
        # The words of the agent stay in the proposal of code.
        self.assertEqual(OTHER_WORDS, proposal["limitations"][0]["issue"])

    def test_a_documented_age_still_wins(self):
        # The other direction: a proposed value is not read, whatever its
        # limitations say.
        run_fixtures.approve_age(self)
        proposal = run_fixtures.fixed_value("minlaborage", 20)
        proposal["sources"] = [{"id": "q_work", "kind": "raw_answer",
                                "missing_codes": [1]}]
        proposal["limitations"] = [{"affected_refs": [], "issue": OTHER_WORDS,
                                    "needed_evidence": "None."}]
        code, text, held = self.run_section("LS", self.script(proposal), "a", "a", "k")
        self.assertEqual((0, []), (code, held), text)
        self.assertEqual([], self.code_attempts("minlaborage"))
        self.assertIn("every row in scope gets 20",
                      self.card(text, self.TITLE, "minlaborage"))

    def test_no_approved_age_gives_the_reason_of_the_state(self):
        proposal = other_words(unresolved_minimum("minlaborage", ["q_work"],
                                                  missing={"q_work": [1]}))
        code, text, _held = self.run_section("LS", self.script(proposal))
        self.assertEqual(section_run.REVIEW_PENDING, code, text)
        card = self.card(text, self.TITLE, "minlaborage")
        self.assertIn("LOGIC      " + review.NO_STATED_AGE, card)
        self.assertIn("data minimum: age is not approved, so code cannot take the "
                      "youngest age with an answer to q_work", " ".join(card.split()))
        self.assertEqual([], self.code_attempts("minlaborage"))



def listing(variable, columns):
    """An unresolved proposal of ``variable`` that lists ``columns``."""
    proposal = unresolved_minimum(variable, columns)
    proposal["limitations"] = [{"affected_refs": [], "issue": "Invented: not built.",
                                "needed_evidence": "None."}]
    return proposal


ATTAINMENT_FLAG = ("e3 is a column of educat7 (the educational attainment "
                   "question), not of school; the rule needs the school attendance "
                   "question")


class TheAttainmentSourceTests(unittest.TestCase):

    def test_a_column_of_an_attainment_proposal_only(self):
        proposal = no_stated_age("ed_mod_age", sources=("e3",))
        others = {"educat7": listing("educat7", ["e3"]),
                  "school": listing("school", ["s1"])}
        self.assertEqual("educat7", executor.attainment_source(proposal, others))
        others = {"educat_orig": listing("educat_orig", ["e3"])}
        self.assertEqual("educat_orig", executor.attainment_source(proposal, others))

    def test_code_cannot_tell_in_the_other_cases(self):
        # The other direction: school lists the column too, no attainment
        # proposal lists it, the variable is minlaborage, or no proposal is
        # known. Then code cannot tell, and nothing is flagged.
        proposal = no_stated_age("ed_mod_age", sources=("e3",))
        both = {"educat7": listing("educat7", ["e3", "s1"]),
                "school": listing("school", ["e3"])}
        self.assertIsNone(executor.attainment_source(proposal, both))
        attendance = no_stated_age("ed_mod_age", sources=("s1",))
        others = {"educat7": listing("educat7", ["e3"]),
                  "school": listing("school", ["s1"])}
        self.assertIsNone(executor.attainment_source(attendance, others))
        labor = no_stated_age("minlaborage", sources=("e3",))
        self.assertIsNone(executor.attainment_source(labor, others))
        self.assertIsNone(executor.attainment_source(proposal, None))
        self.assertIsNone(executor.attainment_source(proposal, {}))

    def test_the_record_names_the_attainment_variable(self):
        proposal = no_stated_age("ed_mod_age", sources=("e3",))
        columns = rows()
        age = columns["age"]
        others = {"educat7": listing("educat7", ["e3"])}
        found = executor.data_minimum(proposal, columns, age, others=others)
        self.assertEqual(("counted", "e3", "educat7"),
                         (found["status"], found["column"], found["attainment"]))
        # The value does not change: the youngest age with an answer to e3
        # (2 in the invented rows).
        self.assertEqual(2, found["youngest"][0]["age"])
        self.assertEqual(found["youngest"], executor.data_minimum(
            proposal, columns, age)["youngest"])
        # Without the other proposals, the record has its old shape.
        self.assertNotIn("attainment", executor.data_minimum(proposal, columns, age))
        attendance = with_missing_code(no_stated_age("ed_mod_age"))
        self.assertNotIn("attainment", executor.data_minimum(attendance, columns, age,
                                                             others=others))

    def test_the_review_checks_the_field(self):
        held = {"status": "no_age", "column": "e3", "question": None,
                "attainment": "educat7"}
        review._check_data_minimum({"data_minimum": held}, "ed_mod_age")
        for variable, bad in (("minlaborage", held),
                              ("ed_mod_age", {**held, "attainment": "school"}),
                              ("ed_mod_age", {**held, "column": None,
                                              "status": "no_column"})):
            with self.subTest(variable=variable, bad=bad):
                with self.assertRaises(review.ProposalReviewError):
                    review._check_data_minimum({"data_minimum": bad}, variable)
        self.assertEqual(executor.ATTAINMENT_VARIABLES, review.ATTAINMENT_VARIABLES)


class AttainmentRunTests(FromTheDataCase):
    """ed_mod_age in the EDU run, as in EducationRunTests: the invented ages
    are 4, 6, 9 and 40. s1 (attending school now) has the declared missing
    code 9 at age 4. e3 (the highest level attained) has an answer at every
    age. The proposal of educat7 lists e3, and the proposal of school lists
    s1."""

    EXTRA = {"age": [4, 6, 9, 40], "s1": [9, 1, 2, 1], "e3": [1, 1, 2, 3]}
    LABELS = {"s1": "Attending school now", "e3": "Highest level attained"}
    VALUE_LABELS = {"s1": {1: "Yes", 2: "No", 9: "Don't know"}}
    TITLE = "Education (EDU) 1/"

    def run_education(self, proposal, *, school=("s1",)):
        run_fixtures.approve_age(self)
        script = run_fixtures.RunScript()
        script.find_columns = {"age": ["age"], "ed_mod_age": ["s1", "e3"],
                               "educat7": ["e3"], "school": list(school)}
        script.proposals["ed_mod_age"] = lambda _opening: copy.deepcopy(proposal)
        script.proposals["educat7"] = lambda _opening: listing("educat7", ["e3"])
        script.proposals["school"] = lambda _opening: listing("school", list(school))
        code, text, _held = self.run_section("EDU", script, "a", *["k"] * 8)
        self.assertEqual(0, code, text)
        return text

    def test_an_attainment_column_gets_a_flag(self):
        text = self.run_education(unresolved_minimum("ed_mod_age", ["e3", "s1"],
                                                     missing={"s1": [9]}))
        card = " ".join(self.card(text, self.TITLE, "ed_mod_age").split())
        self.assertIn("youngest age with an answer to e3: 4", card)
        self.assertIn(ATTAINMENT_FLAG, card)
        result = json.loads((self.current("ed_mod_age") / review.RESULT_RECORD)
                            .read_text())
        self.assertEqual("educat7",
                         result["diagnostics"]["data_minimum"]["attainment"])

    def test_the_attendance_column_gets_no_flag(self):
        # The other direction: the column of school gives no flag.
        text = self.run_education(unresolved_minimum("ed_mod_age", ["s1", "e3"],
                                                     missing={"s1": [9]}))
        card = " ".join(self.card(text, self.TITLE, "ed_mod_age").split())
        self.assertIn("youngest age with an answer to s1: 6", card)
        self.assertNotIn("educational attainment question), not of school", card)

    def test_a_column_that_school_lists_too_gets_no_flag(self):
        text = self.run_education(unresolved_minimum("ed_mod_age", ["e3"]),
                                  school=("e3",))
        card = " ".join(self.card(text, self.TITLE, "ed_mod_age").split())
        self.assertIn("youngest age with an answer to e3: 4", card)
        self.assertNotIn("educational attainment question), not of school", card)


if __name__ == "__main__":
    unittest.main()
