"""The vertical layout of blocks.py: the box, the blocks, the questions,
the verdict and back.

The owner, 2026-10-02: "can we please make it minialist sure, but it has
to eb organized and colored... i like how we organized the harmonization
console, maybe we can align", "can we make this less horizontal, more
veritcal.?", and "no i like the blue". Each test checks one rule of the
layout of mockups-vertical.html, in both directions: the rule holds, and
a line that must stay is still there.
"""
from __future__ import annotations

import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import blocks  # noqa: E402
import child_screen  # noqa: E402
import screen_fixtures as sf  # noqa: E402

# CHANGED (2026-10-02, landing of the screens build): BLUE is "\x1b[36m",
# the theme color "c" of the harmonization card, in place of "\x1b[94m".
# Every assertion on BLUE stays. Owner, 2026-10-02: "no i like the blue" and
# "i like how we organized the harmonization console, maybe we can align".
BLUE = "\x1b[36m"
YELLOW = "\x1b[33m"
GREEN = "\x1b[32m"
RED = "\x1b[31m"
DIM = "\x1b[2m"
STYLED = {"GLD_PLAIN": "", "GLD_THEME": "", "GLD_GLYPHS": "unicode",
          "COLUMNS": "100", "GLD_PILOT": ""}


def view(answers=(), *, styled: bool = True):
    stream = sf.Tty() if styled else io.StringIO()
    with mock.patch.dict(os.environ, STYLED):
        screen = child_screen.Screen(stream)
    script = sf.Script(answers, stream)
    return blocks.Blocks(screen, ask=script), stream, script


class TestTheTitleAndTheBlocks(unittest.TestCase):
    def test_the_title_box_is_blue_and_the_back_line_follows(self):
        b, out, _ = view()
        b.title("GLD READINESS · MSY_2024_LFS · 2026-10-02 09:14")
        lines = out.getvalue().splitlines()
        self.assertTrue(lines[0].startswith(BLUE + "╭"))
        self.assertIn("GLD READINESS · MSY_2024_LFS", lines[1])
        self.assertTrue(lines[2].startswith(BLUE + "╰"))
        self.assertIn(blocks.BACK_HINT, sf.visible(lines[3]))

    def test_a_block_label_is_blue_in_a_column_of_12(self):
        b, out, _ = view()
        b.label("DATA", b.state_text(blocks.REVIEW))
        line = out.getvalue().splitlines()[-1]
        self.assertTrue(line.startswith(BLUE + "DATA" + " " * 8))
        self.assertEqual("DATA        ⚑ REVIEW", sf.visible(line))
        self.assertIn(YELLOW + "⚑ REVIEW", line)

    def test_a_thin_rule_goes_between_two_blocks_and_not_before_the_first(self):
        b, out, _ = view()
        b.title("GLD READINESS · X · now")
        b.label("DATA", "first")
        b.label("DOCUMENTS", "second")
        shown = sf.visible(out.getvalue()).splitlines()
        first = shown.index("DATA        first")
        self.assertEqual("", shown[first - 1])
        self.assertEqual("─" * blocks.RULE, shown[first + 1])
        self.assertEqual("DOCUMENTS   second", shown[first + 2])

    def test_one_fact_a_line_with_no_dot_join(self):
        b, out, _ = view()
        b.label("DATA", b.state_text(blocks.REVIEW))
        b.facts([("datasets", "4"), ("duplicates", "1"), ("to convert", "1"),
                 ("time", "0.8 s")])
        shown = sf.visible(out.getvalue()).splitlines()
        self.assertEqual([" " * 12 + "datasets        4",
                          " " * 12 + "duplicates      1",
                          " " * 12 + "to convert      1",
                          " " * 12 + "time            0.8 s"], shown[-4:])
        self.assertNotIn(" · ", "\n".join(shown[-4:]))

    def test_the_states_have_one_word_each(self):
        self.assertEqual(blocks.OK, blocks.state_word("PROCEED"))
        self.assertEqual(blocks.OK, blocks.state_word("OK"))
        self.assertEqual(blocks.REVIEW, blocks.state_word("REVIEW"))
        self.assertEqual(blocks.BLOCKED, blocks.state_word("BLOCKED"))
        self.assertEqual(blocks.NOT_RUN, blocks.state_word(None))
        self.assertEqual(blocks.NOT_RUN, blocks.state_word("NOT RUN"))
        # A word the ladder does not know is a review, never an OK.
        self.assertEqual(blocks.REVIEW, blocks.state_word("NEEDS HUMAN"))

    def test_the_marks_and_colors_of_the_states(self):
        b, _, _ = view()
        self.assertEqual(GREEN + "✓ OK" + "\x1b[0m", b.state_text(blocks.OK))
        self.assertEqual(YELLOW + "⚑ REVIEW" + "\x1b[0m",
                         b.state_text(blocks.REVIEW))
        self.assertEqual(RED + "✗ BLOCKED" + "\x1b[0m",
                         b.state_text(blocks.BLOCKED))
        self.assertEqual(DIM + "○ NOT RUN" + "\x1b[0m",
                         b.state_text(blocks.NOT_RUN))

    def test_the_plain_form_has_the_words_and_no_glyph_or_color(self):
        b, out, _ = view(styled=False)
        b.title("GLD READINESS · X · now")
        b.label("DATA", b.state_text(blocks.REVIEW))
        b.done("converted")
        text = out.getvalue()
        self.assertNotIn("\x1b[", text)
        self.assertNotIn("╭", text)
        self.assertIn("GLD READINESS - X - now", text)
        self.assertIn("DATA        REVIEW", text)
        self.assertIn(" " * 12 + "ok converted", text)


class TestTheQuestions(unittest.TestCase):
    def test_the_question_sits_on_its_own_line_and_the_prompt_is_yellow(self):
        b, out, script = view(["yes"])
        b.question("Convert income.csv to Stata?",
                   ["It is free and local."])
        answer = b.prompt("Type yes to convert (Enter skips):")
        self.assertEqual("yes", answer)
        lines = out.getvalue().splitlines()
        self.assertEqual(" " * 12 + YELLOW + "Convert income.csv to Stata?"
                         + "\x1b[0m", lines[-3])
        self.assertIn(DIM + "It is free and local.", lines[-2])
        self.assertTrue(script.prompts[-1].startswith(
            "Type yes to convert (Enter skips):"))

    def test_back_raises_back_with_the_question(self):
        b, _, _ = view(["back"])
        b.question("Move income.csv to Data/Original/Archive?")
        with self.assertRaises(blocks.Back) as caught:
            b.prompt("Type yes to move it (Enter skips):")
        self.assertIn("Move income.csv", caught.exception.question)

    def test_back_where_it_cannot_go_says_why_and_asks_again(self):
        b, out, script = view(["back", "no"])
        answer = b.prompt("Type yes to open it (Enter skips):", back=False,
                          why_not="the run is done")
        self.assertEqual("no", answer)
        self.assertEqual(2, len(script.prompts))
        self.assertIn("Back cannot go before this question: the run is done.",
                      sf.visible(out.getvalue()))

    def test_back_is_a_base_exception_so_a_step_handler_does_not_eat_it(self):
        self.assertFalse(issubclass(blocks.Back, Exception))
        self.assertTrue(issubclass(blocks.Back, BaseException))

    def test_an_agent_question_is_the_name_and_one_prompt(self):
        # Owner, 2026-10-02: "ok no need semd cost gateway, sends, can
        # change...  just say type yes to open it....".
        b, out, script = view(["y"])
        self.assertTrue(b.agent("data agent", about="income.csv"))
        shown = sf.visible(out.getvalue())
        self.assertIn("data agent about income.csv", shown)
        self.assertEqual("Type yes to open it (Enter skips): y",
                         shown.strip().splitlines()[-1].strip())
        for word in ("billable", "gateway", "sends", "cap", "change"):
            self.assertNotIn(word, shown)

    def test_the_typed_yes_rule_is_the_rule_of_the_readiness_screens(self):
        for typed, expected in (("yes", True), ("y", True), ("yeah", True),
                                ("", False), ("no", False), ("n", False)):
            b, _, _ = view([typed])
            self.assertEqual(expected, b.agent("data agent"), typed)

    def test_the_end_of_input_is_none(self):
        b, _, _ = view([])
        self.assertIsNone(b.prompt("Type yes to convert (Enter skips):"))


class TestTheVerdict(unittest.TestCase):
    def test_not_ready_numbers_the_items_and_ends_on_details(self):
        b, out, _ = view()
        plain = b.verdict(False, "harmonization-prep",
                          [("data", "Keep one of a.dta and a (1).dta."),
                           ("documents", "Decide what memo.pdf is.")],
                          details="X_A_GLD/Work/harmonization-readiness/")
        lines = out.getvalue().splitlines()
        self.assertTrue(lines[0].startswith(BLUE + "━"))
        self.assertIn(RED + "✗ NOT READY", lines[1])
        shown = sf.visible(out.getvalue()).splitlines()
        self.assertIn("  1  data        Keep one of a.dta and a (1).dta.",
                      shown)
        self.assertIn("  2  documents   Decide what memo.pdf is.", shown)
        self.assertEqual("  details  X_A_GLD/Work/harmonization-readiness/",
                         shown[-1])
        self.assertEqual("NOT READY for harmonization-prep", plain[0])

    def test_ready_is_green_with_next(self):
        b, out, _ = view()
        b.verdict(True, "harmonization-prep", [],
                  next_command='harmonization-prep "CLN_2024_LFS"',
                  details="CLN_A_GLD/Work/harmonization-readiness/")
        shown = sf.visible(out.getvalue()).splitlines()
        self.assertIn("✓ READY for harmonization-prep", shown)
        self.assertIn('  next     harmonization-prep "CLN_2024_LFS"', shown)
        self.assertIn(GREEN + "✓ READY", out.getvalue())

    def test_the_details_path_starts_at_the_harmonized_folder(self):
        self.assertEqual(
            "MSY_2024_LFS_V01_M_V01_A_GLD/Work/harmonization-readiness/",
            blocks.details_path("/x/y/MSY_2024_LFS/MSY_2024_LFS_V01_M_V01_A_GLD"
                                "/Work/harmonization-readiness"))


if __name__ == "__main__":
    unittest.main()
