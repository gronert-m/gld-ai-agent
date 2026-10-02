"""A note for the next model request (build B4b, item 28).

Added (2026-10-01, B4b item 28). Owner, 2026-10-01: "yes, i agree. i also
want a note in the card saying submitted on the last allowe request of the
fill". The harmonization sessions queue the last-request notice through
``ChatRunner.queue_note`` while the observer reads the record of request
L - 1. The turn sends the queued lines as one user message after the tool
replies, so the line is part of request L (decision B4b-D19).

The clients are the scripted fakes of protocol_fakes.py. Every text is
invented. No model call and no network call happen. Each rule is tested in
both directions.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import protocol_fakes  # noqa: E402
import readiness_chat as rc  # noqa: E402

NOTE = "An invented note for the next request."
TOOLS = [{"name": "echo", "description": "Echo a number.",
          "input_schema": {"type": "object",
                           "properties": {"x": {"type": "integer"}}}}]
STEPS = [[("echo", {"x": 1})], [("echo", {"x": 2})], "done"]


def items(transport, request):
    """The input items of one request, as plain dicts."""
    return request if transport == "chat" else request["input"]


def note_texts(item):
    """The note text of one user item, or None."""
    if item.get("role") != "user":
        return None
    content = item.get("content")
    if isinstance(content, list):
        texts = [block.get("text") for block in content
                 if isinstance(block, dict) and block.get("type") == "input_text"]
        return texts[0] if texts else None
    return content


def run(transport, *, queue_on=None, before=None):
    """One turn of the real runner on the fake client. ``queue_on`` is the
    request number whose record queues the note."""
    client = protocol_fakes.make_client(transport, STEPS)
    runner = protocol_fakes.build_runner(transport, client, "rules", TOOLS,
                                         lambda name, args: f"echo {args['x']}")
    queued: list[bool] = []

    def observer(record):
        if record.get("request_no") == queue_on and record.get("tool_calls"):
            queued.append(runner.queue_note(NOTE))

    runner.set_observer(observer)
    if before is not None:
        queued.append(runner.queue_note(before))
    with mock.patch.object(rc, "_tally"):
        reply = runner.run_turn("begin")
    return client, reply, queued


class TheNoteTests(unittest.TestCase):

    def test_a_queued_note_is_the_last_item_of_the_next_request_once(self):
        # Test 9, both transports.
        for transport in protocol_fakes.TRANSPORTS:
            with self.subTest(transport=transport):
                client, reply, queued = run(transport, queue_on=1)
                self.assertEqual("done", reply)
                self.assertEqual([True], queued)
                self.assertEqual([], client.rejections)
                self.assertEqual(3, len(client.requests))
                second = items(transport, client.requests[1])
                self.assertEqual(NOTE, note_texts(second[-1]))
                # The note follows the tool reply of request 1.
                before_note = second[-2]
                self.assertTrue(before_note.get("type") == "function_call_output"
                                or before_note.get("role") == "tool", before_note)
                third = items(transport, client.requests[2])
                self.assertNotEqual(NOTE, note_texts(third[-1]))
                self.assertLessEqual(
                    sum(note_texts(item) == NOTE for item in third), 1)
                if transport == "responses_server":
                    self.assertFalse(any(note_texts(item) == NOTE for item in third))

    def test_with_no_note_the_requests_hold_no_extra_message(self):
        # Test 10: the other direction.
        for transport in protocol_fakes.TRANSPORTS:
            with self.subTest(transport=transport):
                client, reply, queued = run(transport)
                self.assertEqual(("done", []), (reply, queued))
                for request in client.requests[1:]:
                    last = items(transport, request)[-1]
                    self.assertTrue(last.get("type") == "function_call_output"
                                    or last.get("role") == "tool", last)
                self.assertFalse(any(
                    note_texts(item) not in (None, "begin")
                    for request in client.requests
                    for item in items(transport, request)))

    def test_a_note_of_before_the_turn_is_not_sent(self):
        # A note that waits from an earlier turn that ended with no call is
        # cleared at the start of the turn.
        for transport in protocol_fakes.TRANSPORTS:
            with self.subTest(transport=transport):
                client, _reply, queued = run(transport, before=NOTE)
                self.assertEqual([True], queued)
                self.assertFalse(any(note_texts(item) == NOTE
                                     for request in client.requests
                                     for item in items(transport, request)))

    def test_a_runner_with_no_control_says_false(self):
        # Test 11.
        runner = rc.ChatRunner("company", "fake", [], lambda text: "done")
        self.assertFalse(runner.queue_note(NOTE))


if __name__ == "__main__":
    unittest.main()
