"""[s] on a card that waits for its parent, and the key "(billable)".

Added (2026-10-20, the waiting cards). Owner, 2026-10-20, issue 4 of the
issue list, options A and B: "Yes do this", and on the mockups: "Yes they
look good". [s] on every "waits for" card of a variable that an agent fills
opens the card conversation. While a parent has no approved result, the
talk answers questions: it explains the wait and the route to the parent
card, and a change request gets one plain line, so the card does not
change. When the parent is approved now, the talk is the normal talk, so a
change gives the card its proposal. A "waits for" card of a variable that
code makes (here isic_version) gives one line and no request. The key [s]
says "(billable)" only when [s] can make a model call.

Every column, code, label and value in here is invented. One scripted
runner answers every session (run_fixtures.py), so no model call and no
network call happen. Each rule is tested in both directions.

CHANGED (2026-10-27, the card agent). Owner, 2026-10-26: "Yes please" to
the list of the design. The talk on a waiting card keeps the wait in its
opening, and a change runs: the dependency check of the transport refuses a
change that keeps the parent, and the card still waits. The plain line of a
change request is gone.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import proposal_review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
from test_approved_columns import JobRunCase, run_answers  # noqa: E402

QUESTION = "Why does this card wait, and what do I do first?"
# An invented reply of the scripted agent.
ANSWER = ("whours covers the employed only, so it needs an approved lstatus. "
          "Run the LS section first.")
BILLABLE = "[s] spawn agent (billable)"
FREE = "[s] spawn agent   [k] skip"


def card_text(lines, variable: str) -> str:
    """The plain text of the first card of one variable: from its title to
    its first key prompt."""
    text = "\n".join(lines)
    start = text.index(f"\n{rf.plain_title([variable])}\n") + 1
    return text[start:text.index(f"\n{variable} > ", start)]


def talks(script) -> list[dict]:
    return [item for item in script.sessions
            if item.get("kind") == "card_conversation_task"]


class TheWaitingTalkTests(JobRunCase):
    """A skipped lstatus makes the job cards wait (decision D3)."""

    ANSWERS = dict(lstatus=["k"], icls_v=["k"], firmsize_l=["k"],
                   firmsize_u=["k"])

    def test_a_question_gets_an_answer_and_the_card_does_not_change(self):
        script = self.script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = ANSWER
        # CHANGED (2026-11-14, [s] on every card): [s] on the waits card of
        # isic_version opens the talk too, so an empty line ends that talk
        # before [k]. It was ["s", "k"].
        answers = run_answers(**self.ANSWERS, whours=["s", QUESTION, "", "k"],
                              isic_version=["s", "", "k"])
        code, lines, held = self.run_all(script, *answers)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # One talk in question mode, with the wait and the route to LS.
        # CHANGED (2026-10-27, the card agent): the talk has no mode, so the
        # opening has none. The test asserted the mode "question". Owner,
        # 2026-10-26: "Yes please" (one session).
        found = talks(script)
        self.assertEqual(1, len(found))
        opening = found[0]["opening"]
        self.assertEqual((None, "whours"),
                         (opening.get("mode"), opening["card"]["variable"]))
        self.assertEqual(["lstatus"], opening["waits_for"]["parents"])
        self.assertIn('run harmonization "<survey folder>" --section LS, approve '
                      "lstatus on its card", opening["waits_for"]["route"])
        self.assertEqual(QUESTION, opening["person_message"])
        # The answer shows, and no change line: the agent asked for none.
        # CHANGED (2026-10-27, the card agent): the change line
        # WAITS_NO_CHANGE is gone, so the test asserts that no revision
        # line shows. It asserted that WAITS_NO_CHANGE did not show.
        self.assertIn(ANSWER, text)
        self.assertFalse(hasattr(card_conversation, "WAITS_NO_CHANGE"))
        self.assertNotIn(card_conversation.REVISED, text)
        # The card does not change: the same waits card, now skipped.
        task = self.record("whours", "task.json")
        self.assertEqual(("waits_for", "lstatus"), (task["origin"], task["waits_for"]))
        self.assertTrue((self.attempt("whours") / proposal_review.SKIP_RECORD).is_file())
        self.assertFalse((self.attempt("whours") / proposal_review.RETRY_RECORD).exists())
        self.assertEqual(1, rf.shown_cards(lines).count("whours"))
        # The key of a talk is billable.
        self.assertIn(BILLABLE, card_text(lines, "whours"))
        # CHANGED (2026-11-14, [s] on every card): isic_version is a variable
        # that code makes. [s] on its waits card now opens the talk with the
        # wait, and its key is billable. The test asserted the free key, no
        # talk and the line WAITS_NO_AGENT. The empty first line ends the
        # talk with no request, so the only session stays the one of whours.
        isic = card_text(lines, "isic_version")
        self.assertIn(BILLABLE, isic)
        self.assertNotIn(FREE, isic)
        self.assertNotIn(section_run.WAITS_NO_AGENT.format(
            variable="isic_version", names="industrycat_isic", them="it has"), text)
        after = text[text.index("isic_version > s"):]
        self.assertIn(card_conversation.TALK_QUESTION.strip(), after[:2000])
        self.assertEqual(["whours"], [item["opening"]["card"]["variable"]
                                      for item in talks(script)])

    def test_a_change_that_keeps_the_parent_still_waits(self):
        # CHANGED (2026-10-27, the card agent): this test was
        # test_a_change_request_gets_the_plain_line_and_no_change. The agent
        # of question mode called request_change, and the talk refused it
        # with WAITS_CHANGE_RULE and printed WAITS_NO_CHANGE. The owner's
        # list ("Yes please") lets a talk on a waiting card change the card:
        # the submit runs, and the dependency check of the transport
        # decides. The scripted agent submits the whours proposal, whose
        # scope reads lstatus, which has no approval. In the whole run
        # lstatus is a deferred dependency, so the transport accepts the
        # draft pin, and the parent check of the card loop decides: the
        # card shows again, and it still waits for lstatus.
        script = self.script()
        answers = run_answers(**self.ANSWERS, whours=["s", "Use hours.", "", "k"])
        code, lines, held = self.run_all(script, *answers)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        found = talks(script)
        self.assertEqual(1, len(found))
        self.assertEqual(["accepted"],
                         [reply["status"] for reply in found[0]["replies"]])
        self.assertIn(card_conversation.REVISED, text)
        self.assertFalse(hasattr(card_conversation, "WAITS_CHANGE_RULE"))
        after = text[text.index(card_conversation.REVISED):]
        self.assertIn("waits for lstatus", after[:after.index("whours > ")])
        # CHANGED (2026-10-26, cards at the end): the JOB fill of the first
        # pass runs before the lstatus card, so the fills end with JOB. The
        # assertion was ["DEM", "GEO", "LS"]. The rule stays: no fill starts
        # after the talk of [s] (a new assertion).
        self.assertEqual(["DEM", "GEO", "LS", "JOB"], script.sections("section_fill_task"))
        kinds = script.kinds()
        self.assertNotIn("section_fill_task", kinds[kinds.index("card_conversation_task"):])
        self.assertEqual("waits_for", self.record("whours", "task.json")["origin"])


class TheParentApprovedTests(rf.RunCase):
    """The other direction of the wait: a "waits for" card whose parent is
    approved now opens the normal talk, and a change gives the card its
    proposal."""

    def run_ls(self, script, *answers):
        ask, lines, held = self.answers(*answers)
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        return code, lines, held

    def current(self, variable="lstatus") -> Path:
        pointer = json.loads((self.work / "variables" / variable
                              / "current.json").read_text())
        return self.work / pointer["attempt_ref"]

    def test_a_card_whose_parent_is_approved_now_takes_a_change(self):
        # Run 1: age has no approval, so lstatus waits for age. The input
        # ends at its card.
        code, lines, _held = self.run_ls(rf.RunScript(), "a")
        self.assertEqual(section_run.REVIEW_PENDING, code, "\n".join(lines))
        waits = self.current()
        self.assertEqual(("waits_for", "age"), (
            json.loads((waits / "task.json").read_text())["origin"],
            json.loads((waits / "task.json").read_text())["waits_for"]))
        # Run 2 approves age. Run 3 shows the same waits card, and [s] opens
        # the normal talk: no wait in the opening, and the change session
        # sends the lstatus proposal.
        rf.approve_age(self)
        script = rf.RunScript()
        code, lines, _held = self.run_ls(script, "s", "Make the proposal now.")
        text = "\n".join(lines)
        found = talks(script)
        # CHANGED (2026-10-27, the card agent): one session, so one talk. It
        # was two (the question session, then the change session), and the
        # test asserted that WAITS_NO_CHANGE did not show; that line is
        # gone. Owner, 2026-10-26: "Yes please" (one session).
        self.assertEqual(1, len(found), text)
        self.assertNotIn("waits_for", found[0]["opening"])
        self.assertEqual(1, len(rf.change_talks(script)))
        self.assertIn(card_conversation.REVISED, text)
        task = json.loads((self.current() / "task.json").read_text())
        self.assertEqual(proposal_review.CONVERSATION_AGENT, task["agent"])
        self.assertNotEqual(waits.name, self.current().name)
        # The key of the waits card is billable: [s] can make a call.
        self.assertIn(BILLABLE, card_text(lines, "lstatus"))


if __name__ == "__main__":
    unittest.main()
