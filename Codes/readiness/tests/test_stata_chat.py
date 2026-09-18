#!/usr/bin/env python3
"""Tests for what is left of the free-form Stata loop in the chat.

The chat no longer has run_stata, record_hypothesis or record_outcome.
The agent measures with the Python tools, and Stata runs only through
run_assembly_do, which test_assembly_do_in_stata.py proves. The guarded
runner itself is proven in test_stata_exec.py.

Two things stay here. The run log still renders the entries the retired
verbs wrote, so an old log keeps reading as sentences. The chat still
points at the merge playbook and still reads an old investigation record.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import readiness_chat as rc
import runlog


def make_survey(tmp: Path) -> Path:
    survey = tmp / "SCN_2024_LFS_V01_M"
    (survey / "Data" / "Stata").mkdir(parents=True)
    (survey / "Doc").mkdir()
    (survey / "Work").mkdir()
    (survey / "Data" / "Stata" / "hh.dta").write_bytes(b"not a real dta")
    return survey


class TestRunlogSentences(unittest.TestCase):
    """The four kinds render as sentences, and the pipeline shapes the
    verification pass writes still render after the pair extension."""

    def test_stata_run(self) -> None:
        text = runlog.sentence({
            "kind": "stata_run", "code_sha256": "ab" * 32, "exit": 0,
            "log": "guarded_x.log", "scratch_new": ["a.do", "a.log"],
            "changed_outside_work": [],
        })
        self.assertIn("Ran Stata code abababab", text)
        self.assertIn("informational", text)
        self.assertIn("2 new file(s)", text)
        self.assertIn("unchanged", text)

    def test_stata_run_timed_out_and_changed(self) -> None:
        text = runlog.sentence({
            "kind": "stata_run", "code_sha256": "ff" * 32,
            "timed_out": True, "budget_minutes": 5,
            "r_codes": [601], "changed_outside_work": ["Doc/x"],
        })
        self.assertIn("Not verified: timed out after 5 minute(s)", text)
        self.assertIn("r(601)", text)
        self.assertIn("CHANGED OUTSIDE WORK: Doc/x", text)

    def test_hypothesis(self) -> None:
        text = runlog.sentence({
            "kind": "hypothesis", "number": 2, "pair": "a.dta + b.dta",
            "hypothesis": "merge m:1 on hhid.",
            "evidence": "the label says household id",
        })
        self.assertIn("Hypothesis 2 for a.dta + b.dta", text)
        self.assertIn("the label says household id", text)

    def test_merge_kinds_render_both_writers(self) -> None:
        pair_ok = runlog.sentence({
            "kind": "merge_verified", "pair": "a.dta + b.dta",
            "number": 1, "measurement": "3 matched, 0 unmatched",
        })
        self.assertIn("Verified the merge for a.dta + b.dta", pair_ok)
        self.assertIn("3 matched", pair_ok)
        pipeline_ok = runlog.sentence({
            "kind": "merge_verified", "set": "A", "step": 2,
            "do_file": "DatasetAssembly_VERIFY.do", "matched": 9,
            "master_only": 1, "using_only": 0,
        })
        self.assertIn("Verified A step 2", pipeline_ok)
        pair_bad = runlog.sentence({
            "kind": "merge_failed", "pair": "a.dta + b.dta", "number": 1,
            "why": "hhid is not unique",
        })
        self.assertIn("dead end", pair_bad)
        pipeline_bad = runlog.sentence({
            "kind": "merge_failed", "r_code": 459, "error": "not unique",
        })
        self.assertIn("r(459)", pipeline_bad)


class TestChatWiring(unittest.TestCase):
    """The retired verbs are gone from both stages, and the playbook stays."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.survey = make_survey(tmp)
        self.metadata = tmp / "metadata"
        self.metadata.mkdir()

    def test_the_loop_verbs_are_retired_in_both_stages(self) -> None:
        for stage in ("readiness", "prep"):
            with mock.patch.object(rc, "TOOLS_DIR", Path(self._tmp.name)
                                   / "no_packs"):
                tools, dispatch = rc.build_tools(self.metadata, None,
                                                 survey_root=self.survey,
                                                 stage=stage)
            names = {t["name"] for t in tools}
            for verb in ("run_stata", "record_hypothesis", "record_outcome"):
                self.assertNotIn(verb, names, stage)
                self.assertEqual(rc.RETIRED_STATA_REPLY,
                                 dispatch(verb, {}), stage)
            self.assertFalse((self.metadata
                              / "merge_investigations.json").exists())

    def test_the_addendum_points_at_the_playbook(self) -> None:
        self.assertIn("merge_playbook", rc.SURVEY_ADDENDUM)
        # CHANGED. The one Stata tool is run_assembly_do now.
        self.assertIn("run_assembly_do", rc.SURVEY_ADDENDUM)
        self.assertNotIn("test_assembly_do", rc.SURVEY_ADDENDUM)
        self.assertNotIn("run_stata", rc.SURVEY_ADDENDUM)
        self.assertIn("merge_playbook", rc.CONTRACTS)
        filename, _ = rc.CONTRACTS["merge_playbook"]
        self.assertTrue((rc.CONTRACTS_DIR / filename).is_file(),
                        "the playbook file the chat points at must exist")
        # An investigation record an earlier chat wrote stays readable.
        sidecars = {"merge_investigations.json", "merge_investigations.md"}
        self.assertTrue(sidecars <= rc.DATA_REPORTS)


if __name__ == "__main__":
    unittest.main()
