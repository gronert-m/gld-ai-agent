"""Tests for Data/Archive on the readiness side.

GFFS names Data/Archive in the master folder for data files retired from
the current delivery. Three things are tested here, each in both
directions:

1. The contract: the schema names the folder in the master folder only,
   create_folder is allowed to make it, and the filing destinations stay
   the two Doc subfolders.
2. create_folder makes Data/Archive, and an existing folder with other
   capitals answers instead, so no second folder is made. It refuses
   Data/Archive inside the harmonized folder and names the master folder
   as the convention place. Doc/Archive stays allowed in both folders.
3. The readiness verdict and the data-check board row are the same with
   and without the folder. The folder neither adds a finding nor hides one.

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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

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

    def schema(self) -> dict:
        import yaml  # noqa: PLC0415

        return yaml.safe_load(SCHEMA.read_text(encoding="utf-8"))

    def test_the_folder_is_a_fixed_name_and_create_folder_allows_it(self) -> None:
        self.assertIn("Data/Archive", self.schema()["fixed_folder_names"])
        self.assertIn("Data/Archive", survey_tools.GFFS_FOLDERS)

    def test_the_master_folder_has_it_on_demand(self) -> None:
        tree = self.schema()["folder_tree"]
        master = {s["path"]: s for s in tree["master_folder"]["subfolders"]}
        self.assertEqual("on demand", master["Data/Archive"].get("created"))

    def test_the_harmonized_folder_does_not_have_it(self) -> None:
        tree = self.schema()["folder_tree"]
        paths = [s["path"] for s in tree["harmonized_folder"]["subfolders"]]
        self.assertNotIn("Data/Archive", paths)
        self.assertIn("Doc/Archive", paths)

    def test_the_filing_destinations_are_unchanged(self) -> None:
        paths = [d["path"] for d in self.schema()["doc_filing_destinations"]]
        self.assertEqual(["Doc/Questionnaires", "Doc/Technical"], paths)

    @unittest.skipUnless(CAN_READ_DATA, "data_check needs pandas")
    def test_data_check_uses_the_name_the_contract_uses(self) -> None:
        data_check = load_data_check()
        self.assertIn(f"Data/{data_check.DATA_ARCHIVE_DIRNAME}",
                      self.schema()["fixed_folder_names"])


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

    def yes(self, prompt: str) -> str:
        self.asked.append(prompt)
        return "yes"

    def changes(self) -> list[dict]:
        path = self.meta / survey_tools.CHANGES_FILENAME
        if not path.exists():
            return []
        return json.loads(path.read_text())["changes"]


class TestCreateFolderMakesDataArchive(CreateFolderCase):

    def test_a_missing_archive_is_created_with_a_capital_a(self) -> None:
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/Archive",
                                       confirm=self.yes)
        self.assertIn("created", out)
        self.assertEqual(1, len(self.asked))
        self.assertEqual(["Archive"], archive_like(self.data))
        recorded = [c for c in self.changes() if c["action"] == "create folder"]
        self.assertEqual(["GEO_2024_LFS_V01_M/Data/Archive"],
                         [c["to"].replace("\\", "/") for c in recorded])

    def test_a_similar_name_does_not_block_the_create(self) -> None:
        """The guard matches the whole name, so Archives is not the archive."""
        (self.data / "Archives").mkdir()
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/Archive",
                                       confirm=self.yes)
        self.assertIn("created", out)
        self.assertEqual(["Archive"], archive_like(self.data))

    def test_a_no_creates_nothing(self) -> None:
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/Archive",
                                       confirm=lambda _: "no")
        self.assertIn("did not confirm", out)
        self.assertEqual([], archive_like(self.data))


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
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/archive",
                                       confirm=self.yes)
        self.assertIn("refusing", out)
        self.assertIn("Data/Archive", out)
        self.assertEqual([], self.asked)


class TestCreateFolderKeepsDataArchiveInTheMasterFolder(CreateFolderCase):
    """Data/Archive belongs to the master folder. Doc/Archive belongs to both."""

    HARMONIZED = "GEO_2024_LFS_V01_M_V01_A_GLD"
    POINTER = "The convention place is GEO_2024_LFS_V01_M/Data/Archive."

    def setUp(self) -> None:
        super().setUp()
        self.harmonized = self.container / self.HARMONIZED
        (self.harmonized / "Data" / "Harmonized").mkdir(parents=True)
        (self.harmonized / "Doc").mkdir()

    def assert_refused(self, out: str) -> None:
        self.assertTrue(out.startswith("refusing: Data/Archive belongs in the "
                                       "master folder only"), out)
        self.assertIn(self.POINTER, out)
        self.assertEqual([], self.asked)
        self.assertEqual([], archive_like(self.harmonized / "Data"))
        self.assertEqual([], self.changes())

    def test_the_harmonized_folder_is_refused_from_the_survey_folder(self) -> None:
        self.assert_refused(self.tools.create_folder(
            f"{self.HARMONIZED}/Data/Archive", confirm=self.yes))

    def test_the_harmonized_folder_is_refused_when_it_is_the_root(self) -> None:
        tools = SurveyTools(self.harmonized, metadata_dir=self.meta)
        self.assert_refused(tools.create_folder("Data/Archive", confirm=self.yes))

    def test_an_existing_harmonized_archive_still_gets_the_refusal(self) -> None:
        (self.harmonized / "Data" / "archive").mkdir()
        out = self.tools.create_folder(f"{self.HARMONIZED}/Data/Archive",
                                       confirm=self.yes)
        self.assertTrue(out.startswith("refusing:"), out)
        self.assertIn(self.POINTER, out)
        self.assertEqual([], self.asked)

    def test_the_master_folder_is_allowed_from_the_survey_folder(self) -> None:
        out = self.tools.create_folder("GEO_2024_LFS_V01_M/Data/Archive",
                                       confirm=self.yes)
        self.assertIn("created", out)
        self.assertEqual(["Archive"], archive_like(self.data))

    def test_the_master_folder_is_allowed_when_it_is_the_root(self) -> None:
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        out = tools.create_folder("Data/Archive", confirm=self.yes)
        self.assertIn("created", out)
        self.assertEqual(1, len(self.asked))
        self.assertEqual(["Archive"], archive_like(self.data))

    def test_doc_archive_is_allowed_in_the_harmonized_folder(self) -> None:
        out = self.tools.create_folder(f"{self.HARMONIZED}/Doc/Archive",
                                       confirm=self.yes)
        self.assertIn("created", out)
        self.assertEqual(["Archive"], archive_like(self.harmonized / "Doc"))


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
