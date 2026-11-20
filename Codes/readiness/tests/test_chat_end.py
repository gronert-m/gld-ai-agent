"""Tests for the end of a chat of the mount, and for the names of the chats.

The owner asked on 2026-11-16 that an empty message ends the chat, as in
the card talk. On 2026-11-19 he added that every chat ends the same way,
and "yes thats fine exit also ends every chat". He also named the two
agents of prep: "call it the data prep agent, the doc prep agent".

These tests prove five things. An empty message ends each chat and sends
no request. The words exit and quit end it and send no request. The words
usage and tokens send nothing, and the chat goes on. A question goes to
the agent. Each banner holds the name of its chat and the Enter sentence,
and no banner names the end words.

No model and no network: a fake client answers. Every survey, file and
question in here is INVENTED. The token counts of the fake client are
INVENTED too.
"""
from __future__ import annotations

import copy
import io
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

ENTER = "Ask a question, or press Enter to end the chat."
USAGE = "session usage: "
# The four chats of the mount: the --stage value (None is the chat of the
# doc check, which doc-review opens with no --stage) and the banner name.
CHATS = ((None, "Doc prep agent"),
         ("readiness", "Data prep agent"),
         ("prep", "Harmonization-prep agent"),
         ("plan", "Harmonization planning agent"))


class FakeClient:
    """A Responses client that keeps a copy of each request and answers
    with one text."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.responses = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        block = SimpleNamespace(type="output_text", text="fake answer")
        message = SimpleNamespace(type="message", content=[block],
                                  status="completed", id="msg_1")
        return SimpleNamespace(
            id=f"resp_{len(self.requests)}", status="completed",
            incomplete_details=None, output=[message],
            output_text="fake answer",
            usage=SimpleNamespace(input_tokens=10, output_tokens=2))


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
            "GLD_USAGE_LEDGER": str(self.root / "ledger.json"),
            "GLD_TOKEN_LOG": str(self.root / "tokens.jsonl")})
        environment.start()
        self.addCleanup(environment.stop)

    def argv(self, stage: str | None = None) -> list[str]:
        argv = ["readiness_chat.py", "--docs", str(self.docs),
                "--provider", "company"]
        if stage is not None:
            argv += ["--stage", stage]
        return argv

    def chat(self, argv: list[str], typed: list[str]
             ) -> tuple[FakeClient, str, list[str], list[str]]:
        """rc.main with the real runner and a fake client. ``typed`` are
        the messages at the prompt; after them the input ends. Returns
        the client, the printed text, the banners and the messages that
        the chat did not read."""
        client = FakeClient()
        answers = list(typed)
        banners: list[str] = []

        def ask(prompt: str) -> str:
            if not answers:
                raise EOFError
            return answers.pop(0)

        out = io.StringIO()
        # Each chat counts its own requests, so each subtest starts at 0.
        with mock.patch.dict(rc.SESSION_USAGE, {
                "requests": 0, "input_tokens": 0, "output_tokens": 0}), \
                mock.patch.object(sys, "argv", argv), \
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
                                  return_value=os.terminal_size((100, 24))), \
                mock.patch.object(rc.ui, "ask", ask), \
                mock.patch.object(rc.ui, "banner", banners.append), \
                mock.patch.object(rc.ui, "chat_reply"), \
                redirect_stdout(out):
            rc.main()
        return client, out.getvalue(), banners, answers


class TheEndOfTheChat(_Chat):

    def test_an_empty_message_ends_each_chat_with_no_request(self):
        for stage, _name in CHATS:
            for empty in ("", "   ", "\n"):
                with self.subTest(stage=stage, empty=repr(empty)):
                    client, text, _, left = self.chat(
                        self.argv(stage), [empty, "which file is late?"])
                    self.assertEqual([], client.requests)
                    # The chat stopped at the empty message, so it did not
                    # read the question after it.
                    self.assertEqual(["which file is late?"], left)
                    self.assertIn(USAGE + "0 model request(s)", text)

    def test_exit_and_quit_end_each_chat_with_no_request(self):
        for stage, _name in CHATS:
            for word in ("exit", "quit", "EXIT", "Quit", "  exit  "):
                with self.subTest(stage=stage, word=word):
                    client, text, _, left = self.chat(
                        self.argv(stage), [word, "which file is late?"])
                    self.assertEqual([], client.requests)
                    self.assertEqual(["which file is late?"], left)
                    self.assertIn(USAGE + "0 model request(s)", text)

    def test_usage_sends_nothing_and_the_chat_goes_on(self):
        for word in ("usage", "tokens", "USAGE"):
            with self.subTest(word=word):
                client, text, _, left = self.chat(
                    self.argv("readiness"),
                    [word, "which file is late?", ""])
                self.assertEqual(1, len(client.requests))
                self.assertEqual([], left)
                # One usage line for the word, one at the end.
                self.assertEqual(2, text.count(USAGE))
                self.assertIn(USAGE + "1 model request(s)", text)

    def test_a_question_goes_to_the_agent(self):
        for stage, _name in CHATS:
            with self.subTest(stage=stage):
                client, _, _, left = self.chat(
                    self.argv(stage), ["which file is late?", ""])
                self.assertEqual(1, len(client.requests))
                self.assertEqual("which file is late?",
                                 client.requests[0]["input"][-1]["content"])
                self.assertEqual([], left)

    def test_a_word_inside_a_question_does_not_end_the_chat(self):
        client, _, _, _ = self.chat(self.argv("readiness"),
                                    ["exit the chat after this?", "quit"])
        self.assertEqual(1, len(client.requests))

    def test_the_end_of_input_still_ends_the_chat(self):
        client, _, _, _ = self.chat(self.argv("readiness"), [])
        self.assertEqual([], client.requests)


class TheNamesOfTheChats(_Chat):

    def test_each_banner_holds_its_name_and_the_enter_sentence(self):
        for stage, name in CHATS:
            with self.subTest(stage=stage):
                _, _, banners, _ = self.chat(self.argv(stage), [])
                self.assertEqual(
                    [f"{name} (World Bank gateway, gpt-fake). {ENTER}"],
                    banners)

    def test_no_banner_names_the_end_words(self):
        for stage, _name in CHATS:
            with self.subTest(stage=stage):
                _, _, banners, _ = self.chat(self.argv(stage), [])
                for word in ("exit", "quit"):
                    self.assertNotIn(word, banners[0].lower())

    def test_the_old_names_are_gone(self):
        _, _, data, _ = self.chat(self.argv("readiness"), [])
        _, _, doc, _ = self.chat(self.argv(None), [])
        self.assertFalse(data[0].startswith("Readiness chat"), data)
        self.assertFalse(doc[0].startswith("Harmonization-prep agent"), doc)

    def test_chat_name_of_each_stage(self):
        self.assertEqual("Data prep agent", rc.chat_name("readiness"))
        self.assertEqual("Doc prep agent", rc.chat_name(None))
        self.assertEqual("Harmonization-prep agent", rc.chat_name("prep"))
        self.assertEqual("Harmonization planning agent",
                         rc.chat_name("plan"))


if __name__ == "__main__":
    unittest.main()
