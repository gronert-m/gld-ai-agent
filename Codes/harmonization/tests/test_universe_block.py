"""The universe block of NUMBERS on every card (2026-09-30).

The owner approved the universe rule for every card: "Yes thats good, that
should apply for all", and "lets also show asked but outside the universe
and show it under not asked." CARD-RULES.md section 1 holds the rule and
the lstatus block of GEO_2024_LFS. The GEO counts below are the counts of
that block. Every other survey, column and value in here is invented.

CHANGED (2026-10-02, one fact a line and card cuts): the owner's words,
2026-10-02: "Card universe line two lines yes" and "Yes to the four options
in screen report". Two rules changed, and the asserts follow them:
- The universe line "universe: everyone, 58,978 people asked" is two fact
  lines, "universe       everyone" and "people asked   58,978". block()
  returns these head lines as a list, and asked() reads the count from the
  "people asked" line. The CARD-RULES block has one more line, so the GEO
  block test compares 9 lines, and the answered-anyway line is line 9, not
  line 8.
- On a card whose universe is everyone, the line, "not asked" and "of which
  answered anyway" do not show when both counts are zero. block() then
  finds no line. It returns the rows after the head and, as the rest, the
  other lines after the head. test_everyone_shows_both_not_asked_lines_with_zero
  became test_everyone_hides_the_zero_not_asked_lines, and the "copy and
  everyone" test asserts that no not-asked line shows. New tests prove the
  other direction: a count above zero and a scoped universe with zero
  counts keep the lines. The old-result test keeps "not counted".
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import test_variable_card as card_tests  # noqa: E402
from test_schema_catalog import lstatus_routing, source, unresolved  # noqa: E402
from test_variable_executor import copy_proposal, fixed_proposal  # noqa: E402

ESCAPE = re.compile(r"\x1b\[\d+m")
ROW = re.compile(r"^(?P<label>.*?)\s+(?P<count>[\d,]+)\s+(?P<share>\d+\.\d)%$")
CARD_RULES = HERE.parent / "CARD-RULES.md"


def card_rules_block() -> list[str]:
    """The lstatus block of CARD-RULES section 1, without its indent and
    without the NUMBERS label column."""
    lines = CARD_RULES.read_text(encoding="utf-8").splitlines()
    start = next(index for index, line in enumerate(lines)
                 if line.startswith("    NUMBERS    universe "))
    end = next(index for index in range(start, len(lines))
               if "of which answered anyway" in lines[index])
    return [line[4 + review.CARD_LABEL:] for line in lines[start:end + 1]]


def geo_lstatus(scope=True) -> dict:
    """An lstatus proposal with routes and the GEO scope Age >= 15."""
    proposal = lstatus_routing()
    proposal["sources"].append(source("Age"))
    if scope:
        proposal["scope"]["applies_if"] = {
            "input": {"source_id": "Age"}, "operator": "ge", "value": 15}
    return proposal


def lstatus_copy() -> dict:
    """An lstatus copy with no routes and the GEO scope."""
    proposal = geo_lstatus()
    proposal["construction"] = {
        "strategy": "direct_copy", "source_id": "q1",
        "conversion": "lossless_numeric", "evidence_refs": ["e1"],
        "explanation": "Invented."}
    return proposal


def geo_result(answered=0, undecided_routes=0) -> dict:
    """The saved lstatus counts of the GEO run (counts only)."""
    rows = {1: 27351, 2: 4190, 3: 26005, None: 13270}
    labels = {1: "Employed", 2: "Unemployed", 3: "Outside the labor force",
              None: "Missing"}
    # CHANGED (2026-10-04, lstatus fix A3, F25): the labor-age rule of the
    # GEO counts is "applied" with 0 rows, as on the GEO card (its printed
    # age and its minlaborage are both 15). It was "pending_dependencies".
    # NUMBERS now shows the rule as a fact (the UNIVERSE block held it), so
    # the GEO block of CARD-RULES section 1 has its line. Owner, 2026-10-04:
    # "yes" to "remove the UNIVERSE block".
    diagnostics = {
        "route_counts": [], "labor_age_gate": {
            "status": "applied", "rows_set_missing": 0},
        "out_of_scope_rows": 11838, "scope_unknown_rows": 0,
        "unresolved_route_rows": undecided_routes,
        "no_true_route_rows": 1432 - undecided_routes, "unmapped_rows": 0,
    }
    if answered is not None:
        diagnostics["answered_anyway_rows"] = answered
    return {"summary": {"total_rows": 70816, "unexpected_rows": 0,
                        "distribution": [
                            {"code": code, "label": labels[code], "rows": count,
                             "percent": round(100 * count / 70816, 1)}
                            for code, count in rows.items()]},
            "diagnostics": diagnostics}


def styled_screen():
    env = {key: value for key, value in os.environ.items()
           if key not in ("GLD_PLAIN", "GLD_THEME")}
    env["GLD_GLYPHS"] = "unicode"
    with mock.patch.dict(os.environ, env, clear=True):
        return plan_page.Screen(stream=fx.Capture(tty=True))


def plain_screen():
    return plan_page.Screen(say=lambda _line: None)


def block(lines) -> tuple[list[str], list[tuple[str, int, float]], list[str]]:
    """The universe head lines, the rows inside the universe and the rest.

    The head ends with the "people asked" line. The rest is the lines after
    the line of dashes. A block with no such line (universe everyone, both
    counts zero) gives as the rest the lines after the head that are not
    rows."""
    clean = [ESCAPE.sub("", line) for line in lines]
    start = next(index for index, line in enumerate(clean)
                 if line.startswith(("people asked ", "rows asked "))) + 1
    rule = next((index for index in range(start, len(clean))
                 if clean[index] and set(clean[index]) == {"-"}), None)
    rows = []
    for line in clean[start:len(clean) if rule is None else rule]:
        match = ROW.match(line)
        if match:
            rows.append((match["label"], int(match["count"].replace(",", "")),
                         float(match["share"])))
    rest = (clean[rule + 1:] if rule is not None
            else [line for line in clean[start:] if not ROW.match(line)])
    return clean[:start], rows, rest


def asked(head: list[str]) -> int:
    return int(re.fullmatch(r"(?:people|rows) asked +([\d,]+)",
                            head[-1])[1].replace(",", ""))


def has_not_asked(lines) -> bool:
    """True when the lines hold the line of dashes or a not-asked line."""
    clean = [ESCAPE.sub("", line) for line in lines]
    return any((line and set(line) == {"-"}) or review._NOT_ASKED in line
               or review._ANSWERED_WORDS in line for line in clean)


class LstatusBlockTests(unittest.TestCase):
    def test_the_geo_block_is_the_card_rules_block_line_for_line(self):
        # CHANGED (2026-10-04, lstatus fix A3, F24 and F25): the block has 10
        # lines, and it had 9. The universe fact names its input ("column
        # Age >= 15", it was "Age >= 15"), and the line of the labor-age rule
        # follows the people asked. The answered-anyway line is line 10.
        # The test still compares every line with CARD-RULES section 1.
        # Owner, 2026-10-04: "yes" to "card fixes now" and to "remove the
        # UNIVERSE block".
        # CHANGED (2026-11-04, benchmark weights): the block has 11 lines.
        # The card has no weighted share in this test (no run computed it),
        # so one plain line under the rows says that the shares count rows,
        # as CARD-RULES section 2 says. The answered-anyway line is line 11.
        # The test still compares every line with CARD-RULES section 1.
        # Owner, 2026-11-04: "Yes please do the weights fix adn the spacing".
        screen = styled_screen()
        lines = review._number_lines(screen, geo_lstatus(), geo_result())
        expected = card_rules_block()
        self.assertEqual(11, len(expected))
        shown = [ESCAPE.sub("", line) for line in lines[:11]]
        self.assertEqual(expected, shown)
        self.assertEqual(["universe       column Age >= 15", "people asked   58,978"],
                         shown[:2])
        self.assertEqual("labor-age rule missing when approved age < minlaborage "
                         "or blank: 0 people", shown[2])
        self.assertEqual(review.ROWS_NOT_COMPUTED, shown[7])
        # The zero count has no flag mark.
        self.assertNotIn(screen.marks["flag"], lines[10])

    def test_answered_anyway_above_zero_is_flagged(self):
        # CHANGED (2026-10-04, lstatus fix A3, F25): the line is line 10, and
        # it was line 9, because the labor-age rule takes one line after the
        # people asked. The assertions do not change.
        # CHANGED (2026-11-04, benchmark weights): the line is line 11, because
        # the line of the shares of rows follows the rows. The assertions do
        # not change.
        for screen in (styled_screen(), plain_screen()):
            lines = review._number_lines(screen, geo_lstatus(), geo_result(3))
            line = ESCAPE.sub("", lines[10])
            self.assertTrue(line.startswith(screen.marks["flag"]), line)
            self.assertTrue(line.endswith("of which answered anyway             3"),
                            line)

    def test_an_undecided_route_row_gives_the_short_label(self):
        lines = review._number_lines(plain_screen(), geo_lstatus(),
                                     geo_result(undecided_routes=1))
        _line, rows, _rest = block(lines)
        self.assertEqual("No status", rows[-1][0])
        lines = review._number_lines(plain_screen(), geo_lstatus(), geo_result())
        self.assertEqual("No status (no route fits)", block(lines)[1][-1][0])

    def test_an_old_result_says_not_counted(self):
        lines = review._number_lines(plain_screen(), geo_lstatus(),
                                     geo_result(None))
        self.assertEqual("  of which answered anyway   not counted",
                         block(lines)[2][1])

    def test_a_copy_has_the_short_label_and_everyone(self):
        proposal = lstatus_copy()
        proposal["scope"]["applies_if"] = {"always": True}
        result = geo_result()
        result["diagnostics"]["out_of_scope_rows"] = 0
        result["summary"]["distribution"][3]["rows"] = 13270 - 11838
        result["summary"]["total_rows"] = 70816 - 11838
        lines = review._number_lines(plain_screen(), proposal, result)
        line, rows, rest = block(lines)
        self.assertEqual(["universe       everyone", "people asked   58,978"], line)
        self.assertEqual("No status", rows[-1][0])
        self.assertEqual(58978, sum(count for _, count, _ in rows))
        # CHANGED (2026-10-02, card cuts): the universe is everyone and both
        # counts are zero, so no not-asked line shows. Before, rest[0] was
        # "not asked (outside the universe)       0". Owner, 2026-10-02:
        # "Yes to the four options in screen report".
        self.assertFalse(has_not_asked(lines), lines)


class ExecutorCountTests(unittest.TestCase):
    """Answered anyway: who counts and who does not."""

    def test_lstatus_counts_raw_answers_outside_the_universe(self):
        proposal = geo_lstatus(scope=False)
        for qid, column in (("Q3", "q3"), ("Q4", "q4")):
            question = copy.deepcopy(proposal["questions"][0])
            question["id"] = question["printed_id"] = qid
            proposal["questions"].append(question)
            binding = copy.deepcopy(proposal["bindings"][0])
            binding["question_id"] = qid
            binding["source_ids"] = [column]
            for link in binding["code_map"]:
                link["source_id"] = column
            proposal["bindings"].append(binding)
            proposal["sources"].append(source(column))
        # The skip rule of Q3 names Q4.
        proposal["questions"][2]["applies_if"] = {
            "input": {"question_id": "Q4"}, "operator": "eq", "value": 1}
        proposal["scope"]["applies_if"] = {"all": [
            {"input": {"source_id": "Age"}, "operator": "ge", "value": 15},
            {"input": {"question_id": "Q3"}, "operator": "eq", "value": 1}]}
        proposal["sources"] += [dict(source("q5"), missing_codes=[9]),
                                source("q6"),
                                source("emp", "provided_classification"),
                                source("age", "derived_source")]
        # CHANGED (2026-10-01, B4b simulation fix F2): a second route reads
        # q5, so q5 gives a value of lstatus. The new column q6 is a raw
        # answer that no route reads. Reason: only a column that gives the
        # value of the variable counts now. The owner's rule, 2026-09-30:
        # "lets also show asked but outside the universe and show it under
        # not asked". On the GEO simulation the old rule counted a filter
        # column, and the wage card showed 30,195 people who "answered
        # anyway". The count of this test stays 2, and row 2 (q6) is the new
        # case that must not count.
        second = copy.deepcopy(proposal["construction"]["routes"][0])
        second["when"] = {"input": {"source_id": "q5"}, "operator": "eq", "value": 3}
        second["questionnaire_when"] = {"input": {"question_id": "Q1"},
                                        "operator": "eq", "value": 2}
        second["assign"] = {"variable": "lstatus", "value": 2}
        proposal["construction"]["routes"].append(second)
        proposal["dependencies"] = ["age"]
        proposal["dependency_revisions"] = {"age": "f" * 64}
        blank = float("nan")
        # Row 0 is asked. Rows 1 to 9 are children outside the universe.
        before = {
            "Age": [40, 10, 10, 10, 10, 10, 10, 10, 10, 10],
            "q1": [1, 1, blank, blank, blank, blank, 7, blank, blank, blank],
            "q2": [1, blank, blank, blank, blank, blank, blank, blank, blank, blank],
            "q3": [1, blank, blank, 1, blank, blank, blank, blank, blank, blank],
            "q4": [1, blank, blank, blank, 1, blank, blank, blank, blank, blank],
            "q5": [blank, blank, blank, blank, blank, 9, blank, blank, blank, 3],
            "q6": [blank, blank, 4, blank, blank, blank, blank, blank, blank, blank],
            "emp": [blank, blank, blank, blank, blank, blank, blank, 1, blank, blank],
        }
        result = executor.execute_lstatus(
            proposal, before,
            dependency_columns={"age": [40, 10, 10, 10, 10, 10, 10, 10, 30, 10]},
            dependency_revisions={"age": "f" * 64})
        # Row 1 (q1 = 1) and row 9 (q5 = 3) count. Row 2 holds only q6,
        # which no route reads; rows 3 and 4 hold only scope columns; row 5
        # a declared missing code; row 6 a stored code outside the code map;
        # row 7 a provided classification; row 8 a derived source.
        self.assertEqual(9, result.display["out_of_scope_rows"])
        self.assertEqual(2, result.display["answered_anyway_rows"])
        self.assertEqual([1] + [None] * 9, result.result.after["lstatus"])

    def test_a_variable_counts_raw_answers_outside_the_universe(self):
        proposal = geo.urban_recode()
        proposal["sources"] += [source("Age"), source("hhid"),
                                dict(source("q9"), missing_codes=[9]),
                                source("q8"),
                                source("emp", "provided_classification")]
        proposal["questions"] = [dict(geo.question("Q8"), applies_if={"always": True},
                                      evidence_refs=["e1"])]
        for key in ("text_original",):
            proposal["questions"][0].pop(key, None)
        for option in proposal["questions"][0]["options"]:
            option.pop("text_original", None)
        proposal["bindings"] = [{
            "question_id": "Q8", "status": "matched", "source_ids": ["q8"],
            "code_map": [{"question_code": 1, "source_id": "q8",
                          "stored_codes": [1]},
                         {"question_code": 2, "source_id": "q8",
                          "stored_codes": [2]}],
            "explanation": "Invented."}]
        proposal["construction"]["household_fill"] = {
            "key_source_ids": ["hhid"], "rule": "single_household_value"}
        proposal["scope"]["applies_if"] = {
            "input": {"source_id": "Age"}, "operator": "ge", "value": 15}
        blank = float("nan")
        before = {
            "Age": [40, 9, 9, 9, 9, 9, 9, 9],
            "hhid": [1, 2, 3, 4, 5, 6, 7, 8],
            "Urban_Rural": [1, 1, blank, blank, blank, blank, blank, blank],
            "q9": [blank, blank, 9, 4, blank, blank, blank, blank],
            "q8": [blank, blank, blank, blank, 5, 1, blank, blank],
            "emp": [blank, blank, blank, blank, blank, blank, 1, blank],
        }
        result = executor.execute_variable(
            proposal, before, column_types={name: "numeric" for name in before})
        # CHANGED (2026-10-01, B4b simulation fix F2): the count is 1, not 3.
        # Row 1 (Urban_Rural, the column of the recode) counts. Rows 3
        # (q9 = 4) and 5 (q8 = 1) no longer count, because the recode reads
        # neither q9 nor q8, so they give no value of urban. Reason: the
        # owner's rule, 2026-09-30, "lets also show asked but outside the
        # universe and show it under not asked", counts the people who
        # answered the variable's question. On the GEO simulation the old
        # rule counted a filter column (30,195 on wage_no_compen). Age and
        # hhid hold a value in every row and never count. The declared
        # missing code and the code map rules keep their cases in the
        # lstatus test above.
        self.assertEqual(7, result.display["out_of_scope_rows"])
        self.assertEqual(1, result.display["answered_anyway_rows"])

    def test_a_scope_of_everyone_counts_zero(self):
        result = executor.execute_variable(
            geo.urban_recode(), card_tests.columns(),
            column_types=card_tests.TYPES)
        self.assertEqual((0, 0), (result.display["out_of_scope_rows"],
                                  result.display["answered_anyway_rows"]))


class VariableBlockTests(unittest.TestCase):
    def setUp(self):
        card_tests.VariableCardTests.setUp(self)

    def attempt(self, proposal, name="a-1", before=None):
        return card_tests.VariableCardTests.attempt(self, proposal, name=name,
                                                    before=before)

    def card(self, root):
        return card_tests.VariableCardTests.card(self, root)

    screen = staticmethod(card_tests.VariableCardTests.screen)

    def numbers(self, root, screen=None):
        result = json.loads((root / review.RESULT_RECORD).read_text())
        proposal = json.loads((root / "proposal.json").read_text())
        return review._variable_number_lines(screen or plain_screen(), proposal,
                                             result)

    def scoped_urban(self):
        proposal = geo.urban_recode()
        proposal["scope"]["applies_if"] = {
            "input": {"source_id": "Urban_Rural"}, "operator": "ne", "value": 2}
        return proposal

    def test_a_scoped_recode_shows_shares_of_the_universe(self):
        # Urban_Rural of the card fixture: 1, 2, 1, blank, 2. The scope
        # Urban_Rural != 2 holds rows 1, 3 and 4 (a blank is not 2).
        root = self.attempt(self.scoped_urban())
        line, rows, rest = block(self.numbers(root))
        self.assertEqual(["universe       Urban_Rural != 2", "people asked   3"], line)
        self.assertEqual([("0 Rural", 0, 0.0), ("1 Urban", 2, 66.7),
                          ("Blank", 1, 33.3)], rows)
        self.assertEqual(["not asked (outside the universe)       2",
                          "  of which answered anyway             0"], rest)
        text = "\n".join(self.card(root))
        self.assertNotIn("outside the scope of urban", text)

    def test_everyone_hides_the_zero_not_asked_lines(self):
        # CHANGED (2026-10-02, card cuts): this was
        # test_everyone_shows_both_not_asked_lines_with_zero, and it asserted
        # the two lines with 0. The owner approved the cut of the zero lines
        # on a card whose universe is everyone: "Yes to the four options in
        # screen report" (rules 3 and 4 of CARD-RULES.md section 1).
        lines = self.numbers(self.attempt(geo.urban_recode()))
        head, rows, rest = block(lines)
        self.assertEqual(["universe       everyone", "people asked   5"], head)
        self.assertEqual(5, sum(count for _, count, _ in rows))
        self.assertFalse(has_not_asked(lines), lines)
        # CHANGED (2026-11-04, benchmark weights): the only line after the
        # rows says that the shares count rows, because no run computed the
        # weighted shares of this card. It was no line. Owner, 2026-11-04:
        # "Yes please do the weights fix adn the spacing".
        self.assertEqual([review.ROWS_NOT_COMPUTED], rest)

    def test_everyone_keeps_the_lines_of_a_count_above_zero(self):
        # The other direction: on a card whose universe is everyone, a count
        # that is not zero always shows, with the line and both lines.
        root = self.attempt(geo.urban_recode())
        result = json.loads((root / review.RESULT_RECORD).read_text())
        proposal = json.loads((root / "proposal.json").read_text())
        result["diagnostics"]["answered_anyway_rows"] = 2
        screen = plain_screen()
        _head, _rows, rest = block(review._variable_number_lines(
            screen, proposal, result))
        self.assertEqual(["not asked (outside the universe)       0",
                          f"{screen.marks['flag']} of which answered anyway"
                          "             2"], rest)
        result["diagnostics"]["answered_anyway_rows"] = 0
        result["diagnostics"]["out_of_scope_rows"] = 1
        lines = review._variable_number_lines(screen, proposal, result)
        self.assertTrue(has_not_asked(lines))
        self.assertIn("not asked (outside the universe)       1", block(lines)[2])

    def test_a_scoped_universe_keeps_the_zero_lines(self):
        # The other direction: a universe that is not everyone keeps the
        # line and both lines when both counts are zero. Urban_Rural of the
        # card fixture is never 7, so the scope != 7 holds all 5 rows.
        proposal = geo.urban_recode()
        proposal["scope"]["applies_if"] = {
            "input": {"source_id": "Urban_Rural"}, "operator": "ne", "value": 7}
        head, _rows, rest = block(self.numbers(self.attempt(proposal)))
        self.assertEqual(["universe       Urban_Rural != 7", "people asked   5"], head)
        self.assertEqual(["not asked (outside the universe)       0",
                          "  of which answered anyway             0"], rest)

    def test_answered_anyway_is_saved_and_flagged(self):
        # CHANGED (2026-10-01, B4b simulation fix F2): the scope is
        # Region == 1, and Region_name is a raw answer that the recode does
        # not read. Before, the scope was Urban_Rural == 1 and Region, a
        # column that the recode does not read, gave the count 2. Reason:
        # only a column that gives the value of the variable counts now
        # (the owner's rule, 2026-09-30: "lets also show asked but outside
        # the universe and show it under not asked"). The scope leaves out
        # rows 2 to 5 of the card fixture. Urban_Rural, the column of the
        # recode, holds a code in rows 2, 3 and 5, so the count is 3. Row 4
        # holds only a Region_name value and does not count (the old rule
        # gave 4).
        proposal = geo.urban_recode()
        proposal["sources"] += [source("Region"), source("Region_name")]
        proposal["scope"]["applies_if"] = {
            "input": {"source_id": "Region"}, "operator": "eq", "value": 1}
        root = self.attempt(proposal)
        saved = json.loads((root / review.RESULT_RECORD).read_text())
        self.assertEqual(4, saved["diagnostics"]["out_of_scope_rows"])
        self.assertEqual(3, saved["diagnostics"]["answered_anyway_rows"])
        screen = plain_screen()
        _line, _rows, rest = block(self.numbers(root, screen))
        self.assertEqual(f"{screen.marks['flag']} of which answered anyway"
                         "             3", rest[1])
        self.assertEqual(saved, review._read_result(root))

    def test_a_display_without_the_count_saves_no_key(self):
        self.assertNotIn("answered_anyway_rows",
                         review._variable_diagnostics({"out_of_scope_rows": 1}))
        self.assertEqual(4, review._variable_diagnostics(
            {"answered_anyway_rows": 4})["answered_anyway_rows"])
        for bad in (-1, True, 1.5, "3"):
            self.assertNotIn("answered_anyway_rows",
                             review._variable_diagnostics({"answered_anyway_rows": bad}))
            self.assertNotIn("answered_anyway_rows",
                             review._execution_diagnostics({"answered_anyway_rows": bad}))
        self.assertEqual(0, review._execution_diagnostics(
            {"answered_anyway_rows": 0})["answered_anyway_rows"])
        self.assertNotIn("answered_anyway_rows", review._execution_diagnostics({}))

    def test_an_old_result_without_the_count_says_not_counted(self):
        root = self.attempt(geo.urban_recode())
        path = root / review.RESULT_RECORD
        saved = json.loads(path.read_text())
        del saved["diagnostics"]["answered_anyway_rows"]
        path.write_text(json.dumps(saved))
        self.assertEqual(saved, review._read_result(root))
        _line, _rows, rest = block(self.numbers(root))
        self.assertEqual("  of which answered anyway   not counted", rest[1])
        # A negative saved count is refused.
        saved["diagnostics"]["answered_anyway_rows"] = -1
        path.write_text(json.dumps(saved))
        with self.assertRaises(review.ProposalReviewError):
            review._read_result(root)

    def test_counts_that_do_not_add_up_give_a_fail_line(self):
        root = self.attempt(geo.urban_recode())
        result = json.loads((root / review.RESULT_RECORD).read_text())
        proposal = json.loads((root / "proposal.json").read_text())
        result["diagnostics"]["out_of_scope_rows"] = 123_456_789
        screen = plain_screen()
        lines = review._variable_number_lines(screen, proposal, result)
        line, rows, rest = block(lines)
        self.assertEqual(["universe       everyone", "people asked   0"], line)
        self.assertTrue(all(share == 0.0 for _, _, share in rows))
        self.assertIn(f"{screen.marks['fail']} The saved counts do not add up",
                      rest)
        good = review._variable_number_lines(
            screen, proposal, json.loads((root / review.RESULT_RECORD).read_text()))
        self.assertFalse(any("do not add up" in item for item in good))

    def test_every_card_type_adds_up_to_the_people_asked(self):
        scoped_copy = copy_proposal(column="Region_name", conversion="identity")
        scoped_copy["scope"]["applies_if"] = {
            "input": {"source_id": "Urban_Rural"}, "operator": "eq", "value": 1}
        scoped_copy["sources"].append(source("Urban_Rural"))
        cases = {
            "codes": self.scoped_urban(),
            "values": geo.subnatid1_recode(),
            "counts": scoped_copy,
            "unresolved": unresolved("urban"),
            "fixed value": fixed_proposal(),
        }
        for index, (name, proposal) in enumerate(cases.items()):
            with self.subTest(card=name):
                root = self.attempt(proposal, name=f"a-{index}")
                line, rows, _rest = block(self.numbers(root))
                self.assertEqual(asked(line), sum(count for _, count, _ in rows))
        for name, (proposal, result) in {
                "lstatus with routes": (geo_lstatus(), geo_result()),
                "lstatus with an undecided route": (
                    geo_lstatus(), geo_result(undecided_routes=5)),
                "lstatus copy": (lstatus_copy(), geo_result()),
        }.items():
            with self.subTest(card=name):
                line, rows, _rest = block(review._number_lines(
                    plain_screen(), proposal, result))
                self.assertEqual(58978, asked(line))
                self.assertEqual(58978, sum(count for _, count, _ in rows))

    def test_a_value_outside_the_codes_is_a_row_inside_the_universe(self):
        # A copy of Urban_Rural into urban: the code 2 is not a GLD code.
        root = self.attempt(copy_proposal("urban", "Urban_Rural", "identity"))
        screen = plain_screen()
        lines = self.numbers(root, screen)
        line, rows, rest = block(lines)
        self.assertIn(("Other values (not a GLD code)", 2, 40.0), rows)
        self.assertEqual(asked(line), sum(count for _, count, _ in rows))
        self.assertIn(f"{screen.marks['fail']} Unexpected urban values: 2 rows",
                      rest)

    def test_nobody_asked_renders(self):
        proposal = geo.urban_recode()
        proposal["scope"]["applies_if"] = {
            "input": {"source_id": "Urban_Rural"}, "operator": "eq", "value": 7}
        root = self.attempt(proposal)
        line, rows, rest = block(self.numbers(root))
        self.assertEqual(["universe       Urban_Rural == 7", "people asked   0"], line)
        self.assertTrue(all(share == 0.0 for _, _, share in rows))
        self.assertEqual("not asked (outside the universe)       5", rest[0])
        self.assertFalse(any("do not add up" in item for item in rest))

    def test_a_long_scope_stays_within_the_card(self):
        proposal = geo.urban_recode()
        proposal["scope"]["applies_if"] = {
            "input": {"source_id": "Urban_Rural"}, "operator": "in",
            "value": list(range(1, 40))}
        root = self.attempt(proposal)
        for screen in (plain_screen(), styled_screen()):
            lines = self.numbers(root, screen)
            self.assertGreater(len([line for line in lines
                                    if not ROW.match(ESCAPE.sub("", line))]), 3)
            for line in lines:
                self.assertLessEqual(2 + review.CARD_LABEL
                                     + len(ESCAPE.sub("", line)), 88, line)
        text = "\n".join(self.card(root))
        self.assertIn("universe       (Urban_Rural == 1 | Urban_Rural == 2", text)


if __name__ == "__main__":
    unittest.main()
