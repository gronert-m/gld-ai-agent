"""The questionnaire chain shows the logic that the model wrote, and a
styled separator keeps its escape byte.

Added (2026-09-30, fix 5). The owner asked for "the chain of questions that
lead to a conclusion" (2026-09-29). On the GEO simulation of 2026-09-30 the
card added the skip rule of every question to each chain: a chain had about
40 lines and contradictions such as "A1 = No -> A1 = Yes or ...". Route 1
showed "not stated", because an any held a nested group. The comparison line
of NUMBERS showed "[2m· [0m", because the fold cleaned the escape byte of a
dim separator. The G1 and G10 records below come from the GEO proposal. The
other values are invented synthetic cases, not survey data.

CHANGED (2026-10-01, B4b item 24): fix 5 cut a chain at 4 lines. Build B4b
removes that cut, so a chain shows whole, folded over as many lines as it
needs. Owner, 2026-10-01: "the logic in the questionnaire is not complete
because the characters are also truncated... can we just show as many
lines". The test of the long chain now asserts the whole chain.

CHANGED (2026-10-02, one fact a line): no card line joins two facts with a
dim separator now. The universe line is two fact lines, and the comparison
gives the names, agree, disagree and each group on its own line. Owner,
2026-10-02: "Card universe line two lines yes". The three separator tests
now assert that no card line holds a dim separator or loses an escape byte,
that each count still shows, and that a separator glyph in a column name
keeps its form.
"""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import proposal_review as review  # noqa: E402
import test_proposal_review as review_tests  # noqa: E402
from test_route_table_and_code import CardFixture  # noqa: E402

# A color code that lost its escape byte, for example "[2m".
ORPHAN = re.compile(r"(?<!\x1b)\[\d+m")
ESCAPE = re.compile(r"\x1b\[\d+m")
DIM_SEP = "\x1b[2m·\x1b[0m"

G1 = {"id": "G1", "printed_id": "G1", "page": 15, "text_en": (
    "Did you try to find any paid job or start your own business during the "
    "last 4 weeks? For Interviewer! Read all answers."),
    "options": [{"code": 1, "text_en": "Yes"},
                {"code": 2, "text_en": "No, because I have already found a job"},
                {"code": 3, "text_en": "No"}],
    "applies_if": {"any": [
        {"input": {"question_id": "A5"}, "operator": "eq", "value": 2},
        {"input": {"question_id": "A6"}, "operator": "eq", "value": 12},
        {"input": {"question_id": "A7"}, "operator": "eq", "value": 2},
        {"input": {"question_id": "A9"}, "operator": "eq", "value": 2}]}}
G10 = {"id": "G10", "printed_id": "G10", "page": 16, "text_en": (
    "If it depends on you, can you start working within the next two weeks?"),
    "options": [{"code": 1, "text_en": "Yes"}, {"code": 2, "text_en": "No"}],
    "applies_if": {"input": {"question_id": "G1"}, "operator": "in",
                   "value": [1, 2, 3]}}
# A synthetic A5 with a rule, so that the old card had a rule to follow.
A5 = {"id": "A5", "printed_id": "A5", "page": 3, "text_en": (
    "Did you have any job or own business from which you were absent?"),
    "options": [{"code": 1, "text_en": "Yes"}, {"code": 2, "text_en": "No"}],
    "applies_if": {"always": True}}
Q3 = {"id": "Q3", "printed_id": "Q3", "page": 2,
      "text_en": "Did you look for work in the last four weeks?",
      "options": [{"code": 1, "text_en": "Yes"}, {"code": 2, "text_en": "No"}],
      "applies_if": {"input": {"question_id": "Q1"}, "operator": "eq", "value": 2}}


def eq(question, value):
    return {"input": {"question_id": question}, "operator": "eq", "value": value}


# CHANGED (2026-10-26, screen layout): HEADER and chains() are gone. They
# read the table of the questionnaire part, which the LOGIC layout of the
# approved mockup replaced. The tests compare the lines of the new layout.


class ChainTests(unittest.TestCase):
    """Fix A: the chain is the route's questionnaire_when."""

    def setUp(self):
        self.proposal = json.loads(review_tests.FIXTURE.read_text(encoding="utf-8"))
        self.screen, _ = review_tests.ProposalReviewTests.screen()

    def lines(self, *logic, value=1):
        routes = self.proposal["construction"]["routes"]
        self.proposal["construction"]["routes"] = [
            {**routes[0], "questionnaire_when": when, "assign": {
                "variable": "lstatus", "value": value}} for when in logic]
        return review._question_lines(self.screen, self.proposal["construction"],
                                      self.proposal)

    def test_the_geo_route_2_gives_one_short_chain(self):
        # CHANGED (2026-10-26, screen layout): the LOGIC layout of the
        # approved mockup. The result comes first, in bold, on the line of
        # the route number; "then" takes the place of the arrow; a wrapped
        # line starts under the text of its bullet; and the first mention of
        # a question keeps its whole wording, with no "..." (the screen rule
        # S6). It was a table with the column "conclusion" and the wording
        # cut at 40 characters. Owner, 2026-10-26: "use bullet points or
        # whatever ... and add white space".
        self.proposal["questions"] += [A5, G1, G10]
        lines = self.lines({"all": [eq("G1", 1), eq("G10", 1)]}, value=2)
        # CHANGED (2026-11-04, card spacing): the route wraps at 72 columns
        # (review.LOGIC_WIDTH, was 84), so it takes 4 lines in place of 3.
        # The words are the same. Owner, 2026-11-04: "Need more white space
        # in that card. Its all packed text."
        self.assertEqual([
            "questionnaire",
            "",
            "1   unemployed (2)",
            '      * G1 "Did you try to find any paid job or start your own business',
            '        during the last 4 weeks? For Interviewer! Read all answers." =',
            '        Yes, then G10 "If it depends on you, can you start working',
            '        within the next two weeks?" = Yes',
            "",
            "otherwise   no labor status",
        ], lines)

    def test_no_chain_repeats_a_question_rule(self):
        # G10 is asked after G1, and G1 after A5. Q3 is asked after Q1 = No.
        self.proposal["questions"] += [A5, G1, G10, Q3]
        self.proposal["questions"][1]["applies_if"] = eq("Q1", 1)
        text = "\n".join(self.lines({"all": [eq("G10", 2)]}, eq("Q3", 1),
                                    eq("Q2", 2)))
        self.assertNotIn("G1 ", text)
        self.assertNotIn("A5", text)
        self.assertNotIn("Q1", text)
        self.assertNotIn("->", text)

    def test_a_nested_group_prints_with_parentheses(self):
        self.proposal["questions"].append(Q3)
        lines = self.lines(
            {"any": [{"all": [eq("Q2", 1), {"any": [eq("Q1", 1), eq("Q3", 1)]}]},
                     eq("Q3", 2)]},
            {"all": [{"all": [eq("Q2", 2)]}, {"any": [eq("Q1", 1), eq("Q1", 2)]}]})
        # CHANGED (2026-10-26, screen layout): each "or" alternative at the
        # top is its own bullet, and "then" takes the place of the arrow, so
        # the outer parentheses go. The words do not change. It was one
        # chain text for each route.
        # CHANGED (2026-11-04, card spacing): the route wraps at 72 columns
        # (review.LOGIC_WIDTH, was 84), so the wrap points move. The words
        # are the same. Owner, 2026-11-04: "Need more white space in that
        # card. Its all packed text."
        self.assertEqual([
            "questionnaire", "", "1   employed (1)",
            '      * (Q1 "Did you work on your farm for at least one hour?" = Yes or',
            '        Q3 "Did you look for work in the last four weeks?" = Yes), then',
            '        Q2 "Was production mainly for sale?" = Yes',
            "      * or Q3 = No", "", "2   employed (1)",
            # An all inside an all joins its parent. One question with two
            # answers is one group: "Q1 = Yes or No".
            "      * (Q1 = Yes or No), then Q2 = No", "",
            "otherwise   no labor status"], lines)

    def test_a_long_chain_shows_whole(self):
        # CHANGED (2026-10-01, B4b item 24): the test asserted that the row
        # had CHAIN_LINE_LIMIT (4) lines and that its last line ended with
        # " ...". The cut is gone, so the test asserts that the row has more
        # than 4 lines, that no line ends with "...", and that the joined row
        # holds the 8 answer labels. The other assertions stay. Owner,
        # 2026-10-01: "can we just show as many lines". The test asserts more
        # than before.
        long_options = [{"code": code, "text_en": f"A long printed answer number {code}"}
                        for code in range(1, 9)]
        self.proposal["questions"].append({**Q3, "options": long_options})
        lines = self.lines({"all": [
            eq("Q1", 1), eq("Q2", 1),
            {"input": {"question_id": "Q3"}, "operator": "in",
             "value": list(range(1, 9))}]}, eq("Q1", 2))
        # CHANGED (2026-10-26, screen layout): the route has its own lines
        # after a blank line, the result first, and each answer of the last
        # question is one sub bullet. The card adds 13 columns before a line
        # of LOGIC, so a line has at most 84 columns: 97 in all. It was a
        # table row of 75 columns at most.
        start = lines.index("1   employed (1)")
        row = lines[start:lines.index("", start)]
        self.assertGreater(len(row), 4)
        self.assertFalse(any(line.endswith("...") for line in row), row)
        for code in range(1, 9):
            self.assertIn(f"          - A long printed answer number {code}", row)
        self.assertFalse(any("employed" in line for line in row[1:]))
        self.assertTrue(all(len(line) <= review.LOGIC_WIDTH for line in lines))
        self.assertEqual(["2   employed (1)", "      * Q1 = No"],
                         lines[lines.index("2   employed (1)"):][:2])

    def test_an_unresolved_logic_is_not_stated(self):
        unresolved = {"unresolved": True, "reason": "The form is unreadable."}
        lines = self.lines(unresolved, {"all": [eq("Q1", 1), unresolved]},
                           eq("Q1", 1))
        text = "\n".join(lines)
        self.assertEqual(2, text.count("flag not stated"))
        # A route that is not stated does not use the first mention of Q1.
        # CHANGED (2026-10-26, screen layout): the condition is a bullet
        # under the line of its route number (the LOGIC mockup). It was
        # "3  Q1 ..." on the line of the number.
        self.assertIn('3   employed (1)\n      * Q1 "Did you work on your farm', text)


class SeparatorTests(CardFixture, unittest.TestCase):
    """Fix B: a styled line is folded and cleaned first, then colored."""

    RESULT = {"summary": {"total_rows": 70816, "distribution": [],
                          "unexpected_rows": 0}, "diagnostics": {}}

    comparison_checker = review_tests.ProposalReviewTests.comparison_checker

    def numbers(self, styled, checker):
        screen, _ = self.screen()
        screen.styled = styled
        return review._number_lines(screen, self.proposal, self.RESULT, checker)

    def test_the_comparison_line_keeps_its_escape_bytes(self):
        for employed in (0, 11):
            with self.subTest(employed=employed):
                lines = self.numbers(True, self.comparison_checker(employed))
                text = "\n".join(lines)
                self.assertFalse(ORPHAN.search(text), text)
                # CHANGED (2026-10-02, one fact a line): the universe line was
                # one line with one dim separator, and the comparison had 3.
                # Now the universe is two fact lines, the groups have a line
                # each, and no line holds a separator.
                self.assertNotIn(DIM_SEP, text)
                self.assertNotIn("·", text)
                self.assertEqual(["universe       everyone", "people asked   70,816"],
                                 [ESCAPE.sub("", line) for line in lines[:2]])
                shown = ESCAPE.sub("", text)
                # A flagged comparison (11 is above the limit of 10) indents
                # the lines after its marked first line by 2.
                pad = "  " if employed > 10 else ""
                self.assertIn(f"{pad}  employed     {employed}\n{pad}  unemployed   0\n"
                              f"{pad}  outside      0\n{pad}  missing      0", shown)
                # The color codes do not count in the fold width.
                self.assertTrue(all(len(ESCAPE.sub("", line)) <= 88 for line in lines))
                plain = "\n".join(self.numbers(False, self.comparison_checker(employed)))
                self.assertNotIn("\x1b", plain)
                self.assertIn(f"{pad}  employed     {employed}\n{pad}  unemployed   0",
                              plain)

    def test_a_separator_glyph_in_a_column_name_keeps_its_form(self):
        checker = self.comparison_checker()
        checker["report"]["findings"][0]["metrics"]["sources"] = ["emp·a", "unemp"]
        lines = self.numbers(True, checker)
        text = "\n".join(lines)
        self.assertIn("emp·a, unemp", text)
        # CHANGED (2026-10-02, one fact a line): before, the universe line
        # held one dim separator and the comparison 3. No line holds a dim
        # separator now, so the glyph of the column name is the only glyph,
        # and it keeps its form.
        self.assertEqual(1, text.count("·"))
        self.assertNotIn(DIM_SEP, text)

    def test_no_card_line_loses_an_escape_byte(self):
        result = self.checked("review")
        report = dict(result.report)
        report["findings"] = [*report["findings"],
                              *self.comparison_checker()["report"]["findings"]]
        result = dataclasses.replace(
            result, report=report,
            checker_report_revision=review_tests.canonical_revision(report))
        review.persist_checked_attempt(self.root, result)
        styled, lines = self.screen()
        styled.styled = True
        review.render_review(styled, self.root)
        text = "\n".join(lines)
        self.assertIn("compared with", text)
        # CHANGED (2026-10-02, one fact a line): this asserted a dim
        # separator on the card. No card line joins two facts with a
        # separator now, so the card holds none. The escape bytes stay whole.
        self.assertNotIn(DIM_SEP, text)
        self.assertFalse(ORPHAN.search(text), text)
        plain, lines = self.screen()
        review.render_review(plain, self.root)
        self.assertNotIn("\x1b", "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
