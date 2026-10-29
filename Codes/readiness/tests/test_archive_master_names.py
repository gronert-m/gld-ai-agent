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

import flag_helpers  # noqa: E402
import readiness_chat  # noqa: E402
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
    """Every file and folder below ``root``, with the bytes of each file.

    CHANGED (2026-10-27, check audit): the run logs of the metadata folder
    are left out. The tools ask now where they refused, and a no is a
    decision that the run log keeps, so a declined call writes a log entry
    and changes nothing else."""
    found: dict[str, bytes | None] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        for name in dirnames:
            found[(here / name).relative_to(root).as_posix()] = None
        for name in filenames:
            if name.endswith(("_log.jsonl", "_log.md")):
                continue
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
        # CHANGED (2026-10-27, check audit): the panels keep their lines,
        # because the refusals of the archive rule are panel flags now.
        self.lines: list[str] = []
        panel = mock.patch.object(survey_tools.ui, "confirm_panel",
                                  side_effect=lambda title, shown:
                                  self.lines.extend(shown))
        panel.start()
        self.addCleanup(panel.stop)

    def yes(self, prompt: str) -> str:
        self.asked.append(prompt)
        return "yes"

    def no(self, prompt: str) -> str:
        self.asked.append(prompt)
        return "no"

    def assert_flagged(self, out: str, refusal: str, before: dict,
                       base: Path) -> None:
        """A call answered no: the decline, the flag of ``refusal`` in the
        panel, one question, and no change. Added 2026-10-27 (check
        audit): the tools refused these places before any question. The
        owner's rule of 2026-10-01: flag a file operation, and do not
        restrict it."""
        self.assertEqual(flag_helpers.DECLINED, out)
        self.assertIn(flag_helpers.flag_of(refusal), self.lines)
        self.assertIn(flag_helpers.SURE, self.lines)
        self.assertEqual(1, len(self.asked))
        self.assertEqual(before, tree(base))
        self.asked.clear()
        self.lines.clear()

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
                    self.lines.clear()
                    # CHANGED (2026-10-27, check audit): a flag in the
                    # panel, and a no changes nothing (assert_flagged).
                    with stubbed_converter():
                        out = tools.convert_document(
                            f"{prefix}Data/survey.xls", confirm=self.no)
                    self.assert_flagged(
                        out,
                        f"refusing: the original {prefix}Data/survey.xls "
                        f"would land in the new folder {prefix}Data/Archive. "
                        f"{RULE} {NO_TOP} Nothing changed.", before,
                        folders["base"])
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
                        self.lines.clear()
                        # CHANGED (2026-10-27, check audit): a flag in the
                        # panel, and a no changes nothing.
                        out = tools.create_folder(f"{prefix}{inner}",
                                                  confirm=self.no)
                        self.assertEqual(flag_helpers.DECLINED, out)
                        self.assertTrue(any(
                            line.startswith(f"The folder {prefix}{inner} ")
                            and line.endswith(
                                f"{RULE} "
                                f"{survey_tools.NEW_TOP_ARCHIVE_FLAG}")
                            for line in self.lines), self.lines)
                        self.assertEqual(1, len(self.asked))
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
                    # CHANGED (2026-10-27, check audit): a flag in the
                    # panel, and a no changes nothing.
                    self.asked.clear()
                    self.lines.clear()
                    before = tree(folders["base"])
                    out = tools.create_folder(f"{harmonized}/{inner}",
                                              confirm=self.no)
                    self.assert_flagged(
                        out,
                        f"refusing: {inner} belongs in the master folder "
                        "only, because the harmonized folder's Data holds "
                        "outputs, not deliveries. The convention place is "
                        f"{master}/{inner}.", before, folders["base"])
                    self.assertFalse((folders["harmonized"] / inner).exists())

    def test_a_folder_the_contract_does_not_name_is_still_refused(self) -> None:
        """The other direction: the fallback cut keeps the contract check."""
        for master in MASTERS:
            for rooted, folders, tools, prefix in self.roots(master):
                for inner in ("Doc/Other", "Work/doc/Technical",
                              "Data/Stata/2022/Archive"):
                    with self.subTest(master=master, rooted=rooted,
                                      inner=inner):
                        # CHANGED (2026-10-27, check audit): the folder was
                        # refused. It is a flag in the panel now, and a no
                        # changes nothing.
                        before = tree(folders["base"])
                        self.asked.clear()
                        self.lines.clear()
                        out = tools.create_folder(f"{prefix}{inner}",
                                                  confirm=self.no)
                        self.assertEqual(flag_helpers.DECLINED, out)
                        self.assertIn(flag_helpers.SURE, self.lines)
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
                    self.lines.clear()
                    # CHANGED (2026-10-27, check audit): a flag in the
                    # panel, and a no changes nothing (assert_flagged).
                    with stubbed_converter():
                        out = tools.convert_document(
                            f"{prefix}Data/stray.xls", confirm=self.no)
                    self.assert_flagged(
                        out,
                        f"refusing: the original {prefix}Data/stray.xls "
                        f"would land in the new folder {prefix}Data/Archive. "
                        f"{RULE} {NO_TOP} Nothing changed.", before,
                        folders["base"])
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
                    self.lines.clear()
                    # CHANGED (2026-10-27, check audit): a flag in the
                    # panel, and a no changes nothing (assert_flagged).
                    with stubbed_converter():
                        out = tools.convert_document(
                            f"{prefix}Data/stray.xls", confirm=self.no)
                    self.assert_flagged(
                        out,
                        f"refusing: the original {prefix}Data/stray.xls "
                        f"would land in the new folder {prefix}Data/Archive. "
                        f"{RULE} {NO_TOP} Nothing changed.", before,
                        folders["base"])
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
                        self.lines.clear()
                        # CHANGED (2026-10-27, check audit): a flag in the
                        # panel, and a no changes nothing.
                        out = tools.create_folder(f"{prefix}{inner}",
                                                  confirm=self.no)
                        self.assertEqual(flag_helpers.DECLINED, out)
                        self.assertTrue(any(
                            line.startswith(f"The folder {prefix}{inner} ")
                            and line.endswith(
                                f"{RULE} "
                                f"{survey_tools.NEW_TOP_ARCHIVE_FLAG}")
                            for line in self.lines), self.lines)
                        self.assertEqual(1, len(self.asked))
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


def make_master(folder: Path) -> None:
    """The GLD folders of an invented master folder."""
    for sub in ("Data/Original", "Data/Stata", "Doc/Technical",
                "Doc/Questionnaires", "Work", "Programs"):
        (folder / sub).mkdir(parents=True, exist_ok=True)


def archive_folders(base: Path) -> list[str]:
    """Every folder named archive, in any capitals, below ``base``."""
    found = []
    for dirpath, dirnames, _ in os.walk(base):
        found += [(Path(dirpath) / name).relative_to(base).as_posix()
                  for name in dirnames if name.casefold() == "archive"]
    return sorted(found)


class TestAMasterBelowAFolderNamedArchive(MasterNameCase):
    """Added 2026-10-07 (archive rule, check round 5).

    _find_new_top_archive read the path from the chat root, and the first
    folder named archive decided. An old master kept below a folder named
    Archive, such as GEO_2024_LFS/Archive/<master>, gave that folder first.
    Its parent is not Data or Doc, so nothing refused, and convert_document
    made a new Data/Archive in the master and in its harmonized folder. The
    scans now start at the outermost master or harmonized folder. A place
    below a valid archive keeps its exemption.

    CHANGED (2026-10-07, archive rule, check round 6): the layouts
    "master/..." and "harmonized/..." are new. They keep the older master
    in a folder named archive INSIDE the current master GEO_2024_LFS_V02_M
    or its harmonized folder. The scan starts at that outer folder, and
    its folder named archive decided, so convert_document still made a
    new Data/Archive in the older master. Now only a valid archive stops
    the scan.
    """

    # The folder above the master, and the folder the chat is rooted at.
    # A layout that ends in ", chat at master" roots the chat at the
    # current master. The others root it as the first word says.
    LAYOUTS = ("container/Archive", "container/archive", "country/Archive",
               "many/Archive", "master/Archive", "master/archive/old",
               "harmonized/Archive", "master/Archive, chat at master")
    # The layouts with the older master inside the current master or
    # harmonized folder.
    INSIDE = ("master/", "harmonized/")

    def scan_start(self, layout: str, raw: Path) -> Path:
        """The folder where the archive scans of ``raw`` start: the
        outermost master or harmonized folder, a child of GEO_2024_LFS."""
        if not layout.startswith(self.INSIDE):
            return raw
        return next(folder for folder in raw.parents
                    if folder.parent.name == "GEO_2024_LFS")

    def above(self, layout: str, master: str):
        """An invented master below a folder named Archive, with a current
        master beside it. The answer is (base, the master, its harmonized
        folder, the chat, the prefix of a path)."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        country = base / "many" / "GEO"
        container = country / "GEO_2024_LFS"
        make_master(container / "GEO_2024_LFS_V02_M")
        if layout.startswith(self.INSIDE):
            path, _, at = layout.partition(", chat at ")
            outer = container / "GEO_2024_LFS_V02_M"
            if path.startswith("harmonized/"):
                outer = container / "GEO_2024_LFS_V02_M_V01_A_GLD"
                for sub in ("Doc/Technical", "Doc/Questionnaires", "Data"):
                    (outer / sub).mkdir(parents=True)
            holder = outer.joinpath(*path.split("/")[1:])
            root = outer if at else container
        elif layout.startswith("container/"):
            holder = container / layout.split("/")[1]
            root = container
        elif layout == "country/Archive":
            holder = country / "Archive" / "GEO_2010_LFS"
            root = country
        else:
            holder = base / "many" / "Archive" / "GEO" / "GEO_2010_LFS"
            root = base / "many"
        raw = holder / master
        make_master(raw)
        harmonized = holder / f"{master}_V01_A_GLD"
        for sub in ("Doc/Technical", "Doc/Questionnaires", "Data"):
            (harmonized / sub).mkdir(parents=True)
        (base / "meta").mkdir()
        (base / "docreview").mkdir()
        doc_dir = (readiness_rule.find_doc_dir(root) if root == container
                   else None)
        tools = SurveyTools(root, metadata_dir=base / "meta",
                            docs_dir=base / "docreview", doc_dir=doc_dir)
        prefix = raw.parent.relative_to(root).as_posix() + "/"
        return base, raw, harmonized, tools, prefix

    def convert(self, tools: SurveyTools, source: Path, shown: str) -> str:
        source.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix == ".xls":
            source.write_bytes(b"an invented broken workbook")
        else:
            source.write_text(r"{\rtf1\ansi An invented report.}")
        with stubbed_converter():
            return tools.convert_document(shown, confirm=self.yes)

    def test_the_scan_starts_at_the_master(self) -> None:
        start = survey_tools._archive_scan_start
        find = survey_tools._find_new_top_archive
        for layout in self.LAYOUTS:
            for master in MASTERS:
                _base, raw, harmonized, tools, _prefix = self.above(layout,
                                                                    master)
                with self.subTest(layout=layout, master=master):
                    self.assertEqual(self.scan_start(layout, raw),
                                     start(tools.root,
                                           raw / "Data" / "Archive"))
                    for folder in (raw, harmonized):
                        for top in ("Data", "Doc"):
                            self.assertEqual(
                                folder / top / "Archive",
                                find(tools.root, folder / top / "Archive"))

    def test_a_file_directly_in_data_is_refused(self) -> None:
        for layout in self.LAYOUTS:
            for master in MASTERS:
                base, raw, harmonized, tools, prefix = self.above(layout,
                                                                  master)
                for folder, name in ((raw, "x.xls"), (harmonized, "hx.xls")):
                    shown = f"{prefix}{folder.name}/Data/{name}"
                    with self.subTest(layout=layout, master=master,
                                      folder=folder.name):
                        (folder / "Data" / name).write_bytes(
                            b"an invented broken workbook")
                        before = tree(base)
                        self.asked.clear()
                        self.lines.clear()
                        # CHANGED (2026-10-27, check audit): a flag in the
                        # panel, and a no changes nothing (assert_flagged).
                        with stubbed_converter():
                            out = tools.convert_document(shown,
                                                         confirm=self.no)
                        self.assert_flagged(
                            out,
                            f"refusing: the original {shown} would land in "
                            f"the new folder {prefix}{folder.name}/Data/"
                            f"Archive. {RULE} {NO_TOP} Nothing changed.",
                            before, base)
                        self.assertFalse((folder / "Data" / "Archive")
                                         .exists())

    def test_a_doc_original_goes_to_the_archive_of_its_subfolder(self) -> None:
        cases = (("Doc/top.rtf", "Doc/Technical/Archive"),
                 ("Doc/Questionnaires/q.rtf", "Doc/Questionnaires/Archive"))
        for layout in self.LAYOUTS:
            for master in MASTERS:
                base, raw, _harmonized, tools, prefix = self.above(layout,
                                                                   master)
                for rel, archive in cases:
                    with self.subTest(layout=layout, master=master, rel=rel):
                        name = Path(rel).name
                        shown = f"{prefix}{master}/{rel}"
                        out = self.convert(tools, raw / rel, shown)
                        self.assertEqual(
                            f"converted: {shown} became "
                            f"{Path(name).with_suffix('.docx')}. The original "
                            f"moved to {prefix}{master}/{archive}/{name}. "
                            "Both recorded in "
                            f"{survey_tools.CHANGES_FILENAME}.", out)
                        self.assertTrue((raw / archive / name).is_file())
                self.assertFalse((raw / "Doc" / "Archive").exists())
                self.assertFalse((raw / "Data" / "Archive").exists())

    def test_the_data_archives_still_work(self) -> None:
        """The other direction: Data/Original keeps its own archive, and a
        misplaced archive in Data/Stata is still refused."""
        for layout in self.LAYOUTS:
            for master in MASTERS:
                base, raw, _harmonized, tools, prefix = self.above(layout,
                                                                   master)
                with self.subTest(layout=layout, master=master,
                                  rel="Data/Original/o.xls"):
                    shown = f"{prefix}{master}/Data/Original/o.xls"
                    out = self.convert(tools, raw / "Data/Original/o.xls",
                                       shown)
                    self.assertIn(
                        f"The original moved to {prefix}{master}/Data/"
                        "Original/Archive/o.xls.", out)
                with self.subTest(layout=layout, master=master,
                                  rel="Data/Stata/2022/s.xls"):
                    source = raw / "Data" / "Stata" / "2022" / "s.xls"
                    source.parent.mkdir()
                    source.write_bytes(b"an invented broken workbook")
                    before = tree(base)
                    self.asked.clear()
                    self.lines.clear()
                    # CHANGED (2026-10-27, check audit): the misplaced
                    # archive is a flag in the panel now, and a no changes
                    # nothing.
                    with stubbed_converter():
                        out = tools.convert_document(
                            f"{prefix}{master}/Data/Stata/2022/s.xls",
                            confirm=self.no)
                    self.assertEqual(flag_helpers.DECLINED, out)
                    self.assertTrue(any(line.startswith(
                        f"The original {prefix}{master}/Data/Stata/"
                        f"2022/s.xls would land in {prefix}{master}/Data/"
                        "Stata/2022/Archive. ") for line in self.lines),
                        self.lines)
                    self.assertEqual(before, tree(base))

    def test_create_folder_refuses_a_new_top_archive(self) -> None:
        """create_folder answered "already exists" for a Data/Archive or
        Doc/Archive that was not there."""
        for layout in self.LAYOUTS:
            for master in MASTERS:
                base, raw, harmonized, tools, prefix = self.above(layout,
                                                                  master)
                for folder in (raw, harmonized):
                    for top in ("Data", "Doc"):
                        shown = f"{prefix}{folder.name}/{top}/Archive"
                        with self.subTest(layout=layout, master=master,
                                          path=shown):
                            before = tree(base)
                            self.asked.clear()
                            self.lines.clear()
                            # CHANGED (2026-10-27, check audit): a flag in
                            # the panel, and a no changes nothing.
                            out = tools.create_folder(shown,
                                                      confirm=self.no)
                            self.assert_flagged(
                                out,
                                f"refusing: the folder {shown} is a new "
                                f"archive at the top of {top}. {RULE} "
                                f"{NO_TOP} Nothing changed.", before, base)

    def test_the_pack_dispatch_refuses_a_new_top_archive(self) -> None:
        """convert_nesstar_to_dta makes its output_directory after a yes.
        The chat dispatch refuses a new Data/Archive or Doc/Archive before
        it asks, and lets Data/Stata and Data/Original/Archive through.
        Added 2026-10-07 (archive rule, check round 6). Only the refusal
        check runs, so no converter is needed."""
        refusal = readiness_chat._pack_archive_refusal
        name = "convert_nesstar_to_dta"
        for layout in self.LAYOUTS:
            for master in MASTERS:
                _base, raw, _harmonized, tools, prefix = self.above(layout,
                                                                    master)
                for top in ("Data", "Doc"):
                    output = f"{prefix}{master}/{top}/Archive"
                    with self.subTest(layout=layout, master=master,
                                      output=output):
                        self.assertEqual(
                            f"refusing: the .dta files of {name} would land "
                            f"in the new folder {output}. {RULE} {NO_TOP} "
                            "Nothing changed.",
                            refusal(tools, name,
                                    {"output_directory": output}))
                        self.assertFalse((raw / top / "Archive").exists())
                for inner in ("Data/Stata", "Data/Original/Archive"):
                    output = f"{prefix}{master}/{inner}"
                    with self.subTest(layout=layout, master=master,
                                      output=output):
                        self.assertIsNone(refusal(
                            tools, name, {"output_directory": output}))

    def test_create_folder_makes_the_four_archives(self) -> None:
        """The other direction: the four archives are still made there.

        The layouts in INSIDE are left out. create_folder reads the path of
        the GLD contract below the outermost master, so it refuses every
        folder in an older master kept in <master>/Archive as "not a folder
        the GLD structure names". That refusal is the same at cd47996."""
        for layout in self.LAYOUTS:
            if layout.startswith(self.INSIDE):
                continue
            for master in MASTERS:
                _base, raw, _harmonized, tools, prefix = self.above(layout,
                                                                    master)
                for inner in FOUR:
                    with self.subTest(layout=layout, master=master,
                                      inner=inner):
                        out = tools.create_folder(f"{prefix}{master}/{inner}",
                                                  confirm=self.yes)
                        self.assertEqual(
                            f"created: {prefix}{master}/{inner}. Recorded in "
                            f"{survey_tools.CHANGES_FILENAME}. Nothing was "
                            "moved into it.", out)
                        self.assertTrue((raw / inner).is_dir())

    def test_a_place_below_a_valid_archive_keeps_its_exemption(self) -> None:
        """The other direction: a copy of an older master kept in a valid
        archive keeps its own layout, also in a chat rooted below the
        master. Nothing there is refused, as before."""
        start = survey_tools._archive_scan_start
        find = survey_tools._find_new_top_archive
        misplaced = survey_tools._misplaced_data_archive
        copy = "GEO_2023_LFS_V01_M"
        for master in MASTERS:
            folders = self.survey(master)
            raw = folders["master"]
            for valid in FOUR:
                held = raw / valid / copy
                make_master(held)
                subfolder = raw / Path(valid).parent
                for root in (folders["container"], raw, raw / "Data",
                             raw / "Doc", subfolder):
                    if not held.is_relative_to(root):
                        continue
                    with self.subTest(master=master, valid=valid,
                                      root=root.relative_to(
                                          folders["base"]).as_posix()):
                        # A chat rooted at or above the master starts at
                        # the master. A chat rooted below it sees the
                        # valid archive above the copy first.
                        if root in (folders["container"], raw):
                            self.assertEqual(raw, start(root, held / "Data"))
                        else:
                            self.assertIsNone(start(root, held / "Data"))
                        for rel in ("Data/Archive", "Doc/Archive",
                                    "Data/Stata/2022/Archive",
                                    "Data/Original/Archive/x/Archive"):
                            self.assertIsNone(find(root, held / rel))
                        # A Doc archive never exempted a misplaced data
                        # archive, and a chat rooted inside Data/Original
                        # or Data/Stata does not see the Data folder. So
                        # only the data archives and these roots count.
                        if (valid.startswith("Data/")
                                and root in (folders["container"], raw,
                                             raw / "Data")):
                            self.assertIsNone(misplaced(
                                root, held / "Data/Stata/2022/Archive"))
            with self.subTest(master=master, step="convert"):
                tools = SurveyTools(folders["container"],
                                    metadata_dir=folders["meta"],
                                    docs_dir=folders["docs"])
                held = raw / "Data" / "Original" / "Archive" / copy
                shown = (f"{master}/Data/Original/Archive/{copy}/Data/"
                         "x.xls")
                out = self.convert(tools, held / "Data" / "x.xls", shown)
                self.assertIn(f"The original moved to {master}/Data/Original/"
                              f"Archive/{copy}/Data/Archive/x.xls.", out)

    def test_a_folder_named_data_above_the_master_hides_nothing(self) -> None:
        """A chat rooted at a folder of many surveys, with the survey below
        Work/data/archive. That archive is not a valid archive, so it does
        not exempt the master. A misplaced archive above a copy is still
        refused."""
        for master in MASTERS:
            folders = self.survey(master, parent="many/Work/data/archive")
            root = folders["base"] / "many"
            raw = folders["master"]
            tools = SurveyTools(root, metadata_dir=folders["meta"],
                                docs_dir=folders["docs"])
            prefix = f"Work/data/archive/GEO_2024_LFS/{master}/"
            # CHANGED (2026-10-27, check audit): the two places were
            # refused. They are flags in the panel now, and a no changes
            # nothing (assert_flagged).
            with self.subTest(master=master, rel="Data/x.xls"):
                (raw / "Data" / "x.xls").write_bytes(b"an invented workbook")
                before = tree(folders["base"])
                self.asked.clear()
                self.lines.clear()
                with stubbed_converter():
                    out = tools.convert_document(f"{prefix}Data/x.xls",
                                                 confirm=self.no)
                self.assert_flagged(
                    out,
                    f"refusing: the original {prefix}Data/x.xls would land "
                    f"in the new folder {prefix}Data/Archive. {RULE} "
                    f"{NO_TOP} Nothing changed.", before, folders["base"])
            with self.subTest(master=master, rel="Data/Stata/2022/s.xls"):
                source = raw / "Data" / "Stata" / "2022" / "s.xls"
                source.parent.mkdir()
                source.write_bytes(b"an invented workbook")
                before = tree(folders["base"])
                self.asked.clear()
                self.lines.clear()
                with stubbed_converter():
                    out = tools.convert_document(
                        f"{prefix}Data/Stata/2022/s.xls", confirm=self.no)
                self.assertEqual(flag_helpers.DECLINED, out)
                self.assertTrue(any(line.startswith(
                    f"The original {prefix}Data/Stata/2022/s.xls "
                    f"would land in {prefix}Data/Stata/2022/Archive. ")
                    for line in self.lines), self.lines)
                self.assertEqual(before, tree(folders["base"]))
            with self.subTest(master=master, step="misplaced above a copy"):
                held = (raw / "Data" / "Original" / "2022" / "archive"
                        / "GEO_2023_LFS_V01_M")
                make_master(held)
                self.assertEqual(
                    raw / "Data" / "Original" / "2022" / "archive",
                    survey_tools._misplaced_data_archive(raw / "Data",
                                                         held / "Doc"))
            self.assertEqual(
                ["many/Work/data/archive"],
                [name for name in archive_folders(folders["base"])
                 if not name.endswith("2022/archive")])


if __name__ == "__main__":
    unittest.main()
