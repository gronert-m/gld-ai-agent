"""The current label proposals reach the classification and the key agent.

Added (2026-10-07, the later list, results group, item e). The code review
found: "Current questionnaire label proposals never reach classification or
the key agent (label_dofile.py:259)." label_dofile.proposed_labels read only
the older reports (document_label_proposals.json and
variable_completeness.json). Prep now proposes labels in one questionnaire
session (labels/questionnaire-label-proposals.json), and a person reviews
them into labels/reviewed-labels.json.

proposed_labels now reads both files. A pending proposal of the current
file replaces an older one. A reviewed label replaces both: an accepted or
edited label is the label, and a rejected label removes the proposal. A
label that the file itself carries (source_data) is not a proposal. Each
rule is tested in both directions. Every dataset, variable and label is
invented.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import label_dofile  # noqa: E402


def write(path: Path, document) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")


def older_report(prep: Path) -> None:
    """An older model report and its label check: wage of people.dta has no
    label, and the older model proposed "Old wage label"."""
    folder = prep / "variable_completeness" / "people"
    write(folder / "variable_completeness.json", {
        "dataset": "Data/Stata/people.dta",
        "variables": [{"variable": "wage", "needs_variable_label": True}]})
    write(folder / "document_label_proposals.json", {
        "dataset": "Data/Stata/people.dta",
        "proposals_sure": [{"variable": "wage",
                            "proposed_variable_label": "Old wage label"}]})


def questionnaire(prep: Path, *items) -> None:
    write(prep / "labels" / "questionnaire-label-proposals.json", {
        "proposals": [{"source_dataset": dataset, "source_variable": variable,
                       "proposed_variable_label": {"text": text,
                                                   "certainty": "high"}}
                      for dataset, variable, text in items]})


def reviewed(prep: Path, *entries, status="ready") -> None:
    write(prep / "labels" / "reviewed-labels.json", {
        "schema_version": "1.2", "status": status, "survey_id": "TST",
        "input_revision": None, "variables": list(entries)})


def label(dataset, variable, text, provenance):
    return {"source_dataset": dataset, "source_variable": variable,
            "variable_label": {"text": text, "provenance": provenance},
            "value_labels": []}


class TheCurrentFilesTests(unittest.TestCase):

    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.prep = Path(held.name) / "harmonization-prep"
        self.prep.mkdir()

    def test_a_pending_questionnaire_proposal_is_read(self):
        questionnaire(self.prep, ("people.dta", "q1_03", "Hours worked last week"),
                      ("Data/Stata/hh.dta", "urb", "Urban or rural area"))
        self.assertEqual({"people.dta": {"q1_03": "Hours worked last week"},
                          "hh.dta": {"urb": "Urban or rural area"}},
                         label_dofile.proposed_labels(self.prep))

    def test_a_reviewed_label_is_read_and_a_file_label_is_not(self):
        reviewed(self.prep,
                 label("Data/Stata/people.dta", "q1_03", "Hours worked",
                       "human_reviewed"),
                 label("Data/Stata/people.dta", "wage", "Monthly wage",
                       "model_proposal_sure"),
                 label("Data/Stata/people.dta", "sex", "Sex of the person",
                       "source_data"))
        self.assertEqual({"people.dta": {"q1_03": "Hours worked",
                                         "wage": "Monthly wage"}},
                         label_dofile.proposed_labels(self.prep))

    def test_the_newer_file_wins_and_a_rejection_removes_the_proposal(self):
        older_report(self.prep)
        self.assertEqual({"people.dta": {"wage": "Old wage label"}},
                         label_dofile.proposed_labels(self.prep))
        questionnaire(self.prep, ("people.dta", "wage", "Wage from the questionnaire"))
        self.assertEqual({"people.dta": {"wage": "Wage from the questionnaire"}},
                         label_dofile.proposed_labels(self.prep))
        reviewed(self.prep, label("people.dta", "wage", "Edited wage label",
                                  "human_reviewed"))
        self.assertEqual({"people.dta": {"wage": "Edited wage label"}},
                         label_dofile.proposed_labels(self.prep))
        reviewed(self.prep, {"source_dataset": "people.dta", "source_variable": "wage",
                             "variable_label_rejected": True, "value_labels": []})
        self.assertEqual({}, label_dofile.proposed_labels(self.prep))

    def test_no_current_file_keeps_the_older_result(self):
        # The other direction: with no current file, or an unreadable one,
        # or a reviewed file that is not ready, the older reports decide as
        # before.
        older_report(self.prep)
        expected = {"people.dta": {"wage": "Old wage label"}}
        self.assertEqual(expected, label_dofile.proposed_labels(self.prep))
        labels = self.prep / "labels"
        labels.mkdir()
        (labels / "questionnaire-label-proposals.json").write_text("{not json",
                                                                   encoding="utf-8")
        self.assertEqual(expected, label_dofile.proposed_labels(self.prep))
        reviewed(self.prep, label("people.dta", "wage", "Edited", "human_reviewed"),
                 status="missing")
        self.assertEqual(expected, label_dofile.proposed_labels(self.prep))

    def test_a_proposal_with_no_text_is_not_read(self):
        write(self.prep / "labels" / "questionnaire-label-proposals.json", {
            "proposals": [{"source_dataset": "people.dta", "source_variable": "x",
                           "proposed_variable_label": None},
                          {"source_dataset": "people.dta", "source_variable": "y",
                           "proposed_variable_label": {"text": "  "}}]})
        self.assertEqual({}, label_dofile.proposed_labels(self.prep))

    def test_prep_hands_the_current_labels_to_its_two_steps(self):
        # run_harmonization_prep.proposed_label_map gives the classification
        # and the key agent the labels of proposed_labels.
        import run_harmonization_prep  # noqa: PLC0415

        questionnaire(self.prep, ("people.dta", "q1_03", "Hours worked last week"))
        self.assertEqual({"people.dta": {"q1_03": "Hours worked last week"}},
                         run_harmonization_prep.proposed_label_map(self.prep))

    def test_the_names_are_the_names_of_prep(self):
        import prep_paths  # noqa: PLC0415
        import questionnaire_label_session  # noqa: PLC0415
        import reviewed_labels  # noqa: PLC0415

        self.assertEqual(prep_paths.LABELS_FOLDER, label_dofile.LABELS_FOLDER)
        self.assertEqual(questionnaire_label_session.ARTIFACT_NAME,
                         label_dofile.QUESTIONNAIRE_PROPOSALS)
        self.assertEqual(reviewed_labels.ARTIFACT_NAME, label_dofile.REVIEWED_LABELS)


if __name__ == "__main__":
    unittest.main()
