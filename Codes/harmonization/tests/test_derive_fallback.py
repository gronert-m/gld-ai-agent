"""The occup card when code cannot derive it from occup_isco.

Added (2026-10-20, the derivation fallback). Owner, 2026-10-20, issue 2 of
the issue list: "Yes", and on the mockup: "Yes they look good". On
2026-10-19 the occup card of a tier 1 run showed only the error class
ProposalTransportError and "needed: A later version of the app", and [s]
ran the same code again. Now the card names the reason, and it shows the
fill agent's own occup proposal with the flag "Code could not derive occup
from occup_isco: <reason>. This card shows the agent's proposal.", so [a]
and [s] work as on a model card. With no agent proposal, the card is an
unresolved card whose [s] opens the conversation. The first-digit rule
itself does not change (constructions.isco_major_group): 1 to 9 stay, 0
gives 10, and a code that is not four digits gives no group and counts.

Every column, code, label and value in here is invented. One scripted
runner answers every session (run_fixtures.py), so no model call and no
network call happen. Each rule is tested in both directions.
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

import approved_columns  # noqa: E402
import card_conversation  # noqa: E402
import code_built  # noqa: E402
import constructions  # noqa: E402
import proposal_review  # noqa: E402
import proposal_transport  # noqa: E402
import section_run  # noqa: E402
from test_classification_run import (ClassificationRunCase, broad_recode,  # noqa: E402
                                     occupation_codes, with_lstatus)

RULE_FLAG = ("Code could not derive occup from occup_isco: the first-digit rule "
             "holds for ISCO-88 and ISCO-08 only. This card shows the agent's "
             "proposal.")
# An invented message of a refused code proposal.
REFUSAL = "The invented check refused the scope of occup"
LATER = "A later version of the app"


def flat(text: str) -> str:
    """The text with each run of white space as one space, so a folded
    NOTES line reads as one line."""
    return " ".join(text.split())


def isco_1968(*_args, **_kwargs):
    """The version rule gives ISCO-68, which has no first-digit rule here."""
    return code_built.VersionChoice("isco_1968", "isco_1968", "invented basis", None)


class TheFallbackRunTests(ClassificationRunCase):
    """OccMajor is an invented NSO major group column of the agent's own
    occup proposal. Rows 1 and 3 are employed."""

    extra = {**ClassificationRunCase.extra, "OccMajor": [1, 9, 5, 9]}

    def setUp(self):
        super().setUp()
        self.script.proposals["occup_isco"] = lambda opening: occupation_codes(
            opening, revision="isco_1968")

    def with_agent_proposal(self):
        self.script.find_columns["occup"] = ["OccMajor"]
        self.script.proposals["occup"] = lambda opening: with_lstatus(
            broad_recode("occup", "OccMajor", [(1, 1), (5, 5), (9, 9)]), opening)

    def test_a_version_with_no_rule_shows_the_agent_proposal_and_the_reason(self):
        self.with_agent_proposal()
        with mock.patch.object(code_built, "version_rule", isco_1968):
            code, text, _asked = self.run_agent("OCC", {
                "occup_isco": ["a"], "occup": ["a"]})
        self.assertEqual("done", code, text)
        card = self.card(text, "occup")
        self.assertIn(RULE_FLAG, flat(card))
        self.assertNotIn(LATER, card)
        self.assertNotIn("proposal: unresolved", card)
        self.assertIn("[a] approve", card)
        self.assertIn("[s] spawn agent (billable)", card)
        task = self.task("occup")
        self.assertEqual(section_run.DERIVE_REFUSED, task["origin"])
        # [a] approves the agent's proposal: OccMajor 1 and 5 of the two
        # employed rows.
        self.assertIn("occup approved", text)
        self.assertEqual([1, None, 5, None], self.state.approved.column("occup"))
        # The copy names the agent's attempt, which stays in its folder.
        model = self.attempt("occup").parent / task["model_attempt"]
        self.assertTrue((model / "proposal.json").is_file())
        self.assertIsNone(section_run._origin(model))

    def test_a_refused_code_proposal_shows_its_message(self):
        self.with_agent_proposal()
        real = code_built.write_code_attempt

        def refuse_occup(survey, payload, variable, proposal, **options):
            if variable == "occup":
                raise proposal_transport.ProposalTransportError(REFUSAL)
            return real(survey, payload, variable, proposal, **options)

        self.script.proposals["occup_isco"] = occupation_codes
        with mock.patch.object(code_built, "write_code_attempt", refuse_occup):
            code, text, _asked = self.run_agent("OCC", {
                "occup_isco": ["a"], "occup": ["k"]})
        self.assertEqual("done", code, text)
        card = flat(self.card(text, "occup"))
        self.assertIn("Code could not derive occup from occup_isco: the check refused "
                      f"the code proposal: {REFUSAL}. This card shows the agent's "
                      "proposal.", card)
        self.assertNotIn("(ProposalTransportError)", card)
        self.assertNotIn(LATER, card)
        self.assertEqual(section_run.DERIVE_REFUSED, self.task("occup")["origin"])

    def test_with_no_agent_proposal_the_unresolved_card_talks(self):
        # The find marks occup no_source, so the agent gave no proposal.
        self.script.talk_with = lambda opening, first: []
        self.script.talk_reply = "Code cannot derive occup for ISCO-68."
        with mock.patch.object(code_built, "version_rule", isco_1968):
            code, text, _asked = self.run_agent("OCC", {
                "occup_isco": ["a"], "occup": ["s", "k"],
                "Ask": ["Why is occup unresolved?", ""]})
        self.assertEqual("done", code, text)
        card = self.card(text, "occup")
        self.assertIn("proposal: unresolved", card)
        self.assertIn("code could not derive occup from occup_isco: the first-digit "
                      "rule holds for ISCO-88 and ISCO-08 only", flat(card))
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("needed A valid proposal from the agent ([s] on the card).",
                      flat(card))
        self.assertNotIn(LATER, card)
        self.assertIn("[s] spawn agent (billable)", card)
        self.assertEqual(section_run.DERIVE_REFUSED, self.task("occup")["origin"])
        talks = [item for item in self.script.sessions
                 if item.get("kind") == "card_conversation_task"]
        self.assertEqual(["occup"], [item["opening"]["card"]["variable"]
                                     for item in talks])
        self.assertIn("Code cannot derive occup for ISCO-68.", text)
        self.assertNotIn(proposal_review._NOTE_PROMPT, text)
        self.assertIn(card_conversation.TALK_QUESTION, text)

    def test_an_isco_08_version_still_derives_by_code(self):
        # The other direction: with ISCO-08 code derives occup from the
        # first digit, and the agent's map is only the comparison.
        self.with_agent_proposal()
        self.script.proposals["occup_isco"] = occupation_codes
        code, text, _asked = self.run_agent("OCC", {
            "occup_isco": ["a"], "occup": ["a"]})
        self.assertEqual("done", code, text)
        card = flat(self.card(text, "occup"))
        self.assertIn("occup from the first digit of occup_isco (isco_2008)", card)
        self.assertNotIn("Code could not derive", card)
        self.assertNotIn("was not mapped", card)
        self.assertEqual("code_built", self.task("occup")["origin"])
        # 1111 gives 1 and 5120 gives 5.
        self.assertEqual([1, None, 5, None], self.state.approved.column("occup"))

    def test_a_code_that_is_not_four_characters_shows_on_the_card(self):
        # The approved occup_isco holds codes of three characters: a mock
        # cuts each approved code ("1100" becomes "110") before the store
        # keeps it. Code still derives occup with ISCO-08. The two employed
        # rows get no group, and the card says so. Owner, 2026-10-20, issue
        # 2: the card shows the reason.
        self.script.proposals["occup_isco"] = occupation_codes
        real = approved_columns.ApprovedColumns.add

        def add(store, variable, column, identity):
            if variable == "occup_isco":
                column = [value[:3] if isinstance(value, str) and value else value
                          for value in column]
            return real(store, variable, column, identity)

        with mock.patch.object(approved_columns.ApprovedColumns, "add", add):
            code, text, _asked = self.run_agent("OCC", {
                "occup_isco": ["a"], "occup": ["k"]})
        self.assertEqual("done", code, text)
        self.assertEqual(["110", None, "510", None],
                         self.state.approved.column("occup_isco"))
        card = flat(self.card(text, "occup"))
        self.assertIn("occup from the first digit of occup_isco (isco_2008)", card)
        self.assertIn("flag Observed source code was not mapped: 2 rows", card)
        self.assertIn("Blank 2 100.0%", card)
        self.assertNotIn("Code could not derive", card)
        self.assertNotIn(LATER, card)
        self.assertEqual("code_built", self.task("occup")["origin"])


class TheFirstDigitRuleTests(unittest.TestCase):
    """constructions.isco_major_group, the rule of the derived occup."""

    def test_a_version_with_no_rule_raises_its_message(self):
        for version in ("isco_1968", "isco_2018", ""):
            with self.subTest(version=version), \
                    self.assertRaisesRegex(constructions.OperationError,
                                           "The first-digit rule holds for ISCO-88 "
                                           "and ISCO-08 only"):
                constructions.isco_major_group("5120", version)
        # The other direction: the two versions of the rule.
        for version in ("isco_1988", "isco_2008"):
            with self.subTest(version=version):
                self.assertEqual((5, False),
                                 constructions.isco_major_group("5120", version))

    def test_a_code_that_is_not_four_digits_gives_no_group_and_counts(self):
        for code in ("511", "51", "5", "51200", 5120, "51A0", " 512"):
            with self.subTest(code=code):
                self.assertEqual((None, True),
                                 constructions.isco_major_group(code, "isco_2008"))
        # The other direction: four digits give the first digit, 0 gives
        # 10 (armed forces), and a blank is missing and does not count.
        self.assertEqual((1, False), constructions.isco_major_group("1111", "isco_2008"))
        self.assertEqual((9, False), constructions.isco_major_group("9629", "isco_1988"))
        self.assertEqual((10, False), constructions.isco_major_group("0110", "isco_2008"))
        self.assertEqual((None, False), constructions.isco_major_group(None, "isco_2008"))
        self.assertEqual((None, False), constructions.isco_major_group("", "isco_2008"))


if __name__ == "__main__":
    unittest.main()
