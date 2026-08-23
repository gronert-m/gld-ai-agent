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
        # DECLARED CONTRACT CHANGE D5a (Wave 2b, C1). This list grew by one entry. When the
        # check cannot run at all, the advisory rule ``declared_target_universe_exempt``
        # must read ``not_applicable`` too -- no in-scope target means no exemption
        # analysis was performed, and ``passed`` on that row would claim one was. The
        # contract is stated in that rule's own ``notes`` in validation_rules.json.
        self.assertEqual(
            checks_declared.get_check_events(),
            [
                {"check_id": "declared_targets_populated", "status": "not_applicable"},
                {"check_id": "declared_target_universe_exempt", "status": "not_applicable"},
            ],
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


class UniverseGateExemptionTests(unittest.TestCase):
    """C1. A legitimately empty universe must not block -- and must not be forgeable.

    Every case here is an EXECUTED run against a real survey root, because the thing being
    proved is a verdict (``content_block`` / the process exit code), not a helper's return
    value. The three headline cases differ in ONE input: the values in the gate column.

        gate all 0            nobody is in the universe        -> exempt, exit 0
        gate has one 1        somebody is, and carries nothing -> BLOCKS
        gate entirely missing the universe was never measured  -> BLOCKS  <-- anti-forgery

    The third is the load-bearing one. If an empty mapping could silence itself by gating
    an empty target on another empty column, the exemption would be a hole rather than a
    narrowing, and every one of these tests would be theatre. Do not weaken it.
    """

    GATED_TARGET = "migrated_ref_time"
    GATE_COLUMN = "migrated_binary"
    MAPPING = {
        "migrated_ref_time": {"sources": ["p_mig_ref"]},
        "migrated_binary": {"sources": ["p_mig"]},
    }

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        S.no_network(self)

    def _run(self, gate_values, *, mapping: dict | None = None, **columns) -> tuple[dict, Path]:
        data = S.frame_with_universe(
            self.GATE_COLUMN, gate_values, empty_targets=[self.GATED_TARGET],
            weights=WEIGHTS, **columns,
        )
        root = S.survey_root_with(self.base, data)
        S.with_mapping(root, self.MAPPING if mapping is None else mapping)
        return S.run_validation(root), root

    # -- the three headline cases -----------------------------------------

    def test_a_legitimately_empty_universe_does_not_block_and_exits_zero(self) -> None:
        """THE OBSERVED DEFECT, fixed. Measured before C1: this run blocked.

        ``migrated_binary`` is present and populated with 14 zeros -- nobody in this survey
        migrated -- so ``migrated_ref_time`` being entirely missing is the dataset agreeing
        with itself, not a mapping that failed.
        """
        summary, root = self._run(0)
        self.assertFalse(summary["content_block"])
        self.assertEqual(summary["content_blocking_checks"], [])
        self.assertTrue(summary["advance_to_step_6"])
        self.assertFalse(summary["execution_failed"])
        self.assertEqual(S.run_cli(root).returncode, 0)

        found = S.findings(summary)
        exempt = found[found["check_id"] == "declared_target_universe_exempt"]
        self.assertEqual(list(exempt["variable"]), [self.GATED_TARGET])
        self.assertEqual(list(exempt["severity"]), ["review"])
        self.assertIn("migrated_binary == 1", str(exempt.iloc[0]["message"]))
        self.assertIn("14 populated", str(exempt.iloc[0]["message"]))
        self.assertTrue(found[found["check_id"] == "declared_target_all_missing"].empty)

        self.assertEqual(S.record(summary, "declared_targets_populated")["status"], "passed")
        self.assertEqual(
            S.record(summary, "declared_target_universe_exempt")["status"], "flagged"
        )

    def test_anti_forgery_a_qualifying_record_with_no_value_still_blocks(self) -> None:
        """Step 6. One person migrated and carries no reference time: a real failure."""
        summary, root = self._run([1] + [0] * 13)
        self.assertTrue(summary["content_block"])
        self.assertEqual(summary["content_blocking_checks"], ["declared_targets_populated"])
        self.assertFalse(summary["advance_to_step_6"])
        self.assertFalse(summary["execution_failed"], "a wrong dataset is not a crashed run")
        self.assertEqual(S.run_cli(root).returncode, 2)

        found = S.findings(summary)
        blocking = found[found["check_id"] == "declared_target_all_missing"]
        self.assertEqual(list(blocking["variable"]), [self.GATED_TARGET])
        # The message must name the qualifying count, or a reviewer cannot tell a real
        # failure from a gate that was simply never consulted.
        self.assertIn("1 records satisfy the declared universe", str(blocking.iloc[0]["message"]))
        self.assertTrue(found[found["check_id"] == "declared_target_universe_exempt"].empty)

    def test_anti_forgery_an_unpopulated_gate_grants_nothing(self) -> None:
        """STEP 4, THE LOAD-BEARING RULE, AND THE REASON THE DESIGN IS SAFE.

        This is exactly how a mapping that produced nothing would silence itself: declare a
        gated target, leave it empty, and leave the gate column empty too. An unpopulated
        gate has measured no universe, so it proves nothing and grants nothing. BOTH
        targets block, which is the pre-C1 answer, unchanged.
        """
        summary, root = self._run(None)
        self.assertTrue(summary["content_block"])
        self.assertFalse(summary["advance_to_step_6"])
        self.assertEqual(S.run_cli(root).returncode, 2)

        found = S.findings(summary)
        blocking = found[found["check_id"] == "declared_target_all_missing"]
        self.assertEqual(
            sorted(blocking["variable"]), ["migrated_binary", "migrated_ref_time"]
        )
        self.assertIn("is itself entirely missing", str(
            blocking[blocking["variable"] == self.GATED_TARGET].iloc[0]["message"]
        ))
        self.assertTrue(found[found["check_id"] == "declared_target_universe_exempt"].empty)

    def test_a_target_with_no_gate_at_all_still_blocks(self) -> None:
        """Step 1. ``wage_no_compen`` has no entry in ``universe_gates``."""
        summary, _ = self._run(
            0,
            mapping={**self.MAPPING, "wage_no_compen": {"sources": ["p_wage"]}},
            wage_no_compen=[None] * 14,
        )
        self.assertTrue(summary["content_block"])
        found = S.findings(summary)
        blocking = found[found["check_id"] == "declared_target_all_missing"]
        self.assertEqual(list(blocking["variable"]), ["wage_no_compen"])
        self.assertIn("no universe gate is recorded", str(blocking.iloc[0]["message"]))
        # ...while the gated target in the same run is still exempted. One run, both answers.
        self.assertEqual(
            list(found[found["check_id"] == "declared_target_universe_exempt"]["variable"]),
            [self.GATED_TARGET],
        )

    def test_declared_target_absent_blocks_even_with_a_satisfied_empty_gate(self) -> None:
        """The exemption must not leak onto the OTHER diagnosis.

        ``migrated_ref_time`` has a gate and the gate is empty, but the column was never
        written at all. A universe argument explains an empty column; it cannot explain a
        column that does not exist.
        """
        data = S.frame_with_universe(self.GATE_COLUMN, 0, weights=WEIGHTS)
        self.assertNotIn(self.GATED_TARGET, data.columns)
        root = S.survey_root_with(self.base, data)
        S.with_mapping(root, self.MAPPING)
        summary = S.run_validation(root)

        self.assertTrue(summary["content_block"])
        self.assertFalse(summary["advance_to_step_6"])
        found = S.findings(summary)
        self.assertEqual(
            list(found[found["check_id"] == "declared_target_absent"]["variable"]),
            [self.GATED_TARGET],
        )
        self.assertTrue(found[found["check_id"] == "declared_target_universe_exempt"].empty)

    # -- fail-closed: every malformed shape leaves the block standing ------

    def test_every_malformed_gate_fails_closed_without_crashing(self) -> None:
        """Step 2 and step 3, over the whole space of ways a curated list goes wrong.

        A typo in the registry must never silence a blocker. The key set is matched
        EXACTLY against the three legal forms, so an extra key is as fatal as a missing
        one, and ``True`` is rejected as a threshold because ``isinstance(True, int)``.
        """
        malformed = {
            "not an object": "migrated_binary == 1",
            "unknown key": {"column": "migrated_binary", "eq": 1},
            "extra key": {"column": "migrated_binary", "equals": 1, "at_least": 2},
            "missing column": {"equals": 1},
            "empty column": {"column": "   ", "equals": 1},
            "column wrong type": {"column": 7, "equals": 1},
            "equals wrong type": {"column": "migrated_binary", "equals": [1]},
            "at_least not a number": {"column": "migrated_binary", "at_least": "2"},
            "at_least is a bool": {"column": "migrated_binary", "at_least": True},
            "nonmissing false": {"column": "migrated_binary", "nonmissing": False},
        }
        for label, gate in malformed.items():
            with self.subTest(label):
                self.assertTrue(checks_declared.malformed_reason(gate), label)
        # And the two legal-but-unevaluable shapes, which are not malformed and still block.
        frame = S.frame_with_universe(self.GATE_COLUMN, 0, empty_targets=[self.GATED_TARGET],
                                      weights=WEIGHTS)
        for label, gate in {
            "gate column absent": {"column": "no_such_column", "equals": 1},
            "at_least on a non-numeric column": {"column": "hhid", "at_least": 2},
        }.items():
            with self.subTest(label):
                verdict = checks_declared.evaluate_gate(
                    frame, self.GATED_TARGET, {self.GATED_TARGET: gate}
                )
                self.assertFalse(verdict.exempt, label)
                self.assertTrue(verdict.reason)

    def test_a_malformed_gate_blocks_the_run_it_would_have_exempted(self) -> None:
        """The same fixture that exits 0 with the shipped gate, run with a broken one."""
        broken = [
            {**rule, "universe_gates": {self.GATED_TARGET: {"column": "migrated_binary", "eq": 1}}}
            if rule.get("check_id") == checks_declared.CHECK_ID else rule
            for rule in REGISTRY
        ]
        data = S.frame_with_universe(self.GATE_COLUMN, 0, empty_targets=[self.GATED_TARGET],
                                     weights=WEIGHTS)
        root = S.survey_root_with(self.base, data)
        S.with_mapping(root, self.MAPPING)
        checks_declared.reset_check_events()
        issues = checks_declared.run_declared_checks(data, root, {}, broken)
        self.assertEqual([item.check_id for item in issues], ["declared_target_all_missing"])
        self.assertIn("malformed", issues[0].message)

    # -- the kill switch ---------------------------------------------------

    def test_emptying_the_gates_restores_the_pre_c1_answer_exactly(self) -> None:
        """The data-level kill switch (§8). No code change, no revert."""
        killed = [
            {**rule, "universe_gates": {}}
            if rule.get("check_id") == checks_declared.CHECK_ID else rule
            for rule in REGISTRY
        ]
        data = S.frame_with_universe(self.GATE_COLUMN, 0, empty_targets=[self.GATED_TARGET],
                                     weights=WEIGHTS)
        root = S.survey_root_with(self.base, data)
        S.with_mapping(root, self.MAPPING)
        checks_declared.reset_check_events()
        issues = checks_declared.run_declared_checks(data, root, {}, killed)
        self.assertEqual(
            [(item.check_id, item.variable) for item in issues],
            [("declared_target_all_missing", self.GATED_TARGET)],
        )

    # -- the registry contract the evaluator depends on ---------------------

    def test_the_exemption_can_never_block(self) -> None:
        """The hard invariant. If the advisory id were reachable from the blocking rule,
        the exemption would block the very run it exists to release."""
        blocker = checks_declared.rule_options(REGISTRY, checks_declared.CHECK_ID)
        advisory = checks_declared.rule_options(REGISTRY, checks_declared.EXEMPT_CHECK_ID)
        self.assertTrue(blocker.get("content_block"))
        self.assertNotIn("content_block", advisory)
        self.assertNotIn(checks_declared.EXEMPT_CHECK_ID, blocker["finding_ids"])
        self.assertNotIn(checks_declared.EXEMPT_CHECK_ID, checks_declared.FINDING_IDS)
        for prefix in blocker.get("finding_prefixes", []):
            self.assertFalse(checks_declared.EXEMPT_CHECK_ID.startswith(prefix))
        self.assertNotIn(checks_declared.BLOCK, blocker.get("finding_blocks", []))
        self.assertEqual(advisory["finding_ids"], [checks_declared.EXEMPT_CHECK_ID])

    def test_the_nonmissing_form_is_legal_and_inert_and_that_is_recorded(self) -> None:
        """A measured property of the vocabulary, pinned so nobody seeds one by mistake.

        ``{"column": X, "nonmissing": true}`` says the universe is "records where X has a
        value". Step 4 demands X be populated and step 5 demands the universe be empty, and
        those cannot both hold. So the form is well-formed, fail-closed, and can never
        exempt anything. Nothing in the seed uses it.
        """
        gate = {"column": self.GATE_COLUMN, "nonmissing": True}
        self.assertEqual(checks_declared.malformed_reason(gate), "", "the form is legal")
        for values in (0, [1] + [0] * 13, [1] * 14):
            frame = S.frame_with_universe(self.GATE_COLUMN, values,
                                          empty_targets=[self.GATED_TARGET], weights=WEIGHTS)
            verdict = checks_declared.evaluate_gate(
                frame, self.GATED_TARGET, {self.GATED_TARGET: gate}
            )
            self.assertFalse(verdict.exempt, values)
        self.assertNotIn(
            "nonmissing",
            json.dumps(checks_declared.universe_gates(REGISTRY)),
            "the seed must not carry an inert gate",
        )

    def test_the_gate_vocabulary_is_exactly_three_forms_and_the_seed_obeys_it(self) -> None:
        gates = checks_declared.universe_gates(REGISTRY)
        self.assertEqual(len(checks_declared.GATE_FORMS), 3)
        self.assertTrue(gates, "the seeded registry must carry gates")
        for target, gate in gates.items():
            with self.subTest(target):
                self.assertEqual(checks_declared.malformed_reason(gate), "")
                # No chains and no self-corroboration: a gate column that is itself a gated
                # target could be exempted, and an exempted column is one nobody checked.
                self.assertNotEqual(gate["column"], target)
                self.assertNotIn(gate["column"], gates)


if __name__ == "__main__":
    unittest.main()
