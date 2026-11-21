"""run_calculation in wba: the default pack, the folders in .wba, the gate
and the turn cap. Every file and value here is invented. No test makes a
model call or a network call.

CHANGED (2026-11-20, flagged code runs): the wba mounts the calculation
with flagged "run" and a check every 40 seconds. Flagged code runs with no
typed yes, and the pack also mounts stop_calculation. The file verbs and
run_command keep their typed yes. Each rule is tested in both directions.
"""
from __future__ import annotations

import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1] / "Codes" / "tools"
for _folder in (HERE.parent, TOOLS):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas as pd  # noqa: E402

import wba  # noqa: E402
import calc  # noqa: E402
import packs  # noqa: E402

# The sentence of each chat prompt about a needed calculation.
AT_ONCE = ("Run a calculation that the question needs at once. Do not ask "
           "the person first.")


class WbaCalculation(unittest.TestCase):

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "workspace"
        (self.root / "data").mkdir(parents=True)
        pd.DataFrame({"age": [10, 20, 30], "sex": [1, 2, 1]}).to_csv(
            self.root / "data" / "persons.csv", index=False)
        self.printed = io.StringIO()
        redirect = contextlib.redirect_stdout(self.printed)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        self.registry = wba.mount_packs(list(wba.ALL_PACKS), self.root)
        self.dispatch = wba.build_dispatch(wba.WorkspaceTools(self.root),
                                           self.registry)

    def test_read_only_code_runs_and_the_log_is_in_wba(self):
        with mock.patch("builtins.input",
                        side_effect=AssertionError("no question")):
            text = self.dispatch("run_calculation", {
                "path": "data/persons.csv", "code": "df.age.sum()"})
        self.assertTrue(text.startswith("python, data/persons.csv, 3 rows"),
                        text)
        self.assertIn("60", text)
        self.assertTrue((self.root / ".wba" / "calc_log.jsonl").is_file())
        self.assertIn("calculation: python on data/persons.csv, ok",
                      self.printed.getvalue())

    def test_a_no_and_no_keyboard_do_not_stop_flagged_code(self):
        # CHANGED (2026-11-20, flagged code runs): this test was
        # test_flagged_code_asks_and_a_yes_writes_into_the_scratch. It
        # asserted that a no gives "The person did not confirm. Nothing
        # ran.", that no keyboard gives "No person is here to type yes",
        # that a yes writes into the scratch folder, and that the red box
        # names "the files of this workspace". Now flagged code runs with
        # no question in each chat (the owner, 2026-11-16: "rc25 should
        # change all involving calculation, so thats for all chats!!"). So
        # the test asserts that the code runs for each answer, that it
        # writes into the scratch folder only, and that no question and no
        # red box show. The two asserts of the scratch folder stay.
        call = {"path": "data/persons.csv",
                "code": "df.to_csv('out.csv')\n'written'"}
        scratch = self.root / ".wba" / "calc_scratch"
        for answer in ("no", EOFError(), AssertionError("no question")):
            with self.subTest(answer=answer):
                asked = []

                def keyboard(prompt="", answer=answer):
                    asked.append(prompt)
                    if isinstance(answer, BaseException):
                        raise answer
                    return answer

                with mock.patch("builtins.input", keyboard):
                    text = self.dispatch("run_calculation", call)
                self.assertIn("'written'", text)
                self.assertTrue((scratch / "out.csv").is_file())
                self.assertFalse((self.root / "data" / "out.csv").exists())
                (scratch / "out.csv").unlink()
                self.assertEqual([], asked)
        printed = self.printed.getvalue()
        self.assertNotIn("RUN a Python calculation", printed)
        self.assertNotIn("Type yes", printed)
        self.assertNotIn("the files of this workspace", printed)

    def test_the_log_keeps_the_answer_not_asked(self):
        with mock.patch("builtins.input",
                        side_effect=AssertionError("no question")):
            self.dispatch("run_calculation", {
                "path": "data/persons.csv", "code": "df.to_csv('out.csv')"})
            self.dispatch("run_calculation", {
                "path": "data/persons.csv", "code": "len(df)"})
        entries = list(calc.runlog.read_entries(
            self.root / ".wba" / "calc_log.jsonl"))
        self.assertEqual("not asked", entries[-2]["answer"])
        self.assertEqual(["line 1: to_csv writes a file"],
                         entries[-2]["flags"])
        # The other direction: code that only reads has no flag.
        self.assertFalse(entries[-1].get("flags"))

    def test_read_data_runs_with_a_raising_keyboard(self):
        pd.DataFrame({"visits": [3, 4]}).to_csv(
            self.root / "data" / "visits.csv", index=False)
        with mock.patch("builtins.input",
                        side_effect=AssertionError("no question")):
            text = self.dispatch("run_calculation", {
                "path": "data/persons.csv",
                "code": "int(read_data('data/visits.csv').visits.sum())"})
        self.assertIn("\n7", text)

    def test_the_guard_still_blocks_in_the_wba(self):
        outside = self.root.parent / "outside.csv"
        outside.write_text("a\n1\n", encoding="utf-8")
        cases = {
            f"df.to_csv({str(self.root / 'data' / 'new.csv')!r})":
                "a write outside the scratch folder",
            f"pd.read_csv({str(outside)!r})": "a read outside",
            "read_data('../outside.csv')": "a read outside the root folder",
        }
        with mock.patch("builtins.input",
                        side_effect=AssertionError("no question")):
            for code, reason in cases.items():
                with self.subTest(code=code):
                    text = self.dispatch("run_calculation", {
                        "path": "data/persons.csv", "code": code})
                    self.assertIn("The guard blocked", text)
                    self.assertIn(reason, text)
            program = self.dispatch("run_calculation", {
                "path": "data/persons.csv",
                "code": "import subprocess\n"
                        "subprocess.run(['echo', 'invented'])"})
        self.assertIn("The guard blocked", program)
        self.assertFalse((self.root / "data" / "new.csv").exists())

    def test_a_write_a_move_a_copy_and_a_command_still_ask(self):
        asked = []

        def keyboard(prompt=""):
            asked.append(prompt)
            return "no"

        cases = (
            ("write_file", {"path": "new.txt", "content": "invented"}),
            ("move_file", {"path": "data/persons.csv",
                           "destination": "moved.csv"}),
            ("copy_file", {"path": "data/persons.csv",
                           "destination": "copied.csv"}),
            ("run_command", {"command": "echo invented"}),
        )
        with mock.patch("builtins.input", keyboard):
            for name, arguments in cases:
                with self.subTest(tool=name):
                    before = len(asked)
                    self.dispatch(name, arguments)
                    self.assertEqual(before + 1, len(asked), asked)
        self.assertTrue(all("yes" in prompt.lower() for prompt in asked),
                        asked)
        self.assertFalse((self.root / "new.txt").exists())
        self.assertFalse((self.root / "moved.csv").exists())
        self.assertFalse((self.root / "copied.csv").exists())
        self.assertTrue((self.root / "data" / "persons.csv").is_file())

    def test_the_prompt_names_it_and_the_turn_cap_resets(self):
        text = wba.build_system_text(self.root, set(self.registry.names()))
        self.assertIn("This session also mounts run_calculation", text)
        self.assertIn(AT_ONCE, " ".join(text.split()))
        self.assertIn("call stop_calculation", text)
        call = {"path": "data/persons.csv", "code": "1"}
        for _ in range(5):
            self.dispatch("run_calculation", call)
        self.assertIn("already ran 5 calculations",
                      self.dispatch("run_calculation", call))
        self.registry.new_turn()
        self.assertTrue(self.dispatch("run_calculation", call).startswith(
            "python, "))


class TheMount(unittest.TestCase):
    """The options of the calculation pack of the wba."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "workspace"
        (self.root / "data").mkdir(parents=True)
        pd.DataFrame({"age": [10, 20, 30]}).to_csv(
            self.root / "data" / "persons.csv", index=False)
        self.printed = io.StringIO()
        redirect = contextlib.redirect_stdout(self.printed)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)

    def test_the_pack_runs_flagged_code_with_a_check_of_40_seconds(self):
        self.assertEqual(40, wba.CALC_CHECK_SECONDS)
        with mock.patch.object(packs, "calc_pack",
                               wraps=packs.calc_pack) as spy:
            registry = wba.mount_packs(["calc"], self.root)
        self.assertEqual(1, spy.call_count)
        options = spy.call_args.kwargs
        self.assertEqual("run", options["flagged"])
        self.assertEqual(40, options["check_seconds"])
        self.assertEqual("workspace", options["place"])
        folder = self.root / ".wba"
        self.assertEqual(folder / "calc_scratch", Path(options["scratch"]))
        self.assertEqual(folder, Path(options["log_dir"]))
        self.assertEqual(["run_calculation", "stop_calculation"],
                         registry.names())
        names = [schema["name"] for schema in registry.schemas()]
        self.assertIn("stop_calculation", names)
        # Neither tool asks a typed yes: the registry gates neither.
        for name in ("run_calculation", "stop_calculation"):
            self.assertFalse(registry._tools[name].gated, name)

    def test_with_no_calc_pack_no_stop_tool_and_no_sentence(self):
        # The other direction: --pack gld mounts no calculation, so the
        # prompt names neither tool.
        registry = wba.mount_packs(["gld"], self.root)
        self.assertNotIn("stop_calculation", registry.names())
        text = wba.build_system_text(self.root, set(registry.names()))
        self.assertNotIn(AT_ONCE, " ".join(text.split()))
        self.assertNotIn("stop_calculation", text)

    def test_a_waiting_run_gets_the_lines_the_stall_and_the_stop(self):
        # An INVENTED fake child: it writes the step where the code starts,
        # then it waits and gives no processor report, so it stalls.
        folder = Path(tempfile.mkdtemp(prefix="wba_calc_stall_"))
        self.addCleanup(shutil.rmtree, folder, True)
        fake = folder / "stall_child.py"
        fake.write_text(
            "import json, sys, time\n"
            "for name in ('started', 'armed'):\n"
            "    sys.stderr.write('CALC_PHASE ' + json.dumps({'phase': name, "
            "'seconds': 0.1}) + '\\n')\n"
            "sys.stderr.flush()\n"
            "time.sleep(600)\n", encoding="utf-8")
        with mock.patch.object(wba, "CALC_CHECK_SECONDS", 0.5), \
                mock.patch.object(calc, "CPU_REPORT_SECONDS", 0.1), \
                mock.patch.object(calc, "CHILD", fake), \
                mock.patch("builtins.input",
                           side_effect=AssertionError("no question")):
            registry = wba.mount_packs(["calc"], self.root)
            dispatch = wba.build_dispatch(wba.WorkspaceTools(self.root),
                                          registry)
            text = dispatch("run_calculation", {
                "path": "data/persons.csv", "code": "print(len(df))"})
            self.assertTrue(text.startswith("Status: stalled."), text)
            self.assertIn("Call stop_calculation", text)
            stopped = dispatch("stop_calculation", {})
        printed = self.printed.getvalue()
        # The seconds of a line depend on the speed of the machine, so the
        # test reads the words around them.
        self.assertRegex(printed, (
            r"calculation: running for \d+ s, python on data/persons\.csv\. "
            r"Last step: calculation started \(0\.1 s\)\."))
        self.assertRegex(printed, r"calculation: stalled after \d+ s\.")
        self.assertIn("The agent stopped the calculation.", stopped)
        self.assertIn("calculation: python on data/persons.csv, stopped, ",
                      printed)
        self.assertEqual(set(), calc._LIVE_PROCS)
        # The other direction: with no run, stop_calculation stops nothing.
        self.assertEqual(calc.TEXTS["idle"], dispatch("stop_calculation", {}))

    def test_a_long_run_that_works_gets_a_line_and_its_result(self):
        # The process reports its processor time every 0.1 s here (5 s in
        # the wba), so each check of 0.5 s sees new processor time. The run
        # takes about 2.5 s, longer than the old limit would allow in this
        # scale, and it ends with its result.
        with mock.patch.object(wba, "CALC_CHECK_SECONDS", 0.5), \
                mock.patch.object(calc, "CPU_REPORT_SECONDS", 0.1), \
                mock.patch("builtins.input",
                           side_effect=AssertionError("no question")):
            registry = wba.mount_packs(["calc"], self.root)
            dispatch = wba.build_dispatch(wba.WorkspaceTools(self.root),
                                          registry)
            text = dispatch("run_calculation", {
                "path": "data/persons.csv",
                "code": "import time\nend = time.time() + 2.5\nn = 0\n"
                        "while time.time() < end:\n    n += 1\n'finished'"})
        self.assertIn("'finished'", text)
        printed = self.printed.getvalue()
        self.assertIn("calculation: running for ", printed)
        self.assertIn("The code is working.", printed)
        self.assertNotIn("stalled", printed)


class TheQuestionOfFlaggedCode(unittest.TestCase):
    """Flagged code asks to run the code. The panel is INVENTED.

    CHANGED (2026-11-14, owner decision): the output check is gone, so the
    question to send a held output is gone with its assert."""

    def test_the_question_says_what_a_yes_does(self):
        asked, heads = [], []
        with mock.patch.object(wba.ui, "ask",
                               lambda prompt, *a, **k: asked.append(prompt) or "no"), \
                mock.patch.object(wba.ui, "confirm_panel",
                                  lambda action, lines: heads.append(action)):
            self.assertFalse(wba._calc_ask(
                ["RUN a Python calculation on x.dta", "  print(1)"]))
        self.assertEqual(["  Type yes to run this calculation: "], asked)
        self.assertEqual(["run this calculation"], heads)


if __name__ == "__main__":
    unittest.main()
