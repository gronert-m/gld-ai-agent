#!/usr/bin/env python3
"""The chat's apply_label_proposals: list the writable set, write only
the chosen numbers behind one typed yes, refuse bad input plainly."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "varprofile"))

import openpyxl
import survey_tools
import workbook_labels as wl

PROFILE_HEAD = ["source_dataset", "variable", "variable_label",
                "storage_type"]
VALUES_HEAD = ["source_dataset", "variable", "variable_label",
               "raw_value", "value_label", "n_obs"]


class ChatLabelCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "TST_2020_LFS"
        work = self.survey / "Work" / "harmonization-readiness"
        self.meta = work / "metadata"
        self.meta.mkdir(parents=True)
        out = work / "varprofile" / "output"
        out.mkdir(parents=True)
        book = openpyxl.Workbook()
        sheet = book.active
        sheet.title = wl.PROFILE_SHEET
        sheet.append(PROFILE_HEAD)
        sheet.append(["lfs.dta", "hhid", None, "long"])
        sheet.append(["lfs.dta", "pid", None, "long"])
        sheet.append(["lfs.dta", "sex", "Sex (already labelled)", "byte"])
        values = book.create_sheet(wl.VALUES_SHEET)
        values.append(VALUES_HEAD)
        book.save(out / "tst_2020_lfs_raw_harmonizer_workbook.xlsx")
        book.close()
        (self.meta / "document_label_proposals.json").write_text(
            json.dumps({
                "dataset": "Data/Stata/lfs.dta",
                "proposals_sure": [
                    {"variable": "hhid",
                     "proposed_variable_label": "Household identifier"},
                    {"variable": "pid",
                     "proposed_variable_label": "Person identifier"},
                    {"variable": "ghost",
                     "proposed_variable_label": "Not in the workbook"},
                ],
                "proposals_unsure": [],
            }))
        self.tools = survey_tools.SurveyTools(self.survey,
                                              metadata_dir=self.meta)

    def labels_now(self):
        book_path = next(self.survey.rglob("*_harmonizer_workbook.xlsx"))
        book = openpyxl.load_workbook(book_path, read_only=True)
        rows = list(book[wl.PROFILE_SHEET].iter_rows(values_only=True))
        book.close()
        return {r[1]: r[2] for r in rows[1:]}

    def test_the_listing_shows_only_writable_proposals(self):
        answer = self.tools.apply_label_proposals("")
        self.assertIn("2 writable label proposal(s)", answer)
        self.assertIn("hhid", answer)
        self.assertIn("pid", answer)
        self.assertNotIn("ghost", answer,
                         "a proposal for a variable the workbook does "
                         "not hold is never offered")

    def test_a_chosen_number_writes_exactly_that_label(self):
        answer = self.tools.apply_label_proposals(
            "1", confirm=lambda prompt: "yes")
        self.assertIn("1 label(s) written", answer)
        labels = self.labels_now()
        written = [v for v in ("hhid", "pid") if labels[v]]
        self.assertEqual(1, len(written), "exactly one label lands")
        self.assertEqual("Sex (already labelled)", labels["sex"],
                         "an existing label is never touched")

    def test_a_decline_writes_nothing_and_is_recorded(self):
        answer = self.tools.apply_label_proposals(
            "all", confirm=lambda prompt: "")
        self.assertIn("did not confirm", answer)
        labels = self.labels_now()
        self.assertIsNone(labels["hhid"])
        self.assertIsNone(labels["pid"])
        log = (self.meta / "data_log.jsonl").read_text()
        self.assertIn('"declined"', log)

    def test_bad_numbers_are_refused_plainly(self):
        self.assertIn("nothing was written",
                      self.tools.apply_label_proposals("banana").lower())
        self.assertIn("the list runs 1 to 2",
                      self.tools.apply_label_proposals("7"))

    def test_category_menu_shows_raw_code_but_selects_by_typed_identity(self):
        path = next(self.survey.rglob("*_harmonizer_workbook.xlsx"))
        book = openpyxl.load_workbook(path)
        book[wl.VALUES_SHEET].append(["lfs.dta", "sex", "Sex", 1, None, 4])
        book.save(path)
        book.close()
        proposal_path = self.meta / "document_label_proposals.json"
        report = json.loads(proposal_path.read_text())
        report["proposals_sure"].append({"variable": "sex", "proposed_value_labels": {"1.0": "Male"}})
        proposal_path.write_text(json.dumps(report))
        menu, _, _, problem = self.tools._label_proposal_menu()
        self.assertIsNone(problem)
        position, (key, shown) = next((index, item) for index, item in enumerate(menu, 1)
                                    if len(item[0]) == 3)
        self.assertEqual(("lfs.dta", "sex", "numeric:1e0"), key)
        self.assertEqual('lfs.dta sex 1: "Male"', shown)
        self.assertIn("1 label(s) written", self.tools.apply_label_proposals(
            str(position), confirm=lambda prompt: "yes"))
        book = openpyxl.load_workbook(path)
        self.addCleanup(book.close)
        self.assertEqual("Male", book[wl.VALUES_SHEET].cell(2, 5).value)


if __name__ == "__main__":
    unittest.main()
