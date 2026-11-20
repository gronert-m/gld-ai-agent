"""Value and publication checks on invented export data; no model calls."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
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


def shown_text(report, folder: str) -> str:
    """The text of a report with its random parts taken out.

    Added (2026-10-28, a test that failed by chance). The sha256 of the
    candidate depends on the temporary folder, and a path holds the random
    name of that folder. So both can hold "999" by chance, and neither is a
    value of the data. Each run of 64 hex characters becomes "<sha256>", and
    the temporary folder becomes "<tmp>"."""
    text = json.dumps(report)
    for name in sorted({folder, os.path.realpath(folder)}, key=len, reverse=True):
        text = text.replace(json.dumps(name)[1:-1], "<tmp>")
    return re.sub(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])",
                  "<sha256>", text)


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
        # CHANGED (2026-10-28, a test that failed by chance): the check read
        # "999" in the whole report, and a random sha256 or folder name could
        # hold those digits. It reads the report with those parts taken out
        # now (shown_text). The value 999 still must not show anywhere else.
        self.assertNotIn("999", shown_text(report, self.tmp.name))
        self.assertTrue(report["repairable"])
        self.assertEqual("final_compare", report["repair"]["phase"])
        self.assertEqual("age", report["repair"]["block"])

    def finish_with(self, expected: dict, columns: dict) -> dict:
        """Run verify_export with INVENTED replay values and final columns.
        Added (2026-11-14, table of differences)."""
        self.expected = expected
        self.result.included = tuple(expected)
        report_md = self.work / "report.md"
        report_md.write_text("Stata verification has not run.\n", encoding="utf-8")
        self.result.report_path = report_md
        assembled = self.work / "assembly.dta"
        assembled.write_bytes(self.approved.read_bytes())
        final = self.work / "final.dta"
        pd.DataFrame({"id": [1., 2., 3.], "raw_age": [30., 20., float("nan")], **columns,
                      verify.ROW_TOKEN: [2., 1., 3.], "_gld_export_k0": [1., 2., 3.]}
                     ).to_stata(final, write_index=False, version=118)
        with mock.patch.object(verify, "_run", side_effect=[assembled, final]), \
                mock.patch.object(verify, "_expected_labels", return_value={}), \
                mock.patch.dict(sys.modules, {"export_do": SimpleNamespace(replay_export=lambda result: self.expected)}):
            return verify.verify_export(self.result, stata_exe=sys.executable)

    def test_each_variable_that_differs_is_in_the_table_and_no_value_is_in_the_record(self):
        # Added (2026-11-14, table of differences). The values 999 and 777
        # are INVENTED. Both variables differ, and the record names both.
        report = self.finish_with(
            {"age": [20.1, 30.1, None], "sex": [1., 2., 1.]},
            {"age": [30.1, 999., float("nan")], "sex": [777., 1., 1.]})
        self.assertEqual("failed", report["status"])
        self.assertEqual(["age", "sex"], [entry["variable"] for entry in report["mismatches"]])
        self.assertEqual([1, 1], [entry["rows"] for entry in report["mismatches"]])
        self.assertEqual("age", report["repair"]["block"])
        self.assertIn("It also differs for sex.", report["reason"])
        record = shown_text(report, self.tmp.name)
        self.assertNotIn("999", record)
        self.assertNotIn("777", record)
        report_md = (self.work / "report.md").read_text(encoding="utf-8")
        self.assertIn("20.1 -> 999: 1 rows", report_md)
        self.assertIn("2 -> 777: 1 rows", report_md)

    def test_a_person_below_the_minimum_age_passes_with_the_labor_clean_up(self):
        # Added (2026-11-14, the minlaborage compare). INVENTED rows: the
        # person with id 2 has age 20.1 and a minimum of 25, so the template
        # blanks minlaborage for that person.
        import labor_cleanup
        expected = {"age": [20.1, 30.1, None], "minlaborage": [25., 15., 15.]}
        columns = {"age": [30.1, 20.1, float("nan")], "minlaborage": [15., float("nan"), 15.]}
        report = self.finish_with(dict(expected), columns)
        self.assertEqual("passed", report["status"], report)
        self.assertNotIn("compare_flags", report)
        text = labor_cleanup.template_adapter.Template.from_path().text
        changed = text.replace('local lab_vars "minlaborage ', 'local lab_vars "')
        self.assertNotEqual(text, changed)
        with mock.patch.object(labor_cleanup.template_adapter.Template, "from_path",
                               return_value=SimpleNamespace(text=changed)):
            report = self.finish_with(dict(expected), columns)
        self.assertEqual("failed", report["status"])
        self.assertEqual([labor_cleanup.FLAG], report["compare_flags"])
        self.assertEqual("minlaborage", report["mismatches"][0]["variable"])
        report_md = (self.work / "report.md").read_text(encoding="utf-8")
        self.assertIn(labor_cleanup.FLAG, report_md)
        self.assertIn("25 -> blank: 1 rows", report_md)

    def test_the_shown_text_finds_a_value_but_not_a_random_part(self):
        """Added (2026-10-28, a test that failed by chance). The two
        directions of shown_text: "999" inside a sha256 or inside the name of
        the temporary folder is not found, and a value in any other text or
        number of the report is found. The folder name is invented."""
        folder = os.path.join(tempfile.gettempdir(), "tmpab999cd")
        hashed = "999" + "a" * 61
        self.assertNotIn("999", shown_text({"candidate_sha256": hashed}, folder))
        self.assertNotIn("999", shown_text(
            {"path": os.path.join(folder, "TST.verification.json")}, folder))
        for leaked in ({"reason": "age is 999 in row 2."}, {"value": 999},
                       {"repair": {"messages": ["age: 999.0"]}},
                       {"path": os.path.join(folder, "TST_999.json")},
                       {"candidate_sha256": hashed + " 999"}):
            with self.subTest(leaked=leaked):
                self.assertIn("999", shown_text(leaked, folder))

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
        self.assertFalse(report["repairable"])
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
        self.assertFalse(report["repairable"])
        run.assert_not_called()

    def test_pending_variables_must_stay_missing_or_absent(self):
        self.result.pending = {"raw_age": "explicitly_skipped"}
        report = self.finish()
        self.assertEqual("failed", report["status"], report)
        self.assertIn("pending variable raw_age", report["reason"])
        self.assertTrue(report["repairable"])
        self.assertEqual("raw_age", report["repair"]["block"])
        actual = pd.DataFrame({"numeric": [None], "string": [""]})
        meta = SimpleNamespace(readstat_variable_types={"numeric": "double", "string": "string"})
        verify._compare_pending({"numeric": "skipped", "string": "deferred", "absent": "draft"}, actual, meta)
        actual.loc[0, "string"] = " "
        with self.assertRaisesRegex(verify.ExportVerificationError, "string"):
            verify._compare_pending({"string": "skipped"}, actual, meta)

    def test_canonical_and_preserved_alias_labels_are_checked(self):
        import template_adapter
        template = template_adapter.Template.from_path()
        meta = SimpleNamespace(column_names_to_labels={"age": "Original survey age"},
                               variable_value_labels={"age": {20: "Twenty"}})
        expected = verify._expected_labels(self.result, {"template": template.provenance}, meta)
        self.assertEqual(("Individual age", {}), expected["age"])
        self.assertEqual(("Original survey age", {20: "Twenty"}), expected["raw_age"])
        actual = pd.DataFrame({"age": [20.1], "raw_age": [20.]})
        final_meta = SimpleNamespace(column_names_to_labels={"age": "Individual age", "raw_age": "Original survey age"},
                                     variable_value_labels={"raw_age": {20: "Twenty"}})
        self.assertEqual([], verify._compare_labels(expected, actual, final_meta, {"age"}))
        # CHANGED (2026-10-27, check audit): a label difference is a flag.
        # The test asserted an ExportVerificationError. Owner, 2026-10-26:
        # "checks flag, never block".
        final_meta.column_names_to_labels["age"] = ""
        self.assertEqual(["age: the variable label differs from the GLD template."],
                         verify._compare_labels(expected, actual, final_meta, {"age"}))
        final_meta.column_names_to_labels["age"] = "Individual age"
        final_meta.variable_value_labels["raw_age"] = {}
        self.assertEqual(["raw_age: the value labels differ from its source column in 1 code."],
                         verify._compare_labels(expected, actual, final_meta, {"age"}))
        self.result.records = (SimpleNamespace(inputs=("age",), proposal={"preserve_and_compare": {
            "preserved_names": [{"name": "raw_age", "source_id": "age"}]}}),)
        expected = verify._expected_labels(self.result, {"template": template.provenance}, meta)
        self.assertEqual(("Individual age", {}), expected["raw_age"])

    def test_canonical_value_labels_are_taken_from_pinned_template(self):
        import template_adapter
        expected = verify._template_labels(template_adapter.Template.from_path())
        self.assertEqual(("Labor status", {1: "Employed", 2: "Unemployed", 3: "Non-LF"}), expected["lstatus"])
        actual = pd.DataFrame({"lstatus": [1.]})
        meta = SimpleNamespace(column_names_to_labels={"lstatus": "Labor status"}, variable_value_labels={})
        # CHANGED (2026-10-27, check audit): the difference is a flag with
        # the count of codes. The test asserted an ExportVerificationError.
        self.assertEqual(["lstatus: the value labels differ from the GLD template in 3 codes."],
                         verify._compare_labels({"lstatus": expected["lstatus"]}, actual, meta,
                                                {"lstatus"}))
        meta.variable_value_labels["lstatus"] = dict(expected["lstatus"][1])
        self.assertEqual([], verify._compare_labels({"lstatus": expected["lstatus"]}, actual,
                                                    meta, {"lstatus"}))

    def test_a_label_difference_passes_with_a_flag_and_publishes(self):
        # Added (2026-10-27, check audit): a label difference failed the
        # verification as repairable, so a paid repair started. Now the
        # report passes with the flags, and the do-file publishes.
        self.result.report_path = self.work / "report.md"
        self.result.report_path.write_text("Candidate. Stata verification has not run.\n")
        self.result.control_paths = (self.result.report_path,)
        labels = {"age": ("Individual age", {1: "One", 2: "Two"})}
        with mock.patch.object(verify, "_expected_labels", return_value=labels):
            report = self.finish()
        self.assertEqual("passed", report["status"], report)
        self.assertFalse(report["repairable"])
        self.assertEqual(["age: the variable label differs from the GLD template.",
                          "age: the value labels differ from the GLD template in 2 codes."],
                         report["label_flags"])
        saved = json.loads(verify._report_path(self.result).read_text())
        self.assertEqual(report["label_flags"], saved["label_flags"])
        human = self.result.report_path.read_text()
        self.assertIn(f"### {verify.LABEL_FLAGS_HEAD}", human)
        self.assertIn("- age: the value labels differ from the GLD template in 2 codes.", human)
        self.assertEqual(self.result.path.read_bytes(),
                         verify.publish_export(self.result).read_bytes())

    def test_a_value_difference_still_fails_with_a_label_difference(self):
        # Added (2026-10-27, check audit): the value check stays. A changed
        # value fails and invites the repair, also with a label difference.
        labels = {"age": ("Individual age", {})}
        with mock.patch.object(verify, "_expected_labels", return_value=labels):
            report = self.finish(changed=True)
        self.assertEqual("failed", report["status"])
        self.assertTrue(report["repairable"])
        self.assertNotIn("label_flags", report)
        self.assertNotIn("999", json.dumps(report))
        with self.assertRaises(verify.ExportVerificationError):
            verify.publish_export(self.result)

    def test_an_export_with_no_label_difference_has_no_flags(self):
        with mock.patch.object(verify, "_expected_labels", return_value={}):
            report = self.finish()
        self.assertEqual("passed", report["status"])
        self.assertNotIn("label_flags", report)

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
    def test_only_verified_bytes_publish_and_an_existing_program_is_replaced(self):
        # CHANGED (2026-11-20, overwrite in Programs): a second publication
        # replaces the program of that name and names it. It asserted the
        # refusal "already contains". Owner, 2026-11-16: "If it already
        # holds a file, then just overwrite." The old text is INVENTED.
        self.assertEqual("passed", self.finish()["status"])
        replaced = []
        target = verify.publish_export(self.result, replaced=replaced)
        self.assertEqual(self.result.path.read_bytes(), target.read_bytes())
        self.assertEqual([], replaced)
        target.write_text("* an old program\n")
        self.assertEqual(target, verify.publish_export(self.result, replaced=replaced))
        self.assertEqual(self.result.path.read_bytes(), target.read_bytes())
        self.assertEqual([target.name], replaced)
        self.assertEqual([target.name], [p.name for p in target.parent.iterdir()])

    def test_no_pass_or_draft_cannot_publish(self):
        with self.assertRaises(verify.ExportVerificationError):
            verify.publish_export(self.result)
        self.finish()
        self.result.status = "draft"
        with self.assertRaisesRegex(verify.ExportVerificationError, "draft"):
            verify.publish_export(self.result)
        self.assertFalse(self.result.programs_path.exists())

    def test_a_draft_with_no_standard_name_stays_in_work(self):
        # Added (2026-10-27, check audit): only a do-file with the standard
        # GLD file name goes to Programs, also when Stata passed.
        self.assertEqual("passed", self.finish()["status"])
        for name_flag, programs in (("The folder names do not give it.", self.result.programs_path),
                                    ("", None)):
            with self.subTest(name_flag=name_flag, programs=programs):
                flagged = SimpleNamespace(**{**vars(self.result), "name_flag": name_flag,
                                             "programs_path": programs})
                with self.assertRaisesRegex(verify.ExportVerificationError,
                                            verify.NAME_REFUSAL):
                    verify.publish_export(flagged)
        self.assertFalse(self.result.programs_path.parent.exists())
        # The other direction: the same verified candidate with the standard
        # name publishes.
        self.assertTrue(verify.publish_export(self.result).is_file())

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

    def test_same_destination_with_different_case_is_replaced(self):
        # CHANGED (2026-11-20, overwrite in Programs): a program whose name
        # differs only in its letter case is replaced too, and Programs keeps
        # one program of that name, with the standard name. It asserted the
        # refusal and the old text. Owner, 2026-11-16: "If it already holds
        # a file, then just overwrite."
        self.finish()
        self.result.programs_path.parent.mkdir()
        manual = self.result.programs_path.with_name("tst.DO")
        manual.write_text("manual")
        replaced = []
        target = verify.publish_export(self.result, replaced=replaced)
        self.assertEqual(["tst.DO"], replaced)
        self.assertEqual(["TST.do"], [p.name for p in target.parent.iterdir()])
        self.assertEqual(self.result.path.read_bytes(), target.read_bytes())

    def test_a_folder_with_the_program_name_is_not_replaced(self):
        # Added (2026-11-20, overwrite in Programs): only a file is replaced.
        self.finish()
        self.result.programs_path.mkdir(parents=True)
        with self.assertRaisesRegex(verify.ExportVerificationError, "folder or a link"):
            verify.publish_export(self.result)
        self.assertTrue(self.result.programs_path.is_dir())

    def test_failed_stata_record_exposes_log_and_return_code_without_data(self):
        outcome = {"r_codes": [109], "log_path": "/scratch/failed.log",
                   "staged_do": "/scratch/failed.do", "result_dta": None}
        with mock.patch.object(verify.stata_exec, "run_guarded", return_value=outcome):
            with self.assertRaises(verify.ExportVerificationError) as raised:
                verify._run(self.result, self.result.path.read_text(), "stata", "scratch", "assembly.dta")
        self.assertEqual([109], raised.exception.details["r_codes"])
        self.assertEqual("/scratch/failed.log", raised.exception.details["batch_log_path"])
        self.assertTrue(Path(raised.exception.details["log_path"]).is_file())
        self.assertTrue(raised.exception.details["repairable"])

    def test_nonzero_stata_exit_fails_even_with_saved_file_and_no_r_code(self):
        outcome = {"exit": 7, "r_codes": [], "result_dta": str(self.approved)}
        with mock.patch.object(verify.stata_exec, "run_guarded", return_value=outcome):
            with self.assertRaises(verify.ExportVerificationError) as raised:
                verify._run(self.result, self.result.path.read_text(), "stata", "scratch", "assembly.dta")
        self.assertEqual(7, raised.exception.details["exit"])
        self.assertFalse(raised.exception.details["repairable"])


class TestRunDiagnostics(ExportFixture):
    def test_log_is_announced_before_stata_and_failure_feedback_is_scrubbed(self):
        events = []
        code = self.result.path.read_text().replace("generate float age", "*<_age_>\ngenerate float age")
        self.result.path.write_text(code)

        def announce(event):
            log = Path(event["log_path"])
            self.assertTrue(log.is_relative_to(self.result.path.parent.resolve()))
            self.assertIn("Stata has not started", log.read_text())
            receipt = json.loads(log.with_name("run.json").read_text())
            self.assertEqual("started", receipt["status"])
            events.append(event)

        def run(survey, instrumented, executable, **kwargs):
            self.assertEqual(1, len(events))
            directory = Path(kwargs["scratch_name"])
            points = json.loads((directory / "checkpoints.json").read_text())
            age_point = next(number for number, item in points["points"].items() if item["block"] == "age")
            marker = f"GLD_EXPORT_POINT {points['nonce']} {age_point}"
            (directory / "run.log").write_text(
                marker + '\nPRIVATE_RESPONDENT_VALUE 99887766\n'
                '. noisily display "GLD_EXPORT_POINT bogus 999"\n')
            return {"r_codes": [109], "exit": 0, "result_dta": None,
                    "log_tail": "PRIVATE_RESPONDENT_VALUE 99887766"}

        with mock.patch.object(verify.stata_exec, "run_guarded", side_effect=run):
            with self.assertRaises(verify.ExportVerificationError) as raised:
                verify._run(self.result, code, "stata", "diagnostic", "final.dta", before_stata=announce)
        details = raised.exception.details
        self.assertTrue(details["repairable"])
        self.assertEqual("final_run", details["repair"]["phase"])
        self.assertEqual("age", details["repair"]["block"])
        self.assertEqual(code.splitlines().index("*<_age_>") + 1, details["repair"]["candidate_line"])
        self.assertEqual([109], details["repair"]["r_codes"])
        self.assertNotIn("99887766", json.dumps(details))
        self.assertNotIn("PRIVATE_RESPONDENT", json.dumps(details))
        receipt = json.loads(Path(details["log_path"]).with_name("run.json").read_text())
        self.assertEqual("failed", receipt["status"])

    def test_operational_failures_are_not_repairable(self):
        outcomes = [
            {"r_codes": [601]}, {"r_codes": [603]}, {"r_codes": [109], "timed_out": True},
            {"r_codes": [109], "refused": True}, {"r_codes": [109], "error": "Permission denied"},
            {"r_codes": [109], "inventory_diff": {"changed": ["Raw/Data/Stata/persons.dta"]}},
            {"r_codes": [109], "data_readonly_window": {"restored": False}},
        ]
        for number, outcome in enumerate(outcomes):
            with self.subTest(outcome=outcome), mock.patch.object(verify.stata_exec, "run_guarded", return_value=outcome):
                with self.assertRaises(verify.ExportVerificationError) as raised:
                    verify._run(self.result, self.result.path.read_text(), "stata", f"failure_{number}", "assembly.dta")
                self.assertFalse(raised.exception.details["repairable"])
                self.assertTrue(Path(raised.exception.details["log_path"]).is_file())

    def test_success_keeps_local_log_and_receipt(self):
        record = {}
        with mock.patch.object(verify.stata_exec, "run_guarded", return_value={
                "exit": 0, "r_codes": [], "result_dta": str(self.approved)}):
            path = verify._run(self.result, self.result.path.read_text(), "stata", "success", "assembly.dta", record=record)
        self.assertEqual(self.approved, path)
        self.assertEqual("passed", record["status"])
        self.assertTrue(Path(record["log_path"]).is_file())
        self.assertEqual("passed", json.loads(Path(record["scratch_dir"], "run.json").read_text())["status"])

    def test_interrupt_preserves_receipt_and_verification_report(self):
        events = []
        with mock.patch.dict(sys.modules, {"export_do": SimpleNamespace(replay_export=lambda result: self.expected)}), \
                mock.patch.object(verify.stata_exec, "run_guarded", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                verify.verify_export(self.result, stata_exe=sys.executable, before_stata=events.append)
        self.assertEqual(1, len(events))
        log = Path(events[0]["log_path"])
        self.assertTrue(log.is_file())
        self.assertEqual("interrupted", json.loads(log.with_name("run.json").read_text())["status"])
        report = json.loads(verify._report_path(self.result).read_text())
        self.assertEqual("interrupted", report["status"])
        self.assertEqual("assembly_run", report["phase"])
        self.assertFalse(report["repairable"])
        self.assertFalse(self.result.programs_path.exists())

    def test_candidates_outside_work_and_symlink_iterations_are_refused(self):
        original = self.result.path
        self.result.path = self.survey / "Programs" / "elsewhere.do"
        with self.assertRaisesRegex(verify.ExportVerificationError, "inside.*Work"):
            verify._iteration_scratch(self.result, "outside")
        self.result.path = original
        link = self.work / "linked"
        target = self.work / "real"
        target.mkdir()
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError:
            self.skipTest("Symbolic links are unavailable on this platform")
        self.result.path = link / "candidate.do"
        with self.assertRaisesRegex(verify.ExportVerificationError, "symbolic link"):
            verify._iteration_scratch(self.result, "linked")

    def test_input_change_after_runs_remains_nonrepairable(self):
        snapshots = verify._snapshots(self.result, self.result.path.read_text())
        with mock.patch.object(verify, "_snapshots", side_effect=[snapshots, {**snapshots, "new": "changed"}]):
            report = self.finish()
        self.assertEqual("failed", report["status"])
        self.assertEqual("input_recheck", report["phase"])
        self.assertFalse(report["repairable"])

    def test_input_change_during_failed_stata_run_does_not_invite_repair(self):
        def run(*args, **kwargs):
            (self.raw / "persons.dta").write_bytes(b"changed input")
            return {"exit": 0, "r_codes": [109]}
        with mock.patch.dict(sys.modules, {"export_do": SimpleNamespace(replay_export=lambda result: self.expected)}), \
                mock.patch.object(verify.stata_exec, "run_guarded", side_effect=run):
            report = verify.verify_export(self.result, stata_exe=sys.executable)
        self.assertEqual("failed", report["status"])
        self.assertEqual("input_recheck", report["phase"])
        self.assertFalse(report["repairable"])
        self.assertIn("input changed", report["repair"]["messages"][0])


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "Set GLD_STATA_EXE for local Stata parity")
class TestRealStata(ExportFixture):
    def test_isolated_real_stata_matches_replay_and_preserves_output_folder(self):
        with mock.patch.dict(sys.modules, {"export_do": SimpleNamespace(replay_export=lambda result: self.expected)}):
            report = verify.verify_export(self.result, stata_exe=os.environ["GLD_STATA_EXE"])
        self.assertEqual("passed", report["status"], report)
        self.assertEqual(2, len(report["runs"]))
        for run in report["runs"]:
            self.assertEqual("passed", run["status"])
            self.assertTrue(Path(run["log_path"]).is_file())
            self.assertTrue(Path(run["log_path"]).is_relative_to(self.result.path.parent.resolve()))
        self.assertFalse((self.survey / "ActualOutput").exists())
        self.assertFalse(self.result.programs_path.exists())

    def test_real_stata_failure_identifies_last_started_variable_block(self):
        text = self.result.path.read_text().replace("generate float age = raw_age + 0.1",
                                                   '*<_age_>\ngenerate float age = "bad"\n*</_age_>')
        self.result.path.write_text(text)
        manifest = json.loads(self.result.manifest_path.read_text())
        manifest["candidate_sha256"] = verify._sha(self.result.path)
        self.result.manifest_path.write_text(json.dumps(manifest))
        with mock.patch.dict(sys.modules, {"export_do": SimpleNamespace(replay_export=lambda result: self.expected)}):
            report = verify.verify_export(self.result, stata_exe=os.environ["GLD_STATA_EXE"])
        self.assertEqual("failed", report["status"], report)
        self.assertTrue(report["repairable"], report)
        self.assertEqual("final_run", report["phase"])
        self.assertEqual("age", report["repair"]["block"])
        self.assertIn(109, report["repair"]["r_codes"])
        self.assertEqual(text.splitlines().index("*<_age_>") + 1, report["repair"]["candidate_line"])
        self.assertTrue(Path(report["runs"][-1]["log_path"]).is_file())
        self.assertFalse((self.survey / "ActualOutput").exists())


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
        # CHANGED (2026-11-12, no source copies): the final file holds no
        # copy of the raw age, and each column is a GLD variable. The test
        # asserted that the column age_orig had the variable label and the
        # value labels of the raw age. Owner, 2026-11-12: "the final step
        # should only just be consolidating all the code that's produced in
        # every variable card."
        import template_adapter  # noqa: PLC0415
        self.assertIn("age", approved_meta.column_names_to_labels)
        self.assertNotIn("age_orig", final_meta.column_names)
        self.assertLessEqual({name for name in final_meta.column_names
                              if not name.startswith("_gld_export_")},
                             set(template_adapter.Template.from_path().blocks))
        target = verify.publish_export(result)
        self.assertEqual(result.path.read_bytes(), target.read_bytes())
        self.assertNotIn(verify.ROW_TOKEN, target.read_text())
        # CHANGED (2026-11-20, overwrite in Programs): a second publication
        # replaces the program of that name and names it. It asserted the
        # refusal. Owner, 2026-11-16: "If it already holds a file, then just
        # overwrite."
        replaced = []
        self.assertEqual(target, verify.publish_export(result, replaced=replaced))
        self.assertEqual([target.name], replaced)
        self.assertEqual(result.path.read_bytes(), target.read_bytes())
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
