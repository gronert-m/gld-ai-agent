"""wba sends a message of several lines.

Added (2026-10-16, multi-line messages). Owner, 2026-10-16: "yes, i want
that alt + enter for a new line that makes sense". The "wba> " prompt reads
through ui.ask_message, and one dim line under the banner gives the keys,
once. The runner is the real readiness_chat.build_runner on the fake
gateway of the readiness tests. The keys go in through the pipe input of
prompt_toolkit, with its dummy output. Every file and message here is
invented. No model call and no network call happen. Each rule is tested in
both directions.

CHANGED (2026-10-22, chat box): the hint line of the keys sits under the
chat box (ui.message_hint), so the banner has no hint line, and the box
shows wba.PLACEHOLDER.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
READINESS_TESTS = HERE.parents[1] / "Codes" / "readiness" / "tests"
for _folder in (HERE.parent, READINESS_TESTS):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import wba  # noqa: E402
import protocol_fakes  # noqa: E402

ui = wba.ui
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


class WbaMultilineTests(unittest.TestCase):

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "workspace"
        self.root.mkdir()
        for name, value in (("_console", False), ("_MULTILINE_OFF", False),
                            ("_MESSAGE_HISTORY", None)):
            patch = mock.patch.object(ui, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(ui.set_live, None)

    def run_main(self, steps, stack: contextlib.ExitStack):
        """wba.main on the fake gateway. ``stack`` holds the patches of the
        prompt."""
        client = protocol_fakes.make_client("responses_server", steps)
        real = wba.engine.build_runner

        def build(provider, system_text, tools, dispatch):
            with mock.patch.object(wba.wb_auth, "company_client",
                                   return_value=client), \
                    mock.patch.object(wba.wb_auth, "company_model",
                                      return_value="gpt-fake"), \
                    mock.patch.object(wba.engine.gld_settings, "get",
                                      side_effect=lambda name, default=None:
                                      default):
                return real(provider, system_text, tools, dispatch)

        # CHANGED (2026-10-30, sign-in question): wba asks App or Desktop at
        # launch now. This helper answers it with no line and no change of
        # the environment, so the screen and the other tests stay as they
        # were. test_wba.py tests the question itself.
        buffer = io.StringIO()
        for patch in (
                mock.patch.object(sys, "argv", ["wba", str(self.root),
                                                "--no-packs"]),
                mock.patch.object(wba.wb_auth, "team_name", lambda: "team"),
                mock.patch.object(wba.gateway_sign_in, "settle",
                                  lambda flag, **kwargs: ("desktop", "")),
                mock.patch.object(wba.engine, "build_runner", build),
                mock.patch.object(wba.ui, "banner",
                                  lambda text: print("BANNER"))):
            stack.enter_context(patch)
        with contextlib.redirect_stdout(buffer):
            wba.main()
        return buffer.getvalue(), client

    @unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
    def test_ctrl_j_sends_a_two_line_message_with_no_banner_hint(self):
        from prompt_toolkit.application import create_app_session  # noqa: PLC0415
        from prompt_toolkit.input import create_pipe_input  # noqa: PLC0415
        from prompt_toolkit.output import DummyOutput  # noqa: PLC0415

        keys = iter(["line one\nline two\r"])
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

        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(ui, "_tty",
                                                  return_value=True))
            ask = stack.enter_context(mock.patch.object(
                ui, "ask", side_effect=AssertionError("ui.ask read it")))
            stack.enter_context(mock.patch.object(ui, "ask_message",
                                                  side_effect=one_message))
            text, client = self.run_main(["The invented reply."], stack)
        ask.assert_not_called()
        self.assertEqual(1, len(client.requests))
        self.assertIn(TWO_LINES, texts(client.requests[0]["input"]))
        # CHANGED (2026-10-22, chat box): the banner has no hint line. The
        # hint is in the box, which writes to the output of prompt_toolkit,
        # never to stdout. The test checked one hint line under the banner.
        self.assertEqual("BANNER", text.splitlines()[0])
        self.assertNotIn("new line", text)
        self.assertNotIn("Alt+Enter", text)
        self.assertEqual([("wba> ", {"placeholder": wba.PLACEHOLDER})] * 2,
                         seen)
        self.assertEqual("Ask wba about this workspace", wba.PLACEHOLDER)

    def test_a_pipe_reads_one_line_and_shows_no_hint(self):
        # The other direction: no terminal, so the message is ui.ask and
        # the hint does not show.
        answers = iter(["one line"])

        def ask(_prompt):
            try:
                return next(answers)
            except StopIteration:
                raise EOFError from None

        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(ui, "ask", side_effect=ask))
            text, client = self.run_main(["The invented reply."], stack)
        self.assertEqual(1, len(client.requests))
        self.assertIn("one line", texts(client.requests[0]["input"]))
        # CHANGED (2026-10-22, chat box): the old hint constant is gone, so
        # the test checks the words of the new hint line.
        self.assertNotIn(ui.message_hint(), text)
        self.assertNotIn("new line", text)

    def test_the_gates_still_ask_with_ui_ask(self):
        # A yes question reads one line: the default confirm of each gated
        # tool is ui.ask, never ui.ask_message.
        for name in ("write_file", "move_file", "copy_file", "merge_pdfs",
                     "run_command"):
            with self.subTest(tool=name):
                default = getattr(wba.WorkspaceTools, name).__defaults__[-1]
                self.assertIs(ui.ask, default)
                self.assertIsNot(ui.ask_message, default)


if __name__ == "__main__":
    unittest.main()
