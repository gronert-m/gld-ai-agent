"""Intake gates, the stage dependency graph, and the Step 3 unit checks.

Two things changed here under TASKS.md T11. Every fixture response now carries the T8
``provenance`` block, without which the envelope schema rejects it. And the test that
called itself a "successful dependency chain" is renamed to say what it is: all four
stages are stubbed, so it exercises the graph and nothing else. The claim it used to
imply -- that Steps 3 to 6 really run -- is made and checked in test_pipeline_e2e.py.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import support
from support import REPO, arguments, block_network, load_json, write_json

import run_pipeline  # noqa: E402
from gld_pipeline import stages as pipeline_stages  # noqa: E402
from gld_pipeline.common import PipelineError  # noqa: E402
from validate_pipeline_output import validate_packet  # noqa: E402


class PipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        block_network(self)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)

    def _survey(self, **kwargs: object) -> tuple[Path, object]:
        root = support.reviewed_survey(self.base, **kwargs)
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        return root, arguments(root, support.stata_command(self.base, spec), self.base)

    def _answer_step3(self, root: Path, **kwargs: object) -> None:
        task = support.pending_task(root)
        support.answer(task, support.step3_response(task, **kwargs))

    def test_human_markdown_is_auto_validated_and_task_written(self) -> None:
        root, args = self._survey(questionnaire=True)

        summary, exit_code = run_pipeline.run(args)

        self.assertIsNone(summary)
        self.assertEqual(exit_code, 3)
        self.assertEqual(len(list((root / "Work" / "1 - Metadata Comparison").glob("*_Metadata_Review_Approval.json"))), 1)
        self.assertEqual(len(list((root / "Work" / "2 - Identification").glob("*_Identification_Review_Approval.json"))), 1)
        tasks = [
            path for path in (root / "Work" / "Pipeline" / "Agent Tasks").glob("step3_*.json")
            if not path.name.endswith("_response.json")
        ]
        self.assertEqual(len(tasks), 1)
        task = load_json(tasks[0])
        self.assertNotIn("provider", json.dumps(task).lower())
        self.assertTrue(task["response_path"].endswith("_response.json"))
        input_names = {Path(item["path"]).name for item in task["inputs"]}
        self.assertIn(f"{support.PREFIX}_Questionnaire_Dictionary.json", input_names)
        self.assertIn(f"{support.PREFIX}_questionnaire_alignment.csv", input_names)
        instruction_names = {Path(item["path"]).name for item in task["instructions"]}
        self.assertIn("runner_contract.md", instruction_names)
        self.assertIn("mapping.schema.json", instruction_names)

    def test_invalid_step3_response_finalizes_blocked_pipeline(self) -> None:
        root, args = self._survey()
        _, first_exit = run_pipeline.run(args)
        self.assertEqual(first_exit, 3)
        variables = support.real_mapping_variables()
        variables.append({
            "target": "not_a_gld_variable", "block": "8. Labour", "sources": ["q1"],
            "universe": "all", "confidence": "high",
        })
        self._answer_step3(root, variables=variables)

        summary, second_exit = run_pipeline.run(args)

        self.assertEqual(second_exit, 2)
        assert summary is not None
        self.assertEqual(summary["stages"]["step3"]["status"], "failed")
        self.assertEqual(summary["stages"]["step4"]["status"], "blocked_by_prior_failure")
        self.assertEqual(summary["stages"]["step6"]["status"], "blocked_by_prior_failure")
        validate_packet(Path(summary["outputs"]["summary_json"]))
        report = Path(summary["outputs"]["report_md"]).read_text(encoding="utf-8")
        self.assertIn("## Review Approval", report)

    def test_approval_hashes_machine_sidecar(self) -> None:
        root, args = self._survey()
        run_pipeline.run(args)
        approval = load_json(next((root / "Work" / "2 - Identification").glob("*_Identification_Review_Approval.json")))
        self.assertIn("source_sidecar_sha256", approval)
        decisions = root / "Work" / "2 - Identification" / f"{support.PREFIX}_Identification_Decisions.json"
        value = load_json(decisions)
        value["education"]["highest_safe_target"] = "educat5"
        write_json(decisions, value)

        with self.assertRaisesRegex(PipelineError, "machine sidecar changed"):
            run_pipeline.run(args)

        unchanged = load_json(next((root / "Work" / "2 - Identification").glob("*_Identification_Review_Approval.json")))
        self.assertEqual(approval, unchanged)

    def test_human_markdown_edit_creates_fresh_approval(self) -> None:
        root, args = self._survey()
        run_pipeline.run(args)
        approval_path = next((root / "Work" / "2 - Identification").glob("*_Identification_Review_Approval.json"))
        before = load_json(approval_path)
        report = root / "Work" / "2 - Identification" / f"{support.PREFIX}_Identification_Report.md"
        report.write_text(report.read_text(encoding="utf-8") + "\nHuman clarification recorded.\n", encoding="utf-8")

        _, exit_code = run_pipeline.run(args)

        self.assertEqual(exit_code, 3)
        after = load_json(approval_path)
        self.assertNotEqual(before["source_report_sha256"], after["source_report_sha256"])

    def test_revise_review_returns_action_required_exit(self) -> None:
        root, args = self._survey()
        report = root / "Work" / "1 - Metadata Comparison" / f"{support.PREFIX}_Metadata_Comparison.md"
        report.write_text(
            report.read_text(encoding="utf-8").replace("Status: approve", "Status: revise"), encoding="utf-8",
        )

        summary, exit_code = run_pipeline.run(args)

        self.assertIsNone(summary)
        self.assertEqual(exit_code, 3)

    def test_step_runner_error_is_reported_before_summary_discovery(self) -> None:
        root = self.base / support.ROOT_NAME
        root.mkdir()
        failed = subprocess.CompletedProcess([], 1, "", "runner exploded")
        with patch.object(pipeline_stages.subprocess, "run", return_value=failed):
            for call in (
                lambda: pipeline_stages.run_step5(root, {}, REPO),
                lambda: pipeline_stages.run_step6(root, REPO, None),
            ):
                with self.assertRaises(PipelineError) as raised:
                    call()
                self.assertIn("runner exploded", str(raised.exception))
                self.assertEqual(raised.exception.outcome_class, "execution")
                self.assertEqual(raised.exception.reason_code, "subprocess_failed")

    def test_step3_requires_declared_raw_target_collision(self) -> None:
        source_schema = self.base / "source.json"
        write_json(source_schema, {"units": [{"variables": [{"name": "occup"}]}]})
        payload = {"blocks": [{"target": "occup", "code": "gen occup=."}]}

        with self.assertRaises(PipelineError) as raised:
            pipeline_stages._validate_source_collisions(payload, source_schema)

        self.assertIn("lack source_name_collision", str(raised.exception))
        self.assertEqual(raised.exception.outcome_class, "semantic")
        payload["blocks"][0]["source_name_collision"] = {"action": "rename", "new_source_name": "occup_source"}
        pipeline_stages._validate_source_collisions(payload, source_schema)

    def test_step3_rejects_response_for_another_survey(self) -> None:
        root = self.base / support.ROOT_NAME
        root.mkdir()
        survey = {
            "countrycode": "TST", "year": 2025, "survey": "DEMO",
            "vermast": 1, "veralt": 1, "prefix": support.PREFIX,
        }
        response = {
            "mapping": {"survey": {"countrycode": "OTH", "year": 2025, "survey": "DEMO"}},
            "block_payload": {"survey": {}, "setup": {}},
        }

        with self.assertRaises(PipelineError) as raised:
            pipeline_stages.write_step3_response(
                response, root, survey, REPO, None, Path("unused.json"), None,
            )

        self.assertIn("mapping survey identity", str(raised.exception))
        self.assertEqual(raised.exception.reason_code, "identity_mismatch")


class DependencyGraphTests(unittest.TestCase):
    """The stage graph only. Every stage that does real work is stubbed here.

    These two tests answer one question -- given each stage's reported verdict, which
    stages run next -- and they answer nothing at all about whether a harmonization is
    correct. The suite this replaces had no other end-to-end coverage, so this shape of
    test was doing duty it cannot do; test_pipeline_e2e.py now does that job.
    """

    def setUp(self) -> None:
        block_network(self)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.root = support.reviewed_survey(self.base)
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        self.args = arguments(self.root, support.stata_command(self.base, spec), self.base)
        run_pipeline.run(self.args)
        task = support.pending_task(self.root)
        support.answer(task, support.step3_response(task))

    def test_step6_runs_when_every_stubbed_stage_reports_success(self) -> None:
        evidence = self.root / "Work" / "4 - Prior Harmonization Comparison" / f"{support.PREFIX}_Prior_Harmonization_Comparison.json"
        evidence.parent.mkdir(parents=True)
        write_json(evidence, {"status": "no_prior"})
        evidence.with_suffix(".md").write_text("No prior.", encoding="utf-8")
        step3 = {"status": "completed", "execution_failed": False, "advance": True, "outputs": {}, "findings": []}
        step4 = {"status": "not_applicable", "execution_failed": False, "advance": True, "outputs": {}, "findings": []}
        step5 = {"status": "completed_with_findings", "execution_failed": False, "advance_to_step_6": True, "outputs": {}}
        step6 = {"status": "completed_with_findings", "execution_failed": False, "advance_to_next_step": True, "outputs": {}}

        with patch.object(run_pipeline, "write_step3_response", return_value=step3), \
                patch.object(run_pipeline, "run_step4_evidence", return_value=({"status": "no_prior"}, evidence)), \
                patch.object(run_pipeline, "no_prior_step4", return_value=step4), \
                patch.object(run_pipeline, "run_step5", return_value=step5), \
                patch.object(run_pipeline, "run_step6", return_value=step6) as run6:
            summary, exit_code = run_pipeline.run(self.args)

        self.assertEqual(exit_code, 0)
        assert summary is not None
        self.assertEqual(summary["stages"]["step6"]["status"], "completed_with_findings")
        run6.assert_called_once()

    def test_step4_failure_allows_step5_but_blocks_step6(self) -> None:
        step3 = {"status": "completed", "execution_failed": False, "advance": True, "outputs": {}, "findings": []}
        step5 = {"status": "completed", "execution_failed": False, "advance_to_step_6": True, "outputs": {}}

        with patch.object(run_pipeline, "write_step3_response", return_value=step3), \
                patch.object(run_pipeline, "run_step4_evidence", side_effect=RuntimeError("step4 boom")), \
                patch.object(run_pipeline, "run_step5", return_value=step5) as run5, \
                patch.object(run_pipeline, "run_step6") as run6:
            summary, exit_code = run_pipeline.run(self.args)

        self.assertEqual(exit_code, 2)
        assert summary is not None
        run5.assert_called_once()
        run6.assert_not_called()
        self.assertEqual(summary["stages"]["step4"]["status"], "failed")
        self.assertEqual(summary["stages"]["step6"]["status"], "blocked_by_prior_failure")

    def test_a_step5_summary_that_fails_its_schema_does_not_look_like_a_decision(self) -> None:
        """TASKS.md T4. A truncated summary made ``advance_to_step_6 is True`` evaluate
        False, and Step 6 -- the only cross-year level-break detector in the system -- was
        skipped with the sentence "Step 5 did not approve advancement to Step 6". That is
        a validation failure reported as a validation decision."""
        step3 = {"status": "completed", "execution_failed": False, "advance": True, "outputs": {}, "findings": []}
        step4 = {"status": "not_applicable", "execution_failed": False, "advance": True, "outputs": {}, "findings": []}
        truncated = {"status": "completed", "execution_failed": False, "outputs": {}}
        evidence = self.root / "Work" / "4 - Prior Harmonization Comparison" / f"{support.PREFIX}_Prior_Harmonization_Comparison.json"
        evidence.parent.mkdir(parents=True)
        write_json(evidence, {"status": "no_prior"})
        evidence.with_suffix(".md").write_text("No prior.", encoding="utf-8")

        with patch.object(run_pipeline, "write_step3_response", return_value=step3), \
                patch.object(run_pipeline, "run_step4_evidence", return_value=({"status": "no_prior"}, evidence)), \
                patch.object(run_pipeline, "no_prior_step4", return_value=step4), \
                patch.object(run_pipeline, "run_step5", return_value=truncated), \
                patch.object(run_pipeline, "run_step6") as run6:
            summary, exit_code = run_pipeline.run(self.args)

        run6.assert_not_called()
        self.assertEqual(exit_code, 2)
        assert summary is not None
        step5 = summary["stages"]["step5"]
        self.assertEqual(step5["status"], "failed")
        self.assertEqual(step5["outcome"]["reason_code"], "summary_schema_rejected")
        self.assertFalse(step5["execution_failed"])
        blocked = summary["stages"]["step6"]["message"]
        self.assertNotIn("did not approve advancement", blocked)
        self.assertIn("not a decision", blocked)


if __name__ == "__main__":
    unittest.main()
