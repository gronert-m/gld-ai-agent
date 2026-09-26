"""Tests for the terminal theme of the step screens.

The theme gives the colors, the glyph sets, the rules and the yellow
billable box. The off paths (a pipe, GLD_PLAIN, GLD_THEME=plain, a
console that refuses VT processing) give the plain form. No model call
and no network call happens anywhere in here.

CHANGED (2026-09-25, harmonization-2): theme.py moved to
Codes/readiness, and the tests of the card transformer (themed), the
review loop wiring, the bar and the stop rule left this file. The
harmonization-2 branch removed that code with the pipeline. The tests
of the Windows VT path, the billable box and the glyph sets stay as
they were.

Milestone 1 of harmonization-2 (2026-09-26) brought back the run box
for the plan page of harmonization, and the run box gets its own tests.
No existing assertion changed.
"""
from __future__ import annotations

import io
import os
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import theme  # noqa: E402

CYAN = "\x1b[36m"
RED = "\x1b[31m"
YELLOW = "\x1b[33m"
GREEN = "\x1b[32m"

_ANSI = re.compile(r"\x1b\[[0-9;]*m")


class _Terminal(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:  # noqa: D102
        return True


def no_plain_env():
    """A context with GLD_PLAIN cleared."""
    patch = mock.patch.dict(os.environ)
    patch.start()
    os.environ.pop("GLD_PLAIN", None)
    return patch


# ---------------------------------------------------------------------------
# the Windows VT path (unit-faked; this machine is not Windows)
# ---------------------------------------------------------------------------


class _Kernel:
    def __init__(self, raising: bool = False) -> None:
        self.set_calls = 0
        self.raising = raising

    def GetStdHandle(self, which):  # noqa: N802
        if self.raising:
            raise OSError("no console")
        return 7

    def GetConsoleMode(self, handle, mode):  # noqa: N802
        mode.value = 3
        return 1

    def SetConsoleMode(self, handle, mode):  # noqa: N802
        self.set_calls += 1
        return 1


class _Uint:
    def __init__(self) -> None:
        self.value = 0


class _FakeCtypes:
    def __init__(self, kernel: _Kernel) -> None:
        self.windll = SimpleNamespace(kernel32=kernel)

    def c_uint32(self):  # noqa: N802
        return _Uint()

    def byref(self, thing):
        return thing


class TestWindowsVT(unittest.TestCase):
    """The Windows path. The test fakes the platform and ctypes around
    ``enable_vt`` alone, because a global os.name patch would break
    pathlib."""

    def fake_windows(self, kernel: _Kernel):
        return (mock.patch.object(os, "name", "nt"),
                mock.patch.dict(sys.modules, {"ctypes": _FakeCtypes(kernel)}))

    def test_enable_vt_sets_the_console_mode_on_fake_windows(self):
        kernel = _Kernel()
        name, modules = self.fake_windows(kernel)
        with name, modules:
            self.assertTrue(theme.enable_vt())
        self.assertEqual(kernel.set_calls, 1)

    def test_a_raising_ctypes_answers_false(self):
        kernel = _Kernel(raising=True)
        name, modules = self.fake_windows(kernel)
        with name, modules:
            self.assertFalse(theme.enable_vt())
        self.assertEqual(kernel.set_calls, 0)


# ---------------------------------------------------------------------------
# the run screens: the billable box and the glyph sets
# ---------------------------------------------------------------------------


class TestTheBillableBox(unittest.TestCase):
    """The owner's ruling of 2026-09-25: the border of a billable box
    is yellow. The plain form prints the same words with no box."""

    LINES = ["19 variables have no label. The model proposes a label "
             "for each.", "It makes at most 300 model calls."]

    def test_the_border_is_yellow_and_the_words_are_not(self):
        box = theme.billable_box("propose the missing labels", self.LINES,
                                 glyph_set_name="unicode")
        rows = box.split("\n")
        self.assertEqual(len(rows), 4)
        self.assertTrue(rows[0].startswith(YELLOW + "╭─ billable step: "
                                                    "propose the missing "
                                                    "labels ─"))
        self.assertTrue(rows[-1].startswith(YELLOW + "╰"))
        self.assertIn(YELLOW + "│" + theme._RESET + " 19 variables", rows[1])
        self.assertNotIn(CYAN, box)
        for row in rows:
            self.assertEqual(len(_ANSI.sub("", row)), theme.WIDTH, row)

    def test_the_older_console_gets_square_corners(self):
        box = _ANSI.sub("", theme.billable_box("x", ["y"],
                                               glyph_set_name="cp437"))
        self.assertTrue(box.startswith("┌─ billable step: x "))
        self.assertTrue(box.split("\n")[-1].startswith("└"))

    def test_the_plain_form_is_exact(self):
        box = theme.billable_box("propose the missing labels", self.LINES,
                                 glyph_set_name="plain")
        self.assertEqual(box.split("\n"), [
            theme.plain_rule("billable step: propose the missing labels"),
            "  " + self.LINES[0], "  " + self.LINES[1]])
        self.assertNotIn("\x1b", box)

    def test_a_long_line_wraps_inside_the_box(self):
        box = theme.billable_box("x", ["word " * 30],
                                 glyph_set_name="unicode")
        for row in box.split("\n"):
            self.assertEqual(len(_ANSI.sub("", row)), theme.WIDTH)


class TestTheRunBox(unittest.TestCase):
    """The run box of the plan page (c104cea): three cyan lines, 68
    columns, and one plain line with " - " for " · "."""

    def test_the_box_is_cyan_and_68_columns_wide(self):
        rows = theme.box("GLD HARMONIZATION · GEO_2024_LFS · plan") \
            .split("\n")
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertTrue(row.startswith(CYAN) and row.endswith(
                theme._RESET), row)
            self.assertEqual(len(_ANSI.sub("", row)), theme.WIDTH)
        self.assertEqual(_ANSI.sub("", rows[1]),
                         "║  GLD HARMONIZATION · GEO_2024_LFS · plan"
                         + " " * 25 + "║")
        self.assertTrue(_ANSI.sub("", rows[0]).startswith("╔═"))
        self.assertTrue(_ANSI.sub("", rows[2]).startswith("╚═"))

    def test_a_long_title_widens_the_box(self):
        title = "GLD HARMONIZATION · " + "X" * 70 + " · plan"
        rows = [_ANSI.sub("", row) for row in theme.box(title).split("\n")]
        self.assertEqual({len(row) for row in rows}, {len(title) + 6})

    def test_the_plain_form_is_one_line(self):
        self.assertEqual(theme.plain_box("GLD HARMONIZATION · GEO_2024_LFS "
                                         "· plan"),
                         "GLD HARMONIZATION - GEO_2024_LFS - plan")


class TestTheGlyphSets(unittest.TestCase):
    def setUp(self):
        self._env = no_plain_env()
        for key in ("GLD_GLYPHS", "GLD_THEME", "WT_SESSION"):
            os.environ.pop(key, None)

    def tearDown(self):
        self._env.stop()

    def test_a_pipe_gets_the_plain_words(self):
        self.assertEqual(theme.glyph_set(io.StringIO()), "plain")
        self.assertEqual(theme.glyphs("plain")["done"], "ok")
        self.assertEqual(theme.glyphs("plain")["fail"], "FAIL")
        self.assertEqual(theme.glyphs("plain")["flag"], "flag")

    def test_a_terminal_gets_unicode_here(self):
        self.assertEqual(theme.glyph_set(_Terminal()), "unicode")

    def test_the_older_windows_console_gets_code_page_437(self):
        with mock.patch.object(theme.os, "name", "nt"):
            self.assertEqual(theme.glyph_set(_Terminal()), "cp437")
            os.environ["WT_SESSION"] = "invented"
            self.assertEqual(theme.glyph_set(_Terminal()), "unicode")

    def test_the_pilot_decision_wins_on_a_terminal(self):
        os.environ["GLD_GLYPHS"] = "cp437"
        self.assertEqual(theme.glyph_set(_Terminal()), "cp437")
        os.environ["GLD_GLYPHS"] = "unknown"
        self.assertEqual(theme.glyph_set(_Terminal()), "unicode")

    def test_gld_theme_plain_keeps_a_terminal_plain(self):
        os.environ["GLD_THEME"] = "plain"
        self.assertFalse(theme.stream_wants(_Terminal()))
        self.assertEqual(theme.glyph_set(_Terminal()), "plain")

    def test_every_set_has_the_same_names(self):
        names = set(theme.GLYPH_SETS["unicode"])
        for held in theme.GLYPH_SETS.values():
            self.assertEqual(set(held), names)

    def test_the_older_console_set_fits_code_page_437(self):
        # The mock names ► for the live region of the older console.
        # Python's cp437 codec maps byte 0x10 to a control character,
        # so ► does not encode. Python writes the Windows console in
        # UTF-16 (PEP 528), so the codec is not used there, and the
        # console font has the glyph. Every other glyph encodes.
        for name, glyph in theme.GLYPH_SETS["cp437"].items():
            if name == "live":
                self.assertEqual(glyph, "►")
                continue
            glyph.encode("cp437")

    def test_paint_uses_one_role_per_color(self):
        self.assertEqual(theme.paint("y", "billable"),
                         YELLOW + "billable" + theme._RESET)
        self.assertEqual(theme.paint("unknown", "x"), "x")
        self.assertEqual(theme.paint("g", ""), "")


if __name__ == "__main__":
    unittest.main()
