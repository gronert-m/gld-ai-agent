"""Runtime binding tests for same-batch Tier 1 proposal dependencies."""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import export_do
import proposal_runtime
import proposal_transport
import run_common
import template_adapter
from test_approved_columns import job_copy


class TierOneRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.proposal = job_copy("empstat", "q_work", scope_lstatus=True)
        self.proposal["dependency_revisions"] = {
            "lstatus": proposal_transport.DRAFT_DEPENDENCY_REVISION}
        self.result_revision = "d" * 64
        self.approvals = {"lstatus": {
            "survey_id": self.proposal["survey_id"],
            "input_revision": copy.deepcopy(self.proposal["input_revision"]),
            "shared_payload_sha256": self.proposal["shared_payload_sha256"],
            "result_revision": self.result_revision,
            "approval_scope": proposal_runtime.COMPLETE_APPROVAL_SCOPE,
        }}

    def prepare(self):
        return proposal_runtime.prepare_submission(
            {"variable": "empstat", "proposal": self.proposal},
            expected_variable="empstat",
            available_columns={"q_work"},
            expected_survey_id=self.proposal["survey_id"],
            expected_row_unit="person",
            expected_input_revision=self.proposal["input_revision"],
            expected_shared_payload_sha256=(
                self.proposal["shared_payload_sha256"]),
            proposal_schema=proposal_transport.load_output_schema("empstat"),
            approved_dependencies=self.approvals,
            allowed_batch_variables=("lstatus", "empstat"),
            deferred_dependencies=("lstatus", "empstat"),
            column_types={"q_work": "numeric"},
        )

    def test_saved_draft_is_unchanged_while_execution_gets_the_real_pin(self):
        prepared = self.prepare()
        self.assertEqual(
            {"lstatus": proposal_transport.DRAFT_DEPENDENCY_REVISION},
            prepared.proposal["dependency_revisions"],
        )
        self.assertEqual(
            {"lstatus": self.result_revision},
            prepared.execution_proposal["dependency_revisions"],
        )
        self.assertEqual(
            proposal_runtime._canonical_revision(self.proposal),
            prepared.proposal_revision,
        )

    def test_draft_cannot_execute_until_the_parent_has_a_complete_approval(self):
        with self.assertRaisesRegex(
                proposal_runtime.ProposalRuntimeError,
                "no complete approved result"):
            proposal_runtime.bind_deferred_dependencies(
                self.proposal,
                approved_dependencies={},
                expected_survey_id=self.proposal["survey_id"],
                expected_input_revision=self.proposal["input_revision"],
            )

    def test_batch_order_stays_canonical_until_an_edge_moves_its_parent(self):
        allowed = ("weight", "age", "male")
        self.assertEqual(
            allowed,
            proposal_transport.validate_batch_dependency_graph(
                {}, allowed_batch_variables=allowed),
        )
        child = copy.deepcopy(self.proposal)
        child["variable"] = "weight"
        child["scope"]["applies_if"] = {
            "input": {"gld_variable": "age"}, "operator": "ge", "value": 14}
        child["dependencies"] = ["age"]
        child["dependency_revisions"] = {
            "age": proposal_transport.DRAFT_DEPENDENCY_REVISION}
        self.assertEqual(
            ("age", "weight", "male"),
            proposal_transport.validate_batch_dependency_graph(
                {"weight": child}, allowed_batch_variables=allowed),
        )

    def test_batch_context_comes_only_from_the_trusted_shared_payload(self):
        shared = {
            "section": "TIER1",
            "assigned_variables": ["age", "lstatus", "empstat"],
            "approved_dependencies": {"age": self.approvals["lstatus"]},
        }
        self.assertEqual({
            "allowed_batch_variables": ("age", "lstatus", "empstat"),
            "deferred_dependencies": ("lstatus", "empstat"),
        }, run_common._batch_dependency_context(shared))

    def test_export_defers_reverse_template_dependency_and_its_child(self):
        template = template_adapter.Template.from_path()
        records = {
            "weight": export_do.ExportRecord(
                "weight", Path("/tmp/weight"), None, "SUR",
                {"dependencies": ["age"]}, {}, "", "w",
                ("age",),
            ),
            "age": export_do.ExportRecord(
                "age", Path("/tmp/age"), None, "DEM", {}, {}, "", "a",
            ),
            "lstatus": export_do.ExportRecord(
                "lstatus", Path("/tmp/lstatus"), None, "LAB",
                {"dependencies": ["weight"]}, {}, "", "l",
                ("weight",),
            ),
        }
        pending = {}

        export_do._defer_reverse_template_dependencies(
            records, pending, template)

        self.assertEqual({"age"}, set(records))
        self.assertIn("appears after weight", pending["weight"])
        self.assertIn("cannot be exported", pending["lstatus"])


if __name__ == "__main__":
    unittest.main()
