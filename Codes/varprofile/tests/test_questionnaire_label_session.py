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


if __name__ == "__main__":
    unittest.main()
