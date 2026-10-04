"""The relationharm route table counts each route after the head rule.

Added (2026-10-04, the route table after the head rule). The check of the
D2a move found that the route table of a relationharm route card counted
the codes before the head rule, while NUMBERS counts them after it. On the
verifier's invented rows (two heads in household A, two spouses and no head
in household B), NUMBERS showed "2 spouse 1" and "5 other relatives 1", but
the route table showed "spouse 2" and no row for code 5. Commit b20b5c5
says that "The route rows of each code now add up to the NUMBERS row of
that code" on every route card. Now each route counts its people after the
head rule. The new heads and the heads that got 5 each get a row, and a new
head who had no value leaves the row "no route fits".

The tests go in both directions. A rule that changes people gives the rows,
and the totals agree with NUMBERS. A rule that changes nobody gives no row
and keeps the counts of the walk. Wrong counts are refused. Every column,
code and value in here is invented.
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

import checker_layer  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import route_fixtures as rf  # noqa: E402
from test_category_routes import RouteCase, mockup_proposal, mockup_rows  # noqa: E402
from test_route_table_template_lines import gld_code, numbers_rows, route_rows  # noqa: E402
from test_template_adapter import output_schema  # noqa: E402
from test_variable_card import pointer, write_json  # noqa: E402

N = None
NAN = rf.NAN
REL = ((1, "Head"), (2, "Spouse"), (3, "Child"))
TYPES = {"rel": "numeric", "lodger": "numeric", "hhid": "string",
         "pid": "numeric", "male": "numeric", "age": "numeric"}


def relationharm_routes():
    """Four invented routes: head, spouse and child for a person who is not
    a lodger, and lodger (6)."""
    questions = [rf.question("H1", "Relationship to the head?", REL),
                 rf.question("H2", "Is the person a lodger?", rf.YES_NO)]
    bindings = [rf.binding("H1", "rel", (1, 2, 3)),
                rf.binding("H2", "lodger", (1, 2))]
    routes = [rf.route(1, "head", rf.test("H1", 1), rf.test("H2", 2)),
              rf.route(2, "spouse", rf.test("H1", 2), rf.test("H2", 2)),
              rf.route(3, "child", rf.test("H1", 3), rf.test("H2", 2)),
              rf.route(6, "lodger", rf.test("H2", 1))]
    return rf.routes_proposal("relationharm", questions, bindings, routes,
                              sources=("rel", "lodger"))


def split(rows):
    """(columns, approved columns, expected relationharm) of invented rows
    (rel, lodger, hhid, pid, male, age, expected)."""
    columns = {"rel": [float(row[0]) for row in rows],
               "lodger": [float(row[1]) for row in rows]}
    approved = {"hhid": [row[2] for row in rows], "pid": [row[3] for row in rows],
                "male": [row[4] for row in rows], "age": [row[5] for row in rows]}
    return columns, approved, [row[6] for row in rows]


def verifier_rows():
    """The verifier's six people, each code by hand."""
    return split([
        (1, 2, "A", 1, 1, 50, 1),    # route 1; the older head stays head
        (1, 2, "A", 2, 0, 40, 5),    # route 1; the rule gives 5
        (3, 2, "A", 3, 0, 10, 3),    # route 3
        (2, 2, "B", 1, 1, 45, 1),    # route 2; the rule makes the man head
        (2, 2, "B", 2, 0, 44, 2),    # route 2; stays spouse
        (1, 2, "C", 1, 0, 30, 1),    # route 1; the one head
    ])


def no_route_head_rows():
    """Household A has a child and a man whom no route fits (no answer to
    H1). The household has no head and no spouse, so the rule makes the
    rank-1 member head: the man, who has a known sex and age. Household B
    has one head."""
    return split([
        (3, 2, "A", 1, 0, 30, 3),       # route 3
        (NAN, 2, "A", 2, 1, 60, 1),     # no route fits; the rule makes him head
        (1, 2, "B", 1, 1, 40, 1),       # route 1
    ])


def one_head_rows():
    """Each household has one head, so the rule changes nobody."""
    return split([
        (1, 2, "A", 1, 1, 50, 1),
        (2, 2, "A", 2, 0, 45, 2),
        (3, 2, "A", 3, 0, 10, 3),
        (1, 2, "B", 1, 0, 70, 1),
        (2, 1, "B", 2, 1, 30, 6),       # route 4: a lodger
        (NAN, 2, "B", 3, 1, 20, N),     # no route fits; B has a head
    ])


def execute(rows):
    columns, approved, _expected = rows
    return executor.execute_variable(relationharm_routes(), columns,
                                     column_types=TYPES, approved_columns=approved)


class TheExecutorTests(unittest.TestCase):
    def test_the_routes_count_after_the_head_rule(self):
        rows = verifier_rows()
        run = execute(rows)
        self.assertEqual(rows[2], run.result.after["relationharm"])
        # By hand: route 1 gave 3 and keeps 2 (one head got 5), route 2
        # gave 2 and keeps 1 (one spouse became head), route 3 keeps 1.
        self.assertEqual([2, 1, 1, 0],
                         [item["count"] for item in run.display["route_counts"]])
        self.assertEqual({"new_heads": 1, "heads_to_other": 1,
                          "new_heads_no_route": 0, "new_heads_undecided": 0},
                         run.display["head_rule_rows"])
        self.assertEqual(1, run.display["household_head"]["new_heads"])
        self.assertEqual(1, run.display["household_head"]["heads_to_other"])

    def test_a_new_head_with_no_route_is_counted_once(self):
        rows = no_route_head_rows()
        run = execute(rows)
        self.assertEqual(rows[2], run.result.after["relationharm"])
        self.assertEqual([1, 0, 1, 0],
                         [item["count"] for item in run.display["route_counts"]])
        self.assertEqual({"new_heads": 1, "heads_to_other": 0,
                          "new_heads_no_route": 1, "new_heads_undecided": 0},
                         run.display["head_rule_rows"])
        # The walk counts and the patterns of the walk do not change.
        self.assertEqual(1, run.display["no_true_route_rows"])
        self.assertEqual(1, sum(item["rows"] for item
                                in run.display["route_misses"]["patterns"]))

    def test_a_rule_that_changes_nobody_gives_no_rows(self):
        rows = one_head_rows()
        run = execute(rows)
        self.assertEqual(rows[2], run.result.after["relationharm"])
        self.assertNotIn("head_rule_rows", run.display)
        self.assertEqual([2, 1, 1, 1],
                         [item["count"] for item in run.display["route_counts"]])

    def test_an_undecided_new_head_is_counted_with_its_kind(self):
        # The rows of _head_rule_rows by hand: row 0 kept its route value,
        # row 1 had no value because a route could not be decided and
        # became head, row 2 had route 1 and got 5.
        chosen = [1, None, 0]
        counts = [1, 1]
        found = executor._head_rule_rows(
            [2, None, 1], [2, 1, 5], chosen, [None, "unknown", None], counts)
        self.assertEqual({"new_heads": 1, "heads_to_other": 1,
                          "new_heads_no_route": 0, "new_heads_undecided": 1},
                         found)
        self.assertEqual([0, 1], counts)
        self.assertEqual([1, None, None], chosen)
        self.assertIsNone(executor._head_rule_rows(
            [1, 2], [1, 2], [0, 1], [None, None], [1, 1]))


class HeadCase(RouteCase):
    """Attempts of relationharm routes with the approved hhid, pid, male and
    age that the head rule reads."""

    def head_attempt(self, rows, *, name="a-1", display=None, proposal=None):
        proposal = proposal or relationharm_routes()
        columns, approved, _expected = rows
        variable = proposal["variable"]
        root = self.harmonization / "variables" / variable / "attempts" / name
        write_json(root / "task.json", {
            "schema_version": "1.0", "variable": variable, "attempt_id": name,
            "shared_payload": pointer(self.shared, self.shared.relative_to(
                self.harmonization).as_posix())})
        write_json(root / "proposal.json", proposal)
        write_json(root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": variable,
            "proposal": pointer(root / "proposal.json"),
            "validation": {"schema_valid": True},
            "accepted_at_utc": "2026-10-04T12:00:00+00:00"})
        count = len(columns["rel"])
        before = {**columns, "hhid": list(approved["hhid"]),
                  "pid": list(approved["pid"])}
        runtime_executor = executor.VariableRuntimeExecutor(
            proposal, before, column_types=TYPES,
            categorical_profiles={"columns": []}, approved_columns=approved)
        checked = runtime.run_submission(
            {"variable": variable, "proposal": proposal},
            expected_variable=variable, before=before,
            available_columns=set(before),
            expected_survey_id=proposal["survey_id"], expected_row_unit="person",
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            proposal_schema=output_schema(variable), approved_dependencies={},
            questionnaire_documents={},
            checker_context={
                "actual_revision": copy.deepcopy(proposal["input_revision"]),
                "row_keys": ["hhid", "pid"],
                "row_key_receipt": {
                    "input_revision": copy.deepcopy(proposal["input_revision"]),
                    "row_keys": ["hhid", "pid"], "row_count": count},
                "approved_columns": sorted(approved)},
            executor=runtime_executor, column_types=TYPES)
        shown = dict(runtime_executor.last_execution.display)
        if display is not None:
            shown = display(shown)
        review.persist_checked_attempt(root, checked, execution_display=shown)
        return root

    def assert_agree(self, lines):
        """The route rows of each code add up to its NUMBERS row, and the
        rows inside the universe add up to the people asked. A head rule
        row adds to the code in its words."""
        asked, numbers = numbers_rows(lines)
        table = route_rows(lines)
        routes = relationharm_routes()["construction"]["routes"]
        by_code: dict = {}
        blank = 0
        for number, words, people in table:
            if number != "-":
                code = routes[int(number) - 1]["assign"]["value"]
            elif words.startswith("head rule:"):
                code = int(re.search(r"\((\d)\)$", words)[1])
            elif words.startswith("outside the universe"):
                continue
            else:
                blank += people
                continue
            by_code[code] = by_code.get(code, 0) + people
        for label, count in numbers.items():
            code = gld_code(label)
            self.assertEqual(blank if code is None else by_code.get(code, 0),
                             count, f"{label}: {table}")
        self.assertEqual(asked, sum(by_code.values()) + blank, table)
        return numbers, table


class TheCardTests(HeadCase):
    def test_the_verifier_rows_agree_with_numbers(self):
        lines = self.card(self.head_attempt(verifier_rows()))
        numbers, table = self.assert_agree(lines)
        self.assertEqual(1, numbers["2 spouse"])
        self.assertEqual(1, numbers["5 other relatives"])
        self.assertEqual([("1", "head", 2), ("2", "spouse", 1), ("3", "child", 1),
                          ("4", "lodger", 0),
                          ("-", "head rule: no head -> head (1)", 1),
                          ("-", "head rule: extra head -> other relatives (5)", 1),
                          ("-", "no route fits", 0)], table)
        self.assertIn("Ready for your decision", "\n".join(lines))

    def test_a_new_head_with_no_route_leaves_no_route_fits(self):
        lines = self.card(self.head_attempt(no_route_head_rows()))
        numbers, table = self.assert_agree(lines)
        self.assertEqual(0, numbers["No relationship (no route fits)"])
        self.assertIn(("-", "head rule: no head -> head (1)", 1), table)
        self.assertIn(("-", "no route fits", 0), table)

    def test_a_rule_that_changes_nobody_keeps_the_walk_table(self):
        root = self.head_attempt(one_head_rows())
        lines = self.card(root)
        _numbers, table = self.assert_agree(lines)
        self.assertEqual([("1", "head", 2), ("2", "spouse", 1), ("3", "child", 1),
                          ("4", "lodger", 1), ("-", "no route fits", 1)], table)
        self.assertNotIn("head rule:", "\n".join(lines).split("NOTES")[0])
        result = json.loads((root / "result.json").read_text())
        self.assertNotIn("head_rule_rows", result["diagnostics"])


class TheReadTests(HeadCase):
    def tampered(self, change):
        def display(shown):
            shown = copy.deepcopy(shown)
            change(shown)
            return shown
        return display

    def test_wrong_head_rule_rows_are_refused(self):
        changes = {
            "more new heads than the head counts":
                lambda shown: shown["head_rule_rows"].update(new_heads=2),
            "fewer heads to 5 than the head counts":
                lambda shown: shown["head_rule_rows"].update(heads_to_other=0),
            "more new heads with no route than the walk":
                lambda shown: shown["head_rule_rows"].update(new_heads_no_route=1),
            "more undecided new heads than the walk":
                lambda shown: shown["head_rule_rows"].update(new_heads_undecided=1),
            "a missing count":
                lambda shown: shown["head_rule_rows"].pop("new_heads_undecided"),
            "a count that is not whole":
                lambda shown: shown["head_rule_rows"].update(heads_to_other=1.5),
        }
        for name, change in changes.items():
            with self.subTest(name), self.assertRaisesRegex(
                    review.ProposalReviewError, "head rule rows"):
                self.head_attempt(verifier_rows(), name=f"bad-{len(name)}",
                                  display=self.tampered(change))

    def test_the_rows_belong_to_a_relationharm_route_result(self):
        def add(shown):
            shown = dict(shown)
            shown["head_rule_rows"] = dict.fromkeys(checker_layer.HEAD_RULE_ROWS, 0)
            shown["head_rule_rows"]["new_heads"] = 1
            return shown

        with self.assertRaisesRegex(review.ProposalReviewError,
                                    "route counts|head rule rows"):
            self.attempt(mockup_proposal(), mockup_rows(), display=add)

    def test_a_recode_result_holds_no_head_rule_rows(self):
        # One question gives a recode, and the head rule still changes
        # people, but a recode has no route table.
        proposal = relationharm_routes()
        proposal["construction"] = {
            "strategy": "recode_or_standardize", "source_id": "rel",
            "mapping": [{"source_codes": [code], "target": code,
                         "evidence_refs": ["e1"]} for code in (1, 2, 3)],
            "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
            "explanation": "The invented survey asks one question."}
        root = self.head_attempt(verifier_rows(), proposal=proposal)
        path = root / "result.json"
        result = json.loads(path.read_text())
        self.assertEqual(1, result["diagnostics"]["household_head"]["new_heads"])
        self.assertNotIn("head_rule_rows", result["diagnostics"])
        review._read_result(root)
        result["diagnostics"]["head_rule_rows"] = {
            "new_heads": 1, "heads_to_other": 1, "new_heads_no_route": 0,
            "new_heads_undecided": 0}
        path.write_text(json.dumps(result))
        with self.assertRaisesRegex(review.ProposalReviewError, "route counts"):
            review._read_result(root)

    def test_a_changed_result_is_refused_on_read(self):
        root = self.head_attempt(verifier_rows())
        self.assertIn("head_rule_rows",
                      review._read_result(root)["diagnostics"])
        path = root / "result.json"
        result = json.loads(path.read_text())
        result["diagnostics"]["head_rule_rows"]["new_heads"] = 3
        path.write_text(json.dumps(result))
        with self.assertRaisesRegex(review.ProposalReviewError, "head rule rows"):
            review._read_result(root)


if __name__ == "__main__":
    unittest.main()
