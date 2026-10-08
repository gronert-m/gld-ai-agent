"""The runner's optional request observer (readiness_chat, 2026-09-25).

A runner built with an observer gives it one value-free record per
model request, and it answers a cut-off call with advice to submit
fewer entries per call. A runner built without one behaves exactly as
before: the prep chat's requests stay byte-identical. The gateway is
always a scripted fake; no model call and no network call happen.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import protocol_fakes  # noqa: E402
import readiness_chat as rc  # noqa: E402
import request_log_fakes as gw  # noqa: E402

TOOLS = [{"name": "submit", "description": "submit entries",
          "input_schema": {"type": "object"}},
         {"name": "look", "description": "look at one thing",
          "input_schema": {"type": "object"}}]


class Dispatch:
    def __init__(self):
        self.calls = []

    def __call__(self, name, args):
        self.calls.append((name, args))
        return f"ran {name}"


class RaisingDispatch(Dispatch):
    def __init__(self, error_type):
        super().__init__()
        self.error_type = error_type

    def __call__(self, name, args):
        self.calls.append((name, args))
        raise self.error_type(gw.SENTINEL)


def run(steps, *, observer=None, turns=1, dispatch=None):
    gateway = gw.CutOffGateway(steps)
    dispatch = dispatch or Dispatch()
    runner = gw.runner_for(gateway, "system", TOOLS, dispatch,
                           observer=observer)
    for number in range(turns):
        runner.run_turn(f"turn {number + 1}")
    return gateway, dispatch, runner


class RecordCase(unittest.TestCase):
    def test_one_record_per_request_with_names_counts_and_outcomes(self):
        records = []
        steps = [("calls", [("submit", {"entries": gw.SENTINEL}),
                            ("look", {"what": gw.SENTINEL})]),
                 ("text", "done " + gw.SENTINEL)]
        gateway, dispatch, _ = run(steps, observer=records.append)
        self.assertEqual(2, len(gateway.requests))
        self.assertEqual(2, len(records))
        first, second = records
        self.assertEqual(1, first["request_no"])
        self.assertEqual("completed", first["status"])
        self.assertIsNone(first["incomplete_reason"])
        self.assertEqual(["submit", "look"], first["tool_calls"])
        self.assertEqual(["dispatched", "dispatched"], first["outcomes"])
        self.assertEqual(5000, first["input_tokens"])
        self.assertEqual(1200, first["output_tokens"])
        self.assertEqual(gw.REASONING_TOKENS, first["reasoning_tokens"])
        self.assertFalse(first["empty_reply"])
        self.assertIsInstance(first["elapsed_seconds"], float)
        self.assertEqual(2, second["request_no"])
        self.assertEqual([], second["tool_calls"])
        self.assertFalse(second["empty_reply"])
        # CHANGED (2026-10-08, s-start-speed): the record of request 1 also
        # holds prep_seconds and sign_in_seconds, the ages of the start
        # steps. The test asserted the key set of request 1 only; it now
        # asserts the two new keys on request 1 and the old key set on
        # request 2, so it asserts more than before.
        keys = {"request_no", "status", "incomplete_reason", "input_tokens",
                "output_tokens", "reasoning_tokens", "tool_calls", "outcomes",
                "empty_reply", "elapsed_seconds"}
        self.assertEqual(set(first), keys | {"prep_seconds", "sign_in_seconds"})
        self.assertEqual(set(second), keys)
        # The sentinel sat in the model's text and arguments only.
        self.assertNotIn(gw.SENTINEL, json.dumps(records))
        self.assertEqual(2, len(dispatch.calls))

    def test_a_cut_off_reply_runs_nothing_and_says_what_to_do(self):
        records = []
        steps = [("cut", [("submit", '{"entries": {"a": "' + gw.SENTINEL)]),
                 ("text", "ok")]
        gateway, dispatch, _ = run(steps, observer=records.append)
        self.assertEqual([], dispatch.calls)
        self.assertEqual("incomplete", records[0]["status"])
        self.assertEqual("max_output_tokens", records[0]["incomplete_reason"])
        self.assertEqual(["cut_off"], records[0]["outcomes"])
        self.assertEqual([rc.CUT_OFF_OUTPUT], gw.outputs_sent(gateway))
        self.assertIn("your reply was cut off at the output limit before "
                      "this call finished; submit fewer entries per call",
                      rc.CUT_OFF_OUTPUT)
        self.assertNotIn(gw.SENTINEL, json.dumps(records))

    def test_malformed_arguments_and_an_empty_reply_are_recorded(self):
        records = []
        steps = [("malformed", [("submit", "{broken " + gw.SENTINEL)]),
                 ("empty",)]
        _gateway, dispatch, _ = run(steps, observer=records.append)
        self.assertEqual([], dispatch.calls)
        self.assertEqual(["malformed"], records[0]["outcomes"])
        self.assertTrue(records[1]["empty_reply"])
        self.assertEqual([], records[1]["tool_calls"])
        self.assertNotIn(gw.SENTINEL, json.dumps(records))

    def test_an_unknown_tool_name_is_recorded_as_unknown(self):
        records = []
        run([("calls", [(gw.SENTINEL, {})]), ("text", "ok")],
            observer=records.append)
        self.assertEqual(["unknown_tool"], records[0]["tool_calls"])
        self.assertNotIn(gw.SENTINEL, json.dumps(records))

    def test_a_dispatch_exception_is_recorded_as_failed(self):
        records = []
        gateway, dispatch, _ = run(
            [("calls", [("submit", {"value": gw.SENTINEL})]),
             ("text", "ok")],
            observer=records.append,
            dispatch=RaisingDispatch(RuntimeError))
        self.assertEqual(["failed"], records[0]["outcomes"])
        self.assertEqual(
            [f"tool submit failed: RuntimeError: {gw.SENTINEL}"],
            gw.outputs_sent(gateway))
        self.assertEqual(1, len(dispatch.calls))
        self.assertNotIn(gw.SENTINEL, json.dumps(records))

    def test_a_responses_dispatch_interrupt_is_recorded_once_and_raises(self):
        records = []
        gateway = gw.CutOffGateway([
            ("calls", [("submit", {"value": gw.SENTINEL}),
                       ("look", {"after": "interrupt"})])])
        dispatch = RaisingDispatch(KeyboardInterrupt)
        runner = gw.runner_for(gateway, "system", TOOLS, dispatch,
                               observer=records.append)
        with self.assertRaises(KeyboardInterrupt):
            runner.run_turn("turn")
        self.assertEqual(1, len(records))
        self.assertEqual(["submit", "look"], records[0]["tool_calls"])
        self.assertEqual(["interrupted", "skipped"],
                         records[0]["outcomes"])
        self.assertEqual(1, len(dispatch.calls))
        self.assertNotIn(gw.SENTINEL, json.dumps(records))

    def test_a_failed_request_is_recorded_and_still_raises(self):
        records = []
        gateway = gw.CutOffGateway([])

        def refuse(**_kwargs):
            raise protocol_fakes.InternalServerError("gateway down")

        gateway.responses = SimpleNamespace(create=refuse)
        runner = gw.runner_for(gateway, "system", TOOLS, Dispatch(),
                               observer=records.append)
        with self.assertRaises(protocol_fakes.InternalServerError):
            runner.run_turn("turn")
        self.assertEqual("error", records[0]["status"])
        self.assertEqual("InternalServerError", records[0]["error_type"])

    def test_an_observer_that_fails_never_stops_the_turn(self):
        def broken(_record):
            raise RuntimeError("observer broke")

        gateway, dispatch, _ = run(
            [("calls", [("submit", {"a": 1})]), ("text", "ok")],
            observer=broken)
        self.assertEqual(1, len(dispatch.calls))
        self.assertEqual(2, len(gateway.requests))

    def test_set_observer_attaches_after_the_build(self):
        records = []
        gateway = gw.CutOffGateway([("text", "ok")])
        runner = gw.runner_for(gateway, "system", TOOLS, Dispatch())
        self.assertTrue(runner.set_observer(records.append))
        runner.run_turn("turn")
        self.assertEqual(1, len(records))
        custom = rc.ChatRunner("company", "m", [], lambda text: "x")
        self.assertFalse(custom.set_observer(records.append))


class ByteIdenticalCase(unittest.TestCase):
    """Without an observer the runner sends exactly what it sent
    before this change."""

    STEPS = [("calls", [("submit", {"entries": {"a": 1}})]),
             ("malformed", [("look", "{nope")]),
             ("text", "done")]

    def test_an_observer_changes_no_request_of_a_normal_turn(self):
        plain, plain_dispatch, _ = run(list(self.STEPS))
        watched, watched_dispatch, _ = run(list(self.STEPS),
                                           observer=lambda _r: None)
        self.assertEqual(plain.requests, watched.requests)
        self.assertEqual(plain_dispatch.calls, watched_dispatch.calls)

    def test_without_an_observer_a_cut_off_call_keeps_the_old_answer(self):
        gateway, dispatch, _ = run(
            [("cut", [("submit", '{"entries": ')]), ("text", "ok")])
        self.assertEqual([], dispatch.calls)
        self.assertEqual([rc.LEGACY_CUT_OFF_OUTPUT],
                         gw.outputs_sent(gateway))
        self.assertEqual("this tool call was cut off before the turn "
                         "finished and was not executed; make it again",
                         rc.LEGACY_CUT_OFF_OUTPUT)

    def test_an_observer_changes_no_request_after_a_dispatch_failure(self):
        steps = [("calls", [("submit", {"a": 1})]), ("text", "ok")]
        plain, _, _ = run(list(steps),
                          dispatch=RaisingDispatch(RuntimeError))
        records = []
        watched, _, _ = run(list(steps), observer=records.append,
                            dispatch=RaisingDispatch(RuntimeError))
        self.assertEqual(plain.requests, watched.requests)
        self.assertEqual(["failed"], records[0]["outcomes"])

    def test_without_an_observer_a_responses_interrupt_still_raises(self):
        gateway = gw.CutOffGateway([("calls", [("submit", {"a": 1})])])
        dispatch = RaisingDispatch(KeyboardInterrupt)
        runner = gw.runner_for(gateway, "system", TOOLS, dispatch)
        with self.assertRaises(KeyboardInterrupt):
            runner.run_turn("turn")
        self.assertEqual(1, len(dispatch.calls))


def chat_completion(calls=None, content=None, finish="stop"):
    message = SimpleNamespace(
        content=content,
        tool_calls=[protocol_fakes._chat_call(f"c{at}", name, arguments)
                    for at, (name, arguments) in enumerate(calls or [])]
        or None)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason=finish)],
        usage=SimpleNamespace(
            prompt_tokens=10, completion_tokens=20,
            completion_tokens_details=SimpleNamespace(reasoning_tokens=7)))


class ChatTransportCase(unittest.TestCase):
    """The chat-completions transport: finish_reason "length" is a cut
    off, but only for a runner with an observer."""

    def turn(self, observer, *, finish="length", dispatch=None):
        replies = [chat_completion([("submit", '{"a": 1}')],
                                   finish=finish),
                   chat_completion(content="ok")]
        client = SimpleNamespace(chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **_kw: replies.pop(0))))
        messages = [{"role": "system", "content": "s"},
                    {"role": "user", "content": "go"}]
        dispatch = dispatch or Dispatch()
        rc.turn_openai(client, "m", messages, TOOLS, dispatch,
                       observer=observer)
        return messages, dispatch

    def test_with_an_observer_a_length_stop_runs_nothing(self):
        records = []
        messages, dispatch = self.turn(records.append)
        self.assertEqual([], dispatch.calls)
        self.assertEqual(rc.CUT_OFF_OUTPUT, messages[3]["content"])
        self.assertEqual("incomplete", records[0]["status"])
        self.assertEqual("length", records[0]["incomplete_reason"])
        self.assertEqual(["cut_off"], records[0]["outcomes"])
        self.assertEqual(7, records[0]["reasoning_tokens"])

    def test_without_an_observer_the_chat_turn_is_unchanged(self):
        messages, dispatch = self.turn(None)
        self.assertEqual([("submit", {"a": 1})], dispatch.calls)
        self.assertEqual("ran submit", messages[3]["content"])

    def test_a_chat_dispatch_exception_is_recorded_as_failed(self):
        records = []
        messages, dispatch = self.turn(
            records.append, finish="stop",
            dispatch=RaisingDispatch(RuntimeError))
        self.assertEqual(["failed"], records[0]["outcomes"])
        self.assertEqual(
            f"tool submit failed: RuntimeError: {gw.SENTINEL}",
            messages[3]["content"])
        self.assertEqual(1, len(dispatch.calls))
        self.assertNotIn(gw.SENTINEL, json.dumps(records))

    def test_a_chat_dispatch_interrupt_is_recorded_once_and_raises(self):
        records = []
        dispatch = RaisingDispatch(KeyboardInterrupt)
        with self.assertRaises(KeyboardInterrupt):
            self.turn(records.append, finish="stop", dispatch=dispatch)
        self.assertEqual(1, len(records))
        self.assertEqual(["submit"], records[0]["tool_calls"])
        self.assertEqual(["interrupted"], records[0]["outcomes"])
        self.assertEqual(1, len(dispatch.calls))
        self.assertNotIn(gw.SENTINEL, json.dumps(records))

    def test_without_an_observer_a_chat_interrupt_still_raises(self):
        dispatch = RaisingDispatch(KeyboardInterrupt)
        with self.assertRaises(KeyboardInterrupt):
            self.turn(None, finish="stop", dispatch=dispatch)
        self.assertEqual(1, len(dispatch.calls))


if __name__ == "__main__":
    unittest.main()
