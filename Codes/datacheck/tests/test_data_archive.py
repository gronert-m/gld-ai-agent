#!/usr/bin/env python3
"""Tests for Data/Archive in data_check.py.

A survey can hold an old Data/Archive in the master folder for data files
retired from the current delivery. CHANGED (2026-10-06, archive rule): GFFS
named Data/Archive as a data archive that the tools create. The owner,
2026-10-04: "It should not create the Archive in Data or Doc top folders".
No tool creates a new one now, but a survey that has one keeps it, and the
check still counts it and never reads it, so parts 1 to 3 stand. The
instructions of part 4 name Data/Original/Archive or Data/Stata/Archive in
place of Data/Archive. The contract under test has four parts:

1. The check counts the files in Data/Archive. It reports the count in
   data_check.json as archived_data and prints one line on the screen and
   in data_check.md.
2. Nothing in the folder is inventoried, profiled, or compared, and the
   folder never changes the counts or the status.
3. A folder spelled with other capitals still counts, with a rename note.
4. A folder named archive directly inside Data/Original or Data/Stata is
   a valid archive. It is not a skipped folder: its files are counted on an
   archive line of its own, as for Data/Archive. A folder named archive
   deeper inside them is a misplaced archive. A skipped folder that holds
   one names it on its line and tells the person to move the files to
   the Archive of its folder. The survey does not go into REVIEW.
   CHANGED (2026-10-02, the ready-items build): a folder named archive
   directly inside Data/Original or Data/Stata was a misplaced archive that
   stayed skipped and counted with an instruction. The owner: "In creating
   an archive, it should be possible to create for Data/Original/Archive
   and Data/Stata/Archive".

Each part is tested in both directions: the line appears when it must,
and a survey without the folder gets the report it got before the change.
That second direction runs the module as it was at commit 36e6bc1, the
commit before this change, on the same fixture and compares the bytes.

The fixture surveys need pandas and pyreadstat to be read, and the tests
are skipped without them.
"""
from __future__ import annotations

import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import data_check  # noqa: E402
import ui  # noqa: E402

FIXTURES = HERE / "fixtures" / "datacheck"

# The last commit before Data/Archive reached data_check.py. The
# byte-identical test runs the module from this commit. A later deliberate
# change to the report for a survey without the folder must move this pin
# to the commit before that change.
BEFORE_ARCHIVE_COMMIT = "36e6bc1"
# The one deliberate change to the screen after the pin (2026-10-26,
# semicolon CSV): (the sentence now, the sentence of the pin).
PLAIN_NOT_TABULAR = (
    "fake.csv is not a table. Its first line does not split into columns at "
    "a comma, a semicolon or a tab.",
    "fake.csv could not be read (content not tabular).")

try:
    import pandas  # noqa: E402, F401
    import pyreadstat  # noqa: E402, F401

    CAN_READ_DATA = True
except Exception:  # pragma: no cover - depends on the machine
    CAN_READ_DATA = False

LINE_THREE = ("Data/Archive holds 3 archived file(s). "
              "This check does not read them.")
# The instruction on the line of a misplaced archive. Until this change the
# line said "It looks like an archive; the convention place is Data/Archive."
# Angelo's rule makes the only data archive Data/Archive, so the line now
# tells the person to move the files.
# CHANGED (2026-10-02, the ready-items build): the first sentence was
# "Archive folders belong directly in Data." The owner: "it should be
# possible to create for Data/Original/Archive and Data/Stata/Archive", so
# the sentence names the three places.
# CHANGED (2026-10-06, archive rule): the sentence was "An archive folder
# belongs directly in Data, Data/Original or Data/Stata.", and every
# instruction said "Data/Archive". The owner, 2026-10-04: "It should be
# permitted to do that for Doc/Technical, Doc/Questionnaire, Data/Original,
# Data/Stata. It should not create the Archive in Data or Doc top folders".
# The sentence names the two data archives, and an instruction names the
# Archive of the folder that holds the skipped folder.
RULE_SENTENCE = ("An Archive folder sits directly inside the folder of the "
                 "files it holds: Data/Original/Archive or Data/Stata/Archive.")
POINTER = f"{RULE_SENTENCE} Move these files to the Archive of their own folder."


def make_survey(tmp: Path, scenario: str = "S1_clean_pair") -> tuple[Path, Path]:
    """Copy one fixture scenario into a GEO_2024_LFS container.

    Returns (container, master folder).
    """
    container = tmp / "GEO_2024_LFS"
    inner = [p for p in (FIXTURES / scenario).iterdir() if p.is_dir()][0]
    shutil.copytree(inner, container / inner.name)
    (container / (inner.name + "_A_GLD")).mkdir(exist_ok=True)
    return container, container / inner.name


def fill_archive(folder: Path, stata_dir: Path) -> None:
    """Two .dta files and one .csv that WOULD change the report if read.

    hh_roster.dta shares its name with the delivered dataset, LFS_2022.dta
    holds the same bytes under another name, and hh_roster.csv would be a
    third format of hh_roster. TestTheArchiveFilesAreRealEvidence proves
    that the same three files in Data/Stata change the report.
    """
    folder.mkdir(parents=True, exist_ok=True)
    # Read first: the evidence test fills Data/Stata itself, where the
    # first target is the source.
    data = (stata_dir / "hh_roster.dta").read_bytes()
    (folder / "hh_roster.dta").write_bytes(data)
    (folder / "LFS_2022.dta").write_bytes(data)
    (folder / "hh_roster.csv").write_text("hhid,size\n1,3\n2,5\n", encoding="utf-8")


def run(container: Path, meta: Path, module=data_check) -> dict:
    return module.run_data_check(container, meta)


def screen(summary: dict, meta: Path, module=data_check) -> str:
    ui.force_plain()
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        module.terminal_report(summary, meta)
    return buffer.getvalue()


def markdown(summary: dict, path: Path, module=data_check) -> str:
    module.write_markdown(path, summary)
    return path.read_text(encoding="utf-8")


def verdict_parts(summary: dict) -> dict:
    """Everything that decides or describes the verdict, without paths."""
    keys = ("status", "situation", "harmonization_can_begin",
            "stata_dta_present", "counts", "rows", "names", "content_matches",
            "duplicate_files", "conversions_needed", "conversion_log")
    return {key: summary.get(key) for key in keys}


def profiled_paths(meta: Path, master: Path) -> list[str]:
    """The files dataset_profiles.json holds, relative to the master folder."""
    payload = json.loads((meta / "dataset_profiles.json").read_text(encoding="utf-8"))
    out = []
    for key in payload["profiles"]:
        path = Path(key)
        try:
            out.append(path.relative_to(master).as_posix())
        except ValueError:
            out.append(path.resolve().relative_to(master.resolve()).as_posix())
    return sorted(out)


@unittest.skipUnless(CAN_READ_DATA, "pandas and pyreadstat are needed to read the fixtures")
class ArchiveCase(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(ui.force_plain)
        self.tmp = Path(self._tmp.name)
        ui.force_plain()

    def survey(self, name: str, scenario: str = "S1_clean_pair") -> tuple[Path, Path, Path]:
        """(container, master folder, metadata folder) under its own folder."""
        base = self.tmp / name
        base.mkdir()
        container, master = make_survey(base, scenario)
        return container, master, base / "meta"


class TestTheArchiveIsCountedAndNotRead(ArchiveCase):
    """Data/Archive with two .dta files and one .csv."""

    def setUp(self) -> None:
        super().setUp()
        self.plain_container, self.plain_master, self.plain_meta = self.survey("without")
        self.container, self.master, self.meta = self.survey("with")
        fill_archive(self.master / "Data" / "Archive", self.master / "Data" / "Stata")
        self.without = run(self.plain_container, self.plain_meta)
        self.summary = run(self.container, self.meta)

    def test_the_json_counts_three_files(self) -> None:
        self.assertEqual({"folder": "Data/Archive", "files": 3},
                         self.summary["archived_data"])

    def test_the_screen_prints_the_line_without_a_note(self) -> None:
        text = screen(self.summary, self.meta)
        self.assertIn(LINE_THREE + "\n", text)
        self.assertNotIn("should be named", text)
        self.assertNotIn(POINTER, text)

    def test_the_markdown_prints_the_line_without_a_note(self) -> None:
        text = markdown(self.summary, self.meta / "data_check.md")
        # A paragraph of its own: a blank line before and after it.
        self.assertIn("\n\n" + LINE_THREE + "\n\n", text)
        self.assertNotIn("should be named", text)

    def test_no_archived_file_is_in_the_inventory(self) -> None:
        files = [(f["folder"], f["name"]) for entry in self.summary["names"]
                 for f in entry["files"]]
        self.assertEqual([("Original", "hh_roster.sav"), ("Stata", "hh_roster.dta")],
                         sorted(files))
        self.assertNotIn("LFS_2022", json.dumps(self.summary["names"]))
        self.assertNotIn("hh_roster.csv", json.dumps(self.summary))

    def test_no_archived_file_is_compared_or_profiled(self) -> None:
        compared = [(c["folder"], c["file"]) for entry in self.summary["names"]
                    for c in entry["comparisons"]]
        self.assertTrue(all(folder in ("Original", "Stata") for folder, _ in compared))
        self.assertEqual([], self.summary["content_matches"])
        self.assertEqual([], self.summary["duplicate_files"])
        profiled = profiled_paths(self.meta, self.master)
        self.assertTrue(profiled, "the delivered pair was not profiled at all")
        self.assertFalse([p for p in profiled if p.startswith("Data/Archive")], profiled)
        self.assertEqual(profiled_paths(self.plain_meta, self.plain_master), profiled)

    def test_the_verdict_is_the_same_as_without_the_folder(self) -> None:
        self.assertEqual("success", self.without["status"])
        self.assertEqual(verdict_parts(self.without), verdict_parts(self.summary))
        self.assertEqual(self.without["gate"], self.summary["gate"])
        self.assertEqual(self.without["skipped_subdirectories"],
                         self.summary["skipped_subdirectories"])

    def test_the_status_word_on_the_screen_is_the_same(self) -> None:
        first = screen(self.without, self.plain_meta).splitlines()[0]
        self.assertEqual(first, screen(self.summary, self.meta).splitlines()[0])
        self.assertTrue(first.endswith(": OK"), first)


class TestTheArchiveFilesAreRealEvidence(ArchiveCase):
    """The other direction: the same three files in Data/Stata DO change the
    report, so the test above proves the folder is not read. It does not
    pass only because the files are unreadable."""

    def test_the_same_files_in_data_stata_change_the_report(self) -> None:
        plain_container, _, plain_meta = self.survey("without")
        container, master, meta = self.survey("in_stata")
        fill_archive(master / "Data" / "Stata", master / "Data" / "Stata")
        without = run(plain_container, plain_meta)
        summary = run(container, meta)
        self.assertNotEqual(verdict_parts(without), verdict_parts(summary))
        self.assertIn("LFS_2022", json.dumps(summary["names"]))
        self.assertEqual("completed_with_findings", summary["status"])
        self.assertIsNone(summary["archived_data"])


class TestOtherCapitals(ArchiveCase):
    """A hand-made folder with other capitals still counts, with a note."""

    def test_a_lowercase_folder_is_counted_with_the_rename_note(self) -> None:
        container, master, meta = self.survey("lower")
        archive = master / "Data" / "archive"
        archive.mkdir()
        (archive / "LFS_2022.dta").write_bytes(
            (master / "Data" / "Stata" / "hh_roster.dta").read_bytes())
        (archive / "notes.txt").write_text("retired in 2024", encoding="utf-8")
        summary = run(container, meta)
        self.assertEqual({"folder": "Data/archive", "files": 2}, summary["archived_data"])
        line = ("Data/Archive holds 2 archived file(s). This check does not read them. "
                "Data/archive should be named Data/Archive. "
                "Rename the folder when convenient.")
        self.assertIn(line + "\n", screen(summary, meta))
        self.assertIn("\n\n" + line + "\n\n", markdown(summary, meta / "data_check.md"))
        self.assertEqual("success", summary["status"])
        self.assertNotIn("LFS_2022", json.dumps(summary["names"]))

    def test_upper_case_gets_the_note_with_its_own_spelling(self) -> None:
        container, master, meta = self.survey("upper")
        (master / "Data" / "ARCHIVE").mkdir()
        (master / "Data" / "ARCHIVE" / "old.csv").write_text("a\n1\n", encoding="utf-8")
        summary = run(container, meta)
        self.assertEqual({"folder": "Data/ARCHIVE", "files": 1}, summary["archived_data"])
        self.assertIn("Data/ARCHIVE should be named Data/Archive.", screen(summary, meta))

    def test_files_in_nested_folders_are_counted(self) -> None:
        container, master, meta = self.survey("nested")
        deep = master / "Data" / "Archive" / "2022" / "q1"
        deep.mkdir(parents=True)
        (deep / "a.dta").write_bytes(b"not read")
        (master / "Data" / "Archive" / "b.sav").write_bytes(b"not read")
        summary = run(container, meta)
        self.assertEqual({"folder": "Data/Archive", "files": 2}, summary["archived_data"])
        self.assertEqual("success", summary["status"])

    def test_a_similar_name_is_not_the_archive(self) -> None:
        """The match is the whole name. Archives and old_archive are not it."""
        container, master, meta = self.survey("similar")
        for name in ("Archives", "old_archive"):
            (master / "Data" / name).mkdir()
            (master / "Data" / name / "x.dta").write_bytes(b"x")
        (master / "Data" / "Archive.zip").write_bytes(b"a file, not a folder")
        summary = run(container, meta)
        self.assertIsNone(summary["archived_data"])
        self.assertNotIn("archived file(s)", screen(summary, meta))

    def test_the_exact_name_wins_when_two_folders_exist(self) -> None:
        """Only a case-sensitive disk can hold both, so the lookup is tested
        on a stand-in listing rather than on the disk."""

        class Entry:
            def __init__(self, name: str, is_folder: bool = True) -> None:
                self.name = name
                self._is_folder = is_folder

            def __lt__(self, other: "Entry") -> bool:
                return self.name < other.name

            def is_dir(self) -> bool:
                return self._is_folder

        class Listing:
            def __init__(self, *entries: Entry) -> None:
                self.entries = entries

            def iterdir(self):
                return iter(self.entries)

        lower, exact = Entry("archive"), Entry("Archive")
        self.assertIs(exact, data_check.find_data_archive(Listing(lower, exact)))
        self.assertIs(exact, data_check.find_data_archive(Listing(exact, lower)))
        self.assertIs(lower, data_check.find_data_archive(Listing(lower, Entry("Stata"))))
        self.assertIsNone(data_check.find_data_archive(
            Listing(Entry("Archive", is_folder=False), Entry("Original"))))


class TestNothingDelivered(ArchiveCase):
    """Archived files are not a delivery."""

    def test_an_archive_alone_is_still_nothing_delivered(self) -> None:
        base = self.tmp / "empty"
        master = base / "GEO_2024_LFS" / "GEO_2024_LFS_V01_M"
        (master / "Data" / "Original").mkdir(parents=True)
        (master / "Data" / "Stata").mkdir(parents=True)
        (base / "GEO_2024_LFS" / "GEO_2024_LFS_V01_M_A_GLD").mkdir()
        (master / "Data" / "Archive").mkdir()
        (master / "Data" / "Archive" / "LFS_2022.dta").write_bytes(b"x")
        meta = base / "meta"
        summary = run(base / "GEO_2024_LFS", meta)
        self.assertEqual("no_source_datasets", summary["status"])
        self.assertEqual(0, summary["counts"]["names_total"])
        self.assertEqual({"folder": "Data/Archive", "files": 1}, summary["archived_data"])
        self.assertIn("Data/Archive holds 1 archived file(s).", screen(summary, meta))


class TestArchiveFoldersInsideOriginalAndStata(ArchiveCase):
    """Data/Stata/archive is a valid archive: counted, not skipped, not read.

    CHANGED (2026-10-02, the ready-items build): the class tested that a
    skipped subfolder named archive gets the instruction. The owner: "In
    creating an archive, it should be possible to create for
    Data/Original/Archive and Data/Stata/Archive". The folder is an
    archive now, so it gets the archive line and no skipped line, and the
    other subfolder keeps its plain skipped line.
    """

    def setUp(self) -> None:
        super().setUp()
        self.container, self.master, self.meta = self.survey("nested_archive")
        stata = self.master / "Data" / "Stata"
        self.archive = stata / "archive"
        self.archive.mkdir()
        shutil.copy2(stata / "hh_roster.dta", self.archive / "LFS_ECSTAT_ENG_2022.dta")
        (self.archive / "LFS_2022.csv").write_text("a\n1\n", encoding="utf-8")
        self.delivery = stata / "2024_delivery"
        self.delivery.mkdir()
        (self.delivery / "hh_2024.dta").write_bytes(b"x")
        self.summary = run(self.container, self.meta)
        self.skipped = {Path(e["folder"]).name: e
                        for e in self.summary["skipped_subdirectories"]}

    LINE = ("Data/Stata/Archive holds 2 archived file(s). This check does not "
            "read them. Data/Stata/archive should be named Data/Stata/Archive. "
            "Rename the folder when convenient.")

    def test_the_archive_is_counted_and_not_skipped(self) -> None:
        self.assertNotIn("archive", self.skipped)
        self.assertEqual(1, self.skipped["2024_delivery"]["file_count"])
        self.assertEqual([{"folder": "Data/Stata/archive", "files": 2}],
                         self.summary["folder_archives"])
        files = [f["name"] for entry in self.summary["names"] for f in entry["files"]]
        self.assertEqual(["hh_roster.dta", "hh_roster.sav"], sorted(files))
        self.assertEqual("success", self.summary["status"])
        # Directly under Data/Stata is not directly under Data.
        self.assertIsNone(self.summary["archived_data"])

    def test_the_screen_has_the_archive_line_and_no_pointer(self) -> None:
        lines = screen(self.summary, self.meta).splitlines()
        self.assertIn(self.LINE, lines)
        self.assertIn(f"Not looked in: {self.skipped['2024_delivery']['folder']} "
                      "(1 file(s) inside)", lines)
        self.assertEqual(0, sum(POINTER in line for line in lines))
        self.assertFalse([line for line in lines
                          if line.startswith("Not looked in:")
                          and "Stata/archive" in line])

    def test_the_markdown_has_the_archive_line_and_no_row_for_it(self) -> None:
        text = markdown(self.summary, self.meta / "data_check.md")
        self.assertIn(self.LINE + "\n", text)
        self.assertIn(f"| `{self.skipped['2024_delivery']['folder']}` | 1 |", text)
        self.assertNotIn("Stata/archive`", text)
        self.assertEqual(0, text.count(POINTER))
        self.assertNotIn(data_check.ARCHIVE_TABLE_NOTE, text)

    def test_a_correctly_named_archive_gets_no_rename_note(self) -> None:
        self.archive.rename(self.archive.parent / "Archive")
        summary = run(self.container, self.meta)
        lines = screen(summary, self.meta).splitlines()
        self.assertIn("Data/Stata/Archive holds 2 archived file(s). This check "
                      "does not read them.", lines)
        self.assertFalse([line for line in lines if "should be named" in line])

    def test_the_pointer_ignores_capitals_and_nothing_else(self) -> None:
        for name, expected in (("archive", True), ("Archive", True), ("ARCHIVE", True),
                               ("archives", False), ("2022_archive", False),
                               ("2024_delivery", False)):
            with self.subTest(name=name):
                pointer = data_check.skipped_pointer({"name": name})
                self.assertEqual(expected, POINTER in pointer)


class TestAMisplacedArchiveGetsAnInstruction(ArchiveCase):
    """Data/Original/Archive is a valid archive. Its line is a count.

    CHANGED (2026-10-02, the ready-items build): Data/Original/Archive was
    misplaced, and its skipped line was an instruction. The owner: "In
    creating an archive, it should be possible to create for
    Data/Original/Archive and Data/Stata/Archive". It gets the archive line
    now and no skipped line. Folders with similar names are ordinary
    subfolders and keep the plain line. The archive is not a finding, so
    the verdict is the same as for the survey without these folders.
    """

    def setUp(self) -> None:
        super().setUp()
        self.plain_container, _, self.plain_meta = self.survey("plain")
        self.container, self.master, self.meta = self.survey("misplaced")
        original = self.master / "Data" / "Original"
        stata = self.master / "Data" / "Stata"
        for folder, files in ((original / "Archive", ("LFS_2022.sav", "LFS_2021.sav")),
                              (original / "Archive_2022", ("hh_2022.sav",)),
                              (stata / "archives", ("hh_2021.dta",))):
            folder.mkdir()
            for name in files:
                (folder / name).write_bytes(b"not read")
        self.without = run(self.plain_container, self.plain_meta)
        self.summary = run(self.container, self.meta)
        self.skipped = {Path(e["folder"]).name: e
                        for e in self.summary["skipped_subdirectories"]}

    LINE = ("Data/Original/Archive holds 2 archived file(s). This check does "
            "not read them.")

    def test_the_pointer_is_the_instruction(self) -> None:
        # CHANGED (2026-10-06, archive rule): the instruction ended "Move
        # these files to Data/Archive." The owner, 2026-10-04: "It should not
        # create the Archive in Data or Doc top folders".
        self.assertEqual(f"{RULE_SENTENCE} Move these files to the Archive of "
                         "their own folder.", data_check.ARCHIVE_POINTER)
        self.assertEqual(f". {RULE_SENTENCE} Move these files to the Archive of "
                         "their own folder.",
                         data_check.skipped_pointer({"name": "Archive"}))

    def test_the_screen_line_is_the_count(self) -> None:
        lines = screen(self.summary, self.meta).splitlines()
        self.assertIn(self.LINE, lines)
        self.assertFalse([line for line in lines
                          if line.startswith("Not looked in:")
                          and line.rstrip().endswith("Archive (2 file(s) inside)")])

    def test_the_markdown_has_the_count_and_no_row(self) -> None:
        text = markdown(self.summary, self.meta / "data_check.md")
        self.assertIn(self.LINE + "\n", text)
        self.assertNotIn("Original/Archive`", text)

    def test_similar_names_keep_the_plain_line(self) -> None:
        lines = screen(self.summary, self.meta).splitlines()
        self.assertIn(f"Not looked in: {self.skipped['Archive_2022']['folder']} "
                      "(1 file(s) inside)", lines)
        self.assertIn(f"Not looked in: {self.skipped['archives']['folder']} "
                      "(1 file(s) inside)", lines)
        self.assertEqual(0, sum(POINTER in line for line in lines))
        text = markdown(self.summary, self.meta / "data_check.md")
        self.assertIn(f"| `{self.skipped['Archive_2022']['folder']}` | 1 |", text)
        self.assertIn(f"| `{self.skipped['archives']['folder']}` | 1 |", text)
        self.assertEqual(0, text.count(POINTER))

    def test_the_folder_stays_skipped_and_the_survey_stays_ok(self) -> None:
        # CHANGED (2026-10-02, the ready-items build): Archive was one of the
        # skipped folders. It is the archive Data/Original/Archive now.
        self.assertEqual({"Archive_2022": 1, "archives": 1},
                         {name: e["file_count"] for name, e in self.skipped.items()})
        self.assertEqual([{"folder": "Data/Original/Archive", "files": 2}],
                         self.summary["folder_archives"])
        files = [f["name"] for entry in self.summary["names"] for f in entry["files"]]
        self.assertEqual(["hh_roster.dta", "hh_roster.sav"], sorted(files))
        self.assertEqual("success", self.summary["status"])
        self.assertEqual(verdict_parts(self.without), verdict_parts(self.summary))
        self.assertIsNone(self.summary["archived_data"])
        first = screen(self.summary, self.meta).splitlines()[0]
        self.assertTrue(first.endswith(": OK"), first)


class TestANestedMisplacedArchiveIsNamed(ArchiveCase):
    """A folder named archive deeper below Data/Original or Data/Stata.

    The skipped folder that holds it names it on its line and in its row.
    A skipped folder without one keeps the plain line, and the Markdown
    table adds its archive sentence only when a row carries an instruction.
    """

    # CHANGED (2026-10-02, the ready-items build): the rule sentence was
    # "Archive folders belong directly in Data." The owner: "it should be
    # possible to create for Data/Original/Archive and Data/Stata/Archive".
    # CHANGED (2026-10-06, archive rule): both instructions said "to
    # Data/Archive". The owner, 2026-10-04: "It should not create the
    # Archive in Data or Doc top folders". Each names the Archive of the
    # folder that holds the skipped folder: 2022 is in Data/Stata, and
    # 2024_delivery is in Data/Original.
    ONE = (f"It holds the archive folder 2022/q1/archive. {RULE_SENTENCE} "
           "Move the files of that folder to Data/Stata/Archive.")
    TWO = ("It holds the archive folders 2024_delivery/old/Archive, "
           f"2024_delivery/sub/ARCHIVE. {RULE_SENTENCE} "
           "Move the files of those folders to Data/Original/Archive.")

    def setUp(self) -> None:
        super().setUp()
        self.plain_container, _, self.plain_meta = self.survey("plain")
        self.container, self.master, self.meta = self.survey("nested")
        original = self.master / "Data" / "Original"
        stata = self.master / "Data" / "Stata"
        for folder, name in ((stata / "2022" / "q1" / "archive", "LFS_2022.dta"),
                             (stata / "2022" / "q1" / "archive" / "old" / "Archive",
                              "LFS_2021.dta"),
                             (stata / "2022", "notes.txt"),
                             (original / "2024_delivery" / "old" / "Archive", "a.sav"),
                             (original / "2024_delivery" / "sub" / "ARCHIVE", "b.sav"),
                             (stata / "Archive_2022" / "archives", "c.dta"),
                             (stata / "archive" / "x" / "archive", "d.dta")):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(b"not read")
        self.without = run(self.plain_container, self.plain_meta)
        self.summary = run(self.container, self.meta)
        self.skipped = {Path(e["folder"]).name: e
                        for e in self.summary["skipped_subdirectories"]}

    def test_the_json_names_the_outermost_archive_folders(self) -> None:
        self.assertEqual(["2022/q1/archive"], self.skipped["2022"]["archives_inside"])
        self.assertEqual(["2024_delivery/old/Archive", "2024_delivery/sub/ARCHIVE"],
                         self.skipped["2024_delivery"]["archives_inside"])
        # No folder named archive below it: the entry has no new key.
        self.assertNotIn("archives_inside", self.skipped["Archive_2022"])
        # CHANGED (2026-10-02, the ready-items build): Data/Stata/archive was
        # a skipped folder with its own instruction. The owner: "it should be
        # possible to create for Data/Original/Archive and
        # Data/Stata/Archive". It is a valid archive now: not skipped, and
        # the archive folder below it is part of it.
        self.assertNotIn("archive", self.skipped)
        self.assertEqual([{"folder": "Data/Stata/archive", "files": 1}],
                         self.summary["folder_archives"])
        self.assertEqual({"2022": 3, "2024_delivery": 2, "Archive_2022": 1},
                         {name: e["file_count"] for name, e in self.skipped.items()})

    def test_the_screen_lines_name_the_folders(self) -> None:
        lines = screen(self.summary, self.meta).splitlines()
        self.assertIn(f"Not looked in: {self.skipped['2022']['folder']} "
                      f"(3 file(s) inside). {self.ONE}", lines)
        self.assertIn(f"Not looked in: {self.skipped['2024_delivery']['folder']} "
                      f"(2 file(s) inside). {self.TWO}", lines)
        self.assertIn(f"Not looked in: {self.skipped['Archive_2022']['folder']} "
                      "(1 file(s) inside)", lines)
        # CHANGED (2026-10-02, the ready-items build): Data/Stata/archive had
        # a skipped line with the pointer. It is a valid archive now (the
        # owner: "it should be possible to create for Data/Original/Archive
        # and Data/Stata/Archive"), so it has the archive line.
        self.assertIn("Data/Stata/Archive holds 1 archived file(s). This check "
                      "does not read them. Data/Stata/archive should be named "
                      "Data/Stata/Archive. Rename the folder when convenient.",
                      lines)
        self.assertEqual(0, sum(POINTER in line for line in lines))

    def test_the_markdown_rows_name_the_folders_and_the_intro_says_where(self) -> None:
        text = markdown(self.summary, self.meta / "data_check.md")
        self.assertIn(f"| `{self.skipped['2022']['folder']}`. {self.ONE} | 3 |", text)
        self.assertIn(f"| `{self.skipped['2024_delivery']['folder']}`. {self.TWO} | 2 |",
                      text)
        self.assertIn(f"| `{self.skipped['Archive_2022']['folder']}` | 1 |", text)
        # CHANGED (2026-10-06, archive rule): the sentence said "to
        # Data/Archive instead". The owner, 2026-10-04: "It should not create
        # the Archive in Data or Doc top folders".
        self.assertIn("If real datasets are in one of these, move them up a level. "
                      "Move the files of a folder named archive to "
                      "Data/Original/Archive or Data/Stata/Archive instead, "
                      "whichever folder holds it.\n", text)

    def test_the_verdict_is_the_same_as_without_the_folders(self) -> None:
        self.assertEqual("success", self.summary["status"])
        self.assertEqual(verdict_parts(self.without), verdict_parts(self.summary))
        self.assertIsNone(self.summary["archived_data"])

    def test_an_ordinary_subfolder_gets_no_archive_sentence(self) -> None:
        container, master, meta = self.survey("ordinary")
        delivery = master / "Data" / "Original" / "2024_delivery" / "archives_2022"
        delivery.mkdir(parents=True)
        (delivery / "extra.sav").write_bytes(b"x")
        summary = run(container, meta)
        self.assertEqual(["2024_delivery"],
                         [e["name"] for e in summary["skipped_subdirectories"]])
        self.assertNotIn("archives_inside", summary["skipped_subdirectories"][0])
        text = markdown(summary, meta / "data_check.md")
        self.assertIn("If real datasets are in one of these, move them up a level.\n",
                      text)
        self.assertNotIn(data_check.ARCHIVE_TABLE_NOTE, text)
        self.assertNotIn(data_check.ARCHIVE_RULE, text)
        self.assertNotIn(data_check.ARCHIVE_RULE, screen(summary, meta))


class TestWithoutTheFolderNoLineAppears(ArchiveCase):
    """A survey without Data/Archive gets no archive line and a null field.

    This class needs no git, so it runs in a copy of the repository without
    its history. The byte comparison with the old module is below.
    """

    def test_archived_data_is_null_and_no_line_appears(self) -> None:
        container, master, meta = self.survey("absent")
        summary = run(container, meta)
        self.assertIn("archived_data", summary)
        self.assertIsNone(summary["archived_data"])
        self.assertIn('"archived_data": null', json.dumps(summary))
        self.assertEqual([], summary["folder_archives"])
        for text in (screen(summary, meta), markdown(summary, meta / "data_check.md")):
            self.assertNotIn("archived file(s)", text)
            self.assertNotIn("Data/Archive", text)
            self.assertNotIn("should be named", text)


def before_archive_module(tmp: Path):
    """data_check.py as it was at BEFORE_ARCHIVE_COMMIT, imported from a file.

    None when git or the commit is not available, for example in a copy of
    the repository without its history.
    """
    try:
        source = subprocess.run(
            ["git", "-C", str(REPO), "show",
             f"{BEFORE_ARCHIVE_COMMIT}:Codes/datacheck/data_check.py"],
            capture_output=True, check=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    path = tmp / "data_check_before_archive.py"
    path.write_bytes(source)
    spec = importlib.util.spec_from_file_location("data_check_before_archive", path)
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up in sys.modules while the class is made.
    sys.modules[spec.name] = module
    saved = list(sys.path)
    # CHANGED (2026-10-27, check audit): ensure_stata_inputs has no
    # is_helper now (the word rule is gone), and the old module imports it.
    # The old module gets a stand-in for its import only. Its one use is the
    # likely_helper field, which the comparison below leaves out.
    import ensure_stata_inputs  # noqa: PLC0415

    stand_in = not hasattr(ensure_stata_inputs, "is_helper")
    if stand_in:
        ensure_stata_inputs.is_helper = lambda path: False
    try:
        spec.loader.exec_module(module)
    finally:
        # The module puts its own folder first on sys.path. Its imports are
        # already loaded from Codes/datacheck, so the entry is removed again.
        sys.path[:] = saved
        if stand_in:
            del ensure_stata_inputs.is_helper
    return module


def without_helper_flag(value):
    """``value`` with every likely_helper key left out (added 2026-10-27).

    The check audit removed the field. The old module still writes it, so
    the comparison of the summaries leaves it out and compares every other
    key as before."""
    if isinstance(value, dict):
        return {key: without_helper_flag(item) for key, item in value.items()
                if key != "likely_helper"}
    if isinstance(value, list):
        return [without_helper_flag(item) for item in value]
    return value


class TestWithoutTheFolderNothingChanges(ArchiveCase):
    """A survey without Data/Archive gets the report it got before."""

    SCENARIOS = ("S1_clean_pair", "S2_convert_needed", "S5_unreadable_and_unverifiable",
                 "S7_clean_stata_only", "S8_cross_name_duplicate")

    def setUp(self) -> None:
        super().setUp()
        self.before = before_archive_module(self.tmp)
        if self.before is None:
            self.skipTest(f"git show {BEFORE_ARCHIVE_COMMIT} is not available here")

    def add_skipped_folder(self, master: Path) -> None:
        """A non-archive subfolder, so the skipped table is compared too."""
        delivery = master / "Data" / "Original" / "2024_delivery"
        delivery.mkdir(parents=True, exist_ok=True)
        (delivery / "extra.sav").write_bytes(b"x")

    def test_the_reports_are_byte_identical_to_the_old_module(self) -> None:
        # CHANGED (2026-10-27, check audit): a scenario with a flag of
        # data-check is left out of the byte comparison. The flags are new
        # (a source or a format that no reader opens is a flag, and the
        # state stays OK), so the old module cannot write them. Only S5 has
        # a flag, and every other scenario is compared byte for byte as
        # before. The owner: "checks flag, never block".
        flagged: list[str] = []
        for scenario in self.SCENARIOS:
            with self.subTest(scenario=scenario):
                container, master, meta = self.survey(scenario, scenario)
                self.add_skipped_folder(master)
                if run(container, meta).get("flags"):
                    flagged.append(scenario)
                    continue
                old = run(container, meta, self.before)
                old_md = markdown(old, meta / "old.md", self.before)
                old_screen = screen(old, meta, self.before)
                new = run(container, meta)
                new_md = markdown(new, meta / "new.md")
                new_screen = screen(new, meta)

                self.assertEqual((meta / "old.md").read_bytes(),
                                 (meta / "new.md").read_bytes())
                self.assertEqual(old_md, new_md)
                # CHANGED (2026-10-26, semicolon CSV): the screen says
                # content_not_tabular in plain words, a change after the
                # archive change. Only that one sentence of S5 is put back
                # into its old words; every other byte is compared as before.
                self.assertEqual(old_screen, new_screen.replace(*PLAIN_NOT_TABULAR))
                self.assertTrue(old["skipped_subdirectories"], "the table was not compared")

                self.assertIsNone(new.pop("archived_data"))
                # CHANGED (2026-10-02, the ready-items build): the summary
                # has one more key, folder_archives, for the owner's
                # "Data/Original/Archive and Data/Stata/Archive". It is
                # empty here, and the reports above stay byte-identical.
                self.assertEqual([], new.pop("folder_archives"))
                for summary in (old, new):
                    summary.pop("created_at_utc")
                # CHANGED (2026-10-27, check audit): the summaries are
                # compared with no likely_helper field. The check audit
                # removed the field ("checks flag, never block", and the
                # owner's rule of 2026-10-08 against word rules). The new
                # summary has no such key at all.
                self.assertNotIn("likely_helper", json.dumps(new))
                self.assertEqual(json.dumps(without_helper_flag(old), indent=2),
                                 json.dumps(new, indent=2))
        self.assertEqual(["S5_unreadable_and_unverifiable"], flagged)

    def test_the_comparison_can_fail(self) -> None:
        """The other direction: the same comparison sees the new line."""
        container, master, meta = self.survey("present")
        fill_archive(master / "Data" / "Archive", master / "Data" / "Stata")
        old = run(container, meta, self.before)
        new = run(container, meta)
        self.assertNotEqual(markdown(old, meta / "old.md", self.before),
                            markdown(new, meta / "new.md"))
        self.assertNotEqual(screen(old, meta, self.before), screen(new, meta))


if __name__ == "__main__":
    unittest.main()
