"""Intake gates, the stage dependency graph, and the Step 3 unit checks.

Two things changed here under TASKS.md T11. Every fixture response now carries the T8
``provenance`` block, without which the envelope schema rejects it. And the test that
called itself a "successful dependency chain" is renamed to say what it is: all four
stages are stubbed, so it exercises the graph and nothing else. The claim it used to
imply -- that Steps 3 to 6 really run -- is made and checked in test_pipeline_e2e.py.
"""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import tracemalloc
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


class AuthorityManifestTests(unittest.TestCase):
    """TASKS.md T3. What Step 3 pins as AUTHORITY, and what happens when it is not there.

    The manifest used to name a ``GLD Manual Files`` folder that does not exist in this
    checkout, ``rglob`` it, and say nothing when it yielded nothing -- so a Step 3 packet
    shipped with zero reference authorities and no crosswalk table, and the model was left
    to guess industry and occupation codes for the whole dataset. A uniform confident guess
    produces a file that looks completely normal, which is why silence was the bug.
    """

    def setUp(self) -> None:
        block_network(self)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)

    def _repo(
        self, *, index: str | None = '{"crosswalks": []}',
        tables: dict[str, str] | None = None, seed: str | None = "variable_order: []\n",
        manual: dict[str, str] | None = None,
    ) -> Path:
        """A synthetic repo root, so no test ever mutates the real one."""
        repo = self.base / f"repo{len(list(self.base.glob('repo*')))}"
        crosswalks = repo / "gld-harmonization" / "references" / "crosswalks"
        crosswalks.mkdir(parents=True)
        (repo / "gld-schema").mkdir(parents=True)
        if seed is not None:
            (repo / "gld-schema" / "gld_schema_seed.yaml").write_text(seed, encoding="utf-8")
        if index is not None:
            (crosswalks / "index.json").write_text(index, encoding="utf-8")
        for name, body in ({"isic_rev4.json": '{"rows": []}'} if tables is None else tables).items():
            (crosswalks / name).write_text(body, encoding="utf-8")
        for name, body in (manual or {}).items():
            path = repo / "GLD Manual Files" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        return repo

    def _fault(self, repo: Path, template: str | None = None) -> PipelineError:
        with self.assertRaises(PipelineError) as raised:
            run_pipeline._step3_authority_inputs(repo, template)
        error = raised.exception
        self.assertEqual(error.outcome_class, "environment")
        self.assertEqual(error.reason_code, "authority_input_missing")
        return error

    # -- the mandatory floor ------------------------------------------------ #

    def test_a_missing_crosswalk_index_is_an_environment_fault(self) -> None:
        error = self._fault(self._repo(index=None))
        self.assertIn("crosswalk index", str(error))
        self.assertIn("missing", str(error))

    def test_an_empty_crosswalk_directory_is_an_environment_fault(self) -> None:
        self._fault(self._repo(index=None, tables={}))

    def test_an_index_with_no_crosswalk_table_beside_it_is_an_environment_fault(self) -> None:
        """The folder is installed and the index is there, and there is still nothing to
        map against. Requiring the directory alone would have called this healthy."""
        error = self._fault(self._repo(tables={"crosswalk.schema.json": '{"$id": "x"}'}))
        self.assertIn("no non-empty crosswalk table", str(error))

    def test_a_zero_byte_authority_counts_as_missing(self) -> None:
        error = self._fault(self._repo(index=""))
        self.assertIn("empty", str(error))
        self._fault(self._repo(seed=""))
        self._fault(self._repo(tables={"isic_rev4.json": ""}))

    def test_a_supplied_template_file_is_mandatory_and_must_carry_bytes(self) -> None:
        empty = self.base / "empty_template.do"
        empty.write_text("", encoding="utf-8")
        self._fault(self._repo(), template=str(empty))
        self._fault(self._repo(), template=str(self.base / "absent_template.do"))

    def test_the_real_repo_satisfies_its_own_crosswalk_floor(self) -> None:
        """The floor must be met by the checkout as it stands, or every run false-blocks."""
        names = [path.name for path in run_pipeline._crosswalk_floor(REPO)]
        self.assertEqual(names[0], "index.json")
        self.assertIn("isic_rev4.json", names)
        self.assertNotIn("crosswalk.schema.json", names)
        self.assertEqual(names, sorted(names, key=str.casefold))

    # -- the advisory entry: the paired false-block test --------------------- #

    def test_absent_manual_files_are_advisory_and_never_block(self) -> None:
        """V9's paired test. ``GLD Manual Files`` does not exist in this checkout, so a
        mandatory entry there would false-block every single run."""
        repo = self._repo()
        self.assertFalse((repo / "GLD Manual Files").exists())
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            paths = run_pipeline._step3_authority_inputs(repo, None)
        self.assertEqual([path.name for path in paths], ["gld_schema_seed.yaml", "index.json", "isic_rev4.json"])
        self.assertIn("ADVISORY", stderr.getvalue())
        self.assertIn("does not block the run", stderr.getvalue())

    def test_the_real_repo_has_no_manual_files_and_says_so_out_loud(self) -> None:
        self.assertFalse((REPO / "GLD Manual Files").exists())
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.assertEqual(run_pipeline._manual_file_inputs(REPO), [])
        self.assertIn("ADVISORY", stderr.getvalue())

    def test_present_manual_files_enter_the_manifest_in_a_stable_order(self) -> None:
        repo = self._repo(manual={"b.md": "b", "nested/a.md": "a"})
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            paths = run_pipeline._step3_authority_inputs(repo, None)
        self.assertEqual(
            [path.name for path in paths],
            ["gld_schema_seed.yaml", "index.json", "isic_rev4.json", "b.md", "a.md"],
        )
        self.assertNotIn("ADVISORY", stderr.getvalue())


class AuthorityRoutingTests(unittest.TestCase):
    """TASKS.md T3, the trap: the manifest is built outside every stage handler.

    A raise there escaped ``run()`` as a bare traceback and an exit code the outcome
    contract does not define. It must arrive as exit 4, ``environment``, with a stage
    summary and no stack dump.
    """

    def setUp(self) -> None:
        block_network(self)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.root = support.reviewed_survey(self.base)
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        self.command = support.stata_command(self.base, spec)

    def test_a_missing_crosswalk_floor_stops_the_run_at_exit_4(self) -> None:
        """The real floor check, at the real call site, against a real floorless folder.
        Only the repo root it looks under is redirected."""
        floorless = self.base / "floorless"
        (floorless / "gld-harmonization" / "references" / "crosswalks").mkdir(parents=True)
        real_floor = run_pipeline._crosswalk_floor
        args = arguments(self.root, self.command, self.base)
        stderr = io.StringIO()

        with patch.object(run_pipeline, "_crosswalk_floor", lambda _repo: real_floor(floorless)), \
                contextlib.redirect_stderr(stderr):
            summary, exit_code = run_pipeline.run(args)

        self.assertIsNone(summary, "an environment fault finalizes no packet")
        self.assertEqual(exit_code, 4)
        self.assertIn("ENVIRONMENT FAULT", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())
        state = load_json(self.base / support.PREFIX / support.ROOT_NAME / "Work" / "Pipeline" / f"{support.PREFIX}_Pipeline_State.json")
        self.assertEqual(state["status"], "environment_failed")
        step3 = state["stages"]["step3"]
        self.assertEqual(step3["outcome"]["class"], "environment")
        self.assertEqual(step3["outcome"]["reason_code"], "authority_input_missing")
        self.assertFalse(step3["execution_failed"], "the machine failed, the data was never judged")
        self.assertEqual(step3["outcome"]["exit_code"], 4)
        self.assertFalse(
            list((self.root / "Work" / "Pipeline" / "Agent Tasks").glob("step3_*.json")),
            "no task packet may be issued without the authorities it would be judged against",
        )

    def test_the_cli_exits_4_without_a_traceback(self) -> None:
        """No patching at all: an empty ``--template-file`` is a real missing authority,
        so this is the whole taxonomy route through ``main()`` in a real process."""
        empty = self.base / "empty_template.do"
        empty.write_text("", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(REPO / "gld-harmonization-pipeline" / "scripts" / "run_pipeline.py"),
             "--survey-root", str(self.root), "--stata-command-json", str(self.command),
             "--template-file", str(empty), "--corpus-root", str(self.base / "empty-corpus"),
             "--archive-root", str(self.base / "unused-archive")],
            capture_output=True, text=True,
        )

        self.assertEqual(result.returncode, 4, result.stderr)
        self.assertIn("authority_input_missing", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_a_healthy_run_is_untouched_by_the_new_floor(self) -> None:
        """V10's paired test: the manifest now carries the crosswalk floor and the run that
        was fine before is still fine."""
        args = arguments(self.root, self.command, self.base)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            summary, exit_code = run_pipeline.run(args)

        self.assertIsNone(summary)
        self.assertEqual(exit_code, 3, "the run pauses for the Step 3 response, as always")
        task = support.pending_task(self.root)
        pinned = {Path(item["path"]).name for item in task["inputs"]}
        self.assertIn("index.json", pinned)
        self.assertIn("isic_rev4.json", pinned)
        self.assertIn("isco_2008.json", pinned)
        self.assertIn("gld_schema_seed.yaml", pinned)
        self.assertIn("ADVISORY", stderr.getvalue())


class OutputHashReuseTests(unittest.TestCase):
    """TASKS.md T5. ``reusable()`` accepted a finished stage on file existence alone.

    Step 3 records the sha256 of its mapping, block payload, production program and
    harmonized dataset and nothing ever re-read them, so a dataset edited after Step 3
    finished was reused as if it had been validated and every later verdict described a
    file no gate had seen.
    """

    def _stage(self, **extra: object) -> dict[str, object]:
        stage = {"step": 3, "status": "completed", "execution_failed": False, "outputs": {}, "hashes": {}}
        stage.update(extra)
        return stage

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.data = self.base / "TST_2025_DEMO.dta"
        self.data.write_bytes(b"harmonized bytes")
        self.digest = run_pipeline.sha256_file(self.data)

    def test_an_unchanged_output_is_still_reusable(self) -> None:
        """The false-positive test. Without it every run redoes Step 3 forever."""
        self.assertTrue(run_pipeline.reusable(self._stage(
            outputs={"harmonized_data": str(self.data)}, hashes={"harmonized_data": self.digest},
        )))

    def test_an_edited_output_is_refused_as_output_drift(self) -> None:
        stage = self._stage(outputs={"harmonized_data": str(self.data)}, hashes={"harmonized_data": self.digest})
        self.data.write_bytes(b"harmonized byteS")

        with self.assertRaises(PipelineError) as raised:
            run_pipeline.reusable(stage)

        self.assertEqual(raised.exception.outcome_class, "contract")
        self.assertEqual(raised.exception.reason_code, "output_drift")
        self.assertIn(self.digest, str(raised.exception))

    def test_a_truncated_output_is_refused_too(self) -> None:
        stage = self._stage(outputs={"harmonized_data": str(self.data)}, hashes={"harmonized_data": self.digest})
        self.data.write_bytes(b"")

        with self.assertRaises(PipelineError) as raised:
            run_pipeline.reusable(stage)

        self.assertEqual(raised.exception.reason_code, "output_drift")

    def test_a_hash_recording_step_with_no_hashes_refuses_rather_than_claiming_verification(self) -> None:
        """The legacy summary. The choice made here is REFUSE REUSE: a summary from a step
        that records hashes and carries none cannot be checked, and reusing it would assert
        a verification that never happened. The repair costs one re-run of Step 3."""
        stage = self._stage(outputs={"harmonized_data": str(self.data)})
        del stage["hashes"]

        with self.assertRaises(PipelineError) as raised:
            run_pipeline.reusable(stage)

        self.assertEqual(raised.exception.outcome_class, "contract")
        self.assertEqual(raised.exception.reason_code, "output_hash_unverifiable")
        self.assertIn("verification that never happened", str(raised.exception))

    def test_a_hash_with_no_matching_output_path_is_unverifiable(self) -> None:
        stage = self._stage(
            outputs={"harmonized_data": str(self.data)},
            hashes={"harmonized_data": self.digest, "production_program": self.digest},
        )

        with self.assertRaises(PipelineError) as raised:
            run_pipeline.reusable(stage)

        self.assertEqual(raised.exception.reason_code, "output_hash_unverifiable")
        self.assertIn("production_program", str(raised.exception))

    def test_a_step_that_never_records_hashes_is_not_false_blocked(self) -> None:
        """Steps 4, 5 and 6 write no ``hashes`` object at all. Demanding one there would
        refuse every resumed run for a promise nobody ever made."""
        for step in (4, 5, 6):
            stage = self._stage(step=step, outputs={"summary": str(self.data)})
            del stage["hashes"]
            self.assertTrue(run_pipeline.reusable(stage), f"step {step} must still reuse")
        self.assertEqual(run_pipeline.HASH_RECORDING_STEPS, {3})

    def test_an_unfinished_or_missing_stage_never_reaches_the_hash_check(self) -> None:
        self.assertFalse(run_pipeline.reusable({}))
        self.assertFalse(run_pipeline.reusable(self._stage(status="failed")))
        self.assertFalse(run_pipeline.reusable(self._stage(execution_failed=True)))
        self.assertFalse(
            run_pipeline.reusable(self._stage(outputs={"harmonized_data": str(self.base / "gone.dta")})),
            "a deleted output is work to redo, not drift to report",
        )

    def test_the_recheck_streams_the_file_instead_of_loading_it(self) -> None:
        big = self.base / "big.dta"
        with big.open("wb") as handle:
            for _ in range(128):
                handle.write(b"\xab" * 65536)          # 8 MiB
        stage = self._stage(outputs={"harmonized_data": str(big)}, hashes={"harmonized_data": run_pipeline.sha256_file(big)})

        tracemalloc.start()
        try:
            self.assertTrue(run_pipeline.reusable(stage))
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

        self.assertLess(peak, big.stat().st_size // 8, "the whole dataset was pulled into RAM to hash it")


class RealReuseEndToEndTests(unittest.TestCase):
    """The reuse path on a real finished pipeline, not a hand-built stage dict."""

    def setUp(self) -> None:
        block_network(self)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.root = support.reviewed_survey(self.base, questionnaire=True)
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        self.args = arguments(self.root, support.stata_command(self.base, spec), self.base)
        self.state_path = self.root / "Work" / "Pipeline" / f"{support.PREFIX}_Pipeline_State.json"
        with contextlib.redirect_stderr(io.StringIO()):
            _, first = run_pipeline.run(self.args)
        self.assertEqual(first, 3)
        task = support.pending_task(self.root)
        support.answer(task, support.step3_response(task))
        with contextlib.redirect_stderr(io.StringIO()):
            summary, second = run_pipeline.run(self.args)
        self.assertEqual(second, 0, "the fixture harmonization must complete before reuse is tested")
        assert summary is not None
        self.harmonized = Path(summary["stages"]["step3"]["outputs"]["harmonized_data"])

    def _rerun(self) -> tuple[object, int, str]:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            summary, exit_code = run_pipeline.run(self.args)
        return summary, exit_code, stderr.getvalue()

    def test_an_untouched_rerun_reuses_step3_without_reissuing_a_task(self) -> None:
        """V7's paired false-block test. If this breaks, every resumed run redoes Step 3."""
        with patch.object(run_pipeline, "create_task", side_effect=AssertionError("step3 was re-tasked")), \
                patch.object(run_pipeline, "write_step3_response", side_effect=AssertionError("step3 was re-run")):
            summary, exit_code, _ = self._rerun()

        self.assertEqual(exit_code, 0)
        assert summary is not None
        self.assertEqual(summary["stages"]["step3"]["status"], "completed")

    def test_editing_one_byte_of_the_harmonized_dataset_refuses_the_reuse(self) -> None:
        recorded = load_json(self.state_path)["stages"]["step3"]["hashes"]["harmonized_data"]
        with self.harmonized.open("r+b") as handle:
            handle.seek(-1, 2)
            last = handle.read(1)
            handle.seek(-1, 2)
            handle.write(bytes([last[0] ^ 0x01]))

        with self.assertRaises(PipelineError) as raised:
            self._rerun()

        self.assertEqual(raised.exception.outcome_class, "contract")
        self.assertEqual(raised.exception.reason_code, "output_drift")
        self.assertIn("harmonized_data", str(raised.exception))
        self.assertIn(recorded, str(raised.exception))

    def test_the_drifted_rerun_exits_3_through_main_without_a_traceback(self) -> None:
        with self.harmonized.open("ab") as handle:
            handle.write(b"\x00")
        argv = [
            "run_pipeline.py", "--survey-root", str(self.root),
            "--stata-command-json", self.args.stata_command_json,
            "--template-file", self.args.template_file,
            "--corpus-root", self.args.corpus_root, "--archive-root", self.args.archive_root,
            "--series-root", self.args.series_root,
        ]
        stderr = io.StringIO()

        with patch.object(sys, "argv", argv), contextlib.redirect_stderr(stderr), \
                self.assertRaises(SystemExit) as raised:
            run_pipeline.main()

        self.assertEqual(raised.exception.code, 3)
        self.assertIn("PIPELINE CONTRACT FAILURE [output_drift]", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())
        self.assertEqual(load_json(self.state_path)["status"], "finalized",
                         "a refused reuse finalizes no new packet and rewrites no verdict")

    def test_a_legacy_summary_with_its_hashes_stripped_refuses_the_reuse(self) -> None:
        state = load_json(self.state_path)
        del state["stages"]["step3"]["hashes"]
        write_json(self.state_path, state)

        with self.assertRaises(PipelineError) as raised:
            self._rerun()

        self.assertEqual(raised.exception.reason_code, "output_hash_unverifiable")
        self.assertNotIn("verified", str(raised.exception).casefold())


if __name__ == "__main__":
    unittest.main()
