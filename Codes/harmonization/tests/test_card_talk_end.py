"""The end of the card talk [s]: an empty line, or a typed exit or quit.

Added (2026-11-21, the end of a chat). Owner, 2026-11-19: "yes thats fine
exit also ends every chat". An empty line ends the talk, as before. A typed
exit or quit, in any case, ends it too and sends no request. No screen text
names the two words, so the person who types one from habit pays for no
request. A message that only holds one of the words in a longer text still
goes to the agent.

The tests use the GEO section run of test_section_run.py through the
classes of test_card_agent.py. Every message, reply, column and value here
is invented. A scripted runner answers each request, so no model call and
no network call happen. (C) marks an assertion that the end word sends no
request, (W) an assertion that a question still goes to the agent.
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
import card_log  # noqa: E402
import general_agent  # noqa: E402
import readiness_chat  # noqa: E402
import talk_transcript  # noqa: E402
import test_card_agent as agent_tests  # noqa: E402

QUESTION = agent_tests.QUESTION
# The end words as a person can type them. INVENTED spellings.
WORDS = ("exit", "quit", "EXIT", "Quit", "  exit  ")
# Questions that hold an end word inside a longer text. INVENTED.
NOT_AN_END = ("Should I exit the region codes 9 and 99?",
              "quit")


class TheEndWordTests(agent_tests.AgentCase):

    def log_kinds(self) -> list[str]:
        log = self.work / card_log.LOG_NAME
        return [json.loads(line)["event"] for line in
                (log.read_text().splitlines() if log.is_file() else [])]

    def test_an_end_word_in_the_first_box_sends_no_request(self):
        # (C) The word ends the talk at once. No session of the talk starts,
        # the card log has no message, and the card keys come back.
        for word in WORDS:
            with self.subTest(word=word):
                self.setUp()
                script = agent_tests.AgentScript()
                code, lines, text = self.run_geo(script, "yes", "s", word,
                                                 "a", "a")
                self.assertEqual(0, code, text)
                self.assertEqual([], agent_tests.talks(script))
                self.assertNotIn("person_message", self.log_kinds())
                self.assertIn("subnatid1 approved", text)
                self.assertEqual([], talk_transcript.files_of(
                    self.case.survey, "subnatid1"))

    def test_an_end_word_after_a_message_ends_the_talk(self):
        # (C) The first message gets its one request. The word ends the
        # talk with no second request, and the transcript names the end.
        script = agent_tests.AgentScript()
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION,
                                         "quit", "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent_tests.talks(script)
        self.assertEqual(1, talk["requests"])
        self.assertEqual([QUESTION], [opening.get("person_message")
                                      for opening in talk["openings"]])
        self.assertEqual(1, self.log_kinds().count("person_message"))
        path, = talk_transcript.files_of(self.case.survey, "subnatid1")
        steps, flags = talk_transcript.read_steps(path)
        self.assertEqual([], flags)
        self.assertEqual({"step": "talk_end", "reason": "end_word"},
                         {key: value for key, value in steps[-1].items()
                          if key not in ("n", "at")})

    def test_an_end_word_on_an_unresolved_card_starts_no_resolve_turn(self):
        # (C) In the first box of an unresolved card an empty Enter starts
        # the resolve turn. The end word does not: it ends the talk.
        script = agent_tests.AgentScript(
            {"resolve": [(None, [agent_tests.submit()])]})
        script.no_source = {"subnatid1"}
        code, lines, text = self.run_geo(script, "yes", "s", "exit", None)
        self.assertEqual([], agent_tests.talks(script))
        self.assertIn(card_conversation.RESOLVE_QUESTION + "exit", lines)
        self.assertNotIn(card_conversation.RESOLVE_LINE, text)
        self.assertNotIn(card_conversation.REVISED, text)
        # The keys of the card come back after the talk, and no decision is
        # saved, because the input ends there.
        keys = "[s] spawn agent (billable)   [k] skip   [m] set to missing"
        self.assertEqual(2, lines.count(keys), text)
        self.assertNotIn("person_message", self.log_kinds())

    def test_an_empty_line_still_ends_the_talk(self):
        # (W) The rule of before: an empty line after a message ends the
        # talk with the reason empty_message.
        script = agent_tests.AgentScript()
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent_tests.talks(script)
        self.assertEqual(1, talk["requests"])
        path, = talk_transcript.files_of(self.case.survey, "subnatid1")
        steps, _ = talk_transcript.read_steps(path)
        self.assertEqual("empty_message", steps[-1]["reason"])

    def test_a_question_with_an_end_word_goes_to_the_agent(self):
        # (W) A longer text that holds the word is a question. It goes to
        # the agent as it is. A second message "quit" then ends the talk.
        message = NOT_AN_END[0]
        script = agent_tests.AgentScript()
        code, lines, text = self.run_geo(script, "yes", "s", message,
                                         NOT_AN_END[1], "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = agent_tests.talks(script)
        self.assertEqual(1, talk["requests"])
        self.assertEqual(message, talk["openings"][0]["person_message"])
        self.assertIn(agent_tests.REPLY, text)

    def test_no_screen_text_names_the_end_words(self):
        # (C) The texts of the boxes and the help line do not name the
        # words. The word list is the one of the data chat.
        self.assertEqual(frozenset({"exit", "quit"}), readiness_chat.END_WORDS)
        for text in (card_conversation.TALK_QUESTION,
                     card_conversation.TALK_PLACEHOLDER,
                     card_conversation.RESOLVE_QUESTION,
                     card_conversation.RESOLVE_PLACEHOLDER,
                     card_conversation.TALK_HELP,
                     general_agent.AGENT_QUESTION,
                     general_agent.AGENT_PLACEHOLDER):
            for word in readiness_chat.END_WORDS:
                with self.subTest(text=text, word=word):
                    self.assertNotIn(word, text.lower())

    def test_is_end_word_in_both_directions(self):
        for word in WORDS:
            with self.subTest(word=word):
                self.assertTrue(card_conversation.is_end_word(word))
        for text in ("", "   ", "exit now", "quitting", "exit.", "e x i t",
                     NOT_AN_END[0], None):
            with self.subTest(text=text):
                self.assertFalse(card_conversation.is_end_word(text))


if __name__ == "__main__":
    unittest.main()
