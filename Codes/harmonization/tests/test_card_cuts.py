"""One fact a line and the card cuts (2026-10-02).

Added (2026-10-02, items 3 and 4 of the card titles brief). The owner's
words, 2026-10-02: "Card universe line two lines yes" and "Yes to the four
options in screen report" (option C6, the card cuts of the screens
brainstorm, section 6).

* Item 3: the universe line of NUMBERS is two fact lines, "universe
  everyone" and "people asked   121,665". No other card line inside a block
  joins two facts with " · ". The title box keeps its " · ".
* Item 4: SOURCE has no questionnaire rows, WHAT has no "proposal:
  proposed" line ("proposal: partial" stays), and a card whose universe is
  everyone has no zero lines for "not asked".

The cards are the invented cards of test_card_layout.py and
test_chain_and_separator.py. Every column, file and count in here is
invented. No model call and no network call happen. Each rule is tested in
both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import test_card_layout as layout  # noqa: E402
import test_chain_and_separator as chain_tests  # noqa: E402

ESCAPE = re.compile(r"\x1b\[\d+m")
# A line of a title box: the box border characters of the styled form, or
# the plain title lines of the say form.
BOX = re.compile(r"^[╔║╚+|]")
FACT = re.compile(r"^(?P<name>\S.{0,13}?) +(?P<value>\S.*)$")


def plain(lines):
    return [ESCAPE.sub("", line) for line in lines]


def block_lines(lines):
    """The lines of the card blocks: every line but a title box line."""
    return [line for line in plain(lines) if not BOX.match(line.strip())]


class TheOneFactTests(unittest.TestCase):
    """Item 3: one fact a line."""

    def setUp(self):
        self.cards = layout.Cards(self)

    def test_the_universe_is_two_fact_lines(self):
        lines = layout.render(self.cards.variable(), styled=False)
        start = lines.index("NUMBERS    universe       everyone")
        self.assertEqual(" " * review.CARD_LABEL + "people asked   5",
                         lines[start + 1])
        # Each value starts in the fact column of 15.
        for line in lines[start:start + 2]:
            self.assertEqual(" ", line[review.CARD_LABEL + review.FACT_WIDTH - 1])
            self.assertNotEqual(" ", line[review.CARD_LABEL + review.FACT_WIDTH])
        # The other direction: the old joined line is gone.
        self.assertFalse(any("universe:" in line for line in lines), lines)
        self.assertFalse(any("people asked" in line and "universe" in line
                             for line in lines))

    def test_no_block_line_joins_two_facts_with_a_dot(self):
        for name in ("variable", "unresolved", "lstatus"):
            with self.subTest(card=name):
                lines = layout.render(getattr(self.cards, name)(), styled=True)
                blocks = block_lines(lines)
                self.assertTrue(any(line.strip().startswith("WHAT") for line in blocks))
                self.assertFalse(any("·" in line for line in blocks),
                                 [line for line in blocks if "·" in line])
                self.assertNotIn("\x1b[2m·", "\n".join(lines))
                # The other direction: the title box keeps its " · ".
                boxes = [line for line in plain(lines) if BOX.match(line.strip())]
                self.assertTrue(any(" · " in line for line in boxes), boxes)

    def test_the_comparison_gives_one_fact_a_line(self):
        case = chain_tests.SeparatorTests(
            methodName="test_the_comparison_line_keeps_its_escape_bytes")
        case.setUp()
        self.addCleanup(case.doCleanups)
        for styled in (True, False):
            with self.subTest(styled=styled):
                lines = plain(case.numbers(styled, case.comparison_checker(3)))
                start = lines.index("compared with  emp, unemp, olf")
                self.assertEqual(["agree          70,813", "disagree       3",
                                  "  employed     3", "  unemployed   0",
                                  "  outside      0", "  missing      0"],
                                 lines[start + 1:start + 7])
                self.assertFalse(any("·" in line for line in lines))
                # The other direction: every count of the finding shows.
                text = "\n".join(lines)
                for count in ("70,813", "3"):
                    self.assertIn(count, text)

    def test_the_recall_period_has_its_own_line(self):
        # CHANGED (2026-10-04, lstatus fix A3, F25): the lstatus card has no
        # UNIVERSE block, so the test reads its three facts where they are
        # now. The universe is the universe fact of NUMBERS
        # (_scope_words: "column Age >= 15"), the recall period is the first
        # fact of LOGIC (_recall_lines: "recall period  Employment: ...", it
        # was "recall period: Employment: ..." in UNIVERSE), and the
        # labor-age rule is a fact of NUMBERS (_labor_age_lines, it was the
        # mark line "labor-age rule applied: 0 rows set to missing"). The
        # checks of before stay: one fact a line, no " · ", the fold within
        # the card, and no line with no recall period. Owner, 2026-10-04:
        # "yes" to "remove the UNIVERSE block".
        screen = plan_page.Screen(say=lambda _line: None)
        proposal = {"scope": {
            "applies_if": {"input": {"source_id": "Age"}, "operator": "ge",
                           "value": 15},
            "row_unit": "person",
            "reference_period": "Employment: the last 7 days. Job search: the "
                                "last 4 weeks. Availability: the next two "
                                "weeks after the interview week."}}
        self.assertEqual("column Age >= 15", review._scope_words(proposal))
        lines = review._recall_lines(proposal)
        self.assertTrue(lines[0].startswith("recall period  Employment:"))
        self.assertEqual("", lines[-1])
        self.assertFalse(any("·" in line or ", recall period" in line for line in lines))
        # The recall period folds within the card.
        self.assertGreater(len(lines), 2)
        self.assertTrue(all(len(line) <= review.LINE_LIMIT - review.CARD_LABEL - 4
                            for line in lines))
        rule = review._labor_age_lines(screen, proposal, {"status": "applied",
                                                          "rows_set_missing": 0})
        self.assertEqual(["labor-age rule missing when approved age < "
                          "minlaborage or blank: 0 people"], rule)
        # The other direction: no recall period gives no recall line, and a
        # pending rule keeps its flag.
        del proposal["scope"]["reference_period"]
        self.assertEqual([], review._recall_lines(proposal))
        pending = review._labor_age_lines(screen, proposal, {
            "status": "pending_dependencies", "rows_set_missing": 0})
        self.assertEqual(1, len(pending))
        self.assertTrue(pending[0].endswith(review.LABOR_AGE_PENDING))
        # The scope always keeps "everyone".
        proposal["scope"]["applies_if"] = {"always": True}
        self.assertIsNone(review._scope_words(proposal))

    def test_the_statistics_are_one_a_line(self):
        lines = review._stats_lines({"mean": 12.5, "median": 10, "min": 0,
                                     "max": 99, "sd": 3.25})
        self.assertEqual(["mean           12.50", "median         10",
                          "min            0", "max            99",
                          "SD             3.25"], lines)
        for line in lines:
            self.assertRegex(line, FACT)
        # The other direction: a missing statistic still has its line.
        self.assertEqual("median         -", review._stats_lines({})[1])


class TheCardCutTests(unittest.TestCase):
    """Item 4: the card cuts of option C6."""

    def setUp(self):
        self.cards = layout.Cards(self)

    def test_source_has_no_questionnaire_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "a" / "b" / "c" / "attempt"
            root.mkdir(parents=True)
            (root / "task.json").write_text(json.dumps(
                {"shared_payload": {"ref": "payload.json"}}), encoding="utf-8")
            (Path(folder) / "payload.json").write_text(json.dumps(
                {"questionnaires": {"documents": [
                    {"id": "d1", "ref": "Doc/Labor Form.pdf"},
                    {"id": "d2", "ref": "Doc/Household Form.pdf"}]}}),
                encoding="utf-8")
            proposal = geo.urban_recode()
            lines = review._source_lines(proposal, root)
            self.assertFalse(any(line.startswith("questionnaire") for line in lines),
                             lines)
            self.assertNotIn("Labor Form.pdf", "\n".join(lines))
            # The other direction: the source rows stay, and the card still
            # reads the payload for the label source of a recode row.
            self.assertTrue(lines[0].startswith("source variable"))
            self.assertTrue(any(line.startswith("Urban_Rural") for line in lines),
                            lines)
            self.assertEqual({"d1": "Labor Form.pdf", "d2": "Household Form.pdf"},
                             review._document_files(root))

    def test_a_proposed_card_has_no_proposal_line(self):
        self.assertEqual([], review.proposal_lines({"status": "proposed"}))
        self.assertEqual(["computed by code"],
                         review.proposal_lines({"status": "proposed"}, by_code=True))
        lines = layout.render(self.cards.variable(), styled=False)
        self.assertFalse(any("proposal: proposed" in line for line in lines))
        what = next(index for index, line in enumerate(lines)
                    if line.startswith("WHAT "))
        # WHAT holds only the variable line, and the rule of SOURCE follows.
        # CHANGED (2026-10-26, screen layout): one blank line comes before
        # the rule of each block. Owner, 2026-10-26: "I want the outputs in
        # the screen to have some white space".
        self.assertEqual("", lines[what + 1])
        self.assertEqual(layout.PLAIN_RULE, lines[what + 2])

    def test_a_partial_and_an_unresolved_card_keep_their_line(self):
        self.assertEqual(["proposal: partial"],
                         review.proposal_lines({"status": "partial"}))
        self.assertEqual(["proposal: partial, computed by code"],
                         review.proposal_lines({"status": "partial"}, by_code=True))
        self.assertEqual(["proposal: unknown"], review.proposal_lines({}))
        lstatus = layout.render(self.cards.lstatus(), styled=False)
        self.assertIn(" " * review.CARD_LABEL + "proposal: partial", lstatus)
        unresolved = layout.render(self.cards.unresolved(), styled=False)
        self.assertIn(" " * review.CARD_LABEL + "proposal: unresolved", unresolved)

    def test_everyone_with_zero_counts_has_no_not_asked_lines(self):
        lines = layout.render(self.cards.variable(), styled=False)
        text = "\n".join(lines)
        self.assertNotIn(review._NOT_ASKED, text)
        self.assertNotIn(review._ANSWERED_WORDS, text)
        self.assertFalse(any(re.fullmatch(r" {11}-{20,}", line) for line in lines))
        # The other direction: the counts inside the universe all stay, and
        # the lstatus card, whose answered-anyway count is "not counted",
        # keeps the lines.
        self.assertRegex(text, r"\n {11}Blank +\d+ +\d+\.\d%")
        lstatus = "\n".join(layout.render(self.cards.lstatus(), styled=False))
        self.assertIn(review._NOT_ASKED, lstatus)
        self.assertIn("of which answered anyway   not counted", lstatus)


if __name__ == "__main__":
    unittest.main()
