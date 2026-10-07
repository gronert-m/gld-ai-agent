"""The data-minimum step reads the state of the proposal (2026-10-07).

Added (2026-10-07, the later list, results group, item c). The data-minimum
step of the run started only when a limitation issue of the unresolved
proposal started with "the questionnaire states no minimum age" or "no
document states a minimum age". An agent that wrote other words got no value
from the data, and its card said "the agent found no construction that runs
today". The owner chose "Use the data minimum" on 2026-10-05. The step now
reads the state of the proposal: a minlaborage or ed_mod_age proposal that
is unresolved and holds no value. A documented age still wins.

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

import proposal_review as review  # noqa: E402
import run_fixtures  # noqa: E402
import section_run  # noqa: E402
from test_minimum_ages import (  # noqa: E402
    FromTheDataCase, fixed_age, no_stated_age, unresolved_minimum)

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
        self.assertIn("basis: the proposal gives no minimum age, so code took the "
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


if __name__ == "__main__":
    unittest.main()
