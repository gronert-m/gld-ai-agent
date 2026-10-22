"""The readiness chat sends a message of several lines.

Added (2026-10-16, multi-line messages). Owner, 2026-10-16: "yes, i want
that alt + enter for a new line that makes sense". The "you> " prompt of
the readiness, prep, plan and doc-check chats reads through ui.ask_message,
and one dim line under the banner gives the keys, once.

CHANGED (2026-10-22, chat box): the hint line of the keys sits under the
chat box (ui.message_hint), so the banner has no hint line, and each stage
gives the box its placeholder (rc.CHAT_PLACEHOLDERS).

The chat runs with the real runner and the fake client of
test_chat_context.py. The keys go in through the pipe input of
prompt_toolkit, with its dummy output. No model call and no network call
happen. Every message is invented. Each rule is tested in both directions.
"""
from __future__ import annotations

import importlib.util
import io
import os
import shutil
import sys
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
READINESS = HERE.parent
for _folder in (READINESS, HERE):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import readiness_chat as rc  # noqa: E402
import test_chat_context as ctx  # noqa: E402
import ui  # noqa: E402
import wb_auth  # noqa: E402

HAS_TOOLKIT = importlib.util.find_spec("prompt_toolkit") is not None
TWO_LINES = "line one\nline two"


def texts(value) -> list[str]:
    """Every text inside a request."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in texts(item)]
    if isinstance(value, (list, tuple)):
        return [text for item in value for text in texts(item)]
    return []


class ChatMultilineTests(ctx._Chat):

    def setUp(self) -> None:
        super().setUp()
        for name, value in (("_MULTILINE_OFF", False),
                            ("_MESSAGE_HISTORY", None), ("_console", False)):
            patch = mock.patch.object(ui, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(ui.set_live, None)

    def run_chat(self, stack: ExitStack,
                 argv: list[str] | None = None) -> tuple[ctx.FakeClient, str]:
        """rc.main with the fake client. ``stack`` holds the patches of the
        prompt. The banner prints as a line BANNER. ``argv`` is the command
        line (self.argv() when None)."""
        client = ctx.FakeClient()
        out = io.StringIO()
        for patch in (
                mock.patch.object(sys, "argv", argv or self.argv()),
                mock.patch.object(wb_auth, "team_name", return_value="gld-test"),
                mock.patch.object(wb_auth, "company_client", return_value=client),
                mock.patch.object(wb_auth, "company_model",
                                  return_value="gpt-fake"),
                mock.patch.object(rc.gld_settings, "get",
                                  side_effect=lambda name, default="": default),
                mock.patch.object(shutil, "get_terminal_size",
                                  return_value=os.terminal_size((100, 24))),
                mock.patch.object(rc.ui, "banner",
                                  lambda text: print("BANNER")),
                mock.patch.object(rc.ui, "chat_reply")):
            stack.enter_context(patch)
        with redirect_stdout(out):
            rc.main()
        return client, out.getvalue()

    @unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
    def test_alt_enter_sends_a_two_line_message_with_no_banner_hint(self):
        from prompt_toolkit.application import create_app_session  # noqa: PLC0415
        from prompt_toolkit.input import create_pipe_input  # noqa: PLC0415
        from prompt_toolkit.output import DummyOutput  # noqa: PLC0415

        keys = iter(["line one\x1b\rline two\r", "a second message\r"])
        real = ui.ask_message
        seen: list = []

        def one_message(prompt, **kwargs):
            seen.append((prompt, kwargs))
            # Each message has its own pipe, which ends after its keys, so
            # a key that fails gives EOFError and never a wait.
            with create_pipe_input() as pipe, \
                    create_app_session(input=pipe, output=DummyOutput()):
                pipe.send_text(next(keys, "\x04"))
                pipe.close()
                return real(prompt, **kwargs)

        with ExitStack() as stack:
            stack.enter_context(mock.patch.object(ui, "_tty",
                                                  return_value=True))
            ask = stack.enter_context(mock.patch.object(
                rc.ui, "ask", side_effect=AssertionError("ui.ask read it")))
            stack.enter_context(mock.patch.object(rc.ui, "ask_message",
                                                  side_effect=one_message))
            client, text = self.run_chat(stack)
        ask.assert_not_called()
        self.assertEqual(2, len(client.requests))
        self.assertIn(TWO_LINES, texts(client.requests[0]["input"]))
        self.assertIn("a second message", texts(client.requests[1]["input"]))
        lines = text.splitlines()
        # CHANGED (2026-10-22, chat box): the banner has no hint line. The
        # hint is in the box, which writes to the output of prompt_toolkit,
        # never to stdout. The test checked one hint line under the banner.
        self.assertEqual("BANNER", lines[0])
        self.assertNotIn("new line", text)
        self.assertNotIn("Alt+Enter", text)
        # The prep stage (the default) gives its placeholder to the box.
        self.assertEqual([("you> ", {"placeholder": "Ask the prep agent"})] * 3,
                         seen)

    def test_each_stage_has_a_placeholder(self):
        self.assertEqual({"readiness", "plan", "prep"},
                         set(rc.CHAT_PLACEHOLDERS))
        for stage, text in rc.CHAT_PLACEHOLDERS.items():
            with self.subTest(stage=stage):
                self.assertTrue(text.startswith("Ask "))
                self.assertLess(len(text), 50)

    def test_the_readiness_stage_gives_its_placeholder(self):
        seen: list = []

        def ask_message(prompt, **kwargs):
            seen.append(kwargs)
            raise EOFError

        with ExitStack() as stack:
            stack.enter_context(mock.patch.object(rc.ui, "ask_message",
                                                  side_effect=ask_message))
            self.run_chat(stack, self.argv("--stage", "readiness"))
        self.assertEqual([{"placeholder": "Ask about the readiness reports"}],
                         seen)

    def test_a_blank_line_inside_the_message_is_sent(self):
        messages = iter(["line one\n\nline three"])

        def ask_message(prompt, **kwargs):
            self.assertEqual("you> ", prompt)
            try:
                return next(messages)
            except StopIteration:
                raise EOFError from None

        with ExitStack() as stack:
            stack.enter_context(mock.patch.object(rc.ui, "ask_message",
                                                  side_effect=ask_message))
            client, _text = self.run_chat(stack)
        self.assertEqual(1, len(client.requests))
        self.assertIn("line one\n\nline three",
                      texts(client.requests[0]["input"]))

    def test_an_empty_message_sends_nothing(self):
        messages = iter(["  \n \n", ""])

        def ask_message(prompt, **kwargs):
            try:
                return next(messages)
            except StopIteration:
                raise EOFError from None

        with ExitStack() as stack:
            stack.enter_context(mock.patch.object(rc.ui, "ask_message",
                                                  side_effect=ask_message))
            client, _text = self.run_chat(stack)
        self.assertEqual([], client.requests)

    def test_a_pipe_reads_one_line_and_shows_no_hint(self):
        # The other direction: stdin is no terminal (the tests, the
        # mailbox), so the message is ui.ask and the hint does not show.
        answers = iter(["one line"])

        def ask(prompt):
            try:
                return next(answers)
            except StopIteration:
                raise EOFError from None

        with ExitStack() as stack:
            stack.enter_context(mock.patch.object(rc.ui, "ask",
                                                  side_effect=ask))
            client, text = self.run_chat(stack)
        self.assertEqual(1, len(client.requests))
        self.assertIn("one line", texts(client.requests[0]["input"]))
        # CHANGED (2026-10-22, chat box): the old hint constant is gone, so
        # the test checks the words of the new hint line.
        self.assertNotIn(ui.message_hint(), text)
        self.assertNotIn("new line", text)


if __name__ == "__main__":
    unittest.main()
