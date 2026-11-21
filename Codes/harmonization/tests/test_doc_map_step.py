"""The document map before the first find of a harmonization run.

Added (2026-10-17, doc map before the find). Owner, 2026-10-17: "ok so
before the fill agent starts, it should check if there is a doc map and if
not it runs". Every survey, file, variable and count here is invented. The
paid map uses the scripted adapter of Codes/docmap/tests/docmap_fakes.py,
and the find and the fill use the scripted runner of test_section_run, so
no model call and no network call happens. Both directions are tested:

* a survey with a PDF codebook and no map: the plan page names the paid map,
  and after the yes the map runs before the first find, and the find reads
  a codebook block; with no step (the run of the base) the run goes to the
  find with no map;
* a map that exists runs no map call; a questionnaire with its map runs no
  map call, and the same questionnaire with no map gets the paid line;
* a Word codebook gets the free map and the free line; an Excel codebook
  gets no map and no line (CHANGED 2026-11-16, owner rule: the doc map runs
  only for PDF and Word files); with no model connection the paid map is
  skipped with one line and the free maps are still made;
* a failing map gives one flag line and the find reads whole pages; a file
  that cannot be read is named, with the OneDrive line; a Ctrl-C in the map
  stops the run before the find;
* the plan-only page shows the line and runs nothing; a declined page runs
  nothing and writes no file;
* a stop at the start check makes no map, and main() gives the live step;
* the numbered list (CHANGED 2026-11-16, owner change: "i want to select
  from the list of proposed codebooks and questionnaire what to create a doc
  map out of, so like i say 1 2... etc"): the plan page shows one numbered
  row for each PDF of the paid map, and the run asks for the numbers after
  the yes of the page. "1 2" maps only those two, "all" maps each, Enter and
  the end of input map nothing and keep the free outlines, the next run
  offers the documents that were not chosen, and a wrong number asks again
  and maps nothing. A direct call of page_lines (the evaluation run) keeps
  the rule of before: the run maps each file that the lines named.
"""
from __future__ import annotations

import functools
import json
import os
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "docmap", HERE.parents[1] / "docmap" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_log  # noqa: E402
import doc_map_step  # noqa: E402
import docmap_blocks as blocks  # noqa: E402
import docmap_fakes as fakes  # noqa: E402
import docmap_mapper as mapper  # noqa: E402
import docmap_store as store  # noqa: E402
import document_access  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import harmonize  # noqa: E402
import plan_page  # noqa: E402
import runlog  # noqa: E402
import questionnaire_set as qset  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
import test_section_run as section_tests  # noqa: E402

PAGES_TOOL = "read_questionnaire_pages"
CODEBOOK = [
    fakes.page("Q10 Region of residence", "1 Alpha", "2 Beta",
               "Q101 Sex of the person"),
    fakes.page("Q11 Urban or rural", "1 Urban", "2 Rural",
               "Q201 Worked for pay in the last 7 days"),
]
# Long pages: with a low GLD_HEAVY_PAGE_TOKENS, the questionnaire is read
# by question (docmap_blocks.decide).
DENSE = [text + "\n" + "\n".join([fakes.FILLER[:120]] * 40) for text in CODEBOOK]
ROWS = [["Variable", "Label"], ["reg", "Invented region code"],
        ["set", "Invented settlement code"], ["age", "Invented age in years"],
        ["sex", "Invented sex code"]]


def answer(file: str = "codebook.pdf") -> dict:
    """A scripted map answer: four variable blocks on two pages."""
    found = [
        {"block_id": "Q10", "kind": "question", "agent": "GEO", "page": 1,
         "first_line": 1, "end_page": 1, "last_line": 3},
        {"block_id": "Q101", "kind": "question", "agent": "DEM", "page": 1,
         "first_line": 4, "end_page": 1, "last_line": 4},
        {"block_id": "Q11", "kind": "question", "agent": "GEO", "page": 2,
         "first_line": 1, "end_page": 2, "last_line": 3},
        {"block_id": "Q201", "kind": "question", "agent": "LS", "page": 2,
         "first_line": 4, "end_page": 2, "last_line": 4}]
    return {"documents": [{"file": file, "summary": "The document.",
                           "blocks": found,
                           "sections": {"GEO": {"blocks": ["Q10", "Q11"]},
                                        "DEM": {"blocks": ["Q101"]},
                                        "LS": {"blocks": ["Q201"]}}}]}


def write_xlsx(path: Path, rows) -> Path:
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Codes"
    for row in rows:
        sheet.append(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    return path


def write_docx(path: Path, lines) -> Path:
    """An invented Word file with one paragraph for each line."""
    import docx  # noqa: PLC0415

    document = docx.Document()
    for line in lines:
        document.add_paragraph(line)
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(path)
    return path


# Added (2026-11-16, PDF and Word only): the invented names of ROWS as a
# Word codebook, with a heading line first.
WORD_ROWS = ["The codebook of the invented survey",
             *(f"{row[0]}  {row[1]}" for row in ROWS[1:])]


def refusing(limit):
    raise AssertionError("the step built a map adapter")


class Recorder:
    """A scripted map adapter that records its build and each call in
    ``events``."""

    def __init__(self, events: list, answers):
        self.events = events
        self.answers = answers
        self.limits: list[int] = []

    def __call__(self, limit: int):
        self.limits.append(limit)
        self.events.append("adapter")
        adapter = fakes.scripted_adapter(list(self.answers), limit=limit)
        sent = adapter.classify

        def classify(packet):
            self.events.append("map call")
            return sent(packet)

        adapter.classify = classify
        return adapter


def snapshot(root: Path) -> dict[str, int]:
    return {str(path): path.stat().st_mtime_ns for path in root.rglob("*")}


class Settings(unittest.TestCase):
    def setUp(self):
        environment = mock.patch.dict(os.environ, {
            session_limits.ATTACH_ENV: "25", "GLD_HEAVY_PAGE_TOKENS": "1500"})
        environment.start()
        self.addCleanup(environment.stop)
        document_access.clear_cache()
        self.addCleanup(document_access.clear_cache)


# ---------------------------------------------------------------------------
# the run: the GEO section from the plan page to the first card
# ---------------------------------------------------------------------------


class RunCase(Settings):
    """The invented GEO survey of the section run tests, with no
    questionnaire file and a PDF codebook in Doc/Technical."""

    def setUp(self):
        super().setUp()
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant(
            extra_columns={"Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1]},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                "Urban_Rural": {1: "Urban", 2: "Rural"}})
        self.survey = self.case.survey.resolve()
        for pdf in (self.case.master / "Doc" / "Questionnaires").glob("*.pdf"):
            pdf.unlink()
        self.technical = self.case.master / "Doc" / "Technical"
        self.codebook = fakes.write_pdf(self.technical / "codebook.pdf", CODEBOOK)
        qset._TEXTS.clear()
        self.events: list = []
        self.tools: list[list[str]] = []

    def step(self, answers=None, *, backend="wb_gateway") -> doc_map_step.Step:
        self.recorder = Recorder(self.events, [answer()] if answers is None else answers)
        return doc_map_step.Step(backend=lambda: backend, adapter=self.recorder)

    def find_calls(self, read_blocks: bool):
        def calls(opening):
            self.events.append("find")
            book = next(item["document_id"] for item in opening["documents"]
                        if item["file"] == "codebook.pdf")
            first = (("read_blocks", {"document_id": book, "block_ids": ["Q10", "Q11"]})
                     if read_blocks else (PAGES_TOOL, {"document_id": book, "pages": [1, 2]}))
            return [first, ("submit_section_find", geo.good_find(book))]
        return calls

    def run_geo(self, step, *answers, read_blocks=True, plan_only=False):
        self.script = section_tests.Script()
        self.script.find_calls = self.find_calls(read_blocks)

        def factory(provider, system, tools, dispatch, *, observer=None):
            self.tools.append([tool["name"] for tool in tools])
            return self.script.factory(provider, system, tools, dispatch,
                                       observer=observer)

        held = list(answers)
        lines: list[str] = []

        def ask(prompt):
            reply = held.pop(0) if held else None
            lines.append(prompt + ("" if reply is None else reply))
            return reply

        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=factory):
            if plan_only:
                code = harmonize.run(
                    self.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                    say=lines.append, after_confirmation=None,
                    proposal_only=True, confirmation_only=True,
                    whole_run=True, doc_map=step)
            else:
                code = harmonize.run(
                    self.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                    say=lines.append,
                    after_confirmation=functools.partial(
                        harmonize.continue_with_section, section="GEO"),
                    section="GEO", doc_map=step)
        return code, lines

    def yes(self, *map_answers):
        """The yes of the page, the benchmark answer, then the answers of
        the doc map list (CHANGED 2026-11-16, the numbered list)."""
        return ("yes", *section_tests.benchmark_answers(self.survey), *map_answers)

    def held_map(self):
        sha = mapper.documents_to_map(self.survey)[0].sha256
        return store.load(store.folder_for(self.survey), sha)

    def find_reply(self):
        return self.script.sessions[0]["replies"][0]

    def find_opening(self):
        return self.script.sessions[0]["opening"]

    def prompt_index(self, lines):
        return next(index for index, line in enumerate(lines)
                    if line.startswith("Type yes to build the GEO payload"))


class TheRunTests(RunCase):
    # CHANGED (2026-11-16, the numbered list of the doc map): the page line
    # was "Doc map: codebook.pdf has no map yet. The run makes it first, 1
    # call at most (billable)." The yes of the page covered the map. Now the
    # line says that the person chooses after the yes, and the numbered row
    # of the file follows it. Reason: the owner change of 2026-11-16.
    PAID = ("Doc map: this document has no map yet. After yes, you choose if "
            "the run maps it first (billable):")
    CHOICE = "Type all, numbers like 1-3,7, or press Enter to skip: "

    def test_the_map_runs_after_the_yes_and_before_the_first_find(self):
        # CHANGED (2026-11-16, the numbered list of the doc map): the run
        # gets the answer "1" after the yes of the page. Before, the yes of
        # the page was the only answer of the map.
        code, lines = self.run_geo(self.step(), *self.yes("1"))
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        # The page names the paid map above its prompt, with the numbered
        # row of the file under the line.
        self.assertLess(lines.index(self.PAID), self.prompt_index(lines))
        row = lines.index(self.PAID) + 2
        self.assertTrue(lines[row].startswith("  1  codebook.pdf"), text)
        self.assertEqual(2, sum(1 for line in lines
                                if line.startswith("  1  codebook.pdf")))
        # The question comes after the yes of the page.
        self.assertLess(self.prompt_index(lines), lines.index(self.CHOICE + "1"))
        # The order of events: the adapter, the one map call, then the find.
        self.assertEqual(["adapter", "map call", "find"], self.events)
        self.assertEqual([2], self.recorder.limits)
        run = lines.index("Doc map: the run maps codebook.pdf now, 1 call at "
                          "most (billable).")
        self.assertLess(self.prompt_index(lines), run)
        self.assertIn("ok    codebook.pdf   4 variables mapped", lines)
        self.assertEqual(store.MAPPED, self.held_map()["status"])
        # The find of the same run reads a codebook block.
        self.assertIn("read_blocks", self.tools[0])
        entry = self.find_opening()["document_map"]["documents"][0]
        self.assertEqual(["Q10", "Q11"], entry["blocks"])
        reply = self.find_reply()
        self.assertEqual(["Q10", "Q11"], [row["block_id"] for row in reply])
        self.assertIn("Q10 Region of residence", reply[0]["text"])
        # The yes of the page is the consent, in the start log.
        log = card_log.harmonization_root(self.survey) / "start_log.jsonl"
        consent = [item for item in runlog.read_entries(log)
                   if item["kind"] == "consent"]
        self.assertEqual(1, len(consent))
        self.assertEqual("billable model calls: document map", consent[0]["question"])
        # CHANGED (2026-11-16, the numbered list of the doc map): the answer
        # was "yes", given by the yes of the plan page. Now it is the typed
        # number. Reason: the owner change of 2026-11-16.
        self.assertEqual(("1", ["codebook.pdf"], doc_map_step.CONSENT_GIVEN),
                         (consent[0]["answer"], consent[0]["files"],
                          consent[0]["given"]))
        # The step of the command does not outlive the command.
        self.assertIsNone(harmonize._DOC_MAP)

    def test_with_no_step_the_run_goes_to_the_find_with_no_map(self):
        # The run of the base: no map step, so the find reads whole pages.
        code, lines = self.run_geo(None, *self.yes(), read_blocks=False)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertNotIn("Doc map:", text)
        self.assertEqual(["find"], self.events)
        self.assertIsNone(self.held_map())
        self.assertNotIn("read_blocks", self.tools[0])
        self.assertNotIn("document_map", self.find_opening())
        self.assertIn("Q10 Region of residence", json.dumps(self.find_reply()))

    def test_a_map_that_exists_runs_no_map_call(self):
        plan = mapper.prepare(self.survey, copy_from_siblings=False)
        mapper.run_map(plan, fakes.scripted_adapter([answer()]))
        document_access.clear_cache()
        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=refusing)
        code, lines = self.run_geo(step, *self.yes())
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertNotIn("Doc map:", text)
        self.assertEqual(["find"], self.events)
        self.assertIn("read_blocks", self.tools[0])

    def test_a_failing_map_gives_one_flag_line_and_the_find_reads_whole_pages(self):
        code, lines = self.run_geo(self.step(["not JSON"]), *self.yes("1"),
                                   read_blocks=False)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        failed = [line for line in lines if line.startswith("flag  Doc map:")]
        self.assertEqual(["flag  Doc map: codebook.pdf has no map: the model "
                          "answer could not be used. The agents read whole "
                          "pages."], failed)
        self.assertEqual(["adapter", "map call", "find"], self.events)
        self.assertNotIn("read_blocks", self.tools[0])
        self.assertIn(PAGES_TOOL, self.tools[0])
        self.assertNotIn("document_map", self.find_opening())
        self.assertIn("Q10 Region of residence", json.dumps(self.find_reply()))

    def test_an_error_of_the_step_names_the_file_and_the_run_goes_on(self):
        def broken(limit):
            raise RuntimeError("invented")

        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=broken)
        code, lines = self.run_geo(step, *self.yes("1"), read_blocks=False)
        self.assertEqual(2, code, "\n".join(lines))
        self.assertIn("flag  Doc map: codebook.pdf has no map: the map step failed "
                      "(RuntimeError). The agents read whole pages.", lines)
        self.assertEqual(["find"], self.events)

    def test_a_ctrl_c_in_the_map_stops_the_run_with_no_find(self):
        def stopped(limit):
            raise KeyboardInterrupt

        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=stopped)
        code, lines = self.run_geo(step, *self.yes("1"))
        self.assertEqual(harmonize.INTERRUPTED, code)
        self.assertIn("flag  " + harmonize.INTERRUPTED_AFTER_CONFIRMATION, lines)
        self.assertEqual([], self.events)
        self.assertIsNone(harmonize._DOC_MAP)

    def test_with_no_backend_the_paid_map_is_skipped_with_one_line(self):
        # CHANGED (2026-11-16, PDF and Word only): the free map comes from a
        # Word codebook. The Excel codebook beside it gets no map and no line.
        write_docx(self.technical / "codes.docx", WORD_ROWS)
        write_xlsx(self.technical / "codes.xlsx", ROWS)
        code, lines = self.run_geo(self.step(backend=None), *self.yes(),
                                   read_blocks=False)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        # The page has no paid line, and it names the free map.
        self.assertNotIn(self.PAID, lines)
        self.assertIn("Doc map: the run makes the map of codes.docx first. It "
                      "is free.", lines)
        self.assertNotIn("map of codes.xlsx", text)
        skipped = [line for line in lines if "no model connection" in line]
        self.assertEqual(["flag  Doc map: there is no model connection, so the "
                          "run makes no paid map of codebook.pdf. The agents "
                          "read whole pages."], skipped)
        self.assertEqual(["find"], self.events)
        # The free map is made; the PDF keeps its free outline only.
        held = {item.file: store.load(store.folder_for(self.survey), item.sha256)
                for item in mapper.documents_to_map(self.survey)}
        self.assertEqual(store.MAPPED, held["codes.docx"]["status"])
        self.assertEqual(blocks.CODEBOOK_ROWS, held["codes.docx"]["reading"]["reason"])
        self.assertEqual(store.OUTLINE_ONLY, held["codebook.pdf"]["status"])
        self.assertNotIn("codes.xlsx", held)

    def test_a_declined_page_runs_nothing_and_writes_no_file(self):
        before = snapshot(self.survey)
        with mock.patch.object(harmonize, "open_agent") as agent:
            code, lines = self.run_geo(self.step(), "no", None)
        self.assertEqual(0, code)
        agent.assert_called_once()
        # The page showed the line twice: before and after the agent.
        self.assertEqual(2, lines.count(self.PAID))
        self.assertEqual([], self.events)
        self.assertEqual(before, snapshot(self.survey))

    def test_the_plan_only_page_shows_the_line_and_runs_nothing(self):
        code, lines = self.run_geo(self.step(), "yes", plan_only=True)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertIn(self.PAID, lines)
        # CHANGED (2026-11-16, the numbered list of the doc map): the page
        # shows the numbered row too, and it asks for no number.
        self.assertTrue(any(line.startswith("  1  codebook.pdf") for line in lines))
        self.assertFalse([line for line in lines if line.startswith(self.CHOICE)])
        self.assertEqual([], self.events)
        self.assertFalse(store.folder_for(self.survey).exists())
        self.assertEqual([], self.tools)

    def test_the_page_names_a_file_that_the_run_maps_in_one_line(self):
        # Added (2026-10-20, one doc map row), ISSUES.md issue 12: the page
        # had the old rows "no map: the agents read whole pages" and "map
        # it: ..." above the doc map line of the same file.
        code, lines = self.run_geo(self.step(), "yes", plan_only=True)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertIn(self.PAID, lines)
        self.assertIn("codebook.pdf  2 pages", lines)
        self.assertFalse([line for line in lines
                          if "no map:" in line or "map it:" in line])
        # The other direction: with no model connection the run makes no
        # paid map, so the page keeps the old rows and has no doc map line.
        code, lines = self.run_geo(self.step(backend=None), "yes", plan_only=True)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertNotIn(self.PAID, lines)
        self.assertIn("⚑ codebook.pdf  no map: the agents read whole pages", lines)
        self.assertTrue(any(line.strip().startswith("map it: python Codes")
                            for line in lines))

    def test_a_file_the_page_did_not_name_gets_no_paid_map(self):
        # A codebook that comes after the page showed: the yes did not
        # cover it, so the run makes no paid call.
        step = self.step()
        step.named = frozenset()
        survey = self.survey
        doc_map_step.before_finds(survey, plan_page.Screen(say=self.events.append), step)
        self.assertIn("flag  Doc map: the plan page did not name codebook.pdf, "
                      "so the run makes no paid map now. The agents read whole "
                      "pages.", self.events)
        self.assertNotIn("adapter", self.events)


# ---------------------------------------------------------------------------
# the step on its own: other documents
# ---------------------------------------------------------------------------


class StepCase(Settings):
    def run_step(self, survey, step):
        lines: list[str] = []
        page = doc_map_step.page_lines(survey, step)
        doc_map_step.before_finds(survey, plan_page.Screen(say=lines.append), step)
        return [text for text, _paid in page], lines


class TheDocumentTests(StepCase):
    def test_a_workbook_with_tabs_gets_no_map_and_no_line(self):
        # CHANGED (2026-11-16, PDF and Word only): this test proved the free
        # tab map of a workbook with no variable column. The tab map is gone.
        # An Excel file gets no map, so the run makes nothing and says
        # nothing. Every row is invented.
        survey = fakes.make_survey(Path(self.enterContext(_temporary())))
        technical = survey / "TST_2024_LFS_V01_M" / "Doc" / "Technical"
        import openpyxl  # noqa: PLC0415

        book = openpyxl.Workbook()
        book.remove(book.active)
        for title, rows in (("Household", [["variable", "value_label"],
                                           ["urb", "Yes"], ["urb", "No"]]),
                            ("Person", [["variable", "value_label"],
                                        ["emp", "Yes"], ["emp", "No"]])):
            sheet = book.create_sheet(title)
            for row in rows:
                sheet.append(row)
        technical.mkdir(parents=True, exist_ok=True)
        book.save(technical / "codes.xlsx")
        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=refusing)
        self.assertEqual(([], []), self.run_step(survey, step))
        self.assertFalse(store.folder_for(survey).exists())

    def test_a_word_file_with_no_variable_column_saves_its_flag(self):
        # Added (2026-11-16, PDF and Word only): a Word codebook keeps the
        # flag of a file with no variable column, and it gets no block. The
        # run shows no line for it, as before the rule. The plan page shows
        # the flag (test_codebook_access).
        survey = fakes.make_survey(Path(self.enterContext(_temporary())))
        technical = survey / "TST_2024_LFS_V01_M" / "Doc" / "Technical"
        write_docx(technical / "codes.docx", ["urb  Urban  1  Yes", "urb  Urban  2  No",
                                              "emp  Worked  1  Yes", "emp  Worked  2  No"])
        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=refusing)
        page, lines = self.run_step(survey, step)
        # The page names only a free map with blocks, so it names no file.
        self.assertEqual(([], []), (page, lines))
        held = store.load(store.folder_for(survey),
                          mapper.documents_to_map(survey)[0].sha256)
        self.assertEqual(store.OUTLINE_ONLY, held["status"])
        self.assertNotIn("blocks", held)
        self.assertEqual(blocks.NO_COLUMN_WHOLE, blocks.no_column_flag(held))
        # The other direction: the record is saved, so the next run makes
        # nothing and says nothing.
        self.assertEqual(([], []), self.run_step(survey, step))

    def test_a_word_codebook_gets_the_free_map_and_the_free_line(self):
        # CHANGED (2026-11-16, PDF and Word only): this test used an Excel
        # codebook. Only a Word file gets the free map now.
        survey = fakes.make_survey(Path(self.enterContext(_temporary())))
        technical = survey / "TST_2024_LFS_V01_M" / "Doc" / "Technical"
        write_docx(technical / "codes.docx", WORD_ROWS)
        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=refusing)
        page, lines = self.run_step(survey, step)
        self.assertEqual(["Doc map: the run makes the map of codes.docx first. "
                          "It is free."], page)
        self.assertIn("ok    codes.docx   4 variables mapped for free", lines)
        held = store.load(store.folder_for(survey),
                          mapper.documents_to_map(survey)[0].sha256)
        self.assertEqual(store.MAPPED, held["status"])
        # The other direction: the map is valid now, so the next run makes
        # nothing and says nothing.
        page, lines = self.run_step(survey, step)
        self.assertEqual(([], []), (page, lines))

    def test_an_excel_csv_or_text_codebook_gets_no_map_and_no_line(self):
        # Added (2026-11-16, PDF and Word only). Owner rule: the doc map runs
        # only for PDF and Word files. Each file holds a variable list.
        survey = fakes.make_survey(Path(self.enterContext(_temporary())))
        technical = survey / "TST_2024_LFS_V01_M" / "Doc" / "Technical"
        write_xlsx(technical / "codes.xlsx", ROWS)
        (technical / "codes.csv").write_text(
            "".join(f"{row[0]},{row[1]}\n" for row in ROWS), encoding="utf-8")
        (technical / "codes.txt").write_text(
            "".join(f"{line}\n" for line in WORD_ROWS), encoding="utf-8")
        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=refusing)
        self.assertEqual(([], []), self.run_step(survey, step))
        self.assertFalse(store.folder_for(survey).exists())
        # A file that does not open is not named either: it has no map.
        locked = technical / "codes.xlsx"
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o644)
        self.assertEqual([], doc_map_step.unread_files(survey))

    def test_a_questionnaire_with_its_map_runs_no_map_call(self):
        survey = fakes.make_survey(Path(self.enterContext(_temporary())),
                                   questionnaires={"labor.pdf": DENSE})
        # A low threshold makes the invented pages dense, so the
        # questionnaire is read by question and needs a paid map.
        os.environ["GLD_HEAVY_PAGE_TOKENS"] = "10"
        events: list = []
        step = doc_map_step.Step(backend=lambda: "wb_gateway",
                                 adapter=Recorder(events, [answer("labor.pdf")]))
        # With no map, the page names the paid map of the questionnaire.
        page = [text for text, _ in doc_map_step.page_lines(survey, step)]
        self.assertEqual(["Doc map: labor.pdf has no map yet. The run makes it "
                          "first, 1 call at most (billable)."], page)
        doc_map_step.before_finds(survey, plan_page.Screen(say=events.append), step)
        self.assertEqual(["adapter", "map call"],
                         [item for item in events if item in ("adapter", "map call")])
        held = store.load(store.folder_for(survey),
                          mapper.documents_to_map(survey)[0].sha256)
        self.assertTrue(blocks.has_blocks(held))
        # With its map, no line and no call.
        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=refusing)
        self.assertEqual(([], []), self.run_step(survey, step))

    def test_a_dense_questionnaire_that_the_run_maps_has_one_row(self):
        # Added (2026-10-20, one doc map row), ISSUES.md issue 12: "dense,
        # no map: every find reads the whole file" stood above the doc map
        # line of the same file.
        survey = fakes.make_survey(Path(self.enterContext(_temporary())),
                                   questionnaires={"labor.pdf": DENSE})
        os.environ["GLD_HEAVY_PAGE_TOKENS"] = "10"

        def page(step):
            lines: list[str] = []
            shown = plan_page.PlanPage.__new__(plan_page.PlanPage)
            shown.screen = plan_page.Screen(say=lines.append)
            shown.tasks = mock.Mock(survey=survey)
            shown.confirmation_only = False
            shown.doc_map = step
            mapped = shown.doc_map_page()
            shown.questionnaires()
            shown.doc_map_lines(mapped)
            return lines

        lines = page(doc_map_step.Step(backend=lambda: "wb_gateway", adapter=refusing))
        self.assertIn("labor.pdf  2 pages", lines)
        # CHANGED (2026-11-16, the numbered list of the doc map): the line
        # was "Doc map: labor.pdf has no map yet. The run makes it first, 1
        # call at most (billable)." Now the page offers the file in the
        # numbered list. Reason: the owner change of 2026-11-16.
        self.assertIn(doc_map_step.OFFER_ONE_LINE, lines)
        self.assertTrue(any(line.startswith("  1  labor.pdf") for line in lines))
        self.assertFalse([line for line in lines
                          if "no map:" in line or "map it:" in line])
        # The other direction: with no model connection the old rows stay.
        lines = page(doc_map_step.Step(backend=lambda: None, adapter=refusing))
        self.assertTrue([line for line in lines if line.startswith("⚑ labor.pdf")
                         and line.endswith("dense, no map: every find reads the "
                                           "whole file")])
        self.assertTrue(any(line.strip().startswith("map it: python Codes")
                            for line in lines))
        self.assertFalse([line for line in lines if line.startswith("Doc map:")])

    def test_a_light_questionnaire_needs_no_paid_map(self):
        survey = fakes.make_survey(Path(self.enterContext(_temporary())),
                                   questionnaires={"labor.pdf": CODEBOOK})
        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=refusing)
        self.assertEqual(([], []), self.run_step(survey, step))

    def test_a_file_that_cannot_be_read_is_named(self):
        survey = fakes.make_survey(Path(self.enterContext(_temporary())),
                                   technical={"codebook.pdf": CODEBOOK})
        technical = survey / "TST_2024_LFS_V01_M" / "Doc" / "Technical"
        locked = fakes.write_pdf(technical / "locked.pdf", CODEBOOK[:1])
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o644)
        step = doc_map_step.Step(backend=lambda: None, adapter=refusing)
        _page, lines = self.run_step(survey, step)
        named = "flag  Doc map: Doc/Technical/locked.pdf could not be read, so it has no map."
        self.assertIn(named, lines)
        self.assertNotIn(document_access.ONLINE_ONLY_LINE, " ".join(lines))
        real = os.stat

        def stat(path, *args, **kwargs):
            if Path(path).name == "locked.pdf":
                return SimpleNamespace(st_file_attributes=0x400000)
            return real(path, *args, **kwargs)

        with mock.patch.object(document_access, "_file_stat", side_effect=stat):
            _page, lines = self.run_step(survey, step)
        lines = [line.strip() for line in lines]
        self.assertIn(named, lines)
        self.assertEqual(lines.index(named) + 1,
                         lines.index(document_access.ONLINE_ONLY_LINE))

    def test_no_step_does_nothing(self):
        survey = fakes.make_survey(Path(self.enterContext(_temporary())),
                                   technical={"codebook.pdf": CODEBOOK})
        lines: list[str] = []
        self.assertEqual([], doc_map_step.page_lines(survey, None))
        doc_map_step.before_finds(survey, plan_page.Screen(say=lines.append), None)
        self.assertEqual([], lines)
        self.assertFalse(store.folder_for(survey).exists())


# ---------------------------------------------------------------------------
# the numbered list of the paid map
# ---------------------------------------------------------------------------


class TheListTests(Settings):
    """Added (2026-11-16, the numbered list of the doc map). Three invented
    dense questionnaires with no map. The plan page shows one numbered row
    for each, and the typed numbers after the yes choose the documents of
    the paid map. Every file name and page is invented."""

    FILES = ("alpha.pdf", "beta.pdf", "gamma.pdf")
    CHOICE = "Type all, numbers like 1-3,7, or press Enter to skip: "

    def setUp(self):
        super().setUp()
        self.survey = fakes.make_survey(
            Path(self.enterContext(_temporary())),
            questionnaires={name: [text + f"\nInvented note of {name}" for text in DENSE]
                            for name in self.FILES})
        # A low threshold makes the invented pages dense, so each file is
        # read by question and needs a paid map.
        os.environ["GLD_HEAVY_PAGE_TOKENS"] = "10"
        self.events: list = []

    def page(self, step):
        """The doc map lines of the plan page, as PlanPage shows them."""
        lines: list[str] = []
        shown = plan_page.PlanPage.__new__(plan_page.PlanPage)
        shown.screen = plan_page.Screen(say=lines.append)
        shown.tasks = mock.Mock(survey=self.survey)
        shown.confirmation_only = False
        shown.doc_map = step
        shown.doc_map_lines(shown.doc_map_page())
        return lines

    def run_list(self, *answers, files=None):
        """The plan page, then the step after the yes with ``answers``."""
        names = list(files or [])
        recorder = Recorder(self.events, [answer(name) for name in names])
        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=recorder)
        page = self.page(step)
        held = list(answers)
        lines: list[str] = []

        def ask(prompt):
            reply = held.pop(0) if held else None
            lines.append(prompt + ("" if reply is None else reply))
            return reply

        doc_map_step.before_finds(self.survey, plan_page.Screen(
            say=lines.append, ask=ask), step)
        return page, lines, recorder

    def statuses(self):
        folder = store.folder_for(self.survey)
        return {item.file: (store.load(folder, item.sha256) or {}).get("status")
                for item in mapper.documents_to_map(self.survey)}

    def consents(self):
        log = card_log.harmonization_root(self.survey) / "start_log.jsonl"
        return [item for item in runlog.read_entries(log) if item["kind"] == "consent"]

    def test_the_page_shows_one_numbered_row_for_each_file(self):
        page, _lines, _recorder = self.run_list(None)
        text = " ".join(" ".join(page).split())
        self.assertIn(doc_map_step.OFFER_LINE, text)
        rows = [line for line in page if line[:3] in ("  1", "  2", "  3")]
        self.assertEqual([[str(number), name] for number, name in
                          enumerate(self.FILES, 1)],
                         [line.split()[:2] for line in rows])
        header = next(line for line in page if line.startswith("  #  document"))
        self.assertIn("calls at most", header)
        self.assertIn("tokens, about", header)
        # The tokens of a row are the input and output tokens of its map.
        plan = doc_map_step.preview(self.survey)
        offer = mapper.offers(plan)[0]
        self.assertTrue(rows[0].endswith(f"{offer.tokens:,}"), rows[0])
        # The yes of the page is not the consent: the old paid line is gone.
        self.assertNotIn("The run makes them first", text)

    def test_1_2_maps_only_those_two(self):
        _page, lines, recorder = self.run_list("1 2", files=self.FILES[:2])
        self.assertEqual(["adapter", "map call", "map call"], self.events)
        self.assertEqual({"alpha.pdf": store.MAPPED, "beta.pdf": store.MAPPED,
                          "gamma.pdf": store.OUTLINE_ONLY}, self.statuses())
        said = " ".join(" ".join(lines).split())
        self.assertIn("Doc map: the run maps alpha.pdf and beta.pdf now, 2 calls "
                      "at most (billable).", said)
        self.assertNotIn("gamma.pdf now", said)
        # The budget is the budget of the chosen documents.
        self.assertEqual([2 * (1 + mapper.SERVER_RETRIES)], recorder.limits)
        consent = self.consents()
        self.assertEqual([("1 2", ["alpha.pdf", "beta.pdf"], 2)],
                         [(item["answer"], item["files"], item["max_calls"])
                          for item in consent])

    def test_a_space_a_comma_and_a_dash_give_the_same_choice(self):
        for typed in ("1,2", "1-2", "2 1"):
            with self.subTest(typed=typed):
                self.assertEqual(("some", [1, 2]),
                                 __import__("docmap_view").read_choice(typed, 3))

    def test_all_maps_each(self):
        _page, _lines, recorder = self.run_list("all", files=self.FILES)
        self.assertEqual(["adapter"] + ["map call"] * 3, self.events)
        self.assertEqual({name: store.MAPPED for name in self.FILES},
                         self.statuses())
        self.assertEqual([3 * (1 + mapper.SERVER_RETRIES)], recorder.limits)

    def test_enter_maps_nothing_and_keeps_the_outlines(self):
        _page, lines, _recorder = self.run_list("")
        self.assertEqual([], self.events)
        self.assertIn(doc_map_step.SKIPPED_LINE, lines)
        self.assertEqual({name: store.OUTLINE_ONLY for name in self.FILES},
                         self.statuses())
        consent = self.consents()
        self.assertEqual([("declined", "", [])],
                         [(item["outcome"], item["answer"], item["files"])
                          for item in consent])

    def test_the_end_of_input_maps_nothing(self):
        # A run with no person at the keyboard (the mailbox) gets the end of
        # input: silence is no.
        _page, lines, _recorder = self.run_list(None)
        self.assertEqual([], self.events)
        self.assertIn(doc_map_step.SKIPPED_LINE, lines)
        self.assertEqual({name: store.OUTLINE_ONLY for name in self.FILES},
                         self.statuses())

    def test_the_next_run_offers_the_others(self):
        self.run_list("1 2", files=self.FILES[:2])
        document_access.clear_cache()
        self.events.clear()
        page, lines, _recorder = self.run_list("1", files=["gamma.pdf"])
        self.assertIn(doc_map_step.OFFER_ONE_LINE, page)
        rows = [line for line in page if line.startswith("  1  ")]
        self.assertEqual(1, len(rows))
        self.assertTrue(rows[0].startswith("  1  gamma.pdf"), rows[0])
        self.assertFalse([line for line in page if line.startswith("  2  ")])
        self.assertEqual(["adapter", "map call"], self.events)
        self.assertEqual({name: store.MAPPED for name in self.FILES},
                         self.statuses())
        # The other direction: every file has its map, so a third run shows
        # no line and asks nothing.
        document_access.clear_cache()
        self.events.clear()
        page, lines, _recorder = self.run_list("all")
        self.assertEqual([], page)
        self.assertFalse([line for line in lines if line.startswith(self.CHOICE)])
        self.assertEqual([], self.events)

    def test_a_wrong_number_asks_again_and_maps_nothing(self):
        _page, lines, _recorder = self.run_list("4", "yes", "")
        wrong = ("flag  The answer is all, numbers from 1 to 3 like 1-3,7, or "
                 "Enter. Type it again.")
        self.assertEqual(2, lines.count(wrong))
        self.assertEqual([self.CHOICE + "4", self.CHOICE + "yes", self.CHOICE],
                         [line for line in lines if line.startswith(self.CHOICE)])
        self.assertEqual([], self.events)
        self.assertEqual({name: store.OUTLINE_ONLY for name in self.FILES},
                         self.statuses())

    def test_a_superscript_two_asks_again_and_maps_nothing(self):
        # Added (2026-11-21, check of release 26): "\u00b2" (a key of the
        # French AZERTY keyboard) gave a ValueError, and the step failed with
        # no new prompt. It now gives the flag line and asks again.
        _page, lines, _recorder = self.run_list("\u00b2", "")
        wrong = ("flag  The answer is all, numbers from 1 to 3 like 1-3,7, or "
                 "Enter. Type it again.")
        self.assertEqual(1, lines.count(wrong))
        self.assertEqual([self.CHOICE + "\u00b2", self.CHOICE],
                         [line for line in lines if line.startswith(self.CHOICE)])
        said = " ".join(lines)
        self.assertNotIn("the map step failed", said)
        self.assertEqual([], self.events)
        self.assertEqual({name: store.OUTLINE_ONLY for name in self.FILES},
                         self.statuses())

    def test_a_wrong_number_then_a_right_one_maps_only_that_one(self):
        _page, lines, _recorder = self.run_list("0", "3", files=["gamma.pdf"])
        self.assertEqual(["adapter", "map call"], self.events)
        self.assertEqual({"alpha.pdf": store.OUTLINE_ONLY,
                          "beta.pdf": store.OUTLINE_ONLY,
                          "gamma.pdf": store.MAPPED}, self.statuses())

    def test_a_direct_call_of_the_page_lines_keeps_the_rule_of_before(self):
        # The evaluation run calls page_lines with no plan page and has no
        # person at the keyboard. Its lines keep the paid line of before,
        # and the run maps each named file with no question.
        recorder = Recorder(self.events, [answer(name) for name in self.FILES])
        step = doc_map_step.Step(backend=lambda: "wb_gateway", adapter=recorder)
        page = [text for text, _paid in doc_map_step.page_lines(self.survey, step)]
        self.assertEqual(["Doc map: alpha.pdf, beta.pdf and gamma.pdf have no map "
                          "yet. The run makes them first, 3 calls at most "
                          "(billable)."], page)
        self.assertFalse(step.choose)

        def no_question(prompt):
            raise AssertionError(f"the step asked: {prompt}")

        doc_map_step.before_finds(self.survey, plan_page.Screen(
            say=lambda line: None, ask=no_question), step)
        self.assertEqual({name: store.MAPPED for name in self.FILES},
                         self.statuses())
        self.assertEqual([("yes", "the yes of the plan page")],
                         [(item["answer"], item["given"]) for item in self.consents()])


# ---------------------------------------------------------------------------
# the wiring of the command
# ---------------------------------------------------------------------------


class TheWiringTests(unittest.TestCase):
    def test_main_gives_the_live_step(self):
        for argv in (["/survey"], ["/survey", "--plan-only"],
                     ["/survey", "--section", "GEO"], ["/survey", "--tier", "1"]):
            with self.subTest(argv=argv):
                with mock.patch.object(harmonize, "run", return_value=0) as entry, \
                        mock.patch.object(harmonize, "settle_sign_in", return_value=None):
                    with self.assertRaises(SystemExit):
                        harmonize.main(argv)
                step = entry.call_args.kwargs["doc_map"]
                self.assertIsInstance(step, doc_map_step.Step)
                self.assertIs(doc_map_step.live_backend, step.backend)
                self.assertIs(doc_map_step.live_adapter, step.adapter)
        self.assertIsNone(harmonize._DOC_MAP)

    def test_the_map_comes_after_the_start_check_and_before_the_run(self):
        import run_start  # noqa: PLC0415
        import survey_run  # noqa: PLC0415

        order: list[str] = []
        step = doc_map_step.Step(backend=lambda: None, adapter=refusing)

        def check(*_args, **_kwargs):
            order.append("check")
            return run_start.StartCheck(rebuild=frozenset(), scan=None)

        with mock.patch.object(run_start, "check", side_effect=check), \
                mock.patch.object(doc_map_step, "before_finds",
                                  side_effect=lambda *a: order.append("map")) as made, \
                mock.patch.object(survey_run, "run",
                                  side_effect=lambda *a, **k: order.append("run") or 1):
            harmonize._after_yes(harmonize.continue_with_run, Path("/survey"),
                                 "screen", "confirmation", step)
        self.assertEqual(["check", "map", "run"], order)
        self.assertIs(step, made.call_args.args[2])
        # The other direction: a stop at the start check makes no map.
        order.clear()
        with mock.patch.object(run_start, "check", return_value=None), \
                mock.patch.object(doc_map_step, "before_finds") as made:
            self.assertEqual(0, harmonize._after_yes(
                harmonize.continue_with_run, Path("/survey"), "screen",
                "confirmation", step))
        made.assert_not_called()
        self.assertIsNone(harmonize._DOC_MAP)


def _temporary():
    import tempfile  # noqa: PLC0415

    return tempfile.TemporaryDirectory()


if __name__ == "__main__":
    unittest.main()
