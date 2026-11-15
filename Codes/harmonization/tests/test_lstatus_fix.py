"""The lstatus fix of 2026-10-04: the card conversation, the read rules and
the card rules on the lstatus card (review option A, items A1 to A3).

Owner, 2026-10-04: "Can you fix lstatus? its still based on the old system i
think... then the spawn agent still ask what should the agent change, you
need to do a deep review of lstatus somethings wrong there". The review
(scratchpad/lsreview/REPORT.md) found 39 faults (F1 to F39). Asked about
"option A now, stop the automatic revision after your change, remove the
UNIVERSE block, and card fixes now", the owner answered "yes".

1. A1, the conversation. [s] on every lstatus card opens the card
   conversation (card_conversation.talk) with the LAB payload: a question
   gets an answer and no proposal, a change gives a revised card that
   names the message, and no automatic revision follows it. Escape stops
   one message. [s] on the card that waits for a parent says why no agent
   runs. A note with no printable character is no note.
2. A2, the read. The questionnaire read of LS runs only in the pre-pass of
   the agent or after a yes to the retry question. [s] and the lstatus
   session never read. The files of Doc/Technical and the DDI codebooks
   count as documents. The read opens its payload through the manifest
   check. A failed lstatus session names its requests and its stop rule.
3. A3, the card. WHAT comes from the contract; the UNIVERSE block is gone;
   the coverage, the route coverage and a comparison with no code
   alignment give flags; the route table counts after the labor-age rule;
   the comparison counts only the people inside the universe.

The fixture is the invented survey of run_fixtures (run_fixtures.py) and
the invented rows of the card tests. Every name, code, count and value in
here is invented. One scripted runner answers every session, so no model
call and no network call happen. Each rule is tested in both directions.

CHANGED (2026-10-05, option B): lstatus is a variable of the LS fill, with
the LS payload (section LS). The lstatus session, its automatic revision,
its LAB payload and lstatus_pilot.py are gone. The rules of A1, A2 and A3
stay, and the tests check them on the new path: [s] on every lstatus card
opens the card conversation, [s] on the card that waits says why, no read
runs after a card, the files of Doc/Technical count for the read, and the
card rules do not change. The tests of the pilot loop itself (its outcome
helpers, its revision context, its own read and its session lines) are gone,
and each changed test has its own CHANGED note. The lstatus review
(2026-10-04), option B: "It removes the own loop, the own live line, the own
read and the automatic revision of lstatus." The owner, 2026-10-05: "yes, we
have to make that fix, add that... but please push the whole thing".
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import checker_layer  # noqa: E402
import payload_builder  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_card_talk_followups as talk_tests  # noqa: E402
import test_front_door_lstatus_integration as front  # noqa: E402
import test_proposal_review as review_tests  # noqa: E402
import test_retry_question as retry_tests  # noqa: E402
import test_run_plan_page as plan_tests  # noqa: E402
from test_checker_layer import context  # noqa: E402
from test_fixed_rules import lstatus_proposal as routed_proposal  # noqa: E402

_HELD_CONNECT = None


def _no_network(*_args, **_kwargs):
    raise AssertionError("a test of the lstatus fix opened a network socket")


def setUpModule() -> None:
    global _HELD_CONNECT
    _HELD_CONNECT = socket.socket.connect
    socket.socket.connect = _no_network


def tearDownModule() -> None:
    socket.socket.connect = _HELD_CONNECT


# CHANGED (2026-10-05, option B): the texts of the lstatus loop of before,
# which is gone. The tests check that they never show.
OLD_REVISION = "so the agent revises it once (billable)."
QUESTION = "Why does route 1 give employed?"
ANSWER = "Route 1 uses the invented question Q1 and the column q_work."
CHANGE = "Use Q1 for the employed route and keep the rest."
CUT = "WAIT and explain route 1 in detail."
# CHANGED (2026-10-07, small [s] context): a change request of the
# minlaborage card, with a change word, so it opens change mode.
MINIMUM = "Set the minimum age to 15."


# ---------------------------------------------------------------------------
# the run of the labor-status agent
# ---------------------------------------------------------------------------


def lab_task(case: rf.RunCase) -> dict:
    """The lstatus task of the current LS payload.

    CHANGED (2026-10-05, option B): the LS payload holds the lstatus task.
    It was the task of the LAB payload."""
    payload = payload_builder.load_current_payload(case.survey, section="LS")
    return json.loads(Path(payload.task_paths["lstatus"]).read_text())


def change_proposal(case: rf.RunCase, first: dict) -> dict:
    """The partial lstatus proposal of the front-door fixture, built from the
    opening of a conversation. It is partial, so the automatic revision would
    start after it if the run let it."""
    return front._proposal({"shared_payload": first["shared_payload"],
                            "variable_task": lab_task(case)})


def lstatus_fills(script) -> int:
    """The fills of a scripted run whose batch holds lstatus (Added
    2026-10-05, option B: the LS fill fills lstatus)."""
    return sum(1 for item in script.sessions
               if item.get("kind") == "section_fill_task"
               and "lstatus" in [task["variable"] for task in
                                 item["opening"]["tasks"]["variables"]])


class LsCase(rf.RunCase):
    """The labor-status agent after the DEM run that approves age."""

    def setUp(self):
        super().setUp()
        rf.approve_age(self)

    def run_ls(self, script, *answers, **options):
        """section_run.run for LS. An answer can be a callable: it gets the
        prompt and gives no answer. It returns (code, lines, prompts)."""
        lines: list[str] = []
        prompts: list[str] = []
        held = list(answers)

        def ask(prompt):
            prompts.append(prompt)
            answer = held.pop(0) if held else None
            while callable(answer):
                answer(prompt)
                answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        factory = rf.refuse if script is None else script.factory
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=factory, **options)
        self.assertEqual([], held, "\n".join(lines))
        return code, lines, prompts

    def attempts(self, variable="lstatus") -> list[Path]:
        folder = self.work / "variables" / variable / "attempts"
        return sorted(folder.iterdir()) if folder.is_dir() else []

    def current(self, variable="lstatus") -> Path:
        pointer = json.loads((self.work / "variables" / variable
                              / "current.json").read_text())
        return self.work / pointer["attempt_ref"]

    def extract_file(self) -> Path:
        """CHANGED (2026-10-05, option B): the extract of the LS payload; it
        was the extract of the LAB payload."""
        return qx.extract_path(self.work, payload_builder.load_current_payload(
            self.survey, section="LS").revision)


class TheLstatusConversationTests(LsCase):
    """A1: [s] on the lstatus card opens the card conversation."""

    def test_a_question_gets_an_answer_and_the_card_stays(self):
        # F1, F2, F27: before, [s] asked "What should the agent change?",
        # and the question bought a new paid session with no answer and
        # decided the card (retry.json).
        script = rf.RunScript()
        script.talk_with = lambda opening, first: []
        script.talk_reply = ANSWER
        code, lines, prompts = self.run_ls(script, "a", "s", QUESTION, "", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn(card_conversation.TALK_QUESTION, prompts)
        self.assertNotIn(review._NOTE_PROMPT, prompts)
        self.assertIn(ANSWER, text)
        self.assertNotIn("Agent revision requested", text)
        # One lstatus session (the first), and one conversation; no new
        # proposal and no decision of the question.
        # CHANGED (2026-10-05, option B): the kinds held the lstatus session
        # after the fill. The LS fill gives the lstatus proposal now, so the
        # kinds are the read, the fill and the conversation.
        self.assertEqual(["questionnaire_read_task", "section_fill_task",
                          "card_conversation_task"], script.kinds())
        with_proposal = [item for item in self.attempts()
                         if (item / "proposal.json").is_file()]
        self.assertEqual(1, len(with_proposal))
        self.assertFalse((with_proposal[0] / review.RETRY_RECORD).exists())
        self.assertTrue((with_proposal[0] / review.APPROVAL_RECORD).is_file())
        # Added (2026-10-07, small [s] context): the question opens question
        # mode on the lstatus card: the card facts with the proposal and no
        # evidence, the short prompt, and no labor-status rule. Owner,
        # 2026-10-06: "yes, we need to fix that [s] code".
        # CHANGED (2026-10-27, the card agent): the question opens the one
        # session, with the full context: no mode, the card, the evidence
        # and the tasks. The test asserted question mode and no evidence,
        # tasks or shared payload. Owner, 2026-10-26: "Yes please".
        talk = script.sessions[-1]["opening"]
        self.assertNotIn("mode", talk)
        self.assertEqual("lstatus", talk["card"]["variable"])
        self.assertIn("routes", json.dumps(talk["card"]["proposal"]))
        for present in ("evidence", "tasks", "shared_payload"):
            self.assertIn(present, talk)
        self.assertEqual(QUESTION, talk["person_message"])
        self.assertIn("lstatus approved", text)

    def test_a_change_gives_a_revised_card_with_no_automatic_revision(self):
        # F3, F4, F11 (the part of a change): the revised proposal is the
        # current attempt, its card names the message, and no second
        # lstatus session starts, although the revised proposal is partial.
        # CHANGED (2026-10-08, no word triggers): the message opened change
        # mode by its words. Every talk starts in question mode now, so the
        # scripted agent of question mode calls request_change
        # (rf.change_then), and the test reads the change session
        # (rf.change_talks).
        # The question session is one more conversation: the test asserted
        # one.
        script = rf.RunScript()
        script.talk_with = rf.change_then(lambda opening, first: [(
            "submit_variable_proposal",
            {"variable": "lstatus", "proposal": change_proposal(self, first)})])
        code, lines, prompts = self.run_ls(script, "a", "s", CHANGE, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-05, option B): one LS fill with lstatus in place
        # of one lstatus session, and the revision line of before
        # (OLD_REVISION, lstatus_pilot.REVISION_MESSAGE) never shows.
        self.assertEqual(1, lstatus_fills(script))
        self.assertEqual(0, script.kinds().count("harmonization_specialist_task"))
        # CHANGED (2026-10-27, the card agent): one session with no modes. Owner,
        # 2026-10-26: "Yes please". One conversation: it was two.
        self.assertEqual(1, script.kinds().count("card_conversation_task"))
        self.assertEqual(1, len(rf.change_talks(script)))
        self.assertNotIn(OLD_REVISION, " ".join(text.split()))
        self.assertIn(card_conversation.REVISED, text)
        # CHANGED (2026-11-04, card spacing): the note wraps at 72 columns
        # after its bullet, so the test reads the words with one space
        # between two words. It read the screen text, where the note was on
        # one line. Owner, 2026-11-04: "Need more white space in that card.
        # Its all packed text."
        self.assertIn(review.SET_BY_YOU + CHANGE, " ".join(text.split()))
        self.assertEqual(2, rf.shown_cards(lines).count("lstatus"))
        revised = self.current()
        task = json.loads((revised / "task.json").read_text())
        first = [item for item in self.attempts() if item != revised
                 and (item / "proposal.json").is_file()][0]
        self.assertEqual(review.CONVERSATION_AGENT, task["agent"])
        self.assertEqual(first.name, task["conversation_of"])
        # CHANGED (2026-10-05, option B): the section of the LS payload. It
        # was "LAB".
        self.assertEqual("LS", task["section"])
        self.assertEqual(CHANGE, task["human_review_feedback"])
        proposal = json.loads((revised / "proposal.json").read_text())
        self.assertEqual("partial", proposal["status"])
        self.assertTrue((revised / review.APPROVAL_RECORD).is_file())
        # The earlier card keeps no decision: the change replaced it.
        self.assertFalse((first / review.RETRY_RECORD).exists())

    def test_a_first_partial_proposal_gets_no_automatic_revision(self):
        # CHANGED (2026-10-05, option B): the test was
        # test_a_first_partial_proposal_still_gets_its_automatic_revision. It
        # asserted 2 lstatus sessions and the revision line after a partial
        # first proposal. Option B removes the automatic revision of lstatus,
        # as the task of the build says: "Remove lstatus's own loop, live
        # line, read and automatic revision (the pilot loop)". The lstatus
        # review, option B: "It removes the own loop, the own live line, the
        # own read and the automatic revision of lstatus." A partial lstatus
        # proposal of the LS fill now gets its card, as a partial proposal of
        # any fill does, and no second request. The partial lines of the
        # card do not change (the owner set partial aside on 2026-09-29).
        script = rf.RunScript()
        script.proposals["lstatus"] = lambda opening: front._proposal(
            rf.lstatus_opening(opening))
        code, lines, _prompts = self.run_ls(script, "a", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["questionnaire_read_task", "section_fill_task"],
                         script.kinds())
        self.assertNotIn(OLD_REVISION, " ".join(text.split()))
        self.assertEqual("partial", json.loads(
            (self.current() / "proposal.json").read_text())["status"])

    def test_the_lstatus_talk_gets_the_card_the_extract_and_the_lstatus_rules(self):
        # F3 and the join of probe q4: the opening holds the card facts
        # with the proposal of the card, the extract questions and the
        # printed labor universe, the route strategy, and the system prompt
        # holds the labor-status rules. The minlaborage talk of the same run
        # is the other direction.
        # CHANGED (2026-10-08, no word triggers): the message opened change
        # mode by its words. Every talk starts in question mode now, so the
        # scripted agent of question mode calls request_change
        # (rf.change_then), and the test reads the change session
        # (rf.change_talks).
        # The two question sessions are two more conversations: the test
        # asserted two.
        script = rf.RunScript()
        script.talk_with = rf.change_then(lambda opening, first: [])
        systems: list[str] = []

        def factory(provider, system, tools, dispatch, *, observer=None):
            systems.append(system)
            return rf.ScriptedRunner(script, dispatch, observer)

        script.factory = factory
        # CHANGED (2026-10-07, small [s] context): the message is a change
        # request (MINIMUM for minlaborage and CHANGE for lstatus). It was QUESTION for both cards. A question opens question mode,
        # whose first message holds no evidence; the checks of this test are
        # of the full context, which change mode keeps. Owner, 2026-10-06:
        # "yes, we need to fix that [s] code".
        code, lines, _prompts = self.run_ls(script, "s", MINIMUM, "", "a",
                                            "s", CHANGE, "", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        talks = [(item, systems[index]) for index, item in enumerate(script.sessions)
                 if item.get("kind") == "card_conversation_task"]
        # CHANGED (2026-10-27, the card agent): one session with no modes. Owner,
        # 2026-10-26: "Yes please". Two conversations: it was four.
        self.assertEqual(2, len(talks))
        talks = [(item, system) for item, system in talks
                 if "mode" not in item["opening"]]
        self.assertEqual(2, len(talks))
        (small, small_system), (route, route_system) = talks
        self.assertEqual("LS", small["opening"]["section"])
        # CHANGED (2026-10-05, option B): the lstatus talk has the LS payload
        # (section LS). It had the LAB payload. Its evidence also holds the
        # column index, as the LS fill does.
        self.assertEqual("LS", route["opening"]["section"])
        self.assertIn("column_index", route["opening"]["evidence"])
        card = route["opening"]["card"]
        saved = json.loads((self.current() / "proposal.json").read_text())
        self.assertEqual("lstatus", card["variable"])
        self.assertEqual(saved, card["proposal"])
        evidence = route["opening"]["evidence"]
        self.assertEqual(["Q1"], [item["id"] for item in evidence["questions"]])
        self.assertEqual(rf.UNIVERSE, evidence["labor_universe"]["text_en"])
        self.assertIn("multi_question_construction",
                      route["opening"]["runtime"]["executable_strategies"])
        for word in ("questionnaire_when", "code_alignment", "substitutes",
                     "labor_universe", "labor-age rule"):
            self.assertIn(word, route_system)
        # The other direction: the minlaborage talk has no route strategy
        # and no labor-status rule.
        self.assertNotIn("multi_question_construction",
                         small["opening"]["runtime"]["executable_strategies"])
        self.assertNotIn(card_conversation.LSTATUS_TALK_PROMPT.read_text(
            encoding="utf-8").splitlines()[0], small_system)

    def test_escape_stops_one_message_and_the_card_stays(self):
        # F5: Escape cuts the message of the lstatus conversation. Before,
        # the note session ran to its end, and Escape and Enter at the note
        # prompt saved the Escape byte as the note.
        keys = talk_tests.FakeKeys()
        release = threading.Event()

        class Runner(rf.ScriptedRunner):
            def run_turn(self, text, *, retry_text=None):
                opening = json.loads(text)
                message = opening.get("person_message") or opening.get("text")
                if opening["message_type"] not in ("card_conversation_task",
                                                   "person_message") \
                        or "WAIT" not in str(message):
                    return super().run_turn(text, retry_text=retry_text)
                self.record["openings"].append(opening)
                if self.record["opening"] is None:
                    self.record.update(opening=opening,
                                       kind=opening["message_type"])
                self.record["requests"] += 1
                keys.press()
                if not release.wait(30):
                    raise AssertionError("the blocked turn was not released")
                self.observer({"request_no": self.record["requests"],
                               "status": "completed", "input_tokens": 1000,
                               "output_tokens": 200, "tool_calls": [],
                               "outcomes": [], "empty_reply": False,
                               "elapsed_seconds": 0.1})
                return "A late reply."

        script = rf.RunScript()
        script.talk_with = lambda opening, first: []
        script.factory = (lambda provider, system, tools, dispatch, *, observer=None:
                          Runner(script, dispatch, observer))

        def let_go(_prompt):
            release.set()
            for thread in threading.enumerate():
                if thread.name == "card-conversation-turn":
                    thread.join(10)

        with mock.patch.object(card_conversation, "KEYS", lambda: keys):
            code, lines, _prompts = self.run_ls(script, "a", "s", CUT, let_go, "",
                                                "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn(card_conversation.CUT_LINE, text)
        self.assertNotIn("A late reply.", text)
        self.assertNotIn("Revised lstatus proposal received", text)
        with_proposal = [item for item in self.attempts()
                         if (item / "proposal.json").is_file()]
        self.assertEqual(1, len(with_proposal))
        self.assertTrue((with_proposal[0] / review.APPROVAL_RECORD).is_file())
        # CHANGED (2026-10-05, option B): one LS fill with lstatus in place
        # of one lstatus session.
        self.assertEqual(1, lstatus_fills(script))

    def test_an_escape_and_enter_at_the_talk_question_ends_the_talk(self):
        # F5 (b) on the talk: before, "\x1b" went to the agent as a paid
        # message. Now it ends the talk, as an empty line does. The rule is
        # the rule of every card: the minlaborage card, then the lstatus
        # card.
        script = rf.RunScript()
        script.talk_with = lambda opening, first: []
        code, lines, prompts = self.run_ls(script, "s", "\x1b", "a", "s", "\x1b",
                                           "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertNotIn("card_conversation_task", script.kinds())
        self.assertEqual(2, prompts.count(card_conversation.TALK_QUESTION))
        # The other direction: a message with words goes to the agent.
        self.setUp()
        script = rf.RunScript()
        script.talk_with = lambda opening, first: []
        code, lines, prompts = self.run_ls(script, "a", "s", "\x1b" + QUESTION, "",
                                           "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, script.kinds().count("card_conversation_task"))

    def test_s_on_the_card_that_waits_says_why_and_saves_nothing(self):
        # F8: before, [s] asked for a note, said "Agent revision requested",
        # lost the note and wrote the same card again.
        # CHANGED (2026-10-20, the waiting cards): [s] on the lstatus card
        # that waits opens the talk in question mode, as on every "waits
        # for" card. The answers hold a question and the empty line that
        # ends the talk. The agent's change request gets the plain line
        # WAITS_NO_CHANGE, and no change session starts. The test asserted
        # the line WAITS_NO_AGENT, no talk question and no talk session.
        # The rest stays: no note, no retry.json and one waits card. Owner,
        # 2026-10-20, issue 4 option A: "Yes do this".
        # CHANGED (2026-10-27, the card agent): the line WAITS_NO_CHANGE is
        # gone, because a change can run on a waiting card. The scripted
        # agent answers the question in text, so the card stays. The test
        # asserts the wait in the opening, which tells the agent why. It
        # asserted WAITS_NO_CHANGE and no change session. Owner, 2026-10-26:
        # "Yes please".
        script = rf.RunScript()
        script.talk_with = lambda opening, first: []
        before = len(self.attempts())
        code, lines, prompts = self.run_ls(script, "k", "s", QUESTION, "", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        talk, = [item for item in script.sessions
                 if item.get("kind") == "card_conversation_task"]
        self.assertEqual(["minlaborage"], talk["opening"]["waits_for"]["parents"])
        self.assertNotIn(card_conversation.REVISED, text)
        self.assertNotIn(review._NOTE_PROMPT, prompts)
        self.assertEqual(2, prompts.count(card_conversation.TALK_QUESTION))
        self.assertEqual(1, script.kinds().count("card_conversation_task"))
        waits = self.current()
        self.assertEqual("waits_for", json.loads(
            (waits / "task.json").read_text())["origin"])
        self.assertFalse((waits / review.RETRY_RECORD).exists())
        # The other direction: [k] skips the card, and only one waits card
        # was written.
        # CHANGED (2026-10-05, option B): before + 2, it was before + 1. The
        # LS fill fills lstatus before the minlaborage card, so the run holds
        # the attempt of that fill and one waits card. No note and no second
        # card was written, as before.
        self.assertTrue((waits / review.SKIP_RECORD).is_file())
        self.assertEqual(before + 2, len(self.attempts()))
        self.assertEqual(1, sum(1 for item in self.attempts()
                                if "waits-for" in item.name))

    def test_the_fill_failed_card_talks_with_the_saved_extract(self):
        # F1: the fill_failed card of lstatus opens the conversation too.
        # CHANGED (2026-10-05, option B): the failed proposal comes from the
        # LS fill (proposals["lstatus"]); it came from the lstatus session.
        script = rf.RunScript()
        script.proposals["lstatus"] = lambda opening: {"variable": "lstatus"}
        # CHANGED (2026-10-08, no word triggers): the message opened change
        # mode by its words. Every talk starts in question mode now, so the
        # scripted agent of question mode calls request_change
        # (rf.change_then), and the test reads the change session
        # (rf.change_talks).
        script.talk_with = rf.change_then(lambda opening, first: [])
        # CHANGED (2026-10-07, small [s] context): the message is a change
        # request (CHANGE). It was QUESTION. A question opens question mode,
        # whose first message holds no evidence; the checks of this test are
        # of the full context, which change mode keeps. Owner, 2026-10-06:
        # "yes, we need to fix that [s] code".
        code, lines, prompts = self.run_ls(script, "a", "s", CHANGE, "", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn(card_conversation.TALK_QUESTION, prompts)
        self.assertNotIn(review._NOTE_PROMPT, prompts)
        talk = rf.change_talks(script)[0]
        self.assertEqual("fill_failed", talk["opening"]["card"]["origin"])
        self.assertEqual(["Q1"], [item["id"] for item in
                                  talk["opening"]["evidence"]["questions"]])


    def test_the_free_copy_card_opens_the_conversation(self):
        # A1, item 6: the free copy of a saved result with the labor-age rule
        # pending (origin labor_age_rule). Before, it was not in _TALK_FROM,
        # so [s] asked for a note.
        # CHANGED (2026-10-05, option B): the routing-only approval comes
        # from run_fixtures.pending_lstatus on the LS payload. It came from
        # lstatus_pilot.run on the LAB payload, which is gone.
        rf.pending_lstatus(self, approve=True)
        script = rf.RunScript()
        # CHANGED (2026-10-08, no word triggers): the message opened change
        # mode by its words. Every talk starts in question mode now, so the
        # scripted agent of question mode calls request_change
        # (rf.change_then), and the test reads the change session
        # (rf.change_talks).
        # The question session is one more conversation in the kinds.
        script.talk_with = rf.change_then(lambda opening, first: [])
        # CHANGED (2026-10-07, small [s] context): the message is a change
        # request (CHANGE). It was QUESTION. A question opens question mode,
        # whose first message holds no evidence; the checks of this test are
        # of the full context, which change mode keeps. Owner, 2026-10-06:
        # "yes, we need to fix that [s] code".
        code, lines, prompts = self.run_ls(script, "a", "s", CHANGE, "", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-27, the card agent): one session with no modes. Owner,
        # 2026-10-26: "Yes please". One conversation: it was two.
        self.assertEqual(["section_fill_task", "card_conversation_task"],
                         script.kinds())
        self.assertNotIn(review._NOTE_PROMPT, prompts)
        talk = rf.change_talks(script)[0]["opening"]
        self.assertEqual("labor_age_rule", talk["card"]["origin"])
        self.assertEqual(["Q1"], [item["id"] for item in talk["evidence"]["questions"]])
        task = json.loads((self.current() / "task.json").read_text())
        self.assertEqual("labor_age_rule", task["origin"])
        self.assertTrue((self.current() / review.APPROVAL_RECORD).is_file())


# CHANGED (2026-10-05, option B): the class TheRunOutcomeTests is gone. It
# checked two parts of lstatus_pilot.py: that _run_outcome and
# _decision_outcome knew the decision "revised", and that _revision_context
# gave no automatic revision after a change of the person. lstatus_pilot.py
# is gone with the pilot loop. The card loop of every variable knows
# "revised" (section_run.the_card), and no automatic revision exists now
# (test_a_first_partial_proposal_gets_no_automatic_revision).


class TheEmptyNoteTests(unittest.TestCase):
    """A1, F5: an Escape and Enter at the note prompt is no note. The
    fixture is the attempt of test_proposal_review."""

    def setUp(self):
        base = review_tests.ProposalReviewTests("test_pass_screen_prints_result_and_saves_approval")
        base.setUp()
        self.addCleanup(base.tearDown)
        self.temporary, self.root = base.temporary, base.root
        self.checked, self.screen = base.checked, base.screen

    def test_the_escape_byte_is_no_note_on_the_review_card(self):
        review.persist_checked_attempt(self.root, self.checked())
        screen, lines = self.screen("s", "\x1b", "k")
        decision = review.review_attempt(self.root, screen=screen)
        self.assertEqual("skip", decision.decision)
        self.assertFalse((self.root / review.RETRY_RECORD).exists())
        # The other direction: a note with words is saved.
        other = Path(self.temporary.name) / "attempt-2"
        other.mkdir()
        for name in ("task.json", "proposal.json", "acceptance.json"):
            (other / name).write_bytes((self.root / name).read_bytes())
        review.persist_checked_attempt(other, self.checked())
        screen, lines = self.screen("s", "Use Q1.")
        decision = review.review_attempt(other, screen=screen)
        self.assertEqual(("retry", "Use Q1."), (decision.decision, decision.instructions))

    def test_the_escape_byte_is_no_note_on_the_failure_card(self):
        review.persist_failed_attempt(self.root, stage="execution",
                                      error=RuntimeError("invented"))
        screen, lines = self.screen("s", " \x1b ", "k")
        decision = review.review_failed_attempt(self.root, screen=screen)
        self.assertEqual("skip", decision.decision)
        self.assertFalse((self.root / review.RETRY_RECORD).exists())
        self.assertEqual(2, sum(line.startswith("lstatus >") for line in lines))


class TheLsPageTests(unittest.TestCase):
    """A1, F9: the --section LS page says what [s] does."""

    def test_the_ls_page_names_the_conversation(self):
        case = plan_tests.RunPlanPageTests("test_the_page_has_the_approved_rows")
        case.setUp()
        try:
            text = case.text(section="LS", whole_run=False)
            text_geo = case.text(section="GEO", whole_run=False)
        finally:
            case.doCleanups()
        self.assertIn("[s] on a card opens a conversation with the agent.", text)
        self.assertIn("[s] on a card opens a conversation with the agent.", text_geo)


# ---------------------------------------------------------------------------
# A2: the read of LS
# ---------------------------------------------------------------------------


class TheReadRuleTests(LsCase):
    """A2, F10: [s] and the lstatus session never read the questionnaire."""

    def test_s_with_no_saved_extract_talks_with_no_read(self):
        # Before, the lstatus session of the note read the questionnaire
        # again when no extract was saved for the LAB payload.
        script = rf.RunScript()
        code, lines, _prompts = self.run_ls(script, "a", None)
        self.assertEqual(section_run.REVIEW_PENDING, code, "\n".join(lines))
        # CHANGED (2026-10-05, option B): the saved LS find goes too. The
        # conversation of the lstatus card takes the find of the agent now,
        # and the find file holds the questions of the extract, so with the
        # find saved the conversation would hold them. With neither file, no
        # read runs, as before.
        self.extract_file().unlink()
        qx.find_path(self.work, "LS", payload_builder.load_current_payload(
            self.survey, section="LS").revision).unlink()
        again = rf.RunScript()
        # CHANGED (2026-10-08, no word triggers): the message opened change
        # mode by its words. Every talk starts in question mode now, so the
        # scripted agent of question mode calls request_change
        # (rf.change_then), and the test reads the change session
        # (rf.change_talks).
        # The question session is one more conversation in the kinds.
        again.talk_with = rf.change_then(lambda opening, first: [])
        # CHANGED (2026-10-07, small [s] context): the message is a change
        # request (CHANGE). It was QUESTION. A question opens question mode,
        # whose first message holds no evidence; the checks of this test are
        # of the full context, which change mode keeps. Owner, 2026-10-06:
        # "yes, we need to fix that [s] code".
        code, lines, _prompts = self.run_ls(again, "s", CHANGE, "", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-27, the card agent): one session with no modes. Owner,
        # 2026-10-26: "Yes please". One conversation: it was two.
        self.assertEqual(["card_conversation_task"], again.kinds())
        self.assertIn(section_run.NO_SAVED_FIND.format(agent="LS"), text)
        talk = rf.change_talks(again)[0]["opening"]
        self.assertEqual([], talk["evidence"]["questions"])
        self.assertNotIn("labor_universe", talk["evidence"])
        # The other direction: with the extract saved, the conversation of
        # test_the_lstatus_talk_gets_the_card_the_extract_and_the_lstatus_rules
        # holds its questions.

    def test_a_read_that_failed_earlier_waits_for_the_retry_question(self):
        # F2b: a read failed in an earlier run, and the person did not say
        # yes to the retry question. The lstatus session of the rerun gets
        # the questionnaire set with one line, and no read runs.
        # CHANGED (2026-10-05, option B): the lstatus session is gone, so the
        # lstatus card is a find_failed card of the failed read, as are the
        # two other LS cards: it gets [k] in place of [a]. The test asserted
        # one lstatus session with the questionnaire set and its line
        # (NO_EXTRACT_MESSAGE). The rule of F2b stays: no read runs without
        # the yes, and [s] talks with no read.
        first = rf.RunScript()
        first.read_fail = True
        code, lines, _prompts = self.run_ls(first, None)
        self.assertEqual(section_run.REVIEW_PENDING, code, "\n".join(lines))
        self.assertFalse(self.extract_file().exists())
        again = rf.RunScript()
        # CHANGED (2026-10-07, small [s] context): the message is a change
        # request (MINIMUM). It was "the minimum age is 15", a statement with no change word. A question opens question mode,
        # whose first message holds no evidence; the checks of this test are
        # of the full context, which change mode keeps. Owner, 2026-10-06:
        # "yes, we need to fix that [s] code".
        # CHANGED (2026-10-08, no word triggers): the talk starts in question
        # mode, and the default scripted agent calls request_change, so the
        # kinds hold two conversations. The test asserted one.
        # CHANGED (2026-10-27, the card agent): the minlaborage card is a
        # find_failed card, so [s] starts the resolve turn at once, with no
        # typed message, and one conversation. The test typed MINIMUM and
        # asserted two conversations. Owner, 2026-10-26: "Yes please" (on an
        # unresolved card [s] resolves it).
        # CHANGED (2026-11-12, chat box first): [s] opens the chat box
        # first, so the answers hold one more "" after "s": the Enter in
        # the empty first box, which starts the resolve turn. The checks are
        # as before. Owner, 2026-11-12: "it doesnt let me ask a question...
        # it just auto-prompts for me".
        code, lines, _prompts = self.run_ls(again, "s", "", "a", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertNotIn("questionnaire_read_task", again.kinds())
        self.assertEqual(["card_conversation_task"], again.kinds())
        talk = again.sessions[0]["opening"]
        self.assertIn("resolve", talk)
        self.assertNotIn("person_message", talk)
        self.assertEqual("find_failed", json.loads(
            (self.current() / "task.json").read_text())["origin"])

    def test_a_yes_to_the_retry_question_reads_in_the_pre_pass(self):
        # The other direction: after a yes, the read runs once in the
        # pre-pass, before the first card, and the cards get their fill.
        first = rf.RunScript()
        first.read_fail = True
        code, _lines, _prompts = self.run_ls(first, None)
        self.assertEqual(section_run.REVIEW_PENDING, code)
        again = rf.RunScript()
        start = SimpleNamespace(rebuild=None, scan=None, retry=frozenset({"LS"}))
        code, lines, _prompts = self.run_ls(again, "a", "a", "a", start=start)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-05, option B): the read and the refill of the
        # three cards, lstatus included; the lstatus session after them is
        # gone.
        self.assertEqual(["questionnaire_read_task", "section_fill_task"],
                         again.kinds())
        self.assertEqual(1, lstatus_fills(again))

    def test_a_rerun_with_saved_proposals_needs_no_read(self):
        # CHANGED (2026-10-05, option B): this test replaces
        # test_the_read_of_an_lstatus_session_runs_before_the_first_card and
        # test_a_saved_extract_needs_no_read. They checked that the read of
        # the lstatus session ran in the pre-pass (with no saved extract) and
        # that a saved extract let the session start with no read. The
        # lstatus session is gone: the read runs only for the find of the
        # agent, and a rerun whose three cards hold their proposals makes no
        # find, so it reads nothing and makes no request, with the extract
        # saved or not (F10).
        for keep in (True, False):
            with self.subTest(keep_extract=keep):
                self.setUp()
                script = rf.RunScript()
                code, lines, _prompts = self.run_ls(script, None)
                self.assertEqual(section_run.REVIEW_PENDING, code, "\n".join(lines))
                if not keep:
                    self.extract_file().unlink()
                again = rf.RunScript()
                code, lines, _prompts = self.run_ls(again, "a", "a", "a")
                self.assertEqual(0, code, "\n".join(lines))
                self.assertEqual([], again.kinds())
                self.assertIn("0 requests", "\n".join(lines))
                self.assertEqual(keep, self.extract_file().is_file())

    def test_a_failed_lstatus_session_names_its_requests_and_its_stop(self):
        # F13: before, a failed lstatus session gave no line with a reason.
        # CHANGED (2026-10-05, option B): the failed lstatus proposal comes
        # from the LS fill. The fill names it in its end line ("LS proposals
        # received: 2 of 3"), and the fill_failed card names the reason of
        # the check in NOTES, as for every fill. The test asserted the line
        # of the lstatus session (SESSION_FAILED) and its reason with the
        # requests and the stop rule; that session and its line are gone.
        script = rf.RunScript()
        script.proposals["lstatus"] = lambda opening: {"variable": "lstatus"}
        code, lines, _prompts = self.run_ls(script, "a", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("LS proposals received: 2 of 3", text)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the NOTES mockup).
        self.assertIn("* limit   The submitted proposal failed its local schema check",
                      text)
        failed = [item for item in self.attempts() if (item / "failure.json").is_file()]
        self.assertEqual(1, len(failed))
        failure = json.loads((failed[0] / "failure.json").read_text())
        self.assertIn("local schema check", failure["reason"])
        # The other direction: a good fill gives three proposals.
        self.setUp()
        good = rf.RunScript()
        code, lines, _prompts = self.run_ls(good, "a", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertIn("LS proposals received: 3 of 3", "\n".join(lines))


class TheStopWordsTests(unittest.TestCase):
    """A2, F13: the stop rule of a session in words."""

    def test_each_stop_rule_has_its_words(self):
        session = SimpleNamespace(observed_requests=3, consecutive_no_progress=3,
                                  REQUEST_LIMIT=10, submission_attempted=True,
                                  no_valid_path_remaining=False)
        words = section_session.VariableAgentSession.stop_words
        self.assertEqual("3 requests (it stopped after 3 requests with no progress)",
                         words(session))
        session.consecutive_no_progress, session.observed_requests = 0, 10
        self.assertEqual("10 requests (it used its 10-request limit)", words(session))
        session.observed_requests, session.submission_attempted = 1, False
        self.assertEqual("1 request (it sent no submission)", words(session))
        session.submission_attempted, session.no_valid_path_remaining = True, True
        self.assertEqual("1 request (its submission and repairs did not pass the "
                         "check)", words(session))


class TheDocumentTests(retry_tests.RetryCase):
    """A2, F12: the files of Doc/Technical count for the LS read."""

    def move_pdfs(self) -> None:
        source = self.case.master / "Doc" / "Questionnaires"
        target = self.case.master / "Doc" / "Technical"
        target.mkdir(parents=True, exist_ok=True)
        for pdf in source.glob("*.pdf"):
            pdf.rename(target / pdf.name)

    def script(self) -> rf.RunScript:
        """A script whose find and read work with no Doc/Questionnaires
        file: the find shortlists age, and the read reads page 1 of the
        first listed document before it submits."""
        script = rf.RunScript()

        def find(opening):
            variables = [entry["variable"] for entry in opening["section_brief"]]
            return [("submit_section_find", {"questions": [], "shortlist": {
                name: ({"columns": ["age"], "question_ids": []} if name == "age"
                       else {"no_source": True, "reason": rf.NO_SOURCE})
                for name in variables}})]

        def read(opening):
            document = opening["documents"][0]["document_id"]
            return [("read_questionnaire_pages", {"document_id": document,
                                                  "pages": [1]}),
                    ("submit_questionnaire_extract", rf.extract(document))]

        def lstatus(opening):
            # CHANGED (2026-10-05, option B): the LS fill fills lstatus. Its
            # invented proposal cites the first question of the evidence,
            # because this survey lists no file of Doc/Questionnaires.
            document = opening["evidence"]["questions"][0]["document_id"]
            shared = dict(opening["shared_payload"])
            shared["questionnaires"] = {"documents": [{"id": document}]}
            return rf.lstatus_proposal({"shared_payload": shared})

        script.find, script.read = find, read
        script.proposals["lstatus"] = lstatus
        return script

    def test_a_survey_with_a_doc_technical_file_only_runs_the_read(self):
        self.move_pdfs()
        script = self.script()
        # CHANGED (2026-10-05, join with build D2a): one more "k". D2a adds
        # the hsize card to DEM after age, so DEM has six cards and the five
        # answers ran out at relationharm (the run paused with code 2). The
        # answers were "a", "k", "k", "k", "k". This is an input change only;
        # the assertions do not change.
        ask, lines, _held = self.answers("a", "k", "k", "k", "k", "k")
        self.assertEqual(0, section_run.run(self.survey, section="DEM",
                                            say=lines.append, ask=ask,
                                            runner_factory=script.factory))
        script = self.script()
        ask, lines, _held = self.answers()
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(section_run.REVIEW_PENDING, code, text)
        # CHANGED (2026-10-05, option B): the fill holds lstatus too. The
        # kinds do not change.
        self.assertEqual(["questionnaire_read_task", "section_fill_task"],
                         script.kinds())
        self.assertEqual(1, lstatus_fills(script))
        opening = script.sessions[0]["opening"]
        self.assertEqual(["Technical"], sorted({fact["folder"] for fact in
                                                 opening["documents"]}))
        self.assertNotIn("find gave no valid result", text)
        extract = json.loads(self.extract_file().read_text())["extract"]
        self.assertTrue(extract["questions"][0]["document_id"].startswith("technical-"))
        self.assertEqual((), self.failed("LS"))

    def extract_file(self) -> Path:
        """CHANGED (2026-10-05, option B): the extract of the LS payload."""
        return qx.extract_path(self.work, payload_builder.load_current_payload(
            self.survey, section="LS").revision)

    def test_a_survey_with_no_document_gets_a_true_reason_and_no_question(self):
        # CHANGED (2026-10-05, option B): with no document, the LS find is a
        # model find from the column index, as every other agent's find is.
        # The test asserted that LS got find_failed cards with the reason
        # NO_DOCUMENT, and that the retry question listed LS once a
        # Doc/Technical file came. The owner, 2026-10-04: "if no
        # questionnaire, then it should imply the route based on the
        # missing, or near missing responses". Now: one find and no read,
        # no NO_DOCUMENT line, the find of the script gives each LS variable
        # no_source, so each card is a no_source card, and the retry question
        # lists nothing (no find failed).
        for pdf in (self.case.master / "Doc" / "Questionnaires").glob("*.pdf"):
            pdf.unlink()
        script = self.script()
        # CHANGED (2026-10-05, join with build D2a): one more "k". D2a adds
        # the hsize card to DEM after age, so DEM has six cards and the five
        # answers ran out at relationharm (the run paused with code 2). The
        # answers were "a", "k", "k", "k", "k". This is an input change only;
        # the assertions do not change.
        ask, lines, _held = self.answers("a", "k", "k", "k", "k", "k")
        self.assertEqual(0, section_run.run(self.survey, section="DEM",
                                            say=lines.append, ask=ask,
                                            runner_factory=script.factory))
        script = self.script()
        ask, lines, _held = self.answers()
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(section_run.REVIEW_PENDING, code, text)
        self.assertNotIn("questionnaire_read_task", script.kinds())
        self.assertEqual(["section_find_task"], script.kinds())
        find = script.sessions[0]["opening"]
        self.assertEqual("LS", find["section"])
        self.assertIn("column_index", find)
        self.assertEqual(["minlaborage", "lstatus", "icls_v"],
                         [entry["variable"] for entry in find["section_brief"]])
        self.assertNotIn(qx.NO_DOCUMENT, text)
        for variable in ("minlaborage", "lstatus", "icls_v"):
            self.assertEqual("no_source", self.origin(variable, "LS"), variable)
        # No find failed, so the retry question does not list LS.
        self.assertEqual((), self.failed("LS"))

    @staticmethod
    def blank_pdf() -> bytes:
        """An invented blank one-page PDF."""
        import io  # noqa: PLC0415

        from pypdf import PdfWriter  # noqa: PLC0415

        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        buffer = io.BytesIO()
        writer.write(buffer)
        return buffer.getvalue()


class TheManifestCheckTests(LsCase):
    """A2, F33: the read opens its payload through the manifest check."""

    def test_a_changed_payload_file_stops_the_read_before_a_request(self):
        # CHANGED (2026-10-05, option B): the read runs for the LS payload.
        # It ran for the LAB payload of lstatus_pilot._load_or_build_payload.
        payload = section_run._load_or_build_payload(self.survey, section="LS")
        shared = Path(payload.shared_path)
        held = shared.read_bytes()
        shared.write_bytes(held.replace(b'"section"', b' "section"', 1))
        built = []
        with self.assertRaises(section_session.SectionSessionError):
            qx.read_or_load(self.survey, payload,
                            runner_factory=lambda *a, **k: built.append(1))
        self.assertEqual([], built)
        # The other direction: the file of the build reads.
        shared.write_bytes(held)
        script = rf.RunScript()
        extract = qx.read_or_load(self.survey, payload, runner_factory=script.factory,
                                  say=lambda _text: None)
        self.assertEqual(["Q1"], [item["id"] for item in extract["questions"]])
        self.assertEqual(["questionnaire_read_task"], script.kinds())


# ---------------------------------------------------------------------------
# A3: the lstatus card
# ---------------------------------------------------------------------------


def with_age_scope(proposal: dict, floor: int) -> dict:
    """The printed universe agecol >= floor, the shape of the GEO scope."""
    proposal = copy.deepcopy(proposal)
    proposal["sources"].append({"id": "agecol", "kind": "raw_answer",
                                "missing_codes": []})
    proposal["scope"]["applies_if"] = {"input": {"source_id": "agecol"},
                                       "operator": "ge", "value": floor}
    return proposal


class CardCase(unittest.TestCase):
    """The real executor, the real checker and the card of a few invented
    rows (the reproduction probe of the review, card-repro/probe)."""

    def card(self, proposal, before, approved, *answers):
        run = proposal_executor.execute_lstatus(proposal, before,
                                                approved_columns=approved)
        full = {**before, **approved}
        after = {**full, "lstatus": run.result.after["lstatus"]}
        report = checker_layer.check_result(
            "lstatus", full, after, proposal=proposal,
            context=context(len(run.result.after["lstatus"]),
                            approved_columns=sorted(approved)))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name) / "attempt-1"
        root.mkdir()
        review_tests.write_json(root / "task.json", {
            "schema_version": "1.0", "variable": "lstatus", "attempt_id": "attempt-1"})
        review_tests.write_json(root / "proposal.json", proposal)
        review_tests.write_json(root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": "lstatus",
            "proposal": review_tests.pointer(root / "proposal.json"),
            "validation": {"schema_valid": True, "references_valid": True},
            "accepted_at_utc": "2026-10-04T12:00:00+00:00"})
        prepared = runtime.PreparedProposal(
            proposal=proposal,
            validation={"schema_valid": True, "references_valid": True},
            rendered_block="*<_lstatus_>\n*</_lstatus_>\n",
            proposal_revision=review_tests.canonical_revision(proposal))
        checked = runtime.CheckedProposal(
            prepared=prepared, execution=run.result, report=report,
            checker_status=report["status"],
            checker_report_revision=review_tests.canonical_revision(report),
            result_revision=run.result.result_revision)
        review.persist_checked_attempt(root, checked, execution_display=run.display)
        screen, lines = review_tests.ProposalReviewTests.screen(*answers)
        if answers:
            decision = review.review_attempt(root, screen=screen)
        else:
            review.render_review(screen, root)
            decision = None
        return lines, report, decision, run

    @staticmethod
    def block(lines, label):
        """The lines of one card block, without the label column."""
        found, inside = [], False
        for line in lines:
            if line.startswith(label):
                inside = True
            elif inside and (line[:1].strip() or set(line) == {"-"}):
                break
            if inside:
                found.append(line[review.CARD_LABEL:])
        return found


class TheCardTests(CardCase):
    def test_what_comes_from_the_contract_and_the_universe_block_is_gone(self):
        # F25 and F26.
        proposal = with_age_scope(routed_proposal(), 15)
        proposal["status"] = "proposed"
        proposal["scope"]["reference_period"] = "the last 7 days"
        lines, _report, decision, _run = self.card(
            proposal, {"q1": [1, 2, 1, 2, 1], "q2": [1, 1, 1, 2, 1],
                       "agecol": [30, 40, 50, 20, 25]},
            {"age": [30, 40, 50, 20, 25], "minlaborage": [15] * 5}, "a")
        # CHANGED (2026-11-04, card spacing): the WHAT line wraps at 74
        # columns (review.BLOCK_TEXT_WIDTH), so the test reads the words of
        # the WHAT block. It asserted one line of 97 columns. Owner,
        # 2026-11-04: "Need more white space in that card. Its all packed
        # text."
        self.assertEqual(review._what_line("lstatus"),
                         " ".join(" ".join(self.block(lines, "WHAT")).split()))
        self.assertFalse(any(line.startswith("UNIVERSE") for line in lines))
        self.assertEqual("recall period  the last 7 days", self.block(lines, "LOGIC")[0])
        numbers = self.block(lines, "NUMBERS")
        self.assertEqual("universe       column agecol >= 15", numbers[0])
        self.assertEqual("labor-age rule missing when approved age < minlaborage "
                         "or blank: 0 people", numbers[2])
        self.assertIn("ok    lstatus approved", lines)
        self.assertEqual("approve", decision.decision)

    def test_skip_names_the_variable(self):
        proposal = routed_proposal()
        proposal["status"] = "proposed"
        lines, _report, decision, _run = self.card(
            proposal, {"q1": [1, 2, 1], "q2": [1, 1, 1]},
            {"age": [30, 40, 50], "minlaborage": [15] * 3}, "k")
        self.assertEqual("skip", decision.decision)
        self.assertIn("flag  lstatus skipped for now", lines)
        # The scope always keeps "everyone".
        self.assertEqual("universe       everyone", self.block(lines, "NUMBERS")[0])

    def test_a_low_coverage_and_a_missing_route_give_flags(self):
        # F19: one employment route only, and 4 of 5 eligible people have no
        # status. Before, the card read "Ready for your decision" with no
        # flag.
        proposal = routed_proposal()
        proposal["status"] = "proposed"
        proposal["construction"]["routes"] = proposal["construction"]["routes"][:1]
        # CHANGED (2026-11-14, lstatus residual): people 2 to 5 get blank
        # ages. With known ages, the residual gives them 3, and the
        # coverage is full. A blank age keeps the coverage low.
        lines, report, _decision, _run = self.card(
            proposal, {"q1": [1, 2, 2, 2, 2], "q2": [1, 1, 1, 1, 1]},
            {"age": [30, None, None, None, None], "minlaborage": [15] * 5})
        text = "\n".join(lines)
        self.assertIn("flag labor status for 1 of 5 eligible people (20.0%, below "
                      "95%)", text)
        self.assertIn("flag no route gives unemployed (2)", text)
        # The other direction: a route for each status and full coverage give
        # neither flag.
        both = routed_proposal()
        second = copy.deepcopy(both["construction"]["routes"][0])
        for test in ("when", "questionnaire_when"):
            second[test] = {"input": {"question_id": "Q1"}, "operator": "eq",
                            "value": 2}
        second["assign"]["value"] = 2
        both["construction"]["routes"].insert(1, second)
        lines, report, _decision, _run = self.card(
            both, {"q1": [1, 2, 1, 2, 1], "q2": [1, 1, 1, 2, 1]},
            {"age": [30, 40, 50, 20, 25], "minlaborage": [15] * 5})
        text = "\n".join(lines)
        self.assertNotIn("eligible people", text)
        coverage = [item for item in report["findings"]
                    if item["check"] == "eligible_coverage"][0]
        self.assertEqual("pass", coverage["status"])
        self.assertNotIn("no route gives unemployed", text)

    def test_the_route_table_counts_after_the_labor_age_rule(self):
        # F20: the printed universe agecol >= 10 and minlaborage 15. The
        # rule sets two routed people to missing. Before, the table said
        # "1 employed 4" under "Employed 2".
        proposal = with_age_scope(routed_proposal(), 10)
        proposal["status"] = "proposed"
        lines, _report, _decision, run = self.card(
            proposal, {"q1": [1, 1, 1, 2, 1, 1], "q2": [1, 1, 1, 1, 1, 1],
                       "agecol": [30, 12, 13, 40, 8, 60]},
            {"age": [30, 12, 13, 40, 8, 60], "minlaborage": [15] * 6})
        self.assertEqual({"status": "applied", "rows_set_missing": 2},
                         run.display["labor_age_gate"])
        numbers = [" ".join(line.split()) for line in self.block(lines, "NUMBERS")]
        self.assertIn("Employed 2 40.0%", numbers)
        # CHANGED (2026-10-08, the GLD column of the route table): each row
        # shows the GLD value after the result ("1 Employed", ". missing"), and
        # the header names "GLD lstatus". Owner, 2026-10-08: "tehre is the
        # route in numbers, but we need to also show how this maps to the GLD
        # variable", and "Yes".
        self.assertIn("1 employed 1 Employed 2", numbers)
        self.assertIn("- " + review.LABOR_AGE_ROW + " . missing 2", numbers)
        self.assertIn("labor-age rule missing when approved age < minlaborage or "
                      "blank: 2 people", numbers)
        # The rows of the table add up to the total of 6 rows.
        table = numbers[numbers.index("route result GLD lstatus people") + 1:]
        counts = [int(row.rsplit(" ", 1)[1].replace(",", "")) for row in table
                  if row and row.split(" ", 1)[0] in {"1", "2", "-"}]
        self.assertEqual(6, sum(counts))

    def test_a_result_saved_before_keeps_its_route_table(self):
        # The other direction of F20: a result with no marker counted the
        # routes before the rule, so the table adds no row of the rule.
        diagnostics = {
            "route_counts": [{"route": 1, "assigned_value": 1, "label": "Employed",
                              "rows": 4}],
            "labor_age_gate": {"status": "applied", "rows_set_missing": 2},
            "out_of_scope_rows": 1, "scope_unknown_rows": 0,
            "unresolved_route_rows": 0, "no_true_route_rows": 0, "unmapped_rows": 0}
        proposal = routed_proposal()
        old = [" ".join(line.split()) for line in review._route_table(proposal, diagnostics)]
        self.assertFalse(any(review.LABOR_AGE_ROW in line for line in old))
        new = [" ".join(line.split()) for line in review._route_table(
            proposal, {**diagnostics, review._AFTER_RULE: True})]
        # CHANGED (2026-10-08, the GLD column of the route table): each row
        # shows the GLD value after the result ("1 Employed", ". missing"), and
        # the header names "GLD lstatus". Owner, 2026-10-08: "tehre is the
        # route in numbers, but we need to also show how this maps to the GLD
        # variable", and "Yes".
        self.assertIn("- " + review.LABOR_AGE_ROW + " . missing 2", new)

    def comparison_proposal(self, alignment=True):
        proposal = with_age_scope(routed_proposal(), 15)
        proposal["status"] = "proposed"
        proposal["sources"].append({"id": "nso_status",
                                    "kind": "provided_classification",
                                    "missing_codes": []})
        proposal["preserve_and_compare"] = {
            "comparison": "requested", "preserved_names": [],
            "provided_source_ids": ["nso_status"], "reason": "Invented."}
        if alignment:
            proposal["preserve_and_compare"]["code_alignment"] = [
                {"source_id": "nso_status", "source_codes": [1], "target": 1},
                {"source_id": "nso_status", "source_codes": [3], "target": 3}]
        return proposal

    def test_the_comparison_counts_only_the_people_inside_the_universe(self):
        # F21: three invented people under 15 are outside the universe; one
        # of them has a provided status. Before, the comparison counted all
        # 8 rows, and that person was a disagreement.
        before = {"q1": [1, 2, 1, 1, 1, 1, 2, 1], "q2": [1, 1, 1, 1, 1, 1, 1, 1],
                  "agecol": [30, 40, 50, 20, 25, 5, 8, 11],
                  "nso_status": [1, 3, 1, 1, 1, 1, None, None]}
        lines, report, _decision, _run = self.card(
            self.comparison_proposal(), before,
            {"age": [30, 40, 50, 20, 25, 5, 8, 11], "minlaborage": [15] * 8})
        comparison = [item for item in report["findings"]
                      if item["check"] == "provided_comparison"][0]["metrics"]
        self.assertEqual((5, 5, 0),
                         (comparison["compared_rows"], comparison["agree_rows"],
                          comparison["disagree_rows"]))
        numbers = [" ".join(line.split()) for line in self.block(lines, "NUMBERS")]
        self.assertIn("agree 5", numbers)
        self.assertIn("disagree 0", numbers)
        # The other direction: with no scope state, every row is compared.
        metrics = checker_layer.provided_status_comparison(
            [1, None], {"nso_status": [1, 1]},
            {"nso_status": [{"source_codes": [1], "target": 1}]})
        self.assertEqual((2, 1), (metrics["compared_rows"], metrics["agree_rows"]))
        inside = checker_layer.provided_status_comparison(
            [1, None], {"nso_status": [1, 1]},
            {"nso_status": [{"source_codes": [1], "target": 1}]}, rows=[0])
        self.assertEqual((1, 1), (inside["compared_rows"], inside["agree_rows"]))

    def test_a_comparison_with_no_code_alignment_gives_a_flag(self):
        # F22: before, the card showed no comparison line and no flag.
        before = {"q1": [1, 2, 1, 2, 1], "q2": [1, 1, 1, 2, 1],
                  "agecol": [30, 40, 50, 20, 25], "nso_status": [1, 3, 1, 3, 1]}
        approved = {"age": [30, 40, 50, 20, 25], "minlaborage": [15] * 5}
        lines, _report, _decision, _run = self.card(
            self.comparison_proposal(alignment=False), before, approved)
        text = "\n".join(lines)
        self.assertIn("flag " + review.UNALIGNED_WORDS.format(names="nso_status"), text)
        # The other direction: an alignment gives the comparison and no flag.
        lines, _report, _decision, _run = self.card(
            self.comparison_proposal(), before, approved)
        text = "\n".join(lines)
        self.assertNotIn("no code alignment", text)
        self.assertIn("compared with  nso_status", text)

    def test_a_card_with_no_conversation_names_no_message(self):
        # F4, the other direction: the lstatus card of a session names no
        # message. The card of a conversation names it
        # (test_a_change_gives_a_revised_card_with_no_automatic_revision).
        proposal = routed_proposal()
        proposal["status"] = "proposed"
        lines, _report, _decision, _run = self.card(
            proposal, {"q1": [1, 2, 1], "q2": [1, 1, 1]},
            {"age": [30, 40, 50], "minlaborage": [15] * 3})
        self.assertFalse(any(review.SET_BY_YOU in line for line in lines))

    def test_the_marker_stays_out_of_the_model_inputs(self):
        # The openings of a model session keep their bytes: the marker of
        # the route counts is not in the diagnostics that a model gets.
        diagnostics = {"route_counts": [], review._AFTER_RULE: True}
        self.assertEqual({"route_counts": []}, review.model_diagnostics(diagnostics))
        self.assertIsNone(review.model_diagnostics(None))


class TheDriftTests(unittest.TestCase):
    def test_the_lstatus_strategies_are_the_executor_strategies(self):
        self.assertEqual(set(proposal_executor._SUPPORTED_STRATEGIES),
                         set(card_conversation.LSTATUS_STRATEGIES))

    def test_the_prompt_of_the_lstatus_talk_names_the_keys_of_the_schema(self):
        text = card_conversation.LSTATUS_TALK_PROMPT.read_text(encoding="utf-8")
        for key in ("questionnaire_when", "substitutes", "code_alignment",
                    "preserve_and_compare", "applies_if", "labor_universe"):
            self.assertIn(key, text)
        self.assertNotIn("\u2014", text)
