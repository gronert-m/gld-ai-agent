"""Each block of the exported do-file reads like code that a person writes.

Added (2026-11-14, plain do-file). The fixture is the invented survey of
test_readable_export.py. The test exports it and scans each tagged block,
the placeholder blocks too. A code line of a block must not hold these
case-sensitive patterns: _raw_ or _hold_ at the start of a word, tempvar,
clonevar, capture drop, confirm new variable, or gld_ at the start of a
word. The scan of test_readable_export.py also runs, and it finds a
backtick. A comment line and the text of a string literal hold no mark.

A renamed raw column such as __age_raw_0 passes, because its _raw_ follows
a letter. The scan finds a planted tempvar.

Every column, code, label and value here is invented. No model call and no
network call happen.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import export_do  # noqa: E402
from test_readable_export import ReadableCase, scan  # noqa: E402

PATTERNS = (r"\b_raw_", r"\b_hold_", r"\btempvar\b", r"\bclonevar\b",
            r"capture drop", r"confirm new variable", r"\bgld_")
BLOCK = re.compile(r"(?ms)^\*<_(\w+)_>\n.*?^\*</_\1_>\n")


def marks(block: str) -> list[str]:
    """The marks of the code lines of one block."""
    found = list(scan(block))
    for line in block.splitlines():
        code = line.strip()
        if code.startswith("*"):
            continue
        bare = re.sub(r'"[^"]*"', '""', code)
        found += [f"{pattern}: {code}" for pattern in PATTERNS
                  if re.search(pattern, bare)]
    return found


class TheDoFileScanTests(unittest.TestCase):
    """The export of the invented survey, scanned block by block."""

    @classmethod
    def setUpClass(cls):
        cls.case = ReadableCase()
        cls.case.setUp()
        cls.case.approve_all()
        result = export_do.export_survey(cls.case.survey)
        cls.text = result.path.read_text(encoding="utf-8")
        cls.blocks = {match.group(1): match.group(0)
                      for match in BLOCK.finditer(cls.text)}

    @classmethod
    def tearDownClass(cls):
        cls.case.doCleanups()

    def test_no_block_of_the_export_has_a_mark(self):
        self.assertEqual(len(re.findall(r"(?m)^\*<_\w+_>$", self.text)),
                         len(self.blocks))
        found = {name: marks(block) for name, block in self.blocks.items()
                 if marks(block)}
        self.assertEqual({}, found,
                         f"{len(found)} of {len(self.blocks)} blocks have a mark")

    def test_the_scan_passes_a_renamed_raw_column_and_finds_a_planted_tempvar(self):
        self.assertEqual([], marks("*<_age_>\n\tgen double age = __age_raw_0\n*</_age_>\n"))
        planted = self.blocks["age"].replace("\n", "\n\ttempvar planted\n", 1)
        self.assertTrue(marks(planted))


if __name__ == "__main__":
    unittest.main()
