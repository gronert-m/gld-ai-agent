"""run_calculation in the harmonization find, fill and card conversation.

Added (2026-10-07, calculation tool). The owner chose four mounts, the find
and the fill and the [s] conversation among them. Every survey, column,
value and message here is invented. Scripted runners answer each request,
so no model call and no network call happen.

Each rule is tested in both directions:
- read-only code runs with no question; with no confirmed dataset there is
  no tool and no prompt passage;
- in the find and the fill (no person) flagged code does not run, and a
  refusal is no progress; in [s] flagged code asks the person, and a yes
  writes into <Work>/calc_scratch only;
- the row keys and the identifiers reach the code as the numbers 1 to N;
- a changed assembled dataset runs nothing;
- the request limits of the sessions stay as they were.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas as pd  # noqa: E402

import card_conversation  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_choices  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import runlog  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402

CALC = section_session.CALC_TOOL
QUESTION = "Which column gives the region, and how many codes does it have?"


def write_assembled(path: Path, frame: pd.DataFrame) -> SimpleNamespace:
    """Write an invented assembled dataset and return a payload stand-in
    with its confirmed identity (the fields calculator_for reads)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_stata(path, write_index=False)
    data = path.read_bytes()
    return SimpleNamespace(
        dataset_path=path,
        dataset_stat=plan_choices.dataset_stat_signature(path),
        input_revision={"assembled_dataset": {
            "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}})


def persons() -> pd.DataFrame:
    return pd.DataFrame({
        "hhid": [9001001, 9001001, 9001002, 9001003],
        "pid": [1, 2, 1, 1],
        "year": [2024, 2024, 2024, 2024],
        "resp_id": ["R-7731", "R-7732", "R-7733", "R-7734"],
        "age": [34, 31, 60, 19],
        "Region": [1, 1, 2, 3],
    })


SHARED = {"scope": {"row_key": ["hhid", "pid", "year"],
                    "period_keys": ["year"]},
          "columns": [{"variable": "resp_id", "rule_based_type": "string_id"},
                      {"variable": "age", "rule_based_type": "continuous"}]}


class Loader:
    """A column loader that carries its payload, as
    run_common._column_loader does."""

    def __init__(self, columns, payload):
        self.columns = columns
        self.payload = payload

    def __call__(self):
        return self.columns


class CalculatorForTests(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.survey = Path(tmp.name).resolve() / "TST_2024_LFS"
        self.harmonized = self.survey / "TST_2024_LFS_V01_M_V01_A_GLD"
        self.prep = self.harmonized / "Work" / "harmonization-prep"
        self.dataset = self.prep / "assembly" / "assembled.dta"
        self.payload = write_assembled(self.dataset, persons())

    def test_no_confirmed_dataset_gives_no_tool(self):
        self.assertIsNone(section_session.calculator_for(SimpleNamespace(),
                                                         SHARED))
        self.assertIsNone(section_session.calculator_for(
            SimpleNamespace(dataset_path=self.dataset, dataset_stat=None,
                            input_revision={}), SHARED))
        self.assertIsNone(section_session.calculator_for(
            Loader({}, SimpleNamespace()), SHARED))

    def test_the_schema_has_no_path_and_says_the_gate(self):
        headless = section_session.calculator_for(self.payload, SHARED)
        person = section_session.calculator_for(self.payload, SHARED,
                                                person=True)
        for calc, words in ((headless, "does not run"),
                            (person, "needs a typed yes")):
            schema = calc.schema()
            self.assertEqual(CALC, schema["name"])
            self.assertEqual(["code"], schema["input_schema"]["required"])
            self.assertNotIn("path", schema["input_schema"]["properties"])
            self.assertIn(words, schema["description"])
            self.assertIn("Row keys and identifiers hold the numbers 1 to N",
                          schema["description"])

    def test_keys_and_identifiers_reach_the_code_as_1_to_n(self):
        calc = section_session.calculator_for(Loader({}, self.payload),
                                              SHARED)
        self.assertEqual(["hhid", "pid", "resp_id"], calc.mask)
        answer = calc.call({"code": (
            "print(df.hhid.tolist(), df.pid.tolist(), df.resp_id.tolist())\n"
            "print(df.year.tolist(), df.age.tolist())\n"
            "df.groupby('hhid').size().tolist()")})
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("[1, 1, 2, 3] [1, 2, 1, 1] [1, 2, 3, 4]", answer.text)
        self.assertIn("[2024, 2024, 2024, 2024] [34, 31, 60, 19]",
                      answer.text)
        self.assertIn("[2, 1, 1]", answer.text)
        for raw in ("9001001", "R-773"):
            self.assertNotIn(raw, answer.text)

    def test_the_scratch_and_the_log_folders(self):
        calc = section_session.calculator_for(self.payload, SHARED)
        self.assertEqual(self.harmonized / "Work" / "calc_scratch",
                         calc.scratch)
        self.assertEqual(self.survey, calc.root)
        before = sorted(p.name for p in self.prep.iterdir())
        calc.call({"code": "df.shape"})
        after = sorted(p.name for p in self.prep.iterdir())
        self.assertEqual(sorted(before + ["calc_log.jsonl", "calc_log.md"]),
                         after)
        entry = list(runlog.read_entries(self.prep / "calc_log.jsonl"))[-1]
        self.assertEqual(
            "TST_2024_LFS_V01_M_V01_A_GLD/Work/harmonization-prep/assembly/"
            "assembled.dta", entry["path"])

    def test_a_changed_dataset_runs_nothing(self):
        calc = section_session.calculator_for(self.payload, SHARED)
        self.assertEqual("ok", calc.call({"code": "df.shape"}).status)
        changed = persons()
        changed.loc[0, "age"] = 35
        changed.to_stata(self.dataset, write_index=False)
        answer = calc.call({"code": "df.shape"})
        self.assertEqual("load_error", answer.status)
        self.assertIn("it differs from the confirmed assembled dataset",
                      answer.text)

    def test_flagged_code_with_no_person_runs_nothing(self):
        calc = section_session.calculator_for(self.payload, SHARED)
        answer = calc.call({"code": "df.to_csv('out.csv')"}, ask=None)
        self.assertEqual("refused_no_person", answer.status)
        self.assertFalse(calc.scratch.exists())

    def test_the_binding_of_a_run_holds_the_off_state(self):
        # Added (2026-10-07, final guard check, B4). A change in one session
        # of a run turns the tool off for the later sessions of the run, and
        # the WARNING goes to the screen of the run.
        calc_module = section_session._calc_module()
        lines: list[str] = []
        binding = section_session.bind_calculations(self.survey, None,
                                                    lines.append)
        find = section_session.calculator_for(self.payload, SHARED)
        self.assertIs(binding, find.binding)
        planted = self.survey / "planted.txt"
        real = calc_module.run_python

        def child_that_wrote(*args, **kwargs):
            result = real(*args, **kwargs)
            planted.write_text("invented\n")
            return result

        with mock.patch.object(calc_module, "run_python", child_that_wrote):
            answer = find.call({"code": "df.shape"})
        self.assertEqual("changed", answer.status, answer.text)
        self.assertEqual(1, len(lines))
        self.assertTrue(lines[0].startswith("WARNING: 1 file(s) of the survey"))
        for person in (False, True):
            later = section_session.calculator_for(self.payload, SHARED,
                                                   person=person)
            self.assertEqual("off", later.call({"code": "df.shape"}).status)
        # The next agent of the same run gives its binding again: still off.
        section_session.bind_calculations(self.survey, binding, lines.append)
        self.assertEqual("off", section_session.calculator_for(
            self.payload, SHARED).call({"code": "df.shape"}).status)
        # The other direction: a new run binds a new state, and read-only
        # code runs with no WARNING.
        section_session.bind_calculations(self.survey, None, lines.append)
        fresh = section_session.calculator_for(self.payload, SHARED)
        self.assertEqual("ok", fresh.call({"code": "df.shape"}).status)
        self.assertEqual(1, len(lines))


class _SessionCase(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        dataset = (self.root / "Work" / "harmonization-prep" / "assembly"
                   / "assembled.dta")
        self.fake = write_assembled(dataset, persons())
        self.scratch = self.root / "Work" / "calc_scratch"


class TheFillTests(_SessionCase):

    def fill(self, requests, *, payload=True):
        runners: list = []
        columns = {"Region": [1, 1, 2, 3]}
        loader = Loader(columns, self.fake) if payload else (lambda: columns)
        self.batches = getattr(self, "batches", 0) + 1
        section_session.run_section_fill(
            self.root, geo.write_geo_payload(self), section="GEO",
            variables=list(geo.GEO), find=geo.good_find(),
            batch_id=f"b{self.batches}",
            runner_factory=geo.factory(runners, requests),
            column_loader=loader)
        return runners[0]

    def test_the_fill_runs_read_only_code_and_keeps_its_limit(self):
        runner = self.fill([[(CALC, {"code": "int(df.age.sum())"})]])
        self.assertIn(CALC, [tool["name"] for tool in runner.tools])
        self.assertIn("`run_calculation`", runner.system)
        self.assertIn("does not run", next(
            t for t in runner.tools if t["name"] == CALC)["description"])
        reply = runner.replies[0][0]
        self.assertEqual("ok", reply["status"], reply)
        self.assertIn("\n144", reply["result"])
        self.assertEqual(session_limits.MAX_FILL_REQUESTS, runner.max_requests)
        self.assertEqual(10, runner.max_requests)

    def test_flagged_code_is_refused_with_its_flag(self):
        runner = self.fill([[(CALC, {"code": "df.to_csv('out.csv')"})]])
        reply = runner.replies[0][0]
        self.assertEqual("refused_no_person", reply["status"])
        self.assertIn("line 1: to_csv writes a file", reply["result"])
        self.assertFalse(self.scratch.exists())

    def test_a_refusal_is_no_progress_and_a_new_calculation_is(self):
        flagged = [[(CALC, {"code": f"open('x{n}')"})] for n in range(5)]
        runner = self.fill(flagged)
        self.assertEqual(3, runner.requests)
        fresh = [[(CALC, {"code": f"{n} + 1"})] for n in range(4)]
        runner = self.fill(fresh)
        self.assertEqual(4, runner.requests)
        self.assertTrue(all(r[0]["status"] == "ok" for r in runner.replies))

    def test_the_sixth_calculation_of_a_fill_runs_nothing(self):
        calls = [(CALC, {"code": f"{n} * 2"}) for n in range(6)]
        runner = self.fill([calls])
        statuses = [reply["status"] for reply in runner.replies[0]]
        self.assertEqual(["ok"] * 5 + ["capped"], statuses)

    def test_a_fill_with_no_confirmed_dataset_has_no_tool(self):
        runner = self.fill([[("read_column_profiles",
                              {"columns": ["Region"]})]], payload=False)
        self.assertNotIn(CALC, [tool["name"] for tool in runner.tools])
        self.assertNotIn("run_calculation", runner.system)


class TheFindTests(_SessionCase):

    def find(self, requests, *, calc=True):
        runners: list = []
        seen: list = []
        real = section_session.calculator_for

        def mounted(payload, shared, **options):
            seen.append(payload)
            return real(self.fake, shared, **options) if calc else None

        build = geo.write_geo_payload(self)
        with mock.patch.object(section_session, "calculator_for",
                               side_effect=mounted):
            qx.find_or_load(self.root, build, section="GEO",
                            runner_factory=geo.factory(runners, requests))
        self.assertEqual([build], seen)
        return runners[0]

    def test_the_find_runs_read_only_code_and_refuses_a_flag(self):
        runner = self.find([
            [(CALC, {"code": "df.Region.nunique()"}),
             (CALC, {"code": "df.to_csv('out.csv')"})],
            [(qx.FIND_TOOL, geo.good_find())]])
        self.assertIn(CALC, [tool["name"] for tool in runner.tools])
        self.assertIn("`run_calculation`", runner.system)
        first, second = runner.replies[0]
        self.assertEqual("ok", first["status"], first)
        self.assertIn("\n3", first["result"])
        self.assertEqual("refused_no_person", second["status"])
        self.assertEqual(qx.MAX_READ_REQUESTS, runner.max_requests)
        self.assertFalse((self.scratch / "out.csv").exists())

    def test_a_find_with_no_confirmed_dataset_has_no_tool(self):
        runner = self.find([[(qx.FIND_TOOL, geo.good_find())]], calc=False)
        self.assertNotIn(CALC, [tool["name"] for tool in runner.tools])
        self.assertNotIn("run_calculation", runner.system)


class TheConversationTests(unittest.TestCase):
    """[s] on the GEO section run, where the payload has its confirmed
    assembled dataset."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.scratch = (self.case.survey / run_tests.payload_fixtures.HARMONIZED
                        / "Work" / "calc_scratch")

    def talk(self, code, message, answer=None):
        script = run_tests.Script()
        script.talk_with = lambda opening, first: [(CALC, {"code": code})]
        script.talk_reply = "The calculation gave the number."
        answers = ["yes", "s", message]
        if answer is not None:
            answers.append(answer)
        answers += ["", "a", "a"]
        with mock.patch.object(card_conversation, "KEYS", lambda: None):
            code_, lines = self.case.front_door(script, *answers)
        talks = [item for item in script.sessions
                 if item.get("kind") == "card_conversation_task"]
        return code_, lines, talks

    def test_read_only_code_asks_nothing_in_question_mode(self):
        code, lines, talks = self.talk("df.shape", QUESTION)
        self.assertEqual(0, code, "\n".join(lines))
        reply = talks[0]["replies"][0]
        self.assertEqual("ok", reply["status"], reply)
        self.assertFalse(any("Type yes to run this calculation" in line
                             for line in lines))
        self.assertTrue(any(line.strip().startswith(
            "calculation: python on ") for line in lines), lines)

    def test_flagged_code_asks_and_a_yes_writes_into_the_scratch(self):
        code, lines, talks = self.talk(
            "df.head().to_csv('out.csv')\n'written'",
            "Set subnatid1 to the region labels.", "yes")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertIn("Type yes to run this calculation: yes", lines)
        self.assertTrue(any("line 1: to_csv writes a file" in line
                            for line in lines))
        reply = talks[0]["replies"][0]
        self.assertEqual("ok", reply["status"], reply)
        self.assertTrue((self.scratch / "out.csv").is_file())

    def test_a_no_declines(self):
        code, lines, talks = self.talk("df.head().to_csv('out.csv')",
                                       QUESTION, "no")
        self.assertEqual(0, code, "\n".join(lines))
        reply = talks[0]["replies"][0]
        self.assertEqual("declined", reply["status"])
        self.assertFalse(self.scratch.exists())


class TheChangeCheckOfARun(unittest.TestCase):
    """Added (2026-10-07, final guard check, B4). Through the front door
    with scripted runners: a change in the find shows one flag WARNING line,
    and the fill and the [s] conversation of the run get "off". Read-only
    code in the find, the fill and [s] gives "ok" and no WARNING."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def run_with(self, find_code):
        script = run_tests.Script()

        def find_calls(opening):
            document = opening["questionnaires"][0]["document_id"]
            return [(CALC, {"code": find_code}), (CALC, {"code": "df.shape"}),
                    (qx.FIND_TOOL, geo.good_find(document))]

        real_fill = script.fill
        script.find_calls = find_calls
        script.fill = lambda opening: [(CALC, {"code": "df.shape"}),
                                       *real_fill(opening)]
        script.talk_with = lambda opening, first: [(CALC, {"code": "df.shape"})]
        script.talk_reply = "Done."
        with mock.patch.object(card_conversation, "KEYS", lambda: None):
            code, lines = self.case.front_door(script, "yes", "s", QUESTION,
                                               "", "a", "a")
        replies = [(session.get("kind"), reply.get("status"))
                   for session in script.sessions
                   for reply in session["replies"] if reply.get("tool") == CALC]
        return code, lines, replies

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no os.mkfifo here")
    def test_a_change_in_the_find_turns_the_tool_off_for_the_run(self):
        fifo = self.case.survey / "pipe"
        code, lines, replies = self.run_with(
            f"pd.io.common.os.mkfifo({str(fifo)!r})")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([("section_find_task", "changed"),
                          ("section_find_task", "off"),
                          ("section_fill_task", "off"),
                          ("card_conversation_task", "off")], replies)
        warnings = [line for line in lines if "WARNING" in line]
        self.assertEqual(1, len(warnings), lines)
        self.assertTrue(warnings[0].startswith("flag  WARNING: 1 file(s)"),
                        warnings)
        self.assertIn("new pipe", warnings[0])

    def test_read_only_code_in_every_session_keeps_the_tool_on(self):
        code, lines, replies = self.run_with("df.shape")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([("section_find_task", "ok"),
                          ("section_find_task", "ok"),
                          ("section_fill_task", "ok"),
                          ("card_conversation_task", "ok")], replies)
        self.assertFalse(any("WARNING" in line for line in lines), lines)


if __name__ == "__main__":
    unittest.main()
