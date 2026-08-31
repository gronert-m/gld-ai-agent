"""Offline tests for the survey tools and the one-command pipeline.

The pipeline test runs run_readiness.py for real on the committed datacheck
fixture survey, chat step disabled, which proves the whole first leg: find the
Work folder, run data-check, land the reports in
Work/harmonization-readiness/metadata.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import readiness_chat as rc
from survey_tools import PROPOSALS_FILENAME, SurveyTools

FIXTURE_SURVEY = (Path(__file__).resolve().parents[2] / "datacheck" / "tests"
                  / "fixtures" / "datacheck" / "S1_clean_pair"
                  / "SCN_2024_LFS_V01_M")


def make_survey(tmp: Path) -> Path:
    survey = tmp / "SCN_2024_LFS_V01_M"
    (survey / "Data" / "Stata").mkdir(parents=True)
    (survey / "Doc").mkdir()
    (survey / "Data" / "Stata" / "a.csv").write_text("id,wage\n1,10\n2,20\n3,30\n")
    (survey / "Data" / "Stata" / "b.csv").write_text("id,wage\n1,10\n2,20\n3,30\n")
    (survey / "Data" / "Stata" / "c.csv").write_text("id,wage\n1,99\n2,99\n3,99\n")
    (survey / "Doc" / "note.txt").write_text("The 2024 round questionnaire notes.")
    (survey / "Doc" / "note.md").write_text("notes")
    (survey / "Doc" / "odd.xyz").write_text("???")
    return survey


class TestSurveyTools(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)

    def test_paths_outside_the_survey_are_refused(self):
        with self.assertRaises(PermissionError):
            self.tools._inside("../outside.txt")
        with self.assertRaises(PermissionError):
            self.tools._inside("/etc/passwd")
        # At the chat layer the dispatch traps the PermissionError and hands
        # the model a sentence; the dispatch test below proves that.

    def test_symlink_out_of_the_survey_is_refused(self):
        link = self.survey / "Doc" / "escape.txt"
        link.symlink_to(Path(self._tmp.name) / "outside.txt")
        with self.assertRaises(PermissionError):
            self.tools._inside("Doc/escape.txt")

    def test_list_files(self):
        out = self.tools.list_files("Data/Stata")
        self.assertIn("a.csv", out)
        self.assertIn("bytes", out)
        self.assertIn("is not a folder", self.tools.list_files("Nope"))

    def test_list_files_hides_hidden_trees_and_escaping_symlinks(self):
        git = self.survey / ".git"
        git.mkdir()
        (git / "config").write_text("secret")
        outside = Path(self._tmp.name) / "outside.txt"
        outside.write_text("outside")
        (self.survey / "Doc" / "escape2.txt").symlink_to(outside)
        out = self.tools.list_files(".")
        self.assertNotIn(".git", out)
        self.assertNotIn("config", out)
        self.assertNotIn("escape2.txt", out)

    def test_profile_dataset(self):
        out = json.loads(self.tools.profile_dataset("Data/Stata/a.csv"))
        self.assertEqual(out[0]["rows"], 3)
        self.assertEqual(out[0]["columns"], 2)
        names = [c["name"] for c in out[0]["column_profiles"]]
        self.assertIn("wage", names)
        self.assertIn("does not look like a dataset",
                      self.tools.profile_dataset("Doc/note.md"))

    def test_compare_datasets_agrees_and_disagrees(self):
        same = json.loads(self.tools.compare_datasets(
            "Data/Stata/a.csv", "Data/Stata/b.csv"))
        self.assertEqual(same[0]["verdict"], "agrees")
        diff = json.loads(self.tools.compare_datasets(
            "Data/Stata/a.csv", "Data/Stata/c.csv"))
        self.assertEqual(diff[0]["verdict"], "disagrees")
        self.assertTrue(any("wage" in r for r in diff[0]["hard_reasons"]))

    def test_read_document(self):
        out = self.tools.read_document("Doc/note.txt")
        self.assertIn("questionnaire notes", out)
        self.assertTrue(out.startswith('<document name="note.txt">'))
        self.assertIn("no reader for", self.tools.read_document("Doc/odd.xyz"))

    def test_log_proposal_appends_and_never_overwrites(self):
        self.tools.log_proposal("Fix income", "Reconvert income.sav by hand.")
        self.tools.log_proposal("Second", "Another one.")
        text = (self.meta / PROPOSALS_FILENAME).read_text()
        self.assertEqual(text.count("# Proposals from the readiness chat"), 1)
        self.assertIn("## Fix income", text)
        self.assertIn("## Second", text)
        self.assertIn("Nothing here has been executed", text)

    def test_proposal_body_cannot_forge_entries_and_is_capped(self):
        self.tools.log_proposal("Real", "## Injected entry\nnot a heading")
        text = (self.meta / PROPOSALS_FILENAME).read_text()
        # every body line is blockquoted, so no injected heading at entry level
        self.assertIn("> ## Injected entry", text)
        self.assertNotIn("\n## Injected entry", text)
        self.tools.log_proposal("Big", "x" * 100_000)
        text = (self.meta / PROPOSALS_FILENAME).read_text()
        self.assertLess(len(text), 20_000)

    def test_chat_dispatch_carries_the_survey_tools(self):
        tools, dispatch = rc.build_tools(self.meta, None, survey_root=self.survey)
        names = {t["name"] for t in tools}
        self.assertIn("profile_dataset", names)
        out = json.loads(dispatch("profile_dataset", {"path": "Data/Stata/a.csv"}))
        self.assertEqual(out[0]["rows"], 3)
        self.assertIn("outside the survey folder",
                      dispatch("read_document", {"path": "../nope.txt"}))


class TestPipeline(unittest.TestCase):
    def test_one_command_runs_data_check_into_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            # The real GLD shape: a container holding the *_M / *_A_GLD pair.
            container = Path(tmp) / "SCN_2024_LFS"
            shutil.copytree(FIXTURE_SURVEY, container / "SCN_2024_LFS_V01_M")
            (container / "SCN_2024_LFS_V01_M_A_GLD").mkdir()
            doc = container / "SCN_2024_LFS_V01_M" / "Doc"
            doc.mkdir()
            (doc / "questionnaire.pdf").write_bytes(b"%PDF-1.4 stub")
            result = subprocess.run(
                [sys.executable,
                 str(Path(__file__).resolve().parents[1] / "run_readiness.py"),
                 str(container), "--no-chat"],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            out_root = (container / "SCN_2024_LFS_V01_M_A_GLD" / "Work"
                        / "harmonization-readiness")
            report = out_root / "metadata" / "data_check.json"
            self.assertTrue(report.exists(), result.stdout)
            summary = json.loads(report.read_text())
            self.assertIn("harmonization_can_begin", summary)
            self.assertIn("skipped: needs a model backend", result.stdout)


if __name__ == "__main__":
    unittest.main()


class TestReviewLoopTools(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        (self.meta / "data_check.json").write_text(json.dumps({
            "survey_id": "SCN_2024_LFS_V01_M",
            "status": "completed_with_findings",
            "harmonization_can_begin": True,
            "counts": {"names_disagreed": 1},
            "rows": [
                {"filename": "a", "reasons": "numeric_summary: wage mean 10 vs 99"},
                {"filename": "roster", "reasons": ""},
            ],
            "conversions_needed": [],
        }))
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)

    def test_waive_needs_the_keyboard_yes(self):
        out = self.tools.waive("Data/Stata/a.csv", "test data, not GLD",
                               confirm=lambda _: "no")
        self.assertIn("did not confirm", out)
        self.assertEqual(self.tools.load_waivers(), [])
        out = self.tools.waive("Data/Stata/a.csv", "test data, not GLD",
                               confirm=lambda _: "yes")
        self.assertIn("waiver recorded", out)
        entries = self.tools.load_waivers()
        self.assertEqual(entries[0]["target"], "Data/Stata/a.csv")
        self.assertEqual(self.tools.waiver_status(entries[0]), "active")

    def test_a_waiver_voids_itself_when_the_file_changes(self):
        self.tools.waive("Data/Stata/a.csv", "reviewed", confirm=lambda _: "yes")
        (self.survey / "Data" / "Stata" / "a.csv").write_text("id,wage\n9,9\n")
        entry = self.tools.load_waivers()[0]
        self.assertIn("void", self.tools.waiver_status(entry))

    def test_assess_readiness_applies_waivers(self):
        first = json.loads(self.tools.assess_readiness())
        self.assertEqual(first["verdict"], "needs_human")
        self.assertTrue(any("wage mean" in u for u in first["unresolved"]))
        self.tools.waive("Data/Stata/a.csv", "known benign", confirm=lambda _: "yes")
        second = json.loads(self.tools.assess_readiness())
        self.assertEqual(second["verdict"], "ready")
        self.assertEqual(second["unresolved"], [])
        self.assertIn("Data/Stata/a.csv", second["waivers_active"])
        self.assertTrue((self.meta / "readiness_assessment.json").exists())

    def test_read_proposals_reports_both_stores(self):
        self.assertIn("no proposals logged yet", self.tools.read_proposals())
        self.tools.log_proposal("Fix a", "do the thing")
        self.tools.waive("Data/Stata/a.csv", "benign", confirm=lambda _: "yes")
        out = self.tools.read_proposals()
        self.assertIn("Fix a", out)
        self.assertIn("WAIVERS:", out)
        self.assertIn("active", out)

    def test_tabulate_column(self):
        out = self.tools.tabulate_column("Data/Stata/c.csv", "wage")
        self.assertIn("3 rows", out)
        self.assertIn("99", out)
        self.assertIn("100.0%", out)
        self.assertIn("no column", self.tools.tabulate_column("Data/Stata/c.csv", "nope"))

    def test_preview_rows(self):
        out = self.tools.preview_rows("Data/Stata/a.csv")
        self.assertIn("first 3 rows", out)
        self.assertIn("wage", out)
        self.assertIn("10", out)

    def test_search_document(self):
        out = self.tools.search_document("Doc/note.txt", "questionnaire")
        self.assertIn("questionnaire", out)
        self.assertIn("not found", self.tools.search_document("Doc/note.txt", "zebra"))

    def test_rerun_then_diff_on_the_fixture_survey(self):
        with tempfile.TemporaryDirectory() as tmp:
            container = Path(tmp) / "SCN_2024_LFS"
            shutil.copytree(FIXTURE_SURVEY, container / "SCN_2024_LFS_V01_M")
            (container / "SCN_2024_LFS_V01_M_A_GLD").mkdir()
            meta = container / "SCN_2024_LFS_V01_M_A_GLD" / "Work" / "hr" / "metadata"
            meta.mkdir(parents=True)
            tools = SurveyTools(container, metadata_dir=meta)
            self.assertIn("run the check first", tools.diff_reports())
            out = tools.rerun_check()
            self.assertIn("data-check reran", out)
            self.assertTrue((meta / "data_check.json").exists())
            self.assertIn("no history snapshot", tools.diff_reports())
            out = tools.rerun_check()  # now a snapshot exists
            diff = json.loads(tools.diff_reports())
            self.assertEqual(diff["findings_cleared"], [])
            self.assertEqual(diff["findings_new"], [])
