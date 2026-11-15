"""Documented rescaling of active weights through the real proposal pipeline.

All weights, evidence and survey records are synthetic. No provider is used.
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

import test_arithmetic as arithmetic
import section_run

WEIGHTS = ("weight", "weight_q")


def scaled_weight(variable, source="raw_weight"):
    return arithmetic.arithmetic_proposal(
        variable,
        {"multiply": [arithmetic.col(source, "thousands of people"), arithmetic.num(1000)]},
        {source: [-99]})


def preserve_source(proposal):
    variable = proposal["variable"]
    proposal["preserve_and_compare"] = {
        "provided_source_ids": [variable],
        "preserved_names": [{"source_id": variable, "name": variable + "_provided"}],
        "comparison": "requested", "reason": "Preserve the delivered scale for comparison.",
    }
    return proposal


class WeightArithmeticTests(unittest.TestCase):
    def test_thousands_scale_keeps_decimals_and_missing_values(self):
        before = {"raw_weight": [1.25, 0.00125, None, -99.0, 0.0, 2.000125]}
        original = copy.deepcopy(before)
        for variable in WEIGHTS:
            with self.subTest(variable=variable):
                execution = arithmetic.executor.execute_variable(
                    scaled_weight(variable), before, column_types={"raw_weight": "numeric"})
                values = list(execution.result.after[variable])
                # CHANGED (2026-11-14, text weight): a weight of 0 becomes
                # missing (the owner's decision of 2026-11-13).
                self.assertEqual([1250.0, 1.25, None, None, None], values[:5])
                self.assertAlmostEqual(2000.125, values[5], places=9)
                self.assertEqual(original, before)
                summary = execution.display["summary"]
                self.assertEqual("weights", summary["form"])
                self.assertEqual(3, summary["positive_rows"])
                self.assertEqual(0, summary["zero_rows"])
                self.assertEqual(3, summary["missing_rows"])
                self.assertEqual(1, execution.display["not_positive_rows"])
                self.assertAlmostEqual(3251.375, summary["weight_sum"], places=9)
                self.assertEqual(1, execution.display["arithmetic"]["missing_code"])

    def test_active_weight_proposals_pass_transport_and_runnable_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            for variable in WEIGHTS:
                with self.subTest(variable=variable):
                    proposal = scaled_weight(variable)
                    arithmetic.transport._validate_candidate(
                        proposal, available_columns={"raw_weight"},
                        proposal_schema=arithmetic.output_schema(variable))
                    attempt = Path(folder) / variable
                    attempt.mkdir()
                    (attempt / "proposal.json").write_text(json.dumps(proposal), encoding="utf-8")
                    self.assertIsNone(section_run._cannot_run(attempt))
                    block = arithmetic.render(proposal, available_columns={"raw_weight"},
                                              column_types={"raw_weight": "numeric"})
                    self.assertIn("raw_weight * 1000", block)
                    self.assertIn(f"label var {variable}", block)
                    self.assertNotIn("lstatus", block)

    def test_numeric_type_and_declared_missing_rules_still_apply(self):
        # CHANGED (2026-11-15, the column types): code gives a text weight
        # source the key conversion, and gives the text missing code "-99"
        # of a number column the number -99. The test asserted a stop for
        # both. Now the text weight gives its number, and a missing code
        # that is not a plain number ("NA") still stops. Owner, 2026-11-15:
        # "lets make sure nothing will interrupt that or no execution error
        # would occur".
        for variable in WEIGHTS:
            with self.subTest(variable=variable):
                run = arithmetic.executor.execute_variable(
                    scaled_weight(variable), {"raw_weight": ["1.25"]},
                    column_types={"raw_weight": "string"})
                self.assertEqual([1250.0], list(run.result.after[variable]))
                broken = scaled_weight(variable)
                broken["sources"][0]["missing_codes"] = ["NA"]
                with self.assertRaisesRegex(arithmetic.adapter.UnsupportedConstruction,
                                            "raw_weight is numeric"):
                    arithmetic.render(broken, available_columns={"raw_weight"},
                                      column_types={"raw_weight": "numeric"})

    def test_rescaling_existing_target_requires_and_keeps_approved_alias(self):
        for variable in WEIGHTS:
            with self.subTest(variable=variable):
                before = {variable: [1.25, 0.00125, None, -99.0]}
                original = copy.deepcopy(before)
                proposal = scaled_weight(variable, variable)
                types = {variable: "numeric"}
                with self.assertRaisesRegex(arithmetic.executor.ProposalExecutionError,
                                            "must be preserved under an approved alias"):
                    arithmetic.executor.execute_variable(proposal, before, column_types=types)
                with self.assertRaisesRegex(arithmetic.adapter.UnsupportedConstruction,
                                            "explicit preservation"):
                    arithmetic.render(proposal, available_columns=set(before), column_types=types)
                preserve_source(proposal)
                execution = arithmetic.executor.execute_variable(proposal, before, column_types=types)
                self.assertEqual([1250.0, 1.25, None, None], list(execution.result.after[variable]))
                self.assertEqual(original[variable],
                                 list(execution.result.after[variable + "_provided"]))
                self.assertEqual(original, before)
                block = arithmetic.render(proposal, available_columns=set(before), column_types=types)
                self.assertLess(block.index(f"clonevar {variable}_provided = {variable}"),
                                block.index(f"drop {variable}"))
                self.assertLess(block.index(f"{variable} * 1000"),
                                block.index(f"drop {variable}"))


class WeightArithmeticCardTests(arithmetic.ArithmeticCardCase):
    def test_checked_saved_card_displays_rescaling_and_weight_summary(self):
        for variable in WEIGHTS:
            with self.subTest(variable=variable):
                root = self.arithmetic_attempt(
                    scaled_weight(variable), {"raw_weight": [1.25, 0.00125, None, -99.0]},
                    {}, name=variable + "-scale")
                text = self.text(root)
                self.assertIn(f"formula: {variable} = raw_weight (thousands of people) x 1000", text)
                self.assertIn("blank rule:", text)
                self.assertIn(f"gives a blank {variable}", text)
                self.assertEqual("weights", self.done.display["summary"]["form"])
                self.assertEqual([1250.0, 1.25, None, None],
                                 list(self.done.result.after[variable]))


if __name__ == "__main__":
    unittest.main()
