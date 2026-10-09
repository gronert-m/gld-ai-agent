"""The route table counts each route after the fixed template lines.

Added (2026-10-04, the route table after the template lines). The D2a
verifier found that the route table and NUMBERS disagreed when the template
lines clear people after a route: "UNIVERSE says 'everyone' and route 1
shows 3 people, but NUMBERS shows '1 Yes 2'". The owner's card wish of
2026-09-29: "I want to see that route result and people table". Now each
route counts its people after the template lines, and each line that
cleared people gets a row of its own that says why, for example "template
line: lstatus is not 3". The rows of each code add up to its NUMBERS row,
and the rows inside the universe add up to the people asked.

CHANGED (2026-10-08, the lstatus universe): with the approved lstatus, the
people outside the group of the line "lstatus != k" are outside the universe
(test_lstatus_universe.py). So that line has no row any more, and its people
are in the row of the people outside the universe. The labor-age line keeps
its row. Owner, 2026-10-08: "the universe for potential_lf and nlfreason
should be the out of labor force".

The tests go in both directions. Template lines that clear people give
the rows, and the totals agree. Lines that clear nobody, or that wait for
an approval, give no row and leave the route counts as the walk gives them.
Every column, code and value in here is invented.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import labor_fixtures as lf  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
from test_fixed_rules import lstatus_proposal  # noqa: E402
from test_labor_rules import LaborCase, execute  # noqa: E402
from test_route_table_and_code import CardFixture  # noqa: E402
from test_variable_card import write_json  # noqa: E402

N = None
NAN = lf.NAN
PAD = " " * review.CARD_LABEL
LSTATUS_CODES = {"Employed": 1, "Unemployed": 2, "Outside the labor force": 3}


def verifier_rows():
    """The invented rows of the D2a verifier's example, with each code by
    hand: (inputs, approved columns, expected potential_lf). Four people
    fit a route but the template lines clear them: two employed people and
    one unemployed person (lstatus is not 3), and one person below the
    labor age."""
    rows = [
        # lstatus, age, minlaborage, look, avail -> potential_lf
        (3, 30, 15, 1, 2, 1),       # route 1, kept
        (3, 30, 15, 2, 1, 1),       # route 2, kept
        (3, 30, 15, 2, 2, 0),       # route 4, kept
        (1, 30, 15, 1, 2, N),       # route 1, cleared: lstatus is not 3
        (1, 30, 15, 2, 1, N),       # route 2, cleared: lstatus is not 3
        (2, 30, 15, 1, 1, N),       # route 3, cleared: lstatus is not 3
        (3, 10, 15, 1, 2, N),       # route 1, cleared: below the labor age
        (3, 30, 15, 1, NAN, N),     # no route fits
    ]
    names = ("lstatus", "age", "minlaborage", "look", "avail")
    columns = {name: [row[index] for row in rows] for index, name in enumerate(names)}
    approved = {name: columns.pop(name) for name in lf.APPROVED}
    return columns, approved, [row[5] for row in rows]


def numbers_rows(lines):
    """The people asked and the rows inside the universe of NUMBERS."""
    start = next(index for index, line in enumerate(lines)
                 if line.startswith(PAD + "people asked"))
    asked = int(lines[start].split()[-1].replace(",", ""))
    rows = {}
    for line in lines[start + 1:]:
        found = re.fullmatch(r"(.+?)\s+([\d,]+)\s+[\d.]+%", line[len(PAD):])
        if found is None:
            break
        rows[found[1]] = int(found[2].replace(",", ""))
    return asked, rows


def route_cells(lines):
    """(number, words, GLD cell, people) of each row of the route table.

    Added (2026-10-08, the GLD column of the route table). The columns
    start where the header names them. A continuation line of a wrapped
    row starts with spaces in the route column, and its words join the
    words of the row with one space."""
    start = next(index for index, line in enumerate(lines)
                 if line.startswith(PAD + "route  result"))
    header = lines[start][len(PAD):]
    cell_at = header.index("GLD ")
    rows = []
    for line in lines[start + 1:]:
        text = line[len(PAD):] if line.startswith(PAD) else ""
        found = re.fullmatch(r"(\d+|-) +(.*?) +([\d,]+)", text)
        if found is not None:
            rows.append([found[1], text[7:cell_at].strip(),
                         text[cell_at:found.start(3)].strip(),
                         int(found[3].replace(",", ""))])
        elif rows and text.startswith(" " * 7) and text.strip():
            for index, piece in ((1, text[7:cell_at]), (2, text[cell_at:])):
                if piece.strip():
                    rows[-1][index] = f"{rows[-1][index]} {piece.strip()}".strip()
        else:
            break
    return [tuple(row) for row in rows]


def route_rows(lines):
    """(number, words, people) of each row of the route table.

    CHANGED (2026-10-08, the GLD column of the route table): the rows come
    from route_cells, which reads the GLD column and the wrapped lines. The
    words and the people of each row are the same as before. Owner,
    2026-10-08: "tehre is the route in numbers, but we need to also show
    how this maps to the GLD variable"."""
    return [(number, words, people) for number, words, _cell, people
            in route_cells(lines)]


class Agreement:
    """The check that the route table and NUMBERS agree on one card."""

    def assert_agree(self, lines, proposal, code_of):
        asked, numbers = numbers_rows(lines)
        table = route_rows(lines)
        routes = proposal["construction"]["routes"]
        by_code: dict = {}
        blank = 0
        for number, words, people in table:
            if number == "-":
                if not words.startswith("outside the universe"):
                    blank += people
                continue
            code = routes[int(number) - 1]["assign"]["value"]
            by_code[code] = by_code.get(code, 0) + people
        for label, count in numbers.items():
            code = code_of(label)
            if code is None:
                self.assertEqual(count, blank, f"{label}: {table}")
            else:
                self.assertEqual(count, by_code.get(code, 0), f"{label}: {table}")
        self.assertEqual(asked, sum(by_code.values()) + blank, table)
        return table


def gld_code(label):
    """The GLD code at the start of a NUMBERS row ("1 Yes"), or None."""
    word = label.split()[0]
    return int(word) if word.isdigit() else None


class TheExecutorTests(unittest.TestCase):
    def test_the_routes_count_after_the_template_lines(self):
        rows = verifier_rows()
        run = execute(lf.potential_lf_routes(), rows)
        self.assertEqual(rows[2], run.result.after["potential_lf"])
        # By hand: route 1 keeps 1 of 3, route 2 keeps 1 of 2, route 3
        # keeps 0 of 1, and route 4 keeps its 1.
        self.assertEqual([1, 1, 0, 1],
                         [item["count"] for item in run.display["route_counts"]])
        # CHANGED (2026-10-08, the lstatus universe): the two employed people
        # and the unemployed person are outside the template universe
        # (lstatus is not 3). No route walks for them, so the line "lstatus
        # != 3" clears nobody, and their count 3 is in template_universe and
        # in out_of_scope_rows. The assertion was [labor_age_known 1, ne
        # lstatus 3: 3]. The labor-age row and the route counts stay.
        # Owner, 2026-10-08: "the universe for potential_lf and nlfreason
        # should be the out of labor force".
        self.assertEqual([{"rule": ["labor_age_known"], "rows": 1}],
                         run.display["template_cleared"])
        # CHANGED (2026-10-09, the lstatus group): the record also holds
        # "answered": the three people outside lstatus 3 each fit a route
        # (routes 1, 2 and 3 of verifier_rows), so 3. The record was
        # {"rule", "rows"}.
        self.assertEqual({"rule": ["ne", "lstatus", 3], "rows": 3, "answered": 3},
                         run.display["template_universe"])
        self.assertEqual(3, run.display["out_of_scope_rows"])
        self.assertEqual(1, run.display["no_true_route_rows"])

    def test_the_hand_rows_of_the_three_labor_variables(self):
        # The rows of labor_fixtures, each code by hand.
        # CHANGED (2026-10-08, the lstatus universe): a person outside the
        # lstatus group of the variable is outside the template universe, so
        # no template line clears the person. The assertions were
        # potential_lf [labor_age_known 2, ne lstatus 3: 2], underemployment
        # [labor_age_known 1, ne lstatus 1: 2] and nlfreason [ne lstatus 3:
        # 2]. By hand: potential_lf has three people outside lstatus 3 (one
        # employed, one unemployed, one with no lstatus) and one person with
        # lstatus 3 below the labor age; underemployment has two people
        # outside lstatus 1 and one employed person below the labor age;
        # nlfreason has two people outside lstatus 3. The route counts and
        # the values stay. Owner, 2026-10-08: "the universe for potential_lf
        # and nlfreason should be the out of labor force".
        # CHANGED (2026-10-09, the lstatus group): each record also holds
        # "answered", the people outside the group whom a route gives a
        # value. By hand: potential_lf 3 (the employed person, the
        # unemployed person and the person with no lstatus each answered
        # look and avail), underemployment 2 and nlfreason 2 (the people of
        # the old line "lstatus is not k"). The records were {"rule",
        # "rows"}.
        cases = {
            "potential_lf": (lf.potential_lf_routes(), lf.potential_lf_rows(),
                             [1, 1, 1, 1], [{"rule": ["labor_age_known"], "rows": 1}],
                             {"rule": ["ne", "lstatus", 3], "rows": 3, "answered": 3}),
            "underemployment": (lf.underemployment_routes(), lf.underemployment_rows(),
                                [2, 1], [{"rule": ["labor_age_known"], "rows": 1}],
                                {"rule": ["ne", "lstatus", 1], "rows": 2, "answered": 2}),
            "nlfreason": (lf.nlfreason_routes(), lf.nlfreason_rows(),
                          [1, 0, 0, 1, 0, 0, 1, 1, 0, 2], [],
                          {"rule": ["ne", "lstatus", 3], "rows": 2, "answered": 2}),
        }
        for variable, (proposal, rows, counts, cleared, group) in cases.items():
            with self.subTest(variable=variable):
                run = execute(proposal, rows)
                values = run.result.after[variable]
                self.assertEqual(rows[2], values)
                self.assertEqual(counts, [item["count"]
                                          for item in run.display["route_counts"]])
                self.assertEqual(cleared, run.display.get("template_cleared", []))
                self.assertEqual(group, run.display["template_universe"])
                # Each code of the result is the sum of its route counts.
                for code in {value for value in values if value is not None}:
                    self.assertEqual(
                        values.count(code),
                        sum(item["count"] for item in run.display["route_counts"]
                            if item["assigned_value"] == code))

    def test_lines_that_clear_nobody_give_no_count(self):
        # The other direction. With the scope on the approved lstatus, the
        # people outside lstatus 3 are outside the universe, and no line
        # clears a person who fits a route.
        columns, approved, _expected = verifier_rows()
        keep = [index for index, age in enumerate(approved["age"]) if age >= 15]
        rows = ({name: [column[index] for index in keep]
                 for name, column in columns.items()},
                {name: [column[index] for index in keep]
                 for name, column in approved.items()}, None)
        run = execute(lf.potential_lf_routes(scope=lf.OUTSIDE), rows)
        self.assertNotIn("template_cleared", run.display)
        self.assertEqual([1, 1, 0, 1],
                         [item["count"] for item in run.display["route_counts"]])
        self.assertEqual(3, run.display["out_of_scope_rows"])

    def test_pending_lines_give_no_count(self):
        # Without the approved lstatus, age and minlaborage the lines wait,
        # the values keep the code of the route, and the counts stay.
        columns, _approved, _expected = verifier_rows()
        run = executor.execute_variable(lf.potential_lf_routes(), columns,
                                        column_types=lf.TYPES)
        self.assertNotIn("template_cleared", run.display)
        self.assertEqual([3, 2, 1, 1],
                         [item["count"] for item in run.display["route_counts"]])

    def test_the_labor_age_rule_of_lstatus(self):
        before = {"q1": [1, 1, 1, 2, 1], "q2": [1, 1, 1, 1, 1]}
        run = executor.execute_lstatus(
            lstatus_proposal(), before,
            approved_columns={"age": [30, 14, N, 15, 60],
                              "minlaborage": [15, 15, 15, 15, 15]})
        self.assertEqual([1, N, N, 3, 1], run.result.after["lstatus"])
        # By hand: route 1 fits 4 people and keeps 2; route 2 keeps its 1.
        self.assertEqual([2, 1], [item["count"]
                                  for item in run.display["route_counts"]])
        self.assertEqual([{"rule": ["labor_age"], "rows": 2}],
                         run.display["template_cleared"])
        self.assertEqual(2, run.display["labor_age_gate"]["rows_set_missing"])
        # The other direction: with the rule pending, no count, and the
        # walk counts stay.
        pending = executor.execute_lstatus(lstatus_proposal(), before)
        self.assertNotIn("template_cleared", pending.display)
        self.assertEqual([4, 1], [item["count"]
                                  for item in pending.display["route_counts"]])


class TheRouteCardTests(Agreement, LaborCase):
    def test_the_verifier_example_agrees(self):
        proposal = lf.potential_lf_routes()
        lines = self.card(self.labor_attempt(proposal, verifier_rows()))
        table = self.assert_agree(lines, proposal, gld_code)
        # CHANGED (2026-10-08, the lstatus universe): the three people
        # outside lstatus 3 are in the row of the people outside the
        # universe, with the group in the words, and not in the row
        # "template line: lstatus is not 3". So the people asked are 5, and
        # "No status" has 2 people, not 5. Owner, 2026-10-08: "the universe
        # for potential_lf and nlfreason should be the out of labor force".
        self.assertEqual([
            ("1", "searched, not available", 1),
            ("2", "available, did not search", 1),
            ("3", "searched and available", 0),
            ("4", "neither", 1),
            ("-", "outside the universe (lstatus != 3)", 3),
            ("-", "template line: age < minlaborage", 1),
            ("-", "no route fits", 1)], table)
        _asked, numbers = numbers_rows(lines)
        self.assertEqual({"0 No": 1, "1 Yes": 2, "No status": 2}, numbers)

    def test_the_three_labor_cards_agree(self):
        # CHANGED (2026-10-08, the lstatus universe): the people outside the
        # lstatus group are in the row of the people outside the universe,
        # not in a template row. The template rows were potential_lf [age 2,
        # lstatus is not 3: 2], underemployment [age 1, lstatus is not 1: 2]
        # and nlfreason [lstatus is not 3: 2]. The counts by hand are in
        # TheExecutorTests.test_the_hand_rows_of_the_three_labor_variables.
        # Owner, 2026-10-08: "the universe for potential_lf and nlfreason
        # should be the out of labor force".
        cases = {
            "potential_lf": (lf.potential_lf_routes(), lf.potential_lf_rows(),
                             [("template line: age < minlaborage", 1)],
                             ("outside the universe (lstatus != 3)", 3)),
            "underemployment": (lf.underemployment_routes(), lf.underemployment_rows(),
                                [("template line: age < minlaborage", 1)],
                                ("outside the universe (lstatus != 1)", 2)),
            "nlfreason": (lf.nlfreason_routes(), lf.nlfreason_rows(), [],
                          ("outside the universe (lstatus != 3)", 2)),
        }
        for variable, (proposal, rows, cleared, outside) in cases.items():
            with self.subTest(variable=variable):
                lines = self.card(self.labor_attempt(proposal, rows))
                table = self.assert_agree(lines, proposal, gld_code)
                self.assertEqual(cleared, [(words, people)
                                           for number, words, people in table
                                           if words.startswith("template line")])
                self.assertIn(("-", *outside), table)
                # The template rows come before the row "no route fits".
                words = [item[1] for item in table]
                if cleared:
                    self.assertLess(max(index for index, text in enumerate(words)
                                        if text.startswith("template line")),
                                    words.index("no route fits"))

    def test_a_card_whose_lines_clear_nobody_has_no_template_row(self):
        # The other direction: everyone has lstatus 3 and the labor age, so
        # the lines clear nobody. No template row shows, the route counts
        # are the counts of the walk, and the table agrees with NUMBERS.
        columns, approved, _expected = verifier_rows()
        keep = [index for index, (status, age) in enumerate(
            zip(approved["lstatus"], approved["age"])) if status == 3 and age >= 15]
        rows = ({name: [column[index] for index in keep]
                 for name, column in columns.items()},
                {name: [column[index] for index in keep]
                 for name, column in approved.items()}, None)
        proposal = lf.potential_lf_routes()
        lines = self.card(self.labor_attempt(proposal, rows))
        table = self.assert_agree(lines, proposal, gld_code)
        # CHANGED (2026-10-08, the lstatus universe): the universe is the
        # group lstatus 3 now, not everyone, so the row of the people
        # outside the universe shows with 0. Owner, 2026-10-08: "the
        # universe for potential_lf and nlfreason should be the out of labor
        # force".
        self.assertEqual([
            ("1", "searched, not available", 1),
            ("2", "available, did not search", 1),
            ("3", "searched and available", 0),
            ("4", "neither", 1),
            ("-", "outside the universe (lstatus != 3)", 0),
            ("-", "no route fits", 1)], table)
        result = json.loads((self.harmonization / "variables" / "potential_lf"
                             / "attempts" / "a-1" / review.RESULT_RECORD).read_text())
        self.assertNotIn("template_cleared", result["diagnostics"])

    def test_bad_template_counts_are_refused_on_read(self):
        root = self.labor_attempt(lf.potential_lf_routes(), verifier_rows())
        path = root / review.RESULT_RECORD
        good = json.loads(path.read_text())
        # CHANGED (2026-10-08, the lstatus universe): one template line
        # clears people now (the labor-age line). The people outside lstatus
        # 3 are outside the universe, so the line "lstatus != 3" clears
        # nobody. The assertion was 2, and the case "a rule of the wrong
        # length" changes the first rule in place of the second one.
        self.assertEqual(1, len(good["diagnostics"]["template_cleared"]))

        def broken(change):
            result = copy.deepcopy(good)
            change(result["diagnostics"])
            return result

        cases = {
            "no rows": broken(lambda d: d["template_cleared"][0].update(rows=0)),
            "an unknown rule": broken(
                lambda d: d["template_cleared"][0].update(rule=["drop_all"])),
            "a rule of the wrong length": broken(
                lambda d: d["template_cleared"][0].update(rule=["ne", "lstatus"])),
            "a rule twice": broken(lambda d: d["template_cleared"].append(
                copy.deepcopy(d["template_cleared"][0]))),
            "an extra key": broken(
                lambda d: d["template_cleared"][0].update(extra=1)),
            "an empty list": broken(lambda d: d.update(template_cleared=[])),
        }
        # The message names the counts. Any other change of result.json is
        # refused too ("result.json changed after it was recorded"), so the
        # message shows that the check of the counts refused it.
        for name, result in cases.items():
            with self.subTest(case=name):
                write_json(path, result)
                with self.assertRaisesRegex(review.ProposalReviewError,
                                            "valid template line counts"):
                    review.inspect_attempt(root)
        write_json(path, good)
        self.assertEqual("review", review.inspect_attempt(root).next_action)

    def test_a_result_of_another_construction_cannot_hold_the_counts(self):
        proposal = copy.deepcopy(lf.potential_lf_routes())
        root = self.labor_attempt(proposal, verifier_rows())
        path = root / review.RESULT_RECORD
        result = json.loads(path.read_text())
        # A recode result with the counts of a route result is refused.
        recode = self.labor_attempt(_nlfreason_recode(), lf.nlfreason_rows(),
                                    name="a-2")
        held = json.loads((recode / review.RESULT_RECORD).read_text())
        self.assertNotIn("template_cleared", held["diagnostics"])
        held["diagnostics"]["template_cleared"] = result["diagnostics"]["template_cleared"]
        write_json(recode / review.RESULT_RECORD, held)
        with self.assertRaisesRegex(review.ProposalReviewError, "valid route counts"):
            review.inspect_attempt(recode)


def _nlfreason_recode():
    """nlfreason as a recode of one reason question (invented)."""
    from test_schema_catalog import base  # noqa: PLC0415
    proposal = base("nlfreason")
    proposal["sources"] = [{"id": "why_na", "kind": "raw_answer", "missing_codes": []}]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "why_na",
        "mapping": [{"source_codes": [code], "target": gld, "evidence_refs": ["e1"]}
                    for code, gld in lf.AVAILABILITY_TO_GLD.items()],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "The invented survey asks one reason question."}
    return proposal


class TheLstatusCardTests(Agreement, CardFixture, unittest.TestCase):
    BEFORE = {"q1": [1, 1, 1, 2, 1], "q2": [1, 1, 1, 1, 1]}
    APPROVED = {"age": [30, 14, N, 15, 60], "minlaborage": [15, 15, 15, 15, 15]}

    def lstatus_card(self, approved):
        self.proposal = lstatus_proposal()
        self.rewrite()
        run = executor.execute_lstatus(self.proposal, self.BEFORE,
                                       approved_columns=approved)
        review.persist_checked_attempt(
            self.root, self.checked(values=run.result.after["lstatus"]),
            execution_display=run.display)
        screen, lines = self.screen()
        review.render_review(screen, self.root)
        return lines

    def test_the_labor_age_rule_has_its_row(self):
        lines = self.lstatus_card(self.APPROVED)
        table = self.assert_agree(lines, self.proposal, LSTATUS_CODES.get)
        self.assertEqual([
            ("1", "employed", 2),
            ("2", "outside the labor force", 1),
            ("-", "labor-age rule: age < minlaborage or blank", 2),
            ("-", "no route fits", 0)], table)
        # CHANGED (2026-10-05, join with the lstatus fix): the lstatus fix
        # (A3, F25) removed the UNIVERSE block, so the line "labor-age rule
        # applied: 2 rows set to missing" is now the NUMBERS fact
        # "labor-age rule   missing when approved age < minlaborage or blank:
        # 2 people". The assertion was the old line. Owner, 2026-10-04: "yes"
        # to "remove the UNIVERSE block". The count 2 stays asserted.
        self.assertIn("missing when approved age < minlaborage or blank: 2 "
                      "people", "\n".join(lines))

    def test_a_pending_rule_has_no_row(self):
        # The other direction: with the rule pending, the table keeps the
        # counts of the walk and agrees with NUMBERS.
        lines = self.lstatus_card(None)
        table = self.assert_agree(lines, self.proposal, LSTATUS_CODES.get)
        self.assertEqual([("1", "employed", 4), ("2", "outside the labor force", 1),
                          ("-", "no route fits", 0)], table)

    def test_counts_that_differ_from_the_rule_are_refused_on_read(self):
        self.lstatus_card(self.APPROVED)
        path = self.root / review.RESULT_RECORD
        good = json.loads(path.read_text())
        self.assertEqual([{"rule": ["labor_age"], "rows": 2}],
                         good["diagnostics"]["template_cleared"])
        for rows in (1, 3):
            with self.subTest(rows=rows):
                result = copy.deepcopy(good)
                result["diagnostics"]["template_cleared"][0]["rows"] = rows
                write_json(path, result)
                with self.assertRaisesRegex(review.ProposalReviewError,
                                            "valid template line counts"):
                    review.inspect_attempt(self.root)
        write_json(path, good)
        self.assertEqual("review", review.inspect_attempt(self.root).next_action)


if __name__ == "__main__":
    unittest.main()
