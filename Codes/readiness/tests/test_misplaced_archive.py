"""Tests for the misplaced data archive rule in the chat.

Angelo's rule: the data archives are Data/Original/Archive and
Data/Stata/Archive, each directly inside its folder, in any capitals. An old
Data/Archive that a survey already has stays valid, but no tool creates a
new one.
CHANGED (2026-10-06, archive rule): the rule named Data/Archive as a data
archive that the tools create, and every refusal named <master>/Data/Archive
as the convention place. The owner, 2026-10-04: "It should be permitted to
do that for Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It
should not create the Archive in Data or Doc top folders". The refusals name
the Archive of the Data subfolder that holds the misplaced archive, the rule
sentence names the four places, create_folder refuses a new Data/Archive,
and convert_document keeps a Doc original in Doc/Technical/Archive.
CHANGED (2026-10-02, the ready-items build): the rule said "the only data
archive is Data/Archive", and an archive directly inside Data/Original or
Data/Stata was misplaced. The owner: "In creating an archive, it should be
possible to create for Data/Original/Archive and Data/Stata/Archive". A
folder named archive deeper inside Data/Original or Data/Stata, such as
Data/Stata/2022/archive, is still misplaced. The steps do not skip it, so
a file that the chat puts there stays in the run. The person must move
such files to an archive.

Four things are tested here, each in both directions:

1. The rule itself, in _misplaced_data_archive. It matches archive in any
   capitals at any depth below a subfolder of Data/Original or
   Data/Stata, in the master and the harmonized folder. A Data/Archive
   below such a subfolder is misplaced too. It does not match
   Data/Original/Archive, Data/Stata/Archive, Archive_2022, archives,
   Data/Archive, or a place below a valid archive that comes first.
2. move_file and rename_file refuse a destination inside a misplaced
   archive. The refusal names the file and the convention place. It asks
   no question, and nothing changes on disk or in the records. A move into
   any of the three archives, and a move out of a misplaced archive, still
   work.
3. The other tools that write under Data: create_folder, convert_document,
   split_pdf, merge_pdfs, and convert_nesstar_to_dta through the chat
   dispatch refuse the same places. create_folder also refuses a master
   folder nested inside Data or Doc. The chat has no free-form Stata any
   more, so the run_stata notice about such a file left with run_stata.
4. The chat prompt carries the rule.

rename_file tests the destination only, like move_file. A rename keeps the
file in its folder, so a rename inside a misplaced archive is always
refused, and a rename anywhere else is not affected.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import readiness_chat as rc  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

MASTER = "GEO_2024_LFS_V01_M"
HARMONIZED = "GEO_2024_LFS_V01_M_V01_A_GLD"
# CHANGED (2026-10-02, the ready-items build): the first sentence was
# "Archive folders belong directly in Data." The owner: "In creating an
# archive, it should be possible to create for Data/Original/Archive and
# Data/Stata/Archive", so the sentence names the three places now.
# CHANGED (2026-10-06, archive rule): the sentence was "An archive folder
# belongs directly in Data, Data/Original or Data/Stata.", and the convention
# place was <master>/Data/Archive for every refusal. The owner, 2026-10-04:
# "It should be permitted to do that for Doc/Technical, Doc/Questionnaire,
# Data/Original, Data/Stata. It should not create the Archive in Data or Doc
# top folders". The sentence names the four places, and the convention place
# is the Archive of the Data subfolder that holds the misplaced archive:
# home_of gives it from the misplaced path, so each refusal is pinned to the
# exact place, as before.
RULE_SENTENCE = ("An Archive folder sits directly inside the folder of the "
                 "files it holds: Data/Original/Archive, Data/Stata/Archive, "
                 "Doc/Technical/Archive or Doc/Questionnaires/Archive.")


def home_of(where: str) -> str:
    """The convention place for the misplaced archive at ``where``.

    The first Data folder followed by Original or Stata decides, as in
    _find_misplaced_archive.
    """
    parts = [part.casefold() for part in where.split("/")]
    for i in range(len(parts) - 1):
        if parts[i] == "data" and parts[i + 1] in ("original", "stata"):
            sub = "Original" if parts[i + 1] == "original" else "Stata"
            return f"{MASTER}/Data/{sub}/Archive"
    raise AssertionError(f"no Data/Original or Data/Stata in {where}")


def rule_for(where: str) -> str:
    """The tail of the refusal for the misplaced archive at ``where``."""
    return (f"{RULE_SENTENCE} The convention place is {home_of(where)}. "
            "Nothing changed.")


def convert_rule_for(where: str) -> str:
    """convert_document cannot put the original into the archive, so its
    refusal for the original tells the person to do the work by hand."""
    return (f"{RULE_SENTENCE} This tool cannot keep the original there. Save "
            "a readable copy by hand, and move the original to "
            f"{home_of(where)}. Nothing changed.")


DECLINED = "the person at the keyboard did not confirm; nothing changed."


def flag_of(refusal: str) -> str:
    """The panel flag that took the place of a refusal.

    Added 2026-10-27 (check audit): the tools refused a place by the
    archive rule. They show the same sentences as a flag in the panel now,
    ask "Are you sure you want to proceed?", and act on a yes. The owner's
    rule of 2026-10-01: flag a file operation, and do not restrict it."""
    said = refusal[len("refusing: "):] if refusal.startswith("refusing: ") \
        else refusal
    said = said.replace(" Nothing changed.", "").strip()
    said = said.replace(survey_tools.NO_TOP_ARCHIVE,
                        survey_tools.NEW_TOP_ARCHIVE_FLAG)
    return said[:1].upper() + said[1:]


def tree(root: Path) -> dict[str, bytes | None]:
    """Every file and folder below ``root``, with the bytes of each file."""
    found: dict[str, bytes | None] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        for name in dirnames:
            found[(here / name).relative_to(root).as_posix()] = None
        for name in filenames:
            path = here / name
            found[path.relative_to(root).as_posix()] = path.read_bytes()
    return found


def blank_pdf(path: Path, pages: int = 2) -> None:
    from pypdf import PdfWriter  # noqa: PLC0415

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    with path.open("wb") as handle:
        writer.write(handle)


class TestTheRule(unittest.TestCase):
    """_misplaced_data_archive on paths only. Nothing on disk is needed."""

    ROOT = Path("/surveys/GEO_2024_LFS")

    def misplaced(self, rel: str) -> str | None:
        found = survey_tools._misplaced_data_archive(self.ROOT, self.ROOT / rel)
        return found.relative_to(self.ROOT).as_posix() if found else None

    def test_an_archive_deeper_in_original_or_stata_is_misplaced(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): this test was
        # test_an_archive_below_original_or_stata_is_misplaced, and its
        # list held Data/Stata/archive, Data/Original/Archive and the places
        # below them. The owner: "In creating an archive, it should be
        # possible to create for Data/Original/Archive and
        # Data/Stata/Archive". Those cases moved to
        # test_an_archive_directly_in_original_or_stata_is_valid. The
        # deeper cases stay misplaced, and two harmonized cases replace the
        # harmonized Data/Stata/archive.
        for rel, expected in (
                # At any depth. This case was in the other list until the
                # rule covered every depth.
                (f"{MASTER}/Data/Stata/2022/archive", f"{MASTER}/Data/Stata/2022/archive"),
                (f"{MASTER}/Data/Stata/2022/archive/q1", f"{MASTER}/Data/Stata/2022/archive"),
                (f"{MASTER}/data/stata/2022/Archive", f"{MASTER}/data/stata/2022/Archive"),
                (f"{MASTER}/Data/Original/2024_delivery/Archive",
                 f"{MASTER}/Data/Original/2024_delivery/Archive"),
                (f"{MASTER}/Data/Stata/Archive_2022/Archive",
                 f"{MASTER}/Data/Stata/Archive_2022/Archive"),
                (f"{HARMONIZED}/Data/Stata/2022/archive",
                 f"{HARMONIZED}/Data/Stata/2022/archive"),
                (f"{HARMONIZED}/Data/Original/x/ARCHIVE/2022",
                 f"{HARMONIZED}/Data/Original/x/ARCHIVE")):
            with self.subTest(rel=rel):
                self.assertEqual(expected, self.misplaced(rel))

    def test_an_archive_directly_in_original_or_stata_is_valid(self) -> None:
        """The owner, 2026-10-02: "In creating an archive, it should be
        possible to create for Data/Original/Archive and Data/Stata/Archive".
        Each one is valid in any capitals, and a place below one is never
        misplaced."""
        for rel in (f"{MASTER}/Data/Stata/archive",
                    f"{MASTER}/Data/Original/Archive",
                    f"{MASTER}/Data/Stata/ARCHIVE/2022",
                    f"{MASTER}/Data/Stata/archive/2022/q1",
                    f"{HARMONIZED}/Data/Stata/archive",
                    f"{MASTER}/data/stata/Archive",
                    f"{MASTER}/Data/Stata/archive/old/Archive",
                    f"{MASTER}/Data/Original/Archive/{MASTER}/Data/Stata/archive",
                    f"{HARMONIZED}/Data/Stata/ARCHIVE/2022"):
            with self.subTest(rel=rel):
                self.assertIsNone(self.misplaced(rel))

    def test_a_data_archive_below_original_or_stata_is_misplaced(self) -> None:
        """The Data/Archive exemption holds only when it comes first."""
        for rel, expected in (
                (f"{MASTER}/Data/Stata/{MASTER}/Data/Archive",
                 f"{MASTER}/Data/Stata/{MASTER}/Data/Archive"),
                (f"{MASTER}/Data/Original/2024_delivery/{MASTER}/Data/Archive",
                 f"{MASTER}/Data/Original/2024_delivery/{MASTER}/Data/Archive"),
                (f"{MASTER}/Data/Stata/{MASTER}/Data/Archive/2022",
                 f"{MASTER}/Data/Stata/{MASTER}/Data/Archive")):
            with self.subTest(rel=rel):
                self.assertEqual(expected, self.misplaced(rel))
        root = self.ROOT / MASTER
        found = survey_tools._misplaced_data_archive(
            root, root / "Data" / "Stata" / MASTER / "Data" / "Archive")
        self.assertEqual(root / "Data" / "Stata" / MASTER / "Data" / "Archive", found)

    def test_the_data_folder_is_the_one_that_decides(self) -> None:
        for rel, archive, data in (
                (f"{MASTER}/Data/Stata/2022/archive", f"{MASTER}/Data/Stata/2022/archive",
                 f"{MASTER}/Data"),
                (f"{MASTER}/Data/Stata/{MASTER}/Data/Archive",
                 f"{MASTER}/Data/Stata/{MASTER}/Data/Archive", f"{MASTER}/Data"),
                (f"{HARMONIZED}/Data/Original/x/y/archive",
                 f"{HARMONIZED}/Data/Original/x/y/archive", f"{HARMONIZED}/Data")):
            with self.subTest(rel=rel):
                found = survey_tools._find_misplaced_archive(self.ROOT, self.ROOT / rel)
                self.assertEqual((self.ROOT / archive, self.ROOT / data), found)
                # CHANGED (2026-10-06, archive rule): the home was
                # <master>/Data/Archive for each case. The owner,
                # 2026-10-04: "It should not create the Archive in Data or
                # Doc top folders". It is the Archive of the Data subfolder
                # that holds the misplaced archive.
                self.assertEqual(home_of(archive),
                                 survey_tools._data_archive_home(*found))
        data = self.ROOT / MASTER / "Data"
        # CHANGED (2026-10-02, the ready-items build): the case was
        # data/Stata/archive, which is a valid archive now (the owner: "it
        # should be possible to create for Data/Original/Archive and
        # Data/Stata/Archive"). A deeper archive keeps the check.
        self.assertEqual((data / "Stata" / "2022" / "archive", data),
                         survey_tools._find_misplaced_archive(
                             data, data / "Stata" / "2022" / "archive"))
        self.assertIsNone(survey_tools._find_misplaced_archive(
            data, data / "Stata" / "archive"))
        self.assertIsNone(survey_tools._find_misplaced_archive(
            self.ROOT, self.ROOT / MASTER / "Data" / "Stata" / "2022"))

    def test_other_places_are_not_misplaced(self) -> None:
        for rel in (f"{MASTER}/Data/Archive",
                    f"{MASTER}/Data/archive",
                    f"{MASTER}/Data/Archive/2022",
                    f"{MASTER}/Data/Stata",
                    f"{MASTER}/Data/Original",
                    f"{MASTER}/Data/Stata/Archive_2022",
                    f"{MASTER}/Data/Stata/archives",
                    f"{MASTER}/Data/Original/old_archive",
                    f"{MASTER}/Data/Stata/2022/archives",
                    f"{MASTER}/Data/Harmonized/archive",
                    f"{MASTER}/Doc/Archive",
                    f"{MASTER}/Data/Archive/2022_delivery/Data/Stata/archive",
                    f"{MASTER}/Data/Archive/2022_delivery/Data/Original/Archive/x",
                    f"{MASTER}/Work/archive",
                    f"{MASTER}/Data/Additional Data/archive"):
            with self.subTest(rel=rel):
                self.assertIsNone(self.misplaced(rel))

    def test_the_root_can_be_the_master_or_the_data_folder(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): the two cases were
        # Data/Stata/archive/2022 and Data/Original/Archive, which are valid
        # archives now (the owner: "it should be possible to create for
        # Data/Original/Archive and Data/Stata/Archive"). Each root keeps a
        # misplaced case, and the valid ones answer None from it.
        master = self.ROOT / MASTER
        found = survey_tools._misplaced_data_archive(
            master, master / "Data" / "Stata" / "2022" / "archive" / "q1")
        self.assertEqual(master / "Data" / "Stata" / "2022" / "archive", found)
        self.assertIsNone(survey_tools._misplaced_data_archive(
            master, master / "Data" / "Stata" / "archive" / "2022"))
        data = master / "Data"
        found = survey_tools._misplaced_data_archive(
            data, data / "Original" / "x" / "Archive")
        self.assertEqual(data / "Original" / "x" / "Archive", found)
        self.assertIsNone(survey_tools._misplaced_data_archive(
            data, data / "Original" / "Archive"))

    def test_a_place_outside_the_root_is_not_judged(self) -> None:
        self.assertIsNone(survey_tools._misplaced_data_archive(
            self.ROOT / MASTER, Path("/elsewhere/Data/Stata/archive")))

    def test_the_convention_place_names_the_master_folder(self) -> None:
        # CHANGED (2026-10-06, archive rule): both answers were
        # <master>/Data/Archive. The owner, 2026-10-04: "It should not
        # create the Archive in Data or Doc top folders". The answer is the
        # Archive of the Data subfolder, in the master folder, and an
        # Original case is added so both subfolders are pinned.
        home = survey_tools._data_archive_home
        self.assertEqual(f"{MASTER}/Data/Stata/Archive",
                         home(self.ROOT / MASTER / "Data" / "Stata" / "archive"))
        self.assertEqual(f"{MASTER}/Data/Stata/Archive",
                         home(self.ROOT / HARMONIZED / "Data" / "Stata" / "archive"))
        self.assertEqual(f"{MASTER}/Data/Original/Archive",
                         home(self.ROOT / MASTER / "Data" / "original" / "Archive"))


class SurveyCase(unittest.TestCase):
    """A survey folder with a master and a harmonized folder.

    The chat is rooted at the survey folder, as the pipeline roots it. Every
    question the tools ask is counted, and so is every confirmation panel.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.container = base / "GEO_2024_LFS"
        self.master = self.container / MASTER
        self.harmonized = self.container / HARMONIZED
        self.data = self.master / "Data"
        # CHANGED (2026-10-02, the ready-items build): Stata/archive and
        # Original/Archive are valid archives now (the owner: "it should be
        # possible to create for Data/Original/Archive and
        # Data/Stata/Archive"). The fixture adds the misplaced archive
        # Stata/2022/archive (with LFS_2021.dta), and the harmonized
        # Data/Stata/2022/archive, for the refusals.
        for folder in ("Original", "Stata", "Stata/archive", "Stata/Archive_2022",
                       "Stata/archives", "Original/Archive", "Stata/archive/2022",
                       "Archive", "Stata/2022/archive/q1"):
            (self.data / folder).mkdir(parents=True, exist_ok=True)
        (self.harmonized / "Data" / "Stata" / "archive").mkdir(parents=True)
        (self.harmonized / "Data" / "Stata" / "2022" / "archive").mkdir(parents=True)
        (self.master / "Doc").mkdir()
        (self.data / "Stata" / "hh.dta").write_bytes(b"delivered")
        (self.data / "Stata" / "archive" / "LFS_2022.dta").write_bytes(b"retired")
        (self.data / "Stata" / "2022" / "archive" / "LFS_2021.dta").write_bytes(b"older")
        self.meta = base / "meta"
        self.meta.mkdir()
        self.tools = SurveyTools(self.container, metadata_dir=self.meta)
        self.asked: list[str] = []
        self.panels: list[str] = []
        # Added 2026-10-27 (check audit): the lines of every panel.
        self.panel_lines: list[str] = []
        panel = mock.patch.object(survey_tools.ui, "confirm_panel",
                                  side_effect=lambda action, lines:
                                  (self.panels.append(action),
                                   self.panel_lines.extend(lines)))
        panel.start()
        self.addCleanup(panel.stop)

    def yes(self, prompt: str) -> str:
        self.asked.append(prompt)
        return "yes"

    def no(self, prompt: str) -> str:
        self.asked.append(prompt)
        return "no"

    def assert_flag_text(self, out: str, refusal: str, before: dict) -> None:
        """The decline of a call that answered no, with the panel flag of
        ``refusal``. Added 2026-10-27 (check audit)."""
        self.assertEqual(DECLINED, out)
        self.assertIn(flag_of(refusal), self.panel_lines)
        self.assertIn("Are you sure you want to proceed?", self.panel_lines)
        self.assertEqual(before, tree(self.container))
        self.assertNotIn(survey_tools.CHANGES_FILENAME, self.records())
        self.asked.clear()
        self.panels.clear()
        self.panel_lines.clear()

    def records(self) -> list[str]:
        """The files the tools write when a change or a decline happens."""
        return sorted(p.name for p in self.meta.iterdir())

    def assert_refused(self, out: str, subject: str, where: str,
                       before: dict, rule: str = "") -> None:
        # CHANGED (2026-10-06, archive rule): the default tail was the one
        # constant RULE with <master>/Data/Archive. It is rule_for(where),
        # the tail with the Archive of the folder of ``where``.
        # CHANGED (2026-10-27, check audit): the tool refused, asked nothing
        # and showed no panel. It shows the refusal as a flag in the panel
        # now, asks "Are you sure you want to proceed?", and acts on a yes.
        # The calls of these tests answer no, so nothing changes, and the
        # decline is the only record. The owner's rule of 2026-10-01: flag
        # a file operation, and do not restrict it.
        rule = rule or rule_for(where)
        expected = flag_of(f"refusing: {subject} would land in {where}. "
                           f"{rule}")
        self.assertEqual(DECLINED, out)
        self.assertIn(expected, self.panel_lines)
        self.assertIn("Are you sure you want to proceed?", self.panel_lines)
        self.assertEqual(before, tree(self.container))
        self.assertNotIn(survey_tools.CHANGES_FILENAME, self.records())
        self.asked.clear()
        self.panels.clear()
        self.panel_lines.clear()

class TestMoveIntoAMisplacedArchiveIsRefused(SurveyCase):

    def test_each_misplaced_destination_is_refused(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): the destinations were
        # Data/Stata/archive, Data/Original/Archive, Data/Stata/archive/2022
        # and the harmonized Data/Stata/archive, which are valid archives
        # now (the owner: "it should be possible to create for
        # Data/Original/Archive and Data/Stata/Archive"). The misplaced
        # archives one level deeper take their place, and
        # TestMovesThatStillWork moves into the valid ones.
        (self.data / "Original" / "2024_delivery" / "Archive").mkdir(parents=True)
        source = f"{MASTER}/Data/Stata/hh.dta"
        for destination, where in (
                (f"{MASTER}/Data/Stata/2022/archive", f"{MASTER}/Data/Stata/2022/archive"),
                (f"{MASTER}/Data/Original/2024_delivery/Archive",
                 f"{MASTER}/Data/Original/2024_delivery/Archive"),
                (f"{MASTER}/Data/Stata/2022/archive/q1", f"{MASTER}/Data/Stata/2022/archive"),
                (f"{HARMONIZED}/Data/Stata/2022/archive",
                 f"{HARMONIZED}/Data/Stata/2022/archive")):
            with self.subTest(destination=destination):
                before = tree(self.container)
                out = self.tools.move_file(source, destination, confirm=self.no)
                self.assert_refused(out, source, where, before)

    def test_capitals_in_the_folder_name_are_refused(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): the case renamed
        # Data/Stata/archive, a valid archive now (the owner: "it should be
        # possible to create for Data/Original/Archive and
        # Data/Stata/Archive"). It renames the misplaced
        # Data/Stata/2022/archive instead.
        (self.data / "Stata" / "2022" / "archive").rename(
            self.data / "Stata" / "2022" / "ARCHIVE")
        before = tree(self.container)
        out = self.tools.move_file(f"{MASTER}/Data/Stata/hh.dta",
                                   f"{MASTER}/Data/Stata/2022/ARCHIVE/q1",
                                   confirm=self.no)
        self.assert_refused(out, f"{MASTER}/Data/Stata/hh.dta",
                            f"{MASTER}/Data/Stata/2022/ARCHIVE", before)

    def test_a_chat_rooted_at_the_master_folder_is_refused_too(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): the destination was
        # Data/Stata/archive, a valid archive now (the owner: "it should be
        # possible to create for Data/Original/Archive and
        # Data/Stata/Archive").
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        before = tree(self.container)
        out = tools.move_file("Data/Stata/hh.dta", "Data/Stata/2022/archive",
                              confirm=self.no)
        self.assert_refused(out, "Data/Stata/hh.dta", "Data/Stata/2022/archive",
                            before)

    def test_an_archive_deeper_down_is_refused(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): exist_ok, because the
        # fixture makes Data/Stata/2022/archive now. The cases are the same.
        (self.data / "Stata" / "2022" / "archive").mkdir(parents=True, exist_ok=True)
        (self.data / "Original" / "2024_delivery" / "old" / "ARCHIVE").mkdir(parents=True)
        source = f"{MASTER}/Data/Stata/hh.dta"
        for destination in (f"{MASTER}/Data/Stata/2022/archive",
                            f"{MASTER}/Data/Original/2024_delivery/old/ARCHIVE"):
            with self.subTest(destination=destination):
                before = tree(self.container)
                out = self.tools.move_file(source, destination, confirm=self.no)
                self.assert_refused(out, source, destination, before)

    def test_a_data_archive_inside_stata_is_refused(self) -> None:
        nested = self.data / "Stata" / MASTER / "Data" / "Archive"
        nested.mkdir(parents=True)
        before = tree(self.container)
        destination = f"{MASTER}/Data/Stata/{MASTER}/Data/Archive"
        out = self.tools.move_file(f"{MASTER}/Data/Stata/hh.dta", destination,
                                   confirm=self.no)
        self.assert_refused(out, f"{MASTER}/Data/Stata/hh.dta", destination, before)


class TestMovesThatStillWork(SurveyCase):

    def moved(self, source: str, destination: str) -> str:
        asked = len(self.asked)
        out = self.tools.move_file(source, destination, confirm=self.yes)
        self.assertTrue(out.startswith("moved:"), out)
        self.assertEqual(asked + 1, len(self.asked))
        changes = json.loads((self.meta / survey_tools.CHANGES_FILENAME).read_text())
        self.assertEqual("move", changes["changes"][-1]["action"])
        return out

    def test_a_move_into_data_archive_works(self) -> None:
        self.moved(f"{MASTER}/Data/Stata/hh.dta", f"{MASTER}/Data/Archive")
        self.assertEqual(b"delivered", (self.data / "Archive" / "hh.dta").read_bytes())
        self.assertFalse((self.data / "Stata" / "hh.dta").exists())

    def test_a_move_out_of_a_misplaced_archive_into_data_archive_works(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): the source was in
        # Data/Stata/archive, a valid archive now (the owner: "it should be
        # possible to create for Data/Original/Archive and
        # Data/Stata/Archive"). The source is in the misplaced
        # Data/Stata/2022/archive.
        self.moved(f"{MASTER}/Data/Stata/2022/archive/LFS_2021.dta",
                   f"{MASTER}/Data/Archive")
        self.assertEqual(b"older",
                         (self.data / "Archive" / "LFS_2021.dta").read_bytes())
        self.assertFalse(
            (self.data / "Stata" / "2022" / "archive" / "LFS_2021.dta").exists())

    def test_a_move_into_original_or_stata_archive_works(self) -> None:
        """The owner, 2026-10-02: "In creating an archive, it should be
        possible to create for Data/Original/Archive and Data/Stata/Archive".
        A move into each one works, in any capitals and from either root."""
        self.moved(f"{MASTER}/Data/Stata/hh.dta", f"{MASTER}/Data/Stata/archive")
        self.assertEqual(b"delivered",
                         (self.data / "Stata" / "archive" / "hh.dta").read_bytes())
        self.moved(f"{MASTER}/Data/Stata/archive/hh.dta",
                   f"{MASTER}/Data/Original/Archive")
        self.assertTrue((self.data / "Original" / "Archive" / "hh.dta").is_file())
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        out = tools.move_file("Data/Original/Archive/hh.dta",
                              "Data/Stata/archive/2022", confirm=self.yes)
        self.assertTrue(out.startswith("moved:"), out)
        self.assertTrue((self.data / "Stata" / "archive" / "2022" / "hh.dta").is_file())

    def test_similar_names_are_not_misplaced_archives(self) -> None:
        self.moved(f"{MASTER}/Data/Stata/hh.dta", f"{MASTER}/Data/Stata/Archive_2022")
        self.assertTrue((self.data / "Stata" / "Archive_2022" / "hh.dta").exists())
        self.moved(f"{MASTER}/Data/Stata/Archive_2022/hh.dta",
                   f"{MASTER}/Data/Stata/archives")
        self.assertTrue((self.data / "Stata" / "archives" / "hh.dta").exists())


class TestRenameInsideAMisplacedArchive(SurveyCase):

    def test_a_rename_inside_a_misplaced_archive_is_refused(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): the file was in
        # Data/Stata/archive, a valid archive now (the owner: "it should be
        # possible to create for Data/Original/Archive and
        # Data/Stata/Archive"). test_a_rename_inside_stata_archive_works
        # renames that one.
        before = tree(self.container)
        source = f"{MASTER}/Data/Stata/2022/archive/LFS_2021.dta"
        out = self.tools.rename_file(source, "LFS_2021_old.dta", confirm=self.no)
        self.assert_refused(out, f"{source}, renamed to LFS_2021_old.dta,",
                            f"{MASTER}/Data/Stata/2022/archive", before)

    def test_a_rename_inside_stata_archive_works(self) -> None:
        out = self.tools.rename_file(f"{MASTER}/Data/Stata/archive/LFS_2022.dta",
                                     "LFS_2022_old.dta", confirm=self.yes)
        self.assertTrue(out.startswith("renamed:"), out)
        self.assertTrue((self.data / "Stata" / "archive" / "LFS_2022_old.dta").exists())

    def test_a_rename_beside_the_folder_works(self) -> None:
        out = self.tools.rename_file(f"{MASTER}/Data/Stata/hh.dta", "hh_2024.dta",
                                     confirm=self.yes)
        self.assertTrue(out.startswith("renamed:"), out)
        self.assertTrue((self.data / "Stata" / "hh_2024.dta").exists())

    def test_a_file_may_be_named_archive(self) -> None:
        """The rule is about folders. A file named archive is not one."""
        out = self.tools.rename_file(f"{MASTER}/Data/Stata/hh.dta", "archive.dta",
                                     confirm=self.yes)
        self.assertTrue(out.startswith("renamed:"), out)

    def test_a_rename_inside_a_retired_delivery_in_data_archive_works(self) -> None:
        """A place below a Data/Archive that comes first is never misplaced."""
        kept = self.data / "Archive" / "2022_delivery" / "Data" / "Stata" / "archive"
        kept.mkdir(parents=True)
        (kept / "LFS_2021.dta").write_bytes(b"older")
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        out = tools.rename_file("Data/Archive/2022_delivery/Data/Stata/archive/LFS_2021.dta",
                                "LFS_2021_v2.dta", confirm=self.yes)
        self.assertTrue(out.startswith("renamed:"), out)
        self.assertTrue((kept / "LFS_2021_v2.dta").exists())

    def test_a_rename_inside_data_archive_works(self) -> None:
        self.tools.move_file(f"{MASTER}/Data/Stata/hh.dta", f"{MASTER}/Data/Archive",
                             confirm=self.yes)
        out = self.tools.rename_file(f"{MASTER}/Data/Archive/hh.dta", "hh_2022.dta",
                                     confirm=self.yes)
        self.assertTrue(out.startswith("renamed:"), out)
        self.assertTrue((self.data / "Archive" / "hh_2022.dta").exists())


class TestCreateFolder(SurveyCase):

    def test_a_misplaced_archive_is_refused_with_the_rule(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): the folder was
        # Data/Original/Archive, a valid archive now (the owner: "In
        # creating an archive, it should be possible to create for
        # Data/Original/Archive and Data/Stata/Archive").
        # test_original_and_stata_archives_are_created creates it.
        before = tree(self.container)
        path = f"{MASTER}/Data/Original/2024_delivery/Archive"
        out = self.tools.create_folder(path, confirm=self.no)
        self.assert_refused(out, f"the folder {path}", path, before)

    def test_original_and_stata_archives_are_created(self) -> None:
        """The owner, 2026-10-02: "In creating an archive, it should be
        possible to create for Data/Original/Archive and Data/Stata/Archive"."""
        (self.data / "Original" / "Archive").rmdir()
        out = self.tools.create_folder(f"{MASTER}/Data/Original/Archive",
                                       confirm=self.yes)
        self.assertTrue(out.startswith("created:"), out)
        self.assertTrue((self.data / "Original" / "Archive").is_dir())
        # Data/Stata holds a lowercase archive, and on a case-sensitive disk
        # a second folder would sit beside it. The existing one answers.
        out = self.tools.create_folder(f"{MASTER}/Data/Stata/Archive",
                                       confirm=self.yes)
        self.assertEqual(f"'{MASTER}/Data/Stata/archive' already exists; "
                         "nothing to do.", out)
        shutil.rmtree(self.data / "Stata" / "archive")
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        out = tools.create_folder("Data/Stata/Archive", confirm=self.yes)
        self.assertTrue(out.startswith("created:"), out)
        self.assertTrue((self.data / "Stata" / "Archive").is_dir())
        # Two typed yes: the existing folder asks nothing.
        self.assertEqual(2, len(self.asked))

    # CHANGED (2026-10-27, check audit): the refusal is a flag in the panel
    # now, and a no changes nothing (assert_flag_text). The owner's rule of
    # 2026-10-01: flag a file operation, and do not restrict it.
    def test_the_new_archives_belong_in_the_master_folder_only(self) -> None:
        # The fixture already holds the harmonized Data/Stata/archive, so
        # only Data/Original/Archive is a new folder. The old one answers
        # that it exists, and nothing is asked.
        inner = "Data/Original/Archive"
        before = tree(self.container)
        out = self.tools.create_folder(f"{HARMONIZED}/{inner}",
                                       confirm=self.no)
        self.assert_flag_text(
            out,
            f"refusing: {inner} belongs in the master folder only, "
            "because the harmonized folder's Data holds outputs, not "
            f"deliveries. The convention place is {MASTER}/{inner}.",
            before)
        out = self.tools.create_folder(f"{HARMONIZED}/Data/Stata/Archive",
                                       confirm=self.no)
        self.assertEqual(f"'{HARMONIZED}/Data/Stata/archive' already exists; "
                         "nothing to do.", out)
        self.assertEqual([], self.asked)

    def test_a_contract_path_below_a_misplaced_archive_is_refused(self) -> None:
        """Rooted at the master folder, the contract check alone reads the
        last Data/Archive in this path and allows it."""
        # CHANGED (2026-10-02, the ready-items build): the path went through
        # Data/Stata/archive, a valid archive now (the owner: "it should be
        # possible to create for Data/Original/Archive and
        # Data/Stata/Archive"). The path goes through the misplaced
        # Data/Stata/2022/archive. Below the valid archive, the nested
        # master folder is still refused.
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        before = tree(self.container)
        path = f"Data/Stata/2022/archive/{MASTER}/Data/Archive"
        out = tools.create_folder(path, confirm=self.no)
        self.assert_refused(out, f"the folder {path}", "Data/Stata/2022/archive",
                            before)
        path = f"Data/Stata/archive/{MASTER}/Data/Archive"
        out = tools.create_folder(path, confirm=self.no)
        self.assert_flag_text(
            out,
            f"refusing: the folder {path} puts {MASTER} inside a Data folder. "
            "A master or harmonized folder never sits inside Data or Doc. "
            "Nothing changed.", before)

    def test_a_new_data_archive_is_refused(self) -> None:
        # CHANGED (2026-10-06, archive rule): this test was
        # test_data_archive_is_still_created, and it expected "created:". The
        # owner, 2026-10-04: "It should not create the Archive in Data or Doc
        # top folders". A new Data/Archive is refused with the four places,
        # it asks nothing, and nothing changes.
        # CHANGED (2026-10-27, check audit): the refusal is a flag in the
        # panel now. A no changes nothing, and a yes makes the folder. The
        # owner's rule of 2026-10-01: flag a file operation, and do not
        # restrict it.
        (self.data / "Archive").rmdir()
        before = tree(self.container)
        out = self.tools.create_folder(f"{MASTER}/Data/Archive", confirm=self.no)
        self.assert_flag_text(
            out,
            f"refusing: the folder {MASTER}/Data/Archive is a new archive at "
            f"the top of Data. {RULE_SENTENCE} No tool creates a new "
            "Data/Archive or Doc/Archive. Nothing changed.", before)
        self.assertFalse((self.data / "Archive").exists())
        out = self.tools.create_folder(f"{MASTER}/Data/Archive",
                                       confirm=self.yes)
        self.assertTrue(out.startswith("created:"), out)
        self.assertTrue((self.data / "Archive").is_dir())

    def test_a_survey_copy_nested_in_stata_or_original_is_refused(self) -> None:
        """Rooted at the master folder, a one-level shift once passed.

        The contract check reads only the path after the master name, so
        Data/Stata/<master>/Data/Archive looked like Data/Archive.
        """
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        for path in (f"Data/Stata/{MASTER}/Data/Archive",
                     f"Data/Original/2024_delivery/{MASTER}/Data/Archive"):
            with self.subTest(path=path):
                before = tree(self.container)
                out = tools.create_folder(path, confirm=self.no)
                self.assert_refused(out, f"the folder {path}", path, before)

    def test_a_master_folder_inside_data_or_doc_is_refused(self) -> None:
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        for path, inside in ((f"Data/Stata/{MASTER}/Doc/Questionnaires", "Data"),
                             (f"Data/Original/2024_delivery/{HARMONIZED}/Data/Stata",
                              "Data"),
                             (f"Doc/{MASTER}/Data", "Doc"),
                             (f"data/stata/{MASTER}/Doc", "data")):
            with self.subTest(path=path):
                before = tree(self.container)
                # CHANGED (2026-10-27, check audit): the refusal is a flag
                # in the panel now, and a no changes nothing.
                out = tools.create_folder(path, confirm=self.no)
                name = next(part for part in path.split("/")
                            if part in (MASTER, HARMONIZED))
                self.assert_flag_text(
                    out,
                    f"refusing: the folder {path} puts {name} inside a {inside} "
                    "folder. A master or harmonized folder never sits inside "
                    "Data or Doc. Nothing changed.", before)

    def test_contract_folders_are_still_created_from_every_root(self) -> None:
        """The other direction: the master, the survey and a folder of surveys."""
        # CHANGED (2026-10-06, archive rule): the folder was Data/Archive.
        # The owner, 2026-10-04: "It should not create the Archive in Data or
        # Doc top folders". The data archive is Data/Original/Archive.
        (self.data / "Original" / "Archive").rmdir()
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        out = tools.create_folder("Data/Original/Archive", confirm=self.yes)
        self.assertTrue(out.startswith("created:"), out)
        self.assertTrue((self.data / "Original" / "Archive").is_dir())
        out = self.tools.create_folder(f"{MASTER}/Doc/Questionnaires", confirm=self.yes)
        self.assertTrue(out.startswith("created:"), out)
        many = SurveyTools(self.container.parent, metadata_dir=self.meta)
        out = many.create_folder(f"GEO_2024_LFS/{MASTER}/Doc/Technical",
                                 confirm=self.yes)
        self.assertTrue(out.startswith("created:"), out)
        self.assertTrue((self.master / "Doc" / "Technical").is_dir())
        # CHANGED (2026-10-06, archive rule): the folder was Doc/Archive. The
        # owner, 2026-10-04: "It should be permitted to do that for
        # Doc/Technical". The document archive is Doc/Technical/Archive.
        out = many.create_folder(f"GEO_2024_LFS/{HARMONIZED}/Doc/Technical/Archive",
                                 confirm=self.yes)
        self.assertTrue(out.startswith("created:"), out)
        self.assertTrue((self.harmonized / "Doc" / "Technical" / "Archive").is_dir())


@contextlib.contextmanager
def stubbed_converter():
    """doc_check with a converter that always succeeds and writes the target."""
    dc = survey_tools._load_doc_check()
    assert dc is not None, "the docreview half of the repo is missing"

    def convert(source, target, converter):
        target.write_text("a converted copy")
        return ""

    with mock.patch.object(dc, "converter_for", return_value=("stubconv", None)), \
         mock.patch.object(dc, "convert_one", new=convert):
        yield dc


class TestConvertDocument(SurveyCase):

    def test_a_data_spreadsheet_keeps_its_original_in_original_archive(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): this test was
        # test_a_data_spreadsheet_would_make_a_misplaced_archive, and it
        # expected a refusal, because Data/Original/Archive was misplaced.
        # The owner: "In creating an archive, it should be possible to
        # create for Data/Original/Archive and Data/Stata/Archive". So the
        # conversion runs and the original goes there.
        (self.data / "Original" / "Archive").rmdir()
        (self.data / "Original" / "survey.xls").write_bytes(b"corrupted")
        with stubbed_converter():
            out = self.tools.convert_document(f"{MASTER}/Data/Original/survey.xls",
                                              confirm=self.yes)
        self.assertTrue(out.startswith("converted:"), out)
        self.assertTrue((self.data / "Original" / "survey.xlsx").exists())
        self.assertEqual(b"corrupted",
                         (self.data / "Original" / "Archive" / "survey.xls").read_bytes())
        self.assertFalse((self.data / "Original" / "survey.xls").exists())

    def test_a_spreadsheet_at_any_depth_below_original_or_stata_is_refused(self) -> None:
        """The tool made <subfolder>/Archive below Data/Original before."""
        delivery = self.data / "Original" / "2024_delivery"
        delivery.mkdir()
        (delivery / "survey.xls").write_bytes(b"corrupted")
        (self.data / "Stata" / "Archive_2022" / "notes.doc").write_bytes(b"old notes")
        for source, where in (
                (f"{MASTER}/Data/Original/2024_delivery/survey.xls",
                 f"{MASTER}/Data/Original/2024_delivery/Archive"),
                (f"{MASTER}/Data/Stata/Archive_2022/notes.doc",
                 f"{MASTER}/Data/Stata/Archive_2022/Archive")):
            with self.subTest(source=source):
                before = tree(self.container)
                with stubbed_converter():
                    out = self.tools.convert_document(source, confirm=self.no)
                # CHANGED (2026-10-27, check audit): the refusal told the
                # person to convert by hand (convert_rule_for). The flag
                # names the convention place, and a yes keeps the original
                # in the Archive beside the file.
                self.assert_refused(out, f"the original {source}", where, before)
        self.assertFalse((delivery / "Archive").exists())
        self.assertFalse((self.data / "Stata" / "Archive_2022" / "Archive").exists())

    def test_a_document_inside_a_misplaced_archive_is_refused(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): the document was in
        # Data/Stata/archive, a valid archive now (the owner: "it should be
        # possible to create for Data/Original/Archive and
        # Data/Stata/Archive"). It is in the misplaced
        # Data/Stata/2022/archive.
        (self.data / "Stata" / "2022" / "archive" / "notes.doc").write_bytes(b"old notes")
        before = tree(self.container)
        with stubbed_converter():
            out = self.tools.convert_document(
                f"{MASTER}/Data/Stata/2022/archive/notes.doc", confirm=self.no)
        self.assert_refused(out, f"{MASTER}/Data/Stata/2022/archive/notes.docx",
                            f"{MASTER}/Data/Stata/2022/archive", before)

    def test_a_document_in_a_retired_delivery_in_data_archive_still_converts(self) -> None:
        """Below a Data/Archive that comes first, nothing is misplaced."""
        kept = self.data / "Archive" / "2022_delivery" / "Data" / "Original"
        kept.mkdir(parents=True)
        (kept / "survey.xls").write_bytes(b"corrupted")
        with stubbed_converter():
            out = self.tools.convert_document(
                f"{MASTER}/Data/Archive/2022_delivery/Data/Original/survey.xls",
                confirm=self.yes)
        self.assertTrue(out.startswith("converted:"), out)
        self.assertTrue((kept / "survey.xlsx").exists())
        self.assertTrue((kept / "Archive" / "survey.xls").exists())

    def test_a_document_in_doc_still_converts(self) -> None:
        (self.master / "Doc" / "report.rtf").write_text("{\\rtf1 report}")
        with stubbed_converter():
            out = self.tools.convert_document(f"{MASTER}/Doc/report.rtf",
                                              confirm=self.yes)
        self.assertTrue(out.startswith("converted:"), out)
        self.assertTrue((self.master / "Doc" / "report.docx").exists())
        # CHANGED (2026-10-06, archive rule): the original went to
        # Doc/Archive. The owner chose "Doc/Technical/Archive" for an
        # original whose folder is not known, and said, 2026-10-04: "It
        # should not create the Archive in Data or Doc top folders".
        self.assertTrue((self.master / "Doc" / "Technical" / "Archive"
                         / "report.rtf").exists())
        self.assertFalse((self.master / "Doc" / "Archive").exists())


class TestPdfTools(SurveyCase):

    def setUp(self) -> None:
        super().setUp()
        try:
            import pypdf  # noqa: F401, PLC0415
        except ImportError:  # pragma: no cover - depends on the machine
            self.skipTest("pypdf is needed to write the PDFs")
        # CHANGED (2026-10-02, the ready-items build): the PDFs were in
        # Data/Stata/archive, a valid archive now (the owner: "it should be
        # possible to create for Data/Original/Archive and
        # Data/Stata/Archive"). They are in the misplaced
        # Data/Stata/2022/archive, and test_split_inside_stata_archive_works
        # writes into the valid one.
        self.archive = self.data / "Stata" / "2022" / "archive"
        blank_pdf(self.archive / "a.pdf")
        blank_pdf(self.archive / "b.pdf")
        blank_pdf(self.data / "Stata" / "archive" / "c.pdf")
        blank_pdf(self.master / "Doc" / "a.pdf")
        blank_pdf(self.master / "Doc" / "b.pdf")

    def test_a_split_inside_a_misplaced_archive_is_refused(self) -> None:
        before = tree(self.container)
        out = self.tools.split_pdf(f"{MASTER}/Data/Stata/2022/archive/a.pdf", "1",
                                   "a_page1.pdf", confirm=self.no)
        self.assert_refused(out, f"{MASTER}/Data/Stata/2022/archive/a_page1.pdf",
                            f"{MASTER}/Data/Stata/2022/archive", before)

    def test_a_merge_inside_a_misplaced_archive_is_refused(self) -> None:
        before = tree(self.container)
        out = self.tools.merge_pdfs([f"{MASTER}/Data/Stata/2022/archive/a.pdf",
                                     f"{MASTER}/Doc/b.pdf"], "ab.pdf",
                                    confirm=self.no)
        self.assert_refused(out, f"{MASTER}/Data/Stata/2022/archive/ab.pdf",
                            f"{MASTER}/Data/Stata/2022/archive", before)

    def test_split_inside_stata_archive_works(self) -> None:
        out = self.tools.split_pdf(f"{MASTER}/Data/Stata/archive/c.pdf", "1",
                                   "c_page1.pdf", confirm=self.yes)
        self.assertTrue(out.startswith("wrote "), out)
        self.assertTrue((self.data / "Stata" / "archive" / "c_page1.pdf").exists())

    def test_split_and_merge_in_doc_still_work(self) -> None:
        out = self.tools.split_pdf(f"{MASTER}/Doc/a.pdf", "1", "a_page1.pdf",
                                   confirm=self.yes)
        self.assertTrue(out.startswith("wrote "), out)
        out = self.tools.merge_pdfs([f"{MASTER}/Doc/a.pdf",
                                     f"{MASTER}/Data/Stata/2022/archive/b.pdf"],
                                    "ab.pdf", confirm=self.yes)
        self.assertTrue(out.startswith("wrote "), out)
        self.assertTrue((self.master / "Doc" / "ab.pdf").exists())


# REMOVED (2026-09-18, the merge into harmonization-prep-2):
# TestRunStataNamesAFileInAMisplacedArchive, three tests of the run_stata
# reply. run_stata is retired there, so the notice it tested did not come
# across. run_assembly_do saves only under Work.
NESSTAR_DDI = ('<codeBook><fileDscr ID="F1"><fileTxt /></fileDscr>'
               '<var name="pid" files="F1"><labl>Person ID</labl></var></codeBook>')


class TestNesstarOutputInAMisplacedArchive(SurveyCase):
    """convert_nesstar_to_dta through the real chat dispatch.

    The registry asks the person before the tool runs, and the tool creates
    its output folder before the parser runs. The parser is a stub that
    raises, because nesstar_converter is not installed here. A call whose
    resolution passed therefore reaches the parser and fails there.
    """

    def setUp(self) -> None:
        super().setUp()
        (self.data / "Original" / "Archive").rmdir()
        (self.data / "Original" / "survey.Nesstar").write_bytes(b"NESSTARTsource")
        (self.data / "Original" / "ddi.xml").write_text(NESSTAR_DDI, encoding="utf-8")
        _, self.dispatch = rc.build_tools(self.meta, None, survey_root=self.container)
        stub = type(sys)("nesstar_converter")

        def convert_nesstar(*args, **kwargs):
            raise RuntimeError("the stub parser stops here")

        stub.convert_nesstar = convert_nesstar
        modules = mock.patch.dict(sys.modules, {"nesstar_converter": stub})
        modules.start()
        self.addCleanup(modules.stop)
        ask = mock.patch.object(rc.ui, "ask", side_effect=self.yes)
        ask.start()
        self.addCleanup(ask.stop)

    def convert(self, **extra) -> str:
        return self.dispatch("convert_nesstar_to_dta", {
            "input_path": f"{MASTER}/Data/Original/survey.Nesstar", **extra})

    def test_an_output_folder_in_a_misplaced_archive_is_refused(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): the outputs
        # Data/Original/Archive and the harmonized Data/Stata/ARCHIVE/2022
        # are in valid archives now (the owner: "it should be possible to
        # create for Data/Original/Archive and Data/Stata/Archive"). Two
        # misplaced outputs one level deeper take their place, and the rule
        # sentence names the three archives.
        for output, where in (
                (f"{MASTER}/Data/Original/2024_delivery/Archive",
                 f"{MASTER}/Data/Original/2024_delivery/Archive"),
                (f"{HARMONIZED}/Data/Stata/2022/ARCHIVE/q1",
                 f"{HARMONIZED}/Data/Stata/2022/ARCHIVE"),
                (f"{MASTER}/Data/Stata/2022/archive", f"{MASTER}/Data/Stata/2022/archive")):
            with self.subTest(output=output):
                before = tree(self.container)
                out = self.convert(output_directory=output)
                self.assertEqual(
                    f"refusing: the .dta files of convert_nesstar_to_dta would "
                    f"land in {where}. {RULE_SENTENCE} "
                    "Converted files of the current delivery belong in "
                    "Data/Stata. Retired data files belong in "
                    # CHANGED (2026-10-06, archive rule): this was
                    # <master>/Data/Archive. The owner, 2026-10-04: "It
                    # should not create the Archive in Data or Doc top
                    # folders".
                    f"{home_of(where)}. Nothing changed.", out)
                self.assertEqual([], self.asked)
                self.assertEqual([], self.panels)
                self.assertEqual(before, tree(self.container))
                self.assertEqual([], self.records())
        self.assertFalse(
            (self.harmonized / "Data" / "Stata" / "2022" / "ARCHIVE" / "q1").exists())
        self.assertFalse((self.data / "Original" / "2024_delivery").exists())

    def test_an_output_folder_in_a_valid_archive_reaches_the_parser(self) -> None:
        for output in (f"{MASTER}/Data/Original/Archive",
                       f"{MASTER}/Data/Stata/archive/2022"):
            with self.subTest(output=output):
                asked = len(self.asked)
                out = json.loads(self.convert(output_directory=output))
                self.assertFalse(out["ok"])
                self.assertIn("the stub parser stops here", out["error"])
                self.assertEqual(asked + 1, len(self.asked))

    def test_the_default_and_data_stata_still_pass_resolution(self) -> None:
        for extra in ({}, {"output_directory": f"{MASTER}/Data/Stata"},
                      {"output_directory": f"{MASTER}/Data/Stata/Archive_2022"}):
            with self.subTest(extra=extra):
                asked = len(self.asked)
                out = json.loads(self.convert(**extra))
                self.assertFalse(out["ok"])
                self.assertIn("The Nesstar parser failed", out["error"])
                self.assertIn("the stub parser stops here", out["error"])
                self.assertEqual(asked + 1, len(self.asked))
        self.assertFalse((self.data / "Original" / "Archive").exists())

    def nested_source(self, *parts: str) -> str:
        """A Nesstar source in <M>/Data/Original of a survey copy kept below
        the given parts of Data, with its DDI beside it."""
        folder = self.data.joinpath(*parts, MASTER, "Data", "Original")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "old.Nesstar").write_bytes(b"NESSTARTsource")
        (folder / "ddi.xml").write_text(NESSTAR_DDI, encoding="utf-8")
        return (folder / "old.Nesstar").relative_to(self.container).as_posix()

    def test_the_default_output_in_a_misplaced_archive_is_refused(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): the survey copies were
        # below Data/Original/archive and Data/Stata/archive, which are
        # valid archives now (the owner: "it should be possible to create
        # for Data/Original/Archive and Data/Stata/Archive"). They are one
        # level deeper, and test_a_default_output_below_a_folder_archive_
        # reaches_the_parser keeps the old places in the other direction.
        for parts, where in (
                (("Original", "2024_delivery", "archive"),
                 f"{MASTER}/Data/Original/2024_delivery/archive"),
                (("Stata", "2022", "archive", "old"), f"{MASTER}/Data/Stata/2022/archive")):
            with self.subTest(parts=parts):
                source = self.nested_source(*parts)
                before = tree(self.container)
                out = self.dispatch("convert_nesstar_to_dta",
                                    {"input_path": source})
                self.assertEqual(
                    f"refusing: the .dta files of convert_nesstar_to_dta would "
                    f"land in {where}. {RULE_SENTENCE} "
                    "Converted files of the current delivery belong in "
                    "Data/Stata. Retired data files belong in "
                    # CHANGED (2026-10-06, archive rule): this was
                    # <master>/Data/Archive. The owner, 2026-10-04: "It
                    # should not create the Archive in Data or Doc top
                    # folders".
                    f"{home_of(where)}. Nothing changed.", out)
                self.assertEqual([], self.asked)
                self.assertEqual([], self.panels)
                self.assertEqual(before, tree(self.container))
                self.assertEqual([], self.records())

    def test_a_default_output_below_data_archive_still_reaches_the_parser(self) -> None:
        source = self.nested_source("Archive", "2019")
        out = json.loads(self.dispatch("convert_nesstar_to_dta",
                                       {"input_path": source}))
        self.assertFalse(out["ok"])
        self.assertIn("the stub parser stops here", out["error"])
        self.assertEqual(1, len(self.asked))

    def test_a_default_output_below_a_folder_archive_reaches_the_parser(self) -> None:
        for parts in (("Original", "archive"), ("Stata", "archive", "old")):
            with self.subTest(parts=parts):
                asked = len(self.asked)
                source = self.nested_source(*parts)
                out = json.loads(self.dispatch("convert_nesstar_to_dta",
                                               {"input_path": source}))
                self.assertFalse(out["ok"])
                self.assertIn("the stub parser stops here", out["error"])
                self.assertEqual(asked + 1, len(self.asked))



class TestThePromptCarriesTheRule(unittest.TestCase):

    def test_the_system_prompt_states_the_fourth_rule(self) -> None:
        text = " ".join(rc.SYSTEM.split())
        self.assertIn("Four rules from those contracts are worth carrying", text)
        self.assertNotIn("Three rules from those contracts", text)
        # CHANGED (2026-10-01, any file type in Data/Archive): the line
        # said "It holds data files retired from the current delivery". The
        # owner: "I got error ealrier that only certain types of files can
        # be moved to Data/Archive. I dont like restrictions like that". It
        # now says that a data archive takes any file type, and the old
        # wording must be gone. The rest of the rule stays pinned.
        # CHANGED (2026-10-06, archive rule): the rule named Data/Archive as
        # the data archive that create_folder makes, said that the contract
        # names only Data/Archive, and told the person to move the files of
        # a misplaced archive "to one of the three archives". The owner,
        # 2026-10-04: "It should be permitted to do that for Doc/Technical,
        # Doc/Questionnaire, Data/Original, Data/Stata. It should not create
        # the Archive in Data or Doc top folders". The rule names the four
        # places and the move of each kind of file, and the old sentences
        # must be gone.
        self.assertIn("An Archive folder sits directly inside the folder of "
                      "the files it holds: Data/Original/Archive, "
                      "Data/Stata/Archive, Doc/Technical/Archive and "
                      "Doc/Questionnaires/Archive, with Archive in any "
                      "capitals.", text)
        self.assertIn("No tool creates a new Data/Archive or Doc/Archive. An "
                      "old Data/Archive or Doc/Archive that a survey already "
                      "has stays: no step reads it, and nothing moves out of "
                      "it.", text)
        self.assertIn("A data file retired from the current delivery goes "
                      "into the Archive of its own folder: "
                      "Data/Original/Archive or Data/Stata/Archive, in the "
                      "master folder only. move_file accepts every file type "
                      "for them.", text)
        self.assertNotIn("It holds data files retired", text)
        self.assertIn("create_folder makes the four archives, and move_file "
                      "and copy_file put files into them.", text)
        self.assertIn("An archive folder deeper inside Data/Original or "
                      "Data/Stata, such as Data/Stata/2022/archive, is "
                      "misplaced: tell the person to move its files to the "
                      "Archive of that folder, and never propose creating an "
                      "archive folder anywhere else.", text)
        self.assertNotIn("An archive folder inside Data/Original or "
                         "Data/Stata is misplaced", text)
        self.assertNotIn("The contract names only Data/Archive", text)
        self.assertNotIn("create_folder makes all three archives", text)

    def test_the_survey_tools_say_they_refuse(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): each sentence said
        # "an archive folder in Data/Original or Data/Stata", and
        # convert_document refused "a file at any depth below Data/Original
        # or Data/Stata". The owner: "it should be possible to create for
        # Data/Original/Archive and Data/Stata/Archive". The sentences say
        # "a misplaced archive folder" and name the two valid archives.
        text = " ".join(rc.SURVEY_ADDENDUM.split())
        # CHANGED (2026-10-27, check audit): the sentences said that the
        # tools refuse these places. They flag them now, ask "Are you
        # sure?", and act on a typed yes. The owner's rule of 2026-10-01:
        # flag a file operation, and do not restrict it.
        self.assertIn("flag a file or a folder that would go inside a "
                      "misplaced archive folder in Data/Original or "
                      "Data/Stata: any folder named archive there, at any "
                      "depth, except Data/Original/Archive and "
                      "Data/Stata/Archive themselves.", text)
        # CHANGED (2026-10-06, archive rule): added. The owner, 2026-10-04:
        # "It should not create the Archive in Data or Doc top folders".
        self.assertIn("They also flag a new Data/Archive or Doc/Archive",
                      text)
        self.assertIn("and the tool acts on a typed yes.", text)
        self.assertNotIn("They also refuse to create a new Data/Archive",
                         text)
        self.assertIn("It refuses an output_directory inside a misplaced "
                      "archive folder in Data/Original or Data/Stata, with no "
                      "question asked.", text)
        # CHANGED (2026-10-06, archive rule): the sentence ended "because its
        # Archive folder would be misplaced." The owner, 2026-10-04: "It
        # should not create the Archive in Data or Doc top folders". It also
        # names the refusal of a file directly in Data.
        # CHANGED (2026-10-27, check audit): convert_document refused such a
        # file. It flags it now and acts on a typed yes.
        self.assertIn("a file directly in Data/Original or Data/Stata keeps "
                      "it in Data/Original/Archive or Data/Stata/Archive. "
                      "For a file in a subfolder of Data/Original or "
                      "Data/Stata, or a file directly in Data, its Archive "
                      "folder would be misplaced or a new Data/Archive: "
                      "convert_document flags it and asks \"Are you sure?\", "
                      "and it acts on a typed yes.", text)
        self.assertNotIn("convert_document refuses a file at any depth", text)
        system = " ".join(rc.SYSTEM.split())
        self.assertIn("never inside a misplaced archive folder in "
                      "Data/Original or Data/Stata", system)
        schemas = {tool["name"]: tool for tool in survey_tools.tool_schemas()}
        # CHANGED (2026-10-06, archive rule): the descriptions said "an
        # archive folder belongs directly in Data, Data/Original or
        # Data/Stata" and "Data/Archive, Data/Original/Archive and
        # Data/Stata/Archive take any file". The owner, 2026-10-04: "It
        # should not create the Archive in Data or Doc top folders".
        for name in ("move_file", "rename_file"):
            self.assertIn("an Archive folder sits directly inside the folder "
                          "of the files it holds",
                          schemas[name]["description"])
            self.assertNotIn("belongs directly in Data,",
                             schemas[name]["description"])
        self.assertIn("Data/Original/Archive and Data/Stata/Archive take any "
                      "file retired from that folder",
                      schemas["move_file"]["description"])


if __name__ == "__main__":
    unittest.main()
