"""The review key [r] on the automatic cards, the group cards and the keys line.

Added (2026-11-20, the review key). The owner approved the mockup of the key
on 2026-11-16. Owner, 2026-11-15: "i want an option in each variable card to
type [r] to show me to main screen where i can see the previous variables
harmonized". The run gives ``lister`` to the cards of its card order. With
it, the keys line ends with "[r] review the cards", and r saves nothing and
returns the outcome "list". With no ``lister``, each line and each answer is
that of before.

The tests of review_attempt and review_failed_attempt are in
test_proposal_review.py. Each survey, attempt, code and value in this file is
INVENTED. No model call and no network call happen.
"""
from __future__ import annotations

import itertools
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_cards  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import test_automatic_variables as automatic  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
import test_proposal_review as attempts  # noqa: E402

KEY = "[r] review the cards"
DECISION_FILES = (code_cards.APPROVAL, code_cards.MISSING, code_cards.SKIP)


def plain(styled=False):
    screen = plan_page.Screen(say=lambda _line: None)
    screen.styled = styled
    return screen


def files(folder: Path) -> dict[str, bytes]:
    """Each file under a folder with its bytes."""
    return {str(path.relative_to(folder)): path.read_bytes()
            for path in sorted(folder.rglob("*")) if path.is_file()}


class TheKeysLineTests(unittest.TestCase):
    """The keys line with and with no ``lister``."""

    def test_no_option_gives_the_keys_line_of_before(self):
        # These are the lines of release 25, byte for byte (plain screen).
        screen = plain()
        self.assertEqual(
            "[a] approve   [s] spawn agent (billable)   [k] skip   [m] set to missing\n"
            "[c] show the harmonization code",
            review._key_row(screen, approvable=True))
        self.assertEqual(
            "[s] spawn agent (billable)   [k] skip   [m] set to missing   "
            "[c] show the harmonization code",
            review._key_row(screen, approvable=False))
        self.assertEqual("[s] spawn agent (billable)   [k] skip   [m] set to missing",
                         review._key_row(screen, approvable=False, code=False))
        self.assertEqual("[a] approve   [k] skip   [m] set to missing   "
                         "[c] show the harmonization code",
                         review._key_row(screen, approvable=True, spawn=False))
        self.assertEqual("[a] approve all   [k] skip   [m] set to missing   "
                         "[c] show the harmonization code",
                         code_cards._group_key_row(screen, approvable=True))

    def test_false_is_the_default_for_each_form_of_the_line(self):
        for styled in (False, True):
            screen = plain(styled)
            for approvable, code, spawn, billable in itertools.product(
                    (True, False), repeat=4):
                with self.subTest(styled=styled, approvable=approvable, code=code,
                                  spawn=spawn, billable=billable):
                    today = review._key_row(screen, approvable=approvable, code=code,
                                            spawn=spawn, billable=billable)
                    self.assertEqual(today, review._key_row(
                        screen, approvable=approvable, code=code, spawn=spawn,
                        billable=billable, lister=False))
                    self.assertNotIn("[r]", today)
            for approvable, spawn, words in itertools.product(
                    (True, False), (True, False), (None, "keep quarter in hhid and pid")):
                with self.subTest(styled=styled, group=True, approvable=approvable):
                    today = code_cards._group_key_row(screen, approvable=approvable,
                                                      spawn=spawn, time_words=words)
                    self.assertEqual(today, code_cards._group_key_row(
                        screen, approvable=approvable, spawn=spawn, time_words=words,
                        lister=False))
                    self.assertNotIn("[r]", today)

    def test_the_option_puts_r_last_and_keeps_the_first_line(self):
        # The lines of screen 1 of the mockup.
        screen = plain()
        self.assertEqual(
            "[a] approve   [s] spawn agent (billable)   [k] skip   [m] set to missing\n"
            "[c] show the harmonization code   [r] review the cards",
            review._key_row(screen, approvable=True, lister=True))
        self.assertEqual(
            "[s] spawn agent (billable)   [k] skip   [m] set to missing   "
            "[c] show the harmonization code\n[r] review the cards",
            review._key_row(screen, approvable=False, lister=True))
        self.assertEqual(
            "[a] approve all   [k] skip   [m] set to missing   "
            "[c] show the harmonization code\n[r] review the cards",
            code_cards._group_key_row(screen, approvable=True, lister=True))
        self.assertEqual(
            "[k] skip   [m] set to missing   [t] keep quarter in hhid and pid   "
            "[c] show the harmonization code\n[r] review the cards",
            code_cards._group_key_row(screen, approvable=False,
                                      time_words="keep quarter in hhid and pid",
                                      lister=True))
        for styled in (False, True):
            screen = plain(styled)
            for approvable, code, spawn in itertools.product((True, False), repeat=3):
                with self.subTest(styled=styled, approvable=approvable, code=code,
                                  spawn=spawn):
                    today = review._key_row(screen, approvable=approvable, code=code,
                                            spawn=spawn)
                    new = review._key_row(screen, approvable=approvable, code=code,
                                          spawn=spawn, lister=True)
                    self.assertTrue(review._ESCAPE.sub("", new).endswith(KEY))
                    self.assertEqual(today.split("\n")[0], new.split("\n")[0])
                    self.assertGreater(new.count("\n"), 0)
                    for line in new.split("\n"):
                        self.assertLessEqual(review.visible(line), review.LINE_LIMIT)
            for approvable, spawn, words in itertools.product(
                    (True, False), (True, False), (None, "keep quarter in hhid and pid")):
                with self.subTest(styled=styled, group=True, approvable=approvable,
                                  spawn=spawn, words=words):
                    today = code_cards._group_key_row(screen, approvable=approvable,
                                                      spawn=spawn, time_words=words)
                    new = code_cards._group_key_row(screen, approvable=approvable,
                                                    spawn=spawn, time_words=words,
                                                    lister=True)
                    self.assertTrue(review._ESCAPE.sub("", new).endswith(KEY))
                    self.assertEqual(today.split("\n")[0], new.split("\n")[0])

    def test_a_one_line_row_gets_r_on_a_second_line(self):
        self.assertEqual("[s] spawn agent (billable)   [k] skip   [m] set to missing\n"
                         "[r] review the cards",
                         review._key_row(plain(), approvable=False, code=False,
                                         lister=True))
        # A styled screen indents each later line by two columns.
        styled = review._ESCAPE.sub("", review._key_row(
            plain(True), approvable=False, code=False, lister=True))
        self.assertTrue(styled.endswith("missing\n  [r] review the cards"), styled)


class TheAutomaticCardTests(unittest.TestCase):
    """The two loops of automatic_step: the automatic card and the card that
    waits for a parent."""

    def setUp(self):
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant()
        self.survey = self.case.survey.resolve()

    def step(self, parent, *answers, **options):
        shown, lines = automatic.screen(*answers)
        result = code_cards.automatic_step(
            self.survey, "educat5", parent, inputs=automatic.inputs(8), screen=shown,
            **options)
        return result, lines

    def test_r_on_the_automatic_card_returns_list_and_saves_nothing(self):
        parent = automatic.approved()
        result, lines = self.step(parent, "r", lister=True)
        text = "\n".join(lines)
        self.assertEqual(review.LIST_OUTCOME, result, text)
        self.assertIn("[a] approve   [k] skip   [m] set to missing   "
                      "[c] show the harmonization code\n" + KEY, text)
        self.assertEqual(["educat5 > r"],
                         [line for line in lines if line.startswith("educat5 > ")])
        folder = code_cards.record_folder(self.survey, "educat5", parent)
        self.assertIsNone(code_cards.decision(folder))
        self.assertFalse(any((folder / name).exists() for name in DECISION_FILES))
        self.assertEqual("open",
                         code_cards.automatic_outcome(self.survey, "educat5", parent))
        # The card shows again on the next pass, and a decision still works.
        result, lines = self.step(parent, "a", lister=True)
        self.assertEqual("done", result, "\n".join(lines))
        self.assertEqual("approved",
                         code_cards.automatic_outcome(self.survey, "educat5", parent))

    def test_r_on_an_approved_card_shown_again_keeps_the_approval(self):
        parent = automatic.approved()
        self.assertEqual("done", self.step(parent, "a")[0])
        folder = code_cards.record_folder(self.survey, "educat5", parent)
        before = files(folder)
        result, lines = self.step(parent, "review the cards", again=True, lister=True)
        self.assertEqual(review.LIST_OUTCOME, result, "\n".join(lines))
        self.assertEqual(before, files(folder))
        self.assertFalse((folder / "replaced").exists())
        self.assertEqual("approve", code_cards.decision(folder))

    def test_r_on_the_waits_card_returns_list_and_saves_nothing(self):
        parent = code_cards.ParentState(name="educat7", decision="skipped",
                                        attempt="parent-attempt-2")
        result, lines = self.step(parent, "R", lister=True)
        text = "\n".join(lines)
        self.assertEqual(review.LIST_OUTCOME, result, text)
        self.assertIn("waits for educat7", text)
        self.assertIn("[k] skip   [m] set to missing\n" + KEY, text)
        self.assertNotIn("[a]", text)
        folder = code_cards.waits_folder(self.survey, "educat5", parent)
        self.assertIsNone(code_cards.decision(folder))
        self.assertFalse(any((folder / name).exists() for name in DECISION_FILES))
        self.assertEqual("open",
                         code_cards.automatic_outcome(self.survey, "educat5", parent))

    def test_r_with_a_talk_returns_list_and_calls_no_talk(self):
        def converse(_folder):
            raise AssertionError("r must start no talk")

        parent = automatic.approved()
        result, lines = self.step(parent, "r", lister=True, converse=converse)
        text = "\n".join(lines)
        self.assertEqual(review.LIST_OUTCOME, result, text)
        self.assertIn("[s] spawn agent (billable)", text)
        self.assertIn(KEY, text)

    def test_no_option_shows_no_r_and_r_asks_again(self):
        parent = automatic.approved()
        result, lines = self.step(parent, "r", "k")
        text = "\n".join(lines)
        self.assertEqual("done", result, text)
        self.assertNotIn("[r]", text)
        self.assertEqual(["educat5 > r", "educat5 > k"],
                         [line for line in lines if line.startswith("educat5 > ")])
        self.assertEqual("skipped",
                         code_cards.automatic_outcome(self.survey, "educat5", parent))
        waits = code_cards.ParentState(name="educat7", decision="unresolved",
                                       attempt="parent-attempt-3")
        result, lines = self.step(waits, "r", "m")
        text = "\n".join(lines)
        self.assertEqual("done", result, text)
        self.assertNotIn("[r]", text)
        self.assertEqual(["educat5 > r", "educat5 > m"],
                         [line for line in lines if line.startswith("educat5 > ")])
        self.assertEqual("missing",
                         code_cards.automatic_outcome(self.survey, "educat5", waits))


class TheGroupCardTests(unittest.TestCase):
    """review_group, with two INVENTED checked attempts as its members."""

    def setUp(self):
        self.roots = []
        for _number in range(2):
            case = attempts.ProposalReviewTests(
                methodName="test_end_of_input_leaves_the_review_resumable")
            case.setUp()
            self.addCleanup(case.tearDown)
            review.persist_checked_attempt(case.root, case.checked("pass"))
            self.roots.append(case.root)

    def group(self, *answers, **options):
        shown, lines = attempts.ProposalReviewTests.screen(*answers)
        return code_cards.review_group(self.roots, screen=shown, **options), lines

    def test_r_returns_list_and_saves_nothing_for_any_member(self):
        before = [files(root) for root in self.roots]
        result, lines = self.group("r", lister=True)
        text = "\n".join(lines)
        self.assertEqual(review.LIST_OUTCOME, result, text)
        self.assertIn("[c] show the harmonization code\n" + KEY, text)
        self.assertEqual(before, [files(root) for root in self.roots])
        for root in self.roots:
            self.assertEqual(("review", None),
                             (review.inspect_attempt(root).next_action,
                              review.inspect_attempt(root).decision))

    def test_no_option_shows_no_r_and_r_asks_again(self):
        result, lines = self.group("r", "k")
        text = "\n".join(lines)
        self.assertEqual("done", result, text)
        self.assertNotIn("[r]", text)
        self.assertEqual(["survey constants > r", "survey constants > k"],
                         [line for line in lines if line.startswith("survey constants > ")])
        for root in self.roots:
            self.assertEqual("skip", review.inspect_attempt(root).decision)


if __name__ == "__main__":
    unittest.main()
