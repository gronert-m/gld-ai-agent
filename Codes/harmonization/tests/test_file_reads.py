"""Tests of the file tool: the search, one read per part and the read budget.

Added (2026-10-01, B4a items 9 to 11). Owner's items (SPEC.md):
"read_questionnaire_file takes an optional search text and returns only the
matching rows, with a few rows around them." "A second read of the same file
and the same part returns 'already read in request N'. A different sheet, or
the next part of a file that the 20,000-character limit cut, stays allowed."
"A soft read budget per session for whole-file reads only, never for
searches. Start at about 60,000 characters per session (an estimate to tune
from the request logs). The refusal says: 'Search the file for the variable
name or the question id.'" On THA the lstatus specialist made 35
read_questionnaire_file calls, and one request grew from about 25,000 to
195,000 input tokens.

CHANGED (2026-10-02, document access): seven assertions of the "already
read" text now hold the longer text of spec section 3.4, from the owner's
plan (PLAN.md): "already read in request N. Search the file to see those
rows again." What the tests check does not change: a repeated part is still
refused with the request of its first read.

Every survey, workbook, sheet, variable name, label, code and line in here
is invented. The layout workbook has 3 sheets with 120 made-up variables
each and 4 made-up codes each. No model call and no network call happen:
the runners are scripted. Each rule is tested in both directions.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import survey_tools  # noqa: E402
import test_section_session as session_tests  # noqa: E402

FILE_TOOL = section_session.FILE_TOOL
# The sheets of the invented layout and the prefix of their variable names.
SHEETS = (("Record1", "vRec"), ("Data Layout", "vDat"), ("Rec'3", "vRth"))
SEARCH_WORD = "vRec007"


def layout_workbook(path: Path) -> Path:
    """An invented data layout: 3 sheets, 120 made-up variables each, with
    4 made-up codes each."""
    import openpyxl  # noqa: PLC0415

    book = openpyxl.Workbook()
    for index, (title, prefix) in enumerate(SHEETS):
        sheet = book.active if index == 0 else book.create_sheet()
        sheet.title = title
        sheet.append(["Variable", "Label", "Code", "Code label"])
        for number in range(120):
            sheet.append([f"{prefix}{number:03d}",
                          f"Made-up label number {number} of {title}", None,
                          None])
            for code in range(1, 5):
                sheet.append([None, None, code, f"made-up answer {code}"])
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    return path


def file_entry(path: Path, survey: Path, document_id: str) -> dict:
    data = path.read_bytes()
    return {"id": document_id, "ref": path.relative_to(survey).as_posix(),
            "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def add_files(case, *extra: tuple[str, str]) -> None:
    """List the invented workbook, notes.txt and the extra text files in the
    payload of a SectionSessionCase, and point its task at the new payload."""
    folder = case.root / "Doc" / "Questionnaires"
    case.layout = layout_workbook(folder / "DataLayout.xlsx")
    notes = folder / "notes.txt"
    notes.write_text("Invented note one.\nInvented note two.\n", encoding="utf-8")
    entries = [file_entry(case.layout, case.root, "layout"),
               file_entry(notes, case.root, "notes")]
    for document_id, text in extra:
        path = folder / f"{document_id}.txt"
        path.write_text(text, encoding="utf-8")
        entries.append(file_entry(path, case.root, document_id))
    case.shared["questionnaires"]["files"] = entries
    case.task["shared_payload"]["sha256"] = session_tests._shared_sha(case.shared)


def read(document_id="layout", **arguments):
    return (FILE_TOOL, {"document_id": document_id, **arguments})


class FileReadCase(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        add_files(self)
        self.work = self.root / "Work" / "harmonization"

    def provider(self):
        return section_session.QuestionnaireToolProvider(
            self.shared,
            section_session.resolve_questionnaire_paths(self.root, self.shared))

    @staticmethod
    def call(provider, request=None, document_id="layout", **arguments):
        found = provider.file_read({"document_id": document_id, **arguments},
                                   request=request)
        return json.loads(found.reply), found


class SearchTests(FileReadCase):
    def test_a_search_gives_the_match_and_three_rows_around_it(self):
        reply, found = self.call(self.provider(), search=SEARCH_WORD)
        self.assertTrue(found.fresh)
        self.assertEqual((1, 1), (reply["matches"], reply["shown"]))
        places = [line.split("]")[0] + "]" for line in reply["text"].split("\n")]
        # vRec007 is in row 37 of Record1 (row 1 is the header).
        self.assertEqual([f"[Record1 row {row}]" for row in range(34, 41)],
                         places)
        self.assertNotIn("[Record1 row 47]", reply["text"])
        self.assertNotIn("Data Layout", reply["text"])
        self.assertNotIn("Rec'3", reply["text"])
        self.assertNotIn("note", reply)
        self.assertIn("page 1", reply["citation"])

    def test_the_rows_around_a_match_stay_inside_its_sheet(self):
        # vDat000 is in row 2 of Data Layout. Three rows before it would
        # reach the last rows of Record1.
        reply, _found = self.call(self.provider(), search="vDat000")
        lines = reply["text"].split("\n")
        self.assertEqual("[Data Layout row 1]", lines[0].split("]")[0] + "]")
        self.assertEqual(5, len(lines))
        self.assertNotIn("Record1", reply["text"])
        # The other direction: a whole read of the file crosses the sheets.
        self.assertIn("[Record1 row 601]", self.provider().file_text("layout"))

    def test_a_search_with_no_match_gives_an_empty_text(self):
        reply, found = self.call(self.provider(), search="nothing-of-this-kind")
        self.assertTrue(found.fresh)
        self.assertEqual((0, 0, ""), (reply["matches"], reply["shown"],
                                      reply["text"]))
        self.assertNotIn("note", reply)

    def test_many_matches_show_twelve_within_one_part(self):
        reply, _found = self.call(self.provider(), search="made-up answer")
        self.assertEqual(3 * 120 * 4, reply["matches"])
        self.assertEqual(section_session.FILE_SEARCH_MATCHES, reply["shown"])
        self.assertEqual(section_session.FILE_SEARCH_MORE, reply["note"])
        self.assertLessEqual(len(reply["text"]), section_session.FILE_PART_CHARS)

    def test_windows_that_touch_become_one_and_far_windows_get_a_separator(self):
        provider = self.provider()
        # vRec000 to vRec009 are 5 rows apart, so their windows touch.
        near, _found = self.call(provider, search="vRec00")
        self.assertEqual(10, near["matches"])
        self.assertNotIn("...", near["text"].split("\n"))
        # Label numbers 7 and 17 of Record1 are 50 rows apart.
        far, _found = self.call(provider, search="number 7 of record1")
        lines = far["text"].split("\n")
        self.assertEqual("...", lines[7])
        self.assertIn("A: vRec007", lines[3])
        self.assertIn("A: vRec017", lines[11])
        # 21 label numbers of Record1 hold a 7. The first 12 show (7 to 74),
        # and the later ones are left out, although the text has room.
        self.assertEqual((21, 12), (far["matches"], far["shown"]))
        self.assertEqual(section_session.FILE_SEARCH_MORE, far["note"])
        self.assertIn("A: vRec074", far["text"])
        self.assertNotIn("A: vRec117", far["text"])
        self.assertLess(len(far["text"]), section_session.FILE_PART_CHARS // 2)

    def test_a_search_in_one_sheet_and_with_two_words(self):
        provider = self.provider()
        reply, _found = self.call(provider, search="made-up answer 1",
                                  sheet="Data Layout")
        self.assertEqual(120, reply["matches"])
        self.assertTrue(all(line.startswith("[Data Layout row ")
                            for line in reply["text"].split("\n")))
        # A row matches only when it holds every word.
        one, _found = self.call(provider, search="answer", sheet="Data Layout")
        both, _found = self.call(provider, search="answer 3", sheet="Data Layout")
        self.assertEqual(480, one["matches"])
        self.assertEqual(120, both["matches"])

    def test_a_search_does_not_count_toward_the_budget(self):
        provider = self.provider()
        for word in ("made-up answer", "label", "vDat", "vRth"):
            self.call(provider, search=word)
        self.assertEqual(0, provider.whole_read_chars)


class PartTests(FileReadCase):
    def test_the_parts_are_whole_rows_within_the_limit(self):
        provider = self.provider()
        parts = provider.parts("layout", None)
        self.assertEqual(5, len(parts))
        whole = provider.file_text("layout")
        self.assertEqual(whole, "\n".join(parts))
        rows = set(whole.split("\n"))
        for text in parts:
            self.assertLessEqual(len(text), section_session.FILE_PART_CHARS)
            self.assertTrue(rows.issuperset(text.split("\n")))
        # The quote check reads the whole file as page 1, with no cap.
        self.assertEqual(whole, provider.page_text("layout", 1))
        self.assertGreater(len(whole), survey_tools.MAX_TEXT_CHARS)
        reply, found = self.call(provider, part=6)
        self.assertFalse(found.fresh)
        self.assertEqual({"status": "refused", "reason": (
            "Part 6 does not exist: the text has 5 parts.")}, reply)

    def test_a_part_is_read_once_per_session(self):
        provider = self.provider()
        first, found = self.call(provider, request=1, part=1)
        self.assertTrue(found.fresh)
        self.assertEqual(provider.parts("layout", None)[0], first["text"])
        self.assertEqual((1, 5, ["Record1", "Data Layout", "Rec'3"]),
                         (first["part"], first["parts"], first["sheets"]))
        self.assertEqual("Part 1 of 5. Ask for part 2 to read further, or "
                         "search the file.", first["next"])
        again, found = self.call(provider, request=2, part=1)
        self.assertFalse(found.fresh)
        self.assertEqual({"status": "already_read", "document_id": "layout",
                          "sheet": None, "part": 1,
                          "reason": "already read in request 1. Search the "
                                    "file to see those rows again."}, again)
        # The same part twice in one request.
        fresh = self.provider()
        self.call(fresh, request=1)
        twice, _found = self.call(fresh, request=1)
        self.assertEqual("already read in request 1. Search the file to see "
                         "those rows again.", twice["reason"])
        self.assertNotIn("text", twice)
        # A direct call with no request number.
        direct = self.provider()
        self.call(direct)
        repeat, _found = self.call(direct)
        self.assertEqual(section_session.FILE_ALREADY_READ_CALL,
                         repeat["reason"])

    def test_the_next_part_another_sheet_and_a_new_session_stay_allowed(self):
        provider = self.provider()
        self.call(provider, request=1, part=1)
        second, found = self.call(provider, request=1, part=2)
        self.assertTrue(found.fresh)
        self.assertEqual(provider.parts("layout", None)[1], second["text"])
        sheet, found = self.call(provider, request=2, sheet="Data Layout")
        self.assertTrue(found.fresh)
        self.assertTrue(sheet["text"].startswith("[Data Layout row 1]"))
        self.assertEqual("Data Layout", sheet["sheet"])
        last, _found = self.call(provider, request=2, part=5)
        self.assertNotIn("next", last)
        again, found = self.call(self.provider(), request=1, part=1)
        self.assertTrue(found.fresh)
        self.assertIn("text", again)

    def test_an_unknown_sheet_and_a_sheet_on_a_text_file_are_refused(self):
        provider = self.provider()
        reply, found = self.call(provider, sheet="Record 9")
        self.assertFalse(found.fresh)
        self.assertEqual({"status": "refused", "reason": (
            "This file has no sheet with that name. Its sheets are: "
            "Record1, Data Layout, Rec'3.")}, reply)
        reply, found = self.call(provider, document_id="notes", sheet="Record1")
        self.assertFalse(found.fresh)
        self.assertEqual({"status": "refused",
                          "reason": "This file has no sheets. Leave out sheet."},
                         reply)
        # The other direction: a text file reads whole, and a known sheet
        # with a quote in its name reads.
        notes, found = self.call(provider, document_id="notes")
        self.assertTrue(found.fresh)
        self.assertEqual("[line 1] Invented note one.\n"
                         "[line 2] Invented note two.", notes["text"])
        self.assertNotIn("sheets", notes)
        quoted, _found = self.call(provider, sheet="Rec'3")
        self.assertTrue(quoted["text"].startswith("[Rec'3 row 1]"))
        self.assertEqual({"Rec'3", "Record1", "Data Layout"},
                         set(provider.sheet_names()["layout"]))
        self.assertNotIn("notes", provider.sheet_names())
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "Unknown questionnaire file id"):
            provider.file_read({"document_id": "labor-form"})


class BudgetTests(FileReadCase):
    def test_whole_reads_stop_after_the_budget_and_searches_go_on(self):
        provider = self.provider()
        budget = section_session.FILE_READ_BUDGET_CHARS
        texts = []
        for part in range(1, 5):
            before = provider.whole_read_chars
            self.assertLess(before, budget)
            reply, found = self.call(provider, request=part, part=part)
            self.assertTrue(found.fresh)
            texts.append(reply["text"])
            self.assertEqual(before + len(reply["text"]),
                             provider.whole_read_chars)
        # Parts 1 to 3 hold fewer than 60,000 characters, so part 4 starts
        # and crosses the budget. Part 5 is refused.
        self.assertLess(sum(map(len, texts[:3])), budget)
        self.assertGreaterEqual(provider.whole_read_chars, budget)
        refused, found = self.call(provider, request=5, part=5)
        self.assertFalse(found.fresh)
        self.assertEqual("refused", refused["status"])
        self.assertEqual(
            "The whole-file reads of this session reached 60,000 characters. "
            "Search the file for the variable name or the question id.",
            refused["reason"])
        self.assertLess(provider.whole_read_chars,
                        budget + section_session.FILE_PART_CHARS)
        # A sheet read is a whole read too, and a search still works.
        sheet, _found = self.call(provider, request=5, sheet="Rec'3")
        self.assertEqual("refused", sheet["status"])
        searched, found = self.call(provider, request=5, search=SEARCH_WORD)
        self.assertTrue(found.fresh)
        self.assertEqual(1, searched["matches"])

    def test_the_read_that_crosses_the_budget_returns_in_full(self):
        provider = self.provider()
        provider.whole_read_chars = 50_000
        reply, found = self.call(provider, request=1, part=1)
        self.assertTrue(found.fresh)
        self.assertEqual(provider.parts("layout", None)[0], reply["text"])
        self.assertGreater(len(reply["text"]), 10_000)

    def test_three_small_files_read_whole_get_no_refusal(self):
        session_tests.SectionSessionCase.setUp(self)
        add_files(self, *[(f"small{number}", "Invented line.\n" * 900)
                          for number in range(1, 4)])
        provider = self.provider()
        for number in range(1, 4):
            reply, found = self.call(provider, request=1,
                                     document_id=f"small{number}")
            self.assertTrue(found.fresh)
            self.assertIn("Invented line.", reply["text"])
        self.assertLess(provider.whole_read_chars,
                        section_session.FILE_READ_BUDGET_CHARS)


class SessionTests(FileReadCase):
    def test_the_fill_counts_a_new_part_as_progress_and_a_repeat_as_none(self):
        build = geo.write_geo_payload(self, shared=geo.geo_shared(self))
        runners: list = []
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=list(geo.GEO),
            find=geo.good_find(), batch_id="b1",
            runner_factory=geo.factory(runners, [
                [read(part=1)], [read(part=1), read(part=2)], [read(part=1)]]))
        runner = runners[0]
        session = runner.dispatch.__self__
        self.assertIsInstance(session, section_session.SectionFillSession)
        self.assertIn("text", runner.replies[0][0])
        self.assertEqual("already read in request 1. Search the file to "
                         "see those rows again.",
                         runner.replies[1][0]["reason"])
        self.assertIn("text", runner.replies[1][1])
        self.assertEqual("already read in request 1. Search the file to "
                         "see those rows again.",
                         runner.replies[2][0]["reason"])
        # Request 2 made progress (a new part), so only request 3 counts.
        self.assertEqual(3, session.observed_requests)
        self.assertEqual(1, session.consecutive_no_progress)

    def test_the_tha_pattern_stays_within_the_budget(self):
        names = [title for title, _prefix in SHEETS]
        calls = [read(part=1), read(part=2), read(part=1),
                 read(sheet=names[0]), read(sheet=names[0], part=2),
                 read(part=3), read(part=2),
                 read(part=4), read(part=5), read(sheet=names[1]),
                 read(sheet=names[1], part=2), read(part=1),
                 read(sheet=names[2]), read(sheet=names[2], part=2)]
        script = [calls[:7], calls[7:14], calls[:7], calls[7:14], calls[:7]]
        self.assertEqual(35, sum(len(request) for request in script))
        runners: list = []
        built = section_session.VariableAgentSession(allowed_row_units=section_session.LSTATUS_ROW_UNITS, 
            shared_payload=self.shared, task_payload=self.task,
            questionnaire_paths=section_session.resolve_questionnaire_paths(
                self.root, self.shared),
            categorical_profiles=self.categories,
            proposal_path=self.work / "p.json",
            request_log_path=self.work / "r.jsonl", attempt_id="tha-like",
            runner_factory=geo.factory(runners, script),
            output_root=self.work)
        runner = runners[0]
        runner.run_turn(built._initial_text)
        first: dict = {}
        total = 0
        repeats = 0
        for number, (request, replies) in enumerate(
                zip(script, runner.replies), start=1):
            for (_name, arguments), reply in zip(request, replies):
                key = (arguments.get("sheet"), arguments.get("part", 1))
                if "text" in reply:
                    self.assertNotIn(key, first)
                    first[key] = number
                    total += len(reply["text"])
                elif reply.get("status") == "already_read":
                    repeats += 1
                    self.assertEqual(f"already read in request {first[key]}. "
                                     "Search the file to see those rows again.",
                                     reply["reason"])
        self.assertGreater(repeats, 0)
        self.assertLessEqual(total, section_session.FILE_READ_BUDGET_CHARS
                             + section_session.FILE_PART_CHARS)
        # The session stopped by its own rule: three requests with no
        # progress after the budget was spent.
        self.assertEqual(section_session.MAX_CONSECUTIVE_NO_PROGRESS,
                         built.consecutive_no_progress)
        self.assertLess(runner.requests, len(script))

    def test_the_find_and_the_read_count_each_part_once(self):
        script = [[read(part=1)], [read(part=2)], [read(part=1)]]
        runners: list = []
        with self.assertRaises(section_session.SectionSessionError):
            qx.find_or_load(self.root, geo.write_geo_payload(
                self, shared=geo.geo_shared(self)), section="GEO",
                runner_factory=geo.factory(runners, script))
        reader_runners: list = []
        reader = qx.QuestionnaireReadSession(
            shared_payload=self.shared, task_payload=self.task,
            questionnaire_paths=section_session.resolve_questionnaire_paths(
                self.root, self.shared),
            request_log_path=self.work / "r.jsonl", output_root=self.work,
            attempt_id="read-1",
            runner_factory=geo.factory(reader_runners, script))
        reader.runner.run_turn(reader._initial_text)
        for runner in (runners[0], reader_runners[0]):
            with self.subTest(agent=type(runner.dispatch.__self__).__name__):
                session = runner.dispatch.__self__
                self.assertEqual(3, session.observed_requests)
                # Requests 1 and 2 made progress; request 3 repeated part 1.
                self.assertEqual(1, session.consecutive_no_progress)
                self.assertEqual("already read in request 1. Search the file "
                                 "to see those rows again.",
                                 runner.replies[2][0]["reason"])
                self.assertEqual({("layout", None, 1), ("layout", None, 2)},
                                 session._file_reads)

    def test_the_live_line_and_the_log_never_show_the_search_text(self):
        told: list = []
        runners: list = []
        built = section_session.VariableAgentSession(allowed_row_units=section_session.LSTATUS_ROW_UNITS, 
            shared_payload=self.shared, task_payload=self.task,
            questionnaire_paths=section_session.resolve_questionnaire_paths(
                self.root, self.shared),
            categorical_profiles=self.categories,
            proposal_path=self.work / "p.json",
            request_log_path=self.work / "requests.jsonl", attempt_id="live",
            runner_factory=geo.factory(runners, [
                [read(search=SEARCH_WORD), read(part=2), read(part=1)]]),
            output_root=self.work, status=lambda **fields: told.append(fields))
        runners[0].run_turn(built._initial_text)
        actions = [fields["action"] for fields in told if "action" in fields]
        self.assertEqual(["searching DataLayout.xlsx",
                          "reading part 2 of DataLayout.xlsx",
                          "reading DataLayout.xlsx"], actions)
        self.assertIn(SEARCH_WORD, runners[0].replies[0][0]["text"])
        self.assertNotIn(SEARCH_WORD, json.dumps(told))
        log = (self.work / "requests.jsonl").read_text(encoding="utf-8")
        self.assertIn(FILE_TOOL, log)
        self.assertNotIn(SEARCH_WORD, log)


class ToolSchemaTests(unittest.TestCase):
    def test_the_schema_and_the_description_follow_the_constants(self):
        tool = section_session._file_tool_schema(["layout", "notes"])
        schema = tool["input_schema"]
        self.assertEqual(["document_id"], schema["required"])
        self.assertEqual({"document_id", "search", "sheet", "part"},
                         set(schema["properties"]))
        self.assertEqual({"type": "integer", "minimum": 1},
                         schema["properties"]["part"])
        self.assertEqual(section_session.MAX_QUERY_CHARS,
                         schema["properties"]["search"]["maxLength"])
        self.assertEqual(
            "Read one listed questionnaire file that is not a PDF, such as a "
            "sheet, a Word file or a text file. With search, it returns only "
            "the rows that hold every word of the search text, with 3 rows "
            "before and after each, at most 12 matches. A search is always "
            "allowed, and part is then ignored. Without search, it returns one "
            "part of the text of at most 20,000 characters; part 2 and on hold "
            "the rest, and sheet reads one sheet of a workbook. Each part is "
            "read once per session, and the whole-file reads of a session stop "
            "at about 60,000 characters. Cite the file as page 1.",
            tool["description"])
        self.assertEqual(survey_tools.MAX_TEXT_CHARS,
                         section_session.FILE_PART_CHARS)
        self.assertEqual(60_000, session_limits.FILE_READ_BUDGET_CHARS)
        self.assertEqual(session_limits.FILE_READ_BUDGET_CHARS,
                         section_session.FILE_READ_BUDGET_CHARS)

    def test_the_texts_are_the_texts_of_the_plan(self):
        self.assertEqual("already read in request {request}. Search the file "
                         "to see those rows again.",
                         section_session.FILE_ALREADY_READ)
        self.assertEqual("already read in an earlier call. Search the file to "
                         "see those rows again.",
                         section_session.FILE_ALREADY_READ_CALL)
        self.assertEqual("More rows match. Search with more words, or name a "
                         "sheet.", section_session.FILE_SEARCH_MORE)
        self.assertEqual("Part {part} does not exist: the text has {parts}.",
                         section_session.FILE_NO_PART)
        for text in (section_session.FILE_BUDGET_REFUSAL,
                     section_session.FILE_UNKNOWN_SHEET,
                     section_session.FILE_NOT_A_WORKBOOK,
                     section_session.FILE_NEXT):
            self.assertNotIn("—", text)


if __name__ == "__main__":
    unittest.main()
