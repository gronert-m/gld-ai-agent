#!/usr/bin/env python3
"""Writing proposed labels into the harmonizer workbook.

The raw .dta files are not touched by any of this. The target is the
workbook the variable profiler builds.

The one rule every test here defends: a label the NSO delivered is never
overwritten. Only a blank cell is ever filled, and every row says where
its label came from, so the workbook can never claim the dataset carries
a label it does not carry.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import openpyxl

import workbook_labels as wl

PROFILE_HEAD = ["source_dataset", "variable", "variable_label", "storage_type"]
VALUES_HEAD = ["source_dataset", "variable", "variable_label", "raw_value",
               "value_label", "n_obs"]


def build_workbook(path: Path, profile_rows, value_rows,
                   with_source: bool = False) -> Path:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = wl.PROFILE_SHEET
    sheet.append(PROFILE_HEAD + ([wl.SOURCE_COLUMN] if with_source else []))
    for row in profile_rows:
        sheet.append(list(row))
    values = book.create_sheet(wl.VALUES_SHEET)
    values.append(VALUES_HEAD + ([wl.SOURCE_COLUMN] if with_source else []))
    for row in value_rows:
        values.append(list(row))
    book.save(path)
    book.close()
    return path


def read_sheet(path: Path, name: str):
    book = openpyxl.load_workbook(path, read_only=True)
    sheet = book[name]
    rows = sheet.iter_rows(values_only=True)
    head = list(next(rows))
    body = [list(r) for r in rows]
    book.close()
    return head, body


class WorkbookCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.book = build_workbook(
            self.tmp / "geo_2023_harmonizer_workbook.xlsx",
            profile_rows=[
                ["hh.dta", "age", "Age of the person", "int"],
                ["hh.dta", "sex", None, "byte"],
                ["hh.dta", "region", "", "byte"],
                ["other.dta", "sex", None, "byte"],
            ],
            value_rows=[
                ["hh.dta", "sex", None, 1, None, 40],
                ["hh.dta", "sex", None, 2, "Female", 60],
                ["hh.dta", "sex", None, 9, None, 3],
            ])

    def proposals(self, sure=(), unsure=(), dataset="S_V01_M/Data/Stata/hh.dta"):
        """Load one fixture's variable labels and category labels.

        A model proposes variable labels only, so any proposed_value_labels
        an entry carries here is written into a separate exact report with
        source evidence. That is the one path a category label still takes
        into the workbook.
        """
        path = self.tmp / "document_label_proposals.json"
        exact_entries = []

        def model_entry(entry):
            mapping = entry.get("proposed_value_labels")
            if isinstance(mapping, dict) and mapping:
                exact_entries.append({
                    "variable": entry.get("variable"),
                    "resolution_kind": "exact",
                    "proposed_value_labels": mapping,
                    "value_labels_source": "Data/Original/hh.sav",
                })
            return {key: value for key, value in entry.items()
                    if key != "proposed_value_labels"}

        path.write_text(json.dumps({
            "dataset": dataset,
            "proposals_sure": [model_entry(entry) for entry in sure],
            "proposals_unsure": [model_entry(entry) for entry in unsure],
        }), encoding="utf-8")
        if not exact_entries:
            return wl.load_proposals([path])
        exact_path = self.tmp / "variable_completeness.json"
        exact_path.write_text(json.dumps({
            "dataset": dataset, "variables": exact_entries}), encoding="utf-8")
        return wl.load_proposals([path], exact_paths=[exact_path])

    def profile(self):
        return read_sheet(self.book, wl.PROFILE_SHEET)

    def values(self):
        return read_sheet(self.book, wl.VALUES_SHEET)


class TestFindingTheWorkbook(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "GEO_2024_LFS"
        # CHANGED (2026-09-25, fix4): the folder was Work/pilot. The run
        # now reads the workbook only in Work/harmonization-prep/varprofile/
        # output, where prep writes it (the owner's rule of 2026-09-25).
        self.work = (self.survey / "GEO_2024_LFS_V01_M_V01_A_GLD" / "Work"
                     / "harmonization-prep" / "varprofile" / "output")
        self.work.mkdir(parents=True)

    def test_it_finds_a_workbook_under_work(self) -> None:
        # CHANGED (2026-09-25, fix4): the name was any
        # *_harmonizer_workbook.xlsx. The run now reads the one exact name
        # that prep writes: "geo_2024_lfs_raw" is the stub of GEO_2024_LFS.
        target = self.work / "geo_2024_lfs_raw_harmonizer_workbook.xlsx"
        target.write_bytes(b"x")
        self.assertEqual([target], wl.find_workbooks(self.survey))

    def test_no_workbook_is_an_empty_list_not_an_error(self) -> None:
        """The profiler is a separate manual step. A survey it never ran
        for is a plain skip, never a fault."""
        self.assertEqual([], wl.find_workbooks(self.survey))

    def test_a_survey_folder_that_does_not_exist_is_empty(self) -> None:
        self.assertEqual([], wl.find_workbooks(self.survey / "nope"))

    def test_an_excel_lock_file_is_not_a_workbook(self) -> None:
        (self.work / "~$geo_harmonizer_workbook.xlsx").write_bytes(b"x")
        self.assertEqual([], wl.find_workbooks(self.survey))

    def test_a_workbook_outside_work_is_not_picked_up(self) -> None:
        loose = self.survey / "geo_2024_harmonizer_workbook.xlsx"
        loose.write_bytes(b"x")
        self.assertEqual([], wl.find_workbooks(self.survey))

    def test_two_workbooks_are_both_returned_so_nobody_guesses(self) -> None:
        # CHANGED (2026-09-25, fix4): both workbooks were returned, so the
        # caller refused to guess. The run now reads one exact path (the
        # owner's rule of 2026-09-25), so no guess is possible: only the
        # workbook with the name that prep writes is returned.
        first = self.work / "a_harmonizer_workbook.xlsx"
        second = self.work / "geo_2024_lfs_raw_harmonizer_workbook.xlsx"
        first.write_bytes(b"x")
        second.write_bytes(b"x")
        self.assertEqual([second], wl.find_workbooks(self.survey))

    def test_a_leftover_workbook_in_the_readiness_folder_is_ignored(self):
        """An earlier layout left workbooks in Work/harmonization-readiness.
        The run reads only the folder of prep, so the leftover is not a
        second workbook."""
        leftover = (self.survey / "GEO_2024_LFS_V01_M_V01_A_GLD" / "Work"
                    / "harmonization-readiness" / "varprofile" / "output"
                    / "geo_2024_harmonizer_workbook.xlsx")
        leftover.parent.mkdir(parents=True)
        leftover.write_bytes(b"x")
        self.assertEqual([], wl.find_workbooks(self.survey))
        target = self.work / "geo_2024_lfs_raw_harmonizer_workbook.xlsx"
        target.write_bytes(b"x")
        self.assertEqual([target], wl.find_workbooks(self.survey))

    def test_the_pilot_prep_and_the_search_compute_one_path(self):
        """The survey folder, its harmonized folder and its master folder
        give the same exact path, and it is the path where prep writes
        the workbook (build_profiles.workbook_path of the prep folder)."""
        import build_profiles
        harmonized = self.survey / "GEO_2024_LFS_V01_M_V01_A_GLD"
        master = self.survey / "GEO_2024_LFS_V01_M"
        master.mkdir()
        prep = harmonized / "Work" / "harmonization-prep"
        expected = build_profiles.workbook_path(
            prep / "varprofile", build_profiles.output_stub(self.survey))
        self.assertEqual(self.work / "geo_2024_lfs_raw_harmonizer_workbook.xlsx",
                         expected)
        for spelling in (self.survey, harmonized, master):
            self.assertEqual(expected, wl.prep_workbook_path(spelling), spelling)

    def test_the_build_receipt_names_the_workbook_inside_the_folder(self):
        receipt = self.work / "geo_2024_lfs_raw_build.json"
        receipt.write_text(json.dumps(
            {"workbook": "renamed_harmonizer_workbook.xlsx"}), encoding="utf-8")
        self.assertEqual(self.work / "renamed_harmonizer_workbook.xlsx",
                         wl.prep_workbook_path(self.survey))
        # A receipt that points outside the folder is not followed.
        receipt.write_text(json.dumps(
            {"workbook": "../../x_harmonizer_workbook.xlsx"}), encoding="utf-8")
        self.assertEqual(self.work / "geo_2024_lfs_raw_harmonizer_workbook.xlsx",
                         wl.prep_workbook_path(self.survey))

    def test_assembled_workbook_is_not_a_raw_label_target(self):
        assembled = self.survey / "Work" / "assembled-varprofile" / "output" / "survey_assembled_harmonizer_workbook.xlsx"
        assembled.parent.mkdir(parents=True)
        assembled.touch()
        self.assertEqual([], wl.find_workbooks(self.survey))


class TestReadingTheProposals(WorkbookCase):
    def test_the_join_is_on_the_dataset_file_name(self) -> None:
        """The proposals hold a survey-relative path, the workbook holds a
        bare file name."""
        found = self.proposals(sure=[{"variable": "sex",
                                      "proposed_variable_label": "Sex"}])
        self.assertIn(("hh.dta", "sex"), found["variables"])

    def test_sure_and_unsure_are_both_carried_and_marked(self) -> None:
        found = self.proposals(
            sure=[{"variable": "sex", "proposed_variable_label": "Sex"}],
            unsure=[{"variable": "region", "proposed_variable_label": "Region?"}])
        self.assertEqual(wl.SURE, found["variables"][("hh.dta", "sex")][1])
        self.assertEqual(wl.UNSURE, found["variables"][("hh.dta", "region")][1])

    def test_proposal_codes_keep_their_spelling_until_the_source_type_is_known(self) -> None:
        found = self.proposals(sure=[{
            "variable": "sex", "proposed_variable_label": "Sex",
            "proposed_value_labels": {"1": "Male", "2.0": "Female"}}])
        self.assertIn(("hh.dta", "sex", "1"), found["values"])
        self.assertIn(("hh.dta", "sex", "2.0"), found["values"])

    def test_a_damaged_report_is_skipped_not_fatal(self) -> None:
        bad = self.tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        good = self.tmp / "document_label_proposals.json"
        good.write_text(json.dumps({
            "dataset": "hh.dta",
            "proposals_sure": [{"variable": "sex",
                                "proposed_variable_label": "Sex"}]}))
        found = wl.load_proposals([bad, good, self.tmp / "missing.json"])
        self.assertIn(("hh.dta", "sex"), found["variables"])


class TestThePlanWritesNothing(WorkbookCase):
    def test_planning_leaves_the_file_alone(self) -> None:
        before = self.book.read_bytes()
        wl.plan(self.book, self.proposals(
            sure=[{"variable": "sex", "proposed_variable_label": "Sex"}]))
        self.assertEqual(before, self.book.read_bytes())

    def test_the_plan_counts_what_would_be_filled(self) -> None:
        outcome = wl.plan(self.book, self.proposals(
            sure=[{"variable": "sex", "proposed_variable_label": "Sex",
                   "proposed_value_labels": {"1": "Male", "9": "Not stated"}}]))
        self.assertEqual(1, outcome["sheets"][wl.PROFILE_SHEET]["filled"])
        self.assertEqual(2, outcome["sheets"][wl.VALUES_SHEET]["filled"])

    def test_a_missing_sheet_is_recorded_not_raised(self) -> None:
        book = openpyxl.Workbook()
        book.active.title = "something_else"
        path = self.tmp / "thin_harmonizer_workbook.xlsx"
        book.save(path)
        book.close()
        outcome = wl.plan(path, {"variables": {}, "values": {}})
        self.assertIn(wl.PROFILE_SHEET, outcome["missing"])
        self.assertIn(wl.VALUES_SHEET, outcome["missing"])


class TestExactRecoveries(WorkbookCase):
    def exact_report(self, entries, *, dataset="Data/Stata/hh.dta", name="exact.json"):
        path = self.tmp / name
        path.write_text(json.dumps({"dataset": dataset, "variables": entries}), encoding="utf-8")
        return path

    def exact_entry(self, **changes):
        return {"variable": "sex", "resolution_kind": "exact",
                "proposed_variable_label": "Sex from source",
                "proposed_value_labels": {"1": "Male", "2": "Other text", "9": "Not stated"},
                "variable_label_source": "Programs/prep.do",
                "value_labels_source": "Data/Original/hh.sav", **changes}

    def test_exact_recovery_fills_gaps_marks_provenance_and_is_idempotent(self):
        path = self.exact_report([self.exact_entry()])
        loaded = wl.load_exact_proposals([path])
        self.assertEqual(["Programs/prep.do"], loaded["exact_sources"]["variables"][("hh.dta", "sex")])
        outcome = wl.apply(self.book, loaded)
        self.assertEqual(3, outcome["filled"])
        self.assertEqual(3, outcome["recovered_exact"])
        self.assertEqual(1, outcome["sheets"][wl.PROFILE_SHEET]["recovered_exact"])
        self.assertEqual(0, outcome["sheets"][wl.PROFILE_SHEET]["sure"])
        head, rows = self.profile()
        self.assertEqual(wl.RECOVERED, rows[1][head.index(wl.SOURCE_COLUMN)])
        head, rows = self.values()
        self.assertEqual("Male", rows[0][head.index("value_label")])
        self.assertEqual(wl.RECOVERED, rows[0][head.index(wl.SOURCE_COLUMN)])
        self.assertEqual("Female", rows[1][head.index("value_label")])
        self.assertEqual(wl.UNKNOWN,
                         rows[1][head.index(wl.SOURCE_COLUMN)])
        second = wl.apply(self.book, loaded)
        self.assertFalse(second["written"])
        self.assertEqual(0, second["recovered_exact"])

    def test_only_exact_rows_with_field_specific_evidence_are_loaded(self):
        variants = [
            self.exact_entry(variable="model", resolution_kind="inferred"),
            self.exact_entry(variable="missing", variable_label_source=None, value_labels_source=None),
            self.exact_entry(variable="unknown", variable_label_source="unknown source",
                             value_labels_source="unknown source", resolved_from="other.do"),
            self.exact_entry(variable="var_only", value_labels_source=None),
            self.exact_entry(variable="values_only", variable_label_source=None),
        ]
        loaded = wl.load_exact_proposals([self.exact_report(variants)])
        self.assertEqual({("hh.dta", "var_only")}, set(loaded["variables"]))
        self.assertEqual({("hh.dta", "values_only", code) for code in ("1", "2", "9")},
                         set(loaded["values"]))

    def test_legacy_resolved_from_is_supported_but_unknown_is_not(self):
        entry = self.exact_entry(variable_label_source=None, value_labels_source=None,
                                 resolved_from="Programs/legacy.do")
        loaded = wl.load_exact_proposals([self.exact_report([entry])])
        self.assertEqual(wl.RECOVERED, loaded["variables"][("hh.dta", "sex")][1])
        entry["resolved_from"] = "unknown source"
        rejected = wl.load_exact_proposals([self.exact_report([entry])])
        self.assertEqual({}, rejected["variables"])
        self.assertEqual({}, rejected["values"])

    def test_exact_wins_and_a_model_category_label_is_never_used(self):
        """An old report can still carry proposed_value_labels in a model
        bucket. The loader takes the variable label from the exact source
        and takes no category label from the model at all."""
        exact = self.exact_report([self.exact_entry(proposed_value_labels={"1": "Exact male"})])
        model = self.tmp / "model.json"
        model.write_text(json.dumps({"dataset": "Data/Stata/hh.dta", "proposals_sure": [{
            "variable": "sex", "proposed_variable_label": "Model sex",
            "proposed_value_labels": {"1": "Model male", "1.0": "Model alias", "9": "Model unknown"},
        }]}))
        loaded = wl.load_proposals([model], exact_paths=[exact])
        self.assertEqual(("Sex from source", wl.RECOVERED), loaded["variables"][("hh.dta", "sex")])
        self.assertEqual({("hh.dta", "sex", "1")}, set(loaded["values"]),
                         "only the exact category recovery is loaded")
        outcome = wl.apply(self.book, loaded)
        self.assertEqual(2, outcome["recovered_exact"])
        head, rows = self.values()
        self.assertEqual("Exact male", rows[0][head.index("value_label")])
        self.assertIsNone(rows[2][head.index("value_label")],
                          "code 9 was named by the model alone, so it stays blank")

    def test_collisions_across_exact_and_model_reports_withhold_both(self):
        exact = self.exact_report([self.exact_entry()], dataset="Q1/hh.dta")
        model = self.tmp / "model.json"
        model.write_text(json.dumps({"dataset": "Q2/hh.dta", "proposals_sure": [{
            "variable": "sex", "proposed_variable_label": "From Q2"}]}))
        loaded = wl.load_proposals([model], exact_paths=[exact])
        self.assertEqual(["hh.dta"], loaded["collided_datasets"])
        self.assertEqual({}, loaded["variables"])
        self.assertEqual({}, loaded["values"])
        self.assertEqual({"variables": {}, "values": {}}, loaded["exact_sources"])

    def test_collisions_between_exact_reports_withhold_both(self):
        paths = [self.exact_report([self.exact_entry()], dataset=f"{q}/hh.dta", name=f"{q}.json")
                 for q in ("Q1", "Q2")]
        loaded = wl.load_exact_proposals(paths)
        self.assertEqual(["hh.dta"], loaded["collided_datasets"])
        self.assertEqual({}, loaded["variables"])

    def test_windows_report_paths_and_literal_string_codes_are_preserved(self):
        codes = ["01", "1", " 1", "NA", "N/A"]
        self.book = build_workbook(self.tmp / "strings.xlsx",
            [["hh.dta", "code", "Code of the item", "str3"]],
            [["hh.dta", "code", "Code", code, None, 2] for code in codes])
        exact = self.exact_report([self.exact_entry(variable="code",
            proposed_value_labels={code: f"Label {i}" for i, code in enumerate(codes)})],
            dataset="Data\\Stata\\hh.dta")
        loaded = wl.load_exact_proposals([exact])
        self.assertEqual(set(codes), {key[2] for key in loaded["values"]})
        outcome = wl.apply(self.book, loaded)
        self.assertEqual(len(codes), outcome["recovered_exact"])
        head, rows = self.values()
        self.assertEqual([f"Label {i}" for i in range(len(codes))],
                         [row[head.index("value_label")] for row in rows])

    def test_string_recoveries_require_their_own_evidence_not_resolution_kind(self):
        entries = [{"variable": "code", "resolution_kind": None,
                    "string_value_labels": {"01": "Leading zero", "1": "Plain one", "NA": "Not applicable"},
                    "string_labels_source": "Doc/codebook.xml (DDI)",
                    "proposed_variable_label": "Not independently evidenced"},
                   {"variable": "missing_source", "string_value_labels": {"1": "Do not apply"},
                    "resolved_from": "Programs/unrelated.do"},
                   {"variable": "unknown_source", "string_value_labels": {"1": "Do not apply"},
                    "string_labels_source": "unknown source"}]
        loaded = wl.load_exact_proposals([self.exact_report(entries)])
        expected = {("hh.dta", "code", code) for code in ("01", "1", "NA")}
        self.assertEqual(expected, set(loaded["values"]))
        self.assertEqual({}, loaded["variables"])
        self.assertTrue(all(value[1] == wl.RECOVERED for value in loaded["values"].values()))
        self.assertEqual({key: "string" for key in expected}, loaded["value_kinds"])
        self.assertEqual(["Doc/codebook.xml (DDI)"],
                         loaded["exact_sources"]["values"][("hh.dta", "code", "01")])

    def test_evidenced_string_mappings_fill_only_exact_string_workbook_codes(self):
        codes = ["01", "1", "NA"]
        self.book = build_workbook(self.tmp / "string-source.xlsx",
            [["hh.dta", "code", "Code", "str2"]],
            [["hh.dta", "code", "Code", code, None, 2] for code in codes])
        path = self.exact_report([{"variable": "code",
            "string_value_labels": {"01": "Leading zero", "1": "Plain one", "NA": "Not applicable"},
            "string_labels_source": "Programs/labels.sps (SPSS syntax)"}])
        loaded = wl.load_exact_proposals([path])
        outcome = wl.apply(self.book, loaded)
        self.assertEqual(3, outcome["recovered_exact"])
        head, rows = self.values()
        self.assertEqual(codes, [row[head.index("raw_value")] for row in rows])
        self.assertEqual(["Leading zero", "Plain one", "Not applicable"],
                         [row[head.index("value_label")] for row in rows])
        self.assertTrue(all(row[head.index(wl.SOURCE_COLUMN)] == wl.RECOVERED for row in rows))
        numeric = build_workbook(self.tmp / "numeric-source.xlsx",
            [["hh.dta", "code", "Code", "byte"]],
            [["hh.dta", "code", "Code", 1, None, 2]])
        before = numeric.read_bytes()
        with self.assertRaisesRegex(ValueError, "label source type.*conflicts"):
            wl.apply(numeric, loaded)
        self.assertEqual(before, numeric.read_bytes())

    def test_conflicting_exact_recoveries_are_rejected(self):
        paths = [self.exact_report([self.exact_entry(proposed_variable_label=label)], name=f"{i}.json")
                 for i, label in enumerate(("Sex", "Different concept"))]
        before = self.book.read_bytes()
        with self.assertRaisesRegex(ValueError, "conflicting exact label recoveries"):
            wl.load_exact_proposals(paths)
        self.assertEqual(before, self.book.read_bytes())

    def test_conflicting_exact_numeric_aliases_are_rejected(self):
        path = self.exact_report([self.exact_entry(proposed_value_labels={"1": "One", "1.0": "Different"})])
        before = self.book.read_bytes()
        with self.assertRaisesRegex(ValueError, "conflicting label proposals"):
            wl.apply(self.book, wl.load_exact_proposals([path]))
        self.assertEqual(before, self.book.read_bytes())

    def test_selected_exact_keys_report_only_applied_recoveries(self):
        path = self.exact_report([self.exact_entry()])
        outcome = wl.apply(self.book, wl.load_exact_proposals([path]), keys=[("hh.dta", "sex")])
        self.assertEqual(1, outcome["filled"])
        self.assertEqual(1, outcome["recovered_exact"])
        self.assertEqual(0, outcome["sheets"][wl.VALUES_SHEET]["recovered_exact"])


class TestWriting(WorkbookCase):
    def apply(self, **kwargs):
        return wl.apply(self.book, self.proposals(**kwargs))

    def rows_by_variable(self):
        head, body = self.profile()
        return head, {row[head.index("variable")]: row for row in body
                      if row[head.index("source_dataset")] == "hh.dta"}

    def test_a_blank_variable_label_is_filled_and_marked(self) -> None:
        self.apply(sure=[{"variable": "sex",
                          "proposed_variable_label": "Sex of the person"}])
        head, rows = self.rows_by_variable()
        self.assertEqual("Sex of the person",
                         rows["sex"][head.index("variable_label")])
        self.assertEqual(wl.SURE, rows["sex"][head.index(wl.SOURCE_COLUMN)])

    def test_an_unsure_proposal_says_unsure(self) -> None:
        self.apply(unsure=[{"variable": "sex",
                            "proposed_variable_label": "Sex, inferred"}])
        head, rows = self.rows_by_variable()
        self.assertEqual(wl.UNSURE, rows["sex"][head.index(wl.SOURCE_COLUMN)])

    def test_a_label_the_nso_delivered_is_never_overwritten(self) -> None:
        """The rule the whole module exists for."""
        self.apply(sure=[{"variable": "age",
                          "proposed_variable_label": "SOMETHING ELSE"}])
        head, rows = self.rows_by_variable()
        self.assertEqual("Age of the person",
                         rows["age"][head.index("variable_label")])
        # A legacy workbook without provenance cannot prove whether this was
        # delivered by the survey or entered later. Preserve the text, but do
        # not promote it to trusted source metadata.
        self.assertEqual(wl.UNKNOWN,
                         rows["age"][head.index(wl.SOURCE_COLUMN)])

    def test_an_empty_string_counts_as_blank(self) -> None:
        self.apply(sure=[{"variable": "region",
                          "proposed_variable_label": "Region of residence"}])
        head, rows = self.rows_by_variable()
        self.assertEqual("Region of residence",
                         rows["region"][head.index("variable_label")])

    def test_another_dataset_with_the_same_variable_name_is_not_touched(self) -> None:
        """sex exists in hh.dta and in other.dta. A proposal about one must
        not label the other."""
        self.apply(sure=[{"variable": "sex", "proposed_variable_label": "Sex"}])
        head, body = self.profile()
        other = [r for r in body
                 if r[head.index("source_dataset")] == "other.dta"][0]
        self.assertIsNone(other[head.index("variable_label")])

    def test_blank_value_labels_are_filled_and_the_labelled_one_is_kept(self) -> None:
        self.apply(sure=[{"variable": "sex", "proposed_variable_label": "Sex",
                          "proposed_value_labels": {"1": "Male",
                                                    "2": "SOMETHING ELSE",
                                                    "9": "Not stated"}}])
        head, body = self.values()
        by_code = {row[head.index("raw_value")]: row for row in body}
        self.assertEqual("Male", by_code[1][head.index("value_label")])
        self.assertEqual("Female", by_code[2][head.index("value_label")])
        self.assertEqual(wl.UNKNOWN,
                         by_code[2][head.index(wl.SOURCE_COLUMN)])
        self.assertEqual("Not stated", by_code[9][head.index("value_label")])

    def test_the_source_column_is_added_when_it_is_missing(self) -> None:
        head, _ = self.profile()
        self.assertNotIn(wl.SOURCE_COLUMN, head)
        self.apply(sure=[{"variable": "sex", "proposed_variable_label": "Sex"}])
        head, _ = self.profile()
        self.assertIn(wl.SOURCE_COLUMN, head)

    def test_an_existing_source_column_is_reused_not_duplicated(self) -> None:
        self.book = build_workbook(
            self.tmp / "again_harmonizer_workbook.xlsx",
            profile_rows=[["hh.dta", "sex", None, "byte", None]],
            value_rows=[], with_source=True)
        self.apply(sure=[{"variable": "sex", "proposed_variable_label": "Sex"}])
        head, _ = self.profile()
        self.assertEqual(1, head.count(wl.SOURCE_COLUMN))

    def test_running_twice_changes_nothing_the_second_time(self) -> None:
        self.apply(sure=[{"variable": "sex", "proposed_variable_label": "Sex"}])
        second = self.apply(sure=[{"variable": "sex",
                                   "proposed_variable_label": "Sex"}])
        self.assertEqual(0, second["filled"])
        self.assertEqual(0, second["marked_raw"])

    def test_a_second_run_does_not_relabel_a_proposal_as_raw(self) -> None:
        """The trap in filling the same cell a raw label would occupy: on
        the next run the cell is no longer blank, and a naive rule would
        call it raw and lose the fact that a model wrote it."""
        self.apply(sure=[{"variable": "sex", "proposed_variable_label": "Sex"}])
        self.apply(sure=[{"variable": "sex", "proposed_variable_label": "Sex"}])
        head, rows = self.rows_by_variable()
        self.assertEqual(wl.SURE, rows["sex"][head.index(wl.SOURCE_COLUMN)])

    def test_a_label_typed_by_a_person_after_the_plan_wins(self) -> None:
        """apply recomputes the plan against the file as it is NOW, so a
        person who filled the cell themselves between the question and the
        answer keeps their own words."""
        proposals = self.proposals(sure=[{"variable": "sex",
                                          "proposed_variable_label": "Sex"}])
        wl.plan(self.book, proposals)
        book = openpyxl.load_workbook(self.book)
        book[wl.PROFILE_SHEET].cell(3, 3).value = "Typed by a person"
        book.save(self.book)
        book.close()
        wl.apply(self.book, proposals)
        head, rows = self.rows_by_variable()
        self.assertEqual("Typed by a person",
                         rows["sex"][head.index("variable_label")])
        self.assertEqual(wl.UNKNOWN,
                         rows["sex"][head.index(wl.SOURCE_COLUMN)])

    def test_nothing_to_do_writes_no_file(self) -> None:
        self.book = build_workbook(
            self.tmp / "done_harmonizer_workbook.xlsx",
            profile_rows=[["hh.dta", "sex", "Sex", "byte", wl.RAW]],
            value_rows=[], with_source=True)
        outcome = self.apply(sure=[{"variable": "sex",
                                    "proposed_variable_label": "Sex"}])
        self.assertFalse(outcome["written"])

    def test_the_workbook_is_still_readable_afterwards(self) -> None:
        self.apply(sure=[{"variable": "sex", "proposed_variable_label": "Sex"}])
        book = openpyxl.load_workbook(self.book)
        self.assertIn(wl.PROFILE_SHEET, book.sheetnames)
        self.assertIn(wl.VALUES_SHEET, book.sheetnames)
        book.close()
        self.assertFalse((self.book.parent
                          / (self.book.name + ".part")).exists())

    def test_string_codes_keep_leading_zeros_and_whitespace(self):
        codes = ["01", "1", " 1", "1 ", "NA", "N/A"]
        self.book = build_workbook(
            self.tmp / "strings.xlsx",
            [["hh.dta", "code", "Code of the item", "str3"]],
            [["hh.dta", "code", "Code", code, None, 2] for code in codes])
        self.apply(sure=[{"variable": "code", "proposed_value_labels":
                         {code: f"Label {index}" for index, code in enumerate(codes)}}])
        head, rows = self.values()
        self.assertEqual([f"Label {index}" for index in range(len(codes))],
                         [row[head.index("value_label")] for row in rows])

    def test_fractional_and_large_numeric_codes_remain_distinct(self):
        codes = ["1", "1.5", "9007199254740992", "9007199254740993",
                 "1234567890123456789012345678901", "1234567890123456789012345678902"]
        self.book = build_workbook(
            self.tmp / "numeric.xlsx",
            [["hh.dta", "code", "Code", "double"]],
            [["hh.dta", "code", "Code", code, None, 2] for code in codes])
        self.apply(sure=[{"variable": "code", "proposed_value_labels":
                         {code: f"Label {index}" for index, code in enumerate(codes)}}])
        head, rows = self.values()
        self.assertEqual([f"Label {index}" for index in range(len(codes))],
                         [row[head.index("value_label")] for row in rows])

    def test_integral_numeric_alias_still_matches(self):
        self.apply(sure=[{"variable": "sex", "proposed_value_labels": {"1.0": "Male"}}])
        head, rows = self.values()
        self.assertEqual("Male", rows[0][head.index("value_label")])

    def test_conflicting_numeric_aliases_are_rejected_without_writing(self):
        before = self.book.read_bytes()
        with self.assertRaisesRegex(ValueError, "conflicting label proposals"):
            self.apply(sure=[{"variable": "sex", "proposed_value_labels":
                             {"1": "Male", "1.0": "Other"}}])
        self.assertEqual(before, self.book.read_bytes())

    def test_unknown_type_does_not_guess_from_numeric_looking_codes(self):
        self.book = build_workbook(
            self.tmp / "unknown.xlsx", [["hh.dta", "code", None, None]],
            [["hh.dta", "code", None, "01", None, 2]])
        before = self.book.read_bytes()
        with self.assertRaisesRegex(ValueError, "value type is unknown"):
            self.apply(sure=[{"variable": "code", "proposed_value_labels": {"1": "Wrong"}}])
        self.assertEqual(before, self.book.read_bytes())

    def test_duplicate_category_rows_do_not_receive_one_proposal_twice(self):
        self.book = build_workbook(
            self.tmp / "duplicate.xlsx", [["hh.dta", "code", None, "byte"]],
            [["hh.dta", "code", None, code, None, 2] for code in [1, "1.0"]])
        with self.assertRaisesRegex(ValueError, "duplicate category identity"):
            self.apply(sure=[{"variable": "code", "proposed_value_labels": {"1": "Wrong"}}])

    def test_proposed_label_that_starts_with_equals_remains_text(self):
        self.apply(sure=[{"variable": "sex", "proposed_variable_label": "=1+1"}])
        book = openpyxl.load_workbook(self.book)
        self.addCleanup(book.close)
        self.assertEqual("=1+1", book[wl.PROFILE_SHEET].cell(3, 3).value)
        self.assertEqual("s", book[wl.PROFILE_SHEET].cell(3, 3).data_type)



class TestALabelThatRepeatsTheName(WorkbookCase):
    """The owner's rule of 2026-09-19: a variable label that only repeats
    the variable name is no label (category_labels.is_name_as_label).

    The profile builder marks such a cell raw, because the text came
    with the dataset. A real proposal still fills it, so an accepted
    label reaches the workbook and variable_labels.do. A real label the
    NSO delivered is still never overwritten.
    """

    def setUp(self) -> None:
        super().setUp()
        self.book = build_workbook(
            self.tmp / "names_harmonizer_workbook.xlsx",
            profile_rows=[
                ["hh.dta", "hhid", "HHID", "int", wl.RAW],
                ["hh.dta", "q1_03", "Q1.03", "byte", None],
                ["hh.dta", "urban", "URBAN", "byte", wl.RAW],
                ["hh.dta", "hsize", "HSIZE", "byte", wl.REVIEWED],
                ["hh.dta", "age", "Age of the person", "int", wl.RAW],
            ],
            value_rows=[], with_source=True)

    def rows(self):
        head, body = self.profile()
        return {row[head.index("variable")]: (
            row[head.index("variable_label")],
            row[head.index(wl.SOURCE_COLUMN)]) for row in body}

    def test_a_real_proposal_replaces_a_label_that_only_repeats_the_name(self):
        outcome = wl.apply(self.book, self.proposals(sure=[
            {"variable": "hhid", "proposed_variable_label": "Household identifier"},
            {"variable": "q1_03", "proposed_variable_label": "Age in completed years"},
            {"variable": "age", "proposed_variable_label": "SOMETHING ELSE"}]))
        self.assertEqual(2, outcome["filled"])
        rows = self.rows()
        self.assertEqual(("Household identifier", wl.SURE), rows["hhid"])
        self.assertEqual(("Age in completed years", wl.SURE), rows["q1_03"])
        # The NSO's real label stays.
        self.assertEqual(("Age of the person", wl.RAW), rows["age"])
        self.assertEqual(
            [("hh.dta", "hhid", "Household identifier", wl.SURE),
             ("hh.dta", "q1_03", "Age in completed years", wl.SURE)],
            wl.accepted_labels(self.book))

    def test_with_no_proposal_the_text_stays_and_a_later_run_can_fill_it(self):
        wl.apply(self.book, self.proposals(sure=[
            {"variable": "age", "proposed_variable_label": "SOMETHING ELSE"}]))
        rows = self.rows()
        self.assertEqual(("URBAN", wl.RAW), rows["urban"])
        self.assertEqual(("Q1.03", wl.UNKNOWN), rows["q1_03"])
        # The raw mark does not lock the cell: the text is no label.
        outcome = wl.apply(self.book, self.proposals(sure=[
            {"variable": "urban", "proposed_variable_label": "Urban or rural area"}]))
        self.assertEqual(1, outcome["filled"])
        self.assertEqual(("Urban or rural area", wl.SURE), self.rows()["urban"])

    def test_a_proposal_that_only_repeats_the_name_changes_nothing(self):
        outcome = wl.apply(self.book, self.proposals(sure=[
            {"variable": "urban", "proposed_variable_label": "Urban"},
            {"variable": "hhid", "proposed_variable_label": "hh-id"}]))
        self.assertEqual(0, outcome["filled"])
        rows = self.rows()
        self.assertEqual(("URBAN", wl.RAW), rows["urban"])
        self.assertEqual(("HHID", wl.RAW), rows["hhid"])

    def test_a_row_a_person_reviewed_is_kept(self):
        wl.apply(self.book, self.proposals(sure=[
            {"variable": "hsize", "proposed_variable_label": "Household size"}]))
        self.assertEqual(("HSIZE", wl.REVIEWED), self.rows()["hsize"])

    def test_accepted_labels_preserve_legacy_name_like_provenance(self):
        legacy = build_workbook(
            self.tmp / "legacy_harmonizer_workbook.xlsx",
            profile_rows=[
                ["hh.dta", "sex", "Sex", "byte", wl.SURE],
                ["hh.dta", "urban", "Urban", "byte", wl.UNSURE],
                ["hh.dta", "hhid", "HHID", "int", wl.RECOVERED],
                ["hh.dta", "age", "Age", "byte", wl.REVIEWED],
            ],
            value_rows=[],
            with_source=True,
        )
        self.assertEqual(
            [
                ("hh.dta", "sex", "Sex", wl.SURE),
                ("hh.dta", "urban", "Urban", wl.UNSURE),
                ("hh.dta", "hhid", "HHID", wl.RECOVERED),
            ],
            wl.accepted_labels(legacy),
        )


class TestQuestionnaireReviewDecisions(WorkbookCase):
    def test_accept_edit_reject_and_defer_are_distinct(self):
        proposals = self.proposals(
            sure=[
                {"variable": "sex",
                 "proposed_variable_label": "Sex of respondent"},
                {"variable": "sex", "proposed_value_labels": {
                    "1": "Male", "9": "Refused",
                }},
            ],
            unsure=[
                {"variable": "region",
                 "proposed_variable_label": "Region of residence"},
            ],
        )
        outcome = wl.plan(self.book, proposals)
        changes = {
            tuple(change["key"]): change
            for detail in outcome["sheets"].values()
            for change in detail["changes"]
            if change["label"] is not None
        }
        numeric_one = next(key for key in changes
                           if len(key) == 3 and key[:2] == ("hh.dta", "sex")
                           and changes[key].get("raw_value") == 1)
        numeric_nine = next(key for key in changes
                            if len(key) == 3 and key[:2] == ("hh.dta", "sex")
                            and changes[key].get("raw_value") == 9)
        written = wl.apply_review_decisions(self.book, proposals, [
            {"key": ("hh.dta", "sex"), "action": "accept"},
            {"key": ("hh.dta", "region"), "action": "edit",
             "label": "Administrative region"},
            {"key": numeric_one, "action": "accept"},
            {"key": numeric_nine, "action": "reject"},
        ])
        self.assertEqual((2, 1, 1),
                         (written["accepted"], written["edited"],
                          written["rejected"]))

        phead, prows = self.profile()
        by_variable = {
            (row[phead.index("source_dataset")], row[phead.index("variable")]): row
            for row in prows
        }
        self.assertEqual("Sex of respondent",
                         by_variable[("hh.dta", "sex")][phead.index("variable_label")])
        self.assertEqual("approved",
                         by_variable[("hh.dta", "sex")][phead.index("label_review_status")])
        self.assertEqual("Administrative region",
                         by_variable[("hh.dta", "region")][phead.index("variable_label")])
        self.assertEqual(wl.REVIEWED,
                         by_variable[("hh.dta", "region")][phead.index(wl.SOURCE_COLUMN)])

        vhead, vrows = self.values()
        by_value = {row[vhead.index("raw_value")]: row for row in vrows}
        self.assertEqual("Male", by_value[1][vhead.index("value_label")])
        self.assertEqual("rejected",
                         by_value[9][vhead.index("label_review_status")])
        self.assertIsNone(by_value[9][vhead.index("value_label")])

    def test_a_stale_review_key_is_refused(self):
        proposals = self.proposals(sure=[
            {"variable": "sex", "proposed_variable_label": "Sex"},
        ])
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            wl.apply_review_decisions(self.book, proposals, [{
                "key": ("hh.dta", "missing"), "action": "accept",
            }])

    def test_invalid_edited_variable_labels_are_refused(self):
        proposals = self.proposals(unsure=[
            {"variable": "region", "proposed_variable_label": "Region"},
        ])
        for label, message in (("region", "describe the variable"),
                               ("x" * 81, "exceeds 80")):
            with self.subTest(label=label[:10]):
                before = self.book.read_bytes()
                with self.assertRaisesRegex(ValueError, message):
                    wl.apply_review_decisions(self.book, proposals, [{
                        "key": ("hh.dta", "region"),
                        "action": "edit",
                        "label": label,
                    }])
                self.assertEqual(before, self.book.read_bytes())

    def test_an_edited_category_label_cannot_repeat_its_raw_code(self):
        proposals = self.proposals(sure=[
            {"variable": "sex", "proposed_value_labels": {"1": "Male"}},
        ])
        outcome = wl.plan(self.book, proposals)
        key = next(
            tuple(change["key"])
            for change in outcome["sheets"][wl.VALUES_SHEET]["changes"]
            if change.get("raw_value") == 1
        )
        before = self.book.read_bytes()
        with self.assertRaisesRegex(ValueError, "must not repeat its raw code"):
            wl.apply_review_decisions(self.book, proposals, [{
                "key": key, "action": "edit", "label": "1.0",
            }])
        self.assertEqual(before, self.book.read_bytes())

    def test_rejection_tombstones_block_later_proposals(self):
        proposals = self.proposals(
            sure=[
                {"variable": "sex", "proposed_variable_label": "Sex"},
                {"variable": "sex", "proposed_value_labels": {"1": "Male"}},
            ],
        )
        offered = wl.plan(self.book, proposals)
        category_key = next(
            tuple(change["key"])
            for change in offered["sheets"][wl.VALUES_SHEET]["changes"]
            if change.get("raw_value") == 1
        )
        wl.apply_review_decisions(self.book, proposals, [
            {"key": ("hh.dta", "sex"), "action": "reject"},
            {"key": category_key, "action": "reject"},
        ])

        later = wl.plan(self.book, proposals)
        later_keys = {
            tuple(change["key"])
            for detail in later["sheets"].values()
            for change in detail["changes"]
        }
        self.assertNotIn(("hh.dta", "sex"), later_keys)
        self.assertNotIn(category_key, later_keys)

    def test_external_edit_before_replace_is_preserved_and_aborts_write(self):
        proposals = self.proposals(unsure=[
            {"variable": "region", "proposed_variable_label": "Region"},
        ])
        real_fingerprint = wl._file_fingerprint

        def edit_then_fingerprint(path):
            if Path(path) != self.book:
                return real_fingerprint(path)
            book = openpyxl.load_workbook(path)
            sheet = book[wl.PROFILE_SHEET]
            sheet.cell(1, sheet.max_column + 1).value = "external_edit"
            sheet.cell(2, sheet.max_column).value = "keep me"
            book.save(path)
            book.close()
            return real_fingerprint(path)

        with mock.patch.object(wl, "_file_fingerprint",
                               side_effect=edit_then_fingerprint):
            with self.assertRaisesRegex(ValueError, "workbook changed"):
                wl.apply_review_decisions(self.book, proposals, [{
                    "key": ("hh.dta", "region"), "action": "accept",
                }])

        book = openpyxl.load_workbook(self.book, read_only=True)
        try:
            sheet = book[wl.PROFILE_SHEET]
            self.assertEqual("external_edit", sheet.cell(1, sheet.max_column).value)
            self.assertEqual("keep me", sheet.cell(2, sheet.max_column).value)
            headers = {cell.value: cell.column for cell in sheet[1]}
            region = next(row for row in range(2, sheet.max_row + 1)
                          if sheet.cell(row, headers["variable"]).value == "region")
            self.assertFalse(sheet.cell(region, headers["variable_label"]).value)
        finally:
            book.close()
        self.assertFalse(self.book.with_name(self.book.name + ".part").exists())

    def test_generated_dofile_explains_human_review_provenance(self):
        import label_dofile

        target = self.tmp / "variable_labels.do"
        label_dofile.write(target, [{
            "key": ("hh.dta", "region"),
            "label": "Administrative region",
            "mark": wl.REVIEWED,
            "dataset_path": "Data/Stata/hh.dta",
        }])
        text = target.read_text(encoding="utf-8")
        self.assertIn("reviewed after a person's label decision", text)
        self.assertIn("// reviewed", text)


if __name__ == "__main__":
    unittest.main()
