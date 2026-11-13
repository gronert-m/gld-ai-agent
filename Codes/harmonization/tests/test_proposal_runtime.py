"""End-to-end tests for the staged proposal runtime boundary."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import proposal_runtime as runtime
from test_schema_catalog import age_dates, age_exact, base, source


REVISION = {
    "assembly_manifest": {
        "ref": "assembly-plan.json",
        "sha256": "a" * 64,
    },
    "assembled_dataset": {
        "ref": "assembled.dta",
        "sha256": "b" * 64,
        "size": 4096,
    },
}
SHARED_PAYLOAD_SHA256 = "c" * 64


class ProposalRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.proposal = age_exact()
        self.before = {"raw_value": [21, 0, None]}
        self.envelope = {"variable": "age", "proposal": self.proposal}
        self.context = {
            "actual_revision": copy.deepcopy(REVISION),
            "row_ids_before": [0, 1, 2],
            "row_ids_after": [0, 1, 2],
        }

    def test_only_lstatus_is_connected_to_the_console_review_runtime(self):
        root = runtime.proposal_transport.schema_catalog.ROOT / "output schema"
        # CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey:
        # "leave subnatidsurvey missing for now". 64 active, 3 deferred.
        # CHANGED (2026-09-30, B1 run loop): the owner deferred 15 more
        # variables: "lets ignore panel for now", "Lets not code secondary employment for
        # now" and "can we remove t_hours_total and t_hours-others here and
        # njobs?" 51 active.
        # CHANGED (2026-11-12, section 10): 62 active. It was 51.
        paths = sorted(root.glob("output_*.json"))
        self.assertEqual(len(paths), 62)
        states = {
            path.stem.removeprefix("output_"):
                json.loads(path.read_text(encoding="utf-8"))["x-contract"]
                    ["runtime_integration"]
            for path in paths
        }
        self.assertEqual("console_review", states.pop("lstatus"))
        self.assertEqual({"not_connected"}, set(states.values()))

    def run_stage(self, values=(21, 0, None)):
        calls = []

        def executor(block):
            calls.append(block)
            return runtime.ExecutionResult(
                after={**self.before, "age": list(values)},
                result_revision="c" * 64,
            )

        checked = runtime.run_submission(
            self.envelope,
            expected_variable="age",
            before=self.before,
            available_columns=set(self.before),
            expected_survey_id=self.proposal["survey_id"],
            expected_row_unit="person",
            expected_input_revision=REVISION,
            expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
            proposal_schema=runtime.proposal_transport.load_output_schema("age"),
            approved_dependencies={},
            checker_context=self.context,
            executor=executor,
            column_types={"raw_value": "numeric"},
        )
        return checked, calls

    def test_valid_submission_reaches_renderer_executor_and_checker_in_order(self):
        checked, calls = self.run_stage()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], checked.prepared.rendered_block)
        self.assertIn("*<_age_>", calls[0])
        self.assertTrue(checked.prepared.validation["schema_valid"])
        self.assertEqual(len(checked.prepared.proposal_revision), 64)
        self.assertIn(checked.report["status"], {"pass", "review"})
        self.assertFalse(checked.report["approved"])

    def test_invalid_submission_never_renders_or_executes(self):
        bad = copy.deepcopy(self.envelope)
        bad["proposal"]["schema_version"] = "invented"
        executed = []
        with mock.patch.object(runtime.template_adapter, "render_proposal") as render:
            with self.assertRaises(runtime.proposal_transport.ProposalTransportError):
                runtime.run_submission(
                    bad,
                    expected_variable="age",
                    before=self.before,
                    available_columns=set(self.before),
                    expected_survey_id=self.proposal["survey_id"],
                    expected_row_unit="person",
                    expected_input_revision=REVISION,
                    expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                    proposal_schema=runtime.proposal_transport.load_output_schema("age"),
                    approved_dependencies={},
                    checker_context=self.context,
                    executor=lambda block: executed.append(block),
                    column_types={"raw_value": "numeric"},
                )
        render.assert_not_called()
        self.assertEqual(executed, [])

    def test_validation_boundary_does_not_render(self):
        with mock.patch.object(runtime.template_adapter, "render_proposal") as render:
            proposal, validation = runtime.validate_submission(
                self.envelope,
                expected_variable="age",
                available_columns=set(self.before),
                expected_survey_id=self.proposal["survey_id"],
                expected_row_unit="person",
                expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                proposal_schema=runtime.proposal_transport.load_output_schema("age"),
                approved_dependencies={},
            )
        self.assertEqual(self.proposal, proposal)
        self.assertTrue(validation["schema_valid"])
        render.assert_not_called()

    def test_runtime_rebinds_questionnaire_proposals_to_trusted_context(self):
        proposal = json.loads((
            Path(__file__).parent / "schema_fixtures" / "lstatus-routing.json"
        ).read_text(encoding="utf-8"))
        common = {
            "expected_variable": "lstatus",
            "available_columns": {"q1", "q2"},
            "expected_survey_id": proposal["survey_id"],
            "expected_row_unit": "person",
            "expected_input_revision": proposal["input_revision"],
            "expected_shared_payload_sha256": (
                proposal["shared_payload_sha256"]
            ),
            "proposal_schema": runtime.proposal_transport.load_output_schema(
                "lstatus"
            ),
            "approved_dependencies": {},
        }
        with self.assertRaisesRegex(runtime.ProposalRuntimeError,
                                    "document/page manifest"):
            runtime.prepare_submission(
                {"variable": "lstatus", "proposal": proposal}, **common
            )

        changed_unit = copy.deepcopy(proposal)
        changed_unit["scope"]["row_unit"] = "household"
        with self.assertRaisesRegex(
                runtime.proposal_transport.ProposalTransportError, "row unit"):
            runtime.prepare_submission(
                {"variable": "lstatus", "proposal": changed_unit},
                questionnaire_documents={"synthetic-form": 1},
                **common,
            )
        # CHANGED (2026-09-29, check cleanup): the owner ruled, "if they are
        # not important or add little value, then lets just remove". F10: a
        # citation changes no number. The page reader skips a bad citation
        # and the quote check shows it as missing evidence. The invented
        # citation case is removed.

    def test_human_approval_creates_revision_bound_dependency_identity(self):
        checked, _ = self.run_stage()
        with self.assertRaisesRegex(runtime.PromotionError, "Explicit human approval"):
            runtime.approve_result(
                checked, human_decision="skip",
                approval_scope=runtime.COMPLETE_APPROVAL_SCOPE,
            )
        if checked.report["status"] == "review":
            with self.assertRaisesRegex(runtime.PromotionError, "acknowledgement"):
                runtime.approve_result(
                    checked, human_decision="approve",
                    approval_scope=runtime.COMPLETE_APPROVAL_SCOPE,
                )
            record = runtime.approve_result(
                checked, human_decision="approve", review_acknowledged=True,
                approval_scope=runtime.COMPLETE_APPROVAL_SCOPE,
            )
        else:
            record = runtime.approve_result(
                checked, human_decision="approve",
                approval_scope=runtime.COMPLETE_APPROVAL_SCOPE,
            )
        self.assertEqual(record["variable"], "age")
        self.assertEqual(record["identity"], {
            "survey_id": self.proposal["survey_id"],
            "input_revision": REVISION,
            "shared_payload_sha256": SHARED_PAYLOAD_SHA256,
            "result_revision": "c" * 64,
            "approval_scope": "complete",
        })
        self.assertIn(record["checker_status"], {"pass", "review"})
        self.assertEqual(record["checker_report_revision"], checked.checker_report_revision)

    def test_failed_or_blocked_check_never_promotes(self):
        failed, _ = self.run_stage(values=(99, 0, None))
        self.assertEqual(failed.report["status"], "fail")
        with self.assertRaisesRegex(runtime.PromotionError, "cannot be approved"):
            runtime.approve_result(
                failed, human_decision="approve",
                approval_scope=runtime.COMPLETE_APPROVAL_SCOPE,
            )

    def test_unanswered_route_can_be_reviewed_but_wrong_value_cannot_promote(self):
        proposal = json.loads((
            Path(__file__).parent / "schema_fixtures" / "lstatus-routing.json"
        ).read_text(encoding="utf-8"))
        envelope = {"variable": "lstatus", "proposal": proposal}
        before = {
            "q1": [1, 1],
            "q2": [1, None],
            "age": [30, 30],
            "minlaborage": [15, 15],
        }
        context = {
            "actual_revision": copy.deepcopy(REVISION),
            "row_ids_before": [0, 1],
            "row_ids_after": [0, 1],
        }

        def run(values):
            return runtime.run_submission(
                envelope,
                expected_variable="lstatus",
                proposal_schema=runtime.proposal_transport.load_output_schema(
                    "lstatus"
                ),
                before=before,
                available_columns=set(before),
                expected_survey_id=proposal["survey_id"],
                expected_row_unit="person",
                expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                approved_dependencies={},
                questionnaire_documents={"synthetic-form": 1},
                checker_context=context,
                executor=lambda block: runtime.ExecutionResult(
                    after={**before, "lstatus": values},
                    result_revision="e" * 64,
                ),
                column_types={name: "numeric" for name in before},
            )

        checked = run([1, None])
        self.assertEqual(checked.report["status"], "review")
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 2, "if
        # little to no value, please just remove". R1: routing_incomplete is
        # gone. The eligible coverage line counts the unclassified row.
        finding = next(item for item in checked.report["findings"]
                       if item["check"] == "eligible_coverage")
        self.assertEqual(finding["status"], "review")
        self.assertEqual(finding["metrics"]["unclassified_rows"], 1)
        runtime.approve_result(
            checked, human_decision="approve", review_acknowledged=True,
            approval_scope=runtime.ROUTING_ONLY_APPROVAL_SCOPE,
        )

        failed = run([1, 3])
        self.assertEqual(failed.report["status"], "fail")
        with self.assertRaisesRegex(runtime.PromotionError, "cannot be approved"):
            runtime.approve_result(
                failed, human_decision="approve", review_acknowledged=True,
                approval_scope=runtime.ROUTING_ONLY_APPROVAL_SCOPE,
            )

    def test_executor_and_checker_context_are_trusted_contracts(self):
        with self.assertRaisesRegex(runtime.ProposalRuntimeError, "ExecutionResult"):
            runtime.run_submission(
                self.envelope,
                expected_variable="age",
                before=self.before,
                available_columns=set(self.before),
                expected_survey_id=self.proposal["survey_id"],
                expected_row_unit="person",
                expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                proposal_schema=runtime.proposal_transport.load_output_schema("age"),
                approved_dependencies={},
                checker_context=self.context,
                executor=lambda block: {"age": [21, 0, None]},
                column_types={"raw_value": "numeric"},
            )
        bad_context = {**self.context, "expected_revision": {}}
        calls = []
        with self.assertRaisesRegex(runtime.ProposalRuntimeError, "conflicts"):
            runtime.run_submission(
                self.envelope,
                expected_variable="age",
                before=self.before,
                available_columns=set(self.before),
                expected_survey_id=self.proposal["survey_id"],
                expected_row_unit="person",
                expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                proposal_schema=runtime.proposal_transport.load_output_schema("age"),
                approved_dependencies={},
                checker_context=bad_context,
                executor=lambda block: calls.append(block),
                column_types={"raw_value": "numeric"},
            )
        self.assertEqual(calls, [])

        stale_context = {**self.context, "actual_revision": {}}
        with self.assertRaisesRegex(runtime.ProposalRuntimeError, "current assembly"):
            runtime.run_submission(
                self.envelope,
                expected_variable="age",
                before=self.before,
                available_columns=set(self.before),
                expected_survey_id=self.proposal["survey_id"],
                expected_row_unit="person",
                expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                proposal_schema=runtime.proposal_transport.load_output_schema("age"),
                approved_dependencies={},
                checker_context=stale_context,
                executor=lambda block: calls.append(block),
                column_types={"raw_value": "numeric"},
            )
        self.assertEqual(calls, [])

    def test_before_columns_must_cover_the_exact_approved_inventory(self):
        calls = []
        with self.assertRaisesRegex(runtime.ProposalRuntimeError, "collection"):
            runtime.run_submission(
                self.envelope,
                expected_variable="age",
                before=self.before,
                available_columns="raw_value",
                expected_survey_id=self.proposal["survey_id"],
                expected_row_unit="person",
                expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                proposal_schema=runtime.proposal_transport.load_output_schema("age"),
                approved_dependencies={},
                checker_context=self.context,
                executor=lambda block: calls.append(block),
                column_types={"raw_value": "numeric"},
            )
        with self.assertRaisesRegex(runtime.ProposalRuntimeError, "exactly match"):
            runtime.run_submission(
                self.envelope,
                expected_variable="age",
                before={"raw_value": [21], "untracked": [1]},
                available_columns={"raw_value"},
                expected_survey_id=self.proposal["survey_id"],
                expected_row_unit="person",
                expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                proposal_schema=runtime.proposal_transport.load_output_schema("age"),
                approved_dependencies={},
                checker_context=self.context,
                executor=lambda block: calls.append(block),
                column_types={"raw_value": "numeric"},
            )
        self.assertEqual(calls, [])

    def test_executor_cannot_rewrite_the_pre_execution_snapshot(self):
        def executor(block):
            self.before["raw_value"][0] = 22
            return runtime.ExecutionResult(
                after={"raw_value": [22, 0, None], "age": [22, 0, None]},
                result_revision="c" * 64,
            )

        checked = runtime.run_submission(
            self.envelope,
            expected_variable="age",
            before=self.before,
            available_columns=set(self.before),
            expected_survey_id=self.proposal["survey_id"],
            expected_row_unit="person",
            expected_input_revision=REVISION,
            expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
            proposal_schema=runtime.proposal_transport.load_output_schema("age"),
            approved_dependencies={},
            checker_context=self.context,
            executor=executor,
            column_types={"raw_value": "numeric"},
        )
        findings = {item["check"]: item for item in checked.report["findings"]}
        self.assertEqual(findings["mapping"]["status"], "fail")
        self.assertEqual(findings["input_preservation"]["status"], "fail")
        with self.assertRaises(runtime.PromotionError):
            runtime.approve_result(
                checked, human_decision="approve", review_acknowledged=True,
                approval_scope=runtime.COMPLETE_APPROVAL_SCOPE,
            )

    def test_trusted_in_process_run_shares_read_only_input_columns(self):
        source = self.before["raw_value"]
        observed = {}
        original = runtime.checker_layer.check_result

        def inspect(variable, before, after, **kwargs):
            observed["column"] = before["raw_value"]
            return original(variable, before, after, **kwargs)

        with mock.patch.object(
            runtime.checker_layer, "check_result", side_effect=inspect
        ):
            runtime.run_submission(
                self.envelope,
                expected_variable="age",
                before=self.before,
                available_columns=set(self.before),
                expected_survey_id=self.proposal["survey_id"],
                expected_row_unit="person",
                expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                proposal_schema=runtime.proposal_transport.load_output_schema("age"),
                approved_dependencies={},
                checker_context=self.context,
                executor=lambda _block: runtime.ExecutionResult(
                    after={**self.before, "age": [21, 0, None]},
                    result_revision="c" * 64,
                ),
                column_types={"raw_value": "numeric"},
                defensive_copy_before=False,
            )

        self.assertIs(source, observed["column"])

    def test_defensive_copy_option_must_be_boolean(self):
        with self.assertRaisesRegex(
            runtime.ProposalRuntimeError, "defensive_copy_before"
        ):
            runtime.run_submission(
                self.envelope,
                expected_variable="age",
                before=self.before,
                available_columns=set(self.before),
                expected_survey_id=self.proposal["survey_id"],
                expected_row_unit="person",
                expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                proposal_schema=runtime.proposal_transport.load_output_schema("age"),
                approved_dependencies={},
                checker_context=self.context,
                executor=lambda _block: None,
                column_types={"raw_value": "numeric"},
                defensive_copy_before=1,
            )

    def test_schema_valid_but_unsupported_construction_never_executes(self):
        proposal = age_dates()
        envelope = {"variable": "age", "proposal": proposal}
        before = {"birth_date": ["2000-01-01"], "interview_date": ["2024-01-01"]}
        calls = []
        with self.assertRaisesRegex(
            runtime.ProposalRuntimeError, "cannot be rendered"
        ):
            runtime.run_submission(
                envelope,
                expected_variable="age",
                before=before,
                available_columns=set(before),
                expected_survey_id=proposal["survey_id"],
                expected_row_unit="person",
                expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                proposal_schema=runtime.proposal_transport.load_output_schema("age"),
                approved_dependencies={},
                checker_context={
                    "actual_revision": copy.deepcopy(REVISION),
                    "row_ids_before": [0],
                    "row_ids_after": [0],
                },
                executor=lambda block: calls.append(block),
                column_types={"birth_date": "string", "interview_date": "string"},
            )
        self.assertEqual(calls, [])

    def test_approved_result_can_feed_one_revision_bound_derived_source(self):
        age_checked, _ = self.run_stage()
        age_approval = runtime.approve_result(
            age_checked,
            human_decision="approve",
            review_acknowledged=age_checked.report["status"] == "review",
            approval_scope=runtime.COMPLETE_APPROVAL_SCOPE,
        )

        routing_only = copy.deepcopy(age_approval["identity"])
        routing_only["approval_scope"] = runtime.ROUTING_ONLY_APPROVAL_SCOPE
        with self.assertRaisesRegex(
            runtime.ProposalRuntimeError, "not a complete result"
        ):
            runtime._dependency_revisions(
                {"age": routing_only},
                expected_survey_id=self.proposal["survey_id"],
                expected_input_revision=REVISION,
            )

        proposal = base("male")
        proposal["sources"] = [source("age", "derived_source")]
        proposal["construction"] = {
            "strategy": "recode_or_standardize",
            "source_id": "age",
            "mapping": [
                {"source_codes": [21], "target": 1, "evidence_refs": ["e1"]},
                {"source_codes": [0], "target": 0, "evidence_refs": ["e1"]},
            ],
            "unmapped": "missing_and_flag",
            "evidence_refs": ["e1"],
            "explanation": "Synthetic dependency exercise.",
        }
        proposal["dependencies"] = ["age"]
        proposal["dependency_revisions"] = {"age": "c" * 64}
        before = {"id": [1, 2]}
        approved = {"age": age_approval["identity"]}

        def execute(block, dependency_revision="c" * 64):
            self.assertIn("age == 21", block)
            return runtime.ExecutionResult(
                after={"id": [1, 2], "age": [21, 0], "male": [1, 0]},
                result_revision="d" * 64,
                dependency_revisions={"age": dependency_revision},
            )

        checked = runtime.run_submission(
            {"variable": "male", "proposal": proposal},
            expected_variable="male",
            before=before,
            available_columns=set(before),
            expected_survey_id=proposal["survey_id"],
            expected_row_unit="person",
            expected_input_revision=REVISION,
            expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
            proposal_schema=runtime.proposal_transport.load_output_schema("male"),
            approved_dependencies=approved,
            checker_context={
                "actual_revision": copy.deepcopy(REVISION),
                "row_ids_before": [0, 1],
                "row_ids_after": [0, 1],
            },
            executor=execute,
            column_types={"age": "numeric"},
        )
        by_name = {finding["check"]: finding for finding in checked.report["findings"]}
        self.assertEqual(by_name["dependencies"]["status"], "pass")
        self.assertEqual(by_name["dependency_revision"]["status"], "pass")

        changed_payload = copy.deepcopy(proposal)
        changed_payload["shared_payload_sha256"] = "e" * 64
        cross_section = runtime.run_submission(
            {"variable": "male", "proposal": changed_payload},
            expected_variable="male",
            before=before,
            available_columns=set(before),
            expected_survey_id=proposal["survey_id"],
            expected_row_unit="person",
            expected_input_revision=REVISION,
            expected_shared_payload_sha256="e" * 64,
            proposal_schema=runtime.proposal_transport.load_output_schema("male"),
            approved_dependencies=approved,
            checker_context={
                "actual_revision": copy.deepcopy(REVISION),
                "row_ids_before": [0, 1],
                "row_ids_after": [0, 1],
            },
            executor=execute,
            column_types={"age": "numeric"},
        )
        self.assertIn(cross_section.report["status"], {"pass", "review"})

        obsolete_identity = copy.deepcopy(approved)
        obsolete_identity["age"]["evidence_revision"] = "e" * 64
        with self.assertRaisesRegex(
                runtime.ProposalRuntimeError, "identities must contain only"):
            runtime.run_submission(
                {"variable": "male", "proposal": proposal},
                expected_variable="male", before=before,
                available_columns=set(before),
                expected_survey_id=proposal["survey_id"],
                expected_row_unit="person", expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                proposal_schema=runtime.proposal_transport.load_output_schema("male"),
                approved_dependencies=obsolete_identity,
                checker_context={
                    "actual_revision": copy.deepcopy(REVISION),
                    "row_ids_before": [0, 1], "row_ids_after": [0, 1],
                },
                executor=execute, column_types={"age": "numeric"},
            )

        stale = runtime.run_submission(
            {"variable": "male", "proposal": proposal},
            expected_variable="male",
            before=before,
            available_columns=set(before),
            expected_survey_id=proposal["survey_id"],
            expected_row_unit="person",
            expected_input_revision=REVISION,
            expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
            proposal_schema=runtime.proposal_transport.load_output_schema("male"),
            approved_dependencies=approved,
            checker_context={
                "actual_revision": copy.deepcopy(REVISION),
                "row_ids_before": [0, 1],
                "row_ids_after": [0, 1],
            },
            executor=lambda block: execute(block, "e" * 64),
            column_types={"age": "numeric"},
        )
        self.assertEqual(stale.report["status"], "fail")
        with self.assertRaises(runtime.PromotionError):
            runtime.approve_result(
                stale, human_decision="approve", review_acknowledged=True,
                approval_scope=runtime.COMPLETE_APPROVAL_SCOPE,
            )

        with self.assertRaisesRegex(runtime.ProposalRuntimeError, "exactly match"):
            runtime.run_submission(
                {"variable": "male", "proposal": proposal},
                expected_variable="male",
                before=before,
                available_columns=set(before),
                expected_survey_id=proposal["survey_id"],
                expected_row_unit="person",
                expected_input_revision=REVISION,
                expected_shared_payload_sha256=SHARED_PAYLOAD_SHA256,
                proposal_schema=runtime.proposal_transport.load_output_schema("male"),
                approved_dependencies=approved,
                checker_context={
                    "actual_revision": copy.deepcopy(REVISION),
                    "row_ids_before": [0, 1],
                    "row_ids_after": [0, 1],
                },
                executor=lambda block: runtime.ExecutionResult(
                    after={"id": [1, 2], "age": [21, 0], "male": [1, 0]},
                    result_revision="d" * 64,
                ),
                column_types={"age": "numeric"},
            )

    def test_mutating_nested_proposal_or_report_cannot_promote(self):
        checked, _ = self.run_stage(values=(99, 0, None))
        checked.report["status"] = "pass"
        with self.assertRaisesRegex(runtime.PromotionError, "report changed"):
            runtime.approve_result(
                checked, human_decision="approve",
                approval_scope=runtime.COMPLETE_APPROVAL_SCOPE,
            )

        checked, _ = self.run_stage()
        checked.prepared.proposal["survey_id"] = "FORGED"
        with self.assertRaisesRegex(runtime.PromotionError, "Proposal changed"):
            runtime.approve_result(
                checked, human_decision="approve", review_acknowledged=True,
                approval_scope=runtime.COMPLETE_APPROVAL_SCOPE,
            )

    def test_approval_record_is_a_deep_copy(self):
        checked, _ = self.run_stage()
        first = runtime.approve_result(
            checked,
            human_decision="approve",
            review_acknowledged=checked.report["status"] == "review",
            approval_scope=runtime.COMPLETE_APPROVAL_SCOPE,
        )
        first["identity"]["input_revision"]["assembled_dataset"]["sha256"] = "f" * 64
        second = runtime.approve_result(
            checked,
            human_decision="approve",
            review_acknowledged=checked.report["status"] == "review",
            approval_scope=runtime.COMPLETE_APPROVAL_SCOPE,
        )
        self.assertEqual(
            second["identity"]["input_revision"]["assembled_dataset"]["sha256"],
            "b" * 64,
        )


if __name__ == "__main__":
    unittest.main()
