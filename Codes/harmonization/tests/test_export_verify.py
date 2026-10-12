"""Value and publication checks on invented export data; no model calls."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import pandas as pd
import pyreadstat

import export_verify as verify


class ExportFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.survey = Path(self.tmp.name) / "TST_2026_LFS"
        self.raw = self.survey / "Raw" / "Data" / "Stata"
        self.work = self.survey / "Work" / "export"
        self.raw.mkdir(parents=True)
        self.work.mkdir(parents=True)
        self.data = pd.DataFrame({"id": [2., 1., 3.], "age": [20., 30., float("nan")]})
        pyreadstat.write_dta(self.data, str(self.raw / "persons.dta"))
        self.approved = self.work / "approved.dta"
        self.approved.write_bytes((self.raw / "persons.dta").read_bytes())
        text = "\n".join([
            "clear", "set more off", f'local path_in_stata "{self.raw.as_posix()}"',
            f'local path_output "{(self.survey / "ActualOutput").as_posix()}"',
            'local out_file "final.dta"', 'use "`path_in_stata\'/persons.dta", clear',
            verify.ASSEMBLY_END, "clonevar raw_age = age", "drop age",
            "generate float age = raw_age + 0.1", "sort id", verify.FINAL_KEEP,
            "    keep id age raw_age", "compress", verify.FINAL_SAVE,
            'save "`path_output\'/`out_file\'", replace', ""])
        candidate = self.work / "TST.do"
        candidate.write_text(text)
        manifest = self.work / "export.json"
        manifest.write_text(json.dumps({"candidate_sha256": verify._sha(candidate),
                                        "dataset_sha256": verify._sha(self.approved)}))
        self.result = SimpleNamespace(
            path=candidate, manifest_path=manifest, survey=self.survey,
            dataset_path=self.approved, records=(), included=("age",),
            aliases={"raw_age": "age"}, row_key=("id",),
            status="ready_for_verification", programs_path=self.survey / "Programs" / "TST.do",
            plan={"master": "persons.dta", "steps": []})
        self.expected = {"age": [20.1, 30.1, None]}

    def finish(self, *, changed=False):
        assembled = self.work / "assembly.dta"
        assembled.write_bytes(self.approved.read_bytes())
        final = self.work / "final.dta"
        values = pd.DataFrame({"id": [1., 2., 3.], "age": [30.1, 999. if changed else 20.1, float("nan")],
                               "raw_age": [30., 20., float("nan")],
                               verify.ROW_TOKEN: [2., 1., 3.], "_gld_export_k0": [1., 2., 3.]})
        values.to_stata(final, write_index=False, version=118)
        with mock.patch.object(verify, "_run", side_effect=[assembled, final]), \
                mock.patch.dict(sys.modules, {"export_do": SimpleNamespace(replay_export=lambda result: self.expected)}):
            return verify.verify_export(self.result, stata_exe=sys.executable)


class TestValues(ExportFixture):
    def test_rows_align_by_keys_after_sort_and_alias_is_checked(self):
        report = self.finish()
        self.assertEqual("passed", report["status"], report)
        self.assertEqual(3, report["rows"])
        self.assertEqual(1, report["aliases_compared"])

    def test_equal_counts_with_changed_value_fail_without_exposing_value(self):
        report = self.finish(changed=True)
        self.assertEqual("failed", report["status"])
        self.assertIn("age", report["reason"])
        self.assertNotIn("999", json.dumps(report))

    def test_missing_and_nonunique_keys_never_fall_back_to_row_position(self):
        for keys in ((), ("absent",), ("age",)):
            frame = pd.DataFrame({"id": [1, 2], "age": [20, 20]})
            with self.subTest(keys=keys), self.assertRaises(verify.ExportVerificationError):
                verify._align(frame, frame, keys)

    def test_equal_counts_with_changed_assembly_value_fail(self):
        frame, meta = verify._read(self.approved)
        changed = frame.copy()
        changed.loc[0, "age"] = 999
        with self.assertRaisesRegex(verify.ExportVerificationError, "column age"):
            verify._compare_assembly(frame, changed, meta, meta, ("id",))

    def test_float_storage_rounding_is_accepted_but_not_nearby_wrong_value(self):
        self.assertTrue(verify._same_result(20.1, 20.100000381469727, "float"))
        self.assertFalse(verify._same_result(20.1, 20.1001, "float"))
        self.assertTrue(verify._same_result(None, float("nan"), "double"))
        self.assertTrue(verify._same_result(None, "", "string"))
        self.assertFalse(verify._same_result(" ", "", "string"))
        self.assertFalse(verify._same_result(1, "1", "string"))

    def test_all_missing_variable_removed_by_template_is_allowed(self):
        actual = pd.DataFrame({verify.ROW_TOKEN: [1], "_gld_export_k0": [1]})
        approved = pd.DataFrame({"id": [1]})
        meta = SimpleNamespace(readstat_variable_types={})
        verify._compare_final({"age": [None]}, actual, meta, approved, ("id",), {})
        with self.assertRaises(verify.ExportVerificationError):
            verify._compare_final({"age": [20]}, actual, meta, approved, ("id",), {})

    def test_alias_reads_approved_overlay_and_all_missing_alias_may_be_dropped(self):
        record = SimpleNamespace(inputs=("age",), proposal={"preserve_and_compare": {
            "preserved_names": [{"name": "raw_age", "source_id": "age"}]}})
        self.result.records = (record,)
        alias = verify._alias_values(self.result, {"age": [10., 11., None]}, self.data)
        self.assertEqual([10., 11., None], alias["raw_age"])
        actual = pd.DataFrame({verify.ROW_TOKEN: [1], "_gld_export_k0": [1]})
        approved = pd.DataFrame({"id": [1], "age": [float("nan")]})
        verify._compare_final({}, actual, SimpleNamespace(readstat_variable_types={}),
                              approved, ("id",), {"raw_age": "age"})

    def test_missing_stata_is_unavailable_and_runs_nothing(self):
        with mock.patch.object(verify, "_run") as run:
            report = verify.verify_export(self.result, stata_exe="/nonexistent/stata")
        self.assertEqual("unavailable", report["status"], report)
        run.assert_not_called()

    def test_candidate_mutation_refuses_before_running(self):
        with self.result.path.open("a") as stream:
            stream.write("drop age\n")
        with mock.patch.object(verify, "_run") as run:
            report = verify.verify_export(self.result, stata_exe=sys.executable)
        self.assertEqual("failed", report["status"])
        run.assert_not_called()

    def test_control_changed_since_generation_refuses_before_running(self):
        pointer = self.work / "current.json"
        self.result.control_paths = (pointer,)
        manifest = json.loads(self.result.manifest_path.read_text())
        manifest["control_sha256"] = {str(pointer): "absent"}
        self.result.manifest_path.write_text(json.dumps(manifest))
        pointer.write_text('{"attempt":"new"}')
        with mock.patch.object(verify, "_run") as run:
            report = verify.verify_export(self.result, stata_exe=sys.executable)
        self.assertEqual("failed", report["status"])
        self.assertIn("selection input changed", report["reason"])
        run.assert_not_called()

    def test_validation_changes_only_generated_save_and_keep(self):
        text = self.result.path.read_text()
        prefix, final = verify._validation_code(text, ("id",))
        self.assertNotIn("generate float age", prefix)
        self.assertNotIn('save "`path_output', final)
        self.assertIn("keep id age raw_age " + verify.ROW_TOKEN, final)
        self.assertIn("clonevar _gld_export_k0 = id", final)
        self.assertEqual(text, self.result.path.read_text())
        for changed in (text.replace(verify.ASSEMBLY_END, ""),
                        text + 'save "elsewhere.dta", replace\n',
                        text.replace(verify.FINAL_SAVE, verify.FINAL_SAVE + "\n" + verify.FINAL_SAVE)):
            with self.assertRaises(verify.ExportVerificationError):
                verify._validation_code(changed, ("id",))

    def test_only_the_exact_generated_directory_block_is_removed(self):
        dirs = (self.survey / "ActualOutput",)
        block = "\n".join([verify.OUTPUT_SETUP_BEGIN,
            f'capture mkdir "{dirs[0].as_posix()}"', verify.OUTPUT_SETUP_END])
        text = self.result.path.read_text().replace(verify.FINAL_SAVE, block + "\n" + verify.FINAL_SAVE)
        _, final = verify._validation_code(text, ("id",), dirs)
        self.assertNotIn("capture mkdir", final)
        with self.assertRaises(verify.ExportVerificationError):
            verify._validation_code(text.replace("capture mkdir", "mkdir"), ("id",), dirs)

    def test_human_report_is_updated_without_becoming_an_input(self):
        self.result.report_path = self.work / "report.md"
        self.result.report_path.write_text("Candidate. Stata verification has not run.\n")
        self.result.control_paths = (self.result.report_path,)
        self.assertEqual("passed", self.finish()["status"])
        report = self.result.report_path.read_text()
        self.assertNotIn("has not run", report)
        self.assertIn("**passed**", report)
        verify.publish_export(self.result)


class TestPublication(ExportFixture):
    def test_only_verified_bytes_publish_and_existing_program_is_preserved(self):
        self.assertEqual("passed", self.finish()["status"])
        target = verify.publish_export(self.result)
        self.assertEqual(self.result.path.read_bytes(), target.read_bytes())
        with self.assertRaisesRegex(verify.ExportVerificationError, "already contains"):
            verify.publish_export(self.result)

    def test_no_pass_or_draft_cannot_publish(self):
        with self.assertRaises(verify.ExportVerificationError):
            verify.publish_export(self.result)
        self.finish()
        self.result.status = "draft"
        with self.assertRaisesRegex(verify.ExportVerificationError, "draft"):
            verify.publish_export(self.result)
        self.assertFalse(self.result.programs_path.exists())

    def test_changed_candidate_or_raw_input_invalidates_publication(self):
        self.finish()
        with (self.raw / "persons.dta").open("ab") as stream:
            stream.write(b"changed")
        with self.assertRaisesRegex(verify.ExportVerificationError, "changed"):
            verify.publish_export(self.result)

    def test_new_control_pointer_invalidates_prior_absence(self):
        pointer = self.work / "current.json"
        self.result.control_paths = (pointer,)
        self.assertEqual("passed", self.finish()["status"])
        pointer.write_text('{"attempt":"new"}')
        with self.assertRaisesRegex(verify.ExportVerificationError, "changed"):
            verify.publish_export(self.result)

    def test_unrelated_program_does_not_block_publication(self):
        self.finish()
        self.result.programs_path.parent.mkdir()
        manual = self.result.programs_path.parent / "manual.DO"
        manual.write_text("manual")
        self.assertEqual(self.result.programs_path, verify.publish_export(self.result))
        self.assertEqual("manual", manual.read_text())

    def test_same_destination_with_different_case_is_preserved(self):
        self.finish()
        self.result.programs_path.parent.mkdir()
        manual = self.result.programs_path.with_name("tst.DO")
        manual.write_text("manual")
        with self.assertRaisesRegex(verify.ExportVerificationError, "already contains"):
            verify.publish_export(self.result)
        self.assertEqual("manual", manual.read_text())

    def test_failed_stata_record_exposes_log_and_return_code_without_data(self):
        outcome = {"r_codes": [109], "log_path": "/scratch/failed.log",
                   "staged_do": "/scratch/failed.do", "result_dta": None}
        with mock.patch.object(verify.stata_exec, "run_guarded", return_value=outcome):
            with self.assertRaises(verify.ExportVerificationError) as raised:
                verify._run(self.result, self.result.path.read_text(), "stata", "scratch", "assembly.dta")
        self.assertEqual([109], raised.exception.details["r_codes"])
        self.assertEqual("/scratch/failed.log", raised.exception.details["log_path"])

    def test_nonzero_stata_exit_fails_even_with_saved_file_and_no_r_code(self):
        outcome = {"exit": 7, "r_codes": [], "result_dta": str(self.approved)}
        with mock.patch.object(verify.stata_exec, "run_guarded", return_value=outcome):
            with self.assertRaises(verify.ExportVerificationError) as raised:
                verify._run(self.result, self.result.path.read_text(), "stata", "scratch", "assembly.dta")
        self.assertEqual(7, raised.exception.details["exit"])


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "Set GLD_STATA_EXE for local Stata parity")
class TestRealStata(ExportFixture):
    def test_isolated_real_stata_matches_replay_and_preserves_output_folder(self):
        with mock.patch.dict(sys.modules, {"export_do": SimpleNamespace(replay_export=lambda result: self.expected)}):
            report = verify.verify_export(self.result, stata_exe=os.environ["GLD_STATA_EXE"])
        self.assertEqual("passed", report["status"], report)
        self.assertFalse((self.survey / "ActualOutput").exists())
        self.assertFalse(self.result.programs_path.exists())


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "Set GLD_STATA_EXE for local Stata parity")
class TestFullExportStata(unittest.TestCase):
    def test_complete_generated_template_matches_approvals_and_publishes_exact_bytes(self):
        from test_export_do import ExportTests
        ExportTests.setUpClass()
        self.addCleanup(ExportTests.tearDownClass)
        result = ExportTests.result
        output = result.output_dirs[-1]
        output_existed = output.exists()
        report = verify.verify_export(result, stata_exe=os.environ["GLD_STATA_EXE"])
        self.assertEqual("passed", report["status"], report)
        self.assertEqual(len(result.included), report["variables_compared"])
        self.assertEqual(output_existed, output.exists())
        _, final_meta = verify._read(Path(report["final_path"]))
        _, approved_meta = verify._read(result.dataset_path)
        self.assertEqual("Individual age", final_meta.column_names_to_labels["age"])
        self.assertEqual("Labor status", final_meta.column_names_to_labels["lstatus"])
        self.assertEqual(approved_meta.column_names_to_labels["age"],
                         final_meta.column_names_to_labels["age_orig"])
        self.assertEqual(approved_meta.variable_value_labels.get("age", {}),
                         final_meta.variable_value_labels.get("age_orig", {}))
        target = verify.publish_export(result)
        self.assertEqual(result.path.read_bytes(), target.read_bytes())
        self.assertNotIn(verify.ROW_TOKEN, target.read_text())
        with self.assertRaises(verify.ExportVerificationError):
            verify.publish_export(result)
        # Run the published bytes unchanged, with Stata alone. This covers
        # the real directory creation and final save omitted by the verifier.
        import subprocess
        import pandas as pd
        completed = subprocess.run(
            verify.stata_exec._batch_command(os.environ["GLD_STATA_EXE"], target.name),
            cwd=target.parent, capture_output=True, timeout=60)
        self.assertEqual(0, completed.returncode)
        self.assertEqual([], verify.stata_exec._r_codes(target.with_suffix(".log")))
        produced = output / target.with_suffix(".dta").name
        self.assertTrue(produced.is_file())
        actual, _ = verify._read(produced)
        reference, _ = verify._read(Path(report["final_path"]))
        self.assertFalse(any(name.startswith("_gld_export_") for name in actual))
        pd.testing.assert_frame_equal(reference[list(actual)], actual, check_dtype=False)


if __name__ == "__main__":
    unittest.main()
