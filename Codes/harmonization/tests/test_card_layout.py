"""The layout of a card (build B4b, items 20 to 24).

Added (2026-10-01, B4b items 20 to 24). The owner's words, 2026-10-01:

* Item 22: "magenta!". The block labels are magenta in the styled screen.
  CHANGED (2026-10-02, blue labels): the labels are the blue of the title
  box and the verdict rule (ANSI 36). Owner, 2026-10-02: "no i like the
  blue".
* Item 23: "maybe no need lines between rows, just line between WHAT
  SOURCE, etc... UNIVERSE LOGIC just to separate them? I think white space
  is enough to separate the rows". A thin rule separates two blocks.
* Item 20: "maybe here we could put the label in parentheses like wklw
  (label)". "codes used" names each column with its variable label.
* Item 21: "i think the interpretation column is not complete. its
  truncated". The interpretation shows its whole text.
* Item 24: "can we just show as many lines". The questionnaire chain shows
  its whole text.

The cards are the invented cards of test_variable_card.py,
test_proposal_review.py, test_automatic_variables.py and
test_chain_and_separator.py, by module import. Every label and text is
invented. No model call and no network call happen. Each rule is tested in
both directions.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_cards  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import test_automatic_variables as auto  # noqa: E402
import test_chain_and_separator as chain_tests  # noqa: E402
import test_proposal_review as lstatus_cards  # noqa: E402
import test_schema_catalog as catalog_tests  # noqa: E402
import test_variable_card as variable_cards  # noqa: E402
import theme  # noqa: E402

LABELS = ("WHAT", "SOURCE", "UNIVERSE", "LOGIC", "MAP", "NUMBERS", "NOTES")
ESCAPE = re.compile(r"\x1b\[\d+m")
MAGENTA = "\x1b[35m"
CYAN = "\x1b[36m"
STYLED_RULE = "  \x1b[2m" + "─" * review.BLOCK_RULE_WIDTH + "\x1b[0m"
PLAIN_RULE = "-" * review.BLOCK_RULE_WIDTH


def theme_env() -> dict[str, str]:
    held = {key: value for key, value in os.environ.items()
            if key not in ("GLD_PLAIN", "GLD_THEME")}
    held["GLD_GLYPHS"] = "unicode"
    return held


def say_screen():
    lines: list[str] = []
    return plan_page.Screen(say=lines.append, ask=lambda _prompt: None), lines


def render(card, *, styled: bool) -> list[str]:
    """The lines of one card in the styled or the say form. ``card`` takes
    the screen."""
    if not styled:
        shown, lines = say_screen()
        card(shown)
        return lines
    with mock.patch.dict(os.environ, theme_env(), clear=True):
        stream = fx.Capture(tty=True)
        shown = plan_page.Screen(stream=stream, ask=lambda _prompt: None)
        assert shown.styled
        card(shown)
    return stream.getvalue().split("\n")


def plain_label(line: str) -> str | None:
    text = ESCAPE.sub("", line).strip()
    word = text.split(" ", 1)[0] if text else ""
    return word if word in LABELS else None


def label_lines(lines):
    return [index for index, line in enumerate(lines) if plain_label(line)]


def rule_lines(lines, rule):
    return [index for index, line in enumerate(lines) if line == rule]


class Cards:
    """The invented cards, each one as a function of the screen."""

    def __init__(self, test: unittest.TestCase) -> None:
        variable_case = variable_cards.VariableCardTests(
            methodName="test_a_copy_shows_one_line")
        variable_case.setUp()
        test.addCleanup(variable_case.doCleanups)
        self.variable_case = variable_case
        lstatus_case = lstatus_cards.ProposalReviewTests(
            methodName="test_pass_screen_prints_result_and_saves_approval")
        lstatus_case.setUp()
        test.addCleanup(lstatus_case.tearDown)
        self.lstatus_case = lstatus_case

    def variable(self):
        root = self.variable_case.attempt(geo.subnatid1_recode(), name="v-1")
        return lambda shown: review.render_review(shown, root)

    def unresolved(self):
        root = self.variable_case.attempt(catalog_tests.unresolved("urban"),
                                          name="n-1")
        return lambda shown: review.render_review(shown, root)

    def lstatus(self):
        root = self.lstatus_case.root
        review.persist_checked_attempt(root, self.lstatus_case.checked("pass"))
        return lambda shown: review.render_review(shown, root)


class TheBlueLabelTests(unittest.TestCase):
    """Item 22, tests 1, 2, 3 and 7.

    CHANGED (2026-10-02, blue labels): the class was TheMagentaLabelTests, and
    its first test asserted MAGENTA before each label and no CYAN before WHAT.
    The labels are now the blue of the title box and the verdict rule
    (theme.box and theme.rule, ANSI 36), so the test asserts CYAN before each
    label and no MAGENTA anywhere on the card. Owner, 2026-10-02: "Change the
    color -- i dont think we used magenta for that i the harmonization
    consople? i think we used blue or something?", then "no i like the
    blue"."""

    def setUp(self):
        self.cards = Cards(self)

    def test_a_styled_variable_card_paints_each_label_blue(self):
        lines = render(self.cards.variable(), styled=True)
        labels = label_lines(lines)
        self.assertGreaterEqual(len(labels), 4)
        for index in labels:
            label = plain_label(lines[index])
            self.assertTrue(lines[index].startswith("  " + CYAN + label),
                            repr(lines[index]))
        self.assertFalse(any(MAGENTA in line for line in lines))
        # The same blue as the title box and the verdict rule.
        self.assertTrue(theme.box("x").startswith(CYAN))
        self.assertTrue(theme.rule("").startswith(CYAN))
        # The next lines of a block paint their empty label column too.
        # CHANGED (2026-10-02, card cuts): the test read the second line of
        # WHAT. WHAT of a proposed card has one line now, because the
        # "proposal: proposed" line is gone (owner, 2026-10-02: "Yes to the
        # four options in screen report"), so the test reads the second line
        # of SOURCE, the block of the source rows.
        source = next(index for index in labels
                      if plain_label(lines[index]) == "SOURCE")
        self.assertTrue(lines[source + 1].startswith("  " + CYAN + " " * 11))

    def test_the_column_names_of_codes_used_stay_cyan(self):
        lines = render(self.cards.lstatus(), styled=True)
        self.assertTrue(any(CYAN + "q1" in line for line in lines), lines)
        self.assertFalse(any(MAGENTA + "q1" in line for line in lines))

    def test_the_plain_and_say_forms_have_no_escape_code(self):
        for name in ("variable", "lstatus"):
            with self.subTest(card=name):
                lines = render(getattr(self.cards, name)(), styled=False)
                self.assertFalse(any("\x1b" in line for line in lines))
                self.assertTrue(any(line.startswith("WHAT       ")
                                    for line in lines))
        stream = fx.Capture(tty=False)
        plain = plan_page.Screen(stream=stream, plain=True,
                                 clock=lambda: fx.CLOCK, ask=lambda _p: None)
        self.cards.variable()(plain)
        self.assertNotIn("\x1b", stream.getvalue())

    def test_paint_has_no_magenta(self):
        # CHANGED (2026-10-02, blue labels): the test was test_paint_has_magenta
        # and asserted "\x1b[35mx\x1b[0m" for paint("m", "x"). The labels
        # were the only user of "m", so the theme has no "m" now, and "m"
        # leaves the text as it is. Owner, 2026-10-02: "no i like the blue".
        self.assertEqual("x", theme.paint("m", "x"))
        self.assertNotIn("m", theme.COLORS)
        self.assertEqual("\x1b[36mx\x1b[0m", theme.paint("c", "x"))
        # The other direction: an unknown color still leaves the text.
        self.assertEqual("x", theme.paint("unknown", "x"))


class TheBlockRuleTests(unittest.TestCase):
    """Item 23, tests 4, 5 and 6."""

    def setUp(self):
        self.cards = Cards(self)

    def assert_rules(self, lines, rule):
        labels = label_lines(lines)
        rules = rule_lines(lines, rule)
        self.assertEqual(plain_label(lines[labels[0]]), "WHAT")
        self.assertEqual(len(labels) - 1, len(rules), lines)
        # CHANGED (2026-11-04, card spacing): one blank line comes after each
        # rule, and the label follows it. The label was the line after the
        # rule. Owner, 2026-11-04: "Need more white space in that card. Its
        # all packed text."
        for index in rules:
            self.assertEqual("", lines[index + 1], lines)
            self.assertIsNotNone(plain_label(lines[index + 2]), lines[index + 2])
        # No rule between the box and WHAT: a blank line.
        self.assertEqual("", lines[labels[0] - 1])
        return labels, rules

    def test_each_block_but_what_starts_with_the_rule(self):
        for name in ("variable", "lstatus", "unresolved"):
            with self.subTest(card=name, form="styled"):
                self.assert_rules(render(getattr(self.cards, name)(), styled=True),
                                  STYLED_RULE)
            with self.subTest(card=name, form="say"):
                self.assert_rules(render(getattr(self.cards, name)(), styled=False),
                                  PLAIN_RULE)

    def test_every_code_card_has_its_rules(self):
        case = auto.AutomaticCardTests(
            methodName="test_the_card_is_computed_by_code_and_has_no_spawn_key")
        case.setUp()
        self.addCleanup(case.doCleanups)
        _result, lines = case.step(auto.approved(), "k")
        self.assert_rules(lines[:lines.index(next(
            line for line in lines if line.startswith("educat5 >")))], PLAIN_RULE)
        waits = code_cards.ParentState(name="educat7", decision="skipped",
                                       attempt="parent-attempt-2")
        _result, lines = case.step(waits, "k")
        self.assert_rules(lines, PLAIN_RULE)
        records = [(name, Path("unused"), {
            "survey_id": "TST_2024_LFS",
            "construction": {"value": value, "context_basis": "an invented basis",
                             "parts": [{"source_id": "hh_no", "role": "household",
                                        "width": 3}]}},
            {"summary": {"form": "numbers", "total_rows": 4, "missing_rows": 0,
                         "distinct_values": 1}},
            {"status": "pass", "report": {"findings": []}})
            for name, value in (("year", 2024), ("survname", "LFS"))]
        shown, lines = say_screen()
        code_cards.render_constants_card(shown, records)
        self.assert_rules(lines, PLAIN_RULE)
        keys = [("hhid", *records[0][1:])]
        shown, lines = say_screen()
        code_cards.render_keys_card(shown, keys)
        self.assert_rules(lines, PLAIN_RULE)

    def test_the_rows_inside_a_block_keep_their_blank_lines(self):
        lines = render(self.cards.lstatus(), styled=False)
        labels = label_lines(lines)
        logic = next(index for index in labels if plain_label(lines[index]) == "LOGIC")
        end = next(index for index in labels if index > logic)
        # CHANGED (2026-11-04, card spacing): the next block starts with a
        # blank line, its rule and one more blank line, so the rule is 2
        # lines before the next label. It was the line before the label.
        block = lines[logic:end - 2]
        # The blank line between two rows of each table and between two
        # columns of "codes used" is the empty label column, never a rule.
        self.assertGreaterEqual(block.count(" " * review.CARD_LABEL), 4, block)
        self.assertFalse(any(line == PLAIN_RULE for line in block))
        self.assertEqual([PLAIN_RULE, ""], lines[end - 2:end])

    def test_a_card_with_one_block_has_no_rule(self):
        shown, lines = say_screen()
        review._block(shown, "WHAT", ["an invented line"])
        self.assertEqual(["", "WHAT       an invented line"], lines)


class TheWholeLogicTests(unittest.TestCase):
    """Items 20, 21 and 24, tests 1 to 4 of section 3.3.4."""

    def setUp(self):
        self.case = lstatus_cards.ProposalReviewTests(
            methodName="test_pass_screen_prints_result_and_saves_approval")
        self.case.setUp()
        self.addCleanup(self.case.tearDown)
        self.shown, _lines = say_screen()

    def legend(self, payload_columns):
        held = None if payload_columns is None else (
            {"columns": payload_columns}, Path("shared-section.json"))
        with mock.patch.object(review, "_shared_payload", return_value=held):
            return review._codes_lines(self.shown, self.case.proposal,
                                       [("q1", 1), ("q2", 1)], self.case.root)

    def test_the_column_line_names_its_variable_label(self):
        lines = self.legend([
            {"variable": "q1", "variable_label": "Worked last week"},
            {"variable": "q2", "variable_label": ""}])
        self.assertIn("q1 (Worked last week)", lines)
        self.assertIn("q2", lines)
        # The other direction: with no shared payload the names stand alone.
        lines = self.legend(None)
        self.assertIn("q1", lines)
        self.assertIn("q2", lines)
        self.assertFalse(any("(" in line and line.startswith("q") for line in lines))

    def test_a_long_label_wraps_inside_the_parentheses(self):
        # CHANGED (2026-10-08, card no cuts): the test was
        # test_a_long_label_is_cut_inside_the_parentheses, and it asserted
        # that the line ends with "...)". Now the label wraps at its words
        # and its next lines start under the label. Owner, 2026-10-08: "we
        # don't like trunctation.... dont put ...".
        long_label = ("An invented variable label " * 5)[:120].strip()
        lines = self.legend([{"variable": "q1", "variable_label": long_label}])
        start = next(index for index, line in enumerate(lines)
                     if line.startswith("q1 ("))
        end = next(index for index in range(start, len(lines))
                   if lines[index].endswith(")"))
        self.assertGreater(end, start)
        head = lines[start:end + 1]
        self.assertEqual(f"q1 ({long_label})",
                         " ".join(line.strip() for line in head))
        self.assertTrue(all(line.startswith(" " * 4) for line in head[1:]), head)
        self.assertFalse(any("..." in line for line in lines), lines)
        self.assertTrue(all(len(line) <= 75 for line in head), head)
        # The other direction: a short label is whole.
        lines = self.legend([{"variable": "q1", "variable_label": "Short label"}])
        self.assertIn("q1 (Short label)", lines)

    def test_the_interpretation_shows_whole(self):
        proposal = self.case.proposal
        route = proposal["construction"]["routes"][0]
        explanation = " ".join(f"invented{number}" for number in range(44))
        self.assertGreater(len(explanation), 400)
        route["explanation"] = explanation
        route["substitutes"] = [{"kind": "provided", "source_ids": ["q1"]}]
        lines = review._logic_lines(self.shown, proposal["construction"], proposal)
        # CHANGED (2026-10-26, screen layout): the data part has the layout
        # of the LOGIC mockup: the GLD value first, then the words of the
        # agent under it, wrapped under their first letter, then the
        # condition as a bullet. It was a table with the column
        # "interpretation" of 30 columns. A line has at most 84 columns now.
        start = lines.index("1   lstatus = 1")
        end = lines.index("      * q1 == 1 & q2 == 1", start)
        words = [line.strip() for line in lines[start + 1:end]]
        self.assertTrue(all(line.startswith(" " * review.ROUTE_TEXT)
                            for line in lines[start + 1:end]))
        self.assertEqual("provided: q1. " + explanation, " ".join(words))
        self.assertFalse(any(line.rstrip().endswith("...") for line in lines))
        self.assertTrue(all(len(line) <= review.LOGIC_WIDTH for line in lines))

    def test_a_short_interpretation_keeps_its_lines(self):
        # The other direction: the fixture's short explanation gives the
        # same line as before B4b.
        proposal = self.case.proposal
        lines = review._logic_lines(self.shown, proposal["construction"], proposal)
        # CHANGED (2026-10-26, screen layout): the route of the data part in
        # the layout of the LOGIC mockup. It was the table row "1  q1 == 1 &
        # q2 == 1   One synthetic employment   lstatus == 1".
        start = lines.index("1   lstatus = 1")
        self.assertEqual(["1   lstatus = 1",
                          "    One synthetic employment path requiring work and "
                          "market orientation.",
                          "      * q1 == 1 & q2 == 1"], lines[start:start + 3])

    def test_a_long_chain_shows_whole(self):
        chain = chain_tests.ChainTests(methodName="test_a_long_chain_shows_whole")
        chain.setUp()
        long_options = [{"code": code,
                         "text_en": f"A long printed answer number {code}"}
                        for code in range(1, 9)]
        chain.proposal["questions"].append({**chain_tests.Q3,
                                            "options": long_options})
        lines = chain.lines({"all": [
            chain_tests.eq("Q1", 1), chain_tests.eq("Q2", 1),
            {"input": {"question_id": "Q3"}, "operator": "in",
             "value": list(range(1, 9))}]})
        # CHANGED (2026-10-26, screen layout): the route has its own lines
        # after a blank line, and each answer of the last question is one sub
        # bullet (the LOGIC mockup). It was one table row.
        start = lines.index("1   employed (1)")
        row = lines[start:lines.index("", start)]
        self.assertGreater(len(row), 4)
        self.assertFalse(any(line.endswith("...") for line in row))
        for code in range(1, 9):
            self.assertIn(f"          - A long printed answer number {code}", row)
        self.assertFalse(hasattr(review, "CHAIN_LINE_LIMIT"))


if __name__ == "__main__":
    unittest.main()
