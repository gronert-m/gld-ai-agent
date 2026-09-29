"""Identity and provenance regressions for the read-only workbook overlay."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import workbook_metadata as wm


PROFILE = ["source_dataset", "variable", "variable_label", "storage_type", "label_source", "review_status", "harmonizer_note"]
CATEGORIES = ["source_dataset", "variable", "raw_value", "value_label", "value_kind", "label_source", "review_status", "n_obs"]


def write_book(path, variables=None, categories=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    book = openpyxl.Workbook()
    profile = book.active
    profile.title = "raw_variable_profile"
    profile.append(PROFILE)
    for row in variables or []:
        profile.append(row)
    sheet = book.create_sheet("categorical_values")
    sheet.append(CATEGORIES)
    for row in categories or []:
        sheet.append(row)
    book.save(path)
    book.close()
    return path


class WorkbookMetadataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.survey = Path(self.temp.name) / "TST_2026"
        self.survey.mkdir()
        # CHANGED (2026-09-25, fix4): the workbook was
        # Work/varprofile/raw_harmonizer_workbook.xlsx. The source search now
        # reads only the exact path where prep writes the workbook (the
        # owner's rule of 2026-09-25), so the tests put it there.
        self.prep = self.survey / "Work" / "harmonization-prep" / "varprofile" / "output"
        # The exact name that prep writes: build_profiles.output_stub gives
        # "tst_2026_raw" for the folder TST_2026.
        self.path = self.prep / "tst_2026_raw_harmonizer_workbook.xlsx"

    def load(self, variables=None, categories=None):
        write_book(self.path, variables, categories)
        return wm.load_metadata(self.survey)

    def test_typed_codes_notes_and_provenance(self):
        snapshot = self.load([
            ["persons.dta", "region", "Region", "str2", "raw", "", "SECRET NOTE"],
            ["persons.dta", "sex", "Sex", "byte", "proposed (unsure)", "", "SECRET NOTE"]], [
            ["persons.dta", "region", "01", "North", "string", "reviewed", "approved", 98],
            ["persons.dta", "region", "1", "South", "string", "raw", "", 2],
            ["persons.dta", "sex", 1, "Male", "numeric", "proposed (sure)", "", 45]])
        self.assertEqual("ready", snapshot["status"], snapshot["issues"])
        region = wm.lookup_variable(snapshot, "persons.dta", "region")
        self.assertEqual(["string:01", "string:1"], [c["code_identity"] for c in region["categories"]])
        self.assertTrue(wm.lookup_variable(snapshot, "persons.dta", "sex")["uncertain"])
        payload = json.dumps(wm.lookup_dataset(snapshot, "persons.dta"))
        self.assertNotIn("SECRET NOTE", payload)
        self.assertNotIn("n_obs", payload)
        self.assertNotIn(str(self.path), payload)
        region["categories"][0]["label"] = "MUTATED"
        self.assertEqual("North", wm.lookup_variable(snapshot, "persons.dta", "region")["categories"][0]["label"])

    def test_safe_profile_fields_load_without_notes_or_raw_cell_examples(self):
        secret_note = "SECRET REVIEW NOTE"
        secret_cell = "SECRET RESPONDENT CELL"
        headers = [
            "source_dataset", "variable", "variable_label", "storage_type",
            "label_source", "review_status",
            "display_format", "value_label_name", "total_obs",
            "nonmissing", "missing", "distinct_nonmissing",
            "rule_based_type", "classification_reason", "review_flag",
            "mean", "min", "max", "harmonizer_note", "sample_values",
        ]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        book = openpyxl.Workbook()
        profile = book.active
        profile.title = "raw_variable_profile"
        profile.append(headers)
        profile.append([
            "persons.dta", "status", "Labor status", "byte", "raw", "",
            "%8.0g", "status_lbl", 100, 97, 3, 4,
            "categorical", "four labeled response codes", "none",
            2.5, 1, 9, secret_note, secret_cell,
        ])
        book.create_sheet("categorical_values").append(CATEGORIES)
        book.save(self.path)
        book.close()

        snapshot = wm.load_metadata(self.survey)
        self.assertEqual("ready", snapshot["status"], snapshot["issues"])
        entry = wm.lookup_variable(snapshot, "persons.dta", "status")
        self.assertEqual("%8.0g", entry["display_format"])
        self.assertEqual("status_lbl", entry["value_label_name"])
        self.assertEqual(100, entry["total_obs"])
        self.assertEqual(97, entry["nonmissing"])
        self.assertEqual(3, entry["missing"])
        self.assertEqual(4, entry["distinct_nonmissing"])
        self.assertEqual("categorical", entry["rule_based_type"])
        self.assertEqual("four labeled response codes",
                         entry["classification_reason"])
        self.assertEqual("none", entry["review_flag"])
        payload = json.dumps(entry)
        self.assertNotIn(secret_note, payload)
        self.assertNotIn(secret_cell, payload)
        self.assertNotIn('"mean"', payload)
        self.assertNotIn('"min"', payload)
        self.assertNotIn('"max"', payload)

    def test_mapping_approval_does_not_approve_proposed_label(self):
        write_book(self.path, [["p.dta", "age", "Age", "byte", "proposed (unsure)", "approved"]])
        book = openpyxl.load_workbook(self.path)
        book["raw_variable_profile"].cell(1, 6).value = "harmonizer_review_status"
        book.save(self.path)
        book.close()
        entry = wm.lookup_variable(wm.load_metadata(self.survey), "p.dta", "age")
        self.assertTrue(entry["uncertain"])
        self.assertEqual("approved", entry["review_status"])
        self.assertEqual("", entry["explicit_label_review_status"])

    def test_mapping_rejection_does_not_reject_source_labels(self):
        write_book(
            self.path,
            [["p.dta", "age", "Age in years", "byte", "raw", "rejected"]],
            [["p.dta", "age", 1, "One year", "numeric", "raw",
              "rejected", 4]],
        )
        book = openpyxl.load_workbook(self.path)
        book["raw_variable_profile"].cell(1, 6).value = \
            "harmonizer_review_status"
        book["categorical_values"].cell(1, 7).value = \
            "harmonizer_review_status"
        book.save(self.path)
        book.close()

        entry = wm.lookup_variable(
            wm.load_metadata(self.survey), "p.dta", "age"
        )
        self.assertEqual("Age in years", entry["variable_label"])
        self.assertFalse(entry["rejected"])
        self.assertEqual("One year", entry["categories"][0]["label"])
        self.assertFalse(entry["categories"][0]["rejected"])

    def test_exact_identity_no_basename_guessing(self):
        snapshot = self.load([["nested/persons.dta", "age", "Age", "byte", "raw"]])
        self.assertEqual("missing", wm.lookup_variable(snapshot, "persons.dta", "age")["status"])
        self.assertEqual("ready", wm.lookup_variable(snapshot, "nested/persons.dta", "age")["status"])

    def test_rejected_labels_are_tombstones_and_string_echoes_are_not_used(self):
        snapshot = self.load([["p.dta", "status", "Incorrect", "str20", "proposed (sure)", "rejected"]], [
            ["p.dta", "status", "name", "name", "string", "raw"],
            ["p.dta", "status", "01", "Wrong", "string", "reviewed", "rejected"]])
        entry = wm.lookup_variable(snapshot, "p.dta", "status")
        self.assertIsNone(entry["variable_label"])
        self.assertTrue(entry["rejected"])
        # The explanatory text is removed, but the exact typed identity stays
        # as a rejection tombstone. The unlabelled string echo is still absent.
        self.assertEqual(1, len(entry["categories"]))
        rejected = entry["categories"][0]
        self.assertIsNone(rejected["label"])
        self.assertTrue(rejected["rejected"])
        self.assertTrue(rejected["had_label"])
        self.assertEqual("string:01", rejected["code_identity"])

    def test_duplicate_numeric_alias_blocks(self):
        snapshot = self.load([["p.dta", "sex", "Sex", "byte", "raw"]], [
            ["p.dta", "sex", "1", "Male", "numeric", "raw"],
            ["p.dta", "sex", "1.0", "Other", "numeric", "raw"]])
        self.assertEqual("blocked", snapshot["status"])
        self.assertEqual([], snapshot["entries"])
        self.assertIn("duplicate category", snapshot["issues"][0])

    def test_duplicate_variables_block(self):
        row = ["p.dta", "sex", "Sex", "byte", "raw"]
        self.assertEqual("blocked", self.load([row, row])["status"])

    def test_string_code_numeric_excel_cell_blocks_without_leaking_value(self):
        snapshot = self.load([["p.dta", "id", "Identifier", "str20", "raw"]], [
            ["p.dta", "id", 8675309, "Code", "string", "raw"]])
        self.assertEqual("blocked", snapshot["status"])
        self.assertNotIn("8675309", json.dumps(snapshot))

    def test_formulas_are_never_evaluated_or_exposed(self):
        snapshot = self.load([["p.dta", "age", '=HYPERLINK("SECRET")', "byte", "raw"]])
        self.assertEqual("blocked", snapshot["status"])
        self.assertNotIn("SECRET", json.dumps(snapshot))
        self.assertIn("formula", snapshot["issues"][0])

    def test_formula_in_unselected_notes_is_ignored(self):
        snapshot = self.load([["p.dta", "age", "Age", "byte", "raw", "", '=HYPERLINK("SECRET")']])
        self.assertEqual("ready", snapshot["status"])
        self.assertNotIn("SECRET", json.dumps(snapshot))

    def test_multiple_raw_books_block_but_assembled_books_excluded(self):
        # CHANGED (2026-09-25, fix4): a second raw workbook in the folder
        # blocked the run. The run now reads one exact path, so a second
        # workbook beside it is not read and does not block. An explicit
        # assembled workbook still blocks.
        self.load([["p.dta", "age", "Age", "byte", "raw"]])
        assembled = self.survey / "Work" / "assembled-varprofile" / "output" / "assembled_harmonizer_workbook.xlsx"
        write_book(assembled)
        self.assertEqual("ready", wm.load_metadata(self.survey)["status"])
        other = self.prep / "other_harmonizer_workbook.xlsx"
        write_book(other)
        snapshot = wm.load_metadata(self.survey)
        self.assertEqual("ready", snapshot["status"])
        self.assertEqual(self.path, Path(snapshot["path"]))
        self.assertEqual("ready", wm.load_metadata(self.survey, self.path)["status"])
        self.assertEqual("blocked", wm.load_metadata(self.survey, assembled)["status"])

    def test_missing_and_corrupt_workbooks_are_distinct(self):
        snapshot = wm.load_metadata(self.survey)
        self.assertEqual("missing", snapshot["status"])
        wm.assert_unchanged(snapshot)
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b"corrupt")
        self.assertEqual("blocked", wm.load_metadata(self.survey)["status"])

    def test_freshness_and_snapshot_mutation_checked(self):
        snapshot = self.load([["p.dta", "age", "Age", "byte", "raw"]])
        wm.assert_unchanged(snapshot)
        snapshot["entries"][0]["variable_label"] = "New label"
        with self.assertRaisesRegex(ValueError, "snapshot changed"):
            wm.assert_unchanged(snapshot)
        snapshot = wm.load_metadata(self.survey)
        write_book(self.path, [["p.dta", "age", "Age at marriage", "byte", "raw"]])
        with self.assertRaisesRegex(ValueError, "label workbook changed"):
            wm.assert_unchanged(snapshot)

    def test_output_alias_uses_short_io_path_and_stable_reference(self):
        self.load([["p.dta", "age", "Age", "byte", "raw"]])
        alias = Path(self.temp.name) / "shortcut"
        alias.symlink_to(self.survey / "Work", target_is_directory=True)
        snapshot = wm.load_metadata(self.survey, output_roots=(self.survey / "Work", alias))
        self.assertEqual("ready", snapshot["status"])
        self.assertTrue(Path(snapshot["path"]).is_relative_to(alias))
        self.assertNotIn(str(alias), json.dumps(wm.metadata_reference(snapshot)))

    def coverage_check(self):
        return {"component": "part.dta", "combined": "all.dta", "component_key": ["pid"],
                "combined_key": ["person_id"], "columns": {"sex": "gender"}}

    def test_coverage_guard_blocks_conflicting_variable_and_category_definitions(self):
        snapshot = self.load([
            ["part.dta", "sex", "Sex", "str2", "reviewed"],
            ["all.dta", "gender", "Employment status", "str2", "reviewed"]], [
            ["part.dta", "sex", "01", "Male", "string", "raw"],
            ["all.dta", "gender", "01", "Employed", "string", "raw"]])
        issues = wm.coverage_issues(snapshot, [self.coverage_check()])
        self.assertEqual(2, sum(issue["severity"] == "blocking" for issue in issues))
        self.assertIn("variable labels disagree", str(issues))
        self.assertIn("same typed category", str(issues))

    def test_coverage_guard_checks_differently_named_implicit_keys(self):
        snapshot = self.load([
            ["part.dta", "pid", "Person ID", "long", "raw"],
            ["all.dta", "person_id", "Household ID", "long", "raw"]])
        issues = wm.coverage_issues(snapshot, [self.coverage_check()])
        self.assertEqual("blocking", issues[0]["severity"])
        self.assertIn("part.dta/pid", issues[0]["message"])

    def test_coverage_guard_allows_missing_target_labels_and_preserves_uncertainty(self):
        snapshot = self.load([
            ["part.dta", "sex", "Sex", "str2", "proposed (unsure)"],
            ["all.dta", "gender", None, "str2", "missing"]], [
            ["part.dta", "sex", "01", "Male", "string", "reviewed"]])
        issues = wm.coverage_issues(snapshot, [self.coverage_check()])
        self.assertFalse(any(issue["severity"] == "blocking" for issue in issues))
        self.assertTrue(any(issue["severity"] == "review" for issue in issues))

    def test_guards_require_current_workbook_fingerprint(self):
        snapshot = self.load([["part.dta", "sex", "Sex", "str2", "raw"]])
        self.path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "label workbook changed"):
            wm.coverage_issues(snapshot, [self.coverage_check()])
        with self.assertRaisesRegex(ValueError, "label workbook changed"):
            wm.assembly_issues(snapshot, {"outputs": []})

    def test_assembly_guard_blocks_conflicting_workbook_categories_before_append(self):
        snapshot = self.load([
            ["men.dta", "status", "Work status", "byte", "raw"],
            ["women.dta", "status", "Work status", "byte", "raw"]], [
            ["men.dta", "status", 1, "Employed", "numeric", "raw"],
            ["women.dta", "status", 1, "Inactive", "numeric", "raw"]])
        preview = {"outputs": [{"id": "persons", "lineage": {"status": [
            {"dataset": "men.dta", "variable": "status"}, {"dataset": "women.dta", "variable": "status"}]}}]}
        issues = wm.assembly_issues(snapshot, preview)
        self.assertEqual("blocking", issues[0]["severity"])
        self.assertIn("same typed category", issues[0]["message"])
        # Renaming separate concepts keeps the meanings separate.
        preview["outputs"][0]["lineage"] = {
            "men_status": [{"dataset": "men.dta", "variable": "status"}],
            "women_status": [{"dataset": "women.dta", "variable": "status"}]}
        self.assertEqual([], wm.assembly_issues(snapshot, preview))

    def test_assembly_guard_uses_exact_string_codes_and_withholds_rejections(self):
        snapshot = self.load([
            ["a.dta", "region", "Region", "str2", "raw"],
            ["b.dta", "region", "Wrong question", "str2", "proposed (sure)", "rejected"]], [
            ["a.dta", "region", "01", "North", "string", "raw"],
            ["b.dta", "region", "1", "South", "string", "raw"]])
        preview = {"outputs": [{"id": "persons", "lineage": {"region": [
            {"dataset": "a.dta", "variable": "region"}, {"dataset": "b.dta", "variable": "region"}]}}]}
        issues = wm.assembly_issues(snapshot, preview)
        self.assertFalse(any(issue["severity"] == "blocking" for issue in issues))
        self.assertIn("rejected workbook labels", str(issues))

    def test_missing_workbook_cannot_invent_a_definition_conflict(self):
        snapshot = wm.load_metadata(self.survey)
        self.assertEqual([], wm.coverage_issues(snapshot, [self.coverage_check()]))
        self.assertEqual([], wm.assembly_issues(snapshot, {"outputs": []}))


class BlockedWorkbookScreenTests(unittest.TestCase):
    """The plain lines of a blocked workbook (fix4, 2026-09-25): the
    problem, the workbook file names and the action. The lines never
    hold a cell value."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.survey = Path(self.temp.name) / "TST_2026"
        self.survey.mkdir()
        self.prep = self.survey / "Work" / "harmonization-prep" / "varprofile" / "output"
        # The exact name that prep writes: build_profiles.output_stub gives
        # "tst_2026_raw" for the folder TST_2026.
        self.path = self.prep / "tst_2026_raw_harmonizer_workbook.xlsx"

    def blocked(self, snapshot):
        with self.assertRaises(wm.WorkbookBlocked) as caught:
            wm.assert_unchanged(snapshot)
        # The recorded reason keeps its value-free words.
        self.assertIn("workbook label metadata is blocked", str(caught.exception))
        return caught.exception.lines

    def test_a_second_workbook_in_the_prep_folder_is_not_read(self):
        """The run reads one exact path, so the case of two workbooks
        cannot block it."""
        write_book(self.path, [["p.dta", "age", "Age", "byte", "raw"]])
        write_book(self.prep / "old_harmonizer_workbook.xlsx",
                   [["p.dta", "age", '=HYPERLINK("SECRET")', "byte", "raw"]])
        snapshot = wm.load_metadata(self.survey)
        self.assertEqual("ready", snapshot["status"], snapshot["issues"])
        self.assertEqual(self.path, Path(snapshot["path"]))
        wm.assert_unchanged(snapshot)

    def test_a_formula_cell_names_the_workbook_and_hides_the_formula(self):
        write_book(self.path, [["p.dta", "age", '=HYPERLINK("SECRET")', "byte", "raw"]])
        lines = self.blocked(wm.load_metadata(self.survey))
        text = " ".join(lines)
        self.assertIn("The label workbook tst_2026_raw_harmonizer_workbook.xlsx "
                      "has a formula in a cell that the run reads.", text)
        self.assertIn("Replace each formula", text)
        self.assertNotIn("SECRET", text)
        self.assertNotIn("HYPERLINK", text)

    def test_an_excel_lock_file_gives_the_close_it_sentence(self):
        write_book(self.path, [["p.dta", "age", "Age", "byte", "raw"]])
        (self.prep / "~$t_2026_raw_harmonizer_workbook.xlsx").write_bytes(b"lock")
        # The lock file alone does not block: a workbook that reads well
        # is ready. The sentence matters when the read fails.
        self.assertEqual("ready", wm.load_metadata(self.survey)["status"])
        self.path.write_bytes(b"not a workbook")
        lines = self.blocked(wm.load_metadata(self.survey))
        self.assertEqual(
            ["The label workbook tst_2026_raw_harmonizer_workbook.xlsx could "
             "not be read. It may be open in Excel.",
             "Close it, then run the same command again."], lines)

    def test_a_permission_error_gives_the_close_it_sentence(self):
        from unittest import mock
        write_book(self.path, [["p.dta", "age", "Age", "byte", "raw"]])
        with mock.patch.object(wm, "_fingerprint",
                               side_effect=PermissionError(13, "denied")):
            snapshot = wm.load_metadata(self.survey)
        self.assertEqual("blocked", snapshot["status"])
        lines = self.blocked(snapshot)
        self.assertIn("It may be open in Excel.", lines[0])
        self.assertIn("tst_2026_raw_harmonizer_workbook.xlsx", lines[0])

    def test_a_clean_workbook_still_passes(self):
        write_book(self.path, [["p.dta", "age", "Age", "byte", "raw"]])
        snapshot = wm.load_metadata(self.survey)
        self.assertEqual("ready", snapshot["status"], snapshot["issues"])
        wm.assert_unchanged(snapshot)

    def test_a_leftover_readiness_workbook_no_longer_blocks(self):
        write_book(self.path, [["p.dta", "age", "Age", "byte", "raw"]])
        leftover = (self.survey / "Work" / "harmonization-readiness" / "varprofile"
                    / "output" / "tst_2026_raw_harmonizer_workbook.xlsx")
        write_book(leftover, [["p.dta", "age", "Old", "byte", "raw"]])
        snapshot = wm.load_metadata(self.survey)
        self.assertEqual("ready", snapshot["status"], snapshot["issues"])
        self.assertEqual(self.path, Path(snapshot["path"]))
        # Only the leftover: the run uses the dataset labels.
        self.path.unlink()
        self.assertEqual("missing", wm.load_metadata(self.survey)["status"])


if __name__ == "__main__":
    unittest.main()
