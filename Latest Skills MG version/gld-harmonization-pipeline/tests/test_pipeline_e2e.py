"""Steps 3 to 6 end to end, on a real harmonization.

CONTRACT CHANGE, deliberate (TASKS.md T11). The test this file replaces submitted
``"sources": []`` for every target and ``"blocks": []`` -- a mapping in which nothing is
built from anything and no Stata code exists -- and then asserted exit 0. The most
thorough test in the repository certified that a completely empty harmonization passes
all six steps. It also pinned itself to Python 3.13, so on the 3.12 interpreter the repo
actually runs it failed at its first line and never executed the pipeline at all.

What replaces it submits a small but real payload: raw variables behind the targets, a
recode table carrying the template's own canonical labels, Stata blocks the executor
refuses to run unless it finds them in the promoted program, and a harmonized dataset
whose industry and occupation categories are only correct under the ISIC and ISCO
versions a human approved in Step 2. An empty mapping is now asserted to be REJECTED.
"""

from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

import support
from support import arguments, block_network, load_json

import run_pipeline  # noqa: E402
from validate_pipeline_output import validate_packet  # noqa: E402

PINNED_TEMPLATE_SHA256 = "62ed702a6b7bfb278768cf26326aa24daf300ed95c2f6a606ec7da7660bbdc26"


class RealHarmonizationEndToEndTests(unittest.TestCase):
    def setUp(self) -> None:
        block_network(self)
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)

    def test_the_pinned_template_is_the_one_the_fixtures_were_built_against(self) -> None:
        normalized = support.TEMPLATE.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        self.assertEqual(hashlib.sha256(normalized.encode("utf-8")).hexdigest(), PINNED_TEMPLATE_SHA256)
        self.assertGreaterEqual(sys.version_info[:2], run_pipeline.MINIMUM_PYTHON)

    def test_a_real_harmonization_completes_steps_3_to_6(self) -> None:
        root = support.reviewed_survey(self.base, questionnaire=True)
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        command = support.stata_command(self.base, spec)
        args = arguments(root, command, self.base)

        summary, first_exit = run_pipeline.run(args)
        self.assertIsNone(summary)
        self.assertEqual(first_exit, 3, "the run must pause for the Step 3 response")
        task = support.pending_task(root)
        self.assertIn(
            support.TEMPLATE.resolve(), {Path(item["path"]) for item in task["inputs"]},
            "the template that decides tag structure must be pinned into the packet",
        )
        support.answer(task, support.step3_response(task))

        summary, second_exit = run_pipeline.run(args)

        self.assertEqual(second_exit, 0)
        assert summary is not None
        self.assertFalse(summary["execution_failed"])
        # W2-J clean proof: a correct survey trips neither boolean and still exits 0.
        self.assertFalse(summary["content_rejected"])
        validate_packet(Path(summary["outputs"]["summary_json"]))
        self.assertTrue(Path(summary["outputs"]["report_md"]).is_file())
        self.assertTrue(Path(summary["outputs"]["workbook"]).is_file())

        stages = summary["stages"]
        self.assertEqual(stages["step3"]["status"], "completed")
        self.assertEqual(stages["step4"]["status"], "not_applicable")
        self.assertTrue(stages["step5"]["advance_to_step_6"])
        self.assertIn(stages["step5"]["status"], {"completed", "completed_with_findings"})
        self.assertFalse(stages["step6"]["execution_failed"])

        # Step 3 shipped exactly the decisions a human approved in Step 2.
        binding = stages["step3"]["decision_binding"]
        self.assertEqual(binding["unbound"], [])
        self.assertEqual({check["verdict"] for check in binding["checks"]}, {"agree"})
        self.assertEqual(binding["approved"]["isic_version"], "isic_4")

        # The harmonization reached Stata as code, not as an empty template.
        production = Path(stages["step3"]["outputs"]["production_program"])
        program = production.read_text(encoding="utf-8")
        for line in support.PROGRAM_EVIDENCE:
            self.assertIn(line, program)

        # The log gate ran on a real log, because argv[0] is named for Stata.
        argv = load_json(command)["argv"]
        self.assertIn("stata", Path(argv[0]).name.casefold())
        self.assertTrue((root / f"{production.stem}.log").is_file())

        # The semantic gate judged the shipped dataset against the APPROVED ISIC version.
        gate = load_json(Path(stages["step3"]["outputs"]["semantic_gate"]))
        self.assertEqual(gate["status"], "passed")
        self.assertEqual(gate["classifications"]["isic"]["version"], "isic_4")
        self.assertEqual(gate["classifications"]["isic"]["source"], "argument",
                         "the version must come from the approved decision, not be guessed")
        industry = next(check for check in gate["checks"] if check["check"] == "industry_consistency")
        self.assertEqual(industry["status"], "passed")
        self.assertGreater(industry["evaluated"], 0, "the gate must have had rows to judge")

        # W2-G / W2-F, read off the artifact the shipped run wrote rather than a re-run of
        # the validator. THE FALSE-BLOCK PROOF: the six pairs below are the exact rejections
        # the un-narrowed guard would have produced against this CORRECT mapping. They are
        # named one by one so a future widening of the guard fails here instead of in
        # production.
        record = load_json(
            root / "Work" / "3 - Harmonization" / f"{support.PREFIX}_Mapping_Validation.json"
        )
        derivations = {item["target"]: item for item in record["derivations"]}
        for target in ("industrycat10_2", "industrycat10_year", "industrycat10_2_year",
                       "occup_2", "occup_year", "occup_2_year"):
            self.assertEqual(derivations[target]["status"], "not_applicable", target)
            self.assertIn("neither", derivations[target]["reason"], target)
        for target in ("industrycat10", "occup"):
            self.assertEqual(derivations[target]["status"], "passed", target)

        coverage = {item["target"]: item for item in record["value_coverage"]}
        self.assertEqual(
            [name for name, item in coverage.items() if item["status"] == "passed"],
            ["urban", "male", "lstatus"],
            "C3: without value_labels in the source schema this check was inert on the one "
            "end-to-end run in the repo",
        )
        for target in ("industrycat10", "occup"):
            self.assertEqual(coverage[target]["status"], "not_applicable", target)

        # C3: the Step 5 N-conservation check has a source count to reconcile against.
        checks = pd.read_csv(Path(stages["step5"]["outputs"]["checks_csv"]))
        conservation = checks.loc[checks["check_id"] == "source_n_conservation"].iloc[0]
        self.assertEqual(conservation["status"], "passed")

        frame = pd.read_stata(Path(stages["step3"]["outputs"]["harmonized_data"]), convert_categoricals=False)
        manufacturing = frame[frame["industrycat_isic"] == "1010"]
        self.assertFalse(manufacturing.empty)
        self.assertEqual(set(manufacturing["industrycat10"]), {3},
                         "ISIC Rev.4 division 10 is Manufacturing; the Rev.3 bands would demand 2")
        self.assertEqual(set(frame.loc[frame["occup_isco"] == "2211", "occup"]), {2})

    def test_an_empty_mapping_is_rejected(self) -> None:
        """A mapping with no variables cannot name the weight variable a human approved,
        and cannot satisfy --require-complete. Either way the run must not advance."""
        root = support.reviewed_survey(self.base)
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        args = arguments(root, support.stata_command(self.base, spec), self.base)
        run_pipeline.run(args)
        task = support.pending_task(root)
        support.answer(task, support.step3_response(task, variables=[], blocks=[]))

        summary, exit_code = run_pipeline.run(args)

        self.assertEqual(exit_code, 2)
        assert summary is not None
        step3 = summary["stages"]["step3"]
        self.assertEqual(step3["status"], "failed")
        self.assertEqual(step3["outcome"]["class"], "semantic")
        self.assertEqual(step3["outcome"]["reason_code"], "decision_binding_mismatch")
        self.assertIn("hhwgt", step3["message"])
        for step in ("step4", "step5", "step6"):
            self.assertEqual(summary["stages"][step]["status"], "blocked_by_prior_failure")
        self.assertFalse((root / "Data" / "Harmonized").exists())

    def test_an_empty_mapping_is_rejected_by_the_validator_when_step2_bound_nothing(self) -> None:
        """With every Step 2 family unresolved there is nothing to bind against, so this
        is the mapping validator's verdict alone: an empty mapping is incomplete."""
        decisions = support.approved_decisions(
            icls=None, isic=None, isco=None, education="none", weight_variable=None,
        )
        root = support.reviewed_survey(self.base, decisions=decisions)
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        args = arguments(root, support.stata_command(self.base, spec), self.base)
        run_pipeline.run(args)
        task = support.pending_task(root)
        support.answer(task, support.step3_response(task, variables=[], blocks=[]))

        summary, exit_code = run_pipeline.run(args)

        self.assertEqual(exit_code, 2)
        assert summary is not None
        step3 = summary["stages"]["step3"]
        self.assertEqual(step3["outcome"]["reason_code"], "mapping_rejected")
        self.assertIn("mapping is incomplete for agent-owned GLD targets", step3["message"])
        self.assertFalse((root / "Data" / "Harmonized").exists())

    def test_a_mapping_with_no_sources_and_no_blocks_is_rejected(self) -> None:
        """This is exactly the payload the replaced e2e asserted exit 0 for: every
        agent-owned target declared, ``sources: []`` on all of them, and no Stata blocks
        at all.

        DECLARED CONTRACT CHANGE, W2-G. **The assertions below changed, and the change is
        the point.** Until now this run reached Step 5 and was stopped there by Wave 1's
        survey-weight guard, because ``validate_mapping.py`` skipped the derivation check
        whenever ``sources`` was empty and so ACCEPTED a mapping that builds nothing from
        anything. TASKS.md T16 is now closed: the stop has moved to Step 3, with
        ``mapping_rejected``, which is where the plan always said it belonged.

        What moved it is not the per-pair guard. Measured against both fixtures, rejecting
        a child whose parent is also unbuilt would reject the repo's own CORRECT mapping on
        six pairs, so that shape is still skipped. What this mapping fails is the guard one
        level up: no row anywhere names a source, so every derivation consistency check
        skipped for want of a populated parent, and a harmonization that builds nothing from
        anything is not a harmonization.

        The Step 5 content-block proof this test used to carry has NOT been deleted. It was
        the pipeline's only end-to-end evidence that a content block is not an execution
        failure, and losing it would have been the real cost of closing T16. It now lives in
        ``test_a_content_block_is_not_an_execution_failure`` below, on a fixture that is
        real in every respect except the one being tested.
        """
        decisions = support.approved_decisions(
            icls=None, isic=None, isco=None, education="none", weight_variable=None,
        )
        root = support.reviewed_survey(self.base, decisions=decisions)
        spec = support.run_spec(self.base, columns={"age": [15, 24, 39, 64]})
        args = arguments(root, support.stata_command(self.base, spec), self.base)
        run_pipeline.run(args)
        task = support.pending_task(root)
        support.answer(task, support.step3_response(
            task, variables=support.empty_mapping_variables(), blocks=[],
        ))

        summary, exit_code = run_pipeline.run(args)

        self.assertEqual(exit_code, 2, "an empty harmonization must not pass all six steps")
        # Pin WHERE it stops, so a future change that moves the stop is visible rather
        # than silently absorbed by a bare "not zero".
        assert summary is not None
        step3 = summary["stages"]["step3"]
        self.assertEqual(step3["status"], "failed")
        self.assertEqual(step3["outcome"]["class"], "semantic")
        self.assertEqual(step3["outcome"]["reason_code"], "mapping_rejected")
        self.assertIn("no variable in this mapping is built from any source", step3["message"])
        for step in ("step4", "step5", "step6"):
            self.assertEqual(summary["stages"][step]["status"], "blocked_by_prior_failure")
        self.assertFalse(
            (root / "Data" / "Harmonized").exists(),
            "nothing may be written for a mapping that was rejected before execution",
        )

    def test_a_derived_target_built_from_nothing_beside_a_populated_parent_is_rejected(self) -> None:
        """W2-G's per-pair guard, on the real fixture with one row changed.

        The mapping says the survey codes four-digit ISIC and, in the very next row, that
        nothing builds the one-digit grouping derived from it. No fixture in the repo had
        that shape, which is why the guard was unproven until this test existed."""
        root = support.reviewed_survey(self.base)
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        args = arguments(root, support.stata_command(self.base, spec), self.base)
        run_pipeline.run(args)
        task = support.pending_task(root)
        support.answer(task, support.step3_response(task, variables=support.real_mapping_variables(
            {"industrycat10": {"sources": [], "value_map": []}},
        )))

        summary, exit_code = run_pipeline.run(args)

        self.assertEqual(exit_code, 2)
        assert summary is not None
        step3 = summary["stages"]["step3"]
        self.assertEqual(step3["outcome"]["class"], "semantic")
        self.assertEqual(step3["outcome"]["reason_code"], "mapping_rejected")
        self.assertIn("industrycat10 declares no sources", step3["message"])
        self.assertIn("industrycat_isic", step3["message"])
        self.assertFalse((root / "Data" / "Harmonized").exists())

    def test_a_raw_code_the_mapping_forgot_is_rejected(self) -> None:
        """W2-F, through the seam Step 3 actually uses. ``p_act`` records three raw codes
        in the Step 1 source-data schema; this mapping recodes two of them, so the third
        would become missing data with nothing anywhere saying so."""
        root = support.reviewed_survey(self.base)
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        args = arguments(root, support.stata_command(self.base, spec), self.base)
        run_pipeline.run(args)
        task = support.pending_task(root)
        forgetful = support.REAL_ROWS["lstatus"]["value_map"][:2]
        support.answer(task, support.step3_response(task, variables=support.real_mapping_variables(
            {"lstatus": {"value_map": forgetful}},
        )))

        summary, exit_code = run_pipeline.run(args)

        self.assertEqual(exit_code, 2)
        assert summary is not None
        step3 = summary["stages"]["step3"]
        self.assertEqual(step3["outcome"]["reason_code"], "mapping_rejected")
        self.assertIn("lstatus does not account for every raw value", step3["message"])
        self.assertIn("p_act", step3["message"])
        self.assertIn("Neither", step3["message"])

    def test_the_same_forgotten_code_listed_in_unmapped_raw_values_is_accepted(self) -> None:
        """The escape hatch, end to end, and the entire reason rejecting is defensible
        here: a truthful author can always satisfy the check without inventing a recode.
        The code is reported rather than silently dropped, and the run completes."""
        root = support.reviewed_survey(self.base, questionnaire=True)
        spec = support.run_spec(self.base, require_in_program=support.PROGRAM_EVIDENCE)
        args = arguments(root, support.stata_command(self.base, spec), self.base)
        run_pipeline.run(args)
        task = support.pending_task(root)
        support.answer(task, support.step3_response(task, variables=support.real_mapping_variables(
            {"lstatus": {
                "value_map": support.REAL_ROWS["lstatus"]["value_map"][:2],
                "unmapped_raw_values": [3],
            }},
        )))

        summary, exit_code = run_pipeline.run(args)

        self.assertEqual(exit_code, 0, "an accounted-for raw code must not stop the run")
        assert summary is not None
        self.assertEqual(summary["stages"]["step3"]["status"], "completed")

    def test_a_content_block_is_not_an_execution_failure(self) -> None:
        """W2-J's end-to-end proof, re-homed.

        This proof used to ride on the empty mapping, which reached Step 5 only because
        Step 3 accepted a harmonization that builds nothing from anything. W2-G now stops
        that at Step 3, so the evidence was moved here rather than lost.

        Everything about this run is real -- real sources, real recode tables, real Stata
        blocks, a dataset the Step 3 semantic gate judges on its merits -- except that the
        survey weight never reached the harmonized file. ``survey_weight_usable`` opts in to
        Wave 1's content-block channel, clears ``advance_to_step_6`` with
        ``execution_failed`` false, and Step 6 is blocked. Exit 2. It is a better fixture
        than the one it replaces: the content block is now the ONLY thing wrong with the
        run, so nothing else can be quietly doing the blocking."""
        root = support.reviewed_survey(self.base, questionnaire=True)
        spec = support.run_spec(
            self.base, columns=support.weightless_columns(),
            require_in_program=support.PROGRAM_EVIDENCE,
        )
        args = arguments(root, support.stata_command(self.base, spec), self.base)
        run_pipeline.run(args)
        task = support.pending_task(root)
        support.answer(task, support.step3_response(task))

        summary, exit_code = run_pipeline.run(args)

        assert summary is not None
        self.assertEqual(summary["stages"]["step3"]["status"], "completed",
                         "the mapping is correct; only the shipped data is short a column")
        step5 = summary["stages"]["step5"]
        self.assertEqual(step5["status"], "completed_with_findings")
        self.assertFalse(step5["execution_failed"], "a content block is not an execution fault")
        self.assertFalse(step5["advance_to_step_6"])
        self.assertIn("survey_weight_usable", step5["content_blocking_checks"])
        self.assertEqual(summary["stages"]["step6"]["status"], "blocked_by_prior_failure")

        # W2-J core proof. The run stops; the story the packet tells is not a crash.
        self.assertEqual(exit_code, 2, "a content block must still block, not merely 'not zero'")
        self.assertFalse(summary["execution_failed"], "the packet must stop claiming a crash")
        self.assertTrue(summary["content_rejected"])
        self.assertEqual(summary["status"], "completed_with_findings")
        validate_packet(Path(summary["outputs"]["summary_json"]))
        report = Path(summary["outputs"]["report_md"]).read_text(encoding="utf-8")
        self.assertIn("- Execution failure: `no`", report)
        self.assertIn("- Content rejected: `yes`", report)


if __name__ == "__main__":
    unittest.main()
