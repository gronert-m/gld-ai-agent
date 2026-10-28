"""Tests for the Doc archive folder name in the chat verbs.

The convention names the folder Archive, with a capital A. A survey can
hold a lowercase archive folder. convert_document and create_folder must
use that folder and never make a second one beside it, and a fresh action
must create the folder with a capital A.

CHANGED (2026-10-06, archive rule): the folder was Doc/Archive. The owner,
2026-10-04: "It should be permitted to do that for Doc/Technical,
Doc/Questionnaire, Data/Original, Data/Stata. It should not create the
Archive in Data or Doc top folders", and the owner chose
"Doc/Technical/Archive" for an original whose folder is not known. The
original of a document at the top of Doc goes to Doc/Technical/Archive, so
the same checks run on Doc/Technical/archive, and create_folder refuses a
new Doc/Archive.

Windows NTFS and default macOS APFS ignore case, so a second folder
cannot appear on those disks at all. The tests therefore also read the
path the verb recorded, which shows the folder it chose on any disk.
Every test runs without a real converter. A stub writes the target file.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import flag_helpers  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402


def stub_convert(source, target, converter):
    """A converter that always succeeds: it writes the target file."""
    target.write_text("a converted copy")
    return ""


@contextlib.contextmanager
def stubbed_converter():
    dc = survey_tools._load_doc_check()
    assert dc is not None, "the docreview half of the repo is missing"
    with mock.patch.object(dc, "converter_for",
                           return_value=("stubconv", None)), \
         mock.patch.object(dc, "convert_one", new=stub_convert):
        yield dc


def archive_like(doc: Path) -> list[str]:
    """The on-disk names of every child of a folder that reads as archive."""
    if not doc.is_dir():
        return []
    return sorted(name for name in os.listdir(doc)
                  if name.casefold() == "archive")


class ArchiveChatCase(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.root = base / "GEO_2024_LFS_V01_M"
        self.doc = self.root / "Doc"
        self.doc.mkdir(parents=True)
        self.meta = base / "meta"
        self.meta.mkdir()
        self.source = self.doc / "report.rtf"
        self.source.write_text(r"{\rtf1\ansi A labour force report.}")
        self.tools = SurveyTools(self.root, metadata_dir=self.meta)

    def changes(self) -> list[dict]:
        path = self.meta / survey_tools.CHANGES_FILENAME
        if not path.exists():
            return []
        return json.loads(path.read_text())["changes"]

    def archived_to(self) -> str:
        return next(c["to"] for c in self.changes()
                    if c["action"] == "archive original")


class TestConvertDocumentUsesTheLowercaseFolder(ArchiveChatCase):
    """(c) A Doc/Technical that already holds a lowercase archive folder.

    CHANGED (2026-10-06, archive rule): the folder was Doc/archive. The
    owner chose "Doc/Technical/Archive" for an original whose folder is not
    known."""

    def setUp(self) -> None:
        super().setUp()
        (self.doc / "Technical" / "archive").mkdir(parents=True)

    def test_the_original_moves_into_the_lowercase_folder(self) -> None:
        with stubbed_converter():
            out = self.tools.convert_document("Doc/report.rtf",
                                              confirm=lambda _: "yes")
        self.assertIn("converted", out)
        self.assertEqual("Doc/Technical/archive/report.rtf",
                         self.archived_to().replace("\\", "/"))
        self.assertEqual(["archive"], archive_like(self.doc / "Technical"),
                         "a second archive folder appeared")
        self.assertEqual([], archive_like(self.doc))
        self.assertIn("report.rtf",
                      os.listdir(self.doc / "Technical" / "archive"))

    def test_a_taken_name_in_the_lowercase_folder_gets_a_number(self) -> None:
        # CHANGED (2026-10-06, archive rule): the taken name was in
        # Doc/archive. The owner chose "Doc/Technical/Archive".
        # CHANGED (2026-10-07, archive rule): the taken name was refused
        # before the question. The owner chose "Number on a name clash", so
        # the original takes report1.rtf in the same lowercase folder. The
        # older file does not change.
        (self.doc / "Technical" / "archive" / "report.rtf").write_text(
            "an older one")
        asked: list[str] = []

        def yes(prompt: str) -> str:
            asked.append(prompt)
            return "yes"

        with stubbed_converter():
            out = self.tools.convert_document("Doc/report.rtf", confirm=yes)
        self.assertIn("converted", out)
        self.assertIn("Doc/Technical/archive/report1.rtf", out)
        self.assertEqual(1, len(asked))
        self.assertEqual("an older one",
                         (self.doc / "Technical" / "archive"
                          / "report.rtf").read_text())
        self.assertTrue((self.doc / "Technical" / "archive"
                         / "report1.rtf").is_file())
        self.assertEqual(["archive"], archive_like(self.doc / "Technical"),
                         "a second archive folder appeared")


class TestConvertDocumentCreatesArchive(ArchiveChatCase):
    """(d) With no archive folder, the verb creates Doc/Technical/Archive.

    CHANGED (2026-10-06, archive rule): the verb created Doc/Archive. The
    owner, 2026-10-04: "It should not create the Archive in Data or Doc top
    folders", and the owner chose "Doc/Technical/Archive"."""

    def test_a_fresh_conversion_creates_archive(self) -> None:
        with stubbed_converter():
            out = self.tools.convert_document("Doc/report.rtf",
                                              confirm=lambda _: "yes")
        self.assertIn("converted", out)
        self.assertIn("Doc/Technical/Archive/report.rtf", out)
        self.assertEqual(["Archive"], archive_like(self.doc / "Technical"))
        self.assertEqual([], archive_like(self.doc))
        self.assertEqual("Doc/Technical/Archive/report.rtf",
                         self.archived_to().replace("\\", "/"))


class TestCreateFolderAndTheArchive(ArchiveChatCase):
    """create_folder must not make Doc/Archive beside a lowercase one."""

    def test_an_existing_lowercase_folder_answers(self) -> None:
        (self.doc / "archive").mkdir()
        asked: list[str] = []

        def yes(prompt: str) -> str:
            asked.append(prompt)
            return "yes"

        out = self.tools.create_folder("Doc/Archive", confirm=yes)
        self.assertIn("already exists", out)
        # The answer names the folder on disk, which proves the lookup
        # ran even on a disk that ignores case.
        self.assertIn("Doc/archive", out)
        self.assertEqual([], asked)
        self.assertEqual(["archive"], archive_like(self.doc))

    def test_a_missing_archive_is_created_with_a_capital_a(self) -> None:
        """The other direction: the guard does not block a real create.

        CHANGED (2026-10-06, archive rule): the folder was Doc/Archive, and
        it was created. The owner, 2026-10-04: "It should be permitted to
        do that for Doc/Technical, Doc/Questionnaire, Data/Original,
        Data/Stata. It should not create the Archive in Data or Doc top
        folders". Doc/Technical/Archive
        and Doc/Questionnaires/Archive are created, and a new Doc/Archive is
        refused."""
        for sub in ("Technical", "Questionnaires"):
            with self.subTest(sub=sub):
                out = self.tools.create_folder(f"Doc/{sub}/Archive",
                                               confirm=lambda _: "yes")
                self.assertIn("created", out)
                self.assertEqual(["Archive"], archive_like(self.doc / sub))
        # CHANGED (2026-10-27, check audit): a new Doc/Archive was refused.
        # It is a flag in the panel now, and a no changes nothing. The
        # owner's rule of 2026-10-01: flag a file operation, and do not
        # restrict it.
        with flag_helpers.panel_lines() as lines:
            out = self.tools.create_folder("Doc/Archive",
                                           confirm=flag_helpers.no)
        self.assertEqual(flag_helpers.DECLINED, out)
        self.assertTrue(any(survey_tools.NEW_TOP_ARCHIVE_FLAG in line
                            for line in lines), lines)
        self.assertEqual([], archive_like(self.doc))

    def test_the_lowercase_name_is_not_a_contract_folder(self) -> None:
        # CHANGED (2026-10-27, check audit): the lowercase name was refused.
        # It is a flag of the archive rule in the panel now, and a no
        # changes nothing.
        with flag_helpers.panel_lines() as lines:
            out = self.tools.create_folder("Doc/archive",
                                           confirm=flag_helpers.no)
        self.assertEqual(flag_helpers.DECLINED, out)
        self.assertTrue(any("Doc/Archive" in line for line in lines), lines)
        self.assertEqual([], archive_like(self.doc))


if __name__ == "__main__":
    unittest.main()
