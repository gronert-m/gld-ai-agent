"""Tests for the print-time colorizer.

The renderer stays pure text and the goldens stay plain; ``colorize``
styles only at print time, only for a terminal. RED marks a
contradiction or a stoppage, YELLOW marks a judgment call, and GREEN
marks exactly one thing, the section-complete summary line.
"""
from __future__ import annotations

import io
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import card as card_mod  # noqa: E402
import card_fixtures as fx  # noqa: E402


class _Terminal(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:  # noqa: D102
        return True


def colored(text: str) -> str:
    """Colorize for a fake terminal, with GLD_PLAIN cleared."""
    held = os.environ.pop("GLD_PLAIN", None)
    try:
        return card_mod.colorize(text, _Terminal())
    finally:
        if held is not None:
            os.environ["GLD_PLAIN"] = held


RED = card_mod._ANSI_RED
YELLOW = card_mod._ANSI_YELLOW
GREEN = card_mod._ANSI_GREEN
RESET = card_mod._ANSI_RESET


class TestTheScheme(unittest.TestCase):
    def test_red_marks_contradiction_and_stoppage(self):
        for line in ("  NUMBERS    n 10   missing 2 (16.7%)   Stata differs",
                     "RED: the variable weight is not available in the data",
                     "  the review state is agent_failed"):
            self.assertEqual(colored(line), RED + line + RESET)

    def test_yellow_marks_judgment_calls(self):
        for line in ("  CHECKER    FLAG (universe): 3,120 persons",
                     "             7                        ?? unmapped  12",
                     "  3 entries doubtful"):
            self.assertEqual(colored(line), YELLOW + line + RESET)

    def test_yellow_marks_the_skipped_count_in_a_summary(self):
        line = "labor at card 19 of 31 (18 approved, 1 skipped)"
        self.assertEqual(
            colored(line),
            "labor at card 19 of 31 (18 approved, "
            + YELLOW + "1 skipped" + RESET + ")")

    def test_a_zero_skipped_count_stays_plain(self):
        line = "labor at card 19 of 31 (18 approved, 0 skipped)"
        self.assertEqual(colored(line), line)

    def test_green_marks_only_the_section_complete_line(self):
        line = "section labor complete: 30 approved, 1 skipped"
        self.assertEqual(colored(line), GREEN + line + RESET)

    def test_nothing_else_is_colored(self):
        for line in ("  CHECKER    ok",
                     "  NUMBERS    n 596,686   missing 214 (0.0%)",
                     "approved -> template  (labor 1 of 31; "
                     "survey 44 of 176)",
                     card_mod.KEY_ROW):
            self.assertEqual(colored(line), line)

    def test_each_color_lands_only_on_its_line(self):
        text = "\n".join(["  CHECKER    FLAG (universe): too young",
                          "  NUMBERS    Stata differs",
                          "  WHAT       Individual age",
                          "section labor complete: 3 approved, 0 skipped"])
        lines = colored(text).split("\n")
        self.assertTrue(lines[0].startswith(YELLOW))
        self.assertTrue(lines[1].startswith(RED))
        self.assertEqual(lines[2], "  WHAT       Individual age")
        self.assertTrue(lines[3].startswith(GREEN))


class TestPlainSafety(unittest.TestCase):
    def test_plain_without_a_tty(self):
        line = "  NUMBERS    Stata differs"
        self.assertEqual(card_mod.colorize(line, io.StringIO()), line)

    def test_plain_under_gld_plain(self):
        held = os.environ.get("GLD_PLAIN")
        os.environ["GLD_PLAIN"] = "1"
        try:
            line = "RED: the variable weight is not available"
            self.assertEqual(card_mod.colorize(line, _Terminal()), line)
        finally:
            if held is None:
                del os.environ["GLD_PLAIN"]
            else:
                os.environ["GLD_PLAIN"] = held

    def test_the_goldens_stay_plain(self):
        """The renderer never emits an escape code; colorize leaves a
        rendered card unchanged on a non-terminal stream."""
        drawn = card_mod.render_card(fx.wage_card(), {}, fx.WAGE_PLACE)
        self.assertNotIn("\x1b", drawn)
        self.assertEqual(card_mod.colorize(drawn, io.StringIO()), drawn)


if __name__ == "__main__":
    unittest.main()
