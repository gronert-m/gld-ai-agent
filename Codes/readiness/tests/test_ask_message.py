"""ui.ask_message: a chat message of several lines, in the chat box.

Added (2026-10-16, multi-line messages). Owner, 2026-10-16: "What if i want
to do another line? like i want to write a code and show it but the code
has multiple lines", and "yes, i want that alt + enter for a new line that
makes sense". On a terminal with prompt_toolkit, Enter sends the message,
and Alt+Enter (Escape then Enter), Ctrl+J or a paste give a new line.
Everywhere else the message is ui.ask, as before.

CHANGED (2026-10-22, chat box). Owner, 2026-10-22: "i want it to be like
the way you can type in Claude Code CLi in powershell", and "like use the
same shortcuts as claduecode". The message is typed in a framed box with a
placeholder and one hint line, and the keys are the keys of Claude Code.
Four tests changed what they assert, each with a CHANGED note: Ctrl+C
clears the draft (it raised KeyboardInterrupt), Ctrl+Z undoes on Windows
(it ended an empty message), the hint sits under the box (it was a line of
the banner), and the box replaces the continuation prompt (the tests of
continuation_indent are gone with the function).

The keys go in through the pipe input of prompt_toolkit, with its dummy
output, so no keyboard is needed. The tests of the look write the screen to
a VT100 output on a StringIO. Some tests use a real pseudo terminal on
POSIX. No model call and no network call happen. Every message is
invented. Each rule is tested in both directions.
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
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
READINESS = HERE.parent
if str(READINESS) not in sys.path:
    sys.path.insert(0, str(READINESS))

import theme  # noqa: E402
import ui  # noqa: E402

HAS_TOOLKIT = importlib.util.find_spec("prompt_toolkit") is not None
ENTER = "\r"
ALT_ENTER = "\x1b\r"
CTRL_J = "\n"
# The Windows console gives Ctrl+J and Ctrl+Enter as Escape, then Ctrl+J.
WINDOWS_CTRL_J = "\x1b\n"
PASTE_START, PASTE_END = "\x1b[200~", "\x1b[201~"
UP, DOWN, LEFT, RIGHT = "\x1b[A", "\x1b[B", "\x1b[D", "\x1b[C"
HOME, END, DELETE = "\x1b[H", "\x1b[F", "\x1b[3~"
CTRL_LEFT, CTRL_RIGHT = "\x1b[1;5D", "\x1b[1;5C"
SHIFT_LEFT, SHIFT_RIGHT = "\x1b[1;2D", "\x1b[1;2C"
SHIFT_HOME, SHIFT_END = "\x1b[1;2H", "\x1b[1;2F"
CTRL_SHIFT_LEFT, CTRL_SHIFT_RIGHT = "\x1b[1;6D", "\x1b[1;6C"
BACKSPACE = "\x7f"
# Most terminals send "\x08" for Ctrl+Backspace.
CTRL_BACKSPACE = "\x08"
ALT_BACKSPACE = "\x1b\x7f"
ESC_ESC = "\x1b\x1b"
CTRL = {letter: chr(ord(letter) - 96) for letter in "acdeklruwyz"}
CTRL_UNDERSCORE = "\x1f"
HINT_WT = ("Enter sends   Shift+Enter new line   Esc Esc clears   "
           "Up earlier messages")
HINT_OTHER = ("Enter sends   Ctrl+J new line   Esc Esc clears   "
              "Up earlier messages")


class _Reset(unittest.TestCase):
    """Each test starts with the chat box on, with no history, with no live
    line, with the plain screen and with the keys of a system that is not
    Windows (a test that wants Windows patches ui._WINDOWS)."""

    def setUp(self) -> None:
        for name, value in (("_MULTILINE_OFF", False),
                            ("_MESSAGE_HISTORY", None), ("_console", False),
                            ("_WINDOWS", False)):
            patch = mock.patch.object(ui, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(ui.set_live, None)


@contextlib.contextmanager
def _pipe_session(output=None):
    """A pipe input of prompt_toolkit and an output (the dummy output when
    None), with ui._tty True and ui.ask refused."""
    from prompt_toolkit.application import create_app_session  # noqa: PLC0415
    from prompt_toolkit.input import create_pipe_input  # noqa: PLC0415
    from prompt_toolkit.output import DummyOutput  # noqa: PLC0415

    with create_pipe_input() as pipe, \
            create_app_session(input=pipe,
                               output=output or DummyOutput()), \
            mock.patch.object(ui, "_tty", return_value=True), \
            mock.patch.object(ui, "ask", side_effect=AssertionError(
                "the old path read the message")):
        yield pipe


class _KeysCase(_Reset):

    def read(self, keys: str, prompt: str = "you> ", **kwargs) -> str:
        with _pipe_session() as pipe:
            pipe.send_text(keys)
            # The end of the pipe: keys that do not send the message give
            # EOFError, and the test never waits.
            pipe.close()
            return ui.ask_message(prompt, **kwargs)

    def read_slowly(self, groups: list[str], **kwargs) -> str:
        """One message. Each group of keys comes 0.3 seconds after the last
        one, as a person types, so the box draws itself between them."""
        with _pipe_session() as pipe:
            def send() -> None:
                for group in groups:
                    time.sleep(0.3)
                    pipe.send_text(group)
                time.sleep(0.3)
                pipe.close()

            sender = threading.Thread(target=send, daemon=True)
            sender.start()
            try:
                return ui.ask_message("you> ", **kwargs)
            finally:
                sender.join(timeout=30)


@unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
class TheKeysTests(_KeysCase):
    """The keys that send and the keys that give a new line."""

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

    def test_a_backslash_then_enter_gives_a_new_line(self):
        # The backslash goes away, as in Claude Code.
        self.assertEqual("line one\nline two",
                         self.read("line one\\" + ENTER + "line two" + ENTER))
        self.assertEqual("one\ntwo\nthree",
                         self.read("one\\" + ENTER + "two\\" + ENTER + "three"
                                   + ENTER))

    def test_a_backslash_that_is_not_before_the_cursor_stays(self):
        # The other direction: a backslash inside the text, or with a space
        # after it, is text, and Enter sends.
        self.assertEqual("C:\\data\\file", self.read("C:\\data\\file" + ENTER))
        self.assertEqual("ends with \\ ", self.read("ends with \\ " + ENTER))
        self.assertEqual("a\\b", self.read("a\\b" + LEFT + RIGHT + ENTER))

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

    def test_a_paste_that_ends_with_a_backslash_keeps_it(self):
        # The backslash rule is for a typed Enter, not for the line breaks
        # of a paste.
        paste = PASTE_START + "C:\\folder\\\rnext" + PASTE_END
        self.assertEqual("C:\\folder\\\nnext", self.read(paste + ENTER))

    def test_a_code_block_keeps_its_indentation(self):
        code = ("if x == 1:" + ALT_ENTER + "    y = 2" + CTRL_J
                + "print(y)" + ENTER)
        self.assertEqual("if x == 1:\n    y = 2\nprint(y)", self.read(code))

    def test_a_typed_tab_is_kept(self):
        self.assertEqual("if x:\n\ty = 2",
                         self.read("if x:" + ALT_ENTER + "\ty = 2" + ENTER))

    def test_ctrl_d_in_an_empty_message_raises_eof(self):
        with self.assertRaises(EOFError):
            self.read(CTRL["d"])

    def test_ctrl_d_in_a_message_does_not_end_the_input(self):
        self.assertEqual("kept", self.read("kept" + CTRL["d"] + ENTER))

    def test_ctrl_d_deletes_the_character_after_the_cursor(self):
        self.assertEqual("bc", self.read("abc" + CTRL["a"] + CTRL["d"]
                                         + ENTER))
        self.assertEqual("one\nwo", self.read("one" + CTRL_J + "two"
                                              + CTRL["a"] + CTRL["d"] + ENTER))

    def test_ctrl_l_draws_the_box_again_and_keeps_the_text(self):
        self.assertEqual("abc", self.read("abc" + CTRL["l"] + ENTER))
        self.assertEqual("one\ntwo", self.read("one" + CTRL_J + "two"
                                               + CTRL["l"] + ENTER))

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


@unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
class TheStopKeysTests(_KeysCase):
    """Ctrl+C, an outside SIGINT and Ctrl+Z."""

    def test_ctrl_c_clears_the_draft(self):
        # CHANGED (2026-10-22, chat box): Ctrl+C clears the draft, as in
        # Claude Code. It raised KeyboardInterrupt. The owner asked for the
        # keys of Claude Code.
        self.assertEqual("new", self.read("half a message" + CTRL["c"]
                                          + "new" + ENTER))
        self.assertEqual("new", self.read("one" + CTRL_J + "two" + CTRL["c"]
                                          + "new" + ENTER))

    def test_ctrl_c_in_an_empty_box_does_nothing(self):
        # The other direction: no exception, and the box stays open.
        self.assertEqual("x", self.read(CTRL["c"] + "x" + ENTER))
        self.assertEqual("", self.read(CTRL["c"] + CTRL["c"] + ENTER))

    def run_with_sigint(self) -> None:
        """One message that gets an outside SIGINT when the box starts."""
        real = ui._message_box

        def box(*args, **kwargs):
            app = real(*args, **kwargs)
            app.pre_run_callables.append(app.key_processor.send_sigint)
            return app

        with _pipe_session() as pipe, \
                mock.patch.object(ui, "_message_box", side_effect=box):
            pipe.send_text("typed")
            ui.ask_message("you> ")

    def test_an_outside_sigint_still_raises_keyboard_interrupt(self):
        with self.assertRaises(KeyboardInterrupt):
            self.run_with_sigint()
        # The box stays on for the next message.
        self.assertTrue(ui._MULTILINE_OFF is False)

    def test_the_live_line_comes_back_after_a_keyboard_interrupt(self):
        # CHANGED (2026-10-22, chat box): the interrupt comes from an
        # outside SIGINT. It came from Ctrl+C, which now clears the draft.
        order: list[str] = []
        line = mock.Mock()
        line.hold.side_effect = lambda: order.append("hold")
        line.resume.side_effect = lambda: order.append("resume")
        ui.set_live(line)
        with self.assertRaises(KeyboardInterrupt):
            self.run_with_sigint()
        self.assertEqual(["hold", "resume"], order)

    def test_ctrl_z_on_windows_undoes(self):
        # CHANGED (2026-10-22, chat box): on Windows, Ctrl+Z undoes. It
        # ended an empty message. The owner asked for undo, and a run of
        # undos must not end the chat.
        with mock.patch.object(ui, "_WINDOWS", True):
            self.assertEqual("one two", self.read("one two" + CTRL["w"]
                                                  + CTRL["z"] + ENTER))
            # Ctrl+Z in an empty box does not end the input.
            self.assertEqual("x", self.read(CTRL["z"] + CTRL["z"] + "x"
                                            + ENTER))

    def test_ctrl_z_elsewhere_stops_the_program_as_in_a_shell(self):
        # The other direction: not on Windows, Ctrl+Z suspends (the test
        # catches the call), and the text stays.
        from prompt_toolkit.application import Application  # noqa: PLC0415

        with mock.patch.object(Application, "suspend_to_background") as stop, \
                mock.patch("prompt_toolkit.utils."
                           "suspend_to_background_supported",
                           return_value=True):
            self.assertEqual("one two", self.read("one two" + CTRL["z"]
                                                  + ENTER))
        stop.assert_called_once_with()


@unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
class TheEditingKeysTests(_KeysCase):
    """The editing keys of Claude Code, on one line and on two lines."""

    def test_ctrl_a_and_home_go_to_the_start_of_the_line(self):
        for key in (CTRL["a"], HOME):
            with self.subTest(key=repr(key)):
                self.assertEqual("Xabc", self.read("abc" + key + "X" + ENTER))
                # Two lines: the start of the current line, not of the box.
                self.assertEqual("one\nXtwo", self.read(
                    "one" + CTRL_J + "two" + key + "X" + ENTER))

    def test_ctrl_e_and_end_go_to_the_end_of_the_line(self):
        for key in (CTRL["e"], END):
            with self.subTest(key=repr(key)):
                self.assertEqual("abcX", self.read(
                    "abc" + LEFT + LEFT + key + "X" + ENTER))
                # Two lines: the end of the first line, not of the box.
                self.assertEqual("oneX\ntwo", self.read(
                    "one" + CTRL_J + "two" + CTRL["a"] + UP + key + "X"
                    + ENTER))

    def test_ctrl_k_deletes_to_the_end_of_the_line(self):
        self.assertEqual("ab", self.read("abcdef" + CTRL["a"] + RIGHT + RIGHT
                                         + CTRL["k"] + ENTER))
        # Two lines: the line break and the second line stay.
        self.assertEqual("o\ntwo", self.read(
            "one" + CTRL_J + "two" + UP + CTRL["a"] + RIGHT + CTRL["k"]
            + ENTER))

    def test_ctrl_u_deletes_to_the_start_of_the_line_and_a_repeat_goes_on(self):
        self.assertEqual("def", self.read("abc def" + LEFT + LEFT + LEFT
                                          + CTRL["u"] + ENTER))
        two = "one" + CTRL_J + "two"
        self.assertEqual("one\n", self.read(two + CTRL["u"] + ENTER))
        # A repeat deletes the line break, and the next one the first line.
        self.assertEqual("one", self.read(two + CTRL["u"] * 2 + ENTER))
        self.assertEqual("", self.read(two + CTRL["u"] * 3 + ENTER))

    def test_ctrl_w_deletes_back_to_the_previous_space(self):
        self.assertEqual("path/to ", self.read("path/to file" + CTRL["w"]
                                               + ENTER))
        self.assertEqual("", self.read("path/to" + CTRL["w"] + ENTER))
        self.assertEqual("one two\n", self.read(
            "one two" + CTRL_J + "three" + CTRL["w"] + ENTER))

    def test_ctrl_backspace_deletes_the_previous_word(self):
        # A word ends at a "/", so Ctrl+Backspace deletes less than Ctrl+W.
        self.assertEqual("path/", self.read("path/to" + CTRL_BACKSPACE
                                            + ENTER))
        self.assertEqual("one\ntwo ", self.read(
            "one" + CTRL_J + "two three" + CTRL_BACKSPACE + ENTER))
        # The Ctrl+Backspace of the Windows hook arrives as Alt+Backspace.
        self.assertEqual("path/", self.read("path/to" + ALT_BACKSPACE + ENTER))

    def test_backspace_still_deletes_one_character(self):
        # The other direction.
        self.assertEqual("path/t", self.read("path/to" + BACKSPACE + ENTER))
        self.assertEqual("one\n", self.read("one" + CTRL_J + BACKSPACE
                                            + CTRL_J + ENTER))
        # On Windows "\x08" is the plain Backspace of the console, and the
        # hook gives Ctrl+Backspace (TheWindowsKeyTests).
        with mock.patch.object(ui, "_WINDOWS", True):
            self.assertEqual("path/t", self.read("path/to" + CTRL_BACKSPACE
                                                 + ENTER))

    def test_ctrl_y_pastes_the_text_deleted_last(self):
        self.assertEqual("twoone ", self.read("one two" + CTRL["w"]
                                              + CTRL["a"] + CTRL["y"] + ENTER))
        self.assertEqual("defabc ", self.read("abc def" + CTRL["a"] + "\x1bf"
                                              + RIGHT + CTRL["k"] + CTRL["a"]
                                              + CTRL["y"] + ENTER))
        self.assertEqual("one\ntwo", self.read("one" + CTRL_J + "two"
                                               + CTRL["u"] + CTRL["y"]
                                               + ENTER))

    def test_alt_b_alt_f_and_ctrl_arrows_go_one_word(self):
        for back, forward in (("\x1bb", "\x1bf"), (CTRL_LEFT, CTRL_RIGHT)):
            with self.subTest(back=repr(back)):
                self.assertEqual("one Xtwo", self.read("one two" + back + "X"
                                                       + ENTER))
                self.assertEqual("oneX two", self.read(
                    "one two" + CTRL["a"] + forward + "X" + ENTER))
                self.assertEqual("one\nX two", self.read(
                    "one" + CTRL_J + "two" + back + "X " + ENTER))

    def test_alt_d_deletes_to_the_end_of_the_word(self):
        self.assertEqual(" two", self.read("one two" + CTRL["a"] + "\x1bd"
                                           + ENTER))
        self.assertEqual("one\n three", self.read(
            "one" + CTRL_J + "two three" + CTRL["a"] + "\x1bd" + ENTER))

    def test_ctrl_underscore_undoes(self):
        self.assertEqual("one two", self.read("one two" + CTRL["w"]
                                              + CTRL_UNDERSCORE + ENTER))
        self.assertEqual("one\ntwo", self.read("one" + CTRL_J + "two"
                                               + CTRL["u"] + CTRL_UNDERSCORE
                                               + ENTER))

    def test_up_and_down_move_inside_a_box_of_two_lines(self):
        self.assertEqual("oneX\ntwo", self.read("one" + CTRL_J + "two" + UP
                                                + "X" + ENTER))
        self.assertEqual("one\ntwoX", self.read("one" + CTRL_J + "two" + UP
                                                + DOWN + "X" + ENTER))


@unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
class TheSelectionTests(_KeysCase):
    """Shift with an arrow, Home or End selects text. Typing replaces the
    selection, and Backspace or Delete removes it."""

    def test_shift_left_selects_and_typing_replaces(self):
        self.assertEqual("one X", self.read("one two" + SHIFT_LEFT * 3 + "X"
                                            + ENTER))

    def test_shift_right_selects_and_delete_removes(self):
        self.assertEqual("e two", self.read("one two" + CTRL["a"]
                                            + SHIFT_RIGHT * 2 + DELETE
                                            + ENTER))

    def test_shift_home_selects_to_the_start_of_the_line(self):
        # Fn+Shift+Left on the owner's laptop is Shift+Home.
        self.assertEqual("X", self.read("one two" + SHIFT_HOME + "X" + ENTER))
        self.assertEqual("one\n", self.read("one" + CTRL_J + "two"
                                            + SHIFT_HOME + BACKSPACE + ENTER))

    def test_shift_end_selects_to_the_end_of_the_line(self):
        self.assertEqual("", self.read("one two" + CTRL["a"] + SHIFT_END
                                       + DELETE + ENTER))
        self.assertEqual("\ntwo", self.read("one" + CTRL_J + "two" + UP
                                            + CTRL["a"] + SHIFT_END + DELETE
                                            + ENTER))

    def test_ctrl_shift_arrows_select_one_word(self):
        self.assertEqual("one ", self.read("one two" + CTRL_SHIFT_LEFT
                                           + BACKSPACE + ENTER))
        self.assertEqual("X two", self.read("one two" + CTRL["a"]
                                            + CTRL_SHIFT_RIGHT + "X" + ENTER))

    def test_an_arrow_ends_the_selection(self):
        # The other direction: after Left, typing inserts and keeps the
        # text that was selected.
        self.assertEqual("one tXwo", self.read("one two" + SHIFT_LEFT + LEFT
                                               + "X" + ENTER))
        self.assertEqual("one twoX", self.read("one two" + SHIFT_LEFT + RIGHT
                                               + "X" + ENTER))


@unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
class TheHistoryTests(_KeysCase):
    """Up and Down step through the earlier messages of the chat. Ctrl+R
    searches them. Esc Esc and Ctrl+C keep the cleared draft there."""

    def test_the_up_arrow_gives_the_earlier_message(self):
        self.assertEqual("first message", self.read("first message" + ENTER))
        self.assertEqual("first message", self.read(UP + ENTER))

    def test_up_and_down_step_through_the_earlier_messages(self):
        self.read("alpha" + ENTER)
        self.read("beta" + ENTER)
        self.assertEqual("beta", self.read(UP + UP + DOWN + ENTER))
        # "beta" again is not a new entry, so two steps up give "alpha".
        self.assertEqual("alpha", self.read(UP + UP + ENTER))
        # Down after the newest message gives back the draft.
        self.assertEqual("draft", self.read("draft" + UP + DOWN + ENTER))

    def test_an_earlier_message_of_two_lines_comes_back_whole(self):
        self.read("one" + CTRL_J + "two" + ENTER)
        self.assertEqual("one\ntwo", self.read(UP + ENTER))

    def test_an_empty_message_does_not_go_to_the_history(self):
        self.read("kept" + ENTER)
        self.read(ENTER)
        self.read("  " + ENTER)
        self.assertEqual("kept", self.read(UP + ENTER))

    def test_ctrl_r_searches_the_earlier_messages(self):
        self.read("alpha one" + ENTER)
        self.read("beta two" + ENTER)
        self.assertEqual("alpha one", self.read(CTRL["r"] + "alp" + ENTER
                                                + ENTER))
        self.assertEqual("beta two", self.read(CTRL["r"] + "two" + ENTER
                                               + ENTER))

    def test_esc_esc_clears_the_draft(self):
        self.assertEqual("new", self.read("draft" + ESC_ESC + "new" + ENTER))
        self.assertEqual("", self.read("one" + CTRL_J + "two" + ESC_ESC
                                       + ENTER))

    def test_esc_esc_in_an_empty_box_does_nothing(self):
        self.assertEqual("x", self.read(ESC_ESC + "x" + ENTER))

    def test_one_esc_does_not_clear(self):
        # The other direction: one Escape is the start of Alt keys and of
        # Esc+Enter, so the draft stays.
        self.assertEqual("one Xtwo", self.read("one two" + "\x1bb" + "X"
                                               + ENTER))
        self.assertEqual("draft\nmore", self.read("draft" + ALT_ENTER + "more"
                                                  + ENTER))

    def test_up_gives_back_the_draft_that_esc_esc_cleared(self):
        self.assertEqual("draft", self.read_slowly(["draft", ESC_ESC, UP,
                                                    ENTER]))

    def test_up_gives_back_the_draft_that_ctrl_c_cleared(self):
        self.assertEqual("one\ntwo", self.read_slowly(
            ["one" + CTRL_J + "two", CTRL["c"], UP, ENTER]))

    def test_a_cleared_draft_of_spaces_does_not_go_to_the_history(self):
        self.read("kept" + ENTER)
        self.assertEqual("kept", self.read_slowly(["   ", ESC_ESC, UP,
                                                   ENTER]))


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
        got: list[str] = []
        with _pipe_session() as pipe:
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


def _vt100_output(columns: int = 60):
    """A VT100 output of prompt_toolkit on a StringIO, and the StringIO."""
    from prompt_toolkit.data_structures import Size  # noqa: PLC0415
    from prompt_toolkit.output.vt100 import Vt100_Output  # noqa: PLC0415

    written = io.StringIO()
    return Vt100_Output(written, lambda: Size(rows=24, columns=columns),
                        term="xterm", enable_cpr=False), written


@unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
class TheBoxTests(_Reset):
    """The look of the box, written to a VT100 output."""

    def render(self, keys: str, glyphs: str = "unicode", **kwargs):
        """The message and the text that the box wrote."""
        output, written = _vt100_output()
        with _pipe_session(output) as pipe, \
                mock.patch.object(theme, "glyph_set", return_value=glyphs):
            pipe.send_text(keys)
            pipe.close()
            got = ui.ask_message("you> ", **kwargs)
        return got, written.getvalue()

    def test_the_frame_the_prompt_the_placeholder_and_the_hint_show(self):
        with mock.patch.dict(os.environ, {"WT_SESSION": ""}):
            got, text = self.render(ENTER, color=True,
                                    placeholder="Ask the agent about this card")
        self.assertEqual("", got)
        for mark in ("╭", "╮", "╰", "╯", "─", "│"):
            self.assertIn(mark, text)
        # The prompt has the question color (cyan), and the placeholder,
        # the frame and the hint are grey.
        self.assertIn("\x1b[0;36m> ", text)
        self.assertIn("\x1b[0;90mAsk the agent about this card", text)
        self.assertIn("\x1b[0;90m╭", text)
        self.assertIn("Enter sends   Ctrl+J new line", text)

    def test_the_default_placeholder_shows_when_the_caller_gives_none(self):
        _, text = self.render(ENTER, color=True)
        self.assertIn(ui.BOX_PLACEHOLDER, text)
        # The other direction: an empty placeholder shows no grey text.
        _, text = self.render(ENTER, color=True, placeholder="")
        self.assertNotIn(ui.BOX_PLACEHOLDER, text)

    def test_the_old_windows_console_gets_square_corners(self):
        _, text = self.render(ENTER, glyphs="cp437", color=True)
        for mark in ("┌", "┐", "└", "┘"):
            self.assertIn(mark, text)
        self.assertNotIn("╭", text)

    def test_the_plain_screen_has_no_color_and_an_ascii_frame(self):
        _, text = self.render(ENTER, color=False, placeholder="Ask the agent")
        self.assertIn("+-", text)
        self.assertIn("|", text)
        self.assertNotIn("╭", text)
        self.assertNotIn("\x1b[0;36m", text)
        self.assertNotIn("\x1b[0;90m", text)
        # The placeholder still shows, as text.
        self.assertIn("Ask the agent", text)

    def test_the_hint_names_shift_enter_in_windows_terminal(self):
        with mock.patch.dict(os.environ, {"WT_SESSION": "invented-id"}):
            _, text = self.render(ENTER, color=True)
        self.assertIn("Shift+Enter new line", text)
        self.assertNotIn("Ctrl+J new line", text)

    def test_the_sent_message_shows_as_you_and_the_text(self):
        got, text = self.render("line one" + CTRL_J + "line two" + ENTER,
                                color=True)
        self.assertEqual("line one\nline two", got)
        self.assertIn("\x1b[0;36myou\x1b[0m  line one\r\n     line two", text)
        # The box went away before the message showed (an erase down).
        self.assertGreater(text.rindex("you"), text.rindex("\x1b[J"))

    def test_an_empty_message_shows_no_echo(self):
        # The other direction.
        _, text = self.render(ENTER, color=True)
        self.assertNotIn("you\x1b[0m  ", text)
        _, text = self.render("  " + CTRL_J + ENTER, color=True)
        self.assertNotIn("you\x1b[0m  ", text)

    def test_a_failed_echo_still_gives_the_message(self):
        with mock.patch("prompt_toolkit.print_formatted_text",
                        side_effect=RuntimeError("invented")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            got, _ = self.render("kept" + ENTER, color=True)
        self.assertEqual("kept", got)
        self.assertEqual("you  kept\n", out.getvalue())
        self.assertFalse(ui._MULTILINE_OFF)


@unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
class TheLayoutTests(_Reset):
    """The height of the box, the start of each line and the placeholder,
    read from the layout of the application."""

    def check(self, test) -> None:
        """Run ``test(app)`` inside an event loop, with the box as the
        current application."""
        import asyncio  # noqa: PLC0415

        from prompt_toolkit.application.current import set_app  # noqa: PLC0415

        async def run() -> None:
            with _pipe_session():
                app = ui._message_box(True, "Ask the agent")
                with set_app(app):
                    test(app)

        asyncio.run(run())

    def test_the_box_is_one_line_high_and_grows_with_the_text(self):
        def test(app):
            buffer = app.layout.current_buffer

            def height() -> int:
                return app.layout.container.preferred_height(60, 100).preferred

            empty = height()
            buffer.text = "a\nb\nc"
            self.assertEqual(empty + 2, height())
            # A long line wraps inside the box: 120 characters at a width
            # of 60 take three lines.
            buffer.text = "x" * 120
            self.assertEqual(empty + 2, height())
            buffer.text = "short"
            self.assertEqual(empty, height())

        self.check(test)

    def test_the_first_line_starts_with_the_prompt_and_the_others_under_it(self):
        def test(app):
            window = app.layout.current_window
            self.assertEqual([("class:prompt", "> ")],
                             window.get_line_prefix(0, 0))
            self.assertEqual([("", "  ")], window.get_line_prefix(1, 0))
            # A wrapped part of the first line starts under the text too.
            self.assertEqual([("", "  ")], window.get_line_prefix(0, 1))

        self.check(test)

    def test_the_placeholder_shows_only_in_the_empty_box(self):
        def test(app):
            control = app.layout.current_control

            def first_line() -> str:
                content = control.create_content(60, 3)
                return "".join(part[1] for part in content.get_line(0))

            self.assertIn("Ask the agent", first_line())
            control.buffer.text = "x"
            self.assertNotIn("Ask the agent", first_line())

        self.check(test)


class TheHintTests(unittest.TestCase):
    """CHANGED (2026-10-22, chat box): the hint is the grey line under the
    box (ui.message_hint). It was one dim line under the banner
    (ui.multiline_hint, gone), with the text "Enter sends. Alt+Enter or
    Ctrl+J starts a new line."."""

    def test_windows_terminal_gets_shift_enter(self):
        self.assertEqual(HINT_WT, ui.message_hint({"WT_SESSION": "an-id"}))

    def test_every_other_terminal_gets_ctrl_j(self):
        self.assertEqual(HINT_OTHER, ui.message_hint({}))
        self.assertEqual(HINT_OTHER, ui.message_hint({"WT_SESSION": ""}))

    def test_the_hint_follows_the_environment(self):
        with mock.patch.dict(os.environ, {"WT_SESSION": "an-id"}):
            self.assertEqual(HINT_WT, ui.message_hint())
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(HINT_OTHER, ui.message_hint())


class TheFrameTests(unittest.TestCase):

    def test_the_glyph_sets_of_theme_give_the_corners(self):
        self.assertEqual(("╭", "╮", "╰", "╯", "─", "│"),
                         ui.box_lines(glyph_set="unicode"))
        self.assertEqual(("┌", "┐", "└", "┘", "─", "│"),
                         ui.box_lines(glyph_set="cp437"))

    def test_a_plain_screen_or_an_unknown_set_gives_ascii(self):
        self.assertEqual(ui.ASCII_FRAME, ui.box_lines(plain=True))
        self.assertEqual(ui.ASCII_FRAME, ui.box_lines(plain=True,
                                                      glyph_set="unicode"))
        self.assertEqual(ui.ASCII_FRAME, ui.box_lines(glyph_set="plain"))
        self.assertEqual(ui.ASCII_FRAME, ui.box_lines(glyph_set="invented"))

    def test_the_glyph_set_of_the_screen_decides_by_default(self):
        with mock.patch.object(theme, "glyph_set", return_value="cp437"):
            self.assertEqual("┌", ui.box_lines()[0])
        with mock.patch.object(theme, "glyph_set", return_value="unicode"):
            self.assertEqual("╭", ui.box_lines()[0])


def _key_event(virtual_key: int, state: int, char: str, down: bool = True):
    """A key event of the Windows console, as prompt_toolkit reads it. The
    structures of prompt_toolkit.win32_types load on every system."""
    from prompt_toolkit.win32_types import INPUT_RECORD  # noqa: PLC0415

    record = INPUT_RECORD()
    record.EventType = 1
    event = record.Event.KeyEvent
    event.KeyDown = 1 if down else 0
    event.RepeatCount = 1
    event.VirtualKeyCode = virtual_key
    event.ControlKeyState = state
    event.uChar.UnicodeChar = char
    return record


SHIFT, LEFT_CTRL, RIGHT_CTRL, LEFT_ALT, CAPS = 0x10, 0x08, 0x04, 0x02, 0x80


class TheWindowsKeyTests(unittest.TestCase):
    """The mapping of Shift+Enter and Ctrl+Backspace on Windows: a pure
    function, tested on every system, and the hook on the two key readers
    of prompt_toolkit (fakes here, the real classes on Windows)."""

    def test_shift_enter_is_the_new_line_key(self):
        for state in (SHIFT, SHIFT | CAPS, SHIFT | LEFT_ALT):
            with self.subTest(state=hex(state)):
                self.assertEqual(ui.NEW_LINE_KEY,
                                 ui.windows_key(ui.VK_RETURN, state))

    def test_enter_with_no_shift_or_with_ctrl_keeps_its_reading(self):
        # The other direction: Enter sends, and Ctrl+Enter and
        # Ctrl+Shift+Enter keep the Escape and Ctrl+J of prompt_toolkit.
        for state in (0, CAPS, LEFT_CTRL, RIGHT_CTRL, SHIFT | LEFT_CTRL,
                      SHIFT | RIGHT_CTRL):
            with self.subTest(state=hex(state)):
                self.assertIsNone(ui.windows_key(ui.VK_RETURN, state))

    def test_ctrl_backspace_is_the_previous_word_key(self):
        for state in (LEFT_CTRL, RIGHT_CTRL, LEFT_CTRL | SHIFT):
            with self.subTest(state=hex(state)):
                self.assertEqual(ui.WORD_BACK_KEY,
                                 ui.windows_key(ui.VK_BACK, state))
        for state in (0, SHIFT, LEFT_ALT):
            with self.subTest(state=hex(state)):
                self.assertIsNone(ui.windows_key(ui.VK_BACK, state))

    def test_other_keys_and_bad_values_keep_their_reading(self):
        self.assertIsNone(ui.windows_key(0x41, SHIFT))  # Shift+A
        self.assertIsNone(ui.windows_key(0x25, SHIFT))  # Shift+Left
        self.assertIsNone(ui.windows_key(None, SHIFT))
        self.assertIsNone(ui.windows_key("x", SHIFT))
        self.assertIsNone(ui.windows_key(ui.VK_RETURN, None))

    @unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
    def test_the_classic_reader_reads_shift_enter_as_ctrl_j(self):
        from prompt_toolkit.key_binding.key_processor import KeyPress  # noqa: PLC0415
        from prompt_toolkit.keys import Keys  # noqa: PLC0415

        class Reader:
            def _event_to_key_presses(self, ev):
                char = ev.uChar.UnicodeChar
                return [KeyPress(Keys.ControlM if char == "\r" else char,
                                 char)]

        reader = Reader()
        self.assertTrue(ui.hook_windows_keys(
            types.SimpleNamespace(console_input_reader=reader)))

        def keys(record):
            return [(press.key, press.data) for press in
                    reader._event_to_key_presses(record.Event.KeyEvent)]

        self.assertEqual([(Keys.ControlJ, "\n")],
                         keys(_key_event(ui.VK_RETURN, SHIFT, "\r")))
        self.assertEqual([(Keys.Escape, "\x1b"), (Keys.ControlH, "\x7f")],
                         keys(_key_event(ui.VK_BACK, LEFT_CTRL, "\x7f")))
        # The other direction: Enter and the letters keep their reading.
        self.assertEqual([(Keys.ControlM, "\r")],
                         keys(_key_event(ui.VK_RETURN, 0, "\r")))
        self.assertEqual([("A", "A")], keys(_key_event(0x41, SHIFT, "A")))

    @unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
    def test_the_vt_reader_reads_shift_enter_as_ctrl_j(self):
        from prompt_toolkit.input.vt100_parser import Vt100Parser  # noqa: PLC0415
        from prompt_toolkit.keys import Keys  # noqa: PLC0415

        class Reader:
            """The _get_keys of Vt100ConsoleInputReader (3.0.52)."""

            _vt100_parser = None

            def _get_keys(self, read, input_records):
                for i in range(read.value):
                    ir = input_records[i]
                    if ir.EventType == 1:
                        ev = ir.Event.KeyEvent
                        if ev.KeyDown and ev.uChar.UnicodeChar != "\x00":
                            yield ev.uChar.UnicodeChar

        reader = Reader()
        self.assertTrue(ui.hook_windows_keys(
            types.SimpleNamespace(console_input_reader=reader)))
        records = [_key_event(0x41, SHIFT, "a"),
                   _key_event(ui.VK_RETURN, SHIFT, "\r"),
                   _key_event(ui.VK_RETURN, SHIFT, "\r", down=False),
                   _key_event(ui.VK_BACK, LEFT_CTRL, "\x08"),
                   _key_event(0x42, 0, "b"),
                   _key_event(ui.VK_RETURN, 0, "\r")]
        text = list(reader._get_keys(types.SimpleNamespace(value=6), records))
        self.assertEqual(["a", "\n", "\x1b\x7f", "b", "\r"], text)
        # The VT parser then gives Ctrl+J, Escape and Backspace, and Enter.
        parsed: list = []
        parser = Vt100Parser(parsed.append)
        for part in text:
            parser.feed(part)
        parser.flush()
        self.assertEqual(["a", Keys.ControlJ, Keys.Escape, Keys.ControlH, "b",
                          Keys.ControlM], [press.key for press in parsed])

    @unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
    def test_the_hook_goes_on_once(self):
        calls: list = []

        class Reader:
            def _event_to_key_presses(self, ev):
                calls.append(ev)
                return []

        source = types.SimpleNamespace(console_input_reader=Reader())
        self.assertTrue(ui.hook_windows_keys(source))
        self.assertFalse(ui.hook_windows_keys(source))
        source.console_input_reader._event_to_key_presses(
            _key_event(0x41, 0, "a").Event.KeyEvent)
        self.assertEqual(1, len(calls))

    def test_an_unknown_reader_stays_as_it_is(self):
        # No reader, a reader with other methods, and a method with other
        # parameters: no hook, and nothing changes.
        self.assertFalse(ui.hook_windows_keys(object()))

        def read():
            return []

        other = types.SimpleNamespace(read=read)
        self.assertFalse(ui.hook_windows_keys(
            types.SimpleNamespace(console_input_reader=other)))
        self.assertIs(read, other.read)

        class TwoArguments:
            def _event_to_key_presses(self, ev, extra):
                return []

        reader = TwoArguments()
        self.assertFalse(ui.hook_windows_keys(
            types.SimpleNamespace(console_input_reader=reader)))
        self.assertNotIn("_event_to_key_presses", vars(reader))

    @unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
    def test_the_box_hooks_the_reader_only_on_windows(self):
        seen: list = []
        with mock.patch.object(ui, "hook_windows_keys",
                               side_effect=seen.append), \
                _pipe_session():
            with mock.patch.object(ui, "_WINDOWS", False):
                ui._message_box(True, "")
            self.assertEqual([], seen)
            with mock.patch.object(ui, "_WINDOWS", True):
                app = ui._message_box(True, "")
            self.assertEqual([app.input], seen)

    @unittest.skipUnless(os.name == "nt" and HAS_TOOLKIT,
                         "the real key readers load only on Windows")
    def test_the_real_readers_of_prompt_toolkit_take_the_hook(self):
        from prompt_toolkit.input import win32  # noqa: PLC0415
        from prompt_toolkit.keys import Keys  # noqa: PLC0415

        classic = win32.ConsoleInputReader.__new__(win32.ConsoleInputReader)
        self.assertTrue(ui.hook_windows_keys(
            types.SimpleNamespace(console_input_reader=classic)))
        presses = classic._event_to_key_presses(
            _key_event(ui.VK_RETURN, SHIFT, "\r").Event.KeyEvent)
        self.assertEqual([Keys.ControlJ], [press.key for press in presses])
        presses = classic._event_to_key_presses(
            _key_event(ui.VK_RETURN, 0, "\r").Event.KeyEvent)
        self.assertEqual([Keys.ControlM], [press.key for press in presses])
        vt_class = getattr(win32, "Vt100ConsoleInputReader", None)
        if vt_class is not None:
            from ctypes.wintypes import DWORD  # noqa: PLC0415

            from prompt_toolkit.win32_types import INPUT_RECORD  # noqa: PLC0415

            vt = vt_class.__new__(vt_class)
            vt._vt100_parser = None
            self.assertTrue(ui.hook_windows_keys(
                types.SimpleNamespace(console_input_reader=vt)))
            records = (INPUT_RECORD * 2)(
                _key_event(ui.VK_RETURN, SHIFT, "\r"),
                _key_event(ui.VK_RETURN, 0, "\r"))
            self.assertEqual(["\n", "\r"], list(vt._get_keys(DWORD(2),
                                                             records)))


class TheLookTests(unittest.TestCase):
    """CHANGED (2026-10-22, chat box): the tests of continuation_indent are
    gone with the function. The box starts each later line under the text
    (TheLayoutTests)."""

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
            self.assertEqual("typed", ui.ask_message("you> ",
                                                     placeholder="Ask"))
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
        # CHANGED (2026-10-22, chat box): the patched function is
        # _message_box, the new name of _message_session. The assertions
        # did not change.
        out = io.StringIO()
        with mock.patch.object(ui, "_tty", return_value=True), \
                mock.patch.object(ui, "_message_box",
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
    def test_an_error_while_the_box_runs_falls_back_too(self):
        out = io.StringIO()
        app = mock.Mock()
        app.run.side_effect = OSError("invented")
        with mock.patch.object(ui, "_tty", return_value=True), \
                mock.patch.object(ui, "_message_box", return_value=app), \
                mock.patch.object(ui, "ask", return_value="one line") as ask, \
                contextlib.redirect_stdout(out):
            self.assertEqual("one line", ui.ask_message("you> "))
        ask.assert_called_once_with("you> ")
        self.assertEqual([ui.MULTILINE_FAILED.format(error="OSError")],
                         out.getvalue().splitlines())

    @unittest.skipUnless(HAS_TOOLKIT, "prompt_toolkit is not installed")
    def test_the_end_keys_are_not_errors_of_prompt_toolkit(self):
        # The other direction: an interrupt and the end of input go up, and
        # the chat box stays on.
        # CHANGED (2026-10-22, chat box): the mock is the application of
        # _message_box and its run, in place of the session of
        # _message_session and its prompt.
        for error in (KeyboardInterrupt, EOFError):
            app = mock.Mock()
            app.run.side_effect = error
            with self.subTest(error=error.__name__), \
                    mock.patch.object(ui, "_tty", return_value=True), \
                    mock.patch.object(ui, "_message_box",
                                      return_value=app), \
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
    for name in ("GLD_PLAIN", "GLD_THEME", "GLD_GLYPHS", "WT_SESSION"):
        env.pop(name, None)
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

    def test_a_real_terminal_shows_the_box_and_reads_two_lines(self):
        # CHANGED (2026-10-22, chat box): the box shows its frame, "> " in
        # cyan and the placeholder, and the message shows as "you  <text>"
        # after Enter. The test checked the cyan "you> " prompt and a
        # continuation line under the text.
        out = _pty_run(self.CHILD % (str(READINESS),
                                     'ask_message("you> ", '
                                     'placeholder="Ask about it")'),
                       "Ask about it", [b"line one", b"\n", b"line two",
                                        b"\r"])
        self.assertIn("GOT:'line one\\nline two'", out)
        self.assertIn("╭", out)
        self.assertIn("\x1b[0;36m> ", out)
        self.assertIn("Ctrl+J new line", out)
        # The terminal can add a "\r" to each line end, so the two lines of
        # the message are checked one by one.
        self.assertIn("you\x1b[0m  line one\r", out)
        self.assertIn("\n     line two", out)

    def test_alt_enter_still_gives_a_new_line_on_a_real_terminal(self):
        out = _pty_run(self.CHILD % (str(READINESS), 'ask_message("you> ")'),
                       ui.BOX_PLACEHOLDER, [b"line one", b"\x1b\r",
                                            b"line two", b"\r"])
        self.assertIn("GOT:'line one\\nline two'", out)

    def test_esc_esc_then_up_gives_back_the_draft_on_a_real_terminal(self):
        out = _pty_run(self.CHILD % (str(READINESS), 'ask_message("you> ")'),
                       ui.BOX_PLACEHOLDER, [b"a draft", b"\x1b\x1b",
                                            b"\x1b[A", b"\r"])
        self.assertIn("GOT:'a draft'", out)

    def test_ctrl_c_on_a_real_terminal_clears_and_does_not_stop(self):
        out = _pty_run(self.CHILD % (str(READINESS), 'ask_message("you> ")'),
                       ui.BOX_PLACEHOLDER, [b"\x03", b"half", b"\x03",
                                            b"kept", b"\r"])
        self.assertIn("GOT:'kept'", out)
        self.assertNotIn("KeyboardInterrupt", out)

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
