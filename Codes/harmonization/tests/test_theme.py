"""Tests for the styled theme layer of the review screens.

The theme is chrome at print time only. Strip the ANSI codes and the
added chrome (the box, the rules, the bar, the glyph, the second key
line), and the plain text comes back line for line. The off paths
(a pipe, GLD_PLAIN, --plain, a console that refuses VT processing)
give the plain form byte for byte. No model call and no network call
happens anywhere in here.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import card as card_mod  # noqa: E402
import card_fixtures as fx  # noqa: E402
import revisions  # noqa: E402
import simulate  # noqa: E402
import theme  # noqa: E402

# The plain module name "review" belongs to Codes/docreview when the
# whole suite shares one process, so the loop loads by its file path.
review = simulate._import_by_path("harmonization_review",
                                  HERE.parent / "review.py")

CYAN = "\x1b[36m"
RED = card_mod._ANSI_RED
YELLOW = card_mod._ANSI_YELLOW
GREEN = card_mod._ANSI_GREEN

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


def themed(text: str) -> str:
    patch = no_plain_env()
    try:
        return theme.themed(text, _Terminal())
    finally:
        patch.stop()


def strip_chrome(text: str) -> list[str]:
    """The themed text with the ANSI codes and every added chrome
    element removed: the box lines, the rule lines, the bar lines,
    the second key line, and the glyph."""
    lines = []
    for line in _ANSI.sub("", text).split("\n"):
        bare = line.strip()
        if bare and bare[0] in "╔║╚─":
            continue
        if re.match(r"^\[[█░]+\]", bare):
            continue
        if bare.startswith("[u]ndo last"):
            continue
        lines.append(line.replace("⚑ ", ""))
    return lines


def flagged_card(variable: str = "empstat") -> dict:
    parts = fx.age_parts()
    parts["variable"] = variable
    parts["section"] = "labor"
    checker = {"verdict": "flag", "flags": [
        {"kind": "universe", "text": f"{variable} has an open objection",
         "suggestion": "check the universe"}]}
    return card_mod.build_card(checker=checker, **parts)


def real_screens() -> list[str]:
    """Real rendered screens plus the loop's own lines."""
    return [
        card_mod.render_card(fx.age_card(), {}, fx.AGE_PLACE),
        card_mod.render_card(fx.marital_card(), {}, fx.MARITAL_PLACE),
        card_mod.render_card(fx.occup_card(), {}, fx.OCCUP_PLACE),
        card_mod.render_card(fx.wage_card(), {}, fx.WAGE_PLACE),
        card_mod.render_card(flagged_card(), {},
                             {"section": "labor", "n": 1, "of": 3,
                              "card": 3}),
        "reviewing section labor (3 cards)",
        "section checker: 1 flag (empstat)",
        "review order: flagged first, then transforms, then clean.",
        "demography 2 of 2 approved; labor at card 2 of 3 "
        "(1 approved, 1 skipped)",
        "section labor complete: 2 approved, 1 skipped",
        review.KEY_HINT,
    ]


class TestSmokeEquality(unittest.TestCase):
    def test_the_content_survives_the_theme_line_for_line(self):
        for screen in real_screens():
            self.assertEqual(strip_chrome(themed(screen)),
                             screen.split("\n"),
                             "the theme changed a content line")

    def test_a_long_logic_line_passes_through_whole(self):
        parts = fx.age_parts()
        tail = ("replace age = . if age_raw > 120 & the_household_roster"
                "_age_in_completed_years_reported_by_the_respondent > 120")
        self.assertGreater(len(tail), card_mod.WIDTH)
        parts["logic"]["stata_block"] += "\n" + tail
        drawn = card_mod.render_card(card_mod.build_card(**parts), {},
                                     fx.AGE_PLACE)
        self.assertIn(tail, drawn)
        stripped = strip_chrome(themed(drawn))
        self.assertEqual(stripped, drawn.split("\n"))
        self.assertIn(" " * card_mod.BODY + tail, stripped)


class TestJudgmentColors(unittest.TestCase):
    def test_a_red_line_stays_red_with_no_cyan(self):
        line = "  NUMBERS    n 10   missing 2 (16.7%)   Stata differs"
        out = themed(line)
        self.assertIn(RED, out)
        self.assertNotIn(CYAN, out)

    def test_a_flag_line_stays_yellow_and_carries_the_glyph(self):
        line = ("  CHECKER    FLAG (map): observed code 7 is unmapped, "
                "12 rows")
        out = themed(line)
        self.assertIn(YELLOW, out)
        self.assertIn(theme.GLYPH + " FLAG (map):", _ANSI.sub("", out))
        self.assertNotIn(CYAN, out)

    def test_the_flags_summary_carries_the_glyph(self):
        out = themed("section checker: 2 flags (empstat, wage)")
        self.assertIn(theme.GLYPH, out)
        self.assertIn(YELLOW, out)
        self.assertNotIn(CYAN, out)

    def test_the_section_complete_line_stays_green_with_no_cyan(self):
        out = themed("section labor complete: 2 approved, 0 skipped")
        complete = [line for line in out.split("\n")
                    if "complete" in line]
        self.assertEqual(len(complete), 1)
        self.assertIn(GREEN, complete[0])
        self.assertNotIn(CYAN, complete[0])

    def test_cyan_appears_on_no_judgment_line(self):
        for screen in real_screens():
            for line in themed(screen).split("\n"):
                if RED in line or YELLOW in line or GREEN in line:
                    self.assertNotIn(CYAN, line)

    def test_the_structure_gets_cyan(self):
        drawn = card_mod.render_card(fx.age_card(), {}, fx.AGE_PLACE)
        out = themed(drawn)
        self.assertIn(CYAN + "SOURCE", out)
        self.assertIn(CYAN + "LOGIC", out)


class TestTheBar(unittest.TestCase):
    def test_the_bar_holds_both_bearings(self):
        line = _ANSI.sub("", theme.bar(19, 31, 52, 176))
        self.assertIn("19 of 31", line)
        self.assertIn("survey 52 of 176", line)
        self.assertIn(theme.BAR_FULL, line)
        self.assertIn(theme.BAR_EMPTY, line)

    def test_a_missing_count_leaves_the_element_out(self):
        self.assertEqual(theme.bar(None, 31), "")
        self.assertEqual(theme.bar(3, 0), "")
        self.assertNotIn("survey", theme.bar(3, 5, None, 176))

    def test_the_themed_text_never_invents_a_bar(self):
        out = themed("reviewing section labor (3 cards)")
        self.assertNotIn(theme.BAR_FULL, out)
        self.assertNotIn(theme.BAR_EMPTY, out)


# ---------------------------------------------------------------------------
# the loop wiring
# ---------------------------------------------------------------------------


def demo_cards() -> list[dict]:
    age = fx.age_card()
    marital = fx.marital_card()
    empstat = flagged_card()
    return [age, marital, empstat]


def plant(cards_dir: Path, cards: list[dict]) -> None:
    for card in cards:
        attempt = revisions.begin(cards_dir, card["variable"],
                                  {"input_revision": "theme-test"})
        revisions.succeed(cards_dir, attempt, card)


class WithCards(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = no_plain_env()
        self.survey = Path(self._tmp.name) / "TST_2026_LFS"
        self.cards_dir = self.survey / "Work" / "harmonization" / "cards"
        plant(self.cards_dir, demo_cards())

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def replant(self) -> None:
        """Reset the cards to their fresh state in the same folder.
        The template line at the run's end names the survey path, so
        a byte-for-byte pair of runs must share one folder."""
        shutil.rmtree(self.survey)
        plant(self.cards_dir, demo_cards())

    def run_loop(self, stream, *, plain: bool = False) -> str:
        answers = ["a", "a", "a"]

        def ask(prompt: str) -> str:
            if not answers:
                raise EOFError
            return answers.pop(0)

        review.ReviewLoop(self.survey, cards_dir=self.cards_dir,
                          ask=ask, stream=stream, plain=plain,
                          actor="the reviewer", legend={}).run()
        return stream.getvalue()


def review_words(text: str) -> list[list[str]]:
    """The words of each line of a review session, with the chrome of
    the styled form removed: the escape codes, the live line, the box
    borders, the rules, the bar lines, the glyphs, the separators and
    the share in percent."""
    held = []
    for raw in text.split("\n"):
        line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", raw)
        if "\r" in line:
            line = line.split("\r")[-1]
        if theme.BAR_FULL in line or theme.BAR_EMPTY in line:
            continue
        line = re.sub(r"\(\d+%\)", "", line)
        tokens = [token for token in re.findall(r"[A-Za-z0-9_.,:%'\"]+",
                                                line)
                  if token not in ("ok", "flag", "FAIL")]
        tokens = [token.strip(",.;:") for token in tokens]
        if any(tokens):
            held.append([token for token in tokens if token])
    return held


class TestLoopWiring(WithCards):
    def test_a_terminal_gets_the_theme(self):
        out = self.run_loop(_Terminal())
        self.assertIn("╔", out)
        self.assertIn(CYAN, out)
        self.assertIn(theme.BAR_EMPTY, out)
        # CHANGED (2026-09-25): the second key line of the mock names
        # the cited page when the card cites one. Every card here cites
        # page 12. The old line always said "open the cited page".
        self.assertIn("[u]ndo last · [p] open page 12", _ANSI.sub("", out))

    def test_the_themed_session_keeps_every_content_line(self):
        plain = self.run_loop(io.StringIO())
        self.replant()
        styled = self.run_loop(_Terminal())
        # CHANGED (2026-09-25): the review draws the screens of the mock
        # itself. The plain form of the mock has its own layout (column
        # 0, the counts in parentheses, no bar line), so the test
        # compares the words of each line, not the bytes after the
        # chrome is removed. Every word of the styled form is in the
        # plain form, in the same order.
        self.assertEqual(review_words(styled), review_words(plain))


class TestOffPathsByteIdentical(WithCards):
    def reference(self) -> str:
        return self.run_loop(io.StringIO())

    def test_a_pipe_stays_plain(self):
        out = self.reference()
        self.assertNotIn("\x1b", out)
        self.assertNotIn("╔", out)

    def test_gld_plain_stays_plain_on_a_terminal(self):
        reference = self.reference()
        self.replant()
        os.environ["GLD_PLAIN"] = "1"
        out = self.run_loop(_Terminal())
        self.assertEqual(out.encode("utf-8"), reference.encode("utf-8"))

    def test_the_plain_flag_stays_plain_on_a_terminal(self):
        reference = self.reference()
        self.replant()
        out = self.run_loop(_Terminal(), plain=True)
        self.assertEqual(out.encode("utf-8"), reference.encode("utf-8"))

    def test_themed_returns_a_pipe_its_bytes(self):
        for screen in real_screens():
            self.assertEqual(theme.themed(screen, io.StringIO()), screen)

    def test_the_cli_flag_reaches_the_loop(self):
        seen = {}

        class Recorder:
            def __init__(self, survey, **kw):
                seen.update(kw)

            def run(self):
                return {}

        with mock.patch.object(review, "ReviewLoop", Recorder), \
                mock.patch.object(sys, "argv",
                                  ["review.py", "somewhere", "--plain"]):
            review.main()
        self.assertTrue(seen["plain"])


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


class TestWindowsVT(WithCards):
    """The Windows path in two halves. The unit half fakes the
    platform and ctypes around ``enable_vt`` alone, because a global
    os.name patch would break pathlib during the card load. The loop
    half proves the session calls ``enable_vt`` once and that a
    refusal drops the session to the plain form."""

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

    def test_the_session_enables_vt_exactly_once(self):
        calls = []

        def counting() -> bool:
            calls.append(1)
            return True

        with mock.patch.object(theme, "enable_vt", counting):
            out = self.run_loop(_Terminal())
        self.assertEqual(len(calls), 1)
        self.assertIn(CYAN, out)

    def test_a_vt_refusal_means_the_plain_form(self):
        reference = self.run_loop(io.StringIO())
        self.replant()
        with mock.patch.object(theme, "enable_vt", lambda: False):
            out = self.run_loop(_Terminal())
        self.assertEqual(out.encode("utf-8"), reference.encode("utf-8"))


class TestThemedOwnOffBranch(unittest.TestCase):
    """themed() itself must return exact bytes under GLD_PLAIN.

    The wiring never reaches this branch today, so only a direct
    call proves it. A leak here would surface the day a new caller
    passes a terminal stream straight to themed().
    """

    def test_themed_on_a_terminal_with_gld_plain_returns_exact_bytes(self):
        stream = _Terminal()
        text = "  SOURCE     variable   in    question   page"
        with mock.patch.dict(os.environ, {"GLD_PLAIN": "1"}):
            self.assertEqual(theme.themed(text, stream), text)


# ---------------------------------------------------------------------------
# the run screens: the billable box, the stop rule and the glyph sets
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


class TestTheStopRule(unittest.TestCase):
    def test_the_rule_is_cyan_and_only_the_mark_is_red(self):
        rule = theme.stop_rule("section 3 of 7, demography, source search",
                               glyph_set_name="unicode")
        self.assertTrue(rule.startswith(CYAN + "── " + theme._RESET
                                        + RED + "✗ stopped" + theme._RESET
                                        + CYAN + ": section 3 of 7"))
        self.assertEqual(rule.count(RED), 1)
        self.assertEqual(len(_ANSI.sub("", rule)), theme.WIDTH)

    def test_the_stop_by_the_person(self):
        rule = _ANSI.sub("", theme.stop_rule("(Ctrl-C)", by_you=True,
                                             glyph_set_name="unicode"))
        self.assertTrue(rule.startswith("── ✗ stopped by you (Ctrl-C) ──"))

    def test_the_plain_form_is_exact(self):
        rule = theme.stop_rule("part 1 of 4, prepare the data",
                               glyph_set_name="plain")
        head = "-- FAIL stopped: part 1 of 4, prepare the data "
        self.assertEqual(rule, head + "-" * (theme.WIDTH - len(head)))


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
