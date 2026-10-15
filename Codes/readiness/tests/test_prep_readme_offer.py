#!/usr/bin/env python3
"""Tests for the ReadMe writer at the gate of harmonization-prep.

Added (2026-10-09, ReadMe writer). The owner, 2026-10-09: "when there is
a missing Readme, can you allow an agent to write it? Like it iwll just ask
me for the classification, data access and additioanl information".

When the last doc check is BLOCKED by a missing ReadMe, prep asks the
questions of the doc check, writes the file on a yes, and runs the doc
check again before the rule decides. Each rule is tested in both
directions: a yes writes and clears the gate, and Enter, a closed keyboard
or an existing file writes nothing.

No model, no network and no Stata. The doc check runs for real from the
answer cache. The survey ZZZ_2025_LFS and every answer are invented.
"""
from __future__ import annotations

import builtins
import contextlib
import io
import os
import sys
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from test_fresh_checks import README, Case, prep  # noqa: E402

import doc_check  # noqa: E402
import runlog  # noqa: E402

FAKE_DAY = "2031-02-03"


class TestTheReadmeOfferAtThePrepGate(Case):
    def blocked_survey(self):
        s = self.make()
        (s.doc / "Technical" / README).unlink()
        s.record(data={"state": "OK"},
                 doc={"state": "BLOCKED", "why": ["readme missing"]})
        return s

    def prep(self, s, answers, screen: str = "long") -> tuple[int, str]:
        """prep.main with typed answers. The prompts join the screen text,
        as a terminal shows them."""
        seq = list(answers)
        output = io.StringIO()

        def fake_input(prompt=""):
            if not seq:
                raise AssertionError(f"one question too many: {prompt!r}")
            output.write(str(prompt) + "\n")
            answer = seq.pop(0)
            if answer is EOFError:
                raise EOFError
            return answer

        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.dict(os.environ, {"GLD_SCREEN": screen}), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value=None), \
                mock.patch.object(builtins, "input", fake_input), \
                mock.patch.object(doc_check, "_today",
                                  return_value=FAKE_DAY), \
                contextlib.redirect_stdout(output):
            code = prep.main([str(s.survey), "--no-profile", "--no-labels",
                              "--no-classify", "--no-assemble",
                              "--no-chat", "--no-install",
                              "--no-short-paths"])
        self.assertEqual([], seq, "not every answer was asked for")
        return code, output.getvalue()

    def test_three_answers_write_the_file_and_the_gate_opens(self):
        s = self.blocked_survey()
        code, screen = self.prep(s, ["y", "2", "3", "", "y"])
        target = s.doc / "Technical" / README
        self.assertEqual(
            "Classification: CONFIDENTIAL\nClassification_code: CONF\n\n\n"
            f"Classification_last_updated: {FAKE_DAY}\nData access: other\n"
            "\nAdditional Information:\n",
            target.read_text(encoding="utf-8"))
        self.assertIn("Write the ReadMe now?", screen)
        self.assertIn("The doc check ran again (free from the answer "
                      "cache): PROCEED.", screen)
        self.assertEqual("PROCEED", s.state("doc"))
        self.assertEqual(0, code, screen)
        kinds = [entry.get("kind") for entry
                 in runlog.read_entries(s.meta / "doc_log.jsonl")]
        self.assertIn("provenance_readme_written", kinds)
        self.assertIn("consent", kinds)

    def test_the_vertical_screen_asks_the_same_questions(self):
        s = self.blocked_survey()
        code, screen = self.prep(s, ["y", "1", "2", "invented text", "y"],
                                 screen="")
        self.assertEqual(
            "Classification: OFFICIAL_USE\nClassification_code: OUO\n\n\n"
            f"Classification_last_updated: {FAKE_DAY}\n"
            "Data access: official website\n\nAdditional Information:\n\n"
            "invented text\n",
            (s.doc / "Technical" / README).read_text(encoding="utf-8"))
        self.assertIn("READINESS", screen)
        self.assertIn("Choose 1, 2 or 3:", screen)
        self.assertEqual("PROCEED", s.state("doc"))
        self.assertEqual(0, code, screen)

    def test_enter_writes_nothing_and_the_gate_stays_shut(self):
        s = self.blocked_survey()
        code, screen = self.prep(s, [""])
        self.assertFalse((s.doc / "Technical" / README).exists())
        self.assertEqual(1, code)
        self.assertEqual("BLOCKED", s.state("doc"))
        self.assertIn("not written", screen)

    def test_enter_at_the_last_question_writes_nothing(self):
        s = self.blocked_survey()
        code, _ = self.prep(s, ["y", "1", "2", "invented text", ""])
        self.assertFalse((s.doc / "Technical" / README).exists())
        self.assertEqual(1, code)

    def test_a_closed_keyboard_writes_nothing(self):
        s = self.blocked_survey()
        code, _ = self.prep(s, [EOFError])
        self.assertFalse((s.doc / "Technical" / README).exists())
        self.assertEqual(1, code)

    def test_no_offer_when_the_readme_is_not_the_block(self):
        s = self.make()
        s.record(data={"state": "OK"},
                 doc={"state": "BLOCKED",
                      "why": ["duplicate proposed filename"]})
        with mock.patch.object(doc_check, "offer_readme",
                               side_effect=AssertionError("offered")):
            self.assertEqual([], self.quiet(
                prep.offer_readme_at_gate, mock.Mock(), s.survey, s.meta,
                s.docs))

    def test_no_offer_when_the_file_is_there_again(self):
        s = self.make()
        s.record(data={"state": "OK"},
                 doc={"state": "BLOCKED", "why": ["readme missing"]})
        with mock.patch.object(doc_check, "offer_readme",
                               side_effect=AssertionError("offered")):
            self.assertEqual([], self.quiet(
                prep.offer_readme_at_gate, mock.Mock(), s.survey, s.meta,
                s.docs))
        self.assertEqual("invented provenance\n",
                         (s.doc / "Technical" / README).read_text())


if __name__ == "__main__":
    import unittest

    unittest.main()
