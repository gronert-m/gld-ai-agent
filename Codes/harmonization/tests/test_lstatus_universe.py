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

CHANGED (2026-10-08, check round 1): the card with no routes (a recode, a
copy or an operation) follows the template line too (TheRecodeTests). The
test of a record on a recode result changed: see its CHANGED note.

CHANGED (2026-10-08, check round 2): the card of an automatic variable
takes the universe of its parent (TheAutomaticCardTests). No assertion of
an earlier test changed.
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
    Agreement, _nlfreason_recode, gld_code, numbers_rows, verifier_rows)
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
        # CHANGED (2026-10-09, the lstatus group): the record also holds
        # "answered", the people outside the group whose value the routes
        # give before the line blanks it. By hand: each of the three fits a
        # route (routes 1, 2 and 3). The record was {"rule", "rows"}.
        self.assertEqual({"rule": ["ne", "lstatus", 3], "rows": 3, "answered": 3},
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
        # CHANGED (2026-10-09, the lstatus group): and "answered". By hand:
        # the employed person gives R1 = 1 and the unemployed person R2 =
        # 1, so both have a route value. The record was {"rule", "rows"}.
        self.assertEqual({"rule": ["ne", "lstatus", 3], "rows": 2, "answered": 2},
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

    def test_a_recode_result_holds_its_record_and_a_bad_one_is_refused(self):
        # CHANGED (2026-10-08, check round 1): this test was
        # test_a_record_on_a_result_with_no_routes_is_refused. It asserted
        # that a recode result has no template universe, and that the
        # record of a route result on it gives "valid route counts". The
        # check found that a recode card of nlfreason still said "universe
        # everyone". The owner's request, "the universe for potential_lf and
        # nlfreason should be the out of labor force", names no form of
        # card, so a recode result now holds its own record. The refusal
        # stays for a bad record on a recode result.
        root = self.attempt(lf.potential_lf_routes(), verifier_rows())
        held = self.result(root)["diagnostics"]["template_universe"]
        other = self.attempt(_nlfreason_recode(), lf.nlfreason_rows(), name="a-2")
        path = other / review.RESULT_RECORD
        good = self.result(other)
        # By hand: one employed and one unemployed person.
        # CHANGED (2026-10-09, the lstatus group): and "answered". By hand:
        # the employed person has why_na 1, which maps; the unemployed
        # person has no why_na. The record was {"rule", "rows"}. The cases
        # below also refuse an "answered" above "rows".
        self.assertEqual({"rule": ["ne", "lstatus", 3], "rows": 2, "answered": 1},
                         good["diagnostics"]["template_universe"])
        self.assertEqual("review", review.inspect_attempt(other).next_action)
        # The record of the route result has 3 rows, more than the 2 people
        # outside the universe of the recode result.
        self.assertEqual(3, held["rows"])
        cases = {"the record of the route result": held,
                 "another rule": {"rule": ["ne", "lstatus", 1], "rows": 2},
                 "an extra key": {**good["diagnostics"]["template_universe"],
                                  "extra": 1},
                 "more answers than people": {"rule": ["ne", "lstatus", 3],
                                              "rows": 2, "answered": 3},
                 "an answer count that is no count": {
                     "rule": ["ne", "lstatus", 3], "rows": 2, "answered": True}}
        for name, record in cases.items():
            with self.subTest(case=name):
                result = copy.deepcopy(good)
                result["diagnostics"]["template_universe"] = record
                write_json(path, result)
                with self.assertRaisesRegex(review.ProposalReviewError,
                                            "valid template universe"):
                    review.inspect_attempt(other)
        write_json(path, good)
        self.assertEqual("review", review.inspect_attempt(other).next_action)


def potential_lf_recode():
    """potential_lf as a recode of the one invented question look: 1 gives
    1 (Yes) and 2 gives 0 (No). Added (2026-10-08, check round 1)."""
    from test_schema_catalog import base  # noqa: PLC0415
    proposal = base("potential_lf")
    proposal["sources"] = [{"id": "look", "kind": "raw_answer", "missing_codes": []}]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "look",
        "mapping": [{"source_codes": [1], "target": 1, "evidence_refs": ["e1"]},
                    {"source_codes": [2], "target": 0, "evidence_refs": ["e1"]}],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "The invented survey asks one question."}
    return proposal


def empstat_recode():
    """empstat as a recode of the one invented question look: 1 gives 1
    (paid employee) and 2 gives 4 (self-employed). Added (2026-10-08, check
    round 1)."""
    proposal = potential_lf_recode()
    proposal["variable"] = "empstat"
    proposal["construction"]["mapping"] = [
        {"source_codes": [1], "target": 1, "evidence_refs": ["e1"]},
        {"source_codes": [2], "target": 4, "evidence_refs": ["e1"]}]
    return proposal


class TheRecodeTests(UniverseCase):
    """The universe of a card with no routes follows the template line too.

    Added (2026-10-08, check round 1). The check found that a recode card
    of nlfreason, in the scripted D2a whole run and with the approved
    lstatus, said "universe everyone" and counted everyone as asked. The
    pipeline gives a recode to a "one question" variable. Owner,
    2026-10-08: "the universe for potential_lf and nlfreason should be the
    out of labor force". The values do not change."""

    def test_the_executor_counts_the_people_outside_the_group(self):
        columns, approved, _expected = lf.nlfreason_rows()
        given = executor.execute_variable(_nlfreason_recode(), columns,
                                          column_types=lf.TYPES,
                                          approved_columns=approved)
        pending = executor.execute_variable(_nlfreason_recode(), columns,
                                            column_types=lf.TYPES)
        # By hand: R1 alone gives 1 and 4 to the first two people. The code
        # 9 has no mapping. The employed person (R1 = 1) is cleared.
        self.assertEqual([1, 4, N, N, N, N, N, N, N],
                         given.result.after["nlfreason"])
        # CHANGED (2026-10-09, the lstatus group): and "answered", the
        # employed person whose R1 gives 1 before the line blanks it. The
        # record was {"rule", "rows"}.
        self.assertEqual({"rule": ["ne", "lstatus", 3], "rows": 2, "answered": 1},
                         given.display["template_universe"])
        self.assertEqual(2, given.display["out_of_scope_rows"])
        self.assertEqual(0, given.display["scope_unknown_rows"])
        self.assertEqual(0, given.display["answered_anyway_rows"])
        # The other direction: the pending run walks everyone. Its values
        # with the template lines applied after it are the same values, and
        # the unmapped count does not change.
        import checker_layer  # noqa: PLC0415
        import template_adapter  # noqa: PLC0415
        self.assertNotIn("template_universe", pending.display)
        self.assertEqual(0, pending.display["out_of_scope_rows"])
        cleared, _rows, waits = checker_layer.apply_fixed_rules(
            "nlfreason", pending.result.after["nlfreason"],
            template_adapter.fixed_rules("nlfreason"), approved)
        self.assertEqual((), waits)
        self.assertEqual(cleared, given.result.after["nlfreason"])
        self.assertEqual(1, given.display["unmapped_rows"])
        self.assertEqual(pending.display["unmapped_rows"],
                         given.display["unmapped_rows"])

    def test_a_recode_with_no_lstatus_line_gives_no_record(self):
        # subnatid1 has no template line "lstatus != k". An approved
        # lstatus in the run changes nothing.
        from test_variable_executor import TYPES, name_recode  # noqa: PLC0415
        before = {"Region_name": ["Alpha", "Beta", "Gamma", None]}
        plain = executor.execute_variable(name_recode(), before, column_types=TYPES)
        given = executor.execute_variable(name_recode(), before, column_types=TYPES,
                                          approved_columns={"lstatus": [1, 2, 3, N]})
        self.assertNotIn("template_universe", given.display)
        self.assertEqual(plain.result.after["subnatid1"],
                         given.result.after["subnatid1"])
        for name in ("out_of_scope_rows", "scope_unknown_rows", "unmapped_rows"):
            self.assertEqual(plain.display[name], given.display[name])
        result = {"diagnostics": {"out_of_scope_rows": 0}}
        self.assertEqual(("", ""), review.lstatus_universe(name_recode(), result)[:2])

    def test_an_nlfreason_recode_card_with_scope_everyone(self):
        proposal = _nlfreason_recode()
        self.assertEqual({"always": True}, proposal["scope"]["applies_if"])
        lines = self.card(self.attempt(proposal, lf.nlfreason_rows()))
        self.assertEqual([1, 4, N, N, N, N, N, N, N], self.values)
        self.assertEqual([OUTSIDE_LF], facts(lines, "universe"))
        # By hand: seven people have lstatus 3, and two do not.
        self.assertEqual(["7"], facts(lines, "people asked"))
        asked, rows = numbers_rows(lines)
        self.assertEqual(7, sum(rows.values()))
        self.assertEqual(5, rows["Blank"])
        self.assertIn(PAD + f"{review._NOT_ASKED}{2:>8,}", lines)
        text = "\n".join(lines)
        self.assertNotIn("do not add up", text)
        self.assertNotIn(review.UNIVERSE_PENDING, text)
        self.assertNotIn("everyone", "\n".join(block(lines, "NUMBERS")))

    def test_a_potential_lf_recode_card_with_scope_everyone(self):
        lines = self.card(self.attempt(potential_lf_recode(), verifier_rows()))
        # By hand: look gives 1, 0, 0 to the first three people. lstatus
        # clears the next three, and the labor age clears the seventh.
        self.assertEqual([1, 0, 0, N, N, N, N, 1], self.values)
        self.assertEqual([OUTSIDE_LF], facts(lines, "universe"))
        self.assertEqual(["5"], facts(lines, "people asked"))
        asked, rows = numbers_rows(lines)
        self.assertEqual({"0 No": 2, "1 Yes": 2, "Blank": 1}, rows)
        self.assertEqual(asked, sum(rows.values()))
        self.assertIn(PAD + f"{review._NOT_ASKED}{3:>8,}", lines)
        self.assertNotIn("do not add up", "\n".join(lines))

    def test_an_empstat_recode_card_names_the_employed(self):
        lines = self.card(self.attempt(empstat_recode(), empstat_rows()))
        # By hand: look gives 1, 4, 4 to the first three employed people;
        # the fourth has no answer. The template line clears the others.
        self.assertEqual([1, 4, 4, N, N, N, N], self.values)
        self.assertEqual([EMPLOYED], facts(lines, "universe"))
        self.assertEqual(["4"], facts(lines, "people asked"))
        asked, rows = numbers_rows(lines)
        self.assertEqual(4, sum(rows.values()))
        self.assertEqual(1, rows["Blank"])
        self.assertIn(PAD + f"{review._NOT_ASKED}{3:>8,}", lines)
        self.assertNotIn("do not add up", "\n".join(lines))

    def test_a_narrower_scope_keeps_its_words_after_the_group(self):
        proposal = _nlfreason_recode()
        proposal["sources"].append({"id": "zone", "kind": "raw_answer",
                                    "missing_codes": []})
        proposal["scope"]["applies_if"] = {"input": {"source_id": "zone"},
                                           "operator": "eq", "value": 1}
        columns, approved, _expected = lf.nlfreason_rows()
        # By hand: the first person (lstatus 3) is in zone 2, so outside the
        # scope; the other eight are in zone 1.
        columns["zone"] = [2, 1, 1, 1, 1, 1, 1, 1, 1]
        lines = self.card(self.attempt(proposal, (columns, approved, None)))
        self.assertEqual([N, 4, N, N, N, N, N, N, N], self.values)
        # The card with no routes keeps its Stata-like words of the scope.
        self.assertEqual([OUTSIDE_LF + " and zone == 1"], facts(lines, "universe"))
        self.assertEqual(["6"], facts(lines, "people asked"))
        self.assertIn(PAD + f"{review._NOT_ASKED}{3:>8,}", lines)
        self.assertNotIn("do not add up", "\n".join(lines))

    def test_a_pending_lstatus_shows_the_pending_line(self):
        # Without the approved lstatus the card keeps its lines, and the
        # pending line follows the universe line.
        lines = self.card(self.attempt(_nlfreason_recode(), lf.nlfreason_rows(),
                                       approved=()))
        numbers = block(lines, "NUMBERS")
        self.assertEqual(["universe       everyone",
                          " " * review.FACT_WIDTH + review.UNIVERSE_PENDING,
                          "people asked   9"], numbers[:3])
        self.assertEqual(1, "\n".join(lines).count(review.UNIVERSE_PENDING))
        self.assertEqual(["everyone"], facts(lines, "universe"))
        self.assertNotIn("template_universe",
                         self.result(self.root_of("nlfreason"))["diagnostics"])

    def test_a_result_saved_before_the_change_keeps_its_lines(self):
        # The other direction of the pending line: approved_inputs name
        # lstatus, but the result has no template universe.
        lines = self.card(self.attempt(_nlfreason_recode(), lf.nlfreason_rows(),
                                       approved=(), pins={"lstatus": "d" * 64}))
        self.assertEqual(["everyone"], facts(lines, "universe"))
        self.assertEqual(["9"], facts(lines, "people asked"))
        self.assertNotIn(review.UNIVERSE_PENDING, "\n".join(lines))

    def root_of(self, variable, name="a-1"):
        return self.harmonization / "variables" / variable / "attempts" / name


def parent_recode(variable, targets, scope=None):
    """``variable`` as a recode of the one invented question look: 1 gives
    targets[0] and 2 gives targets[1]. Added (2026-10-08, check round 2)."""
    from test_schema_catalog import base  # noqa: PLC0415
    proposal = base(variable)
    proposal["sources"] = [{"id": "look", "kind": "raw_answer", "missing_codes": []}]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "look",
        "mapping": [{"source_codes": [1], "target": targets[0],
                     "evidence_refs": ["e1"]},
                    {"source_codes": [2], "target": targets[1],
                     "evidence_refs": ["e1"]}],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "The invented survey asks one question."}
    if scope is not None:
        proposal["scope"]["applies_if"] = scope
    return proposal


# Invented rows of the automatic card tests: the answer to look and the
# approved lstatus of eight people. The first four are employed.
AUTO_LOOK = [1, 2, 1, 2, 1, 2, N, N]
AUTO_LSTATUS = [1, 1, 1, 1, 2, 3, 3, N]


class TheAutomaticCardTests(unittest.TestCase):
    """The card of an automatic variable takes the universe of its parent.

    Added (2026-10-08, check round 2). The check found that the card of
    industrycat4 copied the counts of an industrycat10 result with the
    template universe, but kept the words "universe everyone": the card
    said "people asked 2" and "not asked (outside the universe) 2" under
    "universe everyone". The card now names the group of the parent, as
    the card of the parent does. A parent with no template universe keeps
    the lines of the card. Owner, 2026-10-08: "the universe for
    potential_lf and nlfreason should be the out of labor force"."""

    def setUp(self):
        import test_payload_builder as payload_fixtures  # noqa: PLC0415
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant()
        self.survey = self.case.survey.resolve()

    def card(self, variable, proposal, *, lstatus=True):
        """The card of ``variable``, from a parent recode run with or
        without the approved lstatus. Returns the lines and the values of
        the parent."""
        import code_cards  # noqa: PLC0415
        import constructions  # noqa: PLC0415
        from test_automatic_variables import identity, inputs, screen  # noqa: PLC0415
        parent_name = constructions.AUTOMATIC_PARENT[variable]
        given = {"lstatus": list(AUTO_LSTATUS)} if lstatus else {}
        # A scope on lstatus declares lstatus as a dependency, so the run
        # gives it as a dependency column, not as an approved column.
        named = "lstatus" in proposal["dependencies"]
        run = executor.execute_variable(
            proposal, {"look": list(AUTO_LOOK)}, column_types={"look": "numeric"},
            dependency_columns=given if named else None,
            dependency_revisions=proposal["dependency_revisions"] if named else None,
            approved_columns=None if named else given)
        values = run.result.after[parent_name]
        parent = code_cards.ParentState(
            name=parent_name, decision="approved", attempt="parent-attempt-1",
            values=list(values), identity=identity(), proposal=proposal,
            diagnostics=review._variable_diagnostics(run.display))
        shown, lines = screen(None)
        outcome = code_cards.automatic_step(self.survey, variable, parent,
                                            inputs=inputs(len(values)),
                                            screen=shown)
        self.assertEqual("paused", outcome, "\n".join(lines))
        return lines, values

    def test_an_industrycat4_card_names_the_employed(self):
        lines, values = self.card(
            "industrycat4", parent_recode("industrycat10", (1, 10)))
        # By hand: look gives 1 and 10 to the four employed people. The
        # template line clears the other four.
        self.assertEqual([1, 10, 1, 10, N, N, N, N], values)
        self.assertEqual([EMPLOYED], facts(lines, "universe"))
        self.assertEqual(["4"], facts(lines, "people asked"))
        asked, rows = numbers_rows(lines)
        self.assertEqual({"1 Agriculture": 2, "2 Industry": 0, "3 Services": 0,
                          "4 Other": 2, "Blank": 0}, rows)
        self.assertEqual(4, sum(rows.values()))
        self.assertIn(PAD + f"{review._NOT_ASKED}{4:>8,}", lines)
        numbers = "\n".join(block(lines, "NUMBERS"))
        self.assertNotIn("everyone", numbers)
        self.assertNotIn("do not add up", "\n".join(lines))

    def test_an_occup_skill_card_names_the_employed(self):
        lines, values = self.card("occup_skill", parent_recode("occup", (1, 9)))
        self.assertEqual([1, 9, 1, 9, N, N, N, N], values)
        self.assertEqual([EMPLOYED], facts(lines, "universe"))
        self.assertEqual(["4"], facts(lines, "people asked"))
        asked, rows = numbers_rows(lines)
        # By hand: occup 1 (Managers) gives 3 and occup 9 (Elementary
        # occupations) gives 1.
        self.assertEqual({"1 Low skill": 2, "2 Medium skill": 0,
                          "3 High skill": 2, "Blank": 0}, rows)
        self.assertIn(PAD + f"{review._NOT_ASKED}{4:>8,}", lines)
        self.assertNotIn("everyone", "\n".join(block(lines, "NUMBERS")))
        self.assertNotIn("do not add up", "\n".join(lines))

    def test_a_parent_scope_on_the_group_names_the_group(self):
        # The agent wrote the scope lstatus == 1. The counts do not change,
        # and the words are the words of the card of the parent.
        scope = {"input": {"gld_variable": "lstatus"}, "operator": "eq", "value": 1}
        proposal = parent_recode("industrycat10", (1, 10), scope=scope)
        proposal["dependencies"] = ["lstatus"]
        proposal["dependency_revisions"] = {"lstatus": "a" * 64}
        lines, _values = self.card("industrycat4", proposal)
        self.assertEqual([EMPLOYED], facts(lines, "universe"))
        self.assertEqual(["4"], facts(lines, "people asked"))
        self.assertIn(PAD + f"{review._NOT_ASKED}{4:>8,}", lines)
        self.assertNotIn("do not add up", "\n".join(lines))

    def test_a_parent_without_the_approved_lstatus_keeps_the_lines(self):
        # The other direction: the parent result has no template universe,
        # so the card keeps "universe everyone" and counts everyone. The
        # pending line stays on the card of the parent.
        lines, values = self.card(
            "industrycat4", parent_recode("industrycat10", (1, 10)), lstatus=False)
        self.assertEqual([1, 10, 1, 10, 1, 10, N, N], values)
        self.assertEqual(["everyone"], facts(lines, "universe"))
        self.assertEqual(["8"], facts(lines, "people asked"))
        asked, rows = numbers_rows(lines)
        self.assertEqual({"1 Agriculture": 3, "2 Industry": 0, "3 Services": 0,
                          "4 Other": 3, "Blank": 2}, rows)
        text = "\n".join(lines)
        self.assertNotIn(review._NOT_ASKED, text)
        self.assertNotIn(review.UNIVERSE_PENDING, text)
        self.assertNotIn("lstatus", "\n".join(block(lines, "NUMBERS")))

    def test_a_parent_with_no_lstatus_line_keeps_its_universe(self):
        # educat7 has no template line "lstatus != k". An approved lstatus
        # in the run changes nothing on the card of educat5.
        lines, values = self.card("educat5", parent_recode("educat7", (1, 7)))
        self.assertEqual([1, 7, 1, 7, 1, 7, N, N], values)
        self.assertEqual(["everyone"], facts(lines, "universe"))
        self.assertEqual(["8"], facts(lines, "people asked"))
        text = "\n".join(lines)
        self.assertNotIn(review._NOT_ASKED, text)
        self.assertNotIn("lstatus", "\n".join(block(lines, "NUMBERS")))


if __name__ == "__main__":
    unittest.main()
