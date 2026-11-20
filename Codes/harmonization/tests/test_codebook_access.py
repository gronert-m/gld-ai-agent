"""The codebook map in the find, the fill and the plan page.

Added (2026-10-17, codebook map). Owner, 2026-10-17: "Can you also add a doc
map? So if there's no questionnaire, you can use create a doc map out of the
codebook." The fixture is the GEO fixture of the section session tests. Every
file, variable and code is invented. The paid map uses the scripted adapter
of Codes/docmap/tests/docmap_fakes.py, and the find and the fill use scripted
runners, so no model call and no network call happens. Both directions are
tested:

* a survey with no questionnaire file and a mapped PDF codebook: the find
  and the fill get read_blocks with the codebook words and read a variable
  block; a Word codebook gets free blocks that the fill reads;
* an Excel codebook gets no map, and the agents read it with the file tool
  (CHANGED 2026-11-16, owner rule: the doc map runs only for PDF and Word
  files);
* a survey with a questionnaire ignores the same codebook map, and with no
  map (a declined yes) the agents keep the whole-page tools only;
* the plan page names each codebook, a file with no map, and a file that
  does not read, with the OneDrive line when the attributes say so.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "docmap", HERE.parents[1] / "docmap" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import docmap_fakes as fakes  # noqa: E402
import docmap_mapper as mapper  # noqa: E402
import docmap_store as store  # noqa: E402
import document_access  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import test_document_access as access_tests  # noqa: E402

PAGES_TOOL = "read_questionnaire_pages"
CODEBOOK = [
    fakes.page("Q10 Region of residence", "1 Alpha", "2 Beta",
               "Q101 Sex of the person"),
    fakes.page("Q11 Urban or rural", "1 Urban", "2 Rural",
               "Q201 Worked for pay in the last 7 days"),
]


def answer() -> dict:
    blocks = [
        {"block_id": "Q10", "kind": "question", "agent": "GEO", "page": 1,
         "first_line": 1, "end_page": 1, "last_line": 3},
        {"block_id": "Q101", "kind": "question", "agent": "DEM", "page": 1,
         "first_line": 4, "end_page": 1, "last_line": 4},
        {"block_id": "Q11", "kind": "question", "agent": "GEO", "page": 2,
         "first_line": 1, "end_page": 2, "last_line": 3},
        {"block_id": "Q201", "kind": "question", "agent": "LS", "page": 2,
         "first_line": 4, "end_page": 2, "last_line": 4}]
    return {"documents": [{"file": "codebook.pdf", "summary": "The codebook.",
                           "blocks": blocks,
                           "sections": {"GEO": {"blocks": ["Q10", "Q11"]},
                                        "DEM": {"blocks": ["Q101"]},
                                        "LS": {"blocks": ["Q201"]}}}]}


def tools_of(runner) -> dict:
    return {tool["name"]: tool for tool in runner.tools}


# Added (2026-10-20, codebook tabs): a codebook in the long layout, where the
# name repeats on each value row, so no column holds names that do not
# repeat. Every name and label is invented.
HOUSEHOLD_TAB = [["variable", "label", "value", "value_label"],
                 ["urb", "Urban", 1, "Yes"], ["urb", "Urban", 2, "No"]]
PERSON_TAB = [["variable", "label", "value", "value_label"],
              ["emp", "Worked", 1, "Yes"], ["emp", "Worked", 2, "No"]]


def tabbed_workbook(path: Path, sheets=None) -> Path:
    """An invented workbook with one sheet for each (title, rows) pair."""
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    book.remove(book.active)
    for title, rows in sheets or (("Household", HOUSEHOLD_TAB), ("Person", PERSON_TAB)):
        sheet = book.create_sheet(title)
        for row in rows:
            sheet.append(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    return path


def word_file(path: Path, lines) -> Path:
    """An invented Word file with one paragraph for each line."""
    import docx  # noqa: PLC0415

    document = docx.Document()
    for line in lines:
        document.add_paragraph(line)
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(path)
    return path


# Added (2026-11-16, PDF and Word only): the invented names of the Excel
# codebook of test_document_access, as a Word codebook. A heading line comes
# first, then one line for each variable.
WORD_CODEBOOK = ["The codebook of the invented survey",
                 "reg  Invented region code",
                 *(f"fill{number}  Invented filler {number}" for number in range(8)),
                 "set  Invented settlement code"]
# A Word codebook in the long layout: the name repeats on each value line.
WORD_LONG_LAYOUT = ["urb  Urban  1  Yes", "urb  Urban  2  No",
                    "emp  Worked  1  Yes", "emp  Worked  2  No"]


class CodebookCase(access_tests.DocCase):
    def setUp(self):
        super().setUp()
        os.environ[session_limits.ATTACH_ENV] = "25"

    def no_questionnaire(self):
        (self.questionnaires / "labor.pdf").unlink()

    def codebook_pdf(self) -> Path:
        return fakes.write_pdf(self.technical / "codebook.pdf", CODEBOOK)

    def map_codebook(self, response=None) -> mapper.MapResult:
        plan = mapper.prepare(self.root, copy_from_siblings=False)
        self.assertEqual(["codebook.pdf"], [item.file for item in plan.to_map])
        adapter = fakes.scripted_adapter([answer() if response is None else response])
        result = mapper.run_map(plan, adapter)
        document_access.clear_cache()
        return result

    def fill(self, build, requests, find=None):
        runners: list = []
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=list(geo.GEO),
            find=find or {"questions": [], "shortlist": {
                "subnatid1": {"columns": ["Region"], "question_ids": []},
                "urban": {"columns": ["Urban_Rural"], "question_ids": []}}},
            batch_id="b1", runner_factory=access_tests.factory(runners, requests))
        return runners[0]


class TheDocumentSetTests(CodebookCase):
    def test_a_survey_with_no_questionnaire_holds_the_codebook_map(self):
        self.no_questionnaire()
        self.codebook_pdf()
        self.assertEqual(["codebook.pdf"], self.map_codebook().mapped)
        documents = self.documents(self.build(questionnaires=False))
        book = access_tests.technical_id(documents, "codebook.pdf")
        self.assertEqual([book], list(documents.block_maps))
        self.assertEqual([book], list(documents.codebook_maps))

    def test_a_survey_with_a_questionnaire_ignores_the_same_map(self):
        # The map was made while the survey had no questionnaire file. With
        # labor.pdf in the payload, the set holds no codebook map.
        self.codebook_pdf()
        moved = self.questionnaires / "labor.pdf"
        held = moved.read_bytes()
        moved.unlink()
        self.map_codebook()
        moved.write_bytes(held)
        documents = self.documents(self.build())
        self.assertEqual({}, documents.block_maps)
        self.assertEqual({}, documents.codebook_maps)
        # The untyped PDF is left out of the map list again, as before.
        self.assertEqual(["labor.pdf"],
                         [item.file for item in mapper.documents_to_map(self.root)])


class TheFindTests(CodebookCase):
    def test_the_find_reads_a_codebook_block(self):
        self.no_questionnaire()
        self.codebook_pdf()
        self.map_codebook()
        build = self.build(questionnaires=False)
        book = access_tests.technical_id(self.documents(build), "codebook.pdf")
        find, runners = self.run_find(build, [
            [("read_blocks", {"document_id": book, "block_ids": ["Q10", "Q11"]})],
            [(qx.FIND_TOOL, geo.good_find(book))]])
        runner = runners[0]
        tools = tools_of(runner)
        self.assertIn("read_blocks", tools)
        self.assertIn("The block id is the variable name", tools["read_blocks"]["description"])
        self.assertIn(PAGES_TOOL, tools)
        reply = runner.replies[0][0]
        self.assertEqual(["Q10", "Q11"], [row["block_id"] for row in reply])
        self.assertIn("Q10 Region of residence", reply[0]["text"])
        opening = json.loads(runner.texts[0])
        entry = opening["document_map"]["documents"][0]
        self.assertEqual((book, ["Q10", "Q11"]), (entry["document_id"], entry["blocks"]))
        self.assertIn("variable names as block ids", entry["codebook"])
        self.assertIsNotNone(find)

    def test_the_find_gets_no_map_of_an_excel_codebook(self):
        # CHANGED (2026-11-16, PDF and Word only): this test proved the tab
        # map of a workbook with no variable column. The tab map is gone,
        # and an Excel codebook gets no map: no block tool and no map entry.
        self.no_questionnaire()
        tabbed_workbook(self.technical / "codes.xlsx")
        plan = mapper.prepare(self.root, copy_from_siblings=False)
        self.assertEqual(([], []), (plan.documents, plan.coded))
        document_access.clear_cache()
        build = self.build(questionnaires=False)
        documents = self.documents(build)
        access_tests.technical_id(documents, "codes.xlsx")
        self.assertEqual({}, documents.block_maps)
        # The invented tabs print no question, so the find names columns only.
        found = {"questions": [], "shortlist": {
            "subnatid1": {"columns": ["Region"], "question_ids": []},
            "urban": {"columns": ["Urban_Rural"], "question_ids": []}}}
        _find, runners = self.run_find(build, [[(qx.FIND_TOOL, found)]])
        runner = runners[0]
        self.assertNotIn("read_blocks", tools_of(runner))
        self.assertNotIn("document_map", runner.texts[0])

    def test_with_no_map_the_find_keeps_the_page_tools_only(self):
        # A declined yes: the outline is saved, no map, no call.
        self.no_questionnaire()
        self.codebook_pdf()
        plan = mapper.prepare(self.root, copy_from_siblings=False)
        self.assertEqual(store.OUTLINE_ONLY,
                         store.load(plan.folder, plan.documents[0].sha256)["status"])
        document_access.clear_cache()
        build = self.build(questionnaires=False)
        book = access_tests.technical_id(self.documents(build), "codebook.pdf")
        _find, runners = self.run_find(build, [
            [(PAGES_TOOL, {"document_id": book, "pages": [1, 2]})],
            [(qx.FIND_TOOL, geo.good_find(book))]])
        tools = tools_of(runners[0])
        self.assertNotIn("read_blocks", tools)
        self.assertIn(PAGES_TOOL, tools)
        self.assertNotIn("document_map", runners[0].texts[0])


class TheFillTests(CodebookCase):
    def test_the_fill_reads_a_codebook_block(self):
        self.no_questionnaire()
        self.codebook_pdf()
        self.map_codebook()
        build = self.build(questionnaires=False)
        book = access_tests.technical_id(self.documents(build), "codebook.pdf")
        runner = self.fill(build, [[("read_blocks", {"document_id": book,
                                                     "block_ids": ["q11"]})]])
        tools = tools_of(runner)
        self.assertEqual([book], tools["read_blocks"]["input_schema"]["properties"]
                         ["document_id"]["enum"])
        self.assertIn(PAGES_TOOL, tools)
        reply = runner.replies[0][0]
        self.assertEqual("Q11", reply[0]["block_id"])
        self.assertIn("Q11 Urban or rural", reply[0]["text"])

    def test_the_fill_reads_an_excel_codebook_with_the_file_tool(self):
        # CHANGED (2026-11-16, PDF and Word only): this test read one tab
        # block of a workbook. The tab map is gone, and an Excel codebook
        # gets no map. The workbook stays with the agents, and the fill
        # reads it with the file tool.
        self.no_questionnaire()
        tabbed_workbook(self.technical / "codes.xlsx")
        self.technical_workbook()
        build = self.build(questionnaires=False)
        documents = self.documents(build)
        book = access_tests.technical_id(documents, "codes.xlsx")
        access_tests.technical_id(documents, "codebook.xlsx")
        self.assertEqual({}, documents.codebook_maps)
        runner = self.fill(build, [[("read_questionnaire_file",
                                     {"document_id": book})]])
        tools = tools_of(runner)
        self.assertIn("read_questionnaire_file", tools)
        self.assertNotIn("read_blocks", tools)
        self.assertIn("A: emp | B: Worked", json.dumps(runner.replies[0][0]))

    def test_a_fill_with_a_questionnaire_has_no_block_tool(self):
        # The same stored codebook map, and labor.pdf in the payload: the
        # fill keeps its tools of before.
        self.codebook_pdf()
        moved = self.questionnaires / "labor.pdf"
        held = moved.read_bytes()
        moved.unlink()
        self.map_codebook()
        moved.write_bytes(held)
        runner = self.fill(self.build(), [access_tests.PROFILES], find=geo.good_find())
        self.assertNotIn("read_blocks", tools_of(runner))
        self.assertIn(PAGES_TOOL, tools_of(runner))

    def test_the_fill_reads_the_free_block_of_a_word_codebook(self):
        # CHANGED (2026-11-16, PDF and Word only): this test used an Excel
        # codebook. Only a Word file gets the free blocks now.
        self.no_questionnaire()
        word_file(self.technical / "codebook.docx", WORD_CODEBOOK)
        build = self.build(questionnaires=False)
        documents = self.documents(build)
        book = access_tests.technical_id(documents, "codebook.docx")
        self.assertEqual([book], list(documents.codebook_maps))
        # No model call made this map, and no file of the store holds it.
        self.assertFalse(store.folder_for(self.root).exists())
        runner = self.fill(build, [[("read_blocks", {"document_id": book,
                                                     "block_ids": ["REG", "nothing"]})]])
        reply = runner.replies[0][0]
        self.assertEqual(["reg", "nothing"], [row["block_id"] for row in reply])
        self.assertIn("reg Invented region code", reply[0]["text"])
        self.assertTrue(reply[0]["note"].startswith("rows 1-5 of 11"))
        self.assertEqual("not in the map", reply[1]["note"])
        provider = runner.dispatch.__self__.questionnaire_tools
        self.assertTrue(provider.seen_in_file(book, "Invented region code"))
        # A second read of the same block gives no text again.
        again = provider.read_blocks({"document_id": book, "block_ids": ["reg"]})
        self.assertFalse(again.fresh)


class ThePlanPageTests(CodebookCase):
    def page(self) -> list[str]:
        lines: list[str] = []
        page = plan_page.PlanPage.__new__(plan_page.PlanPage)
        page.screen = plan_page.Screen(say=lines.append)
        page.tasks = mock.Mock(survey=self.root)
        page.confirmation_only = False
        page.questionnaires()
        return lines

    def test_a_mapped_codebook_and_a_free_one_are_named(self):
        # CHANGED (2026-11-16, PDF and Word only): the free codebook was an
        # Excel file. It is a Word file now. The Excel file gets no row.
        self.no_questionnaire()
        self.codebook_pdf()
        self.map_codebook()
        word_file(self.technical / "codebook.docx", WORD_CODEBOOK)
        self.technical_workbook()
        lines = self.page()
        self.assertIn("No questionnaire file. The agents can read 3 files in "
                      "Doc/Technical.", lines)
        self.assertIn(plan_page.CODEBOOK_LEAD, lines)
        self.assertIn("codebook.pdf   2 pages   by variable   4 mapped", lines)
        self.assertIn("codebook.docx  by variable   10 mapped", lines)
        self.assertNotIn("codebook.xlsx", " ".join(lines))

    def snapshot(self) -> dict[str, int]:
        return {str(path): path.stat().st_mtime_ns for path in self.root.rglob("*")}

    def test_a_codebook_with_no_map_says_so_with_the_command(self):
        self.no_questionnaire()
        self.codebook_pdf()
        self.technical_workbook()
        before = self.snapshot()
        lines = self.page()
        # The plan page writes no file before the yes.
        self.assertEqual(before, self.snapshot())
        self.assertIn("⚑ codebook.pdf  no map: the agents read whole pages", lines)
        self.assertTrue(any(line.strip().startswith(
            "map it: python Codes\\docmap\\docmap.py") for line in lines))

    def test_a_failed_map_is_named(self):
        self.no_questionnaire()
        self.codebook_pdf()
        self.map_codebook("not JSON")
        self.assertIn("⚑ codebook.pdf  map failed: the agents read whole pages",
                      self.page())

    def test_a_codebook_with_no_variable_column_is_flagged(self):
        # Added (2026-10-20, codebook tabs), ISSUES.md issue 5: the row is a
        # flag, and the flag of the map record is the dim line under it.
        # CHANGED (2026-11-16, PDF and Word only): the codebook is a Word
        # file. The workbook with tabs gets no row, so the "by tab" row and
        # its flag are gone with the tab map.
        self.no_questionnaire()
        word_file(self.technical / "codes.docx", WORD_LONG_LAYOUT)
        tabbed_workbook(self.technical / "codes.xlsx")
        lines = self.page()
        self.assertIn("⚑ codes.docx  no variable list found", lines)
        self.assertIn("This codebook has no variable column that code can read. "
                      "The agents read the whole file.",
                      " ".join(line.strip() for line in lines))
        self.assertNotIn("codes.xlsx", " ".join(lines))
        self.assertNotIn("by tab", " ".join(lines))
        # The other direction: a codebook with a variable column has no flag.
        (self.technical / "codes.docx").unlink()
        word_file(self.technical / "codebook.docx", WORD_CODEBOOK)
        document_access.clear_cache()
        lines = self.page()
        self.assertIn("codebook.docx  by variable   10 mapped", lines)
        self.assertNotIn("no variable column", " ".join(lines))
        self.assertFalse([line for line in lines if line.startswith("⚑")])

    def test_a_file_that_the_doc_map_line_names_has_one_plain_row(self):
        # Added (2026-10-20, one doc map row), ISSUES.md issue 12: the doc
        # map line of the page names the paid map of the file, so its row
        # has no 'no map' or 'map failed' text and no 'map it' line.
        self.no_questionnaire()
        self.codebook_pdf()
        sha = mapper.documents_to_map(self.root, save=False)[0].sha256
        for failed in (False, True):
            with self.subTest(failed=failed):
                if failed:
                    self.map_codebook("not JSON")
                rows = document_access.codebook_rows(self.root,
                                                     named=frozenset({sha}))
                self.assertEqual([("codebook.pdf", "2 pages", False, ())],
                                 [(row.name, row.detail, row.flag, row.notes)
                                  for row in rows])
                # The other direction: a file that the line does not name
                # keeps its flag row.
                rows = document_access.codebook_rows(self.root)
                self.assertEqual(["⚑ codebook.pdf"], [row.name for row in rows])
                self.assertTrue(rows[0].flag)

    def test_a_file_that_does_not_read_is_named(self):
        self.no_questionnaire()
        self.codebook_pdf()
        locked = fakes.write_pdf(self.technical / "locked.pdf", CODEBOOK[:1])
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o644)
        lines = self.page()
        self.assertIn("⚑ locked.pdf    could not be read", lines)
        self.assertNotIn(document_access.ONLINE_ONLY_LINE, " ".join(lines))
        # On Windows, the attributes of an online-only file add the line.
        real = os.stat

        def stat(path, *args, **kwargs):
            if Path(path).name == "locked.pdf":
                return SimpleNamespace(st_file_attributes=0x400000)
            return real(path, *args, **kwargs)

        with mock.patch.object(document_access, "_file_stat", side_effect=stat):
            lines = self.page()
        self.assertIn("⚑ locked.pdf    could not be read", lines)
        self.assertIn(document_access.ONLINE_ONLY_LINE, " ".join(
            line.strip() for line in lines))

    def test_an_error_in_a_check_names_the_file_and_the_page_goes_on(self):
        self.no_questionnaire()
        self.codebook_pdf()
        with mock.patch.object(document_access, "reading_info",
                               side_effect=RuntimeError("invented")):
            lines = self.page()
        self.assertIn("⚑ codebook.pdf  could not be read", lines)

    def test_the_online_only_attributes(self):
        for attributes, expected in ((0x400000, True), (0x1000, True),
                                     (0x400000 | 0x20, True), (0x20, False),
                                     (0, False), (None, False)):
            with self.subTest(attributes=attributes):
                found = (SimpleNamespace() if attributes is None
                         else SimpleNamespace(st_file_attributes=attributes))
                with mock.patch.object(document_access, "_file_stat",
                                       return_value=found):
                    self.assertEqual(expected, document_access.online_only(Path("x.pdf")))

    def test_a_survey_with_a_questionnaire_shows_the_page_of_before(self):
        # The page of origin/harmonization-2 (9146cf39) for labor.pdf and two
        # Doc/Technical files. The codebook rows never run.
        self.codebook_pdf()
        self.technical_workbook()
        with mock.patch.object(document_access, "codebook_rows",
                               side_effect=AssertionError("codebook rows")):
            lines = self.page()
        self.assertEqual([
            "",
            "-- the questionnaires that each find attaches ----------------------",
            "labor.pdf      2 pages",
            "Doc/Technical  2 files, read when an agent asks",
        ], lines)


if __name__ == "__main__":
    unittest.main()
