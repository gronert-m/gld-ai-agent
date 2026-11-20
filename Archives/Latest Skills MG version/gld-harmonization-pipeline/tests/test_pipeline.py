from __future__ import annotations

import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SKILL = Path(__file__).resolve().parents[1]
REPO = SKILL.parent
sys.path.insert(0, str(SKILL / "scripts"))

import run_pipeline
from gld_pipeline.common import load_json
from gld_pipeline.common import PipelineError
from gld_pipeline import stages as pipeline_stages
from validate_pipeline_output import validate_packet


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def make_reviewed_root(base: Path) -> tuple[Path, Path]:
    root = base / "TST_2025_DEMO" / "TST_2025_DEMO_V01_M_V01_A_GLD"
    work1 = root / "Work" / "1 - Metadata Comparison"
    work2 = root / "Work" / "2 - Identification"
    work1.mkdir(parents=True)
    work2.mkdir(parents=True)
    (work1 / "TST_2025_DEMO_Metadata_Comparison.md").write_text(
        "# Metadata Comparison\n\n## 6. Review Approval\n\n"
        "- Status: approve\n- Reviewer: Test Reviewer\n- Explanation: Reviewed.\n",
        encoding="utf-8",
    )
    write_json(work1 / "TST_2025_DEMO_Metadata_Comparison.json", {
        "meta": {"country": "TST", "year": "2025", "survey": "DEMO"},
        "units": [],
    })
    write_json(work1 / "TST_2025_DEMO_source_data_schema.json", {
        "schema_version": "source-data-schema-draft-1",
        "survey": {"countrycode": "TST", "year": "2025", "survey": "DEMO"},
        "units": [],
    })
    (work2 / "TST_2025_DEMO_Identification_Report.md").write_text(
        "# Identification Report\n\n## Review Approval\n\n"
        "- Status: approve\n- Reviewer: Test Reviewer\n- Explanation: Reviewed.\n",
        encoding="utf-8",
    )
    write_json(work2 / "TST_2025_DEMO_Identification_Decisions.json", {
        "schema_version": "gld-identification-draft-1",
        "survey": {"countrycode": "TST", "year": 2025, "survey": "DEMO"},
        "ids": {},
        "weights": {},
        "geo_significance": {},
        "education": {"highest_safe_target": "educat7"},
        "migration": {},
        "ind_occ_class": {},
        "lstatus": {},
        "survey_structure": {},
        "user_review_items": [],
    })
    command = base / "stata_command.json"
    write_json(command, {"argv": [sys.executable, "-c", "raise SystemExit(0)"]})
    return root, command


def args_for(root: Path, command: Path, base: Path) -> argparse.Namespace:
    (base / "corpus").mkdir(parents=True, exist_ok=True)
    return argparse.Namespace(
        survey_root=str(root), stata_command_json=str(command), template_file=None,
        production_program=None, corpus_root=str(base / "corpus"),
        archive_root=str(base / "archive"), series_root=None,
    )


class PipelineTests(unittest.TestCase):
    def _write_valid_response(self, root: Path) -> None:
        task_path = next(path for path in (root / "Work" / "Pipeline" / "Agent Tasks").glob("step3_*.json") if not path.name.endswith("_response.json"))
        task = load_json(task_path)
        write_json(Path(task["response_path"]), {
            "schema_version": "gld-step3-agent-response-1.0", "task_id": task["task_id"],
            "mapping": {
                "schema_version": "gld-harmonization-mapping-draft-1",
                "survey": {"countrycode": "TST", "year": 2025, "survey": "DEMO"},
                "variables": [], "user_review_items": [],
            },
            "block_payload": {
                "schema_version": "gld-harmonization-blocks-draft-1",
                "survey": {"countrycode": "TST", "year": 2025, "survey": "DEMO"},
                "setup": {"server": "", "country": "TST", "year": "2025", "survey": "DEMO", "vermast": "V01", "veralt": "V01"},
                "education_target": "educat7", "blocks": [],
            },
        })

    def test_human_markdown_is_auto_validated_and_task_written(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, command = make_reviewed_root(base)
            work1 = root / "Work" / "1 - Metadata Comparison"
            write_json(work1 / "TST_2025_DEMO_Questionnaire_Dictionary.json", {"variables": []})
            (work1 / "TST_2025_DEMO_questionnaire_alignment.csv").write_text(
                "variable,status\nq1,matched\n", encoding="utf-8"
            )
            summary, exit_code = run_pipeline.run(args_for(root, command, base))
            self.assertIsNone(summary)
            self.assertEqual(exit_code, 3)
            self.assertEqual(len(list((root / "Work" / "1 - Metadata Comparison").glob("*_Metadata_Review_Approval.json"))), 1)
            self.assertEqual(len(list((root / "Work" / "2 - Identification").glob("*_Identification_Review_Approval.json"))), 1)
            tasks = list((root / "Work" / "Pipeline" / "Agent Tasks").glob("step3_*.json"))
            self.assertEqual(len([path for path in tasks if not path.name.endswith("_response.json")]), 1)
            task = load_json(next(path for path in tasks if not path.name.endswith("_response.json")))
            self.assertNotIn("provider", json.dumps(task).lower())
            self.assertTrue(task["response_path"].endswith("_response.json"))
            input_names = {Path(item["path"]).name for item in task["inputs"]}
            self.assertIn("TST_2025_DEMO_Questionnaire_Dictionary.json", input_names)
            self.assertIn("TST_2025_DEMO_questionnaire_alignment.csv", input_names)
            instruction_names = {Path(item["path"]).name for item in task["instructions"]}
            self.assertIn("runner_contract.md", instruction_names)
            self.assertIn("mapping.schema.json", instruction_names)

    def test_invalid_step3_response_finalizes_blocked_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, command = make_reviewed_root(base)
            _, first_exit = run_pipeline.run(args_for(root, command, base))
            self.assertEqual(first_exit, 3)
            task_path = next(path for path in (root / "Work" / "Pipeline" / "Agent Tasks").glob("step3_*.json") if not path.name.endswith("_response.json"))
            task = load_json(task_path)
            write_json(Path(task["response_path"]), {
                "schema_version": "gld-step3-agent-response-1.0",
                "task_id": task["task_id"],
                "mapping": {
                    "schema_version": "gld-harmonization-mapping-draft-1",
                    "survey": {"countrycode": "TST", "year": 2025, "survey": "DEMO"},
                    "variables": [{"target": "not_a_gld_variable", "block": "test", "sources": ["q1"], "universe": "all", "confidence": "high"}],
                    "user_review_items": [],
                },
                "block_payload": {
                    "schema_version": "gld-harmonization-blocks-draft-1",
                    "survey": {"countrycode": "TST", "year": 2025, "survey": "DEMO"},
                    "setup": {"server": "", "country": "TST", "year": "2025", "survey": "DEMO", "vermast": "V01", "veralt": "V01"},
                    "education_target": "educat7", "blocks": [],
                },
            })
            summary, second_exit = run_pipeline.run(args_for(root, command, base))
            self.assertEqual(second_exit, 2)
            assert summary is not None
            self.assertEqual(summary["stages"]["step3"]["status"], "failed")
            self.assertEqual(summary["stages"]["step4"]["status"], "blocked_by_prior_failure")
            self.assertEqual(summary["stages"]["step6"]["status"], "blocked_by_prior_failure")
            validate_packet(Path(summary["outputs"]["summary_json"]))
            report = Path(summary["outputs"]["report_md"]).read_text(encoding="utf-8")
            self.assertIn("## Review Approval", report)

    def test_approval_hashes_machine_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, command = make_reviewed_root(base)
            run_pipeline.run(args_for(root, command, base))
            approval = load_json(next((root / "Work" / "2 - Identification").glob("*_Identification_Review_Approval.json")))
            self.assertIn("source_sidecar_sha256", approval)
            decisions = root / "Work" / "2 - Identification" / "TST_2025_DEMO_Identification_Decisions.json"
            value = load_json(decisions)
            value["education"]["highest_safe_target"] = "educat5"
            write_json(decisions, value)
            with self.assertRaisesRegex(PipelineError, "machine sidecar changed"):
                run_pipeline.run(args_for(root, command, base))
            unchanged = load_json(next((root / "Work" / "2 - Identification").glob("*_Identification_Review_Approval.json")))
            self.assertEqual(approval, unchanged)

    def test_human_markdown_edit_creates_fresh_approval(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, command = make_reviewed_root(base)
            run_pipeline.run(args_for(root, command, base))
            approval_path = next((root / "Work" / "2 - Identification").glob("*_Identification_Review_Approval.json"))
            before = load_json(approval_path)
            report = root / "Work" / "2 - Identification" / "TST_2025_DEMO_Identification_Report.md"
            report.write_text(report.read_text(encoding="utf-8") + "\nHuman clarification recorded.\n", encoding="utf-8")
            _, exit_code = run_pipeline.run(args_for(root, command, base))
            self.assertEqual(exit_code, 3)
            after = load_json(approval_path)
            self.assertNotEqual(before["source_report_sha256"], after["source_report_sha256"])

    def test_revise_review_returns_action_required_exit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, command = make_reviewed_root(base)
            report = root / "Work" / "1 - Metadata Comparison" / "TST_2025_DEMO_Metadata_Comparison.md"
            report.write_text(report.read_text(encoding="utf-8").replace("Status: approve", "Status: revise"), encoding="utf-8")
            summary, exit_code = run_pipeline.run(args_for(root, command, base))
            self.assertIsNone(summary)
            self.assertEqual(exit_code, 3)

    def test_step_runner_error_is_reported_before_summary_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "TST_2025_DEMO_V01_M_V01_A_GLD"
            root.mkdir()
            failed = __import__("subprocess").CompletedProcess([], 1, "", "runner exploded")
            with patch.object(pipeline_stages.subprocess, "run", return_value=failed):
                with self.assertRaisesRegex(PipelineError, "runner exploded"):
                    pipeline_stages.run_step5(root, {}, REPO)
                with self.assertRaisesRegex(PipelineError, "runner exploded"):
                    pipeline_stages.run_step6(root, REPO, None)

    def test_step3_requires_declared_raw_target_collision(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source_schema = Path(directory) / "source.json"
            write_json(source_schema, {"units": [{"variables": [{"name": "occup"}]}]})
            payload = {"blocks": [{"target": "occup", "code": "gen occup=."}]}
            with self.assertRaisesRegex(PipelineError, "lack source_name_collision"):
                pipeline_stages._validate_source_collisions(payload, source_schema)
            payload["blocks"][0]["source_name_collision"] = {
                "action": "rename", "new_source_name": "occup_source"
            }
            pipeline_stages._validate_source_collisions(payload, source_schema)

    def test_step3_rejects_response_for_another_survey(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "TST_2025_DEMO_V01_M_V01_A_GLD"
            root.mkdir()
            survey = {
                "countrycode": "TST", "year": 2025, "survey": "DEMO",
                "vermast": 1, "veralt": 1, "prefix": "TST_2025_DEMO",
            }
            response = {
                "mapping": {
                    "survey": {"countrycode": "OTH", "year": 2025, "survey": "DEMO"}
                },
                "block_payload": {"survey": {}, "setup": {}},
            }
            with self.assertRaisesRegex(PipelineError, "mapping survey identity"):
                pipeline_stages.write_step3_response(
                    response, root, survey, REPO, None, Path("unused.json"), None
                )

    def test_successful_dependency_chain_reaches_step6(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, command = make_reviewed_root(base)
            run_pipeline.run(args_for(root, command, base))
            self._write_valid_response(root)
            evidence = root / "Work" / "4 - Prior Harmonization Comparison" / "TST_2025_DEMO_Prior_Harmonization_Comparison.json"
            evidence.parent.mkdir(parents=True)
            write_json(evidence, {"status": "no_prior"})
            report = evidence.with_suffix(".md")
            report.write_text("No prior.", encoding="utf-8")
            step3 = {"status": "completed", "execution_failed": False, "advance": True, "outputs": {}, "findings": []}
            step4 = {"status": "not_applicable", "execution_failed": False, "advance": True, "outputs": {}, "findings": []}
            step5 = {"status": "completed_with_findings", "execution_failed": False, "advance_to_step_6": True, "outputs": {}}
            step6 = {"status": "completed_with_findings", "execution_failed": False, "advance_to_next_step": True, "outputs": {}}
            with patch.object(run_pipeline, "write_step3_response", return_value=step3), patch.object(
                run_pipeline, "run_step4_evidence", return_value=({"status": "no_prior"}, evidence)
            ), patch.object(run_pipeline, "no_prior_step4", return_value=step4), patch.object(
                run_pipeline, "run_step5", return_value=step5
            ), patch.object(run_pipeline, "run_step6", return_value=step6) as run6:
                summary, exit_code = run_pipeline.run(args_for(root, command, base))
            self.assertEqual(exit_code, 0)
            assert summary is not None
            self.assertEqual(summary["stages"]["step6"]["status"], "completed_with_findings")
            run6.assert_called_once()

    def test_step4_failure_allows_step5_but_blocks_step6(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root, command = make_reviewed_root(base)
            run_pipeline.run(args_for(root, command, base))
            self._write_valid_response(root)
            step3 = {"status": "completed", "execution_failed": False, "advance": True, "outputs": {}, "findings": []}
            step5 = {"status": "completed", "execution_failed": False, "advance_to_step_6": True, "outputs": {}}
            with patch.object(run_pipeline, "write_step3_response", return_value=step3), patch.object(
                run_pipeline, "run_step4_evidence", side_effect=RuntimeError("step4 boom")
            ), patch.object(run_pipeline, "run_step5", return_value=step5) as run5, patch.object(
                run_pipeline, "run_step6"
            ) as run6:
                summary, exit_code = run_pipeline.run(args_for(root, command, base))
            self.assertEqual(exit_code, 2)
            assert summary is not None
            run5.assert_called_once()
            run6.assert_not_called()
            self.assertEqual(summary["stages"]["step4"]["status"], "failed")
            self.assertEqual(summary["stages"]["step6"]["status"], "blocked_by_prior_failure")


if __name__ == "__main__":
    unittest.main()
