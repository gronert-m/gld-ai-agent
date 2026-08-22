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

        It was ``@unittest.expectedFailure`` (TASKS.md T16) and now passes. Read the
        reason carefully, because T16 IS STILL OPEN: ``validate_mapping.py`` still skips
        the derivation check when ``sources`` is empty, so Step 3 still ACCEPTS this
        mapping and still reports ``completed``. What stops the run is downstream --
        Wave 1's Step 5 survey-weight guard. A mapping that builds nothing from nothing
        produces a dataset with no ``weight`` column, ``survey_weight_usable`` opts in to
        the content-block channel, ``advance_to_step_6`` is cleared with
        ``execution_failed`` false, and Step 6 is blocked. Exit 2.

        So the assertion below is now true, and it is true for a legitimate reason: an
        empty harmonization no longer passes all six steps. Do not read this as T16 being
        closed. When T16 lands, the stop should move earlier -- to Step 3, with
        ``mapping_rejected`` -- and this test should keep passing for the better reason.

        W2-J extends this test rather than replacing it. This scenario is the pipeline's
        one live example of a content block that is NOT an execution failure, so it is
        where the decoupling is proven: the run must still exit 2, and the packet and the
        rendered report must stop calling it an execution failure.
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

        self.assertNotEqual(exit_code, 0, "an empty harmonization must not pass all six steps")
        # Pin WHERE it stops, so a future change that moves the stop is visible rather
        # than silently absorbed by a bare "not zero".
        assert summary is not None
        step5 = summary["stages"]["step5"]
        self.assertEqual(step5["status"], "completed_with_findings")
        self.assertFalse(step5["execution_failed"], "a content block is not an execution fault")
        self.assertEqual(summary["stages"]["step6"]["status"], "blocked_by_prior_failure")

        # W2-J core proof. The stop is unchanged; the story the packet tells is not.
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
