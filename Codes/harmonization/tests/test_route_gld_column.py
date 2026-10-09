"""The GLD column of the route table (2026-10-08).

Owner, 2026-10-08: "tehre is the route in numbers, but we need to also show
how this maps to the GLD variable. can you create a mock up, so the case for
multi-question", and after the mockup: "Yes". The route table of NUMBERS has
a column "GLD <variable>" between the result and the count. Each route row
shows the GLD code that the route gives with its contract label, a number
route shows its number or its column, and the rows whose people get no
value show ". missing". The owner also asked for no cuts on the cards: "we
don't like trunctation.... dont put ...". The result and the GLD cell wrap
at words inside their columns, and the count stays on the first line.

Each card goes through the real executor, the real runtime with the checker
and the real persistence step. Every column, code, label and value is
invented. Each rule is tested in both directions.
"""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import number_route_fixtures as nf  # noqa: E402
import proposal_review as review  # noqa: E402
import route_fixtures as rf  # noqa: E402
import test_number_routes as numbers  # noqa: E402
from test_category_routes import RouteCase, mockup_proposal, mockup_rows  # noqa: E402
from test_open_top_band import open_band  # noqa: E402
from test_route_table_head_rule import HeadCase, verifier_rows  # noqa: E402
from test_route_table_template_lines import (  # noqa: E402
    PAD, Agreement, gld_code, route_cells)

MISSING = ". missing"


def table_lines(lines):
    """The header, the rows and the continuation lines of the route table."""
    start = next(index for index, line in enumerate(lines)
                 if line.startswith(PAD + "route  result"))
    found = [lines[start]]
    for line in lines[start + 1:]:
        text = line[len(PAD):] if line.startswith(PAD) else ""
        if not text.strip() or not (text[0] in "0123456789-" or text.startswith(" " * 7)):
            break
        found.append(line)
    return found


class TheCategoryCardTests(RouteCase, Agreement):
    """The educat7 card of the mockup: eight routes from three questions."""

    def test_two_routes_that_give_one_code_show_the_same_gld_cell(self):
        proposal = mockup_proposal()
        lines = self.card(self.attempt(proposal, mockup_rows()))
        header = table_lines(lines)[0][len(PAD):]
        self.assertRegex(header, r"^route  result +GLD educat7 +people$")
        cells = route_cells(lines)
        # Routes 4 and 5 both give 4 (secondary incomplete): both rows show
        # the same GLD cell.
        self.assertEqual([("1", "no education", "1 no education", 3),
                          ("2", "primary incomplete", "2 primary incomplete", 2),
                          ("3", "primary complete", "3 primary complete", 2),
                          ("4", "secondary incomplete", "4 secondary incomplete", 1),
                          ("5", "secondary incomplete", "4 secondary incomplete", 1),
                          ("6", "secondary complete", "5 secondary complete", 2),
                          ("7", "higher, not university",
                           "6 higher than secondary but not university", 1),
                          ("8", "university", "7 university incomplete or complete", 1),
                          ("-", "outside the universe (age < 6 or blank)", MISSING, 2),
                          ("-", "no route fits", MISSING, 3)], cells)
        # The rows still add up to the people asked and to NUMBERS.
        self.assert_agree(lines, proposal, gld_code)
        for line in table_lines(lines):
            self.assertLessEqual(len(line), len(PAD) + review._TABLE_WIDTH, line)
            self.assertNotIn("...", line)

    def test_a_route_that_gives_a_code_never_shows_missing(self):
        # The other direction: only the rows whose people get no value show
        # ". missing". Each route row shows the code of its route.
        proposal = mockup_proposal()
        lines = self.card(self.attempt(proposal, mockup_rows()))
        for number, _words, cell, _people in route_cells(lines):
            if number == "-":
                self.assertEqual(MISSING, cell)
                continue
            code = proposal["construction"]["routes"][int(number) - 1]["assign"]["value"]
            self.assertEqual(f"{code} {review._contract_label('educat7', code)}", cell)

    def test_a_long_route_label_wraps_with_no_cut(self):
        proposal = mockup_proposal()
        label = "attended primary school, did not finish."
        self.assertEqual(40, len(label))  # the longest label the schema allows
        proposal["construction"]["routes"][1]["label"] = label
        lines = self.card(self.attempt(proposal, mockup_rows()))
        found = table_lines(lines)
        self.assertFalse(any("..." in line for line in found), found)
        for line in found:
            self.assertLessEqual(len(line), len(PAD) + review._TABLE_WIDTH, line)
        # The label of route 2 and the long label of code 6 are whole, and
        # the count of each row is on its first line.
        cells = dict((number, (words, cell, people))
                     for number, words, cell, people in route_cells(lines))
        self.assertEqual((label, "2 primary incomplete", 2), cells["2"])
        self.assertEqual("6 higher than secondary but not university", cells["7"][1])
        wrapped = [index for index, line in enumerate(found)
                   if line[len(PAD):].startswith(" " * 7)]
        self.assertTrue(wrapped, found)
        for index in wrapped:
            # A continuation line has no count, and the first line of its
            # row ends with the count.
            first = max(above for above in range(1, index)
                        if not found[above][len(PAD):].startswith(" "))
            self.assertRegex(found[first], r" [\d,]+$")
            self.assertNotRegex(found[index], r"  [\d,]+$")
        self.assert_agree(lines, proposal, gld_code)

    def test_a_short_table_has_no_continuation_line(self):
        # The other direction: a table whose texts fit has one line for each
        # row, and its columns are as wide as their longest text.
        proposal = rf.educat7_routes(sources=("e1", "e2", "e3"))
        proposal["construction"]["routes"] = proposal["construction"]["routes"][:1]
        rows = mockup_rows()
        rows.pop("age")
        lines = self.card(self.attempt(proposal, rows))
        found = table_lines(lines)
        # By hand: 18 invented people, 3 say No to E1 (route 1), and no
        # route fits the other 15. With no scope, nobody is outside.
        self.assertEqual(
            [PAD + "route  result         GLD educat7     people",
             PAD + "1      no education   1 no education       3",
             PAD + "-      no route fits  . missing           15"], found)


class TheNumberCardTests(numbers.NumberCardCase):
    """The route cards of a number: the number, the column or a blank."""

    def test_a_number_route_shows_its_number_or_its_column(self):
        rows = nf.firm_rows(40)
        root = self.number_attempt(nf.firm_routes("firmsize_l"), rows,
                                   {"lstatus": numbers.lstatus_of(rows)})
        lines = self.card(root)
        header = table_lines(lines)[0][len(PAD):]
        self.assertRegex(header, r"^route  result +GLD firmsize_l +people$")
        cells = {(number, words): cell for number, words, cell, _ in route_cells(lines)}
        self.assertEqual("value of f2", cells[("1", "exact count")])
        self.assertEqual("5", cells[("3", "5 to 9 workers")])
        self.assertEqual(MISSING, cells[("-", "route 1: no value in f2")])
        # CHANGED (2026-10-09, the rebase of the lstatus universe onto the
        # GLD column): the 12 invented people with lstatus 2 are outside the
        # universe "employed (lstatus = 1)", so the route table has the row
        # "outside the universe (lstatus != 1)" in place of the row
        # "template line: lstatus is not 1". The assertion named the
        # template row. The GLD cell of the row is still ". missing".
        self.assertEqual(MISSING, cells[("-", "outside the universe (lstatus != 1)")])
        self.assertNotIn(("-", "template line: lstatus is not 1"), cells)
        self.assertEqual(MISSING, cells[("-", "no route fits")])
        # The rows still add up to the 40 people of the table: the 28 people
        # asked and the 12 people outside the universe.
        self.assertEqual(40, sum(people for *_, people in route_cells(lines)))

    def test_a_blank_route_shows_missing(self):
        rows = nf.firm_rows(40)
        approved = {"lstatus": numbers.lstatus_of(rows)}
        self.number_attempt(nf.firm_routes("firmsize_l"), rows, approved)
        lower = self.done.result.after["firmsize_l"]
        root = self.number_attempt(open_band(), rows, {**approved, "firmsize_l": lower})
        cells = {words: cell for _, words, cell, _ in route_cells(self.card(root))}
        self.assertEqual(MISSING, cells["50 or more workers"])
        # The other direction: a band with a number shows the number.
        self.assertEqual("9", cells["5 to 9 workers"])


class TheHeadRuleCardTests(HeadCase):
    def test_the_head_rule_rows_show_their_codes(self):
        lines = self.card(self.head_attempt(verifier_rows()))
        cells = {words: cell for _, words, cell, _ in route_cells(lines)}
        self.assertEqual("1 head", cells["head rule: no head -> head (1)"])
        self.assertEqual("5 other relatives",
                         cells["head rule: extra head -> other relatives (5)"])
        self.assertEqual("6 non-relatives", cells["lodger"])
        self.assertEqual(MISSING, cells["no route fits"])


class TheCellTests(unittest.TestCase):
    """_gld_cell by itself."""

    def test_each_kind_of_value(self):
        column = {"assign": {"source_id": "f2"}}
        self.assertEqual("value of f2", review._gld_cell("firmsize_l", column, None))
        self.assertEqual(MISSING, review._gld_cell("educat7", {"assign": {"value": None}},
                                                   None))
        self.assertEqual("2 primary incomplete", review._gld_cell("educat7", None, 2))
        self.assertEqual("12", review._gld_cell("firmsize_l", None, 12))
        self.assertEqual("1 Employed", review._gld_cell("lstatus", None, 1))
        # The other direction: a code with no contract label shows the code
        # alone, and a value that is not one code shows nothing.
        self.assertEqual("9", review._gld_cell("educat7", None, 9))
        self.assertEqual("", review._gld_cell("educat7", None, [1, 2]))
        self.assertEqual("", review._gld_cell("educat7", None, True))

    def test_the_table_keeps_its_width_with_long_cells(self):
        proposal = copy.deepcopy(mockup_proposal())
        diagnostics = {"route_counts": [
            {"route": 7, "assigned_value": 6, "rows": 1_234_567},
            {"route": 1, "assigned_value": 1, "rows": 2}],
            "no_true_route_rows": 0}
        proposal["construction"]["routes"][6]["label"] = "x" * 70
        lines = review._route_table(proposal, diagnostics, describe=lambda route, value:
                                    review._route_result_words("educat7", route, value))
        self.assertTrue(all(len(line) <= review._TABLE_WIDTH for line in lines), lines)
        self.assertFalse(any("..." in line for line in lines), lines)
        # The 70 x's come back whole across the lines of their row, and the
        # count is on the first line.
        row = [lines[2]]
        for line in lines[3:]:
            if not line.startswith(" " * 7):
                break
            row.append(line)
        self.assertGreater(len(row), 1, lines)
        self.assertEqual("x" * 70, "".join(line[7:].split("  ")[0].strip()
                                           for line in row))
        self.assertTrue(lines[2].endswith("1,234,567"), lines)


if __name__ == "__main__":
    unittest.main()
