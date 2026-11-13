"""The list of all cards above the question of a review, at the end of a run.

Every variable and decision here is invented.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import plan_page  # noqa: E402
import section_run  # noqa: E402


def review(variable, outcome, opened, *, earlier=False, has_card=True):
    """One invented card of the end of a run. ``opened`` hears each reopen."""
    def again():
        opened.append(variable)
        return "done"

    return section_run.CardReview(
        variable=variable, outcome=lambda: outcome, reason=lambda: "",
        has_card=lambda: has_card, again=again, reads=lambda names: False,
        recheck=lambda: "done", identity=lambda: outcome, earlier=earlier)


class TheListOfAllCardsTests(unittest.TestCase):
    def ask(self, *answers):
        self.opened, self.lines = [], []
        cards = [review("weight", "approved", self.opened),
                 review("marital", "missing", self.opened),
                 review("urban", "skipped", self.opened),
                 review("educat7", "approved", self.opened, earlier=True),
                 review("wave", "open", self.opened),
                 review("hsize", "approved", self.opened, has_card=False)]
        state = SimpleNamespace(reviews={card.variable: card for card in cards})
        replies = iter(answers)
        screen = plan_page.Screen(say=self.lines.append, plain=True,
                                  ask=lambda _prompt: next(replies, None))
        result = section_run.review_question(screen, state)
        return result, "\n".join(self.lines)

    def test_the_list_shows_every_card_with_its_decision(self):
        result, text = self.ask("")
        self.assertEqual("done", result)
        self.assertIn(section_run.REVIEW_LIST.format(count=5), text)
        rows = [" ".join(line.split()) for line in self.lines]
        self.assertIn("1 weight approved", rows)
        self.assertIn("2 marital set to missing", rows)
        self.assertIn("3 urban skipped", rows)
        self.assertIn("4 educat7 approved, " + section_run.REVIEW_EARLIER, rows)
        self.assertIn("5 wave no decision", rows)
        # A variable with no card in this run is not on the list.
        self.assertNotIn("hsize", text)
        self.assertEqual([], self.opened)

    def test_a_number_opens_the_card_as_its_name_does(self):
        self.ask("2", "")
        self.assertEqual(["marital"], self.opened)
        self.ask("URBAN", "")
        self.assertEqual(["urban"], self.opened)

    def test_the_list_shows_again_after_a_card(self):
        _result, text = self.ask("1", "")
        self.assertEqual(2, text.count(section_run.REVIEW_LIST.format(count=5)))

    def test_a_number_outside_the_list_opens_no_card(self):
        _result, text = self.ask("9", "0", "")
        self.assertEqual([], self.opened)
        self.assertEqual(2, text.count(section_run.REVIEW_NAMES))


if __name__ == "__main__":
    unittest.main()
