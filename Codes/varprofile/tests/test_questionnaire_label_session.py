"""Offline tests for survey-level questionnaire label model sessions."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import questionnaire_label_session as qls  # noqa: E402
import questionnaire_labels as ql  # noqa: E402


def text_pdf(path: Path, text: str) -> Path:
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, StreamObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    font_ref = writer._add_object(font)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})
    })
    stream = StreamObject()
    safe = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    stream.set_data(f"BT /F1 11 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


class FakeRunner:
    def __init__(self, dispatch, observer, action):
        self.dispatch = dispatch
        self.observer = observer
        self.action = action
        self.documents = []
        self.turns = []

    def queue_documents(self, documents):
        self.documents.append([dict(item) for item in documents])
        return len(documents)

    def run_turn(self, text, *, retry_text=None):
        self.turns.append((text, retry_text))
        if self.observer:
            self.observer({
                "request_no": 1,
                "status": "completed",
                "input_tokens": 100,
                "output_tokens": 20,
                "tool_calls": [qls.TOOL_NAME],
                "outcomes": ["dispatched"],
                "empty_reply": False,
                "elapsed_seconds": 0.2,
            })
        self.action(self.dispatch)
        return "proposal submitted"

    def usage(self):
        return {"requests": 1, "input_tokens": 100, "output_tokens": 20}


class QuestionnaireLabelSessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.survey = Path(self.temporary.name) / "TST_2024_LFS"
        self.pdf = text_pdf(
            self.survey / "Doc" / "questionnaire.pdf",
            "x. What is your answer? 1 Yes 2 No",
        )
        self.manifest = {
            "source": "questionnaire_folder",
            "documents": [{
                "id": "questionnaire-main",
                "ref": "Doc/questionnaire.pdf",
                "sha256": hashlib.sha256(self.pdf.read_bytes()).hexdigest(),
                "size": self.pdf.stat().st_size,
                "pages": 1,
            }],
        }
        self.page_texts = {
            "questionnaire-main": {1: "x. What is your answer? 1 Yes 2 No"}
        }
        self.profiles = [
            {"source_dataset": "raw.dta", "variable": "x",
             "variable_label": "", "storage_type": "byte",
             "rule_based_type": "categorical"},
            {"source_dataset": "raw.dta", "variable": "y",
             "variable_label": "", "storage_type": "byte",
             "rule_based_type": "continuous"},
        ]
        self.categories = [
            {"source_dataset": "raw.dta", "variable": "x",
             "raw_value": raw, "value_kind": "numeric", "value_label": ""}
            for raw in ("1", "2")
        ]
        self.batch = ql.candidate_records(self.profiles, self.categories)

    @staticmethod
    def proposal() -> dict:
        def stored(raw):
            return {
                "value_kind": "numeric",
                "raw_value_text": raw,
                "code_identity": ql.reviewed_label_module.code_identity(
                    raw, "numeric"
                ),
            }

        return {
            "source_dataset": "raw.dta",
            "source_variable": "x",
            "question": {
                "document_id": "questionnaire-main",
                "page": 1,
                "question_id": "x",
                "text_en": "What is your answer?",
                "text_original": None,
                "translation_status": "source_english",
                "options": [
                    {"option_id": "yes", "printed_code": "1",
                     "text_en": "Yes", "text_original": None},
                    {"option_id": "no", "printed_code": "2",
                     "text_en": "No", "text_original": None},
                ],
            },
            "source_binding": {
                "basis": "exact_question_id",
                "evidence": "The printed question id equals the source variable.",
                "certainty": "high",
            },
            "proposed_variable_label": {
                "text": "Survey answer", "certainty": "high", "limitations": [],
            },
            "category_mappings": [
                {"stored_code": stored("1"), "option_id": "yes",
                 "proposed_label": "Yes", "mapping_basis": "exact_code",
                 "mapping_evidence": None, "certainty": "high",
                 "limitations": []},
                {"stored_code": stored("2"), "option_id": "no",
                 "proposed_label": "No", "mapping_basis": "exact_code",
                 "mapping_evidence": None, "certainty": "high",
                 "limitations": []},
            ],
            "unmatched_stored_codes": [],
            "unmatched_questionnaire_options": [],
            "certainty": "high",
            "limitations": [],
        }

    @staticmethod
    def unresolved() -> dict:
        return {
            "source_dataset": "raw.dta",
            "source_variable": "y",
            "reason": "no_question_found",
            "needed_evidence": "A questionnaire question linked to y.",
        }

    def make_session(self, action):
        holder = {}

        def factory(_provider, _prompt, tools, dispatch, *, observer=None):
            holder["tools"] = tools
            holder["runner"] = FakeRunner(dispatch, observer, action)
            return holder["runner"]

        session = qls.QuestionnaireLabelBatchSession(
            survey_id=self.survey.name,
            manifest=self.manifest,
            questionnaire_paths={"questionnaire-main": self.pdf},
            batch=self.batch,
            profile_rows=self.profiles,
            category_rows=self.categories,
            reviewed_document=None,
            request_log_path=self.survey / "Work" / "labels" / "request.jsonl",
            output_root=self.survey / "Work" / "labels",
            attempt_id="batch-001",
            runner_factory=factory,
        )
        return session, holder

    def test_every_pdf_and_questionnaire_tool_is_available(self):
        def action(dispatch):
            result = json.loads(dispatch(qls.TOOL_NAME, {
                "proposals": [self.proposal()],
                "unresolved": [self.unresolved()],
            }))
            self.assertEqual("accepted", result["status"])

        session, holder = self.make_session(action)
        self.assertEqual(1, len(holder["runner"].documents[0]))
        self.assertEqual(
            {"search_questionnaire", "read_questionnaire_pages", qls.TOOL_NAME},
            {tool["name"] for tool in holder["tools"]},
        )
        document, usage = session.run()
        self.assertEqual(2, len(qls._answered_keys(document)))
        self.assertEqual(1, usage["requests"])
        opening = json.loads(holder["runner"].turns[0][0])
        self.assertEqual(self.batch, opening["assigned_sources"])
        self.assertNotIn("input_revision", opening)

    def test_one_incomplete_answer_can_be_corrected(self):
        replies = []

        def action(dispatch):
            replies.append(json.loads(dispatch(qls.TOOL_NAME, {
                "proposals": [self.proposal()], "unresolved": [],
            })))
            replies.append(json.loads(dispatch(qls.TOOL_NAME, {
                "proposals": [self.proposal()],
                "unresolved": [self.unresolved()],
            })))

        session, _holder = self.make_session(action)
        document, _usage = session.run()
        self.assertEqual("repair_required", replies[0]["status"])
        self.assertEqual("accepted", replies[1]["status"])
        self.assertEqual(1, len(document["unresolved"]))

    def test_ending_without_complete_coverage_saves_nothing(self):
        def action(dispatch):
            dispatch(qls.TOOL_NAME, {
                "proposals": [self.proposal()], "unresolved": [],
            })

        session, _holder = self.make_session(action)
        with self.assertRaisesRegex(
                qls.QuestionnaireLabelSessionError, "without a valid complete batch"):
            session.run()

    def test_review_validation_rechecks_live_inputs(self):
        artifact = ql.build_artifact(
            self.survey.name,
            [self.proposal()],
            unresolved=[self.unresolved()],
            profile_rows=self.profiles,
            category_rows=self.categories,
            questionnaire_manifest=self.manifest,
            questionnaire_page_texts=self.page_texts,
        )
        with mock.patch.object(
                qls.questionnaire_labels, "read_workbook_context",
                return_value=(self.profiles, self.categories)), \
                mock.patch.object(
                    qls.payload_builder, "questionnaire_manifest",
                    return_value=self.manifest), \
                mock.patch.object(
                    qls, "_current_reviewed_document", return_value=None):
            qls.validate_current_questionnaire_label_artifact(
                self.survey, self.survey / "profile.xlsx",
                self.survey / "Work" / "labels", artifact,
            )

        changed = [dict(row) for row in self.profiles]
        changed[0]["total_obs"] = 999
        with mock.patch.object(
                qls.questionnaire_labels, "read_workbook_context",
                return_value=(changed, self.categories)), \
                mock.patch.object(
                    qls.payload_builder, "questionnaire_manifest",
                    return_value=self.manifest), \
                mock.patch.object(
                    qls, "_current_reviewed_document", return_value=None):
            with self.assertRaisesRegex(
                    qls.QuestionnaireLabelSessionError, "changed before approval"):
                qls.validate_current_questionnaire_label_artifact(
                    self.survey, self.survey / "profile.xlsx",
                    self.survey / "Work" / "labels", artifact,
                )

    def test_reviewed_overlay_is_used_only_for_the_current_workbook_revision(self):
        labels = self.survey / "Work" / "labels"
        labels.mkdir(parents=True)
        stored_path = labels / qls.reviewed_labels.ARTIFACT_NAME
        stored_path.write_text("{}", encoding="utf-8")
        stored = {
            "survey_id": self.survey.name,
            "status": "ready",
            "input_revision": {"workbook": {"sha256": "a"}},
        }
        current = dict(stored)
        with mock.patch.object(
                qls.reviewed_labels, "artifact_path", return_value=stored_path), \
                mock.patch.object(
                    qls.reviewed_labels, "load_artifact", return_value=stored), \
                mock.patch.object(
                    qls.reviewed_labels, "build_artifact", return_value=current):
            self.assertIs(
                stored,
                qls._current_reviewed_document(
                    self.survey, labels, self.survey / "profile.xlsx"
                ),
            )

        stale = {
            **current,
            "input_revision": {"workbook": {"sha256": "new"}},
        }
        with mock.patch.object(
                qls.reviewed_labels, "artifact_path", return_value=stored_path), \
                mock.patch.object(
                    qls.reviewed_labels, "load_artifact", return_value=stored), \
                mock.patch.object(
                    qls.reviewed_labels, "build_artifact", return_value=stale):
            self.assertIsNone(
                qls._current_reviewed_document(
                    self.survey, labels, self.survey / "profile.xlsx"
                )
            )


if __name__ == "__main__":
    unittest.main()
