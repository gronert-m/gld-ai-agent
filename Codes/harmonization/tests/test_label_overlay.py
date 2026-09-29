"""Reviewed labels reach only their exact assembled descendants."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest


HARMONIZATION = Path(__file__).resolve().parents[1]
VARPROFILE = HARMONIZATION.parent / "varprofile"
for folder in (HARMONIZATION, VARPROFILE):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import label_overlay
import reviewed_labels


def label(text, provenance="human_reviewed"):
    return {"text": text, "provenance": provenance}


def artifact(*variables):
    return {
        "schema_version": "1.0",
        "status": "ready",
        "survey_id": "TST_2026_LFS",
        "input_revision": {
            "workbook": {"file": "tst_raw_harmonizer_workbook.xlsx",
                         "sha256": "a" * 64, "size": 123},
            "metadata_snapshot_sha256": "b" * 64,
        },
        "variables": list(variables),
    }


def missing_artifact():
    return {
        "schema_version": reviewed_labels.SCHEMA_VERSION,
        "status": "missing",
        "survey_id": "TST_2026_LFS",
        "input_revision": None,
        "variables": [],
    }


def source(dataset, variable, *, variable_label=None, values=(),
           variable_rejected=False, rejected_values=()):
    result = {
        "source_dataset": dataset,
        "source_variable": variable,
        "variable_label": variable_label,
        "value_labels": list(values),
    }
    if variable_rejected:
        result["variable_label_rejected"] = True
    if rejected_values:
        result["rejected_value_labels"] = list(rejected_values)
    return result


def value(raw, text, *, kind="numeric", provenance="human_reviewed"):
    return {
        "value_kind": kind,
        "raw_value_text": str(raw),
        "code_identity": reviewed_labels.code_identity(raw, kind),
        "text": text,
        "provenance": provenance,
    }


def rejected_value(raw, *, kind="numeric"):
    return {
        "value_kind": kind,
        "raw_value_text": str(raw),
        "code_identity": reviewed_labels.code_identity(raw, kind),
    }


class LabelOverlayTests(unittest.TestCase):
    def profiles(self, *, variable_label="", value_label=""):
        columns = [{
            "variable": "work", "variable_label": variable_label,
            "storage_type": "byte",
        }]
        categories = [{
            "variable": "work", "kind": "numeric",
            "distinct_nonmissing": 1, "status": "enumerated",
            "withheld_reason": None,
            "values": [{"raw_value": "1", "value_label": value_label,
                        "n_obs": 10}],
        }]
        return columns, categories

    def test_reviewed_variable_and_value_labels_overlay_blank_assembly(self):
        columns, categories = self.profiles()
        labels = artifact(source(
            "persons.dta", "q1",
            variable_label=label("Worked last week"),
            values=[value("1", "Yes")],
        ))
        enriched, coded = label_overlay.apply_reviewed_labels(
            columns, categories, labels,
            {"work": [{"dataset": "persons.dta", "variable": "q1"}]},
        )
        self.assertEqual("Worked last week", enriched[0]["variable_label"])
        self.assertEqual("", enriched[0]["source_variable_label"])
        self.assertEqual("human_reviewed",
                         enriched[0]["variable_label_source"])
        self.assertEqual("Yes", coded[0]["values"][0]["value_label"])
        self.assertEqual("human_reviewed",
                         coded[0]["values"][0]["value_label_source"])

    def test_assembled_source_labels_win_for_a_true_single_origin(self):
        columns, categories = self.profiles(
            variable_label="Work for pay or profit",
            value_label="Affirmative",
        )
        labels = artifact(source(
            "persons.dta", "q1",
            variable_label=label("Different proposal", "model_proposal_sure"),
            values=[value("1", "Yes", provenance="exact_recovery")],
        ))
        enriched, coded = label_overlay.apply_reviewed_labels(
            columns, categories, labels,
            {"work": [{"dataset": "persons.dta", "variable": "q1"}]},
        )
        self.assertEqual("Work for pay or profit", enriched[0]["variable_label"])
        self.assertEqual("assembled_data", enriched[0]["variable_label_source"])
        self.assertIn("reviewed_label_differs_from_assembled_source",
                      enriched[0]["label_issues"])
        self.assertEqual("Affirmative", coded[0]["values"][0]["value_label"])
        self.assertEqual("assembled_data",
                         coded[0]["values"][0]["value_label_source"])

    def test_missing_overlay_keeps_assembled_labels_for_multiple_origins(self):
        columns, categories = self.profiles(
            variable_label="Work for pay or profit",
            value_label="Affirmative",
        )
        lineage = {"work": [
            {"dataset": "men.dta", "variable": "work"},
            {"dataset": "women.dta", "variable": "work"},
        ]}

        enriched, coded = label_overlay.apply_reviewed_labels(
            columns, categories, missing_artifact(), lineage
        )

        self.assertEqual("Work for pay or profit",
                         enriched[0]["effective_variable_label"])
        self.assertEqual("assembled_data",
                         enriched[0]["variable_label_source"])
        self.assertEqual([], enriched[0]["label_issues"])
        answer = coded[0]["values"][0]
        self.assertEqual("Affirmative", answer["effective_value_label"])
        self.assertEqual("assembled_data", answer["value_label_source"])
        self.assertEqual([], answer["label_issues"])
        self.assertEqual(
            set(),
            label_overlay.reviewed_code_identities(
                missing_artifact(), lineage, "work", "numeric"
            ),
        )

    def test_explicit_rejections_veto_inherited_single_origin_labels(self):
        columns, categories = self.profiles(
            variable_label="Work for pay or profit",
            value_label="Affirmative",
        )
        labels = artifact(source(
            "persons.dta", "q1",
            variable_rejected=True,
            rejected_values=[rejected_value("1")],
        ))

        enriched, coded = label_overlay.apply_reviewed_labels(
            columns, categories, labels,
            {"work": [{"dataset": "persons.dta", "variable": "q1"}]},
        )

        self.assertEqual("Work for pay or profit",
                         enriched[0]["source_variable_label"])
        self.assertEqual("", enriched[0]["effective_variable_label"])
        self.assertEqual("rejected", enriched[0]["variable_label_source"])
        self.assertEqual("rejected", enriched[0]["label_review_status"])
        self.assertEqual(["reviewed_label_rejected"],
                         enriched[0]["label_issues"])
        answer = coded[0]["values"][0]
        self.assertEqual("Affirmative", answer["source_value_label"])
        self.assertEqual("", answer["effective_value_label"])
        self.assertEqual("rejected", answer["value_label_source"])
        self.assertEqual("rejected", answer["label_review_status"])
        self.assertEqual(["reviewed_label_rejected"],
                         answer["label_issues"])

    def test_same_name_in_unrelated_dataset_cannot_leak(self):
        columns, categories = self.profiles()
        labels = artifact(
            source("persons.dta", "q1", variable_label=label("Worked")),
            source("unrelated.dta", "q1", variable_label=label("Secret concept")),
        )
        enriched, _ = label_overlay.apply_reviewed_labels(
            columns, categories, labels,
            {"work": [{"dataset": "persons.dta", "variable": "q1"}]},
        )
        self.assertEqual("Worked", enriched[0]["variable_label"])
        self.assertNotIn("Secret", str(enriched))

    def test_source_label_that_repeats_final_name_stays_missing(self):
        columns = [{
            "variable": "hhid", "variable_label": "",
            "storage_type": "long",
        }]
        labels = artifact(source(
            "household.dta", "house_id",
            variable_label=label("HHID", "source_data"),
        ))
        enriched, _ = label_overlay.apply_reviewed_labels(
            columns, [], labels,
            {"hhid": [{
                "dataset": "household.dta", "variable": "house_id",
            }]},
        )

        self.assertEqual("", enriched[0]["effective_variable_label"])
        self.assertEqual("missing", enriched[0]["variable_label_source"])
        self.assertEqual(
            ["reviewed_label_repeats_assembled_name"],
            enriched[0]["label_issues"],
        )

    def test_equal_priority_conflict_is_withheld(self):
        columns, categories = self.profiles(
            variable_label="Inherited master question"
        )
        labels = artifact(
            source("men.dta", "work", variable_label=label("Worked last week")),
            source("women.dta", "work", variable_label=label("Has a job")),
        )
        enriched, _ = label_overlay.apply_reviewed_labels(
            columns, categories, labels,
            {"work": [
                {"dataset": "men.dta", "variable": "work"},
                {"dataset": "women.dta", "variable": "work"},
            ]},
        )
        self.assertEqual("Inherited master question",
                         enriched[0]["source_variable_label"])
        self.assertEqual("", enriched[0]["variable_label"])
        self.assertEqual("conflict", enriched[0]["variable_label_source"])
        self.assertEqual("conflict", enriched[0]["label_review_status"])
        self.assertEqual(["conflicting_reviewed_labels"],
                         enriched[0]["label_issues"])

    def test_one_sided_append_label_is_withheld_as_incomplete(self):
        columns, categories = self.profiles(
            variable_label="Inherited master question",
            value_label="Inherited master answer",
        )
        labels = artifact(source(
            "men.dta", "work", variable_label=label("Worked last week"),
            values=[value("1", "Yes", provenance="human_reviewed")],
        ))
        lineage = {"work": [
            {"dataset": "men.dta", "variable": "work"},
            {"dataset": "women.dta", "variable": "work"},
        ]}

        enriched, coded = label_overlay.apply_reviewed_labels(
            columns, categories, labels, lineage
        )

        self.assertEqual("Inherited master question",
                         enriched[0]["source_variable_label"])
        self.assertEqual("", enriched[0]["effective_variable_label"])
        self.assertEqual("missing", enriched[0]["variable_label_source"])
        self.assertEqual("missing", enriched[0]["label_review_status"])
        self.assertEqual(
            ["incomplete_reviewed_label_coverage"],
            enriched[0]["label_issues"],
        )
        answer = coded[0]["values"][0]
        self.assertEqual("Inherited master answer",
                         answer["source_value_label"])
        self.assertEqual("", answer["effective_value_label"])
        self.assertEqual("missing", answer["value_label_source"])
        self.assertEqual("missing", answer["label_review_status"])
        self.assertEqual(
            ["incomplete_reviewed_label_coverage"],
            answer["label_issues"],
        )
        self.assertEqual(
            set(),
            label_overlay.reviewed_code_identities(
                labels, lineage, "work", "numeric"
            ),
        )

    def test_conflicting_append_meanings_are_withheld_despite_provenance(self):
        columns, categories = self.profiles(
            value_label="Inherited master answer"
        )
        labels = artifact(
            source("men.dta", "work",
                   values=[value("1", "Employed", provenance="source_data")]),
            source("women.dta", "work",
                   values=[value("1", "Unemployed",
                                 provenance="human_reviewed")]),
        )
        _, coded = label_overlay.apply_reviewed_labels(
            columns, categories, labels,
            {"work": [
                {"dataset": "men.dta", "variable": "work"},
                {"dataset": "women.dta", "variable": "work"},
            ]},
        )
        answer = coded[0]["values"][0]
        self.assertEqual("Inherited master answer", answer["source_value_label"])
        self.assertEqual("", answer["effective_value_label"])
        self.assertEqual("conflict", answer["value_label_source"])
        self.assertEqual("conflict", answer["label_review_status"])
        self.assertEqual(["conflicting_reviewed_labels"],
                         answer["label_issues"])

    def test_agreeing_contributors_use_the_strongest_provenance(self):
        columns, categories = self.profiles()
        labels = artifact(
            source(
                "men.dta", "work",
                variable_label=label("Worked last week", "source_data"),
                values=[value("1", "Yes", provenance="source_data")],
            ),
            source(
                "women.dta", "work",
                variable_label=label(
                    "Worked last week", "model_proposal_sure"
                ),
                values=[value("1", "Yes", provenance="human_reviewed")],
            ),
        )
        enriched, coded = label_overlay.apply_reviewed_labels(
            columns, categories, labels,
            {"work": [
                {"dataset": "men.dta", "variable": "work"},
                {"dataset": "women.dta", "variable": "work"},
            ]},
        )

        self.assertEqual("Worked last week", enriched[0]["variable_label"])
        self.assertEqual("source_data",
                         enriched[0]["variable_label_source"])
        self.assertEqual("Yes", coded[0]["values"][0]["value_label"])
        self.assertEqual("source_data",
                         coded[0]["values"][0]["value_label_source"])

    def test_transformed_source_codes_cannot_authorize_or_supply_values(self):
        labels = artifact(source(
            "persons.dta", "raw_id",
            values=[value("1", "First identifier", kind="string")],
        ))
        lineage = {"id": [{
            "dataset": "persons.dta", "variable": "raw_id",
            "value_identity": "transformed",
        }]}
        self.assertEqual(
            set(),
            label_overlay.reviewed_code_identities(
                labels, lineage, "id", "string"),
        )

    def test_nondigit_string_conflict_is_reported_without_exposing_code(self):
        labels = artifact(
            source("men.dta", "sex",
                   values=[value("M", "Male", kind="string")]),
            source("women.dta", "sex",
                   values=[value("M", "Female", kind="string")]),
        )
        assessment = label_overlay.reviewed_code_assessment(
            labels,
            {"sex": [
                {"dataset": "men.dta", "variable": "sex"},
                {"dataset": "women.dta", "variable": "sex"},
            ]},
            "sex",
            "string",
        )

        self.assertEqual(set(), assessment["accepted"])
        self.assertEqual(["conflicting_reviewed_labels"],
                         assessment["issues"])
        self.assertNotIn("M", str(assessment))

    def test_string_and_numeric_codes_never_cross_match(self):
        columns, categories = self.profiles()
        labels = artifact(source(
            "persons.dta", "q1",
            values=[value("1", "String one", kind="string")],
        ))
        _, coded = label_overlay.apply_reviewed_labels(
            columns, categories, labels,
            {"work": [{"dataset": "persons.dta", "variable": "q1"}]},
        )
        answer = coded[0]["values"][0]
        self.assertEqual("", answer["value_label"])
        self.assertEqual("missing", answer["value_label_source"])


if __name__ == "__main__":
    unittest.main()
