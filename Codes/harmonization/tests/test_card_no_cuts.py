"""No "..." cuts on the card (2026-10-08).

Added (2026-10-08, card no cuts). The owner's words, 2026-10-08: on the
mockup of the SOURCE block, "Yes tahts perfect!"; on "codes used", "i like
it that way like horizontal because that saves space... but we don't like
trunctation.... dont put ..." and "lets show all the codes per variable and
maybe we should add whites space. so up the limit is up to 50 codes".

* SOURCE: the question wraps at its words inside the question column (35
  wide, the next lines 32 spaces in), with no "...". The page stays on the
  first line. A short question keeps one line. The source variable and kind
  columns keep their width and wrap the same way.

Every column, question and label in here is invented. No model call and no
network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import proposal_review as review  # noqa: E402

LONG_QUESTION = ("Is [NAME] currently attending school, college or any other "
                 "educational institution?")
SHORT_QUESTION = "Age?"


def source_proposal(text, *, sources=None, page=7):
    """An invented proposal with one question bound to one column."""
    return {
        "variable": "school",
        "questions": [{"id": "q1", "printed_id": "B5", "page": page,
                       "text_en": text}],
        "sources": sources or [{"id": "s2q5", "kind": "raw_answer"}],
        "bindings": [{"question_id": "q1", "source_ids": ["s2q5"],
                      "status": "matched"}],
    }


class TheSourceTests(unittest.TestCase):
    """SOURCE wraps its cells and cuts nothing."""

    def lines(self, proposal):
        return review._source_lines(proposal, Path("."))

    def test_a_long_question_wraps_with_no_cut(self):
        lines = self.lines(source_proposal(LONG_QUESTION))
        self.assertEqual([
            "source variable kind            question                            page",
            's2q5            raw answer      B5 "Is [NAME] currently attending   7',
            "                                school, college or any other",
            '                                educational institution?"',
        ], lines)
        self.assertFalse(any("..." in line for line in lines), lines)
        # The whole question shows, in the question column only.
        pieces = [line[32:].rstrip() for line in lines[1:]]
        pieces[0] = pieces[0][:35].rstrip()
        self.assertEqual(f'B5 "{LONG_QUESTION}"', " ".join(pieces))
        self.assertTrue(all(len(piece) <= 35 for piece in pieces), pieces)
        # The page is on the first line of the row and on no other line.
        self.assertTrue(lines[1].endswith(" 7"), lines[1])
        self.assertFalse(any(line.endswith("7") for line in lines[2:]), lines)

    def test_a_short_question_keeps_one_line(self):
        lines = self.lines(source_proposal(SHORT_QUESTION, page=3))
        cell = 'B5 "Age?"'
        self.assertEqual([
            "source variable kind            question                            page",
            f"{'s2q5':<16}{'raw answer':<16}{cell:<36}3",
        ], lines)
        # A question of exactly 35 characters keeps one line too.
        exact = "x" * (35 - len('B5 ""'))
        lines = self.lines(source_proposal(exact))
        self.assertEqual(2, len(lines), lines)
        self.assertEqual(f'B5 "{exact}" 7', lines[1][32:])

    def test_a_long_kind_and_name_wrap_in_their_columns(self):
        sources = [{"id": "s2q5", "kind": "raw_answer"},
                   {"id": "G5_Type_of_employment_sought",
                    "kind": "provided_classification"}]
        lines = self.lines(source_proposal(SHORT_QUESTION, sources=sources))
        self.assertEqual([
            f"{'G5_Type_of_':<16}{'provided':<16}"
            f"{'(not asked: NSO-derived)':<36}-",
            f"{'employment_':<16}classification",
            "sought",
        ], lines[2:])
        self.assertFalse(any("..." in line for line in lines), lines)
        # The other direction: the columns keep their width of 16.
        self.assertEqual("s2q5            raw answer      B5", lines[1][:34])

    def test_an_approved_gld_row_keeps_its_line(self):
        proposal = source_proposal(SHORT_QUESTION)
        proposal["construction"] = {"detail_variable": "educat7",
                                    "key_variable": "hhid"}
        lines = self.lines(proposal)
        self.assertEqual([f"{'educat7':<16}{'approved GLD':<16}{'-':<36}-",
                          f"{'hhid':<16}{'approved GLD':<16}{'-':<36}-"],
                         lines[2:])


if __name__ == "__main__":
    unittest.main()
