"""Tests for the variable profile completeness check. No model, no network."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import completeness
import label_sources


class TestLabelHarvest(unittest.TestCase):
    def test_do_file_forms_and_comments(self):
        h = label_sources.Harvest()
        label_sources.parse_text('''
* label variable commented "never harvested"
// lab var also_commented "never"
label variable income "Monthly income"
lab var sex "Sex of respondent"
label define sexlbl 1 "Male" 2 "Female"
lab def sexlbl 9 "Refused", add
label values sex sexlbl
/* block comment
label var blocked "no" */
''', "prep.do", h)
        self.assertEqual(h.variable_labels,
                         {"income": "Monthly income", "sex": "Sex of respondent"})
        self.assertEqual(h.value_labels_for("sex"),
                         {1: "Male", 2: "Female", 9: "Refused"})
        self.assertNotIn("commented", h.variable_labels)
        self.assertNotIn("also_commented", h.variable_labels)
        self.assertNotIn("blocked", h.variable_labels)

    def test_dct_dictionary(self):
        h = label_sources.Harvest()
        label_sources.parse_dct('''
dictionary using raw.txt {
  _column(1)  int   id   %4f  "Household ID"
  _column(5)  byte  sex  %1f  "Sex of respondent"
}
''', "layout.dct", h)
        self.assertEqual(h.variable_labels["id"], "Household ID")
        self.assertEqual(h.variable_labels["sex"], "Sex of respondent")
        self.assertEqual(h.provenance["var:id"], "layout.dct")

    def test_harvest_folder_reads_only_command_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.do").write_text('label var x "From a do file"')
            (root / "b.dct").write_text('  int y %2f "From a dct"')
            (root / "notes.txt").write_text('label var z "must be ignored"')
            harvest, read = label_sources.harvest_folder(root)
            self.assertEqual(harvest.variable_labels["x"], "From a do file")
            self.assertEqual(harvest.variable_labels["y"], "From a dct")
            self.assertNotIn("z", harvest.variable_labels)
            self.assertEqual(sorted(read), ["a.do", "b.dct"])


def build_survey(tmp: Path, *, label_the_dta: bool = False,
                 with_sibling: bool = True, with_dofile: bool = True) -> Path:
    import pandas as pd
    import pyreadstat

    survey = tmp / "GEO_2024_LFS_V01_M"
    (survey / "Data" / "Original").mkdir(parents=True)
    (survey / "Data" / "Stata").mkdir(parents=True)
    (survey / "Programs").mkdir()
    frame = pd.DataFrame({"id": [1, 2, 3, 4], "sex": [1, 2, 1, 9],
                          "income": [100.5, 200.0, 300.25, 150.0],
                          "region": [1, 1, 2, 2]})
    if with_sibling:
        pyreadstat.write_sav(
            frame, str(survey / "Data" / "Original" / "hh.sav"),
            column_labels=["Household ID", "Sex of respondent",
                           "Monthly income", "Region"],
            variable_value_labels={"sex": {1: "Male", 2: "Female", 9: "Refused"}})
    kwargs = {}
    if label_the_dta:
        kwargs = {"column_labels": ["Household ID", "Sex", "Income", "Region"],
                  "variable_value_labels": {"sex": {1: "Male", 2: "Female",
                                                    9: "Refused"},
                                            "region": {1: "Urban", 2: "Rural"}}}
    pyreadstat.write_dta(frame, str(survey / "Data" / "Stata" / "hh.dta"), **kwargs)
    if with_dofile:
        (survey / "Programs" / "prep.do").write_text(
            'label variable region "Region of residence"\n'
            'label define reglbl 1 "Urban" 2 "Rural"\n'
            'label values region reglbl\n')
    return survey


class TestCompleteness(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_gaps_are_found_when_nothing_can_close_them(self):
        survey = build_survey(self.tmp, with_sibling=False, with_dofile=False)
        summary = completeness.check(survey, survey / "Data" / "Stata" / "hh.dta")
        self.assertFalse(summary["complete"])
        self.assertEqual(summary["counts"]["variables"], 4)
        self.assertEqual(summary["counts"]["complete"], 0)
        self.assertEqual(summary["counts"]["unresolved"], 4)
        self.assertEqual(summary["counts"]["closed_by_exact_source"], 0)

    def test_labels_are_recovered_from_the_source_file_and_the_dofile(self):
        survey = build_survey(self.tmp)
        summary = completeness.check(survey, survey / "Data" / "Stata" / "hh.dta")
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["source_file_checked"], "Data/Original/hh.sav")
        self.assertGreaterEqual(summary["counts"]["recovered_from_source_file"], 3)
        by_name = {r["variable"]: r for r in summary["variables"]}
        self.assertEqual(by_name["sex"]["proposed_variable_label"],
                         "Sex of respondent")
        self.assertEqual(by_name["sex"]["proposed_value_labels"]["9"], "Refused")
        # the do-file is the authority for region, not the .sav
        self.assertEqual(by_name["region"]["resolved_from"], "Programs/prep.do")

    def test_an_already_labelled_dataset_is_complete_and_untouched(self):
        survey = build_survey(self.tmp, label_the_dta=True)
        summary = completeness.check(survey, survey / "Data" / "Stata" / "hh.dta")
        self.assertTrue(summary["complete"])
        self.assertEqual(summary["counts"]["closed_by_exact_source"], 0)
        by_name = {r["variable"]: r for r in summary["variables"]}
        # an exact source never overwrites what the dataset already says
        self.assertEqual(by_name["sex"]["variable_label"], "Sex")
        self.assertIsNone(by_name["sex"]["proposed_variable_label"])

    def test_partial_value_labels_are_caught(self):
        import pandas as pd
        import pyreadstat

        survey = build_survey(self.tmp, with_sibling=False, with_dofile=False)
        frame = pd.DataFrame({"sex": [1, 2, 9]})
        pyreadstat.write_dta(
            frame, str(survey / "Data" / "Stata" / "partial.dta"),
            column_labels=["Sex"],
            variable_value_labels={"sex": {1: "Male", 2: "Female"}})
        summary = completeness.check(
            survey, survey / "Data" / "Stata" / "partial.dta")
        record = summary["variables"][0]
        self.assertEqual(record["status"], "partial_value_labels")
        self.assertEqual(record["unlabelled_values"], [9])

    def test_candidate_documents_are_offered_only_when_gaps_remain(self):
        survey = build_survey(self.tmp, with_sibling=False, with_dofile=False)
        (survey / "Doc").mkdir()
        (survey / "Doc" / "GEO_2024_LFS_codebook.pdf").write_bytes(b"%PDF")
        (survey / "Doc" / "random_photo.png").write_bytes(b"x")
        summary = completeness.check(survey, survey / "Data" / "Stata" / "hh.dta")
        files = [entry["file"] for entry in summary["candidate_documents"]]
        self.assertTrue(any("codebook" in name for name in files))
        self.assertFalse(any("photo" in name for name in files))


class TestProposedDoFile(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_it_is_a_proposal_written_outside_the_survey(self):
        survey = build_survey(self.tmp)
        dataset = survey / "Data" / "Stata" / "hh.dta"
        summary = completeness.check(survey, dataset)
        out = self.tmp / "reports"
        path = completeness.write_apply_labels_do(summary, dataset, out)
        text = path.read_text()
        self.assertEqual(path.parent, out)
        self.assertFalse((survey / "Programs" / "apply_labels_PROPOSED.do").exists())
        self.assertIn("NOTHING HAS BEEN RUN", text)
        self.assertIn('label variable sex "Sex of respondent"', text)
        self.assertIn("label define sex_lbl", text)
        # it must not save the dataset itself
        self.assertNotIn("\nsave ", text)

    def test_quotes_and_control_characters_cannot_break_the_do_file(self):
        summary = {
            "dataset": "d.dta", "checked_at_utc": "now",
            "variables": [{
                "variable": "x", "resolution_kind": "exact",
                "resolved_from": "a.do",
                "proposed_variable_label": 'He said "hello"\x1b[31m',
                "proposed_value_labels": {"1": 'a "quoted" value'},
            }],
        }
        path = completeness.write_apply_labels_do(
            summary, Path("d.dta"), self.tmp / "out")
        text = path.read_text()
        # Stata doubles quotes; the ESC byte is gone so it cannot move the
        # cursor, and what remains is inert literal text.
        self.assertIn('""hello""', text)
        self.assertNotIn("\x1b", text)
        self.assertIn('1 "a ""quoted"" value"', text)

    def test_no_recoverable_labels_writes_nothing(self):
        summary = {"dataset": "d.dta", "checked_at_utc": "now", "variables": []}
        self.assertIsNone(completeness.write_apply_labels_do(
            summary, Path("d.dta"), self.tmp / "out"))


if __name__ == "__main__":
    unittest.main()
