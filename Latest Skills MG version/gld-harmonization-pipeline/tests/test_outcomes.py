"""The failure paths: the outcome taxonomy, the Stata log gate, the Step 5 verdict,
and the binding of Step 3 to the decisions a human approved in Step 2.

TASKS.md T11 is the reason this file exists. The suite it joins tested the happy path of
an empty harmonization and nothing else: no test reached ``_validate_stata_log``, no test
made the runner classify a malformed response, and no test asked what happens when a
Step 5 summary fails its own schema. Every test here asserts a behaviour the pipeline
contract promises and that nothing was checking.
"""

from __future__ import annotations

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

    @unittest.expectedFailure
    def test_a_packet_with_only_a_semantic_failure_should_not_claim_an_execution_failure(self) -> None:
        """KNOWN GAP, pre-existing at ``report.py:542``. The packet-level flag is
        ``any stage execution_failed OR any stage blocked_by_prior_failure``, so a purely
        semantic Step 3 failure -- a mapping the validator rejected -- prints
        "Execution failure: yes" on the reviewer's report even though nothing failed to
        execute. The stage-level flag is correct; only the roll-up is not. Expected to
        fail until the roll-up honours the taxonomy.
        """
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        variables = support.real_mapping_variables()
        variables.append({
            "target": "not_a_gld_variable", "block": "8. Labour", "sources": ["p_act"],
            "universe": "whole sample", "confidence": "high",
        })

        summary, _ = self._run_to_completion(spec, response={"variables": variables})

        assert summary is not None
        self.assertFalse(summary["execution_failed"])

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
    argv[0], and the gate returns early unless argv[0] is named for Stata."""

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

    @unittest.expectedFailure
    def test_the_gate_must_not_depend_on_what_argv0_is_called(self) -> None:
        """KNOWN GAP, TASKS.md T12. ``stages.py:169`` returns early unless ``"stata"``
        appears in ``Path(argv[0]).name``, so a wrapper named anything else disables all
        log checking silently. This test asserts the behaviour the contract wants; it is
        expected to fail until T12 lands, and will report an unexpected success -- and so
        force its own removal -- the moment it does.
        """
        self._write_log(". do program\nr(111);\n\nend of do-file\n")
        with self.assertRaises(PipelineError):
            pipeline_stages._validate_stata_log(
                [sys.executable, "-c", "pass"], self.root, self.production,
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
        loaded = self._summary({
            "schema_version": "gld-single-year-validation-output-1.0",
            "status": "completed", "advance_to_step_6": True, "execution_failed": False,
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
