"""The fixed template lines and the labor-age rule in Python (build B1).

Added (2026-09-30, B1 run loop). Spec R5: "Apply the fixed lines of the GLD
template blocks, for example `replace empstat = . if lstatus != 1`, in
Python too, so that Python and Stata give the same rows." Decision D1: "the
run applies the GLD labor-age rule to lstatus: lstatus is missing when age
is below minlaborage or blank. Python and Stata apply it the same way."

Every column and value in here is invented. test_run_stata_parity.py runs
the same rules in Stata.
"""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer as checks  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_runtime  # noqa: E402
import schema_catalog  # noqa: E402
import template_adapter  # noqa: E402
from test_checker_layer import context, finding  # noqa: E402
from test_schema_catalog import lstatus_routing  # noqa: E402
from test_template_adapter import render  # noqa: E402
from test_variable_executor import copy_proposal  # noqa: E402

NAN = float("nan")
N = None
# An invented result revision of an approved dependency.
SHA = "d" * 64

# The fixed lines of the pinned template after the slot (read on 0950e05).
EXPECTED = {
    "contract": (("ne", "lstatus", 1),),
    "empstat": (("ne", "lstatus", 1),),
    "firmsize_l": (("ne", "lstatus", 1),),
    "firmsize_u": (("ne", "lstatus", 1),),
    "industrycat10": (("ne", "lstatus", 1),),
    "industrycat_isic": (("ne", "lstatus", 1),),
    "lstatus": (("labor_age",),),
    "nlfreason": (("ne", "lstatus", 3),),
    "occup": (("ne", "lstatus", 1),),
    "occup_isco": (("ne", "lstatus", 1),),
    "ocusec": (("ne", "lstatus", 1),),
    "potential_lf": (("labor_age_known",), ("ne", "lstatus", 3)),
    "underemployment": (("labor_age_known",), ("ne", "lstatus", 1)),
    "unempldur_l": (("ne", "lstatus", 2),),
    "unempldur_u": (("ne", "lstatus", 2),),
    "unitwage": (("missing", "wage_no_compen"),),
    "wage_no_compen": (("ne", "lstatus", 1),),
    "whours": (("ne", "lstatus", 1),),
}


def hours():
    """An invented whours copy of the column hours."""
    return copy_proposal(variable="whours", column="hours", conversion="identity")


def age_scoped(proposal):
    """The proposal with the scope age >= 15 and the declared dependency
    age, with an invented pin.

    Added (2026-10-01, B1 run loop, verifier round 2)."""
    proposal["scope"]["applies_if"] = {"input": {"gld_variable": "age"},
                                       "operator": "ge", "value": 15}
    proposal["dependencies"] = ["age"]
    proposal["dependency_revisions"] = {"age": SHA}
    return proposal


def lstatus_proposal():
    """The routing proposal of the Stata smoke test, with its fallback route."""
    proposal = lstatus_routing()
    fallback = copy.deepcopy(proposal["construction"]["routes"][0])
    fallback["when"] = {"always": True}
    fallback["questionnaire_when"] = {"always": True}
    fallback["assign"]["value"] = 3
    proposal["construction"]["routes"].append(fallback)
    return proposal


class TemplateRuleTests(unittest.TestCase):
    def test_the_fixed_rules_of_the_active_variables(self):
        for variable in schema_catalog.catalog_scopes()["active"]:
            with self.subTest(variable=variable):
                self.assertEqual(EXPECTED.get(variable, ()),
                                 template_adapter.fixed_rules(variable))
        # The other direction: GEO has no fixed line.
        self.assertEqual((), template_adapter.fixed_rules("subnatid1"))
        self.assertEqual((), template_adapter.fixed_rules("urban"))

    def template_with(self, line: str) -> template_adapter.Template:
        text = template_adapter.Template.from_path().text
        anchor = "replace empstat = . if lstatus != 1"
        self.assertEqual(1, text.count(anchor))
        return template_adapter.Template.parse(
            text.replace(anchor, anchor + "\n\t" + line))

    def test_an_unknown_line_after_the_slot_raises(self):
        for line in ("replace empstat = 2 if lstatus != 1",
                     "replace empstat = . if lstatus == 1",
                     "replace empstat = . if lstatus != 1 & age > 15",
                     "replace occup = . if lstatus != 1",
                     "recode empstat (5 = 4)",
                     "gen byte helper = 1"):
            with self.subTest(line=line):
                with self.assertRaises(template_adapter.TemplateError):
                    template_adapter.fixed_rules("empstat", self.template_with(line))

    def test_a_comment_or_label_line_after_the_slot_passes(self):
        for line in ("* an invented comment", "/* an invented note */",
                     'label var empstat "Invented label"', "la de lblx 1 \"x\"",
                     "count", "preserve", "restore"):
            with self.subTest(line=line):
                self.assertEqual(
                    (("ne", "lstatus", 1),),
                    template_adapter.fixed_rules("empstat", self.template_with(line)))


class ApplyRuleTests(unittest.TestCase):
    def test_ne_clears_the_rows_outside_the_status(self):
        values, cleared, pending = checks.apply_fixed_rules(
            "whours", [40, 20, 30, 10, 5], (("ne", "lstatus", 1),),
            {"lstatus": [1, 2, 3, N, 1.0]})
        self.assertEqual([40, N, N, N, 5], values)
        self.assertEqual((3, ()), (cleared, pending))

    def test_a_rule_without_its_input_is_pending(self):
        rule = ("ne", "lstatus", 1)
        values, cleared, pending = checks.apply_fixed_rules(
            "whours", [40, 20], (rule,), {})
        self.assertEqual(([40, 20], 0, (rule,)), (values, cleared, pending))

    def test_missing_clears_a_blank_amount(self):
        values, cleared, _pending = checks.apply_fixed_rules(
            "unitwage", [5, 5, 5, N], (("missing", "wage_no_compen"),),
            {"wage_no_compen": [90, N, NAN, N]})
        self.assertEqual(([5, N, N, N], 2), (values, cleared))

    def test_the_labor_age_rule_of_decision_d1(self):
        rule = (("labor_age",),)
        values, cleared, _pending = checks.apply_fixed_rules(
            "lstatus", [1, 1, 1, 3, 2, N], rule,
            {"age": [30, 14, N, 15, 40, 10], "minlaborage": [15] * 6})
        # Below 15 and a blank age lose their value; 15 and above keep it.
        self.assertEqual([1, N, N, 3, 2, N], values)
        self.assertEqual(2, cleared)
        # A blank minlaborage clears every row with a value.
        values, cleared, _pending = checks.apply_fixed_rules(
            "lstatus", [1, 3, 2], rule,
            {"age": [30, N, 40], "minlaborage": [N, N, N]})
        self.assertEqual(([N, N, N], 3), (values, cleared))

    def test_the_known_age_rule_keeps_a_blank_age(self):
        values, _cleared, _pending = checks.apply_fixed_rules(
            "potential_lf", [1, 1, 1, 0], (("labor_age_known",),),
            {"age": [30, 10, N, 20], "minlaborage": [15, 15, 15, N]})
        self.assertEqual([1, N, 1, N], values)

    def test_a_labor_age_that_is_not_a_number_raises(self):
        with self.assertRaises(ValueError):
            checks.apply_fixed_rules("lstatus", [1], (("labor_age",),),
                                     {"age": ["thirty"], "minlaborage": [15]})


class ExecutorRuleTests(unittest.TestCase):
    def test_an_approved_lstatus_clears_the_rows_outside_employment(self):
        run = executor.execute_variable(
            hours(), {"hours": [40.0, 20.0, 30.0, 10.0]},
            column_types={"hours": "numeric"},
            approved_columns={"lstatus": [1, 2, N, 1]})
        self.assertEqual([40.0, N, N, 10.0], run.result.after["whours"])
        # The approved column goes into after, so the checker reads it.
        self.assertEqual([1, 2, N, 1], run.result.after["lstatus"])
        # The card counts come from the cleared values.
        self.assertEqual(2, run.display["summary"]["missing_rows"])

    def test_without_lstatus_the_rule_is_pending_and_the_values_stay(self):
        run = executor.execute_variable(
            hours(), {"hours": [40.0, 20.0, 30.0, 10.0]},
            column_types={"hours": "numeric"})
        self.assertEqual([40.0, 20.0, 30.0, 10.0], run.result.after["whours"])
        self.assertNotIn("lstatus", run.result.after)

    def test_a_raw_lstatus_column_is_not_an_input(self):
        # C2: a raw assembled column named lstatus is no approved result.
        run = executor.execute_variable(
            hours(), {"hours": [40.0, 20.0], "lstatus": [2, 2]},
            column_types={"hours": "numeric", "lstatus": "numeric"})
        self.assertEqual([40.0, 20.0], run.result.after["whours"])

    def test_an_approved_column_equal_to_an_assembled_column_is_accepted(self):
        before = {"q1": [1, 1, 2], "q2": [1, 2, 1], "age": [30, 14, 40],
                  "minlaborage": [15, 15, 15]}
        proposal = lstatus_proposal()
        run = executor.execute_lstatus(
            proposal, before,
            approved_columns={"age": [30, 14, 40], "minlaborage": [15, 15, 15]})
        self.assertEqual([1, N, 3], run.result.after["lstatus"])
        self.assertEqual({"status": "applied", "rows_set_missing": 1},
                         run.display["labor_age_gate"])
        # The other direction: a different approved column stops the card.
        with self.assertRaises(executor.ProposalExecutionError):
            executor.execute_lstatus(
                proposal, before,
                approved_columns={"age": [30, 15, 40], "minlaborage": [15, 15, 15]})

    def test_a_later_block_reads_the_approved_column_in_place_of_a_raw_one(self):
        # Added (2026-10-01, B1 run loop, verifier round 1). Spec R5: "so
        # that Python and Stata give the same rows." The Stata age block
        # keeps the raw age as age_orig and gives the GLD age the name age,
        # so a later block reads the GLD age. The invented raw age holds the
        # code 99, and the approved age has it as a blank.
        before = {"q1": [1, 1, 2], "q2": [1, 2, 1], "age": [30, 99, 40]}
        approved = {"age": [30, N, 40], "minlaborage": [15, 15, 15]}
        columns = executor.columns_for_block(before, approved)
        # The names stay the names of the assembly, and before does not
        # change.
        self.assertEqual({"q1", "q2", "age"}, set(columns))
        self.assertEqual([30, N, 40], columns["age"])
        self.assertEqual([30, 99, 40], before["age"])
        run = executor.execute_lstatus(lstatus_proposal(), columns,
                                       approved_columns=approved)
        self.assertEqual([1, N, 3], run.result.after["lstatus"])
        self.assertEqual({"status": "applied", "rows_set_missing": 1},
                         run.display["labor_age_gate"])
        self.assertEqual([30, N, 40], run.result.after["age"])
        # The other direction: an approved column with no assembled name is
        # not added, and no approved column leaves the columns as they are.
        self.assertEqual(before, executor.columns_for_block(
            before, {"minlaborage": [15, 15, 15]}))
        self.assertEqual(before, executor.columns_for_block(before, None))

    def test_a_declared_dependency_reads_the_approved_column_in_place_of_a_raw_one(self):
        # Added (2026-10-01, B1 run loop, verifier round 2). Spec R5: "The
        # fill may then declare a dependency on them". whours declares the
        # approved age in its scope (age >= 15). The invented raw age holds
        # the code 99, and the approved age has it as a blank. In the
        # do-file the whours block reads the GLD age.
        proposal = age_scoped(hours())
        before = {"hours": [40.0, 20.0, 30.0, 10.0], "age": [12, 35, 48, 99]}
        types = {"hours": "numeric", "age": "numeric"}
        gld_age = [12, 35, 48, N]
        columns = executor.columns_for_block(before, None,
                                             dependency_columns={"age": gld_age})
        # The names stay the names of the assembly, and before does not
        # change.
        self.assertEqual({"hours", "age"}, set(columns))
        self.assertEqual(gld_age, columns["age"])
        self.assertEqual([12, 35, 48, 99], before["age"])
        run = executor.execute_variable(
            proposal, columns, column_types=types,
            dependency_columns={"age": gld_age}, dependency_revisions={"age": SHA})
        # The blank GLD age is outside the scope. The raw age 99 would keep
        # the hours of the fourth person.
        self.assertEqual([N, 20.0, 30.0, N], run.result.after["whours"])
        self.assertEqual(gld_age, run.result.after["age"])
        self.assertEqual({"age": SHA}, run.result.dependency_revisions)
        # The other direction: a raw column with other values and the name
        # of the dependency still stops the card.
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "Dependency columns collide with assembled "
                                    "columns: age"):
            executor.execute_variable(
                proposal, before, column_types=types,
                dependency_columns={"age": gld_age},
                dependency_revisions={"age": SHA})

    def test_a_declared_dependency_of_lstatus_equal_to_a_raw_column_is_accepted(self):
        # Added (2026-10-01, B1 run loop, verifier round 2). The lstatus
        # executor takes the same rule as the executor of the other
        # variables.
        proposal = age_scoped(lstatus_proposal())
        before = {"q1": [1, 1, 2], "q2": [1, 2, 1], "age": [30, 14, 40]}
        run = executor.execute_lstatus(
            proposal, before, dependency_columns={"age": [30, 14, 40]},
            dependency_revisions={"age": SHA})
        self.assertEqual([1, N, 3], run.result.after["lstatus"])
        # The other direction: a raw age with other values is refused.
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "Dependency columns collide with assembled "
                                    "columns: age"):
            executor.execute_lstatus(
                proposal, before, dependency_columns={"age": [30, 15, 40]},
                dependency_revisions={"age": SHA})

    def test_the_labor_age_rule_with_approved_columns(self):
        proposal = lstatus_proposal()
        before = {"q1": [1, 1, 1, 2, 1], "q2": [1, 1, 1, 1, 1]}
        run = executor.execute_lstatus(
            proposal, before,
            approved_columns={"age": [30, 14, N, 15, 60],
                              "minlaborage": [15, 15, 15, 15, 15]})
        self.assertEqual([1, N, N, 3, 1], run.result.after["lstatus"])
        self.assertEqual({"status": "applied", "rows_set_missing": 2},
                         run.display["labor_age_gate"])
        run = executor.execute_lstatus(
            proposal, before,
            approved_columns={"age": [30, 14, N, 15, 60],
                              "minlaborage": [N] * 5})
        self.assertEqual([N] * 5, run.result.after["lstatus"])
        # Without the two approved columns the gate stays pending.
        run = executor.execute_lstatus(proposal, before)
        self.assertEqual([1, 1, 1, 3, 1], run.result.after["lstatus"])
        self.assertEqual({"status": "pending_dependencies", "rows_set_missing": 0},
                         run.display["labor_age_gate"])

    def test_the_approved_columns_cannot_hold_the_result_or_a_dependency(self):
        with self.assertRaises(executor.ProposalExecutionError):
            executor.execute_variable(
                hours(), {"hours": [40.0]}, column_types={"hours": "numeric"},
                approved_columns={"whours": [1.0]})
        with self.assertRaises(executor.ProposalExecutionError):
            executor.execute_variable(
                hours(), {"hours": [40.0]}, column_types={"hours": "numeric"},
                approved_columns={"lstatus": [1, 1]})


class CheckerReplayTests(unittest.TestCase):
    def check(self, values, *, lstatus, approved=("lstatus",), before=None,
              outside=False):
        # CHANGED (2026-10-02, lighter checks, verifier round 2): with
        # ``outside`` the context holds outside_executor=True, as the runtime
        # sets it for an outside executor, so the checker replays the mapping.
        before = before or {"hours": [40.0, 20.0, 30.0, 10.0]}
        after = {**before, "whours": values}
        if lstatus is not None:
            after["lstatus"] = lstatus
        ctx = context(len(values), approved_columns=list(approved),
                      **({"outside_executor": True} if outside else {}))
        return checks.check_result("whours", before, after, proposal=hours(),
                                   context=ctx)

    def test_the_replay_passes_on_the_cleared_result(self):
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the test
        # runs on both paths (added path). The trusted in-process executor
        # gets no mapping replay, and an outside executor (context key
        # outside_executor=True) keeps it. The assertions of 50e84e0 hold
        # on each path.
        for outside in (False, True):
            with self.subTest(outside=outside):
                report = self.check([40.0, N, N, 10.0], lstatus=[1, 2, N, 1],
                                    outside=outside)
                self.assertEqual("pass", finding(report, "mapping")["status"])

    def test_the_replay_fails_when_a_cleared_row_has_a_value(self):
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not replay the construction and the fixed lines (the mapping
        # replay) for the trusted in-process executor of the run. The
        # approved plan of the lighter checks (owner: "Ok") removes that
        # second computation, so the trusted path asserts the executor
        # values; ExecutorRuleTests holds the other cases. An outside
        # executor (context key outside_executor=True) keeps the replay, so
        # the test also asserts the replay verdict of 50e84e0 on that path.
        run = executor.execute_variable(
            hours(), {"hours": [40.0, 20.0, 30.0, 10.0]},
            column_types={"hours": "numeric"},
            approved_columns={"lstatus": [1, 2, N, 1]})
        self.assertEqual([40.0, N, N, 10.0], run.result.after["whours"])
        report = self.check(run.result.after["whours"], lstatus=[1, 2, N, 1])
        self.assertEqual("pass", finding(report, "mapping")["status"])
        report = self.check([40.0, 20.0, N, 10.0], lstatus=[1, 2, N, 1],
                            outside=True)
        mapping = finding(report, "mapping")
        self.assertEqual("fail", mapping["status"])
        self.assertEqual(1, mapping["metrics"]["affected_rows"])

    def test_the_replay_ignores_a_raw_lstatus_that_the_run_did_not_approve(self):
        # C2: the assembled data holds a raw column lstatus. The executor
        # does not read it, and the replay of an outside executor must not
        # read it either.
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not replay the result of the trusted in-process executor of
        # the run (approved plan of the lighter checks, owner: "Ok"), so the
        # test asserts that executor in both directions: the raw column
        # clears no row, and the approved column clears the rows outside
        # employment. An outside executor (context key
        # outside_executor=True) keeps the replay, so the test also asserts
        # the replay verdicts of 50e84e0 on that path.
        before = {"hours": [40.0, 20.0, 30.0, 10.0], "lstatus": [2, 2, 2, 2]}
        types = {"hours": "numeric", "lstatus": "numeric"}
        run = executor.execute_variable(hours(), before, column_types=types)
        self.assertEqual([40.0, 20.0, 30.0, 10.0], run.result.after["whours"])
        run = executor.execute_variable(hours(), before, column_types=types,
                                        approved_columns={"lstatus": [2, 2, 2, 2]})
        self.assertEqual([N, N, N, N], run.result.after["whours"])
        report = self.check([40.0, 20.0, 30.0, 10.0], lstatus=None,
                            approved=(), before=before, outside=True)
        self.assertEqual("pass", finding(report, "mapping")["status"])
        # With the name in approved_columns the replay clears those rows, so
        # the same uncleared result fails.
        report = self.check([40.0, 20.0, 30.0, 10.0], lstatus=None,
                            approved=("lstatus",), before=before, outside=True)
        self.assertEqual("fail", finding(report, "mapping")["status"])

    def lstatus_report(self, values, *, age, approved=("age", "minlaborage"),
                       outside=False):
        proposal = lstatus_proposal()
        before = {"q1": [1] * len(values), "q2": [1] * len(values)}
        after = {**before, "age": age, "minlaborage": [15] * len(values),
                 "lstatus": values}
        return checks.check_result(
            "lstatus", before, after, proposal=proposal,
            context=context(len(values), approved_columns=list(approved),
                            **({"outside_executor": True} if outside else {})))

    def test_the_labor_age_check_runs_with_the_approved_columns(self):
        # C3: under D1 the proposal declares neither age nor minlaborage.
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the test
        # runs on both paths (added path). The trusted in-process executor
        # gets no mapping replay, and an outside executor (context key
        # outside_executor=True) keeps it. The assertions of 50e84e0 hold
        # on each path.
        for outside in (False, True):
            with self.subTest(outside=outside):
                report = self.lstatus_report([1, N, N], age=[30, 10, N],
                                             outside=outside)
                self.assertEqual("pass", finding(report, "labor_age_universe")["status"])
                self.assertEqual("pass", finding(report, "mapping")["status"])
        report = self.lstatus_report([1, 1, N], age=[30, 10, N])
        # CHANGED (2026-10-27, check audit): review with the count; it was
        # "fail" (item CF-08, owner: "checks flag, never block").
        self.assertEqual("review", finding(report, "labor_age_universe")["status"])
        report = self.lstatus_report([1, N, 1], age=[30, 10, N])
        self.assertEqual("review", finding(report, "labor_age_universe")["status"])
        # Without the approved columns the check does not run.
        report = self.lstatus_report([1, 1, 1], age=[30, 10, N], approved=())
        self.assertNotIn("labor_age_universe",
                         [item["check"] for item in report["findings"]])


class RenderRuleTests(unittest.TestCase):
    def test_the_labor_age_line_ends_the_lstatus_slot(self):
        proposal = lstatus_proposal()
        types = {"q1": "numeric", "q2": "numeric"}
        with_rule = render(proposal, column_types=types, labor_age_rule=True)
        self.assertIn("replace lstatus = . if missing(age)\n", with_rule)
        self.assertLess(with_rule.index("replace lstatus = . if missing(age)"),
                        with_rule.index("replace lstatus = . if age < minlaborage"))
        # The default keeps the block of before.
        plain = render(proposal, column_types=types)
        self.assertNotIn("missing(age)", plain)
        # CHANGED (2026-11-14, lstatus residual): the rule also adds the
        # residual line before the line for a blank age.
        residual = ("\treplace lstatus = 3 if missing(lstatus) & age >= "
                    "minlaborage & !missing(age)\n")
        self.assertLess(with_rule.index(residual),
                        with_rule.index("replace lstatus = . if missing(age)"))
        self.assertEqual(plain, with_rule.replace(residual, "").replace(
            "\treplace lstatus = . if missing(age)\n", ""))

    def test_the_labor_age_line_belongs_to_lstatus_only(self):
        with self.assertRaises(ValueError):
            render(hours(), column_types={"hours": "numeric"}, labor_age_rule=True)
        with self.assertRaises(proposal_runtime.ProposalRuntimeError):
            proposal_runtime.prepare_submission(
                {"variable": "whours", "proposal": hours()},
                expected_variable="whours", available_columns={"hours"},
                expected_survey_id="X", expected_row_unit="person",
                expected_input_revision={}, expected_shared_payload_sha256="a" * 64,
                proposal_schema={}, approved_dependencies={},
                labor_age_rule="yes")


if __name__ == "__main__":
    unittest.main()
