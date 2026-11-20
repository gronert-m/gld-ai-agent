"""Tests for the live status line of a chat message (chat_status.py).

Added (2026-10-15, reply style, item 6). Owner, 2026-10-15: "in the chat,
can we also make sure that when i ask it to do something, it should update
me whats happening, like sending to gateway, waiting for response,
calculating, or extracting... somethign like that". The readiness, prep,
plan and doc-check chats (readiness_chat._answer) show the live line of the
card agents: "waiting for the gateway, request N, m:ss" while a request is
in flight, and one step while a tool runs. The line goes before a reply box,
a confirmation box and a question. The plain screen prints one line for
each step. wba is tested in wba/tests/test_wba_status.py.

The runner is the real readiness_chat.build_runner on the fake gateway of
protocol_fakes.py. Every file name and reply is invented. No model call and
no network call happens.
"""
from __future__ import annotations

import contextlib
import io
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "assembly", CODES / "tools",
                CODES.parent / "wba"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import chat_status  # noqa: E402
import protocol_fakes  # noqa: E402
import readiness_chat as rc  # noqa: E402
import ui  # noqa: E402

ESCAPE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
REPORT_STEP = [("read_report", {"name": "data_check.md"})]
STYLED_ENV = {"GLD_PLAIN": "", "GLD_THEME": "", "GLD_GLYPHS": "unicode"}


class _Terminal(io.StringIO):
    """A captured stream that says it is a terminal."""

    def isatty(self) -> bool:
        return True


def runner_for(steps, dispatch):
    client = protocol_fakes.make_client("responses_server", steps)
    return protocol_fakes.build_runner("responses_server", client,
                                       "system", [], dispatch)


def draws(text: str) -> list[str]:
    """The texts of the live line, in the order they were drawn: each text
    after a clear that starts with the live glyph."""
    found = []
    for part in text.split("\r\x1b[J")[1:]:
        line = ESCAPE.sub("", part.split("\n")[0]).strip()
        if line.startswith("▸"):
            found.append(line)
    return found


class TheStepTests(unittest.TestCase):

    def test_a_known_tool_gets_its_step_and_its_file(self):
        self.assertEqual("reading data_check.md",
                         chat_status.step_words("read_report",
                                                {"name": "data_check.md"}))
        self.assertEqual("moving LFS_2024.dta", chat_status.step_words(
            "move_file", {"path": "Data/Stata/LFS_2024.dta",
                          "destination": "Data/Stata/Archive"}))
        self.assertEqual("running Stata",
                         chat_status.step_words("run_assembly_do", {}))
        self.assertEqual("calculating",
                         chat_status.step_words("run_calculation",
                                                {"code": "df.age.max()"}))
        self.assertEqual("moving a file", chat_status.step_words("move_file", {}))
        # Added (2026-11-20): the tool that ends a stalled calculation.
        self.assertEqual("stopping the calculation",
                         chat_status.step_words("stop_calculation", {}))
        self.assertEqual("stopping the calculation", chat_status.step_words(
            "call_tool", {"name": "stop_calculation", "arguments": {}}))

    def test_an_unknown_tool_shows_running_and_its_name(self):
        self.assertEqual("running invented_tool",
                         chat_status.step_words("invented_tool", {"x": 1}))

    def test_call_tool_shows_the_step_of_the_tool_it_runs(self):
        self.assertEqual("splitting q.pdf", chat_status.step_words(
            "call_tool", {"name": "split_pdf",
                          "arguments": {"path": "Doc/q.pdf", "pages": "1-2"}}))
        self.assertEqual("reading the tool menu",
                         chat_status.step_words("describe_tool", {"name": "x"}))

    def test_a_step_holds_no_value_of_the_call(self):
        for tool, arguments in (
                ("waive", {"target": "Data/x.dta", "reason": "SECRET-REASON"}),
                ("tabulate_column", {"path": "a.dta", "column": "income"}),
                ("run_calculation", {"code": "print('SECRET-REASON')"}),
                ("write_code_file", {"path": "a.py", "content": "SECRET"})):
            with self.subTest(tool=tool):
                words = chat_status.step_words(tool, arguments)
                self.assertNotIn("SECRET", words)
                self.assertNotIn("income", words)

    def test_every_tool_of_the_chat_menus_has_one_step(self):
        # CHANGED (2026-11-20): the names gain stop_calculation, because the
        # chats of the survey mount it next to run_calculation. The assert
        # stays an equal assert of an empty list, so the test is stricter.
        import code_change  # noqa: PLC0415
        import prep_tools  # noqa: PLC0415
        import survey_tools  # noqa: PLC0415
        import wba  # noqa: PLC0415

        names = {"list_problems", "read_report", "read_contract",
                 "describe_tool", "run_gld_audit", "audit_gld_variable_coding",
                 "analyze_gld_classification", "convert_nesstar_to_dta",
                 "run_calculation", "stop_calculation"}
        names |= {schema["name"] for schema in survey_tools.tool_schemas()}
        names |= {schema["name"] for schema in code_change.tool_schemas()}
        names |= set(prep_tools.TOOL_NAMES)
        names |= {schema["name"] for schema in wba.tool_schemas()}
        self.assertEqual([], sorted(names - set(chat_status.TOOL_STEPS)))

    def test_the_wait_words_are_the_words_of_the_card_agents(self):
        source = (CODES / "harmonization" / "run_common.py").read_text(
            encoding="utf-8")
        self.assertIn(f'WAITING_GATEWAY = "{chat_status.WAITING_GATEWAY}"',
                      source)


class TheStyledLineTests(unittest.TestCase):

    def setUp(self):
        env = mock.patch.dict(os.environ, STYLED_ENV)
        env.start()
        self.addCleanup(env.stop)
        from rich.console import Console  # noqa: PLC0415

        self.term = _Terminal()
        console = Console(file=self.term, force_terminal=True, width=80,
                          color_system="standard", highlight=False,
                          theme=ui.reply_theme())
        patch = mock.patch.object(ui, "_console", console)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(ui.set_live, None)

    def test_two_requests_and_a_tool_show_in_order_and_clear_before_the_reply(self):
        status = chat_status.ChatStatus(self.term, styled=True)
        seen = []

        def dispatch(name, args):
            seen.append((name, status.block is not None))
            return "the report text"

        runner = runner_for([REPORT_STEP, "The invented reply."],
                            status.watch(dispatch))
        self.assertTrue(status.attach(runner))
        rc._answer(runner, "What are the problems?", status=status)
        text = self.term.getvalue()
        steps = [step.split(" · ")[0] for step in draws(text)]
        ordered = []
        for step in steps:
            if not ordered or ordered[-1] != step:
                ordered.append(step)
        self.assertEqual(["▸ waiting for the gateway, request 1, 0:00",
                          "▸ reading data_check.md",
                          "▸ waiting for the gateway, request 2, 0:00"],
                         ordered)
        # The tool ran with the line on the screen, and the line went
        # before the reply: the last clear comes before the reply box.
        self.assertEqual([("read_report", True)], seen)
        self.assertLess(text.rindex("\r\x1b[J"), text.index("The invented reply."))
        self.assertFalse(draws(text[text.index("The invented reply."):]))
        self.assertIsNone(status.block)
        self.assertIsNone(ui._LIVE)

    def test_a_typed_yes_shows_its_box_with_no_live_line_over_it(self):
        status = chat_status.ChatStatus(self.term, styled=True)
        at_question = {}

        def answer(*_args):
            at_question["block"] = status.block
            at_question["text"] = self.term.getvalue()
            return "yes"

        def dispatch(name, args):
            ok = ui.gate_confirm("move LFS_2024.dta", ["MOVE LFS_2024.dta"],
                                 ui.ask)
            at_question["after"] = status.block is not None
            return "moved" if ok else "not moved"

        runner = runner_for([[("move_file", {"path": "Data/LFS_2024.dta",
                                             "destination": "Data/Archive"})],
                             "Moved."], status.watch(dispatch))
        status.attach(runner)
        with mock.patch("builtins.input", answer):
            rc._answer(runner, "Archive the old file.", status=status)
        self.assertIsNone(at_question["block"])
        before = at_question["text"]
        # The box and the question are the last output before the answer,
        # and no live line was drawn after the box.
        self.assertIn("confirmation required: move LFS_2024.dta", before)
        box = before.rindex("confirmation required")
        self.assertFalse(draws(before[box:]))
        self.assertTrue(ESCAPE.sub("", before).rstrip().endswith(
            "Type yes to move LFS_2024.dta:"), before[-80:])
        self.assertNotIn("▸", ESCAPE.sub("", before[box:]))
        # After the answer the step came back while the tool went on.
        self.assertTrue(at_question["after"])

    def test_the_reply_box_alone_clears_a_line_that_is_still_drawn(self):
        status = chat_status.ChatStatus(self.term, styled=True)
        status.begin()
        status.tool("read_report", {"name": "data_check.md"})
        self.assertIsNotNone(status.block)
        ui.chat_reply("The invented reply.")
        self.assertIsNone(status.block)
        text = self.term.getvalue()
        self.assertLess(text.rindex("\r\x1b[J"), text.index("The invented reply."))
        status.end()


class ThePlainLineTests(unittest.TestCase):

    def setUp(self):
        patch = mock.patch.object(ui, "_console", False)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(ui.set_live, None)

    def test_plain_mode_prints_one_line_for_each_step(self):
        buffer = io.StringIO()
        status = chat_status.ChatStatus(buffer, styled=False)
        runner = runner_for([REPORT_STEP, "The invented reply."],
                            status.watch(lambda name, args: "the report"))
        status.attach(runner)
        with contextlib.redirect_stdout(buffer):
            rc._answer(runner, "What are the problems?", status=status)
        lines = buffer.getvalue().split("\n")
        self.assertEqual(["  waiting for the gateway, request 1",
                          "  reading data_check.md",
                          "  waiting for the gateway, request 2",
                          "", "The invented reply.", "", ""], lines)
        self.assertNotIn("\r", buffer.getvalue())
        self.assertNotIn("\x1b", buffer.getvalue())

    def test_the_request_count_starts_again_for_each_message(self):
        buffer = io.StringIO()
        status = chat_status.ChatStatus(buffer, styled=False)
        runner = runner_for(["One.", "Two."], status.watch(lambda *a: ""))
        status.attach(runner)
        with contextlib.redirect_stdout(buffer):
            rc._answer(runner, "first", status=status)
            rc._answer(runner, "second", status=status)
        self.assertEqual(2, buffer.getvalue().count(
            "  waiting for the gateway, request 1\n"))
        self.assertNotIn("request 2", buffer.getvalue())

    def test_no_status_prints_no_step(self):
        # The other direction: _answer with no status prints the reply only.
        buffer = io.StringIO()
        runner = runner_for([REPORT_STEP, "The invented reply."],
                            lambda name, args: "the report")
        with contextlib.redirect_stdout(buffer):
            rc._answer(runner, "What are the problems?")
        self.assertEqual("\nThe invented reply.\n\n", buffer.getvalue())

    def test_an_error_ends_the_line_before_the_error_text(self):
        buffer = io.StringIO()
        status = chat_status.ChatStatus(buffer, styled=False)

        class Broken:
            def run_turn(self, text):
                status.waiting(1)
                raise RuntimeError("invented failure")

        with contextlib.redirect_stdout(buffer):
            rc._answer(Broken(), "go", status=status)
        text = buffer.getvalue()
        self.assertLess(text.index("waiting for the gateway, request 1"),
                        text.index("[error] RuntimeError: invented failure"))
        self.assertFalse(status.active)
        self.assertIsNone(ui._LIVE)

    def test_the_status_never_reaches_the_model(self):
        buffer = io.StringIO()
        status = chat_status.ChatStatus(buffer, styled=False)
        client = protocol_fakes.make_client("responses_server",
                                            [REPORT_STEP, "Done."])
        runner = protocol_fakes.build_runner(
            "responses_server", client, "system", [],
            status.watch(lambda name, args: "the report"))
        status.attach(runner)
        with contextlib.redirect_stdout(buffer):
            rc._answer(runner, "go", status=status)
        sent = repr(client.requests)
        self.assertNotIn("waiting for the gateway", sent)
        self.assertNotIn("reading data_check.md", sent)


if __name__ == "__main__":
    unittest.main()
