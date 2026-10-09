"""Tests for --context: the findings that a screen showed before it opened
the chat.

On 2026-10-09 the owner opened the agent at the year question of the doc
check and typed "what is this document". The agent asked which document,
because the chat did not know the finding on the screen. --context gives
the chat those findings. These tests prove five things. The chat prints
one line for each finding, after the banner and before the line about
what answering sends. The first request carries the findings with the
first message, and a later message goes alone. No request goes before the
person types. A chat with no --context sends the same first request as
before. A lost chain sends the findings again.

No model and no network: a fake client answers. Every survey, file and
finding in here is invented.
"""
from __future__ import annotations

import copy
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
READINESS = HERE.parent
if str(READINESS) not in sys.path:
    sys.path.insert(0, str(READINESS))

import readiness_chat as rc  # noqa: E402
import wb_auth  # noqa: E402

FILE = "XYZ Class Code.pdf"
FINDING = {"file": FILE, "finding": "document year mismatch",
           "reason": "The cover states 2019."}
KNOWS = ("The agent knows the finding: XYZ Class Code.pdf, document year "
         "mismatch.")
SENDS = "Answering sends report text"


class FakeClient:
    """A Responses client that keeps a deep copy of the keyword arguments
    of each request and answers with one text. ``fail_at`` is the number
    of a request that raises the error of a lost chain once."""

    def __init__(self, fail_at: int | None = None) -> None:
        self.requests: list[dict] = []
        self.fail_at = fail_at
        self.responses = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        if self.fail_at == len(self.requests):
            self.fail_at = None
            raise RuntimeError("previous_response_id not found")
        block = SimpleNamespace(type="output_text", text="fake answer")
        message = SimpleNamespace(type="message", content=[block],
                                  status="completed", id="msg_1")
        return SimpleNamespace(
            id=f"resp_{len(self.requests)}", status="completed",
            incomplete_details=None, output=[message],
            output_text="fake answer",
            usage=SimpleNamespace(input_tokens=10, output_tokens=2))


def context(item: dict) -> str:
    return f"--context={json.dumps(item)}"


class _Chat(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.docs = self.root / "docreview"
        self.docs.mkdir()
        environment = mock.patch.dict(os.environ, {
            "WB_TEAM_NAME": "gld-test",
            "GLD_READINESS_CONFIG": str(self.root / "no-settings.json"),
            "GLD_USAGE_LEDGER": str(self.root / "ledger.json")})
        environment.start()
        self.addCleanup(environment.stop)

    def argv(self, *extra: str) -> list[str]:
        return ["readiness_chat.py", "--docs", str(self.docs),
                "--provider", "company", *extra]

    def chat(self, argv: list[str], typed: list[str],
             client: FakeClient | None = None,
             columns: int = 100) -> tuple[FakeClient, str]:
        """rc.main with the real runner and a fake client. ``typed`` are
        the messages at the prompt; after them the input ends. Returns
        the client and the printed text. The banner prints as a line
        BANNER, so the order of the lines shows."""
        client = client or FakeClient()
        answers = list(typed)

        def ask(prompt: str) -> str:
            if not answers:
                raise EOFError
            return answers.pop(0)

        out = io.StringIO()
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(wb_auth, "team_name",
                                  return_value="gld-test"), \
                mock.patch.object(wb_auth, "company_client",
                                  return_value=client), \
                mock.patch.object(wb_auth, "company_model",
                                  return_value="gpt-fake"), \
                mock.patch.object(rc.gld_settings, "get",
                                  side_effect=lambda name, default="":
                                  default), \
                mock.patch.object(shutil, "get_terminal_size",
                                  return_value=os.terminal_size(
                                      (columns, 24))), \
                mock.patch.object(rc.ui, "ask", ask), \
                mock.patch.object(rc.ui, "banner",
                                  lambda text: print("BANNER")), \
                mock.patch.object(rc.ui, "chat_reply"), \
                redirect_stdout(out):
            rc.main()
        return client, out.getvalue()


class ScreenTests(_Chat):

    def test_the_knows_line_and_the_reason_come_after_the_banner(self):
        _, text = self.chat(self.argv(context(FINDING)), [])
        lines = text.splitlines()
        self.assertEqual("BANNER", lines[0])
        self.assertEqual(KNOWS, lines[1])
        self.assertEqual("The cover states 2019.", lines[2])
        self.assertTrue(lines[3].startswith(SENDS), lines)

    def test_no_context_prints_no_knows_line(self):
        _, text = self.chat(self.argv(), [])
        lines = text.splitlines()
        self.assertEqual("BANNER", lines[0])
        self.assertTrue(lines[1].startswith(SENDS), lines)
        self.assertNotIn("The agent knows", text)

    def test_each_finding_has_its_line_and_more_has_one_line(self):
        other = {"file": "b.pdf", "finding": "descriptor undeterminable",
                 "reason": ""}
        _, text = self.chat(self.argv(context(FINDING), context(other),
                                      context({"more": 3})), [])
        lines = text.splitlines()
        self.assertEqual([KNOWS, "The cover states 2019.",
                          "The agent knows the finding: b.pdf, descriptor "
                          "undeterminable.",
                          "The agent can read 3 more findings in the review "
                          "table."], lines[1:5])
        self.assertTrue(lines[5].startswith(SENDS), lines)

    def test_a_long_reason_wraps_at_words_and_is_never_cut(self):
        reason = " ".join(f"word{n}" for n in range(60)) + "."
        _, text = self.chat(self.argv(context(dict(FINDING, reason=reason))),
                            [], columns=41)
        lines = text.splitlines()
        end = next(n for n, line in enumerate(lines)
                   if line.startswith(SENDS))
        printed = lines[1:end]
        self.assertGreater(len(printed), 3, "the lines did not wrap")
        for line in printed:
            self.assertLessEqual(len(line), 40, line)
        self.assertNotIn("...", text)
        words = " ".join(printed).split()
        self.assertEqual((KNOWS + " " + reason).split(), words)

    def test_a_bad_value_is_a_usage_error_and_sends_nothing(self):
        for value in ("--context=not json", context(["a list"]),
                      context({"file": FILE}),
                      context({"finding": "no file"}),
                      context(dict(FINDING, extra="x")),
                      context({"more": 0})):
            with self.subTest(value=value):
                client = FakeClient()
                with self.assertRaises(SystemExit) as stop, \
                        mock.patch("sys.stderr", io.StringIO()):
                    self.chat(self.argv(value), ["hello"], client=client)
                self.assertEqual(2, stop.exception.code)
                self.assertEqual([], client.requests)

    def test_control_characters_do_not_reach_the_screen(self):
        _, text = self.chat(self.argv(context(dict(
            FINDING, reason="The cover\x1b[31m states 2019."))), [])
        self.assertNotIn("\x1b", text)
        self.assertIn("The cover[31m states 2019.", text)


class RequestTests(_Chat):

    def test_no_request_goes_before_the_person_types(self):
        for typed in ([], ["exit"], ["", "usage", "exit"]):
            with self.subTest(typed=typed):
                client, text = self.chat(self.argv(context(FINDING)), typed)
                self.assertEqual([], client.requests)
                self.assertIn(KNOWS, text)

    def test_the_first_request_carries_the_finding(self):
        client, _ = self.chat(self.argv(context(FINDING)),
                              ["what is this document"])
        self.assertEqual(1, len(client.requests))
        first = client.requests[0]["input"]
        self.assertEqual(1, len(first))
        self.assertEqual("user", first[0]["role"])
        self.assertEqual(
            "Before this chat opened, the screen showed the person this "
            "finding:\n"
            "- XYZ Class Code.pdf: document year mismatch. The cover states "
            "2019.\n\n"
            "The person typed:\nwhat is this document", first[0]["content"])

    def test_a_later_message_goes_alone(self):
        client, _ = self.chat(self.argv(context(FINDING)),
                              ["what is this document", "and its year?"])
        self.assertEqual(2, len(client.requests))
        second = client.requests[1]
        self.assertEqual("resp_1", second.get("previous_response_id"))
        self.assertEqual([{"role": "user", "content": "and its year?"}],
                         second["input"])

    def test_no_context_sends_the_base_first_request(self):
        client, _ = self.chat(self.argv(), ["what is this document"])
        self.assertEqual(1, len(client.requests))
        self.assertEqual([{"role": "user",
                           "content": "what is this document"}],
                         client.requests[0]["input"])

    def test_the_context_changes_only_the_first_message(self):
        """The instructions, the tools and every other field are the same
        with and without --context."""
        base, _ = self.chat(self.argv(), ["what is this document"])
        given, _ = self.chat(self.argv(context(FINDING)),
                             ["what is this document"])
        plain, carried = base.requests[0], given.requests[0]
        self.assertEqual(sorted(plain), sorted(carried))
        for key in plain:
            if key != "input":
                self.assertEqual(plain[key], carried[key], key)
        self.assertNotEqual(plain["input"], carried["input"])
        self.assertTrue(carried["input"][0]["content"].endswith(
            "The person typed:\nwhat is this document"))

    def test_ask_takes_the_finding_as_the_first_message(self):
        client, _ = self.chat(self.argv("--ask", "first question",
                                        context(FINDING)), [])
        self.assertEqual(1, len(client.requests))
        content = client.requests[0]["input"][0]["content"]
        self.assertIn("- XYZ Class Code.pdf: document year mismatch.",
                      content)
        self.assertTrue(content.endswith(
            "The person typed:\nfirst question"))

    def test_more_goes_in_the_block(self):
        client, _ = self.chat(self.argv(context(FINDING),
                                        context({"more": 1})), ["hi"])
        content = client.requests[0]["input"][0]["content"]
        self.assertTrue(content.startswith(
            "Before this chat opened, the screen showed the person these "
            "findings:\n"), content)
        self.assertIn("- 1 more finding is in the review table.", content)

    def test_a_lost_chain_sends_the_finding_again(self):
        client, _ = self.chat(self.argv(context(FINDING)),
                              ["what is this document", "and its year?"],
                              client=FakeClient(fail_at=2))
        self.assertEqual(3, len(client.requests))
        retry = client.requests[2]
        self.assertNotIn("previous_response_id", retry)
        self.assertEqual(1, len(retry["input"]))
        content = retry["input"][0]["content"]
        self.assertIn("- XYZ Class Code.pdf: document year mismatch.",
                      content)
        self.assertTrue(content.endswith("The person typed:\nand its year?"))

    def test_without_context_a_lost_chain_retries_the_message(self):
        client, _ = self.chat(self.argv(),
                              ["what is this document", "and its year?"],
                              client=FakeClient(fail_at=2))
        self.assertEqual(3, len(client.requests))
        self.assertEqual([{"role": "user", "content": "and its year?"}],
                         client.requests[2]["input"])


if __name__ == "__main__":
    unittest.main()
