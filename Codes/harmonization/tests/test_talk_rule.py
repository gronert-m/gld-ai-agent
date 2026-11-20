"""The talk rule for large data: the card talk prompt names run_calculation.

The prompt of the card talk tells the agent to count groups with
run_calculation when the data has more than about 100,000 rows. The
sentence sits in the passage of run_calculation. So the model reads it only
when the session offers that tool, and a session with no calculation tool
never reads a rule about it.

These tests check the text and its place. They time nothing, because a time
depends on the machine. The times that support the rule were measured one
time, on invented data, and are in the notes of the build. The tests read
only the prompt files and the shared function that filters a prompt by
tool. They hold no dataset. The only number in them, 100,000, is the number
of the sentence. No model call and no network call happens. Each rule is
tested in both directions.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation as cc  # noqa: E402
import section_session  # noqa: E402

CALC = "run_calculation"
COUNT = "count_where"
SENTENCE = ("When the data has more than about 100,000 rows, count groups with "
            "run_calculation and the columns that you need. It is faster than "
            "the count tools.")
# The words of the sentence that no other text of the prompt holds.
MARK = "more than about 100,000 rows"


def flat(text: str) -> str:
    """The text with each run of white space made one space, so a line
    break inside the sentence does not matter."""
    return " ".join(text.split())


def conversation(variables: list[str], section: str):
    """A CardConversation with only the fields that _prompt_text reads."""
    talk = object.__new__(cc.CardConversation)
    talk.variables = variables
    talk.section = section
    return talk


class TheSentenceTests(unittest.TestCase):

    def setUp(self):
        self.text = cc.TALK_PROMPT.read_text(encoding="utf-8")

    def test_the_prompt_holds_the_sentence_one_time(self):
        self.assertEqual(1, flat(self.text).count(SENTENCE))

    def test_the_sentence_sits_in_the_passage_of_run_calculation(self):
        passages = {found["tool"]: found["body"] for found in
                    section_session._TOOL_PASSAGE.finditer(self.text)}
        self.assertIn(SENTENCE, flat(passages[CALC]))
        # The other direction: no other passage and no line outside a
        # passage holds the sentence.
        for tool, body in passages.items():
            if tool != CALC:
                with self.subTest(tool=tool):
                    self.assertNotIn(MARK, body)
        outside = section_session._TOOL_PASSAGE.sub("", self.text)
        self.assertNotIn(MARK, outside)

    def test_the_session_reads_the_sentence_with_the_tool_only(self):
        # The text that the talk builds, for the card of a section and for
        # the lstatus card, goes through the filter by tool.
        for variables, section in ((["urban"], "GEO"), (["lstatus"], "LS")):
            text = conversation(variables, section)._prompt_text()
            with self.subTest(variables=variables):
                offered = section_session.prompt_for_tools(
                    text, [{"name": CALC}])
                self.assertEqual(1, flat(offered).count(SENTENCE))
                self.assertNotIn("<!--", offered)
                for tools in ([], [{"name": COUNT}]):
                    bare = section_session.prompt_for_tools(text, tools)
                    self.assertNotIn(MARK, bare)


if __name__ == "__main__":
    unittest.main()
