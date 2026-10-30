#!/usr/bin/env python3
"""Tests for the next steps that doc-review writes before the doc agent
opens.

Added 2026-10-29. The owner: "doc check doesn't really walk me through
what to do next". These tests prove three things. At the agent question,
the next steps are the open actions with the numbers of the screen, and
then each held finding with no action, numbered after the actions. At the
year question, the next steps hold the one finding, with a number that no
action of the run has. An action keeps its number when another action
leaves proposed_actions.json, so "action 2" in the chat is the 2 of the
screen.

Added 2026-10-30: when the agent converts a file, the rename of the new
file takes a number that no step of the agent had. The two closing files
then give each action the same number.

No model and no network: the agent command is captured. Every survey, file
and finding in here is invented.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from test_agent_context import Q, REASON, AgentCase  # noqa: E402

import run_full  # noqa: E402

YEAR_STEP = (f"Decide on {Q}: document year mismatch. {REASON} Waive it, "
             "archive it, or ask me to read it.")
# A file that a fake converter turns into NOTES.
SRC = "session_notes.src"
NOTES = "session_notes_2024.txt"


def screen_numbers(text: str) -> dict[str, int]:
    """The sentence and the number of each action that the long screen
    printed first."""
    block = text.split("Proposed actions for", 1)[1].split(
        "Nothing is deleted", 1)[0]
    return {sentence: int(number) for number, sentence
            in re.findall(r"^  (\d+)\. (.+)$", block, flags=re.M)}


class TestNextSteps(AgentCase):

    YEAR_ROUTED = True

    def test_the_agent_question_lists_the_actions_then_the_findings(self):
        doc = self.survey()
        # Agent yes, year question Enter, rename no.
        _, text, _, launched = self.run_cli(
            doc, self.responses(year=2019), ("yes", "", "no"))
        self.assertEqual(1, len(launched))
        self.assertIn("--next-steps", launched[0])
        blob = json.loads(self.spawned_plans[0])
        steps = blob["next_steps"]
        shown = screen_numbers(text)
        actions = [step for step in steps if "action" in step]
        self.assertTrue(actions)
        # Each action step has the number of the screen, which is also its
        # n in the file, and the sentence of its question.
        self.assertEqual(shown, {step["text"]: step["step"]
                                 for step in actions})
        self.assertEqual([step["step"] for step in actions],
                         [step["action"] for step in actions])
        self.assertEqual([a["n"] for a in blob["actions"]],
                         [step["action"] for step in actions])
        # Then the two held rows, numbered after the actions.
        last = max(shown.values())
        self.assertEqual(
            [{"step": last + 1, "file": Q, "text": YEAR_STEP},
             {"step": last + 2, "file": "empty.pdf",
              "text": "Decide on empty.pdf: file unreadable. Empty: the "
                      "file is empty (0 bytes)."}],
            steps[len(actions):])

    def test_the_year_question_lists_only_its_finding(self):
        doc = self.survey()
        # Agent no, year question a, closing question Enter, rename no.
        _, text, _, _ = self.run_cli(
            doc, self.responses(year=2019), ("no", "a", "", "no"))
        blob = json.loads(self.spawned_plans[0])
        numbers = [a["n"] for a in blob["actions"]]
        self.assertTrue(numbers)
        self.assertEqual([{"step": max(screen_numbers(text).values()) + 1,
                           "file": Q, "text": YEAR_STEP}],
                         blob["next_steps"])
        self.assertNotIn(blob["next_steps"][0]["step"], numbers)


class TestTheAgentConverts(AgentCase):
    """Added 2026-10-30. The agent converts a file in the chat, and the new
    file brings a new rename. The vertical screen asks it after the chat.
    Before, the new rename took the number of the first finding step: the
    agent had shown "3. Decide on ..." and the screen asked "File 3?"."""

    YEAR_ROUTED = True

    def setUp(self):
        super().setUp()
        doc_check = run_full.doc_check

        def convertibles(doc_dir):
            source = Path(doc_dir) / SRC
            return ([(source, source.with_name(NOTES))]
                    if source.is_file() else [])

        def convert(source, target, converter):  # noqa: ARG001
            Path(target).write_text("Notes of the survey round.\n" * 40,
                                    encoding="utf-8")
            return ""

        for patch in (
                mock.patch.object(doc_check, "convertible_documents",
                                  convertibles),
                mock.patch.object(doc_check, "converter_for",
                                  lambda suffix: ("fake-converter", "fake")),
                mock.patch.object(doc_check, "convert_one", convert),
                mock.patch.dict(os.environ,
                                {doc_check.ENV_SCREEN: "blocks"})):
            patch.start()
            self.addCleanup(patch.stop)
        doc_check._BLOCKS.clear()
        self.addCleanup(doc_check._BLOCKS.clear)

    def converted_run(self) -> tuple[list[str], list[dict], Path]:
        """Run doc-review on the vertical screen. The agent converts SRC.
        Returns the questions, the next steps the agent showed and the
        output folder."""
        doc = self.survey()
        (doc / SRC).write_bytes(b"legacy word-processor bytes")
        responses = self.responses(year=2019)
        blob = json.loads(responses.read_text())
        blob[NOTES] = dict(blob[Q], current_file_name=NOTES,
                           descriptor="Notes", document_year_stated=2024)
        responses.write_text(json.dumps(blob))
        out = self.tmp / "out"

        def agent_converts():
            # The executor of the tool of the agent (apply_proposed_action).
            plan = json.loads((out / "proposed_actions.json").read_text())
            step = next(a for a in plan["actions"] if a["kind"] == "convert")
            run_full.doc_check.execute_plan([step], doc, None)

        self.agent_does = agent_converts
        # Agent yes, year question Enter, the two renames no.
        _, _, asked, _ = self.run_cli(doc, responses, ("yes", "", "no", "no"))
        return asked, json.loads(self.spawned_plans[0])["next_steps"], out

    def test_the_new_action_never_takes_the_number_of_a_finding(self):
        asked, steps, out = self.converted_run()
        shown = {step["step"] for step in steps}
        self.assertEqual(2, len([step for step in steps if "file" in step]))
        # The questions after the chat: the annual report, then the notes.
        numbers = [int(re.fullmatch(r"File (\d+)\? \(y/n\):",
                                    prompt.strip()).group(1))
                   for prompt in asked[2:]]
        self.assertIn(numbers[0], shown)
        self.assertNotIn(numbers[1], shown)
        closing = json.loads((out / "proposed_actions.json").read_text())
        self.assertEqual(numbers[1], next(a["n"] for a in closing["actions"]
                                          if a["file"] == NOTES))

    def test_the_closing_files_number_the_actions_the_same_way(self):
        """The closing vertical screen prints nothing, and
        doc_check_screen.json numbered its actions from 1 there, while
        proposed_actions.json kept the numbers of the run."""
        _, _, out = self.converted_run()
        closing = json.loads((out / "proposed_actions.json").read_text())
        screen = json.loads((out / "doc_check_screen.json").read_text())
        numbers = [a["n"] for a in closing["actions"]]
        self.assertNotEqual(list(range(1, len(numbers) + 1)), numbers)
        self.assertEqual(numbers,
                         [a["n"] for a in screen["proposed_actions"]])


class TestTheYearArchive(AgentCase):
    """Added 2026-10-30. After the agent opens at the year question, the
    closing answer "a" asks to archive the file. The vertical screen asked
    "Archive 1?", and 1 was the number of another action. The question now
    has the number of the step that the agent showed for the file."""

    YEAR_ROUTED = True

    def setUp(self):
        super().setUp()
        doc_check = run_full.doc_check
        patch = mock.patch.dict(os.environ, {doc_check.ENV_SCREEN: "blocks"})
        patch.start()
        self.addCleanup(patch.stop)
        doc_check._BLOCKS.clear()
        self.addCleanup(doc_check._BLOCKS.clear)

    def test_the_archive_question_has_the_number_of_the_step(self):
        doc = self.survey()
        # Agent no, year question a, closing question a, archive no,
        # rename no.
        _, _, asked, _ = self.run_cli(
            doc, self.responses(year=2019), ("no", "a", "a", "no", "no"))
        blob = json.loads(self.spawned_plans[0])
        archive = [int(found.group(1)) for found in
                   (re.fullmatch(r"Archive (\d+)\? \(y/n\):", prompt.strip())
                    for prompt in asked) if found]
        self.assertEqual([blob["next_steps"][0]["step"]], archive)
        self.assertNotIn(archive[0], [a["n"] for a in blob["actions"]])


class TestOneNumberForOneAction(unittest.TestCase):

    def setUp(self):
        shown = list(run_full.doc_check._SHOWN_PLAN)
        self.addCleanup(run_full.doc_check._SHOWN_PLAN.__setitem__,
                        slice(None), shown)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def test_an_action_keeps_its_number_when_another_one_leaves(self):
        """The screen showed a, b and c. a was done, and d came later. The
        file had n 1 and 2 for b and d before 2026-10-29."""
        run_full.doc_check._SHOWN_PLAN[:] = ["a", "b", "c"]
        result = SimpleNamespace(manifest=SimpleNamespace(survey_id="XYZ"))
        plan = [{"kind": "rename", "sentence": "b"},
                {"kind": "rename", "sentence": "d"}]
        run_full.save_plan_json(self._tmp.name, result, "REVIEW", plan)
        blob = json.loads((Path(self._tmp.name) / "proposed_actions.json")
                          .read_text())
        self.assertEqual([2, 4], [a["n"] for a in blob["actions"]])
        self.assertNotIn("next_steps", blob)
        self.assertEqual(1, run_full.doc_check.action_number(
            {"sentence": "a"}))


if __name__ == "__main__":
    unittest.main()
