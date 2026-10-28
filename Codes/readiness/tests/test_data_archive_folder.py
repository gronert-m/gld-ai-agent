"""Tests for the data archives on the readiness side.

CHANGED (2026-10-06, archive rule): this file tested that GFFS names
Data/Archive and that create_folder makes it. The owner, 2026-10-04: "It
should be permitted to do that for Doc/Technical, Doc/Questionnaire,
Data/Original, Data/Stata. It should not create the Archive in Data or Doc
top folders". The data archives are Data/Original/Archive and
Data/Stata/Archive in the master folder. Data/Archive is a legacy folder: a
survey that has one keeps it, but no tool creates a new one. Three things
are tested here, each in both directions:

1. The contract: the schema names the two data archives in the master
   folder only, lists Data/Archive and Doc/Archive as legacy folders, and
   keeps the filing destinations at the two Doc subfolders.
2. create_folder makes Data/Stata/Archive, and an existing folder with
   other capitals answers instead, so no second folder is made. It refuses
   a new Data/Archive with the four places. It refuses Data/Stata/Archive
   inside the harmonized folder and names the master folder as the
   convention place. Doc/Technical/Archive stays allowed in both folders.
3. The readiness verdict and the data-check board row are the same with
   and without an old Data/Archive. The folder neither adds a finding nor
   hides one.

Windows NTFS and default macOS APFS ignore case, so a second folder cannot
appear on those disks at all. The create_folder tests therefore also read
the path the answer names, which shows the folder the verb chose on any
disk.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import flag_helpers  # noqa: E402
import run_readiness  # noqa: E402
import survey_tools  # noqa: E402
import ui  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

DATACHECK = HERE.parents[1] / "datacheck"
FIXTURES = DATACHECK / "tests" / "fixtures" / "datacheck"
SCHEMA = HERE.parents[2] / "Environment Prepping" / "gffs_folder_schema.yaml"

try:
    import pandas  # noqa: E402, F401
    import pyreadstat  # noqa: E402, F401

    CAN_READ_DATA = True
except Exception:  # pragma: no cover - depends on the machine
    CAN_READ_DATA = False


def archive_like(folder: Path) -> list[str]:
    """The on-disk names of every child of ``folder`` that reads as archive."""
    return sorted(name for name in os.listdir(folder)
                  if name.casefold() == "archive")


def load_data_check():
    if str(DATACHECK) not in sys.path:
        sys.path.insert(0, str(DATACHECK))
    import data_check  # noqa: PLC0415

    return data_check


class TestTheContractNamesDataArchive(unittest.TestCase):
    """CHANGED (2026-10-06, archive rule): each test asserted Data/Archive
    in fixed_folder_names, in GFFS_FOLDERS and in the master folder. The
    owner, 2026-10-04: "It should not create the Archive in Data or Doc top
    folders". The same checks run on the two data archives, and Data/Archive
    is asserted to be a legacy folder outside both lists."""

    DATA_ARCHIVES = ("Data/Original/Archive", "Data/Stata/Archive")

    def schema(self) -> dict:
        import yaml  # noqa: PLC0415

        return yaml.safe_load(SCHEMA.read_text(encoding="utf-8"))

    def test_the_folder_is_a_fixed_name_and_create_folder_allows_it(self) -> None:
        for inner in self.DATA_ARCHIVES:
            with self.subTest(inner=inner):
                self.assertIn(inner, self.schema()["fixed_folder_names"])
                self.assertIn(inner, survey_tools.GFFS_FOLDERS)
        self.assertNotIn("Data/Archive", self.schema()["fixed_folder_names"])
        self.assertNotIn("Data/Archive", survey_tools.GFFS_FOLDERS)
        self.assertEqual(["Data/Archive", "Doc/Archive"],
                         self.schema()["legacy_archive_folders"])
        self.assertEqual(("Data/Archive", "Doc/Archive"),
                         survey_tools.TOP_ARCHIVE_FOLDERS)

    def test_the_master_folder_has_it_on_demand(self) -> None:
        tree = self.schema()["folder_tree"]
        master = {s["path"]: s for s in tree["master_folder"]["subfolders"]}
        for inner in self.DATA_ARCHIVES:
            with self.subTest(inner=inner):
                self.assertEqual("on demand", master[inner].get("created"))
        self.assertNotIn("Data/Archive", master)

    def test_the_harmonized_folder_does_not_have_it(self) -> None:
        tree = self.schema()["folder_tree"]
        paths = [s["path"] for s in tree["harmonized_folder"]["subfolders"]]
        for inner in (*self.DATA_ARCHIVES, "Data/Archive", "Doc/Archive"):
            with self.subTest(inner=inner):
                self.assertNotIn(inner, paths)
        self.assertIn("Doc/Technical/Archive", paths)
        self.assertIn("Doc/Questionnaires/Archive", paths)

    def test_the_filing_destinations_are_unchanged(self) -> None:
        paths = [d["path"] for d in self.schema()["doc_filing_destinations"]]
        self.assertEqual(["Doc/Questionnaires", "Doc/Technical"], paths)

    @unittest.skipUnless(CAN_READ_DATA, "data_check needs pandas")
    def test_data_check_uses_the_name_the_contract_uses(self) -> None:
        data_check = load_data_check()
        for parent in data_check.FOLDER_ARCHIVE_PARENTS:
            self.assertIn(f"Data/{parent}/{data_check.DATA_ARCHIVE_DIRNAME}",
                          self.schema()["fixed_folder_names"])
        self.assertIn(f"Data/{data_check.DATA_ARCHIVE_DIRNAME}",
                      self.schema()["legacy_archive_folders"])


class CreateFolderCase(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.container = base / "GEO_2024_LFS"
        self.master = self.container / "GEO_2024_LFS_V01_M"
        self.data = self.master / "Data"
        (self.data / "Stata").mkdir(parents=True)
        self.meta = base / "meta"
        self.meta.mkdir()
        self.tools = SurveyTools(self.container, metadata_dir=self.meta)
        self.asked: list[str] = []
        # Added 2026-10-27 (check audit): the lines of every panel, because
        # the refusals of the archive rule are panel flags now.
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

    def changes(self) -> list[dict]:
        path = self.meta / survey_tools.CHANGES_FILENAME
        if not path.exists():
            return []
        return json.loads(path.read_text())["changes"]


class TestCreateFolderMakesDataArchive(CreateFolderCase):
    """CHANGED (2026-10-06, archive rule): these tests created Data/Archive.
    The owner, 2026-10-04: "It should not create the Archive in Data or Doc
    top folders". A new Data/Archive is refused with the four places, and
    the same create checks run on Data/Stata/Archive."""

    # CHANGED (2026-10-27, check audit): the folder was refused with no
    # question. It is a flag in the panel now, with the four places, and a
    # no changes nothing. The owner's rule of 2026-10-01: flag a file
    # operation, and do not restrict it.
    def test_a_new_data_archive_is_refused_with_the_four_places(self) -> None:
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/Archive",
                                       confirm=self.no)
        self.assertEqual(flag_helpers.DECLINED, out)
        flag = flag_helpers.flag_of(
            "refusing: the folder GEO_2024_LFS_V01_M/Data/Archive is a new "
            f"archive at the top of Data. {survey_tools.ARCHIVE_RULE} No tool "
            "creates a new Data/Archive or Doc/Archive. Nothing changed.")
        self.assertIn(flag, self.lines)
        for place in ("Data/Original/Archive", "Data/Stata/Archive",
                      "Doc/Technical/Archive", "Doc/Questionnaires/Archive"):
            self.assertIn(place, flag)
        self.assertEqual(1, len(self.asked))
        self.assertEqual([], archive_like(self.data))
        self.assertEqual([], self.changes())

    def test_a_missing_archive_is_created_with_a_capital_a(self) -> None:
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/Stata/Archive",
                                       confirm=self.yes)
        self.assertIn("created", out)
        self.assertEqual(1, len(self.asked))
        self.assertEqual(["Archive"], archive_like(self.data / "Stata"))
        self.assertEqual([], archive_like(self.data))
        recorded = [c for c in self.changes() if c["action"] == "create folder"]
        self.assertEqual(["GEO_2024_LFS_V01_M/Data/Stata/Archive"],
                         [c["to"].replace("\\", "/") for c in recorded])

    def test_a_similar_name_does_not_block_the_create(self) -> None:
        """The guard matches the whole name, so Archives is not the archive."""
        (self.data / "Stata" / "Archives").mkdir()
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/Stata/Archive",
                                       confirm=self.yes)
        self.assertIn("created", out)
        self.assertEqual(["Archive"], archive_like(self.data / "Stata"))

    def test_a_no_creates_nothing(self) -> None:
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/Stata/Archive",
                                       confirm=lambda _: "no")
        self.assertIn("did not confirm", out)
        self.assertEqual([], archive_like(self.data / "Stata"))


class TestCreateFolderUsesAnExistingLowercaseFolder(CreateFolderCase):

    def setUp(self) -> None:
        super().setUp()
        (self.data / "archive").mkdir()
        (self.data / "archive" / "LFS_2022.dta").write_bytes(b"retired")

    def test_the_existing_folder_answers(self) -> None:
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/Archive",
                                       confirm=self.yes)
        self.assertIn("already exists", out)
        # The answer names the folder on disk, which proves the lookup ran
        # even on a disk that ignores case.
        self.assertIn("GEO_2024_LFS_V01_M/Data/archive", out.replace("\\", "/"))
        self.assertEqual([], self.asked)
        self.assertEqual(["archive"], archive_like(self.data))
        self.assertEqual([], self.changes())
        self.assertEqual(b"retired", (self.data / "archive" / "LFS_2022.dta").read_bytes())

    def test_other_capitals_answer_too(self) -> None:
        (self.data / "archive").rename(self.data / "ARCHIVE")
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/Archive",
                                       confirm=self.yes)
        self.assertIn("already exists", out)
        self.assertIn("Data/ARCHIVE", out.replace("\\", "/"))
        self.assertEqual([], self.asked)

    def test_the_lowercase_name_is_not_a_contract_folder(self) -> None:
        # CHANGED (2026-10-27, check audit): the lowercase name was refused
        # as a folder outside the GLD structure, with the list of the
        # contract folders. A folder outside the structure is a flag now,
        # and the existing lowercase archive answers, as it does for the
        # capital name. Nothing is asked and nothing changes.
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/archive",
                                       confirm=self.yes)
        self.assertIn("already exists; nothing to do.", out)
        self.assertEqual([], self.asked)
        self.assertEqual(["archive"], archive_like(self.data))


class TestCreateFolderKeepsDataArchiveInTheMasterFolder(CreateFolderCase):
    """The data archives belong to the master folder. The Doc archives
    belong to both.

    CHANGED (2026-10-06, archive rule): the folder was Data/Archive and the
    convention place GEO_2024_LFS_V01_M/Data/Archive; the Doc case was
    Doc/Archive. The owner, 2026-10-04: "It should be permitted to do that
    for Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It
    should not create the Archive in Data or Doc top folders". The same
    checks run on Data/Stata/Archive and Doc/Technical/Archive, and a new
    harmonized Data/Archive is refused by the top-archive rule.
    """

    HARMONIZED = "GEO_2024_LFS_V01_M_V01_A_GLD"
    POINTER = "The convention place is GEO_2024_LFS_V01_M/Data/Stata/Archive."

    def setUp(self) -> None:
        super().setUp()
        self.harmonized = self.container / self.HARMONIZED
        (self.harmonized / "Data" / "Harmonized").mkdir(parents=True)
        (self.harmonized / "Data" / "Stata").mkdir(parents=True)
        (self.harmonized / "Doc").mkdir()

    # CHANGED (2026-10-27, check audit): the helper asserted a refusal with
    # no question. The place is a flag in the panel now, and the calls of
    # these tests answer no, so nothing changes. The owner's rule of
    # 2026-10-01: flag a file operation, and do not restrict it.
    def assert_refused(self, out: str) -> None:
        self.assertEqual(flag_helpers.DECLINED, out)
        self.assertTrue(any(
            line.startswith("Data/Stata/Archive belongs in the master folder "
                            "only") and line.endswith(self.POINTER)
            for line in self.lines), self.lines)
        self.assertEqual(1, len(self.asked))
        self.assertEqual([], archive_like(self.harmonized / "Data" / "Stata"))
        self.assertEqual([], self.changes())

    def test_the_harmonized_folder_is_refused_from_the_survey_folder(self) -> None:
        self.assert_refused(self.tools.create_folder(
            f"{self.HARMONIZED}/Data/Stata/Archive", confirm=self.no))

    def test_the_harmonized_folder_is_refused_when_it_is_the_root(self) -> None:
        tools = SurveyTools(self.harmonized, metadata_dir=self.meta)
        self.assert_refused(tools.create_folder("Data/Stata/Archive",
                                                confirm=self.no))

    def test_a_new_harmonized_data_archive_is_refused(self) -> None:
        out = self.tools.create_folder(f"{self.HARMONIZED}/Data/Archive",
                                       confirm=self.no)
        self.assertEqual(flag_helpers.DECLINED, out)
        self.assertTrue(any(survey_tools.NEW_TOP_ARCHIVE_FLAG in line
                            for line in self.lines), self.lines)
        self.assertEqual(1, len(self.asked))
        self.assertEqual([], archive_like(self.harmonized / "Data"))

    # CHANGED (2026-10-27, check audit): the test was
    # test_an_existing_harmonized_archive_still_gets_the_refusal. With no
    # refusal, the existing lowercase archive answers that it exists, and
    # nothing is asked.
    def test_an_existing_harmonized_archive_is_reported(self) -> None:
        (self.harmonized / "Data" / "Stata" / "archive").mkdir()
        out = self.tools.create_folder(f"{self.HARMONIZED}/Data/Stata/Archive",
                                       confirm=self.yes)
        self.assertIn("already exists; nothing to do.", out)
        self.assertEqual([], self.asked)

    def test_the_master_folder_is_allowed_from_the_survey_folder(self) -> None:
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/Stata/Archive",
                                       confirm=self.yes)
        self.assertIn("created", out)
        self.assertEqual(["Archive"], archive_like(self.data / "Stata"))

    def test_the_master_folder_is_allowed_when_it_is_the_root(self) -> None:
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        out = tools.create_folder("Data/Stata/Archive", confirm=self.yes)
        self.assertIn("created", out)
        self.assertEqual(1, len(self.asked))
        self.assertEqual(["Archive"], archive_like(self.data / "Stata"))

    def test_doc_archive_is_allowed_in_the_harmonized_folder(self) -> None:
        out = self.tools.create_folder(f"{self.HARMONIZED}/Doc/Technical/Archive",
                                       confirm=self.yes)
        self.assertIn("created", out)
        self.assertEqual(["Archive"],
                         archive_like(self.harmonized / "Doc" / "Technical"))
        self.assertEqual([], archive_like(self.harmonized / "Doc"))


@unittest.skipUnless(CAN_READ_DATA, "pandas and pyreadstat are needed to read the fixtures")
class TestTheReadinessVerdictIgnoresTheArchive(unittest.TestCase):
    """The board row and the verdict box read the data-check report. Both
    must be the same with and without Data/Archive."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(ui.force_plain)
        self.tmp = Path(self._tmp.name)
        self.data_check = load_data_check()
        ui.force_plain()

    def run_check(self, name: str, scenario: str, archive: bool) -> tuple[dict, Path]:
        base = self.tmp / name
        container = base / "GEO_2024_LFS"
        inner = [p for p in (FIXTURES / scenario).iterdir() if p.is_dir()][0]
        master = container / inner.name
        shutil.copytree(inner, master)
        (container / (inner.name + "_A_GLD")).mkdir()
        if archive:
            folder = master / "Data" / "archive"
            folder.mkdir()
            (folder / "LFS_2022.dta").write_bytes(b"retired")
            (folder / "LFS_2022.csv").write_text("a\n1\n", encoding="utf-8")
        meta = base / "meta"
        return self.data_check.run_data_check(container, meta), meta

    def verdict(self, summary: dict, meta: Path) -> tuple[tuple[str, str], str]:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            run_readiness._verdict_summary(meta, summary)
        return run_readiness.data_check_row(summary, 0), buffer.getvalue()

    def check_scenario(self, scenario: str, expected_mark: str) -> None:
        without, meta_a = self.run_check(scenario + "_without", scenario, archive=False)
        with_archive, meta_b = self.run_check(scenario + "_with", scenario, archive=True)
        self.assertIsNone(without["archived_data"])
        self.assertEqual({"folder": "Data/archive", "files": 2},
                         with_archive["archived_data"])
        row_a, box_a = self.verdict(without, meta_a)
        row_b, box_b = self.verdict(with_archive, meta_b)
        self.assertEqual(row_a, row_b)
        self.assertEqual(box_a, box_b)
        self.assertEqual(expected_mark, row_b[0])
        self.assertEqual(without["status"], with_archive["status"])

    def test_a_clean_survey_stays_ok(self) -> None:
        self.check_scenario("S1_clean_pair", "ok")

    def test_a_survey_with_findings_stays_in_review(self) -> None:
        self.check_scenario("S2_convert_needed", "review")


if __name__ == "__main__":
    unittest.main()
