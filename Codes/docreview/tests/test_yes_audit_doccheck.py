#!/usr/bin/env python3
"""Tests for the run-log record of an archive step in execute_plan.

The contract under test: a yes on an archive step has no consent twin
in the log, so the step itself must leave the record. When the act-time
pre-check fails, execute_plan writes exactly one not_archived entry
with the outcome, the file, and the reason. When the step succeeds, it
writes exactly one archived entry, plus one folder_created entry when
the move itself creates the archive (finding C12). When to_archive
itself fails, the log holds one not_archived entry, never two.

CHANGED (2026-10-06, archive rule): the archive was Doc/Archive, and every
"to" and "path" said Doc/Archive. The owner, 2026-10-04: "It should not
create the Archive in Data or Doc top folders", and the owner chose
"Doc/Technical/Archive" for a document whose folder is not known. These
steps name no subfolder, so the archive is Doc/Technical/Archive and the
records say so.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import doc_check  # noqa: E402
import runlog  # noqa: E402


class YesAuditCase(unittest.TestCase):
    """One temp survey folder and one real RunLog per test."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.doc = self.tmp / "GEO_2024_LFS_V01_M" / "Doc"
        self.doc.mkdir(parents=True)
        self.archive = self.doc / "Technical" / doc_check.ARCHIVE_DIRNAME
        self.shown = f"Doc/Technical/{doc_check.ARCHIVE_DIRNAME}"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_one(self, step):
        """Run a one-step plan against a fresh log. Returns both results."""
        log = runlog.RunLog(self.tmp / "out", "doc", "GEO_2024_LFS")
        outcome = doc_check.execute_plan([step], self.doc, log)
        return outcome, log.entries()

    def assert_one_not_archived(self, outcome, entries, file_name, why_part):
        """The failure left exactly one not_archived entry, and no other."""
        self.assertEqual(1, len(outcome["failed"]))
        self.assertIn(why_part, outcome["failed"][0][1])
        self.assertEqual(1, len(entries))
        entry = entries[0]
        self.assertEqual("not_archived", entry["kind"])
        self.assertEqual("failed", entry["outcome"])
        self.assertEqual("person", entry["actor"])
        self.assertEqual(file_name, entry["file"])
        self.assertEqual(self.shown, entry["to"])
        self.assertIn(why_part, entry["why"])


class TestPreCheckFailuresAreLogged(YesAuditCase):
    """Each act-time pre-check failure writes one not_archived entry."""

    def test_a_bad_name_shape_on_archive_duplicate_is_logged(self):
        step = {"kind": "archive_duplicate", "file": "sub/copy.pdf",
                "duplicate_of": "original.pdf", "sentence": "x"}
        outcome, entries = self.run_one(step)
        self.assert_one_not_archived(outcome, entries, "sub/copy.pdf",
                                     "does not name a plain file")

    def test_a_missing_keep_on_archive_duplicate_is_logged(self):
        (self.doc / "copy.pdf").write_bytes(b"%PDF-1.4 twin")
        step = {"kind": "archive_duplicate", "file": "copy.pdf",
                "duplicate_of": "original.pdf", "sentence": "x"}
        outcome, entries = self.run_one(step)
        self.assert_one_not_archived(outcome, entries, "copy.pdf",
                                     "original.pdf is not there any more")
        self.assertTrue((self.doc / "copy.pdf").is_file(), "nothing moved")

    def test_a_missing_duplicate_on_archive_duplicate_is_logged(self):
        (self.doc / "original.pdf").write_bytes(b"%PDF-1.4 twin")
        step = {"kind": "archive_duplicate", "file": "copy.pdf",
                "duplicate_of": "original.pdf", "sentence": "x"}
        outcome, entries = self.run_one(step)
        self.assert_one_not_archived(outcome, entries, "copy.pdf",
                                     "is not at the top of Doc any more")

    def test_drifted_bytes_on_archive_duplicate_are_logged(self):
        (self.doc / "copy.pdf").write_bytes(b"%PDF-1.4 one thing")
        (self.doc / "original.pdf").write_bytes(b"%PDF-1.4 another thing")
        step = {"kind": "archive_duplicate", "file": "copy.pdf",
                "duplicate_of": "original.pdf", "sentence": "x"}
        outcome, entries = self.run_one(step)
        self.assert_one_not_archived(outcome, entries, "copy.pdf",
                                     "no longer hold the same bytes")
        self.assertTrue((self.doc / "copy.pdf").is_file(), "nothing moved")
        self.assertTrue((self.doc / "original.pdf").is_file())

    def test_a_bad_name_shape_on_archive_file_is_logged(self):
        step = {"kind": "archive_file", "file": "sub/notes.pdf",
                "why": "the year does not match", "sentence": "x"}
        outcome, entries = self.run_one(step)
        self.assert_one_not_archived(outcome, entries, "sub/notes.pdf",
                                     "does not name a plain file")

    def test_a_missing_file_on_archive_file_is_logged(self):
        step = {"kind": "archive_file", "file": "notes.pdf",
                "why": "the year does not match", "sentence": "x"}
        outcome, entries = self.run_one(step)
        self.assert_one_not_archived(outcome, entries, "notes.pdf",
                                     "is not at the top of Doc any more")


class TestSuccessStillWritesOneEntry(YesAuditCase):
    """The success path writes exactly one archived entry for the move.

    ASSERTIONS CHANGED (finding C12). to_archive now records
    folder_created when the move itself creates Doc/Archive, the same
    row every other folder-creating path writes. These two tests run
    with no archive folder, so the log now holds exactly two entries:
    folder_created, then archived. The archived entry itself is pinned
    as before. test_conversion_fixes.py pins the other direction: a
    folder that already exists adds no folder_created row.
    """

    def test_a_good_archive_duplicate_logs_one_archived_entry(self):
        (self.doc / "copy.pdf").write_bytes(b"%PDF-1.4 twin")
        (self.doc / "original.pdf").write_bytes(b"%PDF-1.4 twin")
        step = {"kind": "archive_duplicate", "file": "copy.pdf",
                "duplicate_of": "original.pdf", "sentence": "x"}
        outcome, entries = self.run_one(step)
        self.assertEqual([], outcome["failed"])
        self.assertEqual(["copy.pdf"], outcome["archived"])
        self.assertEqual(2, len(entries))
        folder, entry = entries
        self.assertEqual("folder_created", folder["kind"])
        self.assertEqual(self.shown, folder["path"])
        self.assertEqual("person", folder["actor"])
        self.assertEqual("archived", entry["kind"])
        self.assertEqual("person", entry["actor"])
        self.assertEqual("copy.pdf", entry["file"])
        self.assertNotIn("outcome", entry, "a done entry carries no outcome")
        self.assertTrue((self.archive / "copy.pdf").is_file())

    def test_a_good_archive_file_logs_one_archived_entry(self):
        (self.doc / "notes.pdf").write_bytes(b"%PDF-1.4 old year")
        step = {"kind": "archive_file", "file": "notes.pdf",
                "why": "the year does not match", "sentence": "x"}
        outcome, entries = self.run_one(step)
        self.assertEqual([], outcome["failed"])
        self.assertEqual(["notes.pdf"], outcome["archived"])
        self.assertEqual(2, len(entries))
        folder, entry = entries
        self.assertEqual("folder_created", folder["kind"])
        self.assertEqual(self.shown, folder["path"])
        self.assertEqual("archived", entry["kind"])
        self.assertEqual("person", entry["actor"])
        self.assertEqual("notes.pdf", entry["file"])
        self.assertTrue((self.archive / "notes.pdf").is_file())


class TestNoDoubleEntryFromToArchive(YesAuditCase):
    """A failure inside to_archive still writes one entry, never two."""

    def test_a_taken_archive_name_logs_exactly_one_not_archived(self):
        # CHANGED (2026-10-07, archive rule): a taken name made to_archive
        # fail. A taken name now gets a number, so an invented error of the
        # move makes it fail. The entry count is the point of this test.
        (self.doc / "copy.pdf").write_bytes(b"%PDF-1.4 twin")
        (self.doc / "original.pdf").write_bytes(b"%PDF-1.4 twin")
        self.archive.mkdir(parents=True)
        (self.archive / "copy.pdf").write_bytes(b"already there")
        step = {"kind": "archive_duplicate", "file": "copy.pdf",
                "duplicate_of": "original.pdf", "sentence": "x"}
        with mock.patch.object(doc_check, "_replace_with_retry",
                               side_effect=OSError("an invented lock")):
            outcome, entries = self.run_one(step)
        self.assert_one_not_archived(outcome, entries, "copy.pdf",
                                     "an invented lock")
        self.assertEqual(b"already there",
                         (self.archive / "copy.pdf").read_bytes(),
                         "nothing is ever overwritten")
        self.assertTrue((self.doc / "copy.pdf").is_file(), "nothing moved")


class TestATakenNameGetsANumber(YesAuditCase):
    """Added 2026-10-07 (archive rule). The owner chose "Number on a name
    clash": a spare whose name the archive already holds takes the first
    free numbered name, and the older file does not change."""

    def step(self) -> dict:
        (self.doc / "copy.pdf").write_bytes(b"%PDF-1.4 twin")
        (self.doc / "original.pdf").write_bytes(b"%PDF-1.4 twin")
        return {"kind": "archive_duplicate", "file": "copy.pdf",
                "duplicate_of": "original.pdf", "sentence": "x"}

    def test_a_taken_name_moves_as_the_numbered_name(self):
        self.archive.mkdir(parents=True)
        (self.archive / "copy.pdf").write_bytes(b"already there")
        (self.archive / "copy1.pdf").write_bytes(b"also there")
        outcome, entries = self.run_one(self.step())
        self.assertEqual([], outcome["failed"])
        self.assertEqual(["copy.pdf"], outcome["archived"])
        self.assertEqual({"copy.pdf": "copy2.pdf"}, outcome["archived_as"])
        self.assertEqual(b"already there",
                         (self.archive / "copy.pdf").read_bytes())
        self.assertEqual(b"also there",
                         (self.archive / "copy1.pdf").read_bytes())
        self.assertEqual(b"%PDF-1.4 twin",
                         (self.archive / "copy2.pdf").read_bytes())
        self.assertFalse((self.doc / "copy.pdf").exists())
        self.assertEqual(1, len(entries))
        self.assertEqual("archived", entries[0]["kind"])
        self.assertEqual("copy.pdf", entries[0]["file"])
        self.assertEqual("copy2.pdf", entries[0]["as_name"])

    def test_a_final_digit_takes_an_underscore(self):
        """Added 2026-10-07 (archive digit). The owner: "Yes _1.pdf works".
        copy_2023.pdf moves as copy_2023_1.pdf, and the outcome and the
        log entry name that name."""
        (self.doc / "copy_2023.pdf").write_bytes(b"%PDF-1.4 twin")
        (self.doc / "original.pdf").write_bytes(b"%PDF-1.4 twin")
        self.archive.mkdir(parents=True)
        (self.archive / "copy_2023.pdf").write_bytes(b"already there")
        outcome, entries = self.run_one(
            {"kind": "archive_duplicate", "file": "copy_2023.pdf",
             "duplicate_of": "original.pdf", "sentence": "x"})
        self.assertEqual([], outcome["failed"])
        self.assertEqual({"copy_2023.pdf": "copy_2023_1.pdf"},
                         outcome["archived_as"])
        self.assertEqual(b"already there",
                         (self.archive / "copy_2023.pdf").read_bytes())
        self.assertEqual(b"%PDF-1.4 twin",
                         (self.archive / "copy_2023_1.pdf").read_bytes())
        self.assertEqual("copy_2023_1.pdf", entries[0]["as_name"])

    def test_a_free_name_keeps_its_name(self):
        """The other direction: no number and no as_name."""
        self.archive.mkdir(parents=True)
        outcome, entries = self.run_one(self.step())
        self.assertEqual([], outcome["failed"])
        self.assertNotIn("archived_as", outcome)
        self.assertTrue((self.archive / "copy.pdf").is_file())
        self.assertNotIn("as_name", entries[0])


if __name__ == "__main__":
    unittest.main()
