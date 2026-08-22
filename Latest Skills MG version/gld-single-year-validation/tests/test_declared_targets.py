"""W2-C. A mapping that claims a target the data does not carry must STOP the run.

This is the only new blocker in Wave 2, so the false-block proof matters as much as the
block proof and both are executed here against a real survey root, not a synthetic ledger.

The two diagnoses are kept apart on purpose. ``declared_target_absent`` means the column
was never written -- the harmonization step for that target did not run.
``declared_target_all_missing`` means it ran and produced nothing, which is the shape that
reads downstream as a legitimately empty variable and is therefore the one that gets
believed.

The mandatory guard: ``subnatid_previous_populated`` in the same registry requires the
reserved ``_prev`` fields to be ENTIRELY missing. Without the exemption those two shipped
rules demand opposite things and a CORRECT dataset blocks. ``test_a_correct_survey_...``
is that adversarial case and it must never be weakened to make anything else pass.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

import support_survey as S

from gld_validation import checks_declared
import validate_single_year_output as output_validator

#: Varied, positive weights, so the Wave-1 weight guard is not the thing doing the blocking.
WEIGHTS = [float(10 + index) for index in range(14)]

REGISTRY = json.loads(S.RULES.read_text(encoding="utf-8"))["rules"]


class DeclaredTargetsRunTests(unittest.TestCase):
    """Executed runs against a real survey root: the ledger, the summary and the exit code."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        S.no_network(self)

    def _run(self, data: pd.DataFrame, mapping: dict | None) -> tuple[dict, Path]:
        root = S.survey_root_with(self.base, data)
        if mapping is not None:
            S.with_mapping(root, mapping)
        return S.run_validation(root), root

    # -- BLOCK proofs ------------------------------------------------------

    def test_a_declared_target_the_data_does_not_carry_blocks_step_6(self) -> None:
        """The mapping names sources for 'wage_no_compen'; the dataset has no such column."""
        summary, root = self._run(
            S.frame_with(WEIGHTS),
            {"age": {"sources": ["p_age"]}, "wage_no_compen": {"sources": ["p_wage"]}},
        )
        self.assertTrue(summary["content_block"])
        self.assertEqual(summary["content_blocking_checks"], ["declared_targets_populated"])
        self.assertFalse(summary["execution_failed"], "a wrong dataset is not a crashed run")
        self.assertFalse(summary["advance_to_step_6"])
        self.assertEqual(summary["status"], "completed_with_findings")

        row = S.record(summary, "declared_targets_populated")
        self.assertEqual(row["status"], "flagged")
        self.assertTrue(bool(row["content_block"]))

        found = S.findings(summary)
        found = found[found["check_id"] == "declared_target_absent"]
        self.assertEqual(list(found["variable"]), ["wage_no_compen"])

        completed = S.run_cli(root)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertFalse(json.loads(completed.stdout)["execution_failed"])

    def test_a_declared_target_with_no_value_at_all_blocks_and_is_diagnosed_separately(self) -> None:
        """G4. The column exists, the mapping ran, and every record is missing."""
        summary, _ = self._run(
            S.frame_with(WEIGHTS, industrycat10=[None] * 14),
            {"industrycat10": {"sources": ["p_ind"]}},
        )
        self.assertTrue(summary["content_block"])
        self.assertEqual(summary["content_blocking_checks"], ["declared_targets_populated"])
        self.assertFalse(summary["execution_failed"])
        found = S.findings(summary)
        self.assertEqual(
            list(found[found["check_id"] == "declared_target_all_missing"]["variable"]),
            ["industrycat10"],
        )
        self.assertTrue(found[found["check_id"] == "declared_target_absent"].empty)

    def test_a_string_target_of_nothing_but_empty_strings_is_not_populated(self) -> None:
        """Stata writes a missing string as ``""``. Counting those as values would let the
        half-populated dataset this check exists to catch walk straight through."""
        summary, _ = self._run(
            S.frame_with(WEIGHTS, occup_isco=["", "  ", ""] + [""] * 11),
            {"occup_isco": {"sources": ["p_occ"]}},
        )
        self.assertTrue(summary["content_block"])
        found = S.findings(summary)
        found = found[found["check_id"].isin(checks_declared.FINDING_IDS)]
        self.assertEqual(list(found["check_id"]), ["declared_target_all_missing"])
        self.assertEqual(list(found["variable"]), ["occup_isco"])

    # -- FALSE-BLOCK proof (mandatory, adversarial) ------------------------

    def test_a_correct_survey_with_declared_but_reserved_prev_fields_does_not_block(self) -> None:
        """THE MANDATORY FALSE-BLOCK PROOF. Do not weaken this to make anything else pass.

        A legitimately correct survey: every declared target present and populated, a
        ``sources: []`` Step 2 constant that the harmonized file does not carry (G2), and
        the reserved previous-subnational fields declared by the mapping and entirely
        missing in the data -- exactly what ``subnatid_previous_populated`` REQUIRES (G3).
        One of them is present-and-empty and the other is absent, so both branches of the
        exemption are exercised.
        """
        data = S.frame_with(WEIGHTS, subnatid1_prev=[None] * 14)
        root = S.survey_root_with(self.base, data)
        S.with_mapping(root, {
            "age": {"sources": ["p_age"]},
            "male": {"sources": ["p_sex"]},
            "lstatus": {"sources": ["p_act"]},
            "educat4": {"sources": ["p_edu"]},
            "weight": {"sources": ["hhwgt"]},
            "subnatid1_prev": {"sources": ["prev_region"]},   # present, entirely missing
            "subnatid2_prev": {"sources": ["prev_region_2"]},  # not a column at all
            "icls_v": None,                                    # sources: [] -- Step 3's question
        })
        summary = S.run_validation(root)

        self.assertFalse(summary["content_block"], summary["content_blocking_checks"])
        self.assertEqual(summary["content_blocking_checks"], [])
        self.assertFalse(summary["execution_failed"], summary.get("execution_failures"))
        self.assertTrue(summary["advance_to_step_6"])
        self.assertTrue(S.findings(summary).empty or not any(
            S.findings(summary)["check_id"].isin(checks_declared.FINDING_IDS)
        ))
        self.assertEqual(S.record(summary, "declared_targets_populated")["status"], "passed")
        self.assertEqual(S.record(summary, "subnatid_previous_populated")["status"], "passed")
        self.assertEqual(S.run_cli(root).returncode, 0)

    def test_a_target_the_mapping_never_declared_is_not_required(self) -> None:
        """The check tests the mapping's own claims, not the whole GLD schema."""
        summary, _ = self._run(
            S.frame_with(WEIGHTS),
            {"age": {"sources": ["p_age"]}},  # says nothing about wage, hours, geography
        )
        self.assertFalse(summary["content_block"])
        self.assertTrue(summary["advance_to_step_6"])

    # -- Degradation proofs ------------------------------------------------

    def test_no_mapping_at_all_is_not_applicable_and_never_blocks(self) -> None:
        """G1. The default fixture has no ``Work/`` folder; every standalone Step 5 run
        looks like this, and a missing mapping is not evidence about the data."""
        summary, _ = self._run(S.frame_with(WEIGHTS), None)
        self.assertEqual(
            S.record(summary, "declared_targets_populated")["status"], "not_applicable"
        )
        self.assertFalse(summary["content_block"])
        self.assertTrue(summary["advance_to_step_6"])

    def test_two_candidate_mappings_are_not_applicable_rather_than_a_guess(self) -> None:
        root = S.survey_root_with(self.base, S.frame_with(WEIGHTS))
        S.with_mapping(root, {"wage_no_compen": {"sources": ["p_wage"]}}, name="first")
        S.with_mapping(root, {"wage_no_compen": {"sources": ["p_wage"]}}, name="second")
        summary = S.run_validation(root)
        self.assertEqual(
            S.record(summary, "declared_targets_populated")["status"], "not_applicable"
        )
        self.assertFalse(summary["content_block"])

    def test_an_unparseable_mapping_is_not_applicable_and_does_not_crash(self) -> None:
        root = S.survey_root_with(self.base, S.frame_with(WEIGHTS))
        path = S.with_mapping(root, {"wage_no_compen": {"sources": ["p_wage"]}})
        path.write_text("{ not json", encoding="utf-8")
        summary = S.run_validation(root)
        self.assertEqual(
            S.record(summary, "declared_targets_populated")["status"], "not_applicable"
        )
        self.assertFalse(summary["execution_failed"], summary.get("execution_failures"))

    def test_the_blocked_summary_satisfies_the_output_validator(self) -> None:
        summary, _ = self._run(
            S.frame_with(WEIGHTS), {"wage_no_compen": {"sources": ["p_wage"]}}
        )
        self.assertTrue(summary["content_block"])
        self.assertEqual(
            output_validator.validate(Path(summary["outputs"]["summary_json"])), []
        )


class DeclaredTargetsScopingTests(unittest.TestCase):
    """The scoping guards, tested directly so a failure names the guard that broke."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        checks_declared.reset_check_events()

    def _issues(self, data: pd.DataFrame, mapping: dict, rules=None) -> list:
        root = S.survey_root_with(self.base, data)
        S.with_mapping(root, mapping)
        return checks_declared.run_declared_checks(data, root, {}, rules or REGISTRY)

    def test_g2_a_step_2_constant_declaring_no_sources_is_out_of_scope(self) -> None:
        """``sources: []`` is Step 3's question, asked by validate_mapping.py (W2-G)."""
        issues = self._issues(S.frame_with(WEIGHTS), {"icls_v": None, "vermast": None})
        self.assertEqual(issues, [])
        self.assertEqual(
            checks_declared.get_check_events(),
            [{"check_id": "declared_targets_populated", "status": "not_applicable"}],
        )

    def test_g3_the_exemption_is_read_from_the_registry_not_hard_coded(self) -> None:
        options = checks_declared.rule_options(REGISTRY, checks_declared.CHECK_ID)
        self.assertEqual(
            sorted(options["exempt_targets"]),
            ["subnatid1_prev", "subnatid2_prev", "subnatid3_prev"],
        )
        self.assertTrue(
            set(options["exempt_targets"]).issubset(checks_declared.exempt_targets(REGISTRY))
        )

    def test_g3_the_contradiction_stays_closed_even_if_the_exempt_list_is_deleted(self) -> None:
        """Belt and braces. A target another shipped rule requires to be ENTIRELY MISSING
        can never be blocked here for being entirely missing, because the floor is read
        from that rule's own ``requires_any``."""
        stripped = []
        for rule in REGISTRY:
            rule = dict(rule)
            if rule["check_id"] == checks_declared.CHECK_ID:
                rule.pop("exempt_targets", None)
            stripped.append(rule)
        self.assertEqual(
            self._issues(
                S.frame_with(WEIGHTS, subnatid1_prev=[None] * 14),
                {"subnatid1_prev": {"sources": ["prev_region"]}},
                rules=stripped,
            ),
            [],
        )

    def test_a_registry_without_this_rule_does_not_run_the_check(self) -> None:
        """The scoping lives on the rule entry. Unregistered, the check has no scoping and
        would be the false-blocker its own guards prevent, so it declines to run."""
        without = [rule for rule in REGISTRY if rule["check_id"] != checks_declared.CHECK_ID]
        self.assertEqual(
            self._issues(
                S.frame_with(WEIGHTS), {"wage_no_compen": {"sources": ["p_wage"]}}, rules=without
            ),
            [],
        )

    def test_a_malformed_mapping_row_is_skipped_rather_than_turned_into_a_verdict(self) -> None:
        issues = self._issues(
            S.frame_with(WEIGHTS), {"wage_no_compen": {"sources": "p_wage"}}  # a string, not a list
        )
        self.assertEqual(issues, [])

    def test_every_emitted_finding_id_is_declared_by_the_rule(self) -> None:
        """Nothing advisory may ride these ids: every one of them blocks Step 6."""
        rule = checks_declared.rule_options(REGISTRY, checks_declared.CHECK_ID)
        self.assertEqual(sorted(rule["finding_ids"]), sorted(checks_declared.FINDING_IDS))
        issues = self._issues(
            S.frame_with(WEIGHTS, industrycat10=[None] * 14),
            {"industrycat10": {"sources": ["p_ind"]}, "wage_no_compen": {"sources": ["p_wage"]}},
        )
        self.assertEqual(
            sorted(item.check_id for item in issues), sorted(checks_declared.FINDING_IDS)
        )
        self.assertTrue(all(item.severity == "error" for item in issues))


if __name__ == "__main__":
    unittest.main()
