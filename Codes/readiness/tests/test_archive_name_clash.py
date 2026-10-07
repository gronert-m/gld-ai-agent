"""Tests for a name clash in an archive folder.

Added 2026-10-07 (archive rule). The owner chose "Number on a name clash":
"for an old copy just rename it to oldcopy.pdf to oldcopy1.pdf". Every
archive move refused a name that the archive already held. Now the file
takes the first free numbered name, oldcopy1.pdf, then oldcopy2.pdf, and
nothing is overwritten.

Each part is tested in both directions: a free name keeps its name, a taken
name gets a number, and a taken name outside an archive is still refused.
All files and names are invented. No model call and no network call. The
converter is a stub.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
import sys  # noqa: E402

sys.path.insert(0, str(HERE.parent))

import readiness_blocks  # noqa: E402
import runlog  # noqa: E402
import survey_paths  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

MASTER = "GEO_2024_LFS_V01_M"


class TestFreeArchiveName(unittest.TestCase):
    """The one rule, survey_paths.free_archive_name."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_a_free_name_is_kept(self) -> None:
        self.assertEqual("oldcopy.pdf",
                         survey_paths.free_archive_name(self.folder,
                                                        "oldcopy.pdf"))

    def test_a_taken_name_gets_the_first_free_number(self) -> None:
        (self.folder / "oldcopy.pdf").write_bytes(b"an older copy")
        self.assertEqual("oldcopy1.pdf",
                         survey_paths.free_archive_name(self.folder,
                                                        "oldcopy.pdf"))
        (self.folder / "oldcopy1.pdf").write_bytes(b"a second older copy")
        self.assertEqual("oldcopy2.pdf",
                         survey_paths.free_archive_name(self.folder,
                                                        "oldcopy.pdf"))

    def test_a_name_without_a_suffix_and_a_folder_of_that_name(self) -> None:
        (self.folder / "notes").mkdir()
        self.assertEqual("notes1",
                         survey_paths.free_archive_name(self.folder, "notes"))

    def test_a_broken_link_counts_as_taken(self) -> None:
        (self.folder / "oldcopy.pdf").symlink_to(self.folder / "gone.pdf")
        self.assertEqual("oldcopy1.pdf",
                         survey_paths.free_archive_name(self.folder,
                                                        "oldcopy.pdf"))

    def test_no_free_number_answers_none(self) -> None:
        with mock.patch.object(survey_paths.os.path, "lexists",
                               return_value=True):
            self.assertIsNone(survey_paths.free_archive_name(self.folder,
                                                             "oldcopy.pdf"))


class ClashCase(unittest.TestCase):
    """A master folder with an archive that already holds oldcopy.pdf."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.master = base / "GEO_2024_LFS" / MASTER
        for folder in ("Data/Original/Archive", "Data/Stata",
                       "Doc/Technical/Archive", "Doc/Questionnaires"):
            (self.master / folder).mkdir(parents=True)
        self.meta = base / "meta"
        self.meta.mkdir()
        self.docs = base / "docreview"
        self.docs.mkdir()
        self.tools = SurveyTools(self.master, metadata_dir=self.meta,
                                 docs_dir=self.docs)
        self.panels: list[str] = []
        panel = mock.patch.object(survey_tools.ui, "confirm_panel",
                                  side_effect=lambda action, lines:
                                  self.panels.append(" ".join(lines)))
        panel.start()
        self.addCleanup(panel.stop)
        self.asked: list[str] = []

    def yes(self, prompt: str) -> str:
        self.asked.append(prompt)
        return "yes"


class TestMoveFileIntoAnArchive(ClashCase):

    def test_a_taken_name_in_an_archive_gets_a_number(self) -> None:
        archive = self.master / "Doc" / "Technical" / "Archive"
        (archive / "oldcopy.pdf").write_bytes(b"%PDF-1.4 the older copy")
        source = self.master / "Doc" / "Technical" / "oldcopy.pdf"
        source.write_bytes(b"%PDF-1.4 the newer copy")
        out = self.tools.move_file("Doc/Technical/oldcopy.pdf",
                                   "Doc/Technical/Archive", confirm=self.yes)
        self.assertEqual("moved: Doc/Technical/oldcopy.pdf -> "
                         "Doc/Technical/Archive/oldcopy1.pdf. Recorded in "
                         f"{survey_tools.CHANGES_FILENAME}.", out)
        self.assertEqual(1, len(self.asked))
        self.assertIn("oldcopy.pdf already exists in Doc/Technical/Archive. "
                      "Nothing is overwritten: the file takes the name "
                      "oldcopy1.pdf.", self.panels[-1])
        self.assertEqual(b"%PDF-1.4 the older copy",
                         (archive / "oldcopy.pdf").read_bytes())
        self.assertEqual(b"%PDF-1.4 the newer copy",
                         (archive / "oldcopy1.pdf").read_bytes())
        self.assertFalse(source.exists())
        # A third copy takes the next number.
        source.write_bytes(b"%PDF-1.4 the newest copy")
        out = self.tools.move_file("Doc/Technical/oldcopy.pdf",
                                   "Doc/Technical/Archive", confirm=self.yes)
        self.assertIn("Doc/Technical/Archive/oldcopy2.pdf", out)
        self.assertEqual(b"%PDF-1.4 the newest copy",
                         (archive / "oldcopy2.pdf").read_bytes())

    def test_a_data_archive_takes_a_number_too(self) -> None:
        archive = self.master / "Data" / "Original" / "Archive"
        (archive / "income.csv").write_text("an older delivery\n")
        (self.master / "Data" / "Original" / "income.csv").write_text(
            "a newer delivery\n")
        out = self.tools.move_file("Data/Original/income.csv",
                                   "Data/Original/Archive", confirm=self.yes)
        self.assertIn("Data/Original/Archive/income1.csv", out)
        self.assertEqual("an older delivery\n",
                         (archive / "income.csv").read_text())

    def test_a_free_name_in_an_archive_keeps_its_name(self) -> None:
        (self.master / "Doc" / "Technical" / "oldcopy.pdf").write_bytes(
            b"%PDF-1.4 a copy")
        out = self.tools.move_file("Doc/Technical/oldcopy.pdf",
                                   "Doc/Technical/Archive", confirm=self.yes)
        self.assertIn("Doc/Technical/Archive/oldcopy.pdf", out)
        self.assertNotIn("Nothing is overwritten", self.panels[-1])

    def test_a_taken_name_outside_an_archive_is_still_refused(self) -> None:
        """The other direction: only an archive move gets a number."""
        (self.master / "Doc" / "Questionnaires" / "q.pdf").write_bytes(
            b"%PDF-1.4 the filed one")
        (self.master / "Doc" / "Technical" / "q.pdf").write_bytes(
            b"%PDF-1.4 another one")
        out = self.tools.move_file("Doc/Technical/q.pdf",
                                   "Doc/Questionnaires", confirm=self.yes)
        self.assertEqual("refusing: 'Doc/Questionnaires/q.pdf' already "
                         "exists, and nothing is ever overwritten.", out)
        self.assertEqual([], self.asked)
        self.assertFalse((self.master / "Doc" / "Questionnaires"
                          / "q1.pdf").exists())

    def test_a_no_changes_nothing(self) -> None:
        archive = self.master / "Doc" / "Technical" / "Archive"
        (archive / "oldcopy.pdf").write_bytes(b"%PDF-1.4 the older copy")
        source = self.master / "Doc" / "Technical" / "oldcopy.pdf"
        source.write_bytes(b"%PDF-1.4 the newer copy")
        out = self.tools.move_file("Doc/Technical/oldcopy.pdf",
                                   "Doc/Technical/Archive",
                                   confirm=lambda _: "no")
        self.assertIn("did not confirm", out)
        self.assertTrue(source.is_file())
        self.assertFalse((archive / "oldcopy1.pdf").exists())


class TestApplyProposedActionNamesTheNumber(ClashCase):

    def test_an_archived_copy_with_a_taken_name_says_its_new_name(self) -> None:
        technical = self.master / "Doc" / "Technical"
        filed = technical / "GEO_2024_LFS_AR-Main.pdf"
        filed.write_bytes(b"%PDF-1.4 an invented report")
        (self.master / "Doc" / "copy.pdf").write_bytes(filed.read_bytes())
        (technical / "Archive" / "copy.pdf").write_bytes(b"an older copy")
        (self.docs / "proposed_actions.json").write_text(json.dumps({
            "survey": "GEO_2024_LFS", "state": "REVIEW",
            "actions": [{"n": 1, "kind": "archive_duplicate",
                         "file": "copy.pdf",
                         "duplicate_of": "Technical/GEO_2024_LFS_AR-Main.pdf",
                         "archive_folder": "Technical",
                         "sentence": "copy.pdf moves to "
                                     "Doc/Technical/Archive."}]}))
        out = self.tools.apply_proposed_action(1, confirm=self.yes)
        self.assertEqual("done: copy.pdf. copy.pdf was already in the "
                         "archive, so it moved as copy1.pdf. Run doc-check "
                         "again to refresh the screen and the list.", out)
        self.assertEqual(b"an older copy",
                         (technical / "Archive" / "copy.pdf").read_bytes())
        self.assertTrue((technical / "Archive" / "copy1.pdf").is_file())

    def test_a_free_name_says_nothing_more(self) -> None:
        technical = self.master / "Doc" / "Technical"
        filed = technical / "GEO_2024_LFS_AR-Main.pdf"
        filed.write_bytes(b"%PDF-1.4 an invented report")
        (self.master / "Doc" / "copy.pdf").write_bytes(filed.read_bytes())
        (self.docs / "proposed_actions.json").write_text(json.dumps({
            "survey": "GEO_2024_LFS", "state": "REVIEW",
            "actions": [{"n": 1, "kind": "archive_duplicate",
                         "file": "copy.pdf",
                         "duplicate_of": "Technical/GEO_2024_LFS_AR-Main.pdf",
                         "archive_folder": "Technical",
                         "sentence": "x"}]}))
        out = self.tools.apply_proposed_action(1, confirm=self.yes)
        self.assertEqual("done: copy.pdf. Run doc-check again to refresh the "
                         "screen and the list.", out)
        self.assertTrue((technical / "Archive" / "copy.pdf").is_file())


class TestTheReadinessArchiveQuestion(ClashCase):
    """harmonization-readiness asks "Move <file> to Data/Original/Archive?"."""

    def run_for(self, source: Path) -> readiness_blocks.Run:
        args = argparse.Namespace(convert=None, docs_live=None, no_chat=True)
        run = readiness_blocks.Run(args, self.master.parent,
                                   self.master.parent, self.meta, self.docs,
                                   view=None)
        run.report = {"conversions_needed": [str(source)]}
        return run

    def test_a_taken_name_gets_a_number_and_back_restores_the_name(self) -> None:
        archive = self.master / "Data" / "Original" / "Archive"
        (archive / "income.csv").write_text("an older delivery\n")
        source = self.master / "Data" / "Original" / "income.csv"
        source.write_text("a newer delivery\n")
        run = self.run_for(source)
        target, problem = readiness_blocks.archive_move(run, "income.csv")
        self.assertEqual("", problem)
        self.assertEqual(archive / "income1.csv", target)
        self.assertEqual("an older delivery\n",
                         (archive / "income.csv").read_text())
        self.assertEqual("a newer delivery\n", target.read_text())
        self.assertEqual("undone: income.csv is back in Data/Original",
                         readiness_blocks.archive_undo(run, target,
                                                       "income.csv"))
        self.assertEqual("a newer delivery\n", source.read_text())
        self.assertFalse(target.exists())
        self.assertEqual("an older delivery\n",
                         (archive / "income.csv").read_text())

    def test_a_free_name_keeps_its_name(self) -> None:
        source = self.master / "Data" / "Original" / "income.csv"
        source.write_text("a delivery\n")
        run = self.run_for(source)
        target, problem = readiness_blocks.archive_move(run, "income.csv")
        self.assertEqual("", problem)
        self.assertEqual(self.master / "Data" / "Original" / "Archive"
                         / "income.csv", target)

    def test_the_question_flow_says_the_new_name(self) -> None:
        archive = self.master / "Data" / "Original" / "Archive"
        (archive / "income.csv").write_text("an older delivery\n")
        source = self.master / "Data" / "Original" / "income.csv"
        source.write_text("a newer delivery\n")
        run = self.run_for(source)
        view = mock.Mock()
        view.prompt.return_value = "yes"
        run.view = view
        readiness_blocks.ask_archive(run, "income.csv")
        view.done.assert_called_once_with(
            "moved to Data/Original/Archive/income1.csv")
        self.assertEqual("archived", run.status["income.csv"])
        self.assertEqual("undone: income.csv is back in Data/Original",
                         run.answered[-1].undo())
        self.assertEqual("a newer delivery\n", source.read_text())


class TestTheLogSentence(unittest.TestCase):

    def test_the_sentence_names_the_numbered_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = runlog.RunLog(Path(tmp), "doc", "GEO_2024_LFS")
            log.record("archived", actor="person", file="copy.pdf",
                       to="Doc/Technical/Archive", why="same bytes",
                       as_name="copy1.pdf")
            log.record("archived", actor="person", file="other.pdf",
                       to="Doc/Technical/Archive", why="same bytes")
            text = (Path(tmp) / "doc_log.md").read_text()
        self.assertIn("Moved copy.pdf into Doc/Technical/Archive as "
                      "copy1.pdf: same bytes.", text)
        self.assertIn("Moved other.pdf into Doc/Technical/Archive: same "
                      "bytes.", text)


if __name__ == "__main__":
    unittest.main()
