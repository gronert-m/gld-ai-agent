#!/usr/bin/env python3
"""The brief's lines for the two agentic prep sidecars.

Each sidecar has two eras. The finalized variable_applicability.json
carries a membership section, and the phrase gives accepted,
reopened, and not-used counts. The build-one shape has no membership,
and the phrase counts accepted concepts against unmatched. The
three-phase assembly_agent.json carries a session summary, and the
phrase names the phase results: files kept, links proven, concepts
pinned. The build-one shape gives the status and the hypothesis
count. Both phrases read only the file that records the outcomes. A
brief without either file builds cleanly and says nothing about them.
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


class TestTheFinalizedApplicabilityPhrase(unittest.TestCase):
    """The membership era: accepted, reopened, and not-used counts."""

    def test_the_counts_dict_layout(self) -> None:
        phrase = digest._applicability_phrase(
            {"membership": {"reopened_out_of_assembly": []},
             "counts": {"closed": 3, "provisional": 1, "reopened": 2,
                        "not_used": 12}})
        self.assertEqual("Applicability: 4 concept(s) accepted, "
                         "2 reopened out of the assembly, "
                         "12 variable(s) not used.", phrase)

    def test_the_lists_stand_in_for_missing_counts(self) -> None:
        phrase = digest._applicability_phrase({
            "membership": {"reopened_out_of_assembly": [{}]},
            "concepts": [
                {"status": "closed"}, {"status": "provisional"},
                {"status": "open"},
                {"status": "reopened_out_of_assembly"}],
            "not_used": {"a.dta": ["v1", "v2"], "b.dta": ["v3"]}})
        self.assertEqual("Applicability: 2 concept(s) accepted, "
                         "1 reopened out of the assembly, "
                         "3 variable(s) not used.", phrase)

    def test_the_counts_dict_wins_over_the_lists(self) -> None:
        phrase = digest._applicability_phrase({
            "membership": {"reopened_out_of_assembly": [{}, {}]},
            "counts": {"closed": 5, "provisional": 0, "reopened": 0,
                       "not_used": 1},
            "concepts": [{"status": "closed"}],
            "not_used": {"a.dta": ["v1", "v2", "v3"]}})
        self.assertEqual("Applicability: 5 concept(s) accepted, "
                         "0 reopened out of the assembly, "
                         "1 variable(s) not used.", phrase)

    def test_zero_counts_still_render(self) -> None:
        # A finalized pass that accepted nothing is news.
        phrase = digest._applicability_phrase(
            {"membership": {"reopened_out_of_assembly": []},
             "counts": {"closed": 0, "provisional": 0, "reopened": 0,
                        "not_used": 0}})
        self.assertEqual("Applicability: 0 concept(s) accepted, "
                         "0 reopened out of the assembly, "
                         "0 variable(s) not used.", phrase)

    def test_an_empty_membership_dict_says_nothing(self) -> None:
        self.assertEqual("", digest._applicability_phrase(
            {"membership": {}}))

    def test_a_non_dict_membership_reads_the_old_way(self) -> None:
        phrase = digest._applicability_phrase(
            {"membership": "broken",
             "counts": {"accepted": 4, "unmatched": 2}})
        self.assertEqual("Applicability: 4 concept(s) accepted, "
                         "2 unmatched.", phrase)

    def test_malformed_sections_use_what_is_readable(self) -> None:
        phrase = digest._applicability_phrase(
            {"membership": {"reopened_out_of_assembly": [{}]},
             "counts": "broken", "concepts": "broken",
             "not_used": ["wrong", "shape"]})
        self.assertEqual("Applicability: 0 concept(s) accepted, "
                         "1 reopened out of the assembly, "
                         "0 variable(s) not used.", phrase)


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


class TestTheSessionAgentPhrase(unittest.TestCase):
    """The three-phase era: files kept, links proven, concepts pinned."""

    def test_a_full_submitted_session(self) -> None:
        phrase = digest._agent_phrase({
            "status": "submitted",
            "relevance": {"keep": ["a.dta", "b.dta"],
                          "bridge": ["c.dta"],
                          "set_aside": ["d.dta"]},
            "submission": {"hypotheses": [{}, {}]},
            "pins": {"status": "submitted",
                     "pass_through": [{}, {}], "pinned": [{}],
                     "unresolved": []},
            "phases": [{"phase": 1}, {"phase": 2}, {"phase": 3}]})
        self.assertEqual("Assembly agent: submitted, 3 file(s) kept, "
                         "2 link(s) proven, 3 concept(s) pinned.",
                         phrase)

    def test_salvaged_pins_count_the_pass_through(self) -> None:
        phrase = digest._agent_phrase({
            "status": "partial_from_journal",
            "relevance": {"keep": ["a.dta"], "bridge": [],
                          "set_aside": []},
            "hypotheses": [{}],
            "pins": {"status": "salvaged", "pass_through": [{}, {}],
                     "pinned": [], "unresolved": [{}]}})
        self.assertEqual("Assembly agent: partial from journal, "
                         "1 file(s) kept, 1 link(s) proven, "
                         "2 concept(s) pinned.", phrase)

    def test_the_files_list_stands_in_for_the_ruling_lists(self) -> None:
        phrase = digest._agent_phrase({
            "status": "submitted",
            "relevance": {"files": [
                {"file": "a.dta", "ruling": "keep"},
                {"file": "b.dta", "ruling": "set_aside"},
                {"file": "c.dta", "ruling": "bridge"}]},
            "hypotheses": [{}],
            "pins": {"pass_through": [{}], "pinned": []}})
        self.assertEqual("Assembly agent: submitted, 2 file(s) kept, "
                         "1 link(s) proven, 1 concept(s) pinned.",
                         phrase)

    def test_an_early_failure_names_what_it_can(self) -> None:
        # The session died before a relevance ruling. The phrase
        # skips the unknown phases and stays honest about the links.
        phrase = digest._agent_phrase({
            "status": "no_relevance", "relevance": None,
            "submission": None, "hypotheses": [], "pins": None,
            "phases": [{"phase": 1, "outcome": "capped"}]})
        self.assertEqual("Assembly agent: no relevance, "
                         "0 link(s) proven.", phrase)

    def test_malformed_phase_records_do_not_crash(self) -> None:
        phrase = digest._agent_phrase({
            "status": "submitted", "relevance": "broken",
            "pins": 7, "hypotheses": "broken",
            "phases": "broken"})
        self.assertEqual("Assembly agent: submitted, "
                         "0 link(s) proven.", phrase)

    def test_a_build_one_record_keeps_the_old_phrase(self) -> None:
        # No relevance, pins, or phases key: the record is from the
        # single-phase era and the hypothesis wording stands.
        phrase = digest._agent_phrase(
            {"status": "submitted",
             "submission": {"hypotheses": [{}, {}]}})
        self.assertEqual("Assembly agent: submitted, 2 hypothesis(es).",
                         phrase)
        self.assertNotIn("kept", phrase)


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

    def test_integrated_records_join_the_headlines(self) -> None:
        lines = digest._headline_lines([
            (Path("variable_applicability.json"),
             {"membership": {"reopened_out_of_assembly": [{}]},
              "counts": {"closed": 4, "provisional": 0, "reopened": 1,
                         "not_used": 6}}),
            (Path("assembly_agent.json"),
             {"status": "submitted",
              "relevance": {"keep": ["a.dta"], "bridge": [],
                            "set_aside": ["b.dta"]},
              "hypotheses": [{}],
              "pins": {"pass_through": [{}, {}], "pinned": [{}]}}),
        ])
        self.assertIn("- Applicability: 4 concept(s) accepted, "
                      "1 reopened out of the assembly, "
                      "6 variable(s) not used.", lines)
        self.assertIn("- Assembly agent: submitted, 1 file(s) kept, "
                      "1 link(s) proven, 3 concept(s) pinned.", lines)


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

    def test_fresh_integrated_sidecars_produce_both_phrases(self) -> None:
        fresh = self.started + 10
        self.write_artifact(
            "metadata/variable_applicability.json",
            {"status": "applicability_ready",
             "membership": {"mode": "pins", "datasets": ["a.dta"],
                            "dropped_datasets": ["b.dta"],
                            "renames": [],
                            "reopened_out_of_assembly": [{}],
                            "pins_applied": ["wage"],
                            "pins_dropped": []},
             "counts": {"closed": 7, "provisional": 2, "reopened": 1,
                        "open": 3, "not_used": 20, "pinned": 1}},
            fresh)
        self.write_artifact(
            "metadata/assembly_agent.json",
            {"status": "submitted",
             "relevance": {"keep": ["a.dta", "c.dta"],
                           "bridge": ["d.dta"], "set_aside": ["b.dta"]},
             "submission": {"hypotheses": [{}, {}]},
             "hypotheses": [{}, {}],
             "pins": {"status": "submitted", "pass_through": [{}, {}],
                      "pinned": [{}, {}, {}], "unresolved": []},
             "phases": [
                 {"phase": 1, "name": "relevance", "outcome": "ruled"},
                 {"phase": 2, "name": "assembly",
                  "outcome": "submitted"},
                 {"phase": 3, "name": "pinning", "outcome": "pinned"}]},
            fresh)
        brief = digest.build_brief(self.result)
        self.assertIn("- Applicability: 9 concept(s) accepted, "
                      "1 reopened out of the assembly, "
                      "20 variable(s) not used.", brief)
        self.assertIn("- Assembly agent: submitted, 3 file(s) kept, "
                      "2 link(s) proven, 5 concept(s) pinned.", brief)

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
