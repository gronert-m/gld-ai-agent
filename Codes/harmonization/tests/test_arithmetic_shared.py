"""Shared numeric arithmetic across schemas, execution and saved reviews.

All inputs are invented. These cases exercise units, binary and categorical
codes, integer domains and the labor-age rule through the actual pipeline.
No model or network calls are needed.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from jsonschema import Draft7Validator, ValidationError

import checker_layer as checks
import schema_catalog as catalog
import section_run
import test_arithmetic as arithmetic
from test_arithmetic import arithmetic_proposal, col, num
from test_constructions import context
from test_schema_catalog import age_exact, base
from test_template_adapter import output_schema, render


def age_months(source="age_months", *, rule="blank"):
    proposal = arithmetic_proposal(
        "age", {"divide": [col(source, "months", rule), num(12)]}, {source: [9999]})
    proposal["domain"] = age_exact()["domain"]
    return proposal


def male_codes(source="raw_sex", *, rule="blank"):
    return arithmetic_proposal(
        "male", {"subtract": [num(2), col(source, "survey sex code", rule)]},
        {source: [9]})


def year_offset():
    return arithmetic_proposal(
        "int_year", {"add": [col("raw_year", "documented calendar year"), num(543)]},
        {"raw_year": [-99]})


def labor_codes():
    proposal = arithmetic_proposal(
        "lstatus", {"subtract": [num(4), col("raw_status", "survey status code")]},
        {"raw_status": [9]})
    proposal["domain"] = {"own_use_production": {
        "treatment": "Synthetic codes already exclude own-use production from employment."}}
    return proposal


# Hand-derived expectations also drive the Stata parity suite. The age 18.5
# remains a fraction so the checker can flag it, rather than silently round.
SHARED_CASES = (
    ("age in months", age_months,
     {"age_months": [216.0, 222.0, 0.0, float("nan"), 9999.0, 2520.0]}, {},
     [18.0, 18.5, 0.0, None, None, 210.0]),
    ("binary sex codes", male_codes,
     {"raw_sex": [1.0, 2.0, float("nan"), 9.0, 0.0, 3.0]}, {},
     [1.0, 0.0, None, None, 2.0, -1.0]),
    ("calendar offset", year_offset,
     {"raw_year": [1481.0, 1482.0, float("nan"), -99.0, 1481.5]}, {},
     [2024.0, 2025.0, None, None, 2024.5]),
    ("categorical labor status and labor-age gate", labor_codes,
     {"raw_status": [3.0, 2.0, 1.0, 3.0, 2.0, 9.0, float("nan"), 0.0]},
     {"age": [30.0, 15.0, 40.0, 14.0, float("nan"), 30.0, 30.0, 30.0],
      "minlaborage": [15.0] * 8},
     # CHANGED (2026-11-14, lstatus residual): rows 6 and 7 have no status
     # and age 30, so the residual gives them 3. They were blank.
     [1.0, 2.0, 3.0, None, None, 3, 3, 4.0]),
)


def numeric_contract(value):
    """The independently stated numeric domain in an output contract."""
    if value.get("type") in ("integer", "number"):
        return True
    codes = value.get("enum", [])
    return bool(codes) and all(type(code) in (int, float) for code in codes)


class SharedSchemaTests(unittest.TestCase):
    def test_all_active_numeric_outputs_offer_all_formula_forms(self):
        policies = arithmetic.policies()
        for variable in catalog.catalog_scopes()["active"]:
            schema = output_schema(variable)
            value = schema["$defs"]["value"]
            expected = numeric_contract(value)
            with self.subTest(variable=variable, domain=value):
                operations = arithmetic.contract(variable)["x-gld"].get("operations", [])
                self.assertEqual(expected, "arithmetic" in operations)
                self.assertEqual(expected, catalog.operation_supports("arithmetic", variable))
                self.assertEqual(expected, "arithmetic" in catalog.policy_operations(
                    variable, policies[variable]))
                construction = {"$defs": schema["$defs"],
                                **schema["properties"]["construction"]}
                validator = Draft7Validator(construction)
                for formula in arithmetic.ONE_OF_EACH.values():
                    candidate = arithmetic_proposal(variable, formula)["construction"]
                    self.assertEqual(expected, validator.is_valid(candidate))
                if expected:
                    self.assertIn("formula", schema["$defs"])
                    self.assertIn("calculation_or_derivation", arithmetic.contract(variable)
                                  ["properties"]["construction"]["properties"]["strategy"]["enum"])

    def test_future_numeric_output_needs_no_registration_or_policy_permission(self):
        policy = {"allowed_strategies": ["direct_copy"],
                  "strategy_notes": {"direct_copy": "Copy observed values."},
                  "family": "synthetic", "related_variables": [],
                  "requirements": [], "cautions": []}
        registry = copy.deepcopy(catalog.OPERATIONS)
        original = copy.deepcopy(policy)
        for kind, codes in (("numeric_continuous", None), ("integer", None),
                            ("categorical", [{"value": 0}, {"value": 1}])):
            metadata = {"variable_name": "future_numeric", "canonical_label": "Future numeric",
                        "module_id": "MOD-TEST", "unit_of_analysis": "person", "data_type": kind,
                        "value_codes": codes}
            with self.subTest(kind=kind):
                contract, schema = catalog.build_pair(
                    "future_numeric", policy, metadata, {}, {"sha256": "a" * 64}, {})
                self.assertEqual(["arithmetic"], contract["x-gld"]["operations"])
                proposal = arithmetic_proposal(
                    "future_numeric", {"subtract": [num(2), col("raw_code")]})
                Draft7Validator(schema).validate(proposal)
        self.assertEqual(original, policy)
        self.assertEqual(registry, catalog.OPERATIONS)
        self.assertFalse(any("future_numeric" in item.variables for item in registry.values()))

    def test_string_and_boolean_domains_do_not_gain_numeric_arithmetic(self):
        for value in ({"type": "string"}, {"enum": ["0", "1"]},
                      {"enum": [True, False]}, {"enum": [1, "2"]}):
            with self.subTest(domain=value):
                self.assertFalse(catalog.operation_supports(
                    "arithmetic", "future_value", value_schema=value))
        for variable in ("njobs", "weight_m"):
            with self.subTest(variable=variable):
                self.assertNotIn(variable, catalog.catalog_scopes()["active"])
                self.assertFalse(catalog.operation_supports("arithmetic", variable))
                self.assertFalse((catalog.ROOT / "output schema" /
                                  f"output_{variable}.json").exists())

    def test_age_conversion_keeps_exact_year_domain_and_date_evidence_rules(self):
        catalog.validate_proposal(age_months())
        for form in ("age_from_dates", "age_band_years"):
            proposal = age_months()
            proposal["domain"]["source_form"] = form
            with self.subTest(source_form=form), self.assertRaises(ValidationError):
                catalog.validate_proposal(proposal)


class SharedExecutionTests(unittest.TestCase):
    def test_formulas_execute_without_a_variable_specific_registration(self):
        with tempfile.TemporaryDirectory() as folder:
            for label, make, before, approved, expected in SHARED_CASES:
                proposal = make()
                variable = proposal["variable"]
                with self.subTest(case=label):
                    arithmetic.transport._validate_candidate(
                        proposal, available_columns=set(before), proposal_schema=output_schema(variable))
                    attempt = Path(folder) / variable
                    attempt.mkdir()
                    (attempt / "proposal.json").write_text(json.dumps(proposal))
                    self.assertIsNone(section_run._cannot_run(attempt))
                    execution = arithmetic.executor.execute_variable(
                        proposal, before, column_types=arithmetic.numeric(before),
                        approved_columns=approved)
                    self.assertEqual(expected, list(execution.result.after[variable]))
                    self.assertEqual(1, execution.display["arithmetic"]["missing_code"])
                    self.assertEqual(0, execution.display["unmapped_rows"])

    def test_both_labor_status_entrypoints_apply_the_same_fixed_age_rule(self):
        _, make, before, approved, expected = SHARED_CASES[-1]
        for execute in (arithmetic.executor.execute_variable, arithmetic.executor.execute_lstatus):
            with self.subTest(entrypoint=execute.__name__):
                result = execute(make(), before, approved_columns=approved,
                                 column_types=arithmetic.numeric(before))
                self.assertEqual(expected, list(result.result.after["lstatus"]))
                self.assertEqual({"status": "applied", "rows_set_missing": 2},
                                 result.display["labor_age_gate"])
                self.assertEqual(2, result.display["arithmetic"]["template_line"])

    def test_numeric_domains_are_reviewed_without_silent_rounding_or_recoding(self):
        for index, metric, count in ((0, "whole_rows", 1), (1, "codes_rows", 2),
                                     (2, "whole_rows", 1), (3, "codes_rows", 1)):
            label, make, before, approved, expected = SHARED_CASES[index]
            proposal = make()
            variable = proposal["variable"]
            with self.subTest(case=label):
                execution = arithmetic.executor.execute_variable(
                    proposal, before, column_types=arithmetic.numeric(before), approved_columns=approved)
                report = checks.check_result(
                    variable, before, execution.result.after, proposal=proposal,
                    context=context(len(expected), outside_executor=True,
                                    approved_columns=sorted(approved)))
                finding = next(item for item in report["findings"] if item["check"] == "type_domain")
                self.assertEqual("review", finding["status"])
                self.assertEqual(count, finding["metrics"][metric])
                if variable == "age":
                    self.assertEqual(1, finding["metrics"]["range_rows"])

    def test_missing_code_and_all_blank_rules_hold_for_binary_outputs(self):
        for rule in ("blank", "zero"):
            with self.subTest(rule=rule):
                proposal = male_codes(rule=rule)
                result = arithmetic.executor.execute_variable(
                    proposal, {"raw_sex": [None, 9.0, 1.0, 2.0]},
                    column_types={"raw_sex": "numeric"})
                self.assertEqual([None, None, 1.0, 0.0], list(result.result.after["male"]))
                self.assertEqual(1, result.display["arithmetic"]["missing_code"])
        with self.assertRaisesRegex(arithmetic.executor.ProposalExecutionError, "not a number column"):
            arithmetic.executor.execute_variable(
                male_codes(), {"raw_sex": ["1"]}, column_types={"raw_sex": "string"})

    def test_existing_numeric_target_is_preserved_before_formula_replaces_it(self):
        for variable, make, raw, expected in (
                ("age", age_months, [216.0, None, 9999.0], [18.0, None, None]),
                ("male", male_codes, [1.0, None, 9.0], [1.0, None, None])):
            proposal = make(variable)
            before = {variable: raw}
            with self.subTest(variable=variable):
                with self.assertRaisesRegex(arithmetic.executor.ProposalExecutionError, "preserved"):
                    arithmetic.executor.execute_variable(
                        proposal, before, column_types={variable: "numeric"})
                proposal["preserve_and_compare"] = {
                    "provided_source_ids": [variable],
                    "preserved_names": [{"source_id": variable, "name": variable + "_provided"}],
                    "comparison": "requested", "reason": "Retain delivered values before conversion."}
                execution = arithmetic.executor.execute_variable(
                    proposal, before, column_types={variable: "numeric"})
                self.assertEqual(expected, list(execution.result.after[variable]))
                self.assertEqual(raw, list(execution.result.after[variable + "_provided"]))
                self.assertEqual({variable: raw}, before)
                block = render(proposal, available_columns={variable},
                               column_types={variable: "numeric"})
                self.assertLess(block.index(f"clonevar {variable}_provided = {variable}"),
                                block.index(f"drop {variable}"))


class SharedSavedCardTests(arithmetic.ArithmeticCardCase):
    def test_numeric_category_and_labor_cards_survive_save_and_reload(self):
        for label, make, before, approved, expected in (SHARED_CASES[1], SHARED_CASES[-1]):
            proposal = make()
            variable = proposal["variable"]
            with self.subTest(case=label):
                root = self.arithmetic_attempt(proposal, before, approved, name=variable)
                first = self.text(root)
                self.assertEqual(first, self.text(root))
                self.assertIn(f"formula: {variable} = ", first)
                self.assertIn("blank rule:", first)
                self.assertIn("a missing code", first)
                self.assertEqual(expected, list(self.done.result.after[variable]))
                result = json.loads((root / "result.json").read_text())
                self.assertEqual(self.done.display["arithmetic"], result["diagnostics"]["arithmetic"])

    def test_category_cards_refuse_missing_or_inconsistent_arithmetic_diagnostics(self):
        def missing(display):
            display = dict(display)
            display.pop("arithmetic")
            return display

        def inconsistent(display):
            display = copy.deepcopy(display)
            display["arithmetic"]["missing_code"] += 1
            return display

        for _, make, before, approved, _ in (SHARED_CASES[1], SHARED_CASES[-1]):
            proposal = make()
            for change in (missing, inconsistent):
                with self.subTest(variable=proposal["variable"], change=change.__name__):
                    with self.assertRaisesRegex(arithmetic.review.ProposalReviewError,
                                                "arithmetic counts"):
                        self.arithmetic_attempt(
                            proposal, before, approved, display=change,
                            name=proposal["variable"] + "-" + change.__name__)


if __name__ == "__main__":
    unittest.main()
