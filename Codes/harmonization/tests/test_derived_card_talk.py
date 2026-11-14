"""[s] on the card of industrycat10 and of occup that code derived.

Added (2026-11-12, the talk on a derived card). Owner, 2026-11-12: "For
occup variable, why do i not have the option to spawn agent", and then
"There ahould be spawn agent option for industrycat10 and occup". Before,
[s] on such a card asked for a note and ran the same code again, because
derive_step built the variable again on each pass. Now [s] opens the card
talk, as on every other card that code computed. A change that the runtime
accepts stays: in the same run, after a rerun, and in the export. After a
new approved result of the detailed variable, code derives the variable
again, and the new card has a flag and no decision. A card that waits for
the version keeps its one line.

Every column, code, label and value in here is invented. One scripted
runner answers every session (run_fixtures.py), so no model call and no
network call happen. Each rule is tested in both directions. The tests of
isic_version, isco_version and hsize are in test_waiting_cards.py,
test_version_pair.py, test_hsize_count.py and test_card_agent_marks.py.
They do not change.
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

import card_conversation  # noqa: E402
import code_built  # noqa: E402
import export_do  # noqa: E402
import payload_builder  # noqa: E402
import proposal_review  # noqa: E402
import plan_page  # noqa: E402
import proposal_transport  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
from test_classification_run import (ClassificationRunCase, LSTATUS,  # noqa: E402
                                     broad_recode, policy, text_of, with_lstatus)
from test_constructions import pad_proposal  # noqa: E402

SUBMIT = proposal_transport.TOOL_NAME
QUESTION = "Which rule gives the group of each code?"
REPLY = "Code takes the group from the approved detailed code."
USE_MAJOR = "Use the major group column of the NSO."
USE_SECTION = "Use the section column of the NSO, with P in group 9."
OTHER_CODES = "Use the second code column."
BILLABLE = "[s] spawn agent (billable)"


def flat(text: str) -> str:
    """The text with each run of white space as one space."""
    return " ".join(text.split())


class DerivedTalkCase(ClassificationRunCase):
    """OccMajor is an invented major group column, and OccCode2 is a second
    invented code column. Rows 1 and 3 are employed. Code derives occup 1
    and 5 from OccCode, and OccMajor gives 1 and 4."""

    extra = {**ClassificationRunCase.extra, "OccMajor": [1, 9, 4, 9],
             "OccCode2": [2111, 9999, 5120, 9999]}

    def setUp(self):
        super().setUp()
        self.script.talk_reply = REPLY
        self.script.talk_with = self.talk

    def talk(self, opening, first):
        """The scripted agent: a question gets no call, and each change
        submits one invented proposal."""
        text = opening.get("person_message") or opening.get("text")
        if text == USE_MAJOR:
            proposal = with_lstatus(broad_recode(
                "occup", "OccMajor", [(1, 1), (4, 4), (9, 9)]), first)
        elif text == USE_SECTION:
            proposal = broad_recode("industrycat10", "IndSection",
                                    [("A", 1), ("P", 9)])
        elif text == OTHER_CODES:
            proposal = second_codes(first)
        else:
            return []
        return [(SUBMIT, {"variable": first["card"]["variable"],
                          "proposal": proposal})]

    def talks(self) -> list[dict]:
        return [item for item in self.script.sessions
                if item.get("kind") == "card_conversation_task"]

    def fresh_state(self) -> None:
        """The store of a new run, with the approved lstatus."""
        lstatus = self.state.approved.identity("lstatus")
        self.state = section_run.RunState()
        self.state.approved.add("lstatus", list(LSTATUS), lstatus)

    def attempts(self, variable: str, origin: str | None) -> list[Path]:
        folder = self.work / "variables" / variable / "attempts"
        return [path for path in sorted(folder.iterdir())
                if section_run._origin(path) == origin]

    def last_card(self, text: str, variable: str) -> str:
        """The last card of one variable: from its last title to the next
        key prompt."""
        start = text.rindex(f"\n{rf.plain_title([variable])}\n") + 1
        return text[start:text.index(f"\n{variable} > ", start)]


def second_codes(opening) -> dict:
    """The occup_isco proposal from OccCode2 (2111 and 5120 for the two
    employed rows)."""
    proposal = with_lstatus(pad_proposal("occup_isco", column="OccCode2"), opening)
    proposal["domain"]["target_revision"] = "isco_2008"
    proposal["domain"]["inspection_request"]["reference_revisions"] = ["isco_2008"]
    return proposal


class TheQuestionTests(DerivedTalkCase):
    def test_s_on_the_derived_occup_card_opens_the_talk(self):
        code, text, _asked = self.run_agent("OCC", {
            "occup_isco": ["a"], "occup": ["s", "a"], "Ask": [QUESTION, ""]})
        self.assertEqual("done", code, text)
        card = self.card(text, "occup")
        self.assertIn("occup from the first digit of occup_isco (isco_2008)", card)
        self.assertIn(BILLABLE, card)
        # One talk on the occup card, with the question, and the reply shows.
        self.assertEqual(["occup"], [item["opening"]["card"]["variable"]
                                     for item in self.talks()], text)
        self.assertEqual(QUESTION, self.talks()[0]["opening"]["person_message"])
        self.assertIn(REPLY, text)
        self.assertIn(card_conversation.TALK_QUESTION, text)
        # No note question, no line of a card with no talk, and no change.
        self.assertNotIn(proposal_review._NOTE_PROMPT, text)
        self.assertNotIn(proposal_review.CODE_BUILT_NO_SPAWN, text)
        self.assertNotIn(card_conversation.REVISED, text)
        self.assertEqual("code_built", self.task("occup")["origin"])
        self.assertEqual(1, len(self.attempts("occup", "code_built")))
        self.assertIn("occup approved", text)
        self.assertEqual([1, None, 5, None], self.state.approved.column("occup"))

    def test_s_on_the_derived_industrycat10_card_opens_the_talk(self):
        code, text, _asked = self.run_agent("IND", {
            "industrycat_isic": ["a"], "industrycat10": ["s", "a"],
            "Ask": [QUESTION, ""]})
        self.assertEqual("done", code, text)
        card = self.card(text, "industrycat10")
        self.assertIn("industrycat10 from industrycat_isic (isic_4)", card)
        self.assertIn(BILLABLE, card)
        self.assertEqual(["industrycat10"], [item["opening"]["card"]["variable"]
                                             for item in self.talks()], text)
        self.assertEqual(QUESTION, self.talks()[0]["opening"]["person_message"])
        self.assertIn(REPLY, text)
        self.assertNotIn(proposal_review._NOTE_PROMPT, text)
        self.assertNotIn(card_conversation.REVISED, text)
        self.assertEqual("code_built", self.task("industrycat10")["origin"])
        self.assertEqual(1, len(self.attempts("industrycat10", "code_built")))
        self.assertEqual([1, None, 10, None],
                         self.state.approved.column("industrycat10"))


class TheChangeStaysTests(DerivedTalkCase):
    def change_occup(self) -> tuple[str, Path]:
        code, text, _asked = self.run_agent("OCC", {
            "occup_isco": ["a"], "occup": ["s", "a"], "Ask": [USE_MAJOR]})
        self.assertEqual("done", code, text)
        return text, self.attempt("occup")

    def test_a_change_on_the_occup_card_stays_and_the_export_uses_it(self):
        text, revised = self.change_occup()
        self.assertEqual(["accepted"], [reply["status"]
                                        for reply in self.talks()[0]["replies"]])
        self.assertIn(card_conversation.REVISED, text)
        # The next pass of the card loop shows the card of the change. Code
        # does not derive occup again: one attempt from code, as before the
        # talk.
        card = self.last_card(text, "occup")
        self.assertIn("recode OccMajor to occup", card)
        self.assertIn("set by you in the conversation: " + USE_MAJOR, flat(card))
        self.assertNotIn("first digit of occup_isco", card)
        # The detailed code is approved, so the card is no broad fallback.
        self.assertNotIn(proposal_review.BROAD_FALLBACK, card)
        self.assertEqual(1, len(self.attempts("occup", "code_built")))
        task = self.task("occup")
        self.assertIsNone(task.get("origin"))
        self.assertEqual(self.attempts("occup", "code_built")[0].name,
                         task["conversation_of"])
        self.assertIn("occup approved", text)
        self.assertEqual("approved", proposal_review.outcome(revised))
        # OccMajor gives 1 and 4. Code gave 1 and 5.
        self.assertEqual([1, None, 4, None], self.state.approved.column("occup"))
        # A rerun asks nothing, keeps the attempt of the talk, and shows no
        # flag.
        self.fresh_state()
        code, text, asked = self.run_agent("OCC", {})
        self.assertEqual("done", code, text)
        self.assertNotIn("occup", asked)
        self.assertEqual(revised, self.attempt("occup"))
        self.assertEqual(1, len(self.attempts("occup", "code_built")))
        self.assertEqual([1, None, 4, None], self.state.approved.column("occup"))
        self.assertNotIn("Code derived occup again", flat(text))
        # The export takes the block of the change. The fixture has no
        # complete assembly for a whole export, so the test reads the record
        # of occup only (as test_cards_at_end.py does).
        record, _shared = export_do._current_record(
            self.survey, "occup", payload_builder._assembly_inputs(self.survey))
        self.assertEqual(revised, record.attempt)
        self.assertIn("*<_occup_>", record.block)
        self.assertIn("OccMajor", record.block)

    def test_a_change_on_the_industrycat10_card_stays_after_a_rerun(self):
        code, text, _asked = self.run_agent("IND", {
            "industrycat_isic": ["a"], "industrycat10": ["s", "a"],
            "Ask": [USE_SECTION]})
        self.assertEqual("done", code, text)
        self.assertIn(card_conversation.REVISED, text)
        revised = self.attempt("industrycat10")
        card = self.last_card(text, "industrycat10")
        self.assertIn("recode IndSection to industrycat10", card)
        self.assertNotIn(proposal_review.BROAD_FALLBACK, card)
        self.assertIsNone(self.task("industrycat10").get("origin"))
        self.assertEqual(1, len(self.attempts("industrycat10", "code_built")))
        # P gives 9 in the change. Code gave 10.
        self.assertEqual([1, None, 9, None],
                         self.state.approved.column("industrycat10"))
        self.fresh_state()
        code, text, asked = self.run_agent("IND", {})
        self.assertEqual("done", code, text)
        self.assertNotIn("industrycat10", asked)
        self.assertEqual(revised, self.attempt("industrycat10"))
        self.assertEqual(1, len(self.attempts("industrycat10", "code_built")))
        self.assertEqual([1, None, 9, None],
                         self.state.approved.column("industrycat10"))
        record, _shared = export_do._current_record(
            self.survey, "industrycat10",
            payload_builder._assembly_inputs(self.survey))
        self.assertEqual(revised, record.attempt)
        self.assertIn("IndSection", record.block)

    def test_a_second_talk_on_the_card_of_the_change_stays_too(self):
        # The second talk starts on the card of the first change, so the
        # link to the card from code has two steps.
        code, text, _asked = self.run_agent("OCC", {
            "occup_isco": ["a"], "occup": ["s", "s", "a"],
            "Ask": [USE_MAJOR, USE_MAJOR]})
        self.assertEqual("done", code, text)
        self.assertEqual(2, text.count(card_conversation.REVISED))
        revised = self.attempt("occup")
        first = revised.parent / self.task("occup")["conversation_of"]
        self.assertIsNone(section_run._origin(first))
        self.assertEqual(self.attempts("occup", "code_built")[0],
                         proposal_review.talk_card(revised))
        self.assertEqual(1, len(self.attempts("occup", "code_built")))
        self.assertEqual([1, None, 4, None], self.state.approved.column("occup"))


class TheNewDetailTests(DerivedTalkCase):
    FLAG = section_run.DERIVED_AGAIN_FLAG.format(
        variable="occup", detail="occup_isco", version="isco_version")

    def change_occup(self) -> Path:
        code, text, _asked = self.run_agent("OCC", {
            "occup_isco": ["a"], "occup": ["s", "a"], "Ask": [USE_MAJOR]})
        self.assertEqual("done", code, text)
        return self.attempt("occup")

    def test_a_new_result_of_occup_isco_at_a_rerun_gives_the_flag(self):
        revised = self.change_occup()
        # occup_isco gets a new approved result in the next run. The test
        # takes away the pointer of its card, so the scripted fill gives a
        # new proposal from OccCode2, and [a] approves it. This stands for
        # each way in which the person decides occup_isco again.
        (self.work / "variables" / "occup_isco" / "current.json").unlink()
        self.script.find_columns["occup_isco"] = ["OccCode2"]
        self.script.proposals["occup_isco"] = second_codes
        self.fresh_state()
        code, text, asked = self.run_agent("OCC", {
            "occup_isco": ["a"], "occup": ["a"]})
        self.assertEqual("done", code, text)
        # The occup card shows again: code derived it from the new codes,
        # with the flag in NOTES and no decision before [a].
        self.assertIn("occup", asked)
        card = self.last_card(text, "occup")
        self.assertIn(self.FLAG, flat(card))
        # The two new codes fully match ISCO-88 too, and the earlier version
        # wins, so the version has a new result as well.
        self.assertIn("occup from the first digit of occup_isco (isco_1988)", card)
        self.assertIn("computed by code", card)
        # The card compares the new result with the change of the talk.
        self.assertIn("compared with OccMajor (the model's map)", flat(card))
        self.assertIn(BILLABLE, card)
        task = self.task("occup")
        self.assertEqual("code_built", task["origin"])
        # The attempt of the talk stays in its folder, with its approval.
        self.assertEqual(revised.name, task["model_attempt"])
        self.assertEqual("approved", proposal_review.outcome(revised))
        self.assertNotEqual(revised, self.attempt("occup"))
        # 2111 gives 2 and 5120 gives 5.
        self.assertEqual([2, None, 5, None], self.state.approved.column("occup"))

    def test_a_new_result_of_occup_isco_in_the_review_gives_the_flag(self):
        # One run: the change of occup, then the review at the end of the
        # run opens occup_isco again, and its talk gives other codes. The
        # cards that read occup_isco run again (recalculate), and occup is
        # one of them, also when its proposal reads only OccMajor.
        code, text, asked, lines = self.run_then_review({
            "occup_isco": ["a", "s", "a"], "occup": ["s", "a", "a"],
            "Ask": [USE_MAJOR, OTHER_CODES]})
        self.assertEqual("done", code, text)
        after = "\n".join(lines)
        self.assertIn(self.FLAG, flat(after))
        self.assertEqual("code_built", self.task("occup")["origin"])
        self.assertEqual([2, None, 5, None], self.state.approved.column("occup"))

    def test_the_review_of_occup_isco_with_the_same_result_keeps_the_change(self):
        # The other direction: occup_isco is opened again and approved with
        # the same result, so the change of occup stays, with no flag.
        code, text, asked, lines = self.run_then_review({
            "occup_isco": ["a", "a"], "occup": ["s", "a"], "Ask": [USE_MAJOR]})
        self.assertEqual("done", code, text)
        self.assertNotIn("Code derived occup again", flat("\n".join(lines)))
        self.assertIsNone(self.task("occup").get("origin"))
        self.assertEqual([1, None, 4, None], self.state.approved.column("occup"))

    def run_then_review(self, answers):
        """One OCC run, then the review of occup_isco as the end of the run
        does it: its card again, and the cards that read it."""
        ask, lines, asked = policy(answers)
        screen = plan_page.Screen(say=lines.append, ask=ask)
        code = section_run.run_agent(self.survey, "OCC", screen=screen,
                                     state=self.state,
                                     runner_factory=self.script.factory)
        text = text_of(lines)
        count = len(lines)
        review = self.state.reviews["occup_isco"]
        before = review.identity()
        self.assertEqual("done", review.again(), text_of(lines))
        self.assertEqual("done", section_run.recalculate(
            self.state, "occup_isco", before), text_of(lines))
        return code, text, asked, text_of(lines[count:]).splitlines()


class TheWaitingCardTests(DerivedTalkCase):
    def test_the_card_that_waits_for_the_version_opens_the_talk(self):
        # Code sets no version here, so the version keeps its own card, and
        # [k] skips it. industrycat10 then waits for isic_version.
        # CHANGED (2026-11-14, [s] on every card): [s] on this card opens the
        # talk with the wait. The test asserted the free key, the line
        # WAITS_NO_AGENT and no talk question. The talk took the "k" as its
        # message, so an empty line ("Ask") ends the talk before [k].
        with mock.patch.object(code_built, "version_proposal",
                               lambda *_args, **_kwargs: None):
            code, text, _asked = self.run_agent("IND", {
                "industrycat_isic": ["a"], "isic_version": ["k"],
                "industrycat10": ["s", "k"], "Ask": [""]})
        self.assertEqual("done", code, text)
        card = self.card(text, "industrycat10")
        self.assertIn("waits for isic_version", card)
        self.assertIn("(billable)", card)
        self.assertNotIn(section_run.WAITS_NO_AGENT.format(
            variable="industrycat10", names="isic_version", them="it has"),
            flat(text))
        # The empty first line ends the talk with no request.
        self.assertEqual([], self.talks())
        self.assertIn(card_conversation.TALK_QUESTION.strip(), text)
        self.assertEqual("waits_for", self.task("industrycat10")["origin"])


class TheTalkCardTests(DerivedTalkCase):
    """proposal_review.talk_card names a result of the talk only when the
    talk was on a card from code."""

    def test_the_fallback_card_and_the_card_from_code_are_no_talk_result(self):
        # The detailed code is skipped, so the agent's own map is the card
        # (the broad fallback). A change of its talk is no result of a talk
        # on a card from code.
        self.script.find_columns["occup"] = ["OccMajor"]
        self.script.proposals["occup"] = lambda opening: with_lstatus(
            broad_recode("occup", "OccMajor", [(1, 1), (4, 4), (9, 9)]), opening)
        code, text, _asked = self.run_agent("OCC", {
            "occup_isco": ["k"], "occup": ["s", "a"], "Ask": [USE_MAJOR]})
        self.assertEqual("done", code, text)
        self.assertIn(card_conversation.REVISED, text)
        revised = self.attempt("occup")
        self.assertTrue(self.task("occup")["conversation_of"])
        self.assertIsNone(proposal_review.talk_card(revised))
        self.assertEqual([], self.attempts("occup", "code_built"))
        # The card of the change keeps the line of the broad fallback.
        self.assertIn(proposal_review.BROAD_FALLBACK, self.last_card(text, "occup"))

    def test_the_card_from_code_is_no_talk_result(self):
        code, text, _asked = self.run_agent("OCC", {
            "occup_isco": ["a"], "occup": ["a"]})
        self.assertEqual("done", code, text)
        self.assertEqual("code_built", self.task("occup")["origin"])
        self.assertIsNone(proposal_review.talk_card(self.attempt("occup")))
        self.assertIsNone(proposal_review.talk_card(None))


if __name__ == "__main__":
    unittest.main()
