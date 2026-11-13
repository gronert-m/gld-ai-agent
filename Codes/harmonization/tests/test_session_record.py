"""The session record: every agent session of the run in one file, the full
instructions, the private thinking and the token report.

Added (2026-11-12, session record). Owner, 2026-11-12: "I want to audit
everything at some point, how the agent thinks and uses tools, and I want
it to be more efficient in token use. [...] I need to see exactly
everything."

The sessions run on the real runner (readiness_chat.build_runner) with a
fake gateway client, so the tests see each request that goes to the model,
byte for byte. No model call and no network call happen. Every prompt,
reply, page, search, token count and reason in here is invented. Each rule
is tested in both directions.
"""
from __future__ import annotations

import contextlib
import csv
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import export_repair  # noqa: E402
import file_retry  # noqa: E402
import protocol_fakes  # noqa: E402 - Codes/readiness/tests
import readiness_chat  # noqa: E402
import second_look  # noqa: E402
import talk_transcript  # noqa: E402
import test_card_talk_followups as talk_tests  # noqa: E402
import test_export_repair as repair_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_talk_transcript as base  # noqa: E402

REAL_BUILD = readiness_chat.build_runner
FOLDER = talk_transcript.SESSION_FOLDER
# The three characters that str.splitlines() takes for the end of a line,
# and that the writer keeps as they are inside a text.
SEPARATORS = (" ", " ", "\u0085")
THOUGHT = "An invented summary of the thinking of the model."


def real_runner(gateway, system, tools, dispatch, observer=None):
    """The real runner on the Responses transport, with a fake gateway."""
    chat = readiness_chat
    with mock.patch.object(chat.wb_auth, "shared_client",
                           lambda **_options: gateway), \
            mock.patch.object(chat.wb_auth, "company_model",
                              lambda: "invented-model"), \
            mock.patch.object(chat.gld_settings, "get",
                              lambda key, default=None: default):
        return REAL_BUILD("company", system, tools, dispatch, observer=observer)


def sent_tools(gateway) -> list[dict]:
    """The tools of the first request, in the form of the session."""
    return [{"name": tool["name"], "description": tool["description"],
             "input_schema": tool["parameters"]}
            for tool in gateway.kwargs[0]["tools"]]


def read(path: Path) -> list[dict]:
    steps, flags = talk_transcript.read_steps(path)
    assert flags == [], flags
    return steps


def session_files(work: Path, agent: str) -> list[Path]:
    place = Path(work) / FOLDER / agent
    return sorted(place.glob("*.jsonl")) if place.is_dir() else []


class WholeRunScript(base.GatewayScript):
    """The GEO script whose every session runs on the real runner: the
    find, the fill and the talk. The find and the fill answer as the
    scripted model of test_section_run.py does."""

    def __init__(self, steps=()) -> None:
        super().__init__(list(steps))
        self.by_kind: dict[str, list[base.Gateway]] = {}

    def _first(self, gateway):
        opening = json.loads(gateway.kwargs[0]["input"][0]["content"])
        kind = opening["message_type"]
        self.by_kind.setdefault(kind, []).append(gateway)
        calls = (self.find(opening) if kind == "section_find_task"
                 else self.fill(opening))
        return {"text": "An invented line of the agent.", "calls": calls}

    def factory(self, provider, system, tools, dispatch, *, observer=None):
        if base.RULES in system:
            return super().factory(provider, system, tools, dispatch,
                                   observer=observer)
        gateway = base.Gateway([self._first, {"text": "Done."}])
        return real_runner(gateway, system, tools, dispatch, observer)


class GeoCase(talk_tests.GeoTalkCase):
    """One GEO run on the real runner."""

    def run_whole(self, record: bool = True):
        script = WholeRunScript()
        with contextlib.ExitStack() as stack:
            if not record:
                stack.enter_context(mock.patch.object(
                    talk_transcript, "record_session", return_value=None))
            code, lines, text = self.run_geo(script, "yes", "a", "a")
        self.assertEqual(0, code, text)
        return script


def geo_run(record: bool):
    """A GEO run in a new survey folder: (the script, the Work folder)."""
    case = GeoCase(methodName="run_whole")
    case.setUp()
    try:
        script = case.run_whole(record)
        files = {agent: [read(path) for path in session_files(case.work, agent)]
                 for agent in ("section-find", "section-fill")}
        return script, files
    finally:
        case.doCleanups()


# ---------------------------------------------------------------------------
# 1. the reader keeps a step whose text holds a line separator
# ---------------------------------------------------------------------------


class TheReaderFaultTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_a_text_with_a_line_separator_loses_no_step(self):
        transcript = talk_transcript.SessionTranscript(
            self.root, agent="invented-agent", session_id="invented-1")
        texts = [f"An invented line.{mark}The next invented line."
                 for mark in SEPARATORS]
        for text in texts:
            self.assertIs(True, transcript.write("tool_result", result=text))
        self.assertIs(True, transcript.write("turn_end", reply="Done."))
        raw = transcript.path.read_text(encoding="utf-8")
        # The writer keeps the three characters as they are, so the cut of
        # str.splitlines() gives more parts than the file has steps. That
        # was the fault.
        for mark in SEPARATORS:
            self.assertIn(mark, raw)
        self.assertEqual(5, raw.count("\n"))
        self.assertEqual(8, len(raw.splitlines()))

        def whole(part: str) -> bool:
            try:
                return isinstance(json.loads(part), dict)
            except ValueError:
                return False

        # With the cut of before, only the first and the last line are
        # whole steps. The three steps with a text were lost.
        self.assertEqual(2, sum(whole(part) for part in raw.splitlines()))
        steps, flags = talk_transcript.read_steps(transcript.path)
        self.assertEqual([], flags)
        self.assertEqual(["agent_session", "tool_result", "tool_result",
                          "tool_result", "turn_end"],
                         [step["step"] for step in steps])
        self.assertEqual(texts, [step["result"] for step in steps[1:4]])
        self.assertEqual([1, 2, 3, 4, 5], [step["n"] for step in steps])

    def test_a_line_that_is_no_json_still_gets_its_flag(self):
        # The other direction: the reader still flags a bad line, with the
        # number of the line in the file.
        transcript = talk_transcript.SessionTranscript(
            self.root, agent="invented-agent", session_id="invented-2")
        transcript.write("turn_end", reply="Done.")
        with open(transcript.path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write("this line is no JSON\n")
        steps, flags = talk_transcript.read_steps(transcript.path)
        self.assertEqual(2, len(steps))
        self.assertEqual([f"Line 3 of {transcript.path.name} cannot be read."],
                         flags)


# ---------------------------------------------------------------------------
# 2. the find and the fill of a section each write a session file
# ---------------------------------------------------------------------------


class TheFindAndFillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script, cls.files = geo_run(True)
        cls.bare_script, cls.bare_files = geo_run(False)

    def gateway(self, kind: str, script=None) -> base.Gateway:
        gateway, = (script or self.script).by_kind[kind]
        return gateway

    def check_session(self, agent: str, kind: str, tool: str):
        steps, = self.files[agent]
        gateway = self.gateway(kind)
        kinds = [step["step"] for step in steps]
        self.assertEqual("agent_session", kinds[0])
        self.assertEqual("session", kinds[1])
        self.assertEqual("sent", kinds[2])
        self.assertEqual("turn_end", kinds[-1])
        self.assertEqual(list(range(1, len(steps) + 1)),
                         [step["n"] for step in steps])
        head, session, sent = steps[:3]
        self.assertEqual("TST_2024_LFS", head["survey_id"])
        self.assertEqual(agent, head["agent"])
        self.assertEqual("GEO", head["section"])
        self.assertEqual(head["session_id"], session["session_attempt"])

        # The system prompt in full, one time, beside its hash.
        system = gateway.kwargs[0]["instructions"]
        self.assertGreater(len(system), 1000)
        self.assertEqual(system, session["system_prompt"]["text"])
        self.assertEqual(talk_transcript.sha256_text(system),
                         session["system_prompt"]["sha256"])
        self.assertEqual(len(system), session["system_prompt"]["characters"])
        self.assertEqual(1, kinds.count("session"))
        self.assertEqual(1, sum("system_prompt" in step for step in steps))

        # Each tool in full, as the request carried it.
        self.assertEqual(sent_tools(gateway), session["tools"]["list"])
        self.assertEqual([item["name"] for item in sent_tools(gateway)],
                         session["tools"]["names"])
        self.assertIn(tool, session["tools"]["names"])
        for item in session["tools"]["list"]:
            self.assertEqual({"name", "description", "input_schema"}, set(item))
        self.assertEqual(
            len(talk_transcript.canonical(session["tools"]["list"])),
            session["tools"]["characters"])
        self.assertIs(True, session["model_steps"])
        self.assertEqual("invented-model", session["model"])

        # The opening as the model got it, and each reply and tool answer.
        self.assertEqual("opening", sent["kind"])
        self.assertEqual(gateway.kwargs[0]["input"][0]["content"], sent["text"])
        replies = [step for step in steps if step["step"] == "model_reply"]
        results = [step for step in steps if step["step"] == "tool_result"]
        requests = [step for step in steps if step["step"] == "request"]
        self.assertEqual(len(gateway.requests), len(requests))
        self.assertEqual(len(gateway.requests), len(replies))
        self.assertEqual("An invented line of the agent.", replies[0]["text"])
        self.assertIn(tool, [call["name"] for call in replies[0]["tool_calls"]])
        self.assertEqual(len(replies[0]["tool_calls"]), len(results))
        for number, request in enumerate(requests, start=1):
            self.assertEqual(number, request["request_no"])
            self.assertEqual(1000 + number, request["input_tokens"])
            self.assertEqual(200 + number, request["output_tokens"])
        return steps, gateway

    def test_the_find_writes_its_session_file(self):
        steps, gateway = self.check_session(
            "section-find", "section_find_task", "submit_section_find")
        result, = [step for step in steps if step["step"] == "tool_result"]
        self.assertEqual("accepted", result["status"])

    def test_the_fill_writes_its_session_file(self):
        steps, gateway = self.check_session(
            "section-fill", "section_fill_task", "submit_variable_proposal")
        results = [step for step in steps if step["step"] == "tool_result"]
        self.assertEqual(["accepted", "accepted"],
                         [json.loads(step["result"])["status"]
                          for step in results])

    def test_the_requests_are_the_same_bytes_with_and_without_the_record(self):
        # The second run has no record: it wrote no session file.
        self.assertEqual({"section-find": [], "section-fill": []},
                         self.bare_files)
        # The find: each request of the run with the record equals the
        # request of the run without it, byte for byte.
        with_record = self.gateway("section_find_task")
        without = self.gateway("section_find_task", self.bare_script)
        self.assertEqual(1, len(with_record.requests))
        self.assertEqual(with_record.requests, without.requests)

        # The fill. The two runs are in two survey folders, and the opening
        # of a fill names two hashes of files of its folder (the assembly
        # manifest and the categorical profiles). Each run has its own two
        # values, with and without the record. The test reads the two
        # values from the opening of each run and puts a fixed word in
        # their place. Every other byte must be equal.
        def fixture_hashes(gateway) -> list[str]:
            shared = gateway.opening()["shared_payload"]
            return [shared["categorical_profiles"]["sha256"],
                    shared["input_revision"]["assembly_manifest"]["sha256"]]

        def plain(gateway) -> list[bytes]:
            requests = []
            for request in gateway.requests:
                for number, value in enumerate(fixture_hashes(gateway)):
                    self.assertRegex(value, r"^[0-9a-f]{64}$")
                    request = request.replace(
                        value.encode("ascii"),
                        f"<fixture hash {number}>".encode("ascii"))
                requests.append(request)
            return requests

        with_record = self.gateway("section_fill_task")
        without = self.gateway("section_fill_task", self.bare_script)
        self.assertEqual(1, len(with_record.requests))
        self.assertEqual([len(request) for request in with_record.requests],
                         [len(request) for request in without.requests])
        self.assertEqual(plain(with_record), plain(without))


# ---------------------------------------------------------------------------
# 3. the repair of the export writes a session file
# ---------------------------------------------------------------------------


# export_repair.TOOLS has each tool in the wrapper form of chat completions
# ({"type": "function", "function": {...}}). The real runner reads the name
# of a tool at its top level, so it does not take that form (a fault of
# before this build, named in the report of the build). The tests give the
# same three tools in the form of the runner, so the session makes requests.
FLAT_TOOLS = [{"name": tool["function"]["name"],
               "description": tool["function"]["description"],
               "input_schema": tool["function"]["parameters"]}
              for tool in export_repair.TOOLS]


class TheExportRepairTests(repair_tests.Fixture):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(export_repair, "TOOLS", FLAT_TOOLS)
        patch.start()
        self.addCleanup(patch.stop)

    def repair(self, record: bool = True, append=None):
        gateway = base.Gateway([
            {"text": "An invented line of the repair agent.",
             "calls": [("read_export_block", {"block": "age"})]},
            {"calls": [("submit_export_repair", self.patch)]},
            {"text": "Done."}])

        def factory(provider, system, tools, dispatch, observer=None):
            return real_runner(gateway, system, tools, dispatch, observer)

        with contextlib.ExitStack() as stack:
            if not record:
                stack.enter_context(mock.patch.object(
                    talk_transcript, "record_session", return_value=None))
            if append is not None:
                stack.enter_context(mock.patch.object(file_retry, "append", append))
            session = self.session(factory=factory)
            result, report = session.run()
        self.assertEqual("passed", report["status"])
        self.assertEqual(1, session.repairs)
        self.assertTrue(session.audit_complete)
        return gateway, session

    def files(self) -> list[Path]:
        return session_files(self.survey / "Work" / "harmonization",
                             "export-repair")

    def test_the_repair_writes_its_session_file(self):
        gateway, session = self.repair()
        path, = self.files()
        steps = read(path)
        self.assertEqual(
            ["agent_session", "session", "sent",
             "model_reply", "tool_result", "request",
             "model_reply", "tool_result", "request", "turn_end"],
            [step["step"] for step in steps])
        head, started, sent = steps[:3]
        self.assertEqual({"agent": "export-repair", "session_id": "test",
                          "survey_id": "TST_2026_LFS"},
                         {key: head[key] for key in
                          ("agent", "session_id", "survey_id")})
        self.assertEqual(export_repair.SYSTEM, started["system_prompt"]["text"])
        self.assertEqual(gateway.kwargs[0]["instructions"],
                         started["system_prompt"]["text"])
        self.assertEqual(FLAT_TOOLS, started["tools"]["list"])
        self.assertEqual(sent_tools(gateway), started["tools"]["list"])
        self.assertEqual(["read_export_block", "submit_export_repair",
                          "explain_export_failure"], started["tools"]["names"])
        self.assertEqual(export_repair.MAX_REQUESTS, started["request_limit"])
        self.assertEqual(gateway.kwargs[0]["input"][0]["content"], sent["text"])
        self.assertEqual("An invented line of the repair agent.",
                         steps[3]["text"])
        self.assertEqual(gateway.outputs(2), [steps[4]["result"]])
        self.assertEqual({"block": "age"}, steps[3]["tool_calls"][0]["arguments"])
        self.assertEqual(self.patch, steps[6]["tool_calls"][0]["arguments"])
        self.assertEqual("saved", steps[7]["status"])

    def test_the_requests_are_the_same_bytes_with_and_without_the_record(self):
        with_record, _ = self.repair()
        self.assertEqual(1, len(self.files()))
        other = TheExportRepairTests(methodName="repair")
        other.setUp()
        self.addCleanup(other.doCleanups)
        without, _ = other.repair(record=False)
        self.assertEqual([], other.files())
        self.assertEqual(2, len(with_record.requests))

        def plain(gateway, case):
            # The block text holds the folder of the fixture, which has a
            # new name in each test. Nothing else is replaced.
            return [request.replace(case.survey.parent.as_posix().encode("utf-8"),
                                    b"<folder>")
                    for request in gateway.requests]

        self.assertEqual(plain(with_record, self), plain(without, other))

    def test_a_write_that_fails_never_stops_the_repair(self):
        real = file_retry.append
        tried: list[str] = []

        def append(path, text):
            if FOLDER not in Path(path).parts:
                return real(path, text)
            tried.append(text)
            raise file_retry.FileHeldError("an invented held file")

        gateway, session = self.repair(append=append)
        # The repair passed with its two requests and its whole request
        # log. The record stopped after 3 failed writes and made no file.
        self.assertEqual(2, len(gateway.requests))
        self.assertEqual(talk_transcript.GIVE_UP, len(tried))
        self.assertEqual([], self.files())
        self.assertEqual([], session.log_flags)
        log = self.folder.parent / "repair-requests.jsonl"
        self.assertEqual(2, len(log.read_text(encoding="utf-8").splitlines()))


class TheSecondLookTests(unittest.TestCase):
    """The lens of the second look, built alone on the real runner."""

    FLAGS = {"flags": [{"variable": "urban", "reason": "An invented reason."}]}

    def look(self, record: bool):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve() / "Work" / "harmonization"
        gateway = base.Gateway([{"calls": [(second_look.LENS_TOOL, self.FLAGS)]},
                                {"text": "Done."}])
        with contextlib.ExitStack() as stack:
            if not record:
                stack.enter_context(mock.patch.object(
                    talk_transcript, "record_session", return_value=None))
            lens = second_look.Lens(
                section="GEO", part={"invented": "part"}, judged=["urban"],
                runner_factory=lambda provider, system, tools, dispatch,
                observer=None: real_runner(gateway, system, tools, dispatch,
                                           observer),
                status=None, request_log_path=root / "request-log" / "lens.jsonl",
                output_root=root, batch_id="invented-batch",
                survey_id="TST_2024_LFS")
            self.assertEqual({"urban": "An invented reason."}, lens.run())
        return gateway, session_files(root, second_look.LENS_AGENT)

    def test_the_lens_writes_its_session_file_and_changes_no_request(self):
        gateway, files = self.look(True)
        bare, none = self.look(False)
        self.assertEqual([], none)
        self.assertEqual(1, len(gateway.requests))
        self.assertEqual(gateway.requests, bare.requests)
        path, = files
        steps = read(path)
        self.assertEqual(["agent_session", "session", "sent", "model_reply",
                          "tool_result", "request", "turn_end"],
                         [step["step"] for step in steps])
        self.assertEqual(gateway.kwargs[0]["instructions"],
                         steps[1]["system_prompt"]["text"])
        self.assertEqual(second_look.LENS_PROMPT.name,
                         steps[1]["system_prompt"]["name"])
        self.assertEqual(sent_tools(gateway), steps[1]["tools"]["list"])
        self.assertEqual(self.FLAGS, steps[3]["tool_calls"][0]["arguments"])
        self.assertEqual("accepted", steps[4]["status"])


# ---------------------------------------------------------------------------
# 4. the card talk holds the full instructions, one time for each text
# ---------------------------------------------------------------------------


class TheCardTalkTests(base.TranscriptCase):
    def test_the_talk_holds_the_prompt_and_each_tool_in_full(self):
        script = base.GatewayScript(base.three_requests())
        code, lines, text = self.run_geo(script, "yes", "s", base.QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        gateway, = script.gateways
        steps = self.steps()
        session, = [step for step in steps if step["step"] == "session"]
        self.assertEqual(gateway.kwargs[0]["instructions"],
                         session["system_prompt"]["text"])
        self.assertIn(base.RULES, session["system_prompt"]["text"])
        self.assertEqual(sent_tools(gateway), session["tools"]["list"])
        # The talk keeps its folder, and gets no session file.
        self.assertEqual([], session_files(self.work, "card-conversation"))
        self.assertFalse((self.work / FOLDER).exists())

    def test_a_second_session_of_one_file_gives_the_hash_only(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        transcript = talk_transcript.SessionTranscript(
            tmp.name, agent="invented-agent", session_id="invented-3")
        tools = [{"name": "echo", "description": "An invented tool.",
                  "input_schema": {"type": "object", "properties": {}}}]
        first = transcript.session_fields(
            session_attempt="a", model="invented-model",
            system="An invented system text.", tools=tools)
        again = transcript.session_fields(
            session_attempt="b", model="invented-model",
            system="An invented system text.", tools=tools)
        other = transcript.session_fields(
            session_attempt="c", model="invented-model",
            system="Another invented system text.", tools=tools)
        self.assertEqual("An invented system text.", first["system_prompt"]["text"])
        self.assertEqual(tools, first["tools"]["list"])
        self.assertNotIn("text", again["system_prompt"])
        self.assertNotIn("list", again["tools"])
        self.assertEqual(first["system_prompt"]["sha256"],
                         again["system_prompt"]["sha256"])
        self.assertEqual(first["tools"]["sha256"], again["tools"]["sha256"])
        # The other direction: a new prompt is written in full.
        self.assertEqual("Another invented system text.",
                         other["system_prompt"]["text"])
        self.assertNotIn("list", other["tools"])


# ---------------------------------------------------------------------------
# 5. the private thinking, on each transport
# ---------------------------------------------------------------------------


class ThinkingResponses(protocol_fakes.FakeResponses):
    """The Responses fake whose first reply holds a reasoning item with a
    summary, and whose usage reports the reasoning tokens."""

    def _create(self, **kwargs):
        reply = super()._create(**kwargs)
        if self.accepted == 1:
            reply.output.insert(0, SimpleNamespace(
                type="reasoning", id="rs_invented", encrypted_content="x" * 40,
                summary=[SimpleNamespace(type="summary_text", text=THOUGHT)]))
            reply.usage = SimpleNamespace(
                input_tokens=10, output_tokens=9,
                output_tokens_details=SimpleNamespace(reasoning_tokens=7))
        elif self.accepted == 2:
            # A reasoning item with an empty summary: its type only.
            reply.output.insert(0, SimpleNamespace(type="reasoning", summary=[]))
        return reply


class ThinkingChat(protocol_fakes.FakeChatCompletions):
    """The chat fake whose first reply holds the reasoning text on the
    message, and whose usage reports the reasoning tokens."""

    def _create(self, **kwargs):
        reply = super()._create(**kwargs)
        if self.accepted == 1:
            reply.choices[0].message.reasoning_content = THOUGHT
            reply.usage = SimpleNamespace(
                prompt_tokens=10, completion_tokens=9,
                completion_tokens_details=SimpleNamespace(reasoning_tokens=7))
        return reply


class TheThinkingTests(unittest.TestCase):
    TOOLS = [{"name": "echo", "description": "An invented tool.",
              "input_schema": {"type": "object", "properties": {}}}]
    STEPS = [[("echo", {"word": "alpha"})], "An invented reply."]

    def turn(self, transport: str, hooked: bool):
        client = (ThinkingChat if transport == "chat"
                  else ThinkingResponses)(self.STEPS)
        seen: list[dict] = []
        records: list[dict] = []
        runner = protocol_fakes.build_runner(
            transport, client, "An invented system text.", self.TOOLS,
            lambda name, arguments: f"{name}: {arguments['word']}")
        runner.set_observer(records.append)
        if hooked:
            self.assertIs(True, runner.set_transcript(seen.append, turns=True))
        self.assertEqual("An invented reply.",
                         runner.run_turn("An invented message."))
        return json.dumps(client.requests, sort_keys=True), seen, records

    def test_a_reply_with_reasoning_is_in_the_steps_on_each_transport(self):
        for transport in protocol_fakes.TRANSPORTS:
            with self.subTest(transport=transport):
                sent, seen, records = self.turn(transport, True)
                bare, nothing, bare_records = self.turn(transport, False)
                # The record changes no request and no request record.
                self.assertEqual(bare, sent)
                self.assertEqual([], nothing)
                plain = [{key: value for key, value in record.items()
                          if key not in ("elapsed_seconds", "prep_seconds",
                                         "sign_in_seconds")}
                         for record in records]
                self.assertEqual(plain, [
                    {key: value for key, value in record.items()
                     if key not in ("elapsed_seconds", "prep_seconds",
                                    "sign_in_seconds")}
                    for record in bare_records])
                self.assertEqual(
                    ["sent", "model_reply", "tool_result", "request",
                     "model_reply", "request", "turn_end"],
                    [step["step"] for step in seen])
                first, second = seen[1], seen[4]
                self.assertEqual(7, first["reasoning_tokens"])
                self.assertNotIn("reasoning_tokens", second)
                if transport == "chat":
                    self.assertEqual([{"type": "reasoning", "text": THOUGHT}],
                                     first["other_items"])
                    self.assertEqual([], second["other_items"])
                else:
                    self.assertEqual(
                        [{"type": "reasoning", "summary": THOUGHT,
                          "encrypted_characters": 40}], first["other_items"])
                    self.assertEqual([{"type": "reasoning"}],
                                     second["other_items"])
                # The request record has the same count of reasoning tokens.
                self.assertEqual(7, seen[3]["reasoning_tokens"])
                self.assertIsNone(seen[5]["reasoning_tokens"])
                self.assertEqual({"step": "sent", "kind": "opening", "number": 1,
                                  "text": "An invented message."}, seen[0])
                self.assertEqual("An invented reply.", seen[6]["reply"])

    def test_the_reader_prints_the_thinking(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        client = ThinkingResponses(self.STEPS)
        runner = protocol_fakes.build_runner(
            "responses_server", client, "An invented system text.", self.TOOLS,
            lambda name, arguments: "ok")
        runner.set_observer(lambda record: None)
        transcript = talk_transcript.record_session(
            runner, tmp.name, agent="invented-agent", session_id="invented-4",
            system="An invented system text.", tools=self.TOOLS)
        runner.run_turn("An invented message.")
        lines = talk_transcript.transcript_lines(read(transcript.path), full=True)
        self.assertIn(f"    reasoning: {THOUGHT}", lines)
        self.assertIn("    reasoning: 7 tokens", lines)
        self.assertIn("    (reasoning item, no text)", lines)
        self.assertIn("    system prompt: An invented system text.", lines)
        self.assertIn("Session of invented-agent, id invented-4", lines)


# ---------------------------------------------------------------------------
# 6. the report
# ---------------------------------------------------------------------------

PAGE_TEXT = "INVENTED-PAGE-TEXT of respondent 4471 in Tbilisi"
SECRET_VALUE = "INVENTED-RESPONDENT-VALUE-9917"
LONG = "long invented profile " * 40
REFUSAL = ("The proposal failed its local schema check at the strategy, "
           "which is no known strategy of this variable, so send it again.")
REPORT_TOOLS = [
    {"name": "search_questionnaire", "description": "An invented search.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "read_questionnaire_pages", "description": "An invented read.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "read_column_profiles", "description": "An invented profile.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "submit_variable_proposal", "description": "An invented submit.",
     "input_schema": {"type": "object", "properties": {}}},
]
REPORT_SYSTEM = "An invented system text of the report test. " * 5
OPENING = json.dumps({"message_type": "invented_task", "facts": "x" * 300})
SECOND = "An invented second message."


def report_dispatch(name, arguments):
    if name == "search_questionnaire":
        found = [] if arguments["query"] == "nothing here" else [
            {"document_id": "q1", "page": 2, "snippet": PAGE_TEXT}]
        return json.dumps({"query": arguments["query"], "results": found})
    if name == "read_questionnaire_pages":
        return json.dumps({"document_id": "q1", "pages": arguments["pages"],
                           "text_pages": [{"page": page, "text": PAGE_TEXT}
                                          for page in arguments["pages"]]})
    if name == "read_column_profiles":
        return json.dumps({"columns": [{"name": "Region",
                                        "values": [SECRET_VALUE], "text": LONG}]})
    if arguments.get("good"):
        return json.dumps({"status": "accepted"})
    return json.dumps({"status": "repair_required", "detail": REFUSAL})


def report_steps() -> list:
    """Two turns. The first one has 5 requests and the second one has 2."""
    return [
        # 1: one search with a result, one page read (pages 2 and 3)
        {"calls": [("search_questionnaire", {"query": "region"}),
                   ("read_questionnaire_pages",
                    {"document_id": "q1", "pages": [2, 3]})]},
        # 2: page 3 again with a new page, and a search with no result
        {"calls": [("read_questionnaire_pages",
                    {"document_id": "q1", "pages": [3, 4]}),
                   ("search_questionnaire", {"query": "nothing here"})]},
        # 3: the same empty search again, a profile, and arguments that
        # are no JSON (the runtime refuses the call)
        {"calls": [("search_questionnaire", {"query": "nothing here"}),
                   ("read_column_profiles", {"columns": ["Region"]}),
                   ("read_column_profiles", "{this is no JSON")]},
        # 4: a proposal that the runtime refuses
        {"calls": [("submit_variable_proposal", {"good": False})]},
        # 5: the reply of the first turn
        {"text": "An invented reply."},
        # 6 and 7: the second turn
        {"calls": [("submit_variable_proposal", {"good": True})]},
        {"text": "An invented last reply."},
    ]


class TheReportTests(talk_tests.GeoTalkCase):
    """The report on one scripted session, in the Work folder of the GEO
    fixture. The survey has no other transcript."""

    def setUp(self):
        super().setUp()
        self.gateway = base.Gateway(report_steps())
        runner = real_runner(self.gateway, REPORT_SYSTEM, REPORT_TOOLS,
                             report_dispatch, lambda record: None)
        self.transcript = talk_transcript.record_session(
            runner, self.work, agent="invented-agent", session_id="invented-5",
            survey_id="TST_2024_LFS", section="GEO", system=REPORT_SYSTEM,
            tools=REPORT_TOOLS)
        self.assertEqual("An invented reply.", runner.run_turn(OPENING))
        self.assertEqual("An invented last reply.", runner.run_turn(SECOND))
        self.assertEqual(7, len(self.gateway.requests))
        self.name = self.transcript.relative

    def report(self) -> dict:
        return talk_transcript.report(self.case.survey)

    def test_the_numbers_equal_a_hand_count(self):
        found = self.report()
        self.assertEqual([], found["flags"])
        session, = found["sessions"]
        self.assertEqual(self.name, session["file"])
        self.assertEqual("invented-agent", session["agent"])
        self.assertEqual("GEO", session["section"])
        self.assertEqual("invented-model", session["model"])

        # The requests: 7, with the token counts of the fake gateway
        # (1,000 + n in and 200 + n out for request n). The gateway reports
        # no cached and no reasoning tokens.
        rows = session["requests"]
        self.assertEqual([1, 2, 3, 4, 5, 6, 7], [row["request"] for row in rows])
        self.assertEqual([1001, 1002, 1003, 1004, 1005, 1006, 1007],
                         [row["input_tokens"] for row in rows])
        self.assertEqual([201, 202, 203, 204, 205, 206, 207],
                         [row["output_tokens"] for row in rows])
        self.assertEqual([None] * 7, [row["cached_tokens"] for row in rows])
        self.assertEqual([None] * 7, [row["reasoning_tokens"] for row in rows])
        self.assertEqual(["completed"] * 7, [row["status"] for row in rows])
        for row in rows:
            self.assertIsInstance(row["seconds"], float)
        self.assertEqual(
            [["search_questionnaire", "read_questionnaire_pages"],
             ["read_questionnaire_pages", "search_questionnaire"],
             ["search_questionnaire", "read_column_profiles",
              "read_column_profiles"],
             ["submit_variable_proposal"], [],
             ["submit_variable_proposal"], []],
            [row["tools"] for row in rows])

        # The requests for each message: 5 for the opening, 2 for the
        # second message.
        self.assertEqual([5, 2], session["messages"])
        self.assertEqual([1, 1, 1, 1, 1, 2, 2], [row["message"] for row in rows])

        # The fixed load: the system prompt, the tool list as JSON and the
        # opening, counted here by hand.
        tools = len(json.dumps(REPORT_TOOLS, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":")))
        fixed = len(REPORT_SYSTEM) + tools + len(OPENING)
        self.assertEqual(
            {"system_prompt": len(REPORT_SYSTEM), "tools": tools,
             "opening": len(OPENING), "total": fixed},
            {key: value for key, value in session["fixed"].items()
             if key != "share"})
        self.assertEqual([fixed] * 7, [row["fixed_characters"] for row in rows])

        # The input of each request, by characters: the fixed load and
        # every text of the session before the request. The hand count
        # reads the requests that the fake gateway got.
        def carried(request: dict) -> int:
            size = 0
            for item in request["input"]:
                if item.get("type") == "function_call_output":
                    size += len(item["output"])
                elif item.get("role") == "user" \
                        and item["content"] not in (OPENING,):
                    size += len(item["content"])
            return size

        # The reply of request 5 is in the chain of request 6.
        replies = [0, 0, 0, 0, len("An invented reply."), 0, 0]
        arguments = [
            sum(len(json.dumps(call[1]) if not isinstance(call[1], str)
                    else call[1]) for call in step.get("calls", []))
            for step in report_steps()]
        grown, expected = 0, []
        for number in range(7):
            grown += carried(self.gateway.kwargs[number])
            expected.append(fixed + grown)
            grown += arguments[number] + replies[number]
        self.assertEqual(expected, [row["input_characters"] for row in rows])
        self.assertGreater(expected[-1], expected[0])
        self.assertEqual(round(7 * fixed / sum(expected), 4),
                         session["fixed"]["share"])

        # The calls that gave nothing.
        nothing = session["nothing"]
        self.assertEqual(1, nothing["repeated_page_reads"])    # page 3
        self.assertEqual(1, nothing["repeated_searches"])      # request 3
        self.assertEqual(2, nothing["empty_searches"])         # requests 2, 3
        self.assertEqual(
            [{"tool": "read_column_profiles", "request": 3,
              "reason": "malformed"}], nothing["refused_calls"])
        self.assertEqual(
            [{"tool": "submit_variable_proposal", "request": 4,
              "reason": "The proposal failed its local schema check at the "
                        "strategy, which is ..."}],
            nothing["refused_proposals"])

        # The total of the survey is the one session.
        total = found["total"]
        self.assertEqual(1, total["sessions"])
        self.assertEqual(7, total["requests"])
        self.assertEqual({"sum": 7028, "unknown": 0}, total["input_tokens"])
        self.assertEqual({"sum": 1428, "unknown": 0}, total["output_tokens"])
        self.assertEqual({"sum": None, "unknown": 7}, total["cached_tokens"])
        self.assertEqual({"sum": None, "unknown": 7}, total["reasoning_tokens"])
        self.assertEqual({"repeated_page_reads": 1, "repeated_searches": 1,
                          "empty_searches": 2, "refused_calls": 1,
                          "refused_proposals": 1}, total["nothing"])
        self.assertEqual(session["fixed"]["share"], total["fixed_share"])

        # The largest tool results: all 9 answers, the largest first.
        sizes = sorted((len(output) for number in range(1, 8)
                        for output in self.gateway.outputs(number)), reverse=True)
        self.assertEqual(9, len(sizes))
        self.assertEqual(sizes, [item["characters"]
                                 for item in found["largest_results"]])
        self.assertEqual("read_column_profiles",
                         found["largest_results"][0]["tool"])
        self.assertEqual(3, found["largest_results"][0]["request"])

    def test_the_list_of_the_largest_results_stops_at_ten(self):
        runner = real_runner(
            base.Gateway([{"calls": [("search_questionnaire",
                                      {"query": f"word {number}"})
                                     for number in range(4)]}, {"text": "Done."}]),
            REPORT_SYSTEM, REPORT_TOOLS, report_dispatch, lambda record: None)
        talk_transcript.record_session(
            runner, self.work, agent="invented-agent", session_id="invented-6",
            system=REPORT_SYSTEM, tools=REPORT_TOOLS)
        runner.run_turn(OPENING)
        found = self.report()
        self.assertEqual(2, found["total"]["sessions"])
        self.assertEqual(9, found["total"]["requests"])
        self.assertEqual(10, len(found["largest_results"]))

    def run_main(self, *arguments: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = talk_transcript.main(list(arguments))
        return code, out.getvalue(), err.getvalue()

    def test_the_report_holds_no_text_of_a_result_a_reply_or_a_message(self):
        # The file holds each text. The report and its CSV hold none.
        written = self.transcript.path.read_text(encoding="utf-8")
        target = Path(self.work) / "invented-report.csv"
        code, printed, errors = self.run_main(
            str(self.case.survey), "--report", "--csv", str(target))
        self.assertEqual((0, ""), (code, errors))
        table = target.read_text(encoding="utf-8")
        packed = json.dumps(self.report())
        for word in (PAGE_TEXT, SECRET_VALUE, "long invented profile",
                     "An invented reply.", "nothing here", "x" * 50,
                     "An invented system text", SECOND, "An invented search."):
            with self.subTest(word=word):
                self.assertIn(word, written)
                self.assertNotIn(word, printed)
                self.assertNotIn(word, table)
                self.assertNotIn(word, packed)
        # The reason of a refusal stops after its first words.
        self.assertIn("the strategy, which is ...", printed)
        self.assertNotIn("so send it again", printed)
        self.assertNotIn("so send it again", packed)

    def test_the_command_prints_the_report_and_writes_the_csv(self):
        target = Path(self.work) / "invented-report.csv"
        before = {path: path.stat().st_mtime_ns
                  for path in Path(self.work).rglob("*") if path.is_file()}
        code, printed, errors = self.run_main(
            str(self.case.survey), "--report", "--csv", str(target))
        self.assertEqual((0, ""), (code, errors))
        lines = printed.splitlines()
        self.assertEqual("Token report of TST_2024_LFS: 1 session, 7 requests",
                         lines[0])
        for line in ("  tokens in: 7,028", "  tokens out: 1,428",
                     "  of them cached: unknown", "  of them reasoning: unknown",
                     self.name, "  requests: 7",
                     "  requests for each message: 5, 2",
                     "    the same page read two times: 1",
                     "    the same search two times: 1",
                     "    a search with no result: 2",
                     "    a tool call that the runtime refused: 1",
                     "      request 3, read_column_profiles: malformed",
                     "    a proposal that the runtime refused: 1",
                     "The 10 largest tool results, by characters:",
                     f"Wrote 7 rows to {target}"):
            with self.subTest(line=line):
                self.assertIn(line, lines)
        self.assertTrue(any(
            line.startswith("    request 4: completed, in 1,004, cached "
                            "unknown, out 204, reasoning unknown, ")
            and line.endswith("tools submit_variable_proposal")
            for line in lines), printed)
        with open(target, encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(list(talk_transcript.CSV_FIELDS), list(rows[0]))
        self.assertEqual(["1", "2", "3", "4", "5", "6", "7"],
                         [row["request"] for row in rows])
        self.assertEqual("1004", rows[3]["input_tokens"])
        self.assertEqual("submit_variable_proposal", rows[3]["tools"])
        self.assertEqual("", rows[3]["cached_tokens"])
        self.assertEqual(["1"] * 5 + ["2"] * 2, [row["message"] for row in rows])
        # The report changes no file of the survey. It writes the CSV only.
        after = {path: path.stat().st_mtime_ns
                 for path in Path(self.work).rglob("*") if path.is_file()}
        self.assertEqual({target}, set(after) - set(before))
        self.assertEqual(before, {path: after[path] for path in before})

    def test_a_survey_with_no_transcript_and_a_bad_place(self):
        other = talk_tests.GeoTalkCase(methodName="run_geo")
        other.setUp()
        self.addCleanup(other.doCleanups)
        code, printed, errors = self.run_main(str(other.case.survey), "--report")
        self.assertEqual((0, ""), (code, errors))
        self.assertEqual(["Token report of TST_2024_LFS: 0 sessions, 0 requests",
                          "The survey has no transcript."], printed.splitlines())
        code, printed, errors = self.run_main(
            str(self.transcript.path), "--report")
        self.assertEqual(2, code)
        self.assertIn("--report needs the survey folder", errors)
        code, printed, errors = self.run_main(
            str(self.case.survey), "--csv", "invented.csv")
        self.assertEqual(2, code)
        self.assertIn("--csv goes with --report", errors)


# ---------------------------------------------------------------------------
# 7. a record that cannot be made, and a runner with no hook
# ---------------------------------------------------------------------------


class TheQuietFailureTests(unittest.TestCase):
    TOOLS = [{"name": "echo", "description": "An invented tool.",
              "input_schema": {"type": "object", "properties": {}}}]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def runner(self, steps):
        self.client = protocol_fakes.make_client("responses_server", steps)
        runner = protocol_fakes.build_runner(
            "responses_server", self.client, "An invented system text.",
            self.TOOLS, lambda name, arguments: "ok")
        runner.set_observer(lambda record: None)
        return runner

    def record(self, runner):
        return talk_transcript.record_session(
            runner, self.root, agent="invented agent/..", session_id="a b/c",
            system="An invented system text.", tools=self.TOOLS)

    def test_a_session_with_no_request_makes_no_file(self):
        transcript = self.record(self.runner(["Done."]))
        self.assertIsNotNone(transcript)
        self.assertFalse((self.root / FOLDER).exists())
        self.assertIs(False, transcript.started)

    def test_the_file_name_holds_no_path_part(self):
        runner = self.runner(["Done."])
        transcript = self.record(runner)
        runner.run_turn("An invented message.")
        path, = (self.root / FOLDER).rglob("*.jsonl")
        self.assertEqual(transcript.path, path)
        self.assertEqual(self.root / FOLDER / "invented_agent", path.parent)
        self.assertRegex(path.name, r"^\d{8}-\d{6}-a_b_c\.jsonl$")
        self.assertEqual(
            ["agent_session", "session", "sent", "model_reply", "request",
             "turn_end"], [step["step"] for step in read(path)])

    def test_a_folder_that_refuses_every_write_does_not_stop_the_turn(self):
        runner = self.runner([[("echo", {})], "Done."])
        transcript = self.record(runner)
        with mock.patch.object(file_retry, "append",
                               side_effect=file_retry.FileHeldError("held")):
            self.assertEqual("Done.", runner.run_turn("An invented message."))
        self.assertEqual(2, len(self.client.requests))
        self.assertIs(True, transcript.failed)
        self.assertIs(True, transcript.stopped)
        self.assertEqual([], list((self.root / FOLDER).rglob("*.jsonl")))

    def test_a_turn_that_ends_with_an_error_names_the_class_only(self):
        secret = "an invented fault with an invented secret word"
        runner = self.runner(["Done."])
        self.client.fault = lambda number: protocol_fakes.InternalServerError(secret)
        transcript = self.record(runner)
        with self.assertRaises(protocol_fakes.InternalServerError):
            runner.run_turn("An invented message.")
        steps = read(transcript.path)
        self.assertEqual(["agent_session", "session", "sent", "request",
                          "turn_error"], [step["step"] for step in steps])
        self.assertEqual("InternalServerError", steps[-1]["error_type"])
        self.assertEqual("error", steps[-2]["status"])
        self.assertNotIn(secret, transcript.path.read_text(encoding="utf-8"))
        self.assertIn("  the turn ended with an error: InternalServerError",
                      talk_transcript.transcript_lines(steps))

    def test_a_runner_with_no_hook_gets_no_record_and_no_error(self):
        class Plain:
            model = "invented-model"

        class OldHook:
            def set_transcript(self, hook):
                return True

        for runner in (Plain(), OldHook(), object()):
            with self.subTest(runner=type(runner).__name__):
                self.assertIsNone(self.record(runner))
        self.assertFalse((self.root / FOLDER).exists())

    def test_the_card_talk_hook_gets_no_step_of_the_turns(self):
        # The card talk writes sent, request and turn_end itself. Its hook
        # (turns False) gets the replies and the tool answers only.
        seen: list[dict] = []
        runner = self.runner([[("echo", {})], "Done."])
        self.assertIs(True, runner.set_transcript(seen.append))
        runner.run_turn("An invented message.")
        self.assertEqual(["model_reply", "tool_result", "model_reply"],
                         [step["step"] for step in seen])


if __name__ == "__main__":
    unittest.main()
