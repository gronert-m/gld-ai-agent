"""wba borrows the readiness and prep agents' free tools. No model, no network."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parents[2] / "Codes" / "assembly"))
sys.path.insert(0, str(HERE.parents[2] / "Codes" / "assembly" / "tests"))

import wba  # noqa: E402
import assembly_fixtures as fixtures  # noqa: E402

BORROWED = ("survey_board", "file_hash", "read_run_log", "read_proposals",
            "diff_reports", "read_classification", "read_assembly_plan",
            "describe_datasets", "measure_key", "explain_duplicates",
            "compare_columns", "read_pipeline_file", "search_pipeline")
# CHANGED. run_assembly, the pandas run, is gone. The prep chat's gated
# tools are set_assembly_step, set_merge_keep, write_assembly_do and
# run_assembly_do, and wba borrows none of them.
KEPT_IN_PREP = ("set_assembly_step", "set_merge_keep", "write_assembly_do",
                "run_assembly_do")


class TestTheToolList(unittest.TestCase):

    def test_wba_offers_the_borrowed_tools(self):
        names = {schema["name"] for schema in wba.tool_schemas()}
        for name in BORROWED:
            self.assertIn(name, names)

    def test_the_plan_changing_tools_stay_in_the_prep_chat(self):
        names = {schema["name"] for schema in wba.tool_schemas()}
        for name in KEPT_IN_PREP:
            self.assertNotIn(name, names)


class TestTheToolsRunInAWorkspace(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.survey = fixtures.build(Path(tmp.name))
        self.tools = wba.WorkspaceTools(self.survey)
        self.dispatch = wba.build_dispatch(self.tools)

    def test_measure_key_counts(self):
        answer = json.loads(self.dispatch("measure_key", {
            "dataset": "hh.dta", "columns": ["hhid"]}))
        self.assertEqual("hh.dta", answer["dataset"])
        self.assertIn("duplicates", answer)

    # CHANGED (2026-09-18, flags). Was
    # test_a_characteristic_is_still_refused_as_a_key. It asked for age and
    # expected a refusal. A word no longer refuses a column: age now carries
    # a flag and is measured. A fractional part is the measured fact that
    # still refuses a column, so the test asks for wage, whose values have
    # one.
    def test_a_decimal_column_is_still_refused_as_a_key(self):
        answer = self.dispatch("measure_key", {
            "dataset": "persons_jan.dta", "columns": ["wage"]})
        self.assertIn("wage is refused as a key column", answer)
        self.assertIn("fractional part", answer)
        self.assertNotIn('"duplicates"', answer)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), answer)

    def test_a_characteristic_is_measured_now(self):
        answer = json.loads(self.dispatch("measure_key", {
            "dataset": "persons_jan.dta", "columns": ["age"]}))
        self.assertEqual(["age"], answer["key"])
        self.assertIn("duplicates", answer)

    def test_explain_duplicates_runs(self):
        answer = self.dispatch("explain_duplicates", {
            "dataset": "persons_jan.dta", "key": ["hhid"]})
        self.assertIn("exact_copies", answer)

    def test_a_plan_changing_tool_is_unknown_here(self):
        for name in KEPT_IN_PREP:
            self.assertEqual(f"unknown tool: {name}",
                             self.dispatch(name, {}))

    def test_the_pipeline_code_reads_and_the_repo_stays_read_only(self):
        answer = self.dispatch("read_pipeline_file", {
            "path": "wba/README.md", "max_lines": 3})
        self.assertIn("wba", answer)
        found = self.dispatch("search_pipeline", {"text": "def find_metadata_dir"})
        self.assertIn("wba/wba.py", found)
        refused = self.dispatch("read_pipeline_file", {"path": "runs/README.md"})
        self.assertIn("refused", refused)

    def test_file_hash_runs(self):
        answer = self.dispatch("file_hash", {
            "path": next(self.survey.rglob("hh.dta")).relative_to(
                self.survey).as_posix()})
        self.assertRegex(answer, r"[0-9a-fA-F]{64}")


class TestTheMetadataFolder(unittest.TestCase):

    def test_one_metadata_folder_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = root / "A_V01_M_V01_A_GLD" / "Work" / \
                "harmonization-readiness" / "metadata"
            meta.mkdir(parents=True)
            self.assertEqual(meta, wba.find_metadata_dir(root))

    def test_two_metadata_folders_give_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("A", "B"):
                (root / name / "Work" / "harmonization-readiness" /
                 "metadata").mkdir(parents=True)
            self.assertIsNone(wba.find_metadata_dir(root))


if __name__ == "__main__":
    unittest.main()
