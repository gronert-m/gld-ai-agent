"""The dim screen line of a calculation shows the first code line whole
(2026-11-14).

The owner said on 2026-11-14 that card text should flow to no limit. Every
dataset, value and code line in this file is INVENTED.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import calc  # noqa: E402

# A first code line of 127 characters (INVENTED).
LONG = ("total = int(df['age'].sum()) + int(df['sex'].sum()) * 0 + "
        "len([name for name in df.columns if name.startswith('a')]) * 0 + 0000")


class TheScreenLine(unittest.TestCase):

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="calc_screen_line_"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = self.dir / "survey"
        self.root.mkdir()
        self.dataset = self.root / "assembled.dta"
        pd.DataFrame({"age": [21, 34, 45], "sex": [1, 2, 1]}).to_stata(
            self.dataset, write_index=False)
        self.lines: list[str] = []

    def test_a_long_first_line_shows_whole_in_the_talk_line(self):
        self.assertEqual(127, len(LONG))
        tool = calc.Calculator(self.root, scratch=self.dir / "scratch",
                               log_dir=self.dir / "logs", survey_id="INV",
                               dataset=self.dataset, show=self.lines.append)
        answer = tool.run(None, LONG + "\nprint(total)")
        print("line:", self.lines[-1])
        self.assertEqual("ok", answer.status, answer.text)
        self.assertTrue(self.lines[-1].endswith(": " + LONG), self.lines[-1])
        # The line still shows only the first line of the code.
        self.assertNotIn("print(total)", self.lines[-1])
        # A control character in a long line still shows as an escape.
        line = calc.screen_line("Work/assembled.dta", "ok", 0.4,
                                "total = 1 \x1b[2J" + "x" * 100)
        self.assertNotIn("\x1b", line)
        self.assertTrue(line.endswith("total = 1 \\x1b[2J" + "x" * 100), line)

    def test_a_short_first_line_gives_the_same_line_as_before(self):
        line = calc.screen_line("Work/assembled.dta", "ok", 0.4,
                                "\n  total = 1  \nprint(total)")
        print("line:", line)
        self.assertEqual("calculation: python on Work/assembled.dta, ok, "
                         "0.4 s: total = 1", line)


if __name__ == "__main__":
    unittest.main()
