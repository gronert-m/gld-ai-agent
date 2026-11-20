"""The other paths of the vertical readiness screen: no Stata, a held-back
source, the agent that changes something, and the end of the screen with
no chat after the verdict. Each path keeps its stop or its fact on the
screen and an item in the closing (BRAINSTORM section 7).

No model is called: the agents and the chat are refused or replaced by a
stand-in that writes one change record, as an agent session would.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import readiness_blocks as rb  # noqa: E402
import run_readiness  # noqa: E402
import runlog  # noqa: E402
import screen_fixtures as sf  # noqa: E402


def run(case, answers, *flags, patches=(), readme=True):
    holder = tempfile.TemporaryDirectory()
    case.addCleanup(holder.cleanup)
    root = Path(holder.name)
    survey = sf.messy_survey(root, readme=readme)
    with sf.readiness_run(answers, responses=sf.MSY_RESPONSES,
                          root=root) as (out, script):
        for patch in patches:
            patch.start()
        try:
            sys.argv = ["run_readiness.py", str(survey), "--sign-in",
                        "desktop", *flags]
            try:
                run_readiness.main()
            except SystemExit:
                pass
        finally:
            for patch in patches:
                patch.stop()
    return sf.visible(out.getvalue()), script, survey


class TestNoStata(unittest.TestCase):
    def test_no_stata_says_so_and_asks_nothing_about_converting(self):
        no_stata = mock.patch.object(
            run_readiness, "find_stata",
            return_value=(None, "Stata was not found. Point STATA_EXE at "
                                "your Stata executable"))
        shown, script, _ = run(self, ["no", "no"], "--no-chat",
                               patches=[no_stata])
        self.assertIn("conversion: Stata was not found. Point STATA_EXE at "
                      "your Stata executable", shown)
        self.assertNotIn("Convert income.csv to Stata?", shown)
        closing = shown[shown.index("NOT READY"):]
        self.assertIn("Convert income.csv: Stata was not found.", closing)


class TestTheAgentThatChangesSomething(unittest.TestCase):
    def test_the_agent_opens_on_the_file_of_the_flow(self):
        seen = []

        def agent(command):
            seen.append(command)
            return 0

        opened = mock.patch.object(rb, "_open_chat", side_effect=agent)
        shown, _, _ = run(self, ["no", "no", "yes", "no"],
                          patches=[opened])
        first = seen[0]
        self.assertIn("--ask", first)
        asked = first[first.index("--ask") + 1]
        self.assertIn("income.csv", asked)
        # Names only: the first question holds no data value.
        self.assertNotIn("1,", asked)
        self.assertIn("The agent changed nothing, so no check runs again.",
                      shown)

    def test_an_agent_change_marks_the_checks_again(self):
        def agent(command):
            if "--ask" not in command:
                return 0
            metadata = Path(command[command.index("--data") + 1])
            runlog.RunLog(metadata, "data", "MSY_2024_LFS").record(
                "moved", actor="person via chat",
                **{"from": "Data/Original/income.csv",
                   "to": "Data/Original/Archive/income.csv"})
            return 0

        opened = mock.patch.object(rb, "_open_chat", side_effect=agent)
        shown, _, _ = run(self, ["no", "no", "yes", "no"],
                          patches=[opened])
        self.assertIn("The agent made 1 change(s) (1 moved). data-check and "
                      "the doc check run again.", " ".join(shown.split()))
        self.assertIn("data-check ran again", shown)


class TestNoChatAfterTheVerdict(unittest.TestCase):
    # CHANGED (2026-11-20, decision 25 of release 26): the class was
    # TestTheChatThatChangesSomething, and the test was
    # test_a_chat_change_prints_a_new_verdict. It asserted that the chat
    # after the verdict opened, that its change printed RECHECK, and that
    # the screen showed a second verdict. The owner asked on 2026-11-19 to
    # remove the CHAT block, so the test now asserts that no chat opens
    # after the verdict and that the screen ends with the one verdict.
    def test_no_chat_opens_after_the_verdict(self):
        seen = []

        def chat(command):
            # The stand-in of the old chat: it moves a file when it opens.
            seen.append(command)
            if "--ask" in command:
                return 0
            metadata = Path(command[command.index("--data") + 1])
            runlog.RunLog(metadata, "data", "MSY_2024_LFS").record(
                "moved", actor="person via chat",
                **{"from": "Data/Stata/hh_roster (1).dta",
                   "to": "Data/Stata/Archive/hh_roster (1).dta"})
            return 7

        codes = []

        def blocks_run(*args, **kwargs):
            codes.append(real_run_blocks(*args, **kwargs))
            return codes[-1]

        real_run_blocks = rb.run_blocks
        opened = mock.patch.object(rb, "_open_chat", side_effect=chat)
        counted = mock.patch.object(rb, "run_blocks", side_effect=blocks_run)
        shown, _, survey = run(self, ["no", "no", "no", "no"], "--no-convert",
                               patches=[opened, counted])
        # The person said no to the data prep agent, so no chat opens.
        self.assertEqual([], seen)
        self.assertNotIn("RECHECK", shown)
        self.assertNotIn("CHAT", shown)
        self.assertNotIn("readiness chat", shown)
        self.assertNotIn("Type exit", shown)
        self.assertEqual(1, shown.count("NOT READY for harmonization-prep"))
        self.assertTrue(shown.rstrip().endswith(
            "details  MSY_2024_LFS_V01_M_V01_A_GLD/Work/"
            "harmonization-readiness/"), shown[-300:])
        # The run returns 0, and no file moved after the verdict.
        self.assertEqual([0], codes)
        stata = survey / "MSY_2024_LFS_V01_M" / "Data" / "Stata"
        self.assertTrue((stata / "hh_roster (1).dta").is_file())
        self.assertFalse((stata / "Archive" / "hh_roster (1).dta").exists())


class TestThePaidDocCheckAgain(unittest.TestCase):
    def test_the_question_is_in_the_block_with_the_one_prompt_form(self):
        import io  # noqa: PLC0415
        import blocks  # noqa: PLC0415
        import child_screen  # noqa: PLC0415
        import survey_tools  # noqa: PLC0415

        out = io.StringIO()
        script = sf.Script(["y"], out)
        view = blocks.Blocks(child_screen.Screen(out), ask=script)
        panel, confirm = rb.rerun_hooks(view, "the agent changed the survey")
        count = mock.Mock(fresh=["a.pdf", "b.pdf"], cached=1, ceiling=12)
        panel("run doc check", survey_tools.doc_check_cost_lines(
            count, "harmonization-readiness"))
        self.assertEqual("y", confirm("  Type yes to spend the model calls: "))
        text = out.getvalue()
        self.assertIn("Run the doc check again? It is billable, and back "
                      "cannot undo it.", text)
        self.assertIn("2 file(s) need billable model calls; 1 are read from "
                      "the cache free.", text)
        self.assertIn("The run is capped at 12 billed call(s).", text)
        self.assertNotIn("Yes, y or yeah", text)
        self.assertEqual("Type yes to run it (Enter skips): y",
                         script.prompts[0] + " y")

    def test_the_panel_keeps_every_line_that_is_not_blank(self):
        # Added (2026-10-17, later list): the filter of the lines that start
        # with "Yes, y or yeah" is gone, because no box prints that sentence
        # now. A blank line is still left out. The lines are invented.
        import io  # noqa: PLC0415
        import blocks  # noqa: PLC0415
        import child_screen  # noqa: PLC0415

        out = io.StringIO()
        view = blocks.Blocks(child_screen.Screen(out), ask=sf.Script([], out))
        seen = []
        with mock.patch.object(view, "question",
                               side_effect=lambda text, facts: seen.append(facts)):
            panel, _confirm = rb.rerun_hooks(view, "the agent changed the survey")
            panel("run doc check", ["title", "  3 files are new.  ", "",
                                    "   ", "Yes, y or yeah: an invented line."])
        self.assertEqual([["3 files are new.",
                           "Yes, y or yeah: an invented line."]], seen)


if __name__ == "__main__":
    unittest.main()
