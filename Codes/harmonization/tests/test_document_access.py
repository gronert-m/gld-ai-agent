"""Tests of the document access build (scratchpad docaccess FINAL-SPEC).

Added (2026-10-02, document access). Owner, 2026-10-01: "it shouldnt be part
of the payload, it should just have access to it, and make a decision
efficiently how it will send or pick up the information it needs".

Every survey, file, page, question, code and value in here is invented. The
data export holds the invented sentinel EXPORT_SENTINEL, which no request and
no saved line may hold after a no. No model call and no network call happen:
the runners are scripted. (C) marks a test that a check stops a fault, (W) a
test that correct work gets through; most rules are tested both ways.
"""
from __future__ import annotations

import copy
import hashlib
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
import document_text  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import label_fill_sources  # noqa: E402
import run_common  # noqa: E402
import payload_builder  # noqa: E402
import plan_page  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import questionnaire_log  # noqa: E402
import run_start  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import checker_layer  # noqa: E402
import test_section_session as session_tests  # noqa: E402

EXPORT_SENTINEL = "918273645"
FILE_TOOL = section_session.FILE_TOOL
PAGES_TOOL = "read_questionnaire_pages"
SEARCH_TOOL = "search_questionnaire"
# One harmless request, so a fill that submits nothing passes its audit.
PROFILES = [("read_column_profiles", {"columns": ["Region"]})]
LONG = ("Q{n} Did you do any work for pay or profit in the reference week "
        "of the invented survey, even for one hour, in any job or business, "
        "for a wage, a salary, a fee or any other payment in cash or kind?")


def _escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def make_pdf(path: Path, pages: list[dict], *, outline=()) -> Path:
    """An invented PDF. Each page is {"lines": [...], "image": bool,
    "blank_text": bool}. ``outline`` holds (title, page index, [children])."""
    from pypdf import PdfWriter
    from pypdf.generic import (DictionaryObject, NameObject, NumberObject,
                               StreamObject)

    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica")}))
    for spec in pages:
        page = writer.add_blank_page(width=612, height=792)
        resources = DictionaryObject({NameObject("/Font"): DictionaryObject(
            {NameObject("/F1"): font})})
        body: list[str] = []
        if spec.get("image"):
            image = StreamObject()
            image.set_data(bytes(1000 * 600 // 8))
            image.update({
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/Width"): NumberObject(1000),
                NameObject("/Height"): NumberObject(600),
                NameObject("/ColorSpace"): NameObject("/DeviceGray"),
                NameObject("/BitsPerComponent"): NumberObject(1)})
            resources[NameObject("/XObject")] = DictionaryObject(
                {NameObject("/Im1"): writer._add_object(image)})
            body.append("q 612 0 0 792 0 0 cm /Im1 Do Q")
        lines = list(spec.get("lines") or [])
        if spec.get("blank_text") and not lines:
            lines = [" "]
        if lines:
            body.append("BT /F1 9 Tf 40 760 Td 11 TL")
            body += [f"({_escape(line)}) Tj T*" for line in lines]
            body.append("ET")
        page[NameObject("/Resources")] = resources
        stream = StreamObject()
        stream.set_data("\n".join(body).encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)

    def add(items, parent=None):
        for title, index, children in items:
            node = writer.add_outline_item(title, index, parent=parent)
            add(children, node)

    add(outline)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def text_pages(count: int, *, start: int = 1, head: str = "Section") -> list[dict]:
    """Pages with good text (more than 200 characters each)."""
    return [{"lines": [f"{head} {start + index}: invented module {start + index}",
                       LONG.format(n=start + index), "Code 1 Yes", "Code 2 No"]}
            for index in range(count)]


def page_for(number: int) -> dict:
    return {"lines": [f"Page header of the invented form", LONG.format(n=number)]}


class FakeScreen:
    """A screen that records its lines and answers from a list."""

    def __init__(self, answers=()):
        self.lines: list[str] = []
        self.asked: list[str] = []
        self.colors: list[str | None] = []
        self.answers = list(answers)
        self.asking = False

    # CHANGED (2026-10-17, later list): ask takes the color keyword of
    # plan_page.Screen.ask, because confirm_exports now passes the question
    # color. The fake keeps each color, so a test can check it.
    def ask(self, prompt, color=None):
        self.asked.append(prompt)
        self.colors.append(color)
        return self.answers.pop(0) if self.answers else None

    def end_prompt_line(self):
        return None

    def mark(self, kind, text, detail=None, *, whole=False, indent=2):
        self.lines.append(f"{kind}: {text}")


class NoteRunner(geo.BatchRunner):
    """BatchRunner with the runner hook of the last-request notice."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.notes: list[str] = []

    def queue_note(self, text):
        self.notes.append((self.requests, text))
        return True


LOST = ("lost-chain",)


class LostChainRunner(geo.BatchRunner):
    """BatchRunner whose script item LOST loses the chain: the runner takes
    the rehydrate text, as the transport does."""

    def run_turn(self, text, *, retry_text=None):
        self.texts.append(text)
        script, self.script = self.script, []
        for calls in script:
            if calls == list(LOST):
                self.texts.append(retry_text())
                continue
            self.script = [calls]
            super().run_turn("(same chain)", retry_text=retry_text)
            self.texts.pop()
        return "done"


def factory(holder, requests, runner=geo.BatchRunner):
    def build(_provider, system, tools, dispatch, *, observer=None):
        made = runner(system, tools, dispatch, observer, requests)
        holder.append(made)
        return made
    return build


class DocCase(unittest.TestCase):
    """The GEO fixture of test_section_find with its own document folders."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.work = self.root / "Work" / "harmonization"
        self.questionnaires = self.root / "Doc" / "Questionnaires"
        self.technical = self.root / "Doc" / "Technical"
        document_access.clear_cache()
        self.addCleanup(document_access.clear_cache)
        self.said = []
        environment = mock.patch.dict(os.environ, {}, clear=False)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop(session_limits.ATTACH_ENV, None)

    def set_questionnaires(self, *specs: tuple[str, list[dict]],
                           keep_labor: bool = False) -> dict:
        """Write the Doc/Questionnaires PDFs and point the payload at them."""
        if not keep_labor:
            (self.questionnaires / "labor.pdf").unlink()
        for name, pages in specs:
            make_pdf(self.questionnaires / name, pages)
        manifest = payload_builder.questionnaire_manifest(self.root)
        self.shared["questionnaires"] = manifest
        return manifest

    def build(self, **options):
        return geo.write_geo_payload(self, **options)

    def shared_of(self, build):
        shared, _tasks = payload_builder.load_verified_payload_records(
            build, list(geo.GEO))
        return shared

    def run_find(self, build, requests, runner=geo.BatchRunner):
        runners = []
        find = qx.find_or_load(self.root, build, section="GEO",
                               runner_factory=factory(runners, requests, runner),
                               say=lambda text: self.said.append(text))
        return find, runners

    def failed_find(self, build, requests):
        """The runners of a find that ends with no valid result."""
        runners = []
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "The find gave no valid result"):
            qx.find_or_load(self.root, build, section="GEO",
                            runner_factory=factory(runners, requests))
        return runners

    def documents(self, build=None):
        build = build or self.build()
        return document_access.document_set(self.root, self.shared_of(build))

    def technical_pdf(self, name="codebook.pdf", pages=None):
        return make_pdf(self.technical / name, pages or text_pages(
            3, head="Codebook"))

    def technical_workbook(self, name="codebook.xlsx"):
        import openpyxl

        book = openpyxl.Workbook()
        sheet = book.active
        sheet.title = "Codes"
        sheet.append(["Variable", "Label"])
        sheet.append(["reg", "Invented region code"])
        for number in range(8):
            sheet.append([f"fill{number}", f"Invented filler {number}"])
        sheet.append(["set", "Invented settlement code"])
        self.technical.mkdir(parents=True, exist_ok=True)
        book.save(self.technical / name)
        return self.technical / name

    def export_csv(self, name="export.csv"):
        rows = ["hhid,pid,Region,Urban_Rural,district_name,income"]
        rows += [",".join([EXPORT_SENTINEL, str(index), "1", "2", "3", "4"])
                 for index in range(6)]
        self.technical.mkdir(parents=True, exist_ok=True)
        (self.technical / name).write_text("\n".join(rows) + "\n",
                                           encoding="utf-8")
        return self.technical / name


def technical_id(documents, name):
    return next(fact["document_id"] for fact in documents.facts
                if fact["file"] == name)


def tools_of(runner):
    return {tool["name"]: tool for tool in runner.tools}


# ---------------------------------------------------------------------------
# the list and the revision (tests 1 to 4)
# ---------------------------------------------------------------------------


class ListTests(DocCase):
    def test_technical_files_leave_the_payload_and_reach_the_tools(self):
        # (W) Test 1.
        before = payload_builder.questionnaire_manifest(self.root)
        build = self.build()
        self.technical_pdf()
        self.technical_workbook()
        self.assertEqual(before, payload_builder.questionnaire_manifest(self.root))
        self.assertEqual(build.revision, self.build().revision)
        documents = self.documents(build)
        pdf_id = technical_id(documents, "codebook.pdf")
        book_id = technical_id(documents, "codebook.xlsx")
        self.assertTrue(pdf_id.startswith("technical-"))
        self.assertTrue(book_id.startswith("technical-"))
        self.assertNotIn(pdf_id, json.dumps(self.shared_of(build)))
        # The fill tools list both Technical ids.
        runners = []
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=list(geo.GEO),
            find=geo.good_find(), batch_id="b1",
            runner_factory=factory(runners, [PROFILES]))
        tools = tools_of(runners[0])
        self.assertIn(pdf_id, tools[PAGES_TOOL]["input_schema"]["properties"]
                      ["document_id"]["enum"])
        self.assertIn(book_id, tools[FILE_TOOL]["input_schema"]["properties"]
                      ["document_id"]["enum"])
        # A search finds a word of the Technical PDF.
        provider = section_session.QuestionnaireToolProvider(
            documents.holder(), section_session.resolve_questionnaire_paths(
                self.root, documents.holder()), page_form="once")
        found = provider.search({"query": "Codebook 2:"})
        self.assertEqual([(pdf_id, 2)], [(item["document_id"], item["page"])
                                         for item in found["results"]])
        # A find that reads and cites the page is accepted, and saved_find
        # loads it again (probe P6 in the other direction).
        cited = geo.good_find()
        cited["questions"][1] = geo.question("Q11", 2, pdf_id)
        find, runners = self.run_find(build, [
            [(PAGES_TOOL, {"document_id": pdf_id, "pages": [2]})],
            [(qx.FIND_TOOL, cited)]])
        self.assertEqual(cited, find)
        self.assertEqual("accepted", runners[0].replies[1][0]["status"])
        self.assertEqual(cited, qx.load_saved_find(self.root, build, section="GEO"))

    def test_a_data_export_is_left_out_after_no_and_listed_after_yes(self):
        # (C) Test 2: a no, and no answer.
        build = self.build()
        self.export_csv()
        shared = self.shared_of(build)
        for answers in (["n"], []):
            with self.subTest(answers=answers):
                document_access.clear_cache()
                screen = FakeScreen(answers)
                found = document_access.confirm_exports(self.root, shared, screen)
                self.assertEqual(1, len(screen.asked))
                self.assertIn("These files look like data exports with "
                              "respondent rows: export.csv. Include them? (y/n)",
                              screen.asked[0])
                self.assertNotIn("export.csv", json.dumps(found.manifest))
                self.assertTrue(any(
                    line.startswith("flag: Doc/Technical/export.csv looks like a "
                                    "data export (") and line.endswith(
                        "). The agents do not read it.") for line in screen.lines))
                self.assertNotIn(EXPORT_SENTINEL, json.dumps(found.facts))
                for path in self.work.glob("sections/GEO/find/*.json"):
                    path.unlink()
                _find, runners = self.run_find(build, [[(qx.FIND_TOOL,
                                                        geo.good_find())]])
                request = json.dumps([runners[0].texts, runners[0].tools,
                                      runners[0].system])
                self.assertNotIn(EXPORT_SENTINEL, request)
                self.assertNotIn("export.csv", request)
        # (W) A yes lists the file and the file tool reads it.
        document_access.clear_cache()
        screen = FakeScreen(["y"])
        found = document_access.confirm_exports(self.root, shared, screen)
        export_id = technical_id(found, "export.csv")
        self.assertIn(export_id, json.dumps(found.manifest))
        self.assertFalse(any("export.csv" in line for line in screen.lines))
        provider = section_session.QuestionnaireToolProvider(
            found.holder(), section_session.resolve_questionnaire_paths(
                self.root, found.holder()), page_form="once")
        self.assertIn(EXPORT_SENTINEL, provider.file_text(export_id))
        # The question comes once per process.
        again = FakeScreen(["n"])
        document_access.confirm_exports(self.root, shared, again)
        self.assertEqual([], again.asked)

    def test_a_saved_find_that_cites_a_changed_technical_file_stops(self):
        # (C) Test 3.
        build = self.build()
        pdf = self.technical_pdf()
        pdf_id = technical_id(self.documents(build), "codebook.pdf")
        cited = geo.good_find()
        cited["questions"][1] = geo.question("Q11", 2, pdf_id)
        self.run_find(build, [[(PAGES_TOOL, {"document_id": pdf_id, "pages": [2]})],
                              [(qx.FIND_TOOL, cited)]])
        self.assertEqual(cited, qx.load_saved_find(self.root, build, section="GEO"))
        make_pdf(pdf, text_pages(4, head="Changed codebook"))
        document_access.clear_cache()
        paid = mock.Mock(side_effect=AssertionError("paid"))
        with self.assertRaises(qx.SavedFindError) as raised:
            qx.find_or_load(self.root, build, section="GEO", runner_factory=paid)
        # CHANGED (2026-10-27, check audit): the text no longer says "Delete
        # it to run the find again.", because the run moves the file into
        # the archive and asks the retry question (section_run). The error
        # still names the file and the cause. Owner, 2026-10-26: "Stop being
        # so anal".
        self.assertIn(".json. It cites a file of "
                      "Doc/Technical that changed, left the folder, or was left "
                      "out by your answer.", str(raised.exception))
        self.assertTrue(raised.exception.path.is_file())
        paid.assert_not_called()

    def test_the_quote_check_reads_a_cited_technical_page(self):
        # (W) and (C) Test 4.
        build = self.build()
        self.technical_pdf()
        shared = self.shared_of(build)
        pdf_id = technical_id(self.documents(build), "codebook.pdf")
        proposal = {"evidence": [{"kind": "questionnaire", "reference": pdf_id,
                                  "page": 2, "quote": "invented module 2"}]}
        texts = run_common._questionnaire_text(self.root, shared, proposal)
        page = texts[(pdf_id, 2)]
        self.assertIn(checker_layer._normal("invented module 2"),
                      checker_layer._normal(page))
        self.assertNotIn(checker_layer._normal("invented module 3"),
                         checker_layer._normal(page))


# ---------------------------------------------------------------------------
# the attach rule (tests 5 and 6)
# ---------------------------------------------------------------------------


class AttachTests(DocCase):
    def set_geo_set(self):
        return self.set_questionnaires(
            ("Main.pdf", text_pages(19)),
            ("Demographic.pdf", text_pages(2, head="Demographic")),
            ("Refusal.pdf", text_pages(2, head="Refusal")))

    def test_a_set_of_23_pages_stays_attached_with_todays_opening(self):
        # (W) Test 5.
        self.set_geo_set()
        build = self.build()
        documents = self.documents(build)
        self.assertEqual(set(documents.pdf_ids), set(documents.attached))
        self.assertFalse(documents.new_document)
        _find, runners = self.run_find(build, [[(qx.FIND_TOOL, geo.good_find(
            documents.pdf_ids[0]))]])
        # The session of before: the same payload with no document list.
        shared, tasks = payload_builder.load_verified_payload_records(
            build, list(geo.GEO))
        categorical = json.loads(Path(build.categorical_profiles_path).read_text())
        holder = []
        today = qx.SectionFindSession(
            shared_payload=shared, task_payloads=tasks,
            categorical_profiles=categorical,
            questionnaire_paths=section_session.resolve_questionnaire_paths(
                self.root, shared),
            request_log_path=self.work / "request-log" / "x.jsonl",
            output_root=self.work, attempt_id="today", variables=list(geo.GEO),
            runner_factory=factory(holder, []))
        self.assertEqual(today._initial_text, runners[0].texts[0])
        # CHANGED (reading by blocks): attached PDFs still offer page tools.
        # The opening and submit tool stay the same; whole pages remain an escape.
        tools = runners[0].tools
        self.assertEqual(["search_questionnaire", "read_questionnaire_pages"],
                         [tool["name"] for tool in tools[:2]])
        self.assertEqual(json.dumps(holder[0].tools, sort_keys=True),
                         json.dumps(tools[2:], sort_keys=True))
        # Page-tool instructions are now present, even with an attached set.
        self.assertNotIn("You decide where to look", holder[0].system)
        self.assertIn("You decide where to look", runners[0].system)
        self.assertIn("Your only job is to submit one find result", runners[0].system)
        self.assertEqual(3, len(runners[0].documents))
        self.assertIn('"questionnaires":', runners[0].texts[0])
        self.assertNotIn('"documents":', runners[0].texts[0])

    def test_a_smaller_limit_attaches_nothing_and_opens_with_documents(self):
        # (C) Test 5, the other direction.
        self.set_geo_set()
        build = self.build()
        for limit in ("12", "0"):
            with self.subTest(limit=limit):
                document_access.clear_cache()
                for path in self.work.glob("sections/GEO/find/*.json"):
                    path.unlink()
                os.environ[session_limits.ATTACH_ENV] = limit
                documents = self.documents(build)
                self.assertEqual(frozenset(), documents.attached)
                ids = documents.pdf_ids
                find = geo.good_find(ids[0])
                _find, runners = self.run_find(build, [
                    [(PAGES_TOOL, {"document_id": ids[0], "pages": [1, 2]})],
                    [(qx.FIND_TOOL, find)]])
                runner = runners[0]
                self.assertEqual([], runner.documents)
                opening = json.loads(runner.texts[0])
                self.assertNotIn("questionnaires", opening)
                self.assertEqual(3, len(opening["documents"]))
                self.assertIn(SEARCH_TOOL, tools_of(runner))

    def test_a_bad_limit_gives_a_flag_and_the_default(self):
        # (C) Test 6.
        # CHANGED (2026-10-27, check audit): a bad value no longer stops the
        # run. The start check shows one flag line, and the run uses the
        # default of 25 pages. The test asserted that find_or_load raised
        # SectionSessionError and that run_start.check returned None with a
        # fail line. Owner, 2026-10-26: "Stop being so anal", and his rule
        # "checks flag, never block".
        self.build()
        flag = session_limits.ATTACH_FLAG.format(pages=session_limits.ATTACH_MAX_PAGES)

        def start_lines() -> tuple[Any, list[str]]:
            lines: list[str] = []
            screen = plan_page.Screen(say=lines.append, ask=lambda _prompt: None)
            return run_start.check(self.root, screen, None, codes=("GEO",)), lines

        for value in ("abc", "-1"):
            with self.subTest(value=value):
                os.environ[session_limits.ATTACH_ENV] = value
                self.assertEqual(session_limits.ATTACH_MAX_PAGES,
                                 session_limits.attach_max_pages())
                self.assertEqual(flag, session_limits.attach_flag())
                result, lines = start_lines()
                self.assertIsNotNone(result)
                self.assertTrue(lines[0].startswith("flag  GLD_ATTACH_MAX_PAGES"))
                self.assertIn(flag, " ".join(" ".join(line.split()[1:] if number == 0
                                                      else line.split())
                                             for number, line in enumerate(lines[:2])))
                self.assertNotIn("flag  " + run_start.STOPPED, lines)
        # The other direction: a good value gives no flag.
        for value in ("12", "0", ""):
            with self.subTest(value=value):
                os.environ[session_limits.ATTACH_ENV] = value
                self.assertIsNone(session_limits.attach_flag())
                _result, lines = start_lines()
                self.assertFalse(any("GLD_ATTACH_MAX_PAGES" in line for line in lines))

    def test_a_large_pdf_and_a_technical_pdf_are_never_attached(self):
        # (C) Test 6: a 182-page PDF is listed with its page map.
        self.set_questionnaires(("Long.pdf", [page_for(n) for n in range(1, 183)]))
        self.technical_pdf()
        os.environ[session_limits.ATTACH_ENV] = "1000"
        build = self.build()
        documents = self.documents(build)
        long_id = documents.pdf_ids[0]
        # With a limit of 1000 the 182 pages fit, so they are attached; the
        # Technical PDF is not.
        self.assertEqual(frozenset({long_id}), documents.attached)
        os.environ.pop(session_limits.ATTACH_ENV)
        document_access.clear_cache()
        documents = self.documents(build)
        self.assertEqual(frozenset(), documents.attached)
        fact = next(item for item in documents.facts
                    if item["document_id"] == long_id)
        self.assertEqual(182, len(fact["page_map"]))
        self.assertTrue(fact["page_map"][0]["first_line"].startswith("Q1 "))
        _find, runners = self.run_find(build, [
            [(PAGES_TOOL, {"document_id": long_id, "pages": [1, 2]})],
            [(qx.FIND_TOOL, geo.good_find(long_id))]])
        self.assertEqual([], runners[0].documents)

    def test_a_lost_chain_queues_only_the_attached_pdfs(self):
        # (W) Test 6: _rehydrate queues only the attached PDFs.
        self.set_geo_set()
        self.technical_pdf()
        build = self.build()
        documents = self.documents(build)
        self.assertEqual(3, len(documents.attached))
        _find, runners = self.run_find(build, [
            [(SEARCH_TOOL, {"query": "Codebook"})], LOST,
            [(qx.FIND_TOOL, geo.good_find(documents.pdf_ids[0]))]],
            runner=LostChainRunner)
        names = sorted(item["filename"] for item in runners[0].documents)
        self.assertEqual(sorted([f"{item}.pdf" for item in documents.attached] * 2),
                         names)
        self.assertFalse(any("codebook" in name for name in names))


# ---------------------------------------------------------------------------
# the facts (tests 7 and 8)
# ---------------------------------------------------------------------------


class FactTests(DocCase):
    def test_the_facts_of_pdfs_and_files(self):
        # (W) Test 7.
        pages = [*text_pages(2), {"lines": []},
                 {"image": True, "blank_text": True}, *text_pages(1, start=5)]
        self.set_questionnaires(("Main.pdf", pages * 6), keep_labor=True)
        make_pdf(self.questionnaires / "Booked.pdf", text_pages(30),
                 outline=[("Part A", 0, [("Module A1", 2, [])]),
                          ("Part B", 9, [])])
        notes = self.questionnaires / "notes.txt"
        notes.write_text("\n".join(f"Invented note line {n}" + " x" * 60
                                   for n in range(1, 801)) + "\n",
                         encoding="utf-8")
        manifest = payload_builder.questionnaire_manifest(self.root)
        self.shared["questionnaires"] = manifest
        self.technical_pdf()
        self.technical_workbook()
        build = self.build()
        documents = self.documents(build)
        facts = {fact["file"]: fact for fact in documents.facts}
        booked = facts["Booked.pdf"]
        self.assertEqual([{"title": "Part A", "page": 1},
                          {"title": "Module A1", "page": 3},
                          {"title": "Part B", "page": 10}], booked["bookmarks"])
        main = facts["Main.pdf"]
        self.assertEqual(30, main["pages"])
        self.assertIn(3, main["image_pages"])
        self.assertIn(4, main["image_pages"])
        self.assertNotIn(1, main["image_pages"])
        self.assertEqual("workbook", facts["codebook.xlsx"]["kind"])
        self.assertEqual([{"name": "Codes", "rows": 11, "parts": 1}],
                         facts["codebook.xlsx"]["sheets"])
        provider = section_session.QuestionnaireToolProvider(
            documents.holder(), section_session.resolve_questionnaire_paths(
                self.root, documents.holder()))
        notes_id = facts["notes.txt"]["document_id"]
        parts = provider.parts(notes_id, None)
        self.assertEqual(len(parts), facts["notes.txt"]["parts"])
        for row, part in zip(facts["notes.txt"]["part_rows"], parts):
            self.assertEqual(part.split("\n")[0][:80], row["first"])
            self.assertEqual(part.split("\n")[-1][:80], row["last"])
        self.assertEqual(f"1-{parts[0].count(chr(10)) + 1}",
                         facts["notes.txt"]["part_rows"][0]["rows"])
        # (C) No row text of a Technical file, and no page map of a
        # Technical PDF.
        self.assertNotIn("first_row", json.dumps(facts["codebook.xlsx"]))
        self.assertNotIn("page_map", facts["codebook.pdf"])
        self.assertNotIn("Invented region code", json.dumps(documents.facts))

    def test_a_flagged_questionnaire_table_gives_no_row_text(self):
        # (C) Test 7.
        rows = ["hhid,pid,Region,Urban_Rural,district_name,income"]
        rows += [",".join([EXPORT_SENTINEL, str(index), "1", "2", "3", "4"])
                 for index in range(6)]
        (self.questionnaires / "table.csv").write_text("\n".join(rows) + "\n",
                                                       encoding="utf-8")
        (self.questionnaires / "plain.csv").write_text(
            "Question,Text\nQ1,Invented question one\nQ2,Invented question two\n",
            encoding="utf-8")
        self.shared["questionnaires"] = payload_builder.questionnaire_manifest(
            self.root)
        documents = self.documents(self.build())
        facts = {fact["file"]: fact for fact in documents.facts}
        self.assertNotIn("part_rows", facts["table.csv"])
        self.assertNotIn(EXPORT_SENTINEL, json.dumps(documents.facts))
        # (W) The file that the guard does not flag shows its first rows.
        self.assertIn("Question | Text", facts["plain.csv"]["part_rows"][0]["first"])

    def test_the_type_comes_from_the_audit_by_sha256(self):
        # (W) Test 8: the audit names another file name (a rename).
        pdf = self.technical_pdf()
        digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
        folder = self.root / "Work" / "harmonization-readiness" / "docreview"
        folder.mkdir(parents=True)
        (folder / "doc_actions_run1.log").write_text(json.dumps([
            {"file": "old name.pdf", "file_hash": None,
             "document_type": "wrong", "readability_status": "wrong"},
            {"file": "old name.pdf", "file_hash": digest,
             "document_type": "codebook",
             "readability_status": "machine_readable"}]), encoding="utf-8")
        documents = self.documents()
        fact = next(item for item in documents.facts
                    if item["file"] == "codebook.pdf")
        self.assertEqual("codebook", fact["type"])
        self.assertEqual("machine_readable", fact["readability"])
        # (C) A document with no audit entry has no type.
        labor = next(item for item in documents.facts if item["file"] == "labor.pdf")
        self.assertNotIn("type", labor)
        self.assertNotIn("readability", labor)


# ---------------------------------------------------------------------------
# the tools (tests 9 to 14)
# ---------------------------------------------------------------------------

THAI = ("ในสัปดาห์ที่แล้ว ท่านได้ทำงานอย่างน้อย 1 ชั่วโมงหรือไม่ อายุ (ปีเต็ม) "
        "รายได้ต่อเดือน ที่อยู่ปัจจุบัน")
INVENTED_PAGES = [
    THAI.replace("ำ", "ํา"),                       # Thai fault 1
    THAI.replace("\u0e39\u0e48", "\u0e48\u0e39"),          # Thai fault 3
    "Aténas region de nacimiento",           # a decomposed accent
    "Code １２ for the invented answer",  # full-width digits
    "L I N E  N U M B E R of each member",
    "อาช ีพ หลัก",                                 # Thai fault 5 (invented)
]


class SearchTests(DocCase):
    def library(self, pages=len(INVENTED_PAGES)):
        pdf = make_pdf(self.root / "Doc" / "Questionnaires" / "inv.pdf",
                       text_pages(pages))
        entry = {"id": "inv", "ref": "Doc/Questionnaires/inv.pdf",
                 "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
                 "size": pdf.stat().st_size, "pages": pages}
        library = section_session.QuestionnaireLibrary([entry], {"inv": pdf})
        for number, text in enumerate(INVENTED_PAGES, 1):
            library._page_text_cache[("inv", number)] = text
        return library

    def test_the_fold_finds_unicode_forms_and_spaced_letters(self):
        # (W) Test 9: the PDF search.
        library = self.library()
        for query, page in (("ทำงาน", 1), ("ที่อยู่", 2), ("Aténas", 3),
                            ("Code 12", 4)):
            with self.subTest(query=query):
                found = library.search(query)["results"]
                self.assertIn(page, [item["page"] for item in found])
                self.assertNotIn("match", found[0])
        for query, page in (("line number", 5), ("อาชีพ", 6)):
            with self.subTest(query=query):
                found = library.search(query)["results"]
                self.assertEqual([page], [item["page"] for item in found])
                self.assertEqual("without spaces", found[0]["match"])
        # (C) Four words that are not on the pages.
        for query in ("industry", "zzqx", "เพศ", "ว่างงาน"):
            with self.subTest(query=query):
                self.assertEqual([], library.search(query)["results"])

    def test_the_fold_in_the_file_search(self):
        # (W) Test 9: the file search, and (C) a word that is not there.
        notes = self.questionnaires / "thai.txt"
        notes.write_text("\n".join(INVENTED_PAGES) + "\n", encoding="utf-8")
        self.shared["questionnaires"]["files"] = [{
            "id": "thai", "ref": "Doc/Questionnaires/thai.txt",
            "sha256": hashlib.sha256(notes.read_bytes()).hexdigest(),
            "size": notes.stat().st_size}]
        provider = section_session.QuestionnaireToolProvider(
            self.shared, section_session.resolve_questionnaire_paths(
                self.root, self.shared), page_form="once")
        # Line 1 holds the Thai fault 1 form and line 2 holds the clean
        # "ทำงาน", so a fold that misses fault 1 gives 1 match. The first
        # pass finds these words, so the reply has no "match" marker.
        for query, count in (("ทำงาน", 2), ("Aténas", 1), ("Code 12", 1)):
            with self.subTest(query=query):
                reply = json.loads(provider.file_read(
                    {"document_id": "thai", "search": query}).reply)
                self.assertEqual(count, reply["matches"])
                self.assertNotIn("match", reply)
        for query in ("line number", "อาชีพ"):
            with self.subTest(query=query):
                reply = json.loads(provider.file_read(
                    {"document_id": "thai", "search": query}).reply)
                self.assertGreaterEqual(reply["matches"], 1)
        # Line 1 holds the clean "ที่อยู่" and line 2 holds the Thai fault 3
        # form, so a fold that misses fault 3 gives 1 match.
        address = json.loads(provider.file_read(
            {"document_id": "thai", "search": "ที่อยู่"}).reply)
        self.assertEqual(2, address["matches"])
        spaced = json.loads(provider.file_read(
            {"document_id": "thai", "search": "line number"}).reply)
        self.assertEqual("without spaces", spaced["match"])
        for query in ("industry", "เพศ"):
            with self.subTest(query=query):
                reply = json.loads(provider.file_read(
                    {"document_id": "thai", "search": query}).reply)
                self.assertEqual(0, reply["matches"])

    def test_a_file_search_names_the_sheet_and_part_of_each_match(self):
        # (W) Test 10.
        import test_file_reads as file_tests

        file_tests.add_files(self)
        provider = section_session.QuestionnaireToolProvider(
            self.shared, section_session.resolve_questionnaire_paths(
                self.root, self.shared), page_form="once")
        reply = json.loads(provider.file_read(
            {"document_id": "layout", "search": "vDat100"}).reply)
        self.assertEqual(1, reply["shown"])
        place = reply["matches_in"][0]
        self.assertEqual("Data Layout", place["sheet"])
        part = json.loads(provider.file_read(
            {"document_id": "layout", "sheet": place["sheet"],
             "part": place["part"]}).reply)
        self.assertIn("vDat100", part["text"])
        # The other direction: another part of that sheet does not hold it.
        other = 1 if place["part"] != 1 else 2
        if other <= len(provider.parts("layout", "Data Layout")):
            text = provider.parts("layout", "Data Layout")[other - 1]
            self.assertNotIn("vDat100", text)

    def test_a_search_extracts_each_page_once_and_counts_image_pages(self):
        # (W) Test 10 and section 16: the second search extracts no page.
        pdf = make_pdf(self.root / "scan.pdf",
                       [*text_pages(3), {"lines": []},
                        {"image": True, "blank_text": True}])
        entry = {"id": "scan", "ref": "scan.pdf",
                 "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
                 "size": pdf.stat().st_size, "pages": 5}
        library = section_session.QuestionnaireLibrary([entry], {"scan": pdf})
        told = []
        first = library.search("invented module",
                               progress=lambda *args: told.append(args))
        self.assertEqual(5, library.extractions)
        self.assertEqual(2, first["image_pages"])
        self.assertEqual([("scan", number, 5) for number in range(1, 6)], told)
        second = library.search("invented module",
                                progress=lambda *args: told.append(args))
        self.assertEqual(5, library.extractions)
        self.assertEqual(first, second)
        self.assertEqual(5, len(told))

    def test_the_live_line_shows_during_a_slow_search(self):
        # (W) Section 16: "searching <file> · page N of M".
        self.set_questionnaires(("Long.pdf", text_pages(30)))
        documents = self.documents()
        provider = section_session.QuestionnaireToolProvider(
            documents.holder(), section_session.resolve_questionnaire_paths(
                self.root, documents.holder()), page_form="once")
        lines = []
        provider.progress = lines.append
        provider.search({"query": "nothing of this kind"})
        self.assertEqual("searching Long.pdf · page 1 of 30", lines[0])
        lines.clear()
        provider.search({"query": "nothing of this kind"})
        self.assertEqual([], lines)


class PageFormTests(DocCase):
    def provider(self, page_form="once", pages=None):
        pdf = make_pdf(self.root / "Doc" / "Questionnaires" / "mixed.pdf",
                       pages or [*text_pages(2), {"image": True, "blank_text": True}])
        shared = {"questionnaires": {"source": "questionnaire_folder", "documents": [{
            "id": "mixed", "ref": "Doc/Questionnaires/mixed.pdf",
            "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
            "size": pdf.stat().st_size, "pages": len(pages or [1, 2, 3])}]}}
        return section_session.QuestionnaireToolProvider(
            shared, {"mixed": pdf}, page_form=page_form)

    def read(self, provider, pages, request=1, **options):
        result = provider.read_pages({"document_id": "mixed", "pages": pages,
                                      **options}, request=request)
        return json.loads(str(result.reply)), result

    def test_the_form_once(self):
        # (W) Test 11.
        provider = self.provider()
        reply, result = self.read(provider, [1])
        self.assertEqual("text", reply["text_pages"][0]["form"])
        self.assertFalse(getattr(result.reply, "documents", ()))
        reply, result = self.read(provider, [3])
        self.assertEqual("text+image", reply["text_pages"][0]["form"])
        self.assertEqual(1, len(result.reply.documents))
        reply, result = self.read(provider, [2], image=True)
        self.assertEqual({"page": 2, "form": "image", "text": None},
                         reply["text_pages"][0])
        self.assertEqual(1, len(result.reply.documents))
        self.assertEqual({"attached_pages": 0, "pages_read": 3,
                          "pages_read_as_image": 2, "empty_searches": 0},
                         provider.reads_summary(0))

    def test_the_default_form_keeps_text_and_attachment(self):
        # (C) Test 11: the label fill keeps the reply of before.
        provider = self.provider(page_form="both")
        reply, result = self.read(provider, [1])
        self.assertIn("text", reply["text_pages"][0])
        self.assertNotIn("form", reply["text_pages"][0])
        self.assertEqual(1, len(result.reply.documents))

    def test_a_repeated_page_and_part_are_refused(self):
        # (C) Test 12.
        provider = self.provider()
        self.read(provider, [1])
        reply, result = self.read(provider, [1], request=2)
        self.assertFalse(result.fresh)
        self.assertEqual("already read in request 1. Search the document to "
                         "see that text again.", reply["text_pages"][0]["reason"])
        # An image read of the same page is another read.
        _reply, result = self.read(provider, [1], request=2, image=True)
        self.assertTrue(result.fresh)

    def test_page_reads_stop_at_the_budget(self):
        # (C) Test 12: an image page counts 2,000 characters.
        self.assertEqual(60_000, session_limits.FILE_READ_BUDGET_CHARS)
        self.assertEqual(2_000, session_limits.PAGE_IMAGE_CHARS)
        provider = self.provider(pages=text_pages(40))
        read = []
        for start in (1, 13, 25, 37):
            pages = list(range(start, min(start + 12, 41)))
            reply, _result = self.read(provider, pages, image=True)
            read += [entry["page"] for entry in reply["text_pages"]
                     if entry.get("form") == "image"]
        self.assertEqual(list(range(1, 31)), read)
        reply, result = self.read(provider, [40], image=True)
        self.assertFalse(result.fresh)
        self.assertEqual("The reads of this session reached 60,000 characters. "
                         "Search the document for a question id or a short term.",
                         reply["text_pages"][0]["reason"])
        # (W) After a lost chain the same page reads again.
        provider.forget_reads()
        reply, result = self.read(provider, [1], image=True)
        self.assertTrue(result.fresh)


class SeenTests(DocCase):
    def setUp(self):
        super().setUp()
        self.set_questionnaires(("Long.pdf", text_pages(30)),
                                ("Short.pdf", text_pages(2)))

    def long_find(self, documents, page=5):
        long_id = next(item for item in documents.pdf_ids
                       if "long" in item)
        find = geo.good_find(long_id)
        find["questions"][0]["page"] = page
        find["questions"][1]["page"] = page
        return long_id, find

    def find_with_dims(self, build, requests):
        """The find, its runners and its dim lines."""
        runners: list = []
        dims: list[str] = []
        find = qx.find_or_load(self.root, build, section="GEO",
                               runner_factory=factory(runners, requests),
                               say=lambda text: None, dim=dims.append)
        return find, runners, dims

    # CHANGED (2026-10-27, check audit): the test asserted that a find whose
    # questions cite a page that the find did not read gets the repair "Read
    # each page marked 'page not read'", and that the find is accepted after
    # the read. One bad item no longer refuses the whole find (item FD-01,
    # owner: "checks flag, never block"): the check drops the two questions
    # and the question ids that named them, one dim line counts them, and
    # the rest is accepted at once. The other direction: after the read, the
    # questions stay.
    def test_a_question_on_a_page_that_the_find_did_not_read_is_dropped(self):
        # (C) and (W) Test 13.
        build = self.build()
        documents = self.documents(build)
        long_id, find = self.long_find(documents)
        result, runners, dims = self.find_with_dims(build, [[(qx.FIND_TOOL, find)]])
        self.assertEqual([[{"status": "accepted"}]], runners[0].replies)
        self.assertEqual([], result["questions"])
        self.assertEqual([[], []], [entry["question_ids"]
                                    for entry in result["shortlist"].values()])
        self.assertEqual(["The GEO find gave 4 items that the check cannot use, so "
                          "the check drops them: 2 questions, 1 question id of "
                          "subnatid1 and 1 question id of urban."], dims)
        for path in self.work.glob("sections/GEO/find/*.json"):
            path.unlink()
        result, runners = self.run_find(build, [
            [(PAGES_TOOL, {"document_id": long_id, "pages": [5]})],
            [(qx.FIND_TOOL, find)]])
        self.assertEqual(find, result)
        self.assertEqual("accepted", runners[0].replies[1][0]["status"])

    def test_a_logged_question_does_not_count_as_a_read(self):
        # (C) Test 13: a logged id on the page, with no read.
        build = self.build()
        documents = self.documents(build)
        long_id, find = self.long_find(documents)
        record = next(item for item in documents.manifest["documents"]
                      if item["id"] == long_id)
        questionnaire_log.append(self.work, [{
            "logged_at": "2026-10-01T00:00:00+00:00",
            "document_sha256": record["sha256"], "document_ref": record["ref"],
            "page": 5, "sheet": None, "kind": "question", "source": "find:LAB",
            "payload_revision": "a" * 64, "grounding": "verified",
            "item": geo.question("Q10", 5)}])
        # CHANGED (2026-10-27, check audit): the find failed with "page not
        # read". The check drops the question now (item FD-01), so the
        # logged id still does not count as a read: the question is gone.
        result, _runners, dims = self.find_with_dims(build, [[(qx.FIND_TOOL, find)]])
        self.assertNotIn("Q10", [item["id"] for item in result["questions"]])
        self.assertEqual(1, len(dims))

    def test_a_page_of_an_attached_pdf_needs_no_read(self):
        # (W) Test 13: Short.pdf and Long.pdf total 32 pages; with a limit
        # of 40 both are attached and the find needs no read.
        os.environ[session_limits.ATTACH_ENV] = "40"
        self.technical_pdf()
        build = self.build()
        documents = self.documents(build)
        self.assertTrue(documents.new_document)
        _long_id, find = self.long_find(documents)
        result, runners = self.run_find(build, [[(qx.FIND_TOOL, find)]])
        self.assertEqual(find, result)

    def test_a_layout_item_needs_its_row_in_a_shown_text(self):
        # (W) and (C) Test 13.
        book = self.technical_workbook()
        build = self.build()
        documents = self.documents(build)
        book_id = technical_id(documents, book.name)
        long_id, find = self.long_find(documents)
        find["questions"] = []
        find["shortlist"] = {
            "subnatid1": {"columns": ["Region"], "question_ids": []},
            "urban": {"columns": ["Urban_Rural"], "question_ids": []}}
        seen = dict(find, layout_variables=[{
            "name": "reg", "label": "Invented region code", "codes": [],
            "document_id": book_id, "page": 1, "sheet": "Codes"}])
        result, runners = self.run_find(build, [
            [(FILE_TOOL, {"document_id": book_id, "search": "reg"})],
            [(qx.FIND_TOOL, seen)]])
        self.assertEqual(seen, result)
        for path in self.work.glob("sections/GEO/find/*.json"):
            path.unlink()
        unseen = copy.deepcopy(seen)
        unseen["layout_variables"][0]["name"] = "set"
        unseen["layout_variables"][0]["label"] = "Invented settlement code"
        # CHANGED (2026-10-27, check audit): the find failed with "row not
        # read". The check drops the layout entry now (item FD-01, owner:
        # "checks flag, never block"), and the rest is accepted.
        result, _runners, dims = self.find_with_dims(build, [
            [(FILE_TOOL, {"document_id": book_id, "search": "reg"})],
            [(qx.FIND_TOOL, unseen)]])
        self.assertEqual([], result["layout_variables"])
        self.assertEqual(["The GEO find gave 1 item that the check cannot use, so "
                          "the check drops it: 1 layout entry."], dims)


class LastRequestTests(DocCase):
    def test_the_last_request_carries_the_notice(self):
        # (W) Test 14.
        self.set_questionnaires(("Long.pdf", text_pages(30)))
        build = self.build()
        long_id = self.documents(build).pdf_ids[0]
        # CHANGED (2026-10-20, find limit): the GEO find has 20 requests
        # (session_limits.find_requests), so the script reads pages 1 to 19
        # and the notice comes after request 19 for request 20. The test
        # read pages 1 to 9 and asserted 9 and 10, for the limit of 10.
        # Owner, 2026-10-20: "20* and tier 1 200".
        limit = session_limits.find_requests("GEO")
        self.assertEqual(20, limit)
        reads = [[(PAGES_TOOL, {"document_id": long_id, "pages": [page]})]
                 for page in range(1, limit)]
        find = geo.good_find(long_id)
        _result, runners = self.run_find(build, [*reads, [(qx.FIND_TOOL, find)]],
                                         runner=NoteRunner)
        self.assertEqual([(limit - 1, "This is the last request of this find. "
                                      "Submit the find now.")], runners[0].notes)
        lines = [json.loads(line) for line in next(
            (self.work / "request-log").glob("*.jsonl")).read_text().splitlines()]
        self.assertEqual([limit], [line["request_no"] for line in lines
                                   if line.get("last_request_notice")])
        # (C) A find that submitted gets no notice.
        for path in self.work.glob("sections/GEO/find/*.json"):
            path.unlink()
        _result, runners = self.run_find(build, [
            [(PAGES_TOOL, {"document_id": long_id, "pages": [1, 2]})],
            [(qx.FIND_TOOL, find)]], runner=NoteRunner)
        self.assertEqual([], runners[0].notes)


class SessionLineTests(DocCase):
    def test_a_find_shows_the_search_on_the_live_line(self):
        # (W) Section 16: the status hook of the find hears the search.
        self.set_questionnaires(("Long.pdf", text_pages(30)))
        build = self.build()
        long_id = self.documents(build).pdf_ids[0]
        told = []
        runners = []
        qx.find_or_load(self.root, build, section="GEO",
                        runner_factory=factory(runners, [
                            [(SEARCH_TOOL, {"query": "nothing of this kind"}),
                             (PAGES_TOOL, {"document_id": long_id,
                                           "pages": [1, 2]})],
                            [(qx.FIND_TOOL, geo.good_find(long_id))]]),
                        status=lambda **fields: told.append(fields))
        actions = [fields.get("action") for fields in told]
        self.assertIn("searching Long.pdf · page 1 of 30", actions)
        self.assertIn("reading pages 1-2 of Long.pdf", actions)
        # CHANGED (2026-11-12, document search): the assertion was that the
        # search gives no hit. No page holds every word of "nothing of this
        # kind", but the pages hold "of" and "kind", and such a search now
        # gives partial matches. The test now asserts that no hit is a full
        # match and that each hit names only those two words.
        hits = runners[0].replies[0][0]["results"]
        self.assertEqual({"partial"}, {hit["match"] for hit in hits})
        self.assertEqual([["of", "kind"]] * len(hits),
                         [hit["words"] for hit in hits])

    def test_an_image_read_after_a_text_read_is_progress(self):
        # (W) Section 3.1: a page read is new by its page and its form.
        built, _holder, _draft = session_tests.SectionSessionCase.make_session(
            self, lambda _dispatch: None)
        arguments = {"document_id": "labor-form", "pages": [1]}
        built.dispatch(PAGES_TOOL, arguments)
        built._observe_request({"request_no": 1, "status": "completed",
                                "outcomes": ["dispatched"]})
        built.dispatch(PAGES_TOOL, dict(arguments, image=True))
        built._observe_request({"request_no": 2, "status": "completed",
                                "outcomes": ["dispatched"]})
        self.assertEqual(0, built.consecutive_no_progress)
        # (C) The same text read again is no progress, and its reply names
        # the request of the first read.
        reply = json.loads(str(built.dispatch(PAGES_TOOL, arguments)))
        built._observe_request({"request_no": 3, "status": "completed",
                                "outcomes": ["dispatched"]})
        self.assertEqual(1, built.consecutive_no_progress)
        self.assertEqual("already read in request 1. Search the document to "
                         "see that text again.", reply["text_pages"][0]["reason"])


class RehydrateTests(DocCase):
    def test_a_lost_chain_reads_the_same_page_and_part_again(self):
        # (W) Test 12 and section 3.5: _rehydrate of a variable session
        # clears the page reads, the part reads, the read count and the
        # progress keys, also after the budget was spent.
        import test_file_reads as file_tests

        file_tests.add_files(self)
        runners: list = []
        # CHANGED (2026-10-05, option B): the variable session is the
        # generic VariableAgentSession with the row-unit gate of lstatus. The
        # class LstatusSession is gone with the pilot loop; the reads and
        # their rehydrate are the code of VariableAgentSession, so the test
        # checks the same code.
        built = section_session.VariableAgentSession(
            allowed_row_units=section_session.LSTATUS_ROW_UNITS,
            shared_payload=self.shared, task_payload=self.task,
            questionnaire_paths=section_session.resolve_questionnaire_paths(
                self.root, self.shared),
            categorical_profiles=self.categories,
            proposal_path=self.work / "p.json",
            request_log_path=self.work / "r.jsonl", attempt_id="lost",
            runner_factory=geo.factory(runners, []), output_root=self.work)
        provider = built.questionnaire_tools
        page = {"document_id": "labor-form", "pages": [1]}
        part = {"document_id": "layout", "part": 1}
        built.dispatch(PAGES_TOOL, page)
        built.dispatch(FILE_TOOL, part)
        provider.whole_read_chars = session_limits.FILE_READ_BUDGET_CHARS
        refused = json.loads(str(built.dispatch(PAGES_TOOL, page)))
        self.assertEqual("already_read", refused["text_pages"][0]["status"])
        built._rehydrate()
        self.assertEqual(0, provider.whole_read_chars)
        self.assertEqual(set(), built._evidence_reads)
        again = json.loads(str(built.dispatch(PAGES_TOOL, page)))
        self.assertIn("form", again["text_pages"][0])
        part_again = json.loads(str(built.dispatch(FILE_TOOL, part)))
        self.assertIn("text", part_again)


# CHANGED (2026-10-05, option B): the class ReadFailedLineTests is gone. It
# checked the two flag lines of the lstatus session after a failed read
# (lstatus_pilot.READ_FAILED_MESSAGE and READ_FAILED_LISTED_MESSAGE): the
# session then got the questionnaires in full or listed. The lstatus session
# is gone with lstatus_pilot.py. A failed read of LS now gives the
# find_failed cards with the reason of the read, as every failed find does
# (test_survey_run.LaborStatusAgentTests, a failed read gives find_failed
# cards and no fill). The lstatus review (2026-10-04), option B: "It removes
# the own loop, the own live line, the own read and the automatic revision
# of lstatus."


# ---------------------------------------------------------------------------
# no PDF tool when there is nothing to search (section 16)
# ---------------------------------------------------------------------------


class NoPdfTests(DocCase):
    def test_a_session_with_no_pdf_has_no_pdf_tool_and_no_prompt_line(self):
        build = self.build(questionnaires=False)
        runners = []
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=list(geo.GEO),
            find={"questions": [], "shortlist": {
                "subnatid1": {"columns": ["Region"], "question_ids": []},
                "urban": {"columns": ["Urban_Rural"], "question_ids": []}}},
            batch_id="b1",
            runner_factory=factory(runners, [[(SEARCH_TOOL, {"query": "x"})]]))
        runner = runners[0]
        self.assertNotIn(SEARCH_TOOL, tools_of(runner))
        self.assertNotIn(PAGES_TOOL, tools_of(runner))
        self.assertNotIn("search_questionnaire", runner.system)
        self.assertNotIn("read_questionnaire_pages", runner.system)
        reply = runner.replies[0][0]
        self.assertEqual("refused", reply["status"])
        self.assertTrue(reply["reason"].startswith(
            "This session does not offer that tool. Its tools are: "
            "read_column_profiles"))
        # The other direction: with a PDF the fill offers the tools and the
        # prompt names them.
        runners = []
        section_session.run_section_fill(
            self.root, self.build(), section="GEO", variables=list(geo.GEO),
            find=geo.good_find(), batch_id="b2",
            runner_factory=factory(runners, [PROFILES]))
        self.assertIn(SEARCH_TOOL, tools_of(runners[0]))
        self.assertIn("read_questionnaire_pages", runners[0].system)

    def test_the_lstatus_prompt_names_the_pdf_tools_only_when_offered(self):
        # CHANGED (2026-10-05, option B): the prompt of lstatus is the fill
        # prompt (section-fill.md), because the LS fill fills lstatus. It
        # was lstatus-specialist.md, which is gone with the lstatus session.
        # The assertions do not change.
        prompt = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        offered = section_session.prompt_for_tools(
            prompt, [{"name": PAGES_TOOL}, {"name": SEARCH_TOOL}])
        bare = section_session.prompt_for_tools(prompt, [])
        self.assertIn("read_questionnaire_pages", offered)
        self.assertNotIn("search_questionnaire", bare)
        self.assertNotIn("read_questionnaire_pages", bare)

    # Added (2026-10-02, document access, finish item 1). Owner, 2026-10-02:
    # "really there is a survey with no questionnaire but only codebook". The
    # sentences about Doc/Technical name no tool, so every session sees them,
    # and the PDF tools stay inside their tool blocks (section 16).
    TECHNICAL_ID = "An id that starts with `technical-` is a file of Doc/Technical."
    TECHNICAL_READ = ("Read a file of Doc/Technical when a variable needs a "
                      "codebook, a data layout or a classification that the "
                      "questionnaires do not give.")

    def test_a_fill_with_a_technical_table_and_no_pdf_sees_the_id_rule(self):
        # (W) A Technical table and no PDF: the fill offers the file tool,
        # its prompt says what a technical- id is, and it names no PDF tool.
        build = self.build(questionnaires=False)
        self.technical_workbook()
        book_id = technical_id(self.documents(build), "codebook.xlsx")
        self.assertTrue(book_id.startswith("technical-"))
        runners = []
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=list(geo.GEO),
            find={"questions": [], "shortlist": {
                "subnatid1": {"columns": ["Region"], "question_ids": []},
                "urban": {"columns": ["Urban_Rural"], "question_ids": []}}},
            batch_id="b1", runner_factory=factory(runners, [PROFILES]))
        tools = tools_of(runners[0])
        self.assertIn(book_id, tools[FILE_TOOL]["input_schema"]["properties"]
                      ["document_id"]["enum"])
        self.assertNotIn(SEARCH_TOOL, tools)
        self.assertNotIn(PAGES_TOOL, tools)
        system = " ".join(runners[0].system.split())
        self.assertIn(self.TECHNICAL_ID, system)
        self.assertNotIn(SEARCH_TOOL, system)
        self.assertNotIn(PAGES_TOOL, system)
        # (W) The other direction: with a PDF the fill sees the same sentence
        # and the PDF tools.
        runners = []
        section_session.run_section_fill(
            self.root, self.build(), section="GEO", variables=list(geo.GEO),
            find=geo.good_find(), batch_id="b2",
            runner_factory=factory(runners, [PROFILES]))
        system = " ".join(runners[0].system.split())
        self.assertIn(SEARCH_TOOL, tools_of(runners[0]))
        self.assertIn(self.TECHNICAL_ID, system)
        self.assertIn(PAGES_TOOL, system)

    def test_the_technical_sentences_show_for_every_tool_set(self):
        prompts = HERE.parent / "prompts"
        # CHANGED (2026-10-05, option B): lstatus-specialist.md is gone with
        # the lstatus session, so its case is gone. The LS fill reads
        # section-fill.md, which is the first case.
        cases = (("section-fill.md", self.TECHNICAL_ID),
                 ("section-find.md", self.TECHNICAL_READ),
                 ("lstatus-questionnaire-reader.md", self.TECHNICAL_READ))
        sets = ([FILE_TOOL], [PAGES_TOOL, SEARCH_TOOL, FILE_TOOL],
                [PAGES_TOOL, SEARCH_TOOL], [])
        for name, sentence in cases:
            text = (prompts / name).read_text(encoding="utf-8")
            for names in sets:
                with self.subTest(prompt=name, tools=names):
                    shown = section_session.prompt_for_tools(
                        text, [{"name": item} for item in names])
                    if sentence is not None:
                        self.assertIn(sentence, " ".join(shown.split()))
                    if PAGES_TOOL not in names:
                        # (C) No PDF tool name without the PDF tools.
                        self.assertNotIn(SEARCH_TOOL, shown)
                        self.assertNotIn(PAGES_TOOL, shown)


# ---------------------------------------------------------------------------
# the screen (test 18)
# ---------------------------------------------------------------------------


class ScreenTests(DocCase):
    def page(self, *, confirmation_only=False):
        lines = []
        screen = plan_page.Screen(say=lines.append)
        page = plan_page.PlanPage.__new__(plan_page.PlanPage)
        page.screen = screen
        page.tasks = mock.Mock(survey=self.root)
        page.confirmation_only = confirmation_only
        page.questionnaires()
        return lines

    def test_a_survey_with_technical_files_only(self):
        (self.questionnaires / "labor.pdf").unlink()
        self.technical_pdf()
        self.technical_workbook()
        self.assertIn("No questionnaire file. The agents can read 2 files in "
                      "Doc/Technical.", self.page())

    def test_the_words_of_an_attached_set_and_of_a_listed_pdf(self):
        self.set_questionnaires(("Main.pdf", text_pages(19)),
                                ("Demographic.pdf", text_pages(2, head="Demographic")),
                                ("Refusal.pdf", text_pages(2, head="Refusal")))
        self.technical_pdf()
        self.technical_workbook()
        lines = self.page()
        # CHANGED (reading by blocks): light PDFs use the shared mockup heading.
        self.assertIn("-- questionnaires ", "\n".join(lines))
        self.assertIn("19 pages   whole", "\n".join(lines))
        self.assertIn("Doc/Technical", "\n".join(lines))
        self.assertIn("2 files, read when an agent asks", "\n".join(lines))
        self.assertIn("3 files and 23 pages go to every find. After yes, a "
                      "separate question asks you to confirm them.",
                      " ".join(lines))
        os.environ[session_limits.ATTACH_ENV] = "0"
        lines = self.page()
        self.assertIn(plan_page.QUESTIONNAIRE_RULE_LISTED, "\n".join(lines))
        self.assertIn("19 pages, read when an agent asks", "\n".join(lines))
        self.assertIn("3 files and 23 pages are listed for every agent. After "
                      "yes, a separate question asks you to confirm them.",
                      " ".join(lines))
        self.assertIn("3 files and 23 pages are listed for every agent.",
                      self.page(confirmation_only=True))

    def test_two_files_still_need_the_typed_yes(self):
        # (C) Test 18: any answer but yes stops the run before a paid step.
        self.set_questionnaires(("Main.pdf", text_pages(19)),
                                ("Other.pdf", text_pages(19, head="Other")))
        for answers, goes_on in ((["no"], False), ([], False), (["yes"], True)):
            with self.subTest(answers=answers):
                lines = []
                screen = plan_page.Screen(
                    say=lines.append,
                    ask=lambda _prompt, held=list(answers): held.pop(0)
                    if held else None)
                self.assertEqual(goes_on, run_start.confirm_questionnaires(
                    self.root, screen))
                self.assertTrue(any(
                    "2 questionnaire files are listed for every agent (38 "
                    "pages). Confirm that they all belong to" in line
                    for line in lines))


class ConstantTests(unittest.TestCase):
    def test_the_technical_extensions_are_the_label_fill_ones(self):
        self.assertEqual(label_fill_sources.TECHNICAL_EXTENSIONS,
                         document_access.TECHNICAL_EXTENSIONS)

    def test_the_fold(self):
        self.assertEqual("line number", document_text.fold("  LINE\n Number "))
        self.assertEqual("linenumber", document_text.fold_tight("L I N E  N U M B E R"))
        self.assertEqual(document_text.fold("ทำงาน"),
                         document_text.fold("ทํางาน"))


if __name__ == "__main__":
    unittest.main()
