"""Questionnaire-derived labels stay evidence-bound and human-reviewed."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import openpyxl


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import questionnaire_labels as ql  # noqa: E402


SHA = "a" * 64


def typed(raw: str, kind: str = "numeric") -> dict:
    return {
        "value_kind": kind,
        "raw_value_text": raw,
        "code_identity": ql.reviewed_label_module.code_identity(raw, kind),
    }


def question(options=None) -> dict:
    return {
        "document_id": "questionnaire-main",
        "page": 2,
        "question_id": "Q7",
        "text_en": "What was the response?",
        "text_original": None,
        "translation_status": "source_english",
        "options": options if options is not None else [
            {
                "option_id": "yes",
                "printed_code": "1",
                "text_en": "Yes",
                "text_original": None,
            },
            {
                "option_id": "no",
                "printed_code": "2",
                "text_en": "No",
                "text_original": None,
            },
            {
                "option_id": "other",
                "printed_code": "4",
                "text_en": "Other",
                "text_original": None,
            },
        ],
    }


def proposal(dataset: str = "raw.dta", variable: str = "x") -> dict:
    return {
        "source_dataset": dataset,
        "source_variable": variable,
        "question": question(),
        "source_binding": {
            "basis": "semantic_match_for_review",
            "evidence": "The profile name and documented question refer to the same response.",
            "certainty": "high",
        },
        "proposed_variable_label": {
            "text": "Survey response",
            "certainty": "high",
            "limitations": [],
        },
        "category_mappings": [
            {
                "stored_code": typed("1"),
                "option_id": "yes",
                "proposed_label": "Yes",
                "mapping_basis": "exact_code",
                "mapping_evidence": None,
                "certainty": "high",
                "limitations": [],
            },
            {
                "stored_code": typed("2"),
                "option_id": "no",
                "proposed_label": "No",
                "mapping_basis": "exact_code",
                "mapping_evidence": None,
                "certainty": "high",
                "limitations": [],
            },
        ],
        "unmatched_stored_codes": [
            {
                "stored_code": typed("3"),
                "reason": "no_questionnaire_option",
            }
        ],
        "unmatched_questionnaire_options": [
            {"option_id": "other", "reason": "not_observed"}
        ],
        "certainty": "high",
        "limitations": ["Stored code 3 has no documented option."],
    }


class QuestionnaireLabelArtifactTests(unittest.TestCase):
    def setUp(self) -> None:
        self.profiles = [
            {
                "source_dataset": "raw.dta",
                "variable": "x",
                "variable_label": "",
                "storage_type": "byte",
                "rule_based_type": "categorical",
            },
            {
                "source_dataset": "raw.dta",
                "variable": "existing",
                "variable_label": "Existing survey question",
                "storage_type": "byte",
                "rule_based_type": "categorical",
            },
            {
                "source_dataset": "raw.dta",
                "variable": "comment",
                "variable_label": "",
                "storage_type": "str20",
                "rule_based_type": "categorical_string",
            },
        ]
        self.categories = [
            {
                "source_dataset": "raw.dta",
                "variable": "x",
                "raw_value": raw,
                "value_kind": "numeric",
                "value_label": "",
            }
            for raw in ("1", "2", "3")
        ] + [
            {
                "source_dataset": "raw.dta",
                "variable": "comment",
                "raw_value": raw,
                "value_kind": "string",
                "value_label": "",
            }
            for raw in ("Alice", "Bob")
        ]
        self.manifest = {
            "source": "questionnaire_folder",
            "documents": [
                {
                    "id": "questionnaire-main",
                    "ref": "Documentation/Questionnaire/main.pdf",
                    "sha256": SHA,
                    "size": 123,
                    "pages": 4,
                }
            ],
        }
        self.page_texts = {
            "questionnaire-main": {
                2: "Q7. What was the response? 1 Yes 2 No 4 Other"
            }
        }

    def build(self, proposals=None, reviewed=None):
        return ql.build_artifact(
            "TST_2024_LFS",
            [proposal()] if proposals is None else proposals,
            profile_rows=self.profiles,
            category_rows=self.categories,
            questionnaire_manifest=self.manifest,
            questionnaire_page_texts=self.page_texts,
            reviewed_labels=reviewed,
        )

    def assertRejected(self, candidate, text: str) -> None:
        with self.assertRaisesRegex(ql.QuestionnaireLabelsError, text):
            self.build([candidate])

    def test_valid_partial_mapping_is_revision_bound(self) -> None:
        document = self.build()
        self.assertEqual(1, len(document["proposals"]))
        self.assertEqual([], document["conflicts"])
        self.assertRegex(
            document["input_revision"]["profile_rows_sha256"], r"^[0-9a-f]{64}$"
        )
        self.assertEqual(
            ["numeric:3e0"],
            [
                row["stored_code"]["code_identity"]
                for row in document["proposals"][0]["unmatched_stored_codes"]
            ],
        )

    def test_equal_answers_deduplicate_and_disagreement_is_a_conflict(self) -> None:
        same = proposal()
        document = self.build([proposal(), same])
        self.assertEqual(1, len(document["proposals"]))
        changed = proposal()
        changed["proposed_variable_label"]["text"] = "Different response label"
        document = self.build([proposal(), changed])
        self.assertEqual([], document["proposals"])
        self.assertEqual(2, len(document["conflicts"][0]["candidates"]))

    def test_unknown_document_and_page_are_rejected(self) -> None:
        candidate = proposal()
        candidate["question"]["document_id"] = "invented"
        self.assertRejected(candidate, "unknown questionnaire page")
        candidate = proposal()
        candidate["question"]["page"] = 5
        self.assertRejected(candidate, "unknown questionnaire page")

    def test_unknown_stored_code_and_inferred_order_are_rejected(self) -> None:
        candidate = proposal()
        candidate["category_mappings"][0]["stored_code"] = typed("9")
        self.assertRejected(candidate, "unknown stored code")
        candidate = proposal()
        candidate["category_mappings"][0]["mapping_basis"] = "inferred_order"
        self.assertRejected(candidate, "schema validation")

    def test_exact_code_must_match_and_documented_crosswalk_needs_evidence(self) -> None:
        candidate = proposal()
        candidate["category_mappings"][0]["option_id"] = "no"
        candidate["category_mappings"][1]["option_id"] = "yes"
        self.assertRejected(candidate, "exact-code mapping")
        candidate = proposal()
        candidate["category_mappings"][0]["mapping_basis"] = "documented_crosswalk"
        self.assertRejected(candidate, "lacks evidence")
        candidate["category_mappings"][0]["mapping_evidence"] = {
            "document_id": "questionnaire-main",
            "page": 2,
            "quote": "1 Yes",
        }
        self.build([candidate])
        candidate["category_mappings"][0]["mapping_evidence"]["page"] = 99
        self.assertRejected(candidate, "unknown questionnaire page")

    def test_question_and_crosswalk_claims_must_appear_on_the_cited_page(self):
        candidate = proposal()
        candidate["question"]["text_en"] = "A fabricated question"
        self.assertRejected(candidate, "question wording")

        candidate = proposal()
        candidate["question"]["options"][0]["text_en"] = "Fabricated answer"
        candidate["category_mappings"][0]["proposed_label"] = "Fabricated answer"
        self.assertRejected(candidate, "questionnaire option")

        candidate = proposal()
        candidate["category_mappings"][0]["mapping_basis"] = "documented_crosswalk"
        candidate["category_mappings"][0]["mapping_evidence"] = {
            "document_id": "questionnaire-main",
            "page": 2,
            "quote": "A fabricated crosswalk",
        }
        self.assertRejected(candidate, "crosswalk quote")

    def test_visual_only_page_is_downgraded_for_manual_review(self):
        self.page_texts["questionnaire-main"][2] = None
        document = self.build()
        result = document["proposals"][0]
        self.assertEqual("medium", result["certainty"])
        self.assertEqual("medium", result["source_binding"]["certainty"])
        self.assertIn(ql.VISUAL_ONLY_LIMITATION, result["limitations"])

    def test_category_labels_have_a_safe_storage_limit(self):
        candidate = proposal()
        candidate["question"]["options"][0]["text_en"] = "X" * 32_001
        candidate["category_mappings"][0]["proposed_label"] = "X" * 32_001
        self.assertRejected(candidate, "schema validation")

    def test_every_open_code_and_questionnaire_option_is_accounted_for(self) -> None:
        candidate = proposal()
        candidate["unmatched_stored_codes"] = []
        self.assertRejected(candidate, "every open stored code")
        candidate = proposal()
        candidate["unmatched_questionnaire_options"] = []
        self.assertRejected(candidate, "every questionnaire option")

    def test_already_labelled_options_are_context_not_new_proposals(self) -> None:
        self.categories[0]["value_label"] = "Yes"
        records = ql.candidate_records(self.profiles, self.categories)
        x = next(row for row in records if row["source_variable"] == "x")
        self.assertEqual(
            ["numeric:2e0", "numeric:3e0"],
            [row["code_identity"] for row in x["open_categories"]],
        )
        observed = {row["code_identity"]: row for row in x["observed_categories"]}
        self.assertEqual("labelled", observed["numeric:1e0"]["status"])
        self.assertEqual("Yes", observed["numeric:1e0"]["current_label"])

        candidate = proposal()
        candidate["category_mappings"] = candidate["category_mappings"][1:]
        candidate["unmatched_questionnaire_options"].insert(
            0, {"option_id": "yes", "reason": "already_labelled"}
        )
        self.build([candidate])

        candidate["unmatched_questionnaire_options"][0]["option_id"] = "other"
        candidate["unmatched_questionnaire_options"][1]["option_id"] = "yes"
        with self.assertRaisesRegex(
                ql.QuestionnaireLabelsError, "already-labelled option"):
            self.build([candidate])

    def test_exact_question_id_normalization_preserves_boundaries(self) -> None:
        self.profiles[0]["variable"] = "q1_02"
        for row in self.categories:
            if row["variable"] == "x":
                row["variable"] = "q1_02"
        candidate = proposal(variable="q1_02")
        candidate["source_binding"]["basis"] = "exact_question_id"
        candidate["question"]["question_id"] = "Q1.02"
        self.build([candidate])

        candidate["question"]["question_id"] = "Q10.2"
        self.assertRejected(candidate, "exact question-id")

    def test_free_text_values_cannot_be_enumerated(self) -> None:
        candidate = proposal(variable="comment")
        candidate["question"] = question([
            {
                "option_id": "alice",
                "printed_code": "Alice",
                "text_en": "Alice label",
                "text_original": None,
            },
            {
                "option_id": "bob",
                "printed_code": "Bob",
                "text_en": "Bob label",
                "text_original": None,
            },
        ])
        candidate["category_mappings"] = [
            {
                "stored_code": typed(raw, "string"),
                "option_id": raw.casefold(),
                "proposed_label": f"{raw} label",
                "mapping_basis": "exact_code",
                "mapping_evidence": None,
                "certainty": "high",
                "limitations": [],
            }
            for raw in ("Alice", "Bob")
        ]
        candidate["unmatched_stored_codes"] = []
        candidate["unmatched_questionnaire_options"] = []
        self.assertRejected(candidate, "withheld category values")

    def test_unlabelled_string_categories_are_withheld_even_when_binary(self):
        profiles = [
            {"source_dataset": "raw.dta", "variable": "sex_code",
             "variable_label": "", "storage_type": "str1",
             "rule_based_type": "binary_string"},
            {"source_dataset": "raw.dta", "variable": "comment",
             "variable_label": "", "storage_type": "str20",
             "rule_based_type": "categorical_string"},
        ]
        categories = [
            {"source_dataset": "raw.dta", "variable": "sex_code",
             "raw_value": value, "value_kind": "string", "value_label": ""}
            for value in ("M", "F")
        ] + [
            {"source_dataset": "raw.dta", "variable": "comment",
             "raw_value": value, "value_kind": "string", "value_label": ""}
            for value in ("Alice", "Bob")
        ]
        records = ql.candidate_records(profiles, categories)
        by_name = {row["source_variable"]: row for row in records}
        self.assertEqual("withheld", by_name["sex_code"]["category_status"])
        self.assertEqual([], by_name["sex_code"]["open_categories"])
        self.assertEqual([], by_name["sex_code"]["observed_categories"])
        self.assertEqual("withheld", by_name["comment"]["category_status"])
        self.assertEqual([], by_name["comment"]["open_categories"])

    def test_empty_proposal_must_be_reported_as_unresolved(self) -> None:
        candidate = proposal()
        candidate["proposed_variable_label"] = None
        candidate["category_mappings"] = []
        self.assertRejected(candidate, "schema validation")

    def test_existing_and_rejected_labels_cannot_be_overwritten(self) -> None:
        candidate = proposal(variable="existing")
        candidate["question"] = question([])
        candidate["category_mappings"] = []
        candidate["unmatched_stored_codes"] = []
        candidate["unmatched_questionnaire_options"] = []
        self.assertRejected(candidate, "decided variable label")

        reviewed = self.reviewed_rejection()
        with self.assertRaisesRegex(ql.QuestionnaireLabelsError, "decided variable label"):
            self.build([proposal()], reviewed=reviewed)

    def test_reviewed_category_tombstone_cannot_be_overwritten(self) -> None:
        reviewed = self.reviewed_rejection(variable_rejected=False, value_rejected=True)
        with self.assertRaisesRegex(ql.QuestionnaireLabelsError, "decided category label"):
            self.build([proposal()], reviewed=reviewed)

    def test_changed_evidence_makes_an_artifact_stale(self) -> None:
        document = self.build()
        changed = deepcopy(self.profiles)
        changed[0]["total_obs"] = 100
        with self.assertRaisesRegex(ql.QuestionnaireLabelsError, "stale"):
            ql.validate_artifact(
                document,
                profile_rows=changed,
                category_rows=self.categories,
                questionnaire_manifest=self.manifest,
                questionnaire_page_texts=self.page_texts,
            )

    def test_atomic_write_and_validated_read(self) -> None:
        document = self.build()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "labels" / "questionnaire-label-proposals.json"
            ql.write_artifact(
                path,
                document,
                profile_rows=self.profiles,
                category_rows=self.categories,
                questionnaire_manifest=self.manifest,
                questionnaire_page_texts=self.page_texts,
            )
            loaded = ql.load_artifact(
                path,
                profile_rows=self.profiles,
                category_rows=self.categories,
                questionnaire_manifest=self.manifest,
                questionnaire_page_texts=self.page_texts,
            )
        self.assertEqual(document, loaded)

    def test_review_selection_uses_stable_identities(self) -> None:
        document = self.build()
        items = ql.review_items(document)
        variable = next(row for row in items if row["kind"] == "variable")
        categories = [row for row in items if row["kind"] == "category"]
        selections = {
            variable["item_id"]: {"decision": "accept"},
            categories[0]["item_id"]: {
                "decision": "edit",
                "text": "Affirmative",
            },
            categories[1]["item_id"]: {"decision": "reject"},
        }
        result = ql.apply_review_selections(document, selections)
        self.assertEqual(2, len(result["accepted"]))
        self.assertEqual(1, len(result["rejected"]))
        self.assertEqual([], result["deferred"])
        self.assertNotIn("candidate_text", result["rejected"][0])
        self.assertEqual(
            {"human_reviewed"},
            {row["provenance"] for row in result["accepted"]},
        )

    def test_unresolved_answers_are_deduplicated_and_never_review_items(self) -> None:
        unresolved = {
            "source_dataset": "raw.dta",
            "source_variable": "x",
            "reason": "no_question_found",
            "needed_evidence": "A questionnaire page that identifies x.",
        }
        document = ql.build_artifact(
            "TST_2024_LFS",
            [],
            unresolved=[unresolved, deepcopy(unresolved)],
            profile_rows=self.profiles,
            category_rows=self.categories,
            questionnaire_manifest=self.manifest,
            questionnaire_page_texts=self.page_texts,
        )
        self.assertEqual([unresolved], document["unresolved"])
        self.assertEqual([], ql.review_items(document))

        conflict = ql.build_artifact(
            "TST_2024_LFS",
            [proposal()],
            unresolved=[unresolved],
            profile_rows=self.profiles,
            category_rows=self.categories,
            questionnaire_manifest=self.manifest,
            questionnaire_page_texts=self.page_texts,
        )
        self.assertEqual([], conflict["proposals"])
        self.assertEqual([], conflict["unresolved"])
        self.assertEqual(2, len(conflict["conflicts"][0]["candidates"]))

    def test_already_decided_accepts_a_category_level_review_decision(self) -> None:
        unresolved = {
            "source_dataset": "raw.dta",
            "source_variable": "x",
            "reason": "already_decided",
            "needed_evidence": "The category was already reviewed.",
        }
        reviewed = self.reviewed_rejection(
            variable_rejected=False, value_rejected=True
        )
        document = ql.build_artifact(
            "TST_2024_LFS",
            [],
            unresolved=[unresolved],
            profile_rows=self.profiles,
            category_rows=self.categories,
            questionnaire_manifest=self.manifest,
            questionnaire_page_texts=self.page_texts,
            reviewed_labels=reviewed,
        )
        self.assertEqual([unresolved], document["unresolved"])

    def test_variable_labels_are_limited_to_statas_80_characters(self) -> None:
        candidate = proposal()
        candidate["proposed_variable_label"]["text"] = "x" * 81
        self.assertRejected(candidate, "schema validation")
        document = self.build()
        item = next(row for row in ql.review_items(document)
                    if row["kind"] == "variable")
        with self.assertRaisesRegex(ql.QuestionnaireLabelsError, "80 characters"):
            ql.apply_review_selections(document, {
                item["item_id"]: {"decision": "edit", "text": "x" * 81}
            })

    def test_candidate_records_exclude_decisions_and_withhold_free_text(self) -> None:
        records = ql.candidate_records(self.profiles, self.categories)
        by_variable = {row["source_variable"]: row for row in records}
        self.assertNotIn("existing", by_variable)
        self.assertEqual(
            ["numeric:1e0", "numeric:2e0", "numeric:3e0"],
            [row["code_identity"] for row in by_variable["x"]["open_categories"]],
        )
        self.assertEqual("withheld", by_variable["comment"]["category_status"])
        self.assertEqual([], by_variable["comment"]["open_categories"])

        reviewed = self.reviewed_rejection(variable_rejected=False, value_rejected=True)
        records = ql.candidate_records(
            self.profiles,
            self.categories,
            reviewed_labels=reviewed,
            survey_id="TST_2024_LFS",
        )
        x = next(row for row in records if row["source_variable"] == "x")
        self.assertEqual(
            ["numeric:2e0", "numeric:3e0"],
            [row["code_identity"] for row in x["open_categories"]],
        )

    def test_workbook_context_keeps_blank_categories_and_rejects_formulas(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tst_harmonizer_workbook.xlsx"
            self.write_context_workbook(path)
            profiles, categories = ql.read_workbook_context(path)
            self.assertEqual("x", profiles[0]["variable"])
            self.assertEqual("", categories[0]["value_label"])
            self.assertEqual("numeric:1e0", categories[0]["code_identity"])

            book = openpyxl.load_workbook(path)
            book["categorical_values"]["D2"] = '=CONCAT("Y","es")'
            book.save(path)
            book.close()
            with self.assertRaisesRegex(ql.QuestionnaireLabelsError, "safely"):
                ql.read_workbook_context(path)

    def test_workbook_context_detects_a_change_during_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tst_harmonizer_workbook.xlsx"
            self.write_context_workbook(path)
            real = ql.workbook_metadata._fingerprint(path)
            changed = {**real, "size": real["size"] + 1}
            with mock.patch.object(
                    ql.workbook_metadata, "_fingerprint",
                    side_effect=[real, changed]):
                with self.assertRaisesRegex(
                        ql.QuestionnaireLabelsError, "changed while being read"):
                    ql.read_workbook_context(path)

    @staticmethod
    def write_context_workbook(path: Path, build_id: str = "test-build") -> None:
        book = openpyxl.Workbook()
        profile = book.active
        profile.title = "raw_variable_profile"
        profile.append([
            "source_dataset", "variable", "variable_label", "storage_type",
            "rule_based_type", "distinct_nonmissing", "label_source",
        ])
        profile.append(["raw.dta", "x", "", "byte", "categorical", 1, "missing"])
        values = book.create_sheet("categorical_values")
        values.append([
            "source_dataset", "variable", "raw_value", "value_label",
            "value_kind", "n_obs", "label_source",
        ])
        values.append(["raw.dta", "x", 1, "", "numeric", 12, "missing"])
        marker = book.create_sheet(ql.reviewed_label_module.BUILD_MARKER_SHEET)
        marker.append(["key", "value"])
        marker.append(["schema_version", "1"])
        marker.append(["build_id", build_id])
        marker.sheet_state = "veryHidden"
        book.save(path)
        book.close()

    def test_workbook_build_identity_is_part_of_the_input_revision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first_path = Path(tmp) / "first_harmonizer_workbook.xlsx"
            second_path = Path(tmp) / "second_harmonizer_workbook.xlsx"
            self.write_context_workbook(first_path, "build-one")
            self.write_context_workbook(second_path, "build-two")
            first_profiles, first_categories = ql.read_workbook_context(first_path)
            second_profiles, second_categories = ql.read_workbook_context(second_path)
            self.assertEqual("build-one", first_profiles[0]["profile_build_id"])
            self.assertEqual("build-two", second_profiles[0]["profile_build_id"])
            document = ql.build_artifact(
                "TST_2024_LFS", [], unresolved=[],
                profile_rows=first_profiles,
                category_rows=first_categories,
                questionnaire_manifest=self.manifest,
                questionnaire_page_texts=self.page_texts,
            )
            with self.assertRaisesRegex(ql.QuestionnaireLabelsError, "stale"):
                ql.validate_artifact(
                    document,
                    profile_rows=second_profiles,
                    category_rows=second_categories,
                    questionnaire_manifest=self.manifest,
                    questionnaire_page_texts=self.page_texts,
                )

    @staticmethod
    def reviewed_rejection(*, variable_rejected=True, value_rejected=False):
        variable = {
            "source_dataset": "raw.dta",
            "source_variable": "x",
            "value_labels": [],
        }
        if variable_rejected:
            variable["variable_label_rejected"] = True
        if value_rejected:
            variable["rejected_value_labels"] = [typed("1")]
        return {
            "schema_version": "1.2",
            "status": "ready",
            "survey_id": "TST_2024_LFS",
            "input_revision": {
                "workbook": {
                    "ref": "Work/harmonization-prep/workbooks/tst_harmonizer_workbook.xlsx",
                    "file": "tst_harmonizer_workbook.xlsx",
                    "sha256": SHA,
                    "size": 100,
                },
                "metadata_snapshot_sha256": SHA,
                "profile_build": {
                    "ref": "Work/harmonization-prep/workbooks/tst_build.json",
                    "sha256": SHA,
                    "size": 100,
                    "build_id": "test-build",
                    "inputs": [{"name": "raw.dta", "sha256": SHA}],
                    "name_mapping_sha256": {"raw.dta": None},
                },
            },
            "variables": [variable],
        }


if __name__ == "__main__":
    unittest.main()
