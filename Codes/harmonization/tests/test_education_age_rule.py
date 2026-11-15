"""The education-age rule on the education cards (2026-10-08).

Owner report, 2026-10-08 (GHA 2025 QLFS): "the universe of the educat7 is
saying all... but i already stipulated in edmodage that the minimum age
is... but still calcuates for all". The GLD template clears school,
literacy, educy, educat7, educat5, educat4, educat_orig and educat_isced
when `age < ed_mod_age & !missing(age)` (the section "Correction min age").
The cards computed their numbers with no such rule.

Each rule is tested in both directions. Every column, code, label, age and
the ed_mod_age of 6 are invented. No model call and no network call happen.
The Stata test runs only when GLD_STATA_EXE names a Stata executable.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import checker_layer as checks  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import route_fixtures as rf  # noqa: E402
import run_fixtures  # noqa: E402
import section_run  # noqa: E402
import template_adapter  # noqa: E402
from test_category_routes import RouteCase  # noqa: E402
from test_checker_layer import context, finding  # noqa: E402
from test_minimum_ages import FromTheDataCase, fixed_age  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402
from test_template_adapter import output_schema  # noqa: E402
from test_variable_card import pointer, write_json  # noqa: E402

NAN = float("nan")
EDUCATION = ("school", "literacy", "educy", "educat7", "educat5", "educat4",
             "educat_orig", "educat_isced")
# The invented people: a child aged 5, a person aged 6 (the invented
# ed_mod_age), a person aged 30 and a person with no age.
AGES = [5.0, 6.0, 30.0, NAN]
MINIMUM = [6, 6, 6, 6]
RULE_LINE = "missing when approved age < ed_mod_age: 1 person"


def school_recode() -> dict:
    """An invented school recode of s1: 1 Yes is 1, 2 No is 0."""
    proposal = base("school")
    proposal["sources"] = [source("s1")]
    proposal["questions"] = [rf.question("S1", "Are you attending school now?",
                                         rf.YES_NO, page=7)]
    proposal["bindings"] = [rf.binding("S1", "s1", (1, 2))]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "s1",
        "mapping": [{"source_codes": [1], "target": 1, "evidence_refs": ["e1"]},
                    {"source_codes": [2], "target": 0, "evidence_refs": ["e1"]}],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "Invented: Yes is 1 and No is 0."}
    return proposal


def orig_copy() -> dict:
    """An invented educat_orig copy of the text column e3t."""
    proposal = base("educat_orig")
    proposal["sources"] = [source("e3t")]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "direct_copy", "source_id": "e3t", "conversion": "identity",
        "evidence_refs": ["e1"], "explanation": "Invented: keep the code."}
    return proposal


def educat7_rows() -> dict:
    """Each of the four people says No to E1, so each gets 1 (no
    education) from route 1."""
    return {"e1": [2.0, 2.0, 2.0, 2.0], "e2": [NAN] * 4, "e3": [NAN] * 4}


TEXT_ROWS = {"e3t": ["P1", "P2", "S1", "U1"]}
TEXT_TYPES = {"e3t": "string"}


class TemplateRuleTests(unittest.TestCase):
    def test_the_section_gives_the_rule_to_its_eight_variables(self):
        self.assertEqual(EDUCATION, template_adapter.education_age_variables())
        for variable in EDUCATION:
            with self.subTest(variable=variable):
                self.assertEqual((("education_age",),),
                                 template_adapter.education_age_rules(variable))
        # The four education variables with a card of their own. Code
        # computes educat5 and educat4 from the approved educat7.
        for variable in ("school", "literacy", "educat7", "educat_orig"):
            with self.subTest(variable=variable):
                self.assertEqual((("education_age",),),
                                 template_adapter.final_rules(variable))

    def test_another_variable_keeps_its_fixed_lines_only(self):
        for variable in ("ed_mod_age", "lstatus", "potential_lf", "empstat",
                         "urban", "marital", "age"):
            with self.subTest(variable=variable):
                self.assertEqual((), template_adapter.education_age_rules(variable))
                # CHANGED (2026-11-14, lstatus residual): the final rules of
                # lstatus start with the residual.
                first = (("labor_residual",),) if variable == "lstatus" else ()
                self.assertEqual(first + template_adapter.fixed_rules(variable),
                                 template_adapter.final_rules(variable))

    def test_a_changed_section_raises(self):
        text = template_adapter.Template.from_path().text
        line = "replace `ed_var' = . if ( age < ed_mod_age & !missing(age) )"
        self.assertIn(line, text)
        changes = (
            text.replace(line, "replace `ed_var' = . if ( age <= ed_mod_age )"),
            text.replace(line, line + "\n\t\treplace `ed_var' = 0 if 1"),
            text.replace("*<_% Correction min age_>", "* no section"),
            text.replace("educat_orig educat_isced\"", "educat_orig nosuchvar\""))
        for number, changed in enumerate(changes):
            self.assertNotEqual(text, changed)
            with self.subTest(change=number):
                with self.assertRaises(template_adapter.TemplateError):
                    template_adapter.education_age_variables(
                        template_adapter.Template.parse(changed))

    def test_the_test_is_the_stata_test(self):
        self.assertTrue(checks.education_age_clears(5.0, 6))
        self.assertFalse(checks.education_age_clears(6.0, 6))
        self.assertFalse(checks.education_age_clears(30.0, 6))
        # A missing age keeps the value (`!missing(age)`).
        self.assertFalse(checks.education_age_clears(NAN, 6))
        self.assertFalse(checks.education_age_clears(None, 6))
        # Stata sorts a missing ed_mod_age above every number.
        self.assertTrue(checks.education_age_clears(30.0, None))
        with self.assertRaises(ValueError):
            checks.education_age_clears("five", 6)

    def test_the_rule_reads_the_approved_columns_only(self):
        rule = (("education_age",),)
        values, cleared, pending = checks.apply_fixed_rules(
            "educat7", [1, 1, 1, 1], rule, {"age": AGES, "ed_mod_age": MINIMUM})
        self.assertEqual(([None, 1, 1, 1], 1, ()), (values, cleared, pending))
        values, cleared, pending = checks.apply_fixed_rules(
            "educat7", [1, 1, 1, 1], rule, {"age": AGES})
        self.assertEqual(([1, 1, 1, 1], 0, rule), (values, cleared, pending))


class ExecutorTests(unittest.TestCase):
    def run_educat7(self, approved):
        return executor.execute_variable(rf.educat7_routes(), educat7_rows(),
                                         approved_columns=approved,
                                         column_types=rf.TYPES)

    def test_a_child_below_ed_mod_age_is_left_out(self):
        execution = self.run_educat7({"age": AGES, "ed_mod_age": MINIMUM})
        # The child aged 5 gets no value. A person with no age keeps it.
        self.assertEqual([None, 1, 1, 1], execution.result.after["educat7"])
        display = execution.display
        self.assertEqual({"status": "applied", "rows": 1},
                         display[executor.EDUCATION_AGE_GATE])
        self.assertEqual(1, display["out_of_scope_rows"])
        self.assertEqual(3, display["route_counts"][0]["count"])
        rows = {item["code"]: item["rows"] for item in display["summary"]["distribution"]}
        self.assertEqual(3, rows[1])

    def test_without_ed_mod_age_the_rule_is_pending_and_everyone_counts(self):
        for approved in ({"age": AGES}, {"ed_mod_age": MINIMUM}, {}):
            with self.subTest(approved=sorted(approved)):
                execution = self.run_educat7(approved)
                self.assertEqual([1, 1, 1, 1], execution.result.after["educat7"])
                self.assertEqual({"status": "pending_dependencies", "rows": 0},
                                 execution.display[executor.EDUCATION_AGE_GATE])
                self.assertEqual(0, execution.display["out_of_scope_rows"])
                self.assertEqual(4, execution.display["route_counts"][0]["count"])

    def test_a_text_variable_gets_a_blank(self):
        execution = executor.execute_variable(
            orig_copy(), TEXT_ROWS, column_types=TEXT_TYPES,
            approved_columns={"age": AGES, "ed_mod_age": MINIMUM})
        self.assertEqual([None, "P2", "S1", "U1"], execution.result.after["educat_orig"])
        pending = executor.execute_variable(orig_copy(), TEXT_ROWS,
                                            column_types=TEXT_TYPES)
        self.assertEqual(["P1", "P2", "S1", "U1"], pending.result.after["educat_orig"])

    def test_the_child_with_an_answer_counts_as_answered_anyway(self):
        execution = executor.execute_variable(
            school_recode(), {"s1": [1.0, 1.0, 2.0, 1.0]},
            column_types={"s1": "numeric"},
            approved_columns={"age": AGES, "ed_mod_age": MINIMUM})
        self.assertEqual([None, 1, 0, 1], execution.result.after["school"])
        self.assertEqual(1, execution.display["answered_anyway_rows"])

    def test_another_variable_does_not_change(self):
        proposal = rf.marital_text_routes()
        columns = {"mar": ["M", "S", "W", "D"], "cohab": ["", "Y", "", ""]}
        plain = executor.execute_variable(proposal, columns, column_types=rf.TYPES,
                                          approved_columns={"age": AGES})
        self.assertNotIn(executor.EDUCATION_AGE_GATE, plain.display)
        self.assertEqual([1, 3, 5, 4], plain.result.after["marital"])
        self.assertEqual(0, plain.display["out_of_scope_rows"])

    def test_the_outside_checker_replays_the_rule(self):
        # The replay of an outside executor (outside_executor) applies the
        # same rule, so the result with the rule passes the mapping check,
        # and a result that keeps the child's value fails it.
        proposal = school_recode()
        before = {"s1": [1.0, 1.0, 2.0, 1.0]}
        trusted = {"age": AGES, "ed_mod_age": MINIMUM}
        for values, status in (([None, 1, 0, 1], "pass"), ([1, 1, 0, 1], "fail")):
            with self.subTest(values=values):
                report = checks.check_result(
                    "school", before, {**before, **trusted, "school": values},
                    proposal=proposal,
                    context=context(4, approved_columns=sorted(trusted),
                                    outside_executor=True))
                self.assertEqual(status, finding(report, "mapping")["status"])


class InputsTests(unittest.TestCase):
    def store(self, *names):
        store = approved_columns.ApprovedColumns()
        for number, name in enumerate(names):
            store.add(name, MINIMUM if name == "ed_mod_age" else AGES, {
                "survey_id": "S", "input_revision": {}, "shared_payload_sha256": "c" * 64,
                "result_revision": str(number) * 64,
                "approval_scope": runtime.COMPLETE_APPROVAL_SCOPE})
        return store

    def test_an_education_variable_gets_age_and_ed_mod_age(self):
        store = self.store("age", "ed_mod_age")
        chosen = store.inputs_for("educat7", rf.educat7_routes())
        self.assertEqual(["age", "ed_mod_age"], sorted(chosen.approved_columns))
        self.assertEqual(["age", "ed_mod_age"], sorted(chosen.pins))
        self.assertEqual({}, store.inputs_for("urban", base("urban")).approved_columns)
        self.assertEqual({}, store.inputs_for("ed_mod_age", base("ed_mod_age"))
                         .approved_columns)

    def test_a_missing_ed_mod_age_is_no_parent(self):
        store = self.store("age")
        self.assertEqual([], store.missing("educat7", rf.educat7_routes()))
        self.assertNotIn("ed_mod_age", store.parents("educat7"))
        self.assertEqual(["age"], sorted(store.inputs_for(
            "educat7", rf.educat7_routes()).approved_columns))
        # The other direction: a parent of NEEDS still waits.
        self.assertEqual(["minlaborage"], store.missing("lstatus"))


class CardTests(RouteCase):
    """The cards of school, educat7 and educat_orig after the real
    executor, the real checker and the real persistence step."""

    def attempt(self, proposal, before, *, approved=None, name="a-1",
                types=rf.TYPES, display=None):
        """One checked attempt with the approved columns of the run.
        ``display`` changes the executor display before it is saved."""
        approved = dict(approved or {})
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
            "accepted_at_utc": "2026-10-08T12:00:00+00:00"})
        rows = len(next(iter(before.values())))
        before = {**before, "hhid": list(range(rows)), "pid": [1] * rows}
        types = {**types, "hhid": "numeric", "pid": "numeric"}
        runtime_executor = executor.VariableRuntimeExecutor(
            proposal, before, column_types=types, approved_columns=approved)
        checked = runtime.run_submission(
            {"variable": variable, "proposal": proposal},
            expected_variable=variable, before=before,
            available_columns=set(before),
            expected_survey_id=proposal["survey_id"],
            expected_row_unit="person",
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            proposal_schema=output_schema(variable),
            approved_dependencies={}, questionnaire_documents={},
            checker_context={
                "actual_revision": copy.deepcopy(proposal["input_revision"]),
                "row_keys": ["hhid", "pid"],
                "row_key_receipt": {
                    "input_revision": copy.deepcopy(proposal["input_revision"]),
                    "row_keys": ["hhid", "pid"], "row_count": rows},
                "approved_columns": sorted(approved)},
            executor=runtime_executor, column_types=types)
        shown = dict(runtime_executor.last_execution.display)
        review.persist_checked_attempt(
            root, checked,
            execution_display=shown if display is None else display(shown))
        return root

    def text(self, root):
        return "\n".join(self.card(root))

    def test_the_educat7_card_says_the_rule_and_counts_no_child(self):
        root = self.attempt(rf.educat7_routes(), educat7_rows(),
                            approved={"age": AGES, "ed_mod_age": MINIMUM})
        text = self.text(root)
        self.assertIn("universe       approved age >= ed_mod_age or blank", text)
        self.assertIn("age rule       " + RULE_LINE, text)
        self.assertIn("people asked   3", text)
        # The three people aged 6 and over or with no age: no child.
        self.assertRegex(text, r"1 no education\s+3  100\.0%")
        self.assertRegex(text, r"not asked \(outside the universe\)\s+1")
        self.assertIn("education-age rule: approved age >= ed_mod_age or blank", text)
        # CHANGED: since 1139805 the route table has a GLD column and wraps
        # long text at words. The row now takes two lines. The count 1 ends
        # the first line, and "< ed_mod_age)" starts the second line.
        self.assertRegex(text, r"\n +- +outside the universe \(approved age"
                               r" +\. missing +1\n +< ed_mod_age\)\n")
        self.assertNotIn(review.EDUCATION_AGE_PENDING, text)
        result = json.loads((root / review.RESULT_RECORD).read_text())
        self.assertEqual({"status": "applied", "rows": 1},
                         result["diagnostics"]["education_age_gate"])

    def test_a_pending_rule_flags_and_counts_everyone(self):
        root = self.attempt(rf.educat7_routes(), educat7_rows(), approved={"age": AGES})
        text = self.text(root)
        self.assertIn(review.EDUCATION_AGE_PENDING, text)
        self.assertIn("universe       everyone", text)
        self.assertIn("people asked   4", text)
        self.assertRegex(text, r"1 no education\s+4  100\.0%")
        self.assertNotIn(RULE_LINE, text)
        self.assertNotIn("education-age rule: approved", text)

    def test_the_school_and_text_cards_say_the_rule(self):
        trusted = {"age": AGES, "ed_mod_age": MINIMUM}
        school = self.text(self.attempt(school_recode(), {"s1": [1.0, 1.0, 2.0, 1.0]},
                                        approved=trusted))
        self.assertIn("age rule       " + RULE_LINE, school)
        self.assertRegex(school, r"1 Yes\s+2   66\.7%")
        self.assertIn("of which answered anyway", school)
        text = self.text(self.attempt(orig_copy(), TEXT_ROWS, approved=trusted,
                                      types=TEXT_TYPES))
        self.assertIn("age rule       " + RULE_LINE, text)
        self.assertNotRegex(text, r"\bP1\b")
        self.assertIn("people asked   3", text)

    def test_another_card_has_no_rule_line(self):
        columns = {"mar": ["M", "S", "W", "D"], "cohab": ["", "Y", "", ""]}
        text = self.text(self.attempt(rf.marital_text_routes(), columns,
                                      approved={"age": AGES}))
        self.assertNotIn("age rule", text)
        self.assertNotIn(review.EDUCATION_AGE_PENDING, text)

    def test_a_result_saved_before_the_rule_reads_as_before(self):
        def before_the_rule(display):
            display.pop(executor.EDUCATION_AGE_GATE)
            return display

        root = self.attempt(rf.educat7_routes(), educat7_rows(),
                            display=before_the_rule)
        text = self.text(root)
        self.assertNotIn("age rule", text)
        self.assertNotIn(review.EDUCATION_AGE_PENDING, text)
        self.assertIn("universe       everyone", text)

    def test_a_wrong_record_of_the_rule_is_refused(self):
        def gate(record):
            return lambda display: {**display, executor.EDUCATION_AGE_GATE: record}

        columns = {"mar": ["M", "S", "W", "D"], "cohab": ["", "Y", "", ""]}
        cases = ((rf.marital_text_routes(), columns, {"status": "applied", "rows": 0}),
                 (rf.educat7_routes(), educat7_rows(), {"status": "applied", "rows": 9}),
                 (rf.educat7_routes(), educat7_rows(),
                  {"status": "pending_dependencies", "rows": 1}),
                 (rf.educat7_routes(), educat7_rows(), {"status": "done", "rows": 0}))
        for number, (proposal, before, record) in enumerate(cases):
            with self.subTest(case=number):
                with self.assertRaises(review.ProposalReviewError):
                    self.attempt(proposal, before, approved={"age": AGES},
                                 name=f"bad-{number}", display=gate(record))


class AutomaticCardTests(unittest.TestCase):
    """educat5 and educat4 come from the approved educat7, so their cards
    take the rule of the educat7 result."""

    def numbers(self, gate):
        import code_cards  # noqa: PLC0415
        import plan_page  # noqa: PLC0415

        screen = plan_page.Screen(say=lambda _line: None, ask=lambda _prompt: None)
        outside = gate["rows"]
        parent = code_cards.ParentState(
            name="educat7", decision="approved", proposal=rf.educat7_routes(),
            diagnostics={"out_of_scope_rows": outside, "scope_unknown_rows": 0,
                         "unmapped_rows": 0, executor.EDUCATION_AGE_GATE: gate})
        result = {"summary": {"total_rows": 4, "unexpected_rows": 0, "distribution": [
            {"code": 1, "label": "No education", "rows": 4 - outside},
            {"code": None, "label": "Missing", "rows": outside}]},
            "outside_with_value": 0}
        return "\n".join(code_cards._numbers(screen, parent, result))

    def test_the_code_card_takes_the_rule_of_educat7(self):
        text = self.numbers({"status": "applied", "rows": 1})
        self.assertIn("universe       approved age >= ed_mod_age or blank", text)
        self.assertIn("age rule       " + RULE_LINE, text)
        self.assertIn("people asked   3", text)
        pending = self.numbers({"status": "pending_dependencies", "rows": 0})
        self.assertIn(review.EDUCATION_AGE_PENDING, pending)
        self.assertIn("people asked   4", pending)


class EducationRunCase(FromTheDataCase):
    """The EDU run with the invented ages 5, 6, 9 and 40, and s1 (attending
    school now) with an answer at every age."""

    EXTRA = {"age": [5, 6, 9, 40], "s1": [1, 1, 2, 1]}
    LABELS = {"s1": "Attending school now"}
    VALUE_LABELS = {"s1": {1: "Yes", 2: "No"}}
    TITLE = "Education (EDU) 1/"
    # ed_mod_age, educat7, educat5, educat4, educat_orig and literacy get
    # [a] or [k]; school is the last card.
    BEFORE_SCHOOL = ("a", "k", "k", "k", "k", "k")

    def script(self):
        script = run_fixtures.RunScript()
        script.find_columns = {"age": ["age"], "ed_mod_age": ["s1"], "school": ["s1"]}
        script.proposals["ed_mod_age"] = lambda _opening: fixed_age(
            "ed_mod_age", 6, sources=("s1",))
        script.proposals["school"] = lambda _opening: school_recode()
        return script

    def school_card(self, text):
        start = text.rindex("school >")
        return text[text.rindex("WHAT", 0, start):start]


class EducationRunTests(EducationRunCase):
    def test_the_school_card_of_the_run_says_the_rule(self):
        run_fixtures.approve_age(self)
        code, text, held = self.run_section("EDU", self.script(),
                                            *self.BEFORE_SCHOOL, "a")
        self.assertEqual((0, []), (code, held), text)
        card = self.school_card(text)
        self.assertIn("age rule       " + RULE_LINE, card)
        self.assertIn("universe       approved age >= ed_mod_age or blank", card)
        self.assertIn("people asked   3", card)
        self.assertEqual("approved", review.outcome(self.current("school")))

    def test_with_ed_mod_age_skipped_the_card_flags_the_pending_rule(self):
        run_fixtures.approve_age(self)
        code, text, held = self.run_section("EDU", self.script(),
                                            "k", *self.BEFORE_SCHOOL[1:], "a")
        self.assertEqual((0, []), (code, held), text)
        card = self.school_card(text)
        self.assertIn(review.EDUCATION_AGE_PENDING, " ".join(card.split()))
        self.assertIn("people asked   4", card)
        self.assertNotIn("waits for ed_mod_age", text)

    def saved_without_the_rule(self, *school):
        """A first run with no approved age: the school result has the
        rule pending. ``school`` is the answer on its card."""
        code, text, _held = self.run_section("EDU", self.script(),
                                             *self.BEFORE_SCHOOL, *school)
        self.assertIn(review.EDUCATION_AGE_PENDING, " ".join(
            self.school_card(text).split()), text)
        return self.current("school")

    def test_an_approval_without_the_rule_gets_a_free_copy(self):
        first = self.saved_without_the_rule("a")
        self.assertEqual("approved", review.outcome(first))
        run_fixtures.approve_age(self)
        again = run_fixtures.RunScript()
        code, text, held = self.run_section("EDU", again, "a")
        self.assertEqual((0, []), (code, held), text)
        self.assertEqual([], again.kinds())
        copied = self.current("school")
        self.assertNotEqual(first, copied)
        task = json.loads((copied / "task.json").read_text())
        self.assertEqual((section_run.EDUCATION_AGE_COPY, first.name),
                         (task["origin"], task["copied_from"]))
        self.assertIn("age rule       " + RULE_LINE, self.school_card(text))
        self.assertNotIn("the approved result changed", text)
        self.assertEqual("approved", review.outcome(copied))

    def test_a_result_with_no_decision_gets_a_free_copy(self):
        first = self.saved_without_the_rule()
        self.assertEqual("open", review.outcome(first))
        run_fixtures.approve_age(self)
        again = run_fixtures.RunScript()
        code, text, held = self.run_section("EDU", again, "a")
        self.assertEqual((0, []), (code, held), text)
        self.assertEqual([], again.kinds())
        copied = self.current("school")
        self.assertNotEqual(first, copied)
        self.assertIn("age rule       " + RULE_LINE, self.school_card(text))

    def test_without_an_approved_age_no_copy_runs(self):
        first = self.saved_without_the_rule("a")
        again = run_fixtures.RunScript()
        code, text, held = self.run_section("EDU", again)
        self.assertEqual(0, code, text)
        self.assertEqual(first, self.current("school"))
        self.assertEqual([], again.kinds())


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class EducationAgeStataTests(unittest.TestCase):
    """The rendered blocks with the correction lines of the rendered do-file
    give the Python values in Stata, for a number and a text."""

    def text(self, *, wrong=False, passed=True):
        """CHANGED (2026-10-28, readable code): ``passed`` False leaves out
        the last display line, so two forms can share one do-file."""
        import test_construction_stata_parity as parity  # noqa: PLC0415
        from test_geo_stata_parity import assertion_lines  # noqa: PLC0415
        from test_template_adapter import render, render_batch  # noqa: PLC0415

        columns = {**educat7_rows(), "s1": [1.0, 1.0, 2.0, 1.0], "age": AGES,
                   **TEXT_ROWS}
        types = {**rf.TYPES, **TEXT_TYPES, "s1": "numeric"}
        minimum = fixed_age("ed_mod_age", 6, sources=("s1",))
        ages = executor.execute_variable(
            minimum, {"s1": columns["s1"]}, approved_columns={"age": AGES},
            column_types=types).result.after["ed_mod_age"]
        approved = {} if wrong else {"age": AGES, "ed_mod_age": ages}
        educat7 = executor.execute_variable(
            rf.educat7_routes(), educat7_rows(), approved_columns=approved,
            column_types=types).result.after["educat7"]
        original = executor.execute_variable(
            orig_copy(), TEXT_ROWS, approved_columns=approved,
            column_types=types).result.after["educat_orig"]
        proposals = [minimum, rf.educat7_routes(), orig_copy()]
        available = {"s1", "e1", "e2", "e3", "e3t"}
        dofile = render_batch(proposals, column_types=types, available_columns=available)
        start = dofile.index("*<_% Correction min age_>")
        end = dofile.index("*</_% Correction min age_>", start)
        # The rendered do-file holds the education correction once, after
        # the education blocks: one list and its two replace lines. (The
        # labor cleanup has a section with the same tag and minlaborage.)
        self.assertEqual(1, dofile.count('local ed_vars "'))
        self.assertEqual(2, dofile.count("age < ed_mod_age & !missing(age)"))
        self.assertIn('local ed_vars "', dofile[start:end])
        self.assertLess(dofile.index("*</_educat_orig_>"), start)
        lines = ["clear all", "set more off",
                 *parity.setup_lines(columns, types)]
        for proposal in proposals:
            lines.append(render(proposal, column_types=types,
                                available_columns=available).rstrip("\n"))
        lines += ["gen byte school = .", "gen byte literacy = .", "gen byte educy = .",
                  "gen byte educat5 = .", "gen byte educat4 = .",
                  "gen educat_isced = .", *dofile[start:end].splitlines(),
                  *assertion_lines("educat7", educat7),
                  *assertion_lines("educat_orig", original)]
        if passed:
            lines.append(f'display "{parity.PASSED}"')
        return "\n".join(lines) + "\n", educat7, original

    # CHANGED (2026-10-28, readable code): the do-file runs the plain form
    # of the blocks and then the compiled form (_plain_lines patched to
    # None). The other direction runs each form alone.

    def test_python_and_stata_agree(self):
        import test_construction_stata_parity as parity  # noqa: PLC0415
        from test_template_adapter import form_texts  # noqa: PLC0415

        _text, educat7, original = self.text()
        self.assertEqual([None, 1, 1, 1], educat7)
        self.assertEqual([None, "P2", "S1", "U1"], original)
        forms = form_texts(lambda: self.text(passed=False)[0])
        self.assertEqual(2, len(forms))
        text = "".join(part for _form, part in forms) + f'display "{parity.PASSED}"\n'
        output = parity.run_stata(text)
        self.assertIn(f"\n{parity.PASSED}\n", output, output[-6000:])

    def test_a_python_result_without_the_rule_fails_in_stata(self):
        import test_construction_stata_parity as parity  # noqa: PLC0415
        from test_template_adapter import form_texts  # noqa: PLC0415

        _text, educat7, _original = self.text(wrong=True)
        self.assertEqual([1, 1, 1, 1], educat7)
        for form, text in form_texts(lambda: self.text(wrong=True)[0]):
            with self.subTest(form=form):
                output = parity.run_stata(text)
                self.assertNotIn(f"\n{parity.PASSED}\n", output)
                self.assertIn("assertion is false", output)


if __name__ == "__main__":
    unittest.main()
