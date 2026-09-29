from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import questionnaire_label_review as review
import workbook_labels


PROFILE_COLUMNS = [
    "source_dataset", "variable", "variable_label", "storage_type",
    "rule_based_type",
]
VALUE_COLUMNS = [
    "source_dataset", "variable", "variable_label", "raw_value",
    "value_label", "n_obs", "value_kind",
]


def build_workbook(path: Path) -> Path:
    book = openpyxl.Workbook()
    profile = book.active
    profile.title = workbook_labels.PROFILE_SHEET
    profile.append(PROFILE_COLUMNS)
    profile.append(["person.dta", "age", None, "byte", "continuous"])
    profile.append(["person.dta", "region", None, "byte", "categorical"])
    profile.append(["person.dta", "sex", None, "byte", "categorical"])
    profile.append(["work.dta", "job", None, "str20", "text"])
    values = book.create_sheet(workbook_labels.VALUES_SHEET)
    values.append(VALUE_COLUMNS)
    values.append(["person.dta", "sex", None, 1, None, 40, "numeric"])
    values.append(["person.dta", "sex", None, 2, None, 50, "numeric"])
    values.append(["person.dta", "sex", None, 9, None, 10, "numeric"])
    book.save(path)
    book.close()
    return path


def proposal(dataset: str, variable: str, label: str, *, exact=True,
             categories=()) -> dict:
    options = [
        {
            "option_id": f"option-{code}",
            "printed_code": str(code),
            "text_en": text,
            "text_original": None,
        }
        for code, text in categories
    ]
    return {
        "source_dataset": dataset,
        "source_variable": variable,
        "question": {
            "document_id": "household-questionnaire",
            "page": 8,
            "question_id": variable if exact else "Q99",
            "text_en": f"What is the respondent's {variable}?",
            "options": options,
        },
        "source_binding": {
            "basis": "exact_question_id" if exact else "semantic_match_for_review",
            "certainty": "high" if exact else "medium",
        },
        "proposed_variable_label": {
            "text": label,
            "certainty": "high" if exact else "medium",
            "limitations": [],
        },
        "category_mappings": [
            {
                "stored_code": {
                    "value_kind": "numeric",
                    "raw_value_text": str(code),
                    "code_identity": f"numeric:{code}e0",
                },
                "option_id": f"option-{code}",
                "proposed_label": text,
                "mapping_basis": "exact_code" if exact else "documented_crosswalk",
                "mapping_evidence": None,
                "certainty": "high" if exact else "medium",
                "limitations": [],
            }
            for code, text in categories
        ],
        "certainty": "high" if exact else "medium",
        "limitations": [],
    }


def artifact() -> dict:
    return {
        "schema_version": "1.0",
        "survey_id": "GEO_2024_LFS",
        "input_revision": {},
        "proposals": [
            proposal("person.dta", "age", "Age in completed years"),
            proposal("person.dta", "region", "Region of residence"),
            proposal("person.dta", "sex", "Sex of respondent",
                     categories=((1, "Male"), (2, "Female"), (9, "Unknown"))),
            proposal("work.dta", "job", "Description of main job", exact=False),
        ],
        "conflicts": [{"source_dataset": "work.dta",
                       "source_variable": "other",
                       "reason": "proposals_disagree", "candidates": []}],
    }


def read_workbook(path: Path) -> tuple[dict, dict]:
    book = openpyxl.load_workbook(path, read_only=True)
    try:
        variables = {}
        rows = book[workbook_labels.PROFILE_SHEET].iter_rows(values_only=True)
        headings = list(next(rows))
        for row in rows:
            values = dict(zip(headings, row))
            variables[(values["source_dataset"], values["variable"])] = values
        categories = {}
        rows = book[workbook_labels.VALUES_SHEET].iter_rows(values_only=True)
        headings = list(next(rows))
        for row in rows:
            values = dict(zip(headings, row))
            categories[(values["source_dataset"], values["variable"],
                        values["raw_value"])] = values
        return variables, categories
    finally:
        book.close()


class QuestionnaireLabelReviewTests(unittest.TestCase):

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.book = build_workbook(self.root / "survey_harmonizer_workbook.xlsx")
        self.document = artifact()
        self.proposals = review.proposals_from_artifact(self.document)

    def test_artifact_conversion_includes_categories_but_not_conflicts(self):
        self.assertEqual(
            ("Age in completed years", workbook_labels.REVIEWED),
            self.proposals["variables"][("person.dta", "age")],
        )
        self.assertEqual(
            ("Female", workbook_labels.REVIEWED),
            self.proposals["values"][("person.dta", "sex", "2")],
        )
        self.assertEqual(
            "numeric",
            self.proposals["value_kinds"][("person.dta", "sex", "2")],
        )
        self.assertNotIn(("work.dta", "other"), self.proposals["variables"])

    def test_review_items_are_stable_grouped_and_renderer_ready(self):
        first = review.build_review_items(self.book, self.proposals, self.document)
        second = review.build_review_items(self.book, self.proposals, self.document)
        self.assertEqual(first, second)
        self.assertEqual(7, len(first))
        self.assertEqual(
            ["person.dta", "work.dta"],
            [group["dataset"] for group in review.group_review_items(first)],
        )
        age = next(item for item in first if item["source_variable"] == "age")
        job = next(item for item in first if item["source_variable"] == "job")
        female = next(item for item in first
                      if item.get("raw_value") == 2)
        self.assertTrue(age["bulk_exact"])
        self.assertFalse(job["bulk_exact"])
        self.assertEqual("exact_code", female["mapping_basis"])
        row = review.review_table_rows(first)[0]
        self.assertEqual(5, len(row))
        evidence_row = review.review_evidence_rows(first)[0]
        self.assertEqual(5, len(evidence_row))
        self.assertIn("What is the respondent's", evidence_row[1])
        issue_rows = review.issue_table_rows(self.document)
        self.assertEqual("conflict", issue_rows[0][2])
        self.assertIn("different answers", issue_rows[0][4])

    def test_structured_crosswalk_evidence_is_readable_and_retained(self):
        document = artifact()
        mapping = document["proposals"][2]["category_mappings"][0]
        mapping["mapping_basis"] = "documented_crosswalk"
        mapping["mapping_evidence"] = {
            "document_id": "coding-manual",
            "page": 17,
            "quote": "Stored code 1 corresponds to Male.",
        }
        proposals = review.proposals_from_artifact(document)
        item = next(
            item for item in review.build_review_items(
                self.book, proposals, document
            )
            if item.get("raw_value") == 1
        )
        self.assertEqual(mapping["mapping_evidence"], item["mapping_evidence"])
        row = review.review_evidence_rows([item])[0]
        self.assertIn(
            "coding-manual p.17: Stored code 1 corresponds to Male.", row[4]
        )
        self.assertIn('option option-1; printed code 1; "Male"', row[4])

    def test_bulk_exact_requires_high_confidence_at_every_level(self):
        low_binding = artifact()
        low_binding["proposals"][0]["source_binding"]["certainty"] = "medium"
        low_proposal = artifact()
        low_proposal["proposals"][0]["certainty"] = "medium"
        for document in (low_binding, low_proposal):
            proposals = review.proposals_from_artifact(document)
            age = next(
                item for item in review.build_review_items(
                    self.book, proposals, document
                )
                if item["source_variable"] == "age"
            )
            self.assertFalse(age["bulk_exact"])

    def test_accept_edit_reject_and_defer_are_applied_after_final_yes(self):
        # Order: age, region, sex variable, sex=1, sex=2, sex=9, job.
        answers = iter([
            "a", "e", "Administrative region", "r", "", "a", "r", "", "yes",
        ])
        raw = self.root / "person.dta"
        raw.write_bytes(b"source data must never change")
        rendered = []
        result = review.review_and_apply(
            self.book,
            artifact=self.document,
            ask=lambda _prompt: next(answers),
            render_table=lambda title, columns, rows: rendered.append(
                (title, columns, rows)
            ),
            say=lambda _text: None,
            offer_bulk_exact=False,
        )
        self.assertEqual("applied", result["status"])
        self.assertEqual(
            {"accept": 2, "edit": 1, "reject": 2, "defer": 2},
            result["counts"],
        )
        variables, categories = read_workbook(self.book)
        self.assertEqual("Age in completed years",
                         variables[("person.dta", "age")]["variable_label"])
        self.assertEqual("reviewed",
                         variables[("person.dta", "age")]["label_source"])
        self.assertEqual("Administrative region",
                         variables[("person.dta", "region")]["variable_label"])
        self.assertEqual("approved",
                         variables[("person.dta", "region")]["label_review_status"])
        self.assertIsNone(variables[("person.dta", "sex")]["variable_label"])
        self.assertEqual("rejected",
                         variables[("person.dta", "sex")]["label_review_status"])
        self.assertIsNone(categories[("person.dta", "sex", 1)]["value_label"])
        self.assertEqual("Female",
                         categories[("person.dta", "sex", 2)]["value_label"])
        self.assertEqual("rejected",
                         categories[("person.dta", "sex", 9)]["label_review_status"])
        self.assertIsNone(variables[("work.dta", "job")]["variable_label"])
        self.assertEqual(b"source data must never change", raw.read_bytes())
        self.assertEqual(5, len(rendered))

    def test_invalid_edits_are_explained_and_reprompted(self):
        long_label = "x" * 81
        # age: name-only, overlong, then valid. sex=1: raw code, then valid.
        answers = iter([
            "e", "age", long_label, "Age reported in completed years",
            "", "", "e", "1", "X" * 40_000, "Man", "", "", "", "yes",
        ])
        messages = []
        result = review.review_and_apply(
            self.book,
            artifact=self.document,
            ask=lambda _prompt: next(answers),
            render_table=lambda *_args: None,
            say=messages.append,
            offer_bulk_exact=False,
        )
        self.assertEqual("applied", result["status"])
        self.assertEqual(
            {"accept": 0, "edit": 2, "reject": 0, "defer": 5},
            result["counts"],
        )
        variables, categories = read_workbook(self.book)
        self.assertEqual(
            "Age reported in completed years",
            variables[("person.dta", "age")]["variable_label"],
        )
        self.assertEqual("Man", categories[("person.dta", "sex", 1)]["value_label"])
        self.assertTrue(any("at most 80" in text for text in messages))
        self.assertTrue(any("repeat its name" in text for text in messages))
        self.assertTrue(any("raw code" in text for text in messages))
        self.assertTrue(any("at most 32000" in text for text in messages))

    def test_confirmed_review_writes_revision_bound_receipt_without_rejected_text(self):
        document = artifact()
        rejected_text = "DO NOT RETAIN THIS REJECTED PROPOSAL"
        document["proposals"][0]["proposed_variable_label"]["text"] = rejected_text
        crosswalk = {
            "document_id": "coding-manual",
            "page": 17,
            "quote": "Stored code 1 corresponds to Male.",
        }
        receipt_mapping = document["proposals"][2]["category_mappings"][0]
        receipt_mapping["mapping_basis"] = "documented_crosswalk"
        receipt_mapping["mapping_evidence"] = crosswalk
        answers = iter(["r", "", "", "", "", "", "", "yes"])
        receipt_dir = self.root / "labels"
        result = review.review_and_apply(
            self.book,
            artifact=document,
            ask=lambda _prompt: next(answers),
            render_table=lambda *_args: None,
            say=lambda _text: None,
            offer_bulk_exact=False,
            receipt_dir=receipt_dir,
        )
        self.assertEqual("applied", result["status"])
        receipt_path = result["review_receipt_path"]
        self.assertTrue(receipt_path.is_file())
        saved_text = receipt_path.read_text(encoding="utf-8")
        self.assertNotIn(rejected_text, saved_text)
        saved = json.loads(saved_text)
        rejected = next(
            item for item in saved["decisions"]
            if item["source_variable"] == "age"
        )
        self.assertEqual("reject", rejected["decision"])
        self.assertNotIn("final_label", rejected)
        self.assertEqual("age", rejected["evidence"]["question_id"])
        deferred = next(
            item for item in saved["decisions"]
            if item["source_variable"] == "job"
        )
        self.assertEqual(
            {"status": "unapproved_deferred",
             "text": "Description of main job"},
            deferred["pending_candidate"],
        )
        category = next(
            item for item in saved["decisions"]
            if item.get("raw_value_text") == "1"
        )
        self.assertEqual(crosswalk, category["evidence"]["mapping_evidence"])
        self.assertEqual(
            {"option_id": "option-1", "printed_code": "1", "text": "Male"},
            category["evidence"]["questionnaire_option"],
        )
        self.assertEqual(64, len(saved["proposal_revision"]["sha256"]))
        self.assertEqual(64, len(saved["workbook_revision"]["sha256"]))
        self.assertEqual(
            {"accept": 0, "edit": 0, "reject": 1, "defer": 6},
            saved["counts"],
        )
        self.assertTrue(receipt_path.name.startswith(review.REVIEW_RECEIPT_PREFIX))

    def test_receipt_failure_rolls_back_the_workbook(self):
        before = self.book.read_bytes()
        with mock.patch.object(
                review, "write_review_receipt",
                side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                review.review_and_apply(
                    self.book,
                    artifact=self.document,
                    render_table=lambda *_args: None,
                    say=lambda _text: None,
                    apply_all=True,
                    receipt_dir=self.root / "labels",
                )
        self.assertEqual(before, self.book.read_bytes())

    def test_receipt_preserves_unresolved_and_sanitized_conflict_evidence(self):
        document = artifact()
        document["unresolved"] = [{
            "source_dataset": "other.dta",
            "source_variable": "missing_code",
            "reason": "no_safe_code_mapping",
            "needed_evidence": "printed response codes",
        }]
        secret = "UNAPPROVED CONFLICT LABEL"
        conflict_candidate = proposal(
            "work.dta", "other", secret, exact=False
        )
        document["conflicts"][0]["candidates"] = [conflict_candidate]
        result = review.review_and_apply(
            self.book,
            artifact=document,
            render_table=lambda *_args: None,
            say=lambda _text: None,
            apply_all=True,
            receipt_dir=self.root / "labels",
        )
        saved_text = result["review_receipt_path"].read_text(encoding="utf-8")
        saved = json.loads(saved_text)
        self.assertEqual("printed response codes",
                         saved["unresolved"][0]["needed_evidence"])
        self.assertEqual(1, saved["conflicts"][0]["candidate_count"])
        self.assertEqual("Q99", saved["conflicts"][0]
                         ["candidate_evidence"][0]["question_id"])
        self.assertNotIn(secret, saved_text)

    def test_final_no_leaves_workbook_byte_for_byte_unchanged(self):
        before = self.book.read_bytes()
        items = review.build_review_items(self.book, self.proposals, self.document)
        answers = iter(["a"] * len(items) + ["no"])
        result = review.review_and_apply(
            self.book,
            artifact=self.document,
            ask=lambda _prompt: next(answers),
            render_table=lambda *_args: None,
            say=lambda _text: None,
            offer_bulk_exact=False,
        )
        self.assertEqual("not_confirmed", result["status"])
        self.assertFalse(result["confirmed"])
        self.assertEqual(before, self.book.read_bytes())

    def test_bulk_exact_accepts_exact_items_and_still_reviews_other_items(self):
        answers = iter(["exact", "", "yes"])
        result = review.review_and_apply(
            self.book,
            artifact=self.document,
            ask=lambda _prompt: next(answers),
            render_table=lambda *_args: None,
            say=lambda _text: None,
        )
        self.assertEqual(
            {"accept": 6, "edit": 0, "reject": 0, "defer": 1},
            result["counts"],
        )
        variables, _ = read_workbook(self.book)
        self.assertEqual("Sex of respondent",
                         variables[("person.dta", "sex")]["variable_label"])
        self.assertIsNone(variables[("work.dta", "job")]["variable_label"])

    def test_apply_all_is_the_authorization_and_asks_no_questions(self):
        checks = []
        result = review.review_and_apply(
            self.book,
            artifact=self.document,
            ask=lambda _prompt: self.fail("apply_all asked for confirmation"),
            render_table=lambda *_args: None,
            say=lambda _text: None,
            apply_all=True,
            validate_current=lambda: checks.append("checked"),
        )
        self.assertEqual("apply_all", result["confirmation_source"])
        self.assertEqual(6, result["counts"]["accept"])
        self.assertEqual(1, result["counts"]["defer"])
        self.assertEqual(["checked", "checked"], checks)
        variables, categories = read_workbook(self.book)
        self.assertEqual("Unknown",
                         categories[("person.dta", "sex", 9)]["value_label"])
        self.assertIsNone(variables[("work.dta", "job")]["variable_label"])
        accepted = workbook_labels.accepted_labels(self.book)
        self.assertIn(
            ("person.dta", "age", "Age in completed years", "reviewed"),
            accepted,
        )

    def test_evidence_is_revalidated_immediately_before_write(self):
        before = self.book.read_bytes()
        checks = 0

        def validate_current():
            nonlocal checks
            checks += 1
            if checks == 2:
                raise review.QuestionnaireLabelReviewError("evidence changed")

        with self.assertRaisesRegex(
                review.QuestionnaireLabelReviewError, "evidence changed"):
            review.review_and_apply(
                self.book,
                artifact=self.document,
                ask=lambda _prompt: self.fail("apply_all asked for confirmation"),
                render_table=lambda *_args: None,
                say=lambda _text: None,
                apply_all=True,
                validate_current=validate_current,
            )
        self.assertEqual(2, checks)
        self.assertEqual(before, self.book.read_bytes())

    def test_no_keyboard_and_all_deferred_never_write(self):
        before = self.book.read_bytes()
        no_keyboard = review.review_and_apply(
            self.book,
            artifact=self.document,
            ask=lambda _prompt: (_ for _ in ()).throw(EOFError()),
            render_table=lambda *_args: None,
            say=lambda _text: None,
        )
        self.assertEqual("no_keyboard", no_keyboard["status"])
        self.assertEqual(before, self.book.read_bytes())

        answers = iter([""] * 7)
        deferred = review.review_and_apply(
            self.book,
            artifact=self.document,
            ask=lambda _prompt: next(answers),
            render_table=lambda *_args: None,
            say=lambda _text: None,
            offer_bulk_exact=False,
        )
        self.assertEqual("deferred", deferred["status"])
        self.assertEqual(before, self.book.read_bytes())


if __name__ == "__main__":
    unittest.main()
