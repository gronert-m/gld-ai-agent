"""The universe of a route card follows the template line "lstatus != k".

Added (2026-10-08, the lstatus universe). Owner report, 2026-10-08: "the
universe for potential_lf and nlfreason should be the out of labor force".
The VAR pages say to fill potential_lf and nlfreason only when lstatus = 3,
and the template block clears them with `replace potential_lf = . if
lstatus != 3`. But the route card took its universe from the scope of the
proposal, so a proposal with no scope said "universe everyone", and the
people outside the labor force were only a template row of the route table.

Now a route result with the template line "lstatus != k" and the approved
lstatus holds the template universe. The card names the group ("outside
the labor force (lstatus = 3)", "employed (lstatus = 1)"), the people asked
are the people of the group, and the people outside it count with "not
asked" and in the row of the route table of the people outside the
universe. A pending lstatus keeps the lines and adds one line. The values
of the result do not change.

The tests go in both directions. Every column, code, label and value in
here is invented (labor_fixtures, route_fixtures).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import labor_fixtures as lf  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import route_fixtures as rf  # noqa: E402
import schema_catalog as catalog  # noqa: E402
from test_labor_rules import LaborCase, execute, profile  # noqa: E402
from test_route_table_template_lines import (  # noqa: E402
    Agreement, _nlfreason_recode, gld_code, verifier_rows)
from test_template_adapter import output_schema  # noqa: E402
from test_variable_card import pointer, write_json  # noqa: E402

N = None
NAN = lf.NAN
PAD = " " * review.CARD_LABEL
OUTSIDE_LF = "outside the labor force (lstatus = 3)"
EMPLOYED = "employed (lstatus = 1)"


def empstat_routes(scope=None):
    """empstat from J1 and J2 (invented). The columns are the invented
    columns look and avail of labor_fixtures, so the profile and the types
    of the labor tests hold them."""
    questions = [rf.question("J1", "Did you work for pay for an employer?",
                             lf.YES_NO, page=40),
                 rf.question("J2", "Did you employ anyone?", lf.YES_NO, page=40)]
    bindings = [rf.binding("J1", "look", (1, 2)), rf.binding("J2", "avail", (1, 2))]
    routes = [rf.route(1, "paid employee", rf.test("J1", 1)),
              rf.route(3, "employer", rf.test("J1", 2), rf.test("J2", 1)),
              rf.route(4, "self-employed", rf.test("J1", 2), rf.test("J2", 2))]
    return rf.routes_proposal("empstat", questions, bindings, routes,
                              sources=("look", "avail"), scope=scope)


def empstat_rows():
    """(inputs, approved columns, expected empstat), each code by hand."""
    rows = [
        # lstatus, age, minlaborage, look, avail -> empstat
        (1, 30, 15, 1, NAN, 1),      # route 1
        (1, 40, 15, 2, 1, 3),        # route 2
        (1, 50, 15, 2, 2, 4),        # route 3
        (1, 35, 15, NAN, NAN, N),    # employed, no route fits
        (2, 30, 15, 1, NAN, N),      # unemployed: outside the universe
        (3, 30, 15, 2, 2, N),        # outside the labor force: outside
        (N, 10, 15, NAN, NAN, N),    # no lstatus: outside
    ]
    names = ("lstatus", "age", "minlaborage", "look", "avail")
    columns = {name: [row[index] for row in rows] for index, name in enumerate(names)}
    approved = {name: columns.pop(name) for name in lf.APPROVED}
    return columns, approved, [row[5] for row in rows]


def facts(lines, name):
    """The value of each fact line "name   value" of NUMBERS."""
    return [line[len(name):].strip() for line in block(lines, "NUMBERS")
            if line.startswith(name + " ")]


def block(lines, name):
    """The lines of one block of the card, from its label to the next rule."""
    start = next(index for index, line in enumerate(lines) if line.startswith(name))
    end = next(index for index in range(start + 1, len(lines))
               if set(lines[index]) == {"-"})
    return [line[len(PAD):] for line in lines[start:end]]


class UniverseCase(Agreement, LaborCase):
    """Route attempts with a choice of the approved columns of the run."""

    def attempt(self, proposal, rows, *, approved=None, pins=None, name="a-1"):
        """One checked attempt. ``approved`` names the approved columns that
        the run gives (all of NEEDS when None). ``pins`` gives the
        approved_inputs of result.json."""
        variable = proposal["variable"]
        columns, values, _expected = rows
        root = self.harmonization / "variables" / variable / "attempts" / name
        write_json(root / "task.json", {
            "schema_version": "1.0", "variable": variable, "attempt_id": name,
            "shared_payload": pointer(self.shared, self.shared.relative_to(
                self.harmonization).as_posix()),
        })
        write_json(root / "proposal.json", proposal)
        write_json(root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": variable,
            "proposal": pointer(root / "proposal.json"),
            "validation": {"schema_valid": True},
            "accepted_at_utc": "2026-10-08T12:00:00+00:00",
        })
        count = len(next(iter(columns.values())))
        before = {**columns, "hhid": [str(row) for row in range(count)],
                  "pid": [1] * count}
        names = catalog.NEEDS[variable] if approved is None else approved
        wanted = {item: values[item] for item in names}
        types = {**lf.TYPES, "zone": "numeric"}
        runtime_executor = executor.VariableRuntimeExecutor(
            proposal, before, column_types=types, categorical_profiles=profile(),
            approved_columns=wanted)
        checked = runtime.run_submission(
            {"variable": variable, "proposal": proposal},
            expected_variable=variable, before=before, available_columns=set(before),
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
                "approved_columns": sorted(wanted),
            },
            executor=runtime_executor, column_types=types)
        self.values = runtime_executor.last_execution.result.after[variable]
        review.persist_checked_attempt(
            root, checked, execution_display=runtime_executor.last_execution.display,
            approved_inputs=pins)
        return root

    def result(self, root):
        return json.loads((root / review.RESULT_RECORD).read_text())


class TheExecutorTests(unittest.TestCase):
    def test_the_people_outside_the_group_are_outside_the_universe(self):
        rows = verifier_rows()
        run = execute(lf.potential_lf_routes(), rows)
        # The values do not change: the hand values of the verifier rows.
        self.assertEqual(rows[2], run.result.after["potential_lf"])
        # By hand: two employed people and one unemployed person are outside
        # lstatus 3. They are outside the universe, and no route counts them.
        self.assertEqual({"rule": ["ne", "lstatus", 3], "rows": 3},
                         run.display["template_universe"])
        self.assertEqual(3, run.display["out_of_scope_rows"])
        self.assertEqual([1, 1, 0, 1],
                         [item["count"] for item in run.display["route_counts"]])
        # Only the labor-age line clears a person of the group.
        self.assertEqual([{"rule": ["labor_age_known"], "rows": 1}],
                         run.display["template_cleared"])
        self.assertEqual(1, run.display["no_true_route_rows"])

    def test_a_pending_lstatus_gives_no_record(self):
        # The other direction: without the approved lstatus the template
        # line waits. Nobody moves out of the universe, and the walk counts
        # stay as before.
        columns, _approved, _expected = verifier_rows()
        run = executor.execute_variable(lf.potential_lf_routes(), columns,
                                        column_types=lf.TYPES)
        self.assertNotIn("template_universe", run.display)
        self.assertEqual(0, run.display["out_of_scope_rows"])
        self.assertEqual([3, 2, 1, 1],
                         [item["count"] for item in run.display["route_counts"]])

    def test_a_variable_with_no_lstatus_line_gives_no_record(self):
        # educat7 has no template line "lstatus != k". An approved lstatus
        # in the run changes nothing.
        before = rf.educat7_rows(40)
        types = {**rf.TYPES}
        plain = executor.execute_variable(rf.educat7_routes(), before,
                                          column_types=types)
        lstatus = [1, 2, 3, None] * 10
        given = executor.execute_variable(rf.educat7_routes(), before,
                                          column_types=types,
                                          approved_columns={"lstatus": lstatus})
        self.assertNotIn("template_universe", given.display)
        self.assertEqual(plain.result.after["educat7"], given.result.after["educat7"])
        self.assertEqual(plain.display["out_of_scope_rows"],
                         given.display["out_of_scope_rows"])

    def test_the_values_are_the_values_of_the_template_line(self):
        # The values with the approved lstatus are the values by hand.
        for proposal, rows in ((lf.potential_lf_routes(), lf.potential_lf_rows()),
                               (lf.nlfreason_routes(), lf.nlfreason_rows()),
                               (empstat_routes(), empstat_rows())):
            with self.subTest(variable=proposal["variable"]):
                run = execute(proposal, rows)
                self.assertEqual(rows[2], run.result.after[proposal["variable"]])

    def test_the_values_equal_a_walk_of_everyone_then_the_template_lines(self):
        # The values do not change: a run with the approved lstatus gives
        # the values of a walk of everyone (lstatus pending), with the fixed
        # template lines applied after it, as before 2026-10-08.
        import checker_layer  # noqa: PLC0415
        import number_route_fixtures as nf  # noqa: PLC0415
        import template_adapter  # noqa: PLC0415
        lstatus = [1.0, 2.0, 3.0, None] * 10
        for variable in ("firmsize_l", "firmsize_u"):
            with self.subTest(variable=variable):
                proposal, columns = nf.firm_routes(variable), nf.firm_rows(40)
                self.assert_same(variable, proposal, columns, nf.TYPES,
                                 {"lstatus": lstatus}, checker_layer, template_adapter)
        with self.subTest(variable="wage_no_compen"):
            self.assert_same("wage_no_compen", nf.wage_routes(), nf.wage_rows(40),
                             nf.TYPES, {"lstatus": lstatus}, checker_layer,
                             template_adapter)
        for proposal, rows in ((lf.potential_lf_routes(), lf.potential_lf_rows()),
                               (lf.nlfreason_routes(), lf.nlfreason_rows())):
            with self.subTest(variable=proposal["variable"]):
                columns, approved, _expected = rows
                self.assert_same(proposal["variable"], proposal, columns, lf.TYPES,
                                 approved, checker_layer, template_adapter)

    def assert_same(self, variable, proposal, columns, types, approved,
                    checker_layer, template_adapter):
        wanted = {name: approved[name] for name in catalog.NEEDS[variable]
                  if name in approved}
        given = executor.execute_variable(proposal, columns, column_types=types,
                                          approved_columns=wanted)
        walked = executor.execute_variable(proposal, columns, column_types=types)
        self.assertNotIn("template_universe", walked.display)
        self.assertIn("template_universe", given.display)
        cleared, _rows, pending = checker_layer.apply_fixed_rules(
            variable, walked.result.after[variable],
            template_adapter.fixed_rules(variable), wanted)
        self.assertEqual((), pending)
        self.assertEqual(cleared, given.result.after[variable])
        self.assertTrue(given.display["template_universe"]["rows"])


class TheCardTests(UniverseCase):
    def test_a_potential_lf_card_with_scope_everyone(self):
        proposal = lf.potential_lf_routes()
        self.assertEqual({"always": True}, proposal["scope"]["applies_if"])
        lines = self.card(self.attempt(proposal, verifier_rows()))
        self.assertEqual([OUTSIDE_LF], facts(lines, "universe"))
        self.assertEqual([OUTSIDE_LF], block(lines, "UNIVERSE")[:1])
        # By hand: five people have lstatus 3.
        self.assertEqual(["5"], facts(lines, "people asked"))
        self.assertIn(PAD + f"{review._NOT_ASKED}{3:>8,}", lines)
        table = self.assert_agree(lines, proposal, gld_code)
        self.assertEqual([
            ("1", "searched, not available", 1),
            ("2", "available, did not search", 1),
            ("3", "searched and available", 0),
            ("4", "neither", 1),
            ("-", "outside the universe (lstatus != 3)", 3),
            ("-", "template line: age < minlaborage", 1),
            ("-", "no route fits", 1)], table)
        self.assertNotIn("template line: lstatus is not 3", "\n".join(lines))
        self.assertNotIn(review.UNIVERSE_PENDING, "\n".join(lines))
        self.assertNotIn("everyone", "\n".join(block(lines, "NUMBERS")))

    def test_an_nlfreason_card_with_scope_everyone(self):
        proposal = lf.nlfreason_routes()
        self.assertEqual({"always": True}, proposal["scope"]["applies_if"])
        rows = lf.nlfreason_rows()
        lines = self.card(self.attempt(proposal, rows))
        self.assertEqual([OUTSIDE_LF], facts(lines, "universe"))
        self.assertEqual([OUTSIDE_LF], block(lines, "UNIVERSE")[:1])
        group = sum(1 for status in rows[1]["lstatus"] if status == 3)
        self.assertEqual(len(rows[1]["lstatus"]) - 2, group)
        self.assertEqual([str(group)], facts(lines, "people asked"))
        table = self.assert_agree(lines, proposal, gld_code)
        self.assertIn(("-", "outside the universe (lstatus != 3)", 2), table)
        self.assertFalse([row for row in table if row[1].startswith("template line")])
        result = self.result(self.root_of("nlfreason"))
        self.assertEqual({"rule": ["ne", "lstatus", 3], "rows": 2},
                         result["diagnostics"]["template_universe"])

    def test_an_empstat_card_names_the_employed(self):
        proposal = empstat_routes()
        lines = self.card(self.attempt(proposal, empstat_rows()))
        self.assertEqual(empstat_rows()[2], self.values)
        self.assertEqual([EMPLOYED], facts(lines, "universe"))
        self.assertEqual([EMPLOYED], block(lines, "UNIVERSE")[:1])
        self.assertEqual(["4"], facts(lines, "people asked"))
        table = self.assert_agree(lines, proposal, gld_code)
        self.assertEqual([
            ("1", "paid employee", 1),
            ("2", "employer", 1),
            ("3", "self-employed", 1),
            ("-", "outside the universe (lstatus != 1)", 3),
            ("-", "no route fits", 1)], table)

    def test_a_narrower_scope_keeps_its_words_after_the_group(self):
        # The scope tests the invented raw column zone. Its words follow
        # the group words, and the people asked are the people of both.
        proposal = lf.potential_lf_routes()
        proposal["sources"].append({"id": "zone", "kind": "raw_answer",
                                    "missing_codes": []})
        proposal["scope"]["applies_if"] = {"input": {"source_id": "zone"},
                                           "operator": "eq", "value": 1}
        columns, approved, expected = verifier_rows()
        # By hand: the first person (lstatus 3) is in zone 2, so outside the
        # scope; the other seven are in zone 1.
        columns["zone"] = [2, 1, 1, 1, 1, 1, 1, 1]
        expected = [N] + expected[1:]
        lines = self.card(self.attempt(proposal, (columns, approved, expected)))
        self.assertEqual(expected, self.values)
        words = OUTSIDE_LF + " and column zone = 1"
        self.assertEqual([words], facts(lines, "universe"))
        self.assertEqual([words], block(lines, "UNIVERSE")[:1])
        self.assertEqual(["4"], facts(lines, "people asked"))
        self.assertIn(PAD + f"{review._NOT_ASKED}{4:>8,}", lines)
        table = self.assert_agree(lines, proposal, gld_code)
        self.assertIn(("-", "outside the universe (not (lstatus == 3 & zone == 1))",
                       4), table)

    def test_the_words_of_a_scope_on_the_group(self):
        # The words of lstatus_universe for each form of scope, with a
        # result that holds the template universe (no run needed).
        result = {"diagnostics": {"template_universe": {
            "rule": ["ne", "lstatus", 3], "rows": 0}}}
        age = {"input": {"gld_variable": "age"}, "operator": "ge", "value": 20}
        cases = (
            ({"always": True}, OUTSIDE_LF, lf.OUTSIDE),
            (lf.OUTSIDE, OUTSIDE_LF, lf.OUTSIDE),
            ({"all": [lf.OUTSIDE, age]}, OUTSIDE_LF + " and approved age >= 20",
             {"all": [lf.OUTSIDE, age]}),
            (age, OUTSIDE_LF + " and approved age >= 20", {"all": [lf.OUTSIDE, age]}),
            (lf.EMPLOYED, OUTSIDE_LF + " and approved lstatus = 1",
             {"all": [lf.OUTSIDE, lf.EMPLOYED]}),
        )
        for scope, words, shown in cases:
            with self.subTest(scope=scope):
                proposal = lf.potential_lf_routes()
                proposal["scope"]["applies_if"] = copy.deepcopy(scope)
                status, text, view = review.lstatus_universe(proposal, result)
                self.assertEqual(("applied", words), (status, text))
                self.assertEqual(shown, view["scope"]["applies_if"])
                # The proposal itself does not change.
                self.assertEqual(scope, proposal["scope"]["applies_if"])
        # A variable with no lstatus line, or no result, keeps its lines.
        self.assertEqual("", review.lstatus_universe(rf.educat7_routes(), result)[0])
        self.assertEqual("", review.lstatus_universe(lf.potential_lf_routes(), None)[0])

    def test_a_pending_lstatus_shows_the_pending_line(self):
        # Without the approved lstatus the card keeps its lines: the scope
        # words, everyone asked, and the template lines that wait.
        proposal = lf.nlfreason_routes()
        rows = lf.nlfreason_rows()
        lines = self.card(self.attempt(proposal, rows, approved=()))
        self.assertEqual(["everyone", review.UNIVERSE_PENDING],
                         block(lines, "UNIVERSE")[:2])
        self.assertEqual(1, "\n".join(lines).count(review.UNIVERSE_PENDING))
        self.assertEqual(["everyone"], facts(lines, "universe"))
        self.assertEqual([str(len(rows[1]["lstatus"]))], facts(lines, "people asked"))
        self.assert_agree(lines, proposal, gld_code)
        self.assertNotIn("template_universe",
                         self.result(self.root_of("nlfreason"))["diagnostics"])

    def test_a_result_saved_before_the_change_keeps_its_lines(self):
        # The other direction of the pending line: a result whose
        # approved_inputs name lstatus but that has no template universe
        # (a result saved before 2026-10-08) keeps its lines and gets no
        # pending line.
        proposal = lf.nlfreason_routes()
        lines = self.card(self.attempt(proposal, lf.nlfreason_rows(), approved=(),
                                       pins={"lstatus": "d" * 64}))
        self.assertEqual(["everyone"], facts(lines, "universe"))
        self.assertNotIn(review.UNIVERSE_PENDING, "\n".join(lines))

    def root_of(self, variable, name="a-1"):
        return self.harmonization / "variables" / variable / "attempts" / name


class TheOtherVariableTests(UniverseCase):
    def test_a_variable_with_no_lstatus_line_keeps_its_universe(self):
        from test_category_routes import RouteCase  # noqa: PLC0415
        case = RouteCase("setUp")
        case.setUp()
        self.addCleanup(case.doCleanups)
        root = case.attempt(rf.school_universe_routes(), rf.school_rows(40))
        lines = case.card(root)
        scope = rf.school_universe_routes()["scope"]["applies_if"]
        words = review._condition_text(scope)
        self.assertEqual([words], facts(lines, "universe"))
        self.assertEqual([words], block(lines, "UNIVERSE")[:1])
        self.assertNotIn(review.UNIVERSE_PENDING, "\n".join(lines))
        self.assertNotIn("template_universe", self.result(root)["diagnostics"])
        root = case.attempt(rf.educat7_routes(), rf.educat7_rows(40), name="a-2")
        lines = case.card(root)
        self.assertEqual(["everyone"], facts(lines, "universe"))
        self.assertNotIn(review.UNIVERSE_PENDING, "\n".join(lines))


class TheRecordTests(UniverseCase):
    def test_a_bad_record_is_refused_on_read(self):
        root = self.attempt(lf.potential_lf_routes(), verifier_rows())
        path = root / review.RESULT_RECORD
        good = self.result(root)

        def broken(change):
            result = copy.deepcopy(good)
            change(result["diagnostics"]["template_universe"])
            return result

        cases = {
            "another rule": broken(lambda d: d.update(rule=["ne", "lstatus", 1])),
            "another input": broken(lambda d: d.update(rule=["ne", "lstatus_year", 3])),
            "a code that is a bool": broken(
                lambda d: d.update(rule=["ne", "lstatus", True])),
            "more rows than outside": broken(lambda d: d.update(rows=4)),
            "rows below 0": broken(lambda d: d.update(rows=-1)),
            "an extra key": broken(lambda d: d.update(extra=1)),
            "no rule": broken(lambda d: d.pop("rule")),
        }
        for name, result in cases.items():
            with self.subTest(case=name):
                write_json(path, result)
                with self.assertRaisesRegex(review.ProposalReviewError,
                                            "valid template universe"):
                    review.inspect_attempt(root)
        write_json(path, good)
        self.assertEqual("review", review.inspect_attempt(root).next_action)

    def test_a_record_on_a_variable_with_no_lstatus_line_is_refused(self):
        from test_category_routes import RouteCase  # noqa: PLC0415
        case = RouteCase("setUp")
        case.setUp()
        self.addCleanup(case.doCleanups)

        def with_record(display):
            return {**display, "template_universe": {"rule": ["ne", "lstatus", 3],
                                                     "rows": 0}}

        with self.assertRaisesRegex(review.ProposalReviewError,
                                    "valid template universe"):
            case.attempt(rf.educat7_routes(), rf.educat7_rows(40), display=with_record)

    def test_a_record_on_a_result_with_no_routes_is_refused(self):
        root = self.attempt(lf.potential_lf_routes(), verifier_rows())
        held = self.result(root)["diagnostics"]["template_universe"]
        recode = _nlfreason_recode()
        other = self.attempt(recode, lf.nlfreason_rows(), name="a-2")
        result = self.result(other)
        self.assertNotIn("template_universe", result["diagnostics"])
        result["diagnostics"]["template_universe"] = held
        write_json(other / review.RESULT_RECORD, result)
        with self.assertRaisesRegex(review.ProposalReviewError, "valid route counts"):
            review.inspect_attempt(other)


if __name__ == "__main__":
    unittest.main()
