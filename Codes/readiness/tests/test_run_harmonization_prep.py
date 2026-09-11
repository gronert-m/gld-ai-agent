#!/usr/bin/env python3
"""Tests for harmonization-prep: the gate that reads readiness's own logs,
and the flag-name plumbing that a shared function had to learn.

The gate is a pure function, tested without a survey, a log file, or a
terminal. Reading the real logs is tested against runlog.RunLog directly,
the same module harmonization-readiness itself writes through, so the
test fails the moment the two commands stop agreeing on a state word.
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_harmonization_prep as prep
import runlog


class TestTheGateItself(unittest.TestCase):
    """Pure. No survey, no log, no terminal."""

    def test_both_clean_is_clear(self) -> None:
        self.assertEqual("", prep.readiness_gate("OK", "PROCEED"))

    def test_data_check_not_clean_is_named(self) -> None:
        reason = prep.readiness_gate("REVIEW", "PROCEED")
        self.assertIn("data-check", reason)
        self.assertIn("REVIEW", reason)
        self.assertNotIn("doc-review", reason)

    def test_doc_review_not_clean_is_named(self) -> None:
        reason = prep.readiness_gate("OK", "BLOCKED")
        self.assertIn("doc-review", reason)
        self.assertIn("BLOCKED", reason)
        self.assertNotIn("data-check", reason)

    def test_both_unclean_are_both_named(self) -> None:
        reason = prep.readiness_gate("REVIEW", "BLOCKED")
        self.assertIn("data-check", reason)
        self.assertIn("doc-review", reason)

    def test_never_run_is_named_never_run_not_a_status_word(self) -> None:
        """None means "no log entry exists", never "found and it was bad".
        Conflating them would tell someone who never ran readiness that it
        failed, when it simply never happened."""
        reason = prep.readiness_gate(None, None)
        self.assertIn("never run", reason)
        self.assertNotIn("None", reason)

    def test_a_status_that_merely_looks_close_is_still_a_refusal(self) -> None:
        """The clean words are exact: OK and PROCEED. Nothing else, however
        close, is treated as clean."""
        self.assertNotEqual("", prep.readiness_gate("ok", "PROCEED"))
        self.assertNotEqual("", prep.readiness_gate("OK", "proceed"))
        self.assertNotEqual("", prep.readiness_gate("SUCCESS", "PROCEED"))


class TestReadingTheRealLogs(unittest.TestCase):
    """Against runlog.RunLog directly: the same module both commands write
    through, so a mismatch in the state vocabulary fails here first."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.metadata = Path(self._tmp.name)

    def log_run(self, which: str, check: str, state: str, run_id: str) -> None:
        runlog.RunLog(self.metadata, which, "GEO_2024_LFS", run_id=run_id).record(
            "run", check=check, state=state)

    def test_no_log_at_all_is_never_run(self) -> None:
        self.assertIsNone(prep.last_check_state(self.metadata, "data"))
        self.assertIsNone(prep.last_check_state(self.metadata, "doc"))

    def test_the_last_data_check_run_is_read(self) -> None:
        self.log_run("data", "Data check", "REVIEW", "r1")
        self.log_run("data", "Data check", "OK", "r2")
        self.assertEqual("OK", prep.last_check_state(self.metadata, "data"))

    def test_the_last_doc_check_run_is_read(self) -> None:
        self.log_run("doc", "Doc check", "BLOCKED", "r1")
        self.log_run("doc", "Doc check", "PROCEED", "r2")
        self.assertEqual("PROCEED", prep.last_check_state(self.metadata, "doc"))

    def test_a_dataset_relationships_run_does_not_count_as_a_data_check_run(self) -> None:
        """The data log holds more than one check's entries. Only the ones
        stamped check="Data check" answer this question."""
        self.log_run("data", "Data check", "OK", "r1")
        self.log_run("data", "Dataset relationships", "REVIEW", "r2")
        self.assertEqual("OK", prep.last_check_state(self.metadata, "data"))

    def test_the_gate_reads_a_real_pair_of_logs_and_passes(self) -> None:
        self.log_run("data", "Data check", "OK", "r1")
        self.log_run("doc", "Doc check", "PROCEED", "r1")
        self.assertEqual(
            "", prep.readiness_gate(prep.last_check_state(self.metadata, "data"),
                                    prep.last_check_state(self.metadata, "doc")))


class TestTheCLIRefuses(unittest.TestCase):
    """The whole command line, against a real (tiny) survey, no model
    backend, no Stata. Just the gate."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "GEO_2024_LFS"
        (self.survey / "GEO_2024_LFS_V01_M" / "Data" / "Stata").mkdir(parents=True)

    def run_prep(self, extra: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = prep.main([str(self.survey), "--no-chat", "--no-labels",
                              "--no-install", *extra])
        return code, buf.getvalue()

    def test_no_readiness_log_at_all_refuses_with_exit_1(self) -> None:
        code, text = self.run_prep([])
        self.assertEqual(1, code)
        self.assertIn("not run:", text)
        self.assertIn("never run", text)
        self.assertIn("harmonization-readiness", text)

    def test_a_review_state_refuses_and_names_it(self) -> None:
        out_root = self.survey / "Work" / "harmonization-readiness"
        metadata = out_root / "metadata"
        metadata.mkdir(parents=True)
        runlog.RunLog(metadata, "data", "GEO_2024_LFS", run_id="r1").record(
            "run", check="Data check", state="REVIEW")
        runlog.RunLog(metadata, "doc", "GEO_2024_LFS", run_id="r1").record(
            "run", check="Doc check", state="PROCEED")
        code, text = self.run_prep([])
        self.assertEqual(1, code)
        self.assertIn("data-check", text)
        self.assertIn("REVIEW", text)

    def test_force_overrides_and_proceeds(self) -> None:
        code, text = self.run_prep(["--force"])
        self.assertEqual(0, code)
        self.assertIn("--force given, proceeding anyway", text)
        self.assertIn("=== summary ===", text)

    def test_clean_logs_proceed_without_force(self) -> None:
        out_root = self.survey / "Work" / "harmonization-readiness"
        metadata = out_root / "metadata"
        metadata.mkdir(parents=True)
        runlog.RunLog(metadata, "data", "GEO_2024_LFS", run_id="r1").record(
            "run", check="Data check", state="OK")
        runlog.RunLog(metadata, "doc", "GEO_2024_LFS", run_id="r1").record(
            "run", check="Doc check", state="PROCEED")
        code, text = self.run_prep([])
        self.assertEqual(0, code)
        self.assertNotIn("not run:", text)
        self.assertIn("=== summary ===", text)

    def test_the_skip_message_names_its_own_flag_not_the_other_commands(self) -> None:
        """model_steps_plan is shared with harmonization-readiness, whose
        flag is --no-docs. Naming that flag here would send a person
        looking for something this command does not have."""
        code, text = self.run_prep(["--force"])
        self.assertEqual(0, code)
        self.assertIn("--no-labels was given", text)
        self.assertNotIn("--no-docs", text)

    def test_it_writes_into_the_same_metadata_folder_readiness_uses(self) -> None:
        """This fixture has no .dta, so nothing is analyzed and nothing is
        logged; TestDatasetRelationshipsRanAsPartOfPrep proves the log gets
        written when there is something to relate. This test only proves
        the FOLDER is the one readiness already uses."""
        self.run_prep(["--force"])
        out_root = self.survey / "Work" / "harmonization-readiness"
        self.assertTrue((out_root / "metadata").is_dir())


class TestDatasetRelationshipsRanAsPartOfPrep(unittest.TestCase):
    """The last step: a real 12-line survey, one dataset, so the whole
    chain (profiles with whichever engine the machine has, completeness,
    relationships) runs for real and lands in the board."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "GEO_2024_LFS"
        stata = self.survey / "GEO_2024_LFS_V01_M" / "Data" / "Stata"
        stata.mkdir(parents=True)
        rel_tests = str(Path(__file__).resolve().parents[2] / "relationships"
                        / "tests")
        sys.path.insert(0, rel_tests)
        from test_dataset_relationships import person_frame  # noqa: PLC0415

        person_frame().to_stata(stata / "person.dta", write_index=False)
        out_root = self.survey / "Work" / "harmonization-readiness"
        metadata = out_root / "metadata"
        metadata.mkdir(parents=True)
        runlog.RunLog(metadata, "data", "GEO_2024_LFS", run_id="r1").record(
            "run", check="Data check", state="OK")
        runlog.RunLog(metadata, "doc", "GEO_2024_LFS", run_id="r1").record(
            "run", check="Doc check", state="PROCEED")
        self.metadata = metadata

    def test_dataset_relationships_actually_ran_and_wrote_its_files(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = prep.main([str(self.survey), "--no-chat", "--no-labels",
                              "--no-install"])
        self.assertEqual(0, code)
        text = buf.getvalue()
        self.assertIn("dataset relationships", text)
        self.assertTrue((self.metadata / "dataset_relationships.json").is_file())
        self.assertTrue((self.metadata / "dataset_relationships.md").is_file())

    def test_the_run_is_logged_into_the_shared_data_log(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            prep.main([str(self.survey), "--no-chat", "--no-labels", "--no-install"])
        history = runlog.History(self.metadata, "data")
        checks = [e.get("check") for e in history.runs()]
        self.assertIn("Data check", checks)
        self.assertIn("Dataset relationships", checks)


class TestSimpleGapBlocks(unittest.TestCase):
    """The two basic questions, answered with names. These tests
    supersede the one-day-old tier tests: Angelo simplified the spec
    to the two independent gap lists, so the tier grouping went."""

    def _summary(self, records):
        return {"variables": records}

    def test_the_two_gaps_are_independent_and_can_overlap(self):
        no_label, no_cats, encode = prep.simple_gap_blocks(self._summary([
            {"variable": "both", "needs_variable_label": True,
             "needs_value_labels": True, "status": "no_variable_label",
             "unlabelled_count": 3, "observed_count": 5},
            {"variable": "only_label", "needs_variable_label": True,
             "status": "no_variable_label"},
            {"variable": "fine", "status": "complete"},
        ]))
        self.assertEqual(["both", "only_label"], no_label)
        self.assertEqual(["both (3 of 5 codes)"], no_cats)
        self.assertEqual([], encode)

    def test_a_text_coded_variable_goes_to_encode_not_categories(self):
        no_label, no_cats, encode = prep.simple_gap_blocks(self._summary([
            {"variable": "sex_str", "needs_value_labels": True,
             "status": "string_coded"},
        ]))
        self.assertEqual([], no_cats,
                         "encoding is its own fix, not a label gap")
        self.assertEqual(["sex_str"], encode)

    def test_the_named_line_caps_at_eight_and_counts_the_rest(self):
        line = prep._named_line("lfs.dta", "variable(s) without a label",
                                [f"v{i}" for i in range(1, 13)])
        self.assertIn("12 variable(s) without a label", line)
        self.assertIn("v8", line)
        self.assertNotIn("v9", line)
        self.assertIn("and 4 more in the report", line)



if __name__ == "__main__":
    unittest.main()
