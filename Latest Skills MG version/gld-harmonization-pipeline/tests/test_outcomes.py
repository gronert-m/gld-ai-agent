"""The failure paths: the outcome taxonomy, the Stata log gate, the Step 5 verdict,
and the binding of Step 3 to the decisions a human approved in Step 2.

TASKS.md T11 is the reason this file exists. The suite it joins tested the happy path of
an empty harmonization and nothing else: no test reached ``_validate_stata_log``, no test
made the runner classify a malformed response, and no test asked what happens when a
Step 5 summary fails its own schema. Every test here asserts a behaviour the pipeline
contract promises and that nothing was checking.
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import support
from support import REPO, arguments, block_network, load_json, write_json

import run_pipeline  # noqa: E402
from gld_pipeline import outcomes, report as pipeline_report, stages as pipeline_stages  # noqa: E402
from gld_pipeline.common import PipelineError  # noqa: E402


def rejection_files(root: Path) -> list[Path]:
    return sorted((root / "Work" / "Pipeline" / "Agent Tasks").glob("*_rejection.json"))


def final_review(root: Path) -> Path:
    return root / "Work" / "Final Review"


def state_of(root: Path) -> dict[str, object]:
    return load_json(root / "Work" / "Pipeline" / f"{support.PREFIX}_Pipeline_State.json")


class ResponseOutcomeTests(unittest.TestCase):
    """The AI boundary is a file handshake, and every way it can fail is routed."""

    def setUp(self) -> None:
        block_network(self)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.root = support.reviewed_survey(self.base)
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        self.args = arguments(self.root, support.stata_command(self.base, spec), self.base)
        summary, exit_code = run_pipeline.run(self.args)
        self.assertIsNone(summary)
        self.assertEqual(exit_code, 3, "the first run must pause for the Step 3 response")
        self.task = support.pending_task(self.root)

    def test_unparseable_response_is_a_transport_pause_not_a_traceback(self) -> None:
        """A truncated response file used to be a raw traceback and exit 1."""
        Path(self.task["response_path"]).write_text('{"schema_version": "gld-step3', encoding="utf-8")

        summary, exit_code = run_pipeline.run(self.args)

        self.assertIsNone(summary, "a transport fault must not finalize a packet")
        self.assertEqual(exit_code, 3)
        self.assertFalse(final_review(self.root).exists())
        stage = state_of(self.root)["stages"]["step3"]
        self.assertEqual(stage["outcome"]["class"], "transport")
        self.assertEqual(stage["outcome"]["reason_code"], "response_unparseable")
        self.assertFalse(stage["execution_failed"])
        self.assertEqual(stage["status"], "action_required")

    def test_schema_violation_is_a_contract_rejection_with_every_violation_listed(self) -> None:
        """Exit 3 and a machine-readable rejection file, so a host can repair and retry."""
        response = support.step3_response(self.task)
        response.pop("provenance")
        response["mapping"].pop("schema_version")
        support.answer(self.task, response)

        summary, exit_code = run_pipeline.run(self.args)

        self.assertIsNone(summary)
        self.assertEqual(exit_code, 3)
        self.assertFalse(final_review(self.root).exists())
        written = rejection_files(self.root)
        self.assertEqual([path.name for path in written], [f"{self.task['task_id']}_rejection.json"])
        rejection = load_json(written[0])
        self.assertEqual(rejection["outcome"]["class"], "contract")
        self.assertEqual(rejection["outcome"]["reason_code"], "schema_violation")
        self.assertFalse(rejection["outcome"]["sets_execution_failed"])
        pointers = [violation["pointer"] for violation in rejection["violations"]]
        self.assertEqual(pointers, sorted(pointers), "violations must be deterministically ordered")
        self.assertIn("/mapping", pointers, "both violations are reported, not just the first")
        self.assertIn("", pointers)

    def test_task_id_mismatch_is_a_contract_rejection_not_exit_2(self) -> None:
        """Exit 2 means a finalized packet carrying an execution failure. This is neither."""
        support.answer(self.task, support.step3_response(
            self.task, task_id="step3_harmonization_payload_0000000000000000",
        ))

        summary, exit_code = run_pipeline.run(self.args)

        self.assertIsNone(summary)
        self.assertEqual(exit_code, 3)
        rejection = load_json(rejection_files(self.root)[0])
        self.assertEqual(rejection["outcome"]["reason_code"], "task_id_mismatch")
        self.assertIn("0000000000000000", rejection["outcome"]["message"])

    def test_a_changed_pinned_input_rejects_the_answered_packet_instead_of_reissuing_it(self) -> None:
        """The runner must not rebuild the packet to make input drift go away."""
        template = self.base / "template_copy.do"
        shutil.copy(support.TEMPLATE, template)
        self.args.template_file = str(template)
        run_pipeline.run(self.args)
        task = support.pending_task(self.root)
        support.answer(task, support.step3_response(task, template=template))
        template.write_text(
            template.read_text(encoding="utf-8-sig") + "\n* an edit nobody recorded\n",
            encoding="utf-8",
        )

        summary, exit_code = run_pipeline.run(self.args)

        self.assertIsNone(summary)
        self.assertEqual(exit_code, 3)
        rejection = load_json(next(
            path for path in rejection_files(self.root) if path.name.startswith(task["task_id"])
        ))
        self.assertEqual(rejection["outcome"]["reason_code"], "input_drift")
        self.assertIn(str(template.resolve()), [row["path"] for row in rejection["drift"]])


class ExecutionAndEnvironmentTests(unittest.TestCase):
    """``execution_failed`` is set by exactly one outcome class, and exit 1 is unreachable."""

    def setUp(self) -> None:
        block_network(self)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.root = support.reviewed_survey(self.base)

    def _run_to_completion(self, spec: Path, **overrides: object) -> tuple[dict | None, int]:
        args = arguments(self.root, support.stata_command(self.base, spec), self.base)
        for key, value in overrides.items():
            setattr(args, key, value)
        run_pipeline.run(args)
        task = support.pending_task(self.root)
        support.answer(task, support.step3_response(task, **overrides.pop("response", {})))
        return run_pipeline.run(args)

    def test_a_stata_log_error_is_an_execution_failure_that_sets_the_flag(self) -> None:
        """Stata batch mode exits 0 and reports its failures in the log, which is why the
        log gate exists at all. Nothing in the old suite ever ran it."""
        spec = support.run_spec(
            self.base, log="error", exit_code=0, require_in_program=support.PROGRAM_EVIDENCE,
        )

        summary, exit_code = self._run_to_completion(spec)

        self.assertEqual(exit_code, 2)
        assert summary is not None
        self.assertTrue(summary["execution_failed"])
        step3 = summary["stages"]["step3"]
        self.assertEqual(step3["status"], "failed")
        self.assertTrue(step3["execution_failed"])
        self.assertEqual(step3["outcome"]["class"], "execution")
        self.assertEqual(step3["outcome"]["reason_code"], "stata_log_error")
        self.assertIn("111", step3["message"])
        self.assertEqual(summary["stages"]["step6"]["status"], "blocked_by_prior_failure")
        self.assertEqual(rejection_files(self.root), [], "execution faults must not write a rejection file")
        # W2-J inverse proof: narrowing the roll-up must not have narrowed it away. A real
        # crash still says so, and says only so -- Steps 4-6 are blocked behind it, but no
        # stage ever judged the content, so ``content_rejected`` stays false.
        self.assertEqual(summary["status"], "completed_with_execution_failure")
        self.assertFalse(summary["content_rejected"], "nothing was judged and refused; a process died")

    def test_a_semantic_failure_blocks_downstream_without_setting_the_flag(self) -> None:
        """A rejected mapping executed perfectly. It still leaves no dataset behind."""
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        variables = support.real_mapping_variables()
        variables.append({
            "target": "not_a_gld_variable", "block": "8. Labour", "sources": ["p_act"],
            "universe": "whole sample", "confidence": "high",
        })

        summary, exit_code = self._run_to_completion(spec, response={"variables": variables})

        self.assertEqual(exit_code, 2)
        assert summary is not None
        step3 = summary["stages"]["step3"]
        self.assertEqual(step3["status"], "failed")
        self.assertFalse(step3["execution_failed"], "nothing failed to execute")
        self.assertEqual(step3["outcome"]["class"], "semantic")
        self.assertEqual(step3["outcome"]["reason_code"], "mapping_rejected")
        for step in ("step4", "step5", "step6"):
            self.assertEqual(summary["stages"][step]["status"], "blocked_by_prior_failure")
        self.assertEqual(rejection_files(self.root), [], "a semantic fault is not repairable by the host")

    def test_a_packet_with_only_a_semantic_failure_does_not_claim_an_execution_failure(self) -> None:
        """DECLARED CONTRACT CHANGE C2 (W2-J). This test was ``@unittest.expectedFailure``
        and is the repo's own record of the Wave 1 defect: the packet roll-up at
        ``report.py:542`` was ``any stage execution_failed OR any stage
        blocked_by_prior_failure``, so a purely semantic Step 3 failure -- a mapping the
        validator rejected, nothing having failed to execute -- printed
        "Execution failure: yes" on the reviewer's report. The stage-level flag was
        always right; only the roll-up was not.

        The roll-up now splits into two booleans, so the packet can say "rejected" without
        saying "crashed", and ``execution_failed`` means what ``outcome_classes.json`` has
        always said it means. The exit code is unchanged, and that is asserted here rather
        than assumed: exit 2 now comes from ``content_rejected``, per the registry's own
        ruling that exit 2 covers `semantic` OR `execution` and does not distinguish them.
        The xfail marker is removed because the gap is closed, not because the assertion
        was weakened -- it is stronger than the one it replaces.
        """
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        variables = support.real_mapping_variables()
        variables.append({
            "target": "not_a_gld_variable", "block": "8. Labour", "sources": ["p_act"],
            "universe": "whole sample", "confidence": "high",
        })

        summary, exit_code = self._run_to_completion(spec, response={"variables": variables})

        assert summary is not None
        self.assertFalse(summary["execution_failed"], "the mapping was refused; nothing failed to execute")
        self.assertTrue(summary["content_rejected"])
        self.assertEqual(exit_code, 2, "the rejection must still stop the run")
        self.assertEqual(summary["status"], "completed_with_findings")
        report = Path(summary["outputs"]["report_md"]).read_text(encoding="utf-8")
        self.assertIn("- Execution failure: `no`", report)
        self.assertIn("- Content rejected: `yes`", report)

    def test_a_broken_executor_spec_is_an_environment_fault_that_finalizes_nothing(self) -> None:
        """The machine failed to supply an executor. Nothing was judged about the data."""
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        command = support.stata_command(self.base, spec)
        broken = json.loads(command.read_text(encoding="utf-8"))
        broken["shell"] = True
        write_json(command, broken)
        args = arguments(self.root, command, self.base)
        run_pipeline.run(args)
        task = support.pending_task(self.root)
        support.answer(task, support.step3_response(task))

        summary, exit_code = run_pipeline.run(args)

        self.assertIsNone(summary, "an environment fault must not finalize a packet")
        self.assertEqual(exit_code, 4)
        self.assertFalse(final_review(self.root).exists())
        state = state_of(self.root)
        self.assertEqual(state["status"], "environment_failed")
        self.assertEqual(state["stages"]["step3"]["outcome"]["class"], "environment")
        self.assertFalse(state["stages"]["step3"]["execution_failed"])


class MainExitCodeTests(unittest.TestCase):
    """Exit 1 is reserved by the contract and must stay unreachable."""

    def _exit_code_for(self, error: BaseException) -> int:
        with patch.object(run_pipeline, "run", side_effect=error), \
                patch.object(sys, "argv", ["run_pipeline.py", "--survey-root", "x", "--stata-command-json", "y"]):
            with self.assertRaises(SystemExit) as raised:
                run_pipeline.main()
        return int(raised.exception.code)

    def test_every_exception_class_leaves_by_its_own_exit_code(self) -> None:
        self.assertEqual(self._exit_code_for(RuntimeError("nobody classified this")), 2)
        self.assertEqual(self._exit_code_for(FileNotFoundError("no such archive root")), 4)
        self.assertEqual(
            self._exit_code_for(outcomes.pipeline_error("bad response", "contract", "schema_violation")), 3,
        )

    def test_no_exception_can_produce_exit_1(self) -> None:
        for error in (
            RuntimeError("unclassified"), ValueError("bad value"), KeyError("missing"),
            PipelineError("a bare pipeline error"), PermissionError("denied"),
            outcomes.pipeline_error("too old", "environment", "python_version_unsupported"),
        ):
            with self.subTest(error=type(error).__name__):
                self.assertIn(self._exit_code_for(error), {2, 3, 4})


class StataLogGateTests(unittest.TestCase):
    """``_validate_stata_log`` had zero coverage: both suites passed ``sys.executable`` as
    argv[0], and the gate used to return early unless argv[0] was named for Stata. Stata
    exits 0 after an internal ``r()`` error, so the log is the only thing that can tell a
    completed do-file from a failed one, and the gate now runs on a declared engine rather
    than on what somebody called the wrapper."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.production = self.root / "Programs" / "TST_2025_DEMO_V01_M_V01_A_GLD_ALL.do"
        self.production.parent.mkdir(parents=True)
        self.production.write_text("* promoted program\n", encoding="utf-8")
        self.log = self.root / f"{self.production.stem}.log"
        self.command = ["/usr/local/stata17/stata-mp", "-b", "do", str(self.production)]

    def _write_log(self, body: str) -> None:
        self.log.write_text(body, encoding="utf-8")

    def test_a_clean_log_passes(self) -> None:
        self._write_log(". do program\n. gen byte age = age_raw\n\nend of do-file\n")
        pipeline_stages._validate_stata_log(self.command, self.root, self.production)

    def test_a_terminal_error_code_fails_the_stage(self) -> None:
        self._write_log(
            ". do program\n. replace industrycat10 = 3 if isic\n"
            "variable isic not found\nr(111);\n\nend of do-file\n"
        )
        with self.assertRaises(PipelineError) as raised:
            pipeline_stages._validate_stata_log(self.command, self.root, self.production)
        self.assertEqual(raised.exception.outcome_class, "execution")
        self.assertEqual(raised.exception.reason_code, "stata_log_error")
        self.assertIn("111", str(raised.exception))

    def test_every_error_code_in_the_log_is_reported_not_only_the_first(self) -> None:
        self._write_log(". do program\nr(198);\n. more\nr(601);\n\nend of do-file\n")
        with self.assertRaises(PipelineError) as raised:
            pipeline_stages._validate_stata_log(self.command, self.root, self.production)
        self.assertIn("198", str(raised.exception))
        self.assertIn("601", str(raised.exception))

    def test_r_zero_is_not_an_error(self) -> None:
        """``r(0);`` is a return code of zero, not a failure, and the pattern must not
        catch a return code embedded in prose."""
        self._write_log(". do program\nr(0);\n* the macro r(111) is mentioned here\n\nend of do-file\n")
        pipeline_stages._validate_stata_log(self.command, self.root, self.production)

    def test_a_log_that_never_finished_fails_the_stage(self) -> None:
        self._write_log(". do program\n. the session died here\n")
        with self.assertRaises(PipelineError) as raised:
            pipeline_stages._validate_stata_log(self.command, self.root, self.production)
        self.assertEqual(raised.exception.reason_code, "stata_log_incomplete")

    def test_an_absent_log_fails_the_stage(self) -> None:
        with self.assertRaises(PipelineError) as raised:
            pipeline_stages._validate_stata_log(self.command, self.root, self.production)
        self.assertEqual(raised.exception.reason_code, "stata_log_missing")

    def test_the_gate_must_not_depend_on_what_argv0_is_called(self) -> None:
        """TASKS.md T12, closed. The gate used to return early unless ``"stata"`` appeared
        in ``Path(argv[0]).name``, so a wrapper named anything else disabled all log
        checking silently. The gate now reads a declared ``engine``, not a filename, and an
        absent declaration means it runs.
        """
        self._write_log(". do program\nr(111);\n\nend of do-file\n")
        with self.assertRaises(PipelineError):
            pipeline_stages._validate_stata_log(
                [sys.executable, "-c", "pass"], self.root, self.production,
            )

    def test_an_undeclared_wrapper_is_still_log_checked(self) -> None:
        """V1. ``/usr/bin/myrunner`` names nothing; the log still decides the stage."""
        self._write_log(
            ". do program\n. replace industrycat10 = 3 if isic\n"
            "variable isic not found\nr(111);\n\nend of do-file\n"
        )
        with self.assertRaises(PipelineError) as raised:
            pipeline_stages._validate_stata_log(
                ["/usr/bin/myrunner", "-b", "do", str(self.production)], self.root, self.production,
            )
        self.assertEqual(raised.exception.outcome_class, "execution")
        self.assertEqual(raised.exception.reason_code, "stata_log_error")
        self.assertIn("111", str(raised.exception))

    def test_an_undeclared_wrapper_with_no_log_at_all_does_not_pass(self) -> None:
        """V2. Absent engine means Stata. No log is a hard fail, not a free pass."""
        with self.assertRaises(PipelineError) as raised:
            pipeline_stages._validate_stata_log(
                ["/opt/hpc/sbatch", str(self.production)], self.root, self.production,
            )
        self.assertEqual(raised.exception.outcome_class, "execution")
        self.assertEqual(raised.exception.reason_code, "stata_log_missing")

    def test_a_declared_stata_engine_runs_the_gate(self) -> None:
        self._write_log(". do program\nr(198);\n\nend of do-file\n")
        with self.assertRaises(PipelineError) as raised:
            pipeline_stages._validate_stata_log(
                ["/usr/bin/wrapper"], self.root, self.production, engine="stata",
            )
        self.assertEqual(raised.exception.reason_code, "stata_log_error")

    def test_a_declared_other_engine_skips_the_gate_and_says_so_loudly(self) -> None:
        """V1's paired false-block test. The escape hatch exists, and it is never silent:
        a bypass nobody hears about is the failure this gate exists to prevent."""
        self._write_log(". do program\nr(111);\n\nend of do-file\n")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            pipeline_stages._validate_stata_log(
                ["/usr/local/bin/r-batch"], self.root, self.production, engine="other",
            )
        reported = stderr.getvalue()
        self.assertIn("STATA LOG GATE SKIPPED", reported)
        self.assertIn("other", reported)
        self.assertIn(self.production.name, reported)

    def test_a_declared_log_path_is_the_one_the_gate_reads(self) -> None:
        """V3/DoD 4. The default location is clean; the declared one is where the run
        really wrote, and it is the declared one that decides."""
        self._write_log(". do program\n\nend of do-file\n")
        declared = self.root / "Logs" / "run.log"
        declared.parent.mkdir(parents=True)
        declared.write_text(". do program\nr(601);\n\nend of do-file\n", encoding="utf-8")

        pipeline_stages._validate_stata_log(self.command, self.root, self.production)

        with self.assertRaises(PipelineError) as raised:
            pipeline_stages._validate_stata_log(
                self.command, self.root, self.production, log_path=declared,
            )
        self.assertEqual(raised.exception.reason_code, "stata_log_error")
        self.assertIn("601", str(raised.exception))

    def test_the_log_path_resolver_is_one_function_with_token_expansion(self) -> None:
        """The archival and the gate must not resolve the log independently -- that is how
        a stale log survives. One helper, exercised here on every shape it accepts."""
        replacements = {
            "{program}": str(self.production.resolve()),
            "{survey_root}": str(self.root.resolve()),
            "{programs_dir}": str((self.root / "Programs").resolve()),
        }
        resolve = pipeline_stages._resolve_stata_log_path

        self.assertEqual(resolve({"argv": ["x"]}, self.root, self.production), self.log)
        self.assertEqual(
            resolve({"log_path": "Logs/run.log"}, self.root, self.production, replacements),
            self.root / "Logs" / "run.log",
        )
        self.assertEqual(
            resolve({"log_path": "{survey_root}/Logs/run.log"}, self.root, self.production, replacements),
            self.root.resolve() / "Logs" / "run.log",
        )
        self.assertEqual(
            resolve({"log_path": "{programs_dir}/batch.log"}, self.root, self.production, replacements),
            self.root.resolve() / "Programs" / "batch.log",
        )
        self.assertEqual(
            resolve({"log_path": "   "}, self.root, self.production, replacements), self.log,
            "an empty declaration is an absent declaration, not an empty path",
        )


class Step5SummaryTests(unittest.TestCase):
    """A validation *failure* must never be reported as a validation *decision*."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.work = Path(self.directory.name)

    def _summary(self, value: dict[str, object]) -> dict[str, object]:
        write_json(self.work / "TST_2025_DEMO_Single_Year_Validation_Summary.json", value)
        return pipeline_stages._load_stage_summary(self.work, "Step 5 summary JSON", REPO, 5)

    def test_a_valid_summary_loads(self) -> None:
        # ``content_block`` is required by ``validation_output.schema.json`` as of Wave 1
        # CC2 (Agent B, T0): a Step 5 summary that omits it can no longer read as "nothing
        # blocked". This fixture carries it for that reason, not decoratively.
        loaded = self._summary({
            "schema_version": "gld-single-year-validation-output-1.0",
            "status": "completed", "advance_to_step_6": True, "execution_failed": False,
            "content_block": False, "content_blocking_checks": [],
            "metadata": {}, "status_counts": {}, "issue_count": 0, "check_count": 85,
            "outputs": {},
        })
        self.assertTrue(loaded["advance_to_step_6"])

    def test_a_truncated_summary_is_a_loud_semantic_failure(self) -> None:
        """The truncated summary made ``advance_to_step_6 is True`` evaluate False, and
        Step 6 -- the only cross-year level-break detector -- was skipped with a sentence
        that read like a decision."""
        with self.assertRaises(PipelineError) as raised:
            self._summary({"schema_version": "gld-single-year-validation-output-1.0", "status": "completed"})
        self.assertEqual(raised.exception.outcome_class, "semantic")
        self.assertEqual(raised.exception.reason_code, "summary_schema_rejected")
        self.assertIn("advance_to_step_6", str(raised.exception) + json.dumps(raised.exception.detail))

    def test_an_unparseable_summary_is_a_loud_semantic_failure(self) -> None:
        (self.work / "TST_2025_DEMO_Single_Year_Validation_Summary.json").write_text(
            '{"status": "compl', encoding="utf-8",
        )
        with self.assertRaises(PipelineError) as raised:
            pipeline_stages._load_stage_summary(self.work, "Step 5 summary JSON", REPO, 5)
        self.assertEqual(raised.exception.reason_code, "summary_schema_rejected")

    def test_the_verdict_separates_declining_from_never_deciding(self) -> None:
        completed = {"status": "completed", "execution_failed": False, "outputs": {}}
        _, advance, reason = run_pipeline.step5_verdict({**completed, "advance_to_step_6": True})
        self.assertTrue(advance)
        self.assertEqual(reason, "")

        _, advance, reason = run_pipeline.step5_verdict({**completed, "advance_to_step_6": False})
        self.assertFalse(advance)
        self.assertIn("did not approve advancement", reason)

        failed = {"status": "failed", "execution_failed": False, "message": "schema rejected"}
        _, advance, reason = run_pipeline.step5_verdict(failed)
        self.assertFalse(advance)
        self.assertIn("did not complete", reason)
        self.assertNotIn("did not approve advancement", reason)

    def test_a_non_boolean_flag_is_a_broken_summary_not_a_decision(self) -> None:
        """``is True`` also declined on the string ``"true"`` and on ``1``."""
        for value in ("true", 1, None):
            with self.subTest(value=value):
                stage, advance, reason = run_pipeline.step5_verdict({
                    "status": "completed", "execution_failed": False,
                    "advance_to_step_6": value, "outputs": {},
                })
                self.assertFalse(advance)
                self.assertEqual(stage["status"], "failed")
                self.assertEqual(stage["outcome"]["reason_code"], "summary_schema_rejected")
                self.assertFalse(stage["execution_failed"])
                self.assertNotIn("did not approve advancement", reason)
                self.assertIn("not a decision", reason)


class DecisionBindingTests(unittest.TestCase):
    """TASKS.md T2: a human approves ICLS-19 and Step 3 could ship ICLS-13 with no
    artifact disagreeing, because nothing reopened the decisions after hashing them."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)

    def _bind(self, *, decisions: dict | None = None, variables=None, blocks=None,
              education_target: str = "educat7") -> dict:
        root = support.reviewed_survey(self.base, decisions=decisions)
        response = {
            "mapping": {"variables": support.real_mapping_variables() if variables is None else variables},
            "block_payload": {
                "blocks": support.real_blocks() if blocks is None else blocks,
                "education_target": education_target,
            },
        }
        return pipeline_stages._bind_identification_decisions(response, root)

    def test_a_faithful_harmonization_binds_every_approved_decision(self) -> None:
        binding = self._bind()
        self.assertEqual(binding["unbound"], [])
        self.assertEqual(
            sorted(check["binding"] for check in binding["checks"]),
            ["education_target", "icls_v", "isco_version", "isic_version", "weights.weight"],
        )
        self.assertEqual({check["verdict"] for check in binding["checks"]}, {"agree"})

    def test_shipping_a_different_icls_version_than_the_one_approved_is_rejected(self) -> None:
        with self.assertRaises(PipelineError) as raised:
            self._bind(blocks=support.real_blocks({"icls_v": 'gen icls_v = "ICLS-13"'}))
        message = str(raised.exception)
        self.assertEqual(raised.exception.outcome_class, "semantic")
        self.assertEqual(raised.exception.reason_code, "decision_binding_mismatch")
        self.assertIn("ICLS-19", message)
        self.assertIn("ICLS-13", message)

    def test_shipping_a_different_classification_version_is_rejected(self) -> None:
        for target, shipped, approved in (
            ("isic_version", "isic_3", "isic_4"),
            ("isco_version", "isco_1988", "isco_2008"),
        ):
            with self.subTest(target=target):
                with self.assertRaises(PipelineError) as raised:
                    self._bind(blocks=support.real_blocks({target: f'gen {target} = "{shipped}"'}))
                self.assertIn(shipped, str(raised.exception))
                self.assertIn(approved, str(raised.exception))

    def test_isic_3_1_is_never_read_as_isic_3(self) -> None:
        decisions = support.approved_decisions(isic="isic_3.1")
        binding = self._bind(
            decisions=decisions,
            blocks=support.real_blocks({"isic_version": 'gen isic_version = "isic_3.1"'}),
        )
        isic = next(check for check in binding["checks"] if check["binding"] == "isic_version")
        self.assertEqual(isic, {"binding": "isic_version", "approved": "isic_3.1",
                                "produced": ["isic_3.1"], "verdict": "agree"})

    def test_exceeding_the_approved_education_ceiling_is_rejected(self) -> None:
        with self.assertRaises(PipelineError) as raised:
            self._bind(education_target="educat4")
        self.assertIn("educat7", str(raised.exception))
        self.assertIn("educat4", str(raised.exception))

    def test_building_a_weight_from_a_variable_nobody_approved_is_rejected(self) -> None:
        variables = support.real_mapping_variables({"weight": {"sources": ["p_wgt"]}})
        with self.assertRaises(PipelineError) as raised:
            self._bind(variables=variables)
        self.assertIn("hhwgt", str(raised.exception))
        self.assertIn("p_wgt", str(raised.exception))

    def test_an_unresolved_decision_is_reported_as_a_gap_not_invented_into_agreement(self) -> None:
        binding = self._bind(decisions=support.approved_decisions(icls=None, weight_variable=None))
        self.assertIn("icls_v (Step 2 approved no version)", binding["unbound"])
        self.assertIn("weights (Step 2 approved no raw weight variable)", binding["unbound"])
        verdicts = {check["binding"]: check["verdict"] for check in binding["checks"]}
        self.assertEqual(verdicts["icls_v"], "unbound_approval")
        self.assertEqual(verdicts["isic_version"], "agree")


class FindingsContractTests(unittest.TestCase):
    """The consolidated-findings contract must cover the vocabulary Step 5 really emits."""

    def test_the_severities_step5_and_step6_document_are_all_priced(self) -> None:
        for step, token in ((3, "user_review_item"), (4, "prior_difference"),
                            (5, "error"), (5, "warning"),
                            (6, "error"), (6, "warning"), (6, "info")):
            with self.subTest(step=step, token=token):
                priority, label = pipeline_report._priority(step, token)
                self.assertIn(priority, {1, 2, 3, 4})
                self.assertTrue(label)

    def test_a_step5_review_finding_can_be_consolidated(self) -> None:
        """FIXED. This was a blocking bug and is kept as its regression test.

        ``references/findings.schema.json`` ``$defs/priority_map`` had no
        ``(5, "review")`` entry, and its ``severity_vocabularies`` recorded Step 5 as
        emitting only 'error' (36 sites) and 'warning'. That missed ``review``, which
        Step 5 emits from 32 sites across ``checks_bivariate``, ``checks_contract``,
        ``checks_format``, ``checks_external`` and ``checks_wage``. One ``review``
        finding -- an invariant weight, a missing labour-status group in an age band --
        made ``report.py`` raise, and the run produced NO Final Review packet at all.
        ``review`` now maps to priority 3, the rank the Step 3 and Step 4 review flags
        already carry. The e2e fixture is deliberately clean enough not to trip this,
        which is exactly why this test exists instead.
        """
        priority, label = pipeline_report._priority(5, "review")
        self.assertEqual((3, "review"), (priority, label))

    def test_a_review_finding_survives_consolidation_into_a_packet(self) -> None:
        """The unit above proves the map; this proves a real CSV row gets through."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        findings = Path(directory.name) / "findings.csv"
        findings.write_text(
            "block,check_id,variable,severity,message,observed,expected,denominator,source,context_notes\n"
            "3. Format,weight_invariant,weight,review,Weight is invariant,1,>1 distinct value,24310,,\n",
            encoding="utf-8",
        )
        consolidated = pipeline_report.consolidate_findings({
            "step5": {"status": "completed", "execution_failed": False, "advance": True,
                      "outputs": {"findings_csv": str(findings)}},
        })
        self.assertEqual(1, len(consolidated))
        self.assertEqual("review", consolidated[0]["native_severity"])
        self.assertEqual(3, consolidated[0]["priority"])
        self.assertEqual(24310, consolidated[0]["denominator"])


class BindingThroughTheRunnerTests(unittest.TestCase):
    """The binding mismatch must land as a finalized packet at exit 2, not a traceback."""

    def test_a_contradicted_step2_decision_fails_step3_and_blocks_the_rest(self) -> None:
        block_network(self)
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = support.reviewed_survey(base)
            spec = support.run_spec(base, require_in_program=support.PROGRAM_EVIDENCE)
            args = arguments(root, support.stata_command(base, spec), base)
            run_pipeline.run(args)
            task = support.pending_task(root)
            support.answer(task, support.step3_response(
                task, blocks=support.real_blocks({"icls_v": 'gen icls_v = "ICLS-13"'}),
            ))

            summary, exit_code = run_pipeline.run(args)

            self.assertEqual(exit_code, 2)
            assert summary is not None
            step3 = summary["stages"]["step3"]
            self.assertFalse(step3["execution_failed"])
            self.assertEqual(step3["outcome"]["class"], "semantic")
            self.assertEqual(step3["outcome"]["reason_code"], "decision_binding_mismatch")
            self.assertIn("ICLS-19", step3["message"])
            self.assertIn("ICLS-13", step3["message"])
            self.assertEqual(summary["stages"]["step6"]["status"], "blocked_by_prior_failure")
            self.assertFalse((root / "Data" / "Harmonized").exists(),
                             "the mismatch must be caught before anything is executed")


if __name__ == "__main__":
    unittest.main()


class VocabularyRegistryTests(unittest.TestCase):
    """One registry, no private copies.

    ``stages.BINDING_VOCABULARY`` was a literal sourced partly from
    ``gld_schema_seed.yaml`` and partly from the lstatus subskill's ``VALID_ICLS``. That
    subskill's set legitimately contains ``mixed`` and ``unclear`` -- a Step 2 sidecar may
    say "the human did not resolve this", a shipped dataset may not -- so any consumer that
    copies it wholesale lets ``mixed`` ship. The registry at ``gld-schema/vocabularies.json``
    separates the two layers and this test is what keeps the pipeline honest to it.

    Agent A's Step 3 dataset gate reads the same registry and cites this test rather than
    duplicating it: two tests asserting the same equality would drift as readily as two
    literals.
    """

    def setUp(self) -> None:
        self.registry = load_json(pipeline_stages.VOCABULARIES_PATH)["vocabularies"]

    def test_the_binding_vocabulary_is_the_registry_and_not_a_copy_of_it(self) -> None:
        self.assertEqual(
            sorted(pipeline_stages.BINDING_VOCABULARY),
            sorted(pipeline_stages.BOUND_VOCABULARY_TARGETS),
        )
        for target, produced in pipeline_stages.BINDING_VOCABULARY.items():
            with self.subTest(target=target):
                self.assertEqual(
                    produced,
                    tuple(sorted(self.registry[target]["shippable"], key=len, reverse=True)),
                )

    def test_no_decision_only_value_is_reachable_from_the_binding_vocabulary(self) -> None:
        """The headline property. ``mixed`` and ``unclear`` must never be bindable."""
        for target, produced in pipeline_stages.BINDING_VOCABULARY.items():
            for value in self.registry[target]["decision_only"]:
                with self.subTest(target=target, value=value):
                    self.assertNotIn(value, produced)
        self.assertNotIn("mixed", pipeline_stages.BINDING_VOCABULARY["icls_v"])
        self.assertNotIn("unclear", pipeline_stages.BINDING_VOCABULARY["icls_v"])

    def test_editing_the_registry_moves_the_pipeline(self) -> None:
        """The anti-drift proof: if a literal were still in ``stages.py`` this would fail."""
        with tempfile.TemporaryDirectory() as directory:
            edited = Path(directory) / "vocabularies.json"
            payload = load_json(pipeline_stages.VOCABULARIES_PATH)
            payload["vocabularies"]["icls_v"]["shippable"] = ["ICLS-13", "ICLS-19", "ICLS-21"]
            write_json(edited, payload)

            rebuilt = pipeline_stages._load_binding_vocabulary(edited)

        self.assertIn("ICLS-21", rebuilt["icls_v"])
        self.assertNotIn("ICLS-21", pipeline_stages.BINDING_VOCABULARY["icls_v"])

    def test_longest_token_first_survives_the_rebuild(self) -> None:
        """``isic_3`` would swallow ``isic_3.1``: ``.`` satisfies the trailing lookahead."""
        isic = pipeline_stages.BINDING_VOCABULARY["isic_version"]
        self.assertLess(isic.index("isic_3.1"), isic.index("isic_3"))
        self.assertEqual(
            pipeline_stages._tokens_in('gen isic_version = "isic_3.1"', isic), {"isic_3.1"},
        )

    def test_an_unreadable_registry_is_loud_and_never_falls_back_to_a_literal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            absent = Path(directory) / "vocabularies.json"
            with self.assertRaises(RuntimeError) as raised:
                pipeline_stages._load_binding_vocabulary(absent)
            self.assertIn(str(absent), str(raised.exception))

            absent.write_text("{}", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                pipeline_stages._load_binding_vocabulary(absent)


class StaleLogThroughTheRunnerTests(unittest.TestCase):
    """The gate is only as good as the log it reads, and a log outlives the run.

    A wrapper that writes its log somewhere other than the default left the pre-run
    archival clearing one path while the gate read another. The gate then read a
    *previous* run's clean log and passed a run that produced no log at all -- a
    confident-looking success on top of a harmonization nobody verified.
    """

    def setUp(self) -> None:
        block_network(self)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.root = support.reviewed_survey(self.base)
        self.spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        self.backups = self.root / "Work" / "3 - Harmonization" / "Execution Backups"

    def _command(self, **extra: object) -> Path:
        command = support.stata_command(self.base, self.spec)
        write_json(command, {**load_json(command), **extra})
        return command

    def _answered_run(self, command: Path) -> tuple[dict | None, int]:
        args = arguments(self.root, command, self.base)
        run_pipeline.run(args)
        task = support.pending_task(self.root)
        support.answer(task, support.step3_response(task))
        return run_pipeline.run(args)

    def test_a_stale_clean_log_cannot_satisfy_the_gate_for_a_run_that_wrote_none(self) -> None:
        """The trap. The stand-in writes its log at the default location; the spec declares
        a different one, so this run genuinely produces no log where the gate looks. A
        clean log planted there by a previous run must not rescue it."""
        stale = self.root / "Logs" / "run.log"
        stale.parent.mkdir(parents=True, exist_ok=True)
        stale.write_text(
            ". do program\n. a previous run that really did finish\n\nend of do-file\n",
            encoding="utf-8",
        )

        summary, exit_code = self._answered_run(self._command(log_path="{survey_root}/Logs/run.log"))

        self.assertEqual(exit_code, 2)
        assert summary is not None
        step3 = summary["stages"]["step3"]
        self.assertEqual(step3["outcome"]["class"], "execution")
        self.assertEqual(step3["outcome"]["reason_code"], "stata_log_missing")
        self.assertTrue(step3["execution_failed"])
        self.assertIn("Logs/run.log", step3["message"])
        self.assertFalse(stale.exists(), "the stale log must have been archived out of the way")
        archived = list(self.backups.glob("run.pre_step3.*.log"))
        self.assertEqual(len(archived), 1, "archived, not deleted -- the evidence is kept")
        self.assertIn("a previous run", archived[0].read_text(encoding="utf-8"))

    def test_a_normal_runs_own_log_is_archived_and_re_created(self) -> None:
        """The paired false-block test: clearing the stale log must not break the ordinary
        case, where the executor writes its log exactly where the gate reads it."""
        live = self.root / f"{self.root.name}_ALL.log"
        live.write_text(". do program\n. last week's run\n\nend of do-file\n", encoding="utf-8")

        self._answered_run(self._command())

        step3 = state_of(self.root)["stages"]["step3"]
        self.assertEqual(step3["status"], "completed", step3.get("message", ""))
        self.assertTrue(live.is_file(), "the run wrote its own log where the gate reads it")
        text = live.read_text(encoding="utf-8")
        self.assertIn("end of do-file", text)
        self.assertNotIn("last week's run", text, "the fresh log is not the stale one")
        archived = list(self.backups.glob(f"{live.stem}.pre_step3.*.log"))
        self.assertEqual(len(archived), 1)
        self.assertIn("last week's run", archived[0].read_text(encoding="utf-8"))


class EngineDeclarationThroughTheRunnerTests(unittest.TestCase):
    """``engine`` is the one sanctioned way past the log gate, and it is never quiet."""

    def setUp(self) -> None:
        block_network(self)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.root = support.reviewed_survey(self.base)

    def _command(self, spec: Path, **extra: object) -> Path:
        command = support.stata_command(self.base, spec)
        write_json(command, {**load_json(command), **extra})
        return command

    def test_declaring_a_non_stata_engine_is_the_kill_switch_and_it_is_reported(self) -> None:
        """A run whose log carries ``r(111)`` completes Step 3 once the spec declares the
        executor is not Stata -- and stderr says so, so the bypass is in the record."""
        spec = support.run_spec(
            self.base, log="error", exit_code=0, require_in_program=support.PROGRAM_EVIDENCE,
        )
        args = arguments(self.root, self._command(spec, engine="other"), self.base)
        run_pipeline.run(args)
        task = support.pending_task(self.root)
        support.answer(task, support.step3_response(task))

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            run_pipeline.run(args)

        step3 = state_of(self.root)["stages"]["step3"]
        self.assertEqual(step3["status"], "completed", step3.get("message", ""))
        self.assertIn("STATA LOG GATE SKIPPED", stderr.getvalue())
        self.assertIn("other", stderr.getvalue())

    def test_a_misspelled_engine_is_rejected_rather_than_read_as_not_stata(self) -> None:
        """The value set is closed on purpose. If ``engine`` were a free string, ``stata17``
        would not equal ``stata`` and would silently disable the gate -- a typo would be a
        bypass. It is an environment fault instead, and nothing is judged about the data."""
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        args = arguments(self.root, self._command(spec, engine="stata17"), self.base)
        run_pipeline.run(args)
        task = support.pending_task(self.root)
        support.answer(task, support.step3_response(task))

        summary, exit_code = run_pipeline.run(args)

        self.assertIsNone(summary, "an environment fault must not finalize a packet")
        self.assertEqual(exit_code, 4)
        step3 = state_of(self.root)["stages"]["step3"]
        self.assertEqual(step3["outcome"]["class"], "environment")
        self.assertFalse(step3["execution_failed"])
        self.assertIn("engine", step3["message"])
