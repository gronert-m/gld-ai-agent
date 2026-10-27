"""write_readme in the card conversation of [s].

Added (2026-10-02, write_readme). Owner, 2026-10-02: "Can you also let it
create or edit a readme.txt just to document things? i meant that for all
agents". The conversation of a card offers the gated note tool of
survey_tools when the survey has its readiness metadata folder. The panel
prints on the screen, the person types yes, and the write is recorded. A
fill has no person at the keyboard and never offers it.

The tests use the GEO section fixture of test_section_run.py. A scripted
runner answers each turn, so no model call and no network call happen.
Every message and note is invented. Each rule is tested in both
directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import runlog  # noqa: E402
import section_session  # noqa: E402
import test_section_run as run_tests  # noqa: E402

QUESTION = "Please keep a note that Region gives subnatid1."
NOTE = "subnatid1 comes from the column Region (3 codes)."
RULES = "This session is a conversation with the person"


class ToolSpy(run_tests.Script):
    """The GEO script that keeps the tools and the prompt of each session."""

    def __init__(self):
        super().__init__()
        self.mounts: list[tuple[str, list[str]]] = []

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        kind = "talk" if RULES in system else "other"
        self.mounts.append((kind, [tool["name"] for tool in tools], system))
        return super().factory(_provider, system, tools, dispatch,
                               observer=observer)


class CardReadmeTests(unittest.TestCase):
    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.survey = self.case.survey
        self.work = self.survey / run_tests.payload_fixtures.HARMONIZED / "Work"
        self.meta = self.work / "harmonization-readiness" / "metadata"

    def talk_script(self) -> ToolSpy:
        script = ToolSpy()
        script.talk_with = lambda opening, first: [
            ("write_readme", {"text": NOTE, "mode": "create"})]
        script.talk_reply = "The note is written."
        return script

    def test_the_conversation_writes_a_note_after_a_typed_yes(self):
        self.meta.mkdir(parents=True, exist_ok=True)
        script = self.talk_script()
        code, lines = self.case.front_door(script, "yes", "s", QUESTION,
                                           "yes", "", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        note = self.work / "readme.txt"
        self.assertEqual(NOTE + "\n", note.read_text())
        # The panel printed the exact text, and the yes was asked.
        self.assertIn("| " + NOTE, text)
        self.assertIn("Type yes to write this note: yes", text)
        written = [e for e in runlog.History(self.meta, "doc").entries
                   if e.get("kind") == "readme_written"]
        self.assertEqual(1, len(written))
        self.assertEqual("person via chat", written[0]["actor"])
        talk = [item for item in script.sessions
                if item.get("kind") == "card_conversation_task"][0]
        self.assertEqual("write_readme", talk["replies"][0]["tool"])
        self.assertIn("wrote", talk["replies"][0]["result"])
        mounted = [names for kind, names, _ in script.mounts if kind == "talk"]
        self.assertIn("write_readme", mounted[0])
        prompts = [system for kind, _, system in script.mounts
                   if kind == "talk"]
        self.assertIn("offer a note with `write_readme`", prompts[0])

    def test_a_no_writes_nothing(self):
        self.meta.mkdir(parents=True, exist_ok=True)
        script = self.talk_script()
        code, lines = self.case.front_door(script, "yes", "s", QUESTION,
                                           "no", "", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertFalse((self.work / "readme.txt").exists())
        talk = [item for item in script.sessions
                if item.get("kind") == "card_conversation_task"][0]
        self.assertIn("did not confirm", talk["replies"][0]["result"])

    # CHANGED (2026-10-27, check audit): the folder gate of the note tool is
    # gone. The test was test_no_metadata_folder_offers_no_note_tool, and it
    # asserted that a survey with no readiness metadata folder gets a talk
    # with no write_readme. Now the talk has the tool, and the change record
    # goes to Work/harmonization. Owner, 2026-10-26: "Stop being so anal."
    def test_no_metadata_folder_still_writes_a_note_with_its_record(self):
        self.assertFalse(self.meta.exists())
        script = self.talk_script()
        code, lines = self.case.front_door(script, "yes", "s", QUESTION,
                                           "yes", "", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        talks = [(names, system) for kind, names, system in script.mounts
                 if kind == "talk"]
        self.assertEqual(1, len(talks))
        self.assertIn("write_readme", talks[0][0])
        self.assertEqual(NOTE + "\n", (self.work / "readme.txt").read_text())
        self.assertFalse(self.meta.exists())
        records = self.work / card_conversation.HARMONIZATION_RECORDS
        written = [e for e in runlog.History(records, "doc").entries
                   if e.get("kind") == "readme_written"]
        self.assertEqual(1, len(written))
        # The typed yes stays: a no writes nothing.
        import plan_page  # noqa: PLC0415

        shown: list[str] = []
        write = card_conversation.readme_tool(
            self.survey, plan_page.Screen(say=shown.append, ask=lambda _prompt: "no"))
        result = write({"text": "Another invented note.", "mode": "create",
                        "name": "other.txt"})
        self.assertFalse((self.work / "other.txt").exists())
        self.assertIn("did not confirm", result)

    def test_a_fill_never_offers_the_note_tool(self):
        self.meta.mkdir(parents=True, exist_ok=True)
        script = ToolSpy()
        code, lines = self.case.front_door(script, "yes", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        others = [names for kind, names, _ in script.mounts if kind == "other"]
        self.assertTrue(others)
        for names in others:
            self.assertNotIn("write_readme", names)
        self.assertEqual([], section_session.SectionFillSession._person_tools(
            object.__new__(section_session.SectionFillSession)))

    # CHANGED (2026-10-27, check audit): the test was
    # test_readme_tool_is_none_without_the_metadata_folder. Now only a
    # survey path that is not a folder gives None.
    def test_readme_tool_is_none_only_without_a_survey_folder(self):
        self.assertIsNotNone(card_conversation.readme_tool(self.survey, None))
        self.meta.mkdir(parents=True)
        self.assertIsNotNone(card_conversation.readme_tool(self.survey, None))
        self.assertIsNone(card_conversation.readme_tool(self.survey / "missing", None))

    def test_the_schema_is_the_one_of_survey_tools(self):
        schema = card_conversation.readme_schema()
        self.assertEqual("write_readme", schema["name"])
        self.assertIn("never values from the data", schema["description"])
        self.assertIn("write_readme", section_session.readiness_chat
                      .GATED_TOOLS)
        self.assertEqual(json.loads(json.dumps(schema)), schema)


if __name__ == "__main__":
    unittest.main()
