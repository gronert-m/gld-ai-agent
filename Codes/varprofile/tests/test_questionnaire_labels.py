"""Questionnaire-derived labels stay evidence-bound and human-reviewed.

CHANGED (2026-10-02, label fill build): the fill proposes variable labels
only. The fixtures lose their category mappings and their options, and the
category tests are deleted or inverted. The reason, owner 2026-10-01: "make
sure it only does the label for the variable not the categories". The new
tests cover the schema refusal, the bulk rule and the quote normalization.
"""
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


def question() -> dict:
    # CHANGED (2026-10-02, label fill build): no "options" (reason R1).
    return {
        "document_id": "questionnaire-main",
        "page": 2,
        "question_id": "Q7",
        "text_en": "What was the response?",
        "text_original": None,
        "translation_status": "source_english",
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
        # CHANGED (2026-10-02, label fill build): the 2 category mappings
        # and the unmatched lists are gone (reason R1).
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
        # CHANGED (2026-10-02, label fill build): the assertion
        # unmatched_stored_codes == ["numeric:3e0"] is gone, because a
        # proposal holds no category (reason R1). The revision binding stays.
        document = self.build()
        self.assertEqual(1, len(document["proposals"]))
        self.assertEqual([], document["conflicts"])
        self.assertEqual("2.0", document["schema_version"])
        self.assertRegex(
            document["input_revision"]["profile_rows_sha256"], r"^[0-9a-f]{64}$"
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

    def test_a_category_mapping_is_refused(self) -> None:
        # CHANGED (2026-10-02, label fill build): this was
        # test_unknown_stored_code_and_inferred_order_are_rejected. The schema
        # now refuses every category mapping (reason R1); test 31 of the spec.
        candidate = proposal()
        candidate["category_mappings"] = [{
            "stored_code": typed("1"), "option_id": "yes",
            "proposed_label": "Yes", "mapping_basis": "exact_code",
            "mapping_evidence": None, "certainty": "high", "limitations": [],
        }]
        self.assertRejected(candidate, "schema validation")
        candidate = proposal()
        candidate["category_mappings"] = []
        self.assertRejected(candidate, "schema validation")
        candidate = proposal()
        candidate["question"]["options"] = [
            {"option_id": "yes", "printed_code": "1", "text_en": "Yes",
             "text_original": None}]
        self.assertRejected(candidate, "schema validation")
        candidate = proposal()
        candidate["proposed_variable_label"] = None
        self.assertRejected(candidate, "schema validation")
        document = self.build()
        document["schema_version"] = "1.0"
        with self.assertRaisesRegex(ql.QuestionnaireLabelsError, "schema validation"):
            ql.validate_artifact(
                document,
                profile_rows=self.profiles,
                category_rows=self.categories,
                questionnaire_manifest=self.manifest,
                questionnaire_page_texts=self.page_texts,
            )

    def test_question_and_crosswalk_claims_must_appear_on_the_cited_page(self):
        # CHANGED (2026-10-02, label fill build): the option and crosswalk
        # parts are gone with the categories (reason R1). The wording part
        # stays.
        candidate = proposal()
        candidate["question"]["text_en"] = "A fabricated question"
        self.assertRejected(candidate, "question wording")

    def test_visual_only_page_is_downgraded_for_manual_review(self):
        self.page_texts["questionnaire-main"][2] = None
        document = self.build()
        result = document["proposals"][0]
        self.assertEqual("medium", result["certainty"])
        self.assertEqual("medium", result["source_binding"]["certainty"])
        self.assertIn(ql.VISUAL_ONLY_LIMITATION, result["limitations"])

    def test_already_labelled_options_are_context_not_new_proposals(self) -> None:
        # CHANGED (2026-10-02, label fill build): the open_categories
        # assertion and the already_labelled option part are gone (reason
        # R1). New assertion: the unlabelled codes 2 and 3 appear only as a
        # count (spec 6.2).
        self.categories[0]["value_label"] = "Yes"
        records = ql.candidate_records(self.profiles, self.categories)
        x = next(row for row in records if row["source_variable"] == "x")
        self.assertNotIn("open_categories", x)
        observed = {row["code_identity"]: row for row in x["observed_categories"]}
        self.assertEqual(["numeric:1e0"], list(observed))
        self.assertEqual("Yes", observed["numeric:1e0"]["current_label"])
        self.assertEqual(2, x["unlabelled_code_count"])
        self.assertNotIn('"2"', json.dumps(x["observed_categories"]))
        self.assertNotIn('"3"', json.dumps(x["observed_categories"]))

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
        # CHANGED (2026-10-02, label fill build): the two open_categories
        # assertions are gone (reason R1). The others stay.
        self.assertEqual("withheld", by_name["sex_code"]["category_status"])
        self.assertEqual([], by_name["sex_code"]["observed_categories"])
        self.assertEqual("withheld", by_name["comment"]["category_status"])
        self.assertEqual([], by_name["comment"]["observed_categories"])

    def test_empty_proposal_must_be_reported_as_unresolved(self) -> None:
        candidate = proposal()
        candidate["proposed_variable_label"] = None
        self.assertRejected(candidate, "schema validation")

    def test_existing_and_rejected_labels_cannot_be_overwritten(self) -> None:
        candidate = proposal(variable="existing")
        self.assertRejected(candidate, "decided variable label")

        reviewed = self.reviewed_rejection()
        with self.assertRaisesRegex(ql.QuestionnaireLabelsError, "decided variable label"):
            self.build([proposal()], reviewed=reviewed)

    def test_reviewed_category_tombstone_cannot_be_overwritten(self) -> None:
        # CHANGED (2026-10-02, label fill build): a proposal holds no
        # category, so the category tombstone cannot be overwritten by
        # construction (reason R1). The test now asserts that a variable
        # with a rejected category and an open variable label is still a
        # candidate, and that its variable proposal builds.
        reviewed = self.reviewed_rejection(variable_rejected=False, value_rejected=True)
        records = ql.candidate_records(
            self.profiles, self.categories, reviewed_labels=reviewed,
            survey_id="TST_2024_LFS")
        self.assertIn("x", {row["source_variable"] for row in records})
        document = self.build([proposal()], reviewed=reviewed)
        self.assertEqual(1, len(document["proposals"]))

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
        # CHANGED (2026-10-02, label fill build): the counts are variable
        # counts (reason R1). Two variables replace the variable and its
        # two categories: x is edited and comment is rejected.
        comment = proposal(variable="comment")
        comment["proposed_variable_label"]["text"] = "Free comment"
        document = self.build([proposal(), comment])
        items = ql.review_items(document)
        self.assertEqual({"variable"}, {row["kind"] for row in items})
        by_name = {row["source_variable"]: row for row in items}
        selections = {
            by_name["x"]["item_id"]: {
                "decision": "edit",
                "text": "Affirmative survey response",
            },
            by_name["comment"]["item_id"]: {"decision": "reject"},
        }
        result = ql.apply_review_selections(document, selections)
        self.assertEqual(1, len(result["accepted"]))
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
        # CHANGED (2026-10-02, label fill build): inverted. Only a decision
        # on the variable label makes already_decided true, because the fill
        # proposes variable labels only (reason R1).
        unresolved = {
            "source_dataset": "raw.dta",
            "source_variable": "x",
            "reason": "already_decided",
            "needed_evidence": "The category was already reviewed.",
        }
        reviewed = self.reviewed_rejection(
            variable_rejected=False, value_rejected=True
        )
        with self.assertRaisesRegex(
                ql.QuestionnaireLabelsError, "already-decided answer has no decision"):
            ql.build_artifact(
                "TST_2024_LFS",
                [],
                unresolved=[unresolved],
                profile_rows=self.profiles,
                category_rows=self.categories,
                questionnaire_manifest=self.manifest,
                questionnaire_page_texts=self.page_texts,
                reviewed_labels=reviewed,
            )
        document = ql.build_artifact(
            "TST_2024_LFS",
            [],
            unresolved=[unresolved],
            profile_rows=self.profiles,
            category_rows=self.categories,
            questionnaire_manifest=self.manifest,
            questionnaire_page_texts=self.page_texts,
            reviewed_labels=self.reviewed_rejection(),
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
        # CHANGED (2026-10-02, label fill build): the open_categories
        # assertions are gone (reason R1). The free-text withholding stays,
        # and a rejected variable label now removes the record.
        records = ql.candidate_records(self.profiles, self.categories)
        by_variable = {row["source_variable"]: row for row in records}
        self.assertNotIn("existing", by_variable)
        self.assertEqual([], by_variable["x"]["observed_categories"])
        self.assertEqual(3, by_variable["x"]["unlabelled_code_count"])
        self.assertEqual("withheld", by_variable["comment"]["category_status"])
        self.assertEqual([], by_variable["comment"]["observed_categories"])
        self.assertNotIn("Alice", json.dumps(records))

        records = ql.candidate_records(
            self.profiles,
            self.categories,
            reviewed_labels=self.reviewed_rejection(),
            survey_id="TST_2024_LFS",
        )
        self.assertNotIn("x", {row["source_variable"] for row in records})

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


def _exact(dataset, variable, document_id, page, question_id, wording, label,
           *, translated=None):
    """An exact_question_id proposal at high certainty."""
    return {
        "source_dataset": dataset,
        "source_variable": variable,
        "question": {
            "document_id": document_id,
            "page": page,
            "question_id": question_id,
            "text_en": wording,
            "text_original": translated,
            "translation_status": ("translated_to_english" if translated
                                   else "source_english"),
        },
        "source_binding": {
            "basis": "exact_question_id",
            "evidence": "The printed name equals the source variable.",
            "certainty": "high",
        },
        "proposed_variable_label": {
            "text": label, "certainty": "high", "limitations": [],
        },
        "certainty": "high",
        "limitations": [],
    }


class TheBulkRuleAndTheQuoteCheck(unittest.TestCase):
    """Spec tests 28, 29, 30, 32 and 33. All files and texts are invented.

    The file texts come from the real file tool (QuestionnaireToolProvider
    over survey_tools.document_rows), so the rows have the places that the
    validator gets in a real run.
    """

    NAMES = ("age", "sex", "inc", "urban", "hhid", "wgt", "month",
             "region", "q1", "q3", "q4")

    @classmethod
    def setUpClass(cls) -> None:
        codes = Path(__file__).resolve().parents[2]
        for folder in ("harmonization", "readiness"):
            if str(codes / folder) not in sys.path:
                sys.path.insert(0, str(codes / folder))
        import docx
        import hashlib
        import section_session

        cls.holder = tempfile.TemporaryDirectory()
        survey = Path(cls.holder.name) / "ZZZ_2025_LFS"
        technical = survey / "Doc" / "Technical"
        technical.mkdir(parents=True)
        book = openpyxl.Workbook()
        sheet = book.active
        sheet.title = "Dict"
        sheet.append(["Variable", "Label", "Codes"])
        sheet.append(["age", "Age in completed years", None])
        sheet.append(["sex", "Sex of household member", "1 = Male\n2 = Female"])
        sheet.append(["inc", "Monthly income\nfrom main job", None])
        sheet.append(["urban", "Urban or rural area", "1 = Urban\n2 = Rural"])
        book.save(technical / "dict.xlsx")
        two = openpyxl.Workbook()
        first = two.active
        first.title = "Household"
        first.append(["Variable", "Label"])
        first.append(["q1", "Number of rooms"])
        second = two.create_sheet("Person")
        second.append(["Variable", "Label"])
        second.append(["q1", "Relationship to head"])
        two.save(technical / "two_sheets.xlsx")
        (technical / "dict.csv").write_text(
            "Variable,Label\nhhid,Household identifier\nwgt,Survey weight\n",
            encoding="utf-8")
        (technical / "dict.txt").write_text(
            "Variable list\nmonth   Month of interview\n"
            "region  Region of residence\n", encoding="utf-8")
        word = docx.Document()
        word.add_paragraph("The codebook of the survey")
        table = word.add_table(rows=3, cols=2)
        for row, (name, label) in enumerate((
                ("Name", "Label"), ("age", "Age in completed years"),
                ("sex", "Sex of member"))):
            table.cell(row, 0).text = name
            table.cell(row, 1).text = label
        word.save(technical / "codebook.docx")
        files = []
        for name in ("dict.xlsx", "two_sheets.xlsx", "dict.csv", "dict.txt",
                     "codebook.docx"):
            data = (technical / name).read_bytes()
            files.append({"id": "technical-" + name.replace(".", "-"),
                          "ref": f"Doc/Technical/{name}",
                          "sha256": hashlib.sha256(data).hexdigest(),
                          "size": len(data)})
        cls.manifest = {
            "source": "questionnaire_folder",
            "documents": [{"id": "q-main", "ref": "Doc/Questionnaires/q.pdf",
                           "sha256": SHA, "size": 1, "pages": 3}],
            "files": files,
        }
        paths = section_session.resolve_questionnaire_paths(
            survey, {"questionnaires": {**cls.manifest, "documents": []}})
        provider = section_session.QuestionnaireToolProvider(
            {"questionnaires": {**cls.manifest, "documents": []}}, paths)
        cls.page_texts = {item["id"]: {1: provider.page_text(item["id"], 1)}
                          for item in files}
        cls.page_texts["q-main"] = {
            1: "Q3. How old are you? (in completed years)\n"
               "Q4. What is your sex? 1 Male 2 Female",
            2: "Q.3 How old are you?",
            3: "Q3. How old are you?",
        }
        cls.profiles = [
            {"source_dataset": "p.dta", "variable": name, "variable_label": "",
             "storage_type": "byte", "rule_based_type": "continuous"}
            for name in cls.NAMES
        ]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.holder.cleanup()

    def built(self, candidate) -> dict:
        document = ql.build_artifact(
            "ZZZ_2025_LFS", [candidate], profile_rows=self.profiles,
            category_rows=[], questionnaire_manifest=self.manifest,
            questionnaire_page_texts=self.page_texts)
        return document["proposals"][0]

    def assertStaysHigh(self, candidate) -> None:
        result = self.built(candidate)
        self.assertEqual("high", result["certainty"], result["limitations"])
        self.assertEqual("high", result["proposed_variable_label"]["certainty"])
        self.assertEqual([], result["limitations"])

    def assertDropsToMedium(self, candidate, limitation) -> None:
        result = self.built(candidate)
        self.assertEqual("medium", result["certainty"])
        self.assertEqual("medium", result["source_binding"]["certainty"])
        self.assertEqual("medium", result["proposed_variable_label"]["certainty"])
        self.assertIn(limitation, result["limitations"])

    def test_28_a_file_quote_must_be_in_the_file(self) -> None:
        # (W) the quote is in the file.
        self.built(_exact("p.dta", "age", "technical-dict-xlsx", 1, "age",
                          "Age in completed years", "Age in completed years"))
        # (C) the quote is not in the file.
        with self.assertRaisesRegex(ql.QuestionnaireLabelsError, "question wording"):
            self.built(_exact("p.dta", "age", "technical-dict-xlsx", 1, "age",
                              "Age at last birthday", "Age at last birthday"))

    def test_29_a_file_row_must_hold_the_name_and_the_label(self) -> None:
        # (W) a row holds the name cell and the label: an .xlsx row with a
        # multi-line cell, a .csv row, a .txt line and a .docx table row.
        self.assertStaysHigh(_exact(
            "p.dta", "urban", "technical-dict-xlsx", 1, "urban",
            "Urban or rural area", "Urban or rural area"))
        self.assertStaysHigh(_exact(
            "p.dta", "inc", "technical-dict-xlsx", 1, "inc",
            "Monthly income", "Monthly income from main job"))
        self.assertStaysHigh(_exact(
            "p.dta", "wgt", "technical-dict-csv", 1, "wgt",
            "Survey weight", "Survey weight"))
        self.assertStaysHigh(_exact(
            "p.dta", "region", "technical-dict-txt", 1, "region",
            "Region of residence", "Region of residence"))
        self.assertStaysHigh(_exact(
            "p.dta", "sex", "technical-codebook-docx", 1, "sex",
            "Sex of member", "Sex of member"))
        # (C) the two r1 cases: the label of the age row on the sex row, and
        # the inc variable with the quote and label of the sex row.
        self.assertDropsToMedium(_exact(
            "p.dta", "sex", "technical-dict-xlsx", 1, "sex",
            "Sex of household member", "Age in completed years"),
            ql.EXACT_ROW_LIMITATION)
        self.assertDropsToMedium(_exact(
            "p.dta", "inc", "technical-dict-xlsx", 1, "inc",
            "Sex of household member", "Sex of household member"),
            ql.EXACT_ROW_LIMITATION)
        # (C) a name that is not in the file, and the label of another row.
        self.assertDropsToMedium(_exact(
            "p.dta", "q4", "technical-dict-xlsx", 1, "q4",
            "Monthly income", "Monthly income from main job"),
            ql.EXACT_ROW_LIMITATION)
        self.assertDropsToMedium(_exact(
            "p.dta", "hhid", "technical-dict-csv", 1, "hhid",
            "Survey weight", "Survey weight"), ql.EXACT_ROW_LIMITATION)
        # (C) two sheets list q1 with different labels.
        self.assertDropsToMedium(_exact(
            "p.dta", "q1", "technical-two_sheets-xlsx", 1, "q1",
            "Number of rooms", "Number of rooms"), ql.EXACT_SHEET_LIMITATION)

    def test_29_a_pdf_quote_must_follow_the_printed_id(self) -> None:
        # (W) the wording starts after the printed id, also for "Q.3".
        self.assertStaysHigh(_exact(
            "p.dta", "q3", "q-main", 1, "Q3", "How old are you?",
            "Age in completed years"))
        self.assertStaysHigh(_exact(
            "p.dta", "q3", "q-main", 2, "Q3", "How old are you?",
            "Age in completed years"))
        # (C) r11: the id is not on the page. The adjacent case: the page
        # prints Q4, but the quote is the wording of Q3.
        self.assertDropsToMedium(_exact(
            "p.dta", "inc", "q-main", 3, "inc", "How old are you?",
            "Age in completed years"), ql.EXACT_PAGE_LIMITATION)
        self.assertDropsToMedium(_exact(
            "p.dta", "q4", "q-main", 1, "Q4", "How old are you?",
            "Age in completed years"), ql.EXACT_PAGE_LIMITATION)

    def test_29_a_stored_high_item_that_fails_the_rule_is_refused(self) -> None:
        # (C) a stored artifact cannot carry the wrong pair at high.
        document = ql.build_artifact(
            "ZZZ_2025_LFS", [_exact(
                "p.dta", "q4", "q-main", 1, "Q4", "How old are you?",
                "Age in completed years")],
            profile_rows=self.profiles, category_rows=[],
            questionnaire_manifest=self.manifest,
            questionnaire_page_texts=self.page_texts)
        forged = deepcopy(document)
        item = forged["proposals"][0]
        item["certainty"] = item["source_binding"]["certainty"] = "high"
        item["proposed_variable_label"]["certainty"] = "high"
        item["limitations"] = []
        with self.assertRaisesRegex(ql.QuestionnaireLabelsError, "not marked"):
            ql.validate_artifact(
                forged, profile_rows=self.profiles, category_rows=[],
                questionnaire_manifest=self.manifest,
                questionnaire_page_texts=self.page_texts)

    def test_30_the_quote_check_keeps_vowel_and_tone_marks(self) -> None:
        norm = ql._normalized_evidence_text
        # (W) a Hindi quote matches its own word, and Thai keeps its marks.
        self.assertTrue(ql._claim_is_on_page("आयु", "प्रश्न 3. आयु (वर्ष)"))
        self.assertEqual("อายุ", norm("อายุ"))
        self.assertTrue(ql._claim_is_on_page("อายุ", "ข้อ 3 อายุ ปี"))
        # (C) "आयु" (age) does not match a page that prints only "आय"
        # (income).
        self.assertNotEqual(norm("आयु"), norm("आय"))
        self.assertFalse(ql._claim_is_on_page("आयु", "प्रश्न 4. आय"))
        # (W) an English quote with other punctuation still matches.
        self.assertTrue(ql._claim_is_on_page(
            "How old are you? (in years)", "Q3 - How old are you, in years."))

    def test_32_a_decided_variable_with_open_categories_is_not_a_candidate(self):
        profiles = [{"source_dataset": "p.dta", "variable": "sex",
                     "variable_label": "Sex of member", "storage_type": "byte",
                     "rule_based_type": "binary"}]
        categories = [{"source_dataset": "p.dta", "variable": "sex",
                       "raw_value": raw, "value_kind": "numeric",
                       "value_label": ""} for raw in ("1", "2")]
        self.assertEqual([], ql.candidate_records(profiles, categories))
        # (C) an excluded variable is not a candidate either (exact first).
        profiles[0]["variable_label"] = ""
        self.assertEqual(1, len(ql.candidate_records(profiles, categories)))
        self.assertEqual([], ql.candidate_records(
            profiles, categories, exclude=[("p.dta", "sex")]))

    def test_33_only_labelled_codes_go_to_the_model(self) -> None:
        profiles = [{"source_dataset": "p.dta", "variable": "wage",
                     "variable_label": "", "storage_type": "double",
                     "rule_based_type": "binary"},
                    {"source_dataset": "p.dta", "variable": "sex",
                     "variable_label": "", "storage_type": "byte",
                     "rule_based_type": "binary"}]
        categories = [{"source_dataset": "p.dta", "variable": "wage",
                       "raw_value": raw, "value_kind": "numeric",
                       "value_label": ""} for raw in ("424242", "500")] + [
            {"source_dataset": "p.dta", "variable": "sex", "raw_value": "1",
             "value_kind": "numeric", "value_label": "Male"},
            {"source_dataset": "p.dta", "variable": "sex", "raw_value": "2",
             "value_kind": "numeric", "value_label": "Female"}]
        records = {row["source_variable"]: row
                   for row in ql.candidate_records(profiles, categories)}
        # (C) the unlabelled 2-value column gives a count and no code.
        self.assertEqual(2, records["wage"]["unlabelled_code_count"])
        self.assertEqual([], records["wage"]["observed_categories"])
        self.assertNotIn("424242", json.dumps(records))
        # (W) labelled codes keep their labels.
        self.assertEqual(
            {"1": "Male", "2": "Female"},
            {row["raw_value_text"]: row["current_label"]
             for row in records["sex"]["observed_categories"]})
        self.assertEqual(0, records["sex"]["unlabelled_code_count"])


if __name__ == "__main__":
    unittest.main()
