"""The version pairs on one card, and the crosswalk in the run (build D2b).

Added (2026-10-04, build D2b, items 6 and 7 of BUILD-PLAN.md section D).
Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all
important". Code sets isic_version from the codes of industrycat_isic and
isco_version from occup_isco. The version now shows on the card of its
partner, and one decision approves both. A version that code cannot set
keeps its own unresolved card. The do-file keeps both blocks.

The run tests use the invented survey of test_classification_run with an
approved lstatus in the store of the run. One scripted runner answers every
session, so no model call and no network call happen. Every column, code
and value is invented. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import proposal_review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import test_classification_run as tc  # noqa: E402
from test_crosswalk import crosswalk_proposal  # noqa: E402

PAIR = ("industrycat_isic", "isic_version")
OCC_PAIR = ("occup_isco", "isco_version")


def pair_card(text, pair=PAIR):
    """The pair card: from its title to the key prompt of the partner."""
    start = text.index(f"\n{rf.plain_title(list(pair))}\n") + 1
    return text[start:text.index(f"\n{pair[0]} > ", start)]


class TheIndustryPairTests(tc.ClassificationRunCase):
    ANSWERS = {"industrycat_isic": ["a"], "industrycat10": ["a"],
               "industrycat4": ["a"]}

    def test_the_version_shows_on_the_partner_card_and_one_decision_approves_both(self):
        code, text, asked = self.run_agent("IND", self.ANSWERS)
        self.assertEqual("done", code, text)
        # No card asks for isic_version: [a] on the pair card decided it.
        self.assertEqual(["industry_orig", "industrycat_isic", "industrycat10",
                          "industrycat4"], asked)
        card = pair_card(text)
        self.assertIn('version: "isic_4" (ISIC Revision 4), set by code from the codes',
                      card)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("version basis the 2 distinct codes fully match isic_4",
                      " ".join(card.split()))
        self.assertIn("isic_version approved", text)
        self.assertNotIn(f"\n{rf.plain_title(['isic_version'])}\n", text)
        self.assertIn(", ".join(PAIR), rf.shown_cards(text.splitlines()))
        # Two attempts and two approvals: the do-file keeps both blocks.
        version = self.attempt("isic_version")
        partner = self.attempt("industrycat_isic")
        task = self.task("isic_version")
        self.assertEqual(("code_built", partner.name), (task["origin"],
                                                         task["paired_with"]))
        for root in (version, partner):
            self.assertTrue((root / "approval.json").is_file(), root)
            self.assertTrue((root / "rendered-block.do").is_file(), root)
        self.assertIn("isic_version", (version / "rendered-block.do").read_text())
        self.assertEqual("approved", proposal_review.outcome(version))
        self.assertEqual(["isic_4"] * 4, self.state.approved.column("isic_version"))
        # industrycat10 derives from the approved pair, as before.
        self.assertEqual([1, None, 10, None], self.state.approved.column("industrycat10"))

    def test_c_shows_the_code_of_both(self):
        code, text, _asked = self.run_agent("IND", {**self.ANSWERS,
                                                    "industrycat_isic": ["c", "a"]})
        self.assertEqual("done", code, text)
        partner = (self.attempt("industrycat_isic") / "rendered-block.do").read_text()
        version = (self.attempt("isic_version") / "rendered-block.do").read_text()
        shown = text[text.index("industrycat_isic > c"):]
        for block in (partner, version):
            lines = [line for line in block.splitlines() if line.strip()]
            self.assertIn(lines[-1], shown)
        self.assertNotEqual(partner, version)

    def test_k_skips_both_with_one_decision(self):
        code, text, asked = self.run_agent("IND", {"industrycat_isic": ["k"],
                                                   "industrycat10": ["a"]})
        self.assertEqual("done", code, text)
        self.assertNotIn("isic_version", asked)
        self.assertIn("isic_version skipped for now", text)
        self.assertEqual("skipped", proposal_review.outcome(self.attempt("isic_version")))
        self.assertNotIn("isic_version", self.state.approved)
        # The broad fallback, as for a skipped detailed code before.
        self.assertIn("broad fallback: no detailed code", self.card(text, "industrycat10"))

    def test_a_rerun_replays_the_pair_for_free(self):
        code, _text, _asked = self.run_agent("IND", self.ANSWERS)
        self.assertEqual("done", code)
        sessions = len(self.script.sessions)
        lstatus = self.state.approved.identity("lstatus")
        self.state = section_run.RunState()
        self.state.approved.add("lstatus", list(tc.LSTATUS), lstatus)
        code, text, asked = self.run_agent("IND", {})
        self.assertEqual("done", code, text)
        # No card, no request and no new attempt.
        self.assertEqual([], asked)
        self.assertEqual(sessions, len(self.script.sessions))
        self.assertEqual(["isic_4"] * 4, self.state.approved.column("isic_version"))
        self.assertEqual(1, len(list((self.work / "variables" / "isic_version"
                                      / "attempts").iterdir())))

    def test_a_stopped_pair_card_keeps_its_version_attempt(self):
        # The input ends at the pair card, so no decision is saved and the
        # version attempt waits with the partner.
        lines: list[str] = []

        def ask(prompt):
            lines.append(prompt)
            return None if prompt.startswith("industrycat_isic") else "k"

        screen = tc.plan_page.Screen(say=lines.append, ask=ask)
        code = section_run.run_agent(self.survey, "IND", screen=screen,
                                     state=self.state,
                                     runner_factory=self.script.factory)
        self.assertEqual("paused", code)
        first = self.attempt("isic_version")
        self.assertEqual(self.attempt("industrycat_isic").name,
                         self.task("isic_version")["paired_with"])
        self.assertIsNone(proposal_review.inspect_attempt(first).decision)
        # The rerun shows the same pair card with the same version attempt,
        # and it makes no new request.
        sessions = len(self.script.sessions)
        code, text, _asked = self.run_agent("IND", self.ANSWERS)
        self.assertEqual("done", code, text)
        self.assertEqual(first, self.attempt("isic_version"))
        self.assertIn("isic_version approved", text)
        self.assertEqual(sessions, len(self.script.sessions))


class TheVersionThatFailsItsCheckTests(tc.ClassificationRunCase):
    # CHANGED (2026-10-27, check audit): the test asserted that a version
    # whose metadata_value fails keeps its own card, that [a] on that card is
    # refused ("A fail result cannot be approved.") and that the version is
    # not approved. metadata_value gives review now (item CF-11, owner:
    # "checks flag, never block"), so the pair card decides both, and NOTES
    # shows one flag with the documented value and the count.
    def test_a_version_that_differs_from_its_document_gets_a_flag_on_the_pair(self):
        # An invented trusted value that differs from the version.
        real = section_run._classification_context

        def context(variable, proposal, saved, attempt):
            found = real(variable, proposal, saved, attempt)
            if variable == "isic_version":
                found["metadata_expected"] = {"isic_version": "isic_3"}
            return found

        with mock.patch.object(section_run, "_classification_context", context):
            code, text, asked = self.run_agent("IND", {"industrycat_isic": ["a"],
                                                       "industrycat10": ["k"]})
        self.assertEqual("done", code, text)
        flat = " ".join(pair_card(text).split())
        self.assertIn('isic_version: differs from the documented value "isic_3": 4',
                      flat)
        self.assertNotIn("approval is unavailable for its result", flat)
        self.assertEqual(["industry_orig", "industrycat_isic", "industrycat10",
                          "industrycat4"], asked)
        self.assertNotIn("A fail result cannot be approved.", text)
        self.assertEqual("approved", proposal_review.outcome(
            self.attempt("industrycat_isic")))
        self.assertEqual("approved", proposal_review.outcome(
            self.attempt("isic_version")))


class TheVersionThatCodeCannotSetTests(tc.ClassificationRunCase):
    # The assembled data holds isic_version and isic_version_src, so code
    # must build no version (decision B2-D24).
    extra = {**tc.ClassificationRunCase.extra,
             "isic_version": ["isic_4", "", "isic_4", ""],
             "isic_version_src": ["a", "b", "c", "d"]}

    def test_the_version_keeps_its_own_unresolved_card(self):
        code, text, asked = self.run_agent("IND", {"industrycat_isic": ["a"],
                                                   "isic_version": ["k"],
                                                   "industrycat10": ["k"]})
        self.assertEqual("done", code, text)
        card = self.card(text, "industrycat_isic")
        self.assertIn("version: none, code cannot set it", card)
        self.assertIn("the assembled data holds isic_version and isic_version_src",
                      " ".join(card.split()))
        self.assertIn("isic_version", asked)
        version = self.card(text, "isic_version")
        self.assertIn("proposal: unresolved", version)
        self.assertIn("the assembled data holds isic_version and isic_version_src",
                      " ".join(version.split()))
        self.assertEqual("cannot_run", self.task("isic_version")["origin"])
        # industrycat10 waits for the version (it was "waits for isic_version"
        # after a skipped version card before this build).
        self.assertIn("waits for isic_version", self.card(text, "industrycat10"))


class TheOccupationPairTests(tc.ClassificationRunCase):
    def test_the_isco_version_on_the_occup_isco_card(self):
        code, text, asked = self.run_agent("OCC", {"occup_isco": ["a"], "occup": ["a"],
                                                   "occup_skill": ["a"]})
        self.assertEqual("done", code, text)
        self.assertEqual(["occup_orig", "occup_isco", "occup", "occup_skill"], asked)
        card = pair_card(text, OCC_PAIR)
        self.assertIn('version: "isco_2008"', card)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("version basis the 2 distinct codes fully match isco_2008",
                      " ".join(card.split()))
        self.assertEqual([1, None, 5, None], self.state.approved.column("occup"))


class TheCrosswalkRunTests(tc.ClassificationRunCase):
    # NaceCode holds invented NACE Rev. 2 codes with a dot, and IsicOld holds
    # invented ISIC Rev. 3.1 codes. Rows 1 and 3 are employed.
    extra = {**tc.ClassificationRunCase.extra,
             "NaceCode": ["01.11", "", "47.11", "86.21"],
             "IsicOld": ["0111", "0140", "9999", "1511"]}

    def crosswalk(self, table, column):
        def build(opening):
            proposal = tc.with_lstatus(crosswalk_proposal(table=table, column=column),
                                       opening)
            return proposal
        self.script.find_columns["industrycat_isic"] = [column]
        self.script.proposals["industrycat_isic"] = build

    def test_a_clean_one_to_one_map_and_the_version_of_the_table(self):
        self.crosswalk("nace2_isic4", "NaceCode")
        code, text, asked = self.run_agent("IND", TheIndustryPairTests.ANSWERS)
        self.assertEqual("done", code, text)
        card = pair_card(text)
        flat = " ".join(card.split())
        self.assertIn("crosswalk: NaceCode through nace2_isic4 (NACE Rev. 2 to isic_4)",
                      flat)
        self.assertIn("one target 2 codes, 2 people", flat)
        self.assertNotIn("split codes", flat)
        self.assertNotIn("not in table", flat)
        self.assertIn('version: "isic_4" (ISIC Revision 4), set by code from the '
                      "crosswalk table", flat)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("version basis the crosswalk table nace2_isic4 gives isic_4 codes",
                      flat)
        self.assertEqual(["0111", None, "4711", None],
                         self.state.approved.column("industrycat_isic"))
        self.assertEqual("approved", proposal_review.outcome(self.attempt("isic_version")))
        block = (self.attempt("industrycat_isic") / "rendered-block.do").read_text()
        self.assertIn('inlist(', block)

    def test_a_split_code_and_a_code_that_is_not_in_the_table(self):
        self.crosswalk("isic31_isic4", "IsicOld")
        code, text, _asked = self.run_agent("IND", TheIndustryPairTests.ANSWERS)
        self.assertEqual("done", code, text)
        flat = " ".join(pair_card(text).split())
        # Row 1: 0111 has several targets. Row 3: 9999 is in no table.
        self.assertIn("split codes 1 code, 1 person, blank (split rule: unresolved)", flat)
        self.assertRegex(flat, r"0111 1 person, \d+ targets")
        self.assertIn("not in table 1 code, 1 person, blank", flat)
        self.assertIn("9999 1 person", flat)
        self.assertNotIn("one target", flat.replace("one target 0 codes", ""))
        self.assertEqual([None] * 4, self.state.approved.column("industrycat_isic"))
        result = json.loads((self.attempt("industrycat_isic") / "result.json").read_text())
        self.assertEqual(2, result["diagnostics"]["unmapped_rows"])
        self.assertEqual("isic31_isic4", result["diagnostics"]["crosswalk"]["table"])


if __name__ == "__main__":
    unittest.main()
