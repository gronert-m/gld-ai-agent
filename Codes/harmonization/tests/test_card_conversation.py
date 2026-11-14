"""The card conversation of [s] (build B4b, item 13).

Added (2026-10-01, B4b item 13). Owner, 2026-10-01: "lets just do A... then
that convesatoin agent can also revise the proposal". BUILD-PLAN.md section
8, item 7: the agent answers questions in text; a change goes through the
normal checks, and the new card comes back with its keys; an empty line
ends the conversation; each person message allows a fixed number of
requests, and the conversation stops after 3 requests with no progress.

The tests use the GEO section fixture of test_section_run.py and the
classification fixture of test_classification_run.py, by module import.
Every message, reply and value is invented. A scripted runner answers each
turn, so no model call and no network call happen. Each rule is tested in
both directions.
"""
from __future__ import annotations

import itertools
import json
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
import card_log  # noqa: E402
import code_built  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import run_common  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import test_card_agent as agent_tests  # noqa: E402
import test_classification_run as tc  # noqa: E402
import test_proposal_review as review_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_stored_compare as stc  # noqa: E402
import test_survey_run as survey_tests  # noqa: E402
import test_talk_compare as ttc  # noqa: E402
import test_weight_card as twc  # noqa: E402
import test_weight_rule as weight_tests  # noqa: E402
from transport_control import BudgetExceeded  # noqa: E402

NOTE = run_tests.NOTE
QUESTION = "Which column gives the region, and how many codes does it have?"
REPLY = "The column Region gives the region. It has 3 codes, each with a label."
LIMIT = session_limits.MAX_TALK_REQUESTS
STALLS = section_session.MAX_CONSECUTIVE_NO_PROGRESS
ASK = card_conversation.TALK_QUESTION
TALK = "card_conversation_task"
# The conversation rules of the prompt, so a factory can tell the session.
RULES = "This session is a conversation with the person"


class GatewayError(Exception):
    """The stand-in of a gateway error: an error with a status code."""

    def __init__(self, status: int = 500) -> None:
        super().__init__(f"Error code: {status}")
        self.status_code = status


class LoopRunner(run_tests.ScriptedRunner):
    """The runner of a conversation that repeats the turn of the script.

    CHECKER K11: the shared scripted runners make one request for each
    turn. This runner repeats the script while should_stop() is False and
    its count is below the limit of configure_limits, with one observer
    record for each request, as the transport does. A turn that the session
    stopped returns the transport text of a finished session. A request
    over the limit while should_stop() is False raises BudgetExceeded, as
    transport_control.RequestControl.begin_request does."""

    def __init__(self, script, dispatch, observer, names):
        super().__init__(script, dispatch, observer)
        self.names = names
        self.limit = None

    def configure_limits(self, *, max_requests, should_stop):
        self.should_stop = should_stop
        self.limit = self.record["requests"] + max_requests

    def run_turn(self, text, *, retry_text=None):
        opening = json.loads(text)
        self.record["openings"].append(opening)
        if self.record["opening"] is None:
            self.record["opening"] = opening
            self.record["kind"] = opening["message_type"]
            # CHANGED (2026-10-07, small [s] context): the column names of
            # the first message.
            self.names = list(opening.get("column_names") or self.names)
        while not self.should_stop():
            if self.record["requests"] >= self.limit:
                raise BudgetExceeded("the model request budget is spent")
            calls = self.script.loop_calls(self)
            self.record["requests"] += 1
            outcomes = []
            for name, arguments in calls:
                self.record["replies"].append(
                    json.loads(str(self.dispatch(name, arguments))))
                outcomes.append("dispatched")
            self.observer({"request_no": self.record["requests"],
                           "status": "completed", "input_tokens": 1000,
                           "output_tokens": 200,
                           "tool_calls": [name for name, _ in calls],
                           "outcomes": outcomes, "empty_reply": False,
                           "elapsed_seconds": 0.1})
        return card_conversation.FINISHED


class LoopScript(run_tests.Script):
    """The GEO script whose conversation runs on a LoopRunner.

    ``fresh`` True: each request reads a new set of profile columns (each
    one progress). False: each request reads the same column (no
    progress after the first)."""

    def __init__(self, *, fresh: bool):
        super().__init__()
        self.fresh = fresh
        self.sets = None

    def loop_calls(self, runner):
        if self.sets is None:
            self.sets = itertools.chain.from_iterable(
                itertools.combinations(runner.names, size)
                for size in range(1, len(runner.names) + 1))
        columns = list(next(self.sets)) if self.fresh else [runner.names[0]]
        return [("read_column_profiles", {"columns": columns})]

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        if RULES not in system:
            return super().factory(_provider, system, tools, dispatch,
                                   observer=observer)
        # CHANGED (2026-10-07, small [s] context): the runner takes the
        # column names from "column_names" of the first message
        # (LoopRunner.run_turn). They came from the enum of
        # read_column_profiles, which no longer lists the names. Owner,
        # 2026-10-06: "no thats fine... we need descriptions". The names
        # and their order are the same.
        return LoopRunner(self, dispatch, observer, [])


def no_talk(script):
    """A factory that refuses to build a conversation runner."""
    def factory(provider, system, tools, dispatch, *, observer=None):
        if RULES in system:
            raise AssertionError("a conversation runner was built")
        return run_tests.Script.factory(script, provider, system, tools, dispatch,
                                        observer=observer)
    return factory


class GeoConversationTests(unittest.TestCase):
    """Tests 1 to 9 of plan section 5.1.6 on the GEO run."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.work = self.case.work

    def run_geo(self, script, *answers):
        code, lines = self.case.front_door(script, *answers)
        return code, lines, "\n".join(lines)

    def attempts(self, variable):
        return sorted((self.work / "variables" / variable / "attempts").iterdir())

    def talks(self, script):
        return [item for item in script.sessions if item.get("kind") == TALK]

    def log_rows(self):
        rows = []
        for path in sorted((self.work / "request-log").glob("*.jsonl")):
            rows += [json.loads(line) for line in path.read_text().splitlines()]
        return rows

    # -- 1. a question ----------------------------------------------------

    def test_a_question_gets_a_reply_and_the_card_keeps_its_attempt(self):
        script = run_tests.Script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = REPLY
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, text)
        talks = self.talks(script)
        self.assertEqual(1, len(talks))
        self.assertEqual(1, talks[0]["requests"])
        self.assertEqual(QUESTION, talks[0]["opening"]["person_message"])
        # CHANGED (2026-10-02, the [s] conversation screen). Owner,
        # 2026-10-02: "in the spawn agent, can you change the color of the
        # 'Ask the agent a question ...' into someting else because i mix
        # that up with the response". The reply was one line with two spaces
        # of indent. It now comes under the label line "agent", and each
        # reply line starts with the bar "│ " (the plain screen).
        start = lines.index("  agent")
        self.assertEqual(["  agent", "  │ " + REPLY], lines[start:start + 2])
        self.assertNotIn("  " + REPLY, lines)
        # No new attempt: the first attempt stays current and is approved.
        attempts = self.attempts("subnatid1")
        self.assertEqual(1, len(attempts))
        self.assertEqual(attempts[0], self.case.current("subnatid1"))
        self.assertTrue((attempts[0] / proposal_review.APPROVAL_RECORD).is_file())
        self.assertFalse((attempts[0] / proposal_review.RETRY_RECORD).exists())
        # The card is shown once, and the key row comes back after the talk.
        # CHANGED (2026-10-02, card titles): the card title is "Geography
        # (GEO) 1/2 - subnatid1"; it was "GLD HARMONIZATION - TST_2024_LFS -
        # subnatid1". The survey box shows once, before the first card. Owner,
        # 2026-10-02: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every
        # variable? Because we just want that at the very first...".
        self.assertEqual(1, lines.count("Geography (GEO) 1/2 - subnatid1"))
        self.assertEqual(1, lines.count("GLD HARMONIZATION - TST_2024_LFS"))
        self.assertEqual(["subnatid1 > s", "subnatid1 > a"],
                         [line for line in lines if line.startswith("subnatid1 > ")])
        self.assertEqual([ASK + QUESTION, ASK],
                         [line for line in lines if line.startswith(ASK)])
        self.assertNotIn(card_conversation.REVISED, text)
        # The end line counts the request of the conversation.
        self.assertIn("GEO: 2 approved, 0 skipped, 0 unresolved, 0 open, "
                      "3 requests", text)

    def test_a_long_reply_shows_every_line(self):
        # CHANGED (2026-10-08): this test was
        # test_a_long_reply_shows_its_first_40_lines. It asserted the cap
        # REPLY_LINES == 40, no line 41 and "(5 more lines not shown)". The
        # owner asked "why is there a limit on wahts shown", so every line
        # of a reply shows and no count line comes.
        script = run_tests.Script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = "\n".join(f"Invented line {number}."
                                      for number in range(1, 46))
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-02, the [s] conversation screen): each reply line
        # starts with the bar "│ " (owner: "i mix that up with the
        # response").
        self.assertIn("  │ Invented line 40.", lines)
        self.assertIn("  │ Invented line 45.", lines)
        self.assertFalse(any("more lines not shown" in line for line in lines))
        # The other direction: a reply of 40 lines shows every line.
        case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        case.setUp()
        self.addCleanup(case.doCleanups)
        script = run_tests.Script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = "\n".join(f"Invented line {number}."
                                      for number in range(1, 41))
        code, lines = case.front_door(script, "yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        # CHANGED (2026-10-02, the [s] conversation screen): the bar.
        self.assertIn("  │ Invented line 40.", lines)
        self.assertFalse(any("more lines not shown" in line for line in lines))

    # -- 2. a change ------------------------------------------------------

    def test_a_change_gives_the_new_card_and_a_approves_it(self):
        script = run_tests.Script()
        code, lines, text = self.run_geo(script, "yes", "s", NOTE, "a", "a")
        self.assertEqual(0, code, text)
        first, revised = self.attempts("subnatid1")
        self.assertEqual(revised, self.case.current("subnatid1"))
        self.assertIn(card_conversation.REVISED, text)
        # CHANGED (2026-10-02, card titles): the revised card shows its title
        # again, but the survey box shows once in the command. The title was
        # "GLD HARMONIZATION - TST_2024_LFS - subnatid1". Owner, 2026-10-02:
        # "we just want that at the very first".
        self.assertEqual(2, lines.count("Geography (GEO) 1/2 - subnatid1"))
        self.assertEqual(1, lines.count("GLD HARMONIZATION - TST_2024_LFS"))
        self.assertTrue((revised / proposal_review.APPROVAL_RECORD).is_file())
        for name in proposal_review.DECISION_RECORDS:
            self.assertFalse((first / name).exists(), name)
        task = json.loads((revised / "task.json").read_text())
        self.assertEqual("card-conversation", task["agent"])
        self.assertEqual(first.name, task["conversation_of"])
        self.assertEqual(NOTE, task["human_review_feedback"])
        self.assertIn("-GEO-talk-", revised.name)
        self.assertTrue(revised.name.endswith("-subnatid1"))
        # The request log: one row of the agent card-conversation, with the
        # attempt id and the variable that the request submitted (item 27).
        # CHANGED (2026-10-08, no word triggers): the talk starts in question
        # mode, so the request of the question session (its request_change)
        # comes first: two rows. The test asserted one row; the row of the
        # change session keeps every assertion, and the row of the question
        # session names another attempt.
        # CHANGED (2026-10-27, the card agent): one session, so one row
        # again. The test asserted two rows, the first of the question
        # session. Owner, 2026-10-26: "Yes please" (one session).
        talk_rows = [row for row in self.log_rows()
                     if row["agent"] == "card-conversation"]
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. It was 1 row. Both rows
        # name the new attempt.
        self.assertEqual(2, len(talk_rows))
        self.assertEqual(revised.name, talk_rows[0]["attempt_id"])
        self.assertEqual(revised.name, talk_rows[1]["attempt_id"])
        self.assertEqual(["subnatid1"], talk_rows[0]["variables"])
        self.assertNotIn("last_request_notice", talk_rows[0])

    # -- 3. an empty first line -------------------------------------------

    def test_an_empty_first_line_builds_no_runner(self):
        script = run_tests.Script()
        script.factory = no_talk(script)
        code, lines, text = self.run_geo(script, "yes", "s", "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual([], self.talks(script))
        self.assertEqual(["subnatid1 > s", "subnatid1 > a"],
                         [line for line in lines if line.startswith("subnatid1 > ")])
        self.assertIn("subnatid1 approved", text)
        self.assertIn("2 requests", text)

    # -- 4. the request limit ---------------------------------------------

    def test_each_message_stops_at_its_request_limit(self):
        script = LoopScript(fresh=True)
        code, lines, text = self.run_geo(script, "yes", "s", "Read the profiles.",
                                         "Read more profiles.", "", "a", "a")
        self.assertEqual(0, code, text)
        talks = self.talks(script)
        self.assertEqual(1, len(talks))
        # REFRESH G5: the counts come from the constant (10 and 20 today).
        self.assertEqual(2 * LIMIT, talks[0]["requests"])
        line = f"The agent used the {LIMIT} requests of this message."
        self.assertEqual(2, sum(line in item for item in lines))
        self.assertNotIn("with no progress", text)
        self.assertEqual(2 * LIMIT, len([row for row in self.log_rows()
                                         if row["agent"] == "card-conversation"]))
        self.assertIn(f"{2 + 2 * LIMIT} requests", text)
        self.assertEqual(1, len(self.attempts("subnatid1")))

    # -- 5. no progress ---------------------------------------------------

    def test_a_message_stops_after_three_requests_with_no_progress(self):
        script = LoopScript(fresh=False)
        code, lines, text = self.run_geo(script, "yes", "s", "Read the profile.",
                                         "", "a", "a")
        self.assertEqual(0, code, text)
        talks = self.talks(script)
        # One new read, then STALLS repeats.
        self.assertEqual(1 + STALLS, talks[0]["requests"])
        self.assertIn(f"The agent stopped after {STALLS} requests with no progress.",
                      text)
        self.assertNotIn("requests of this message", text)

    # -- 6. a failed turn -------------------------------------------------

    def test_a_gateway_error_ends_the_talk_and_the_run_goes_on(self):
        script = run_tests.Script()

        def fail(opening, first):
            raise GatewayError(500)

        script.talk_with = fail
        code, lines, text = self.run_geo(script, "yes", "s", NOTE, "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn("The conversation stopped: the gateway gave HTTP 500.", text)
        self.assertEqual(["subnatid1 > s", "subnatid1 > a"],
                         [line for line in lines if line.startswith("subnatid1 > ")])
        self.assertEqual(1, len(self.attempts("subnatid1")))
        self.assertIn("subnatid1 approved", text)
        # The other direction: another error names its type only.
        case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        case.setUp()
        self.addCleanup(case.doCleanups)
        script = run_tests.Script()

        def broken(opening, first):
            raise ValueError("an invented fault")

        script.talk_with = broken
        code, lines = case.front_door(script, "yes", "s", NOTE, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("The conversation stopped: ValueError.", text)
        self.assertNotIn("an invented fault", text)

    # -- 7. a long message ------------------------------------------------

    def test_a_message_of_4001_characters_goes_to_the_agent(self):
        # CHANGED (2026-10-27, the card agent): this test was
        # test_a_message_of_4001_characters_gets_one_line_and_no_request. It
        # asserted the line "A message holds at most 4,000 characters." and
        # no session. The owner removed the cap: "Don't add a check on what
        # I'm saying." Now the message goes to the agent in full, and the
        # line never comes. test_card_agent.py sends 5,000 characters.
        # CHANGED (2026-10-27, check audit): the number of the old cap is a
        # literal, because card_conversation.MAX_MESSAGE_CHARS is gone.
        script = run_tests.Script()
        script.talk_with = lambda opening, first: []
        long = "x" * (4000 + 1)
        code, lines, text = self.run_geo(script, "yes", "s", long, "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertNotIn("A message holds at most", text)
        self.assertEqual(long, self.talks(script)[0]["opening"]["person_message"])
        # The other direction: 4,000 characters is a message.
        case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        case.setUp()
        self.addCleanup(case.doCleanups)
        script = run_tests.Script()
        script.talk_with = lambda opening, first: []
        exact = "y" * 4000
        code, lines = case.front_door(script, "yes", "s", exact, "", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        talks = [item for item in script.sessions if item.get("kind") == TALK]
        self.assertEqual(exact, talks[0]["opening"]["person_message"])

    # -- 8. a revision that the gate refuses twice -------------------------

    def test_a_refused_submission_and_a_worse_repair_save_nothing(self):
        # CHANGED (2026-10-08, no word triggers): NOTE opened change mode by
        # its words. Now the agent of question mode calls request_change
        # first, and the test reads the change session (the last
        # conversation). It read the first conversation. No assertion
        # changed.
        script = run_tests.Script()

        def turns(opening, first):
            if first.get("mode") == "question":
                return [run_tests.CHANGE_REQUEST]
            if opening["message_type"] == TALK:
                proposal = geo.subnatid1_recode()
                proposal["construction"]["strategy"] = "invented_strategy"
                return [("submit_variable_proposal",
                         {"variable": "subnatid1", "proposal": proposal})]
            record = run_tests.change_talks(script)[-1]
            base = record["replies"][0]["base_revision"]
            return [("repair_variable_proposal", {
                "variable": "subnatid1", "base_revision": base,
                "patch": [{"op": "remove", "path": "/sources"},
                          {"op": "remove", "path": "/evidence"},
                          {"op": "replace", "path": "/status",
                           "value": "invented_status"}]})]

        script.talk_with = turns
        code, lines, text = self.run_geo(script, "yes", "s", NOTE,
                                         "Repair it.", "", "a", "a")
        self.assertEqual(0, code, text)
        record = run_tests.change_talks(script)[0]
        # CHANGED (2026-10-27, the card agent): each message starts the
        # draft of the slot again, so the repair of the second message finds
        # no draft and is refused. It was "repair_failed" (the second repair
        # of the budget of one submission and two repairs, which the talk no
        # longer has). Nothing is saved, as before. Owner, 2026-10-26: "Yes
        # please" (one session).
        self.assertEqual(["repair_required", "refused"],
                         [reply["status"] for reply in record["replies"]])
        # CHANGED (2026-11-12, patch of the card proposal): the card has a
        # proposal, so the repair tool of the talk also takes a patch of it
        # (base_revision 0). A revision of a draft of an earlier message is
        # now stale, and the refusal names the revision of the card. It was
        # "There is no invalid submitted draft to repair." The status, the
        # saved attempts and the card do not change. Owner, 2026-11-12: "Ok
        # so lets add the patch thing".
        self.assertEqual(section_session.proposal_transport.STALE_PATCH.format(
            named=f"revision {record['replies'][0]['base_revision']}", held=""),
            record["replies"][1]["reason"])
        self.assertEqual(1, len(self.attempts("subnatid1")))
        self.assertNotIn(card_conversation.REVISED, text)
        self.assertEqual(["subnatid1 > s", "subnatid1 > a"],
                         [line for line in lines if line.startswith("subnatid1 > ")])
        self.assertIn("subnatid1 approved", text)

    # -- 9. no respondent value -------------------------------------------

    def test_the_opening_holds_the_card_and_no_respondent_value(self):
        script = run_tests.Script()
        # The invented column respondent_name holds the planted text values
        # "Alice" and "Bob". The find shortlists it for subnatid1, so its
        # profile is in the evidence.

        def find(opening):
            found = geo.good_find(opening["questionnaires"][0]["document_id"])
            found["shortlist"]["subnatid1"]["columns"].append("respondent_name")
            return [("submit_section_find", found)]

        script.find_calls = find
        # CHANGED (2026-10-07, small [s] context): the question opens
        # question mode, and NOTE then opens change mode with the full
        # context. Before, the question opened the full context, and the
        # test checked that opening only. The checks of the full opening
        # (the card, the evidence with respondent_name, the parts and the
        # request limit) now run on the change opening, and the question
        # opening gets the same checks of its own parts. No value check
        # changed. Owner, 2026-10-06: "yes, we need to fix that [s] code".
        # CHANGED (2026-10-08, no word triggers): NOTE opened change mode by
        # its words. Now the agent of question mode calls request_change for
        # NOTE. This is an input change only; no assertion changed.
        # CHANGED (2026-10-27, the card agent): QUESTION gets a reply in
        # text and NOTE submits, in one session. This is an input change.
        script.talk_with = lambda opening, first: (
            [("submit_variable_proposal", {"variable": "subnatid1",
                                           "proposal": geo.subnatid1_recode()})]
            if (opening.get("person_message") or opening.get("text")) == NOTE
            else [])
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, NOTE,
                                         "a", "a")
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-27, the card agent): one session holds both
        # messages, so the test reads its opening and its second message.
        # It read two openings: the short opening of question mode (keys
        # message_type, agent, section, mode, column_names, documents,
        # runtime, card, person_message) and the change opening with
        # earlier_messages. The opening now ends with person_message and
        # person_message_number, and the second message holds its number.
        # The value checks are the same. Owner, 2026-10-26: "Yes please".
        (talk,) = self.talks(script)
        opening = talk["opening"]
        self.assertEqual("card-conversation", opening["agent"])
        self.assertEqual(QUESTION, opening["person_message"])
        self.assertEqual(1, opening["person_message_number"])
        self.assertEqual("subnatid1", opening["card"]["variable"])
        self.assertIn("respondent_name", opening["column_names"])
        self.assertIn("respondent_name", [column["variable"] for column
                                          in opening["evidence"]["columns"]])
        # CHANGED (2026-11-14, card procedure): each message of the person
        # has the key "reminder", the short note of the card procedure. The
        # key list and the later message had no "reminder".
        self.assertEqual(["message_type", "agent", "section", "shared_payload",
                          "tasks", "runtime", "column_names", "evidence", "card",
                          "person_message", "person_message_number",
                          "reminder"],
                         list(opening))
        self.assertEqual(LIMIT, opening["runtime"]["request_limit"])
        later = talk["openings"][1]
        self.assertEqual({"message_type": "person_message", "number": 2,
                          "text": NOTE,
                          "reminder": card_conversation.REMINDER_NOTE}, later)
        for sent in (json.dumps(opening), json.dumps(later)):
            for value in ("Alice", "Bob"):
                self.assertNotIn(value, sent)
        for value in ("Alice", "Bob"):
            self.assertNotIn(value, text)
            for path in self.work.rglob("*"):
                if path.is_file():
                    self.assertNotIn(value.encode(), path.read_bytes(), str(path))


def named_answers(answers):
    """A key answer for each prompt by its first word, as
    test_classification_run.policy gives them, with no limit on the printed
    lines (the SUR agent prints more than 200). A prompt with no answer left
    gets [k]; more than 100 prompts fail the test."""
    queues = {name: list(items) for name, items in answers.items()}
    lines: list[str] = []
    asked: list[str] = []

    def ask(prompt):
        # CHANGED (2026-10-26, the end of the run): Enter at the question of
        # a review after the last card, so the run goes on to its end.
        if prompt.startswith(section_run.REVIEW_QUESTION):
            lines.append(prompt)
            return ""
        name = prompt.split(" ")[0]
        asked.append(name)
        if len(asked) > 100:
            raise AssertionError("The run asked too many questions.")
        queue = queues.get(name)
        answer = queue.pop(0) if queue else "k"
        lines.append(prompt + answer)
        return answer

    return ask, lines, asked


class GuardTests(unittest.TestCase):
    """Test 10 of plan section 5.1.6: the cards that code rules decide keep
    the note (CHECKER K2), and the broad fallback card opens a
    conversation."""

    def case(self, name):
        case = getattr(tc, name.split(".")[0])(methodName=name.split(".")[1])
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def test_s_on_the_isco_1968_occup_card_opens_the_talk(self):
        # CHANGED (2026-10-20, the derivation fallback): the test was
        # test_s_on_the_isco_1968_occup_card_keeps_the_note. It asserted the
        # note question ("What"), no talk, and a second cannot_run card from
        # a new derivation. Code cannot derive occup for ISCO-68, and the
        # agent gave no occup proposal here, so the card is the unresolved
        # card of the derivation fallback (origin derive_refused), and [s]
        # opens the talk. The card does not change, and no second card from
        # code is written. Owner, 2026-10-20, issue 2: "Yes".
        case = self.case("TheOccupationRunTests.test_isco_1968_gives_the_unresolved_card")
        case.script.proposals["occup_isco"] = lambda opening: tc.occupation_codes(
            opening, revision="isco_1968")
        case.script.talk_with = lambda opening, first: []
        with mock.patch.object(code_built, "version_rule",
                               lambda *_args, **_kwargs: code_built.VersionChoice(
                                   "isco_1968", "isco_1968", "invented basis", None)):
            code, text, asked = case.run_agent("OCC", {
                "occup_isco": ["a"], "isco_version": ["a"], "occup": ["s", "k"],
                "Ask": [NOTE, ""]})
        self.assertEqual("done", code, text)
        self.assertIn("Ask", asked)
        self.assertNotIn("What", asked)
        self.assertEqual(1, case.script.kinds().count(TALK))
        attempts = sorted((case.work / "variables" / "occup" / "attempts").iterdir())
        origins = [json.loads((path / "task.json").read_text()).get("origin")
                   for path in attempts]
        self.assertEqual(0, origins.count("cannot_run"))
        self.assertEqual(1, origins.count(section_run.DERIVE_REFUSED))
        self.assertEqual(section_run.DERIVE_REFUSED, case.task("occup")["origin"])

    def test_s_on_a_find_failed_card_whose_parent_waits_opens_the_talk(self):
        # Decision D3 with CHECKER K2: the icls_v card of a failed LS read
        # is a find_failed card, and its parent lstatus has no approval (it
        # waits for minlaborage).
        # CHANGED (2026-11-14, [s] on every card): [s] opens the talk with
        # the wait. The test asserted the note question, no talk and the
        # "waits for lstatus" card from the [s] path. An empty line ends the
        # talk before [k].
        case = survey_tests.LaborStatusAgentTests(
            methodName="test_a_failed_read_gives_find_failed_cards_and_no_fill")
        case.setUp()
        self.addCleanup(case.doCleanups)
        script = rf.RunScript()
        script.read_fail = True
        script.talk_with = lambda opening, first: []
        # CHANGED (2026-10-27, check audit): Enter ("") skips the retry
        # question of the failed read first. Owner, 2026-10-26: "Stop being
        # so anal".
        code, lines, held = case.run_ls(script, "", "k", "k", "s", NOTE, "", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertNotIn("What should the agent change? " + NOTE, lines)
        self.assertEqual(["questionnaire_read_task", TALK], script.kinds())
        opening = [item["opening"] for item in script.sessions
                   if item.get("kind") == TALK][0]
        self.assertEqual(("icls_v", ["lstatus"]),
                         (opening["card"]["variable"], opening["waits_for"]["parents"]))

    def test_s_on_a_keys_unclear_card_opens_the_talk(self):
        # CHANGED (2026-11-14, [s] on every card): the keys_unclear card of
        # hhid (no unique-id-findings.json in the fixture) opens the talk.
        # The test asserted the note question and one small fill with the
        # note. The other direction: no fill runs with the message.
        case = self.case(
            "TheIndustryRunTests.test_a_skipped_detailed_code_gives_the_broad_fallback")
        case.script.talk_with = lambda opening, first: []
        ask, lines, asked = named_answers({"hhid": ["s", "k"], "Ask": [NOTE, ""]})
        code = section_run.run_agent(case.survey, "SUR",
                                     screen=plan_page.Screen(say=lines.append, ask=ask),
                                     state=case.state,
                                     runner_factory=case.script.factory)
        text = "\n".join(lines)
        self.assertEqual("done", code, text)
        self.assertEqual(["hhid", "Ask", "Ask", "hhid"],
                         [name for name in asked if name in ("hhid", "What", "Ask")])
        self.assertIn(TALK, case.script.kinds())
        fills = [item["opening"] for item in case.script.sessions
                 if item.get("kind") == "section_fill_task"]
        self.assertNotIn(NOTE, [opening.get("human_review_feedback")
                                for opening in fills])

    def test_s_on_the_broad_fallback_card_opens_a_conversation(self):
        case = self.case(
            "TheIndustryRunTests.test_a_skipped_detailed_code_gives_the_broad_fallback")
        code, text, asked = case.run_agent("IND", {
            "industrycat_isic": ["k"], "industrycat10": ["s", "a"],
            "Ask": [NOTE]})
        self.assertEqual("done", code, text)
        self.assertNotIn("What", asked)
        # CHANGED (2026-10-08, no word triggers): a question session whose
        # agent calls request_change comes before the change session, so
        # two conversations; the test asserted one.
        # CHANGED (2026-10-27, the card agent): one session again, so one
        # conversation. Owner, 2026-10-26: "Yes please" (one session).
        self.assertEqual(1, case.script.kinds().count(TALK))
        self.assertIn(card_conversation.REVISED, text)
        self.assertIn("industrycat10 approved", text)
        task = case.task("industrycat10")
        self.assertEqual("card-conversation", task["agent"])
        self.assertIsNone(task.get("origin"))
        self.assertIn("broad fallback: no detailed code", case.card(text, "industrycat10"))


class TheWeightConversationTests(unittest.TestCase):
    """CHECKER K7: a weight conversation gets the weight rule facts of the
    fill, through the same payload checks (section_session.fill_inputs)."""

    def test_the_weight_conversation_has_the_weight_rule_of_the_fill(self):
        case = weight_tests.TheCardTests(
            methodName="test_an_annual_weight_gives_its_rule_line")
        case.setUp()
        self.addCleanup(case.doCleanups)
        weight_tests.write_benchmarks(case.work, {"SP.POP.TOTL": 5.25})
        _card, text, script = case.run_sur(
            lambda opening: twc.weight_retained(),
            "k", "k", "k", "k", "k", "k", "s", NOTE, "a", "k", "k")
        self.assertIn(card_conversation.REVISED, text)
        self.assertIn("weight approved", text)
        fill = next(item for item in script.sessions
                    if item.get("kind") == "section_fill_task")
        # CHANGED (2026-10-08, no word triggers): the change session is the
        # conversation with no mode; the question session comes first and
        # holds no evidence. The test read the first conversation.
        talk = next(item for item in script.sessions if item.get("kind") == TALK
                    and "mode" not in item["opening"])
        rule = talk["opening"]["evidence"]["weight_rule"]
        self.assertEqual(fill["opening"]["evidence"]["weight_rule"], rule)
        self.assertEqual("annual", rule["weight"]["verdict"])
        # The other direction: the GEO conversation has no weight rule.
        case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        case.setUp()
        self.addCleanup(case.doCleanups)
        script = run_tests.Script()
        code, lines = case.front_door(script, "yes", "s", NOTE, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        talk = run_tests.change_talks(script)[0]
        self.assertNotIn("weight_rule", talk["opening"]["evidence"])

    def test_the_fill_and_the_talk_run_the_same_payload_checks(self):
        with mock.patch.object(section_session, "fill_inputs",
                               side_effect=section_session.SectionSessionError(
                                   "invented payload fault")) as checks:
            case = run_tests.SectionRunTests(
                methodName="test_yes_runs_find_fill_and_two_cards")
            case.setUp()
            self.addCleanup(case.doCleanups)
            payload = None
            with self.assertRaisesRegex(section_session.SectionSessionError,
                                        "invented payload fault"):
                section_session.run_section_fill(
                    case.survey, payload, section="GEO", variables=["subnatid1"],
                    find=geo.good_find())
            self.assertEqual(1, checks.call_count)
            screen_lines: list[str] = []
            answers = iter(["A question."])
            screen = plan_page.Screen(say=screen_lines.append,
                                      ask=lambda _prompt: next(answers))
            self.assertFalse(card_conversation.talk(
                case.survey, payload, variable="subnatid1",
                card_attempt=case.survey / "invented-attempt", section="GEO",
                find=geo.good_find(), column_loader=None,
                runner_factory=run_tests.refuse, screen=screen, status=None))
            self.assertEqual(2, checks.call_count)
            self.assertIn("FAIL  The conversation stopped: SectionSessionError.",
                          screen_lines)


class ReviewCallbackTests(unittest.TestCase):
    """Test 11 of plan section 5.1.6 and the card facts, on the lstatus
    review fixture of test_proposal_review.py."""

    def setUp(self):
        self.case = review_tests.ProposalReviewTests(
            methodName="test_a_review_card_approves_on_a_with_the_acknowledgement")
        self.case.setUp()
        self.addCleanup(self.case.tearDown)
        self.root = self.case.root

    def test_s_with_a_callback_opens_it_and_saves_no_retry(self):
        proposal_review.persist_checked_attempt(self.root, self.case.checked("fail"))
        calls = []
        outcomes = iter([False, True])

        def converse(root):
            calls.append(root)
            return next(outcomes)

        screen, lines = self.case.screen("s", "s")
        decision = proposal_review.review_attempt(self.root, screen=screen,
                                                  converse=converse)
        self.assertEqual("revised", decision.decision)
        self.assertIsNone(decision.path)
        self.assertEqual([self.root, self.root], calls)
        self.assertFalse((self.root / proposal_review.RETRY_RECORD).exists())
        self.assertFalse(any(line.startswith("What should the agent change?")
                             for line in lines))
        # The key row comes back after False: two key prompts.
        self.assertEqual(2, sum(line.startswith("lstatus > ") for line in lines))

    def test_s_with_no_callback_keeps_the_note_and_the_retry(self):
        proposal_review.persist_checked_attempt(self.root, self.case.checked("fail"))
        screen, lines = self.case.screen("s", "Look at the invented route.")
        decision = proposal_review.review_attempt(self.root, screen=screen)
        self.assertEqual("retry", decision.decision)
        self.assertTrue((self.root / proposal_review.RETRY_RECORD).is_file())
        self.assertIn("What should the agent change? Look at the invented route.",
                      lines)

    def test_a_card_built_by_code_never_calls_the_callback(self):
        # CHANGED (2026-10-27, the card agent marks): a card from code calls
        # the talk that the run gives it, so the value or the rule of the
        # person wins over the result of code. The test
        # asserted that the callback never ran and that CODE_BUILT_NO_SPAWN
        # showed. With no callback the line still shows (the other
        # direction below, and test_card_agent_marks.TheReviewKeyTests).
        # Owner, 2026-10-26: "I'm responsible for harmonization, not you."
        proposal_review.persist_checked_attempt(self.root, self.case.checked("pass"))
        task = json.loads((self.root / "task.json").read_text())
        task["origin"] = proposal_review.CODE_BUILT
        review_tests.write_json(self.root / "task.json", task)
        calls = []

        def converse(root):
            calls.append(root)
            return False

        screen, lines = self.case.screen("s", "k")
        decision = proposal_review.review_attempt(self.root, screen=screen,
                                                  converse=converse)
        self.assertEqual("skip", decision.decision)
        self.assertEqual([self.root], calls)
        self.assertNotIn(proposal_review.CODE_BUILT_NO_SPAWN, " ".join(lines))
        screen, lines = self.case.screen("s", "k")
        root = self.root
        # The other direction: no callback, so the line of before.
        (root / proposal_review.SKIP_RECORD).unlink()
        decision = proposal_review.review_attempt(root, screen=screen)
        self.assertEqual("skip", decision.decision)
        self.assertIn(proposal_review.CODE_BUILT_NO_SPAWN, " ".join(lines))

    def test_the_card_facts_hold_the_findings_and_no_value(self):
        proposal_review.persist_checked_attempt(self.root, self.case.checked("fail"))
        facts = proposal_review.conversation_facts(self.root)
        self.assertEqual("lstatus", facts["variable"])
        self.assertIsNone(facts["origin"])
        self.assertIsNone(facts["reason"])
        self.assertEqual("fail", facts["checker_status"])
        self.assertEqual([{"check": "eligible_coverage", "status": "fail",
                           "message": "One route still needs a person to review it.",
                           "metrics": {"affected_rows": 1}}],
                         facts["checker_findings"])
        self.assertEqual(self.case.proposal, facts["proposal"])
        self.assertIsNotNone(facts["result_summary"])
        self.assertNotIn("SECRET", json.dumps(facts))
        # The other direction: a card with no result gives None for the
        # result and the checker.
        (self.root / proposal_review.CHECKER_RECORD).unlink()
        (self.root / proposal_review.RESULT_RECORD).unlink()
        (self.root / proposal_review.RENDERED_BLOCK).unlink()
        facts = proposal_review.conversation_facts(self.root)
        self.assertEqual(self.case.proposal, facts["proposal"])
        for key in ("result_summary", "diagnostics", "checker_status",
                    "checker_findings"):
            self.assertIsNone(facts[key], key)


class TheLimitTests(unittest.TestCase):
    def test_the_conversation_limit_is_the_session_limit(self):
        # Item 26 and decision B4b-D22: one constant for every session.
        self.assertEqual(session_limits.MAX_SESSION_REQUESTS,
                         session_limits.MAX_TALK_REQUESTS)
        self.assertEqual(session_limits.MAX_TALK_REQUESTS,
                         card_conversation.CardConversation.REQUEST_LIMIT)
        self.assertFalse(card_conversation.CardConversation.LAST_REQUEST_NOTICE)
        self.assertTrue(section_session.SectionFillSession.LAST_REQUEST_NOTICE)

    def test_the_prompt_holds_the_fill_rules_and_the_conversation_rules(self):
        text = card_conversation.TALK_PROMPT.read_text(encoding="utf-8")
        self.assertIn(RULES, text)
        self.assertIn("`runtime.request_limit`", text)
        self.assertNotIn(str(LIMIT), text)
        self.assertIn("Never write a respondent value", text)

    def test_reply_lines_fold_and_drop_the_finished_text(self):
        self.assertEqual([], card_conversation.reply_lines(card_conversation.FINISHED))
        lines = card_conversation.reply_lines("First line.\n\nSecond\x1b[31m line.\n")
        self.assertEqual(["First line.", "", "Second [31m line."], lines)
        long = card_conversation.reply_lines("word " * 100)
        self.assertTrue(all(len(line) <= proposal_review.LINE_LIMIT - 4
                            for line in long))
        self.assertGreater(len(long), 1)


# ---------------------------------------------------------------------------
# the first message of the chat of the general agent (2026-11-02)
# ---------------------------------------------------------------------------

FIRST = "Put Gamma in its own code."
EARLIER = "Which codes does Region have?"
EARLIER_REPLY = "Region has 3 codes, each with a value label."


class TheFirstMessageTests(agent_tests.AgentCase):
    """Added (2026-11-02, the general agent): talk() with the message that
    the person typed in the chat of the general agent. Owner, 2026-11-02:
    "lets add the general harmonizaton agent, with lots of capabilities, to
    edit do fies and go back to previous cards". Every message, reply and
    code is invented."""

    def setUp(self):
        super().setUp()
        card_conversation._RECENT.clear()
        self.addCleanup(card_conversation._RECENT.clear)

    def card(self, *, unresolved=False):
        """The current subnatid1 card after one GEO run with no talk."""
        script = agent_tests.AgentScript()
        if unresolved:
            script.no_source = {"subnatid1"}
        code, lines, text = self.run_geo(script, "yes", "k" if unresolved else "a", "a")
        self.assertEqual(0, code, text)
        return self.case.current("subnatid1")

    def talk_on(self, card, script, *answers, **options):
        lines: list[str] = []
        asked: list[str] = []
        held = list(answers)

        def ask(prompt):
            asked.append(prompt)
            answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        screen = plan_page.Screen(say=lines.append, ask=ask)
        payload = self.case.payload()
        with mock.patch.object(card_conversation, "KEYS", lambda: None):
            changed = card_conversation.talk(
                self.case.survey, payload, variable="subnatid1", card_attempt=card,
                section="GEO", find=None, column_loader=run_common._column_loader(payload),
                runner_factory=script.factory, screen=screen, status=None, **options)
        return changed, lines, asked

    def person_messages(self):
        events = [json.loads(line) for line in
                  (self.work / card_log.LOG_NAME).read_text().splitlines()]
        return [event["payload"]["text"] for event in events
                if event["variable"] == "subnatid1" and event["event"] == "person_message"]

    def test_22_the_first_message_goes_at_once_and_the_card_log_has_it(self):
        card = self.card()
        script = agent_tests.AgentScript()
        changed, lines, asked = self.talk_on(
            card, script, "", first_message=FIRST,
            earlier_messages=[{"at": "2026-11-02", "text": EARLIER, "reply": EARLIER_REPLY}])
        self.assertFalse(changed)
        (talk,) = agent_tests.talks(script)
        opening = talk["opening"]
        self.assertEqual(FIRST, opening["person_message"])
        # (W) No chat box before the first turn: the only question comes
        # after the reply, and the dim line of the start comes first.
        self.assertEqual([card_conversation.TALK_QUESTION], asked)
        self.assertLess(lines.index(card_conversation.RESOLVE_LINE),
                        lines.index(card_conversation.TALK_QUESTION))
        self.assertEqual([EARLIER, FIRST], self.person_messages())
        # (C) With no first message the talk asks first and sends nothing.
        script = agent_tests.AgentScript()
        changed, lines, asked = self.talk_on(card, script, "")
        self.assertFalse(changed)
        self.assertEqual([], agent_tests.talks(script))
        self.assertEqual([card_conversation.TALK_QUESTION], asked)
        self.assertNotIn(card_conversation.RESOLVE_LINE, lines)
        self.assertEqual([EARLIER, FIRST], self.person_messages())

    def test_23_the_earlier_messages_get_the_next_numbers_after_the_card(self):
        card = self.card()
        card_conversation._RECENT[card_conversation._recent_key(
            self.case.survey, "subnatid1")] = [
            {"number": 1, "at": "2026-11-01", "person_message": "An earlier question.",
             "reply": "An earlier reply."},
            {"number": 2, "at": "2026-11-01", "person_message": "Another question.",
             "reply": "Another reply."}]
        script = agent_tests.AgentScript()
        self.talk_on(card, script, "", first_message=FIRST,
                     earlier_messages=[{"at": "2026-11-02", "text": EARLIER,
                                        "reply": EARLIER_REPLY}])
        opening = agent_tests.talks(script)[0]["opening"]
        self.assertEqual([1, 2, 3], [turn["number"] for turn in opening["earlier_messages"]])
        self.assertEqual((EARLIER, EARLIER_REPLY),
                         (opening["earlier_messages"][2]["person_message"],
                          opening["earlier_messages"][2]["reply"]))
        self.assertEqual(4, opening["person_message_number"])
        # The turns of this talk go on for a later [s] on the card.
        recent = card_conversation._RECENT[card_conversation._recent_key(
            self.case.survey, "subnatid1")]
        self.assertEqual([1, 2, 3, 4], [turn["number"] for turn in recent])

    def test_24_on_an_unresolved_card_the_first_message_takes_the_resolve_turn(self):
        card = self.card(unresolved=True)
        script = agent_tests.AgentScript()
        changed, lines, asked = self.talk_on(card, script, "", first_message=FIRST)
        (talk,) = agent_tests.talks(script)
        self.assertEqual(FIRST, talk["opening"]["person_message"])
        self.assertNotIn("resolve", talk["opening"])
        self.assertEqual(1, lines.count(card_conversation.RESOLVE_LINE))
        self.assertNotIn(card_conversation.RESOLVE_KEPT, " ".join(lines))
        # (W) With no first message the resolve turn comes as before.
        script = agent_tests.AgentScript()
        changed, lines, asked = self.talk_on(card, script, "")
        (talk,) = agent_tests.talks(script)
        self.assertIn("resolve", talk["opening"])
        self.assertNotIn("person_message", talk["opening"])
        self.assertIn(card_conversation.RESOLVE_KEPT, " ".join(lines))

    def test_25_the_card_agent_keeps_its_limit_for_each_message(self):
        card = self.card()

        def reads(opening, first, runner):
            names = list(first.get("column_names") or [])
            sets = itertools.chain.from_iterable(
                itertools.combinations(names, size) for size in range(1, len(names) + 1))
            return [(None, [("read_column_profiles", {"columns": list(columns)})])
                    for columns in itertools.islice(sets, LIMIT + 5)]

        script = agent_tests.AgentScript({FIRST: reads})
        changed, lines, asked = self.talk_on(card, script, "", first_message=FIRST)
        (talk,) = agent_tests.talks(script)
        self.assertEqual(LIMIT, talk["requests"])
        self.assertEqual(10, LIMIT)
        self.assertIn(card_conversation.LIMIT_LINE.format(limit=LIMIT), " ".join(lines))
        self.assertEqual(LIMIT, card_conversation.CardConversation._request_limit(
            object.__new__(card_conversation.CardConversation)))


# Added (2026-11-14, change result): after the runtime accepts a change, the
# talk sends one more request with the new result that code computed. The
# card loop runs the new attempt and refreshes the stored COMPARE rows first.
# Every value is INVENTED.
CHANGE_RESULT = "change_result"


def kinds_of(script):
    return [opening.get("message_type") for item in script.sessions
            if item.get("kind") == TALK for opening in item["openings"]]


class TheChangeResultTests(unittest.TestCase):
    # The setup and the run of test_stored_compare, with its INVENTED WDI
    # series. The class does not inherit them, so the tests of that file do
    # not run twice.
    setUp = stc.TheConversationTests.setUp
    run_geo = stc.TheConversationTests.run_geo

    def test_26_after_an_accepted_change_the_agent_reads_the_new_rows(self):
        # An attempt that code first reads after the change has the values
        # of the revision, as in test_talk_compare.
        before: set[str] = set()
        changed: list[bool] = []

        def values(_survey, _payload, root, **_kwargs):
            if not changed:
                before.add(str(root))
            revised = str(root) not in before
            return lambda: list(ttc.REVISED if revised else stc.URBAN)

        patch = mock.patch.object(stc.bt, "card_values", values)
        patch.start()
        self.addCleanup(patch.stop)
        offered: list[tuple[str, set[str]]] = []
        script_of = {}
        real = stc.run_tests.Script

        def keep(*args, **kwargs):
            script = real(*args, **kwargs)
            factory = script.factory

            def watch(provider, system, tools, dispatch, *, observer=None):
                runner = factory(provider, system, tools, dispatch, observer=observer)
                turn = runner.run_turn

                def run_turn(text, *, retry_text=None):
                    offered.append((json.loads(text)["message_type"],
                                    {tool["name"] for tool in tools}))
                    return turn(text, retry_text=retry_text)

                runner.run_turn = run_turn
                return runner

            script.factory = watch
            script_of["script"] = script
            return script

        def talk_with(opening, _first):
            asked = opening.get("person_message") or opening.get("text")
            if asked == ttc.CHANGE:
                changed.append(True)
                return [("submit_variable_proposal",
                         {"variable": "urban", "proposal": geo.urban_recode()})]
            return []

        with mock.patch.object(stc.run_tests, "Script", keep):
            code, lines, _kinds = self.run_geo(ttc.CHANGE, "s", ttc.QUESTION,
                                               talk_with=talk_with)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        script = script_of["script"]
        talks = [item for item in script.sessions if item.get("kind") == TALK]
        # One request after the change, in the session of the change. The
        # next talk on the new card has no such request.
        self.assertEqual([TALK, CHANGE_RESULT],
                         [opening["message_type"] for opening in talks[0]["openings"]])
        self.assertEqual([TALK], [opening["message_type"]
                                  for opening in talks[1]["openings"]])
        result = talks[0]["openings"][1]["result"]
        old, new = stc.URBAN_SHARE, round(100 * 20 / 66, 1)
        self.assertTrue(any(f"{new}" in line for line in result["compare"]), result)
        self.assertFalse(any(f"{old}" in line for line in result["compare"]), result)
        self.assertIn("result_summary", result)
        # The request offers no tool that changes the proposal.
        first_tools = dict(offered)[TALK]
        check_tools = dict(offered)[CHANGE_RESULT]
        self.assertIn(card_conversation.SUBMIT_TOOL, first_tools)
        self.assertTrue(check_tools)
        self.assertFalse(check_tools & card_conversation.CHECK_BLOCKED, check_tools)
        # The reply shows after the talk and before the new card.
        revised = text.index(card_conversation.REVISED)
        reply = text.index(script.check_reply)
        self.assertLess(revised, reply)
        self.assertLess(reply, text.index(stc.run_tests.TITLES["urban"], revised))
        # The card log records the reply, after the accepted revision.
        events = [event["event"] for event in card_log.read_events(
            card_log.log_path(self.case.survey)) if event.get("variable") == "urban"]
        self.assertEqual(["revision_accepted", "agent_reply"],
                         events[events.index("revision_accepted"):][:2])

    def test_27_no_extra_request_when_the_change_is_refused_or_the_talk_ends(self):
        script = run_tests.Script()

        def turns(opening, _first):
            if opening["message_type"] != TALK:
                return []
            proposal = geo.subnatid1_recode()
            proposal["construction"]["strategy"] = "invented_strategy"
            return [("submit_variable_proposal",
                     {"variable": "subnatid1", "proposal": proposal})]

        script.talk_with = turns
        case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        case.setUp()
        self.addCleanup(case.doCleanups)
        code, lines = case.front_door(script, "yes", "s", NOTE, "", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([TALK], kinds_of(script))
        self.assertNotIn(card_conversation.REVISED, text)
        self.assertNotIn(script.check_reply, text)

    def test_28_with_no_request_left_one_line_and_no_request(self):
        script = run_tests.Script()
        case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        case.setUp()
        self.addCleanup(case.doCleanups)
        with mock.patch.object(card_conversation, "MAX_TALK_REQUESTS", 1):
            code, lines = case.front_door(script, "yes", "s", NOTE, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn(card_conversation.REVISED, text)
        self.assertEqual([TALK], kinds_of(script))
        self.assertEqual(1, text.count(card_conversation.CHECK_NO_REQUEST))


if __name__ == "__main__":
    unittest.main()
