"""ui.ask_message: a chat message of several lines.

Added (2026-10-16, multi-line messages). Owner, 2026-10-16: "What if i want
to do another line? like i want to write a code and show it but the code
has multiple lines", and "yes, i want that alt + enter for a new line that
makes sense". On a terminal with prompt_toolkit, Enter sends the message,
and Alt+Enter (Escape then Enter), Ctrl+J or a paste give a new line.
Everywhere else the message is ui.ask, as before.

The keys go in through the pipe input of prompt_toolkit, with its dummy
output, so no keyboard is needed. Two tests use a real pseudo terminal on
POSIX. No model call and no network call happen. Every message is invented.
Each rule is tested in both directions.
"""
from __future__ import annotations

import builtins
import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
READINESS = HERE.parent
if str(READINESS) not in sys.path:
    sys.path.insert(0, str(READINESS))

import ui  # noqa: E402

HAS_TOOLKIT = importlib.util.find_spec("prompt_toolkit") is not None
ENTER = "\r"
ALT_ENTER = "\x1b\r"
CTRL_J = "\n"
# The Windows console gives Ctrl+J and Ctrl+Enter as Escape, then Ctrl+J.
WINDOWS_CTRL_J = "\x1b\n"
PASTE_START, PASTE_END = "\x1b[200~", "\x1b[201~"


class _Reset(unittest.TestCase):
    """Each test starts with the multi-line input on, with no history, with
    no live line and with the plain screen."""

    def setUp(self) -> None:
        for name, value in (("_MULTILINE_OFF", False),
                            ("_MESSAGE_HISTORY", None), ("_console", False)):
            patch = mock.patch.object(ui, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(ui.set_live, None)


@unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
class TheKeysTests(_Reset):
    """The keys of a message, through the pipe input of prompt_toolkit."""

    def read(self, keys: str, prompt: str = "you> ") -> str:
        from prompt_toolkit.application import create_app_session  # noqa: PLC0415
        from prompt_toolkit.input import create_pipe_input  # noqa: PLC0415
        from prompt_toolkit.output import DummyOutput  # noqa: PLC0415

        with create_pipe_input() as pipe, \
                create_app_session(input=pipe, output=DummyOutput()), \
                mock.patch.object(ui, "_tty", return_value=True), \
                mock.patch.object(ui, "ask", side_effect=AssertionError(
                    "the old path read the message")):
            pipe.send_text(keys)
            # The end of the pipe: keys that do not send the message give
            # EOFError, and the test never waits.
            pipe.close()
            return ui.ask_message(prompt)

    def test_alt_enter_gives_a_new_line(self):
        self.assertEqual("line one\nline two",
                         self.read("line one" + ALT_ENTER + "line two" + ENTER))

    def test_ctrl_j_gives_a_new_line(self):
        self.assertEqual("line one\nline two",
                         self.read("line one" + CTRL_J + "line two" + ENTER))

    def test_the_ctrl_j_of_the_windows_console_gives_a_new_line(self):
        self.assertEqual("line one\nline two",
                         self.read("line one" + WINDOWS_CTRL_J + "line two"
                                   + ENTER))

    def test_enter_sends_one_line(self):
        # The other direction: Enter sends at once, with no new line.
        self.assertEqual("line one", self.read("line one" + ENTER))

    def test_enter_alone_gives_an_empty_message(self):
        self.assertEqual("", self.read(ENTER))

    def test_a_blank_line_inside_a_message_is_kept(self):
        self.assertEqual("line one\n\nline three",
                         self.read("line one" + ALT_ENTER + ALT_ENTER
                                   + "line three" + ENTER))

    def test_a_paste_of_three_lines_keeps_them_and_enter_sends_them(self):
        paste = PASTE_START + "first\rsecond\rthird" + PASTE_END
        self.assertEqual("first\nsecond\nthird", self.read(paste + ENTER))

    def test_a_paste_does_not_send(self):
        # The line breaks of the paste did not send it: the text typed
        # after the paste is in the same message.
        paste = PASTE_START + "first\r\nsecond\nthird" + PASTE_END
        self.assertEqual("first\nsecond\nthird and more",
                         self.read(paste + " and more" + ENTER))
        # A paste with no Enter after it is not sent: the input ends first.
        with self.assertRaises(EOFError):
            self.read(paste)

    def test_a_code_block_keeps_its_indentation(self):
        code = ("if x == 1:" + ALT_ENTER + "    y = 2" + CTRL_J
                + "print(y)" + ENTER)
        self.assertEqual("if x == 1:\n    y = 2\nprint(y)", self.read(code))

    def test_a_typed_tab_is_kept(self):
        self.assertEqual("if x:\n\ty = 2",
                         self.read("if x:" + ALT_ENTER + "\ty = 2" + ENTER))

    def test_ctrl_c_raises_keyboard_interrupt(self):
        with self.assertRaises(KeyboardInterrupt):
            self.read("half a message\x03")

    def test_ctrl_d_in_an_empty_message_raises_eof(self):
        with self.assertRaises(EOFError):
            self.read("\x04")

    def test_ctrl_d_in_a_message_does_not_end_the_input(self):
        self.assertEqual("kept", self.read("kept\x04" + ENTER))

    def test_ctrl_z_on_windows_ends_an_empty_message(self):
        with mock.patch.object(ui, "_WINDOWS", True):
            with self.assertRaises(EOFError):
                self.read("\x1a")
            # The other direction: Ctrl+Z inside a message changes nothing.
            self.assertEqual("kept", self.read("kept\x1a" + ENTER))

    def test_the_up_arrow_gives_the_earlier_message(self):
        self.assertEqual("first message", self.read("first message" + ENTER))
        self.assertEqual("first message", self.read("\x1b[A" + ENTER))

    def test_the_live_line_goes_before_the_read_and_comes_back_after(self):
        order: list[str] = []

        class Line:
            def hold(self):
                order.append("hold")

            def resume(self):
                order.append("resume")

        ui.set_live(Line())
        with mock.patch.object(ui, "_drop_pending_input",
                               side_effect=lambda: order.append("drop")):
            self.assertEqual("x", self.read("x" + ENTER))
        self.assertEqual(["hold", "drop", "resume"], order)

    def test_the_live_line_comes_back_after_a_ctrl_c(self):
        order: list[str] = []
        line = mock.Mock()
        line.hold.side_effect = lambda: order.append("hold")
        line.resume.side_effect = lambda: order.append("resume")
        ui.set_live(line)
        with self.assertRaises(KeyboardInterrupt):
            self.read("x\x03")
        self.assertEqual(["hold", "resume"], order)


@unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
class TheEarlierKeysTests(_Reset):
    """prompt_toolkit keeps the keys that came in with the Enter of a
    message and gives them to the next read. Those keys came before the
    next question, so they go away, as in ui.ask. A paste with no paste
    marks, for example "l1", Enter, "l2", Enter, then sends only "l1"."""

    def reads(self, groups: list[str], count: int) -> list[str]:
        """``count`` messages from one pipe. Before read n, the pipe gets
        ``groups[n]`` (if there is one). The pipe closes before the last
        read, so a read with no keys gives "EOFError" and never waits."""
        from prompt_toolkit.application import create_app_session  # noqa: PLC0415
        from prompt_toolkit.input import create_pipe_input  # noqa: PLC0415
        from prompt_toolkit.output import DummyOutput  # noqa: PLC0415

        got: list[str] = []
        with create_pipe_input() as pipe, \
                create_app_session(input=pipe, output=DummyOutput()), \
                mock.patch.object(ui, "_tty", return_value=True), \
                mock.patch.object(ui, "ask", side_effect=AssertionError(
                    "the old path read the message")):
            for number in range(count):
                if number < len(groups):
                    pipe.send_text(groups[number])
                if number == count - 1:
                    pipe.close()
                try:
                    got.append(ui.ask_message("you> "))
                except EOFError:
                    got.append("EOFError")
        return got

    def test_the_keys_read_with_the_last_enter_go_away(self):
        # Two lines arrive in one read. Before the fix, the second message
        # was "l2" with no key typed after the question.
        self.assertEqual(["l1", "EOFError"],
                         self.reads(["l1" + ENTER + "l2" + ENTER], 2))

    def test_the_keys_typed_after_a_message_still_arrive(self):
        # The other direction: keys that come after the first message are
        # the next message.
        self.assertEqual(["l1", "l2"],
                         self.reads(["l1" + ENTER, "l2" + ENTER], 2))

    def test_a_paste_after_a_message_still_keeps_its_lines(self):
        paste = PASTE_START + "l1\rl2\rl3" + PASTE_END
        self.assertEqual(["first", "l1\nl2\nl3"],
                         self.reads(["first" + ENTER, paste + ENTER], 2))


class TheLookTests(unittest.TestCase):

    def test_the_prompt_has_the_question_color(self):
        with mock.patch.object(ui, "_rich", return_value=object()):
            self.assertEqual("ansicyan", ui._toolkit_style())
            # The [s] screen gives its own choice.
            self.assertEqual("", ui._toolkit_style(False))
        with mock.patch.object(ui, "_rich", return_value=None):
            self.assertEqual("", ui._toolkit_style())
            self.assertEqual("ansicyan", ui._toolkit_style(True))

    def test_a_rich_style_becomes_the_words_of_prompt_toolkit(self):
        with mock.patch.object(ui, "_rich", return_value=object()), \
                mock.patch.object(ui, "_question_style",
                                  return_value="bold bright_cyan on_black"):
            self.assertEqual("bold ansibrightcyan", ui._toolkit_style())

    def test_a_continuation_line_starts_under_the_text(self):
        self.assertEqual(" " * 5, ui.continuation_indent(5, 80))
        self.assertEqual(" " * 40, ui.continuation_indent(40, 80))

    def test_a_prompt_wider_than_half_of_the_screen_gives_no_indent(self):
        # The [s] question is 77 characters wide.
        self.assertEqual("", ui.continuation_indent(41, 80))
        self.assertEqual("", ui.continuation_indent(77, 100))
        self.assertEqual(" " * 77, ui.continuation_indent(77, 160))


class TheOldPathTests(_Reset):
    """Everything that is not a terminal with prompt_toolkit reads one line
    with ui.ask, as before."""

    def test_a_pipe_reads_with_ask_and_imports_no_prompt_toolkit(self):
        imported: list[str] = []
        real_import = builtins.__import__

        def watch(name, *args, **kwargs):
            if name.startswith("prompt_toolkit"):
                imported.append(name)
            return real_import(name, *args, **kwargs)

        with mock.patch.object(ui, "ask", return_value="typed") as ask, \
                mock.patch.object(ui.sys, "stdin", io.StringIO("")), \
                mock.patch.object(builtins, "__import__", side_effect=watch):
            self.assertEqual("typed", ui.ask_message("you> "))
            self.assertFalse(ui.multiline_ready())
        ask.assert_called_once_with("you> ")
        self.assertEqual([], imported)

    def test_a_piped_child_reads_the_line_and_never_loads_prompt_toolkit(self):
        child = textwrap.dedent("""
            import sys
            sys.path.insert(0, %r)
            import ui
            got = ui.ask_message("you> ")
            print("GOT:" + repr(got))
            print("LOADED:" + repr("prompt_toolkit" in sys.modules))
        """) % str(READINESS)
        done = subprocess.run([sys.executable, "-c", child],
                              input="a message\nthe next line\n",
                              capture_output=True, text=True, timeout=60,
                              env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertIn("GOT:'a message'", done.stdout, done.stderr)
        self.assertIn("LOADED:False", done.stdout, done.stderr)

    def test_a_failing_import_falls_back_to_ask(self):
        real_import = builtins.__import__

        def refuse(name, *args, **kwargs):
            if name.startswith("prompt_toolkit"):
                raise ImportError("invented: no prompt_toolkit")
            return real_import(name, *args, **kwargs)

        with mock.patch.object(ui, "_tty", return_value=True), \
                mock.patch.object(ui, "ask", return_value="one line") as ask, \
                mock.patch.object(builtins, "__import__", side_effect=refuse):
            self.assertFalse(ui.multiline_ready())
            self.assertEqual("one line", ui.ask_message("you> "))
        ask.assert_called_once_with("you> ")

    @unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
    def test_an_error_inside_prompt_toolkit_falls_back_once_with_a_line(self):
        out = io.StringIO()
        with mock.patch.object(ui, "_tty", return_value=True), \
                mock.patch.object(ui, "_message_session",
                                  side_effect=RuntimeError("invented")) as made, \
                mock.patch.object(ui, "ask", side_effect=["first", "second"]) as ask, \
                contextlib.redirect_stdout(out):
            self.assertTrue(ui.multiline_ready())
            self.assertEqual("first", ui.ask_message("you> "))
            # The later message reads one line at once.
            self.assertFalse(ui.multiline_ready())
            self.assertEqual("second", ui.ask_message("you> "))
        self.assertEqual(1, made.call_count)
        self.assertEqual(2, ask.call_count)
        self.assertEqual([ui.MULTILINE_FAILED.format(error="RuntimeError")],
                         out.getvalue().splitlines())

    @unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
    def test_the_end_keys_are_not_errors_of_prompt_toolkit(self):
        # The other direction: Ctrl+C and the end of input go up, and the
        # multi-line input stays on.
        for error in (KeyboardInterrupt, EOFError):
            session = mock.Mock()
            session.prompt.side_effect = error
            with self.subTest(error=error.__name__), \
                    mock.patch.object(ui, "_tty", return_value=True), \
                    mock.patch.object(ui, "_message_session",
                                      return_value=session), \
                    mock.patch.object(ui, "ask") as ask:
                with self.assertRaises(error):
                    ui.ask_message("you> ")
                ask.assert_not_called()
                self.assertTrue(ui.multiline_ready())


class TheHiddenNotesTests(unittest.TestCase):
    """A failed start of prompt_toolkit leaves no traceback on the screen,
    and a note of another module still shows."""

    def unraisable(self, module: str):
        def owner():
            pass

        owner.__module__ = module
        return mock.Mock(object=owner)

    def test_the_notes_of_asyncio_and_prompt_toolkit_are_hidden(self):
        previous = mock.Mock()
        with mock.patch.object(sys, "unraisablehook", previous):
            with ui._toolkit_notes_hidden():
                sys.unraisablehook(self.unraisable("asyncio.base_events"))
                sys.unraisablehook(self.unraisable("prompt_toolkit.application"))
                sys.unraisablehook(self.unraisable("invented_module"))
            # After the read, the hook of Python is back.
            self.assertIs(previous, sys.unraisablehook)
        self.assertEqual(1, previous.call_count)
        self.assertEqual("invented_module",
                         previous.call_args[0][0].object.__module__)

    def test_only_the_coroutine_warning_is_hidden(self):
        import warnings  # noqa: PLC0415

        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            with ui._toolkit_notes_hidden():
                warnings.warn("coroutine 'Application.run_async' was never "
                              "awaited", RuntimeWarning)
                warnings.warn("an invented warning", RuntimeWarning)
        self.assertEqual(["an invented warning"],
                         [str(item.message) for item in seen])


class TheShortAnswerTests(_Reset):
    """A yes question, a card key and a number choice read one line with
    ui.ask, which did not change."""

    def test_ask_reads_one_line_with_input(self):
        with mock.patch.object(ui, "_tty", return_value=True), \
                mock.patch.object(builtins, "input",
                                  return_value="yes") as typed, \
                mock.patch.object(ui, "ask_message",
                                  side_effect=AssertionError("ask_message")):
            self.assertEqual("yes", ui.ask("  Type yes to run this: "))
        typed.assert_called_once_with("  Type yes to run this: ")

    def test_a_gate_asks_its_yes_with_ask(self):
        with mock.patch.object(ui, "ask", return_value="yes") as ask, \
                mock.patch.object(ui, "ask_message",
                                  side_effect=AssertionError("ask_message")), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(ui.gate_confirm("move the file", ["a line"],
                                            builtins.input))
        ask.assert_called_once_with("  Type yes to move the file: ")

    def test_ask_holds_no_prompt_toolkit(self):
        import inspect  # noqa: PLC0415

        self.assertNotIn("prompt_toolkit", inspect.getsource(ui.ask))
        self.assertNotIn("ask_message", inspect.getsource(ui.ask))


class TheHintTests(_Reset):

    def test_the_hint_shows_on_a_terminal_that_reads_several_lines(self):
        out = io.StringIO()
        with mock.patch.object(ui, "multiline_ready", return_value=True), \
                contextlib.redirect_stdout(out):
            ui.multiline_hint()
        self.assertEqual([ui.MULTILINE_HINT], out.getvalue().splitlines())
        self.assertEqual("Enter sends. Alt+Enter or Ctrl+J starts a new line.",
                         ui.MULTILINE_HINT)

    def test_no_hint_when_the_message_is_one_line(self):
        out = io.StringIO()
        with mock.patch.object(ui, "multiline_ready", return_value=False), \
                contextlib.redirect_stdout(out):
            ui.multiline_hint()
        self.assertEqual("", out.getvalue())


def _pty_run(code: str, prompt: str, keys: list[bytes]) -> str:
    """Run ``code`` in a child on a pseudo terminal. After ``prompt`` shows,
    type ``keys`` one group at a time, and give the output of the child.
    The keys wait for the prompt, because the keys typed before a question
    go away (ui._drop_pending_input)."""
    import pty  # noqa: PLC0415
    import select  # noqa: PLC0415

    master, slave = pty.openpty()
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "TERM": "xterm",
           "PROMPT_TOOLKIT_NO_CPR": "1"}
    env.pop("GLD_PLAIN", None)
    proc = subprocess.Popen([sys.executable, "-c", code], stdin=slave,
                            stdout=slave, stderr=slave, close_fds=True,
                            env=env)
    os.close(slave)
    out = b""

    def drain(seconds: float, until: bytes | None = None) -> None:
        nonlocal out
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if until is not None and until in out:
                return
            ready, _, _ = select.select([master], [], [], 0.05)
            if not ready:
                continue
            try:
                chunk = os.read(master, 4096)
            except OSError:
                return
            if not chunk:
                return
            out += chunk

    try:
        drain(30, until=prompt.encode())
        drain(0.3)
        for group in keys:
            try:
                os.write(master, group)
            except OSError:  # the child has ended: no more keys
                break
            drain(0.3)
        proc.wait(timeout=30)
        drain(0.3)
    finally:
        if proc.poll() is None:
            proc.kill()
        os.close(master)
    return out.decode("utf-8", "replace")


@unittest.skipUnless(os.name == "posix" and HAS_TOOLKIT,
                     "the real terminal half needs a pty and prompt_toolkit")
class TheRealTerminalTests(unittest.TestCase):

    CHILD = textwrap.dedent("""
        import sys
        sys.path.insert(0, %r)
        import ui
        got = ui.%s
        print("GOT:" + repr(got))
    """)

    def test_a_real_terminal_reads_two_lines_with_alt_enter(self):
        out = _pty_run(self.CHILD % (str(READINESS), 'ask_message("you> ")'),
                       "you> ", [b"line one", b"\x1b\r", b"line two", b"\r"])
        self.assertIn("GOT:'line one\\nline two'", out)
        # The prompt is cyan, and the second line starts under the text.
        self.assertIn("\x1b[0;36myou> ", out)
        self.assertIn("     line two", out)

    def test_a_refused_socket_gives_the_one_line_and_no_traceback(self):
        # asyncio needs a socket pair for its event loop. With every socket
        # refused (as the network guard of the tests does), prompt_toolkit
        # cannot start: the message reads one line, after one dim line.
        child = textwrap.dedent("""
            import socket, sys
            class NoSocket(socket.socket):
                def __init__(self, *args, **kwargs):
                    raise OSError("invented: no socket")
            socket.socket = NoSocket
            sys.path.insert(0, %r)
            import ui
            got = ui.ask_message("you> ")
            print("GOT:" + repr(got))
        """) % str(READINESS)
        out = _pty_run(child, "you> ", [b"one line\n"])
        self.assertIn("GOT:'one line'", out)
        self.assertIn(ui.MULTILINE_FAILED.format(error="OSError"), out)
        self.assertNotIn("Traceback", out)
        self.assertNotIn("never awaited", out)

    def test_ask_on_a_real_terminal_still_reads_one_line(self):
        out = _pty_run(self.CHILD % (str(READINESS), 'ask("q: ")'),
                       "q: ", [b"first\nsecond\n"])
        self.assertIn("GOT:'first'", out)
        self.assertNotIn("second'", out)


if __name__ == "__main__":
    unittest.main()
