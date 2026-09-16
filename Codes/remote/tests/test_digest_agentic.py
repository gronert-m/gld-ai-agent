#!/usr/bin/env python3
"""The brief's lines for the two agentic prep sidecars.

The applicability phrase counts accepted concepts against unmatched
concepts. The agent phrase states the run status and the hypothesis
count. Both phrases read only the file that records the outcomes:
variable_applicability.json for the pass, assembly_agent.json for
the agent. A brief without either file builds cleanly and says
nothing about them.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import digest


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


class TestTheApplicabilityPhrase(unittest.TestCase):
    def test_the_counts_dict_layout(self) -> None:
        phrase = digest._applicability_phrase(
            {"counts": {"accepted": 4, "unmatched": 2}})
        self.assertEqual("Applicability: 4 concept(s) accepted, "
                         "2 unmatched.", phrase)

    def test_the_list_layout(self) -> None:
        phrase = digest._applicability_phrase(
            {"acceptances": [{}, {}, {}], "unmatched": [{}]})
        self.assertEqual("Applicability: 3 concept(s) accepted, "
                         "1 unmatched.", phrase)

    def test_the_counts_dict_wins_over_the_lists(self) -> None:
        phrase = digest._applicability_phrase(
            {"counts": {"accepted": 7, "unmatched": 0},
             "acceptances": [{}], "unmatched": [{}, {}]})
        self.assertEqual("Applicability: 7 concept(s) accepted, "
                         "0 unmatched.", phrase)

    def test_zero_counts_still_render(self) -> None:
        # A pass that accepted nothing is news, so the zeros stand.
        phrase = digest._applicability_phrase(
            {"acceptances": [], "unmatched": []})
        self.assertEqual("Applicability: 0 concept(s) accepted, "
                         "0 unmatched.", phrase)

    def test_a_record_without_counts_says_nothing(self) -> None:
        self.assertEqual("", digest._applicability_phrase({}))
        self.assertEqual("", digest._applicability_phrase(
            {"scan_order": [], "failures": []}))

    def test_malformed_sections_say_nothing(self) -> None:
        self.assertEqual("", digest._applicability_phrase(
            {"acceptances": "broken", "unmatched": None,
             "counts": "also broken"}))

    def test_one_readable_count_is_enough(self) -> None:
        phrase = digest._applicability_phrase({"unmatched": [{}, {}]})
        self.assertEqual("Applicability: 0 concept(s) accepted, "
                         "2 unmatched.", phrase)


class TestTheAgentPhrase(unittest.TestCase):
    def test_a_submitted_run(self) -> None:
        phrase = digest._agent_phrase(
            {"status": "submitted",
             "submission": {"hypotheses": [{}, {}]}})
        self.assertEqual("Assembly agent: submitted, 2 hypothesis(es).",
                         phrase)

    def test_underscores_read_as_spaces(self) -> None:
        phrase = digest._agent_phrase(
            {"status": "partial_from_journal",
             "submission": {"hypotheses": [{}]}})
        self.assertEqual("Assembly agent: partial from journal, "
                         "1 hypothesis(es).", phrase)

    def test_a_top_level_hypotheses_list_stands_in(self) -> None:
        phrase = digest._agent_phrase(
            {"status": "submitted", "hypotheses": [{}, {}, {}]})
        self.assertEqual("Assembly agent: submitted, 3 hypothesis(es).",
                         phrase)

    def test_a_record_without_a_status_says_nothing(self) -> None:
        self.assertEqual("", digest._agent_phrase({}))
        self.assertEqual("", digest._agent_phrase(
            {"submission": {"hypotheses": [{}]}}))

    def test_a_malformed_submission_counts_zero(self) -> None:
        phrase = digest._agent_phrase(
            {"status": "agent_failed", "submission": "broken"})
        self.assertEqual("Assembly agent: agent failed, "
                         "0 hypothesis(es).", phrase)


class TestTheHeadline(unittest.TestCase):
    def test_both_reports_are_headline_sources(self) -> None:
        self.assertIn("variable_applicability.json",
                      digest.HEADLINE_JSON_NAMES)
        self.assertIn("assembly_agent.json", digest.HEADLINE_JSON_NAMES)

    def test_the_lines_join_the_other_headlines_additively(self) -> None:
        lines = digest._headline_lines([
            (Path("dataset_relationships.json"), {"issues": [1]}),
            (Path("variable_applicability.json"),
             {"counts": {"accepted": 5, "unmatched": 1}}),
            (Path("assembly_agent.json"),
             {"status": "submitted",
              "submission": {"hypotheses": [{}]}}),
        ])
        self.assertIn("- 1 dataset relationship issue(s).", lines)
        self.assertIn("- Applicability: 5 concept(s) accepted, "
                      "1 unmatched.", lines)
        self.assertIn("- Assembly agent: submitted, 1 hypothesis(es).",
                      lines)

    def test_empty_records_add_no_line(self) -> None:
        lines = digest._headline_lines([
            (Path("variable_applicability.json"), {}),
            (Path("assembly_agent.json"), {}),
        ])
        self.assertEqual([], lines)


class BriefOnDisk(unittest.TestCase):
    """build_brief over fixture files, absent and malformed included."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.result = Path(self._tmp.name) / \
            "20260916-101010-harmonization-prep"
        self.result.mkdir()
        self.started = time.time() - 300
        self.finished = self.started + 40
        status = {
            "id": self.result.name,
            "machine": "LAPTOP-1",
            "command": ["python", "run_harmonization_prep.py",
                        "C:\\GLD\\IND\\IND_1999_NSS55", "--no-chat"],
            "exit_code": 0,
            "started_at": _iso(self.started),
            "finished_at": _iso(self.finished),
        }
        (self.result / "status.json").write_text(
            json.dumps(status), encoding="utf-8")
        (self.result / "console.log").write_text("", encoding="utf-8")

    def write_artifact(self, rel: str, payload, mtime: float) -> Path:
        path = self.result / "artifacts" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        text = payload if isinstance(payload, str) else json.dumps(payload)
        path.write_text(text, encoding="utf-8")
        os.utime(path, (mtime, mtime))
        return path

    def test_fresh_sidecars_produce_both_phrases(self) -> None:
        fresh = self.started + 10
        self.write_artifact("metadata/variable_applicability.json",
                            {"counts": {"accepted": 12, "unmatched": 3}},
                            fresh)
        self.write_artifact("metadata/assembly_agent.json",
                            {"status": "submitted",
                             "submission": {"hypotheses": [{}, {}]}},
                            fresh)
        brief = digest.build_brief(self.result)
        self.assertIn("- Applicability: 12 concept(s) accepted, "
                      "3 unmatched.", brief)
        self.assertIn("- Assembly agent: submitted, 2 hypothesis(es).",
                      brief)

    def test_absent_sidecars_leave_the_brief_clean(self) -> None:
        brief = digest.build_brief(self.result)
        self.assertNotIn("Applicability:", brief)
        self.assertNotIn("Assembly agent:", brief)
        self.assertIn("exit 0 on LAPTOP-1", brief)

    def test_a_stale_sidecar_is_excluded(self) -> None:
        self.write_artifact("metadata/variable_applicability.json",
                            {"counts": {"accepted": 99, "unmatched": 9}},
                            self.started - 3600)
        brief = digest.build_brief(self.result)
        self.assertNotIn("Applicability:", brief)
        self.assertIn("From an earlier run", brief)

    def test_a_half_written_sidecar_is_named_not_trusted(self) -> None:
        self.write_artifact("metadata/assembly_agent.json",
                            "{ half a fi", self.started + 10)
        brief = digest.build_brief(self.result)
        self.assertIn("did not parse", brief)
        self.assertNotIn("Assembly agent:", brief)


if __name__ == "__main__":
    unittest.main()
