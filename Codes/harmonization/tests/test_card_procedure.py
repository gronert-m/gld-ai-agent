"""The card procedure of the talk agent (added 2026-11-14).

The prompt of the talk holds the ordered steps of each message. Code adds
a short reminder to each message of the person, and a second note after
every 3 requests of one message. The transcript report counts the tool
calls of each message and says if the agent wrote text before its first
tool call. All messages and replies here are INVENTED."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import card_conversation as cc  # noqa: E402
import talk_transcript  # noqa: E402
import test_talk_transcript as tt  # noqa: E402

FIRST_LINE = "How you work on each message, in order:"
PLAN = "I read the profile of Region. Then I answer."
READ = ("read_column_profiles", {"columns": ["Region"]})
ASKED = "The person asked:"
# Six reads of new columns. A read that repeats an earlier read counts as
# no progress, and three such requests stop the message.
COLUMNS = (["Region"], ["Urban_Rural"], ["district_name"], ["hhid"],
           ["pid"], ["Region", "Urban_Rural"])


def notes_of(gateway, request: int) -> list[str]:
    """The texts of the notes that request ``request`` (from 1) carried."""
    found = []
    for item in gateway.kwargs[request - 1]["input"]:
        if item.get("type") == "function_call_output":
            continue
        text = json.dumps(item, ensure_ascii=False)
        if ASKED in text:
            found.append(text)
    return found


class ThePromptTests(unittest.TestCase):
    def test_the_prompt_starts_with_the_person_and_holds_the_block_once(self):
        prompt = cc.TALK_PROMPT.read_text(encoding="utf-8")
        self.assertTrue(prompt.startswith("The person comes first."))
        self.assertEqual(1, prompt.count(FIRST_LINE))
        talk = object.__new__(cc.CardConversation)
        talk.variables, talk.section = ["urban"], "GEO"
        self.assertEqual(1, talk._prompt_text().count(FIRST_LINE))


class TheMessageTests(tt.TranscriptCase):
    def two_messages(self):
        script = tt.GatewayScript([
            {"text": PLAN, "calls": [READ]}, {"text": tt.REPLY},
            {"calls": [READ]}, {"text": "It has 3 codes."}])
        code, lines, text = self.run_geo(script, "yes", "s", tt.QUESTION,
                                         tt.SECOND, "", "a", "a")
        self.assertEqual(0, code, text)
        gateway, = script.gateways
        return gateway

    def test_each_message_holds_the_reminder(self):
        gateway = self.two_messages()
        self.assertEqual(cc.REMINDER_NOTE, gateway.opening()["reminder"])
        later = json.loads(gateway.kwargs[2]["input"][0]["content"])
        self.assertEqual({"message_type": "person_message", "number": 2,
                          "text": tt.SECOND, "reminder": cc.REMINDER_NOTE},
                         later)

    def test_the_report_counts_the_calls_and_the_plan(self):
        self.two_messages()
        path, = self.files()
        session, = talk_transcript.file_sessions(path.name, self.steps(path))
        self.assertEqual([2, 2], session["messages"])
        self.assertEqual([1, 1], session["tool_calls"])
        self.assertEqual([True, False], session["plan_written"])

    def test_the_runner_gets_the_note_after_requests_3_and_6(self):
        script = tt.GatewayScript(
            [{"text": PLAN, "calls": [("read_column_profiles",
                                       {"columns": COLUMNS[0]})]}]
            + [{"calls": [("read_column_profiles", {"columns": columns})]}
               for columns in COLUMNS[1:]] + [{"text": tt.REPLY}])
        code, lines, text = self.run_geo(script, "yes", "s", tt.QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        gateway, = script.gateways
        self.assertEqual(7, len(gateway.requests))
        noted = [n for n in range(1, 8) if notes_of(gateway, n)]
        self.assertEqual([4, 7], noted)
        fourth, = notes_of(gateway, 4)
        self.assertIn(tt.QUESTION, fourth)
        self.assertIn(PLAN, fourth)
        self.assertIn("You used 3 of 10 requests", fourth)
        seventh, = notes_of(gateway, 7)
        self.assertIn("You used 6 of 10 requests", seventh)


class TheNoteTests(unittest.TestCase):
    def talk(self, runner):
        talk = object.__new__(cc.CardConversation)
        talk.message, talk.runner, talk._plan_text = "INVENTED question", runner, None
        talk._message_limit = cc.MAX_TALK_REQUESTS
        talk.observed_requests = 3
        return talk

    def test_a_note_with_no_plan_and_a_runner_with_no_hook(self):
        notes: list[str] = []
        talk = self.talk(SimpleNamespace(queue_note=lambda text: notes.append(text) or True))
        for number in range(1, cc.MAX_TALK_REQUESTS + 1):
            talk.observed_requests = number
            talk._queue_procedure_note({"tool_calls": ["read_column_profiles"]})
        self.assertEqual(3, len(notes))
        self.assertIn(cc.PROCEDURE_NO_PLAN, notes[0])
        self.assertEqual(["3", "6", "9"],
                         [note.split("You used ")[1].split(" ")[0] for note in notes])
        # A reply with no tool call ends the turn, so it gets no note.
        talk.observed_requests = 3
        talk._queue_procedure_note({"tool_calls": []})
        self.assertEqual(3, len(notes))
        # A runner with no hook, and a runner that refuses, do not fail.
        for runner in (SimpleNamespace(),
                       SimpleNamespace(queue_note=lambda text: False),
                       SimpleNamespace(queue_note=lambda text: 1 / 0)):
            self.talk(runner)._queue_procedure_note(
                {"tool_calls": ["read_column_profiles"]})
        # A session with no card procedure sends no note.
        talk.CARD_PROCEDURE = False
        talk._queue_procedure_note({"tool_calls": ["read_column_profiles"]})
        self.assertEqual(3, len(notes))


if __name__ == "__main__":
    unittest.main()
