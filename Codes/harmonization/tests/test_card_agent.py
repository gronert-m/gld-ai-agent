"""The card agent of [s]: one session that reads, answers and revises.

Added (2026-10-27, the card agent). Owner, 2026-10-26: "When I have a
variable card agent, should be something like you, not like a, you know,
it's such a stiff agent." He said "Yes please" to the list of the design
(gld-designs/card-agent/DESIGN.md, sections 2 and 5): one session with no
modes; short status lines while the agent works; on an unresolved card [s]
resolves it; judgment calls are flags; the agent never ends with "ask me to
add it". These are the tests of sections 9.3 (one session) and 9.4 (the
guards that stay) of the design.

The tests use the GEO section run of test_section_run.py by module import.
Every message, reply, column and value is invented. A scripted runner
answers each request, so no model call and no network call happen. Each
rule is tested in both directions.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools  # noqa: E402
import card_conversation  # noqa: E402
import card_log  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import proposal_transport  # noqa: E402
import readiness_chat  # noqa: E402
import run_common  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import stored_compare  # noqa: E402
import theme  # noqa: E402
import test_compare_requests as compare_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402
from transport_control import BudgetExceeded  # noqa: E402

TALK = "card_conversation_task"
# The conversation rules of the prompt, so a factory can tell the session.
RULES = "This session is a conversation with the person"
SUBMIT = proposal_transport.TOOL_NAME
REPAIR = proposal_transport.REPAIR_TOOL_NAME
LIMIT = session_limits.MAX_TALK_REQUESTS
STALLS = section_session.MAX_CONSECUTIVE_NO_PROGRESS
QUESTION = "Which column gives the region, and how many codes does it have?"
BOTH = ("Why is code 3 Gamma? Also map it with the labels of the dataset.")
CHANGE = "Use the region labels of the dataset."
SECOND = "Try again with the labels."
REPLY = "The column Region gives the region. It has 3 codes."
# The reply field of a submit call: the answer and one bullet for each change.
WORDS = ("Region has 3 codes, each with a value label.\n\n"
         "- I mapped code 3 to its label Gamma.\n"
         "- I kept codes 1 and 2 as they were.")
REASON = "The person asked for the labels of the dataset."
# An invented respondent value: a text of one person in a planted column.
PLANTED = "Zelda Quill"


def talks(script) -> list[dict]:
    return [item for item in script.sessions if item.get("kind") == TALK]


def submit(proposal=None, **extra) -> tuple[str, dict]:
    return (SUBMIT, {"variable": "subnatid1",
                     "proposal": proposal or geo.subnatid1_recode(), **extra})


def broken() -> dict:
    """A subnatid1 proposal that the schema check refuses (a repairable
    fault): an invented strategy."""
    proposal = geo.subnatid1_recode()
    proposal["construction"]["strategy"] = "invented_strategy"
    return proposal


def repair(base: int, patch: list) -> tuple[str, dict]:
    return (REPAIR, {"variable": "subnatid1", "base_revision": base,
                     "patch": patch})


class AgentRunner(run_tests.ScriptedRunner):
    """The runner of the talk: each turn makes the requests of its plan.

    ``script.plan(opening, first, runner)`` gives the requests of one turn:
    a list of (line, calls), where ``line`` is the own line of the agent
    before the calls (or None) and ``calls`` the tool calls of the request.
    A plan entry can be a function of the runner, for a call that reads an
    earlier reply. The runner stops when the session says so, and it
    raises BudgetExceeded above the limit, as the transport does. It has
    set_interim, so the interim hook of the session reaches it."""

    def __init__(self, script, dispatch, observer):
        super().__init__(script, dispatch, observer)
        self.interim = None
        self.limit = None
        self.record["interim"] = []

    def set_interim(self, hook):
        """The hook of the session. A script with no interim hook (a
        runner that cannot give the own line) keeps none."""
        if not self.script.interim_hook:
            return False
        self.interim = hook
        return True

    def configure_limits(self, *, max_requests, should_stop):
        self.should_stop = should_stop
        self.limit = self.record["requests"] + max_requests

    def run_turn(self, text, *, retry_text=None):
        opening = json.loads(text)
        self.record["openings"].append(opening)
        if self.record["opening"] is None:
            self.record["opening"] = opening
            self.record["kind"] = opening["message_type"]
        first = self.record["opening"]
        for entry in self.script.plan(opening, first, self):
            if self.should_stop():
                return card_conversation.FINISHED
            if self.record["requests"] >= self.limit:
                raise BudgetExceeded("the model request budget is spent")
            if callable(entry):
                entry = entry(self)
            line, calls = entry
            if line and self.interim is not None:
                self.record["interim"].append(line)
                self.interim(line)
            self.record["requests"] += 1
            for name, arguments in calls:
                self.record["replies"].append(
                    json.loads(str(self.dispatch(name, arguments))))
            self.observer({"request_no": self.record["requests"],
                           "status": "completed", "input_tokens": 1000,
                           "output_tokens": 200,
                           "tool_calls": [name for name, _ in calls],
                           "outcomes": ["dispatched"] * len(calls),
                           "empty_reply": False, "elapsed_seconds": 0.1})
        return self.script.talk_reply


class AgentScript(run_tests.Script):
    """The GEO script whose talk runs on an AgentRunner. ``plans`` maps the
    text of a message (or "resolve") to its plan; a missing message gets
    one request with no call."""

    def __init__(self, plans=None, *, interim=True):
        super().__init__()
        self.plans = dict(plans or {})
        self.interim_hook = interim
        self.talk_reply = REPLY
        self.systems: list[str] = []
        self.tools: list[list[str]] = []

    def plan(self, opening, first, runner):
        if "resolve" in opening:
            key = "resolve"
        else:
            key = opening.get("person_message") or opening.get("text")
        found = self.plans.get(key)
        if callable(found):
            found = found(opening, first, runner)
        return list(found) if found is not None else [(None, [])]

    def factory(self, provider, system, tools, dispatch, *, observer=None):
        if RULES not in system:
            return super().factory(provider, system, tools, dispatch,
                                   observer=observer)
        self.systems.append(system)
        self.tools.append([tool["name"] for tool in tools])
        return AgentRunner(self, dispatch, observer)


class AgentCase(unittest.TestCase):
    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.work = self.case.work

    def run_geo(self, script, *answers):
        with mock.patch.object(card_conversation, "KEYS", lambda: None):
            code, lines = self.case.front_door(script, *answers)
        return code, lines, "\n".join(lines)

    def attempts(self, variable="subnatid1"):
        return sorted((self.work / "variables" / variable / "attempts").iterdir())

    def payload_sha(self) -> str:
        shared = json.loads(Path(self.case.payload().shared_path).read_text())
        return section_session._payload_artifact_sha256(shared, "shared payload")


# ---------------------------------------------------------------------------
# 9.3 one session
# ---------------------------------------------------------------------------


class TheOneSessionTests(AgentCase):
    def test_a_question_and_a_change_in_one_message_revise_the_card_in_one_turn(self):
        # 9.3 item 1. (W) One session, one opening, one prompt with no
        # card-question.md, and the accepted revision in the same turn.
        script = AgentScript({BOTH: [
            ("Reading the profile of Region", [("read_column_profiles",
                                                 {"columns": ["Region"]})]),
            (None, [submit(reply=WORDS, reason_for_change=REASON)])]})
        code, lines, text = self.run_geo(script, "yes", "s", BOTH, "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = talks(script)
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. It was 1 opening.
        self.assertEqual(2, len(talk["openings"]))
        self.assertEqual(card_conversation.CHANGE_RESULT,
                         talk["openings"][-1]["message_type"])
        self.assertEqual(1, len(script.systems))
        prompt = card_conversation.TALK_PROMPT.read_text(encoding="utf-8")
        self.assertIn(prompt.splitlines()[0], script.systems[0])
        self.assertFalse((card_conversation.HERE / "prompts" / "card-question.md")
                         .exists())
        self.assertNotIn("request_change", script.tools[0])
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. It was 2 requests.
        self.assertEqual(3, talk["requests"])
        self.assertEqual("accepted", talk["replies"][-1]["status"])
        first, revised = self.attempts()
        self.assertEqual(revised, self.case.current("subnatid1"))
        self.assertIn(card_conversation.REVISED, text)
        self.assertIn("subnatid1 approved", text)
        task = json.loads((revised / "task.json").read_text())
        self.assertEqual(BOTH, task["human_review_feedback"])

    def test_a_question_only_gets_a_text_reply_and_the_card_stays(self):
        # 9.3 item 2. (C) A question with no change: the card stays.
        script = AgentScript({QUESTION: [(None, [("read_column_profiles",
                                                   {"columns": ["Region"]})])]})
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn("  │ " + REPLY, lines)
        self.assertNotIn(card_conversation.REVISED, text)
        self.assertEqual(1, len(self.attempts()))
        self.assertIn("subnatid1 approved", text)

    def test_a_refused_submission_and_a_new_one_in_the_next_message(self):
        # 9.3 item 3. (W) The budget starts again at each message: the
        # second message submits again, and the runtime accepts it.
        script = AgentScript({
            CHANGE: [(None, [submit(broken())])],
            SECOND: [(None, [submit()])]})
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, SECOND,
                                         "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = talks(script)
        self.assertEqual(["repair_required", "accepted"],
                         [reply["status"] for reply in talk["replies"]])
        self.assertIn(card_conversation.REVISED, text)

    # CHANGED (2026-10-27, check audit): the fill has no budget of one
    # submission and two repairs either. The test was
    # test_the_fill_keeps_its_budget_and_the_talk_has_none, and it asserted
    # that a fill slot (talk_budget False) whose submission and two repairs
    # are used has no path left. Now every slot with a waiting draft has a
    # path, and the progress rule decides. Owner, 2026-10-26: "Stop being so
    # anal."
    def test_no_slot_has_a_budget_and_the_progress_rule_counts_the_errors(self):
        slot = object.__new__(section_session.VariableAgentSession)
        slot.accepted_persisted = False
        slot.request_audit_failed = False
        slot.submission_attempted = True
        slot.repair_attempts = 2
        slot._error_counts = [3, 3, 3]
        slot._talk_lowest = None
        slot._talk_faults = set()
        slot.draft = type("Draft", (), {"has_draft": True, "is_valid": False})()
        slot._refresh_valid_path()
        self.assertFalse(slot.no_valid_path_remaining)
        self.assertTrue(slot._repair_allowed())
        self.assertFalse(hasattr(slot, "talk_budget"))

        def failure(count, *locations):
            slot._error_counts.append(count)
            return slot._failure_progress(type("Error", (), {"locations": locations})())

        # The first failure, a lower count and the same count at a new place
        # are progress. The same count at the same place, and a higher
        # count, are no progress.
        self.assertTrue(failure(40, "/a"))
        self.assertTrue(failure(39, "/a"))
        self.assertTrue(failure(39, "/b"))
        self.assertFalse(failure(39, "/a"))
        self.assertFalse(failure(41, "/c"))
        self.assertTrue(failure(1, "/c"))
        # A closed audit closes the slot.
        slot.request_audit_failed = True
        slot._refresh_valid_path()
        self.assertTrue(slot.no_valid_path_remaining)

    def test_three_failed_repairs_with_the_same_fault_stop_the_message(self):
        # 9.3 item 4. (C) A submission with a fault, then repairs that keep
        # the same fault: the third request with no progress stops the
        # message with STALL_LINE, and nothing is saved.
        def same_fault(runner):
            base = runner.record["replies"][-1]["base_revision"]
            return (None, [repair(base, [{"op": "replace", "path": "/status",
                                          "value": "proposed"}])])

        script = AgentScript({CHANGE: [(None, [submit(broken())]),
                                       same_fault, same_fault, same_fault,
                                       same_fault, same_fault]})
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = talks(script)
        self.assertEqual(1 + STALLS, talk["requests"])
        self.assertEqual(["repair_required"] * (1 + STALLS),
                         [reply["status"] for reply in talk["replies"]])
        self.assertIn(card_conversation.STALL_LINE.format(stalls=STALLS), text)
        self.assertEqual(1, len(self.attempts()))

    def test_a_repair_that_meets_a_new_fault_counts_as_progress(self):
        # 9.3 item 4, the other direction. (W) Each repair meets a fault at
        # a new location, so the message does not stall. The last repair
        # fixes the proposal, and the runtime accepts it.
        def new_fault(path):
            def entry(runner):
                base = runner.record["replies"][-1]["base_revision"]
                return (None, [repair(base, [
                    {"op": "replace", "path": "/construction/strategy",
                     "value": "recode_or_standardize"},
                    {"op": "replace", "path": path, "value": "invented"}])])
            return entry

        def fixed(runner):
            base = runner.record["replies"][-1]["base_revision"]
            return (None, [repair(base, [
                {"op": "replace", "path": "/construction/strategy",
                 "value": "recode_or_standardize"},
                {"op": "replace", "path": "/status", "value": "proposed"},
                {"op": "replace", "path": "/construction/unmapped",
                 "value": "missing_and_flag"}])])

        script = AgentScript({CHANGE: [(None, [submit(broken())]),
                                       new_fault("/status"),
                                       new_fault("/construction/unmapped"),
                                       fixed]})
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = talks(script)
        self.assertNotIn(card_conversation.STALL_LINE.format(stalls=STALLS), text)
        self.assertEqual("accepted", talk["replies"][-1]["status"])
        self.assertIn(card_conversation.REVISED, text)

    def test_the_reply_shows_after_acceptance_then_the_revised_line(self):
        # 9.3 item 6. (W) The words of the submit call show after the
        # acceptance, then REVISED.
        script = AgentScript({CHANGE: [(None, [submit(reply=WORDS)])]})
        script.talk_reply = card_conversation.FINISHED
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn("  │ - I mapped code 3 to its label Gamma.", lines)
        self.assertLess(text.index("I mapped code 3"),
                        text.index(card_conversation.REVISED))
        self.assertIn("ok    " + card_conversation.REVISED, lines)

    def test_with_no_reply_code_shows_the_reason_and_the_new_limitations(self):
        # 9.3 item 6, the other direction. (C) With no reply and no text,
        # code shows the reason and each new limitation as bullets.
        proposal = geo.subnatid1_recode()
        proposal["limitations"] = [{
            "affected_refs": ["Region"],
            "issue": "Code 3 has no printed option, so the label comes from "
                     "the dataset.",
            "needed_evidence": "The printed options of the region question."}]
        script = AgentScript({CHANGE: [(None, [submit(
            proposal, reason_for_change=REASON)])]})
        script.talk_reply = card_conversation.FINISHED
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "a", "a")
        self.assertEqual(0, code, text)
        bullet = theme.GLYPH_SETS["plain"]["bullet"]
        self.assertIn(f"  {bullet} {REASON}", lines)
        self.assertTrue(any(line.startswith(f"  {bullet} Code 3 has no printed")
                            for line in lines), text)
        self.assertLess(text.index(REASON), text.index(card_conversation.REVISED))

    def test_the_next_s_on_the_card_gets_the_earlier_turns(self):
        # 9.3 item 8. (W) The second talk on subnatid1 in the same run gets
        # the turns of the first talk, with their numbers.
        script = AgentScript({CHANGE: [(None, [submit()])]})
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "s",
                                         QUESTION, "", "a", "a")
        self.assertEqual(0, code, text)
        first, second = talks(script)
        self.assertNotIn("earlier_messages", first["opening"])
        earlier = second["opening"]["earlier_messages"]
        self.assertEqual([{"number": 1, "person_message": CHANGE,
                           "reply": REPLY}], earlier)
        self.assertEqual(2, second["opening"]["person_message_number"])

    def test_the_opening_has_the_person_line_first_and_the_payload_hash(self):
        # 9.3 item 10. (W) The talk opening puts PERSON_LINE first, and the
        # accepted proposal keeps the hash of the payload file.
        script = AgentScript({CHANGE: [(None, [submit()])]})
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = talks(script)
        opening = talk["opening"]
        instructions = opening["tasks"]["variables"][0]["instructions"]
        self.assertEqual(card_conversation.PERSON_LINE, instructions[0])
        self.assertIn(card_conversation.TALK_RULE, opening["runtime"]["rules"])
        self.assertNotIn(card_conversation.FILL_RULE, opening["runtime"]["rules"])
        revised = self.case.current("subnatid1")
        proposal = json.loads((revised / "proposal.json").read_text())
        self.assertEqual(self.payload_sha(), proposal["shared_payload_sha256"])
        # (C) The payload file keeps its instructions: no PERSON_LINE, and
        # the fill keeps FILL_RULE.
        task = json.loads(Path(self.case.payload().task_paths["subnatid1"])
                          .read_text())
        self.assertNotIn(card_conversation.PERSON_LINE, task["instructions"])
        fill = next(item for item in script.sessions
                    if item.get("kind") == "section_fill_task")
        self.assertIn(card_conversation.FILL_RULE, fill["opening"]["runtime"]["rules"])


# ---------------------------------------------------------------------------
# 9.3 item 5: the status lines
# ---------------------------------------------------------------------------


class TheStatusLineTests(AgentCase):
    def test_a_page_read_and_a_cross_tab_print_their_status_lines(self):
        # (W) With no own line of the agent, code prints one status line
        # for each tool call under the label "agent".
        def plan(opening, first, runner):
            document = opening["shared_payload"]["questionnaires"]["documents"][1]
            return [(None, [("read_questionnaire_pages",
                             {"document_id": document["id"], "pages": [1]}),
                            (section_session.CROSSTAB_TOOL,
                             {"columns": ["Region", "Urban_Rural"]})])]

        script = AgentScript({QUESTION: plan}, interim=False)
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, text)
        start = lines.index("  agent")
        self.assertEqual(["  agent", "  Reading Labor Form.pdf, page 1",
                          "  Running a cross-tab of Region by Urban_Rural",
                          "  │ " + REPLY], lines[start:start + 4])
        # The label shows once: the reply comes under the status lines.
        self.assertEqual(1, lines.count("  agent"))

    def test_the_own_line_of_the_agent_shows_in_place_of_the_lines_of_code(self):
        # (C) With the interim hook, the own line of the agent shows, and
        # the lines of code of that request do not.
        line = "Checking the region codes against the dataset labels"
        script = AgentScript({QUESTION: [(line, [
            (section_session.CROSSTAB_TOOL, {"columns": ["Region", "Urban_Rural"]})])]})
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn("  " + line, lines)
        self.assertNotIn("  Running a cross-tab of Region by Urban_Rural", lines)
        self.assertEqual([line], talks(script)[0]["interim"])

    def test_the_status_lines_are_dim_and_the_fill_keeps_its_words(self):
        # (W) On a styled screen the notice of the live line is dim at 4
        # spaces. (C) The default notice is the plain line of before, and the
        # live line of the fill keeps its own words.
        stream = fx.Capture(tty=True)
        with mock.patch.dict(os.environ, {"GLD_GLYPHS": "unicode"}):
            screen = plan_page.Screen(stream=stream, ask=lambda _p: "",
                                      clock=lambda: fx.CLOCK)
        screen.styled = True
        live = run_common._LiveLine(screen)
        live.tell(notice="Running a cross-tab of Region by Urban_Rural",
                  notice_style="dim", notice_indent=4)
        live.tell(notice="A plain notice.")
        text = stream.getvalue()
        self.assertIn("    " + theme.paint("dim", "Running a cross-tab of Region "
                                            "by Urban_Rural"), text)
        self.assertIn("  A plain notice.", text)
        self.assertNotIn(theme.paint("dim", "A plain notice."), text)
        session = object.__new__(section_session.SectionFillSession)
        session.profiles = type("P", (), {"names": ["Region", "Urban_Rural"]})()
        session.crosstab = None
        self.assertEqual("cross-tabulating Region × Urban_Rural",
                         session._action_words(section_session.CROSSTAB_TOOL,
                                               {"columns": ["Region", "Urban_Rural"]}))

    def test_the_status_words_name_no_value(self):
        # (C) A name that is no column and a page text never reach a status
        # line: the words name columns, documents and pages only.
        talk = object.__new__(card_conversation.CardConversation)
        talk.profiles = type("P", (), {"names": ["Region", "age"]})()
        talk.crosstab = None
        talk._document_names = {"doc-1": "LFS questionnaire.pdf"}
        self.assertEqual("Reading LFS questionnaire.pdf, page 12",
                         talk.status_words("read_questionnaire_pages",
                                           {"document_id": "doc-1", "pages": [12]}))
        self.assertEqual("Running a cross-tab of Region by age",
                         talk.status_words(section_session.CROSSTAB_TOOL,
                                           {"columns": ["Region", "age"]}))
        self.assertEqual("Running a cross-tab of Region",
                         talk.status_words(section_session.CROSSTAB_TOOL,
                                           {"columns": ["Region", PLANTED]}))
        self.assertEqual("Searching a document",
                         talk.status_words(section_session.FILE_TOOL,
                                           {"document_id": "x", "search": PLANTED}))
        self.assertEqual("Submitting the revised proposal",
                         talk.status_words(SUBMIT, {}))
        self.assertEqual("Running a calculation",
                         talk.status_words(section_session.CALC_TOOL,
                                           {"code": f"print('{PLANTED}')"}))


# ---------------------------------------------------------------------------
# 9.3 item 7: the resolve turn of an unresolved card
# ---------------------------------------------------------------------------


class TheResolveTurnTests(AgentCase):
    def test_an_empty_enter_in_the_first_box_starts_the_resolve_turn(self):
        # (W) No typed message: the opening holds ``resolve`` and no
        # person_message, and an accepted proposal returns the card.
        # CHANGED (2026-11-12, chat box first): [s] opens the chat box
        # first, so the answers hold one more "" (the Enter in the empty
        # first box), and the test has a new name. It was
        # test_s_on_an_unresolved_card_starts_the_resolve_turn_at_once, with
        # no answer between "s" and "a". The test also asserts the first
        # box and its place before RESOLVE_LINE. Every other check is as
        # before. Owner, 2026-11-12: "it doesnt let me ask a question... it
        # just auto-prompts for me".
        script = AgentScript({"resolve": [(None, [submit()])]})
        script.no_source = {"subnatid1"}
        code, lines, text = self.run_geo(script, "yes", "s", "", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = talks(script)
        opening = talk["opening"]
        self.assertNotIn("person_message", opening)
        self.assertNotIn("person_message_number", opening)
        self.assertIn(geo.NO_SOURCE_REASON, opening["resolve"]["issues"])
        self.assertIn(card_conversation.RESOLVE_LINE, text)
        self.assertEqual(1, lines.count(card_conversation.RESOLVE_QUESTION))
        self.assertLess(lines.index(card_conversation.RESOLVE_QUESTION),
                        next(number for number, line in enumerate(lines)
                             if card_conversation.RESOLVE_LINE in line))
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. It was 1 request.
        self.assertEqual(2, talk["requests"])
        self.assertIn(card_conversation.REVISED, text)
        self.assertNotIn(card_conversation.TALK_QUESTION, text)
        revised = self.case.current("subnatid1")
        task = json.loads((revised / "task.json").read_text())
        self.assertNotIn("human_review_feedback", task)
        self.assertIn("subnatid1 approved", text)
        # The card log has no person_message for the resolve turn, and the
        # reason of the revision is RESOLVE_REASON from the agent.
        events = [json.loads(line) for line in
                  (self.work / card_log.LOG_NAME).read_text().splitlines()
                  if json.loads(line)["variable"] == "subnatid1"]
        kinds = [event["event"] for event in events]
        self.assertNotIn("person_message", kinds)
        accepted = next(event for event in events
                        if event["event"] == "revision_accepted")
        self.assertEqual((card_log.RESOLVE_REASON, "agent"),
                         (accepted["payload"]["reason_for_change"],
                          accepted["payload"]["reason_source"]))

    def test_a_mark_of_the_person_in_the_resolve_turn_is_refused(self):
        # (C) The resolve turn has no person, so a person_instruction item
        # is a repairable fault, and nothing is saved with the mark.
        proposal = geo.subnatid1_recode()
        proposal["evidence"].append({"id": "person-1", "kind": "person_instruction",
                                     "reference": "message 1", "page": None,
                                     "quote": None})
        proposal["construction"]["evidence_refs"] = ["e1", "person-1"]
        script = AgentScript({"resolve": [(None, [submit(proposal)])]})
        script.no_source = {"subnatid1"}
        # CHANGED (2026-11-12, chat box first): the answers hold one more ""
        # after "s", the Enter in the empty first box that starts the
        # resolve turn. The second "" ends the talk in the next box, as
        # before. Owner, 2026-11-12: "it just auto-prompts for me".
        code, lines, text = self.run_geo(script, "yes", "s", "", "", "k", "a")
        self.assertEqual(0, code, text)
        (talk,) = talks(script)
        reply = talk["replies"][0]
        self.assertEqual("repair_required", reply["status"])
        self.assertIn(proposal_transport.PERSON_NO_PERSON, reply["detail"])
        self.assertIn(card_conversation.RESOLVE_KEPT, text)
        # Only the first box starts the resolve turn. The empty line in the
        # next box ends the talk, so the talk has one request.
        self.assertEqual(1, talk["requests"])
        self.assertEqual(1, text.count(card_conversation.RESOLVE_LINE))
        self.assertIn(card_conversation.TALK_QUESTION, lines)
        for path in self.work.rglob("proposal.json"):
            self.assertNotIn("person_instruction", path.read_text())

    def test_a_card_with_a_proposal_waits_for_a_message(self):
        # (C) A model card that runs is no unresolved card: [s] waits for
        # the typed message, and the opening holds it.
        script = AgentScript()
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = talks(script)
        self.assertNotIn("resolve", talk["opening"])
        self.assertEqual(QUESTION, talk["opening"]["person_message"])
        self.assertNotIn(card_conversation.RESOLVE_LINE, text)
        # Added (2026-11-12, chat box first): the box of this card keeps
        # its question.
        self.assertIn(card_conversation.TALK_QUESTION + QUESTION, lines)
        self.assertNotIn(card_conversation.RESOLVE_QUESTION, text)

    def test_an_empty_enter_on_a_card_with_a_proposal_ends_the_talk(self):
        # (C) Added (2026-11-12, chat box first). The rule of the empty
        # Enter holds only on an unresolved card. On a model card that runs,
        # the empty line ends the talk as before, and the agent gets
        # nothing.
        script = AgentScript()
        code, lines, text = self.run_geo(script, "yes", "s", "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual([], talks(script))
        self.assertIn(card_conversation.TALK_QUESTION, lines)
        self.assertNotIn(card_conversation.RESOLVE_QUESTION, text)
        self.assertNotIn(card_conversation.RESOLVE_LINE, text)
        self.assertIn("subnatid1 approved", text)

    def test_a_typed_first_message_on_an_unresolved_card_goes_to_the_agent(self):
        # (W) Added (2026-11-12, chat box first). Owner, 2026-11-12: "When
        # I have a card and there is no proposa, i spawn an agent and it
        # doesnt let me ask a question... it just auto-prompts for me". The
        # typed message is message 1 of the person. No resolve turn runs
        # before it or after it, and the empty line in the next box ends
        # the talk.
        script = AgentScript()
        script.no_source = {"subnatid1"}
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "k", "a")
        self.assertEqual(0, code, text)
        (talk,) = talks(script)
        opening = talk["opening"]
        self.assertEqual((QUESTION, 1), (opening["person_message"],
                                         opening["person_message_number"]))
        self.assertNotIn("resolve", opening)
        self.assertEqual(1, len(talk["openings"]))
        self.assertEqual(1, talk["requests"])
        # The card part of the opening holds the facts of the resolve part.
        self.assertIn(geo.NO_SOURCE_REASON,
                      card_conversation.resolve_facts(opening["card"])["issues"])
        self.assertIn(card_conversation.RESOLVE_QUESTION + QUESTION, lines)
        self.assertNotIn(card_conversation.RESOLVE_LINE, text)
        self.assertNotIn(card_conversation.RESOLVE_KEPT, text)
        self.assertIn(REPLY, text)
        # The next box is the box of every card.
        self.assertIn(card_conversation.TALK_QUESTION, lines)
        self.assertEqual(1, text.count(card_conversation.RESOLVE_QUESTION))
        # The card log has the message of the person.
        typed = [json.loads(line) for line in
                 (self.work / card_log.LOG_NAME).read_text().splitlines()
                 if json.loads(line)["variable"] == "subnatid1"
                 and json.loads(line)["event"] == "person_message"]
        self.assertEqual([QUESTION], [event["payload"]["text"] for event in typed])

    def test_a_typed_first_message_can_direct_the_proposal(self):
        # (W) Added (2026-11-12, chat box first). The other direction of
        # test_a_mark_of_the_person_in_the_resolve_turn_is_refused: the
        # typed first message gives the session a person, so the same mark
        # "message 1" is accepted, and the card comes back revised.
        proposal = geo.subnatid1_recode()
        proposal["evidence"].append({"id": "person-1", "kind": "person_instruction",
                                     "reference": "message 1", "page": None,
                                     "quote": None})
        proposal["construction"]["evidence_refs"] = ["e1", "person-1"]
        script = AgentScript({BOTH: [(None, [submit(proposal)])]})
        script.no_source = {"subnatid1"}
        code, lines, text = self.run_geo(script, "yes", "s", BOTH, "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = talks(script)
        self.assertEqual(BOTH, talk["opening"]["person_message"])
        self.assertNotIn("resolve", talk["opening"])
        self.assertEqual("accepted", talk["replies"][0]["status"])
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. It was 1 request.
        self.assertEqual(2, talk["requests"])
        self.assertNotIn(card_conversation.RESOLVE_LINE, text)
        self.assertIn(card_conversation.REVISED, text)
        task = json.loads((self.case.current("subnatid1") / "task.json").read_text())
        self.assertEqual(BOTH, task["human_review_feedback"])
        self.assertIn("subnatid1 approved", text)

    def test_the_end_of_input_in_the_first_box_sends_nothing(self):
        # (C) Added (2026-11-12, chat box first). The input ends at the
        # first box of an unresolved card: no session starts, no resolve
        # turn runs, the card log has no message, and the run pauses.
        script = AgentScript({"resolve": [(None, [submit()])]})
        script.no_source = {"subnatid1"}
        code, lines, text = self.run_geo(script, "yes", "s", None)
        self.assertEqual(2, code, text)
        self.assertEqual([], talks(script))
        self.assertIn(card_conversation.RESOLVE_QUESTION, lines)
        self.assertNotIn(card_conversation.RESOLVE_LINE, text)
        self.assertNotIn(card_conversation.REVISED, text)
        log = self.work / card_log.LOG_NAME
        kinds = [json.loads(line)["event"] for line in
                 (log.read_text().splitlines() if log.is_file() else [])]
        for kind in ("person_message", "agent_reply", "revision_accepted"):
            self.assertNotIn(kind, kinds)

    def test_a_blank_first_message_is_an_empty_enter(self):
        # (W) Added (2026-11-12, chat box first). A first message of spaces
        # has no printable character, so it starts the resolve turn, as the
        # empty Enter does.
        script = AgentScript({"resolve": [(None, [submit()])]})
        script.no_source = {"subnatid1"}
        code, lines, text = self.run_geo(script, "yes", "s", "   ", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = talks(script)
        self.assertIn("resolve", talk["opening"])
        self.assertNotIn("person_message", talk["opening"])
        self.assertIn(card_conversation.RESOLVE_LINE, text)

    def test_the_resolve_part_holds_the_texts_of_the_card(self):
        facts = {"origin": None, "reason": None,
                 "proposal": {"status": "unresolved", "limitations": [
                     {"issue": "The codes cannot be read."},
                     {"issue": "The codes cannot be read."}]},
                 "checker_findings": [{"check": "type", "status": "fail",
                                       "message": "Two values are no code."},
                                      {"check": "x", "status": "review",
                                       "message": "A review finding."}]}
        self.assertEqual({"issues": ["The codes cannot be read.",
                                     "Two values are no code."]},
                         card_conversation.resolve_facts(facts))
        facts["proposal"]["status"] = "proposed"
        self.assertIsNone(card_conversation.resolve_facts(facts))
        self.assertIsNone(card_conversation.resolve_facts(
            {"origin": "waits_for", "proposal": {"status": "unresolved"}}))
        self.assertEqual({"issues": ["No source measures it."]},
                         card_conversation.resolve_facts(
                             {"origin": "no_source",
                              "reason": "No source measures it."}))


# ---------------------------------------------------------------------------
# 9.3 item 9: a card that waits for a parent
# ---------------------------------------------------------------------------


class TheWaitingCardTests(unittest.TestCase):
    """A change on a waiting card runs, and the dependency check decides."""

    def draft(self):
        proposal = geo.urban_recode()
        session = proposal_transport.ProposalDraftSession(
            expected_variable="urban",
            proposal_schema=proposal_transport.load_output_schema("urban"),
            available_columns=["Urban_Rural"],
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            expected_survey_id=proposal["survey_id"],
            expected_row_unit="person", expected_dependency_revisions={})
        session.person_basis = True
        session.person_messages = ("card talk of 2026-10-27, message 1",)
        return session

    @staticmethod
    def with_parent():
        """The urban recode with a scope that reads lstatus, which has no
        approved result."""
        proposal = geo.urban_recode()
        proposal["dependencies"] = ["lstatus"]
        proposal["dependency_revisions"] = {"lstatus": "0" * 64}
        proposal["scope"]["applies_if"] = {
            "input": {"gld_variable": "lstatus"}, "operator": "eq", "value": 1}
        return proposal

    def test_a_change_that_keeps_the_parent_gets_the_dependency_refusal(self):
        session = self.draft()
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            session.submit({"variable": "urban", "proposal": self.with_parent()})
        self.assertIn("DependencyApprovalError", str(caught.exception))

    def test_a_change_that_removes_the_parent_is_accepted(self):
        session = self.draft()
        accepted, validation = session.submit({"variable": "urban",
                                               "proposal": geo.urban_recode()})
        self.assertTrue(validation["schema_valid"])
        self.assertEqual([], accepted["dependencies"])

    def test_the_waits_refusal_of_the_talk_is_gone(self):
        for name in ("WAITS_CHANGE_RULE", "WAITS_NO_CHANGE", "CHANGE_TOOL",
                     "QUESTION_MODE", "CHANGE_MODE", "QUESTION_ONLY",
                     "CHANGE_SENT", "CHANGE_NOTED", "START_MODE", "TOO_LONG"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(card_conversation, name))
        # The route to the parent card stays for the opening.
        facts = card_conversation.waits_facts(["lstatus"], {"lstatus": "cmd"})
        self.assertEqual(["lstatus"], facts["parents"])
        self.assertIn("cmd", facts["route"])


# ---------------------------------------------------------------------------
# 9.4 the guards that stay
# ---------------------------------------------------------------------------


class TheGuardTests(AgentCase):
    def test_a_message_stops_at_its_request_limit(self):
        # 9.4 item 1. Each request reads a new column set (progress), so
        # only the limit stops the message.
        def plan(opening, first, runner):
            names = list(first["column_names"])
            groups = [[name] for name in names] + [
                [left, right] for index, left in enumerate(names)
                for right in names[index + 1:]]
            return [(None, [("read_column_profiles", {"columns": group})])
                    for group in groups[:LIMIT + 2]]

        script = AgentScript({QUESTION: plan})
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = talks(script)
        self.assertEqual(LIMIT, talk["requests"])
        self.assertIn(card_conversation.LIMIT_LINE.format(limit=LIMIT), text)

    def test_the_token_question_comes_in_each_message(self):
        # 9.4 item 2. The token question comes at the first comparison tool
        # of each message, and a no refuses the comparison tools of that
        # message only.
        opener = compare_tests.Opener(wdi={"SP.POP.TOTL": [(2024, 1000.0)]})
        search = (benchmark_tools.SEARCH_ILOSTAT_TOOL, {"words": "labour force"})
        script = AgentScript({QUESTION: [(None, [search])],
                              SECOND: [(None, [search])]})
        with mock.patch.object(benchmark_tools, "OPENER", opener):
            code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                             SECOND, "yes", "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(2, text.count(stored_compare.CALL_LEAD))
        (talk,) = talks(script)
        first, second = talk["replies"]
        self.assertEqual({"status": "refused",
                          "reason": card_conversation.COMPARE_DECLINED}, first)
        self.assertNotEqual(card_conversation.COMPARE_DECLINED, second.get("reason"))

    def test_the_typed_yes_of_a_note_and_a_calculation_stays(self):
        # 9.4 item 3. write_readme stays a gated tool, and the calculation
        # asker asks for a typed yes.
        self.assertIn(card_conversation.README_TOOL, readiness_chat.GATED_TOOLS)
        asked: list[str] = []
        screen = plan_page.Screen(say=lambda _line: None,
                                  ask=lambda prompt: asked.append(prompt) or "no")
        ask = card_conversation.calc_asker(screen)
        self.assertFalse(ask(["print(1)"]))
        self.assertEqual(["Type yes to run this calculation: "], asked)
        # A held output asks to send the output, because a yes sends it.
        asked.clear()
        self.assertFalse(ask(["SEND the output of a calculation on x.dta to the agent?"]))
        self.assertEqual(["Type yes to send this output to the agent: "], asked)

    def test_a_planted_value_reaches_no_status_line_log_or_card(self):
        # 9.4 item 4. The column respondent_name of the fixture holds the
        # invented texts "Alice" and "Bob" of single persons. The agent
        # reads the column, and the status lines, the request log, the card
        # log, the card and the do-file hold no such text.
        script = AgentScript({CHANGE: [
            (None, [("read_column_profiles", {"columns": ["respondent_name"]}),
                    (section_session.CROSSTAB_TOOL,
                     {"columns": ["respondent_name", "Region"]})]),
            (None, [submit(reason_for_change=REASON, reply=WORDS)])]},
            interim=False)
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn("  Reading the profile of respondent_name", lines)
        self.assertIn("  Running a cross-tab of respondent_name by Region", lines)
        for value in ("Alice", "Bob"):
            self.assertNotIn(value, text)
            for path in self.work.rglob("*"):
                if path.is_file():
                    self.assertNotIn(value.encode(), path.read_bytes(), str(path))

    def test_no_tool_approves_and_the_keys_come_back_after_a_revision(self):
        # 9.4 item 5.
        script = AgentScript({CHANGE: [(None, [submit()])]})
        code, lines, text = self.run_geo(script, "yes", "s", CHANGE, "a", "a")
        self.assertEqual(0, code, text)
        for name in script.tools[0]:
            self.assertNotIn("approve", name)
        after = lines[next(index for index, line in enumerate(lines)
                           if card_conversation.REVISED in line):]
        self.assertIn("subnatid1 > a", after)

    def test_a_cut_gives_back_the_numbered_messages(self):
        # 9.4 item 6 (with the cut tests of test_card_talk_followups.py).
        talk = object.__new__(card_conversation.CardConversation)
        talk.slots = {}
        talk._evidence_reads = set()
        talk.crosstab = None
        talk.person_messages = [{"number": 1, "at": "2026-10-27"}]
        talk.message, talk.message_number, talk._typed = "one", 1, True
        saved = talk._saved_state()
        talk.person_messages.append({"number": 2, "at": "2026-10-27"})
        talk.message, talk.message_number = "two", 2
        talk._restore(saved)
        self.assertEqual([{"number": 1, "at": "2026-10-27"}], talk.person_messages)
        self.assertEqual(("one", 1), (talk.message, talk.message_number))


class TheClassificationColumnTests(unittest.TestCase):
    def test_the_talk_accepts_every_column_and_the_fill_its_shortlist(self):
        # The classification tool of the talk accepts every column of the
        # assembled dataset, as read_column_profiles does, with no typed
        # yes. (C) The fill keeps its shortlist.
        names = type("P", (), {"names": ["isic_code", "Region"]})()
        fill = object.__new__(section_session.SectionFillSession)
        fill.profiles = names
        fill._classification_columns = frozenset({"isic_code"})
        self.assertTrue(fill._classification_allowed("isic_code"))
        self.assertFalse(fill._classification_allowed("Region"))
        talk = object.__new__(card_conversation.CardConversation)
        talk.profiles = names
        talk._classification_columns = frozenset({"isic_code"})
        self.assertTrue(talk._classification_allowed("Region"))
        self.assertFalse(talk._classification_allowed("no_such_column"))


class TheInterimHookTests(unittest.TestCase):
    """The interim hook of the runner (readiness_chat)."""

    def test_the_hook_gets_the_text_of_a_reply_with_calls(self):
        seen: list[str] = []
        readiness_chat._show_interim(seen.append, "Reading the codebook")
        readiness_chat._show_interim(seen.append, "   ")
        readiness_chat._show_interim(None, "No hook")
        self.assertEqual(["Reading the codebook"], seen)

        def broken(_text):
            raise RuntimeError("invented")

        readiness_chat._show_interim(broken, "A line")  # never raises

    def test_set_interim_puts_the_hook_in_the_holder(self):
        runner = readiness_chat.ChatRunner("company", "m", [], lambda _t: "",
                                           watch={})
        self.assertTrue(runner.set_interim(print))
        self.assertIs(print, runner._watch["interim"])
        custom = readiness_chat.ChatRunner("company", "m", [], lambda _t: "")
        self.assertFalse(custom.set_interim(print))

    def test_the_output_text_of_the_message_items(self):
        class Block:
            type, text = "output_text", "Running a cross-tab"

        class Item:
            type, content = "message", [Block()]

        class Call:
            type = "function_call"

        self.assertEqual("Running a cross-tab",
                         readiness_chat._output_text([Item(), Call()]))
        self.assertEqual("", readiness_chat._output_text([Call()]))


class TheNoLabelTests(unittest.TestCase):
    def test_the_new_texts_hold_no_internal_label(self):
        # 9.4 item 7 runs test_no_plan_labels.py; this test checks the new
        # screen texts of the talk for a build label and an em-dash.
        # Added (2026-11-12, chat box first): the two texts of the first
        # box of an unresolved card.
        for text in (card_conversation.REVISED, card_conversation.RESOLVE_LINE,
                     card_conversation.RESOLVE_QUESTION,
                     card_conversation.RESOLVE_PLACEHOLDER,
                     card_conversation.RESOLVE_KEPT, card_conversation.PERSON_LINE,
                     card_conversation.TALK_RULE, card_log.RESOLVE_REASON,
                     proposal_transport.PERSON_NO_PERSON,
                     proposal_transport.PERSON_BAD_REFERENCE,
                     proposal_transport.PERSON_NO_TEXT):
            with self.subTest(text=text):
                self.assertNotIn("\u2014", text)
                self.assertNotRegex(text, r"\b(RG|PC|SC|RX|TL)-\d")
                self.assertNotIn("...", text.replace("Applying the change...", ""))


if __name__ == "__main__":
    unittest.main()
