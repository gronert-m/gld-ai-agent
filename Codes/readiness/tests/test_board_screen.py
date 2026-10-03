"""The short screen of the survey board (BRAINSTORM section 4.3, P5).

CHANGED (2026-10-02, screens build): the board command prints one short
table, and board.md keeps the full board with its legend. Owner,
2026-10-02: "can we please make it minialist sure, but it has to eb
organized and colored". The screen says the words of the ladder (OK,
REVIEW, BLOCKED, NOT RUN), the time is local, and footnote [1] stays,
because it is the only warning about a void waiver. The stored words stay
in board.md.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import screen_fixtures as sf  # noqa: E402
import survey_board  # noqa: E402
from test_survey_board import BoardTestCase, run_entry, write_jsonl  # noqa: E402


class TestTheBoardScreen(BoardTestCase):
    def three(self) -> None:
        self.full_survey()
        self.multi_dataset_survey()
        survey = self.make_survey("MSY_2024_LFS")
        metadata = self.metadata_dir(survey)
        write_jsonl(metadata / "data_log.jsonl", [
            run_entry("Data check", "2026-10-01T21:20:00Z", state="REVIEW")])
        write_jsonl(metadata / "doc_log.jsonl", [
            run_entry("Doc check", "2026-10-01T21:21:00Z", state="REVIEW")])

    def screen(self) -> str:
        rows = survey_board.build_board([self.tmp])
        return survey_board.render_screen(
            rows, self.tmp / "out" / "board.md",
            now=datetime(2026, 10, 1, 21, 25))

    def test_the_screen_matches_the_golden(self):
        self.three()
        sf.golden(self, "P5_survey_board",
                  sf.normalize(self.screen(), self.tmp))

    def test_the_ladder_words_and_the_footnote(self):
        self.three()
        text = self.screen()
        self.assertIn("Survey board · 3 surveys · 2026-10-01 21:25", text)
        self.assertRegex(text, r"THA_2003_LFS-Q1\s+OK\s+OK, 1 to decide, 2 "
                               r"proposed\s+5 not complete\s+3")
        self.assertRegex(text, r"GEO_2024_LFS\s+REVIEW\s+NOT RUN\s+30 not "
                               r"complete")
        self.assertRegex(text, r"MSY_2024_LFS\s+REVIEW\s+REVIEW\s+NOT RUN")
        self.assertIn(survey_board.FOOTNOTE, text)
        self.assertNotIn("PROCEED", text)
        self.assertNotIn("never run", text)

    def test_board_md_keeps_the_stored_words_and_the_legend(self):
        self.three()
        out = self.tmp / "out"
        stream = io.StringIO()
        with mock.patch.dict(os.environ, {"GLD_SCREEN": ""}), \
                contextlib.redirect_stdout(stream):
            survey_board.main([str(self.tmp), "--out", str(out)])
        board = (out / "board.md").read_text(encoding="utf-8")
        self.assertIn("PROCEED", board)
        self.assertIn("never run", board)
        self.assertIn("The data column shows the words", board)
        shown = stream.getvalue()
        self.assertTrue(shown.startswith("Survey board · 3 surveys · "))
        self.assertNotIn("The data column shows the words", shown)
        self.assertEqual(7, len(shown.strip().splitlines()))

    def test_the_long_screen_stays_behind_the_switch(self):
        self.three()
        out = self.tmp / "out"
        stream = io.StringIO()
        with mock.patch.dict(os.environ, {"GLD_SCREEN": "long"}), \
                contextlib.redirect_stdout(stream):
            survey_board.main([str(self.tmp), "--out", str(out)])
        self.assertIn("# Survey board", stream.getvalue())
        self.assertIn("Board written to", stream.getvalue())


if __name__ == "__main__":
    unittest.main()
