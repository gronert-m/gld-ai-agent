"""T0. A content-wrong dataset must STOP the run without being called an execution fault.

Before this channel existed, a ``severity="error"`` finding became the ledger status
``flagged``, ``execution_failed`` tripped only when a check actually crashed, and
``advance_to_step_6`` was defined as ``not execution_failed``. A dataset that was simply
wrong was therefore *noted*, and Step 6 ran anyway.

The channel is deliberately narrow. It does not introduce a new run status and it does not
introduce a new exit code, because the pipeline runner accepts only the values that
already exist; and it never sets ``execution_failed``, because relabelling a semantic
fault as an execution fault is the thing it was built to prevent.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import support_survey as S

from gld_validation.results import build_check_ledger, summarize_run
from gld_validation.results import issue as make_issue
import validate_single_year_output as output_validator

RULES = [
    {
        "check_id": "blocking_rule", "family": "weight", "description": "opted in",
        "content_block": True, "finding_ids": ["bad_data"],
    },
    {"check_id": "advisory_rule", "family": "logic", "description": "not opted in"},
]


class ContentBlockLedgerTests(unittest.TestCase):
    def _summary(self, issues, family_failures=None):
        records = build_check_ledger(RULES, issues, set(), family_failures or {})
        return summarize_run(records, issues)

    def test_an_opted_in_finding_blocks_step_6_without_claiming_an_execution_failure(self) -> None:
        issues = [make_issue("W", "bad_data", "weight", "error", "no usable weight")]
        summary = self._summary(issues)
        self.assertFalse(summary["execution_failed"], "a wrong dataset is not a crashed run")
        self.assertTrue(summary["content_block"])
        self.assertEqual(summary["content_blocking_checks"], ["blocking_rule"])
        self.assertFalse(summary["advance_to_step_6"])
        self.assertEqual(summary["status"], "completed_with_findings")

    def test_an_error_finding_that_did_not_opt_in_does_not_block(self) -> None:
        """Blocking is an explicit opt-in set, never "any severity=error"."""
        issues = [make_issue("L", "advisory_rule", "age", "error", "ages look odd")]
        summary = self._summary(issues)
        self.assertFalse(summary["content_block"])
        self.assertEqual(summary["content_blocking_checks"], [])
        self.assertTrue(summary["advance_to_step_6"])

    def test_a_check_crash_still_sets_execution_failed(self) -> None:
        summary = self._summary([], {"logic": "TypeError: boom"})
        self.assertTrue(summary["execution_failed"])
        self.assertFalse(summary["content_block"])
        self.assertFalse(summary["advance_to_step_6"])
        self.assertEqual(summary["status"], "completed_with_execution_failure")

    def test_an_opted_in_check_that_merely_passed_does_not_block(self) -> None:
        summary = self._summary([])
        self.assertFalse(summary["content_block"])
        self.assertTrue(summary["advance_to_step_6"])

    def test_an_unregistered_finding_can_never_block(self) -> None:
        """Unregistered findings join the ledger as ``flagged`` rows; none of them opts in."""
        issues = [make_issue("X", "never_registered", "v", "error", "surprise")]
        records = build_check_ledger(RULES, issues, set())
        extra = next(record for record in records if record.check_id == "never_registered")
        self.assertEqual(extra.status, "flagged")
        self.assertFalse(extra.content_block)
        self.assertFalse(summarize_run(records, issues)["content_block"])

    def test_a_crashed_opted_in_check_reports_both_faults_truthfully(self) -> None:
        summary = self._summary([], {"blocking_rule": "TypeError: boom"})
        self.assertTrue(summary["execution_failed"])
        self.assertTrue(summary["content_block"])
        self.assertFalse(summary["advance_to_step_6"])

    def test_the_run_status_enum_gained_no_new_value(self) -> None:
        """C8: the pipeline runner advances only on the three statuses that exist today."""
        self.assertEqual(
            output_validator.VALID_STATUSES,
            {"completed", "completed_with_findings", "completed_with_execution_failure"},
        )

    def test_the_ledger_status_enum_gained_no_new_value(self) -> None:
        registry = json.loads(
            (S.ROOT / "references" / "validation_rules.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            registry["status_values"],
            ["passed", "flagged", "not_applicable", "not_accessible", "failed"],
        )

    def test_the_declared_blocking_set_is_exactly(self) -> None:
        """DECLARED CONTRACT CHANGE C1: the blocking set grows from one rule to two.

        Wave 1 shipped ``survey_weight_usable`` as the only rule opted in to the
        content-block channel. Wave 2 adds ``declared_targets_populated`` (W2-C): a Step 3
        mapping that declares a target and a harmonized dataset that does not carry it are
        two artifacts of the same run contradicting each other, with no threshold and no
        tolerance to argue about. It is the only new blocker in the wave; W2-A, W2-B, W2-D
        and W2-E are flag-only by construction.

        This assertion is deliberately an EXACT set and must stay one. Its whole value is
        that a new blocker cannot arrive unannounced -- relaxing it to "at least one" would
        let the next one land silently. Extending it is a decision to be made and declared,
        which is what this docstring records.

        Wave 2b adds no blocker: C1 NARROWS ``declared_targets_populated`` through registry
        data and its advisory half carries no ``content_block``; W2-F, W2-G and W2-I block
        at Step 3 through semantic rejection in the harmonization skill, not through this
        channel. There are exactly two blocking mechanisms in this pipeline and Wave 2b
        invented neither.
        """
        registry = json.loads(
            (S.ROOT / "references" / "validation_rules.json").read_text(encoding="utf-8")
        )
        opted_in = [rule["check_id"] for rule in registry["rules"] if rule.get("content_block")]
        self.assertEqual(sorted(opted_in), ["declared_targets_populated", "survey_weight_usable"])

    def test_the_blocker_that_would_contradict_a_shipped_rule_carries_its_exemption(self) -> None:
        """W2-C blocks on an unpopulated declared target. ``subnatid_previous_populated``
        requires the reserved ``_prev`` fields to be ENTIRELY missing. Both are shipped
        rules in one registry, so without the exemption a mapping that declares a ``_prev``
        field makes them demand opposite things and a CORRECT dataset blocks. The exemption
        is data on the rule, not code in the check, so it is visible right here."""
        registry = json.loads(
            (S.ROOT / "references" / "validation_rules.json").read_text(encoding="utf-8")
        )
        rules = {rule["check_id"]: rule for rule in registry["rules"]}
        reserved = set(rules["subnatid_previous_populated"]["requires_any"])
        self.assertEqual(reserved, {"subnatid1_prev", "subnatid2_prev", "subnatid3_prev"})
        self.assertTrue(reserved.issubset(set(rules["declared_targets_populated"]["exempt_targets"])))


def _registry() -> dict:
    return json.loads((S.ROOT / "references" / "validation_rules.json").read_text(encoding="utf-8"))


def _rules_by_id() -> dict:
    return {rule["check_id"]: rule for rule in _registry()["rules"]}


class UniverseGateRegistryTests(unittest.TestCase):
    """C1, Wave 2b. The exemption is REGISTRY DATA, and these are its invariants.

    The check this data narrows exists to catch "the AI claimed a target and never
    populated it", and the Step 3 mapping is written by the AI being checked. A
    mapping-authored ``expected_empty`` field would therefore hand the exemption pen to the
    party being checked. Gates live here instead: in the repo, curated in a diff, evaluated
    against the run's own harmonized data.

    The evaluator lives in ``checks_declared.py`` and is another agent's file. What is
    provable HERE is the shape of the contract both sides read, and every assertion below
    is one an evaluator bug or a careless edit would break.
    """

    GATE_FORMS = ({"column", "equals"}, {"column", "at_least"}, {"column", "nonmissing"})

    def setUp(self) -> None:
        self.rules = _rules_by_id()
        self.declared = self.rules["declared_targets_populated"]
        self.gates = self.declared["universe_gates"]

    def test_the_advisory_rule_exists_and_carries_no_content_block_key(self) -> None:
        """The exemption's visible half must never be able to stop a run.

        Asserted as "the key is absent", not "the key is false": ``content_block: false``
        would read as a decision that could be flipped, and the shipped kill switch for
        the other two rules is DELETING the key. Absence is the same statement in the
        same vocabulary.
        """
        advisory = self.rules["declared_target_universe_exempt"]
        self.assertNotIn("content_block", advisory)
        self.assertEqual(advisory["family"], "declared")
        self.assertEqual(advisory["finding_ids"], ["declared_target_universe_exempt"])

    def test_the_exemption_finding_can_never_be_matched_by_the_blocking_rule(self) -> None:
        """THE HARD INVARIANT. If ``declared_target_universe_exempt`` appeared in the
        blocker's ``finding_ids``, ``build_check_ledger`` would match the advisory finding
        to ``declared_targets_populated``, flag it, and the exemption would block the very
        run it exists to release. Same for the prefix and block sweeps.
        """
        self.assertNotIn("declared_target_universe_exempt", self.declared["finding_ids"])
        self.assertEqual(self.declared["finding_ids"], ["declared_target_absent", "declared_target_all_missing"])
        for rule in _registry()["rules"]:
            if not rule.get("content_block"):
                continue
            self.assertNotIn("declared_target_universe_exempt", rule.get("finding_ids", []))
            for prefix in rule.get("finding_prefixes", []):
                self.assertFalse("declared_target_universe_exempt".startswith(prefix), rule["check_id"])
            self.assertNotIn("7. Declared targets", rule.get("finding_blocks", []))

    def test_every_gate_uses_one_of_exactly_three_forms(self) -> None:
        """The vocabulary must not grow. Anything outside it is malformed, and malformed
        means the block stands -- so an unrecognised form is a silent false block waiting
        to happen, not a silent exemption. Catch it here instead."""
        for target, gate in self.gates.items():
            self.assertIsInstance(gate, dict, target)
            self.assertIn(set(gate), self.GATE_FORMS, f"{target}: {gate}")
            self.assertIsInstance(gate["column"], str, target)
            if "equals" in gate:
                self.assertIsInstance(gate["equals"], (int, float, str), target)
                self.assertNotIsInstance(gate["equals"], bool, target)
            if "at_least" in gate:
                self.assertIsInstance(gate["at_least"], (int, float), target)
                self.assertNotIsInstance(gate["at_least"], bool, target)
            if "nonmissing" in gate:
                self.assertIs(gate["nonmissing"], True, target)

    def test_no_target_gates_on_itself(self) -> None:
        """Self-gating is forgery with extra steps: an empty target would testify that its
        own universe is empty."""
        for target, gate in self.gates.items():
            self.assertNotEqual(gate["column"], target)

    def test_no_gate_column_is_itself_a_gated_target(self) -> None:
        """No chains. A gate has to be corroborated by data the run really carries; if the
        gate column could itself be exempted for being empty, the corroboration is
        circular. The anti-forgery rule already blocks an unpopulated gate at run time --
        this keeps the DATA from suggesting otherwise."""
        columns = {gate["column"] for gate in self.gates.values()}
        self.assertEqual(columns & set(self.gates), set())

    def test_no_gate_column_is_an_exempt_target(self) -> None:
        """A gate column that the blocker is forbidden to look at cannot corroborate
        anything."""
        self.assertEqual(
            {gate["column"] for gate in self.gates.values()} & set(self.declared["exempt_targets"]),
            set(),
        )

    def test_every_gated_target_and_gate_column_is_a_real_gld_variable(self) -> None:
        """A typo fails CLOSED -- the gate names a column the data does not have, so the
        block stands. That is safe and invisible, which is the problem: the entry looks
        like a safeguard and is inert. The GLD schema is the spelling authority."""
        seed = json.loads(S.SEED.read_text(encoding="utf-8"))
        known = set(seed["variable_order"])
        unknown = sorted(
            {t for t in self.gates if t not in known}
            | {gate["column"] for gate in self.gates.values() if gate["column"] not in known}
        )
        self.assertEqual(unknown, [])

    def test_the_seeded_universes_are_the_ones_the_contract_family_already_encodes(self) -> None:
        """Nothing invented. Every gate mirrors a universe ``checks_contract`` enforces in
        the other direction: it flags a follow-up POPULATED outside its universe, and these
        gates excuse the same follow-up being EMPTY when that universe is empty."""
        from gld_validation import checks_contract

        for target in checks_contract.MIGRATION_FOLLOWUPS:
            self.assertEqual(self.gates[target], {"column": "migrated_binary", "equals": 1}, target)
        for target in checks_contract.TRAINING_FOLLOWUPS:
            self.assertEqual(self.gates[target], {"column": "vocational", "equals": 1}, target)
        self.assertEqual(self.gates["nlfreason"], {"column": "lstatus", "equals": 3})
        self.assertEqual(self.gates["nlfreason_year"], {"column": "lstatus_year", "equals": 3})
        self.assertEqual(self.gates["unempldur_l"], {"column": "lstatus", "equals": 2})
        self.assertEqual(self.gates["unempldur_u_year"], {"column": "lstatus_year", "equals": 2})
        for target in [name for name in checks_contract.JOB_WEEK if name.endswith("_2")]:
            self.assertEqual(self.gates[target], {"column": "njobs", "at_least": 2}, target)

    def test_the_primary_job_universe_is_deliberately_not_gated(self) -> None:
        """A gate on ``lstatus == 1`` would never fire in a labour force survey -- the
        employed count is never zero -- and a gate that never fires is a line of data
        pretending to be a safeguard. The omission is recorded, not accidental."""
        for target in ("empstat", "whours", "wage_total", "occup"):
            self.assertNotIn(target, self.gates)
        self.assertIn("lstatus == 1", self.declared["universe_gates_not_seeded"])

    def test_the_fail_closed_rule_and_the_anti_forgery_rule_are_written_down(self) -> None:
        """The evaluator is another agent's file. This string is the contract it reads, so
        the two rules that make the design safe have to be stated in the data itself."""
        reason = self.declared["universe_gates_reason"]
        self.assertIn("ANTI-FORGERY", reason)
        self.assertIn("declared_target_absent", reason)
        self.assertIn("MUST NOT GROW", reason)
        self.assertIn("declared_target_universe_exempt", reason)

    def test_emptying_the_gates_is_the_kill_switch(self) -> None:
        """A data-level switch, not a code revert: the check keeps running and reporting,
        it stops exempting. Proven by construction -- the gates are a plain object on the
        rule and nothing else in the registry references them."""
        self.assertIsInstance(self.gates, dict)
        others = [
            rule["check_id"] for rule in _registry()["rules"]
            if rule["check_id"] != "declared_targets_populated" and "universe_gates" in rule
        ]
        self.assertEqual(others, [])


class OutputValidatorTests(unittest.TestCase):
    """``advance_to_step_6`` is no longer the inverse of ``execution_failed``. The
    coherence guard was replaced, not removed."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        S.no_network(self)

    def _validated(self, mutate=None) -> list[str]:
        summary = S.validate(self.base, [None] * 14)  # weight column of all-missing
        path = Path(summary["outputs"]["summary_json"])
        payload = json.loads(path.read_text(encoding="utf-8"))
        if mutate:
            mutate(payload)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return output_validator.validate(path)

    def test_a_real_blocked_summary_is_accepted(self) -> None:
        self.assertEqual(self._validated(), [])

    def test_a_summary_claiming_advancement_while_blocked_is_rejected(self) -> None:
        errors = self._validated(lambda payload: payload.update({"advance_to_step_6": True}))
        self.assertTrue(
            any("not execution_failed and not content_block" in error for error in errors),
            errors,
        )

    def test_a_summary_with_content_block_stripped_is_rejected(self) -> None:
        """A truncated summary must not be readable as "no block"."""
        def strip(payload: dict) -> None:
            payload.pop("content_block")
            payload.pop("content_blocking_checks")
        errors = self._validated(strip)
        self.assertTrue(any("content_block" in error for error in errors), errors)

    def test_a_block_with_an_empty_blocking_list_is_rejected(self) -> None:
        errors = self._validated(lambda payload: payload.update({"content_blocking_checks": []}))
        self.assertTrue(any("non-empty content_blocking_checks" in error for error in errors), errors)


class ExitCodeTests(unittest.TestCase):
    """The exit code stays 2. ``run_step5`` accepts only ``{0, 2}``; a new code would be
    re-labelled as a subprocess failure, which is an execution fault."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)

    def _run(self, weights) -> subprocess.CompletedProcess:
        root = S.survey_root(self.base, weights)
        return subprocess.run(
            [sys.executable, str(S.SCRIPTS / "run_single_year_validation.py"),
             "--survey-root", str(root), "--schema", str(S.SEED), "--rules", str(S.RULES)],
            capture_output=True, text=True, cwd=str(S.SCRIPTS),
        )

    def test_a_content_block_exits_2_and_reports_no_execution_failure(self) -> None:
        completed = self._run(None)
        self.assertEqual(completed.returncode, 2)
        summary = json.loads(completed.stdout)
        self.assertTrue(summary["content_block"])
        self.assertFalse(summary["execution_failed"])
        self.assertFalse(summary["advance_to_step_6"])

    def test_a_clean_run_still_exits_0(self) -> None:
        completed = self._run([float(10 + index) for index in range(14)])
        self.assertEqual(completed.returncode, 0)
        self.assertTrue(json.loads(completed.stdout)["advance_to_step_6"])


if __name__ == "__main__":
    unittest.main()
