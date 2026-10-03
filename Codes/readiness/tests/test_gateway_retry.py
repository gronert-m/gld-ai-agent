"""Gateway errors and the one retry of a server error (B4a item 2).

Added (2026-10-01, B4a item 2). Owner (the investigation fixes 1 and 2,
approved with "yes approve"): "A 429, 500, 502, 503 or 504, a connection
error or a timeout is saved as an interruption, not as a model failure".
The approved default: "retry a server error once at once, inside the
request ceiling". The retry is off by default, so the prep chat and the
readiness tools keep their behavior: only a holder with "server_retries"
turns it on (the harmonization sessions).

The clients are fakes. No model call and no network call happen. Each rule
is tested in both directions.
"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import protocol_fakes  # noqa: E402
import readiness_chat as rc  # noqa: E402
from transport_control import RequestControl  # noqa: E402


class StatusError(Exception):
    """A fake gateway error with a status code."""

    def __init__(self, status: int) -> None:
        super().__init__(f"Error code: {status}")
        self.status_code = status


class APIConnectionError(Exception):
    """The class name of the openai connection error."""


class APITimeoutError(APIConnectionError):
    """The class name of the openai timeout (a connection error there)."""


class FakeClient:
    """Each request takes the next fault of ``faults`` (None answers)."""

    def __init__(self, transport: str, faults) -> None:
        self.transport = transport
        self.faults = list(faults)
        self.calls: list[dict] = []
        self.responses = SimpleNamespace(create=self.create)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def with_options(self, **_options):
        return self

    def create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        fault = self.faults.pop(0) if self.faults else None
        if fault is not None:
            raise fault
        usage = SimpleNamespace(input_tokens=10, output_tokens=2,
                                prompt_tokens=10, completion_tokens=2)
        if self.transport == "responses":
            return SimpleNamespace(id=f"r{len(self.calls)}", status="completed",
                                   output=[], output_text="done", usage=usage)
        message = SimpleNamespace(content="done", tool_calls=None)
        return SimpleNamespace(choices=[SimpleNamespace(
            message=message, finish_reason="stop")], usage=usage)


class ToolClient(FakeClient):
    """Each step is an error to raise, "call" (one call of the tool
    "look") or "done" (a reply with no call). Added (2026-10-03, hotfix)."""

    def create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        step = self.faults.pop(0) if self.faults else "done"
        if isinstance(step, BaseException):
            raise step
        usage = SimpleNamespace(input_tokens=10, output_tokens=2,
                                prompt_tokens=10, completion_tokens=2)
        number = len(self.calls)
        if self.transport == "responses":
            output = ([SimpleNamespace(type="function_call", name="look",
                                       arguments="{}", call_id=f"c{number}",
                                       id=f"f{number}", status="completed")]
                      if step == "call" else [])
            return SimpleNamespace(id=f"r{number}", status="completed",
                                   output=output, output_text="done",
                                   incomplete_details=None, usage=usage)
        calls = ([SimpleNamespace(
            id=f"c{number}", type="function",
            function=SimpleNamespace(name="look", arguments="{}"),
            model_dump=lambda: {"id": f"c{number}", "type": "function",
                                "function": {"name": "look", "arguments": "{}"}})]
            if step == "call" else None)
        message = SimpleNamespace(content="done", tool_calls=calls)
        return SimpleNamespace(choices=[SimpleNamespace(
            message=message, finish_reason="stop")], usage=usage)


class TheGatewayFaultTests(unittest.TestCase):
    """Test 1: which errors are gateway errors."""

    def test_the_gateway_statuses(self) -> None:
        for status in (429, 500, 502, 503, 504):
            with self.subTest(status=status):
                self.assertEqual(f"HTTP {status}", rc.gateway_fault(StatusError(status)))
        # The other direction: a request fault is not a gateway error.
        for status in (400, 401, 404, 422):
            with self.subTest(status=status):
                self.assertIsNone(rc.gateway_fault(StatusError(status)))

    def test_a_connection_error_and_a_timeout(self) -> None:
        self.assertEqual("a connection error", rc.gateway_fault(APIConnectionError()))
        self.assertEqual("a connection error", rc.gateway_fault(ConnectionResetError()))
        self.assertEqual("a timeout", rc.gateway_fault(APITimeoutError()))
        self.assertEqual("a timeout", rc.gateway_fault(TimeoutError()))

    def test_the_cause_and_the_context_count(self) -> None:
        try:
            try:
                raise StatusError(500)
            except StatusError as fault:
                raise RuntimeError("wrapped") from fault
        except RuntimeError as error:
            self.assertEqual("HTTP 500", rc.gateway_fault(error))
        try:
            try:
                raise APIConnectionError()
            except APIConnectionError:
                raise RuntimeError("during")
        except RuntimeError as error:
            self.assertEqual("a connection error", rc.gateway_fault(error))
        # The other direction: an error with no gateway part.
        self.assertIsNone(rc.gateway_fault(RuntimeError("x")))
        self.assertIsNone(rc.gateway_fault(ValueError("x")))

    def test_a_cycle_and_a_long_chain_end(self) -> None:
        first, second = RuntimeError("a"), RuntimeError("b")
        first.__context__, second.__context__ = second, first
        self.assertIsNone(rc.gateway_fault(first))
        # The walk reads five errors at most: a 500 six steps down is not
        # read.
        chain = [RuntimeError(str(number)) for number in range(5)]
        for upper, lower in zip(chain, chain[1:]):
            upper.__cause__ = lower
        chain[-1].__cause__ = StatusError(500)
        self.assertIsNone(rc.gateway_fault(chain[0]))
        chain[-2].__cause__ = StatusError(500)
        self.assertEqual("HTTP 500", rc.gateway_fault(chain[0]))


class TheRetryTests(unittest.TestCase):
    """Tests 2 to 7: the retry in the two turn functions."""

    def setUp(self) -> None:
        tally = mock.patch.object(rc, "_tally")
        tally.start()
        self.addCleanup(tally.stop)

    def responses(self, client, control, retries, records):
        state = {"input": [{"role": "user", "content": "begin"}],
                 "instructions": "rules", "mode": "server"}
        return rc.turn_responses(client, "fake", state, [], lambda *a: "",
                                 control=control, observer=records.append,
                                 retries=retries)

    def test_a_server_error_goes_once_more_with_the_same_body(self) -> None:
        for status in (500, 502, 503, 504):
            with self.subTest(status=status):
                client = FakeClient("responses", [StatusError(status)])
                control = RequestControl()
                records: list[dict] = []
                holder = {"server_retries": 1}
                self.assertEqual("done", self.responses(client, control, holder, records))
                self.assertEqual(2, len(client.calls))
                self.assertEqual(client.calls[0], client.calls[1])
                self.assertEqual(2, control.usage["requests"])
                self.assertEqual(["error", "completed"],
                                 [record["status"] for record in records])
                self.assertEqual([1, 2], [record["request_no"] for record in records])
                # CHANGED (2026-10-03, hotfix): the holder keeps its count,
                # because it is the count of each request (it was 0, one
                # budget for the session). Owner's correction, 2026-10-03:
                # "Also give each request its own server retry (one retry
                # per request, inside the request ceiling) in place of one
                # retry per session."
                self.assertEqual(1, holder["server_retries"])

    def test_a_second_server_error_raises(self) -> None:
        client = FakeClient("responses", [StatusError(500), StatusError(500)])
        control = RequestControl()
        with self.assertRaises(StatusError):
            self.responses(client, control, {"server_retries": 1}, [])
        self.assertEqual(2, len(client.calls))
        # CHANGED (2026-10-03, hotfix): a later request of the same session
        # has its own retry. Before, the session had no retry left and the
        # next 500 raised at once (1 call). Owner's correction, 2026-10-03:
        # "Also give each request its own server retry (one retry per
        # request, inside the request ceiling) in place of one retry per
        # session." Two 500s in a row on one request still raise.
        holder = {"server_retries": 1}
        client = FakeClient("responses", [StatusError(500), StatusError(500)])
        self.assertEqual("done", self.responses(
            FakeClient("responses", [StatusError(500)]), RequestControl(), holder, []))
        self.assertEqual("done", self.responses(
            FakeClient("responses", [StatusError(500)]), RequestControl(), holder, []))
        with self.assertRaises(StatusError):
            self.responses(client, RequestControl(), holder, [])
        self.assertEqual(2, len(client.calls))

    def test_a_429_and_a_connection_error_get_no_retry(self) -> None:
        for fault in (StatusError(429), APIConnectionError(), APITimeoutError(),
                      StatusError(400)):
            with self.subTest(fault=type(fault).__name__):
                client = FakeClient("responses", [fault])
                holder = {"server_retries": 1}
                with self.assertRaises(type(fault)):
                    self.responses(client, RequestControl(), holder, [])
                self.assertEqual(1, len(client.calls))
                self.assertEqual(1, holder["server_retries"])

    def test_no_holder_keeps_the_old_behavior(self) -> None:
        for holder in (None, {}, {"server_retries": 0}):
            with self.subTest(holder=holder):
                client = FakeClient("responses", [StatusError(500)])
                with self.assertRaises(StatusError):
                    self.responses(client, RequestControl(), holder, [])
                self.assertEqual(1, len(client.calls))

    def test_the_retry_stays_inside_the_request_ceiling(self) -> None:
        client = FakeClient("responses", [StatusError(500)])
        control = RequestControl()
        control.configure(max_requests=1)
        holder = {"server_retries": 1}
        with self.assertRaises(StatusError):
            self.responses(client, control, holder, [])
        self.assertEqual(1, len(client.calls))
        self.assertEqual(1, control.usage["requests"])
        # The other direction: with room for one more request it retries.
        client = FakeClient("responses", [StatusError(500)])
        control = RequestControl()
        control.configure(max_requests=2)
        self.assertEqual("done", self.responses(
            client, control, {"server_retries": 1}, []))
        self.assertEqual(2, control.usage["requests"])
        # A session that should stop gets no retry.
        client = FakeClient("responses", [StatusError(500)])
        control = RequestControl()
        stop = {"now": False}
        control.configure(should_stop=lambda: stop["now"])

        def fail_then_stop(**kwargs):
            stop["now"] = True
            return FakeClient.create(client, **kwargs)

        client.responses = SimpleNamespace(create=fail_then_stop)
        with self.assertRaises(StatusError):
            self.responses(client, control, {"server_retries": 1}, [])
        self.assertEqual(1, len(client.calls))

    def test_each_request_of_one_turn_has_its_own_retry(self) -> None:
        # Added (2026-10-03, hotfix). A 500 at request 1 and a 500 at
        # request 2 of one turn: each request goes once more, so the turn
        # ends with 4 calls. The other direction: two 500s on request 2
        # raise after 4 calls, as one retry is the count of each request.
        for transport in ("responses", "chat"):
            with self.subTest(transport=transport):
                calls = {"n": 0}

                def dispatch(*_args):
                    calls["n"] += 1
                    return "ok"

                tool = {"name": "look", "description": "d",
                        "input_schema": {"type": "object", "properties": {}}}
                client = ToolClient(transport, [StatusError(500), "call",
                                                StatusError(503), "done"])
                holder = {"server_retries": 1}
                control = RequestControl()
                self.assertEqual("done", self.turn(transport, client, control,
                                                   holder, [tool], dispatch))
                self.assertEqual(4, len(client.calls))
                self.assertEqual(4, control.usage["requests"])
                self.assertEqual(1, calls["n"])
                client = ToolClient(transport, [StatusError(500), "call",
                                                StatusError(500), StatusError(500)])
                with self.assertRaises(StatusError):
                    self.turn(transport, client, RequestControl(), holder,
                              [tool], dispatch)
                self.assertEqual(4, len(client.calls))

    def test_the_error_record_says_when_the_request_goes_once_more(self) -> None:
        # Added (2026-10-03, hotfix, verifier round 2). The error record of
        # a request that has a server retry left has "server_retry": True,
        # so the harmonization sessions do not count it as no progress. The
        # owner's correction of 2026-10-03: "give each request its own
        # server retry (one retry per request, inside the request ceiling)".
        for transport in ("responses", "chat"):
            with self.subTest(transport=transport):
                records: list[dict] = []
                client = FakeClient(transport, [StatusError(500), StatusError(500)])
                with self.assertRaises(StatusError):
                    self.observed(transport, client, {"server_retries": 1},
                                  records)
                self.assertEqual(["error", "error"],
                                 [record["status"] for record in records])
                self.assertEqual([True, None], [record.get("server_retry")
                                                for record in records])
                # The other direction: no holder, no retry left, or a status
                # with no retry gives no "server_retry".
                for holder, fault in ((None, StatusError(500)),
                                      ({"server_retries": 0}, StatusError(500)),
                                      ({"server_retries": 1}, StatusError(429)),
                                      ({"server_retries": 1}, APITimeoutError())):
                    records = []
                    with self.assertRaises(type(fault)):
                        self.observed(transport, FakeClient(transport, [fault]),
                                      holder, records)
                    self.assertEqual([None], [record.get("server_retry")
                                              for record in records])

    def observed(self, transport, client, holder, records):
        if transport == "responses":
            return self.responses(client, RequestControl(), holder, records)
        return rc.turn_openai(client, "fake",
                              [{"role": "user", "content": "begin"}], [],
                              lambda *a: "", control=RequestControl(),
                              observer=records.append, retries=holder)

    def turn(self, transport, client, control, holder, tools, dispatch):
        if transport == "responses":
            state = {"input": [{"role": "user", "content": "begin"}],
                     "instructions": "rules", "mode": "server"}
            return rc.turn_responses(client, "fake", state, tools, dispatch,
                                     control=control, retries=holder)
        return rc.turn_openai(client, "fake",
                              [{"role": "user", "content": "begin"}], tools,
                              dispatch, control=control, retries=holder)

    def test_the_chat_transport_retries_too(self) -> None:
        client = FakeClient("chat", [StatusError(503)])
        control = RequestControl()
        records: list[dict] = []
        holder = {"server_retries": 1}
        reply = rc.turn_openai(client, "fake", [{"role": "user", "content": "begin"}],
                               [], lambda *a: "", control=control,
                               observer=records.append, retries=holder)
        self.assertEqual("done", reply)
        self.assertEqual(2, len(client.calls))
        self.assertEqual(client.calls[0], client.calls[1])
        self.assertEqual(2, control.usage["requests"])
        self.assertEqual(["error", "completed"], [record["status"] for record in records])
        # The other direction: no holder raises after one create.
        client = FakeClient("chat", [StatusError(503)])
        with self.assertRaises(StatusError):
            rc.turn_openai(client, "fake", [{"role": "user", "content": "begin"}],
                           [], lambda *a: "", control=RequestControl())
        self.assertEqual(1, len(client.calls))


class TheRunnerTests(unittest.TestCase):
    """Test 8: build_runner holds the retries, off by default."""

    def setUp(self) -> None:
        tally = mock.patch.object(rc, "_tally")
        tally.start()
        self.addCleanup(tally.stop)

    def test_set_server_retries_turns_the_retry_on(self) -> None:
        for transport in protocol_fakes.TRANSPORTS:
            with self.subTest(transport=transport):
                client = protocol_fakes.make_client(
                    transport, ["done"],
                    fault=lambda number: (protocol_fakes.InternalServerError("500")
                                          if number == 1 else None))
                runner = protocol_fakes.build_runner(transport, client, "rules", [],
                                                     lambda *a: "")
                self.assertTrue(runner.set_server_retries(1))
                self.assertEqual("done", runner.run_turn("begin"))
                self.assertEqual(2, runner.request_count())

    def test_the_default_runner_does_not_retry(self) -> None:
        for transport in protocol_fakes.TRANSPORTS:
            with self.subTest(transport=transport):
                client = protocol_fakes.make_client(
                    transport, ["done"],
                    fault=lambda number: (protocol_fakes.InternalServerError("500")
                                          if number == 1 else None))
                runner = protocol_fakes.build_runner(transport, client, "rules", [],
                                                     lambda *a: "")
                with self.assertRaises(protocol_fakes.InternalServerError):
                    runner.run_turn("begin")
                self.assertEqual(1, runner.request_count())

    def test_a_runner_with_no_holder_says_false(self) -> None:
        runner = rc.ChatRunner("company", "fake", [], lambda text: "done")
        self.assertFalse(runner.set_server_retries(1))


if __name__ == "__main__":
    unittest.main()
