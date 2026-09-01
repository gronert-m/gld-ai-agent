#!/usr/bin/env python3
"""Tests for the conversion question gate in run_readiness.

The gate is a pure function over the plan JSON and the conversion history,
so no survey folder, no subprocess, and no terminal is needed here.
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_readiness


def days_ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def history(*, at: str, converted_count: int) -> dict:
    return {"runs": [{
        "at_utc": at, "status": "stata_created", "returncode": 0,
        "converted": [{"source": f"s{i}.sav", "target": f"s{i}.dta",
                       "target_exists": True}
                      for i in range(converted_count)],
        "already_present_count": 0, "held_back_count": 0,
    }]}


class TestConversionPromptState(unittest.TestCase):
    def test_a_missing_plan_asks_to_be_safe(self):
        needs, notes = run_readiness.conversion_prompt_state(None, None)
        self.assertTrue(needs)
        self.assertTrue(any("could not be read" in n for n in notes))

    def test_work_remaining_still_asks(self):
        plan = {"to_convert": ["a.sav"], "already_present": [],
                "held_back": []}
        needs, notes = run_readiness.conversion_prompt_state(plan, None)
        self.assertTrue(needs)

    def test_a_clean_plan_with_a_recorded_conversion_skips(self):
        plan = {"to_convert": [], "already_present": ["a.sav", "b.sav"],
                "held_back": []}
        needs, notes = run_readiness.conversion_prompt_state(
            plan, history(at=days_ago(7), converted_count=2))
        self.assertFalse(needs)
        text = " ".join(notes)
        self.assertIn("nothing to convert: 2", text)
        self.assertIn("2 file(s) converted 7 days ago", text)
        self.assertIn("conversion_history.json", text)

    def test_a_clean_plan_without_history_says_so(self):
        plan = {"to_convert": [], "already_present": ["a.sav"],
                "held_back": []}
        needs, notes = run_readiness.conversion_prompt_state(plan, None)
        self.assertFalse(needs)
        self.assertTrue(any("outside this pipeline" in n for n in notes))

    def test_held_back_files_are_surfaced_even_when_skipping(self):
        plan = {"to_convert": [], "already_present": ["a.sav"],
                "held_back": ["odd.sav"]}
        needs, notes = run_readiness.conversion_prompt_state(plan, None)
        self.assertFalse(needs)
        self.assertTrue(any("held back" in n for n in notes))

    def test_history_is_mentioned_when_work_remains(self):
        plan = {"to_convert": ["new.sav"], "already_present": ["a.sav"],
                "held_back": []}
        needs, notes = run_readiness.conversion_prompt_state(
            plan, history(at=days_ago(1), converted_count=1))
        self.assertTrue(needs)
        self.assertTrue(any("yesterday" in n for n in notes))

    def test_ago_wording(self):
        self.assertIn("today", run_readiness._ago(days_ago(0)))
        self.assertIn("yesterday", run_readiness._ago(days_ago(1)))
        self.assertIn("7 days ago", run_readiness._ago(days_ago(7)))
        self.assertEqual(run_readiness._ago(None), "at an unrecorded time")
        self.assertEqual(run_readiness._ago("not-a-date"), "on not-a-date")


if __name__ == "__main__":
    unittest.main()
