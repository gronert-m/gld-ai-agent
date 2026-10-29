"""The token log: one line for each model request of the chat transports.

Added (2026-10-29, token log). Owner, 2026-10-29: "Can we also calculate the
tokens for each request religiously so we have the total tokens".

usage_ledger.add appends one JSON line to the file that GLD_TOKEN_LOG names.
readiness_chat._tally gives it the tokens of each reply, with the cached
input tokens, and a line with the usage "missing" for a reply with no usage
block. A request that gets no reply also gets a "missing" line. The token
counts and the clients are invented. No test makes a model call or a network
call.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import readiness_chat as rc  # noqa: E402
import usage_ledger  # noqa: E402


def lines_of(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class _Folder(unittest.TestCase):
    """A temporary folder for the daily meter and the token log. Each test
    sets GLD_TOKEN_LOG itself."""

    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.root = Path(held.name)
        self.log = self.root / "logs" / "propose-1.jsonl"
        self.meter = self.root / "meter.json"
        patcher = mock.patch.dict(os.environ, {"GLD_USAGE_LEDGER": str(self.meter)})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("GLD_TOKEN_LOG", None)

    def logged(self):
        return mock.patch.dict(os.environ, {"GLD_TOKEN_LOG": str(self.log)})


class TheTokenLogTests(_Folder):

    def test_each_add_writes_one_line_with_the_token_log(self):
        with self.logged():
            usage_ledger.add(1200, 80, cached_input_tokens=900)
            usage_ledger.add(300, 20)
        found = lines_of(self.log)
        self.assertEqual(2, len(found))
        self.assertEqual({"input_tokens": 1200, "output_tokens": 80,
                          "cached_input_tokens": 900, "usage": "reported"},
                         {key: found[0][key] for key in found[0] if key != "recorded_at_utc"})
        self.assertEqual((300, 20, 0, "reported"),
                         (found[1]["input_tokens"], found[1]["output_tokens"],
                          found[1]["cached_input_tokens"], found[1]["usage"]))
        self.assertTrue(found[0]["recorded_at_utc"].endswith("Z"))
        # The daily meter counts both, as before.
        self.assertEqual({"requests": 2, "input_tokens": 1500, "output_tokens": 100},
                         usage_ledger.today())

    def test_no_line_without_the_token_log(self):
        usage_ledger.add(1200, 80, cached_input_tokens=900)
        # (W) The daily meter still counts the call.
        self.assertEqual(1, usage_ledger.today()["requests"])
        # (C) No token log anywhere in the folder.
        self.assertEqual(["meter.json"], sorted(path.name for path in self.root.rglob("*")
                                                if path.is_file()))

    def test_a_request_with_no_usage_gets_a_missing_line_and_no_meter_count(self):
        with self.logged():
            usage_ledger.add(0, 0, usage_reported=False)
            usage_ledger.add(55, 5, usage_reported=False)
        found = lines_of(self.log)
        self.assertEqual([("missing", 0, 0, 0)] * 2,
                         [(item["usage"], item["input_tokens"], item["output_tokens"],
                           item["cached_input_tokens"]) for item in found])
        self.assertEqual(0, usage_ledger.today()["requests"])

    def test_a_token_log_that_cannot_be_written_raises_nothing(self):
        blocker = self.root / "a file"
        blocker.write_text("not a folder", encoding="utf-8")
        for target in (self.root, blocker / "under a file.jsonl"):
            with self.subTest(target=target.name), \
                    mock.patch.dict(os.environ, {"GLD_TOKEN_LOG": str(target)}):
                usage_ledger.add(10, 1)
                usage_ledger.add(0, 0, usage_reported=False)
        # The daily meter still counts the two reported calls.
        self.assertEqual(2, usage_ledger.today()["requests"])

    def test_a_permission_error_gets_a_few_more_tries(self):
        real_open = open
        refusals = {"left": 2}

        def busy(path, mode="r", *args, **kwargs):
            if str(path) == str(self.log) and refusals["left"]:
                refusals["left"] -= 1
                raise PermissionError("the file is held")
            return real_open(path, mode, *args, **kwargs)

        with self.logged(), mock.patch("builtins.open", busy), \
                mock.patch.object(usage_ledger.time, "sleep") as sleep:
            usage_ledger.add(10, 1)
        # (W) Two refusals, then the line is there.
        self.assertEqual(1, len(lines_of(self.log)))
        self.assertEqual(2, sleep.call_count)
        # (C) A file that stays held gives up after the tries and raises
        # nothing.
        refusals["left"] = 100
        with self.logged(), mock.patch("builtins.open", busy), \
                mock.patch.object(usage_ledger.time, "sleep") as sleep:
            usage_ledger.add(10, 1)
        self.assertEqual(1, len(lines_of(self.log)))
        self.assertEqual(usage_ledger.WRITE_TRIES - 1, sleep.call_count)

    def test_threads_that_add_at_the_same_time_lose_no_line(self):
        threads, each = 8, 60
        start = threading.Barrier(threads)

        def work(number):
            start.wait()
            for _ in range(each):
                usage_ledger.add(number, 1, cached_input_tokens=number,
                                 usage_reported=bool(number % 2))

        with self.logged():
            workers = [threading.Thread(target=work, args=(number,))
                       for number in range(threads)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join()
        found = lines_of(self.log)
        self.assertEqual(threads * each, len(found))
        reported = [item for item in found if item["usage"] == "reported"]
        self.assertEqual(sum(number for number in range(threads) if number % 2) * each,
                         sum(item["input_tokens"] for item in reported))


class TheTallyTests(_Folder):

    def test_a_responses_usage_block_gives_its_counts_and_its_cached_tokens(self):
        before = dict(rc.SESSION_USAGE)
        with self.logged():
            rc._tally(NS(input_tokens=1200, output_tokens=80,
                         input_tokens_details=NS(cached_tokens=900)))
            rc._tally(NS(prompt_tokens=50, completion_tokens=4,
                         prompt_tokens_details=NS(cached_tokens=10)))
            rc._tally(NS(input_tokens=7, output_tokens=1))
        self.assertEqual([(1200, 80, 900, "reported"), (50, 4, 10, "reported"),
                          (7, 1, 0, "reported")],
                         [(item["input_tokens"], item["output_tokens"],
                           item["cached_input_tokens"], item["usage"])
                          for item in lines_of(self.log)])
        self.assertEqual(before["requests"] + 3, rc.SESSION_USAGE["requests"])

    def test_a_reply_with_no_usage_gets_a_missing_line_only(self):
        before = dict(rc.SESSION_USAGE)
        with self.logged():
            rc._tally(None)
        self.assertEqual(["missing"], [item["usage"] for item in lines_of(self.log)])
        # SESSION_USAGE and the daily meter do not change.
        self.assertEqual(before, rc.SESSION_USAGE)
        self.assertEqual(0, usage_ledger.today()["requests"])

    def test_each_request_of_a_turn_gets_one_line(self):
        calls = []

        class Responses:
            def create(inner, **kwargs):
                calls.append(kwargs)
                usage = NS(input_tokens=100 * len(calls), output_tokens=5,
                           input_tokens_details=NS(cached_tokens=60))
                if len(calls) == 1:
                    return NS(id="r1", status="completed", output_text=None, usage=usage,
                              output=[NS(type="function_call", call_id="c1",
                                         name="list_problems", arguments="{}")])
                return NS(id="r2", status="completed", output=[], output_text="done",
                          usage=usage)

        state = {"input": [{"role": "user", "content": "begin"}],
                 "instructions": "rules", "mode": "server"}
        tools = [{"name": "list_problems", "description": "d",
                  "input_schema": {"type": "object", "properties": {}}}]
        with self.logged():
            rc.turn_responses(NS(responses=Responses()), "m", state, tools,
                              lambda name, args: "none")
        self.assertEqual([(100, 60), (200, 60)],
                         [(item["input_tokens"], item["cached_input_tokens"])
                          for item in lines_of(self.log)])

    def test_a_request_that_gets_no_reply_gets_a_missing_line(self):
        class Refused(Exception):
            status_code = 400

        def failing(*_args, **_kwargs):
            raise Refused("refused")

        for transport in ("responses", "chat"):
            with self.subTest(transport=transport), self.logged():
                self.log.unlink(missing_ok=True)
                if transport == "responses":
                    client = NS(responses=NS(create=failing))
                    state = {"input": [{"role": "user", "content": "begin"}],
                             "instructions": "rules", "mode": "server"}
                    turn = lambda: rc.turn_responses(client, "m", state, [],  # noqa: E731
                                                     lambda *a: "")
                else:
                    client = NS(chat=NS(completions=NS(create=failing)))
                    turn = lambda: rc.turn_openai(  # noqa: E731
                        client, "m", [{"role": "user", "content": "begin"}], [],
                        lambda *a: "")
                with self.assertRaises(Refused):
                    turn()
                self.assertEqual(["missing"], [item["usage"] for item in lines_of(self.log)])

    def test_a_chat_reply_with_usage_and_no_choice_gets_its_line(self):
        """Added (2026-10-29, token log). The chat transport counts a reply
        that has no choice before the error leaves the turn."""
        for usage, expected in (
                (NS(prompt_tokens=5000, completion_tokens=10,
                    prompt_tokens_details=NS(cached_tokens=1200)),
                 [(5000, 10, 1200, "reported")]),
                (None, [(0, 0, 0, "missing")])):
            with self.subTest(usage=usage is not None), self.logged():
                self.log.unlink(missing_ok=True)
                before = dict(rc.SESSION_USAGE)
                client = NS(chat=NS(completions=NS(
                    create=lambda usage=usage, **_kwargs: NS(choices=[], usage=usage))))
                # The turn stops on the reply as before.
                with self.assertRaises(IndexError):
                    rc.turn_openai(client, "m", [{"role": "user", "content": "begin"}],
                                   [], lambda *a: "")
                # (C) One line for the reply, and only one.
                self.assertEqual(expected,
                                 [(item["input_tokens"], item["output_tokens"],
                                   item["cached_input_tokens"], item["usage"])
                                  for item in lines_of(self.log)])
                self.assertEqual(before["requests"] + (usage is not None),
                                 rc.SESSION_USAGE["requests"])

    def test_each_request_of_a_chat_turn_gets_one_line(self):
        """Added (2026-10-29, token log). (W) A chat reply that the turn reads
        counts once, after it is in the history."""
        calls = []

        def create(**kwargs):
            calls.append(kwargs)
            usage = NS(prompt_tokens=100 * len(calls), completion_tokens=5,
                       prompt_tokens_details=NS(cached_tokens=60))
            if len(calls) == 1:
                dumped = {"id": "c1", "type": "function",
                          "function": {"name": "list_problems", "arguments": "{}"}}
                call = NS(id="c1", type="function",
                          function=NS(name="list_problems", arguments="{}"),
                          model_dump=lambda: dumped)
                return NS(choices=[NS(message=NS(content=None, tool_calls=[call]),
                                      finish_reason="tool_calls")], usage=usage)
            return NS(choices=[NS(message=NS(content="done", tool_calls=None),
                                  finish_reason="stop")], usage=usage)

        tools = [{"name": "list_problems", "description": "d",
                  "input_schema": {"type": "object", "properties": {}}}]
        messages = [{"role": "user", "content": "begin"}]
        with self.logged():
            reply = rc.turn_openai(NS(chat=NS(completions=NS(create=create))), "m",
                                   messages, tools, lambda name, args: "none")
        self.assertEqual("done", reply)
        self.assertEqual([(100, 60), (200, 60)],
                         [(item["input_tokens"], item["cached_input_tokens"])
                          for item in lines_of(self.log)])
        self.assertEqual(["user", "assistant", "tool", "assistant"],
                         [message["role"] for message in messages])

    def test_a_ctrl_c_during_a_request_gets_a_missing_line(self):
        def stopped(*_args, **_kwargs):
            raise KeyboardInterrupt

        state = {"input": [{"role": "user", "content": "begin"}],
                 "instructions": "rules", "mode": "server"}
        with self.logged(), self.assertRaises(KeyboardInterrupt):
            rc.turn_responses(NS(responses=NS(create=stopped)), "m", state, [],
                              lambda *a: "")
        self.assertEqual(["missing"], [item["usage"] for item in lines_of(self.log)])


if __name__ == "__main__":
    unittest.main()
