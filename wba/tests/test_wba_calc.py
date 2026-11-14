"""run_calculation in wba: the default pack, the folders in .wba, the gate
and the turn cap. Every file and value here is invented. No test makes a
model call or a network call."""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

import wba  # noqa: E402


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

    def test_flagged_code_asks_and_a_yes_writes_into_the_scratch(self):
        call = {"path": "data/persons.csv", "code": "df.to_csv('out.csv')"}
        with mock.patch("builtins.input", return_value="no"):
            self.assertEqual("The person did not confirm. Nothing ran.",
                             self.dispatch("run_calculation", call))
        with mock.patch("builtins.input", side_effect=EOFError):
            self.assertIn("No person is here to type yes",
                          self.dispatch("run_calculation", call))
        with mock.patch("builtins.input", return_value="yes"):
            self.dispatch("run_calculation", call)
        self.assertTrue((self.root / ".wba" / "calc_scratch"
                         / "out.csv").is_file())
        self.assertFalse((self.root / "data" / "out.csv").exists())
        self.assertIn("the files of this workspace", self.printed.getvalue())

    def test_the_prompt_names_it_and_the_turn_cap_resets(self):
        text = wba.build_system_text(self.root, set(self.registry.names()))
        self.assertIn("This session also mounts run_calculation", text)
        call = {"path": "data/persons.csv", "code": "1"}
        for _ in range(5):
            self.dispatch("run_calculation", call)
        self.assertIn("already ran 5 calculations",
                      self.dispatch("run_calculation", call))
        self.registry.new_turn()
        self.assertTrue(self.dispatch("run_calculation", call).startswith(
            "python, "))


class TheQuestionOfAHeldOutput(unittest.TestCase):
    """A held output asks to send the output. Flagged code asks to run the
    code. The panels are INVENTED."""

    def test_the_question_says_what_a_yes_does(self):
        asked, heads = [], []
        with mock.patch.object(wba.ui, "ask",
                               lambda prompt, *a, **k: asked.append(prompt) or "no"), \
                mock.patch.object(wba.ui, "confirm_panel",
                                  lambda action, lines: heads.append(action)):
            self.assertFalse(wba._calc_ask(
                ["SEND the output of a calculation on x.dta to the agent?",
                 "  print(1)"]))
            self.assertFalse(wba._calc_ask(
                ["RUN a Python calculation on x.dta", "  print(1)"]))
        self.assertEqual(["  Type yes to send this output to the agent: ",
                          "  Type yes to run this calculation: "], asked)
        self.assertEqual(["send this output to the agent",
                          "run this calculation"], heads)


if __name__ == "__main__":
    unittest.main()
