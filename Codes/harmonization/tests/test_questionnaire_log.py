"""Tests of the questionnaire log and of the DDI codebook rule.

Added (2026-10-02, document access). Owner, 2026-10-01: "I didn't mean it to
send the questionnaire every time I wanted it to log information from the
questionnaire and read previous conversations if it's applicable". Owner,
2026-10-02, on two codebooks: "it should prioritize reading the xml over the
pdf ... there must be a rule for that", and on the rule: "ok do it".

Every survey, file, page, question, variable, code and value in here is
invented. The DDI codebook holds the invented sentinel DDI_SENTINEL in a
sumStat and a catStat block, which no log line and no row may hold. No model
call and no network call happen: the runners are scripted. (C) marks a test
that a check stops a fault, (W) a test that correct work gets through.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "varprofile"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import document_access  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import questionnaire_log  # noqa: E402
import section_session  # noqa: E402
import test_document_access as access_tests  # noqa: E402

DDI_SENTINEL = "77031"
PAGES_TOOL = "read_questionnaire_pages"
LOG_TOOL = questionnaire_log.TOOL
FILE_TOOL = section_session.FILE_TOOL


def ddi_xml(path: Path, names=("lfs_age", "lfs_work", "lfs_hours")) -> Path:
    """An invented DDI codebook with question text, universe and codes."""
    variables = []
    for index, name in enumerate(names, 1):
        variables.append(f"""
    <var ID="V{index}" name="{name}" files="F1">
      <labl>Invented label {index}</labl>
      <universe>Invented persons aged 15 and older</universe>
      <qstn>
        <preQTxt>Invented note before question {index}</preQTxt>
        <qstnLit>Invented question {index} about work last week?</qstnLit>
        <ivuInstr>Invented instruction {index}</ivuInstr>
      </qstn>
      <sumStat type="mean">{DDI_SENTINEL}</sumStat>
      <catgry><catValu>1</catValu><labl>Yes</labl>
        <catStat type="freq">{DDI_SENTINEL}</catStat></catgry>
      <catgry><catValu>2</catValu><labl>No</labl></catgry>
    </var>""")
    text = ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<codeBook xmlns="ddi:codebook:2_5">\n'
            '  <fileDscr ID="F1"><fileTxt><fileName>invented.dta</fileName>'
            '</fileTxt></fileDscr>\n'
            '  <dataDscr>' + "".join(variables) + '\n  </dataDscr>\n'
            '</codeBook>\n')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class LogCase(access_tests.DocCase):
    def setUp(self):
        super().setUp()
        self.said = []
        self.set_questionnaires(("Long.pdf", [
            *access_tests.text_pages(3),
            {"lines": ["Short page"]},
            *access_tests.text_pages(26, start=5)]))

    def long_id(self, documents):
        return documents.pdf_ids[0]

    def find_on(self, document_id):
        find = geo.good_find(document_id)
        find["questions"][0]["text_en"] = access_tests.LONG.format(n=1)
        find["questions"][1]["page"] = 4
        return find

    def log_lines(self):
        path = questionnaire_log.harmonization_log(self.work)
        if not path.exists():
            return []
        return [json.loads(line) for line in
                path.read_text(encoding="utf-8").splitlines()]

    def drop_saved_finds(self):
        for path in self.work.glob("sections/GEO/find/*.json"):
            path.unlink()


class AppendTests(LogCase):
    def test_a_find_logs_its_items_and_the_next_find_gets_the_index(self):
        # (W) Test 15.
        book = self.technical_workbook()
        build = self.build()
        documents = self.documents(build)
        long_id = self.long_id(documents)
        book_id = access_tests.technical_id(documents, book.name)
        find = self.find_on(long_id)
        find["layout_variables"] = [{
            "name": "reg", "label": "Invented region code", "codes": [],
            "document_id": book_id, "page": 1, "sheet": "Codes"}]
        self.run_find(build, [
            [(PAGES_TOOL, {"document_id": long_id, "pages": [1, 4]}),
             (FILE_TOOL, {"document_id": book_id, "search": "reg"})],
            [(qx.FIND_TOOL, find)]])
        lines = self.log_lines()
        self.assertEqual(3, len(lines))
        record = next(item for item in documents.manifest["documents"]
                      if item["id"] == long_id)
        self.assertEqual([record["sha256"]] * 2,
                         [line["document_sha256"] for line in lines[:2]])
        self.assertEqual(["verified", "visual_only", "verified"],
                         [line["grounding"] for line in lines])
        self.assertEqual(["question", "question", "layout"],
                         [line["kind"] for line in lines])
        self.assertEqual({"find:GEO"}, {line["source"] for line in lines})
        self.assertTrue(all("document_id" not in line["item"] for line in lines))
        # The next find (a rebuild) gets the index and the log tool.
        self.drop_saved_finds()
        _find, runners = self.run_find(build, [
            [(LOG_TOOL, {"document_id": long_id, "pages": [1]})],
            [(PAGES_TOOL, {"document_id": long_id, "pages": [1, 4]})],
            [(qx.FIND_TOOL, self.find_on(long_id))]])
        runner = runners[0]
        opening = json.loads(runner.texts[0])
        self.assertEqual([{"document_id": long_id, "page": 1, "ids": ["Q10"]},
                          {"document_id": long_id, "page": 4, "ids": ["Q11"]}],
                         [row for row in opening["log_index"]
                          if row["document_id"] == long_id])
        self.assertIn(LOG_TOOL, access_tests.tools_of(runner))
        entries = runner.replies[0][0]["entries"]
        self.assertEqual([{"id": "Q10", "printed_id": "Q10", "page": 1,
                           "universe": "All households", "routing": None,
                           "reference_period": None, "source": "find:GEO",
                           "grounding": "verified"}], entries)

    def test_a_rerun_appends_nothing_and_a_line_holds_no_data(self):
        # (C) Test 17.
        build = self.build()
        long_id = self.long_id(self.documents(build))
        find = self.find_on(long_id)
        find["questions"][0]["text_en"] = find["questions"][0]["text_en"]
        self.run_find(build, [
            [(PAGES_TOOL, {"document_id": long_id, "pages": [1, 4]})],
            [(qx.FIND_TOOL, find)]])
        before = self.log_lines()
        paid = mock.Mock(side_effect=AssertionError("paid"))
        qx.find_or_load(self.root, build, section="GEO", runner_factory=paid)
        paid.assert_not_called()
        self.assertEqual(before, self.log_lines())
        text = questionnaire_log.harmonization_log(self.work).read_text()
        for word in ('"shortlist"', '"applies_if"', '"evidence_refs"',
                     str(geo.MEAN_SENTINEL), geo.CATEGORY_SENTINEL):
            self.assertNotIn(word, text)

    def test_a_log_write_that_fails_keeps_the_find(self):
        # (W) Test 17.
        build = self.build()
        long_id = self.long_id(self.documents(build))
        find = self.find_on(long_id)
        with mock.patch.object(questionnaire_log, "append",
                               side_effect=OSError("disk")):
            result, _runners = self.run_find(build, [
                [(PAGES_TOOL, {"document_id": long_id, "pages": [1, 4]})],
                [(qx.FIND_TOOL, find)]])
        self.assertEqual(find, result)
        self.assertEqual(find, qx.load_saved_find(self.root, build, section="GEO"))
        self.assertEqual(["The questionnaire log could not be written (OSError). "
                          "The find is saved."], self.said)


class ReadTests(LogCase):
    def prep_log(self):
        return self.root / "Work" / "harmonization-prep" / "labels" / \
            questionnaire_log.LOG_NAME

    def test_the_reader_reads_prep_first_and_drops_what_is_not_listed(self):
        # (W) and (C) Test 16.
        documents = self.documents()
        long_id = self.long_id(documents)
        sha = next(item["sha256"] for item in documents.manifest["documents"]
                   if item["id"] == long_id)
        prep = self.prep_log()
        prep.parent.mkdir(parents=True)
        prep.write_text("\n".join([
            json.dumps({"logged_at": "2026-10-01T00:00:00+00:00",
                        "document_sha256": sha, "document_ref": "x.pdf",
                        "page": 2, "question_id": "B4", "text_en": "x",
                        "source_dataset": "d", "source_variable": "worked",
                        "grounding": "verified"}),
            "{this line does not parse",
            json.dumps({"logged_at": "2026-10-01T00:00:00+00:00",
                        "document_sha256": "f" * 64, "page": 2,
                        "question_id": "Z9", "source_variable": "other"}),
        ]) + "\n", encoding="utf-8")
        item = geo.question("A1", 3, long_id)
        questionnaire_log.append(self.work, [
            {"logged_at": "2026-10-01T01:00:00+00:00", "document_sha256": sha,
             "document_ref": "x.pdf", "page": 3, "sheet": None,
             "kind": "question", "source": "find:LAB",
             "payload_revision": "a" * 64, "grounding": "verified",
             "item": dict(item, id="A1")},
            {"logged_at": "2026-10-01T02:00:00+00:00", "document_sha256": sha,
             "document_ref": "x.pdf", "page": 3, "sheet": None,
             "kind": "question", "source": "find:GEO",
             "payload_revision": "a" * 64, "grounding": "unverified",
             "item": dict(item, id="qA1")}])
        entries = questionnaire_log.read_entries(self.root, documents.manifest,
                                                 root=self.work)
        self.assertEqual(["prep", "find:GEO"], [entry.source for entry in entries])
        self.assertEqual("qA1", entries[1].item["id"])
        index = questionnaire_log.index(entries, documents.attached)
        self.assertEqual([{"document_id": long_id, "page": 2, "ids": ["B4"]},
                          {"document_id": long_id, "page": 3, "ids": ["A1"]}],
                         index)
        self.assertNotIn("Z9", json.dumps(index))
        reply, key = questionnaire_log.reply(entries, {"document_id": long_id,
                                                       "pages": [2]})
        self.assertEqual([{"printed_id": "B4", "source_variable": "worked",
                           "page": 2, "source": "prep"}],
                         json.loads(reply)["entries"])
        self.assertIsNotNone(key)
        refused, key = questionnaire_log.reply(entries, {"document_id": "zz"})
        self.assertIsNone(key)
        self.assertEqual("refused", json.loads(refused)["status"])

    def test_the_index_of_an_attached_document_is_empty(self):
        # (C) Section 4.2: the index has rows for the documents that the
        # session does not attach.
        documents = self.documents()
        long_id = self.long_id(documents)
        sha = documents.manifest["documents"][0]["sha256"]
        questionnaire_log.append(self.work, [{
            "logged_at": "2026-10-01T01:00:00+00:00", "document_sha256": sha,
            "document_ref": "x.pdf", "page": 1, "sheet": None,
            "kind": "question", "source": "find:LAB", "payload_revision": None,
            "grounding": "verified", "item": geo.question("A1", 1, long_id)}])
        entries = questionnaire_log.read_entries(self.root, documents.manifest,
                                                 root=self.work)
        self.assertEqual([], questionnaire_log.index(entries, {long_id}))
        self.assertEqual(1, len(questionnaire_log.index(entries, ())))


# ---------------------------------------------------------------------------
# the DDI codebook (section 17)
# ---------------------------------------------------------------------------


class DDITests(access_tests.DocCase):
    def setUp(self):
        super().setUp()
        self.said = []

    def test_the_xml_comes_before_the_pdf_made_from_it(self):
        # (W) A survey with a DDI .xml and its PDF attaches neither, and the
        # find gets the DDI questions in the log index.
        self.set_questionnaires(("ddi-documentation-english.pdf",
                                 access_tests.text_pages(3)))
        ddi_xml(self.technical / "survey.xml")
        build = self.build()
        documents = self.documents(build)
        pdf_id = documents.pdf_ids[0]
        self.assertEqual(frozenset(), documents.attached)
        fact = next(item for item in documents.facts if item["document_id"] == pdf_id)
        self.assertEqual("survey.xml (read by code)", fact["same_as"])
        self.assertNotIn("page_map", fact)
        xml_id = access_tests.technical_id(documents, "survey.xml")
        find = geo.good_find(pdf_id)
        find["questions"] = []
        find["shortlist"] = {
            "subnatid1": {"columns": ["Region"], "question_ids": []},
            "urban": {"columns": ["Urban_Rural"], "question_ids": []}}
        find["layout_variables"] = [{
            "name": "lfs_work", "label": "Invented label 2", "codes": [
                {"code": 1, "label": "Yes"}, {"code": 2, "label": "No"}],
            "document_id": xml_id, "page": 1, "sheet": None}]
        result, runners = self.run_find(build, [
            [(LOG_TOOL, {"document_id": xml_id})],
            [(FILE_TOOL, {"document_id": xml_id, "search": "lfs_work"})],
            [(qx.FIND_TOOL, find)]])
        self.assertEqual(find, result)
        runner = runners[0]
        self.assertEqual([], runner.documents)
        opening = json.loads(runner.texts[0])
        self.assertEqual([{"document_id": xml_id, "page": 1,
                           "ids": ["lfs_age", "lfs_work", "lfs_hours"]}],
                         opening["log_index"])
        entry = runner.replies[0][0]["entries"][1]
        self.assertEqual("Invented question 2 about work last week?",
                         entry["question"])
        self.assertEqual("DDI survey.xml", entry["source"])
        self.assertEqual("codeBook/dataDscr/var[@name='lfs_work']",
                         entry["location"])
        self.assertIn("Invented question 2", runner.replies[1][0]["text"])
        # No data value of the codebook is copied.
        lines = questionnaire_log.harmonization_log(self.work).read_text()
        self.assertNotIn(DDI_SENTINEL, lines)
        self.assertNotIn(DDI_SENTINEL, json.dumps(runner.replies))
        # The codebook is read into the log once.
        ddi_lines = [line for line in lines.splitlines() if '"DDI survey.xml"' in line]
        self.assertEqual(3, len(ddi_lines))
        self.drop_saved()
        self.run_find(build, [
            [(FILE_TOOL, {"document_id": xml_id, "search": "lfs_work"})],
            [(qx.FIND_TOOL, find)]])
        lines = questionnaire_log.harmonization_log(self.work).read_text()
        self.assertEqual(3, len([line for line in lines.splitlines()
                                 if '"DDI survey.xml"' in line]))

    def drop_saved(self):
        for path in self.work.glob("sections/GEO/find/*.json"):
            path.unlink()

    def test_a_pdf_that_holds_the_names_of_the_xml_is_its_copy(self):
        # (W) The text rule: 80% of the variable names.
        self.set_questionnaires(("print.pdf", [{"lines": [
            "Variable lfs_age Invented label 1",
            "Variable lfs_work Invented label 2",
            "Variable lfs_hours Invented label 3"]}]))
        ddi_xml(self.technical / "survey.xml")
        documents = self.documents()
        self.assertEqual(frozenset(), documents.attached)
        self.assertEqual("survey.xml (read by code)", dict(documents.same_as)[
            documents.pdf_ids[0]])

    def test_another_pdf_keeps_the_attach_rule(self):
        # (C) A PDF that is not made from the codebook stays attached.
        self.set_questionnaires(("Main.pdf", access_tests.text_pages(3)))
        ddi_xml(self.technical / "survey.xml")
        documents = self.documents()
        self.assertEqual(frozenset(documents.pdf_ids), documents.attached)
        self.assertEqual((), documents.same_as)

    def test_a_malformed_xml_is_skipped_with_one_line(self):
        # (C) The PDFs are used as before.
        self.set_questionnaires(("Main.pdf", access_tests.text_pages(3)))
        self.technical.mkdir(parents=True)
        (self.technical / "broken.xml").write_text("<codeBook><var name='a'>",
                                                   encoding="utf-8")
        build = self.build()
        screen = access_tests.FakeScreen()
        documents = document_access.confirm_exports(
            self.root, self.shared_of(build), screen)
        self.assertEqual(frozenset(documents.pdf_ids), documents.attached)
        self.assertEqual(1, len(screen.lines))
        self.assertTrue(screen.lines[0].startswith(
            "flag: Doc/Technical/broken.xml cannot be read as a DDI codebook: "))
        self.assertFalse(documents.new_document)
        self.assertNotIn("broken", json.dumps(documents.manifest))


if __name__ == "__main__":
    unittest.main()
