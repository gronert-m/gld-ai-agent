"""The tool protocol on every chat transport, against checking fakes.

A tool call the model made always gets an answer before any later
request. The fakes in protocol_fakes reject a request exactly where the
real APIs do, so each test here fails with a 400 if the chat ever sends
a call without its answer. The transports are the Responses API in
server state and in client state, chat completions, and Anthropic.

The live failure this covers: an exception after the model's reply and
before the tool outputs left the gateway holding a function_call with no
output, and every retry then failed with "No tool output found for
function call".
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parent))

import protocol_fakes as pf  # noqa: E402
import readiness_chat as rc  # noqa: E402

WIN_LOCK = PermissionError(
    32, "The process cannot access the file because it is being used by "
        "another process")


def answering_dispatch(name, args):
    return f"{name} answered"


def interrupt_after_create(number: int, error: BaseException):
    """Raise ``error`` in the code between the model's reply and the tool
    outputs, on the given accepted request. _tally runs there on every
    transport."""
    original = rc._tally
    count = {"n": 0}

    def tally(usage):
        count["n"] += 1
        if count["n"] == number:
            raise error
        return original(usage)

    return mock.patch.object(rc, "_tally", tally)


class ProtocolCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {
            "GLD_USAGE_LEDGER": str(Path(tmp.name) / "ledger.json")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def runner(self, transport, steps, dispatch=answering_dispatch,
               fault=None):
        client = pf.make_client(transport, steps, fault)
        runner = pf.build_runner(transport, client, "system text", [],
                                 dispatch)
        return client, runner


class TestTheFakesAreFaithful(ProtocolCase):
    def test_a_retry_without_the_repair_meets_the_live_400(self) -> None:
        """With the repair switched off, the fakes reproduce the live
        failure on every transport. This proves the fakes check what the
        real APIs check."""
        for transport in pf.TRANSPORTS:
            with self.subTest(transport=transport):
                client, runner = self.runner(
                    transport, [[("list_problems", {})], "fine"])
                with interrupt_after_create(1, WIN_LOCK):
                    with self.assertRaises(PermissionError):
                        runner.run_turn("what are the problems?")
                with mock.patch.object(rc, "repair_responses",
                                       return_value=0), \
                        mock.patch.object(rc, "repair_openai",
                                          return_value=0), \
                        mock.patch.object(rc, "repair_anthropic",
                                          return_value=0):
                    with self.assertRaises(pf.BadRequestError) as caught:
                        runner.run_turn("what are the problems?")
                message = caught.exception.message
                if transport.startswith("responses"):
                    self.assertTrue(message.startswith(
                        "No tool output found for function call call_"),
                        message)
                elif transport == "chat":
                    self.assertIn("did not have response messages", message)
                else:
                    self.assertIn("without `tool_result` blocks", message)

    def test_a_valid_history_is_accepted(self) -> None:
        for transport in pf.TRANSPORTS:
            with self.subTest(transport=transport):
                client, runner = self.runner(
                    transport, [[("list_problems", {})], "two problems."])
                self.assertEqual("two problems.",
                                 runner.run_turn("what are the problems?"))
                self.assertEqual([], client.rejections)
                self.assertEqual(2, client.accepted)


class TestEveryCallIsAnswered(ProtocolCase):
    def test_a_dispatch_that_raises_once_still_answers_every_call(self) -> None:
        for transport in pf.TRANSPORTS:
            with self.subTest(transport=transport):
                seen = {"n": 0}

                def dispatch(name, args):
                    seen["n"] += 1
                    if seen["n"] == 1:
                        raise PermissionError(*WIN_LOCK.args)
                    return f"{name} answered"

                client, runner = self.runner(
                    transport,
                    [[("list_problems", {}), ("read_contract",
                                              {"which": "naming"})],
                     "both answered."],
                    dispatch=dispatch)
                reply = runner.run_turn("check two things")
                self.assertEqual("both answered.", reply)
                self.assertEqual([], client.rejections)
                answers = pf.outputs(transport, client.requests[1])
                self.assertEqual(2, len(answers))
                self.assertTrue(answers[0].startswith(
                    "tool list_problems failed: PermissionError: "), answers)
                self.assertIn("being used by another process", answers[0])
                self.assertEqual("read_contract answered", answers[1])

    def test_an_interruption_then_a_retry_repairs_and_succeeds(self) -> None:
        for transport in pf.TRANSPORTS:
            with self.subTest(transport=transport):
                client, runner = self.runner(
                    transport,
                    [[("list_problems", {})], [("list_problems", {})],
                     "fine."])
                with interrupt_after_create(1, WIN_LOCK):
                    with self.assertRaises(PermissionError):
                        runner.run_turn("what are the problems?")
                reply = runner.run_turn("what are the problems?")
                self.assertEqual("fine.", reply)
                self.assertEqual([], client.rejections)
                self.assertEqual(1, runner.repaired)
                # The retry answers the open call first, then sends the
                # user text.
                self.assertEqual(
                    [("output", rc.INTERRUPTED_OUTPUT),
                     ("user", "what are the problems?")],
                    pf.tail(transport, client.requests[1]))

    def test_an_interruption_between_two_outputs_is_repaired(self) -> None:
        """A KeyboardInterrupt is not an Exception, so it passes the
        guard. The next turn answers whatever the interrupted turn left
        open, and each call has exactly one answer."""
        for transport in pf.TRANSPORTS:
            with self.subTest(transport=transport):
                seen = {"n": 0}

                def dispatch(name, args):
                    seen["n"] += 1
                    if seen["n"] == 2:
                        raise KeyboardInterrupt
                    return f"{name} answered"

                client, runner = self.runner(
                    transport,
                    [[("list_problems", {}), ("read_report",
                                              {"name": "data_check.md"})],
                     "fine."],
                    dispatch=dispatch)
                with self.assertRaises(KeyboardInterrupt):
                    runner.run_turn("check two things")
                self.assertEqual("fine.", runner.run_turn("again"))
                self.assertEqual([], client.rejections)
                answers = pf.outputs(transport, client.requests[1])
                self.assertEqual(2, len(answers))
                self.assertEqual(rc.INTERRUPTED_OUTPUT, answers[1])
                self.assertGreaterEqual(runner.repaired, 1)

    def test_the_round_cap_then_continue_stays_valid(self) -> None:
        for transport in pf.TRANSPORTS:
            with self.subTest(transport=transport):
                client, runner = self.runner(
                    transport,
                    [[("list_problems", {})], [("list_problems", {})],
                     "done."])
                with mock.patch.object(rc, "MAX_TOOL_ROUNDS", 2):
                    first = runner.run_turn("keep going")
                    second = runner.run_turn("continue")
                self.assertIn("tool rounds in one turn", first)
                self.assertEqual("done.", second)
                self.assertEqual([], client.rejections)
                self.assertEqual(0, runner.repaired)
                self.assertEqual(
                    [("output", "list_problems answered"),
                     ("user", "continue")],
                    pf.tail(transport, client.requests[2]))


class TestNothingPendingKeepsTheShape(ProtocolCase):
    def test_a_clean_turn_sends_today_s_requests(self) -> None:
        for transport in pf.TRANSPORTS:
            with self.subTest(transport=transport):
                client, runner = self.runner(
                    transport, [[("list_problems", {})], "one.", "two."])
                runner.run_turn("first")
                runner.run_turn("second")
                self.assertEqual(0, runner.repaired)
                self.assertEqual([], client.rejections)
                self.assertEqual([("user", "first")],
                                 pf.tail(transport, client.requests[0]))
                self.assertEqual([("output", "list_problems answered")],
                                 pf.tail(transport, client.requests[1]))
                self.assertEqual([("user", "second")],
                                 pf.tail(transport, client.requests[2]))
                for request in client.requests:
                    self.assertNotIn(rc.INTERRUPTED_OUTPUT, str(request))
                if transport == "anthropic":
                    # The plain user text stays a plain string.
                    self.assertEqual({"role": "user", "content": "second"},
                                     client.requests[2][-1])
                if transport == "responses_server":
                    self.assertEqual({"role": "user", "content": "second"},
                                     client.requests[2]["input"][0])
                    self.assertEqual(1, len(client.requests[2]["input"]))


class TestTheRepairFunctions(unittest.TestCase):
    def test_openai_inserts_after_the_answers_already_there(self) -> None:
        messages = [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "q"},
            {"role": "assistant", "content": "",
             "tool_calls": [{"id": "a"}, {"id": "b"}]},
            {"role": "tool", "tool_call_id": "a", "content": "ok"},
            {"role": "user", "content": "next"},
        ]
        self.assertEqual(1, rc.repair_openai(messages))
        self.assertEqual(["system", "user", "assistant", "tool", "tool",
                          "user"], [m["role"] for m in messages])
        self.assertEqual("b", messages[4]["tool_call_id"])
        self.assertEqual(0, rc.repair_openai(messages))

    def test_anthropic_puts_the_results_before_the_user_text(self) -> None:
        tool_use = {"type": "tool_use", "id": "t1", "name": "x", "input": {}}
        messages = [{"role": "user", "content": "q"},
                    {"role": "assistant", "content": [tool_use]},
                    {"role": "user", "content": "next"}]
        self.assertEqual(1, rc.repair_anthropic(messages))
        self.assertEqual(3, len(messages))
        self.assertEqual(
            [{"type": "tool_result", "tool_use_id": "t1",
              "content": rc.INTERRUPTED_OUTPUT},
             {"type": "text", "text": "next"}],
            messages[2]["content"])
        self.assertEqual(0, rc.repair_anthropic(messages))

    def test_responses_answers_the_pending_calls_before_the_user(self) -> None:
        state = {"input": [{"type": "function_call_output", "call_id": "a",
                            "output": "ok"},
                           {"role": "user", "content": "next"}],
                 "pending_calls": [{"call_id": "a", "name": "x"},
                                   {"call_id": "b", "name": "y"}]}
        self.assertEqual(1, rc.repair_responses(state))
        self.assertEqual(["a", "b", None],
                         [i.get("call_id") for i in state["input"]])
        self.assertEqual(0, rc.repair_responses(state))

    def test_a_state_without_pending_calls_is_left_alone(self) -> None:
        state = {"input": [{"role": "user", "content": "q"}]}
        self.assertEqual(0, rc.repair_responses(state))
        self.assertEqual([{"role": "user", "content": "q"}], state["input"])


if __name__ == "__main__":
    unittest.main()
