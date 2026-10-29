"""Tests for the one shared block of reply rules (reply_rules.py).

Added (2026-10-15, reply style, item 1). Owner, 2026-10-15: "I dont want
any prose limit.. They should share the same block I agree". The block is
the last rule of the readiness, prep, plan and doc-check chats
(readiness_chat.system_text_for) and of wba (wba.build_system_text). The
[s] card agents get it in Codes/harmonization/tests/test_reply_rules_cards.py
(CHANGED 2026-10-28, stale texts: the comparison reply is gone with
benchmark_compare). build_runner never
adds it, because it also builds the agents that answer in JSON. Every text
in here is invented. No model call and no network call happens.
"""
from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for _folder in (HERE.parent, ROOT / "wba"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import readiness_chat as rc  # noqa: E402
import reply_rules  # noqa: E402

BLOCK = reply_rules.reply_rules()
HEAD = "THE FORM OF A REPLY."


def sentences(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = re.sub(r"^\d+\.\s+", "", line.strip())
        out += [part for part in re.split(r"(?<=[.?!])\s+", line) if part]
    return out


class TheBlockTests(unittest.TestCase):

    def test_the_block_has_no_word_limit_and_no_slot(self):
        self.assertTrue(BLOCK.startswith(HEAD))
        self.assertNotIn("{", BLOCK)
        self.assertNotIn("}", BLOCK)
        self.assertNotRegex(BLOCK, r"at most \d+ words of prose")
        self.assertNotIn("briefly", BLOCK)

    def test_the_block_holds_the_rules_of_the_plan(self):
        folded = " ".join(BLOCK.split())
        for words in ("Put the answer in the first sentence.",
                      "Put each one on its own line or bullet.",
                      "Put a blank line between two parts of the reply.",
                      "findings, codes, routes or rows, put every item on "
                      "its own line",
                      "Write as a colleague who knows the survey.",
                      "Name the file, the variable or the count.",
                      "what the person can do next",
                      '"Great question"', '"Here is"', '"In summary"',
                      '"I hope this helps"', '"Let me know"', '"Next:"',
                      "at most 20 words in an instruction",
                      "at most 25 words in a description",
                      "active voice", "simple present tense",
                      "Use one word for one thing.",
                      "at most three nouns together",
                      "a warning before the instruction",
                      "long dash", '"NSO"',
                      "Keep file names, variable names, codes, commands and "
                      "numbers exact.",
                      "asks for one line, follow that rule",
                      "LFS_2023_Q1_questionnaire_final_v2.pdf",
                      "To finish, file or waive the PDF, then run the doc "
                      "check again.", "invented"):
            self.assertIn(words, folded, words)

    def test_the_block_asks_for_the_facts_of_an_item_under_it(self):
        # Added (2026-10-26, nested bullets). Owner, 2026-10-26: "it's not
        # very obvious here that the second and third bullet points are
        # related to Turk 2021 LFS codebook microdata, that PDF". He chose
        # option A: the facts of a file go as nested bullets under it.
        folded = " ".join(BLOCK.split())
        self.assertIn(
            "3. If two or more facts belong to one file, variable, survey or "
            "other item, give the item as a bullet. Put its facts under it as "
            "bullets indented by two spaces. Put a blank line between two of "
            "these items. If each item has one fact, give one line for each "
            "item.", folded)
        self.assertEqual(1, folded.count("indented by two spaces"))

    def test_the_rules_are_numbered_in_order(self):
        numbers = [int(found) for found in re.findall(r"^(\d+)\. ", BLOCK,
                                                       re.M)]
        self.assertEqual(list(range(1, 21)), numbers)

    def test_the_block_follows_its_own_rules(self):
        self.assertNotIn("\u2014", BLOCK)
        for sentence in sentences(BLOCK):
            with self.subTest(sentence=sentence):
                self.assertLessEqual(len(sentence.split()), 25, sentence)

    def test_with_reply_rules_puts_the_block_last(self):
        self.assertEqual("A rule.\n\n" + BLOCK + "\n",
                         reply_rules.with_reply_rules("A rule.\n\n\n"))


class TheChatPromptTests(unittest.TestCase):

    def test_every_chat_stage_ends_with_the_block(self):
        # The doc-check chat has no --stage: it runs as "prep".
        for stage in ("readiness", "prep", "plan"):
            for has_survey in (True, False):
                for code in (True, False):
                    with self.subTest(stage=stage, survey=has_survey,
                                      code=code):
                        text = rc.system_text_for(stage, has_survey, code,
                                                  "\n\nTHE TOOL MENU. x")
                        self.assertTrue(text.endswith(BLOCK + "\n"))
                        self.assertEqual(1, text.count(HEAD))
                        self.assertEqual(
                            reply_rules.with_reply_rules(rc.prompt_body_for(
                                stage, has_survey, code, "\n\nTHE TOOL MENU. x")),
                            text)

    def test_the_old_rule_is_gone_and_its_neighbour_stays(self):
        text = rc.system_text_for("prep", True, True)
        self.assertNotIn("Answer plainly and briefly", text)
        self.assertNotIn("Answer plainly and briefly", rc.SYSTEM)
        self.assertIn("When you state a problem, name the dataset or document "
                      "and quote the reason from the report, not a guess.",
                      " ".join(text.split()))

    def test_the_body_has_no_block(self):
        for stage in ("readiness", "prep", "plan"):
            self.assertNotIn(HEAD, rc.prompt_body_for(stage, True, True))


class TheWbaPromptTests(unittest.TestCase):

    def test_the_wba_prompt_ends_with_the_block(self):
        import wba  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as folder:
            for mounted in (set(), {"run_gld_audit", "run_calculation"}):
                with self.subTest(mounted=sorted(mounted)):
                    text = wba.build_system_text(Path(folder), mounted)
                    self.assertTrue(text.endswith(BLOCK + "\n"))
                    self.assertEqual(1, text.count(HEAD))
                    self.assertNotIn("Answer plainly and briefly", text)
                    self.assertIn(wba.code_change.PROMPT_NOTE, text)
                    self.assertLess(text.index(wba.code_change.PROMPT_NOTE),
                                    text.index(HEAD))


class TheRunnerTests(unittest.TestCase):
    """build_runner sends the system text as it gets it, with no block, so
    the agents that answer in JSON never get the reply rules."""

    def instructions(self, system_text: str) -> str:
        seen = {}

        def turn(client, model, state, tools, dispatch, **_kwargs):
            seen["instructions"] = state["instructions"]
            return "ok"

        with mock.patch.object(rc.wb_auth, "shared_client",
                               lambda **_k: SimpleNamespace()), \
                mock.patch.object(rc.wb_auth, "company_model", lambda: "m"), \
                mock.patch.object(rc.gld_settings, "get",
                                  lambda key, default=None: default), \
                mock.patch.object(rc, "turn_responses", turn):
            runner = rc.build_runner("company", system_text, [], None)
            runner.run_turn("hello")
        return seen["instructions"]

    def test_build_runner_adds_no_block(self):
        self.assertEqual('Answer in JSON: {"key": ...}',
                         self.instructions('Answer in JSON: {"key": ...}'))

    def test_build_runner_keeps_a_block_that_the_caller_gave(self):
        # The other direction: a chat prompt with the block keeps it whole.
        text = rc.system_text_for("readiness", True)
        self.assertEqual(text, self.instructions(text))


if __name__ == "__main__":
    unittest.main()
