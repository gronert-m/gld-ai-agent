"""The full-detail rule: the operation pad_full (build B3, R1).

Added (2026-10-01, B3, R1). Owner, 2026-10-01: "Yes, they should keep to 4
digits, if only the 0 is missing in the beginning, and everything matches
then lets keep it to four digits." pad_full pads a code on the left to the
width 4 and keeps every digit. The agent uses it when every padded code is
in the code list of the version. pad_two_digit stays for codes that need a
crosswalk. The Stata runs are in test_construction_stata_parity.py.

Every column, code and value in here is invented. No model call and no
network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import ValidationError  # noqa: E402

import checker_layer as checks  # noqa: E402
import constructions  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_classification_run as tc  # noqa: E402
from test_constructions import context, mapping, pad_proposal  # noqa: E402
from test_schema_catalog import classification, source  # noqa: E402
import test_section_session as session_tests  # noqa: E402
from test_template_adapter import render  # noqa: E402
from test_variable_executor import industry_recode  # noqa: E402

NAN = float("nan")
TOOL = section_session.CLASSIFICATION_TOOL


def full_proposal(variable="industrycat_isic", width=4, basis="storage_type",
                  column="raw_value"):
    """An invented full-detail proposal: the codes lost only their leading
    zeros, so code pads them to 4 digits and keeps every digit."""
    proposal = classification(variable)
    candidate = proposal["domain"]["source_selection"]["candidates"][0]
    candidate.update(id="padded-four-digit", source_id=column,
                     transformation="restore_documented_width",
                     target_detail_digits=4)
    proposal["domain"]["source_selection"]["selected_candidate_id"] = "padded-four-digit"
    proposal["sources"] = [source(column)]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "operation": "pad_full",
        "source_id": column, "width": width, "width_basis": basis,
        "width_note": "number column", "evidence_refs": ["e1"],
        "explanation": "Only leading zeros were lost; keep every digit.",
    }
    return proposal


class ThePythonFormTests(unittest.TestCase):
    def test_a_code_is_padded_on_the_left_and_keeps_every_digit(self):
        cases = ((111.0, "0111"), (" 0111 ", "0111"), (0.0, "0000"), ("0", "0000"),
                 (9811.0, "9811"), ("4510", "4510"), (5.0, "0005"))
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual((expected, False), constructions.pad_full(value, 4))
        # The other direction: the two-digit rule gives another code.
        self.assertEqual(("0100", False), constructions.pad_two_digit(111.0, 4))

    def test_a_value_that_is_not_a_code_is_missing_and_counted(self):
        for value in (1.5, -5.0, "A1", 12345.0, "12345", "1 1", float(2 ** 53)):
            with self.subTest(value=value):
                self.assertEqual((None, True), constructions.pad_full(value, 4))
        for value in (None, NAN, "", "   "):
            with self.subTest(value=value):
                self.assertEqual((None, False), constructions.pad_full(value, 4))
        self.assertEqual((None, False), constructions.pad_full(99.0, 4, missing_codes=[99]))
        self.assertEqual((None, False), constructions.pad_full("99", 4,
                                                               missing_codes=["99"]))
        # A text code compares exactly with a text missing code.
        self.assertEqual(("0099", False), constructions.pad_full("99", 4,
                                                                 missing_codes=[99]))


class TheSchemaTests(unittest.TestCase):
    def test_a_full_detail_proposal_validates_for_both_variables(self):
        for variable in ("industrycat_isic", "occup_isco"):
            with self.subTest(variable=variable):
                catalog.validate_proposal(full_proposal(variable),
                                          available_columns={"raw_value"})

    def test_two_digits_another_width_or_another_variable_are_refused(self):
        two = full_proposal()
        two["domain"]["accepted_detail_digits"] = 2
        three = full_proposal(width=3)
        for proposal in (two, three, full_proposal("occup_isco", width=5)):
            with self.subTest(construction=proposal["construction"]["width"],
                              digits=proposal["domain"]["accepted_detail_digits"]):
                with self.assertRaises(ValidationError):
                    catalog.validate_proposal(proposal, available_columns={"raw_value"})
        # industry_orig has no padding operation: its valid recode becomes
        # invalid with the pad_full construction.
        original = industry_recode()
        catalog.validate_proposal(original, available_columns={"raw_value"})
        original["construction"] = full_proposal()["construction"]
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(original, available_columns={"raw_value"})

    def test_the_policy_registry_holds_both_padding_operations(self):
        policies = json.loads((catalog.ROOT / "schema-policies.json").read_text())
        # CHANGED (2026-10-04, build D2b): the policies list the operation
        # crosswalk after the two padding operations; the list was
        # ["pad_two_digit", "pad_full"]. Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
        for variable in ("industrycat_isic", "occup_isco"):
            with self.subTest(variable=variable):
                self.assertEqual(["pad_two_digit", "pad_full", "crosswalk"],
                                 catalog.policy_operations(variable, policies[variable]))
        with self.assertRaisesRegex(ValueError, "not registered"):
            catalog.policy_operations("industry_orig", {
                **policies["industry_orig"], "operations": ["pad_full"]})


class TheExecutorTests(unittest.TestCase):
    def test_the_rule_runs_and_counts_the_bad_codes(self):
        before = {"raw_value": [111.0, 9811.0, 1.5, 12345.0, NAN, 4510.0]}
        result = executor.execute_variable(
            full_proposal(), before, column_types={"raw_value": "numeric"})
        self.assertEqual(["0111", "9811", None, None, None, "4510"],
                         result.result.after["industrycat_isic"])
        self.assertEqual(2, result.display["unmapped_rows"])
        self.assertEqual("pad_full", result.display["operation"])
        self.assertNotIn("pad_direction", result.display)

    def test_an_undecided_width_records_no_pad_direction(self):
        before = {"raw_value": ["111", "0111", "1110", "111", "45"]}
        result = executor.execute_variable(
            full_proposal(basis="undecided"), before,
            column_types={"raw_value": "string"})
        self.assertEqual(["0111", "0111", "1110", "0111", "0045"],
                         result.result.after["industrycat_isic"])
        self.assertNotIn("pad_direction", result.display)
        # The other direction: the two-digit rule records the codes.
        two = executor.execute_variable(
            pad_proposal(basis="undecided"), before,
            column_types={"raw_value": "string"})
        self.assertIn("pad_direction", two.display)

    def test_the_runnable_gate_accepts_the_model_operation(self):
        with tempfile.TemporaryDirectory() as folder:
            attempt = Path(folder) / "attempt"
            attempt.mkdir()
            (attempt / "proposal.json").write_text(json.dumps(full_proposal()))
            self.assertIsNone(section_run._cannot_run(attempt))


class TheCheckerTests(unittest.TestCase):
    def check(self, proposal, before, after, *, outside=False):
        # CHANGED (2026-10-02, lighter checks, verifier round 2): with
        # ``outside`` the context holds outside_executor=True, as the runtime
        # sets it for an outside executor, so the checker replays the mapping.
        extra = {"outside_executor": True} if outside else {}
        return checks.check_result("industrycat_isic", before, after, proposal=proposal,
                                   context=context(len(after["industrycat_isic"]), **extra))

    def test_the_replay_passes_and_a_changed_row_fails(self):
        before = {"raw_value": [111.0, 9811.0, 1.5]}
        result = executor.execute_variable(
            full_proposal(), before, column_types={"raw_value": "numeric"}).result
        self.assertEqual("pass", mapping(self.check(full_proposal(), before,
                                                    result.after))["status"])
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the checker
        # does not replay the operation (the mapping replay) for the trusted
        # in-process executor of the run. The approved plan of the lighter
        # checks (owner: "Ok") removes that second computation; the
        # Python-Stata parity tests prove pad_full. The trusted path asserts
        # the executor: it keeps every digit, so the two-digit code of the
        # same row is not its result. An outside executor (context key
        # outside_executor=True) keeps the replay, so the test also asserts
        # the replay verdicts of 50e84e0 on that path.
        values = list(result.after["industrycat_isic"])
        self.assertEqual(["0111", "9811", None], values)
        self.assertNotEqual("0100", values[0])
        self.assertEqual("pass", mapping(self.check(full_proposal(), before,
                                                    result.after, outside=True))["status"])
        # The two-digit code of the same row is a wrong full-detail code.
        wrong = {**result.after, "industrycat_isic": ["0100", "9811", None]}
        found = mapping(self.check(full_proposal(), before, wrong, outside=True))
        self.assertEqual(("fail", 1), (found["status"], found["metrics"]["affected_rows"]))


class TheRuleLineTests(unittest.TestCase):
    def test_each_padding_line_names_its_operation(self):
        full = full_proposal(column="Occupation", basis="storage_type")
        self.assertEqual("pad_full: pad Occupation to 4 (storage type: number "
                         "column), keep every digit",
                         review._operation_line(full["construction"], "occup_isco"))
        two = pad_proposal(column="Brunch")
        self.assertEqual("pad_two_digit: pad Brunch to 4 (documented: column "
                         "label), first two digits + 00",
                         review._operation_line(two["construction"], "industrycat_isic"))

    def test_the_stata_block_keeps_every_digit(self):
        # CHANGED (2026-10-28, readable code): pad_full gets the plain form
        # now. The compiled line is read on render_compiled, with the same
        # regex. The plain block gives the target the padded code of the
        # helper _code. Before, the regex read the render.
        from test_template_adapter import render_compiled  # noqa: PLC0415
        block = render_compiled(full_proposal(), column_types={"raw_value": "numeric"})
        self.assertRegex(block, r"replace `gld_result\d+' = `gld_code\d+' if ")
        self.assertNotIn('+ "00"', block)
        self.assertNotIn("Unresolved", block)
        block = render(full_proposal(), column_types={"raw_value": "numeric"})
        self.assertIn('gen strL industrycat_isic = _code if _code != ""\n', block)
        self.assertNotIn('+ "00"', block)
        self.assertNotIn("Unresolved", block)
        # The other direction: the two-digit block adds "00" in both forms.
        for form in (render, render_compiled):
            self.assertIn('+ "00" if', form(pad_proposal(),
                                            column_types={"raw_value": "numeric"}))


def fit(kind, codes, width=4):
    tools = constructions.classifications
    answer = tools.analyze_gld_classification(
        workspace=tools.RESOURCES, classification=kind,
        counts={code: 1 for code in codes}, width=width)
    return section_session.operation_fit(answer)


class TheOperationFitTests(unittest.TestCase):
    """The dicts below were measured with the real tool and the bundled lists
    by the plan checker (scratchpad/b3/PLAN-checked.md, section 4.1)."""

    def test_the_fit_of_each_version(self):
        # 0114 is in isic_4 only; 8530 is in isic_3, isic_3.1 and isic_4.
        self.assertEqual({"isic_2": None, "isic_3": "pad_two_digit",
                          "isic_3.1": "pad_two_digit", "isic_4": "pad_full"},
                         fit("isic", ["114", "8530"]))
        # 1320 is in isic_3 and isic_3.1, not in isic_4.
        self.assertEqual({"isic_2": None, "isic_3": "pad_full", "isic_3.1": "pad_full",
                          "isic_4": "pad_two_digit"}, fit("isic", ["1320", "4510"]))
        self.assertEqual({"isco_1968": "pad_two_digit", "isco_1988": "pad_two_digit",
                          "isco_2008": "pad_full"}, fit("isco", ["110", "1111"]))

    def test_no_fit_and_another_width_never_give_pad_full(self):
        self.assertEqual({"isic_2": None, "isic_3": None, "isic_3.1": None,
                          "isic_4": None}, fit("isic", ["400"]))
        found = fit("isco", ["110", "1111"], width=5)
        self.assertNotIn("pad_full", found.values())
        self.assertEqual({}, section_session.operation_fit({}))


class TheFillTests(unittest.TestCase):
    """The fill tells the model which operation fits. The runner is
    scripted, so no model call happens."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        # 114 and 8530 fully match isic_4 when padded (invented codes).
        self.columns = {"hhid": [1, 1, 2, 2], "pid": [1, 2, 1, 2],
                        "Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1],
                        "income": [114.0, 8530.0, NAN, 114.0]}

    def fill(self, variables, requests):
        build = geo.write_geo_payload(self, variables=variables)
        find = geo.batch_find()
        find["shortlist"]["industrycat_isic"] = {"columns": ["income"],
                                                 "question_ids": []}
        find["shortlist"] = {name: find["shortlist"][name] for name in variables}
        runners: list = []
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=list(variables), find=find,
            batch_id="b1", runner_factory=geo.factory(runners, requests),
            column_loader=lambda: self.columns)
        return runners[0]

    def test_the_opening_the_prompt_and_the_tool_answer_name_the_operations(self):
        call = (TOOL, {"classification": "isic", "column": "income", "width": 4,
                       "documented_version": None})
        runner = self.fill(("industrycat_isic", "urban"), [[call]])
        opening = json.loads(runner.texts[0])
        # CHANGED (2026-10-04, build D2b): the model may pick crosswalk too;
        # the list was ["pad_two_digit", "pad_full"]. Owner, 2026-10-04:
        # "1 2 6 7 ... I think pretty much they are all important".
        self.assertEqual({"industrycat_isic": ["pad_two_digit", "pad_full", "crosswalk"]},
                         opening["runtime"]["executable_operations"])
        system = " ".join(runner.system.split())
        self.assertIn("Use `pad_full` when every code, padded on the left to the "
                      "width 4, is in the code list of the version.", system)
        self.assertIn("Use `pad_two_digit` when a code needs a crosswalk", system)
        self.assertIn("Its `operation_fit` names the operation that fits each "
                      "version.", system)
        reply = runner.replies[0][0]
        self.assertEqual({"isic_2": None, "isic_3": "pad_two_digit",
                          "isic_3.1": "pad_two_digit", "isic_4": "pad_full"},
                         reply["operation_fit"])
        self.assertEqual(section_session.OPERATION_RULE, reply["operation_rule"])

    def test_the_tool_passage_stays_only_with_the_tool(self):
        text = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        kept = " ".join(section_session.prompt_for_tools(text, [{"name": TOOL}]).split())
        gone = " ".join(section_session.prompt_for_tools(text, []).split())
        self.assertIn("operation_fit", kept)
        self.assertNotIn("operation_fit", gone)
        for shown in (kept, gone):
            self.assertIn("`pad_full`", shown)
            self.assertIn("`pad_two_digit`", shown)
        self.assertNotIn("\u2014", text)  # no em-dash


def full_occupation(opening):
    return tc.with_lstatus(full_proposal("occup_isco", column="OccCode"), opening)


class TheFullDetailRunTests(tc.ClassificationRunCase):
    # OccCode lost its leading zero: 110 is 0110. 0110 and 1111 fully match
    # isco_2008 only. Rows 1 and 3 are employed (invented).
    extra = {**tc.ClassificationRunCase.extra, "OccCode": [110, 9999, 1111, 9999]}

    def test_the_occupation_keeps_every_digit(self):
        self.script.proposals["occup_isco"] = full_occupation
        code, text, asked = self.run_agent("OCC", {
            "occup_isco": ["a"], "isco_version": ["a"], "occup": ["a"],
            "occup_skill": ["a"]})
        self.assertEqual("done", code, text)
        # CHANGED (2026-10-04, build D2b): isco_version is on the card of
        # occup_isco, so no card asks for it; the list held "isco_version".
        # The card helper finds the pair card for both names. Owner,
        # 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
        self.assertEqual(["occup_orig", "occup_isco", "occup", "occup_skill"], asked)
        card = self.card(text, "occup_isco")
        # CHANGED (2026-11-04, card spacing): the rule line wraps at 72
        # columns, so the test reads the words of the card with one space
        # between two words. It read the card text, where the rule was on
        # one line. Owner, 2026-11-04: "Need more white space in that card.
        # Its all packed text."
        self.assertIn("pad_full: pad OccCode to 4 (storage type: number column), "
                      "keep every digit", " ".join(card.split()))
        self.assertIn("version isco_2008 (declared): 2 of 2 codes", card)
        self.assertIn("every code is in the isco_2008 list", card)
        self.assertEqual(["0110", None, "1111", None],
                         self.state.approved.column("occup_isco"))
        card = self.card(text, "isco_version")
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("version basis  the 2 distinct codes fully match isco_2008",
                      card)
        self.assertNotIn("the version rule gives", card)
        self.assertIsNone(self.task("isco_version").get("flag"))
        # 0110 is major group 0 (armed forces, 10) and 1111 is group 1.
        self.assertEqual([10, None, 1, None], self.state.approved.column("occup"))

    def test_the_two_digit_rule_on_the_same_codes_keeps_two_digits(self):
        # The other direction: pad_two_digit on the same column gives the
        # two-digit codes, as in build B2.
        code, text, _asked = self.run_agent("OCC", {
            "occup_isco": ["a"], "isco_version": ["a"], "occup": ["a"],
            "occup_skill": ["a"]})
        self.assertEqual("done", code, text)
        card = self.card(text, "occup_isco")
        self.assertIn("pad_two_digit: pad OccCode to 4", card)
        self.assertEqual(["0100", None, "1100", None],
                         self.state.approved.column("occup_isco"))


if __name__ == "__main__":
    unittest.main()
