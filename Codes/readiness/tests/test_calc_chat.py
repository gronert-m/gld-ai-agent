"""run_calculation in the readiness chat (readiness, prep and plan stages).

Every survey, value and path here is invented. No test makes a model call
or a network call.

The tests prove both directions:
- read-only code runs with no question in each stage, and call_tool runs it
  from the menu of the plan stage;
- CHANGED (2026-11-20, flagged code runs): flagged code and read_data run
  with no question, also with a keyboard that says no, raises or is gone,
  and they write into <Work>/calc_scratch only. A rename and a move still
  ask. The owner, 2026-11-15: "Calculations should just run, the rename
  and movement of file from one to another can be approval-based";
- a run that waits gets a line at each check and the stall answer, and
  stop_calculation ends it;
- the scratch folder and the log bind nothing: no Work/harmonization-prep
  appears, so the next chat does not read a prep folder, and the Stata
  inventory leaves the scratch folder out;
- the sixth calculation of a turn runs nothing, and a new turn runs again.
"""
from __future__ import annotations

import contextlib
import io
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
READINESS = HERE.parents[0]
for folder in (READINESS, READINESS.parent / "tools"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import pandas as pd  # noqa: E402

import calc  # noqa: E402
import packs  # noqa: E402
import prep_paths  # noqa: E402
import readiness_chat as rc  # noqa: E402
import runlog  # noqa: E402
import stata_exec  # noqa: E402

DATASET = "TST_2020_LFS_V01_M/Data/Stata/persons.dta"
OTHER = "TST_2020_LFS_V01_M/Data/Stata/visits.dta"
DOC = "TST_2020_LFS_V01_M/Doc/Questionnaires/TST_2020_LFS_invented.txt"
# The sentence of each chat prompt about a needed calculation.
AT_ONCE = ("Run a calculation that the question needs at once. Do not ask "
           "the person first.")
# The gated tools of release 25, by name. The set of the chat must stay
# equal to it: a calculation runs with no question, and these verbs keep
# their typed yes.
GATED_TODAY = frozenset({
    "waive", "revoke_waiver", "rename_file", "move_file", "copy_file",
    "write_readme", "create_folder",
    "convert_document", "split_pdf", "merge_pdfs", "apply_proposed_action",
    "promote_doc", "apply_label_proposals", "run_doc_check",
    "convert_nesstar_to_dta",
    "set_assembly_step", "set_merge_keep", "write_assembly_do",
    "run_assembly_do", "set_duplicate_rules",
    "propose_code_change", "merge_code_change",
})


class _Survey(unittest.TestCase):

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.survey = Path(tmp.name).resolve() / "TST_2020_LFS"
        stata = self.survey / "TST_2020_LFS_V01_M" / "Data" / "Stata"
        stata.mkdir(parents=True)
        pd.DataFrame({"age": [10, 20, 30, 40], "sex": [1, 2, 1, 2]}).to_stata(
            stata / "persons.dta", write_index=False)
        pd.DataFrame({"visits": [3, 4]}).to_stata(stata / "visits.dta",
                                                  write_index=False)
        questionnaires = (self.survey / "TST_2020_LFS_V01_M" / "Doc"
                          / "Questionnaires")
        questionnaires.mkdir(parents=True)
        (questionnaires / "TST_2020_LFS_invented.txt").write_text(
            "An invented questionnaire.\n", encoding="utf-8")
        self.harmonized = self.survey / "TST_2020_LFS_V01_M_V01_A_GLD"
        self.metadata = (self.harmonized / "Work" / "harmonization-readiness"
                         / "metadata")
        self.metadata.mkdir(parents=True)
        self.work = prep_paths.work_folder(self.survey)
        self.scratch = self.work / "calc_scratch"
        self.printed = io.StringIO()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(contextlib.redirect_stdout(self.printed))
        self.stack = stack

    def answer_with(self, answer):
        """The keyboard: one answer for every question, or an exception.
        Each question goes into self.asked."""
        self.asked: list[str] = []

        def ask(prompt: str = "", *args, **kwargs) -> str:
            self.asked.append(str(prompt))
            if isinstance(answer, BaseException):
                raise answer
            return answer
        self.stack.enter_context(mock.patch.object(rc.ui, "ask", ask))

    def mount(self, stage: str):
        return rc.build_tools(self.metadata, None, survey_root=self.survey,
                              stage=stage)


class TheStages(_Survey):

    def test_each_stage_mounts_the_tool_and_it_is_not_gated(self):
        for stage in ("readiness", "prep", "plan"):
            with self.subTest(stage=stage):
                tools, _ = self.mount(stage)
                schema = next(t for t in tools
                              if t["name"] == "run_calculation")
                self.assertEqual(["path", "code"],
                                 schema["input_schema"]["required"])
        self.assertNotIn("run_calculation", rc.GATED_TOOLS)
        rc.assert_no_gated_tools([schema])
        self.assertEqual("Look at the data",
                         rc.PLAN_MENU_GROUPS["run_calculation"])

    def test_read_only_code_runs_with_no_question(self):
        self.answer_with(AssertionError("no question may be asked"))
        for stage in ("readiness", "prep"):
            with self.subTest(stage=stage):
                _, dispatch = self.mount(stage)
                text = dispatch("run_calculation",
                                {"path": DATASET, "code": "df.age.mean()"})
                self.assertTrue(text.startswith(
                    f"python, {DATASET}, 4 rows, 2 columns"), text)
                self.assertIn("25.0", text)
        # One dim screen line per call, and the log in the metadata folder.
        self.assertEqual(2, self.printed.getvalue().count(
            f"calculation: python on {DATASET}, ok, "))
        entries = list(runlog.read_entries(self.metadata / "calc_log.jsonl"))
        self.assertEqual(["ok", "ok"], [e["status"] for e in entries])

    def test_call_tool_runs_it_from_the_plan_menu(self):
        tools, dispatch = self.mount("plan")
        sent, tiered, menu = rc.plan_tiers(tools, dispatch)
        self.assertNotIn("run_calculation", [t["name"] for t in sent])
        self.assertIn("- run_calculation: Run a short read-only Python "
                      "calculation on one dataset and get what it prints.",
                      menu)
        text = tiered("call_tool", {"name": "run_calculation", "arguments": {
            "path": DATASET, "code": "int(df.sex.sum())"}})
        self.assertIn("\n6", text)

    def test_the_prompts_name_it(self):
        for stage in ("readiness", "prep", "plan"):
            text = " ".join(rc.system_text_for(stage, True).split())
            self.assertIn("run_calculation runs a short read-only Python "
                          "calculation on one dataset and sends what the "
                          "code prints", text)


class TheGate(_Survey):

    def test_a_no_and_no_keyboard_do_not_stop_flagged_code(self):
        # CHANGED (2026-11-20, flagged code runs): this test was
        # test_a_no_declines_and_no_keyboard_refuses. It asserted that a no
        # gives "The person did not confirm. Nothing ran.", that the red
        # box shows, and that no keyboard gives "No person is here to type
        # yes" and no scratch folder. Now flagged code runs with no
        # question in each chat (the owner, 2026-11-16: "rc25 should change
        # all involving calculation, so thats for all chats!!"). So the
        # test asserts that the code runs, that it writes into the scratch
        # folder, and that no question and no red box show.
        code = "df.to_csv('out.csv')\n'written'"
        for answer in ("no", EOFError(), AssertionError("no question")):
            with self.subTest(answer=answer):
                self.answer_with(answer)
                _, dispatch = self.mount("prep")
                text = dispatch("run_calculation",
                                {"path": DATASET, "code": code})
                self.assertIn("'written'", text)
                self.assertTrue((self.scratch / "out.csv").is_file())
                (self.scratch / "out.csv").unlink()
                self.assertEqual([], self.asked)
        self.assertNotIn("RUN a Python calculation", self.printed.getvalue())
        self.assertNotIn("Type yes", self.printed.getvalue())

    def test_flagged_code_writes_into_the_scratch_folder_only(self):
        # CHANGED (2026-11-20, flagged code runs): this test was
        # test_a_yes_writes_into_the_scratch_folder_only, with the keyboard
        # answer yes, and it asserted the log answer "yes". No question
        # shows now, so the keyboard raises at a question, and the log
        # answer is "not asked". The two asserts of the scratch folder and
        # of the Stata inventory stay as they were.
        self.answer_with(AssertionError("no question may be asked"))
        _, dispatch = self.mount("readiness")
        before = stata_exec._inventory(self.survey, self.work)
        text = dispatch("run_calculation", {
            "path": DATASET, "code": "df.to_csv('out.csv')\n'done'"})
        self.assertIn("'done'", text)
        self.assertTrue((self.scratch / "out.csv").is_file())
        self.assertEqual(before, stata_exec._inventory(self.survey,
                                                       self.work))
        entries = list(runlog.read_entries(self.metadata / "calc_log.jsonl"))
        self.assertEqual("not asked", entries[-1]["answer"])
        self.assertEqual(["line 1: to_csv writes a file"],
                         entries[-1]["flags"])

    def test_read_data_runs_with_a_raising_keyboard(self):
        self.answer_with(AssertionError("no question may be asked"))
        for stage in ("readiness", "prep", "plan"):
            with self.subTest(stage=stage):
                tools, dispatch = self.mount(stage)
                if stage == "plan":
                    _, dispatch, _ = rc.plan_tiers(tools, dispatch)
                    text = dispatch("call_tool", {
                        "name": "run_calculation", "arguments": {
                            "path": DATASET,
                            "code": f"int(read_data({OTHER!r}).visits.sum())"}})
                else:
                    text = dispatch("run_calculation", {
                        "path": DATASET,
                        "code": f"int(read_data({OTHER!r}).visits.sum())"})
                self.assertIn("\n7", text)
        self.assertEqual([], self.asked)

    def test_the_guard_still_blocks_in_the_chat(self):
        self.answer_with(AssertionError("no question may be asked"))
        _, dispatch = self.mount("prep")
        outside = self.survey.parent / "outside.csv"
        outside.write_text("a\n1\n", encoding="utf-8")
        household = self.work / "household-heads.csv"
        household.write_text("hhid,pid,before,after,reason\nH1,1,2,1,x\n",
                             encoding="utf-8")
        cases = {
            f"df.to_csv({str(self.survey / 'new.csv')!r})":
                "a write outside the scratch folder",
            f"pd.read_csv({str(outside)!r})": "a read outside",
            "read_data('../outside.csv')": "a read outside the root folder",
            "read_data('TST_2020_LFS_V01_M_V01_A_GLD/Work/"
            "household-heads.csv')": "the household list",
        }
        for code, reason in cases.items():
            with self.subTest(code=code):
                text = dispatch("run_calculation",
                                {"path": DATASET, "code": code})
                self.assertIn("The guard blocked", text)
                self.assertIn(reason, text)
        self.assertFalse((self.survey / "new.csv").exists())
        self.assertEqual([], self.asked)

    def test_a_rename_and_a_move_still_ask(self):
        self.assertEqual(GATED_TODAY, rc.GATED_TOOLS)
        self.assertNotIn("stop_calculation", rc.GATED_TOOLS)
        self.answer_with("no")
        _, dispatch = self.mount("prep")
        doc = self.survey / DOC
        for name, arguments in (
                ("rename_file", {"path": DOC,
                                 "new_name": "TST_2020_LFS_renamed.txt"}),
                ("move_file", {"path": DOC,
                               "destination": "TST_2020_LFS_V01_M/Doc"})):
            with self.subTest(tool=name):
                before = len(self.asked)
                dispatch(name, arguments)
                self.assertEqual(before + 1, len(self.asked), self.asked)
                self.assertTrue(doc.is_file())
        self.assertTrue(all("yes" in prompt.lower() for prompt in self.asked),
                        self.asked)


class TheMount(_Survey):

    def test_each_stage_mounts_run_with_a_check_of_40_seconds(self):
        self.assertEqual(40, rc.CALC_CHECK_SECONDS)
        for stage in ("readiness", "prep", "plan"):
            with self.subTest(stage=stage):
                with mock.patch.object(packs, "calc_pack",
                                       wraps=packs.calc_pack) as spy:
                    tools, _ = self.mount(stage)
                self.assertEqual(1, spy.call_count)
                options = spy.call_args.kwargs
                self.assertEqual("run", options["flagged"])
                self.assertEqual(40, options["check_seconds"])
                names = [tool["name"] for tool in tools]
                self.assertIn("run_calculation", names)
                self.assertIn("stop_calculation", names)
        self.assertEqual("Look at the data",
                         rc.PLAN_MENU_GROUPS["stop_calculation"])

    def test_each_prompt_holds_the_sentence(self):
        for stage in ("readiness", "prep", "plan"):
            with self.subTest(stage=stage):
                text = " ".join(rc.system_text_for(stage, True).split())
                self.assertIn(AT_ONCE, text)
                self.assertIn("call stop_calculation", text)

    def test_a_waiting_run_gets_the_lines_the_stall_and_the_stop(self):
        # An INVENTED fake child: it writes the step where the code starts,
        # then it waits and gives no processor report, so it stalls.
        folder = Path(tempfile.mkdtemp(prefix="calc_stall_"))
        self.addCleanup(shutil.rmtree, folder, True)
        fake = folder / "stall_child.py"
        fake.write_text(
            "import json, sys, time\n"
            "for name in ('started', 'armed'):\n"
            "    sys.stderr.write('CALC_PHASE ' + json.dumps({'phase': name, "
            "'seconds': 0.1}) + '\\n')\n"
            "sys.stderr.flush()\n"
            "time.sleep(600)\n", encoding="utf-8")
        self.answer_with(AssertionError("no question may be asked"))
        with mock.patch.object(rc, "CALC_CHECK_SECONDS", 0.5), \
                mock.patch.object(calc, "CPU_REPORT_SECONDS", 0.1), \
                mock.patch.object(calc, "CHILD", fake):
            _, dispatch = self.mount("prep")
            text = dispatch("run_calculation",
                            {"path": DATASET, "code": "print(len(df))"})
            self.assertTrue(text.startswith("Status: stalled."), text)
            self.assertIn("Call stop_calculation", text)
            stopped = dispatch("stop_calculation", {})
        printed = self.printed.getvalue()
        # The seconds of a line depend on the speed of the machine, so the
        # test reads the words around them.
        self.assertRegex(printed, (
            r"calculation: running for \d+ s, python on "
            + re.escape(DATASET) + r"\. Last step: calculation started "
            r"\(0\.1 s\)\. The code used no processor time since the last "
            r"check\."))
        self.assertRegex(printed, (
            r"calculation: stalled after \d+ s\. Last step: calculation "
            r"started \(0\.1 s\)\. The code used no processor time in 2 "
            r"checks\. The agent decides\."))
        self.assertIn("The agent stopped the calculation.", stopped)
        self.assertIn(f"calculation: python on {DATASET}, stopped, ", printed)
        self.assertEqual(set(), calc._LIVE_PROCS)
        # The other direction: with no run, stop_calculation stops nothing.
        self.assertEqual(calc.TEXTS["idle"],
                         dispatch("stop_calculation", {}))

    def test_a_long_run_that_works_gets_a_line_and_its_result(self):
        self.answer_with(AssertionError("no question may be asked"))
        # The process reports its processor time every 0.1 s here (5 s in
        # the chat), so each check of 0.5 s sees new processor time.
        with mock.patch.object(rc, "CALC_CHECK_SECONDS", 0.5), \
                mock.patch.object(calc, "CPU_REPORT_SECONDS", 0.1):
            _, dispatch = self.mount("prep")
            text = dispatch("run_calculation", {
                "path": DATASET,
                "code": "import time\nend = time.time() + 2.5\nn = 0\n"
                        "while time.time() < end:\n    n += 1\n'finished'"})
        self.assertIn("'finished'", text)
        printed = self.printed.getvalue()
        self.assertIn("calculation: running for ", printed)
        self.assertIn("The code is working.", printed)
        self.assertNotIn("stalled", printed)


class TheScratchFolderBindsNothing(_Survey):

    def test_no_prep_folder_appears_and_the_next_chat_reads_none(self):
        self.answer_with("yes")
        prep = prep_paths.prep_folder(self.survey)
        self.assertEqual(self.harmonized / "Work", self.work)
        for stage in ("readiness", "prep", "plan"):
            _, dispatch = self.mount(stage)
            dispatch("run_calculation", {
                "path": DATASET, "code": "df.to_csv('out.csv')\n'done'"})
        self.assertTrue((self.scratch / "out.csv").is_file())
        self.assertFalse(prep.exists())
        self.assertFalse(prep_paths.has_prep_outputs(self.scratch))
        self.assertEqual(self.work, prep_paths.work_folder(self.survey))
        # The next prep chat finds no prep folder, so it binds none: its
        # prep answer is the one of a survey that prep has not seen.
        _, dispatch = self.mount("prep")
        self.assertIn("has not run for this survey yet",
                      dispatch("read_assembly_plan", {}))
        self.assertFalse(prep.exists())
        self.assertEqual([], [p.name for p in self.scratch.iterdir()
                              if p.name.startswith("calc_job_")])

    def test_with_no_metadata_folder_the_log_goes_into_the_scratch(self):
        _, dispatch = rc.build_tools(None, None, survey_root=self.survey,
                                     stage="prep")
        dispatch("run_calculation", {"path": DATASET, "code": "1 + 1"})
        self.assertTrue((self.scratch / "calc_log.jsonl").is_file())
        self.assertFalse(prep_paths.prep_folder(self.survey).exists())


class TheTurnCap(_Survey):

    def test_the_sixth_call_of_a_turn_runs_nothing(self):
        _, dispatch = self.mount("readiness")
        call = {"path": DATASET, "code": "1 + 1"}
        texts = [dispatch("run_calculation", call) for _ in range(6)]
        self.assertTrue(all(t.startswith("python, ") for t in texts[:5]))
        self.assertIn("already ran 5 calculations", texts[5])
        dispatch.new_turn()
        self.assertTrue(dispatch("run_calculation", call).startswith(
            "python, "))


class TheQuestionOfFlaggedCode(unittest.TestCase):
    """Flagged code asks to run the code. The panel is INVENTED.

    CHANGED (2026-11-14, owner decision): the output check is gone, so the
    question to send a held output is gone with its assert."""

    def test_the_question_says_what_a_yes_does(self):
        asked, heads = [], []
        with mock.patch.object(rc.ui, "ask",
                               lambda prompt, *a, **k: asked.append(prompt) or "no"), \
                mock.patch.object(rc.ui, "confirm_panel",
                                  lambda action, lines: heads.append(action)):
            self.assertFalse(rc._calc_ask(
                ["RUN a Python calculation on x.dta", "  print(1)"]))
        self.assertEqual(["  Type yes to run this calculation: "], asked)
        self.assertEqual(["run this calculation"], heads)


if __name__ == "__main__":
    unittest.main()
