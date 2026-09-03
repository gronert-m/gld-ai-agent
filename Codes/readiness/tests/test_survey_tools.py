"""Offline tests for the survey tools and the one-command pipeline.

The pipeline test runs run_readiness.py for real on the committed datacheck
fixture survey, chat step disabled, which proves the whole first leg: find the
Work folder, run data-check, land the reports in
Work/harmonization-readiness/metadata.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
            (container / "SCN_2024_LFS_V01_M_V01_A_GLD").mkdir()
            doc = container / "SCN_2024_LFS_V01_M" / "Doc"
            doc.mkdir()
            (doc / "questionnaire.pdf").write_bytes(b"%PDF-1.4 stub")
            # doc-review runs by default now, so the environment is
            # stripped of both backends. Without this the test would make
            # paid model calls, and would assert different things, on
            # exactly the machines the tool is built for.
            env = {key: value for key, value in os.environ.items()
                   if key not in ("WB_TEAM_NAME", "ANTHROPIC_API_KEY")}
            env["GLD_READINESS_CONFIG"] = str(Path(tmp) / "config.json")
            result = subprocess.run(
                [sys.executable,
                 str(Path(__file__).resolve().parents[1] / "run_readiness.py"),
                 str(container), "--no-chat"],
                capture_output=True, text=True, env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            out_root = (container / "SCN_2024_LFS_V01_M_V01_A_GLD" / "Work"
                        / "harmonization-readiness")
            report = out_root / "metadata" / "data_check.json"
            self.assertTrue(report.exists(), result.stdout)
            summary = json.loads(report.read_text())
            self.assertIn("harmonization_can_begin", summary)
            # with no backend anywhere, the paid step skips itself and says so
            self.assertIn("=== doc-review === skipped", result.stdout)
            self.assertIn("no model backend on this machine", result.stdout)
            # and it never reached the step that moves files inside Doc
            self.assertEqual(sorted(p.name for p in doc.iterdir()),
                             ["questionnaire.pdf"])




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
            (container / "SCN_2024_LFS_V01_M_V01_A_GLD").mkdir()
            meta = container / "SCN_2024_LFS_V01_M_V01_A_GLD" / "Work" / "hr" / "metadata"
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


class TestReviewFixes(unittest.TestCase):
    """Regression pins for the adversarial-review findings."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        (self.meta / "data_check.json").write_text(json.dumps({
            "survey_id": "S", "status": "completed_with_findings",
            "harmonization_can_begin": True, "counts": {},
            "rows": [{"filename": "a", "reasons": "numeric_summary: wage 10 vs 99"}],
            "conversions_needed": [],
        }))
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)

    def test_a_waiver_on_one_file_cannot_silence_another(self):
        # The unanchored substring bug: waiving clean b.csv used to clear the
        # finding on dataset "a", because "a" appears inside "Data/Stata".
        self.tools.waive("Data/Stata/b.csv", "b is fine", confirm=lambda _: "yes")
        out = json.loads(self.tools.assess_readiness())
        self.assertEqual(out["verdict"], "needs_human")
        self.assertTrue(any("wage" in u for u in out["unresolved"]))
        # waiving the right file still works
        self.tools.waive("Data/Stata/a.csv", "a reviewed", confirm=lambda _: "yes")
        out = json.loads(self.tools.assess_readiness())
        self.assertEqual(out["verdict"], "ready")

    def test_control_characters_never_reach_the_prompt_or_the_record(self):
        evil = "benign\x1b[1A\x1b[2K\x1b[Gforged target line"
        self.tools.waive("Data/Stata/a.csv", evil, confirm=lambda _: "yes")
        stored = self.tools.load_waivers()[0]["reason"]
        self.assertNotIn("\x1b", stored)
        self.assertIn("benign", stored)

    def test_a_corrupt_waiver_store_is_never_overwritten(self):
        path = self.meta / "waivers.json"
        path.write_text('{"waivers": [{"target": "Data/Stata/a.csv"')  # truncated
        out = self.tools.waive("Data/Stata/b.csv", "x", confirm=lambda _: "yes")
        self.assertIn("refusing to write", out)
        self.assertIn("corrupt", out)
        # the broken bytes are still there, untouched, for a person to fix
        self.assertIn('"Data/Stata/a.csv"', path.read_text())
        self.assertIn("corrupt", self.tools.read_proposals())
        out = json.loads(self.tools.assess_readiness())
        self.assertTrue(any("waivers" in u for u in out["unresolved"]))

    def test_search_refuses_unknown_formats_and_never_matches_its_own_wrapper(self):
        self.assertIn("cannot be searched",
                      self.tools.search_document("Doc/odd.xyz", "reader"))
        # "<document" is this module's wrapper, not file content
        self.assertIn("not found",
                      self.tools.search_document("Doc/note.txt", "<document"))
        out = self.tools.search_document("Doc/note.txt", "questionnaire")
        self.assertIn("the whole file", out)

    def test_zero_row_dta_previews_instead_of_erroring(self):
        import pandas as pd
        empty = self.survey / "Data" / "Stata" / "empty.dta"
        pd.DataFrame({"id": pd.Series(dtype="int32")}).to_stata(empty, write_index=False)
        out = self.tools.preview_rows("Data/Stata/empty.dta")
        self.assertNotIn("could not read", out)
        self.assertIn("first 0 rows", out)

    def test_assess_honours_an_explicit_docs_dir(self):
        docs = Path(self._tmp.name) / "somewhere_else"
        docs.mkdir()
        (docs / "review_table.csv").write_text(
            "original_filename,recommended_action,evidence_summary\n"
            "m.pdf,needs_human,classified as Unknown\n"
        )
        tools = SurveyTools(self.survey, metadata_dir=self.meta, docs_dir=docs)
        out = json.loads(tools.assess_readiness())
        self.assertIn("1 waiting on a person", out["documents"])

    def test_list_problems_reports_waivers(self):
        self.tools.waive("Data/Stata/a.csv", "reviewed", confirm=lambda _: "yes")
        import readiness_chat as rc_mod
        _, dispatch = rc_mod.build_tools(self.meta, None, survey_root=self.survey)
        out = json.loads(dispatch("list_problems", {}))
        self.assertEqual(out["waivers"][0]["target"], "Data/Stata/a.csv")
        self.assertEqual(out["waivers"][0]["status"], "active")

    def test_diff_states_its_rename_limitation(self):
        history = self.meta / "history"
        history.mkdir()
        (history / "data_check_20260101T000000Z.json").write_text(
            (self.meta / "data_check.json").read_text())
        diff = json.loads(self.tools.diff_reports())
        self.assertIn("renamed", diff["note"])



class TestDefaultsAreTheWholeRun(unittest.TestCase):
    """One command with no flags runs every step. The switches turn them off."""

    def parse(self, *argv):
        root = Path(__file__).resolve().parents[1]
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        import run_readiness  # noqa: PLC0415

        parser = run_readiness.build_parser()
        return parser.parse_args(["C:/surveys/GEO_2024_LFS", *argv])

    def test_no_flags_means_convert_and_doc_review_both_run(self):
        args = self.parse()

        self.assertTrue(args.convert)
        self.assertTrue(args.docs_live)
        self.assertFalse(args.no_chat)

    def test_each_step_has_an_off_switch(self):
        self.assertFalse(self.parse("--no-convert").convert)
        self.assertFalse(self.parse("--no-docs-live").docs_live)
        self.assertTrue(self.parse("--no-convert").docs_live)
        self.assertTrue(self.parse("--no-docs-live").convert)

    def test_the_old_spellings_still_work(self):
        # nobody's saved command line breaks
        self.assertTrue(self.parse("--convert", "--docs-live").convert)
        self.assertTrue(self.parse("--convert", "--docs-live").docs_live)

    def test_the_help_says_which_step_costs_money(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, str(root / "run_readiness.py"), "--help"],
            capture_output=True, text=True)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--no-docs-live", result.stdout)
        self.assertIn("--no-convert", result.stdout)
        self.assertIn("billable", result.stdout)


class TestUnfileIsOptOutAndAnnounced(unittest.TestCase):
    """The one step that writes inside Doc says so, and can be turned off."""

    def survey(self, tmp: Path) -> tuple[Path, Path]:
        container = tmp / "SCN_2024_LFS"
        shutil.copytree(FIXTURE_SURVEY, container / "SCN_2024_LFS_V01_M")
        (container / "SCN_2024_LFS_V01_M_V01_A_GLD").mkdir()
        doc = container / "SCN_2024_LFS_V01_M" / "Doc"
        questionnaires = doc / "Questionnaires"
        questionnaires.mkdir(parents=True)
        (questionnaires / "SCN_2024_LFS_Q-Main.pdf").write_bytes(b"%PDF ok")
        (questionnaires / "final questionnaire.pdf").write_bytes(b"%PDF bad")
        return container, doc

    def run_pipeline(self, container: Path, tmp: Path, *flags):
        # No backend, so the paid classifier never runs and this test is free
        # and identical on every machine.
        env = {key: value for key, value in os.environ.items()
               if key not in ("WB_TEAM_NAME", "ANTHROPIC_API_KEY")}
        env["GLD_READINESS_CONFIG"] = str(tmp / "config.json")
        return subprocess.run(
            [sys.executable,
             str(Path(__file__).resolve().parents[1] / "run_readiness.py"),
             str(container), "--no-chat", *flags],
            capture_output=True, text=True, env=env)

    def test_no_backend_means_doc_is_never_touched(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            container, doc = self.survey(tmp)
            before = sorted(p.name for p in (doc / "Questionnaires").iterdir())

            result = self.run_pipeline(container, tmp)

            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertEqual(
                sorted(p.name for p in (doc / "Questionnaires").iterdir()),
                before)

    def test_no_unfile_leaves_doc_alone_even_with_a_backend(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            container, doc = self.survey(tmp)
            before = sorted(p.name for p in (doc / "Questionnaires").iterdir())
            env = dict(os.environ, WB_TEAM_NAME="gld-test")
            env["GLD_READINESS_CONFIG"] = str(tmp / "config.json")

            result = subprocess.run(
                [sys.executable,
                 str(Path(__file__).resolve().parents[1] / "run_readiness.py"),
                 str(container), "--no-chat", "--no-unfile"],
                capture_output=True, text=True, env=env)

            self.assertEqual(
                sorted(p.name for p in (doc / "Questionnaires").iterdir()),
                before, result.stdout)
            self.assertNotIn("unfile mis-named documents", result.stdout)

    def test_a_failed_classifier_after_unfiling_says_what_it_moved(self):
        # Driven in process with the subprocess steps stubbed. Going through
        # the real classifier to reach a failure means either a network call
        # or a document shaped to defeat its own guards, and neither belongs
        # in a test of this warning.
        root = Path(__file__).resolve().parents[1]
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        import run_readiness  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            container, doc = self.survey(tmp)
            record_dir = (container / "SCN_2024_LFS_V01_M_V01_A_GLD" / "Work"
                          / "harmonization-readiness" / "docreview")

            def fake_step(title, cmd):
                if title == "doc-review: unfile mis-named documents":
                    record_dir.mkdir(parents=True, exist_ok=True)
                    (record_dir / "unfiled_documents.json").write_text(
                        json.dumps({"moved": [
                            {"from": "Doc/Questionnaires/final questionnaire.pdf",
                             "to": "final questionnaire.pdf"}]}))
                    return 0
                return 3 if title == "doc-review" else 0

            buffer = io.StringIO()
            with mock.patch.object(sys, "argv",
                                   ["run_readiness.py", str(container),
                                    "--no-chat", "--no-convert"]), \
                    mock.patch.object(run_readiness, "run_step", fake_step), \
                    mock.patch.object(run_readiness, "ensure_dependencies",
                                      lambda auto_install=True: None), \
                    mock.patch.object(run_readiness.gld_settings, "get",
                                      lambda name, default="": (
                                          "gld-test" if name == "WB_TEAM_NAME"
                                          else default)), \
                    contextlib.redirect_stdout(buffer):
                run_readiness.main()

            out = buffer.getvalue()
            self.assertIn("MOVES files inside this survey's Doc folder", out)
            self.assertIn("WARNING: documents were moved to the top of Doc", out)
            self.assertIn("unfiled_documents.json", out)
            self.assertIn("covers the DATA only", out)

    def test_a_classifier_that_worked_prints_no_warning(self):
        root = Path(__file__).resolve().parents[1]
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        import run_readiness  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            container, _ = self.survey(tmp)
            buffer = io.StringIO()
            with mock.patch.object(sys, "argv",
                                   ["run_readiness.py", str(container),
                                    "--no-chat", "--no-convert"]), \
                    mock.patch.object(run_readiness, "run_step",
                                      lambda title, cmd: 0), \
                    mock.patch.object(run_readiness, "ensure_dependencies",
                                      lambda auto_install=True: None), \
                    mock.patch.object(run_readiness.gld_settings, "get",
                                      lambda name, default="": (
                                          "gld-test" if name == "WB_TEAM_NAME"
                                          else default)), \
                    contextlib.redirect_stdout(buffer):
                run_readiness.main()

            out = buffer.getvalue()
            self.assertNotIn("WARNING: documents were moved", out)
            self.assertNotIn("covers the DATA only", out)


class TestNesstarHistoryInterop(unittest.TestCase):
    """The converter appends to the file run_readiness reads for its receipt."""

    def entry(self):
        """The module pair under test, plus one appended history entry.

        Imported inside the test, the way the other pipeline tests here do
        it, so importing this file never pulls in the whole pipeline.
        """
        root = Path(__file__).resolve().parents[2]
        for folder in (root / "tools", root / "datacheck"):
            if str(folder) not in sys.path:
                sys.path.insert(0, str(folder))
        import conversion_records  # noqa: PLC0415
        import ensure_stata_inputs  # noqa: PLC0415
        import run_readiness  # noqa: PLC0415

        return (conversion_records, ensure_stata_inputs, run_readiness, {
            "runs": [{
                "at_utc": "2026-09-02T10:00:00+00:00",
                "status": "nesstar_converted",
                "returncode": 0,
                "converter": "nesstar",
                "converted": [{"source": "Data/Original/survey.Nesstar",
                               "target": "Data/Stata/level_01.dta",
                               "target_exists": True,
                               "target_size_bytes": 1024}],
                "already_present_count": 0,
                "held_back_count": 0,
            }]
        })

    def test_the_pipeline_reads_a_nesstar_entry_as_a_conversion_receipt(self):
        _, _, run_readiness, history = self.entry()
        plan = {"to_convert": [], "already_present": ["Data/Stata/level_01.dta"],
                "held_back": []}

        needs_question, notes = run_readiness.conversion_prompt_state(plan, history)

        self.assertFalse(needs_question)
        joined = " ".join(notes)
        self.assertIn("nothing to convert", joined)
        self.assertIn("the conversion log records 1 file(s) converted", joined)
        self.assertNotIn("no earlier conversion is recorded", joined)

    def test_a_nesstar_entry_never_skips_a_needed_stata_conversion(self):
        _, _, run_readiness, history = self.entry()
        plan = {"to_convert": ["Data/Original/extra.csv"],
                "already_present": [], "held_back": []}

        needs_question, notes = run_readiness.conversion_prompt_state(plan, history)

        self.assertTrue(needs_question)
        self.assertIn("still need converting", " ".join(notes))

    def test_the_two_writers_keep_the_same_history_limit(self):
        conversion_records, ensure_stata_inputs, _, _ = self.entry()

        self.assertEqual(conversion_records.HISTORY_MAX_RUNS,
                         ensure_stata_inputs.HISTORY_MAX_RUNS)
        self.assertEqual(conversion_records.HISTORY_NAME,
                         ensure_stata_inputs.HISTORY_NAME)


if __name__ == "__main__":
    unittest.main()


class TestFileVerbs(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)

    def test_rename_needs_the_keyboard_yes(self):
        out = self.tools.rename_file("Doc/note.txt", "renamed.txt",
                                     confirm=lambda _: "no")
        self.assertIn("did not confirm", out)
        self.assertTrue((self.survey / "Doc" / "note.txt").exists())
        out = self.tools.rename_file("Doc/note.txt", "renamed.txt",
                                     confirm=lambda _: "yes")
        self.assertIn("renamed", out)
        self.assertTrue((self.survey / "Doc" / "renamed.txt").exists())
        self.assertFalse((self.survey / "Doc" / "note.txt").exists())
        record = json.loads((self.meta / "chat_changes.json").read_text())
        self.assertEqual(record["changes"][0]["action"], "rename")
        self.assertEqual(record["changes"][0]["to"], "Doc/renamed.txt")

    def test_move_into_an_existing_folder(self):
        q = self.survey / "Doc" / "Questionnaires"
        q.mkdir()
        out = self.tools.move_file("Doc/note.txt", "Doc/Questionnaires",
                                   confirm=lambda _: "yes")
        self.assertIn("moved", out)
        self.assertTrue((q / "note.txt").exists())
        out = self.tools.move_file("Doc/note.md", "Doc/DoesNotExist",
                                   confirm=lambda _: "yes")
        self.assertIn("is not a folder", out)

    def test_nothing_is_ever_overwritten(self):
        (self.survey / "Doc" / "renamed.txt").write_text("the original")
        out = self.tools.rename_file("Doc/note.txt", "renamed.txt",
                                     confirm=lambda _: "yes")
        self.assertIn("refusing", out)
        self.assertEqual((self.survey / "Doc" / "renamed.txt").read_text(),
                         "the original")
        self.assertTrue((self.survey / "Doc" / "note.txt").exists())

    def test_the_readme_is_untouchable(self):
        readme = self.survey / "Doc" / "Where is this data from - ReadMe.txt"
        readme.write_text("provenance")
        out = self.tools.rename_file(
            "Doc/Where is this data from - ReadMe.txt", "x.txt",
            confirm=lambda _: "yes")
        self.assertIn("protected", out)
        self.assertTrue(readme.exists())
        out = self.tools.rename_file("Doc/note.txt",
                                     "Where is this data from - ReadMe.txt",
                                     confirm=lambda _: "yes")
        self.assertIn("protected", out)

    def test_paths_stay_confined(self):
        import readiness_chat as rc_mod
        _, dispatch = rc_mod.build_tools(self.meta, None, survey_root=self.survey)
        out = dispatch("move_file", {"path": "Doc/note.txt",
                                     "destination": "../../elsewhere"})
        self.assertIn("outside the survey folder", out)

    def test_new_name_cannot_smuggle_a_path(self):
        (self.survey / "Doc" / "sub").mkdir()
        self.tools.rename_file("Doc/note.txt", "sub/../../escape.txt",
                               confirm=lambda _: "yes")
        # Path().name strips the directory part, so the file stays in Doc
        self.assertTrue((self.survey / "Doc" / "escape.txt").exists()
                        or (self.survey / "Doc" / "note.txt").exists())
        self.assertFalse((self.survey / "escape.txt").exists())


class TestUnfileWiring(unittest.TestCase):
    def test_misnamed_nested_docs_are_unfiled_before_doc_review(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            container = Path(tmp) / "SCN_2024_LFS"
            shutil.copytree(FIXTURE_SURVEY, container / "SCN_2024_LFS_V01_M")
            (container / "SCN_2024_LFS_V01_M_V01_A_GLD").mkdir()
            doc = container / "SCN_2024_LFS_V01_M" / "Doc"
            q = doc / "Questionnaires"
            q.mkdir(parents=True)
            (q / "SCN_2024_LFS_Q-Main.pdf").write_bytes(b"%PDF filed correctly")
            (q / "final questionnaire.pdf").write_bytes(b"%PDF mis-named")
            env = dict(os.environ, WB_TEAM_NAME="gld-test")
            result = subprocess.run(
                [sys.executable,
                 str(Path(__file__).resolve().parents[1] / "run_readiness.py"),
                 str(container), "--docs-live", "--no-chat"],
                capture_output=True, text=True, env=env,
            )
            # the mis-named file was pulled out; the aligned one stayed
            self.assertTrue((doc / "final questionnaire.pdf").exists(),
                            result.stdout + result.stderr)
            self.assertTrue((q / "SCN_2024_LFS_Q-Main.pdf").exists())
            out_root = (container / "SCN_2024_LFS_V01_M_V01_A_GLD" / "Work"
                        / "harmonization-readiness")
            record = json.loads(
                (out_root / "docreview" / "unfiled_documents.json").read_text())
            self.assertEqual(record["moved"],
                             [{"from": "Doc/Questionnaires/final questionnaire.pdf",
                               "to": "final questionnaire.pdf"}])
            self.assertIn("unfile mis-named documents", result.stdout)
            # doc-review itself then fails on this machine (no itsai), which
            # the pipeline reports without dying
            self.assertEqual(result.returncode, 0, result.stdout)


class TestConvertGate(unittest.TestCase):
    def test_convert_shows_the_plan_but_needs_a_typed_yes(self):
        with tempfile.TemporaryDirectory() as tmp:
            container = Path(tmp) / "SCN_2024_LFS"
            shutil.copytree(
                Path(FIXTURE_SURVEY).parents[1] / "S2_convert_needed"
                / "SCN_2024_LFS_V01_M",
                container / "SCN_2024_LFS_V01_M")
            (container / "SCN_2024_LFS_V01_M_V01_A_GLD").mkdir()
            stata = container / "SCN_2024_LFS_V01_M" / "Data" / "Stata"
            before = sorted(p.name for p in stata.iterdir()) if stata.is_dir() else []
            result = subprocess.run(
                [sys.executable,
                 str(Path(__file__).resolve().parents[1] / "run_readiness.py"),
                 str(container), "--convert", "--no-chat"],
                capture_output=True, text=True, input="no\n",
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("conversion plan (dry run)", result.stdout)
            self.assertIn("would convert", result.stdout)
            self.assertIn("conversion skipped: not confirmed", result.stdout)
            after = sorted(p.name for p in stata.iterdir()) if stata.is_dir() else []
            self.assertEqual(before, after)  # nothing was written


class TestDependencyPreflight(unittest.TestCase):
    def test_mapping_matches_requirements_txt(self):
        import run_readiness
        req = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text()
        pinned = {line.split()[0] for line in req.splitlines()
                  if line.strip() and not line.startswith("#")}
        self.assertEqual(set(run_readiness.REQUIRED_PACKAGES.values()), pinned)

    def test_nothing_happens_when_everything_is_present(self):
        import run_readiness
        calls = []
        original = subprocess.run
        try:
            subprocess.run = lambda *a, **k: calls.append(a)
            run_readiness.ensure_dependencies()
        finally:
            subprocess.run = original
        self.assertEqual(calls, [])

    def test_no_install_fails_loudly_when_something_is_missing(self):
        import run_readiness
        old = dict(run_readiness.REQUIRED_PACKAGES)
        try:
            run_readiness.REQUIRED_PACKAGES["definitely_not_a_module_xyz"] = "nope-pkg"
            with self.assertRaises(SystemExit) as caught:
                run_readiness.ensure_dependencies(auto_install=False)
            self.assertIn("nope-pkg", str(caught.exception))
        finally:
            run_readiness.REQUIRED_PACKAGES.clear()
            run_readiness.REQUIRED_PACKAGES.update(old)


class TestGldPackInChat(unittest.TestCase):
    def test_pack_mounts_with_the_survey_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            # The shape run_readiness.py passes: the container, not the _M folder.
            container = Path(tmp) / "GEO_2024_LFS"
            raw = container / "GEO_2024_LFS_V01_M"
            (raw / "Data" / "Stata").mkdir(parents=True)
            (raw / "Data" / "Stata" / "a.csv").write_text("id\n1\n")
            (container / "GEO_2024_LFS_V01_M_V01_A_GLD" / "Programs").mkdir(parents=True)
            meta = Path(tmp) / "metadata"; meta.mkdir()
            tools, dispatch = rc.build_tools(meta, None, survey_root=container)
            names = {t["name"] for t in tools}
            self.assertIn("analyze_gld_classification", names)
            self.assertIn("run_gld_audit", names)
            out = json.loads(dispatch("run_gld_audit", {"root": "."}))
            self.assertTrue(out["ok"])
            self.assertEqual(out["surveys_scanned"], 1)
            # paths are relative to the container the pack was bound to
            self.assertTrue(all(i["path"].startswith("GEO_2024_LFS_V01_M")
                                for i in out["issues"]), out["issues"])
            # survey tools still dispatch alongside the pack
            self.assertIn("a.csv", dispatch(
                "list_files", {"subfolder": "GEO_2024_LFS_V01_M/Data/Stata"}))

    def test_a_broken_pack_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = make_survey(Path(tmp))
            meta = Path(tmp) / "metadata"; meta.mkdir()
            saved = sys.modules.get("packs")
            sys.modules["packs"] = None  # makes `import packs` raise ImportError
            try:
                with self.assertRaises(ImportError):
                    rc.build_tools(meta, None, survey_root=survey)
            finally:
                if saved is None:
                    sys.modules.pop("packs", None)
                else:
                    sys.modules["packs"] = saved

    def test_an_absent_tools_folder_is_said_out_loud(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = make_survey(Path(tmp))
            meta = Path(tmp) / "metadata"; meta.mkdir()
            buffer = io.StringIO()
            with mock.patch.object(rc, "TOOLS_DIR", Path(tmp) / "nowhere"), \
                    contextlib.redirect_stdout(buffer):
                tools, dispatch = rc.build_tools(meta, None, survey_root=survey)
            names = {t["name"] for t in tools}
            self.assertNotIn("run_gld_audit", names)
            self.assertIn("list_files", names)
            self.assertIn("not mounted", buffer.getvalue())

    def test_the_writing_tool_is_mounted_and_needs_a_typed_yes(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = make_survey(Path(tmp))
            meta = Path(tmp) / "metadata"; meta.mkdir()
            tools, dispatch = rc.build_tools(meta, None, survey_root=survey)
            names = {t["name"] for t in tools}
            self.assertIn("convert_nesstar_to_dta", names)
            shown = []
            import ui
            original_panel, original_ask = ui.confirm_panel, ui.ask
            ui.confirm_panel = lambda action, lines: shown.extend(lines)
            ui.ask = lambda prompt: "no"
            try:
                out = json.loads(dispatch(
                    "convert_nesstar_to_dta", {"input_path": "x.Nesstar"}))
            finally:
                ui.confirm_panel, ui.ask = original_panel, original_ask
            self.assertFalse(out["ok"])
            self.assertIn("did not confirm", out["error"])
            # the box named the tool and the real argument
            self.assertIn("convert_nesstar_to_dta", "\n".join(shown))
            self.assertIn("x.Nesstar", "\n".join(shown))

    def test_the_pack_records_go_to_the_metadata_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            container = Path(tmp) / "GEO_2024_LFS"
            raw = container / "GEO_2024_LFS_V01_M"
            (raw / "Data" / "Original").mkdir(parents=True)
            (container / "GEO_2024_LFS_V01_M_V01_A_GLD").mkdir(parents=True)
            meta = Path(tmp) / "metadata"; meta.mkdir()
            tools, dispatch = rc.build_tools(meta, None, survey_root=container)

            self.assertIn("convert_nesstar_to_dta",
                          {tool["name"] for tool in tools})
            # the model cannot name the records folder: it is bound at mount
            schema = next(tool for tool in tools
                          if tool["name"] == "convert_nesstar_to_dta")
            self.assertNotIn("metadata_dir", schema["input_schema"]["properties"])
            # and in the chat it is gated: with no keyboard to ask, the
            # registry refuses instead of converting
            out = json.loads(dispatch("convert_nesstar_to_dta",
                                      {"input_path": "nope.Nesstar"}))
            self.assertFalse(out["ok"])
            self.assertIn("nothing ran", out["error"])

    def test_the_conversion_report_is_a_report_the_chat_may_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = Path(tmp) / "metadata"; meta.mkdir()
            (meta / "nesstar_conversion.md").write_text(
                "# Nesstar conversion\n\n- Datasets converted: `2`\n")
            _, dispatch = rc.build_tools(meta, None)

            out = dispatch("read_report", {"name": "nesstar_conversion.md"})

            self.assertIn("Datasets converted", out)

    def test_no_survey_root_means_no_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = Path(tmp) / "metadata"; meta.mkdir()
            tools, dispatch = rc.build_tools(meta, None)
            self.assertNotIn("run_gld_audit", {t["name"] for t in tools})
            self.assertIn("unknown tool", dispatch("run_gld_audit", {}))
