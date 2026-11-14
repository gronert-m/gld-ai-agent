"""run_calculation in the readiness chat (readiness, prep and plan stages).

Every survey, value and path here is invented. No test makes a model call
or a network call.

The tests prove both directions:
- read-only code runs with no question in each stage, and call_tool runs it
  from the menu of the plan stage;
- flagged code asks the person; a no declines, no keyboard refuses, a yes
  writes into <Work>/calc_scratch only;
- the scratch folder and the log bind nothing: no Work/harmonization-prep
  appears, so the next chat does not read a prep folder, and the Stata
  inventory leaves the scratch folder out;
- the sixth calculation of a turn runs nothing, and a new turn runs again.
"""
from __future__ import annotations

import contextlib
import io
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

import prep_paths  # noqa: E402
import readiness_chat as rc  # noqa: E402
import runlog  # noqa: E402
import stata_exec  # noqa: E402

DATASET = "TST_2020_LFS_V01_M/Data/Stata/persons.dta"


class _Survey(unittest.TestCase):

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.survey = Path(tmp.name).resolve() / "TST_2020_LFS"
        stata = self.survey / "TST_2020_LFS_V01_M" / "Data" / "Stata"
        stata.mkdir(parents=True)
        pd.DataFrame({"age": [10, 20, 30, 40], "sex": [1, 2, 1, 2]}).to_stata(
            stata / "persons.dta", write_index=False)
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
        """The keyboard: one answer for every question, or an exception."""
        def ask(prompt: str = "") -> str:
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

    def test_a_no_declines_and_no_keyboard_refuses(self):
        code = "df.to_csv('out.csv')"
        self.answer_with("no")
        _, dispatch = self.mount("prep")
        self.assertEqual("The person did not confirm. Nothing ran.",
                         dispatch("run_calculation",
                                  {"path": DATASET, "code": code}))
        self.assertIn("RUN a Python calculation on " + DATASET,
                      self.printed.getvalue())
        self.stack.close()
        # CHANGED (2026-10-09, ReadMe writer lander): the new stack also
        # closes at the end of the test. Before, its patch of ui.ask stayed,
        # so every later test in the same run read a closed keyboard.
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.answer_with(EOFError())
        _, dispatch = self.mount("prep")
        text = dispatch("run_calculation", {"path": DATASET, "code": code})
        self.assertIn("No person is here to type yes", text)
        self.assertFalse(self.scratch.exists())

    def test_a_yes_writes_into_the_scratch_folder_only(self):
        self.answer_with("yes")
        _, dispatch = self.mount("readiness")
        before = stata_exec._inventory(self.survey, self.work)
        text = dispatch("run_calculation", {
            "path": DATASET, "code": "df.to_csv('out.csv')\n'done'"})
        self.assertIn("'done'", text)
        self.assertTrue((self.scratch / "out.csv").is_file())
        self.assertEqual(before, stata_exec._inventory(self.survey,
                                                       self.work))
        entries = list(runlog.read_entries(self.metadata / "calc_log.jsonl"))
        self.assertEqual("yes", entries[-1]["answer"])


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


class TheQuestionOfAHeldOutput(unittest.TestCase):
    """A held output asks to send the output. Flagged code asks to run the
    code. The panels are INVENTED."""

    def test_the_question_says_what_a_yes_does(self):
        asked, heads = [], []
        with mock.patch.object(rc.ui, "ask",
                               lambda prompt, *a, **k: asked.append(prompt) or "no"), \
                mock.patch.object(rc.ui, "confirm_panel",
                                  lambda action, lines: heads.append(action)):
            self.assertFalse(rc._calc_ask(
                ["SEND the output of a calculation on x.dta to the agent?",
                 "  print(1)"]))
            self.assertFalse(rc._calc_ask(
                ["RUN a Python calculation on x.dta", "  print(1)"]))
        self.assertEqual(["  Type yes to send this output to the agent: ",
                          "  Type yes to run this calculation: "], asked)
        self.assertEqual(["send this output to the agent",
                          "run this calculation"], heads)


if __name__ == "__main__":
    unittest.main()
