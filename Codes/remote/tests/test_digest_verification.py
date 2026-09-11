#!/usr/bin/env python3
"""The brief counts the assembly verification outcomes additively.

The verified steps keep their number even when a later step failed or
the run timed out, so the recap never hides work that did complete.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import digest


class TestTheVerificationPhrase(unittest.TestCase):
    def test_a_clean_run(self) -> None:
        phrase = digest._verification_phrase(
            {"outcome": "verified", "steps": [{}, {}, {}]})
        self.assertEqual("Assembly verification: 3 step(s) verified.",
                         phrase)

    def test_a_failure_keeps_the_verified_count(self) -> None:
        phrase = digest._verification_phrase(
            {"outcome": "failed", "steps": [{}, {}]})
        self.assertIn("2 step(s) verified", phrase)
        self.assertIn("1 failed", phrase)

    def test_a_timeout_says_the_honest_words(self) -> None:
        phrase = digest._verification_phrase(
            {"outcome": "timed_out", "steps": [{}]})
        self.assertIn("1 step(s) verified", phrase)
        self.assertIn("not verified: timed out", phrase)

    def test_a_runner_fault_is_named(self) -> None:
        self.assertIn("the runner failed",
                      digest._verification_phrase(
                          {"outcome": "error", "steps": []}))


class TestTheHeadline(unittest.TestCase):
    def test_the_report_is_a_headline_source(self) -> None:
        self.assertIn("assembly_verification.json",
                      digest.HEADLINE_JSON_NAMES)

    def test_the_line_joins_the_other_headlines_additively(self) -> None:
        """The verification line is added; the relationships line
        stays."""
        lines = digest._headline_lines([
            (Path("dataset_relationships.json"), {"issues": [1, 2]}),
            (Path("assembly_verification.json"),
             {"outcome": "verified", "steps": [{}]}),
        ])
        self.assertIn("- 2 dataset relationship issue(s).", lines)
        self.assertIn("- Assembly verification: 1 step(s) verified.", lines)


class TestTheInvestigationsPhrase(unittest.TestCase):
    def test_mixed_outcomes_count_per_pair(self) -> None:
        phrase = digest._investigations_phrase({"investigations": [
            {"pair": "a + b", "hypotheses": [
                {"outcome": "dead_end"}, {"outcome": "verified"}]},
            {"pair": "a + c", "hypotheses": [{"outcome": "dead_end"}]},
            {"pair": "a + d", "hypotheses": [{"outcome": "not yet run"}]},
        ]})
        self.assertEqual("Merge investigations: 3 pair(s), 1 verified, "
                         "1 dead-ended, 1 open.", phrase)

    def test_an_empty_record_says_nothing(self) -> None:
        self.assertEqual("", digest._investigations_phrase(
            {"investigations": []}))
        self.assertEqual("", digest._investigations_phrase({}))

    def test_the_report_is_a_headline_source(self) -> None:
        self.assertIn("merge_investigations.json",
                      digest.HEADLINE_JSON_NAMES)

    def test_the_line_joins_the_verification_line_additively(self) -> None:
        lines = digest._headline_lines([
            (Path("assembly_verification.json"),
             {"outcome": "verified", "steps": [{}]}),
            (Path("merge_investigations.json"), {"investigations": [
                {"pair": "a + b",
                 "hypotheses": [{"outcome": "verified"}]}]}),
        ])
        self.assertIn("- Assembly verification: 1 step(s) verified.", lines)
        self.assertIn("- Merge investigations: 1 pair(s), 1 verified.",
                      lines)

    def test_an_empty_record_adds_no_line(self) -> None:
        lines = digest._headline_lines([
            (Path("merge_investigations.json"), {"investigations": []}),
        ])
        self.assertEqual([], lines)


if __name__ == "__main__":
    unittest.main()
