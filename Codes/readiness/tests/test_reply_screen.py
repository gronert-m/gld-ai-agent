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


if __name__ == "__main__":
    unittest.main()
