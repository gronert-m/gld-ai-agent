"""A refresh must retain review work and keep missing labels writable."""
from __future__ import annotations

import importlib.util
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import openpyxl
import pandas as pd
import pyreadstat

VARPROFILE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(VARPROFILE))
import build_profiles as bp
import python_profiles as pp
import reviewed_labels as rl
import workbook_labels as wl

SCRIPT = (bp.PROFILER_SOURCE / "scripts" / "build_harmonizer_workbook.py")
spec = importlib.util.spec_from_file_location("refresh_builder", SCRIPT)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def records(book, sheet):
    rows = list(book[sheet].values)
    return [dict(zip(rows[0], row)) for row in rows[1:]]


class TestWorkbookRefresh(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.survey = Path(self.tmp.name) / "AUD_2026_TEST"
        self.raw = self.survey / "Data" / "Stata"
        self.raw.mkdir(parents=True)
        self.out = self.survey / "Work"
        pyreadstat.write_dta(
            pd.DataFrame({"answer": [1, 2, 1, 2], "region": [1, 2, 1, 2]}),
            str(self.raw / "hh.dta"),
            column_labels={"region": "Region"},
            # Real labels on purpose. A label that only repeats its own
            # code is no longer a label, so the fixture would carry no
            # raw label at all and these tests would test nothing.
            variable_value_labels={"region": {1: "North", 2: "South"}})
        self.book = Path(self.build()["workbook"])

    def build(self):
        result = bp.build(self.survey, self.out, "", engine="python")
        self.assertEqual("built", result["status"], result["reason"])
        return result

    def proposals(self):
        return {"variables": {("hh.dta", "answer"): ("Answer", wl.SURE)},
                "values": {("hh.dta", "answer", "1"): ("Yes", wl.SURE),
                           ("hh.dta", "region", "1"): ("WRONG", wl.SURE)}}

    def test_missing_category_fills_and_literal_numeric_source_label_does_not(self):
        result = wl.apply(self.book, self.proposals())
        self.assertEqual(2, result["filled"])
        book = openpyxl.load_workbook(self.book)
        self.addCleanup(book.close)
        values = {(r["variable"], float(r["raw_value"])): r
                  for r in records(book, wl.VALUES_SHEET)}
        self.assertEqual("Yes", values[("answer", 1)]["value_label"])
        self.assertEqual(wl.SURE, values[("answer", 1)]["label_source"])
        self.assertEqual("North", str(values[("region", 1)]["value_label"]))
        self.assertEqual("raw", values[("region", 1)]["label_source"])
        self.assertIsNone(values[("answer", 2)]["value_label"])
        self.assertEqual("missing", values[("answer", 2)]["label_source"])

    def test_rerun_preserves_decisions_proposals_and_custom_sheet(self):
        wl.apply(self.book, self.proposals())
        book = openpyxl.load_workbook(self.book)
        sheet = book[wl.PROFILE_SHEET]
        head = {cell.value: cell.column for cell in sheet[1]}
        row = next(i for i in range(2, sheet.max_row + 1)
                   if sheet.cell(i, head["variable"]).value == "answer")
        for key, value in {"harmonizer_review_status": "approved",
                           "selected_gld_target": "lstatus",
                           "harmonizer_note": "Checked against page 4"}.items():
            sheet.cell(row, head[key]).value = value
        sheet.cell(1, sheet.max_column + 1).value = "reviewer"
        sheet.cell(row, sheet.max_column).value = "A. Reviewer"
        custom = book.create_sheet("my_calculations")
        custom["A1"] = "=1+1"
        custom["A1"].fill = openpyxl.styles.PatternFill("solid", fgColor="FFFF00")
        book.save(self.book)
        book.close()
        self.build()
        book = openpyxl.load_workbook(self.book)
        self.addCleanup(book.close)
        row = next(r for r in records(book, wl.PROFILE_SHEET) if r["variable"] == "answer")
        self.assertEqual("approved", row["harmonizer_review_status"])
        self.assertEqual("lstatus", row["selected_gld_target"])
        self.assertEqual("Checked against page 4", row["harmonizer_note"])
        self.assertEqual("A. Reviewer", row["reviewer"])
        self.assertEqual("Answer", row["variable_label"])
        self.assertEqual(wl.SURE, row["label_source"])
        value = next(r for r in records(book, wl.VALUES_SHEET)
                     if r["variable"] == "answer" and float(r["raw_value"]) == 1)
        self.assertEqual("Yes", value["value_label"])
        self.assertEqual(wl.SURE, value["label_source"])
        self.assertEqual("=1+1", book["my_calculations"]["A1"].value)
        self.assertEqual("00FFFF00", book["my_calculations"]["A1"].fill.fgColor.rgb)
        self.assertNotIn("review_archive", book.sheetnames)

    def test_script_failure_keeps_previous_workbook(self):
        before = self.book.read_bytes()
        original = pp._run_script
        def fail_workbook(exe, script, args, logs):
            if script.name == "build_harmonizer_workbook.py":
                return "simulated workbook build failure"
            return original(exe, script, args, logs)
        with mock.patch.object(pp, "_run_script", fail_workbook):
            result = bp.build(self.survey, self.out, "", engine="python")
        self.assertEqual("failed", result["status"])
        self.assertEqual(before, self.book.read_bytes())

    def test_write_failure_is_atomic(self):
        before = self.book.read_bytes()
        with mock.patch.object(pd.DataFrame, "to_excel", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                builder.write_workbook(self.book, self.fresh_sheets())
        self.assertEqual(before, self.book.read_bytes())
        self.assertEqual([], list(self.book.parent.glob("*.part.xlsx")))

    def test_concurrent_edit_keeps_the_newer_workbook(self):
        fresh = self.fresh_sheets()
        original_copy = builder.shutil.copy2
        newer = []
        def edit_during_copy(source, target):
            book = openpyxl.load_workbook(self.book)
            sheet = book[wl.PROFILE_SHEET]
            head = {c.value: c.column for c in sheet[1]}
            sheet.cell(2, head["harmonizer_note"]).value = "Newer review while refresh ran"
            book.save(self.book)
            book.close()
            newer.append(self.book.read_bytes())
            return original_copy(source, target)
        with mock.patch.object(builder.shutil, "copy2", edit_during_copy):
            with self.assertRaisesRegex(RuntimeError, "changed during refresh"):
                builder.write_workbook(self.book, fresh)
        self.assertEqual(newer[0], self.book.read_bytes())
        self.assertEqual([], list(self.book.parent.glob("*.part.xlsx")))

    def fresh_sheets(self):
        source = openpyxl.load_workbook(self.book)
        try:
            sheets = {name: pd.DataFrame(records(source, name))
                      for name in (wl.PROFILE_SHEET, wl.VALUES_SHEET)}
        finally:
            source.close()
        return sheets

    def test_changed_and_removed_review_rows_are_archived(self):
        wl.apply(self.book, self.proposals())
        book = openpyxl.load_workbook(self.book)
        sheet = book[wl.PROFILE_SHEET]
        head = {c.value: c.column for c in sheet[1]}
        for row in range(2, sheet.max_row + 1):
            sheet.cell(row, head["harmonizer_review_status"]).value = "approved"
            sheet.cell(row, head["harmonizer_note"]).value = "Keep this review"
        book.save(self.book)
        book.close()
        fresh = self.fresh_sheets()
        profile = fresh[wl.PROFILE_SHEET]
        fresh[wl.PROFILE_SHEET] = profile[profile.variable == "answer"].copy()
        fresh[wl.PROFILE_SHEET].loc[:, "total_obs"] = 20
        categories = fresh[wl.VALUES_SHEET]
        fresh[wl.VALUES_SHEET] = categories[categories.variable == "answer"].copy()
        builder.write_workbook(self.book, fresh)
        book = openpyxl.load_workbook(self.book)
        self.addCleanup(book.close)
        row = records(book, wl.PROFILE_SHEET)[0]
        self.assertEqual("needs_review", row["harmonizer_review_status"])
        self.assertEqual("Keep this review", row["harmonizer_note"])
        archived = records(book, "review_archive")
        self.assertTrue(any(r["variable"] == "region" and r["reason"] == "row no longer present"
                            and r.get("harmonizer_note") == "Keep this review" for r in archived))
        self.assertTrue(any(r["variable"] == "answer" and "total_obs" in r["reason"]
                            and r.get("harmonizer_review_status") == "approved" for r in archived))

    def test_stata_step_does_not_delete_the_previous_workbook(self):
        step = bp.PROFILER_SOURCE / "do" / "programs" / "03_build_harmonizer_workbook.do"
        self.assertNotIn('erase "${GLDVP_workbook_xlsx}"', step.read_text())

    def test_legacy_placeholders_marked_raw_become_missing(self):
        fresh = self.fresh_sheets()
        book = openpyxl.load_workbook(self.book)
        sheet = book[wl.VALUES_SHEET]
        head = {c.value: c.column for c in sheet[1]}
        for row in range(2, sheet.max_row + 1):
            if sheet.cell(row, head["variable"]).value == "answer":
                sheet.cell(row, head["value_label"]).value = str(
                    sheet.cell(row, head["raw_value"]).value)
                sheet.cell(row, head["label_source"]).value = "raw"
        book.save(self.book)
        book.close()
        builder.write_workbook(self.book, fresh)
        plan = wl.plan(self.book, self.proposals())
        self.assertEqual(2, plan["filled"])
        book = openpyxl.load_workbook(self.book)
        self.addCleanup(book.close)
        row = next(r for r in records(book, wl.VALUES_SHEET)
                   if r["variable"] == "region" and float(r["raw_value"]) == 1)
        self.assertEqual("North", str(row["value_label"]))
        self.assertEqual("raw", row["label_source"])

    def test_removed_actual_numeric_labels_are_archived_as_source_changes(self):
        fresh = self.fresh_sheets()
        profile = fresh[wl.PROFILE_SHEET]
        profile.loc[profile.variable == "region", "value_label_name"] = ""
        values = fresh[wl.VALUES_SHEET]
        values["value_label"] = values["value_label"].astype(object)
        values.loc[values.variable == "region", "value_label"] = ""
        values.loc[values.variable == "region", "label_source"] = "missing"
        builder.write_workbook(self.book, fresh)
        book = openpyxl.load_workbook(self.book)
        self.addCleanup(book.close)
        archived = [r for r in records(book, "review_archive")
                    if r["sheet"] == wl.VALUES_SHEET and r["variable"] == "region"]
        self.assertEqual(2, len(archived))
        self.assertTrue(all("value_label" in r["reason"] for r in archived))
        self.assertEqual({"North", "South"},
                         {str(r["value_label"]) for r in archived})

    def test_manual_label_in_missing_cell_remains_reviewed(self):
        fresh = self.fresh_sheets()
        book = openpyxl.load_workbook(self.book)
        sheet = book[wl.PROFILE_SHEET]
        head = {c.value: c.column for c in sheet[1]}
        for row in range(2, sheet.max_row + 1):
            if sheet.cell(row, head["variable"]).value == "answer":
                sheet.cell(row, head["variable_label"]).value = "My checked label"
        book.save(self.book)
        book.close()
        builder.write_workbook(self.book, fresh)
        book = openpyxl.load_workbook(self.book)
        self.addCleanup(book.close)
        row = next(r for r in records(book, wl.PROFILE_SHEET) if r["variable"] == "answer")
        self.assertEqual("My checked label", row["variable_label"])
        self.assertEqual("reviewed", row["label_source"])

    def test_new_raw_variable_label_clears_old_rejection_tombstone(self):
        proposals = {
            "variables": {("hh.dta", "answer"): ("Proposed answer", wl.REVIEWED)},
            "values": {}, "value_kinds": {},
        }
        wl.apply_review_decisions(
            self.book, proposals,
            [{"key": ("hh.dta", "answer"), "action": "reject"}],
        )
        pyreadstat.write_dta(
            pd.DataFrame({"answer": [1, 2, 1, 2], "region": [1, 2, 1, 2]}),
            str(self.raw / "hh.dta"),
            column_labels={"answer": "Authoritative survey answer",
                           "region": "Region"},
            variable_value_labels={"region": {1: "North", 2: "South"}},
        )

        self.build()

        book = openpyxl.load_workbook(self.book)
        self.addCleanup(book.close)
        answer = next(row for row in records(book, wl.PROFILE_SHEET)
                      if row["variable"] == "answer")
        self.assertEqual("Authoritative survey answer", answer["variable_label"])
        self.assertEqual("raw", answer["label_source"])
        self.assertNotEqual("rejected", answer.get("label_review_status"))
        exported = rl.build_artifact(self.survey, workbook_path=self.book)
        item = next(row for row in exported["variables"]
                    if row["source_variable"] == "answer")
        self.assertEqual("source_data", item["variable_label"]["provenance"])

    def test_new_raw_category_label_clears_old_approval(self):
        proposals = {
            "variables": {},
            "values": {("hh.dta", "answer", "1"): ("Proposed yes", wl.REVIEWED)},
            "value_kinds": {("hh.dta", "answer", "1"): "numeric"},
        }
        wl.apply_review_decisions(
            self.book, proposals,
            [{"key": ("hh.dta", "answer", "numeric:1e0"),
              "action": "accept"}],
        )
        pyreadstat.write_dta(
            pd.DataFrame({"answer": [1, 2, 1, 2], "region": [1, 2, 1, 2]}),
            str(self.raw / "hh.dta"),
            column_labels={"region": "Region"},
            variable_value_labels={
                "answer": {1: "Yes from source", 2: "No from source"},
                "region": {1: "North", 2: "South"},
            },
        )

        self.build()

        book = openpyxl.load_workbook(self.book)
        self.addCleanup(book.close)
        answer = next(row for row in records(book, wl.VALUES_SHEET)
                      if row["variable"] == "answer"
                      and float(row["raw_value"]) == 1)
        self.assertEqual("Yes from source", answer["value_label"])
        self.assertEqual("raw", answer["label_source"])
        self.assertNotEqual("approved", answer.get("label_review_status"))

    def test_legacy_human_category_label_without_provenance_is_preserved(self):
        fresh = self.fresh_sheets()
        book = openpyxl.load_workbook(self.book)
        sheet = book[wl.VALUES_SHEET]
        head = {cell.value: cell.column for cell in sheet[1]}
        for row in range(2, sheet.max_row + 1):
            if (sheet.cell(row, head["variable"]).value == "answer"
                    and float(sheet.cell(row, head["raw_value"]).value) == 1):
                sheet.cell(row, head["value_label"]).value = "Human label before provenance"
                sheet.cell(row, head["label_source"]).value = None
        book.save(self.book)
        book.close()
        builder.write_workbook(self.book, fresh)
        book = openpyxl.load_workbook(self.book)
        self.addCleanup(book.close)
        row = next(row for row in records(book, wl.VALUES_SHEET)
                   if row["variable"] == "answer" and float(row["raw_value"]) == 1)
        self.assertEqual("Human label before provenance", row["value_label"])
        self.assertEqual("reviewed", row["label_source"])

    def test_string_codes_and_nondefault_indices_keep_distinct_identities(self):
        path = self.book.with_name("string_harmonizer_workbook.xlsx")
        profile = pd.DataFrame([{
            "source_dataset": "hh.dta", "variable": "code", "variable_label": "Code",
            "storage_type": "str2", "value_label_name": "", "label_source": "raw",
            "harmonizer_review_status": "not_reviewed", "harmonizer_note": "",
        }], index=[8])
        categories = pd.DataFrame([{
            "source_dataset": "hh.dta", "variable": "code", "variable_label": "Code",
            "raw_value": code, "value_label": code, "label_source": "raw", "n_obs": 2,
            "harmonizer_note": "",
        } for code in ("01", "1")], index=[4, 7])
        fresh = {wl.PROFILE_SHEET: profile, wl.VALUES_SHEET: categories}
        builder.write_workbook(path, {k: v.copy() for k, v in fresh.items()})
        book = openpyxl.load_workbook(path)
        sheet = book[wl.VALUES_SHEET]
        head = {cell.value: cell.column for cell in sheet[1]}
        sheet.cell(2, head["harmonizer_note"]).value = "Review for 01 only"
        book.save(path)
        book.close()
        builder.write_workbook(path, fresh)
        book = openpyxl.load_workbook(path)
        self.addCleanup(book.close)
        result = records(book, wl.VALUES_SHEET)
        self.assertEqual(["01", "1"], [r["raw_value"] for r in result])
        self.assertEqual("Review for 01 only", result[0]["harmonizer_note"])
        self.assertIsNone(result[1]["harmonizer_note"])
        self.assertEqual(1, len(records(book, wl.PROFILE_SHEET)))

    def test_category_changes_reopen_approval_even_when_summary_stats_match(self):
        dataset = self.raw / "hh.dta"
        pyreadstat.write_dta(pd.DataFrame({"answer": [1, 2, 5, 6] * 2}), str(dataset))
        self.build()
        book = openpyxl.load_workbook(self.book)
        sheet = book[wl.PROFILE_SHEET]
        head = {c.value: c.column for c in sheet[1]}
        sheet.cell(2, head["harmonizer_review_status"]).value = "approved"
        sheet.cell(2, head["harmonizer_note"]).value = "Approved categories 1,2,5,6"
        book.save(self.book)
        book.close()
        pyreadstat.write_dta(pd.DataFrame({"answer": [1, 3, 4, 6] * 2}), str(dataset))
        self.build()
        book = openpyxl.load_workbook(self.book)
        self.addCleanup(book.close)
        row = records(book, wl.PROFILE_SHEET)[0]
        self.assertEqual("needs_review", row["harmonizer_review_status"])
        self.assertEqual("Approved categories 1,2,5,6", row["harmonizer_note"])
        history = [r for r in records(book, "review_archive")
                   if r["sheet"] == wl.PROFILE_SHEET and r["variable"] == "answer"]
        self.assertTrue(any(r["reason"] == "category values changed"
                            and r["harmonizer_review_status"] == "approved"
                            for r in history))

    def test_digit_only_string_codes_survive_dta_csv_workbook_and_refresh(self):
        pyreadstat.write_dta(pd.DataFrame({"code": ["01", "1"] * 4}),
                            str(self.raw / "hh.dta"))
        self.build()
        book = openpyxl.load_workbook(self.book)
        sheet = book[wl.VALUES_SHEET]
        head = {cell.value: cell.column for cell in sheet[1]}
        note_column = sheet.max_column + 1
        sheet.cell(1, note_column).value = "harmonizer_note"
        for row in range(2, sheet.max_row + 1):
            if sheet.cell(row, head["raw_value"]).value == "01":
                sheet.cell(row, note_column).value = "Keep zero"
        book.save(self.book)
        book.close()
        self.build()
        book = openpyxl.load_workbook(self.book)
        self.addCleanup(book.close)
        found = {row["raw_value"]: row for row in records(book, wl.VALUES_SHEET)}
        self.assertEqual({"01", "1"}, set(found))
        self.assertEqual("Keep zero", found["01"]["harmonizer_note"])
        self.assertIsNone(found["1"]["harmonizer_note"])
        self.assertEqual({"string"}, {row["value_kind"] for row in found.values()})


class TestIdentityValidation(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path = self.root / "review.xlsx"

    def sheets(self, codes=("01", "1"), storage="str200"):
        profile = pd.DataFrame([{
            "source_dataset": "NA.dta", "variable": "NA", "variable_label": "N/A",
            "storage_type": storage, "value_label_name": "", "total_obs": len(codes),
            "harmonizer_review_status": "not_reviewed", "harmonizer_note": "",
        }])
        categories = pd.DataFrame([{
            "source_dataset": "NA.dta", "variable": "NA", "variable_label": "N/A",
            "raw_value": code, "value_label": code, "n_obs": 1,
        } for code in codes])
        return {wl.PROFILE_SHEET: profile, wl.VALUES_SHEET: categories}

    def test_csv_reader_preserves_pure_digit_strings_and_only_parses_statistics(self):
        sheets = self.sheets()
        for name, frame in sheets.items():
            path = self.root / f"{name}.csv"
            frame.to_csv(path, index=False)
            sheets[name] = builder.read_csv_flexible(path)
        self.assertEqual(["01", "1"], sheets[wl.VALUES_SHEET].raw_value.tolist())
        self.assertEqual("N/A", sheets[wl.PROFILE_SHEET].variable_label.iloc[0])
        self.assertEqual("NA", sheets[wl.PROFILE_SHEET].variable.iloc[0])
        self.assertEqual([1, 1], sheets[wl.VALUES_SHEET].n_obs.tolist())
        builder.prepare_labels(sheets[wl.PROFILE_SHEET], sheets[wl.VALUES_SHEET])
        builder.write_workbook(self.path, sheets)
        book = openpyxl.load_workbook(self.path)
        self.addCleanup(book.close)
        self.assertEqual(["01", "1"], [row["raw_value"] for row in records(book, wl.VALUES_SHEET)])

    def test_source_text_round_trips_without_cleaning_or_formula_interpretation(self):
        codes = ["NA", "N/A", " leading ", '"quoted"\tand\nline', "=1+1",
                 "x" * 100 + "1", "x" * 100 + "2"]
        sheets = self.sheets(codes)
        for name, frame in sheets.items():
            path = self.root / f"{name}.csv"
            frame.to_csv(path, index=False)
            sheets[name] = builder.read_csv_flexible(path)
        builder.prepare_labels(sheets[wl.PROFILE_SHEET], sheets[wl.VALUES_SHEET])
        builder.write_workbook(self.path, sheets)
        book = openpyxl.load_workbook(self.path)
        self.addCleanup(book.close)
        self.assertEqual(codes, [row["raw_value"] for row in records(book, wl.VALUES_SHEET)])
        sheet = book[wl.VALUES_SHEET]
        headers = {cell.value: cell.column for cell in sheet[1]}
        self.assertTrue(all(sheet.cell(row, headers["raw_value"]).data_type == "s"
                            for row in range(2, sheet.max_row + 1)))
        self.assertEqual("s", sheet.cell(6, headers["value_label"]).data_type)

    def test_first_build_rejects_duplicate_profile_and_category_identities(self):
        for name in (wl.PROFILE_SHEET, wl.VALUES_SHEET):
            with self.subTest(sheet=name):
                sheets = self.sheets()
                sheets[name] = pd.concat([sheets[name], sheets[name].iloc[[0]]], ignore_index=True)
                with self.assertRaisesRegex(ValueError, "duplicate review identity"):
                    builder.write_workbook(self.path, sheets)
                self.assertFalse(self.path.exists())

    def test_existing_workbook_without_generated_sheets_still_validates(self):
        book = openpyxl.Workbook()
        book.save(self.path)
        book.close()
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "duplicate review identity"):
            builder.write_workbook(self.path, self.sheets(["01", "01"]))
        self.assertEqual(before, self.path.read_bytes())

    def test_unknown_or_conflicting_category_type_fails_without_guessing(self):
        with self.assertRaisesRegex(ValueError, "value type is unknown"):
            builder.write_workbook(self.path, self.sheets(storage=""))
        sheets = self.sheets()
        sheets[wl.VALUES_SHEET]["value_kind"] = "numeric"
        with self.assertRaisesRegex(ValueError, "conflicts with storage_type"):
            builder.write_workbook(self.path, sheets)

    def test_numeric_keys_are_exact_and_integral_aliases_are_duplicates(self):
        codes = ["1", "1.5", "9007199254740992", "9007199254740993",
                 "1234567890123456789012345678901", "1234567890123456789012345678902"]
        builder.write_workbook(self.path, self.sheets(codes, storage="double"))
        book = openpyxl.load_workbook(self.path)
        self.addCleanup(book.close)
        self.assertEqual(codes, [row["raw_value"] for row in records(book, wl.VALUES_SHEET)])
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "duplicate review identity"):
            builder.write_workbook(self.path, self.sheets(["1", "1.0"], storage="double"))
        self.assertEqual(before, self.path.read_bytes())

    def test_category_without_profile_is_rejected(self):
        sheets = self.sheets()
        sheets[wl.VALUES_SHEET].loc[0, "variable"] = "other"
        with self.assertRaisesRegex(ValueError, "category has no variable profile"):
            builder.write_workbook(self.path, sheets)

    def test_legacy_numeric_cells_for_string_codes_are_not_guessed(self):
        fresh = self.sheets()
        builder.write_workbook(self.path, fresh)
        book = openpyxl.load_workbook(self.path)
        sheet = book[wl.VALUES_SHEET]
        headers = {cell.value: cell.column for cell in sheet[1]}
        sheet.cell(2, headers["raw_value"]).value = 1
        book.save(self.path)
        book.close()
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "not stored as text"):
            builder.write_workbook(self.path, fresh)
        self.assertEqual(before, self.path.read_bytes())

    def test_excel_cell_limit_fails_without_truncating_or_replacing_workbook(self):
        builder.write_workbook(self.path, self.sheets())
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "exceeds Excel's text cell limit"):
            builder.write_workbook(self.path, self.sheets(["x" * 32768]))
        self.assertEqual(before, self.path.read_bytes())

    def test_cli_completion_receipt_identifies_the_published_workbook(self):
        sheets = self.sheets()
        profile = self.root / "profile.csv"
        categories = self.root / "categories.csv"
        candidates = self.root / "candidates.csv"
        sheets[wl.PROFILE_SHEET].to_csv(profile, index=False)
        sheets[wl.VALUES_SHEET].to_csv(categories, index=False)
        pd.DataFrame(columns=["candidate_strength"]).to_csv(candidates, index=False)
        with mock.patch.object(sys, "argv", ["builder", "--profile-csv", str(profile),
                "--categorical-csv", str(categories), "--candidate-csv", str(candidates),
                "--out-xlsx", str(self.path), "--build-id", "current-build"]):
            self.assertEqual(0, builder.main())
        receipt = json.loads(self.path.with_suffix(".built.json").read_text())
        self.assertEqual("current-build", receipt["build_id"])
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(),
                         receipt["workbook_sha256"])
        book = openpyxl.load_workbook(self.path, read_only=True)
        self.addCleanup(book.close)
        marker = book[builder.BUILD_MARKER_SHEET]
        self.assertEqual("veryHidden", marker.sheet_state)
        self.assertEqual(
            [("key", "value"), ("schema_version", "1"),
             ("build_id", "current-build")],
            list(marker.values),
        )

    def test_unidentified_refresh_removes_a_stale_reserved_marker(self):
        sheets = self.sheets()
        builder.write_workbook(self.path, sheets, build_id="old-build")
        marked = openpyxl.load_workbook(self.path, read_only=True)
        try:
            self.assertIn(builder.BUILD_MARKER_SHEET, marked.sheetnames)
        finally:
            marked.close()

        builder.write_workbook(self.path, sheets)

        refreshed = openpyxl.load_workbook(self.path, read_only=True)
        try:
            self.assertNotIn(builder.BUILD_MARKER_SHEET, refreshed.sheetnames)
        finally:
            refreshed.close()



class TestAnAcceptedLabelOverANameSurvivesARefresh(unittest.TestCase):
    """region's label in the file is "Region", which only repeats the
    name (category_labels.is_name_as_label). An accepted proposal fills
    it. A rebuild of the workbook keeps the accepted label, as it keeps
    one that filled a blank cell, and archives nothing. A real label that
    the source carries later wins, and the proposal goes to the archive.
    """

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.survey = Path(holder.name) / "AUD_2026_TEST"
        self.raw = self.survey / "Data" / "Stata"
        self.raw.mkdir(parents=True)
        self.out = self.survey / "Work"
        self.write_data("Region")
        self.book = Path(self.build()["workbook"])
        wl.apply(self.book, {"variables": {("hh.dta", "region"): (
            "Region of residence", wl.SURE)}, "values": {}})

    def write_data(self, region_label):
        pyreadstat.write_dta(
            pd.DataFrame({"answer": [1, 2, 1, 2], "region": [1, 2, 1, 2]}),
            str(self.raw / "hh.dta"),
            column_labels={"answer": "Answer to the question",
                           "region": region_label},
            variable_value_labels={"region": {1: "North", 2: "South"}})

    def build(self):
        result = bp.build(self.survey, self.out, "", engine="python")
        self.assertEqual("built", result["status"], result["reason"])
        return result

    def region(self):
        book = openpyxl.load_workbook(self.book)
        try:
            row = next(r for r in records(book, wl.PROFILE_SHEET)
                       if r["variable"] == "region")
            archived = ([r for r in records(book, "review_archive")
                         if r["variable"] == "region"
                         and r["sheet"] == wl.PROFILE_SHEET]
                        if "review_archive" in book.sheetnames else [])
        finally:
            book.close()
        return (row["variable_label"], row["label_source"]), archived

    def test_the_accepted_label_survives_a_rebuild(self):
        self.assertEqual(("Region of residence", wl.SURE), self.region()[0])
        self.build()
        label, archived = self.region()
        self.assertEqual(("Region of residence", wl.SURE), label)
        self.assertEqual([], archived)

    def test_a_real_label_the_source_carries_later_wins(self):
        self.write_data("Region of the household")
        self.build()
        label, archived = self.region()
        self.assertEqual(("Region of the household", "raw"), label)
        self.assertTrue(any(r["variable_label"] == "Region of residence"
                            and "variable_label" in r["reason"]
                            for r in archived), archived)

    def test_the_builder_rule_is_the_rule_of_the_label_check(self):
        import category_labels

        for name, label in (("q1_03", "Q1.03"), ("region", "Region"),
                            ("hh_size", "HH SIZE"), ("sex", "Sex of the person"),
                            ("age", ""), ("age", None), ("v1", "V 1"),
                            ("q1_03", "Q1.03 Age of the member")):
            with self.subTest(label=label):
                self.assertEqual(
                    category_labels.is_name_as_label(name, label),
                    builder.label_repeats_name(name, label))


if __name__ == "__main__":
    unittest.main()
