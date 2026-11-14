"""The talk transcript: every step of an [s] talk, in one file for each talk.

Added (2026-11-12, talk transcript). Owner, 2026-11-12: "i want eveeything
in the loop recorded when i ask a question and it does several round of
calls, i want all the information sent back by the AI as instructions or
tools recorded somewhere. That should not consume extra tokens right".

The GEO tests use the section fixture of test_section_run.py through the
talk case of test_card_talk_followups.py. The talk runs on the real runner
(readiness_chat.build_runner, the Responses transport) with a fake gateway
client, so the tests see each request that goes to the model, byte for
byte. No model call and no network call happen. Every message, reply,
token count, key and address in here is invented. Each rule is tested in
both directions.
"""
from __future__ import annotations

import base64
import contextlib
import io
import itertools
import json
from pathlib import Path
import re
import sys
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
import card_log  # noqa: E402
import file_retry  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import protocol_fakes  # noqa: E402 - Codes/readiness/tests
import readiness_chat  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import talk_transcript  # noqa: E402
import test_card_talk_followups as talk_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402
from transport_control import ToolResult  # noqa: E402

# The real builder of the runner. The fixture replaces
# readiness_chat.build_runner with the factory of the script.
REAL_BUILD = readiness_chat.build_runner
RULES = talk_tests.RULES
QUESTION = "Which column gives the region, and is the recode right?"
SECOND = "How many codes does it have?"
INTERIM = "I read the profile of Region first."
REPLY = "The column Region gives the region. It has 3 codes."
BLOCK = "Wait on this one."
LATE = "An invented reply that came after the cut."
LIMIT = session_limits.MAX_TALK_REQUESTS
STALLS = section_session.MAX_CONSECUTIVE_NO_PROGRESS
# Invented secrets of the fake gateway client. None may reach the file. Each
# one is built from two parts, so the secret scan of the repository
# (pipeline_source.py) does not take this test file for a real secret.
SIGN_IN = "INVENTED-SIGN-IN-VALUE-" + "91f3c2"
SUBSCRIPTION = "INVENTED-SUBSCRIPTION-VALUE-" + "77aa01"
QUERY = "api-version=INVENTED-QUERY-2031"
ADDRESS = f"https://gateway.invented.example/openai/v1?{QUERY}"
SECRETS = (SIGN_IN, SUBSCRIPTION, QUERY, "gateway.invented.example",
           "Authorization", "Bearer")


class GatewayFault(Exception):
    """The stand-in of a gateway error. Its text holds the address and the
    token, as a careless error text could."""

    def __init__(self, status: int = 500) -> None:
        super().__init__(f"Error code: {status} - POST {ADDRESS} with "
                         f"Authorization: Bearer {SIGN_IN}")
        self.status_code = status


class Gateway:
    """The fake gateway client of one talk session (the Responses API).

    Each request is kept as bytes. A step is {"text": ..., "calls": [(name,
    arguments), ...]} or a function of the gateway that gives one (it can
    raise or wait). Arguments that are a string go as they are, so a step
    can send arguments that are no JSON. Each reply has its own token
    counts: 1,000 + n in and 200 + n out for request n."""

    api_key = SIGN_IN
    base_url = ADDRESS
    default_headers = {"Authorization": f"Bearer {SIGN_IN}",
                       "Ocp-Apim-Subscription-Key": SUBSCRIPTION}

    def __init__(self, steps) -> None:
        self.steps = list(steps)
        self.requests: list[bytes] = []
        self.kwargs: list[dict] = []
        self.responses = SimpleNamespace(create=self._create)
        self._ids = 0

    def with_options(self, **_options):
        return self

    def _id(self, prefix: str) -> str:
        self._ids += 1
        return f"{prefix}_{self._ids}"

    def _create(self, **kwargs):
        self.kwargs.append(kwargs)
        self.requests.append(json.dumps(kwargs, sort_keys=True,
                                        ensure_ascii=False).encode("utf-8"))
        number = len(self.requests)
        step = self.steps.pop(0) if self.steps else {"text": "The script is finished."}
        if callable(step):
            step = step(self)
        output = []
        if step.get("text"):
            output.append(SimpleNamespace(type="message", content=[
                SimpleNamespace(type="output_text", text=step["text"])]))
        for name, arguments in step.get("calls", []):
            output.append(SimpleNamespace(
                type="function_call", call_id=self._id("call"), name=name,
                arguments=(arguments if isinstance(arguments, str)
                           else json.dumps(arguments))))
        return SimpleNamespace(
            id=self._id("resp"), status="completed", output=output,
            output_text=step.get("text"),
            usage=SimpleNamespace(input_tokens=1000 + number,
                                  output_tokens=200 + number))

    def opening(self) -> dict:
        """The opening that the first request carried."""
        return json.loads(self.kwargs[0]["input"][0]["content"])

    def outputs(self, request: int) -> list[str]:
        """The tool answers that request ``request`` (from 1) carried."""
        return [item["output"] for item in self.kwargs[request - 1]["input"]
                if item.get("type") == "function_call_output"]


class GatewayScript(run_tests.Script):
    """The GEO script whose talk runs on the real runner with one fake
    gateway for each talk session. ``steps`` gives the steps of a session:
    a list, or a function with no argument that gives a new list."""

    def __init__(self, steps) -> None:
        super().__init__()
        self.steps = steps
        self.gateways: list[Gateway] = []
        self.keys = talk_tests.FakeKeys()
        self.release = threading.Event()

    def factory(self, provider, system, tools, dispatch, *, observer=None):
        if RULES not in system:
            return super().factory(provider, system, tools, dispatch,
                                   observer=observer)
        steps = self.steps() if callable(self.steps) else self.steps
        gateway = Gateway(steps)
        self.gateways.append(gateway)
        chat = readiness_chat
        with mock.patch.object(chat.wb_auth, "shared_client",
                               lambda **_options: gateway), \
                mock.patch.object(chat.wb_auth, "company_model",
                                  lambda: "invented-model"), \
                mock.patch.object(chat.gld_settings, "get",
                                  lambda key, default=None: default):
            return REAL_BUILD(provider, system, tools, dispatch,
                              observer=observer)


def refused_proposal() -> dict:
    """The recode of the card with a strategy that the gate refuses."""
    proposal = geo.subnatid1_recode()
    proposal["construction"]["strategy"] = "invented_strategy"
    return proposal


def three_requests() -> list:
    """One message in three requests: the text of the agent with one read,
    one submission that the gate refuses, and the reply."""
    return [
        {"text": INTERIM,
         "calls": [("read_column_profiles", {"columns": ["Region"]})]},
        {"calls": [("submit_variable_proposal",
                    {"variable": "subnatid1", "proposal": refused_proposal()})]},
        {"text": REPLY},
    ]


class TranscriptCase(talk_tests.GeoTalkCase):
    def files(self, variable: str = "subnatid1") -> list[Path]:
        return talk_transcript.files_of(self.case.survey, variable)

    def steps(self, path: Path | None = None) -> list[dict]:
        if path is None:
            path, = self.files()
        steps, flags = talk_transcript.read_steps(path)
        self.assertEqual([], flags)
        return steps

    def kinds(self, path: Path | None = None) -> list[str]:
        return [step["step"] for step in self.steps(path)]

    def events(self) -> list[dict]:
        log = self.work / card_log.LOG_NAME
        if not log.is_file():
            return []
        events = [json.loads(line) for line in
                  log.read_text(encoding="utf-8").splitlines() if line.strip()]
        for event in events:
            self.assertEqual([], card_log.validate(event), event["event"])
        return events


# ---------------------------------------------------------------------------
# 1. every step of one message, in order
# ---------------------------------------------------------------------------


class TheWholeMessageTests(TranscriptCase):
    def test_three_requests_two_calls_and_a_refusal_are_all_in_the_file(self):
        script = GatewayScript(three_requests())
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn("  │ " + REPLY, lines)
        gateway, = script.gateways
        self.assertEqual(3, len(gateway.requests))
        path, = self.files()
        steps = self.steps(path)
        self.assertEqual(
            ["talk", "person_message", "session", "sent",
             "model_reply", "tool_result", "request",
             "model_reply", "tool_result", "request",
             "model_reply", "request", "turn_end", "talk_end"],
            [step["step"] for step in steps])
        # Each line has its number and its UTC time, in order.
        self.assertEqual(list(range(1, 15)), [step["n"] for step in steps])
        times = [card_log.parse_time(step["at"]) for step in steps]
        self.assertNotIn(None, times)
        self.assertEqual(sorted(times), times)

        # The place: one file for the talk, in the folder of the variable,
        # named by the UTC time and the card attempt.
        card, = self.attempts("subnatid1")
        self.assertEqual(self.work / "talk-transcripts" / "subnatid1", path.parent)
        self.assertRegex(path.name, r"^\d{8}-\d{6}-" + re.escape(card.name)
                         + r"\.jsonl$")

        (talk, person, session, sent, reply1, result1, request1, reply2,
         result2, request2, reply3, request3, end, closed) = steps
        self.assertEqual(
            {"transcript_version": 1, "survey_id": "TST_2024_LFS",
             "run_id": card_log.run_id(), "variable": "subnatid1",
             "section": "GEO", "card_attempt": card.name},
            {key: value for key, value in talk.items()
             if key not in ("n", "at", "step")})
        self.assertEqual(QUESTION, person["text"])

        # The opening as the model got it, in full. It holds the card facts
        # and the first message.
        self.assertEqual("opening", sent["kind"])
        self.assertEqual(1, sent["number"])
        self.assertEqual(gateway.kwargs[0]["input"][0]["content"], sent["text"])
        opening = json.loads(sent["text"])
        self.assertEqual(QUESTION, opening["person_message"])
        self.assertEqual("subnatid1", opening["card"]["variable"])

        # CHANGED (2026-11-12, session record): the system prompt and the
        # tools are in the file in full, one time, beside the hash and the
        # length. Before, the test asserted that they went by hash and name
        # only (the prompt text was not in the file). Owner, 2026-11-12: "I
        # need to see exactly everything".
        system = gateway.kwargs[0]["instructions"]
        self.assertEqual(
            {"name": "card-conversation.md",
             "sha256": talk_transcript.sha256_text(system),
             "characters": len(system), "text": system},
            session["system_prompt"])
        self.assertEqual([tool["name"] for tool in gateway.kwargs[0]["tools"]],
                         session["tools"]["names"])
        self.assertRegex(session["tools"]["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(
            [{"name": tool["name"], "description": tool["description"],
              "input_schema": tool["parameters"]}
             for tool in gateway.kwargs[0]["tools"]], session["tools"]["list"])
        self.assertEqual(
            talk_transcript.sha256_text(
                talk_transcript.canonical(session["tools"]["list"])),
            session["tools"]["sha256"])
        self.assertEqual("invented-model", session["model"])
        self.assertIs(True, session["model_steps"])
        self.assertEqual(LIMIT, session["request_limit"])
        self.assertIn(RULES, system)
        # The prompt is in one step only.
        self.assertEqual(1, sum(RULES in json.dumps(step, ensure_ascii=False)
                                for step in steps))

        # Request 1: the text of the agent, the call with its exact
        # arguments, and the exact answer that the next request carried.
        self.assertEqual(1, reply1["request_no"])
        self.assertEqual(INTERIM, reply1["text"])
        self.assertEqual([{"call_id": "call_1", "name": "read_column_profiles",
                           "arguments": {"columns": ["Region"]}}],
                         reply1["tool_calls"])
        self.assertEqual("call_1", result1["call_id"])
        self.assertEqual("read_column_profiles", result1["name"])
        self.assertEqual("dispatched", result1["outcome"])
        self.assertEqual(gateway.outputs(2), [result1["result"]])
        self.assertIn('"Alpha"', result1["result"])

        # Request 2: the refused proposal, with its exact arguments, the
        # status and the reason of the refusal.
        self.assertEqual(2, reply2["request_no"])
        self.assertEqual("", reply2["text"])
        call, = reply2["tool_calls"]
        self.assertEqual("submit_variable_proposal", call["name"])
        self.assertEqual({"variable": "subnatid1", "proposal": refused_proposal()},
                         call["arguments"])
        self.assertEqual(gateway.outputs(3), [result2["result"]])
        self.assertEqual("repair_required", result2["status"])
        self.assertEqual(json.loads(result2["result"])["detail"], result2["reason"])
        self.assertIn("failed its local schema check", result2["reason"])

        # Request 3: the reply, with no call.
        self.assertEqual(3, reply3["request_no"])
        self.assertEqual(REPLY, reply3["text"])
        self.assertEqual([], reply3["tool_calls"])
        self.assertEqual(REPLY, end["reply"])
        self.assertEqual("empty_message", closed["reason"])

        # Each request has its number, its token counts and its seconds.
        for number, request, tools in (
                (1, request1, ["read_column_profiles"]),
                (2, request2, ["submit_variable_proposal"]),
                (3, request3, [])):
            self.assertEqual(number, request["request_no"])
            self.assertEqual("completed", request["status"])
            self.assertEqual(1000 + number, request["input_tokens"])
            self.assertEqual(200 + number, request["output_tokens"])
            self.assertEqual(tools, request["tool_calls"])
            self.assertEqual(["dispatched"] * len(tools), request["outcomes"])
            self.assertIsInstance(request["elapsed_seconds"], float)
            self.assertGreaterEqual(request["elapsed_seconds"], 0.0)

        # The card log keeps its events. agent_reply names the file, and no
        # step of the transcript is in the card log.
        events = self.events()
        self.assertEqual(["person_message", "revision_submitted",
                          "revision_refused", "agent_reply"],
                         [event["event"] for event in events])
        relative = events[-1]["payload"]["transcript"]
        self.assertEqual(f"talk-transcripts/subnatid1/{path.name}", relative)
        self.assertEqual(path, self.work / relative)
        self.assertEqual({"mode", "tools", "text", "cost", "transcript"},
                         set(events[-1]["payload"]))

    def test_a_talk_with_no_message_makes_no_file(self):
        # The other direction: [s] and an empty line send nothing, so the
        # talk makes no file and no folder.
        script = GatewayScript(three_requests())
        code, lines, text = self.run_geo(script, "yes", "s", "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual([], script.gateways)
        self.assertFalse((self.work / "talk-transcripts").exists())

    def test_a_second_message_goes_into_the_same_file(self):
        script = GatewayScript([{"text": REPLY}, {"text": "It has 3 codes."}])
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, SECOND,
                                         "", "a", "a")
        self.assertEqual(0, code, text)
        gateway, = script.gateways
        steps = self.steps()
        self.assertEqual(
            ["talk", "person_message", "session", "sent", "model_reply",
             "request", "turn_end", "person_message", "sent", "model_reply",
             "request", "turn_end", "talk_end"],
            [step["step"] for step in steps])
        second = [step for step in steps if step["step"] == "sent"][1]
        self.assertEqual("person_message", second["kind"])
        self.assertEqual(2, second["number"])
        # The later message as the model got it.
        self.assertEqual(gateway.kwargs[1]["input"][0]["content"], second["text"])
        # CHANGED (2026-11-14, card procedure): the later message has the
        # key "reminder", the short note of the card procedure.
        self.assertEqual({"message_type": "person_message", "number": 2,
                          "text": SECOND,
                          "reminder": card_conversation.REMINDER_NOTE},
                         json.loads(second["text"]))
        self.assertEqual([1, 2], [step["request_no"] for step in steps
                                  if step["step"] == "request"])


# ---------------------------------------------------------------------------
# 2. the transcript uses no token: the requests do not change
# ---------------------------------------------------------------------------


class TheRequestsTests(TranscriptCase):
    def test_the_requests_are_the_same_bytes_with_and_without_the_transcript(self):
        # Two talks on the same card in one run, with the same message and
        # the same scripted model. The first talk writes its transcript. The
        # second talk has none. Each request of the second talk must equal
        # the request of the first talk, byte for byte.
        script = GatewayScript(three_requests)
        off = mock.patch.object(card_conversation.talk_transcript, "for_talk",
                                return_value=None)

        def without(_prompt):
            off.start()
            self.addCleanup(off.stop)
            # The second talk starts as a first talk of the card.
            card_conversation._RECENT.clear()

        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         without, "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, text)
        first, second = script.gateways
        self.assertEqual(3, len(first.requests))
        self.assertEqual(first.requests, second.requests)
        # The first talk wrote the file, and the second talk wrote none.
        path, = self.files()
        self.assertEqual(3, self.kinds(path).count("model_reply"))
        replies = [event for event in self.events()
                   if event["event"] == "agent_reply"]
        self.assertEqual([True, False],
                         ["transcript" in event["payload"] for event in replies])
        # The cost that the card log counts is the same for the two talks.
        self.assertEqual(
            *[{key: value for key, value in event["payload"]["cost"].items()
               if key != "logged_as"} for event in replies])


class TheRunnerHookTests(unittest.TestCase):
    """The hook of the runner alone, with the protocol fakes."""

    def test_the_hook_changes_no_request_on_each_transport(self):
        # The runner alone, on the three transports of the gateway: the
        # requests with a transcript hook equal the requests with no hook.
        tools = [{"name": "echo", "description": "An invented tool.",
                  "input_schema": {"type": "object", "properties": {}}}]
        steps = [[("echo", {"word": "alpha"}), ("echo", {"word": "beta"})],
                 "An invented reply."]
        for transport in protocol_fakes.TRANSPORTS:
            with self.subTest(transport=transport):
                sent = {}
                for hooked in (True, False):
                    seen: list[dict] = []
                    client = protocol_fakes.make_client(transport, steps)
                    runner = protocol_fakes.build_runner(
                        transport, client, "An invented system text.", tools,
                        lambda name, arguments: f"{name}: {arguments['word']}")
                    if hooked:
                        self.assertIs(True, runner.set_transcript(seen.append))
                    self.assertEqual("An invented reply.",
                                     runner.run_turn("An invented message."))
                    sent[hooked] = json.dumps(client.requests, sort_keys=True)
                    if not hooked:
                        self.assertEqual([], seen)
                        continue
                    self.assertEqual(
                        ["model_reply", "tool_result", "tool_result",
                         "model_reply"], [step["step"] for step in seen])
                    self.assertEqual([1, 1, 1, 2],
                                     [step["request_no"] for step in seen])
                    self.assertEqual(
                        [("echo", '{"word": "alpha"}'), ("echo", '{"word": "beta"}')],
                        [(call["name"], call["arguments"])
                         for call in seen[0]["tool_calls"]])
                    self.assertEqual(["echo: alpha", "echo: beta"],
                                     [step["output"] for step in seen[1:3]])
                    self.assertEqual("An invented reply.", seen[3]["text"])
                self.assertEqual(sent[True], sent[False])

    def test_a_hook_that_fails_does_not_stop_the_turn(self):
        def broken(_step):
            raise OSError("an invented fault of the hook")

        tools = [{"name": "echo", "description": "An invented tool.",
                  "input_schema": {"type": "object", "properties": {}}}]
        client = protocol_fakes.make_client(
            "responses_server", [[("echo", {"word": "alpha"})], "Done."])
        runner = protocol_fakes.build_runner(
            "responses_server", client, "An invented system text.", tools,
            lambda name, arguments: "ok")
        runner.set_transcript(broken)
        self.assertEqual("Done.", runner.run_turn("An invented message."))
        self.assertEqual(2, len(client.requests))


# ---------------------------------------------------------------------------
# 3. a cut, the two stops and the end of input
# ---------------------------------------------------------------------------


class TheStopsTests(TranscriptCase):
    def test_a_cut_message_and_its_late_reply_are_in_the_file(self):
        script = GatewayScript(None)
        self.addCleanup(script.release.set)

        def blocked(_gateway):
            # The request is in flight: Escape, then the wait for the test.
            script.keys.press()
            if not script.release.wait(30):
                raise AssertionError("the blocked request was not released")
            return {"text": LATE}

        script.steps = [blocked, {"text": REPLY}]
        code, lines, text = self.run_geo(
            script, "yes", "s", BLOCK, talk_tests.release(script), QUESTION,
            "", "a", "a", keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertIn("flag  " + card_conversation.CUT_LINE, lines)
        self.assertNotIn(LATE, text)
        steps = self.steps()
        kinds = [step["step"] for step in steps]
        self.assertEqual(1, kinds.count("cut"))
        cut = kinds.index("cut")
        self.assertIs(False, steps[cut]["accepted"])
        # Before the cut: the message, the opening that went, and the row of
        # the cut request.
        self.assertEqual(["talk", "person_message", "session", "sent", "request"],
                         kinds[:cut])
        self.assertEqual(BLOCK, steps[1]["text"])
        self.assertEqual((1, "interrupted"),
                         (steps[cut - 1]["request_no"], steps[cut - 1]["status"]))
        # After the cut: the reply of the cut request came late. The file
        # keeps it, with its tokens, and marks it.
        late = [step for step in steps[cut:] if step.get("text") == LATE]
        self.assertEqual(["model_reply"], [step["step"] for step in late])
        marked = [step for step in steps if step.get("after_cut")]
        self.assertEqual([("request", 1, "completed", 1001, 201)],
                         [(step["step"], step["request_no"], step["status"],
                           step["input_tokens"], step["output_tokens"])
                          for step in marked])
        # The next message goes on in the same file, and gets its reply.
        self.assertEqual(QUESTION,
                         [step["text"] for step in steps
                          if step["step"] == "person_message"][1])
        self.assertEqual([REPLY], [step["reply"] for step in steps
                                   if step["step"] == "turn_end"])
        self.assertEqual("empty_message", steps[-1]["reason"])

    def test_the_limit_the_stall_and_the_end_of_input_are_in_the_file(self):
        script = GatewayScript(None)
        held = {}

        def fresh(gateway):
            # A new set of columns in each request: each one is progress.
            if "sets" not in held:
                names = gateway.opening()["column_names"]
                held["names"] = names
                held["sets"] = itertools.chain.from_iterable(
                    itertools.combinations(names, size)
                    for size in range(1, len(names) + 1))
            return {"calls": [("read_column_profiles",
                               {"columns": list(next(held["sets"]))})]}

        def same(_gateway):
            # A column that the session already read: no progress.
            return {"calls": [("read_column_profiles",
                               {"columns": [held["names"][0]]})]}

        script.steps = [fresh] * LIMIT + [same] * (STALLS + 2)
        # The first message uses its requests. The second message stalls.
        # Then the input ends.
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, SECOND)
        self.assertEqual(2, code, text)
        self.assertIn("flag  " + card_conversation.LIMIT_LINE.format(limit=LIMIT),
                      lines)
        self.assertIn("flag  " + card_conversation.STALL_LINE.format(stalls=STALLS),
                      lines)
        steps = self.steps()
        kinds = [step["step"] for step in steps]
        stops = [step for step in steps if step["step"] == "stop"]
        self.assertEqual([{"reason": "request_limit", "limit": LIMIT},
                          {"reason": "no_progress", "requests": STALLS}],
                         [{key: value for key, value in step.items()
                           if key not in ("n", "at", "step")} for step in stops])
        # The first message has LIMIT requests before its stop, and the
        # second message STALLS requests.
        first = kinds.index("stop")
        second = kinds.index("stop", first + 1)
        self.assertEqual(LIMIT, kinds[:first].count("request"))
        self.assertEqual(LIMIT, kinds[:first].count("model_reply"))
        self.assertEqual(STALLS, kinds[first:second].count("request"))
        self.assertEqual({"step": "talk_end", "reason": "end_of_input"},
                         {key: value for key, value in steps[-1].items()
                          if key not in ("n", "at")})
        self.assertEqual(1, kinds.count("talk_end"))

    def test_a_ctrl_c_while_the_agent_works_ends_the_file(self):
        script = GatewayScript(None)

        def interrupted(_gateway):
            raise KeyboardInterrupt

        script.steps = [{"calls": [("read_column_profiles",
                                    {"columns": ["Region"]})]}, interrupted]
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "a", "a")
        self.assertEqual(130, code, text)
        steps = self.steps()
        # Request 1 is whole. Request 2 got no reply, so it has the row of
        # an interrupted request. Then the talk ends.
        self.assertEqual(
            ["talk", "person_message", "session", "sent", "model_reply",
             "tool_result", "request", "request", "talk_end"],
            [step["step"] for step in steps])
        self.assertEqual([(1, "completed"), (2, "interrupted")],
                         [(step["request_no"], step["status"])
                          for step in steps if step["step"] == "request"])
        self.assertEqual("interrupted", steps[-1]["reason"])

    def test_the_retry_after_a_lost_chain_is_in_the_file(self):
        # The gateway forgets the chain at the second message. The runner
        # then sends the opening again, and the file holds that text too.
        script = GatewayScript(None)

        def lost(_gateway):
            raise RuntimeError("Previous response with id 'resp_1' not found.")

        script.steps = [{"text": REPLY}, lost, {"text": "It has 3 codes."}]
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, SECOND,
                                         "", "a", "a")
        self.assertEqual(0, code, text)
        gateway, = script.gateways
        steps = self.steps()
        sent = [step for step in steps if step["step"] == "sent"]
        self.assertEqual(["opening", "person_message", "retry_after_lost_chain"],
                         [step["kind"] for step in sent])
        self.assertEqual([request["input"][0]["content"]
                          for request in gateway.kwargs],
                         [step["text"] for step in sent])
        self.assertEqual(SECOND, json.loads(sent[2]["text"])["person_message"])
        self.assertEqual([(1, "completed"), (2, "error"), (3, "completed")],
                         [(step["request_no"], step["status"])
                          for step in steps if step["step"] == "request"])
        self.assertEqual(["It has 3 codes."], [step["reply"] for step in steps
                                               if step["step"] == "turn_end"][1:])

    def test_a_reply_inside_the_limit_writes_no_stop(self):
        # The other direction: a message that ends inside its requests has
        # no stop step.
        script = GatewayScript(three_requests())
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        self.assertNotIn("stop", self.kinds())
        self.assertNotIn("cut", self.kinds())


# ---------------------------------------------------------------------------
# 4. a failed write never stops the talk
# ---------------------------------------------------------------------------


class TheFailedWriteTests(TranscriptCase):
    def failing(self, fails: int | None):
        """file_retry.append that refuses the first ``fails`` writes of a
        transcript (None: every write). The card log writes as before."""
        real = file_retry.append
        tried: list[str] = []

        def append(path, text):
            if talk_transcript.FOLDER not in Path(path).parts:
                return real(path, text)
            tried.append(text)
            if fails is None or len(tried) <= fails:
                raise file_retry.FileHeldError("an invented held file")
            return real(path, text)

        return mock.patch.object(file_retry, "append", append), tried

    def test_a_folder_that_refuses_every_write_does_not_stop_the_talk(self):
        script = GatewayScript(three_requests())
        patch, tried = self.failing(None)
        with patch:
            code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                             "a", "a")
        self.assertEqual(0, code, text)
        # The talk ran to its reply, and the run went on.
        self.assertIn("  │ " + REPLY, lines)
        self.assertEqual(3, len(script.gateways[0].requests))
        self.assertIn("subnatid1 approved", text)
        # One dim line, one time. The transcript stops after 3 failed
        # writes, so the other steps of the talk do not wait for the folder.
        self.assertEqual(1, text.count(talk_transcript.FAILED_LINE))
        self.assertEqual(talk_transcript.GIVE_UP, len(tried))
        self.assertEqual([], self.files())
        # The card log is whole, and its reply names no file.
        events = self.events()
        self.assertEqual(["person_message", "revision_submitted",
                          "revision_refused", "agent_reply"],
                         [event["event"] for event in events])
        self.assertNotIn("transcript", events[-1]["payload"])
        self.assertNotIn(card_log.FAILED_LINE, text)

    def test_a_short_lock_loses_no_line(self):
        # The other direction: two writes fail and the third one passes. The
        # lines that waited go with it, in order.
        script = GatewayScript(three_requests())
        patch, tried = self.failing(2)
        with patch:
            code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                             "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(1, text.count(talk_transcript.FAILED_LINE))
        steps = self.steps()
        self.assertEqual(
            ["talk", "person_message", "session", "sent",
             "model_reply", "tool_result", "request",
             "model_reply", "tool_result", "request",
             "model_reply", "request", "turn_end", "talk_end"],
            [step["step"] for step in steps])
        self.assertEqual(list(range(1, 15)), [step["n"] for step in steps])

    def test_a_good_folder_prints_no_line(self):
        script = GatewayScript(three_requests())
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        self.assertNotIn(talk_transcript.FAILED_LINE, text)

    def test_a_reply_with_half_of_an_emoji_loses_no_step(self):
        # The first reply holds a character that UTF-8 cannot encode. Its
        # line and every line after it are in the file.
        half = "I read the profile \ud83d of Region first."
        script = GatewayScript([
            {"text": half,
             "calls": [("read_column_profiles", {"columns": ["Region"]})]},
            {"text": INTERIM,
             "calls": [("read_column_profiles", {"columns": ["Region"]})]},
            {"text": REPLY}])
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        self.assertEqual(3, len(script.gateways[0].requests))
        self.assertNotIn(talk_transcript.FAILED_LINE, text)
        path, = self.files()
        steps = self.steps(path)
        self.assertEqual(
            ["talk", "person_message", "session", "sent",
             "model_reply", "tool_result", "request",
             "model_reply", "tool_result", "request",
             "model_reply", "request", "turn_end", "talk_end"],
            [step["step"] for step in steps])
        self.assertEqual(list(range(1, 15)), [step["n"] for step in steps])
        # The reader of the file gets the text as the model sent it.
        self.assertEqual(half, steps[4]["text"])
        self.assertEqual(INTERIM, steps[7]["text"])
        self.assertEqual(REPLY, steps[12]["reply"])
        # The file is UTF-8, with the half as its JSON escape.
        self.assertIn(b"I read the profile \\ud83d of Region first.",
                      path.read_bytes())
        # The reader command prints the talk on a UTF-8 output.
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="utf-8")
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, talk_transcript.main([str(path), "--full"]))
            out.flush()
        printed = raw.getvalue().decode("utf-8")
        self.assertIn("agent: I read the profile \\ud83d of Region first.",
                      printed)
        self.assertIn("end of the talk", printed)

    def test_a_text_that_utf8_can_encode_stays_as_it_is(self):
        # The other direction: the escape touches no other character. The
        # words are invented (Georgian and an emoji).
        words = "რეგიონი \U0001f600"
        talk = talk_transcript.TalkTranscript(
            self.case.survey, variable="subnatid1", section="GEO",
            card_attempt="card-invented")
        self.assertTrue(talk.write("person_message", text=words))
        self.assertTrue(talk.write("model_reply", request_no=1,
                                   text="half \udc00 here", tool_calls=[]))
        self.assertTrue(talk.write("turn_end", reply=words))
        self.assertFalse(talk.failed)
        self.assertIn(words.encode("utf-8"), talk.path.read_bytes())
        self.assertEqual([words, "half \udc00 here", words],
                         [step.get("text", step.get("reply"))
                          for step in self.steps(talk.path)[1:]])
        # An output that is not UTF-8 does not stop the reader.
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="cp1252")
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, talk_transcript.main([str(talk.path)]))
            out.flush()
        self.assertIn(b"person:", raw.getvalue())
        self.assertIn(b"\\u10e0", raw.getvalue())

    def test_a_transcript_that_cannot_be_made_does_not_stop_the_talk(self):
        script = GatewayScript(three_requests())
        with mock.patch.object(talk_transcript, "TalkTranscript",
                               side_effect=OSError("an invented fault")):
            code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                             "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn("  │ " + REPLY, lines)
        self.assertEqual([], self.files())


# ---------------------------------------------------------------------------
# 5. a page file by its name and size, and no secret
# ---------------------------------------------------------------------------


class TheContentTests(TranscriptCase):
    def test_a_page_image_is_in_the_file_by_reference_only(self):
        script = GatewayScript(None)

        def page(gateway):
            tool, = [item for item in gateway.kwargs[0]["tools"]
                     if item["name"] == "read_questionnaire_pages"]
            document = tool["parameters"]["properties"]["document_id"]["enum"][-1]
            return {"calls": [("read_questionnaire_pages",
                               {"document_id": document, "pages": [1],
                                "image": True})]}

        script.steps = [page, {"text": REPLY}]
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        gateway, = script.gateways
        # The model got the page as a file, with its bytes.
        attached, = [part for item in gateway.kwargs[1]["input"]
                     if item.get("role") == "user" for part in item["content"]]
        encoded = attached["file_data"].split("base64,", 1)[1]
        size = len(base64.b64decode(encoded))
        self.assertGreater(size, 100)
        # The file names the document, the page and the size, and holds no
        # byte of the page.
        result, = [step for step in self.steps() if step["step"] == "tool_result"]
        self.assertEqual([{"filename": attached["filename"], "bytes": size}],
                         result["attachments"])
        answer = json.loads(result["result"])
        self.assertEqual([1], answer["pages"])
        self.assertEqual(answer["document_id"] + "-pages-1.pdf",
                         attached["filename"])
        path, = self.files()
        written = path.read_text(encoding="utf-8")
        self.assertNotIn(encoded, written)
        self.assertNotIn(encoded[:40], written)
        self.assertNotIn("base64", written)

    def test_a_text_result_has_no_attachment(self):
        # The other direction: a text answer has no attachment field.
        script = GatewayScript(three_requests())
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        for step in self.steps():
            self.assertNotIn("attachments", step)

    def test_the_attachment_of_a_tool_result_keeps_its_name_and_size_only(self):
        data = b"%PDF-1.4 invented page bytes " * 9
        encoded = base64.b64encode(data).decode("ascii")
        output = ToolResult('{"document_id":"invented","pages":[4]}', [{
            "type": "input_file", "filename": "invented-pages-4.pdf",
            "file_data": "data:application/pdf;base64," + encoded}])
        step = talk_transcript._runner_step({
            "step": "tool_result", "request_no": 1, "call_id": "call_1",
            "name": "read_questionnaire_pages", "outcome": "dispatched",
            "output": output})
        self.assertEqual([{"filename": "invented-pages-4.pdf", "bytes": len(data)}],
                         step["attachments"])
        self.assertEqual('{"document_id":"invented","pages":[4]}', step["result"])
        self.assertNotIn(encoded, json.dumps(step))

    def test_arguments_that_are_no_json_stay_as_the_model_wrote_them(self):
        script = GatewayScript([
            {"calls": [("read_column_profiles", '{"columns": ["Regi')]},
            {"text": REPLY}])
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        steps = self.steps()
        reply, = [step for step in steps if step["step"] == "model_reply"
                  and step["tool_calls"]]
        self.assertEqual([{"call_id": "call_1", "name": "read_column_profiles",
                           "arguments_text": '{"columns": ["Regi'}],
                         reply["tool_calls"])
        # The call did not run, and the file keeps the answer that the
        # model got for it.
        result, = [step for step in steps if step["step"] == "tool_result"]
        self.assertEqual("malformed", result["outcome"])
        self.assertEqual(script.gateways[0].outputs(2), [result["result"]])

    def test_no_secret_of_the_runner_is_in_the_file(self):
        # The fake client holds a token, a key, headers and an address with
        # a query. The first message gets its reply. The second message gets
        # a gateway error whose text holds the address and the token.
        script = GatewayScript(None)

        def fault(_gateway):
            raise GatewayFault(500)

        script.steps = [*three_requests(), fault, fault]
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, SECOND,
                                         "a", "a")
        self.assertEqual(0, code, text)
        self.assertIn("The conversation stopped: the gateway gave HTTP 500.", text)
        gateway, = script.gateways
        # The error went once more (the server retry), so 5 requests went.
        self.assertEqual(5, len(gateway.requests))
        steps = self.steps()
        errors = [step for step in steps if step.get("status") == "error"]
        self.assertEqual([(4, "GatewayFault"), (5, "GatewayFault")],
                         [(step["request_no"], step["error_type"])
                          for step in errors])
        self.assertEqual({"step": "talk_end", "reason": "error",
                          "error": "the gateway gave HTTP 500"},
                         {key: value for key, value in steps[-1].items()
                          if key not in ("n", "at")})
        path, = self.files()
        written = path.read_text(encoding="utf-8")
        for secret in SECRETS:
            with self.subTest(secret=secret):
                self.assertNotIn(secret, written)
        # The other direction: the check can see a secret. The client holds
        # each one, and the error text holds the address and the token.
        self.assertIn(SIGN_IN, str(GatewayFault()))
        self.assertIn(QUERY, gateway.base_url)
        self.assertIn(SUBSCRIPTION, json.dumps(gateway.default_headers))
        self.assertIn("model_reply", written)


# ---------------------------------------------------------------------------
# 6. the reader
# ---------------------------------------------------------------------------


def read(*arguments: str) -> tuple[int, str, str]:
    """The reader command: its exit code, its output and its error text."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = talk_transcript.main(list(arguments))
    return code, out.getvalue(), err.getvalue()


class TheReaderTests(TranscriptCase):
    def setUp(self):
        super().setUp()
        script = GatewayScript(three_requests())
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        self.path, = self.files()
        self.card, = self.attempts("subnatid1")

    def test_show_prints_the_message_then_each_request(self):
        code, out, err = read(str(self.case.survey), "--show", "subnatid1")
        self.assertEqual((0, ""), (code, err))
        lines = out.splitlines()
        self.assertEqual(f"File: {self.path}", lines[0])
        self.assertEqual(f"Talk on subnatid1 (GEO), card {self.card.name}", lines[1])
        self.assertRegex(lines[2], r"^Survey TST_2024_LFS, started "
                         r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} UTC$")
        body = [re.sub(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}  ", "TIME  ", line)
                for line in lines[3:]]
        reason = json.loads(self.steps()[8]["result"])["detail"]
        self.assertEqual([
            "",
            "TIME  person:",
            "  " + QUESTION,
        ], body[:3])
        self.assertRegex(body[3], r"^  session \S+-GEO-talk-\S+-subnatid1: model "
                         r"invented-model, \d+ tools, prompt [0-9a-f]{12} "
                         r"\([0-9,]+ characters\)$")
        self.assertRegex(body[4], r"^  sent: opening, [0-9,]+ characters$")
        self.assertEqual([
            "  request 1",
            "    agent: " + INTERIM,
            '    call read_column_profiles: {"columns": ["Region"]}',
        ], body[5:8])
        # A long result shows its start and its length.
        self.assertRegex(body[8], r'^    result of read_column_profiles: '
                         r'\{"categories":\{"Region":.* \.\.\. \([0-9,]+ '
                         r'characters, --full prints all\)$')
        self.assertRegex(body[9], r"^    end of the request: completed, 1,001 "
                         r"tokens in, 201 tokens out, [0-9.]+ seconds$")
        self.assertEqual("  request 2", body[10])
        self.assertTrue(body[11].startswith(
            '    call submit_variable_proposal: {"variable": "subnatid1", '
            '"proposal": {'), body[11])
        # A refusal shows its status and its reason.
        self.assertEqual("    result of submit_variable_proposal "
                         f"(repair_required): {reason}", body[12])
        self.assertRegex(body[13], r"^    end of the request: completed, 1,002 "
                         r"tokens in, 202 tokens out, [0-9.]+ seconds$")
        self.assertEqual(["  request 3", "    agent: " + REPLY], body[14:16])
        self.assertEqual(["  reply: " + REPLY, "",
                          "TIME  end of the talk: an empty message"], body[17:])
        # The short form holds no opening and no whole result.
        self.assertNotIn('"Gamma"', out)
        self.assertNotIn("card_conversation_task", out)

    def test_full_prints_each_text_in_full(self):
        code, out, err = read(str(self.case.survey), "--show", "subnatid1",
                              "--full")
        self.assertEqual((0, ""), (code, err))
        steps = self.steps()
        # The whole result, the whole opening, the whole arguments and the
        # tool names.
        self.assertIn(steps[5]["result"], out)
        self.assertIn(steps[3]["text"], out)
        self.assertIn(json.dumps(steps[7]["tool_calls"][0]["arguments"],
                                 ensure_ascii=False), out)
        self.assertIn("    tools: read_column_profiles, ", out)
        self.assertNotIn("--full prints all", out)

    def test_one_file_prints_alone(self):
        code, out, err = read(str(self.path))
        self.assertEqual((0, ""), (code, err))
        _, shown, _ = read(str(self.case.survey), "--show", "subnatid1")
        self.assertEqual(shown, out)

    def test_every_talk_of_the_variable_prints_in_time_order(self):
        older = self.path.with_name("20200101-000000-" + self.card.name + ".jsonl")
        older.write_text(self.path.read_text(encoding="utf-8"), encoding="utf-8")
        code, out, err = read(str(self.case.survey), "--show", "subnatid1")
        self.assertEqual((0, ""), (code, err))
        self.assertEqual([f"File: {older}", f"File: {self.path}"],
                         [line for line in out.splitlines()
                          if line.startswith("File: ")])

    def test_a_variable_with_no_talk_and_a_bad_place(self):
        self.assertEqual((0, "No talk transcript for urban.\n", ""),
                         read(str(self.case.survey), "--show", "urban"))
        code, out, err = read(str(self.case.survey))
        self.assertEqual((2, ""), (code, out))
        self.assertIn("--show needs a variable name", err)
        code, out, err = read(str(self.case.survey), "--show", "../urban")
        self.assertEqual((2, ""), (code, out))
        code, out, err = read(str(self.case.survey / "no-such-folder"),
                              "--show", "urban")
        self.assertEqual((2, ""), (code, out))
        self.assertIn("does not exist", err)

    def test_a_line_that_is_no_json_gets_a_flag(self):
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write("an invented broken line\n")
        code, out, err = read(str(self.path))
        self.assertEqual((0, ""), (code, err))
        self.assertEqual(f"Line 15 of {self.path.name} cannot be read.",
                         out.splitlines()[-1])
        self.assertIn("  reply: " + REPLY, out)

    def test_the_reader_writes_no_file(self):
        before = sorted(path.relative_to(self.work).as_posix()
                        for path in self.work.rglob("*"))
        size = self.path.stat().st_size
        read(str(self.case.survey), "--show", "subnatid1", "--full")
        self.assertEqual(before, sorted(path.relative_to(self.work).as_posix()
                                        for path in self.work.rglob("*")))
        self.assertEqual(size, self.path.stat().st_size)


# ---------------------------------------------------------------------------
# 7. the card log of an old talk does not change
# ---------------------------------------------------------------------------


class TheCardLogTests(unittest.TestCase):
    def talk_events(self, transcript: bool) -> tuple[list[dict], Path]:
        """The card events of the talk of an old test (the scripted runner
        of test_section_run.py, one question and one change), with and
        without the transcript."""
        case = talk_tests.TheDirectInstructionTests(
            methodName="test_no_word_list_and_a_neutral_help_line")
        case.setUp()
        self.addCleanup(case.doCleanups)
        script = run_tests.Script()
        # The question gets a reply in text, and SET submits the proposal.
        script.talk_with = talk_tests.submit_on_set
        script.talk_reply = REPLY
        patches = [] if transcript else [mock.patch.object(
            card_conversation.talk_transcript, "for_talk", return_value=None)]
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            code, lines, text = case.run_geo(
                script, "yes", "s", QUESTION, talk_tests.SET, "a", "a")
        self.assertEqual(0, code, text)
        log = case.work / card_log.LOG_NAME
        events = [json.loads(line) for line in
                  log.read_text(encoding="utf-8").splitlines()]
        for event in events:
            self.assertEqual([], card_log.validate(event), event["event"])
        return events, case.work

    def test_the_events_are_the_same_but_for_the_path_in_agent_reply(self):
        def plain(events):
            shown = []
            for event in events:
                payload = json.loads(json.dumps(event["payload"]))
                payload.pop("transcript", None)
                # The attempt ids hold the time of the run.
                for holder in (payload, payload.get("cost") or {}):
                    holder.pop("logged_as", None)
                payload.pop("proposal", None)
                shown.append((event["event"], event["actor"], payload))
            return shown

        with_file, work = self.talk_events(True)
        without, bare = self.talk_events(False)
        self.assertEqual(plain(without), plain(with_file))
        self.assertIn("revision_accepted", [event["event"] for event in with_file])
        # Only agent_reply names the file, and only when the talk has one.
        named = [event["event"] for event in with_file
                 if "transcript" in event["payload"]]
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. Its agent_reply names the
        # file too. It was 2 events.
        self.assertEqual(["agent_reply", "agent_reply", "agent_reply"], named)
        self.assertFalse(any("transcript" in event["payload"] for event in without))
        self.assertEqual(1, len(list((work / "talk-transcripts").rglob("*.jsonl"))))
        self.assertFalse((bare / "talk-transcripts").exists())

    def test_a_runner_with_no_hook_still_gets_the_steps_of_the_session(self):
        # The scripted runner of the old tests has no transcript hook. The
        # file then holds the steps of the session, and says that the
        # replies and the tool answers are missing.
        events, work = self.talk_events(True)
        path, = (work / "talk-transcripts" / "subnatid1").glob("*.jsonl")
        steps, flags = talk_transcript.read_steps(path)
        self.assertEqual([], flags)
        kinds = [step["step"] for step in steps]
        self.assertNotIn("model_reply", kinds)
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. It was 2 requests.
        self.assertEqual(3, kinds.count("request"))
        self.assertIs(False, steps[kinds.index("session")]["model_steps"])
        # CHANGED (2026-11-14, change result): the steps of the request after
        # the accepted change come after talk_end. It read steps[-1].
        self.assertEqual("accepted", steps[kinds.index("talk_end")]["reason"])
        self.assertEqual("request", kinds[-2])
        self.assertIn("    This runner does not report the replies and the "
                      "tool results.", talk_transcript.transcript_lines(steps))

    def test_the_schema_takes_the_path_only_in_its_form(self):
        base = card_log.make_event(
            survey_id="TST_2024_LFS", run_id="20261112-101500", agent="GEO",
            variable="subnatid1", event="agent_reply", actor="model",
            attempt_id="invented-attempt",
            payload={"mode": "change", "tools": [], "text": REPLY})
        good = json.loads(json.dumps(base))
        good["payload"]["transcript"] = (
            "talk-transcripts/subnatid1/20261112-101500-invented-attempt.jsonl")
        self.assertEqual([], card_log.validate(base))
        self.assertEqual([], card_log.validate(good))
        for bad in ("/etc/passwd", "talk-transcripts/../card-log.jsonl",
                    "talk-transcripts/subnatid1/a/b.jsonl",
                    "talk-transcripts/subnatid1/talk.txt", 7):
            with self.subTest(bad=bad):
                event = json.loads(json.dumps(base))
                event["payload"]["transcript"] = bad
                self.assertNotEqual([], card_log.validate(event))


if __name__ == "__main__":
    unittest.main()
