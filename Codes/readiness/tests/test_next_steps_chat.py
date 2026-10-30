"""Tests for --next-steps: the doc agent prints the next steps and starts.

Added 2026-10-29. The owner: "doc check doesn't really walk me through what
to do next". doc-review writes the next steps into proposed_actions.json
and opens the doc agent with --next-steps. These tests prove two things.
The chat prints the steps before any request, and then it sends one first
message with no typing: the findings, the steps with the map from each
step number to its action or finding, and the request to walk the person
through them. That message is a normal turn: it has its token line and it
counts in the request count. With no open step the chat prints one line
and sends nothing.

No model and no network: a fake client answers. Every survey, file and
finding in here is invented.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from test_chat_context import FINDING, SENDS, _Chat, context  # noqa: E402

import readiness_chat as rc  # noqa: E402

STEPS = [
    {"step": 1, "action": 1,
     "text": "Convert questionnaire.doc into questionnaire.docx."},
    {"step": 2, "action": 2,
     "text": "Rename manual.pdf to XYZ_2019_LFS_Manual-Interviewer.pdf."},
    {"step": 3, "file": "XYZ Class Code.pdf",
     "text": "Decide on XYZ Class Code.pdf: document year mismatch. The "
             "cover states 2019. Waive it, archive it, or ask me to read "
             "it."},
]


class NextStepsTests(_Chat):

    def setUp(self) -> None:
        super().setUp()
        self.token_log = self.root / "token_log.jsonl"
        environment = mock.patch.dict(os.environ, {
            "GLD_TOKEN_LOG": str(self.token_log)})
        environment.start()
        self.addCleanup(environment.stop)
        usage = mock.patch.dict(rc.SESSION_USAGE, {
            "requests": 0, "input_tokens": 0, "output_tokens": 0})
        usage.start()
        self.addCleanup(usage.stop)

    def write_steps(self, steps: list[dict]) -> None:
        (self.docs / "proposed_actions.json").write_text(json.dumps({
            "survey": "XYZ_2020_LFS", "state": "REVIEW", "actions": [],
            "next_steps": steps}), encoding="utf-8")

    def test_the_steps_print_first_and_the_agent_starts_with_step_one(self):
        self.write_steps(STEPS)
        client, text = self.chat(
            self.argv("--next-steps", context(FINDING)),
            ["what is step 3?", "exit"])
        lines = text.splitlines()
        self.assertEqual(
            ["BANNER", "Next steps for XYZ_2020_LFS (3 open):",
             "  1. Convert questionnaire.doc into questionnaire.docx.",
             "  2. Rename manual.pdf to XYZ_2019_LFS_Manual-Interviewer.pdf.",
             "  3. Decide on XYZ Class Code.pdf: document year mismatch. The "
             "cover states 2019. Waive it, archive",
             "     it, or ask me to read it."], lines[:6])
        self.assertTrue(lines[6].startswith(SENDS), lines)
        # The first message went with no typing, and the typed message
        # went after it, alone.
        self.assertEqual(2, len(client.requests))
        self.assertEqual(
            "Before this chat opened, the screen showed the person this "
            "finding:\n"
            "- XYZ Class Code.pdf: document year mismatch. The cover states "
            "2019.\n\n"
            "The chat showed the person these next steps for XYZ_2020_LFS:\n"
            "1. Convert questionnaire.doc into questionnaire.docx. (proposed "
            "action 1)\n"
            "2. Rename manual.pdf to XYZ_2019_LFS_Manual-Interviewer.pdf. "
            "(proposed action 2)\n"
            "3. " + STEPS[2]["text"] + " (a finding about XYZ Class Code.pdf, "
            "with no proposed action)\n"
            "The number of a step with a proposed action is the number n of "
            "that action in proposed_actions.json.\n\n"
            "Walk the person through these steps one at a time, starting "
            "with step 1. For each step, say what it is and why, say what "
            "you will do, and ask for the person's yes. When a step is done "
            "or the person skips it, go on to the next step until the list "
            "is done. The person can type a step number or a question at "
            "any time.",
            client.requests[0]["input"][0]["content"])
        self.assertEqual([{"role": "user", "content": "what is step 3?"}],
                         client.requests[1]["input"])
        # A normal turn: a token line and a count for each request.
        self.assertIn("session usage: 2 model request(s)", text)
        self.assertEqual(2, len(self.token_log.read_text().splitlines()))
        # The walk-through request is in the first message only. The
        # instructions are those of a chat with no --next-steps.
        plain, _ = self.chat(self.argv(), ["hello"])
        self.assertEqual(plain.requests[0]["instructions"],
                         client.requests[0]["instructions"])

    def test_nothing_open_prints_one_line_and_sends_nothing(self):
        self.write_steps([])
        client, text = self.chat(self.argv("--next-steps"), [])
        lines = text.splitlines()
        self.assertEqual(["BANNER", "Nothing is left to do for XYZ_2020_LFS. "
                          "You can ask about the documents."], lines[:2])
        self.assertTrue(lines[2].startswith(SENDS), lines)
        self.assertEqual([], client.requests)
        self.assertFalse(self.token_log.exists())


if __name__ == "__main__":
    import unittest

    unittest.main()
