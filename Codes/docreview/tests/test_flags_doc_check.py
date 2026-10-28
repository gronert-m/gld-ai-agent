#!/usr/bin/env python3
"""Tests for the flags of the doc check (check audit, 2026-10-27).

The owner, 2026-10-26: "checks flag, never block". Five findings of the
doc check stopped the filing of every document, or held the state in
REVIEW, and protected nothing beyond one file:

  * a document that states another year than the survey folder;
  * a missing provenance ReadMe;
  * a proposed name that another file has;
  * one model answer that fails the schema;
  * folders outside the GLD structure and an unread Doc subfolder.

Each is a flag now, or holds only its own file. The other documents are
filed, and no file is overwritten. Each rule is tested in both directions.
The doc check runs for real in fixture mode with canned answers, so no
model is called. The survey ZZD_2025_LFS, its files and its answers are
invented.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _support  # noqa: F401 - puts the module folder on the path

from contracts import load_contracts  # noqa: E402

MODULE = Path(__file__).resolve().parents[1]
FIXTURE_DOC = MODULE / "fixtures" / "GEO_2024_LFS_V01_M" / "Doc"
SID = "ZZD_2025_LFS"
README = "Where is this data from - ReadMe.txt"
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "NO_COLOR": "1",
       "HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9"}
REPORT = "GEO_2024_LFS_annual_report_2024.pdf"
CODES = "GEO_2024_LFS_occupation_codes.pdf"


def answer(name: str, type_code: str, descriptor: str | None = "Main",
           certainty: str = "sure", **extra) -> dict:
    """One canned classifier answer. Invented, no model."""
    return {"current_file_name": name, "readability_status": "machine_readable",
            "survey_identifier_determined": True, "survey_identifier": SID,
            "type_code": type_code, "destination": "Technical",
            "descriptor": descriptor, "certainty": certainty,
            "evidence": [{"decision": "type_code", "location": "page 1",
                          "finding": "invented fixture answer"}], **extra}


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.doc = self.tmp / SID / f"{SID}_V01_M" / "Doc"
        (self.doc / "Questionnaires").mkdir(parents=True)
        (self.doc / "Technical").mkdir()
        self.out = self.tmp / "out"
        self.meta = self.tmp / "meta"
        self.meta.mkdir()

    def readme(self) -> None:
        (self.doc / "Technical" / README).write_text("invented provenance\n",
                                                     encoding="utf-8")

    def put(self, name: str, source: str, folder: Path | None = None) -> Path:
        target = (folder or self.doc) / name
        shutil.copyfile(FIXTURE_DOC / source, target)
        return target

    def run_check(self, responses: dict) -> tuple[dict, dict, dict]:
        """(the saved screen, the last doc run entry, the proposed actions)."""
        path = self.tmp / "responses.json"
        path.write_text(json.dumps(responses), encoding="utf-8")
        done = subprocess.run(
            [sys.executable, str(MODULE / "run_full.py"),
             "--doc-dir", str(self.doc), "--responses", str(path),
             "--out", str(self.out), "--metadata-dir", str(self.meta),
             "--no-ask", "--run-id", "T1"],
            capture_output=True, text=True, env=ENV, timeout=300)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        screen = json.loads((self.out / "doc_check_screen.json").read_text())
        entries = [json.loads(line) for line in
                   (self.meta / "doc_log.jsonl").read_text().splitlines()
                   if line.strip()]
        entry = [item for item in entries if item.get("kind") == "run"][-1]
        actions = json.loads((self.out / "proposed_actions.json").read_text())
        return screen, entry, actions

    @staticmethod
    def actions_of(screen: dict) -> dict:
        return {row["file"]: row["action"] for row in screen["rows"]}

    @staticmethod
    def renamed(actions: dict) -> list[str]:
        return sorted(step["file"] for step in actions["actions"]
                      if step["kind"] == "rename")


class TestTheContract(unittest.TestCase):

    def test_the_actions_of_the_codes(self):
        contracts = load_contracts()
        for code, action in (
                ("document_year_mismatch", "flag"),
                ("readme_missing", "flag"),
                ("schema_validation_failed", "route_to_human_review"),
                ("duplicate_proposed_filename", "route_to_human_review"),
                ("target_filename_exists", "route_to_human_review"),
                # The guards stay: the protected ReadMe is never renamed.
                ("readme_would_be_renamed", "block_batch"),
                ("master_harmonized_conflict", "block_batch")):
            with self.subTest(code=code):
                self.assertEqual(action, contracts.blocking_action(code))


class TestAYearMismatchIsAFlag(Case):

    def test_the_document_is_filed_under_the_folder_year(self):
        self.readme()
        self.put("ar.pdf", REPORT)
        screen, entry, actions = self.run_check(
            {"ar.pdf": answer("ar.pdf", "annual_report",
                              document_year_stated=2019)})
        self.assertEqual("PROCEED", screen["state"])
        self.assertEqual({"ar.pdf": "AF"}, self.actions_of(screen))
        self.assertEqual(["ar.pdf"], self.renamed(actions))
        self.assertEqual(["ar.pdf: the document says 2019 and the survey "
                          "folder says 2025. It is filed under the year of "
                          "the survey folder."], screen["flags"])
        self.assertIn("document_year_mismatch", entry["flag_codes"])
        self.assertEqual(screen["flags"], entry["flags"])

    def test_a_document_of_the_folder_year_has_no_flag(self):
        self.readme()
        self.put("ar.pdf", REPORT)
        screen, entry, _ = self.run_check(
            {"ar.pdf": answer("ar.pdf", "annual_report",
                              document_year_stated=2025)})
        self.assertEqual("PROCEED", screen["state"])
        self.assertEqual([], screen["flags"])
        self.assertNotIn("flags", entry)


class TestAMissingReadmeIsAFlag(Case):

    def test_the_other_documents_are_filed(self):
        self.put("ar.pdf", REPORT)
        self.put("cb.pdf", CODES)
        screen, entry, actions = self.run_check(
            {"ar.pdf": answer("ar.pdf", "annual_report"),
             "cb.pdf": answer("cb.pdf", "codebook")})
        self.assertEqual("PROCEED", screen["state"])
        self.assertEqual({"ar.pdf": "AF", "cb.pdf": "AF"},
                         self.actions_of(screen))
        self.assertEqual(["ar.pdf", "cb.pdf"], self.renamed(actions))
        self.assertIn("readme_missing", screen["flag_codes"])
        self.assertIn("readme_missing", entry["flag_codes"])
        self.assertTrue(any(flag.startswith("The provenance ReadMe is "
                                            "missing.")
                            for flag in screen["flags"]), screen["flags"])

    def test_a_readme_in_place_has_no_flag(self):
        self.readme()
        self.put("ar.pdf", REPORT)
        screen, _, _ = self.run_check(
            {"ar.pdf": answer("ar.pdf", "annual_report")})
        self.assertNotIn("readme_missing", screen["flag_codes"])


class TestATakenNameHoldsOnlyItsFile(Case):

    def test_only_the_file_that_collides_waits(self):
        self.readme()
        existing = self.put(f"{SID}_Codebook-Main.pdf", CODES,
                            folder=self.doc / "Technical")
        before = existing.read_bytes()
        self.put("ar.pdf", REPORT)
        self.put("dup.pdf", "GEO_2024_LFS_household_questionnaire.pdf")
        screen, entry, actions = self.run_check(
            {"ar.pdf": answer("ar.pdf", "annual_report"),
             "dup.pdf": answer("dup.pdf", "codebook")})
        self.assertEqual("REVIEW", screen["state"])
        self.assertEqual({"ar.pdf": "AF", "dup.pdf": "HR"},
                         self.actions_of(screen))
        self.assertEqual(["ar.pdf"], self.renamed(actions))
        self.assertIn("proposed_name_taken", entry["flag_codes"])
        # The file that is there keeps its bytes.
        self.assertEqual(before, existing.read_bytes())


class TestASchemaFailureHoldsOnlyItsFile(Case):

    def test_only_the_file_with_the_bad_answer_waits(self):
        self.readme()
        self.put("a.pdf", REPORT)
        self.put("cb.pdf", CODES)
        screen, _, actions = self.run_check(
            {"a.pdf": answer("a.pdf", "annual_report", certainty="maybe"),
             "cb.pdf": answer("cb.pdf", "codebook")})
        self.assertEqual("REVIEW", screen["state"])
        self.assertEqual(["1 file(s) need a person"], screen["reasons"])
        self.assertEqual({"a.pdf": "HR", "cb.pdf": "AF"},
                         self.actions_of(screen))
        self.assertEqual(["cb.pdf"], self.renamed(actions))


class TestTheFolderFindingsAreFlags(Case):

    def test_an_unread_doc_subfolder_is_a_flag(self):
        self.readme()
        self.put("cb.pdf", CODES)
        (self.doc / "Reports").mkdir()
        self.put("report.pdf", REPORT, folder=self.doc / "Reports")
        screen, entry, _ = self.run_check(
            {"cb.pdf": answer("cb.pdf", "codebook")})
        self.assertEqual("PROCEED", screen["state"])
        self.assertEqual([], screen["reasons"])
        self.assertEqual(["1 Doc subfolder(s) were not read: Doc/Reports. "
                          "Move their files to the top of Doc, so that "
                          "doc-review reads them."], screen["flags"])
        self.assertIn("subfolders_not_read", entry["flag_codes"])

    def test_a_file_for_a_person_still_gives_review(self):
        self.readme()
        self.put("notes.pdf", REPORT)
        screen, _, _ = self.run_check(
            {"notes.pdf": answer("notes.pdf", "unknown", descriptor=None,
                                 certainty="review")})
        self.assertEqual("REVIEW", screen["state"])
        self.assertEqual(["1 file(s) need a person"], screen["reasons"])


if __name__ == "__main__":
    unittest.main()
