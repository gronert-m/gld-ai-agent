"""The override question keeps the whole rule text in its record and in the
card history (2026-11-14).

The owner said on 2026-11-14 that card text should flow to no limit. The
record of the override question kept only the first 600 characters of a
rule, and the card history printed that cut text after "Rule:". Every
survey, card, rule and note in this file is INVENTED.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_log  # noqa: E402
import override_rules  # noqa: E402

REQUEST = "00000000-0000-4000-8000-000000000001"
# A rule text of 1,171 characters (INVENTED).
LONG_RULE = "The GLD contract of educat7 asks for " + ", ".join(
    f"invented strategy number {n}" for n in range(1, 40)) + " in this case."
SHORT_RULE = "The GLD contract of educat7 asks for an invented strategy."


def record_of(rule: str) -> dict:
    """The override_request record of one rule, through the real lines of
    the question."""
    lines = override_rules.question_lines([rule])
    return override_rules.request_record(
        request_id=REQUEST,
        card={"survey_id": "INV_2024_LFS", "variable": "educat7",
              "attempt_id": "invented-attempt", "place": override_rules.PLACE},
        message_number=1, faults=[{"rule_id": "invented_rule", "pointers": []}],
        texts=[rule], notes=["an invented note"],
        question=[*lines, override_rules.ask_prompt(1)], held_sha256="c" * 64)


class TheRuleText(unittest.TestCase):

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="whole_text_rule_"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.survey = self.dir / "INV_2024_LFS"
        self.attempt = self.survey / "Work" / "harmonization" / "educat7" / "invented-attempt"
        self.attempt.mkdir(parents=True)

    def history(self, record: dict) -> list[str]:
        """Write the override_asked event through the real talk log and read
        the card history back."""
        log = card_log.TalkLog(self.survey, variable="educat7", section="education",
                               card_attempt=self.attempt)
        written = log.write("override_asked", "code", record)
        self.assertTrue(written, "the talk log refused the event")
        self.assertFalse(log.failed)
        lines, flags = card_log.history_lines(self.survey, "educat7")
        print("flags:", flags)
        self.assertEqual([], flags)
        return lines

    @staticmethod
    def rule_shown(lines: list[str]) -> str:
        """The words of the "Rule:" entry of the history. The history folds
        a long entry onto more lines, so the words of each line are joined."""
        start = next(number for number, line in enumerate(lines) if "Rule: " in line)
        words = lines[start].split()
        for line in lines[start + 1:]:
            if not line.startswith(" ") or not line.strip():
                break
            words += line.split()
        return " ".join(words[words.index("Rule:"):])

    def test_a_long_rule_shows_whole_in_the_record_and_the_history(self):
        self.assertEqual(1171, len(LONG_RULE))
        record = record_of(LONG_RULE)
        print("record text:", len(record["blocks"][0]["text"]), "chars")
        self.assertEqual(LONG_RULE, record["blocks"][0]["text"])
        self.assertEqual([], override_rules.validate_record(record))
        event = card_log.make_event(
            survey_id="INV_2024_LFS", run_id="invented-run", agent="education",
            variable="educat7", event="override_asked", actor="code",
            payload=record, attempt_id="invented-attempt")
        self.assertEqual([], card_log.validate(event))
        lines = self.history(record)
        self.assertEqual(1, sum("Rule: " in line for line in lines))
        shown = self.rule_shown(lines)
        print("history rule entry:", len(shown), "chars")
        self.assertEqual("Rule: " + LONG_RULE, shown)

    def test_a_long_rule_with_a_plan_label_still_fails_the_schema(self):
        record = record_of(LONG_RULE + " See pol-12.")
        self.assertTrue(override_rules.validate_record(record))
        self.assertEqual(["text: not"],
                         override_rules.validate_record(record["blocks"][0], "block"))

    def test_a_short_rule_gives_the_same_record_as_before(self):
        record = record_of(SHORT_RULE)
        record.pop("at")
        lines = override_rules.question_lines([SHORT_RULE])
        self.assertEqual({
            "schema_version": override_rules.RECORD_VERSION, "kind": "override_request",
            "request_id": REQUEST,
            "card": {"survey_id": "INV_2024_LFS", "variable": "educat7",
                     "attempt_id": "invented-attempt", "place": override_rules.PLACE},
            "message_number": 1,
            "blocks": [{"rule_id": "invented_rule", "group": "contract_limit",
                        "text": SHORT_RULE, "pointers": [], "note": "an invented note"}],
            "question": [line for line in lines if line] + [override_rules.ask_prompt(1)],
            "held_draft_sha256": "c" * 64, "mode": override_rules.MODE}, record)
        self.assertEqual([], override_rules.validate_record(record_of(SHORT_RULE)))
        lines = self.history(record_of(SHORT_RULE))
        # A short rule takes one line of the history, as before.
        self.assertEqual(["       Rule: " + SHORT_RULE],
                         [line for line in lines if "Rule: " in line])
        self.assertEqual("Rule: " + SHORT_RULE, self.rule_shown(lines))


if __name__ == "__main__":
    unittest.main()
