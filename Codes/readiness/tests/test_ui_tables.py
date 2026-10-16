#!/usr/bin/env python3
"""Tests for the table layer in ui.py.

Every assertion here is about PLAIN mode, because plain mode is the
contract: a piped run, a captured run, a test, --plain, and a machine
without rich must all carry the same information a terminal shows. Colour
is allowed to add emphasis and is never allowed to carry meaning.
"""
from __future__ import annotations

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ui


def render(call) -> str:
    ui.force_plain()
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        call()
    return buffer.getvalue()


class TestSeverity(unittest.TestCase):
    def test_worst_picks_the_most_severe(self):
        self.assertEqual(ui.worst("ok", "review", "skip"), "review")
        self.assertEqual(ui.worst("ok", "FAIL", "review"), "FAIL")
        self.assertEqual(ui.worst("ok", "skip"), "skip")
        self.assertEqual(ui.worst("ok", "ok"), "ok")

    def test_no_markers_is_ok(self):
        self.assertEqual(ui.worst(), "ok")
        self.assertEqual(ui.worst("nonsense"), "ok")


class TestStepTable(unittest.TestCase):
    ROWS = [("ok", "data-check", "4 names, 3 agreed", "2.1s"),
            ("review", "doc-review", "5 need a person", "1m48s"),
            ("skip", "conversion", "nothing left to convert", "")]

    def test_every_row_prints_its_marker_and_words(self):
        # ASSERTION CHANGED. The board now draws through flat_table, so a
        # plain row is indented and the marker is the first WORD rather
        # than the first character of the line. What it must carry is
        # unchanged: the marker, the step and the finding, on one line.
        text = render(lambda: ui.step_table(self.ROWS))
        for mark, name, finding, _ in self.ROWS:
            line = [ln for ln in text.splitlines() if ln.split()[:1] == [mark]]
            self.assertTrue(line, f"no row for {mark}")
            self.assertIn(name, line[0])
            self.assertIn(finding, line[0])

    def test_one_step_is_one_line(self):
        text = render(lambda: ui.step_table(self.ROWS))
        body = [ln for ln in text.splitlines()
                if ln.strip() and not ln.lstrip().startswith(("state", "---"))
                and set(ln.strip()) != {"-", " "}]
        self.assertEqual(len(body), len(self.ROWS))

    def test_the_marker_column_survives_a_narrow_console(self):
        # The bug this pins: the board built its own table with fixed
        # widths, and rich emptied them from the left. At 80 columns every
        # row began with three blank spaces, so a FAILED step looked
        # exactly like a clean one.
        try:
            from rich.console import Console
        except Exception:
            self.skipTest("rich is needed")
        import io
        rows = [("FAIL", "doc-review", "exited with code 3, nothing was written", "1m12s"),
                ("ok", "data-check", "12 names, 12 agreed, nothing outstanding", "2.4s")]
        for width in (100, 80, 60):
            with self.subTest(width=width):
                console = Console(record=True, width=width, force_terminal=True,
                                  color_system=None, file=io.StringIO())
                ui._console = console
                try:
                    ui.step_table(rows)
                    text = console.export_text()
                finally:
                    ui.force_plain()
                self.assertIn("FAIL", text)
                self.assertIn("ok", text)
                self.assertTrue(all(len(ln) <= width for ln in text.splitlines()))

    def test_plain_mode_draws_no_box(self):
        text = render(lambda: ui.step_table(self.ROWS))
        self.assertFalse(set(text) & set("─│┌┐└┘━┃╭╮╰╯═║"))


class TestCountsTable(unittest.TestCase):
    COUNTS = [("names in total", 4, False), ("disagreed", 1, True),
              ("agreed", 2, False), ("duplicate file groups", 0, True)]

    def test_only_a_finding_is_flagged(self):
        # The bug this pins: flagging every non-zero would put a ! beside
        # "names in total 4", and a marker that fires on good news is one
        # the reader learns to ignore.
        text = render(lambda: ui.counts_table("counts", self.COUNTS))
        flagged = [ln for ln in text.splitlines() if "!" in ln]
        self.assertEqual(len(flagged), 1)
        self.assertIn("disagreed", flagged[0])
        self.assertNotIn("!", [ln for ln in text.splitlines()
                               if "names in total" in ln][0].split("disagreed")[0])

    def test_a_zero_finding_is_not_flagged(self):
        text = render(lambda: ui.counts_table("counts", self.COUNTS))
        line = [ln for ln in text.splitlines()
                if "duplicate file groups" in ln][0]
        self.assertNotIn("!", line.split("duplicate file groups")[1])

    def test_the_marker_survives_plain_mode(self):
        # In rich mode the ! is also yellow. The character is what carries
        # the meaning, so it must be in the captured text too.
        text = render(lambda: ui.counts_table("counts", self.COUNTS))
        self.assertIn("!", text)

    def test_an_odd_number_of_counts_still_renders(self):
        text = render(lambda: ui.counts_table("counts", [("only one", 3, True)]))
        self.assertIn("only one", text)
        self.assertIn("3", text)

    def test_nothing_to_show_prints_nothing(self):
        self.assertEqual(render(lambda: ui.counts_table("counts", [])), "")


class TestDetailTable(unittest.TestCase):
    COLUMNS = ["file", "why it stopped"]
    ROWS = [["ISIC codes.pdf", "descriptor_undeterminable"],
            ["form_v3.docx", "review"]]

    def test_every_cell_survives(self):
        text = render(lambda: ui.detail_table("t", self.COLUMNS, self.ROWS))
        for row in self.ROWS:
            for cell in row:
                self.assertIn(cell, text)

    def test_the_title_and_headers_print(self):
        text = render(lambda: ui.detail_table("needs a person", self.COLUMNS,
                                              self.ROWS))
        self.assertIn("needs a person", text)
        self.assertIn("why it stopped", text)

    def test_no_rows_prints_nothing(self):
        self.assertEqual(render(lambda: ui.detail_table("t", self.COLUMNS, [])), "")

    def test_plain_mode_draws_no_box(self):
        text = render(lambda: ui.detail_table("t", self.COLUMNS, self.ROWS))
        self.assertFalse(set(text) & set("─│┌┐└┘━┃╭╮╰╯═║"))


if __name__ == "__main__":
    unittest.main()


class TestWhatCountsAsYes(unittest.TestCase):
    """The one rule every gate in the pipeline uses.

    It was strict: only the exact word "yes". A person who types "y" at a
    prompt and is silently refused loses a whole run to it, and the risk
    strictness guarded against, a stray keystroke that happens to spell an
    affirmative, is not a real one.

    What IS a safety property, and is tested here: an empty line and
    anything unrecognised are still no. A scheduled run with no keyboard
    gives an empty line, and it must never be read as consent.
    """

    def test_the_plain_word_works(self) -> None:
        for answer in ("yes", "YES", "Yes", "  yes  "):
            self.assertTrue(ui.is_yes(answer), answer)

    def test_the_short_forms_work(self) -> None:
        for answer in ("y", "Y", "ye", " y "):
            self.assertTrue(ui.is_yes(answer), answer)

    def test_the_spoken_forms_work(self) -> None:
        for answer in ("yeah", "yea", "yep", "yup", "yah", "yeh"):
            self.assertTrue(ui.is_yes(answer), answer)

    def test_the_common_typos_work(self) -> None:
        for answer in ("yse", "ys", "yess", "yesss", "yeas"):
            self.assertTrue(ui.is_yes(answer), answer)

    def test_trailing_punctuation_is_ignored(self) -> None:
        for answer in ("yes.", "Yes!", "y,", "yeah."):
            self.assertTrue(ui.is_yes(answer), answer)

    # -- the half that keeps a run safe -----------------------------------

    def test_an_empty_answer_is_no(self) -> None:
        """A run with no keyboard gives this. Silence is never consent."""
        for answer in ("", "   ", "\n", None):
            self.assertFalse(ui.is_yes(answer), repr(answer))

    def test_a_refusal_is_no(self) -> None:
        for answer in ("no", "n", "nope", "not now", "later", "cancel"):
            self.assertFalse(ui.is_yes(answer), answer)

    def test_a_word_that_merely_starts_with_yes_is_no(self) -> None:
        """The set is exact. Nothing is matched by prefix, so a sentence
        that happens to begin with yes does not consent to anything.

        CHANGED (2026-10-15, reply style): "yes please" and "YES please"
        left this list, because the owner's plan of 2026-10-15 made "yes
        please" a word of the set. "yes no" and "yes please no" took their
        place: they begin with a yes word and are still no."""
        for answer in ("yesterday", "yes no", "yes please no", "yes but",
                       "yes?"):
            self.assertFalse(ui.is_yes(answer), answer)

    def test_the_words_of_2026_10_15_work(self) -> None:
        # Added (2026-10-15, reply style). Owner, 2026-10-15: "make sure
        # that yes, y, yeah, yup, etc. is recognized".
        for answer in ("sure", "ok", "okay", "yes please", "YES please",
                       "Sure.", "OK!", "yes, please"):
            self.assertTrue(ui.is_yes(answer), answer)

    def test_the_confirm_panel_lists_no_yes_words(self) -> None:
        """CHANGED (2026-10-16): this test asserted that the box shows "Yes,
        y or yeah all mean yes". The owner, 2026-10-15: "No need to mention
        that in the console". It now asserts that the box of ask_to lists no
        yes words, and that the yes rule still works in both directions."""
        from unittest import mock  # noqa: PLC0415

        import run_readiness  # noqa: PLC0415

        for typed, expected in (("y", True), ("yeah", True), ("sure", True),
                                ("", False), ("no", False), ("yes no", False)):
            shown: list[str] = []
            with mock.patch.object(run_readiness.ui, "confirm_panel",
                                   lambda title, lines: shown.extend(lines)), \
                    mock.patch.object(run_readiness.ui, "ask",
                                      lambda prompt: typed):
                self.assertEqual(expected, run_readiness.ask_to(
                    "convert it", ["The file is converted."], "convert"),
                    typed)
            self.assertEqual(["The file is converted."], shown)

    def test_no_box_of_the_chat_tools_or_the_doc_check_lists_yes_words(self) -> None:
        # Added (2026-10-16). The owner, 2026-10-15: "No need to mention
        # that in the console".
        root = Path(__file__).resolve().parents[3]
        for rel in ("Codes/readiness/survey_tools.py",
                    "Codes/docreview/doc_check.py"):
            text = (root / rel).read_text(encoding="utf-8")
            self.assertNotIn("y or yeah all mean yes", text, rel)
