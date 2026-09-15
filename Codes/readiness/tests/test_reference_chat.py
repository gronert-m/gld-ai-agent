"""Adjacent-year evidence through the real chat dispatch, with no model calls."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import readiness_chat as chat
import run_harmonization_prep as prep
import run_readiness as readiness
from survey_tools import SurveyTools


def snapshot(root):
    return {path.relative_to(root).as_posix():
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            for path in root.rglob("*")}


class TestReferenceChat(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.country = Path(self.tmp.name) / "GEO"
        self.surveys = {}
        for year in (2022, 2023, 2024):
            survey = self.country / f"GEO_{year}_LFS"
            program = survey / f"GEO_{year}_LFS_V01_M_V01_A_GLD" / "Programs"
            program.mkdir(parents=True)
            (program / "harmonization.do").write_text(
                f"* {year} education mapping\ngenerate educat7 = education\n")
            raw = survey / f"GEO_{year}_LFS_V01_M"
            (raw / "Data" / "Stata").mkdir(parents=True)
            (raw / "Doc").mkdir()
            (raw / "Doc" / "questionnaire.txt").write_text(
                f"Survey {year}\nEducation question: highest completed level.\n")
            self.surveys[year] = survey
        self.current = self.surveys[2023]
        self.metadata = self.current / "Work" / "harmonization-readiness" / "metadata"
        self.metadata.mkdir(parents=True)
        self.schemas, self.dispatch = chat.build_tools(self.metadata, None, survey_root=self.current)

    def discover(self):
        result = json.loads(self.dispatch("find_related_surveys", {}))
        self.assertEqual([2022, 2024], [row["year"] for row in result["surveys"]])
        return {row["year"]: row["reference"] for row in result["surveys"]}

    def test_discover_list_and_read_preserve_all_files_and_cite_the_year(self):
        before = snapshot(self.country)
        reference = self.discover()[2022]
        listing = json.loads(self.dispatch("list_reference_files", {"reference": reference}))
        self.assertTrue(listing["read_only"])
        self.assertTrue(any(row["path"].endswith("Programs") for row in listing["entries"]))
        path = "GEO_2022_LFS_V01_M_V01_A_GLD/Programs/harmonization.do"
        with mock.patch("subprocess.run", side_effect=AssertionError("reference code must not run")):
            result = json.loads(self.dispatch("read_reference_file", {
                "reference": reference, "path": path, "query": "educat7"}))
        self.assertEqual(2022, result["source"]["year"])
        self.assertEqual(path, result["source"]["file"])
        self.assertEqual(2, result["content"]["items"][0]["line"])
        self.assertIn("generate educat7", json.dumps(result))
        self.assertEqual(before, snapshot(self.country))

    def test_profile_returns_labels_without_observation_values(self):
        import pandas as pd
        import pyreadstat

        dataset = self.surveys[2022] / "GEO_2022_LFS_V01_M/Data/Stata/person.dta"
        pyreadstat.write_dta(pd.DataFrame({"educ": [1, 2], "secret": [987654, 987655]}),
                            str(dataset), column_labels={"educ": "Highest completed education"},
                            variable_value_labels={"educ": {1: "Primary", 2: "Secondary"}})
        before = snapshot(self.country)
        reference = self.discover()[2022]
        result = json.loads(self.dispatch("profile_reference_dataset", {
            "reference": reference, "path": "GEO_2022_LFS_V01_M/Data/Stata/person.dta",
            "query": "education"}))
        self.assertEqual(2022, result["source"]["year"])
        variables = result["content"]["variables"]
        self.assertEqual(["educ"], [row["name"] for row in variables])
        self.assertIn("Primary", json.dumps(variables))
        self.assertNotIn("987654", json.dumps(result))
        self.assertEqual(before, snapshot(self.country))

    def test_reference_access_never_expands_current_survey_writes(self):
        tools = SurveyTools(self.current, metadata_dir=self.metadata,
                            reference_root=self.country)
        tools.find_related_surveys()
        source = self.surveys[2022] / "GEO_2022_LFS_V01_M/Doc/questionnaire.txt"
        before = snapshot(self.country)
        confirm = mock.Mock(side_effect=AssertionError("must reject before asking"))
        with self.assertRaises(PermissionError):
            tools.move_file(str(source), "copied.txt", confirm=confirm)
        confirm.assert_not_called()
        self.assertEqual(self.current.resolve(), tools.root)
        self.assertEqual(before, snapshot(self.country))

    def test_a_flat_reference_listing_can_be_read_to_the_end(self):
        reference = self.discover()[2022]
        doc = self.surveys[2022] / "GEO_2022_LFS_V01_M/Doc"
        for number in range(205):
            (doc / f"file{number:03}.txt").write_text("evidence")
        paths = []
        offset = 0
        for _ in range(10):
            result = json.loads(self.dispatch("list_reference_files", {
                "reference": reference, "subfolder": "GEO_2022_LFS_V01_M/Doc", "offset": offset}))
            paths.extend(row["path"] for row in result["entries"])
            if result["next_offset"] is None:
                break
            self.assertGreater(result["next_offset"], offset)
            offset = result["next_offset"]
        self.assertEqual(206, len(paths))
        self.assertEqual(len(paths), len(set(paths)))
        self.assertTrue(any(path.endswith("file204.txt") for path in paths))

    def test_unknown_and_escaping_references_fail_at_dispatch(self):
        reference = self.discover()[2022]
        for args in ({"reference": "GEO_2021_LFS", "path": "Doc/note.txt"},
                     {"reference": reference, "path": "../GEO_2023_LFS/secret.txt"},
                     {"reference": reference, "path": str(self.current)}):
            with self.subTest(args=args):
                result = self.dispatch("read_reference_file", args)
                self.assertIn("failed:", result)

    def test_schema_and_prompt_expose_read_only_reference_tools(self):
        expected = {"find_related_surveys", "list_reference_files",
                    "read_reference_file", "profile_reference_dataset"}
        self.assertTrue(expected.issubset({tool["name"] for tool in self.schemas}))
        for name in expected:
            self.assertIn(name, chat.SURVEY_ADDENDUM)
        tools, _ = chat.build_tools(None, None)
        self.assertFalse(expected.intersection({tool["name"] for tool in tools}))

    def test_an_explicit_reference_root_is_used_by_dispatch(self):
        archive = Path(self.tmp.name) / "Archive"
        archive.mkdir()
        self.surveys[2022].rename(archive / self.surveys[2022].name)
        _, dispatch = chat.build_tools(self.metadata, None, survey_root=self.current,
                                       reference_root=archive)
        result = json.loads(dispatch("find_related_surveys", {}))
        self.assertEqual([2022], [row["year"] for row in result["surveys"]])
        self.assertEqual(str(archive.resolve()), result["reference_root"])


class TestReferenceLaunch(unittest.TestCase):
    def test_prep_main_forwards_the_root_to_its_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            survey = root / "GEO_2023_LFS"
            survey.mkdir()
            runner = mock.Mock(return_value=mock.Mock(returncode=0))

            def relationship_result(title, command):
                output = Path(command[command.index("--out") + 1])
                (output / "dataset_relationships.json").write_text(
                    json.dumps({"datasets": [], "merge_sets": [], "appends": []}))
                return 0

            with mock.patch.object(prep, "ensure_dependencies"), \
                    mock.patch.object(prep, "build_the_profiles"), \
                    mock.patch.object(prep, "run_step", side_effect=relationship_result), \
                    mock.patch.object(prep, "interpretation_pass"), \
                    mock.patch.object(prep, "verify_assembly_pass"), \
                    mock.patch.object(prep, "detect_model_backend", return_value=None), \
                    mock.patch.object(prep.subprocess, "run", runner), \
                    contextlib.redirect_stdout(io.StringIO()):
                code = prep.main([str(survey), "--reference-root", str(root),
                                  "--force", "--no-labels", "--no-interpret", "--no-install"])
            self.assertEqual(0, code)
            command = runner.call_args.args[0]
            self.assertEqual(str(survey), command[command.index("--survey") + 1])
            self.assertEqual(str(root), command[command.index("--reference-root") + 1])

    def test_standalone_chat_requires_an_active_survey_for_references(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(sys, "argv", ["readiness_chat.py", "--data", tmp,
                                                "--reference-root", tmp]), \
                contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit) as stopped:
            chat.main()
        self.assertEqual(2, stopped.exception.code)

    def test_prep_and_doc_review_forward_an_optional_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for reference_root in (None, root / "Country Archive"):
                commands = [
                    prep.build_chat_command(root, root / "no_docs", root, "anthropic",
                                            reference_root=reference_root),
                    readiness.doc_review_command(root, root, root, root / "config.yml",
                                                  reference_root=reference_root),
                ]
                for command in commands:
                    if reference_root is None:
                        self.assertNotIn("--reference-root", command)
                    else:
                        self.assertEqual(str(reference_root),
                                         command[command.index("--reference-root") + 1])

    def test_readiness_final_chat_keeps_the_selected_survey_and_reference_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            survey = root / "GEO_2023_LFS"
            survey.mkdir()
            runner = mock.Mock(return_value=mock.Mock(returncode=0))
            argv = ["run_readiness.py", str(survey), "--reference-root", str(root),
                    "--no-docs", "--no-convert", "--no-install"]
            with mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(readiness, "ensure_dependencies"), \
                    mock.patch.object(readiness, "run_step", return_value=0), \
                    mock.patch.object(readiness, "detect_model_backend", return_value=None), \
                    mock.patch.object(readiness.subprocess, "run", runner), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    self.assertRaises(SystemExit) as stopped:
                readiness.main()
            self.assertEqual(0, stopped.exception.code)
            command = runner.call_args.args[0]
            self.assertEqual(str(survey.resolve()), command[command.index("--survey") + 1])
            self.assertEqual(str(root.resolve()), command[command.index("--reference-root") + 1])

    def test_missing_reference_root_fails_before_prep_runs(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(prep, "ensure_dependencies") as dependencies, \
                contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit) as stopped:
            prep.main([tmp, "--reference-root", str(Path(tmp) / "missing")])
        self.assertEqual(2, stopped.exception.code)
        dependencies.assert_not_called()
