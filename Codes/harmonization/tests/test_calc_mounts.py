"""run_calculation in the harmonization find, fill and card conversation.

Added (2026-10-07, calculation tool). The owner chose four mounts, the find
and the fill and the [s] conversation among them. Every survey, column,
value and message here is invented. Scripted runners answer each request,
so no model call and no network call happen.

Each rule is tested in both directions:
- read-only code runs with no question; with no confirmed dataset there is
  no tool and no prompt passage;
- in the find and the fill (no person) flagged code does not run, and a
  refusal is no progress; in [s] flagged code runs with no question, and
  it writes into <Work>/calc_scratch only;
- the row keys and the identifiers reach the code as the numbers 1 to N;
- a changed assembled dataset runs nothing;
- the request limits of the sessions stay as they were.

CHANGED (2026-10-08): the find and the fill have no run_calculation. Owner,
2026-10-08: "ok yes please remove that tool out of find and fill". Their
tests now assert that the tool and its prompt passage are absent, also with
a confirmed dataset, and that a call of the tool runs nothing. The tests of
the calculation rules in a session (a refusal is no progress, the sixth call
is capped) are gone with the mount; the same rules stay tested in the [s]
conversation below and in Codes/tools/tests/test_calc.py. The run binding is
tested with two [s] conversations of one run.

CHANGED (2026-11-21, flagged code runs): the owner's rule of 2026-11-15
and 2026-11-16 ("Calculations should just run", "it should make sure that
it stops asking me to run a calculation"). The card talk mounts the
Calculator with flagged "run". Three tests changed what they assert:
test_the_schema_has_no_path_and_says_the_gate,
test_flagged_code_runs_with_no_question (was
test_flagged_code_asks_and_a_yes_writes_into_the_scratch) and
test_a_no_does_not_decline (was test_a_no_declines). Each comment there
gives the old assert.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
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
        # CHANGED (2026-11-21, flagged code runs): the mount with a person
        # gets flagged "run". Its schema says that flagged code runs at once
        # and that the code cannot read the dataset again. The old assert
        # was "needs a typed yes" in the schema of the mount with a person.
        # The mount with no person keeps "ask" and "does not run".
        headless = section_session.calculator_for(self.payload, SHARED)
        person = section_session.calculator_for(self.payload, SHARED,
                                                person=True)
        self.assertEqual("ask", headless.flagged)
        self.assertEqual("run", person.flagged)
        for calc, words in ((headless, "does not run"),
                            (person, "runs at once, with no question")):
            schema = calc.schema()
            self.assertEqual(CALC, schema["name"])
            self.assertEqual(["code"], schema["input_schema"]["required"])
            self.assertNotIn("path", schema["input_schema"]["properties"])
            self.assertIn(words, schema["description"])
            self.assertIn("Row keys and identifiers hold the numbers 1 to N",
                          schema["description"])
        self.assertNotIn("needs a typed yes", person.schema()["description"])
        self.assertIn("The code cannot read the confirmed dataset again.",
                      person.schema()["description"])
        self.assertNotIn("runs at once", headless.schema()["description"])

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
        # Added (2026-11-21, flagged code runs): read_data is flagged code
        # too, so a mount with no person (a find and a fill) refuses it.
        other = self.survey / "Data" / "regions.dta"
        other.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame({"region": [1, 2, 3]}).to_stata(other, write_index=False)
        answer = calc.call({"code": "len(read_data('Data/regions.dta'))"},
                           ask=None)
        self.assertEqual("refused_no_person", answer.status, answer.text)
        self.assertEqual("ask", calc.flagged)

    def test_flagged_code_with_a_person_runs_and_asks_nothing(self):
        # Added (2026-11-21, flagged code runs). The mount with a person
        # (the card talk and the general agent) runs flagged code with no
        # question: the ask raises if it is called. The guard still holds.
        asked: list = []

        def raising(lines):
            asked.append(lines)
            raise AssertionError("the calculation asked a question")

        calc = section_session.calculator_for(self.payload, SHARED,
                                              person=True)
        calc.ask = raising
        other = self.survey / "Data" / "regions.dta"
        other.parent.mkdir(parents=True, exist_ok=True)
        # INVENTED: three regions with an invented share each.
        pd.DataFrame({"region": [1, 2, 3], "share": [0.5, 0.3, 0.2]}).to_stata(
            other, write_index=False)
        answer = calc.call({"code": "df.head().to_csv('out.csv')\n'written'"},
                           ask=raising)
        self.assertEqual("ok", answer.status, answer.text)
        self.assertTrue((calc.scratch / "out.csv").is_file())
        answer = calc.call({"code": "len(read_data('Data/regions.dta'))"},
                           ask=raising)
        self.assertEqual("ok", answer.status, answer.text)
        self.assertIn("3", answer.text)
        self.assertEqual([], asked)
        entry = list(runlog.read_entries(self.prep / "calc_log.jsonl"))[-1]
        self.assertEqual("not asked", entry["answer"])
        # The guard: no second read of assembled.dta, by read_data or by
        # pandas, and no write outside the scratch folder.
        dataset = str(self.dataset)
        rel = self.dataset.relative_to(self.survey).as_posix()
        for code, reason in (
                (f"read_data({rel!r})", "a reread of the masked dataset"),
                (f"pd.read_stata({dataset!r})", "a reread of the masked dataset"),
                (f"open({str(self.survey / 'planted.txt')!r}, 'w')",
                 "a write outside the scratch folder")):
            with self.subTest(code=code):
                answer = calc.call({"code": code}, ask=raising)
                self.assertEqual("blocked", answer.status, answer.text)
                self.assertIn(reason, answer.text)
                for raw in ("9001001", "R-773"):
                    self.assertNotIn(raw, answer.text)
        self.assertFalse((self.survey / "planted.txt").exists())
        self.assertEqual([], asked)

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

    def test_the_fill_has_no_calculation_tool(self):
        # CHANGED (2026-10-08): this test and three others ran calculations
        # in the fill. The fill has no tool now, also with a confirmed
        # dataset, so a call of it runs nothing and makes no scratch folder.
        runner = self.fill([[(CALC, {"code": "int(df.age.sum())"})]])
        self.assertNotIn(CALC, [tool["name"] for tool in runner.tools])
        self.assertNotIn("run_calculation", runner.system)
        reply = runner.replies[0][0]
        self.assertNotEqual("ok", reply.get("status"), reply)
        self.assertFalse(self.scratch.exists())
        self.assertEqual(session_limits.MAX_FILL_REQUESTS, runner.max_requests)
        self.assertEqual(10, runner.max_requests)

    def test_a_fill_with_no_confirmed_dataset_has_no_tool(self):
        runner = self.fill([[("read_column_profiles",
                              {"columns": ["Region"]})]], payload=False)
        self.assertNotIn(CALC, [tool["name"] for tool in runner.tools])
        self.assertNotIn("run_calculation", runner.system)


class TheFindTests(_SessionCase):

    def find(self, requests, *, calc=True):
        # CHANGED (2026-10-08): the find no longer asks calculator_for, so
        # the helper asserts that nobody calls it.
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
        self.assertEqual([], seen)
        return runners[0]

    def test_the_find_has_no_calculation_tool(self):
        # CHANGED (2026-10-08): this test was
        # test_the_find_runs_read_only_code_and_refuses_a_flag. The find has
        # no tool now, so a call of it runs nothing.
        runner = self.find([
            [(CALC, {"code": "df.Region.nunique()"})],
            [(qx.FIND_TOOL, geo.good_find())]])
        self.assertNotIn(CALC, [tool["name"] for tool in runner.tools])
        self.assertNotIn("run_calculation", runner.system)
        self.assertNotEqual("ok", runner.replies[0][0].get("status"))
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

    def raising_keyboard(self):
        """A calc_asker whose question raises, and the list of its calls."""
        asked: list = []

        def asker(*_args, **_kwargs):
            def ask(lines):
                asked.append(lines)
                raise AssertionError("the calculation asked a question")
            return ask

        return asked, mock.patch.object(card_conversation, "calc_asker", asker)

    def test_flagged_code_runs_with_no_question(self):
        # CHANGED (2026-11-21, flagged code runs): this test was
        # test_flagged_code_asks_and_a_yes_writes_into_the_scratch. Its old
        # asserts: the line "Type yes to run this calculation: yes" and the
        # flag line "line 1: to_csv writes a file" show, and the yes writes
        # out.csv. Now the question raises if it comes. The code runs, no
        # question and no flag panel show, and out.csv is in the scratch.
        asked, keyboard = self.raising_keyboard()
        with keyboard:
            code, lines, talks = self.talk(
                "df.head().to_csv('out.csv')\n'written'",
                "Set subnatid1 to the region labels.")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], asked)
        self.assertFalse(any("Type yes to run this calculation" in line
                             for line in lines), lines)
        self.assertFalse(any("line 1: to_csv writes a file" in line
                             for line in lines), lines)
        reply = talks[0]["replies"][0]
        self.assertEqual("ok", reply["status"], reply)
        self.assertIn("written", reply["result"])
        self.assertTrue((self.scratch / "out.csv").is_file())
        self.assertTrue(any(line.strip().startswith(
            "calculation: python on ") for line in lines), lines)

    def test_a_no_does_not_decline(self):
        # CHANGED (2026-11-21, flagged code runs): this test was
        # test_a_no_declines. Its old asserts: a typed no gives the status
        # "declined", and no scratch folder exists. Now no question comes,
        # so the "no" of the person is the next message of the talk and
        # nothing declines. The status is "ok", and the file is written.
        code, lines, talks = self.talk("df.head().to_csv('out.csv')",
                                       QUESTION, "no")
        self.assertEqual(0, code, "\n".join(lines))
        reply = talks[0]["replies"][0]
        self.assertEqual("ok", reply["status"], reply)
        self.assertNotIn("declined", [item.get("status")
                                      for talk in talks
                                      for item in talk["replies"]])
        self.assertTrue((self.scratch / "out.csv").is_file())

    def note_talk(self, answer):
        """One message: the agent runs flagged code and then writes a note,
        and the person answers the note question with ``answer``."""
        note = "subnatid1 comes from the column Region (3 codes)."  # INVENTED
        work = self.case.survey / run_tests.payload_fixtures.HARMONIZED / "Work"
        (work / "harmonization-readiness" / "metadata").mkdir(
            parents=True, exist_ok=True)
        script = run_tests.Script()
        script.talk_with = lambda opening, first: [
            (CALC, {"code": "df.head().to_csv('out.csv')\n'written'"}),
            ("write_readme", {"text": note, "mode": "create"})]
        script.talk_reply = "Done."
        asked, keyboard = self.raising_keyboard()
        with keyboard, mock.patch.object(card_conversation, "KEYS",
                                         lambda: None):
            code, lines = self.case.front_door(
                script, "yes", "s", QUESTION, answer, "", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], asked)
        self.assertIn(f"Type yes to write this note: {answer}",
                      [line.strip() for line in lines])
        replies = [item for item in script.sessions
                   if item.get("kind") == "card_conversation_task"
                   ][0]["replies"]
        self.assertEqual("ok", replies[0]["status"], replies)
        self.assertTrue((self.scratch / "out.csv").is_file())
        self.assertEqual("write_readme", replies[1]["tool"])
        return replies[1], work / "readme.txt"

    def test_the_note_tool_still_asks_after_flagged_code(self):
        # Added (2026-11-21, flagged code runs): in one message the agent
        # runs flagged code and then writes a note. The calculation asks
        # nothing, and the note keeps its typed yes.
        reply, note = self.note_talk("yes")
        self.assertIn("wrote", reply["result"])
        self.assertTrue(note.is_file())

    def test_a_no_to_the_note_writes_no_note(self):
        # Added (2026-11-21, flagged code runs): the other direction. The
        # calculation still runs, and a no to the note keeps the note out.
        reply, note = self.note_talk("no")
        self.assertIn("did not confirm", reply["result"])
        self.assertFalse(note.exists())

    def test_a_stalled_run_stops_with_stop_calculation(self):
        # Added (2026-11-18, the stop tool): the talk offers stop_calculation
        # next to run_calculation, and run_calculation requires code. An
        # INVENTED fake child stalls at once: it gives no processor report.
        tools = section_session._calc_module()
        folder = Path(tempfile.mkdtemp(prefix="calc_stall_"))
        self.addCleanup(shutil.rmtree, folder, True)
        fake = folder / "stall_child.py"
        # CHANGED (2026-11-20, a load is not a stall): the fake child also
        # writes the step "armed", the step where the real child starts the
        # code. A run before that step is still loading and never stalls.
        # Before, the fake wrote only "started".
        fake.write_text(
            "import json, sys, time\n"
            "for name in ('started', 'armed'):\n"
            "    sys.stderr.write('CALC_PHASE ' + json.dumps({'phase': name, "
            "'seconds': 0.1}) + '\\n')\n"
            "sys.stderr.flush()\n"
            "time.sleep(600)\n", encoding="utf-8")
        script = run_tests.Script()
        script.talk_with = lambda opening, first: [
            (CALC, {"code": "print(len(df))"}), (tools.STOP_TOOL_NAME, {})]
        script.talk_reply = "The calculation stalled, and I stopped it."
        offered, systems = [], []
        factory = script.factory

        def spy(provider, system, given, dispatch, *, observer=None):
            offered.append({tool["name"]: tool for tool in given})
            systems.append(str(system))
            return factory(provider, system, given, dispatch, observer=observer)

        script.factory = spy
        with mock.patch.object(card_conversation, "KEYS", lambda: None), \
                mock.patch.object(card_conversation, "CALC_CHECK_SECONDS", 1), \
                mock.patch.object(tools, "CPU_REPORT_SECONDS", 0.1), \
                mock.patch.object(tools, "CHILD", fake):
            code, lines = self.case.front_door(script, "yes", "s", QUESTION,
                                               "", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        talk = next(item for item in offered if CALC in item)
        # Added (2026-11-19): the prompt of the talk names the stop tool
        # and tells the agent to run a needed calculation at once.
        system = systems[offered.index(talk)]
        self.assertIn("Run a calculation that the question needs at once. "
                      "Do not ask the person first.",
                      " ".join(system.split()))
        self.assertIn("`stop_calculation`", system)
        self.assertNotIn("`action` set to `stop`", system)
        self.assertEqual(["code"], talk[CALC]["input_schema"]["required"])
        self.assertNotIn("action", talk[CALC]["input_schema"]["properties"])
        self.assertEqual({}, talk[tools.STOP_TOOL_NAME]["input_schema"][
            "properties"])
        replies = [item for item in script.sessions
                   if item.get("kind") == "card_conversation_task"][0]["replies"]
        self.assertEqual(["stalled", "stopped"],
                         [reply["status"] for reply in replies], replies)
        self.assertIn("Call stop_calculation", replies[0]["result"])
        self.assertEqual(tools.STOP_TOOL_NAME, replies[1]["tool"])
        self.assertIn("The agent stopped", replies[1]["result"])
        self.assertEqual(set(), tools._LIVE_PROCS)


class TheChangeCheckOfARun(unittest.TestCase):
    """Added (2026-10-07, final guard check, B4). Through the front door
    with scripted runners.

    CHANGED (2026-10-08): the find and the fill have no tool, so the run
    binding is tested with two [s] conversations of one run: a change in
    the first shows one flag WARNING line, and the second gets "off".
    Read-only code in both gives "ok" and no WARNING."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def run_with(self, first_code):
        script = run_tests.Script()
        codes = [first_code, "df.shape"]
        script.talk_with = lambda opening, first: [
            (CALC, {"code": codes.pop(0) if codes else "df.shape"})]
        script.talk_reply = "Done."
        with mock.patch.object(card_conversation, "KEYS", lambda: None):
            code, lines = self.case.front_door(script, "yes", "s", QUESTION,
                                               "", "s", QUESTION, "", "a",
                                               "a")
        replies = [(session.get("kind"), reply.get("status"))
                   for session in script.sessions
                   for reply in session["replies"] if reply.get("tool") == CALC]
        return code, lines, replies

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no os.mkfifo here")
    def test_a_change_in_s_turns_the_tool_off_for_the_run(self):
        fifo = self.case.survey / "pipe"
        code, lines, replies = self.run_with(
            f"pd.io.common.os.mkfifo({str(fifo)!r})")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([("card_conversation_task", "changed"),
                          ("card_conversation_task", "off")], replies)
        warnings = [line for line in lines if "WARNING" in line]
        self.assertEqual(1, len(warnings), lines)
        self.assertIn("new pipe", warnings[0])

    def test_read_only_code_in_each_conversation_keeps_the_tool_on(self):
        code, lines, replies = self.run_with("df.shape")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([("card_conversation_task", "ok"),
                          ("card_conversation_task", "ok")], replies)
        self.assertFalse(any("WARNING" in line for line in lines), lines)


if __name__ == "__main__":
    unittest.main()
