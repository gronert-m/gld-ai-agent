"""The preamble step: the code fields, the documents step, the defaults, the
screen, the record and the export (Added 2026-11-12, preamble).

Every column, id, count, document answer and name in here is invented. The
survey is the invented survey of the export tests. A scripted runner answers
the documents step, so no model call and no network call happen. Stata is
real where the export runs.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import export_do
import export_run
import harmonize
import plan_page
import preamble
import readiness_chat
import session_limits
import template_adapter

BASE = "e32dcf01"
# Invented ids: 4317 households and 9126 persons.
HHID = [f"HX{number:05d}Q" for number in range(4317)] * 2 + [None]
PID = [f"PX{number:05d}Z" for number in range(9126)]
PANEL = {"verdict": "rotation_panel", "household_grain": ["hhid", "quarter"],
         "columns": [{"column": "quarter", "width": 1}]}
KEPT_PANEL = {"verdict": "rotation_panel", "household_grain": ["hhid"], "columns": []}


def facts(**values):
    return {"values": values, "rows": 12, "name": "TST_2024_LFS_V01_M_V01_A_GLD_ALL.do",
            "locals": {"country": "TST", "survey": "LFS", "year": "2024"}, "shared": None}


def template_preamble() -> str:
    """Lines 1 to 37 of the template, after the export put "Not filled in"
    in each open field."""
    text = template_adapter.DEFAULT_TEMPLATE.read_text(encoding="utf-8")
    head = "\n".join(text.splitlines()[:37]) + "\n"
    return re.sub(r"\[[^\]\n]*\]", preamble.NOT_FILLED, head)


def line_of(text: str, field: str) -> str:
    return next(line for line in text.splitlines() if line.startswith(f"<_{field}_>"))


def value_of(text: str, field: str) -> str:
    line = line_of(text, field)
    return line[len(f"<_{field}_>"):line.rindex("<")].strip()


def screen_with(*answers):
    lines, held = [], list(answers)

    def ask(prompt):
        answer = held.pop(0) if held else None
        lines.append(prompt + ("" if answer is None else answer))
        return answer

    return plan_page.Screen(say=lines.append, ask=ask, plain=True), lines, held


class FakeModel:
    """The scripted documents agent: one search, one page read, then the
    answers. ``seen`` holds every text that a model would get."""

    def __init__(self, answers):
        self.answers = answers
        self.seen: list[str] = []
        self.replies: list[dict] = []
        self.limit = None
        self.built = 0

    def factory(self, provider, system, tools, dispatch, *, observer=None):
        model = self
        model.built += 1
        model.seen += [system, json.dumps(tools)]

        class Runner:
            def configure_limits(self, *, max_requests, should_stop):
                model.limit = max_requests

            def run_turn(self, text, *, retry_text=None):
                model.seen.append(text)
                opening = json.loads(text)
                document = opening["documents"][0]["document_id"]
                calls = [("search_questionnaire", {"query": "work"}),
                         ("read_questionnaire_pages", {"document_id": document, "pages": [1]}),
                         *[(preamble.TOOL, {"answers": batch})
                           for batch in model.answers(opening, document)]]
                for number, (name, arguments) in enumerate(calls, start=1):
                    reply = str(dispatch(name, arguments))
                    model.seen.append(reply)
                    if name == preamble.TOOL:
                        model.replies.append(json.loads(reply))
                    observer({"request_no": number, "status": "completed",
                              "tool_calls": [name]})
                return "done"

            def usage(self):
                return {"requests": len(model.replies) + 2}

        return Runner()


def found(field, value, document, page=1):
    return {"field": field, "found": True, "value": value, "document_id": document,
            "page": page}


def not_found(field):
    return {"field": field, "found": False, "value": None, "document_id": None, "page": None}


def document_answers(opening, document):
    """Invented answers: the office, the currency and the months are in the
    document, and the other fields are not."""
    given = {"Source of dataset": "Statistics Office of Testland",
             "Currency": "Testland crown (TLC)",
             "Data collection from": "03/2024", "Data collection to": "09/2024"}
    return [[found(item["field"], given[item["field"]], document)
             if item["field"] in given else not_found(item["field"])
             for item in opening["fields"]]]


def nothing_found(opening, document):
    return [[not_found(item["field"]) for item in opening["fields"]]]


class CodeFieldTests(unittest.TestCase):
    def test_months_come_from_the_approved_month_and_year(self):
        months = [11, 12.0, 1, None, 2, 14]
        years = [2023, 2023, 2024, 2024, None, 2024]
        self.assertEqual(("11/2023", "01/2024"), preamble.collection_months(months, years))
        code = preamble.code_fields(facts(int_month=months, int_year=years))
        self.assertEqual(("11/2023", "approved int_month and int_year"),
                         code["Data collection from"])
        self.assertEqual("01/2024", code["Data collection to"][0])

    def test_no_month_when_one_of_the_two_has_no_value(self):
        self.assertIsNone(preamble.collection_months([3, 4], [None, float("nan")]))
        self.assertIsNone(preamble.collection_months(None, [2024]))
        for values in ({"int_month": [3, 4]}, {"int_year": [2024, 2024]}, {}):
            code = preamble.code_fields(facts(**values))
            self.assertIsNone(code["Data collection from"])
            self.assertIsNone(code["Data collection to"])

    def test_counts_come_from_the_distinct_hhid_and_pid(self):
        code = preamble.code_fields(facts(hhid=HHID, pid=PID))
        self.assertEqual(("4317", "data, distinct hhid"), code["Sample size (HH)"])
        self.assertEqual(("9126", "data, distinct pid"), code["Sample size (IND)"])

    def test_the_person_count_is_the_row_count_when_pid_is_not_approved(self):
        code = preamble.code_fields(facts(hhid=HHID))
        self.assertEqual(("12", "data, row count"), code["Sample size (IND)"])
        code = preamble.code_fields(facts())
        self.assertIsNone(code["Sample size (HH)"])
        self.assertEqual("12", code["Sample size (IND)"][0])

    def test_a_rotation_panel_says_what_each_count_is(self):
        code = preamble.code_fields(facts(hhid=HHID, pid=PID), PANEL)
        self.assertEqual("4317 households, each counted once over the periods "
                         "(rotation panel)", code["Sample size (HH)"][0])
        self.assertEqual("9126 distinct values of pid over all periods (rotation panel)",
                         code["Sample size (IND)"][0])
        kept = preamble.code_fields(facts(hhid=HHID), KEPT_PANEL)
        self.assertEqual("4317 distinct values of hhid over all periods (rotation panel)",
                         kept["Sample size (HH)"][0])
        self.assertEqual("12 records over all periods (rotation panel)",
                         kept["Sample size (IND)"][0])
        # A survey that is no rotation panel gets the number alone.
        plain = preamble.code_fields(facts(hhid=HHID), {"verdict": "single_period"})
        self.assertEqual("4317", plain["Sample size (HH)"][0])

    def test_the_versions_come_from_the_approved_cards(self):
        code = preamble.code_fields(facts(
            icls_v=["ICLS-13"] * 3, isco_version=["isco_2008", None, "isco_2008"],
            isic_version=["isic_4"], isced_version=["isced_2011"]))
        self.assertEqual(("ICLS-13", "approved card of icls_v"), code["ICLS Version"])
        self.assertEqual("ISCO-08", code["ISCO Version"][0])
        self.assertEqual("ISIC Rev. 4", code["ISIC Version"][0])
        self.assertEqual("ISCED-2011", code["ISCED Version"][0])
        self.assertEqual("ISCO-88", preamble.version_text("isco_1988"))
        self.assertEqual("ISIC Rev. 3.1", preamble.version_text("isic_3.1"))
        # A run with no approved version leaves the field open.
        none = preamble.code_fields(facts(isco_version=[None, ""]))
        for field in preamble.VERSIONS:
            self.assertIsNone(none[field])


class RecordTests(unittest.TestCase):
    def record(self, answers=None, read=True, **values):
        held = facts(**values)
        return preamble.build(held, preamble.code_fields(held), answers or {}, read=read)

    def entry(self, record, field):
        return next(item for item in record["fields"] if item["field"] == field)

    def test_the_owner_defaults_fill_what_the_documents_do_not_give(self):
        record = self.record({field: {"found": False} for field in preamble.DOCUMENT_FIELDS})
        self.assertEqual([*preamble.FIELDS], [item["field"] for item in record["fields"]])
        for field, value in (("Application", "Stata 19"),
                             ("Author(s)", "World Bank Jobs Group (gld@worldbank.org)"),
                             ("Sampling method", "Two-stage sampling design"),
                             ("Source of dataset", "National Statistics Office of TST")):
            entry = self.entry(record, field)
            self.assertEqual((value, "default"), (entry["value"], entry["set_by"]))
        for field in ("Sampling method", "Source of dataset"):
            self.assertEqual("default, not from a document", self.entry(record, field)["source"])
        for field in ("OCCUP National", "INDUS National", "Currency",
                      "Geographic coverage", "Study ID", "Data collection from"):
            entry = self.entry(record, field)
            self.assertEqual(("Not filled in", "nobody", "not found in the documents"),
                             (entry["value"], entry["set_by"], entry["source"]))

    def test_a_document_answer_has_its_document_and_page(self):
        record = self.record({
            "Sampling method": {"found": True, "value": "Stratified  two-stage\nsample",
                                "file": "Report.pdf", "page": 12},
            "OCCUP National": {"found": True, "value": "TSCO-2015", "file": "codes.xlsx",
                               "page": None}})
        entry = self.entry(record, "Sampling method")
        self.assertEqual("Stratified two-stage sample", entry["value"])
        self.assertEqual(("documents", "Report.pdf", 12, "Report.pdf, page 12"),
                         (entry["set_by"], entry["document"], entry["page"], entry["source"]))
        self.assertEqual("codes.xlsx", self.entry(record, "OCCUP National")["source"])

    def test_the_code_value_wins_over_a_document_answer(self):
        record = self.record({"Data collection from": {"found": True, "value": "01/2020",
                                                       "file": "Report.pdf", "page": 2}},
                             int_month=[5, 6], int_year=[2024, 2024])
        entry = self.entry(record, "Data collection from")
        self.assertEqual(("05/2024", "code", "05/2024"),
                         (entry["value"], entry["set_by"], entry["code_value"]))

    def test_documents_not_read_is_said_in_the_source(self):
        record = self.record(read=False)
        self.assertEqual("the documents were not read", self.entry(record, "Currency")["source"])
        self.assertEqual("Two-stage sampling design",
                         self.entry(record, "Sampling method")["value"])
        self.assertEqual("no approved value", self.entry(record, "ISCO Version")["source"])

    def test_write_puts_each_value_on_the_line_of_its_tag(self):
        record = self.record({"Currency": {"found": True, "value": "Testland crown (TLC)",
                                           "file": "Report.pdf", "page": 3}},
                             hhid=HHID, pid=PID, int_month=[3, 9], int_year=[2024, 2024],
                             icls_v=["ICLS-13"], isco_version=["isco_2008"],
                             isic_version=["isic_4"])
        before = template_preamble()
        after = preamble.write(before, record)
        self.assertEqual(len(before.splitlines()), len(after.splitlines()))
        expected = {"Application": "Stata 19", "Country": "TST", "Survey Title": "LFS",
                    "Survey Year": "2024", "Study ID": "Not filled in",
                    "Data collection from": "03/2024", "Data collection to": "09/2024",
                    "Source of dataset": "National Statistics Office of TST",
                    "Sample size (HH)": "4317", "Sample size (IND)": "9126",
                    "Sampling method": "Two-stage sampling design",
                    "Geographic coverage": "Not filled in", "Currency": "Testland crown (TLC)",
                    "ICLS Version": "ICLS-13", "ISCED Version": "Not filled in",
                    "ISCO Version": "ISCO-08", "OCCUP National": "Not filled in",
                    "ISIC Version": "ISIC Rev. 4", "INDUS National": "Not filled in",
                    "Author(s)": "World Bank Jobs Group (gld@worldbank.org)"}
        for field, value in expected.items():
            self.assertEqual(value, value_of(after, field), field)
        # The export keeps its own program name and date.
        for field in preamble.EXPORT_FIELDS:
            self.assertEqual(line_of(before, field), line_of(after, field))
        # Each tag keeps its line, its close tag and its tabs.
        self.assertEqual("<_Currency_> \t\t\t\t\tTestland crown (TLC) </_Currency_>",
                         line_of(after, "Currency"))
        self.assertEqual("<_Application_>\t\t\t\t\tStata 19 <_Application_>",
                         line_of(after, "Application"))
        changed = [number for number, (old, new) in
                   enumerate(zip(before.splitlines(), after.splitlines()), start=1)
                   if old != new]
        self.assertTrue(all(8 <= number <= 35 for number in changed), changed)

    def test_a_value_cannot_close_the_comment_of_the_preamble(self):
        record = self.record()
        self.entry(record, "Currency").update(value="crown */ display 1 /* x\nnext",
                                              set_by="person")
        after = preamble.write(template_preamble(), record)
        self.assertEqual("crown * / display 1 / * x next", value_of(after, "Currency"))
        self.assertEqual(template_preamble().count("*/"), after.count("*/"))

    def test_a_saved_record_shows_again_only_when_a_code_value_changed(self):
        held = facts(hhid=HHID, int_month=[3], int_year=[2024])
        code = preamble.code_fields(held)
        saved = preamble.build(held, code, {}, read=True)
        self.entry(saved, "Sample size (IND)").update(value="11", set_by="person",
                                                      source="typed by the person")
        again, changed = preamble.refresh(saved, held, code)
        self.assertEqual([], changed)
        self.assertEqual(saved["fields"], again["fields"])
        new = facts(hhid=HHID[:10], int_month=[3], int_year=[2024])
        new["rows"] = 40
        again, changed = preamble.refresh(saved, new, preamble.code_fields(new))
        self.assertEqual(["Sample size (HH)", "Sample size (IND)"], changed)
        self.assertEqual("10", self.entry(again, "Sample size (HH)")["value"])
        person = self.entry(again, "Sample size (IND)")
        self.assertEqual(("11", "typed by the person; the data now gives 40"),
                         (person["value"], person["source"]))
        self.assertEqual("03/2024", self.entry(again, "Data collection from")["value"])


class ScreenTests(unittest.TestCase):
    def record(self):
        held = facts(hhid=HHID, pid=PID)
        return preamble.build(held, preamble.code_fields(held), {
            "Geographic coverage": {
                "found": True, "file": "Report.pdf", "page": 7,
                "value": "National, urban and rural, and each of the eleven invented "
                         "regions of Testland with the capital as its own domain"}},
            read=True)

    def test_enter_accepts_and_every_field_shows_with_its_source(self):
        screen, lines, held = screen_with("")
        record = self.record()
        again = preamble.review(screen, record)
        self.assertEqual(record, again)
        text = "\n".join(lines)
        for number, field in enumerate(preamble.FIELDS, start=1):
            self.assertRegex(text, rf"(?m)^\s*{number}  {re.escape(field)} ")
        said = " ".join(text.split())
        self.assertIn("12 Sample size (HH) 4317 [data, distinct hhid]", said)
        self.assertIn("14 Sampling method Two-stage sampling design "
                      "[default, not from a document]", said)
        self.assertIn("2 Application Stata 19 [default]", said)
        self.assertIn("20 OCCUP National Not filled in [not found in the documents]", said)
        # The long value wraps, and no word of it is cut.
        self.assertIn("each of the eleven invented regions of Testland with the capital "
                      "as its own domain [Report.pdf, page 7]", said)
        self.assertTrue(all(len(line) <= preamble.LINE_LIMIT for line in lines), lines)
        self.assertEqual(lines[-1], preamble.ACCEPT_PROMPT)
        self.assertEqual([], held)

    def test_a_number_and_a_value_change_one_field(self):
        screen, lines, held = screen_with("16", "Testland crown", "14 Stratified two-stage",
                                          "99", "abc", "8", "  ", "")
        record = preamble.review(screen, self.record())
        entries = {item["field"]: item for item in record["fields"]}
        self.assertEqual(("Testland crown", "person", "typed by the person"),
                         tuple(entries["Currency"][key] for key in ("value", "set_by", "source")))
        self.assertEqual("Stratified two-stage", entries["Sampling method"]["value"])
        self.assertEqual("Not filled in", entries["Study ID"]["value"])
        self.assertEqual("4317", entries["Sample size (HH)"]["value"])
        said = " ".join("\n".join(lines).split())
        self.assertIn("New value of Currency: Testland crown", said)
        self.assertIn("16 Currency Testland crown [typed by the person]", said)
        self.assertEqual(2, said.count("Type a number from 1 to 22, or press Enter."))
        self.assertIn("Study ID keeps its value.", said)
        self.assertEqual([], held)

    def test_the_end_of_input_accepts(self):
        for answers in ((), ("16",)):
            screen, lines, _held = screen_with(*answers)
            record = self.record()
            self.assertEqual(record, preamble.review(screen, self.record()))


class EntryTests(unittest.TestCase):
    """The two places that start the export call the preamble step first."""

    def setUp(self):
        self.calls = []
        self.step = types.ModuleType("preamble")
        self.step.INTERRUPTED_LINE = preamble.INTERRUPTED_LINE
        self.step.step = mock.Mock(side_effect=lambda *a, **k: self.calls.append("preamble"))
        self.export = types.ModuleType("export_run")
        self.export.run = mock.Mock(side_effect=lambda *a, **k: self.calls.append("export") or 0)
        patcher = mock.patch.dict(sys.modules, preamble=self.step, export_run=self.export)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.lines = []
        self.screen = plan_page.Screen(say=self.lines.append, plain=True)
        self.survey = Path("TST_2024_LFS").resolve()

    def test_the_whole_run_asks_no_question_before_the_documents_step(self):
        self.assertEqual(0, harmonize.finish_export(self.survey, self.screen))
        self.assertEqual(["preamble", "export"], self.calls)
        self.step.step.assert_called_once_with(self.survey, self.screen, ask_first=False)

    def test_the_export_command_asks_the_question(self):
        self.assertEqual(0, harmonize.export_command(self.survey, self.screen, stata_exe="x"))
        self.assertEqual(["preamble", "export"], self.calls)
        self.step.step.assert_called_once_with(self.survey, self.screen, ask_first=True)
        self.export.run.assert_called_once_with(self.survey, self.screen, stata_exe="x")

    def test_ctrl_c_in_the_preamble_step_makes_no_do_file(self):
        self.step.step.side_effect = KeyboardInterrupt
        self.assertEqual(130, harmonize.export_command(self.survey, self.screen))
        self.export.run.assert_not_called()
        self.assertIn(preamble.INTERRUPTED_LINE, " ".join(self.lines))

    def test_the_run_page_names_the_documents_step_and_its_limit(self):
        self.assertEqual(session_limits.MAX_SESSION_REQUESTS,
                         session_limits.MAX_PREAMBLE_REQUESTS)
        self.assertIn("one agent fills the preamble of the do-file from the documents: "
                      "at most 10 billable requests", " ".join(plan_page.EXPORT_PLAN))


def base_export_module():
    """export_do.py of the commit BASE as a module, or None when git cannot
    give it. Every other module is the module of this tree."""
    try:
        source = subprocess.run(
            ["git", "-C", str(HERE), "show", f"{BASE}:Codes/harmonization/export_do.py"],
            capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    folder = Path(tempfile.mkdtemp())
    path = folder / "export_do_base.py"
    path.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("export_do_base", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["export_do_base"] = module
    spec.loader.exec_module(module)
    return module


class SurveyTests(unittest.TestCase):
    """The step and the export on the invented survey of the export tests.
    Its run approved age, icls_v and other variables. hhid, pid, int_month
    and the ISCO and ISIC versions have no approval there."""

    @classmethod
    def setUpClass(cls):
        from test_export_do import ExportTests
        ExportTests.setUpClass()
        cls.fixture = ExportTests.fixture
        cls.survey = cls.fixture.survey
        cls.record_path = preamble.record_path(cls.survey)
        # 1. With no preamble.json: this tree and the commit BASE.
        cls.plain = export_do.export_survey(cls.survey).path.read_bytes()
        base = base_export_module()
        cls.base = (base.export_survey(cls.survey).path.read_bytes()
                    if base is not None else None)
        # 2. The step of the whole run, with invented ids in the facts.
        real = export_do.preamble_facts
        cls.real_facts = real(cls.survey)

        def with_ids(survey):
            held = real(survey)
            return {**held, "values": {**held["values"], "hhid": HHID, "pid": PID}}

        cls.model = FakeModel(document_answers)
        cls.screen, cls.lines, cls.held = screen_with("14", "Stratified two-stage sample", "")
        with mock.patch.object(export_do, "preamble_facts", side_effect=with_ids), \
                mock.patch.object(readiness_chat, "build_runner",
                                  side_effect=AssertionError("a model runner was built")):
            cls.record = preamble.step(cls.survey, cls.screen, ask_first=False,
                                       runner_factory=cls.model.factory)
        cls.saved = cls.record_path.read_bytes()
        cls.log = (cls.record_path.parent / preamble.REQUEST_LOG).read_text().splitlines()
        # 3. The export with the saved preamble.
        cls.result = export_do.export_survey(cls.survey)
        cls.text = cls.result.path.read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.fixture.doCleanups()

    def setUp(self):
        self.addCleanup(self.record_path.write_bytes, self.saved)

    def entry(self, record, field):
        return next(item for item in record["fields"] if item["field"] == field)

    def test_the_facts_hold_the_approved_columns_of_the_run(self):
        held = self.real_facts
        self.assertEqual(["ICLS-13"] * held["rows"], held["values"]["icls_v"])
        self.assertEqual({"icls_v"}, set(held["values"]))
        self.assertEqual(("TST", "LFS", "2024"),
                         tuple(held["locals"][name] for name in ("country", "survey", "year")))
        self.assertEqual(self.result.path.name, held["name"])
        self.assertGreater(held["rows"], 0)

    def test_the_step_fills_code_documents_and_defaults(self):
        self.assertIsNotNone(self.record, "\n".join(self.lines))
        expected = {
            "Program name": (self.result.path.name, "code", "file name"),
            "Application": ("Stata 19", "default", "default"),
            "Country": ("TST", "code", "survey folder name"),
            "Sample size (HH)": ("4317", "code", "data, distinct hhid"),
            "Sample size (IND)": ("9126", "code", "data, distinct pid"),
            "ICLS Version": ("ICLS-13", "code", "approved card of icls_v"),
            "ISCO Version": ("Not filled in", "nobody", "no approved value"),
            "Currency": ("Testland crown (TLC)", "documents", None),
            "Data collection from": ("03/2024", "documents", None),
            "Data collection to": ("09/2024", "documents", None),
            "Source of dataset": ("Statistics Office of Testland", "documents", None),
            "Sampling method": ("Stratified two-stage sample", "person", "typed by the person"),
            "Geographic coverage": ("Not filled in", "nobody", "not found in the documents"),
            "Study ID": ("Not filled in", "nobody", "not found in the documents"),
            "OCCUP National": ("Not filled in", "nobody", "not found in the documents"),
            "INDUS National": ("Not filled in", "nobody", "not found in the documents"),
        }
        for field, (value, who, source) in expected.items():
            entry = self.entry(self.record, field)
            self.assertEqual((value, who), (entry["value"], entry["set_by"]), field)
            if source is not None:
                self.assertEqual(source, entry["source"], field)
        currency = self.entry(self.record, "Currency")
        self.assertEqual(1, currency["page"])
        self.assertEqual(f"{currency['document']}, page 1", currency["source"])
        self.assertTrue(currency["document"].lower().endswith(".pdf"), currency)
        # The record on disk is the record of the screen.
        disk = json.loads(self.saved)
        self.assertEqual(self.record["fields"], disk["fields"])
        self.assertTrue(disk["documents_read"])
        self.assertEqual(self.survey.name, disk["survey"])
        self.assertEqual([], self.held)

    def test_the_screen_shows_the_step_and_the_preamble(self):
        said = " ".join("\n".join(self.lines).split())
        self.assertIn("Reading the documents for the preamble, with at most 10 requests…", said)
        self.assertIn("The documents step used 3 requests.", said)
        self.assertNotIn(preamble.DOCUMENTS_QUESTION.strip(), said)
        self.assertIn("13 Sample size (IND) 9126 [data, distinct pid]", said)
        self.assertIn("14 Sampling method Two-stage sampling design "
                      "[default, not from a document]", said)
        self.assertIn("14 Sampling method Stratified two-stage sample [typed by the person]",
                      said)

    def test_one_session_with_the_named_limit_and_the_document_tools(self):
        self.assertEqual(1, self.model.built)
        self.assertEqual(session_limits.MAX_PREAMBLE_REQUESTS, self.model.limit)
        tools = [tool["name"] for tool in json.loads(self.model.seen[1])]
        self.assertEqual(["search_questionnaire", "read_questionnaire_pages", preamble.TOOL],
                         tools)
        opening = json.loads(self.model.seen[2])
        self.assertEqual([*preamble.DOCUMENT_FIELDS], [item["field"] for item in opening["fields"]])
        self.assertEqual({"message_type", "survey", "fields", "documents"}, set(opening))
        self.assertEqual({"id": self.survey.name}, opening["survey"])
        self.assertEqual([{"status": "saved", "problems": [], "fields_without_answer": []}],
                         self.model.replies)
        self.assertEqual(3, len(self.log))
        self.assertEqual("preamble", json.loads(self.log[0])["agent"])

    def test_no_id_and_no_count_goes_into_a_model_request(self):
        sent = "\n".join(self.model.seen)
        self.assertGreater(len(sent), 1000)
        for text in ("4317", "9126", "HX0", "PX0", HHID[7], PID[7]):
            self.assertNotIn(text, sent)
        # The check finds a count when one is there.
        self.assertIn("4317", json.dumps(self.record))

    def test_a_bad_page_is_refused_and_the_good_answers_stay(self):
        session = preamble.DocumentSession(
            self.survey, self.real_facts["shared"], ["Currency", "Study ID", "Sampling method",
                                                     "Data collection from"])
        document = next(iter(session.files))
        reply = json.loads(session.dispatch(preamble.TOOL, {"answers": [
            found("Currency", "Testland crown", document, page=999),
            found("Study ID", "TST_2024_LFS_v01", "another.pdf"),
            found("Data collection from", "March 2024", document),
            not_found("Sampling method")]}))
        self.assertEqual("refused", reply["status"])
        self.assertEqual(["Currency: give the page of the document that gives the value.",
                          "Study ID: name the listed document that gives the value.",
                          "Data collection from: give the month as MM/YYYY."],
                         reply["problems"])
        self.assertEqual(["Currency", "Study ID", "Data collection from"],
                         reply["fields_without_answer"])
        self.assertEqual({"Sampling method"}, set(session.answers))
        self.assertFalse(session.should_stop())
        # Three refused calls in a row stop the session.
        for _ in range(2):
            session.dispatch(preamble.TOOL, {"answers": [found("Currency", "x", document, 999)]})
        self.assertTrue(session.should_stop())
        self.assertEqual({"status": "stopped"},
                         json.loads(session.dispatch(preamble.TOOL, {"answers": []})))

    def test_not_found_gives_the_defaults_and_leaves_the_national_fields_open(self):
        self.record_path.unlink()
        model = FakeModel(nothing_found)
        screen, lines, _held = screen_with("")
        record = preamble.step(self.survey, screen, ask_first=False,
                               runner_factory=model.factory)
        for field, value, who in (
                ("Sampling method", "Two-stage sampling design", "default"),
                ("Source of dataset", "National Statistics Office of TST", "default"),
                ("OCCUP National", "Not filled in", "nobody"),
                ("INDUS National", "Not filled in", "nobody"),
                ("Currency", "Not filled in", "nobody"),
                ("Data collection from", "Not filled in", "nobody"),
                ("ICLS Version", "ICLS-13", "code")):
            entry = self.entry(record, field)
            self.assertEqual((value, who), (entry["value"], entry["set_by"]), field)
        self.assertIn("[default, not from a document]", "\n".join(lines))

    def test_the_export_command_asks_first_and_enter_reads_no_document(self):
        self.record_path.unlink()
        refuse = mock.Mock(side_effect=AssertionError("a model runner was built"))
        screen, lines, held = screen_with("", "")
        record = preamble.step(self.survey, screen, runner_factory=refuse)
        refuse.assert_not_called()
        self.assertEqual(preamble.DOCUMENTS_QUESTION, lines[0])
        self.assertEqual(
            "Type yes to fill the preamble from the documents (Enter fills it from the "
            "data and the defaults): ", preamble.DOCUMENTS_QUESTION)
        self.assertEqual([], held)
        self.assertFalse(json.loads(self.record_path.read_text())["documents_read"])
        self.assertEqual("the documents were not read", self.entry(record, "Currency")["source"])
        self.assertEqual("Two-stage sampling design",
                         self.entry(record, "Sampling method")["value"])
        # A yes starts the documents step.
        self.record_path.unlink()
        model = FakeModel(document_answers)
        screen, lines, held = screen_with("yes", "")
        record = preamble.step(self.survey, screen, runner_factory=model.factory)
        self.assertEqual(1, model.built)
        self.assertEqual("Testland crown (TLC)", self.entry(record, "Currency")["value"])

    def test_a_failed_documents_step_is_a_flag_and_the_preamble_is_saved(self):
        self.record_path.unlink()

        def broken(*_args, **_kwargs):
            raise ConnectionError("invented")

        screen, lines, _held = screen_with("")
        record = preamble.step(self.survey, screen, ask_first=False, runner_factory=broken)
        said = " ".join("\n".join(lines).split())
        self.assertIn("flag The documents step stopped (ConnectionError). The preamble uses "
                      "the data and the defaults.", said)
        self.assertEqual("ICLS-13", self.entry(record, "ICLS Version")["value"])
        self.assertTrue(self.record_path.is_file())

    def test_a_later_run_shows_the_saved_preamble_only_after_a_change(self):
        # The saved record of the class has the invented counts. With the
        # same counts the step asks nothing and builds no model runner.
        real = export_do.preamble_facts

        def with_ids(survey, hhid=HHID):
            held = real(survey)
            return {**held, "values": {**held["values"], "hhid": hhid, "pid": PID}}

        refuse = mock.Mock(side_effect=AssertionError("a model runner was built"))
        lines = []
        screen = plan_page.Screen(say=lines.append, plain=True,
                                  ask=lambda _prompt: self.fail("a question was asked"))
        with mock.patch.object(export_do, "preamble_facts", side_effect=with_ids):
            record = preamble.step(self.survey, screen, runner_factory=refuse)
        self.assertEqual(self.record["fields"], record["fields"])
        self.assertEqual(1, len(lines), lines)
        self.assertIn("The do-file uses the saved preamble:", lines[0])
        self.assertEqual(self.saved, self.record_path.read_bytes())
        # A new count shows the preamble again, with no documents step.
        screen, lines, held = screen_with("")
        with mock.patch.object(export_do, "preamble_facts",
                               side_effect=lambda survey: with_ids(survey, HHID[:25])):
            record = preamble.step(self.survey, screen, runner_factory=refuse)
        refuse.assert_not_called()
        said = " ".join("\n".join(lines).split())
        self.assertIn("The data gives a new value for Sample size (HH) since the saved "
                      "preamble.", said)
        self.assertIn("12 Sample size (HH) 25 [data, distinct hhid]", said)
        self.assertEqual("Stratified two-stage sample",
                         self.entry(record, "Sampling method")["value"])
        self.assertEqual("25", self.entry(json.loads(self.record_path.read_text()),
                                          "Sample size (HH)")["value"])

    def test_a_survey_with_no_record_exports_as_before(self):
        text = self.plain.decode("utf-8")
        for field in preamble.FIELDS[7:]:
            self.assertEqual("Not filled in", value_of(text, field), field)
        self.assertEqual("Stata", value_of(text, "Application"))
        if self.base is None:
            self.skipTest(f"git cannot give export_do.py of {BASE}")
        # CHANGED (2026-11-12, join of release 24): the test compared the
        # whole do-file with the do-file of export_do.py of BASE. In release
        # 24 the raw label step and the end of the raw copies change the
        # body of the do-file on purpose. The test now compares the preamble,
        # from the start to the end of the first header block, as export_do
        # cuts it. With no record, the preamble keeps every byte of BASE.
        # The body after it is checked by the export tests.
        def head(data):
            text = data.decode("utf-8")
            return text[:text.index("/*%%", text.index("/*%%") + 4)]
        self.assertEqual(head(self.base), head(self.plain))

    def test_the_export_writes_each_field_on_its_line(self):
        plain = self.plain.decode("utf-8").splitlines()
        lines = self.text.splitlines()
        self.assertEqual(len(plain), len(lines))
        changed = {number for number, (old, new) in enumerate(zip(plain, lines), start=1)
                   if old != new}
        expected = {"Application": "Stata 19", "Data collection from": "03/2024",
                    "Data collection to": "09/2024",
                    "Source of dataset": "Statistics Office of Testland",
                    "Sample size (HH)": "4317", "Sample size (IND)": "9126",
                    "Sampling method": "Stratified two-stage sample",
                    "Currency": "Testland crown (TLC)", "ICLS Version": "ICLS-13"}
        for field, value in expected.items():
            self.assertEqual(value, value_of(self.text, field), field)
            self.assertIn(lines.index(line_of(self.text, field)) + 1, changed)
        self.assertEqual(len(expected), len(changed), sorted(changed))
        self.assertTrue(all(number <= 37 for number in changed), sorted(changed))
        for field in ("Program name", "Date created", "Country", "Survey Title", "Survey Year",
                      "Author(s)", "Study ID", "Geographic coverage", "ISCED Version",
                      "ISCO Version", "OCCUP National", "ISIC Version", "INDUS National"):
            self.assertEqual(value_of(self.plain.decode("utf-8"), field),
                             value_of(self.text, field), field)

    @unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "Set GLD_STATA_EXE for the Stata run")
    def test_stata_runs_the_do_file_with_the_filled_preamble(self):
        lines = []
        screen = plan_page.Screen(say=lines.append, plain=True,
                                  ask=lambda _prompt: self.fail("the export asked a question"))
        with mock.patch.object(readiness_chat, "build_runner",
                               side_effect=AssertionError("no model request")):
            status = export_run.run(self.survey, screen, stata_exe=os.environ["GLD_STATA_EXE"])
        self.assertEqual(0, status, "\n".join(lines))
        published = self.result.programs_path.read_text(encoding="utf-8")
        self.assertEqual("4317", value_of(published, "Sample size (HH)"))
        self.assertEqual("Stata 19", value_of(published, "Application"))
        self.assertEqual("Statistics Office of Testland", value_of(published, "Source of dataset"))
        self.assertEqual(self.text.splitlines()[:37], published.splitlines()[:37])


if __name__ == "__main__":
    unittest.main()
