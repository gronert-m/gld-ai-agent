"""Tests for the screen of a model reply (ui.reply_panel, ui.chat_reply).

Added (2026-10-15, reply style, item 2). Owner, 2026-10-15: "pick the
nicest one... the one wiht the color, (one of them already has this) and in
a box, and uses white spaces". Every chat shows a reply in the dim panel of
ui.reply_panel. Markdown joined two lines with no blank line between them,
so one fact per line became one paragraph; keep_lines now keeps each line.
A table folds a long file name in place of cutting it with "…". The plain
screen folds the reply at words (plain_reply_lines), and it removes only
the real marks, so ">15 years: 4,512 people" stays. Each rule is tested in
both directions. Every reply here is invented. No model call and no network
call happens.
"""
from __future__ import annotations

import contextlib
import io
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import ui  # noqa: E402

try:
    import rich  # noqa: F401
except ImportError:
    rich = None

needs_rich = unittest.skipIf(rich is None, "rich is needed")
ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
# An invented reply with one fact on each line.
FACTS = ("Not yet. One document waits for you.\n"
         "The doc check says HOLD.\n"
         "The data check is OK for all 4 datasets.\n"
         "To finish, file or waive the PDF.")
LONG_NAME = ("LFS_2023_Q1_questionnaire_final_version_two_with_annex_and_"
             "the_codebook_merged.pdf")
TABLE = ("The files:\n\n| file | state |\n|---|---|\n"
         f"| {LONG_NAME} | HOLD |\n| short.pdf | OK |")


def rendered(renderable, width: int = 60) -> list[str]:
    """The renderable on a console of ``width`` columns, as lines with no
    color code."""
    from rich.console import Console  # noqa: PLC0415

    buffer = io.StringIO()
    console = Console(file=buffer, width=width, force_terminal=True,
                      color_system="standard", highlight=False, emoji=False,
                      legacy_windows=False, theme=ui.reply_theme())
    console.print(renderable)
    return [ESCAPE.sub("", line) for line in buffer.getvalue().splitlines()]


def body(lines: list[str]) -> list[str]:
    """The text rows inside the panel border, with no end spaces."""
    return [line.strip("│ ").rstrip() for line in lines[1:-1]]


class TheKeptLinesTests(unittest.TestCase):

    def test_a_blank_line_goes_between_two_lines_of_text(self):
        self.assertEqual("one\n\ntwo\n\nthree", ui.keep_lines("one\ntwo\nthree"))

    def test_a_list_a_table_and_a_code_block_stay_together(self):
        for text in ("- a\n- b\n  - c\n1. d", "| a | b |\n|---|---|\n| 1 | 2 |",
                     "a | b\n---|---\n1 | 2", "```\nx = 1\ny = 2\n```"):
            with self.subTest(text=text):
                self.assertEqual(text, ui.keep_lines(text))

    def test_a_bare_quote_mark_is_escaped_and_a_real_one_stays(self):
        self.assertEqual("\\>15 years: 4,512 people",
                         ui.keep_lines(">15 years: 4,512 people"))
        self.assertEqual("> a quote", ui.keep_lines("> a quote"))


@needs_rich
class TheStyledPanelTests(unittest.TestCase):

    def test_one_fact_per_line_shows_as_separate_lines(self):
        rows = [row for row in body(rendered(ui.reply_panel(FACTS))) if row]
        self.assertEqual(FACTS.split("\n"), rows)

    def test_without_keep_lines_markdown_joins_the_lines(self):
        # The other direction: the old renderer, rich Markdown of the raw
        # text, makes one paragraph of the four lines.
        from rich.markdown import Markdown  # noqa: PLC0415
        from rich.panel import Panel  # noqa: PLC0415

        rows = [row for row in body(rendered(Panel(Markdown(FACTS)), 200))
                if row]
        self.assertEqual([" ".join(FACTS.split("\n"))], rows)

    def test_a_line_after_a_bullet_does_not_join_the_bullet(self):
        rows = [row for row in body(rendered(ui.reply_panel(
            "- the first finding\nThe next step.")))]
        self.assertIn("• the first finding", rows)
        self.assertIn("The next step.", rows)

    def test_a_long_file_name_in_a_table_folds_with_no_ellipsis(self):
        lines = rendered(ui.reply_panel(TABLE), 60)
        text = "\n".join(lines)
        self.assertNotIn("…", text)
        joined = "".join(row.replace(" ", "").replace("HOLD", "")
                         for row in body(lines))
        self.assertIn(LONG_NAME, joined)

    def test_the_default_table_cuts_the_name(self):
        # The other direction: rich's own markdown table cuts the long name
        # with an ellipsis at this width.
        from rich.markdown import Markdown  # noqa: PLC0415

        self.assertIn("…", "\n".join(rendered(Markdown(TABLE), 60)))

    def test_a_rich_with_no_table_element_gets_the_plain_markdown(self):
        import rich.markdown  # noqa: PLC0415

        held = dict(ui._REPLY_MARKDOWN)
        element = rich.markdown.TableElement
        ui._REPLY_MARKDOWN.clear()
        del rich.markdown.TableElement
        try:
            self.assertIs(rich.markdown.Markdown, ui._reply_markdown_class())
            rows = [row for row in body(rendered(ui.reply_panel(FACTS)))
                    if row]
            self.assertEqual(FACTS.split("\n"), rows)
        finally:
            rich.markdown.TableElement = element
            ui._REPLY_MARKDOWN.clear()
            ui._REPLY_MARKDOWN.update(held)
        self.assertIsNot(rich.markdown.Markdown, ui._reply_markdown_class())

    def test_a_bare_quote_line_keeps_its_mark_in_the_panel(self):
        rows = body(rendered(ui.reply_panel("Ages:\n>15 years: 4,512 people")))
        self.assertIn(">15 years: 4,512 people", rows)


class ThePlainScreenTests(unittest.TestCase):

    def test_the_plain_reply_is_folded_at_words(self):
        reply = "First line. " + "The invented reply has many words. " * 25
        lines = ui.plain_reply_lines(reply, 60)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(len(line) <= 60 for line in lines))
        self.assertEqual(" ".join(reply.split()), " ".join(lines))

    def test_the_real_marks_go_and_the_bare_marks_stay(self):
        lines = ui.plain_reply_lines(
            "# The answer\n> a quote\n>15 years: 4,512 people\n#3 is a code\n"
            "**Region** has `3` codes.\n- 1 Alpha\n2 * 3 = 6, and a_b stays.")
        self.assertEqual(["The answer", "a quote", ">15 years: 4,512 people",
                          "#3 is a code", "Region has 3 codes.", "- 1 Alpha",
                          "2 * 3 = 6, and a_b stays."], lines)

    def test_a_long_path_stays_whole_on_its_line(self):
        path = "/surveys/THA/THA_2004_LFS/" + "Work/harmonization-prep/" * 4
        lines = ui.plain_reply_lines(f"The plan is at {path}assembly-plan.json.",
                                     60)
        self.assertIn(f"{path}assembly-plan.json.", lines)

    def test_a_folded_item_continues_two_spaces_in(self):
        lines = ui.plain_reply_lines("- " + "word " * 40, 50)
        self.assertTrue(lines[0].startswith("- "))
        self.assertTrue(all(line.startswith("  ") for line in lines[1:]))

    def test_a_code_block_keeps_its_characters(self):
        self.assertEqual(["Run it:", "", "gen x = `y' * 2"],
                         ui.plain_reply_lines("Run it:\n```stata\n"
                                              "gen x = `y' * 2\n```\n"))

    def test_chat_reply_in_plain_mode_folds_and_keeps_the_lines(self):
        buffer = io.StringIO()
        reply = FACTS + "\n" + "A long invented line of the reply. " * 10
        with mock.patch.object(ui, "_console", False), \
                contextlib.redirect_stdout(buffer):
            ui.chat_reply(reply)
        lines = buffer.getvalue().split("\n")
        self.assertEqual("", lines[0])
        self.assertEqual(FACTS.split("\n"), lines[1:5])
        self.assertTrue(all(len(line) <= ui.REPLY_WIDTH for line in lines))
        self.assertGreater(len(lines), 8)

    def test_the_old_plain_reply_printed_one_long_line(self):
        # The other direction: the raw text holds a line of 350 characters,
        # which the plain screen printed whole before.
        reply = "A long invented line of the reply. " * 10
        self.assertGreater(len(reply), ui.REPLY_WIDTH)
        self.assertGreater(len(ui.plain_reply_lines(reply)), 1)


# Added (2026-10-26, nested bullets). Owner, 2026-10-26: "it's not very
# obvious here that the second and third bullet points are related to Turk
# 2021 LFS codebook microdata, that PDF". He chose the form of option A: the
# facts of a file go as nested bullets under the file. The text comes from
# his reply. The rule of reply-rules.md asks for a blank line between two
# files (NESTED); TIGHT is the same reply with no blank line.
NESTED = (
    "The three codebooks describe the same 2021 variables. One is a full "
    "English package, and two are shorter sections.\n"
    "\n"
    "- TUR_2021_LFS_Codebook-Microdata.pdf\n"
    "  - 25 pages in English.\n"
    "  - It includes the methodology, the variable codebook and the "
    "classification lists.\n"
    "  - Its variable codebook is on pages 12-21.\n"
    "\n"
    "- TUR_2021_LFS_Codebook-Microdata-2.pdf\n"
    "  - 10 pages in English.\n"
    "  - It closely repeats pages 12-21 of Codebook-Microdata.pdf.\n"
    "\n"
    "To keep less duplication, keep the full English package and the "
    "Turkish variable codebook.")
TIGHT = NESTED.replace("12-21.\n\n- TUR", "12-21.\n- TUR")
NESTED_BOX = [
    "The three codebooks describe the same 2021 variables. One is a full",
    "English package, and two are shorter sections.",
    "",
    " • TUR_2021_LFS_Codebook-Microdata.pdf",
    "    - 25 pages in English.",
    "    - It includes the methodology, the variable codebook and the",
    "      classification lists.",
    "    - Its variable codebook is on pages 12-21.",
    "",
    " • TUR_2021_LFS_Codebook-Microdata-2.pdf",
    "    - 10 pages in English.",
    "    - It closely repeats pages 12-21 of Codebook-Microdata.pdf.",
    "",
    "To keep less duplication, keep the full English package and the",
    "Turkish variable codebook.",
]
NESTED_PLAIN = [
    "The three codebooks describe the same 2021 variables. One is a full",
    "English package, and two are shorter sections.",
    "",
    "- TUR_2021_LFS_Codebook-Microdata.pdf",
    "  - 25 pages in English.",
    "  - It includes the methodology, the variable codebook and the",
    "    classification lists.",
    "  - Its variable codebook is on pages 12-21.",
    "",
    "- TUR_2021_LFS_Codebook-Microdata-2.pdf",
    "  - 10 pages in English.",
    "  - It closely repeats pages 12-21 of Codebook-Microdata.pdf.",
    "",
    "To keep less duplication, keep the full English package and the Turkish",
    "variable codebook.",
]
# A flat list, a numbered list, a table and a code block, with the rows that
# d8ae12fe showed for them at 60 columns, before the nested bullets.
FLAT = ("Two files wait.\n"
        "- a.pdf is the codebook of the invented survey.\n"
        "- b.pdf is a report with many invented words that fold at the "
        "width of the box.\n"
        "Run the doc check.")
NUMBERED = ("To finish:\n"
            "1. File or waive the PDF.\n"
            "2. Run the doc check again, and read the invented report that "
            "it writes for the survey.\n"
            "3. Run the data check.")
CODE = "Run it:\n```stata\ngen x = `y' * 2\n  - not an item\n```"
BASE_BOX = {
    FLAT: ["Two files wait.", "",
           " • a.pdf is the codebook of the invented survey.",
           " • b.pdf is a report with many invented words that fold",
           "   at the width of the box.", "", "Run the doc check."],
    NUMBERED: ["To finish:", "", " 1 File or waive the PDF.",
               " 2 Run the doc check again, and read the invented report",
               "   that it writes for the survey.", " 3 Run the data check."],
    TABLE: ["The files:", "", "",
            "  file                                           state",
            " " + "━" * 54,
            "  LFS_2023_Q1_questionnaire_final_version_two_   HOLD",
            "  with_annex_and_the_codebook_merged.pdf",
            "  short.pdf                                      OK", ""],
    CODE: ["Run it:", "", "", " gen x = `y' * 2", "   - not an item", ""],
}
BASE_PLAIN = {
    FLAT: ["Two files wait.",
           "- a.pdf is the codebook of the invented survey.",
           "- b.pdf is a report with many invented words that fold at",
           "  the width of the box.", "Run the doc check."],
    NUMBERED: ["To finish:", "1. File or waive the PDF.",
               "2. Run the doc check again, and read the invented report",
               "  that it writes for the survey.", "3. Run the data check."],
    CODE: ["Run it:", "", "gen x = `y' * 2", "  - not an item"],
}


def rows(renderable, width: int) -> list[str]:
    """The rows inside the panel border, with their indent kept."""
    return [line[2:-2].rstrip() for line in rendered(renderable, width)[1:-1]]


@needs_rich
class TheNestedBoxTests(unittest.TestCase):

    def test_the_owner_reply_shows_as_option_a_in_the_box(self):
        for text in (NESTED, TIGHT):
            with self.subTest(blank_lines=text is NESTED):
                self.assertEqual(NESTED_BOX, rows(ui.reply_panel(text), 72))

    def test_rich_markdown_gives_one_mark_and_no_blank_line(self):
        # The other direction: rich's own Markdown shows "•" on both levels
        # and no blank line between the two files.
        from rich.markdown import Markdown  # noqa: PLC0415
        from rich.panel import Panel  # noqa: PLC0415

        shown = rows(Panel(Markdown(ui.keep_lines(NESTED))), 72)
        self.assertIn("    • 25 pages in English.", shown)
        self.assertIn("    • Its variable codebook is on pages 12-21.\n"
                      " • TUR_2021_LFS_Codebook-Microdata-2.pdf",
                      "\n".join(shown))

    def test_each_level_has_a_mark_that_is_not_the_mark_of_its_parent(self):
        # A reply that starts with a list has one blank row at the top, as
        # before, so the tests read the rows after it.
        self.assertEqual(
            [" • a", "    - b", "       • c", "    - d", "", " • e"],
            rows(ui.reply_panel("- a\n  - b\n    * c\n  + d\n- e"), 40)[1:])
        self.assertEqual(
            [" 1 a.pdf", "    - 25 pages.", "", " 2 b.pdf", "    - 10 pages."],
            rows(ui.reply_panel("1. a.pdf\n   - 25 pages.\n2. b.pdf\n"
                                "   * 10 pages."), 40)[1:])

    def test_a_blank_line_goes_only_beside_an_item_with_a_nested_list(self):
        self.assertEqual(
            [" • a", "    - one", "", " • b", " • c", "", " • d", "    - two"],
            rows(ui.reply_panel("- a\n  - one\n- b\n- c\n- d\n  - two"),
                 40)[1:])

    def test_a_flat_list_a_numbered_list_a_table_and_code_are_as_before(self):
        for text, expected in BASE_BOX.items():
            with self.subTest(text=text[:20]):
                self.assertEqual(expected, rows(ui.reply_panel(text), 60))


class ThePlainNestedTests(unittest.TestCase):

    def test_the_owner_reply_shows_as_option_a_on_the_plain_screen(self):
        self.assertEqual(NESTED_PLAIN, ui.plain_reply_lines(NESTED, 72))

    def test_a_folded_nested_item_continues_under_its_text(self):
        lines = ui.plain_reply_lines("- a.pdf\n  - " + "word " * 30, 40)
        self.assertEqual("- a.pdf", lines[0])
        self.assertTrue(lines[1].startswith("  - word"))
        self.assertGreater(len(lines), 3)
        self.assertTrue(all(line.startswith("    word") for line in lines[2:]))

    def test_a_nested_item_takes_the_mark_of_the_box(self):
        self.assertEqual(
            ["* a", "  - b", "    • c", "  - d", "- e", "1. f", "   - g",
             "   2. h"],
            ui.plain_reply_lines("* a\n  * b\n    - c\n  + d\n- e\n1. f\n"
                                 "   + g\n   2. h"))

    def test_an_item_after_a_line_of_text_is_a_first_level_item(self):
        # The other direction: an item that starts left of the text of the
        # item above it, or after a line of text, is no nested item.
        self.assertEqual(["1. a", "  * b", "Text.", "  * c"],
                         ui.plain_reply_lines("1. a\n  * b\nText.\n  * c"))

    def test_a_flat_list_a_numbered_list_and_code_are_as_before(self):
        for text, expected in BASE_PLAIN.items():
            with self.subTest(text=text[:20]):
                self.assertEqual(expected, ui.plain_reply_lines(text, 60))


if __name__ == "__main__":
    unittest.main()
