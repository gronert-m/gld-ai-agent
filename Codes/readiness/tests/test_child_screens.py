"""The screens of the steps (the mock, version 3): Screen, Live, Ctrl-C.

In the quiet form (GLD_PILOT=1) a step prints no consent block and no
developer echo: only its live lines and one result line. By hand a
step shows the consent screen of the mock and asks its own yes. The
plain form prints the same words with no color, no glyph and no
in-place update.

CHANGED (2026-09-25, harmonization-2): child_screen.py moved to
Codes/readiness. The tests of the removed pipeline (the reasons, the
source search, the variable agent, the Stata check and the survey
context) left this file with the code. The encoder screens moved to
Codes/questionnaire_index/tests/test_encoder_screens.py, and the
benchmark screens to Codes/benchmarks/tests/test_benchmark_screens.py.

Every survey, file name, token count, time and reason in these tests
is invented. No test makes a model call or a network call.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import child_screen  # noqa: E402

# The environment of a child that a person runs by hand, and of one
# that the pilot starts. GLD_PLAIN and GLD_THEME are cleared, so a fake
# terminal gets the styled form.
HAND = {"GLD_PILOT": "", "GLD_PLAIN": "", "GLD_THEME": "", "GLD_TRY": "",
        "GLD_GLYPHS": ""}
PILOT = {**HAND, "GLD_PILOT": "1"}


class Tty(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:
        return True


def env(values: dict[str, str]):
    return mock.patch.dict(os.environ, values)


def captured(fn, *args, stream=None, **kwargs):
    """Run ``fn`` with stdout captured. Returns (result, text)."""
    out = stream if stream is not None else io.StringIO()
    with contextlib.redirect_stdout(out):
        result = fn(*args, **kwargs)
    return result, out.getvalue()


def lines_of(text: str) -> list[str]:
    return [line for line in text.split("\n") if line.strip()]


# ---------------------------------------------------------------------------
# the shared pieces
# ---------------------------------------------------------------------------


class TestTheScreen(unittest.TestCase):
    def test_a_plain_mark_uses_the_word_and_parentheses(self):
        said: list[str] = []
        screen = child_screen.Screen(say=said.append)
        screen.mark("done", "survey sources: 8 of 23 in the data",
                    detail=["3:02", "9 model calls"])
        self.assertEqual(["ok    survey sources: 8 of 23 in the data "
                          "(3:02, 9 model calls)"], said)

    def test_a_styled_mark_paints_the_glyph_and_dims_the_detail(self):
        out = Tty()
        with env(HAND):
            screen = child_screen.Screen(out)
            screen.mark("done", "weight", detail=["0:41"])
        text = out.getvalue()
        self.assertIn("\x1b[32m✓\x1b[0m weight", text)
        self.assertIn("\x1b[2m· 0:41\x1b[0m", text)

    def test_inside_the_pilot_a_plain_line_starts_with_the_clock(self):
        out = io.StringIO()
        with env(PILOT):
            screen = child_screen.Screen(out, clock=lambda: "14:02:11")
            screen.mark("done", "call 1 of 5")
        self.assertEqual("14:02:11 ok    call 1 of 5\n", out.getvalue())

    def test_by_hand_a_plain_line_has_no_clock(self):
        out = io.StringIO()
        with env(HAND):
            screen = child_screen.Screen(out, clock=lambda: "14:02:11")
            screen.mark("done", "call 1 of 5")
        self.assertEqual("ok    call 1 of 5\n", out.getvalue())

    def test_a_missing_number_is_left_out_of_the_cost(self):
        self.assertEqual(["0:38"], child_screen.cost_parts(38))
        self.assertEqual(["0:38", "4 model calls"],
                         child_screen.cost_parts(38, 4, None))
        # 0 tokens mean that the transport said nothing.
        self.assertEqual(["0:38", "1 model call"],
                         child_screen.cost_parts(38, 1, 0))
        self.assertEqual(["0:38", "4 model calls", "12,345 tokens"],
                         child_screen.cost_parts(38, 4, 12345))

    def test_the_box_is_yellow_and_the_plain_box_is_a_rule(self):
        out = Tty()
        with env(HAND):
            child_screen.Screen(out).box("encode the questionnaire",
                                         ["one", "two"])
        self.assertIn("\x1b[33m╭─ billable step: encode the questionnaire",
                      out.getvalue())
        said: list[str] = []
        child_screen.Screen(say=said.append).box("encode the questionnaire",
                                                 ["one"])
        self.assertIn("-- billable step: encode the questionnaire ", said[1])
        self.assertNotIn("\x1b", "".join(said))

    def test_enter_and_the_end_of_input_are_never_a_yes(self):
        screen = child_screen.Screen(say=lambda _line: None)
        self.assertEqual("", screen.ask("Type yes to run it (Enter "
                                        "skips): ", lambda _p: ""))

        def closed(_prompt):
            raise EOFError

        self.assertIsNone(screen.ask("Type yes: ", closed))
        self.assertFalse(child_screen.is_yes(""))
        self.assertFalse(child_screen.is_yes(None))
        self.assertTrue(child_screen.is_yes("yes"))


class TestTheLiveLines(unittest.TestCase):
    """CHANGED (2026-09-25, harmonization-2): the task line no longer
    reads live.action and live.calls, because Live.record, follow and
    the setup words served only the removed agent sessions. Their four
    tests left this file."""

    def live(self, out, **kwargs):
        with env(HAND):
            screen = child_screen.Screen(out)
            return child_screen.Live(
                screen, lambda live: ["wage", child_screen.WAITING,
                                      "call 1"], **kwargs)

    def test_the_plain_form_draws_nothing(self):
        out = io.StringIO()
        live = self.live(out).start()
        live.redraw()
        live.finish()
        self.assertEqual("", out.getvalue())

    def test_a_terminal_gets_one_line_rewritten_in_place(self):
        out = Tty()
        live = self.live(out).start()
        live.redraw()
        live.finish()
        text = out.getvalue()
        self.assertIn("\r\x1b[J", text)
        self.assertIn("waiting for the model", text)
        self.assertIn("call 1", text)
        # The live line never ends a line: finish removes it.
        self.assertNotIn("\n", text)
        self.assertTrue(text.endswith("\r\x1b[J"))

    def test_the_clock_starts_at_the_given_start_of_the_child(self):
        import time  # noqa: PLC0415

        live = self.live(io.StringIO(), started=time.monotonic() - 30)
        live.start()
        live.finish()
        # The start of the child, and not the start of the live line,
        # is the start of the clock.
        self.assertGreaterEqual(live.elapsed(), 30)

    def test_with_no_start_the_clock_starts_at_start(self):
        import time  # noqa: PLC0415

        live = self.live(io.StringIO())
        live.started = time.monotonic() - 30
        live.start()
        self.assertLess(live.elapsed(), 30)
        live.finish()

    def test_a_line_above_the_live_line_keeps_the_live_line(self):
        out = Tty()
        live = self.live(out).start()
        live.screen.mark("flag", "The run refused answer 1: it holds no "
                                 "entry. The model tries again.")
        live.finish()
        text = out.getvalue()
        refused = text.index("The run refused answer 1")
        self.assertIn("\n", text[refused:])
        # The live line is drawn again after the permanent line.
        self.assertIn("▶", text[refused:])


class TestCtrlC(unittest.TestCase):
    def test_ctrl_c_exits_130_and_prints_nothing(self):
        def main():
            raise KeyboardInterrupt

        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                self.assertRaises(SystemExit) as caught:
            child_screen.guarded(main)
        self.assertEqual(130, caught.exception.code)
        self.assertEqual("", out.getvalue())

    def test_a_normal_main_passes_its_answer(self):
        self.assertEqual(7, child_screen.guarded(lambda: 7))


# ---------------------------------------------------------------------------
# the window width
# ---------------------------------------------------------------------------


def _visible(text: str) -> list[str]:
    import progress  # noqa: PLC0415

    return [progress._ANSI.sub("", line) for line in text.split("\n")
            if line.strip()]


class TestTheWindowWidth(unittest.TestCase):
    """A styled line that is wider than the window width minus 1 puts
    the time, the model calls and the tokens on a second dim line.

    CHANGED (2026-09-25, harmonization-2): the tests drove the rule
    through the result lines of the removed section and variable
    agents. They now call Screen.mark, which holds the rule. The texts
    and the numbers are invented.
    """

    TEXT = ("labor sources: 35 of 105 in the data · 70 not in the data · "
            "2 unsure")
    DETAIL = ["9:48", "31 model calls", "98,765 tokens"]

    def styled(self, write, width=100):
        out = Tty()
        with env(PILOT):
            write(child_screen.Screen(out, width=width))
        return out.getvalue()

    def test_a_wide_line_puts_the_numbers_on_a_dim_second_line(self):
        text = self.styled(lambda screen: screen.mark(
            "done", self.TEXT, detail=self.DETAIL))
        self.assertEqual(["  ✓ " + self.TEXT,
                          "    9:48 · 31 model calls · 98,765 tokens"],
                         _visible(text))
        self.assertIn("\x1b[2m", text.split("\n")[1])

    def test_a_line_that_fits_stays_one_line(self):
        text = self.styled(lambda screen: screen.mark(
            "done", "labor sources: 1 of 2 in the data",
            detail=["3:02", "9 model calls"]))
        self.assertEqual(["  ✓ labor sources: 1 of 2 in the data · 3:02 · "
                          "9 model calls"], _visible(text))
        text = self.styled(lambda screen: screen.mark(
            "done", self.TEXT, detail=self.DETAIL), width=140)
        self.assertEqual(1, len(_visible(text)))

    def test_the_plain_form_keeps_one_line(self):
        said: list[str] = []
        child_screen.Screen(say=said.append, width=100).mark(
            "done", self.TEXT, detail=self.DETAIL)
        self.assertEqual(["ok    " + self.TEXT + " (9:48, 31 model calls, "
                          "98,765 tokens)"], said)

    def test_the_width_comes_from_columns_then_the_mock(self):
        with env({"COLUMNS": "80"}):
            self.assertEqual(80, child_screen.Screen(Tty()).columns())
        with env({"COLUMNS": ""}):
            self.assertEqual(100, child_screen.Screen(Tty()).columns())
            self.assertEqual(60, child_screen.Screen(Tty(),
                                                     width=60).columns())




if __name__ == "__main__":
    unittest.main()
