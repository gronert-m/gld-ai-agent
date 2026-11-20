"""The key [r] on the cards of the run: the list of the cards and the way back.

Added (2026-11-20, the review key). Owner, 2026-11-15: "i want an option in
each variable card to type [r] to show me to main screen where i can see the
previous variables harmonized, the current variable card, then i can jump
back to the previous one from there, then all the approved are still saved,
and i can make changes to the approved". The owner approved the mockup of the
key on 2026-11-16.

The tests use the GEO section run of test_section_run.py: the card of
subnatid1, then the card of urban. The survey, the columns, the codes and the
decisions are INVENTED. A scripted runner answers the find and the fill, so
no model call and no network call happen. Each rule is tested in both
directions.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_built  # noqa: E402
import proposal_review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import test_automatic_run as automatic_tests  # noqa: E402
import test_constants_card as constants_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402

KEY = "[r] review the cards"
SUBNATID1 = run_tests.TITLES["subnatid1"]
URBAN = run_tests.TITLES["urban"]
HEAD = section_run.REVIEW_LIST.format(count=2)
BACK = section_run.LIST_PROMPT.format(variable="urban")
DECISIONS = (proposal_review.APPROVAL_RECORD, proposal_review.SKIP_RECORD,
             proposal_review.MISSING_RECORD)


def rows(lines):
    """Each line of the screen with its runs of spaces made one space."""
    return [" ".join(line.split()) for text in lines for line in text.splitlines()]


class ReviewKeyCase(unittest.TestCase):
    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.work = self.case.work

    def run_geo(self, *answers, script=None):
        self.script = script or run_tests.Script()
        code, lines = self.case.front_door(self.script, *answers)
        return code, lines, "\n".join(lines)

    def attempts(self, variable):
        return sorted((self.work / "variables" / variable / "attempts").iterdir())

    def current(self, variable):
        attempt = self.case.current(variable)
        return attempt, proposal_review.outcome(attempt)

    def decision_files(self, variable):
        return [path for attempt in self.attempts(variable) for name in DECISIONS
                for path in [attempt / name] if path.is_file()]

    def requests(self):
        return sum(record["requests"] for record in self.script.sessions)


class TheListTests(ReviewKeyCase):
    def test_each_card_of_the_pass_shows_the_key(self):
        code, _lines, text = self.run_geo("yes", "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(2, text.count(KEY), text)
        # The key is the last key, so the first line of the keys stays.
        self.assertIn("[a] approve   [s] spawn agent (billable)   [k] skip   "
                      "[m] set to missing\n[c] show the harmonization code   " + KEY, text)

    def test_r_and_enter_show_the_same_card_and_save_nothing(self):
        code, lines, text = self.run_geo("yes", "a", "r", "")
        # The end of input on the card of urban after the list pauses the run.
        self.assertEqual(section_run.REVIEW_PENDING, code, text)
        self.assertEqual(2, lines.count(URBAN), text)
        self.assertEqual(1, lines.count(HEAD))
        self.assertIn("1 subnatid1 approved", rows(lines))
        self.assertIn("2 urban this card, no decision", rows(lines))
        self.assertIn(BACK, lines)
        self.assertEqual(1, len(self.attempts("urban")))
        self.assertEqual([], self.decision_files("urban"))
        self.assertEqual("open", self.current("urban")[1])
        self.assertEqual(1, len(self.attempts("subnatid1")))

    def test_r_and_enter_then_a_approves_the_card(self):
        code, lines, text = self.run_geo("yes", "a", "r", "", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(2, lines.count(URBAN))
        self.assertEqual("approved", self.current("urban")[1])
        self.assertEqual(1, len(self.attempts("urban")))
        self.assertEqual("approved", self.current("subnatid1")[1])

    def test_the_first_card_has_a_list_of_one_line(self):
        code, lines, text = self.run_geo("yes", "r", "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn(section_run.REVIEW_LIST.format(count=1), lines)
        self.assertIn("1 subnatid1 this card, no decision", rows(lines))
        self.assertNotIn("urban this card", text)
        self.assertEqual(2, lines.count(SUBNATID1))

    def test_an_unknown_answer_gives_the_names_and_opens_no_card(self):
        code, lines, text = self.run_geo("yes", "a", "r", "nope", "", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(1, sum(line.startswith(section_run.REVIEW_NAMES)
                                for line in lines))
        self.assertEqual(2, lines.count(HEAD))
        self.assertEqual(1, lines.count(SUBNATID1))
        self.assertEqual(1, len(self.attempts("subnatid1")))

    def test_the_number_of_the_card_on_the_screen_goes_back_to_it(self):
        code, lines, text = self.run_geo("yes", "a", "r", "2", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(1, lines.count(SUBNATID1))
        self.assertEqual(2, lines.count(URBAN))


class TheEarlierCardTests(ReviewKeyCase):
    def test_a_number_opens_an_earlier_approved_card_and_a_keeps_it(self):
        code, lines, text = self.run_geo("yes", "a", "r", "1", "a", "", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(2, lines.count(SUBNATID1))
        # The opened card shows the key too, and the list shows again after
        # the decision.
        self.assertEqual(4, text.count(KEY))
        self.assertEqual(2, lines.count(HEAD))
        self.assertEqual(2, text.count("subnatid1 approved"))
        attempt, outcome = self.current("subnatid1")
        self.assertEqual("approved", outcome)
        self.assertIn("reopened", attempt.name)
        self.assertEqual(2, len(self.attempts("subnatid1")))
        self.assertEqual("approved", self.current("urban")[1])
        self.assertEqual(1, len(self.attempts("urban")))

    def test_r_on_the_opened_card_keeps_the_decision_of_before(self):
        code, lines, text = self.run_geo("yes", "a", "r", "1", "r", "", "a")
        self.assertEqual(0, code, text)
        self.assertIn(section_run.LIST_KEPT.format(variable="subnatid1",
                                                   words="approved"), text)
        self.assertEqual(2, lines.count(HEAD))
        first, copy = self.attempts("subnatid1")
        attempt, outcome = self.current("subnatid1")
        self.assertEqual("approved", outcome)
        self.assertEqual(first, attempt)
        self.assertNotIn("reopened", attempt.name)
        # The copy of the opened card holds no decision.
        self.assertFalse(any((copy / name).is_file() for name in DECISIONS))
        self.assertEqual(1, text.count("subnatid1 approved"))
        self.assertEqual("approved", self.current("urban")[1])

    def test_m_on_the_opened_card_runs_the_card_that_reads_it_again(self):
        real = section_run.CardReview

        def review(*args, **options):
            # urban reads subnatid1 in this test only.
            if args and args[0] == "urban":
                args = list(args)
                args[5] = lambda names: "subnatid1" in names
            return real(*args, **options)

        with mock.patch.object(section_run, "CardReview", review):
            code, lines, text = self.run_geo("yes", "a", "r", "1", "m", "", "a")
        self.assertEqual(0, code, text)
        self.assertEqual("missing", self.current("subnatid1")[1])
        self.assertIn("2 urban this card, no decision", rows(lines))
        self.assertIn("1 subnatid1 set to missing", rows(lines))
        # The result of urban runs again before its card shows again.
        attempt, outcome = self.current("urban")
        self.assertEqual("approved", outcome)
        self.assertIn("reopened", attempt.name)
        first = self.attempts("urban")[0]
        self.assertNotIn("reopened", first.name)
        self.assertEqual("open", proposal_review.outcome(first))
        self.assertEqual(2, lines.count(URBAN))

    def test_m_on_the_opened_card_leaves_a_card_that_does_not_read_it(self):
        code, lines, text = self.run_geo("yes", "a", "r", "1", "m", "", "a")
        self.assertEqual(0, code, text)
        self.assertEqual("missing", self.current("subnatid1")[1])
        self.assertEqual(1, len(self.attempts("urban")))
        self.assertEqual("approved", self.current("urban")[1])

    def test_the_end_of_input_on_the_opened_card_keeps_every_decision(self):
        code, _lines, text = self.run_geo("yes", "a", "r", "1")
        self.assertEqual(section_run.REVIEW_PENDING, code, text)
        attempt, outcome = self.current("subnatid1")
        self.assertEqual("approved", outcome)
        self.assertNotIn("reopened", attempt.name)
        self.assertEqual("open", self.current("urban")[1])
        self.assertEqual([], self.decision_files("urban"))


class TheOtherCardsTests(ReviewKeyCase):
    def test_a_card_that_the_end_of_the_run_opens_has_the_keys_of_before(self):
        def section_end(screen, state):
            section_run.review_question(screen, state,
                                        prompt=section_run.REVIEW_SECTION)
            return "done"

        with mock.patch.object(section_run, "section_end", section_end):
            code, lines, text = self.run_geo("yes", "a", "a", "1", "a", "")
        self.assertEqual(0, code, text)
        start = next(index for index, line in enumerate(lines)
                     if section_run.REVIEW_HEAD in line)
        cards, end = "\n".join(lines[:start]), "\n".join(lines[start:])
        self.assertEqual(2, cards.count(KEY))
        self.assertIn(SUBNATID1, end)
        self.assertNotIn(KEY, end)
        self.assertIn("[a] approve   [s] spawn agent (billable)   [k] skip   "
                      "[m] set to missing\n[c] show the harmonization code\n", end)
        # At the end of the run, r is no key: the card asks again.
        self.assertEqual("approved", self.current("subnatid1")[1])

    def test_r_at_the_end_of_the_run_asks_again(self):
        def section_end(screen, state):
            section_run.review_question(screen, state,
                                        prompt=section_run.REVIEW_SECTION)
            return "done"

        with mock.patch.object(section_run, "section_end", section_end):
            code, lines, text = self.run_geo("yes", "a", "a", "1", "r", "a", "")
        self.assertEqual(0, code, text)
        start = next(index for index, line in enumerate(lines)
                     if section_run.REVIEW_HEAD in line)
        self.assertNotIn(section_run.LIST_PROMPT.format(variable="subnatid1"),
                         "\n".join(lines[start:]))
        self.assertEqual("approved", self.current("subnatid1")[1])

    def test_the_list_and_the_opened_card_send_no_request(self):
        code, _lines, text = self.run_geo("yes", "a", "r", "1", "r", "", "r", "1",
                                          "a", "", "a")
        self.assertEqual(0, code, text)
        # The find and the fill are the only requests, as in the run with no
        # [r] (test_section_run, "2 requests"). The list makes none.
        self.assertEqual(2, self.requests())
        self.assertEqual(["section_find_task", "section_fill_task"],
                         [record.get("kind") for record in self.script.sessions])
        self.assertIn("GEO: 2 approved, 0 skipped, 0 unresolved, 0 open, 2 requests",
                      text)


class TheAutomaticCardTests(automatic_tests.AutomaticRunCase):
    """The EDU run: ed_mod_age, educat7, then the automatic cards educat5
    and educat4, then three more cards. The educat7 result is the invented
    code attempt of test_automatic_run.py."""

    REST = ("k", "k", "k")

    def test_r_on_an_automatic_card_shows_the_list_and_enter_shows_it_again(self):
        self.educat7()
        code, lines = self.edu("k", "a", "a", "r", "", "a", *self.REST)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["ed_mod_age", "educat7", "educat5", "educat4", "educat4",
                          "educat_orig", "literacy", "school"], rf.shown_cards(lines))
        found = rows(lines)
        self.assertIn(section_run.REVIEW_LIST.format(count=4), lines)
        self.assertIn("2 educat7 approved", found)
        self.assertIn("3 educat5 approved", found)
        self.assertIn("4 educat4 this card, no decision", found)
        self.assertIn(section_run.LIST_PROMPT.format(variable="educat4"), lines)
        self.assertIn("educat4 approved", text)
        self.assertEqual(1, len(self.folders("educat4")))
        self.assertIn("EDU: 3 approved", text)

    def test_m_on_the_parent_shows_again_a_later_card_that_reads_it(self):
        self.educat7()
        code, lines = self.edu("k", "a", "a", "r", "2", "m", "k", "k", "", *self.REST)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # educat5 comes after educat7 and reads it, so its card shows again
        # with the keys of before. So does educat4, the card of the list.
        self.assertEqual(["ed_mod_age", "educat7", "educat5", "educat4", "educat7",
                          "educat5", "educat4", "educat_orig", "literacy", "school"],
                         rf.shown_cards(lines))
        again = text[text.index("educat7 set to missing"):]
        self.assertNotIn(KEY, again[:again.index("educat5 skipped")])
        self.assertEqual(2, len(self.folders("educat5")))
        self.assertIn("2 educat7 set to missing", rows(lines))
        self.assertIn("3 educat5 skipped", rows(lines))
        # The list makes no request: the run makes the one request of the
        # run with no [r] (the test above).
        self.assertIn("EDU: 0 approved, 1 set to missing, 2 skipped, 4 unresolved, "
                      "0 open, 1 request", text)

    def test_r_on_the_opened_automatic_card_keeps_its_decision(self):
        self.educat7()
        code, lines = self.edu("k", "a", "a", "r", "3", "r", "", "a", *self.REST)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn(section_run.LIST_KEPT.format(variable="educat5", words="approved"),
                      text)
        self.assertEqual(1, len(self.folders("educat5")))
        self.assertIn("EDU: 3 approved", text)


class TheGroupCardTests(constants_tests.ConstantsCase):
    def test_r_on_the_group_card_names_its_members_and_enter_shows_it_again(self):
        code, lines, _script = self.sur("r", "", "a", *constants_tests.AFTER)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(2, rf.shown_cards(lines).count(rf.CONSTANTS_CARD))
        found = rows(lines)
        self.assertIn(section_run.REVIEW_LIST.format(count=6), lines)
        for number, name in enumerate(code_built.CONSTANTS, 1):
            self.assertIn(f"{number} {name} this card, no decision", found)
        self.assertIn(section_run.LIST_PROMPT.format(variable="survey constants"),
                      lines)
        for name in code_built.CONSTANTS:
            with self.subTest(variable=name):
                self.assertEqual("approved", proposal_review.outcome(self.attempt(name)))
        self.assertIn("SUR: 6 approved, 0 skipped, 8 unresolved, 0 open", text)

    def test_k_on_the_group_card_after_the_list_skips_all_six(self):
        code, lines, _script = self.sur("r", "", "k", *constants_tests.AFTER)
        self.assertEqual(0, code, "\n".join(lines))
        for name in code_built.CONSTANTS:
            with self.subTest(variable=name):
                self.assertEqual("skipped", proposal_review.outcome(self.attempt(name)))


if __name__ == "__main__":
    unittest.main()
