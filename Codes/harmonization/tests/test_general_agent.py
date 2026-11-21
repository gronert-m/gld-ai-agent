"""The general agent: the chat at the end of the whole run (2026-11-02).

Added (2026-11-02, the general agent). Owner, 2026-11-02: "lets add the
general harmonizaton agent, with lots of capabilities, to edit do fies and
go back to previous cards, etc... and address GLD variables not covered in
the cards. Get it?". The design is gld-designs/general-agent/DESIGN.md with
its amendments. These tests cover the chat, the reads and the cards.

Most tests run the chat on the invented survey of run_fixtures with the GEO
payload and invented card reviews, so they run in seconds. The class
TheWholeRunTests runs the whole run of run_fixtures twice: a first run with
the chat, and a replay of the finished survey. The class
TheErrorAfterADecisionTests runs it once more, with an error after a new
decision and an error before one.

CHANGED (2026-11-14, the general agent): the run asks the question of a
review with the list of all cards first, then the agent question. Only a
typed yes opens the chat. So the answers of a run give Enter and a yes
before the messages of the chat, and the prompts hold both questions. The
test of the written blocks left with the written blocks.

Every column, code, label, message, reply and count here is invented. A
scripted runner answers each turn, so no model call and no network call
happen. (C) marks an assertion that a check catches a fault, (W) an
assertion that correct work gets through.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import gateway_sign_in  # noqa: E402
import general_agent  # noqa: E402
import general_tools  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
import readiness_chat  # noqa: E402
import run_common  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import survey_run  # noqa: E402
import test_section_run as section_tests  # noqa: E402
from transport_control import BudgetExceeded  # noqa: E402

QUESTION = general_agent.AGENT_QUESTION
# Added (2026-11-14, the general agent): the two questions before the chat.
# OPEN gives Enter at the question of a review and a yes at the agent
# question.
BEFORE = [section_run.REVIEW_QUESTION, section_run.AGENT_ASK]
OPEN = ("", "yes")
LIMIT = session_limits.GENERAL_REQUESTS
STALLS = section_session.MAX_CONSECUTIVE_NO_PROGRESS
BLOCK = "BLOCK"
ROW = {"status": "completed", "input_tokens": 1000, "output_tokens": 200,
       "empty_reply": False, "elapsed_seconds": 0.1}


class GatewayError(Exception):
    """The stand-in of a gateway error: an error with a status code."""

    def __init__(self, status: int = 500) -> None:
        super().__init__(f"Error code: {status}")
        self.status_code = status


class Holder:
    """A value that a test changes while a fake review reads it."""

    def __init__(self, value):
        self.value = value


def review_of(variable, *, outcome="approved", again=None, identity=None, talks=None,
              keep=None, attempt=None, has_card=True, reads=(), recheck=None):
    """An invented card review. ``identity`` and ``outcome`` may be Holder
    objects, so a test changes them from inside ``again``."""
    def read(value):
        return value.value if isinstance(value, Holder) else value

    def outcome_of():
        value = read(outcome)
        if isinstance(value, BaseException):
            raise value
        return value

    return section_run.CardReview(
        variable, outcome_of, lambda: "", lambda: has_card,
        again or (lambda: "done"), lambda names: bool(set(reads) & set(names)),
        recheck or (lambda: "kept"), lambda: read(identity),
        attempt=(lambda: read(attempt)) if attempt is not None else None,
        talks=talks, keep=keep)


def say_screen(*answers):
    """A plain screen whose questions take ``answers`` in order. A callable
    answer runs at the question, and the next answer answers it. After the
    last answer, each question gets the end of input."""
    lines: list[str] = []
    prompts: list[str] = []
    held = list(answers)

    def ask(prompt):
        answer = held.pop(0) if held else None
        while callable(answer):
            answer(prompt)
            answer = held.pop(0) if held else None
        prompts.append(prompt)
        lines.append(prompt + ("" if answer is None else answer))
        return answer

    return plan_page.Screen(say=lines.append, ask=ask), lines, prompts


class FakeKeys:
    """A key source with no terminal: press() stands for the Escape key."""

    def __init__(self):
        self._pressed = threading.Event()

    def press(self):
        self._pressed.set()

    def start(self):
        pass

    def stop(self):
        pass

    def escape(self, timeout):
        if self._pressed.wait(timeout):
            self._pressed.clear()
            return True
        return False


class GeneralRunner:
    """The runner of the general session. Each turn makes the requests of
    the plan of its message: a list (or an iterator) of requests, each a
    list of (tool, arguments). It stops when the session says so, and it
    raises BudgetExceeded above the limit, as the transport does."""

    def __init__(self, script, dispatch, observer, tools, system):
        self.script = script
        self.dispatch = dispatch
        self.observer = observer
        self.tools = [tool["name"] for tool in tools]
        self.system = system
        self.requests = 0
        self.limit = None
        self.should_stop = None
        self.openings: list[dict] = []
        self.replies: list[dict] = []
        self.chain: list[str] = []

    @property
    def session(self):
        return self.dispatch.__self__

    def configure_limits(self, *, max_requests, should_stop):
        self.should_stop = should_stop
        self.limit = self.requests + max_requests

    def chain_mark(self):
        return list(self.chain)

    def rewind(self, mark):
        self.chain[:] = mark
        return True

    def row(self, calls):
        return {**ROW, "request_no": self.requests,
                "tool_calls": [name for name, _ in calls],
                "outcomes": ["dispatched"] * len(calls)}

    def run_turn(self, text, *, retry_text=None):
        opening = json.loads(text)
        self.openings.append(opening)
        message = opening.get("person_message") or opening.get("text")
        self.chain.append(message)
        number = opening.get("person_message_number") or opening.get("number")
        if BLOCK in str(message):
            return self.blocked(opening)
        failure = self.script.failures.get(message)
        if failure is not None:
            raise failure
        for calls in self.script.plan(number, message, opening, self):
            if self.should_stop():
                return card_conversation.FINISHED
            if self.requests >= self.limit:
                raise BudgetExceeded("the model request budget is spent")
            self.requests += 1
            for name, arguments in calls:
                self.replies.append(json.loads(str(self.dispatch(name, arguments))))
            self.observer(self.row(calls))
            self.script.after_request(self)
        return self.script.reply(number, message)

    def blocked(self, opening):
        """A turn that queues a card, then waits in a request that Escape
        cuts. After the release, the late reply comes."""
        calls = self.script.cut_calls
        self.requests += 1
        for name, arguments in calls:
            self.replies.append(json.loads(str(self.dispatch(name, arguments))))
        self.observer(self.row(calls))
        self.requests += 1
        self.script.keys.press()
        if not self.script.release.wait(30):
            raise AssertionError("the blocked turn was not released")
        self.observer(self.row([]))
        return "A late reply."

    def usage(self):
        return {"requests": self.requests}


class GeneralScript:
    """What the scripted general agent does. ``plans`` maps a message number
    or a message text to its requests (a list of requests, each a list of
    calls, or a function of the runner that gives them). A message with no
    plan gets one request with no call. ``replies`` maps a number or a text
    to the reply."""

    def __init__(self):
        self.plans: dict = {}
        self.replies: dict = {}
        self.failures: dict = {}
        self.runners: list[GeneralRunner] = []
        self.cut_calls: list = []
        self.keys = FakeKeys()
        self.release = threading.Event()
        self.after = None

        def factory(provider, system, tools, dispatch, *, observer=None):
            runner = GeneralRunner(self, dispatch, observer, tools, system)
            self.runners.append(runner)
            return runner

        factory.general_agent = True
        self.factory = factory

    def plan(self, number, message, opening, runner):
        found = self.plans.get(message, self.plans.get(number))
        if callable(found):
            found = found(runner)
        return found if found is not None else [[]]

    def reply(self, number, message):
        return self.replies.get(message, self.replies.get(number, f"Reply {number}."))

    def after_request(self, runner):
        if self.after is not None:
            self.after(runner)


def refusing_factory():
    """A factory that knows the chat and refuses to build any runner."""
    built: list = []

    def factory(provider, system, tools, dispatch, *, observer=None):
        built.append(system)
        raise AssertionError("a model runner was built")

    factory.general_agent = True
    factory.built = built
    return factory


class PayloadCase(unittest.TestCase):
    """The invented survey of run_fixtures with the GEO payload in the run
    state, so the general session can start."""

    def setUp(self):
        self.holder = rf.RunCase()
        self.holder.setUp()
        self.addCleanup(self.holder.doCleanups)
        self.survey = self.holder.survey
        self.work = self.holder.work
        self.payload = section_run._load_or_build_payload(self.survey, section="GEO")

    def state(self, *reviews, payload=True):
        state = section_run.RunState()
        if payload:
            state.payloads["subnatid1"] = self.payload
            state.payload_sections["subnatid1"] = "GEO"
        for review in reviews:
            state.reviews[review.variable] = review
        return state

    def chat(self, state, factory, *answers, keys=None, **options):
        screen, lines, prompts = say_screen(*answers)
        talk = general_agent.Chat(screen, state, survey=self.survey,
                                  runner_factory=factory, **options)
        with mock.patch.object(card_conversation, "KEYS", lambda: keys):
            result = talk.run()
        return talk, result, lines, prompts

    def log_rows(self):
        rows = []
        for path in sorted((self.work / "request-log").glob("*.jsonl")):
            rows += [json.loads(line) for line in path.read_text().splitlines()]
        return [row for row in rows if row["agent"] == general_agent.AGENT_NAME]

    def transcript(self):
        path = self.work / general_agent.AGENT_FOLDER / general_agent.TRANSCRIPT
        return [json.loads(line) for line in path.read_text().splitlines()]

    def fake_run(self, reviews, *answers, runner_factory, end_review=True):
        """survey_run.run with fake agents: the card pass of the first agent
        puts ``reviews`` in the run state, and nothing else runs."""
        def run_agent(survey, code, *, screen, state, phase=None, **_options):
            if phase == section_run.CARDS and code == schema_catalog.AGENTS[0].code:
                for review in reviews:
                    state.reviews[review.variable] = review
                state.payloads["subnatid1"] = self.payload
                state.payload_sections["subnatid1"] = "GEO"
            return "done"

        screen, lines, prompts = say_screen(*answers)
        with mock.patch.object(section_run, "run_agent", run_agent), \
                mock.patch.object(section_run, "replay_saved", lambda *a, **k: None), \
                mock.patch.object(card_conversation, "KEYS", lambda: None):
            code = survey_run.run(self.survey, screen=screen, runner_factory=runner_factory,
                                  end_review=end_review)
        return code, lines, prompts


# ---------------------------------------------------------------------------
# the switch and the place of the chat
# ---------------------------------------------------------------------------


class TheSwitchTests(PayloadCase):
    def test_1_a_runner_with_no_attribute_gets_the_question_of_before(self):
        # (W) A scripted runner of the tests of before knows no chat, so the
        # end of the run asks the question of a review as before.
        plain = rf.RunScript().factory
        self.assertFalse(general_agent.offered(plain))
        self.assertIsNone(general_agent.chat_for(self.survey, plain))
        code, lines, prompts = self.fake_run([review_of("urban")], "",
                                             runner_factory=plain)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([section_run.REVIEW_QUESTION], prompts)
        # (C) A factory with the attribute gets the chat.
        script = GeneralScript()
        self.assertTrue(general_agent.offered(script.factory))
        self.assertIsNotNone(general_agent.chat_for(self.survey, script.factory))
        code, lines, prompts = self.fake_run([review_of("urban")], *OPEN, "",
                                             runner_factory=script.factory)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([*BEFORE, QUESTION], prompts)
        self.assertEqual([], script.runners)

    def test_1_the_gateway_gets_the_chat_only_with_a_team_name(self):
        with mock.patch.object(gateway_sign_in, "model_route", lambda: True):
            self.assertTrue(general_agent.offered(None))
        with mock.patch.object(gateway_sign_in, "model_route", lambda: False):
            self.assertFalse(general_agent.offered(None))

            # A builder that a test puts in place of the gateway decides by
            # its attribute.
            def build(*_args, **_kwargs):
                raise AssertionError("no runner here")

            with mock.patch.object(readiness_chat, "build_runner", build):
                self.assertFalse(general_agent.offered(None))
                build.general_agent = True
                self.assertTrue(general_agent.offered(None))

    def test_1_a_scripted_factory_needs_no_team_name(self):
        # (W) A scripted factory makes no model call, so the team name of the
        # machine does not decide its chat. Only its attribute decides it.
        # Added (2026-11-02, the general agent, check round 1).
        script = GeneralScript()
        plain = rf.RunScript().factory
        for route in (True, False):
            with self.subTest(model_route=route), \
                    mock.patch.object(gateway_sign_in, "model_route", lambda: route):
                self.assertTrue(general_agent.offered(script.factory))
                self.assertFalse(general_agent.offered(plain))

    def test_1_end_review_calls_the_chat_or_the_question(self):
        state = self.state(review_of("urban"))
        screen, lines, prompts = say_screen("")
        self.assertEqual("done", section_run.end_review(screen, state))
        self.assertEqual([section_run.REVIEW_QUESTION], prompts)
        called = []
        screen, lines, prompts = say_screen(*OPEN)
        self.assertEqual("done", section_run.end_review(
            screen, state, chat=lambda shown, held: called.append(held) or "done"))
        self.assertEqual([state], called)
        self.assertEqual(BEFORE, prompts)

    def test_12_with_no_end_review_the_agent_is_never_built(self):
        script = GeneralScript()
        with mock.patch.object(general_agent, "chat_for",
                               wraps=general_agent.chat_for) as spy:
            code, lines, prompts = self.fake_run([review_of("urban")], "Hello.",
                                                 runner_factory=script.factory,
                                                 end_review=False)
        self.assertEqual(0, code, "\n".join(lines))
        spy.assert_not_called()
        self.assertEqual([], prompts)
        self.assertEqual([], script.runners)
        # The other direction: the end review builds the chat.
        with mock.patch.object(general_agent, "chat_for",
                               wraps=general_agent.chat_for) as spy:
            code, lines, prompts = self.fake_run([review_of("urban")], *OPEN, "",
                                                 runner_factory=script.factory)
        self.assertEqual(1, spy.call_count)
        self.assertEqual([*BEFORE, QUESTION], prompts)


    # Added (2026-11-14, the general agent): the agent question.

    def test_the_agent_question_sends_nothing_without_a_yes(self):
        # (W) Enter, a no and the end of input go to the do-file step, and
        # no runner is built.
        for answer in ("", "no", None):
            with self.subTest(answer=answer):
                script = GeneralScript()
                code, lines, prompts = self.fake_run(
                    [review_of("urban")], "", answer, runner_factory=script.factory)
                self.assertEqual(0, code, "\n".join(lines))
                self.assertEqual(BEFORE, prompts)
                self.assertEqual(1, lines.count(section_run.AGENT_SKIPPED))
                self.assertEqual([], script.runners)

    def test_a_yes_builds_the_agent_only_at_a_message(self):
        # (C) A yes sends nothing. Enter and a card name build no runner,
        # and the first message builds one.
        for typed, builds in (("", 0), ("urban", 0), ("Which code is urban?", 1)):
            with self.subTest(typed=typed):
                script = GeneralScript()
                script.replies = {"Which code is urban?": "Code 1."}
                code, lines, prompts = self.fake_run(
                    [review_of("urban")], *OPEN, typed, "", runner_factory=script.factory)
                self.assertEqual(0, code, "\n".join(lines))
                self.assertEqual(builds, len(script.runners))
                self.assertNotIn(section_run.AGENT_SKIPPED, lines)

    def test_the_card_list_and_its_numbers_stay_before_the_agent_question(self):
        # (W) The list of all cards shows, and a number opens a card. Then
        # the agent question shows its words. The usage is INVENTED: 4
        # requests of 36,000 tokens give 9,000 tokens a request.
        opened = []
        state = self.state(review_of("urban", again=lambda: opened.append("urban") or "done"))
        state.usage.update(requests=4, tokens=36000)
        called = []
        screen, lines, prompts = say_screen("1", "", "no")
        self.assertEqual("done", section_run.end_review(
            screen, state, chat=lambda shown, held: called.append(held) or "done"))
        self.assertEqual(["urban"], opened)
        self.assertIn(section_run.REVIEW_LIST.format(count=1), lines)
        self.assertEqual([section_run.REVIEW_QUESTION, *BEFORE], prompts)
        self.assertEqual([], called)
        self.assertIn(
            "Before we export the do-file, would you like to spawn an agent? "
            "The agent can change cards, read the documents and the GLD pages, and "
            "answer questions. Each message uses at most 20 requests, about 9,000 "
            "tokens a request. Each card that the agent changes adds at most 10 "
            "requests of its card agent. Type yes to spawn the agent (billable), or "
            "press Enter to export the do-file: no", " ".join(lines))


# ---------------------------------------------------------------------------
# names, Enter and messages
# ---------------------------------------------------------------------------


class TheChatTests(PayloadCase):
    def test_2_an_exact_name_opens_its_card_with_no_request(self):
        identity = Holder({"result_revision": "a" * 64})
        outcome = Holder("approved")
        opened, rechecked = [], []

        def again():
            opened.append(dict(self.requests))
            identity.value = {"result_revision": "b" * 64}
            outcome.value = "missing"
            return "done"

        state = self.state(
            review_of("urban", again=again, identity=identity, outcome=outcome),
            review_of("subnatid1", reads=("urban",),
                      recheck=lambda: rechecked.append(1) or "kept"))
        self.requests = state.card_requests
        factory = refusing_factory()
        talk, result, lines, prompts = self.chat(state, factory, "URBAN", "")
        self.assertEqual("done", result)
        # (W) The name opens the card once, with no request and no card
        # agent request, and the later card that reads it runs again.
        self.assertEqual([{}], opened)
        self.assertEqual([1], rechecked)
        self.assertEqual([], factory.built)
        self.assertEqual({"requests": 0, "tokens": 0}, state.usage)
        self.assertEqual([QUESTION, QUESTION], prompts)
        # Its change is an event of the next message.
        (event,) = talk.events
        self.assertEqual(("urban", "name", "approved", "missing"),
                         (event["variable"], event["asked"], event["outcome_before"],
                          event["outcome_after"]))
        self.assertIn("urban", talk.changed)

    def test_2_a_name_with_no_card_goes_to_the_agent(self):
        # (C) A review with no card is no name, so the text goes to the agent.
        state = self.state(review_of("urban", has_card=False))
        script = GeneralScript()
        talk, result, lines, prompts = self.chat(state, script.factory, "urban", "")
        self.assertEqual(1, len(script.runners))
        self.assertEqual("urban", script.runners[0].openings[0]["person_message"])

    def test_3_enter_and_the_end_of_input_give_done_and_the_do_file_step(self):
        for answers in (("",), (None,), ("   ",)):
            with self.subTest(answers=answers):
                script = GeneralScript()
                code, lines, prompts = self.fake_run([review_of("urban")], *OPEN,
                                                     *answers,
                                                     runner_factory=script.factory)
                # (W) survey_run.run gives 0, so the command starts the do-file
                # step (harmonize.continue_with_run, finish_export).
                self.assertEqual(0, code, "\n".join(lines))
                self.assertEqual([*BEFORE, QUESTION], prompts)
                self.assertEqual([], script.runners)
                summary = next(index for index, line in enumerate(lines)
                               if "deferred by the plan" in line)
                self.assertGreater(summary, next(index for index, line in enumerate(lines)
                                                 if line.startswith(QUESTION)))
                self.assertTrue(any("0 requests" in line for line in lines[summary:]))

    def test_4_a_message_builds_the_session_once_with_the_light_opening(self):
        state = self.state(review_of("urban"), review_of("subnatid1"))
        script = GeneralScript()
        script.replies = {1: "The template has 9 migration variables.", 2: "Yes."}
        talk, result, lines, prompts = self.chat(
            state, script.factory, "Which variables does section 5 hold?",
            "Are they all missing?", "")
        self.assertEqual("done", result)
        (runner,) = script.runners
        first, second = runner.openings
        self.assertEqual("general_agent_task", first["message_type"])
        self.assertEqual(general_agent.AGENT_NAME, first["agent"])
        self.assertEqual(176, len(first["variables"]))
        self.assertEqual(list(general_tools.template_sections(talk.template)),
                         [row["name"] for row in first["variables"]])
        self.assertEqual("Which variables does section 5 hold?", first["person_message"])
        self.assertEqual(1, first["person_message_number"])
        self.assertEqual([], first["earlier_turns"])
        self.assertEqual("Migration", first["sections"]["5"])
        self.assertEqual(LIMIT, first["request_limit"])
        # The rows of the opening hold no note count, and the kinds follow
        # the catalog.
        rows = {row["name"]: row for row in first["variables"]}
        self.assertEqual("card", rows["urban"]["kind"])
        self.assertEqual("approved", rows["urban"]["outcome"])
        self.assertEqual("automatic", rows["educat5"]["kind"])
        self.assertEqual("held", rows["njobs"]["kind"])
        self.assertEqual("no card", rows["migrated_binary"]["kind"])
        self.assertEqual("8.3", rows["empstat_2"]["section"])
        self.assertNotIn("notes", rows["urban"])
        self.assertEqual({"message_type": "person_message", "number": 2,
                          "text": "Are they all missing?", "events": []}, second)
        # (C) The session has no proposal tool and no benchmark look-up.
        for name in ("submit_variable_proposal", "repair_variable_proposal",
                     "lookup_benchmark", "search_ilostat", "skip_pattern"):
            self.assertNotIn(name, runner.tools)
        for name in general_tools.TOOL_NAMES:
            self.assertIn(name, runner.tools)
        self.assertIn("You are the general agent", runner.system)
        self.assertIn("<!-- tool:", (general_agent.GENERAL_PROMPT).read_text())
        self.assertNotIn("<!-- tool:", runner.system)
        # The reply shows under the label of the agent, and the turns are kept.
        self.assertIn("  │ The template has 9 migration variables.", lines)
        self.assertEqual([1, 2], [turn.number for turn in talk.turns])
        self.assertEqual("Yes.", talk.turns[1].reply)
        kinds = [row["kind"] for row in self.transcript()]
        self.assertEqual(["person_message", "reply", "person_message", "reply", "end"],
                         kinds)

    def test_7_open_card_opens_the_card_with_no_talk(self):
        held = []
        state = self.state(review_of(
            "urban", talks=lambda: True,
            again=lambda: held.append(dict(state.card_requests)) or "done"))
        script = GeneralScript()
        script.plans = {1: [[(general_tools.OPEN_TOOL, {"variable": "urban"})]]}
        talk, result, lines, prompts = self.chat(state, script.factory,
                                                 "Show me urban again.", "")
        self.assertEqual([{}], held)
        self.assertEqual({}, state.card_requests)
        self.assertNotIn(general_agent.NO_CARD_AGENT.format(variable="urban"), lines)
        self.assertEqual("queued", script.runners[0].replies[0]["status"])

    def test_8_a_card_with_no_card_agent_gets_one_line_from_the_queue(self):
        held = []

        def again():
            held.append(dict(state.card_requests))
            return "done"

        state = self.state(review_of("hsize", talks=lambda: False, again=again),
                           review_of("urban", talks=lambda: True, again=again),
                           review_of("educat5", talks=None, again=again))
        script = GeneralScript()
        script.plans = {1: [[(general_tools.CHANGE_TOOL, {"variable": "hsize"}),
                             (general_tools.CHANGE_TOOL, {"variable": "urban"}),
                             (general_tools.CHANGE_TOOL, {"variable": "educat5"})]]}
        talk, result, lines, prompts = self.chat(state, script.factory,
                                                 "Set hsize, urban and educat5 to 1.", "")
        for name in ("hsize", "educat5"):
            self.assertEqual(1, lines.count(general_agent.NO_CARD_AGENT.format(
                variable=name)))
        # (W) The card with a card agent gets the exact words, and no line.
        self.assertNotIn(general_agent.NO_CARD_AGENT.format(variable="urban"), lines)
        self.assertEqual([{}, {"urban": {"first": "Set hsize, urban and educat5 to 1.",
                                         "earlier": []}}, {}], held)
        self.assertEqual({}, state.card_requests)
        statuses = [reply["status"] for reply in script.runners[0].replies]
        self.assertEqual(["no_card_agent", "queued", "no_card_agent"], statuses)

    def test_5_change_card_takes_the_exact_words_of_the_listed_messages(self):
        held = []
        state = self.state(review_of(
            "urban", talks=lambda: True,
            again=lambda: held.append(json.loads(json.dumps(state.card_requests))) or "done"))
        script = GeneralScript()
        script.replies = {1: "Code 1 of Urban_Rural is urban."}
        script.plans = {2: [[(general_tools.CHANGE_TOOL,
                              {"variable": "urban", "messages": [2, 1]})]],
                        3: [[(general_tools.CHANGE_TOOL,
                              {"variable": "urban", "messages": [7]})]]}
        talk, result, lines, prompts = self.chat(
            state, script.factory, "Which code is urban?",
            "Put the rural households in 0.", "Thanks.", "")
        (request,) = held
        self.assertEqual("Put the rural households in 0.", request["urban"]["first"])
        (earlier,) = request["urban"]["earlier"]
        self.assertEqual((1, "Which code is urban?", "Code 1 of Urban_Rural is urban."),
                         (earlier["number"], earlier["text"], earlier["reply"]))
        self.assertEqual(talk.turns[0].date, earlier["at"])
        # (C) A number that the chat does not have is refused, and no card
        # opens.
        refused = script.runners[0].replies[-1]
        self.assertEqual("refused", refused["status"])
        self.assertIn("Message 7 is not a message of this chat", refused["reason"])
        # The third message holds the event of the card.
        third = script.runners[0].openings[2]
        (event,) = third["events"]
        self.assertEqual(("urban", "change", [1, 2]),
                         (event["variable"], event["asked"], event["messages"]))

    def test_9_the_limit_the_stall_the_log_and_the_counter(self):
        names = list(general_tools.agent_names()) * 2
        state = self.state(review_of("urban"))
        script = GeneralScript()
        script.plans = {
            "List them all.": lambda runner: ([(general_tools.LIST_TOOL,
                                                {"names": [names[index]]})]
                                              for index in range(100)),
            "Read age again and again.": lambda runner: (
                [(general_tools.DEFINITION_TOOL, {"variables": ["age"]})]
                for _index in range(100)),
        }
        talk, result, lines, prompts = self.chat(
            state, script.factory, "List them all.", "Read age again and again.", "")
        (runner,) = script.runners
        self.assertEqual(LIMIT + 1 + STALLS, runner.requests)
        limit = card_conversation.LIMIT_LINE.format(limit=LIMIT)
        stall = card_conversation.STALL_LINE.format(stalls=STALLS)
        self.assertEqual(1, sum(limit in line for line in lines))
        self.assertEqual(1, sum(stall in line for line in lines))
        self.assertLess(next(i for i, line in enumerate(lines) if limit in line),
                        next(i for i, line in enumerate(lines) if stall in line))
        rows = self.log_rows()
        self.assertEqual(LIMIT + 1 + STALLS, len(rows))
        self.assertTrue(all(row["attempt_id"].endswith("-general") for row in rows))
        self.assertEqual(1, len({row["attempt_id"] for row in rows}))
        self.assertEqual({"requests": LIMIT + 1 + STALLS,
                          "tokens": (LIMIT + 1 + STALLS) * 1200}, state.usage)

    def test_10_escape_cuts_a_message_and_the_next_one_waits(self):
        opened = []
        state = self.state(review_of("urban", talks=lambda: True,
                                     again=lambda: opened.append(1) or "done"))
        script = GeneralScript()
        script.cut_calls = [(general_tools.CHANGE_TOOL, {"variable": "urban"})]
        script.replies = {"Which code is urban?": "Code 1."}

        def release_later(_prompt):
            timer = threading.Timer(1.0, script.release.set)
            timer.daemon = True
            timer.start()

        talk, result, lines, prompts = self.chat(
            state, script.factory, f"{BLOCK} change urban.", release_later,
            "Which code is urban?", "", keys=script.keys)
        self.assertEqual("done", result)
        self.assertEqual(1, sum(card_conversation.CUT_LINE in line for line in lines))
        self.assertEqual(1, lines.count(card_conversation.WAIT_LINE))
        # (C) The card that the cut message queued never opens.
        self.assertEqual([], opened)
        self.assertEqual({}, state.card_requests)
        statuses = [row["status"] for row in self.log_rows()]
        self.assertEqual(["completed", "interrupted", "completed"], statuses)
        # (W) The next message keeps the number of the cut message, and it is
        # answered.
        self.assertEqual([(1, "Which code is urban?", "Code 1.")],
                         [(turn.number, turn.text, turn.reply) for turn in talk.turns])
        self.assertIn("cut", [row["kind"] for row in self.transcript()])

    def test_11_a_turn_error_stops_the_agent_and_the_next_message_starts_again(self):
        state = self.state(review_of("urban"))
        script = GeneralScript()
        script.replies = {"Which code is urban?": "Code 1."}
        script.failures = {"Why?": GatewayError(500)}
        code, lines, prompts = self.fake_run(
            [review_of("urban")], *OPEN, "Which code is urban?", "Why?", "And code 2?",
            "", runner_factory=script.factory)
        # (W) The run ends with 0, so the do-file step still runs.
        self.assertEqual(0, code, "\n".join(lines))
        self.assertIn(general_agent.AGENT_STOPPED.format(
            reason="the gateway gave HTTP 500"), " ".join(lines))
        first, second = script.runners
        self.assertEqual(2, len(first.openings))
        (opening,) = second.openings
        self.assertEqual("general_agent_task", opening["message_type"])
        self.assertEqual("And code 2?", opening["person_message"])
        self.assertEqual(2, opening["person_message_number"])
        (earlier,) = opening["earlier_turns"]
        self.assertEqual((1, "Which code is urban?", "Code 1."),
                         (earlier["number"], earlier["person_message"], earlier["reply"]))
        self.assertEqual(6, len(prompts))
        del state

    def test_11_an_error_outside_a_turn_stops_the_agent_and_the_box_comes_back(self):
        state = self.state(review_of("urban"))
        script = GeneralScript()
        with mock.patch.object(general_agent, "run_queue",
                               side_effect=OSError("an invented disk fault")):
            talk, result, lines, prompts = self.chat(state, script.factory, "urban", "")
        self.assertEqual("done", result)
        self.assertIn(general_agent.AGENT_STOPPED.format(reason="OSError"), " ".join(lines))
        self.assertEqual([QUESTION, QUESTION], prompts)
        # (C) A Ctrl-C goes up.
        with mock.patch.object(general_agent, "run_queue", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.chat(state, script.factory, "urban", "")

    def test_11_no_payload_stops_the_agent_and_names_still_work(self):
        opened = []
        state = self.state(review_of("urban", again=lambda: opened.append(1) or "done"),
                           payload=False)
        script = GeneralScript()
        talk, result, lines, prompts = self.chat(state, script.factory,
                                                 "Hello.", "urban", "")
        self.assertIn(general_agent.AGENT_STOPPED.format(reason=general_agent.NO_ANCHOR),
                      " ".join(lines))
        self.assertEqual([1], opened)
        self.assertEqual([], script.runners)

    def test_13_a_bad_pointer_gives_one_row_and_the_list_builds(self):
        bad = review_of("urban", outcome=run_common.RunError("an invented bad pointer"))
        state = self.state(bad, review_of("subnatid1"))
        script = GeneralScript()
        script.plans = {1: [[(general_tools.LIST_TOOL, {})]]}
        talk, result, lines, prompts = self.chat(state, script.factory, "List them.", "")
        (runner,) = script.runners
        rows = {row["name"]: row for row in runner.openings[0]["variables"]}
        self.assertEqual(176, len(rows))
        self.assertEqual(general_tools.ROW_UNREADABLE, rows["urban"]["error"])
        self.assertEqual("approved", rows["subnatid1"]["outcome"])
        listed = {row["name"]: row for row in runner.replies[0]["rows"]}
        self.assertEqual(176, len(listed))
        self.assertEqual(general_tools.ROW_UNREADABLE, listed["urban"]["error"])

    def test_19_a_read_of_a_changed_card_is_progress(self):
        identity = Holder({"result_revision": "a" * 64})
        attempt = self.work / "variables" / "urban" / "attempts" / "invented"
        attempt.mkdir(parents=True)
        state = self.state(review_of("urban", identity=identity, attempt=attempt))
        script = GeneralScript()
        read = [(general_tools.CARD_TOOL, {"variable": "urban"})]
        stalls: list[int] = []

        def after(runner):
            stalls.append(runner.session.consecutive_no_progress)
            if len(stalls) == 2:
                identity.value = {"result_revision": "b" * 64}

        script.after = after
        script.plans = {1: [read, read, read, read]}
        talk, result, lines, prompts = self.chat(state, script.factory, "Read urban.", "")
        # (W) The first read and the read after the change are progress. (C)
        # A read of the same card is no progress.
        self.assertEqual([0, 1, 0, 1], stalls)

    def test_20_an_error_at_a_card_gives_one_line_and_the_next_card_opens(self):
        kept, opened = [], []
        old = self.work / "variables" / "age" / "attempts" / "old-age"

        def broken():
            raise RuntimeError("an invented card error")

        def gateway():
            raise GatewayError(503)

        state = self.state(
            review_of("age", talks=lambda: True, again=broken, attempt=old,
                      keep=lambda path: kept.append(path) or True),
            review_of("urban", talks=lambda: True, again=gateway),
            review_of("subnatid1", again=lambda: opened.append(1) or "done"))
        script = GeneralScript()
        script.plans = {1: [[(general_tools.CHANGE_TOOL, {"variable": "age"}),
                             (general_tools.CHANGE_TOOL, {"variable": "urban"}),
                             (general_tools.OPEN_TOOL, {"variable": "subnatid1"})]]}
        talk, result, lines, prompts = self.chat(state, script.factory, "Fix them.", "")
        text = " ".join(lines)
        self.assertIn(general_agent.QUEUE_FAILED.format(variable="age",
                                                        reason="RuntimeError"), text)
        self.assertIn(general_agent.QUEUE_FAILED.format(
            variable="urban", reason="the gateway gave HTTP 503"), text)
        # The decision of before comes back, the request goes, and the next
        # card opens.
        self.assertEqual([old], kept)
        self.assertEqual({}, state.card_requests)
        self.assertEqual([1], opened)
        failed = [event for event in talk.events if "failed" in event]
        self.assertEqual(["age", "urban"], [event["variable"] for event in failed])
        # (C) A Ctrl-C at a card goes up.

        def interrupt():
            raise KeyboardInterrupt

        state = self.state(review_of("urban", again=interrupt))
        with self.assertRaises(KeyboardInterrupt):
            general_agent.run_queue(general_agent.Chat(say_screen()[0], state,
                                                       survey=self.survey),
                                    [general_tools.QueuedCard("open", "urban")])

    def test_the_document_budget_starts_again_at_each_message(self):
        state = self.state(review_of("urban"))
        script = GeneralScript()
        seen = []

        def spend(runner):
            seen.append(runner.session.questionnaire_tools.whole_read_chars)
            runner.session.questionnaire_tools.whole_read_chars = 99_999
            return [[]]

        script.plans = {1: spend, 2: spend}
        self.chat(state, script.factory, "One.", "Two.", "")
        self.assertEqual([0, 0], seen)


# ---------------------------------------------------------------------------
# the reads
# ---------------------------------------------------------------------------


class TheReadTests(PayloadCase):
    def run_tool(self, state, name, arguments):
        script = GeneralScript()
        script.plans = {1: [[(name, arguments)]]}
        self.chat(state, script.factory, "Read it.", "")
        return script.runners[0].replies[0]

    def test_read_gld_definition_gives_the_page_the_codes_and_the_hold(self):
        state = self.state(review_of("urban"))
        reply = self.run_tool(state, general_tools.DEFINITION_TOOL,
                              {"variables": ["migrated_years", "njobs"]})
        years, njobs = reply["variables"]
        self.assertIn("## Definition", years["page"])
        self.assertEqual(["replace migrated_years = . if migrated_binary != 1"],
                         years["fixed_lines"])
        self.assertTrue(years["template_block"].startswith("*<_migrated_years_>"))
        self.assertNotIn("hold", years)
        self.assertEqual("held", njobs["kind"])
        self.assertTrue(njobs["hold"])
        # (C) Too many variables or an unknown name is refused.
        names = list(general_tools.agent_names())[:general_tools.MAX_DEFINITIONS + 1]
        reply = self.run_tool(state, general_tools.DEFINITION_TOOL, {"variables": names})
        self.assertEqual("refused", reply["status"])
        reply = self.run_tool(state, general_tools.DEFINITION_TOOL,
                              {"variables": ["no_such_name"]})
        self.assertEqual("refused", reply["status"])

    def test_read_dofile_block_names_its_source(self):
        attempt = self.work / "variables" / "urban" / "attempts" / "invented"
        state = self.state(review_of("urban", attempt=attempt))
        # The template, with no draft and no card block.
        reply = self.run_tool(state, general_tools.BLOCK_TOOL, {"variable": "urban"})
        self.assertEqual(general_tools.FROM_TEMPLATE, reply["source"])
        self.assertIsNone(reply["block"])
        reply = self.run_tool(state, general_tools.BLOCK_TOOL,
                              {"variable": "migrated_binary"})
        self.assertEqual("* Not harmonized: not in the scope of the agents",
                         reply["placeholder"])
        # rendered-block.do of the card.
        attempt.mkdir(parents=True)
        (attempt / proposal_review.RENDERED_BLOCK).write_text(
            "*<_urban_>\n\tgen byte urban = 1\n*</_urban_>\n")
        reply = self.run_tool(state, general_tools.BLOCK_TOOL, {"variable": "urban"})
        self.assertEqual(general_tools.FROM_CARD, reply["source"])
        self.assertIn("gen byte urban = 1", reply["block"])
        # The newest do-file draft wins.
        folder = self.work / "full-test-run" / "run-1" / "iteration-001"
        folder.mkdir(parents=True)
        (folder / "candidate.do").write_text(
            "* head\n*<_urban_>\n\t* Note: An invented note.\n\tgen byte urban = 2\n"
            "*</_urban_>\n*<_male_>\n*</_male_>\n")
        (folder / "export.json").write_text(json.dumps(
            {"candidate": "candidate.do", "status": "ready_for_verification"}))
        reply = self.run_tool(state, general_tools.BLOCK_TOOL, {"variable": "urban"})
        self.assertEqual(general_tools.FROM_DRAFT, reply["source"])
        self.assertEqual("*<_urban_>\n\t* Note: An invented note.\n\tgen byte urban = 2\n"
                         "*</_urban_>", reply["block"])
        self.assertEqual("run-1/iteration-001", reply["draft"])
        self.assertTrue(reply["template_block"].startswith("*<_urban_>"))

    def test_read_card_gives_its_parts_and_refuses_a_variable_with_no_card(self):
        state = self.state(review_of("urban"))
        reply = self.run_tool(state, general_tools.CARD_TOOL, {"variable": "migrated_binary"})
        self.assertEqual("refused", reply["status"])
        reply = self.run_tool(state, general_tools.CARD_TOOL, {"variable": "urban"})
        self.assertEqual("approved", reply["outcome"])
        reply = self.run_tool(state, general_tools.CARD_TOOL,
                              {"variable": "urban", "parts": ["nothing"]})
        self.assertEqual("refused", reply["status"])

    def test_every_section_payload_gives_the_same_column_profiles(self):
        # (W) The agent reads the data through the payload of its anchor, the
        # first variable with a payload. So the payload of each agent must
        # give the same columns: the column profiles and the categorical
        # profiles. Added (2026-11-02, the general agent, check round 1).
        columns, categories = {}, {}
        for agent in schema_catalog.AGENTS:
            payload = section_run._load_or_build_payload(self.survey, section=agent.code)
            inputs = section_session.fill_inputs(self.survey, payload, section=agent.code,
                                                 names=[agent.variables[0]])
            columns[agent.code] = section_session._canonical_json(
                inputs.shared.get("columns") or [])
            categories[agent.code] = section_session._canonical_json(
                {key: value for key, value in inputs.categorical.items()
                 if key not in ("section", "generated_at_utc")})
        self.assertGreater(len(columns), 1)
        first = columns[schema_catalog.AGENTS[0].code]
        # The profiles hold columns, so the comparison is not of two empty lists.
        self.assertGreater(len(json.loads(first)), 1)
        for code in columns:
            with self.subTest(agent=code):
                self.assertEqual(first, columns[code])
                self.assertEqual(categories[schema_catalog.AGENTS[0].code],
                                 categories[code])


# ---------------------------------------------------------------------------
# the card of a request in a GEO run: talk_first and NO_CARD_AGENT
# ---------------------------------------------------------------------------


REQUEST = {"first": "Put Gamma in code 2.",
           "earlier": [{"number": 1, "at": "2026-11-02", "text": "Which codes?",
                        "reply": "Region has 3 codes."}]}


class TheShowCardTests(unittest.TestCase):
    """The GEO run of test_section_run with a run state that holds a request
    of the chat for subnatid1, as run_queue sets it before the card opens."""

    def setUp(self):
        self.case = section_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def run_geo(self, *answers, **options):
        seeded = []
        talks = []

        class Seeded(section_run.RunState):
            def __init__(inner):
                super().__init__()
                inner.card_requests = json.loads(json.dumps({"subnatid1": REQUEST}))
                seeded.append(inner)

        def talk(survey, payload, *, variable, card_attempt, screen, first_message=None,
                 earlier_messages=(), **_options):
            screen.line(f"TALK {variable}")
            talks.append({"variable": variable, "first": first_message,
                          "earlier": list(earlier_messages)})
            return False

        with mock.patch.object(section_run, "RunState", Seeded), \
                mock.patch.object(card_conversation, "KEYS", lambda: None):
            code, lines = self.case.run_section(section_tests.Script(), *answers,
                                                talk=talk, **options)
        return code, lines, talks, seeded[0]

    def test_26_the_card_talks_first_on_the_words_of_the_chat(self):
        code, lines, talks, state = self.run_geo("a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        (talk,) = talks
        self.assertEqual(("subnatid1", REQUEST["first"], REQUEST["earlier"]),
                         (talk["variable"], talk["first"], talk["earlier"]))
        # (W) No [s] typed: the talk comes first, then the keys of the card.
        self.assertEqual(["subnatid1 > a"],
                         [line for line in lines if line.startswith("subnatid1 > ")])
        self.assertLess(lines.index("TALK subnatid1"), lines.index("subnatid1 > a"))
        self.assertEqual({}, state.card_requests)
        self.assertNotIn(general_agent.NO_CARD_AGENT.format(variable="subnatid1"), lines)
        # (C) The card with no request gets no talk.
        self.assertNotIn("TALK urban", lines)

    def test_26_a_review_with_no_talk_first_shows_its_keys_with_one_line(self):
        def plain(root, *, screen, converse=None, pair=None, billable=True):
            return proposal_review.review_attempt(root, screen=screen, converse=converse,
                                                  pair=pair, billable=billable)

        code, lines, talks, state = self.run_geo("a", "a", review_attempt=plain)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], talks)
        self.assertEqual(1, lines.count(general_agent.NO_CARD_AGENT.format(
            variable="subnatid1")))
        self.assertEqual({}, state.card_requests)
        self.assertIn("subnatid1 approved", " ".join(lines))


# ---------------------------------------------------------------------------
# the whole run: the card agent, the reopen, the replay
# ---------------------------------------------------------------------------


FIRST = "Which code of Urban_Rural is urban?"
SECOND = "Put the rural households in code 0 and keep urban in 1."
THIRD = "Look at age, hsize, educat5 and year, and show me urban again."
FOURTH = "In subnatid1, put Gamma in its own code."
NOTE = "An invented caveat of the region codes."
FAIL_REVIEW: set[str] = set()
FAIL_RUN: set[str] = set()
# The variables whose next recalculate raises a gateway fault (HTTP 503).
FAIL_RECALCULATE: set[str] = set()


@functools.wraps(proposal_review.review_attempt)
def failing_review(root, **options):
    """The review of the run, which raises for a variable of FAIL_REVIEW."""
    if Path(root).parent.parent.name in FAIL_REVIEW:
        raise RuntimeError("an invented card error")
    return proposal_review.review_attempt(root, **options)


def failing_inputs(real):
    """section_run._runtime_inputs, which raises an execution error for a
    variable of FAIL_RUN, so its card is the local-failure card."""
    def inputs(survey, payload, proposal, shared, task, *, variable, **options):
        if variable in FAIL_RUN:
            raise proposal_executor.ProposalExecutionError("an invented failure")
        return real(survey, payload, proposal, shared, task, variable=variable,
                    **options)
    return inputs


def chat_factory(general, others):
    """One factory for a whole run: the general session gets the runner of
    ``general``, and every other session the runner of ``others``."""
    def factory(provider, system, tools, dispatch, *, observer=None):
        if any(tool.get("name") == general_tools.LIST_TOOL for tool in tools):
            return general.factory(provider, system, tools, dispatch,
                                   observer=observer)
        return others.factory(provider, system, tools, dispatch, observer=observer)

    factory.general_agent = True
    return factory


class WholeRunCase(unittest.TestCase):
    """The whole runs of run_fixtures with the chat at the end. A subclass
    makes its runs in ``runs``. The talk of each card is a fake that records
    its first message and changes nothing; the subnatid1 talk saves a note.
    This class has no test of its own."""

    @classmethod
    def setUpClass(cls):
        cls.holder = rf.RunCase()
        cls.holder.setUp()
        cls.survey = cls.holder.survey
        cls.work = cls.holder.work
        cls.talks: list[dict] = []
        cls.recalculated: list[str] = []
        cls.states: list = []
        try:
            cls.runs()
        except BaseException:
            cls.holder.doCleanups()
            raise

    @classmethod
    def tearDownClass(cls):
        FAIL_REVIEW.clear()
        FAIL_RUN.clear()
        FAIL_RECALCULATE.clear()
        cls.holder.doCleanups()

    @classmethod
    def runs(cls):
        raise NotImplementedError

    @classmethod
    def ask_with(cls, keys, chat):
        defaults = dict(zip(rf.card_names(), rf.card_answers()))
        names = sorted({*defaults, *keys}, key=len, reverse=True)
        queues = {name: list(value) for name, value in keys.items()}
        typed = list(chat)
        lines: list[str] = []
        prompts: list[str] = []
        asked = [0]

        def ask(prompt):
            asked[0] += 1
            if asked[0] > 500:
                return None
            if prompt.startswith(QUESTION):
                answer = typed.pop(0) if typed else None
            # CHANGED (2026-11-14, the general agent): a yes at the agent
            # question, so the chat opens.
            elif prompt.startswith(section_run.AGENT_ASK):
                answer = "yes"
            elif prompt.startswith(section_run.EARLIER_QUESTION):
                answer = ""
            else:
                name = next((name for name in names if prompt.startswith(name + " > ")),
                            None)
                if name is None:
                    answer = ""
                elif name in queues and queues[name]:
                    answer = queues[name].pop(0)
                else:
                    answer = defaults.get(name, "k")
            prompts.append(prompt)
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        return ask, lines, prompts

    @classmethod
    def run_once(cls, factory, keys, chat):
        ask, lines, prompts = cls.ask_with(keys, chat)
        real_end = section_run.end_review
        real_recalculate = section_run.recalculate

        def end_review(screen, state, **options):
            cls.states.append(state)
            return real_end(screen, state, **options)

        def recalculate(state, name, before):
            cls.recalculated.append(name)
            if name in FAIL_RECALCULATE:
                FAIL_RECALCULATE.discard(name)
                raise GatewayError(503)
            return real_recalculate(state, name, before)

        def talk(survey, payload, *, variable, card_attempt, first_message=None,
                 earlier_messages=(), **_options):
            cls.talks.append({"variable": variable, "first": first_message,
                              "earlier": list(earlier_messages)})
            if variable == "subnatid1":
                proposal_review.save_do_file_notes(Path(card_attempt), [NOTE])
            return False

        with mock.patch.object(section_run, "end_review", end_review), \
                mock.patch.object(section_run, "recalculate", recalculate), \
                mock.patch.object(section_run, "_runtime_inputs",
                                  failing_inputs(section_run._runtime_inputs)), \
                mock.patch.object(card_conversation, "KEYS", lambda: None):
            code = survey_run.run(cls.survey, say=lines.append, ask=ask,
                                  runner_factory=factory, talk=talk,
                                  review_attempt=failing_review)
        return code, lines, prompts

    def current(self, variable):
        pointer = json.loads((self.work / "variables" / variable / "current.json")
                             .read_text())
        return self.work / pointer["attempt_ref"]


class TheWholeRunTests(WholeRunCase):
    """One whole run of run_fixtures with the chat at its end, then a replay
    of the finished survey."""

    @classmethod
    def runs(cls):
        cls.run_one()
        cls.run_two()

    @classmethod
    def run_one(cls):
        general = GeneralScript()
        others = rf.RunScript()
        factory = chat_factory(general, others)

        def third(runner):
            FAIL_REVIEW.add("age")
            FAIL_RUN.add("year")
            return [[(general_tools.CHANGE_TOOL, {"variable": name})
                     for name in ("age", "hsize", "educat5", "year")]
                    + [(general_tools.OPEN_TOOL, {"variable": "urban"})]]

        def fourth(runner):
            FAIL_REVIEW.clear()
            FAIL_RUN.clear()
            return [[(general_tools.CHANGE_TOOL, {"variable": "subnatid1"})]]

        general.replies = {1: "Code 1 of Urban_Rural is urban."}
        general.plans = {
            2: [[(general_tools.CHANGE_TOOL, {"variable": "urban", "messages": [1, 2]})]],
            3: third, 4: fourth}
        cls.general = general
        cls.code1, cls.lines1, cls.prompts1 = cls.run_once(
            factory, {"urban": ["a", "a", "a"], "subnatid1": ["a", None],
                      "year": ["k"]},
            [FIRST, SECOND, THIRD, FOURTH, ""])
        cls.state1 = cls.states[-1]

    @classmethod
    def run_two(cls):
        cls.refuse = refusing_factory()
        cls.talks_before = len(cls.talks)
        cls.code2, cls.lines2, cls.prompts2 = cls.run_once(
            cls.refuse, {"urban": ["a"]}, ["Urban", ""])
        cls.state2 = cls.states[-1]

    def text1(self):
        return "\n".join(self.lines1)

    def test_the_first_run_ends_with_0(self):
        self.assertEqual(0, self.code1, self.text1())
        self.assertEqual(4, sum(prompt.startswith(QUESTION) for prompt in self.prompts1))

    def test_5_the_card_agent_gets_the_exact_words_and_the_card_changes(self):
        urban = [item for item in self.talks if item["variable"] == "urban"]
        # (W) One talk only: the change of message 2. open_card gives no talk.
        (talk,) = urban
        self.assertEqual(SECOND, talk["first"])
        (earlier,) = talk["earlier"]
        self.assertEqual((1, FIRST, "Code 1 of Urban_Rural is urban."),
                         (earlier["number"], earlier["text"], earlier["reply"]))
        # The card agent started at once: no [s] was typed on the urban card.
        self.assertEqual(["urban > a"] * 3,
                         [line for line in self.lines1 if line.startswith("urban > ")])
        # The decision at the card replaces the old one.
        current = self.current("urban")
        self.assertIn("-urban-reopened-", current.name)
        self.assertEqual("approved", proposal_review.outcome(current))
        self.assertIn("urban", self.state1.approved)
        self.assertIn("urban", self.recalculated)
        # The next message holds the event of the card.
        (runner,) = self.general.runners
        third = runner.openings[2]
        self.assertEqual("person_message", third["message_type"])
        (event,) = third["events"]
        self.assertEqual(("urban", "change", [1, 2], "approved", "approved"),
                         (event["variable"], event["asked"], event["messages"],
                          event["outcome_before"], event["outcome_after"]))

    def test_6_the_end_of_input_at_a_reopened_card_keeps_the_decision_of_before(self):
        (talk,) = [item for item in self.talks if item["variable"] == "subnatid1"]
        self.assertEqual(FOURTH, talk["first"])
        self.assertEqual([], talk["earlier"])
        current = self.current("subnatid1")
        self.assertNotIn("-reopened-", current.name)
        self.assertEqual("approved", proposal_review.outcome(current))
        self.assertIn("subnatid1", self.state1.approved)
        self.assertEqual([], proposal_review.do_file_notes(current))
        self.assertEqual(1, self.lines1.count(section_run.NOTES_KEPT.format(
            variable="subnatid1")))
        # The end of input at the card ended the chat: no fifth question.
        self.assertEqual(4, sum(line.startswith(QUESTION) for line in self.lines1))

    def test_8_a_card_with_no_card_agent_says_so_once(self):
        text = self.text1()
        # CHANGED (2026-11-14, [s] on every card): the waiting card of hsize
        # and the failed code attempt of year have a card agent now, so the
        # request of the chat opens their talk. The test asserted the line
        # NO_CARD_AGENT and no talk for them. The talk of this test takes no
        # host, so educat5 keeps the line.
        for name in ("educat5",):
            with self.subTest(variable=name):
                self.assertEqual(1, text.count(general_agent.NO_CARD_AGENT.format(
                    variable=name)))
                self.assertFalse([item for item in self.talks if item["variable"] == name])
        for name in ("hsize", "year"):
            with self.subTest(variable=name):
                self.assertEqual(0, text.count(general_agent.NO_CARD_AGENT.format(
                    variable=name)))
                self.assertTrue([item for item in self.talks if item["variable"] == name])
        for name in ("urban", "subnatid1", "age"):
            self.assertEqual(0, text.count(general_agent.NO_CARD_AGENT.format(
                variable=name)))
        # The year copy failed its run, so its card was the local-failure card
        # of a card that code built. The person skipped it there.
        self.assertIn("year > k", self.lines1)
        year = self.current("year")
        self.assertIn("-year-reopened-", year.name)
        self.assertTrue((year / proposal_review.LOCAL_FAILURE_RECORD).is_file())
        self.assertEqual("skip", proposal_review.inspect_attempt(year).decision)

    def test_an_error_at_a_reopened_approved_card_keeps_its_approval(self):
        text = " ".join(self.lines1)
        self.assertIn(general_agent.QUEUE_FAILED.format(variable="age",
                                                        reason="RuntimeError"), text)
        current = self.current("age")
        self.assertNotIn("-reopened-", current.name)
        self.assertEqual("approved", proposal_review.outcome(current))
        self.assertIn("age", self.state1.approved)
        self.assertEqual({}, self.state1.card_requests)
        # The next card of the queue opened.
        # CHANGED (2026-11-14, [s] on every card): the hsize card has a card
        # agent now, so its talk opens in place of the line NO_CARD_AGENT.
        # The test found that line after the failure line. It now finds the
        # hsize card after the failure line, and the talk of hsize.
        failed = text.index(general_agent.QUEUE_FAILED.format(
            variable="age", reason="RuntimeError"))
        self.assertIn("hsize", text[failed:])
        self.assertTrue([item for item in self.talks if item["variable"] == "hsize"])

    def test_14_a_replay_of_the_finished_survey_reaches_the_chat_with_no_request(self):
        self.assertEqual(0, self.code2, "\n".join(self.lines2))
        self.assertEqual([], self.refuse.built)
        self.assertEqual(self.talks_before, len(self.talks))
        self.assertEqual(2, sum(prompt.startswith(QUESTION) for prompt in self.prompts2))
        self.assertIn("urban > a", self.lines2)
        self.assertEqual(0, self.state2.usage["requests"])
        self.assertTrue(any("0 requests" in line for line in self.lines2))


URBAN_CHANGE = "In urban, put code 2 of Urban_Rural in 0."
AGE_CHANGE = "Count age in whole years."


class TheErrorAfterADecisionTests(WholeRunCase):
    """One whole run of run_fixtures with two changes from the chat (Added
    2026-11-02, the general agent, check round 1). Message 1 changes urban:
    the person types [a] on the new card, and then the run of the later
    cards that read urban raises a gateway fault. Message 2 changes age, and
    the age card raises before a decision."""

    @classmethod
    def runs(cls):
        general = GeneralScript()
        others = rf.RunScript()

        def first(runner):
            FAIL_RECALCULATE.add("urban")
            return [[(general_tools.CHANGE_TOOL, {"variable": "urban"})]]

        def second(runner):
            FAIL_RECALCULATE.clear()
            FAIL_REVIEW.add("age")
            return [[(general_tools.CHANGE_TOOL, {"variable": "age"})]]

        general.plans = {1: first, 2: second}
        cls.general = general
        cls.code, cls.lines, cls.prompts = cls.run_once(
            chat_factory(general, others), {"urban": ["a", "a"]},
            [URBAN_CHANGE, AGE_CHANGE, ""])
        cls.state = cls.states[-1]

    def text(self):
        return "\n".join(self.lines)

    def test_the_run_ends_with_0_after_both_errors(self):
        self.assertEqual(0, self.code, self.text())
        self.assertEqual(3, sum(prompt.startswith(QUESTION) for prompt in self.prompts))
        self.assertEqual(["urban"], [name for name in self.recalculated if name == "urban"])

    def test_an_error_after_a_on_the_new_card_keeps_the_new_decision(self):
        # (C) The error came after [a] on the new card, so current.json still
        # names the new approved copy. Before, it named the old attempt again.
        self.assertEqual(["urban > a"] * 2,
                         [line for line in self.lines if line.startswith("urban > ")])
        current = self.current("urban")
        self.assertIn("-urban-reopened-", current.name)
        self.assertEqual("approve", proposal_review.inspect_attempt(current).decision)
        self.assertEqual("approved", proposal_review.outcome(current))
        self.assertIn("urban", self.state.approved)
        self.assertEqual({}, self.state.card_requests)
        # The line names the error, and it does not say that the card did not
        # open.
        line = general_agent.QUEUE_FAILED.format(variable="urban",
                                                 reason="the gateway gave HTTP 503")
        self.assertEqual(1, self.text().count(line))
        self.assertNotIn("did not open", self.text())
        # The next message tells the agent the error and the new outcome.
        (runner,) = self.general.runners
        (event,) = runner.openings[1]["events"]
        self.assertEqual(("urban", "change", "approved", "the gateway gave HTTP 503"),
                         (event["variable"], event["asked"], event["outcome_after"],
                          event["failed"]))

    def test_an_error_before_the_decision_gives_the_old_decision_back(self):
        # (W) The age card raised before a decision, so current.json names the
        # approved attempt of before again.
        text = self.text()
        self.assertIn(general_agent.QUEUE_FAILED.format(variable="age",
                                                        reason="RuntimeError"), text)
        current = self.current("age")
        self.assertNotIn("-reopened-", current.name)
        self.assertEqual("approved", proposal_review.outcome(current))
        self.assertIn("age", self.state.approved)
        attempts = self.work / "variables" / "age" / "attempts"
        copies = [item for item in attempts.iterdir() if "-age-reopened-" in item.name]
        self.assertEqual(1, len(copies))
        self.assertIsNone(proposal_review.inspect_attempt(copies[0]).decision)



# ---------------------------------------------------------------------------
# the calculation and the end of the chat (2026-11-21)
# ---------------------------------------------------------------------------

# The sentence of each chat prompt that has run_calculation.
RUN_AT_ONCE = ("Run a calculation that the question needs at once. Do not ask "
               "the person first.")
CALC = section_session.CALC_TOOL


def raising_asker():
    """A calc_asker whose question raises, and the list of its calls."""
    asked: list = []

    def asker(*_args, **_kwargs):
        def ask(lines):
            asked.append(lines)
            raise AssertionError("the calculation asked a question")
        return ask

    return asked, mock.patch.object(card_conversation, "calc_asker", asker)


class TheCalculationTests(PayloadCase):
    """Added (2026-11-21, the calculation of the general agent). The agent
    uses the card talk version of the calculation tools: no time limit, a
    check every 40 seconds, stop_calculation, and flagged code with no
    typed yes. Owner, 2026-11-16: "it should make sure that it stops asking
    me to run a calculation"."""

    def calc_chat(self, plan, **patches):
        state = self.state(review_of("urban"))
        script = GeneralScript()
        script.plans = {1: plan}
        asked, keyboard = raising_asker()
        with keyboard:
            talk, result, lines, prompts = self.chat(
                state, script.factory, "How many people live in each region?", "")
        self.assertEqual("done", result, "\n".join(lines))
        (runner,) = script.runners
        return runner, asked, lines

    def test_the_agent_has_the_stop_tool_and_the_check_of_40_seconds(self):
        # (W) Flagged code runs with no question, and its file lands in the
        # scratch folder. (C) The ask raises if it comes, so a question
        # fails the test.
        runner, asked, lines = self.calc_chat(
            [[(CALC, {"code": "df.head().to_csv('out.csv')\n'written'"})]])
        self.assertIn(CALC, runner.tools)
        self.assertIn(card_conversation._STOP_CALC_TOOL, runner.tools)
        calc = runner.session.calc
        self.assertEqual(card_conversation.CALC_CHECK_SECONDS, calc.check_seconds)
        self.assertEqual(40, card_conversation.CALC_CHECK_SECONDS)
        self.assertEqual("run", calc.flagged)
        self.assertEqual([], asked)
        (reply,) = runner.replies
        self.assertEqual(("ok", CALC), (reply["status"], reply["tool"]), reply)
        self.assertIn("written", reply["result"])
        self.assertTrue((calc.scratch / "out.csv").is_file())
        self.assertFalse(any("Type yes to run this calculation" in line
                             for line in lines), lines)
        # The step words of the card talk.
        self.assertEqual("Running a calculation",
                         runner.session.status_words(CALC, {"code": "1"}))
        self.assertEqual("Stopping the calculation", runner.session.status_words(
            card_conversation._STOP_CALC_TOOL, {}))
        # The schema says the rule of flagged code and keeps the mask.
        schema = next(tool for tool in runner.session.tools if tool["name"] == CALC)
        self.assertIn("runs at once, with no question", schema["description"])
        self.assertIn("The code cannot read the confirmed dataset again.",
                      schema["description"])
        self.assertEqual(["code"], schema["input_schema"]["required"])
        # (C) The tools of DROPPED stay out after the card talk version.
        for name in general_agent.GeneralSession.DROPPED:
            self.assertNotIn(name, runner.tools)
        self.assertNotIn(card_conversation.MAP_TOOL, runner.tools)

    def test_the_stop_tool_with_no_run_says_so(self):
        # (W) stop_calculation is a tool of the chat, not an unknown tool.
        runner, asked, _lines = self.calc_chat(
            [[(card_conversation._STOP_CALC_TOOL, {})]])
        (reply,) = runner.replies
        self.assertEqual(card_conversation._STOP_CALC_TOOL, reply["tool"])
        self.assertIn("Nothing to stop", reply["result"])
        self.assertNotIn("This chat has no tool", json.dumps(reply))

    def test_a_stalled_run_stops_with_stop_calculation(self):
        # (C) An INVENTED fake child stalls after its step "armed". The
        # check of 1 s (INVENTED, in place of 40 s) gives the stall answer,
        # and stop_calculation ends the run. Before, the general agent had
        # no stop tool and a time limit of 360 s.
        import tempfile  # noqa: PLC0415
        import shutil  # noqa: PLC0415
        tools = section_session._calc_module()
        folder = Path(tempfile.mkdtemp(prefix="calc_stall_"))
        self.addCleanup(shutil.rmtree, folder, True)
        fake = folder / "stall_child.py"
        fake.write_text(
            "import json, sys, time\n"
            "for name in ('started', 'armed'):\n"
            "    sys.stderr.write('CALC_PHASE ' + json.dumps({'phase': name, "
            "'seconds': 0.1}) + '\\n')\n"
            "sys.stderr.flush()\n"
            "time.sleep(600)\n", encoding="utf-8")
        with mock.patch.object(card_conversation, "CALC_CHECK_SECONDS", 1), \
                mock.patch.object(tools, "CPU_REPORT_SECONDS", 0.1), \
                mock.patch.object(tools, "CHILD", fake):
            runner, asked, _lines = self.calc_chat(
                [[(CALC, {"code": "print(len(df))"})],
                 [(card_conversation._STOP_CALC_TOOL, {})]])
        self.assertEqual(["stalled", "stopped"],
                         [reply["status"] for reply in runner.replies], runner.replies)
        self.assertIn("Call stop_calculation", runner.replies[0]["result"])
        self.assertIn("The agent stopped", runner.replies[1]["result"])
        self.assertEqual(set(), tools._LIVE_PROCS)
        self.assertEqual([], asked)

    def test_the_prompt_holds_the_sentence_and_the_stop_tool(self):
        runner, _asked, _lines = self.calc_chat([[]])
        system = " ".join(runner.system.split())
        self.assertIn(RUN_AT_ONCE, system)
        self.assertIn("`stop_calculation`", system)
        text = " ".join(general_agent.GENERAL_PROMPT.read_text(encoding="utf-8").split())
        self.assertIn(RUN_AT_ONCE, text)


class TheEndWordTests(PayloadCase):
    """Added (2026-11-21, the end of a chat). Owner, 2026-11-19: "exit also
    ends every chat". A typed exit or quit ends the chat as Enter does, with
    no request. The do-file step follows."""

    def test_exit_and_quit_end_the_chat_with_no_request(self):
        # (C) No runner is built, so no request goes out.
        for word in ("exit", "quit", "EXIT", " Quit "):
            with self.subTest(word=word):
                script = GeneralScript()
                code, lines, prompts = self.fake_run([review_of("urban")], *OPEN, word,
                                                     runner_factory=script.factory)
                self.assertEqual(0, code, "\n".join(lines))
                self.assertEqual([*BEFORE, QUESTION], prompts)
                self.assertEqual([], script.runners)
                summary = next(index for index, line in enumerate(lines)
                               if "deferred by the plan" in line)
                self.assertTrue(any("0 requests" in line for line in lines[summary:]))
                self.assertEqual("end", self.transcript()[-1]["kind"])

    def test_a_word_after_a_message_ends_the_chat(self):
        state = self.state(review_of("urban"))
        script = GeneralScript()
        talk, result, lines, prompts = self.chat(
            state, script.factory, "Which variables does section 5 hold?", "quit")
        self.assertEqual("done", result)
        (runner,) = script.runners
        self.assertEqual(1, runner.requests)
        self.assertEqual(1, len(runner.openings))

    def test_a_question_with_the_word_goes_to_the_agent(self):
        # (W) A longer text that holds the word is a question.
        state = self.state(review_of("urban"))
        script = GeneralScript()
        message = "Should the do-file exit early when urban is missing?"  # INVENTED
        talk, result, lines, prompts = self.chat(state, script.factory, message, "")
        self.assertEqual("done", result)
        (runner,) = script.runners
        self.assertEqual(message, runner.openings[0]["person_message"])
        self.assertEqual(1, runner.requests)


if __name__ == "__main__":
    unittest.main()
