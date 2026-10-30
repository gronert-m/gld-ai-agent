"""The live status line of a wba message (chat_status.py).

Added (2026-10-15, reply style, item 6). Owner, 2026-10-15: "in the chat,
can we also make sure that when i ask it to do something, it should update
me whats happening". wba shows the same live line as the readiness chat:
"waiting for the gateway, request N" while a request is in flight and one
step while a tool runs, and the line goes before the reply. The runner is
the real readiness_chat.build_runner on the fake gateway of the readiness
tests. Every file and reply here is invented. No model call and no network
call happens.
"""
from __future__ import annotations

import contextlib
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


class WbaStatusTests(unittest.TestCase):

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "workspace"
        self.root.mkdir()
        (self.root / "notes.txt").write_text("An invented note.\n",
                                             encoding="utf-8")
        plain = mock.patch.object(wba.ui, "_console", False)
        plain.start()
        self.addCleanup(plain.stop)
        self.addCleanup(wba.ui.set_live, None)

    def run_main(self, steps, *typed):
        client = protocol_fakes.make_client("responses_server", steps)
        answers = list(typed)

        def ask(_prompt):
            if not answers:
                raise EOFError
            return answers.pop(0)

        real = wba.engine.build_runner

        def build(provider, system_text, tools, dispatch):
            # The real build_runner on the fake gateway, as
            # protocol_fakes.build_runner builds it.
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
        with mock.patch.object(sys, "argv", ["wba", str(self.root),
                                             "--no-packs"]), \
                mock.patch.object(wba.wb_auth, "team_name", lambda: "team"), \
                mock.patch.object(wba.gateway_sign_in, "settle",
                                  lambda flag, **kwargs: ("desktop", "")), \
                mock.patch.object(wba.engine, "build_runner", build), \
                mock.patch.object(wba.ui, "ask", ask), \
                contextlib.redirect_stdout(buffer):
            wba.main()
        return buffer.getvalue(), client

    def test_a_message_shows_the_steps_in_order_before_the_reply(self):
        text, client = self.run_main(
            [[("read_file", {"path": "notes.txt"})], "The invented reply."],
            "What does the note say?")
        steps = ["  waiting for the gateway, request 1",
                 "  reading notes.txt",
                 "  waiting for the gateway, request 2"]
        lines = text.split("\n")
        found = [lines.index(step) for step in steps]
        self.assertEqual(sorted(found), found)
        self.assertLess(found[-1], lines.index("The invented reply."))
        self.assertNotIn("\r", text)
        self.assertNotIn("waiting for the gateway", repr(client.requests))

    def test_a_message_with_no_tool_shows_one_wait_line(self):
        text, _client = self.run_main(["The invented reply."], "Hello.")
        self.assertEqual(1, text.count("waiting for the gateway"))
        self.assertNotIn("reading", text)


if __name__ == "__main__":
    unittest.main()
