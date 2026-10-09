"""Offline tests for survey-level questionnaire label model sessions.

CHANGED (2026-10-02, label fill build): the fixture proposal loses its
category mappings and options (reason R1: the fill proposes variable labels
only; owner, 2026-10-01: "make sure it only does the label for the variable
not the categories"). The session attaches no document at open (reason R2;
owner, 2026-10-01: "it shouldnt be part of the payload, it should just have
access to it"), so the first test asserts an empty queue. Tests 18 to 27 of the spec are new. All files,
names and labels are invented. No test makes a model or network call.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any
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
        # CHANGED (2026-10-02, label fill build): no options and no category
        # mappings (reason R1).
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
            },
            "source_binding": {
                "basis": "exact_question_id",
                "evidence": "The printed question id equals the source variable.",
                "certainty": "high",
            },
            "proposed_variable_label": {
                "text": "Survey answer", "certainty": "high", "limitations": [],
            },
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
        # CHANGED (2026-10-02, label fill build): this was
        # 1 == len(holder["runner"].documents[0]). No document is attached
        # at open (reason R2); test 18 covers the page reads.
        self.assertEqual([], holder["runner"].documents)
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


# ---------------------------------------------------------------------------
# spec tests 18 to 27
# ---------------------------------------------------------------------------

CODES = Path(__file__).resolve().parents[2]
if str(CODES / "readiness" / "tests") not in sys.path:
    sys.path.insert(0, str(CODES / "readiness" / "tests"))
from prep_fixtures import SENTINEL_NUMBER, SENTINEL_TEXT  # noqa: E402

SENTINELS = (SENTINEL_TEXT, str(SENTINEL_NUMBER))


def pages_pdf(path: Path, pages: list) -> Path:
    """A PDF with one page for each text. None gives a page with no text
    layer, like a scan."""
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, StreamObject

    writer = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    font_ref = writer._add_object(font)
    for text in pages:
        page = writer.add_blank_page(width=612, height=792)
        if text is None:
            continue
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


def manifest_entry(survey: Path, path: Path, identifier: str,
                   pages: int | None = None) -> dict:
    data = path.read_bytes()
    entry = {"id": identifier, "ref": path.relative_to(survey).as_posix(),
             "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
    if pages is not None:
        entry["pages"] = pages
    return entry


class ScriptedRunner:
    """A runner in the shape of FakeRunner. ``action(runner, text)`` plays
    the model: it calls tools through ``runner.call``. Every reply and
    attachment is kept, so a test can search what the model saw."""

    built: list["ScriptedRunner"] = []

    def __init__(self, dispatch, observer, action):
        self.dispatch = dispatch
        self.observer = observer
        self.action = action
        self.documents = []
        self.turns = []
        self.replies = []
        self.attached = []
        ScriptedRunner.built.append(self)

    def queue_documents(self, documents):
        self.documents.append([dict(item) for item in documents])
        return len(documents)

    def call(self, name, arguments):
        reply = self.dispatch(name, arguments)
        self.replies.append(str(reply))
        self.attached.extend(getattr(reply, "documents", ()))
        return reply

    def run_turn(self, text, *, retry_text=None):
        self.turns.append(text)
        if self.observer:
            self.observer({
                "request_no": 1, "status": "completed", "input_tokens": 100,
                "output_tokens": 20, "tool_calls": [qls.TOOL_NAME],
                "outcomes": ["dispatched"], "empty_reply": False,
                "elapsed_seconds": 0.2,
            })
        self.action(self, text)
        return "done"

    def usage(self):
        return {"requests": 1, "input_tokens": 100, "output_tokens": 20}


def scripted(action):
    def factory(_provider, _prompt, tools, dispatch, *, observer=None):
        runner = ScriptedRunner(dispatch, observer, action)
        runner.tools = tools
        return runner
    return factory


def write_profile_workbook(path: Path, profiles: list[tuple],
                           categories: list[tuple]) -> Path:
    import openpyxl

    path.parent.mkdir(parents=True, exist_ok=True)
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "raw_variable_profile"
    sheet.append(["source_dataset", "variable", "variable_label",
                  "storage_type", "rule_based_type", "label_source"])
    for row in profiles:
        sheet.append(list(row))
    values = book.create_sheet("categorical_values")
    values.append(["source_dataset", "variable", "raw_value", "value_label",
                   "value_kind", "n_obs", "label_source"])
    for row in categories:
        values.append(list(row))
    marker = book.create_sheet(ql.reviewed_label_module.BUILD_MARKER_SHEET)
    marker.append(["key", "value"])
    marker.append(["schema_version", "1"])
    marker.append(["build_id", "test-build"])
    marker.sheet_state = "veryHidden"
    book.save(path)
    book.close()
    return path


def unresolved(record, reason="no_question_found"):
    return {"source_dataset": record["source_dataset"],
            "source_variable": record["source_variable"],
            "reason": reason,
            "needed_evidence": "A document row that names the variable."}


def proposal_for(variable, document_id, page, question_id, wording, label):
    return {
        "source_dataset": "raw.dta", "source_variable": variable,
        "question": {"document_id": document_id, "page": page,
                     "question_id": question_id, "text_en": wording,
                     "text_original": None,
                     "translation_status": "source_english"},
        "source_binding": {"basis": "exact_question_id",
                           "evidence": "The printed id equals the name.",
                           "certainty": "high"},
        "proposed_variable_label": {"text": label, "certainty": "high",
                                    "limitations": []},
        "certainty": "high", "limitations": [],
    }


class BatchSessionToolTests(unittest.TestCase):
    """Tests 18, 19, 23, 24 and 25 on one batch session."""

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.survey = Path(holder.name) / "TST_2024_LFS"
        pdf = pages_pdf(self.survey / "Doc" / "Questionnaires" / "q.pdf",
                        ["Q1. What is your age?", None]
                        + [f"Page {n} of the manual" for n in range(3, 13)])
        sheet = self.survey / "Doc" / "Technical" / "dict.xlsx"
        sheet.parent.mkdir(parents=True)
        import openpyxl
        book = openpyxl.Workbook()
        book.active.title = "Dict"
        book.active.append(["Variable", "Label"])
        book.active.append(["x", "Survey answer"])
        book.save(sheet)
        self.pdf_id, self.file_id = "questionnaire-q", "technical-dict-xlsx"
        self.manifest = {
            "source": "questionnaire_folder",
            "documents": [manifest_entry(self.survey, pdf, self.pdf_id, 12)],
            "files": [manifest_entry(self.survey, sheet, self.file_id)],
        }
        self.profiles = [{"source_dataset": "raw.dta", "variable": "x",
                          "variable_label": "", "storage_type": "byte",
                          "rule_based_type": "continuous"}]
        self.batch = ql.candidate_records(self.profiles, [])

    def session(self, action, manifest=None):
        manifest = manifest or self.manifest
        return qls.QuestionnaireLabelBatchSession(
            survey_id=self.survey.name, manifest=manifest,
            questionnaire_paths=qls.section_session.resolve_questionnaire_paths(
                self.survey, {"questionnaires": manifest}),
            batch=self.batch, profile_rows=self.profiles, category_rows=[],
            reviewed_document=None,
            request_log_path=self.survey / "Work" / "r.jsonl",
            output_root=self.survey / "Work", attempt_id="b001",
            runner_factory=scripted(action),
            document_list=[{"id": self.pdf_id, "folder": "Questionnaires"}])

    def test_18_nothing_is_queued_and_a_rehydrate_reads_again(self) -> None:
        session = self.session(lambda runner, text: None)
        runner = ScriptedRunner.built[-1]
        # (W) nothing is queued at open.
        self.assertEqual([], runner.documents)
        # (W) a page read attaches exactly the asked pages.
        reply = runner.call("read_questionnaire_pages",
                            {"document_id": self.pdf_id, "pages": [1, 3]})
        self.assertEqual(1, len(reply.documents))
        from pypdf import PdfReader
        import base64
        import io
        data = base64.b64decode(reply.documents[0]["file_data"].split(",", 1)[1])
        self.assertEqual(2, len(PdfReader(io.BytesIO(data)).pages))
        first = json.loads(runner.call(qls.section_session.FILE_TOOL,
                                       {"document_id": self.file_id}))
        self.assertIn("text", first)
        again = json.loads(runner.call(qls.section_session.FILE_TOOL,
                                       {"document_id": self.file_id}))
        self.assertEqual("already_read", again["status"])
        provider = session.questionnaires
        # (W) the rehydrate queues nothing, returns the opening text and
        # builds a new provider, so the file part reads again.
        self.assertEqual(session._initial_text, session._rehydrate())
        self.assertEqual([], runner.documents)
        self.assertIsNot(provider, session.questionnaires)
        self.assertIn("text", json.loads(runner.call(
            qls.section_session.FILE_TOOL, {"document_id": self.file_id})))
        # (C) the page counter survives; the fetched pages do not.
        self.assertEqual(2, session.pages_sent)
        self.assertEqual(set(), session.fetched)

    def test_19_a_manifest_with_files_only_runs(self) -> None:
        files_only = {"source": "questionnaire_folder", "documents": [],
                      "files": self.manifest["files"]}

        def action(runner, _text):
            reply = json.loads(runner.call(qls.TOOL_NAME, {
                "proposals": [proposal_for("x", self.file_id, 1, "x",
                                           "Survey answer", "Survey answer")],
                "unresolved": []}))
            self.assertEqual("accepted", reply["status"])

        session = self.session(action, files_only)
        # (W) the tools are the file tool and the submit tool.
        self.assertEqual(
            {qls.section_session.FILE_TOOL, qls.TOOL_NAME},
            {tool["name"] for tool in ScriptedRunner.built[-1].tools})
        document, _ = session.run()
        self.assertEqual(1, len(document["proposals"]))
        # (C) an empty list raises NoQuestionnaireAvailable with the new text.
        empty = self.survey.parent / "EMPTY_2024_LFS"
        book = write_profile_workbook(
            empty / "Work" / "tst_harmonizer_workbook.xlsx",
            [("raw.dta", "x", "", "byte", "continuous", "missing")], [])
        with self.assertRaisesRegex(
                qls.NoQuestionnaireAvailable,
                "No survey document is listed for label completion"):
            qls.run_questionnaire_label_proposals(
                empty, book, empty / "Work" / "labels",
                runner_factory=scripted(lambda runner, text: None))

    def test_23_the_page_budget_of_a_batch(self) -> None:
        session = self.session(lambda runner, text: None)
        runner = ScriptedRunner.built[-1]
        every = list(range(1, 13))
        for _ in range(3):
            runner.call("read_questionnaire_pages",
                        {"document_id": self.pdf_id, "pages": every})
        runner.call("read_questionnaire_pages",
                    {"document_id": self.pdf_id, "pages": every[:10]})
        self.assertEqual(46, session.pages_sent)
        # (C) a read past 48 pages is refused with the budget text.
        left = json.loads(runner.call("read_questionnaire_pages",
                                      {"document_id": self.pdf_id,
                                       "pages": [1, 2, 3]}))
        self.assertEqual("refused", left["status"])
        self.assertIn("2 page(s) left", left["reason"])
        runner.call("read_questionnaire_pages",
                    {"document_id": self.pdf_id, "pages": [1, 2]})
        used = json.loads(runner.call("read_questionnaire_pages",
                                      {"document_id": self.pdf_id,
                                       "pages": [1]}))
        self.assertEqual({"status": "refused",
                          "reason": qls.PAGE_BUDGET_USED}, used)
        self.assertEqual(48, session.pages_sent)
        # (W) a search still works.
        found = json.loads(runner.call("search_questionnaire",
                                       {"query": "age"}))
        self.assertEqual(1, found["results"][0]["page"])

    def test_24_a_scan_must_be_read_before_it_is_cited(self) -> None:
        replies = []
        scan = proposal_for("x", self.pdf_id, 2, "x", "Your answer",
                            "Survey answer")

        def action(runner, _text):
            replies.append(json.loads(runner.call(
                qls.TOOL_NAME, {"proposals": [scan], "unresolved": []})))
            runner.call("read_questionnaire_pages",
                        {"document_id": self.pdf_id, "pages": [2]})
            replies.append(json.loads(runner.call(
                qls.TOOL_NAME, {"proposals": [scan], "unresolved": []})))

        session = self.session(action)
        document, _ = session.run()
        # (C) the citation of page 2, which has no text layer, is refused
        # before the batch fetched it.
        self.assertEqual("repair_required", replies[0]["status"])
        self.assertIn(qls.SCAN_NOT_READ, replies[0]["detail"])
        # (W) after the read, the same citation passes at medium.
        self.assertEqual("accepted", replies[1]["status"])
        self.assertEqual("medium", document["proposals"][0]["certainty"])

    def test_25_a_file_reply_cites_page_1(self) -> None:
        self.session(lambda runner, text: None)
        runner = ScriptedRunner.built[-1]
        for arguments in ({"document_id": self.file_id},
                          {"document_id": self.file_id, "search": "x"}):
            reply = runner.call(qls.section_session.FILE_TOOL, arguments)
            citation = json.loads(reply)["citation"]
            self.assertEqual(
                f"Cite this file as document_id {self.file_id}, page 1.",
                citation)
            self.assertNotIn("<sheet name>", reply)


class LabelRunTests(unittest.TestCase):
    """Tests 20, 21, 22, 26 and 27 on run_questionnaire_label_proposals."""

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.survey = Path(holder.name) / "TST_2024_LFS"
        self.pdf = pages_pdf(
            self.survey / "Doc" / "Questionnaires" / "main.pdf",
            ["Q1. What is your age? Q2. Are you male or female?", None])
        self.csv = self.survey / "Doc" / "Technical" / "dict.csv"
        self.csv.parent.mkdir(parents=True)
        self.csv.write_text("Variable,Label\nhhid,Household identifier\n"
                            "wgt,Survey weight\n", encoding="utf-8")
        self.book = write_profile_workbook(
            self.survey / "Work" / "harmonization-prep" / "varprofile"
            / "output" / "tst_harmonizer_workbook.xlsx",
            [("raw.dta", name, "", storage, kind, "missing")
             for name, storage, kind in (
                 ("flag", "double", "binary"), ("hhid", "long", "continuous"),
                 ("note", "str20", "categorical_string"),
                 ("q1", "byte", "continuous"), ("q2", "byte", "binary"))],
            # The sentinels sit in data cells only: one in a 2-value numeric
            # column (flag) and one in a text column (note).
            [("raw.dta", "flag", SENTINEL_NUMBER, None, "numeric", 3, "missing"),
             ("raw.dta", "flag", 1, None, "numeric", 9, "missing"),
             ("raw.dta", "note", SENTINEL_TEXT, None, "string", 1, "missing"),
             ("raw.dta", "note", "plain", None, "string", 1, "missing"),
             ("raw.dta", "q2", 1, "Male", "numeric", 4, "raw"),
             ("raw.dta", "q2", 2, "Female", "numeric", 5, "raw")])
        self.output = self.survey / "Work" / "harmonization-prep" / "labels"
        ScriptedRunner.built.clear()

    def pdf_id(self, sources=None) -> str:
        import label_fill_sources
        sources = sources or label_fill_sources.fill_sources(
            self.survey, ["flag", "hhid", "note", "q1", "q2"])
        return sources.manifest["documents"][0]["id"]

    def csv_id(self) -> str:
        import label_fill_sources
        return label_fill_sources.fill_sources(
            self.survey, ["flag", "hhid", "note", "q1", "q2"]
        ).manifest["files"][0]["id"]

    def answer(self, runner, text, *, fail=()):
        """Answer the batch of ``text``: q1 from the PDF, hhid from the
        csv, every other variable unresolved."""
        assigned = json.loads(text)["assigned_sources"]
        if {record["source_variable"] for record in assigned} & set(fail):
            raise RuntimeError("the gateway stopped")
        proposals, open_ = [], []
        for record in assigned:
            name = record["source_variable"]
            if name == "q1":
                proposals.append(proposal_for(
                    "q1", self.pdf_id(), 1, "Q1", "What is your age?",
                    "Age of the person"))
            elif name == "hhid":
                proposals.append(proposal_for(
                    "hhid", self.csv_id(), 1, "hhid", "Household identifier",
                    "Household identifier"))
            else:
                open_.append(unresolved(record))
        reply = json.loads(runner.call(
            qls.TOOL_NAME, {"proposals": proposals, "unresolved": open_}))
        self.assertEqual("accepted", reply["status"], reply)

    def run_fill(self, action, **kwargs):
        return qls.run_questionnaire_label_proposals(
            self.survey, self.book, self.output,
            runner_factory=scripted(action), **kwargs)

    def test_20_later_batches_get_the_findings(self) -> None:
        result = self.run_fill(self.answer, batch_size=1)
        openings = [json.loads(runner.turns[0]) for runner in ScriptedRunner.built]
        self.assertEqual(5, len(openings))
        # (W) every opening holds the document list.
        self.assertEqual(2, len(openings[0]["document_list"]))
        self.assertEqual({"Questionnaires", "Technical"},
                         {item["folder"] for item in openings[0]["document_list"]})
        # (W) batch 4 (q1) comes after batch 2 (hhid); batch 5 holds both.
        order = [item["assigned_sources"][0]["source_variable"]
                 for item in openings]
        self.assertEqual(["flag", "hhid", "note", "q1", "q2"], order)
        last = openings[4]["earlier_findings"]
        self.assertIn({"document_id": self.pdf_id(), "page": 1,
                       "variables": ["q1 (Q1)"]}, last)
        self.assertIn({"document_id": self.csv_id(), "page": 1,
                       "variables": ["hhid (hhid)"]}, last)
        self.assertEqual([], openings[0]["earlier_findings"])
        # (C) no finding holds a label or a wording.
        text = json.dumps([item["earlier_findings"] for item in openings])
        self.assertNotIn("Age of the person", text)
        self.assertNotIn("What is your age", text)
        self.assertEqual(2, len(result.artifact["proposals"]))

    def test_21_the_log_reaches_the_next_run(self) -> None:
        result = self.run_fill(self.answer)
        log = self.output / qls.READS_LOG_NAME
        lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        # (W) one line for each proposal, with the sha256, page, id and
        # wording, and no label.
        self.assertEqual(2, len(lines))
        self.assertEqual(2, result.findings_logged)
        by_variable = {line["source_variable"]: line for line in lines}
        self.assertEqual(hashlib.sha256(self.pdf.read_bytes()).hexdigest(),
                         by_variable["q1"]["document_sha256"])
        self.assertEqual(1, by_variable["q1"]["page"])
        self.assertEqual("Q1", by_variable["q1"]["question_id"])
        self.assertEqual("What is your age?", by_variable["q1"]["text_en"])
        self.assertEqual("verified", by_variable["q1"]["grounding"])
        self.assertNotIn("Age of the person", log.read_text(encoding="utf-8"))
        # (C) a line of a changed document and a line that does not parse.
        with log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({
                "document_sha256": "f" * 64, "page": 1,
                "source_variable": "zzz_changed", "question_id": None}) + "\n")
            handle.write("this line does not parse\n")
        ScriptedRunner.built.clear()
        self.run_fill(self.answer)
        findings = json.loads(ScriptedRunner.built[0].turns[0])["earlier_findings"]
        # (W) the second run gives the logged lines for the listed documents.
        self.assertIn({"document_id": self.pdf_id(), "page": 1,
                       "variables": ["q1 (Q1)"]}, findings)
        self.assertNotIn("zzz_changed", json.dumps(findings))
        # The log is append-only: 2 lines of run 1, the 2 test lines, and 2
        # lines of run 2.
        self.assertEqual(6, len(log.read_text(encoding="utf-8").splitlines()))

    def test_22_an_excluded_variable_is_not_assigned(self) -> None:
        replies = []

        def action(runner, text):
            assigned = json.loads(text)["assigned_sources"]
            self.assertNotIn("q1", {item["source_variable"] for item in assigned})
            outside = proposal_for("q1", self.pdf_id(), 1, "Q1",
                                   "What is your age?", "Age of the person")
            replies.append(json.loads(runner.call(qls.TOOL_NAME, {
                "proposals": [outside],
                "unresolved": [unresolved(item) for item in assigned]})))
            replies.append(json.loads(runner.call(qls.TOOL_NAME, {
                "proposals": [],
                "unresolved": [unresolved(item) for item in assigned]})))

        result = self.run_fill(action, exact_variables=[("raw.dta", "q1")])
        self.assertEqual("repair_required", replies[0]["status"])
        self.assertIn("outside batch raw.dta:q1", replies[0]["detail"])
        self.assertEqual("accepted", replies[1]["status"])
        self.assertEqual(4, result.candidate_count)

    def test_26_a_failed_batch_keeps_the_other_batches(self) -> None:
        def action(runner, text):
            self.answer(runner, text, fail=("note",))

        # Batches: (flag, hhid), (note, q1), (q2).
        result = self.run_fill(action, batch_size=2)
        artifact = result.artifact
        # (W) batches 1 and 3 are published, and batch 2 is batch_failed.
        self.assertEqual(["hhid"], [item["source_variable"]
                                    for item in artifact["proposals"]])
        failed = {item["source_variable"]: item for item in artifact["unresolved"]
                  if item["reason"] == "batch_failed"}
        self.assertEqual({"note", "q1"}, set(failed))
        self.assertEqual("The batch stopped: RuntimeError. Run prep again to retry.",
                         failed["q1"]["needed_evidence"])
        self.assertEqual(3, result.planned_batches)
        self.assertEqual(({"number": 2, "error": "RuntimeError", "variables": 2},),
                         result.failed_batches)
        self.assertTrue((self.output / qls.ARTIFACT_NAME).is_file())

        # (C) after 3 failed batches in a row the loop stops.
        ScriptedRunner.built.clear()

        def failing(runner, text):
            raise RuntimeError("the gateway stopped")

        result = self.run_fill(failing, batch_size=1)
        self.assertEqual(3, len(ScriptedRunner.built))
        texts = {item["source_variable"]: item["needed_evidence"]
                 for item in result.artifact["unresolved"]}
        self.assertEqual(qls.BATCH_NOT_RUN_TEXT, texts["q1"])
        self.assertEqual(qls.BATCH_NOT_RUN_TEXT, texts["q2"])
        self.assertIn("RuntimeError", texts["flag"])
        self.assertEqual(5, len(texts))

    def test_27_no_sentinel_leaves_the_computer(self) -> None:
        def action(runner, text):
            runner.call("search_questionnaire", {"query": "age"})
            runner.call("read_questionnaire_pages",
                        {"document_id": self.pdf_id(), "pages": [1, 2]})
            runner.call(qls.section_session.FILE_TOOL,
                        {"document_id": self.csv_id()})
            self.answer(runner, text)

        result = self.run_fill(action)
        seen = []
        for runner in ScriptedRunner.built:
            seen.extend(runner.turns)
            seen.extend(runner.replies)
            seen.extend(json.dumps(batch) for batch in runner.documents)
            import base64
            for document in runner.attached:
                seen.append(base64.b64decode(
                    document["file_data"].split(",", 1)[1]).decode("latin-1"))
        for path in self.output.rglob("*"):
            if path.is_file():
                seen.append(path.read_text(encoding="utf-8", errors="replace"))
        self.assertTrue(any("questionnaire-label-requests" in str(path)
                            for path in self.output.rglob("*.jsonl")))
        self.assertTrue((self.output / qls.READS_LOG_NAME).is_file())
        opening = json.loads(ScriptedRunner.built[0].turns[0])
        flag = next(item for item in opening["assigned_sources"]
                    if item["source_variable"] == "flag")
        self.assertEqual(2, flag["unlabelled_code_count"])
        self.assertEqual([], flag["observed_categories"])
        for text in seen:
            for sentinel in SENTINELS:
                self.assertNotIn(sentinel, text)
        self.assertEqual(2, len(result.artifact["proposals"]))


# ---------------------------------------------------------------------------
# the live line of the fill (added 2026-10-09, labels progress)
# ---------------------------------------------------------------------------


class RecordingDisplay:
    """A display of the fill that keeps each call as (name, values)."""

    def __init__(self, fail: bool = False) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.fail = fail
        self.notice = None

    def _keep(self, name, values):
        self.calls.append((name, values))
        if self.fail:
            raise RuntimeError("the display broke")

    def tell(self, **fields):
        if fields.get("notice") and self.notice is not None:
            self.notice.set()
        self._keep("tell", fields)

    def fill_planned(self, *values):
        self._keep("fill_planned", values)

    def batch_started(self, *values):
        self._keep("batch_started", values)

    def batch_ended(self, *values):
        self._keep("batch_ended", values)

    def batch_failed(self, *values):
        self._keep("batch_failed", values)

    def batch_not_run(self, *values):
        self._keep("batch_not_run", values)

    def fill_ended(self, *values):
        self._keep("fill_ended", values)

    def events(self):
        return [(name, values) for name, values in self.calls if name != "tell"]

    def tells(self, batch):
        """The fields told inside batch ``batch``."""
        held, inside = [], False
        for name, values in self.calls:
            if name == "batch_started":
                inside = values[0] == batch
            elif name in {"batch_ended", "batch_failed"}:
                inside = False
            elif name == "tell" and inside:
                held.append(values)
        return held


class LabelFillProgressTests(unittest.TestCase):
    """The fill reports the batches, the requests and the steps to its
    display, as the section sessions report to their live line. Owner,
    2026-10-09: "maybe it should provide update on wahts happening like
    whats in the section agents...". All data is invented."""

    setUp = LabelRunTests.setUp
    pdf_id = LabelRunTests.pdf_id
    csv_id = LabelRunTests.csv_id
    answer = LabelRunTests.answer
    run_fill = LabelRunTests.run_fill

    def reading(self, runner, text):
        runner.call("search_questionnaire", {"query": "SEARCHWORDS"})
        runner.call("read_questionnaire_pages",
                    {"document_id": self.pdf_id(), "pages": [1, 2]})
        runner.call(qls.section_session.FILE_TOOL, {"document_id": self.csv_id()})
        self.answer(runner, text)

    def test_the_fill_reports_each_batch_and_the_end(self) -> None:
        display = RecordingDisplay()
        # Batches: (flag, hhid), (note, q1), (q2).
        result = self.run_fill(self.reading, batch_size=2, progress=display)
        # (W) the plan, each batch with its counts, and the end.
        self.assertEqual([
            ("fill_planned", (5, 3, 2)),
            ("batch_started", (1, 3)), ("batch_ended", (1, 3, 1, 1, 0)),
            ("batch_started", (2, 3)), ("batch_ended", (2, 3, 1, 1, 0)),
            ("batch_started", (3, 3)), ("batch_ended", (3, 3, 0, 1, 0)),
            ("fill_ended", (2, 3, 0, 0, 3, 3)),
        ], display.events())
        self.assertEqual(("tell", {"phase": "preparing the session"}),
                         display.calls[0])
        # (W) the steps of batch 1 in order: the start steps, the tokens of
        # the reply, and the tool words of the section sessions, with the
        # page of the search (section_session.SEARCH_LIVE).
        self.assertEqual([
            {"phase": "signing in"}, {"phase": "preparing the request"},
            {"tokens": 120}, {"action": "searching the questionnaire"},
            {"action": "searching main.pdf · page 1 of 2"},
            {"action": "reading pages 1-2 of main.pdf"},
            {"action": "reading dict.csv"},
            {"action": qls.CHECKING_LABELS},
        ], display.tells(1))
        self.assertEqual(2, len(result.artifact["proposals"]))
        # (C) no search text, wording or label reaches the display.
        text = json.dumps(display.calls)
        for held in ("SEARCHWORDS", "Age of the person", "What is your age",
                     "Household identifier", *SENTINELS):
            self.assertNotIn(held, text)

    def test_a_stopped_batch_and_a_batch_that_did_not_run(self) -> None:
        display = RecordingDisplay()

        def action(runner, text):
            self.answer(runner, text, fail=("note",))

        self.run_fill(action, batch_size=2, progress=display)
        # (C) the batch that stops is a flag with its error type, and the
        # other batches go on.
        self.assertIn(("batch_failed", (2, 3, "RuntimeError")), display.events())
        self.assertIn(("batch_ended", (3, 3, 0, 1, 0)), display.events())
        self.assertEqual(("fill_ended", (1, 2, 2, 0, 3, 3)), display.events()[-1])

        display = RecordingDisplay()

        def failing(runner, text):
            raise RuntimeError("the gateway stopped")

        self.run_fill(failing, batch_size=1, progress=display)
        # (C) after 3 stopped batches, the 2 others did not run.
        events = display.events()
        self.assertEqual([("batch_failed", (n, 5, "RuntimeError"))
                          for n in (1, 2, 3)],
                         [item for item in events if item[0] == "batch_failed"])
        self.assertEqual([("batch_not_run", (4, 5)), ("batch_not_run", (5, 5))],
                         [item for item in events if item[0] == "batch_not_run"])
        self.assertEqual(("fill_ended", (0, 0, 5, 0, 5, 3)), events[-1])

    def test_without_a_display_the_runner_is_built_as_before(self) -> None:
        built = []

        def factory(*args, observer=None):
            built.append(observer)
            return ScriptedRunner(args[3], observer, lambda runner, text: None)

        tests = BatchSessionToolTests(methodName="test_18_nothing_is_queued_and_a_rehydrate_reads_again")
        tests.setUp()
        self.addCleanup(tests.doCleanups)
        options = dict(
            survey_id=tests.survey.name, manifest=tests.manifest,
            questionnaire_paths=qls.section_session.resolve_questionnaire_paths(
                tests.survey, {"questionnaires": tests.manifest}),
            batch=tests.batch, profile_rows=tests.profiles, category_rows=[],
            reviewed_document=None,
            request_log_path=tests.survey / "Work" / "r.jsonl",
            output_root=tests.survey / "Work", attempt_id="b001",
            runner_factory=factory)
        plain = qls.QuestionnaireLabelBatchSession(**options)
        # (C) the observer is the request log itself, as before.
        self.assertIs(plain.request_logger, built[-1])
        self.assertIsNone(plain.questionnaires.progress)
        display = RecordingDisplay()
        told = qls.QuestionnaireLabelBatchSession(status=display.tell, **options)
        # (W) with a display, the observer tells the tokens after the log.
        built[-1]({"request_no": 1, "status": "completed", "input_tokens": 7,
                   "output_tokens": 3, "tool_calls": [], "outcomes": [],
                   "empty_reply": False, "elapsed_seconds": 0.1})
        self.assertEqual(1, told.request_logger.records)
        self.assertEqual({"tokens": 10}, display.calls[-1][1])
        self.assertIsNotNone(told.questionnaires.progress)

    def test_a_display_error_never_stops_the_fill(self) -> None:
        display = RecordingDisplay(fail=True)
        result = self.run_fill(self.answer, batch_size=2, progress=display)
        # (C) every call raised, and the fill published its artifact.
        self.assertEqual(2, len(result.artifact["proposals"]))
        self.assertEqual((), result.failed_batches)
        self.assertTrue((self.output / qls.ARTIFACT_NAME).is_file())
        self.assertEqual("fill_ended", display.calls[-1][0])

    def test_the_sign_in_hint_after_20_seconds(self) -> None:
        import threading

        display = RecordingDisplay()
        display.notice = threading.Event()

        def slow(*args, observer=None):
            # The build waits for the hint, as a sign-in that waits for a
            # person.
            self.assertTrue(display.notice.wait(5.0), "no sign-in hint")
            return ScriptedRunner(args[3], observer, self.answer)

        with mock.patch.object(qls.section_session, "SIGN_IN_HINT_SECONDS",
                               0.05):
            qls.run_questionnaire_label_proposals(
                self.survey, self.book, self.output, runner_factory=slow,
                progress=display)
        tells = display.tells(1)
        # (W) one hint, between "signing in" and "preparing the request".
        self.assertEqual([{"phase": "signing in"},
                          {"notice": qls.section_session.SIGN_IN_HINT},
                          {"phase": "preparing the request"}], tells[:3])
        self.assertEqual(20, qls.section_session.SIGN_IN_HINT_SECONDS)
        # (C) a fast build tells no hint.
        display = RecordingDisplay()
        self.run_fill(self.answer, progress=display)
        self.assertFalse(any("notice" in values for name, values
                             in display.calls if name == "tell"))


class WaitingRunner(ScriptedRunner):
    """A ScriptedRunner with the wait hook of the gateway. Each
    ``request()`` of the action is one request: the hook says n, the fake
    clock moves, the reply comes, and the hook says 0."""

    def __init__(self, dispatch, observer, action, clock):
        super().__init__(dispatch, observer, action)
        self.clock = clock
        self.hook = None
        self.sent = 0

    def set_wait_hook(self, hook):
        self.hook = hook
        return True

    def request(self, seconds):
        self.sent += 1
        self.hook(self.sent)
        self.clock.advance(seconds)
        self.seen.append(("waiting", self.owner.parts()))
        self.observer({"request_no": self.sent, "status": "completed",
                       "input_tokens": 50, "output_tokens": 5,
                       "tool_calls": [], "outcomes": ["dispatched"],
                       "empty_reply": False, "elapsed_seconds": seconds})
        self.hook(0)

    def run_turn(self, text, *, retry_text=None):
        self.turns.append(text)
        self.action(self, text)
        return "done"

    def usage(self):
        return {"requests": self.sent, "input_tokens": 50 * self.sent,
                "output_tokens": 5 * self.sent}


class FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class LabelFillLineTests(unittest.TestCase):
    """The real display (prep_screen.LabelFillProgress) on a plain screen,
    with a fake clock. All data is invented."""

    setUp = LabelRunTests.setUp
    pdf_id = LabelRunTests.pdf_id
    csv_id = LabelRunTests.csv_id
    answer = LabelRunTests.answer

    HAND = {"GLD_PILOT": "", "GLD_SCREEN": "", "GLD_PLAIN": "",
            "GLD_THEME": "", "GLD_GLYPHS": "unicode", "COLUMNS": "100"}

    def test_the_line_names_the_batch_the_request_and_the_step(self) -> None:
        import io

        import prep_screen

        clock = FakeClock()
        out = io.StringIO()
        with mock.patch.dict(os.environ, self.HAND):
            view = prep_screen.PilotView(Path("S"), Path("S/Work/p"), stream=out)
            view.open("LABELS")
            display = prep_screen.LabelFillProgress(
                view, clock=clock, stamp=lambda: "12:01:10").start()
            seen = []

            def factory(*args, observer=None):
                clock.advance(3)
                seen.append(("sign-in", display.parts()))
                runner = WaitingRunner(args[3], observer, action, clock)
                runner.seen, runner.owner = seen, display
                return runner

            def action(runner, text):
                runner.request(42)
                runner.call("read_questionnaire_pages",
                            {"document_id": self.pdf_id(), "pages": [1, 2]})
                clock.advance(5)
                seen.append(("reading", display.parts()))
                runner.request(12)
                self.answer(runner, text)
                clock.advance(1)

            qls.run_questionnaire_label_proposals(
                self.survey, self.book, self.output, runner_factory=factory,
                progress=display)
        # (W) the batch, the request and the step with its seconds, in order.
        self.assertEqual([
            ("sign-in", ["batch 1 of 1", "signing in (0:03)"]),
            ("waiting", ["batch 1 of 1", "request 1",
                         "waiting for the gateway (0:42)"]),
            ("reading", ["batch 1 of 1", "request 1",
                         "reading pages 1-2 of main.pdf (0:05)"]),
            ("waiting", ["batch 1 of 1", "request 2",
                         "waiting for the gateway (0:12)"]),
        ], seen)
        lines = [line.rstrip() for line in out.getvalue().splitlines()]
        # (W) the plain form prints one step line for each change, with the
        # clock time, then the line of the batch and the end line. (C) the
        # end of a wait prints no line, and a line holds no label.
        self.assertEqual([
            "LABELS",
            "12:01:10    preparing the session",
            "12:01:10    5 variables need labels: 1 batch of up to 20.",
            "12:01:10    batch 1 of 1, signing in",
            "12:01:10    batch 1 of 1, preparing the request",
            "12:01:10    batch 1 of 1, request 1, waiting for the gateway",
            "12:01:10    batch 1 of 1, request 1, reading pages 1-2 of main.pdf",
            "12:01:10    batch 1 of 1, request 2, waiting for the gateway",
            "12:01:10    batch 1 of 1, request 2, checking the labels",
            "12:01:10    ok batch 1 of 1: 2 labels proposed, 3 not found (1:03)",
            "12:01:10    ok Labels done: 2 proposed, 3 not found, 1 batch, "
            "2 requests (1:03)",
        ], [line for line in lines if line])
        self.assertNotIn("Age of the person", out.getvalue())


if __name__ == "__main__":
    unittest.main()
