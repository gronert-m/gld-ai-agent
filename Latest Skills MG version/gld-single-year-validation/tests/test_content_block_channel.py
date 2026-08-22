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
