#!/usr/bin/env python3
"""Tests for the name of the Doc archive folder.

The convention names the folder Doc/Archive, with a capital A, the same
as Questionnaires and Technical. Surveys archived before that change hold
a lowercase Doc/archive folder. The contracts under test:

  * archive_dir finds an existing archive folder without regard to case,
    and otherwise gives Doc/Archive.
  * The folder check counts a lowercase folder as the archive. It adds
    one note and never a REVIEW reason.
  * An archive action on a Doc/Technical that holds a lowercase folder
    moves the file into that folder, and no second folder appears.
  * A fresh archive action creates Doc/Technical/Archive.

CHANGED (2026-10-06, archive rule): the actions used Doc/archive and
created Doc/Archive. The owner, 2026-10-04: "It should be permitted to do
that for Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It
should not create the Archive in Data or Doc top folders", and the owner
chose "Doc/Technical/Archive" for a document whose folder is not known. The
action tests run on Doc/Technical/archive and Doc/Technical/Archive. The
folder check still reads an old Doc/archive, so those tests stay.

Windows NTFS and default macOS APFS ignore case. On such a disk a second
folder cannot appear at all, so the tests also spy on the move target.
The spy proves the join uses the existing folder on any disk.
"""
from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import contracts as contracts_mod  # noqa: E402
import doc_check  # noqa: E402
import intake  # noqa: E402
import ui  # noqa: E402

LOWERCASE_NOTE = ("Doc/archive is named in lowercase; the convention is "
                  "Doc/Archive. Rename the folder when convenient.")


def archive_like(doc: Path) -> list[str]:
    """The on-disk names of every child of Doc that reads as archive.

    os.listdir gives the names as the disk stores them, so this sees the
    case even on a disk that ignores case in lookups.
    """
    return sorted(name for name in os.listdir(doc)
                  if name.casefold() == "archive")


def filed_manifest() -> intake.IntakeManifest:
    """A survey with a questionnaire and the ReadMe filed, nothing else."""
    return intake.IntakeManifest(
        survey_id="GEO_2024_LFS", survey_identifier_ok=True,
        folder_context="master", files=[],
        subfolder_files={
            intake.QUESTIONNAIRES: ["GEO_2024_LFS_Q-Main.pdf"],
            intake.TECHNICAL: ["Where is this data from - ReadMe.txt"]},
        readme_present=True)


def fixture_summary() -> dict:
    return {"halted": False, "batch_conditions": [],
            "classifier_mode": "fixture", "attribution": {}}


class ArchiveCase(unittest.TestCase):
    """One master survey folder with both Doc subfolders."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.doc = self.tmp / "GEO_2024_LFS_V01_M" / "Doc"
        (self.doc / "Questionnaires").mkdir(parents=True)
        (self.doc / "Technical").mkdir()
        self.contracts = contracts_mod.load_contracts()
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def make_archive(self, name: str, files: int = 1, under: str = "") -> Path:
        folder = (self.doc / under if under else self.doc) / name
        folder.mkdir()
        for i in range(files):
            (folder / f"old_{i}.pdf").write_bytes(b"%PDF-1.4 superseded")
        return folder

    def screen(self) -> tuple[str, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            state = doc_check.terminal_report(
                filed_manifest(), [], fixture_summary(), self.contracts,
                self.doc, None)
        return state, buf.getvalue()


class TestTheConstant(unittest.TestCase):

    def test_the_folder_name_has_a_capital_a(self):
        self.assertEqual("Archive", doc_check.ARCHIVE_DIRNAME)


class TestArchiveDir(ArchiveCase):
    """(c) The lookup, through a real temp folder."""

    def test_an_existing_lowercase_folder_is_returned(self):
        self.make_archive("archive")
        found = doc_check.archive_dir(self.doc)
        # Path equality compares the strings, so this fails if the helper
        # gives Doc/Archive, even on a disk that ignores case.
        self.assertEqual(self.doc / "archive", found)
        self.assertEqual("archive", found.name)

    def test_with_no_folder_the_result_is_doc_archive(self):
        found = doc_check.archive_dir(self.doc)
        self.assertEqual(self.doc / "Archive", found)
        self.assertEqual([], archive_like(self.doc),
                         "the lookup must not create the folder")

    def test_an_existing_capitalized_folder_is_returned(self):
        self.make_archive("Archive")
        self.assertEqual(self.doc / "Archive",
                         doc_check.archive_dir(self.doc))

    def test_a_missing_doc_folder_gives_doc_archive(self):
        missing = self.tmp / "nowhere" / "Doc"
        self.assertEqual(missing / "Archive", doc_check.archive_dir(missing))


class TestTheFolderCheckReadsALowercaseArchive(ArchiveCase):
    """(a) A lowercase folder is the archive, with a note and no REVIEW."""

    def test_the_report_counts_it_and_adds_the_note(self):
        self.make_archive("archive", files=2)
        report = doc_check.folder_report(self.doc, self.contracts)
        self.assertTrue(report.ok)
        self.assertEqual(2, report.archived_files)
        self.assertEqual([], report.unread_subfolders)
        self.assertEqual([LOWERCASE_NOTE], report.notes)

    def test_the_state_is_not_review_and_the_note_is_on_the_screen(self):
        self.make_archive("archive")
        state, text = self.screen()
        self.assertEqual("PROCEED", state, text)
        self.assertIn(LOWERCASE_NOTE, text)
        self.assertNotIn("Not looked in", text)
        self.assertNotIn("subfolder(s) were not read", text)
        self.assertIn("Doc/Archive holds 1 archived file(s)", text)

    def test_another_stray_folder_is_still_unread(self):
        """The other direction: the case-blind match takes only the
        archive. Any other folder is still unread. CHANGED (2026-10-27,
        check audit): the unread folder held the survey in REVIEW. It is a
        flag now, and the state does not change. The owner: "checks flag,
        never block"."""
        self.make_archive("archive")
        self.make_archive("Old")
        report = doc_check.folder_report(self.doc, self.contracts)
        self.assertEqual([("Old", 1)], report.unread_subfolders)
        self.assertEqual(1, report.archived_files)
        state, text = self.screen()
        self.assertEqual("PROCEED", state)
        self.assertIn("Flag: 1 Doc subfolder(s) were not read: Doc/Old.",
                      text)
        self.assertIn("Not looked in: Doc/Old (1 file(s) inside)", text)
        self.assertNotIn("Not looked in: Doc/archive", text)


class TestTheFolderCheckOnTheConventionName(ArchiveCase):
    """(b) A folder named Archive gets no note."""

    def test_the_report_has_no_note(self):
        self.make_archive("Archive", files=3)
        report = doc_check.folder_report(self.doc, self.contracts)
        self.assertTrue(report.ok)
        self.assertEqual(3, report.archived_files)
        self.assertEqual([], report.unread_subfolders)
        self.assertEqual([], report.notes)

    def test_the_screen_has_no_note_and_proceeds(self):
        self.make_archive("Archive")
        state, text = self.screen()
        self.assertEqual("PROCEED", state, text)
        self.assertNotIn("is named in lowercase", text)
        self.assertNotIn("Rename the folder", text)
        self.assertIn("Doc/Archive holds 1 archived file(s)", text)


class TestActionsUseTheExistingLowercaseFolder(ArchiveCase):
    """(c) An archive action on a Doc with a lowercase folder moves the
    file into it, and no second folder appears."""

    def test_execute_plan_moves_into_the_lowercase_folder(self):
        # CHANGED (2026-10-06, archive rule): the folder was Doc/archive.
        self.make_archive("archive", under="Technical")
        (self.doc / "notes.pdf").write_bytes(b"%PDF-1.4 old year")
        step = {"kind": "archive_file", "file": "notes.pdf",
                "why": "the year does not match", "sentence": "x"}
        targets: list[Path] = []
        real = doc_check._replace_with_retry

        def spy(source, target):
            targets.append(target)
            return real(source, target)

        with mock.patch.object(doc_check, "_replace_with_retry", spy):
            outcome = doc_check.execute_plan([step], self.doc)
        self.assertEqual([], outcome["failed"])
        self.assertEqual(["notes.pdf"], outcome["archived"])
        technical = self.doc / "Technical"
        self.assertEqual([technical / "archive" / "notes.pdf"], targets)
        self.assertEqual(["archive"], archive_like(technical),
                         "a second archive folder appeared")
        self.assertEqual([], archive_like(self.doc))
        self.assertIn("notes.pdf", os.listdir(technical / "archive"))

    def test_archive_originals_moves_into_the_lowercase_folder(self):
        # CHANGED (2026-10-06, archive rule): the folder was Doc/archive.
        self.make_archive("archive", under="Technical")
        original = self.doc / "codes.doc"
        original.write_bytes(b"\xd0\xcf\x11\xe0 old word file")
        targets: list[str] = []
        real = doc_check.shutil.move

        def spy(source, target):
            targets.append(target)
            return real(source, target)

        with mock.patch.object(doc_check.shutil, "move", spy), \
                redirect_stdout(io.StringIO()):
            result = doc_check.archive_originals(
                self.doc, [original], confirm=lambda _: "yes")
        self.assertEqual(["codes.doc"], result["archived"])
        self.assertFalse(result["created"])
        technical = self.doc / "Technical"
        self.assertEqual([str(technical / "archive" / "codes.doc")], targets)
        self.assertEqual(["archive"], archive_like(technical))
        self.assertEqual([], archive_like(self.doc))

    def test_the_stale_check_looks_in_the_lowercase_folder(self):
        # CHANGED (2026-10-06, archive rule): the folder was Doc/archive.
        folder = self.make_archive("archive", under="Technical")
        (folder / "notes.pdf").write_bytes(b"%PDF-1.4 already moved")
        step = {"kind": "archive_file", "file": "notes.pdf"}
        seen: list[Path] = []
        real = doc_check.archive_dir

        def spy(doc_dir):
            found = real(doc_dir)
            seen.append(found)
            return found

        with mock.patch.object(doc_check, "archive_dir", spy):
            why = doc_check.step_stale(step, self.doc)
        self.assertEqual("notes.pdf is already in the archive", why)
        self.assertEqual([self.doc / "Technical" / "archive"], seen)


class TestAFreshArchiveCreatesTheConventionName(ArchiveCase):
    """(d) With no archive folder, the action creates Doc/Technical/Archive.

    CHANGED (2026-10-06, archive rule): the action created Doc/Archive. The
    owner, 2026-10-04: "It should not create the Archive in Data or Doc top
    folders", and the owner chose "Doc/Technical/Archive"."""

    def test_execute_plan_creates_archive(self):
        (self.doc / "notes.pdf").write_bytes(b"%PDF-1.4 old year")
        step = {"kind": "archive_file", "file": "notes.pdf",
                "why": "the year does not match", "sentence": "x"}
        outcome = doc_check.execute_plan([step], self.doc)
        self.assertEqual([], outcome["failed"])
        self.assertEqual(["Archive"], archive_like(self.doc / "Technical"))
        self.assertEqual([], archive_like(self.doc))
        self.assertIn("notes.pdf", os.listdir(self.doc / "Technical" / "Archive"))

    def test_archive_originals_creates_archive(self):
        original = self.doc / "codes.doc"
        original.write_bytes(b"\xd0\xcf\x11\xe0 old word file")
        with redirect_stdout(io.StringIO()):
            result = doc_check.archive_originals(
                self.doc, [original], confirm=lambda _: "yes")
        self.assertTrue(result["created"])
        self.assertEqual(["codes.doc"], result["archived"])
        self.assertEqual(["Archive"], archive_like(self.doc / "Technical"))
        self.assertEqual([], archive_like(self.doc))

    def test_the_new_folder_gets_no_note(self):
        (self.doc / "notes.pdf").write_bytes(b"%PDF-1.4 old year")
        step = {"kind": "archive_file", "file": "notes.pdf",
                "why": "the year does not match", "sentence": "x"}
        doc_check.execute_plan([step], self.doc)
        report = doc_check.folder_report(self.doc, self.contracts)
        self.assertEqual(1, report.archived_files)
        self.assertEqual([], report.notes)


if __name__ == "__main__":
    unittest.main()
