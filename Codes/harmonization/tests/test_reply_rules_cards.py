"""Tests for the shared block of reply rules in the [s] card agents and the
comparison.

Added (2026-10-15, reply style, item 1). Owner, 2026-10-15: "They should
share the same block I agree". CardConversation._prompt_text ends with the
block (reply_rules.py) in question mode, in change mode and on the lstatus
card, and CompareSession sends it at the end of card-compare.md. "Answer in
plain text" is gone from card-question.md and card-conversation.md, and
"Reply in plain text" from card-compare.md; the rules about the names and
the respondent values beside them stay. The fill, the find and the other
agents of section_session get no block. Every text in here is invented. No
model call and no network call happens.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_compare  # noqa: E402
import card_conversation as cc  # noqa: E402
import reply_rules  # noqa: E402
import section_session  # noqa: E402

BLOCK = reply_rules.reply_rules()
HEAD = "THE FORM OF A REPLY."
PROMPTS = HERE.parent / "prompts"


def conversation(variables: list[str], section: str):
    """A CardConversation with only the fields that _prompt_text reads.

    CHANGED (2026-10-27, the card agent): the session has no mode, so the
    helper takes none. It took the mode first. Owner, 2026-10-26: "Yes
    please" (one session)."""
    talk = object.__new__(cc.CardConversation)
    talk.variables = variables
    talk.section = section
    return talk


class TheCardPromptTests(unittest.TestCase):

    def test_both_modes_and_the_lstatus_card_end_with_the_block(self):
        # CHANGED (2026-10-27, the card agent): one prompt for every
        # message, so the loop has one case for each card. It had a case
        # for each mode. Owner, 2026-10-26: "Yes please" (one session).
        for variables, section in ((["urban"], "GEO"), (["lstatus"], "LS")):
            with self.subTest(variables=variables):
                text = conversation(variables, section)._prompt_text()
                self.assertTrue(text.endswith(BLOCK + "\n"))
                self.assertEqual(1, text.count(HEAD))

    def test_the_change_mode_keeps_its_parts_before_the_block(self):
        text = conversation(["lstatus"], "LS")._prompt_text()
        talk = cc.TALK_PROMPT.read_text(encoding="utf-8").strip()
        lstatus = cc.LSTATUS_TALK_PROMPT.read_text(encoding="utf-8").strip()
        self.assertLess(text.index(talk), text.index(lstatus))
        self.assertLess(text.index(lstatus), text.index(HEAD))

    def test_the_fill_session_gets_no_block(self):
        # The other direction: the parent class of the conversation, the
        # fill of a section, keeps its prompt with no block.
        fill = object.__new__(section_session.SectionFillSession)
        fill.section = "GEO"
        fill.variables = ["urban"]
        self.assertNotIn(HEAD, fill._prompt_text())
        for name in ("section-fill.md", "variable-specialist.md",
                     "section-find.md"):
            self.assertNotIn(HEAD, (PROMPTS / name).read_text(encoding="utf-8"))

    def test_plain_text_is_gone_and_the_neighbour_rules_stay(self):
        # CHANGED (2026-10-27, the card agent): card-question.md is gone,
        # so its entry is gone from the list. Owner, 2026-10-26: "Yes
        # please" (one session).
        self.assertFalse((PROMPTS / "card-question.md").exists())
        kept = {
            "card-conversation.md": (
                "When you answer a question, name the questions, columns, "
                "codes, labels and counts that you used.",
                "Never write a respondent value; give counts, codes, labels "
                "and names only."),
            "card-compare.md": (
                "Reply with the numbers of each row: the source, the year, "
                "the published value, ours and the gap.",
                "Never type ours."),
        }
        for name, phrases in kept.items():
            with self.subTest(prompt=name):
                text = " ".join((PROMPTS / name).read_text(
                    encoding="utf-8").split())
                self.assertNotIn("plain text", text)
                for phrase in phrases:
                    self.assertIn(phrase, text)


class TheComparisonTests(unittest.TestCase):

    def test_the_comparison_prompt_ends_with_the_block(self):
        seen = {}

        def fake_init(self, **kwargs):
            seen.update(kwargs)

        with mock.patch.object(section_session.VariableAgentSession,
                               "__init__", fake_init):
            benchmark_compare.CompareSession(card=None, message="compare it",
                                             card_facts={})
        prompt = seen["system_prompt"]
        self.assertTrue(prompt.endswith(BLOCK + "\n"))
        self.assertTrue(prompt.startswith(benchmark_compare.COMPARE_PROMPT.read_text(
            encoding="utf-8").rstrip("\n")))
        self.assertEqual(benchmark_compare.COMPARE_AGENT, seen["agent_name"])


if __name__ == "__main__":
    unittest.main()
