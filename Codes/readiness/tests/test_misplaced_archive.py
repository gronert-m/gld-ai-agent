"""Tests for the misplaced data archive rule in the chat.

Angelo's rule: the only data archive is Data/Archive, directly inside Data
of the master folder. A folder named archive, in any capitals, inside
Data/Original or Data/Stata is misplaced, at any depth. The steps do not
skip it, so a file that the chat puts there stays in the run. The person
must move such files to Data/Archive.

Four things are tested here, each in both directions:

1. The rule itself, in _misplaced_data_archive. It matches archive in any
   capitals at any depth below Data/Original or Data/Stata, in the master
   and the harmonized folder. A Data/Archive below Data/Original or
   Data/Stata is misplaced too. It does not match Archive_2022, archives,
   Data/Archive, or a place below a Data/Archive that comes first.
2. move_file and rename_file refuse a destination inside a misplaced
   archive. The refusal names the file and the convention place. It asks
   no question, and nothing changes on disk or in the records. A move into
   Data/Archive, and a move out of a misplaced archive, still work.
3. The other tools that write under Data: create_folder, convert_document,
   split_pdf, merge_pdfs, and convert_nesstar_to_dta through the chat
   dispatch refuse the same places. create_folder also refuses a master
   folder nested inside Data or Doc. run_stata cannot be refused by path
   before it runs, so its reply names a file that the run added inside a
   misplaced archive.
4. The chat prompt carries the rule.

rename_file tests the destination only, like move_file. A rename keeps the
file in its folder, so a rename inside a misplaced archive is always
refused, and a rename anywhere else is not affected.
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

import readiness_chat as rc  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

MASTER = "GEO_2024_LFS_V01_M"
HARMONIZED = "GEO_2024_LFS_V01_M_V01_A_GLD"
RULE = ("Archive folders belong directly in Data. The convention place is "
        f"{MASTER}/Data/Archive. Nothing changed.")
# convert_document cannot put the original into Data/Archive, so its
# refusal for the original tells the person to do the work by hand.
CONVERT_RULE = ("Archive folders belong directly in Data. This tool cannot keep "
                "the original there. Save a readable copy by hand, and move the "
                f"original to {MASTER}/Data/Archive. Nothing changed.")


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

    def test_an_archive_below_original_or_stata_is_misplaced(self) -> None:
        for rel, expected in (
                (f"{MASTER}/Data/Stata/archive", f"{MASTER}/Data/Stata/archive"),
                (f"{MASTER}/Data/Original/Archive", f"{MASTER}/Data/Original/Archive"),
                (f"{MASTER}/Data/Stata/ARCHIVE/2022", f"{MASTER}/Data/Stata/ARCHIVE"),
                (f"{MASTER}/Data/Stata/archive/2022/q1", f"{MASTER}/Data/Stata/archive"),
                (f"{HARMONIZED}/Data/Stata/archive", f"{HARMONIZED}/Data/Stata/archive"),
                (f"{MASTER}/data/stata/Archive", f"{MASTER}/data/stata/Archive"),
                # At any depth. This case was in the other list until the
                # rule covered every depth.
                (f"{MASTER}/Data/Stata/2022/archive", f"{MASTER}/Data/Stata/2022/archive"),
                (f"{MASTER}/Data/Stata/2022/archive/q1", f"{MASTER}/Data/Stata/2022/archive"),
                (f"{MASTER}/Data/Original/2024_delivery/Archive",
                 f"{MASTER}/Data/Original/2024_delivery/Archive"),
                (f"{MASTER}/Data/Stata/Archive_2022/Archive",
                 f"{MASTER}/Data/Stata/Archive_2022/Archive"),
                (f"{MASTER}/Data/Stata/archive/old/Archive", f"{MASTER}/Data/Stata/archive"),
                (f"{HARMONIZED}/Data/Stata/ARCHIVE/2022", f"{HARMONIZED}/Data/Stata/ARCHIVE")):
            with self.subTest(rel=rel):
                self.assertEqual(expected, self.misplaced(rel))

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
                self.assertEqual(f"{MASTER}/Data/Archive",
                                 survey_tools._data_archive_home(*found))
        data = self.ROOT / MASTER / "Data"
        self.assertEqual((data / "Stata" / "archive", data),
                         survey_tools._find_misplaced_archive(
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
        master = self.ROOT / MASTER
        found = survey_tools._misplaced_data_archive(
            master, master / "Data" / "Stata" / "archive" / "2022")
        self.assertEqual(master / "Data" / "Stata" / "archive", found)
        data = master / "Data"
        found = survey_tools._misplaced_data_archive(
            data, data / "Original" / "Archive")
        self.assertEqual(data / "Original" / "Archive", found)

    def test_a_place_outside_the_root_is_not_judged(self) -> None:
        self.assertIsNone(survey_tools._misplaced_data_archive(
            self.ROOT / MASTER, Path("/elsewhere/Data/Stata/archive")))

    def test_the_convention_place_names_the_master_folder(self) -> None:
        home = survey_tools._data_archive_home
        self.assertEqual(f"{MASTER}/Data/Archive",
                         home(self.ROOT / MASTER / "Data" / "Stata" / "archive"))
        self.assertEqual(f"{MASTER}/Data/Archive",
                         home(self.ROOT / HARMONIZED / "Data" / "Stata" / "archive"))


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
        for folder in ("Original", "Stata", "Stata/archive", "Stata/Archive_2022",
                       "Stata/archives", "Original/Archive", "Stata/archive/2022",
                       "Archive"):
            (self.data / folder).mkdir(parents=True, exist_ok=True)
        (self.harmonized / "Data" / "Stata" / "archive").mkdir(parents=True)
        (self.master / "Doc").mkdir()
        (self.data / "Stata" / "hh.dta").write_bytes(b"delivered")
        (self.data / "Stata" / "archive" / "LFS_2022.dta").write_bytes(b"retired")
        self.meta = base / "meta"
        self.meta.mkdir()
        self.tools = SurveyTools(self.container, metadata_dir=self.meta)
        self.asked: list[str] = []
        self.panels: list[str] = []
        panel = mock.patch.object(survey_tools.ui, "confirm_panel",
                                  side_effect=lambda action, lines:
                                  self.panels.append(action))
        panel.start()
        self.addCleanup(panel.stop)

    def yes(self, prompt: str) -> str:
        self.asked.append(prompt)
        return "yes"

    def records(self) -> list[str]:
        """The files the tools write when a change or a decline happens."""
        return sorted(p.name for p in self.meta.iterdir())

    def assert_refused(self, out: str, subject: str, where: str,
                       before: dict, rule: str = RULE) -> None:
        self.assertEqual(f"refusing: {subject} would land in {where}. {rule}", out)
        self.assertEqual([], self.asked)
        self.assertEqual([], self.panels)
        self.assertEqual(before, tree(self.container))
        self.assertEqual([], self.records())


class TestMoveIntoAMisplacedArchiveIsRefused(SurveyCase):

    def test_each_misplaced_destination_is_refused(self) -> None:
        source = f"{MASTER}/Data/Stata/hh.dta"
        for destination, where in (
                (f"{MASTER}/Data/Stata/archive", f"{MASTER}/Data/Stata/archive"),
                (f"{MASTER}/Data/Original/Archive", f"{MASTER}/Data/Original/Archive"),
                (f"{MASTER}/Data/Stata/archive/2022", f"{MASTER}/Data/Stata/archive"),
                (f"{HARMONIZED}/Data/Stata/archive", f"{HARMONIZED}/Data/Stata/archive")):
            with self.subTest(destination=destination):
                before = tree(self.container)
                out = self.tools.move_file(source, destination, confirm=self.yes)
                self.assert_refused(out, source, where, before)

    def test_capitals_in_the_folder_name_are_refused(self) -> None:
        (self.data / "Stata" / "archive").rename(self.data / "Stata" / "ARCHIVE")
        before = tree(self.container)
        out = self.tools.move_file(f"{MASTER}/Data/Stata/hh.dta",
                                   f"{MASTER}/Data/Stata/ARCHIVE/2022",
                                   confirm=self.yes)
        self.assert_refused(out, f"{MASTER}/Data/Stata/hh.dta",
                            f"{MASTER}/Data/Stata/ARCHIVE", before)

    def test_a_chat_rooted_at_the_master_folder_is_refused_too(self) -> None:
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        before = tree(self.container)
        out = tools.move_file("Data/Stata/hh.dta", "Data/Stata/archive",
                              confirm=self.yes)
        self.assert_refused(out, "Data/Stata/hh.dta", "Data/Stata/archive", before)

    def test_an_archive_deeper_down_is_refused(self) -> None:
        (self.data / "Stata" / "2022" / "archive").mkdir(parents=True)
        (self.data / "Original" / "2024_delivery" / "old" / "ARCHIVE").mkdir(parents=True)
        source = f"{MASTER}/Data/Stata/hh.dta"
        for destination in (f"{MASTER}/Data/Stata/2022/archive",
                            f"{MASTER}/Data/Original/2024_delivery/old/ARCHIVE"):
            with self.subTest(destination=destination):
                before = tree(self.container)
                out = self.tools.move_file(source, destination, confirm=self.yes)
                self.assert_refused(out, source, destination, before)

    def test_a_data_archive_inside_stata_is_refused(self) -> None:
        nested = self.data / "Stata" / MASTER / "Data" / "Archive"
        nested.mkdir(parents=True)
        before = tree(self.container)
        destination = f"{MASTER}/Data/Stata/{MASTER}/Data/Archive"
        out = self.tools.move_file(f"{MASTER}/Data/Stata/hh.dta", destination,
                                   confirm=self.yes)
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
        self.moved(f"{MASTER}/Data/Stata/archive/LFS_2022.dta", f"{MASTER}/Data/Archive")
        self.assertEqual(b"retired",
                         (self.data / "Archive" / "LFS_2022.dta").read_bytes())
        self.assertFalse((self.data / "Stata" / "archive" / "LFS_2022.dta").exists())

    def test_similar_names_are_not_misplaced_archives(self) -> None:
        self.moved(f"{MASTER}/Data/Stata/hh.dta", f"{MASTER}/Data/Stata/Archive_2022")
        self.assertTrue((self.data / "Stata" / "Archive_2022" / "hh.dta").exists())
        self.moved(f"{MASTER}/Data/Stata/Archive_2022/hh.dta",
                   f"{MASTER}/Data/Stata/archives")
        self.assertTrue((self.data / "Stata" / "archives" / "hh.dta").exists())


class TestRenameInsideAMisplacedArchive(SurveyCase):

    def test_a_rename_inside_a_misplaced_archive_is_refused(self) -> None:
        before = tree(self.container)
        source = f"{MASTER}/Data/Stata/archive/LFS_2022.dta"
        out = self.tools.rename_file(source, "LFS_2022_old.dta", confirm=self.yes)
        self.assert_refused(out, f"{source}, renamed to LFS_2022_old.dta,",
                            f"{MASTER}/Data/Stata/archive", before)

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
        (self.data / "Original" / "Archive").rmdir()
        before = tree(self.container)
        out = self.tools.create_folder(f"{MASTER}/Data/Original/Archive",
                                       confirm=self.yes)
        self.assert_refused(out, f"the folder {MASTER}/Data/Original/Archive",
                            f"{MASTER}/Data/Original/Archive", before)

    def test_a_contract_path_below_a_misplaced_archive_is_refused(self) -> None:
        """Rooted at the master folder, the contract check alone reads the
        last Data/Archive in this path and allows it."""
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        before = tree(self.container)
        path = f"Data/Stata/archive/{MASTER}/Data/Archive"
        out = tools.create_folder(path, confirm=self.yes)
        self.assert_refused(out, f"the folder {path}", "Data/Stata/archive", before)

    def test_data_archive_is_still_created(self) -> None:
        (self.data / "Archive").rmdir()
        out = self.tools.create_folder(f"{MASTER}/Data/Archive", confirm=self.yes)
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
                out = tools.create_folder(path, confirm=self.yes)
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
                out = tools.create_folder(path, confirm=self.yes)
                name = next(part for part in path.split("/")
                            if part in (MASTER, HARMONIZED))
                self.assertEqual(
                    f"refusing: the folder {path} puts {name} inside a {inside} "
                    "folder. A master or harmonized folder never sits inside "
                    "Data or Doc. Nothing changed.", out)
                self.assertEqual([], self.asked)
                self.assertEqual([], self.panels)
                self.assertEqual(before, tree(self.container))
                self.assertEqual([], self.records())

    def test_contract_folders_are_still_created_from_every_root(self) -> None:
        """The other direction: the master, the survey and a folder of surveys."""
        (self.data / "Archive").rmdir()
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        out = tools.create_folder("Data/Archive", confirm=self.yes)
        self.assertTrue(out.startswith("created:"), out)
        self.assertTrue((self.data / "Archive").is_dir())
        out = self.tools.create_folder(f"{MASTER}/Doc/Questionnaires", confirm=self.yes)
        self.assertTrue(out.startswith("created:"), out)
        many = SurveyTools(self.container.parent, metadata_dir=self.meta)
        out = many.create_folder(f"GEO_2024_LFS/{MASTER}/Doc/Technical",
                                 confirm=self.yes)
        self.assertTrue(out.startswith("created:"), out)
        self.assertTrue((self.master / "Doc" / "Technical").is_dir())
        out = many.create_folder(f"GEO_2024_LFS/{HARMONIZED}/Doc/Archive",
                                 confirm=self.yes)
        self.assertTrue(out.startswith("created:"), out)
        self.assertTrue((self.harmonized / "Doc" / "Archive").is_dir())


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

    def test_a_data_spreadsheet_would_make_a_misplaced_archive(self) -> None:
        (self.data / "Original" / "Archive").rmdir()
        (self.data / "Original" / "survey.xls").write_bytes(b"corrupted")
        before = tree(self.container)
        with stubbed_converter():
            out = self.tools.convert_document(f"{MASTER}/Data/Original/survey.xls",
                                              confirm=self.yes)
        self.assert_refused(out, f"the original {MASTER}/Data/Original/survey.xls",
                            f"{MASTER}/Data/Original/Archive", before,
                            rule=CONVERT_RULE)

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
                    out = self.tools.convert_document(source, confirm=self.yes)
                self.assert_refused(out, f"the original {source}", where, before,
                                    rule=CONVERT_RULE)
        self.assertFalse((delivery / "Archive").exists())
        self.assertFalse((self.data / "Stata" / "Archive_2022" / "Archive").exists())

    def test_a_document_inside_a_misplaced_archive_is_refused(self) -> None:
        (self.data / "Stata" / "archive" / "notes.doc").write_bytes(b"old notes")
        before = tree(self.container)
        with stubbed_converter():
            out = self.tools.convert_document(
                f"{MASTER}/Data/Stata/archive/notes.doc", confirm=self.yes)
        self.assert_refused(out, f"{MASTER}/Data/Stata/archive/notes.docx",
                            f"{MASTER}/Data/Stata/archive", before)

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
        self.assertTrue((self.master / "Doc" / "Archive" / "report.rtf").exists())


class TestPdfTools(SurveyCase):

    def setUp(self) -> None:
        super().setUp()
        try:
            import pypdf  # noqa: F401, PLC0415
        except ImportError:  # pragma: no cover - depends on the machine
            self.skipTest("pypdf is needed to write the PDFs")
        self.archive = self.data / "Stata" / "archive"
        blank_pdf(self.archive / "a.pdf")
        blank_pdf(self.archive / "b.pdf")
        blank_pdf(self.master / "Doc" / "a.pdf")
        blank_pdf(self.master / "Doc" / "b.pdf")

    def test_a_split_inside_a_misplaced_archive_is_refused(self) -> None:
        before = tree(self.container)
        out = self.tools.split_pdf(f"{MASTER}/Data/Stata/archive/a.pdf", "1",
                                   "a_page1.pdf", confirm=self.yes)
        self.assert_refused(out, f"{MASTER}/Data/Stata/archive/a_page1.pdf",
                            f"{MASTER}/Data/Stata/archive", before)

    def test_a_merge_inside_a_misplaced_archive_is_refused(self) -> None:
        before = tree(self.container)
        out = self.tools.merge_pdfs([f"{MASTER}/Data/Stata/archive/a.pdf",
                                     f"{MASTER}/Doc/b.pdf"], "ab.pdf",
                                    confirm=self.yes)
        self.assert_refused(out, f"{MASTER}/Data/Stata/archive/ab.pdf",
                            f"{MASTER}/Data/Stata/archive", before)

    def test_split_and_merge_in_doc_still_work(self) -> None:
        out = self.tools.split_pdf(f"{MASTER}/Doc/a.pdf", "1", "a_page1.pdf",
                                   confirm=self.yes)
        self.assertTrue(out.startswith("wrote "), out)
        out = self.tools.merge_pdfs([f"{MASTER}/Doc/a.pdf",
                                     f"{MASTER}/Data/Stata/archive/b.pdf"],
                                    "ab.pdf", confirm=self.yes)
        self.assertTrue(out.startswith("wrote "), out)
        self.assertTrue((self.master / "Doc" / "ab.pdf").exists())


class TestRunStataNamesAFileInAMisplacedArchive(SurveyCase):
    """run_guarded is mocked. The inventory diff is what the reply reads."""

    def run_with_added(self, added: list[str]) -> str:
        result = {
            "exit": 0, "log_path": "/scratch/x.log", "log_tail": "",
            "flagged_lines": [], "timed_out": False, "refused": False,
            "data_readonly_window": {"applied": True, "paths": 1},
            "inventory_diff": {"added": added, "removed": [], "changed": []},
            "code_sha256": "ab" * 32, "staged_do": "/scratch/x.do",
            "r_codes": [], "scratch_created": [], "duration_seconds": 0.1,
        }
        with mock.patch.object(SurveyTools, "_stata_exe", return_value="/fake/stata"), \
             mock.patch.object(survey_tools.ui, "gate_confirm", return_value=True), \
             mock.patch.object(survey_tools.stata_exec, "run_guarded",
                               return_value=result):
            return self.tools.run_stata(code="describe", confirm=self.yes)

    def test_a_file_added_inside_a_misplaced_archive_is_named(self) -> None:
        added = [f"{MASTER}/Data/Stata/archive/out.csv",
                 f"{HARMONIZED}/Data/Stata/archive/log.smcl"]
        out = self.run_with_added(added)
        self.assertIn(f"IN A MISPLACED ARCHIVE: {MASTER}/Data/Stata/archive/"
                      f"out.csv, {HARMONIZED}/Data/Stata/archive/log.smcl. "
                      "Archive folders belong directly in Data. Move these "
                      f"files to {MASTER}/Data/Archive.", out)

    def test_a_file_added_deeper_down_names_the_master_data_archive(self) -> None:
        out = self.run_with_added([f"{MASTER}/Data/Stata/2022/archive/out.csv"])
        self.assertIn(f"IN A MISPLACED ARCHIVE: {MASTER}/Data/Stata/2022/archive/"
                      "out.csv. Archive folders belong directly in Data. Move "
                      f"these files to {MASTER}/Data/Archive.", out)

    def test_a_file_added_elsewhere_gets_no_notice(self) -> None:
        out = self.run_with_added([f"{MASTER}/Data/Archive/out.csv",
                                   f"{MASTER}/Data/Stata/Archive_2022/out.csv"])
        self.assertIn("CHANGED OUTSIDE WORK", out)
        self.assertNotIn("MISPLACED ARCHIVE", out)
        self.assertNotIn(survey_tools.ARCHIVE_RULE, out)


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
        for output, where in (
                (f"{MASTER}/Data/Original/Archive", f"{MASTER}/Data/Original/Archive"),
                (f"{HARMONIZED}/Data/Stata/ARCHIVE/2022", f"{HARMONIZED}/Data/Stata/ARCHIVE"),
                (f"{MASTER}/Data/Stata/2022/archive", f"{MASTER}/Data/Stata/2022/archive")):
            with self.subTest(output=output):
                before = tree(self.container)
                out = self.convert(output_directory=output)
                self.assertEqual(
                    f"refusing: the .dta files of convert_nesstar_to_dta would "
                    f"land in {where}. Archive folders belong directly in Data. "
                    "Converted files of the current delivery belong in "
                    "Data/Stata. Retired data files belong in "
                    f"{MASTER}/Data/Archive. Nothing changed.", out)
                self.assertEqual([], self.asked)
                self.assertEqual([], self.panels)
                self.assertEqual(before, tree(self.container))
                self.assertEqual([], self.records())
        self.assertFalse((self.data / "Original" / "Archive").exists())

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
        for parts, where in (
                (("Original", "archive"), f"{MASTER}/Data/Original/archive"),
                (("Stata", "archive", "old"), f"{MASTER}/Data/Stata/archive")):
            with self.subTest(parts=parts):
                source = self.nested_source(*parts)
                before = tree(self.container)
                out = self.dispatch("convert_nesstar_to_dta",
                                    {"input_path": source})
                self.assertEqual(
                    f"refusing: the .dta files of convert_nesstar_to_dta would "
                    f"land in {where}. Archive folders belong directly in Data. "
                    "Converted files of the current delivery belong in "
                    "Data/Stata. Retired data files belong in "
                    f"{MASTER}/Data/Archive. Nothing changed.", out)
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



class TestThePromptCarriesTheRule(unittest.TestCase):

    def test_the_system_prompt_states_the_fourth_rule(self) -> None:
        text = " ".join(rc.SYSTEM.split())
        self.assertIn("Four rules from those contracts are worth carrying", text)
        self.assertNotIn("Three rules from those contracts", text)
        self.assertIn("Data/Archive sits directly inside Data of the master "
                      "folder. It holds data files retired from the current "
                      "delivery, and no step reads it.", text)
        self.assertIn("An archive folder inside Data/Original or Data/Stata is "
                      "misplaced: tell the person to move its files to "
                      "Data/Archive, and never propose creating an archive "
                      "folder for data anywhere else.", text)

    def test_the_survey_tools_say_they_refuse(self) -> None:
        text = " ".join(rc.SURVEY_ADDENDUM.split())
        self.assertIn("refuse to put a file or a folder inside an archive "
                      "folder in Data/Original or Data/Stata", text)
        self.assertIn("inside an archive folder in Data/Original or Data/Stata, "
                      "at any depth.", text)
        self.assertIn("It refuses an output_directory inside an archive folder "
                      "in Data/Original or Data/Stata, with no question asked.",
                      text)
        self.assertIn("convert_document refuses a file at any depth below "
                      "Data/Original or Data/Stata. A person converts that file "
                      "by hand and moves the original to Data/Archive.", text)
        system = " ".join(rc.SYSTEM.split())
        self.assertIn("never inside an archive folder in Data/Original or "
                      "Data/Stata", system)
        schemas = {tool["name"]: tool for tool in survey_tools.tool_schemas()}
        for name in ("move_file", "rename_file"):
            self.assertIn("archive folders belong directly in Data",
                          schemas[name]["description"])


if __name__ == "__main__":
    unittest.main()
