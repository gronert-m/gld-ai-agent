"""[s] on the derived card of the second job, industrycat10_2.

Added (2026-11-13, join of release 24). Section 10 adds industrycat10_2 and
occup_2 to schema_catalog.CODE_INPUTS. Their detailed codes,
industrycat_isic_2 and occup_isco_2, have no version of their own: they use
the version of the primary job (schema_catalog.version_variable). The talk
on a derived card (talk_stays, and the cards that a review runs again)
read the version from code_built.VERSION_OF, which holds only the primary
detailed codes, so the next pass after an accepted talk on industrycat10_2
stopped with KeyError 'industrycat_isic_2'.

The tests check both directions. A talk result stays when the detailed
code and the version are unchanged. It is outdated, and code derives the
card again with the flag, when the detailed code gets a new result.

Every column, code and value in here is invented. One scripted runner
answers every session (run_fixtures.py), so no model call and no network
call happen.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import plan_page  # noqa: E402
import section_run  # noqa: E402
from test_classification_run import broad_recode, policy, text_of, with_lstatus  # noqa: E402
from test_constructions import pad_proposal  # noqa: E402
from test_derived_card_talk import SUBMIT, DerivedTalkCase, flat  # noqa: E402
from test_secondary_activity import second_industry  # noqa: E402

# The talk messages of the person (invented).
USE_SECTION_2 = "Use the second-job section column of the NSO, with P in group 9."
OTHER_CODES_2 = "Use the other second-job code column."


def other_industry(opening):
    """The industrycat_isic_2 proposal from IndCode3 (4510 for the two
    employed rows, so section G)."""
    return with_lstatus(pad_proposal("industrycat_isic_2", column="IndCode3"), opening)


class SecondJobDerivedTalkCase(DerivedTalkCase):
    """IndCode2 holds the invented second-job codes 8530 and 114 (sections
    P and A), IndSection2 the invented NSO sections of the second job, and
    IndCode3 other invented codes. Rows 1 and 3 are employed."""

    extra = {**DerivedTalkCase.extra,
             "IndCode2": [8530, None, 114, None],
             "IndSection2": ["P", "", "A", ""],
             "IndCode3": [4510, None, 4510, None]}

    FLAG = section_run.DERIVED_AGAIN_FLAG.format(
        variable="industrycat10_2", detail="industrycat_isic_2",
        version="isic_version")

    def setUp(self):
        super().setUp()
        self.script.find_columns.update({
            "industrycat_isic_2": ["IndCode2"], "industrycat10_2": ["IndSection2"]})
        self.script.proposals.update({
            "industrycat_isic_2": second_industry,
            "industrycat10_2": lambda opening: broad_recode(
                "industrycat10_2", "IndSection2", [("A", 1), ("P", 10)])})

    def talk(self, opening, first):
        text = opening.get("person_message") or opening.get("text")
        if text == USE_SECTION_2:
            proposal = broad_recode("industrycat10_2", "IndSection2",
                                    [("A", 1), ("P", 9)])
        elif text == OTHER_CODES_2:
            proposal = other_industry(first)
        else:
            return super().talk(opening, first)
        return [(SUBMIT, {"variable": first["card"]["variable"],
                          "proposal": proposal})]

    def primary_job(self):
        """The IND run: [a] on industrycat_isic approves isic_version too."""
        code, text, _asked = self.run_agent("IND", {"industrycat_isic": ["a"]})
        self.assertEqual("done", code, text)
        self.assertIn("isic_version approved", text)

    def run_then_review(self, answers):
        """One SEC run, then the review of industrycat_isic_2 as the end of
        the run does it: its card again, and the cards that read it."""
        ask, lines, asked = policy(answers)
        screen = plan_page.Screen(say=lines.append, ask=ask)
        code = section_run.run_agent(self.survey, "SEC", screen=screen,
                                     state=self.state,
                                     runner_factory=self.script.factory)
        self.assertEqual("done", code, text_of(lines))
        count = len(lines)
        review = self.state.reviews["industrycat_isic_2"]
        before = review.identity()
        self.assertEqual("done", review.again(), text_of(lines))
        self.assertEqual("done", section_run.recalculate(
            self.state, "industrycat_isic_2", before), text_of(lines))
        return text_of(lines[:count]), text_of(lines[count:])


class TheSecondJobTalkTests(SecondJobDerivedTalkCase):
    def test_the_talk_result_stays_in_the_run_and_after_a_rerun(self):
        self.primary_job()
        code, text, _asked = self.run_agent("SEC", {
            "industrycat_isic_2": ["a"], "industrycat10_2": ["s", "a"],
            "Ask": [USE_SECTION_2]})
        self.assertEqual("done", code, text)
        self.assertIn(card_conversation.REVISED, text)
        self.assertIn("industrycat10_2 approved", text)
        revised = self.attempt("industrycat10_2")
        self.assertIsNone(self.task("industrycat10_2").get("origin"))
        # P gives 9 in the change. Code gave 10.
        self.assertEqual([9, None, 1, None],
                         self.state.approved.column("industrycat10_2"))
        self.assertNotIn("Code derived industrycat10_2 again", flat(text))
        # A rerun with the same detailed code and version asks nothing and
        # keeps the attempt of the talk.
        self.fresh_state()
        code, text, _asked = self.run_agent("IND", {})
        self.assertEqual("done", code, text)
        code, text, asked = self.run_agent("SEC", {})
        self.assertEqual("done", code, text)
        self.assertNotIn("industrycat10_2", asked)
        self.assertEqual(revised, self.attempt("industrycat10_2"))
        self.assertEqual([9, None, 1, None],
                         self.state.approved.column("industrycat10_2"))
        self.assertNotIn("Code derived industrycat10_2 again", flat(text))

    def test_the_review_with_the_same_result_keeps_the_talk_result(self):
        self.primary_job()
        _text, after = self.run_then_review({
            "industrycat_isic_2": ["a", "a"], "industrycat10_2": ["s", "a"],
            "Ask": [USE_SECTION_2]})
        self.assertNotIn("Code derived industrycat10_2 again", flat(after))
        self.assertIsNone(self.task("industrycat10_2").get("origin"))
        self.assertEqual([9, None, 1, None],
                         self.state.approved.column("industrycat10_2"))

    def test_a_new_result_of_the_detailed_code_derives_the_card_again(self):
        self.primary_job()
        _text, after = self.run_then_review({
            "industrycat_isic_2": ["a", "s", "a"], "industrycat10_2": ["s", "a", "a"],
            "Ask": [USE_SECTION_2, OTHER_CODES_2]})
        self.assertIn(self.FLAG, flat(after))
        self.assertEqual("code_built", self.task("industrycat10_2")["origin"])
        # 4510 is in section G, which gives group 6.
        self.assertEqual([6, None, 6, None],
                         self.state.approved.column("industrycat10_2"))


if __name__ == "__main__":
    unittest.main()
