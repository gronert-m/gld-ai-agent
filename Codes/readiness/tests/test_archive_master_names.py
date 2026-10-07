"""Tests for the archive rule with a master folder of any name.

Added 2026-10-06 (archive rule, check round 3). The owner, 2026-10-04: "It
should be permitted to do that for Doc/Technical, Doc/Questionnaire,
Data/Original, Data/Stata. It should not create the Archive in Data or Doc
top folders".

The chat found the Data and Doc folders of a survey by the name of the
master folder (CCC_YYYY_Survey_V##_M). A master folder with another name,
such as GEO_2024_LFS_M (no version) or GEO_2024_LFS_HH_V01_M (an underscore
in the survey part), failed that test in a chat rooted at the survey
folder, as run_readiness roots it. The pipeline still takes such a folder
as the master: find_doc_dir takes */Doc, and the data check takes any
folder that ends in _M. So convert_document made a new Doc/Archive and
Data/Archive there, and create_folder refused the four valid archives.

Now the real folders decide. Each test runs on invented surveys with a
normal master name and four other names, in a chat rooted at the survey
folder and in a chat rooted at the master folder. Each part is tested in
both directions: the four archives work, and no new Data/Archive or
Doc/Archive appears.

No model call and no network call. The converter is a stub.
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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import readiness_rule  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

# The normal name, then the names that the name pattern does not match.
NORMAL = "GEO_2024_LFS_V01_M"
MASTERS = (NORMAL, "GEO_2024_LFS_M", "GEO_2024_LFS_HH_V01_M",
           "GEO_2024_LFS_A_V01_M", "GEO_2024_LFS_V01_m")
FOUR = ("Data/Original/Archive", "Data/Stata/Archive",
        "Doc/Technical/Archive", "Doc/Questionnaires/Archive")
RULE = ("An Archive folder sits directly inside the folder of the files it "
        "holds: Data/Original/Archive, Data/Stata/Archive, "
        "Doc/Technical/Archive or Doc/Questionnaires/Archive.")
NO_TOP = "No tool creates a new Data/Archive or Doc/Archive."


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


def top_archives(base: Path) -> list[str]:
    """Every new top archive below ``base``: a folder named archive, in any
    capitals, directly in the Data or Doc folder of a master or harmonized
    folder. Those two folders are the children of the survey folder
    GEO_2024_LFS."""
    found = []
    for survey in base.rglob("GEO_2024_LFS"):
        for holder in survey.iterdir():
            for top in holder.iterdir() if holder.is_dir() else ():
                if top.is_dir() and top.name.casefold() in ("data", "doc"):
                    found += [(top / name).relative_to(base).as_posix()
                              for name in os.listdir(top)
                              if name.casefold() == "archive"]
    return sorted(found)


@contextlib.contextmanager
def stubbed_converter():
    """doc_check with a converter that always succeeds and writes the target."""
    dc = survey_tools._load_doc_check()
    assert dc is not None, "the docreview half of the repo is missing"

    def convert(source, target, converter):  # noqa: ARG001
        target.write_text("an invented converted copy")
        return ""

    with mock.patch.object(dc, "converter_for", return_value=("stubconv", None)), \
         mock.patch.object(dc, "convert_one", new=convert):
        yield dc


class MasterNameCase(unittest.TestCase):
    """Invented surveys, one for each master name, in a fresh folder."""

    def setUp(self) -> None:
        self.asked: list[str] = []
        panel = mock.patch.object(survey_tools.ui, "confirm_panel")
        panel.start()
        self.addCleanup(panel.stop)

    def yes(self, prompt: str) -> str:
        self.asked.append(prompt)
        return "yes"

    def survey(self, master: str, parent: str = "") -> dict[str, Path]:
        """A survey folder that holds ``master`` and its harmonized folder.

        ``parent`` puts the survey folder in a folder of many surveys with
        that name. The answer holds the folders and a fresh metadata folder.
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        many = base / parent if parent else base
        container = many / "GEO_2024_LFS"
        raw = container / master
        for folder in ("Data/Original", "Data/Stata", "Doc/Technical",
                       "Doc/Questionnaires", "Work", "Programs"):
            (raw / folder).mkdir(parents=True)
        harmonized = container / f"{master}_V01_A_GLD"
        for folder in ("Doc/Technical", "Doc/Questionnaires", "Data"):
            (harmonized / folder).mkdir(parents=True)
        meta = base / "meta"
        meta.mkdir()
        docs = base / "docreview"
        docs.mkdir()
        return {"base": base, "many": many, "container": container,
                "master": raw, "harmonized": harmonized, "meta": meta,
                "docs": docs}

    def roots(self, master: str):
        """(a label, the survey, the chat, the prefix of a path) for a chat
        rooted at the survey folder and for one rooted at the master folder.

        The chat rooted at the survey folder gets its doc_dir from
        readiness_rule.find_doc_dir, as run_readiness gives it.
        """
        for rooted in ("survey folder", "master folder"):
            folders = self.survey(master)
            if rooted == "survey folder":
                root = folders["container"]
                doc_dir = readiness_rule.find_doc_dir(root)
                prefix = f"{master}/"
            else:
                root = folders["master"]
                doc_dir = root / "Doc"
                prefix = ""
            tools = SurveyTools(root, metadata_dir=folders["meta"],
                                docs_dir=folders["docs"], doc_dir=doc_dir)
            yield rooted, folders, tools, prefix


class TestTheRealFoldersDecide(MasterNameCase):

    def test_the_data_and_doc_of_any_master_are_top_folders(self) -> None:
        top = survey_tools._is_survey_top
        for master in MASTERS:
            folders = self.survey(master)
            raw = folders["master"]
            for root in (folders["container"], raw, folders["many"]):
                for rel in ("Doc", "Data", "doc", "DATA"):
                    with self.subTest(master=master, root=root.name, rel=rel):
                        self.assertTrue(top(root, raw / rel))
                with self.subTest(master=master, root=root.name,
                                  rel="harmonized Doc"):
                    if root != raw:
                        self.assertTrue(
                            top(root, folders["harmonized"] / "Doc"))

    def test_a_data_or_doc_inside_a_survey_folder_is_not_a_top_folder(self) -> None:
        """The other direction: Work/doc and its kind stay outside."""
        top = survey_tools._is_survey_top
        for master in MASTERS:
            folders = self.survey(master)
            raw = folders["master"]
            for root in (folders["container"], raw):
                for rel in ("Work/doc", "Work/Data", "Programs/doc",
                            "Data/Additional Data/Doc", "Doc/Technical/doc",
                            "Data/Stata/GEO_2024_LFS_V01_M/Data"):
                    with self.subTest(master=master, root=root.name, rel=rel):
                        self.assertFalse(top(root, raw / rel))

    def test_a_folder_of_many_surveys_can_have_any_name(self) -> None:
        """The name of the root does not count: a folder of many surveys
        named Work or Data still holds masters with their own Data and Doc."""
        top = survey_tools._is_survey_top
        for parent in ("Work", "Data", "doc"):
            for master in (NORMAL, "GEO_2024_LFS_M"):
                folders = self.survey(master, parent=parent)
                with self.subTest(parent=parent, master=master):
                    self.assertTrue(top(folders["many"],
                                        folders["master"] / "Doc"))
                    self.assertFalse(top(folders["many"],
                                         folders["master"] / "Work" / "doc"))

    def test_a_new_top_archive_is_found_in_any_master(self) -> None:
        find = survey_tools._find_new_top_archive
        for master in MASTERS:
            folders = self.survey(master)
            raw = folders["master"]
            for root in (folders["container"], raw):
                for rel in ("Data/Archive", "Doc/Archive", "Doc/archive/2022"):
                    with self.subTest(master=master, root=root.name, rel=rel):
                        self.assertEqual(raw / "/".join(rel.split("/")[:2]),
                                         find(root, raw / rel))
                for rel in FOUR + ("Work/doc/Archive", "Work/data/Archive",
                                   "Data/Additional Data/Doc/Archive"):
                    with self.subTest(master=master, root=root.name, rel=rel):
                        self.assertIsNone(find(root, raw / rel))
            # An old top archive that exists stays a valid archive.
            (raw / "Data" / "Archive").mkdir()
            self.assertIsNone(find(folders["container"],
                                   raw / "Data" / "Archive"))


class TestConvertDocumentInAnyMaster(MasterNameCase):

    def convert(self, tools: SurveyTools, raw: Path, prefix: str,
                rel: str) -> str:
        source = raw / rel
        source.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix == ".xls":
            source.write_bytes(b"an invented broken workbook")
        else:
            source.write_text(r"{\rtf1\ansi An invented report.}")
        with stubbed_converter():
            return tools.convert_document(f"{prefix}{rel}", confirm=self.yes)

    def test_a_doc_original_goes_to_the_archive_of_its_subfolder(self) -> None:
        cases = (("Doc/report.rtf", "Doc/Technical/Archive"),
                 ("Doc/Questionnaires/q.rtf", "Doc/Questionnaires/Archive"),
                 ("Doc/Technical/doc/manual.rtf", "Doc/Technical/Archive"))
        for master in MASTERS:
            for rooted, folders, tools, prefix in self.roots(master):
                raw = folders["master"]
                for rel, archive in cases:
                    with self.subTest(master=master, rooted=rooted, rel=rel):
                        name = Path(rel).name
                        out = self.convert(tools, raw, prefix, rel)
                        self.assertEqual(
                            f"converted: {prefix}{rel} became "
                            f"{Path(name).with_suffix('.docx')}. The original "
                            f"moved to {prefix}{archive}/{name}. Both "
                            f"recorded in {survey_tools.CHANGES_FILENAME}.",
                            out)
                        self.assertTrue((raw / archive / name).is_file())
                self.assertEqual([], top_archives(folders["base"]))

    def test_a_file_directly_in_data_is_refused(self) -> None:
        for master in MASTERS:
            for rooted, folders, tools, prefix in self.roots(master):
                with self.subTest(master=master, rooted=rooted):
                    raw = folders["master"]
                    (raw / "Data" / "survey.xls").write_bytes(
                        b"an invented broken workbook")
                    before = tree(folders["base"])
                    self.asked.clear()
                    with stubbed_converter():
                        out = tools.convert_document(
                            f"{prefix}Data/survey.xls", confirm=self.yes)
                    self.assertEqual(
                        f"refusing: the original {prefix}Data/survey.xls "
                        f"would land in the new folder {prefix}Data/Archive. "
                        f"{RULE} {NO_TOP} Nothing changed.", out)
                    self.assertEqual([], self.asked)
                    self.assertEqual(before, tree(folders["base"]))
                    self.assertEqual([], top_archives(folders["base"]))

    def test_the_other_folders_keep_their_archives(self) -> None:
        """The other direction: Data/Original and Data/Stata keep their own
        archive, and a file in Work/doc keeps its original beside it."""
        cases = (("Data/Original/x.xls", "Data/Original/Archive"),
                 ("Data/Stata/y.xls", "Data/Stata/Archive"),
                 ("Work/doc/w.rtf", "Work/doc/Archive"),
                 ("Work/data/d.rtf", "Work/data/Archive"))
        for master in MASTERS:
            for rooted, folders, tools, prefix in self.roots(master):
                raw = folders["master"]
                for rel, archive in cases:
                    with self.subTest(master=master, rooted=rooted, rel=rel):
                        name = Path(rel).name
                        out = self.convert(tools, raw, prefix, rel)
                        self.assertIn(f"The original moved to "
                                      f"{prefix}{archive}/{name}.", out)
                        self.assertTrue((raw / archive / name).is_file())
                self.assertEqual([], top_archives(folders["base"]))

    def test_a_harmonized_doc_original_stays_in_its_folder(self) -> None:
        for master in MASTERS:
            folders = self.survey(master)
            tools = SurveyTools(folders["container"],
                                metadata_dir=folders["meta"])
            harmonized = folders["harmonized"]
            (harmonized / "Doc" / "q.rtf").write_text(r"{\rtf1 invented}")
            with self.subTest(master=master), stubbed_converter():
                out = tools.convert_document(
                    f"{harmonized.name}/Doc/q.rtf", confirm=self.yes)
                self.assertIn(f"{harmonized.name}/Doc/Technical/Archive/q.rtf",
                              out)
                self.assertEqual([], top_archives(folders["base"]))


class TestCreateFolderInAnyMaster(MasterNameCase):

    def test_the_four_archives_are_created(self) -> None:
        for master in MASTERS:
            for rooted, folders, tools, prefix in self.roots(master):
                for inner in FOUR:
                    with self.subTest(master=master, rooted=rooted,
                                      inner=inner):
                        out = tools.create_folder(f"{prefix}{inner}",
                                                  confirm=self.yes)
                        self.assertEqual(
                            f"created: {prefix}{inner}. Recorded in "
                            f"{survey_tools.CHANGES_FILENAME}. Nothing was "
                            "moved into it.", out)
                        self.assertTrue((folders["master"] / inner).is_dir())
                self.assertEqual([], top_archives(folders["base"]))

    def test_a_new_top_archive_is_refused(self) -> None:
        for master in MASTERS:
            for rooted, folders, tools, prefix in self.roots(master):
                for inner in ("Data/Archive", "Doc/Archive", "doc/archive",
                              "Data/Archive/2022"):
                    with self.subTest(master=master, rooted=rooted,
                                      inner=inner):
                        before = tree(folders["base"])
                        self.asked.clear()
                        out = tools.create_folder(f"{prefix}{inner}",
                                                  confirm=self.yes)
                        self.assertTrue(out.startswith(
                            f"refusing: the folder {prefix}{inner} "), out)
                        self.assertIn(f"{RULE} {NO_TOP} Nothing changed.",
                                      out)
                        self.assertEqual([], self.asked)
                        self.assertEqual(before, tree(folders["base"]))

    def test_the_harmonized_folder_takes_only_the_doc_archives(self) -> None:
        for master in MASTERS:
            folders = self.survey(master)
            tools = SurveyTools(folders["container"],
                                metadata_dir=folders["meta"])
            harmonized = folders["harmonized"].name
            for inner in ("Doc/Technical/Archive", "Doc/Questionnaires/Archive"):
                with self.subTest(master=master, inner=inner):
                    out = tools.create_folder(f"{harmonized}/{inner}",
                                              confirm=self.yes)
                    self.assertTrue(out.startswith("created:"), out)
            for inner in ("Data/Original/Archive", "Data/Stata/Archive"):
                with self.subTest(master=master, inner=inner):
                    out = tools.create_folder(f"{harmonized}/{inner}",
                                              confirm=self.yes)
                    self.assertEqual(
                        f"refusing: {inner} belongs in the master folder "
                        "only, because the harmonized folder's Data holds "
                        "outputs, not deliveries. The convention place is "
                        f"{master}/{inner}.", out)
                    self.assertFalse((folders["harmonized"] / inner).exists())

    def test_a_folder_the_contract_does_not_name_is_still_refused(self) -> None:
        """The other direction: the fallback cut keeps the contract check."""
        for master in MASTERS:
            for rooted, folders, tools, prefix in self.roots(master):
                for inner in ("Doc/Other", "Work/doc/Technical",
                              "Data/Stata/2022/Archive"):
                    with self.subTest(master=master, rooted=rooted,
                                      inner=inner):
                        before = tree(folders["base"])
                        out = tools.create_folder(f"{prefix}{inner}",
                                                  confirm=self.yes)
                        self.assertTrue(out.startswith("refusing:"), out)
                        self.assertEqual(before, tree(folders["base"]))


class TestASurveyBelowAFolderNamedLikeASurveyFolder(MasterNameCase):
    """Added 2026-10-07 (archive rule, check round 4).

    A chat rooted at a folder of many surveys can find a survey below a
    folder named Work, Data, Programs or Doc, such as
    many/Work/GEO/GEO_2024_LFS/GEO_2024_LFS_V01_M. _is_survey_top counted
    that folder, so convert_document made a new Doc/Archive and Data/Archive
    in the master. Below a folder named Doc, the originals went into
    many/Doc/Technical/Archive, outside the survey. Only the folders below
    the master or harmonized folder count now.
    """

    LEVELS = ("Work", "Data", "Programs", "work", "DATA")
    NAMES = (NORMAL, "GEO_2024_LFS_M")

    def below(self, level: str, master: str):
        """The survey below ``level`` in the folder of many surveys
        base/many, the chat rooted at base/many, and the path prefix."""
        folders = self.survey(master, parent=f"many/{level}/GEO")
        root = folders["base"] / "many"
        tools = SurveyTools(root, metadata_dir=folders["meta"],
                            docs_dir=folders["docs"])
        prefix = f"{level}/GEO/GEO_2024_LFS/{master}/"
        return folders, root, tools, prefix

    def convert(self, tools: SurveyTools, raw: Path, prefix: str,
                rel: str) -> str:
        source = raw / rel
        source.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix == ".xls":
            source.write_bytes(b"an invented broken workbook")
        else:
            source.write_text(r"{\rtf1\ansi An invented report.}")
        with stubbed_converter():
            return tools.convert_document(f"{prefix}{rel}", confirm=self.yes)

    def test_the_data_and_doc_of_the_master_are_top_folders(self) -> None:
        top = survey_tools._is_survey_top
        for level in self.LEVELS + ("Doc", "doc"):
            for master in self.NAMES:
                folders, root, _tools, _prefix = self.below(level, master)
                raw = folders["master"]
                with self.subTest(level=level, master=master):
                    self.assertEqual(
                        raw, survey_tools._outer_survey_folder(root,
                                                               raw / "Doc"))
                    self.assertTrue(top(root, raw / "Doc"))
                    self.assertTrue(top(root, raw / "Data"))
                    self.assertTrue(top(root, folders["harmonized"] / "Doc"))
                for rel in ("Work/doc", "Work/Data", "Programs/doc",
                            "Data/Additional Data/Doc", "Doc/Technical/doc",
                            "Data/Stata/GEO_2024_LFS_V01_M/Data"):
                    with self.subTest(level=level, master=master, rel=rel):
                        self.assertFalse(top(root, raw / rel))

    def test_a_doc_original_goes_to_the_archive_of_its_subfolder(self) -> None:
        cases = (("Doc/report.rtf", "Doc/Technical/Archive"),
                 ("Doc/Questionnaires/q.rtf", "Doc/Questionnaires/Archive"),
                 ("Doc/Technical/doc/manual.rtf", "Doc/Technical/Archive"))
        for level in self.LEVELS:
            for master in self.NAMES:
                folders, _root, tools, prefix = self.below(level, master)
                raw = folders["master"]
                for rel, archive in cases:
                    with self.subTest(level=level, master=master, rel=rel):
                        name = Path(rel).name
                        out = self.convert(tools, raw, prefix, rel)
                        self.assertEqual(
                            f"converted: {prefix}{rel} became "
                            f"{Path(name).with_suffix('.docx')}. The original "
                            f"moved to {prefix}{archive}/{name}. Both "
                            f"recorded in {survey_tools.CHANGES_FILENAME}.",
                            out)
                        self.assertTrue((raw / archive / name).is_file())
                self.assertFalse((raw / "Doc" / "Archive").exists())
                self.assertEqual([], top_archives(folders["base"]))

    def test_a_file_directly_in_data_is_refused(self) -> None:
        for level in self.LEVELS:
            for master in self.NAMES:
                folders, _root, tools, prefix = self.below(level, master)
                raw = folders["master"]
                with self.subTest(level=level, master=master):
                    (raw / "Data" / "stray.xls").write_bytes(
                        b"an invented broken workbook")
                    before = tree(folders["base"])
                    self.asked.clear()
                    with stubbed_converter():
                        out = tools.convert_document(
                            f"{prefix}Data/stray.xls", confirm=self.yes)
                    self.assertEqual(
                        f"refusing: the original {prefix}Data/stray.xls "
                        f"would land in the new folder {prefix}Data/Archive. "
                        f"{RULE} {NO_TOP} Nothing changed.", out)
                    self.assertEqual([], self.asked)
                    self.assertEqual(before, tree(folders["base"]))
                    self.assertEqual([], top_archives(folders["base"]))

    def test_the_other_folders_keep_their_archives(self) -> None:
        """The other direction: Data/Original keeps its own archive, and a
        file in Work/doc keeps its original beside it."""
        cases = (("Data/Original/x.xls", "Data/Original/Archive"),
                 ("Work/doc/w.rtf", "Work/doc/Archive"))
        for level in self.LEVELS:
            for master in self.NAMES:
                folders, _root, tools, prefix = self.below(level, master)
                raw = folders["master"]
                for rel, archive in cases:
                    with self.subTest(level=level, master=master, rel=rel):
                        name = Path(rel).name
                        out = self.convert(tools, raw, prefix, rel)
                        self.assertIn(f"The original moved to "
                                      f"{prefix}{archive}/{name}.", out)
                        self.assertTrue((raw / archive / name).is_file())
                self.assertEqual([], top_archives(folders["base"]))

    def test_a_survey_below_a_folder_named_doc_keeps_its_originals(self) -> None:
        """The originals stay in the survey, and never go into the Doc
        folder above the survey."""
        for level in ("Doc", "doc"):
            for master in self.NAMES:
                folders, root, tools, prefix = self.below(level, master)
                raw = folders["master"]
                with self.subTest(level=level, master=master, rel="Doc"):
                    out = self.convert(tools, raw, prefix, "Doc/report.rtf")
                    self.assertEqual(
                        f"converted: {prefix}Doc/report.rtf became "
                        "report.docx. The original moved to "
                        f"{prefix}Doc/Technical/Archive/report.rtf. Both "
                        f"recorded in {survey_tools.CHANGES_FILENAME}.", out)
                    self.assertTrue((raw / "Doc" / "Technical" / "Archive"
                                     / "report.rtf").is_file())
                    self.assertFalse((root / level / "Technical").exists())
                with self.subTest(level=level, master=master, rel="Data"):
                    (raw / "Data" / "stray.xls").write_bytes(
                        b"an invented broken workbook")
                    before = tree(folders["base"])
                    self.asked.clear()
                    with stubbed_converter():
                        out = tools.convert_document(
                            f"{prefix}Data/stray.xls", confirm=self.yes)
                    self.assertEqual(
                        f"refusing: the original {prefix}Data/stray.xls "
                        f"would land in the new folder {prefix}Data/Archive. "
                        f"{RULE} {NO_TOP} Nothing changed.", out)
                    self.assertEqual([], self.asked)
                    self.assertEqual(before, tree(folders["base"]))
                    self.assertFalse((root / level / "Technical").exists())
                self.assertEqual([], top_archives(folders["base"]))

    def test_create_folder_refuses_a_new_top_archive(self) -> None:
        for level in self.LEVELS + ("Doc",):
            for master in self.NAMES:
                folders, _root, tools, prefix = self.below(level, master)
                for inner in ("Data/Archive", "Doc/Archive"):
                    with self.subTest(level=level, master=master,
                                      inner=inner):
                        before = tree(folders["base"])
                        self.asked.clear()
                        out = tools.create_folder(f"{prefix}{inner}",
                                                  confirm=self.yes)
                        self.assertTrue(out.startswith(
                            f"refusing: the folder {prefix}{inner} "), out)
                        self.assertIn(f"{RULE} {NO_TOP} Nothing changed.",
                                      out)
                        self.assertEqual([], self.asked)
                        self.assertEqual(before, tree(folders["base"]))

    def test_create_folder_makes_the_four_archives(self) -> None:
        """The other direction, for the normal master name below a folder
        named Work or Programs."""
        for level in ("Work", "Programs"):
            folders, _root, tools, prefix = self.below(level, NORMAL)
            for inner in FOUR:
                with self.subTest(level=level, inner=inner):
                    out = tools.create_folder(f"{prefix}{inner}",
                                              confirm=self.yes)
                    self.assertEqual(
                        f"created: {prefix}{inner}. Recorded in "
                        f"{survey_tools.CHANGES_FILENAME}. Nothing was "
                        "moved into it.", out)
                    self.assertTrue((folders["master"] / inner).is_dir())
            self.assertEqual([], top_archives(folders["base"]))


class TestTheFileVerbsInAnyMaster(MasterNameCase):

    def test_move_and_copy_reach_the_new_archives(self) -> None:
        for master in MASTERS:
            for rooted, folders, tools, prefix in self.roots(master):
                raw = folders["master"]
                with self.subTest(master=master, rooted=rooted):
                    (raw / "Doc" / "Technical" / "Archive").mkdir()
                    (raw / "Data" / "Stata" / "Archive").mkdir()
                    (raw / "Doc" / "Technical" / "n.pdf").write_bytes(
                        b"%PDF-1.4 invented")
                    (raw / "Data" / "Stata" / "old.dta").write_bytes(
                        b"an invented dataset")
                    out = tools.move_file(
                        f"{prefix}Doc/Technical/n.pdf",
                        f"{prefix}Doc/Technical/Archive", confirm=self.yes)
                    self.assertTrue(out.startswith("moved:"), out)
                    out = tools.copy_file(
                        f"{prefix}Data/Stata/old.dta",
                        f"{prefix}Data/Stata/Archive", confirm=self.yes)
                    self.assertTrue(out.startswith("copied:"), out)
                    self.assertTrue((raw / "Doc/Technical/Archive/n.pdf")
                                    .is_file())
                    self.assertTrue((raw / "Data/Stata/Archive/old.dta")
                                    .is_file())
                    self.assertEqual([], top_archives(folders["base"]))

    def test_apply_proposed_action_finds_the_doc_of_any_master(self) -> None:
        """A chat with no doc_dir finds the Doc of a master with another
        name, as find_doc_dir does, and archives into Doc/Technical/Archive.
        A crafted step is still refused."""
        for master in MASTERS:
            folders = self.survey(master)
            raw = folders["master"]
            filed = raw / "Doc" / "Technical" / "GEO_2024_LFS_AR-Main.pdf"
            filed.write_bytes(b"%PDF-1.4 invented report")
            (raw / "Doc" / "copy.pdf").write_bytes(filed.read_bytes())
            tools = SurveyTools(folders["container"],
                                metadata_dir=folders["meta"],
                                docs_dir=folders["docs"])
            step = {"n": 1, "kind": "archive_duplicate", "file": "copy.pdf",
                    "duplicate_of": "Technical/GEO_2024_LFS_AR-Main.pdf",
                    "archive_folder": "..", "sentence": "x"}
            plan = folders["docs"] / "proposed_actions.json"
            with self.subTest(master=master, step="crafted"):
                plan.write_text(json.dumps({"actions": [step]}))
                before = tree(folders["container"])
                out = tools.apply_proposed_action(1, confirm=self.yes)
                self.assertIn("does not name Questionnaires or Technical",
                              out)
                self.assertEqual(before, tree(folders["container"]))
            with self.subTest(master=master, step="Technical"):
                plan.write_text(json.dumps({"actions": [
                    dict(step, archive_folder="Technical")]}))
                out = tools.apply_proposed_action(1, confirm=self.yes)
                self.assertIn("done: copy.pdf.", out)
                self.assertTrue((raw / "Doc" / "Technical" / "Archive"
                                 / "copy.pdf").is_file())
                self.assertEqual([], top_archives(folders["base"]))


if __name__ == "__main__":
    unittest.main()
