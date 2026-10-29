#!/usr/bin/env python3
"""Tests for the flags of the chat tools (check audit, 2026-10-27).

The owner's rule of 2026-10-01: flag a file operation, and do not restrict
it. The audit of 2026-10-26 ("checks flag, never block") found refusals that
protect no file from loss:

  * a place in a misplaced archive, and a new Data/Archive or Doc/Archive;
  * a folder that the GLD structure does not name, and a destination folder
    that does not exist;
  * a change in a chat with no metadata folder.

Each is a flag in the panel now, with "Are you sure you want to proceed?",
and the tool acts on a typed yes. A no changes nothing. The guards against
loss stay: no overwrite, the protected ReadMe, the survey confinement and
the typed yes. Every folder and file here is invented.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import survey_tools  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

MASTER = "GEO_2024_LFS_V01_M"
SURE = "Are you sure you want to proceed?"


class Case(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.container = Path(holder.name).resolve() / "GEO_2024_LFS"
        self.master = self.container / MASTER
        self.data = self.master / "Data"
        for folder in ("Original", "Stata", "Stata/2022/archive"):
            (self.data / folder).mkdir(parents=True)
        (self.master / "Doc" / "Technical").mkdir(parents=True)
        (self.master / "Doc" / "Questionnaires").mkdir()
        (self.data / "Original" / "x.csv").write_text("a,b\n1,2\n")
        (self.data / "Stata" / "hh.dta").write_bytes(b"invented")
        self.meta = self.container / "meta"
        self.meta.mkdir()
        self.panels: list[tuple[str, list[str]]] = []
        patch = mock.patch.object(
            survey_tools.ui, "confirm_panel",
            side_effect=lambda title, lines: self.panels.append(
                (title, list(lines))))
        patch.start()
        self.addCleanup(patch.stop)

    def tools(self, metadata: bool = True) -> SurveyTools:
        return SurveyTools(self.container,
                           metadata_dir=self.meta if metadata else None)

    def lines(self) -> list[str]:
        return self.panels[-1][1]

    @staticmethod
    def no(prompt: str) -> str:
        return "no"

    @staticmethod
    def yes(prompt: str) -> str:
        return "yes"


class TestTheArchiveRuleIsAFlag(Case):

    def test_a_new_data_archive_is_flagged_and_made_after_a_yes(self):
        source = f"{MASTER}/Data/Original/x.csv"
        out = self.tools().move_file(source, f"{MASTER}/Data/Archive",
                                     confirm=self.no)
        self.assertEqual("the person at the keyboard did not confirm; "
                         "nothing changed.", out)
        self.assertFalse((self.data / "Archive").exists())
        shown = " ".join(self.lines())
        self.assertIn(f"{source} would land in the new folder "
                      f"{MASTER}/Data/Archive.", shown)
        self.assertIn(survey_tools.ARCHIVE_RULE, shown)
        self.assertIn(survey_tools.NEW_TOP_ARCHIVE_FLAG, shown)
        self.assertNotIn(survey_tools.NO_TOP_ARCHIVE, shown)
        self.assertEqual(SURE, self.lines()[-1])
        out = self.tools().move_file(source, f"{MASTER}/Data/Archive",
                                     confirm=self.yes)
        self.assertTrue(out.startswith("moved:"), out)
        self.assertTrue((self.data / "Archive" / "x.csv").is_file())
        changes = json.loads(
            (self.meta / survey_tools.CHANGES_FILENAME).read_text())["changes"]
        self.assertEqual(["create folder", "move"],
                         [change["action"] for change in changes])

    def test_a_misplaced_archive_is_flagged_and_used_after_a_yes(self):
        source = f"{MASTER}/Data/Stata/hh.dta"
        place = f"{MASTER}/Data/Stata/2022/archive"
        self.tools().move_file(source, place, confirm=self.no)
        self.assertTrue((self.data / "Stata" / "hh.dta").is_file())
        self.assertIn(f"{source} would land in {place}.",
                      " ".join(self.lines()))
        self.assertIn(f"The convention place is {MASTER}/Data/Stata/Archive.",
                      " ".join(self.lines()))
        out = self.tools().move_file(source, place, confirm=self.yes)
        self.assertTrue(out.startswith("moved:"), out)
        self.assertTrue((self.data / "Stata" / "2022" / "archive"
                         / "hh.dta").is_file())

    def test_a_valid_archive_gets_no_flag(self):
        (self.data / "Original" / "Archive").mkdir()
        self.tools().move_file(f"{MASTER}/Data/Original/x.csv",
                               f"{MASTER}/Data/Original/Archive",
                               confirm=self.no)
        self.assertNotIn(SURE, self.lines())
        self.assertFalse(any("would land" in line for line in self.lines()))

    def test_the_guards_against_loss_stay(self):
        # No overwrite: a taken name outside an archive is still refused.
        (self.data / "Stata" / "2022" / "archive" / "hh.dta").write_bytes(b"x")
        (self.data / "Original" / "hh.dta").write_bytes(b"other")
        out = self.tools().move_file(f"{MASTER}/Data/Original/hh.dta",
                                     f"{MASTER}/Data/Stata", confirm=self.yes)
        self.assertTrue(out.startswith("refusing:"), out)
        self.assertEqual(b"invented", (self.data / "Stata" / "hh.dta")
                         .read_bytes())
        # The protected ReadMe is never moved.
        readme = self.master / "Doc" / "Technical" / survey_tools.PROTECTED_FILENAME
        readme.write_text("provenance")
        out = self.tools().move_file(
            f"{MASTER}/Doc/Technical/{survey_tools.PROTECTED_FILENAME}",
            f"{MASTER}/Doc/Archive", confirm=self.yes)
        self.assertEqual(survey_tools.README_REFUSAL, out)
        self.assertTrue(readme.is_file())
        self.assertFalse((self.master / "Doc" / "Archive").exists())


class TestAFolderOutsideTheStructureIsAFlag(Case):

    def test_create_folder_flags_an_extra_doc_subfolder(self):
        out = self.tools().create_folder(f"{MASTER}/Doc/Reports",
                                         confirm=self.no)
        self.assertIn("did not confirm", out)
        self.assertFalse((self.master / "Doc" / "Reports").exists())
        shown = " ".join(self.lines())
        self.assertIn("Doc/Reports is not a folder that the GLD structure "
                      "names. The doc check reports an extra Doc subfolder, "
                      "and it does not read the files in it.", shown)
        self.assertEqual(SURE, self.lines()[-1])
        out = self.tools().create_folder(f"{MASTER}/Doc/Reports",
                                         confirm=self.yes)
        self.assertTrue(out.startswith("created:"), out)
        self.assertTrue((self.master / "Doc" / "Reports").is_dir())

    def test_a_folder_of_the_structure_gets_no_flag(self):
        self.tools().create_folder(f"{MASTER}/Doc/Technical/Archive",
                                   confirm=self.no)
        self.assertNotIn(SURE, self.lines())

    def test_a_move_into_a_folder_that_does_not_exist_makes_it(self):
        source = f"{MASTER}/Data/Original/x.csv"
        self.tools().move_file(source, f"{MASTER}/Data/Original/2024",
                               confirm=self.no)
        self.assertFalse((self.data / "Original" / "2024").exists())
        self.assertIn(f"The folder {MASTER}/Data/Original/2024 does not "
                      "exist. The tool makes it, with its parents.",
                      self.lines())
        out = self.tools().copy_file(source, f"{MASTER}/Data/Original/2024",
                                     confirm=self.yes)
        self.assertTrue(out.startswith("copied:"), out)
        self.assertTrue((self.data / "Original" / "2024" / "x.csv").is_file())

    def test_a_file_in_place_of_the_folder_is_still_refused(self):
        (self.data / "Original" / "taken").write_text("a file")
        out = self.tools().move_file(f"{MASTER}/Data/Original/x.csv",
                                     f"{MASTER}/Data/Original/taken",
                                     confirm=self.yes)
        self.assertIn("is not a folder in this survey", out)
        self.assertTrue((self.data / "Original" / "x.csv").is_file())


class TestNoMetadataFolder(Case):

    def test_a_rename_happens_and_says_that_no_log_recorded_it(self):
        out = self.tools(metadata=False).rename_file(
            f"{MASTER}/Data/Original/x.csv", "y.csv", confirm=self.yes)
        self.assertTrue(out.startswith("renamed:"), out)
        self.assertTrue(out.endswith(survey_tools.NO_LOG_DONE), out)
        self.assertNotIn("Recorded in", out)
        self.assertIn(survey_tools.NO_LOG_FLAG, self.lines())
        self.assertTrue((self.data / "Original" / "y.csv").is_file())
        self.assertFalse((self.meta / survey_tools.CHANGES_FILENAME).exists())

    def test_a_no_still_changes_nothing(self):
        out = self.tools(metadata=False).create_folder(
            f"{MASTER}/Doc/Technical/Archive", confirm=self.no)
        self.assertIn("did not confirm", out)
        self.assertNotIn(survey_tools.NO_LOG_DONE, out)
        self.assertFalse((self.master / "Doc" / "Technical" / "Archive")
                         .exists())

    def test_with_a_metadata_folder_there_is_no_such_flag(self):
        out = self.tools().rename_file(f"{MASTER}/Data/Original/x.csv",
                                       "y.csv", confirm=self.yes)
        self.assertIn("Recorded in", out)
        self.assertNotIn(survey_tools.NO_LOG_FLAG, self.lines())
        self.assertNotIn(survey_tools.NO_LOG_DONE, out)


if __name__ == "__main__":
    unittest.main()
