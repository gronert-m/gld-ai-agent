"""The review of questionnaire label proposals.

CHANGED (2026-10-02, label fill build): the fill proposes variable labels
only. The fixture loses the category mappings of sex, and the counts are
variable counts. The reason, owner 2026-10-01: "make sure it only does the
label for the variable not the categories". New tests 34 and 35 prove that
no category cell changes and that apply_all cannot write the r1 pairs.
"""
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


def proposal(dataset: str, variable: str, label: str, *, exact=True) -> dict:
    # CHANGED (2026-10-02, label fill build): no options and no category
    # mappings (reason R1).
    return {
        "source_dataset": dataset,
        "source_variable": variable,
        "question": {
            "document_id": "household-questionnaire",
            "page": 8,
            "question_id": variable if exact else "Q99",
            "text_en": f"What is the respondent's {variable}?",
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
        "certainty": "high" if exact else "medium",
        "limitations": [],
    }


def artifact() -> dict:
    # CHANGED (2026-10-02, label fill build): sex has no category mappings
    # (reason R1).
    return {
        "schema_version": "2.0",
        "survey_id": "GEO_2024_LFS",
        "input_revision": {},
        "proposals": [
            proposal("person.dta", "age", "Age in completed years"),
            proposal("person.dta", "region", "Region of residence"),
            proposal("person.dta", "sex", "Sex of respondent"),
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


def category_cells(categories: dict) -> dict:
    """The cells of categorical_values in its original columns. A write may
    add provenance columns; a cell in an added column must stay blank."""
    for row in categories.values():
        for column, value in row.items():
            if column not in VALUE_COLUMNS:
                assert value is None, (column, value)
    return {key: {column: row.get(column) for column in VALUE_COLUMNS}
            for key, row in categories.items()}


class QuestionnaireLabelReviewTests(unittest.TestCase):

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.book = build_workbook(self.root / "survey_harmonizer_workbook.xlsx")
        self.document = artifact()
        self.proposals = review.proposals_from_artifact(self.document)

    def test_artifact_conversion_includes_categories_but_not_conflicts(self):
        # CHANGED (2026-10-02, label fill build): inverted. ``values`` is
        # empty, also for an old artifact that still holds a category
        # mapping (reason R1).
        self.assertEqual(
            ("Age in completed years", workbook_labels.REVIEWED),
            self.proposals["variables"][("person.dta", "age")],
        )
        self.assertEqual({}, self.proposals["values"])
        self.assertEqual({}, self.proposals["value_kinds"])
        self.assertNotIn(("work.dta", "other"), self.proposals["variables"])
        old = artifact()
        old["proposals"][2]["category_mappings"] = [{
            "stored_code": {"value_kind": "numeric", "raw_value_text": "2",
                            "code_identity": "numeric:2e0"},
            "proposed_label": "Female", "certainty": "high",
        }]
        self.assertEqual({}, review.proposals_from_artifact(old)["values"])

    def test_review_items_are_stable_grouped_and_renderer_ready(self):
        # CHANGED (2026-10-02, label fill build): 4 variable items replace
        # the 7 items with categories, and the category lookup goes (reason
        # R1).
        first = review.build_review_items(self.book, self.proposals, self.document)
        second = review.build_review_items(self.book, self.proposals, self.document)
        self.assertEqual(first, second)
        self.assertEqual(4, len(first))
        self.assertEqual({"variable"}, {item["kind"] for item in first})
        self.assertEqual(
            ["person.dta", "work.dta"],
            [group["dataset"] for group in review.group_review_items(first)],
        )
        age = next(item for item in first if item["source_variable"] == "age")
        job = next(item for item in first if item["source_variable"] == "job")
        self.assertTrue(age["bulk_exact"])
        self.assertFalse(job["bulk_exact"])
        row = review.review_table_rows(first)[0]
        self.assertEqual(5, len(row))
        evidence_row = review.review_evidence_rows(first)[0]
        self.assertEqual(5, len(evidence_row))
        self.assertIn("What is the respondent's", evidence_row[1])
        issue_rows = review.issue_table_rows(self.document)
        self.assertEqual("conflict", issue_rows[0][2])
        self.assertIn("different answers", issue_rows[0][4])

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
        # CHANGED (2026-10-02, label fill build): the counts {2,1,2,2}
        # become variable counts, and the category answers go (reason R1).
        # New assertion: no category cell changes.
        # Order: age, region, sex, job.
        answers = iter([
            "a", "e", "Administrative region", "r", "", "yes",
        ])
        raw = self.root / "person.dta"
        raw.write_bytes(b"source data must never change")
        _, categories_before = read_workbook(self.book)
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
            {"accept": 1, "edit": 1, "reject": 1, "defer": 1},
            result["counts"],
        )
        variables, categories = read_workbook(self.book)
        self.assertEqual(category_cells(categories_before), category_cells(categories))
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
        self.assertIsNone(categories[("person.dta", "sex", 2)]["value_label"])
        self.assertIsNone(variables[("work.dta", "job")]["variable_label"])
        self.assertEqual(b"source data must never change", raw.read_bytes())
        self.assertEqual(5, len(rendered))

    def test_invalid_edits_are_explained_and_reprompted(self):
        # CHANGED (2026-10-02, label fill build): the category cases go
        # (reason R1). The variable cases stay.
        long_label = "x" * 81
        # age: name-only, overlong, then valid. region, sex, job: defer.
        answers = iter([
            "e", "age", long_label, "Age reported in completed years",
            "", "", "", "yes",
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
            {"accept": 0, "edit": 1, "reject": 0, "defer": 3},
            result["counts"],
        )
        variables, categories = read_workbook(self.book)
        self.assertEqual(
            "Age reported in completed years",
            variables[("person.dta", "age")]["variable_label"],
        )
        self.assertIsNone(categories[("person.dta", "sex", 1)]["value_label"])
        self.assertTrue(any("at most 80" in text for text in messages))
        self.assertTrue(any("repeat its name" in text for text in messages))

    def test_confirmed_review_writes_revision_bound_receipt_without_rejected_text(self):
        # CHANGED (2026-10-02, label fill build): the crosswalk part goes
        # (reason R1), and the counts are variable counts.
        document = artifact()
        rejected_text = "DO NOT RETAIN THIS REJECTED PROPOSAL"
        document["proposals"][0]["proposed_variable_label"]["text"] = rejected_text
        answers = iter(["r", "", "", "", "yes"])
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
        self.assertEqual({"variable"},
                         {item["kind"] for item in saved["decisions"]})
        self.assertEqual(64, len(saved["proposal_revision"]["sha256"]))
        self.assertEqual(64, len(saved["workbook_revision"]["sha256"]))
        self.assertEqual(
            {"accept": 0, "edit": 0, "reject": 1, "defer": 3},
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
        # CHANGED (2026-10-02, label fill build): "accept 6, defer 1"
        # becomes the variable counts (reason R1). New assertion: no
        # category cell changes.
        _, categories_before = read_workbook(self.book)
        answers = iter(["exact", "", "yes"])
        result = review.review_and_apply(
            self.book,
            artifact=self.document,
            ask=lambda _prompt: next(answers),
            render_table=lambda *_args: None,
            say=lambda _text: None,
        )
        self.assertEqual(
            {"accept": 3, "edit": 0, "reject": 0, "defer": 1},
            result["counts"],
        )
        variables, categories = read_workbook(self.book)
        self.assertEqual(category_cells(categories_before), category_cells(categories))
        self.assertEqual("Sex of respondent",
                         variables[("person.dta", "sex")]["variable_label"])
        self.assertIsNone(variables[("work.dta", "job")]["variable_label"])

    def test_apply_all_is_the_authorization_and_asks_no_questions(self):
        # CHANGED (2026-10-02, label fill build): 3 accepted variable labels
        # replace the 6 items, and the category cell sex = 9 stays blank
        # (reason R1). Before, the assertion said that it became "Unknown".
        _, categories_before = read_workbook(self.book)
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
        self.assertEqual(3, result["counts"]["accept"])
        self.assertEqual(1, result["counts"]["defer"])
        self.assertEqual(["checked", "checked"], checks)
        variables, categories = read_workbook(self.book)
        self.assertIsNone(categories[("person.dta", "sex", 9)]["value_label"])
        self.assertEqual(category_cells(categories_before), category_cells(categories))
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


class EarlierReviewsAndTheBulkRule(unittest.TestCase):
    """Spec tests 34 and 35. All files and labels are invented."""

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)
        codes = Path(__file__).resolve().parents[2]
        for folder in (Path(__file__).resolve().parent,
                       codes / "harmonization", codes / "readiness"):
            if str(folder) not in sys.path:
                sys.path.insert(0, str(folder))

    @staticmethod
    def sheet_cells(book: Path, sheet: str) -> list[tuple]:
        """The rows of one sheet in its original columns."""
        workbook = openpyxl.load_workbook(book, read_only=True)
        try:
            return [tuple(row) for row in workbook[sheet].iter_rows(values_only=True)]
        finally:
            workbook.close()

    def test_34_a_full_accept_keeps_every_category_cell(self) -> None:
        import label_overlay
        import reviewed_labels
        from test_reviewed_labels import write_book

        survey = self.root / "GEO_2024_LFS"
        book = (survey / "Work" / "harmonization-prep" / "varprofile"
                / "output" / "geo_2024_lfs_raw_harmonizer_workbook.xlsx")
        write_book(book, [
            ["person.dta", "sex", None, "byte", "missing", "", ""],
        ], [
            ["person.dta", "sex", 1, "Male", "numeric", "reviewed", "", 5, ""],
            ["person.dta", "sex", 2, None, "numeric", "missing", "", 4, ""],
        ])
        width = len(self.sheet_cells(book, workbook_labels.VALUES_SHEET)[0])
        before = self.sheet_cells(book, workbook_labels.VALUES_SHEET)
        document = artifact()
        document["proposals"] = [
            proposal("person.dta", "sex", "Sex of respondent")]
        document["conflicts"] = []
        result = review.review_and_apply(
            book, artifact=document,
            ask=lambda _prompt: self.fail("apply_all asked a question"),
            render_table=lambda *_args: None, say=lambda _text: None,
            apply_all=True)
        self.assertEqual(1, result["counts"]["accept"])
        # (C) every categorical_values cell stays as it was. A write may add
        # provenance columns; their cells stay blank.
        after = self.sheet_cells(book, workbook_labels.VALUES_SHEET)
        self.assertEqual(before, [row[:width] for row in after])
        self.assertTrue(all(cell is None for row in after[1:]
                            for cell in row[width:]))
        # (W) the category label of the earlier review stays in
        # reviewed-labels.json, and the overlay uses it.
        published = reviewed_labels.build_artifact(survey)
        entry = next(item for item in published["variables"]
                     if item["source_variable"] == "sex")
        self.assertEqual("Sex of respondent", entry["variable_label"]["text"])
        self.assertEqual(
            [("1", "Male", "human_reviewed")],
            [(item["raw_value_text"], item["text"], item["provenance"])
             for item in entry["value_labels"]])
        columns = [{"variable": "sex", "variable_label": "",
                    "storage_type": "byte"}]
        categories = [{
            "variable": "sex", "kind": "numeric", "distinct_nonmissing": 2,
            "status": "enumerated", "withheld_reason": None,
            "values": [{"raw_value": "1", "value_label": "", "n_obs": 5},
                       {"raw_value": "2", "value_label": "", "n_obs": 4}],
        }]
        _, coded = label_overlay.apply_reviewed_labels(
            columns, categories, published,
            {"sex": [{"dataset": "person.dta", "variable": "sex"}]})
        self.assertEqual("Male", coded[0]["values"][0]["value_label"])

    def test_35_apply_all_cannot_write_the_r1_pairs(self) -> None:
        import hashlib
        import questionnaire_labels as ql
        import section_session

        survey = self.root / "ZZZ_2025_LFS"
        technical = survey / "Doc" / "Technical"
        technical.mkdir(parents=True)
        dictionary = openpyxl.Workbook()
        sheet = dictionary.active
        sheet.title = "Dict"
        sheet.append(["Variable", "Label"])
        sheet.append(["age", "Age in completed years"])
        sheet.append(["sex", "Sex of household member"])
        sheet.append(["inc", "Monthly income from main job"])
        path = technical / "dict.xlsx"
        dictionary.save(path)
        data = path.read_bytes()
        manifest = {"source": "questionnaire_folder", "documents": [],
                    "files": [{"id": "technical-dict-xlsx",
                               "ref": "Doc/Technical/dict.xlsx",
                               "sha256": hashlib.sha256(data).hexdigest(),
                               "size": len(data)}]}
        provider = section_session.QuestionnaireToolProvider(
            {"questionnaires": manifest},
            section_session.resolve_questionnaire_paths(
                survey, {"questionnaires": manifest}))
        texts = {"technical-dict-xlsx": {1: provider.page_text(
            "technical-dict-xlsx", 1)}}

        def exact(variable, quote, label):
            return {
                "source_dataset": "person.dta", "source_variable": variable,
                "question": {"document_id": "technical-dict-xlsx", "page": 1,
                             "question_id": variable, "text_en": quote,
                             "text_original": None,
                             "translation_status": "source_english"},
                "source_binding": {"basis": "exact_question_id",
                                   "evidence": "dictionary row",
                                   "certainty": "high"},
                "proposed_variable_label": {"text": label, "certainty": "high",
                                            "limitations": []},
                "certainty": "high", "limitations": [],
            }

        profiles = [{"source_dataset": "person.dta", "variable": name,
                     "variable_label": "", "storage_type": "byte",
                     "rule_based_type": "continuous"}
                    for name in ("age", "sex", "inc")]
        document = ql.build_artifact(
            "ZZZ_2025_LFS", [
                exact("sex", "Sex of household member", "Age in completed years"),
                exact("inc", "Sex of household member", "Sex of household member"),
                exact("age", "Age in completed years", "Age in completed years"),
            ], profile_rows=profiles, category_rows=[],
            questionnaire_manifest=manifest, questionnaire_page_texts=texts)
        book = openpyxl.Workbook()
        profile = book.active
        profile.title = workbook_labels.PROFILE_SHEET
        profile.append(PROFILE_COLUMNS)
        for name in ("age", "sex", "inc"):
            profile.append(["person.dta", name, None, "byte", "continuous"])
        values = book.create_sheet(workbook_labels.VALUES_SHEET)
        values.append(VALUE_COLUMNS)
        target = self.root / "zzz_harmonizer_workbook.xlsx"
        book.save(target)
        book.close()
        asked = []
        result = review.review_and_apply(
            target, artifact=document, ask=lambda prompt: asked.append(prompt) or "",
            render_table=lambda *_args: None, say=lambda _text: None,
            apply_all=True)
        # (C) no question, and neither wrong pair reaches the workbook.
        self.assertEqual([], asked)
        self.assertEqual({"accept": 1, "edit": 0, "reject": 0, "defer": 2},
                         result["counts"])
        variables, _ = read_workbook(target)
        self.assertIsNone(variables[("person.dta", "sex")]["variable_label"])
        self.assertIsNone(variables[("person.dta", "inc")]["variable_label"])
        # (W) the correct dictionary row is written.
        self.assertEqual("Age in completed years",
                         variables[("person.dta", "age")]["variable_label"])


# Added (2026-10-09, approve all). Six invented variables v1 to v6 of
# person.dta: v1 and v2 exact, v3 and v4 from the documents with the
# certainty high, and v5 and v6 from the documents with the certainty
# medium (marked unsure). Owner, 2026-10-09: "it asked me to approve each
# one by one... there should be an option to approve all."
WIDE = ("v1", "v2", "v3", "v4", "v5", "v6")


def wide_proposal(variable: str, kind: str) -> dict:
    """A proposal of ``kind`` exact, sure (high, not exact) or unsure."""
    exact = kind == "exact"
    certainty = "medium" if kind == "unsure" else "high"
    return {
        "source_dataset": "person.dta",
        "source_variable": variable,
        "question": {"document_id": "household-questionnaire", "page": 3,
                     "question_id": variable if exact else "Q99",
                     "text_en": f"Question about {variable}?"},
        "source_binding": {
            "basis": "exact_question_id" if exact else "semantic_match_for_review",
            "certainty": certainty},
        "proposed_variable_label": {"text": f"Invented label of {variable}",
                                    "certainty": certainty, "limitations": []},
        "certainty": certainty,
        "limitations": [],
    }


def wide_artifact(kinds: dict | None = None) -> dict:
    kinds = kinds or {"v1": "exact", "v2": "exact", "v3": "sure",
                      "v4": "sure", "v5": "unsure", "v6": "unsure"}
    return {"schema_version": "2.0", "survey_id": "ZZZ_2025_LFS",
            "input_revision": {},
            "proposals": [wide_proposal(name, kinds[name]) for name in WIDE],
            "conflicts": []}


def build_wide_workbook(path: Path) -> Path:
    book = openpyxl.Workbook()
    profile = book.active
    profile.title = workbook_labels.PROFILE_SHEET
    profile.append(PROFILE_COLUMNS)
    for name in WIDE:
        profile.append(["person.dta", name, None, "byte", "continuous"])
    values = book.create_sheet(workbook_labels.VALUES_SHEET)
    values.append(VALUE_COLUMNS)
    book.save(path)
    book.close()
    return path


class ApproveAllTests(unittest.TestCase):
    """The answer all at the first question and at one label."""

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.book = build_wide_workbook(Path(holder.name) / "w_harmonizer_workbook.xlsx")

    def run_review(self, answers, document=None, **options):
        """(result, prompts, said lines). The answers end with EOFError."""
        pending = list(answers)
        prompts, said = [], []

        def ask(prompt):
            prompts.append(prompt)
            if not pending:
                raise EOFError
            return pending.pop(0)

        result = review.review_and_apply(
            self.book, artifact=document or wide_artifact(), ask=ask,
            render_table=lambda *_args: None,
            say=lambda line: said.append(" ".join(str(line).split())),
            **options)
        self.assertEqual([], pending, "every scripted answer is used")
        return result, prompts, said

    def actions(self, result) -> dict:
        return {tuple(item["key"])[1]: item["action"]
                for item in result["decisions"]}

    def test_all_at_the_start_accepts_every_label_after_the_typed_yes(self):
        done = []
        result, prompts, said = self.run_review(["all", "yes"],
                                                done=done.append)
        # (W) the counts, the first question and the typed yes.
        self.assertEqual("6 labels are proposed: 2 exact, 4 from the "
                         "documents (2 marked unsure).", said[0])
        self.assertEqual("  Type all to accept all 6, exact to accept the 2 "
                         "exact ones, or Enter to review each label: ",
                         prompts[0])
        self.assertIn("Ready to record 6 accepted (2 of them marked unsure), "
                      "0 edited, 0 rejected, and 0 deferred label(s).", said)
        self.assertEqual("  Type yes to write these label decisions: ",
                         prompts[1])
        self.assertEqual(2, len(prompts))
        self.assertEqual("applied", result["status"])
        self.assertEqual({"accept": 6, "edit": 0, "reject": 0, "defer": 0},
                         result["counts"])
        self.assertEqual(["Wrote 6 label decisions."], done)
        variables, _ = read_workbook(self.book)
        self.assertEqual(["Invented label of " + name for name in WIDE],
                         [variables[("person.dta", name)]["variable_label"]
                          for name in WIDE])

    def test_nothing_is_written_without_the_typed_yes(self):
        before = self.book.read_bytes()
        for answers, status in ((["all", "no"], "not_confirmed"),
                                (["all", ""], "not_confirmed"),
                                (["all"], "no_keyboard")):
            result, _, said = self.run_review(answers)
            # (C) an all is no write: only the typed yes writes.
            self.assertEqual(status, result["status"])
            self.assertFalse(result["confirmed"])
            self.assertNotIn("Wrote 6 label decisions.", " ".join(said))
            self.assertEqual(before, self.book.read_bytes())

    def test_all_at_item_5_keeps_the_answers_of_items_1_to_4(self):
        result, prompts, said = self.run_review(
            ["", "a", "r", "e", "Edited invented label", "", "all", "yes"])
        # (W) items 1 to 4 keep their answers, and all accepts 5 and 6.
        self.assertEqual({"v1": "accept", "v2": "reject", "v3": "edit",
                          "v4": "defer", "v5": "accept", "v6": "accept"},
                         self.actions(result))
        self.assertEqual("  person.dta / v1: [a]ccept, [e]dit, [r]eject, all "
                         "for the 6 left, or Enter to defer: ", prompts[1])
        self.assertIn("all for the 2 left", prompts[6])
        self.assertIn("Ready to record 3 accepted (2 of them marked unsure), "
                      "1 edited, 1 rejected, and 1 deferred label(s).", said)
        self.assertIn("Wrote 5 label decisions.", said)
        variables, _ = read_workbook(self.book)
        self.assertEqual("Edited invented label",
                         variables[("person.dta", "v3")]["variable_label"])
        self.assertIsNone(variables[("person.dta", "v4")]["variable_label"])
        self.assertEqual("Invented label of v6",
                         variables[("person.dta", "v6")]["variable_label"])

    def test_the_last_label_offers_no_all(self):
        _, prompts, _ = self.run_review(["", "a", "a", "a", "a", "a", "a",
                                         "no"])
        # (C) one label left: the prompt is the earlier prompt.
        self.assertEqual("  person.dta / v6: [a]ccept, [e]dit, [r]eject, or "
                         "Enter to defer: ", prompts[6])

    def test_back_after_all_removes_it_as_one_answer(self):
        class Back(BaseException):
            pass

        answers = ["all", "back", "", "a", "a", "all", "back", "r", "all",
                   "yes"]
        prompts = []

        def ask(prompt):
            prompts.append(prompt)
            answer = answers.pop(0)
            if answer == "back":
                raise Back()
            return answer

        result = review.review_and_apply(
            self.book, artifact=wide_artifact(), ask=ask,
            render_table=lambda *_args: None, say=lambda _line: None,
            back_errors=(Back,))
        # (W) back at the write question after the first all asks the first
        # question again; back after the all at v3 asks v3 again, and the
        # answers of v1 and v2 stay.
        self.assertEqual({"v1": "accept", "v2": "accept", "v3": "reject",
                          "v4": "accept", "v5": "accept", "v6": "accept"},
                         self.actions(result))
        self.assertEqual(10, len(prompts))
        self.assertTrue(prompts[2].startswith("  Type all to accept all 6"))
        self.assertTrue(prompts[7].startswith("  person.dta / v3:"))
        self.assertEqual("applied", result["status"])

    def test_enter_still_reviews_each_label(self):
        result, prompts, _ = self.run_review(["", "a", "", "a", "", "a", "",
                                              "yes"])
        # (C) Enter at the first question asks every label.
        self.assertEqual(8, len(prompts))
        self.assertEqual({"v1": "accept", "v2": "defer", "v3": "accept",
                          "v4": "defer", "v5": "accept", "v6": "defer"},
                         self.actions(result))

    def test_the_exact_path_is_unchanged(self):
        result, prompts, said = self.run_review(["exact", "", "", "", "",
                                                 "yes"])
        # (C) exact accepts the 2 exact labels and asks the 4 others.
        self.assertEqual({"v1": "accept", "v2": "accept", "v3": "defer",
                          "v4": "defer", "v5": "defer", "v6": "defer"},
                         self.actions(result))
        self.assertTrue(prompts[1].startswith("  person.dta / v3:"))
        self.assertIn("Ready to record 2 accepted, 0 edited, 0 rejected, and "
                      "4 deferred label(s).", said)

    def test_with_no_exact_label_the_first_question_offers_all_and_enter(self):
        document = wide_artifact({name: "sure" for name in WIDE})
        _, prompts, said = self.run_review(["exact", "all", "no"], document)
        # (W) all and Enter only. (C) exact is not an answer, and no
        # "marked unsure" part shows with no unsure label.
        self.assertEqual("6 labels are proposed: 6 from the documents.",
                         said[0])
        self.assertEqual("  Type all to accept all 6, or Enter to review each "
                         "label: ", prompts[0])
        self.assertIn("Type all or press Enter.", said)
        self.assertIn("Ready to record 6 accepted, 0 edited, 0 rejected, and "
                      "0 deferred label(s).", said)

    def test_the_unsure_mark(self):
        for certainty, mark, unsure in (
                ("medium", workbook_labels.REVIEWED, True),
                ("low", workbook_labels.REVIEWED, True),
                ("high", workbook_labels.REVIEWED, False),
                ("exact", workbook_labels.RECOVERED, False),
                ("", workbook_labels.UNSURE, True),
                ("", workbook_labels.SURE, False)):
            self.assertEqual(unsure, review.is_unsure(
                {"certainty": certainty, "proposal_mark": mark}),
                (certainty, mark))

    def test_apply_all_asks_nothing_and_writes_the_exact_labels_only(self):
        said = []
        result = review.review_and_apply(
            self.book, artifact=wide_artifact(),
            ask=lambda _prompt: self.fail("apply_all asked a question"),
            render_table=lambda *_args: None, say=said.append, apply_all=True)
        # (C) the unattended path does not change.
        self.assertEqual({"accept": 2, "edit": 0, "reject": 0, "defer": 4},
                         result["counts"])
        self.assertEqual([], said)


if __name__ == "__main__":
    unittest.main()
