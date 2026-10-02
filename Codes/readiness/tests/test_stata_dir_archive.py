"""find_stata_dir never chooses a Data/Stata inside Data/Archive or Doc/Archive.

A person can copy an earlier delivery, with its own Data/Stata, into
Data/Archive/<name>. The old sorted walk chose that copy, because Archive
sorts before Stata. Relationships, profiles and completeness then read
retired data.

The tests run in both directions. An archived Data/Stata is never returned,
and the same tree outside an archive is returned, so a None result comes
from the archive rule and not from the depth of the folder.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "varprofile"))

import label_sources  # noqa: E402
import survey_paths  # noqa: E402
from survey_paths import find_stata_dir  # noqa: E402

MASTER = "GEO_2024_LFS_V01_M"
HARMONIZED = MASTER + "_V01_A_GLD"


class _Listings:
    active = False
    seen: list[str] = []


def _audit(event: str, args: tuple) -> None:
    # An audit hook cannot be removed, so it does nothing while no test
    # records.
    if _Listings.active and args and event in ("os.scandir", "os.listdir"):
        if not isinstance(args[0], int):
            try:
                _Listings.seen.append(os.fsdecode(args[0]))
            except TypeError:
                pass


sys.addaudithook(_audit)


def listed_below(folder: Path, action) -> tuple[object, list[str]]:
    """(the result of ``action``, every listing at or below ``folder``)."""
    _Listings.seen = []
    _Listings.active = True
    try:
        result = action()
    finally:
        _Listings.active = False
    root = os.path.realpath(folder)
    hits = sorted({os.path.realpath(path) for path in _Listings.seen
                   if os.path.realpath(path) == root
                   or os.path.realpath(path).startswith(root + os.sep)})
    return result, hits


class StataDirCase(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "GEO_2024_LFS"
        self.master = self.survey / MASTER
        (self.master / "Data" / "Original").mkdir(parents=True)
        (self.master / "Doc" / "Technical").mkdir(parents=True)
        (self.survey / HARMONIZED / "Work").mkdir(parents=True)

    @staticmethod
    def populate(stata: Path, name: str = "ind.dta") -> Path:
        stata.mkdir(parents=True, exist_ok=True)
        (stata / name).write_bytes(b"not read by find_stata_dir")
        return stata

    def old_delivery(self, below: str = "Data/Archive") -> Path:
        """An earlier delivery copied with its own Data/Stata."""
        return self.populate(self.master.joinpath(*below.split("/"))
                             / "2022_delivery" / "Data" / "Stata", "ind_2022.dta")


class TestAnArchivedDeliveryIsNeverChosen(StataDirCase):

    def test_the_master_data_stata_is_returned(self) -> None:
        current = self.populate(self.master / "Data" / "Stata")
        self.old_delivery()
        self.assertEqual(current, find_stata_dir(self.survey))
        self.assertEqual(current, find_stata_dir(self.master))

    def test_with_no_real_data_stata_the_answer_is_none(self) -> None:
        archive = self.old_delivery().parents[2]
        for root in (self.survey, self.master):
            with self.subTest(root=root.name):
                result, listings = listed_below(archive, lambda: find_stata_dir(root))
                self.assertIsNone(result)
                # The walk removed the archive before it listed it.
                self.assertEqual([], listings)

    def test_an_empty_real_data_stata_does_not_let_the_archive_answer(self) -> None:
        (self.master / "Data" / "Stata").mkdir()
        self.old_delivery()
        self.assertIsNone(find_stata_dir(self.survey))

    def test_other_archive_spellings_and_doc_archive_are_skipped(self) -> None:
        for below in ("Doc/Archive", "Data/archive", "Data/ARCHIVE"):
            with self.subTest(below=below):
                with tempfile.TemporaryDirectory() as tmp:
                    self.survey = Path(tmp) / "GEO_2024_LFS"
                    self.master = self.survey / MASTER
                    (self.master / "Data").mkdir(parents=True)
                    (self.master / "Doc").mkdir(parents=True)
                    self.old_delivery(below)
                    self.assertIsNone(find_stata_dir(self.survey))
                    current = self.populate(self.master / "Data" / "Stata")
                    self.assertEqual(current, find_stata_dir(self.survey))

    def test_a_link_into_the_archive_is_not_chosen(self) -> None:
        old = self.old_delivery()
        try:
            (self.master / "Data" / "Stata").symlink_to(old, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable on this machine")
        self.assertIsNone(find_stata_dir(self.survey))


class TestTheSameTreeOutsideAnArchive(StataDirCase):
    """The other direction: the rule, not the depth, rejects the copy."""

    def test_a_nested_data_stata_outside_an_archive_is_returned(self) -> None:
        nested = self.old_delivery("Data/Original")
        self.assertEqual(nested, find_stata_dir(self.survey))

    def test_a_folder_named_archive_elsewhere_is_not_archived(self) -> None:
        nested = self.old_delivery("Programs/Archive")
        self.assertEqual(nested, find_stata_dir(self.survey))


class TestTheMasterDataStataIsPreferred(StataDirCase):

    def test_a_shallower_data_stata_wins_over_a_deeper_one(self) -> None:
        # "Additional Data" sorts before "Stata", so a plain sorted walk
        # would choose the nested copy.
        self.populate(self.master / "Data" / "Additional Data" / "Data" / "Stata")
        current = self.populate(self.master / "Data" / "Stata")
        self.assertEqual(current, find_stata_dir(self.survey))
        self.assertEqual(current, find_stata_dir(self.master))

    def test_sorted_order_still_decides_at_the_same_depth(self) -> None:
        self.populate(self.survey / "B_V01_M" / "Data" / "Stata")
        first = self.populate(self.survey / "A_V01_M" / "Data" / "Stata")
        self.populate(self.master / "Data" / "Stata")
        self.assertEqual(first, find_stata_dir(self.survey))


class TestTheTwoCopiesOfTheRuleAgree(unittest.TestCase):
    """survey_paths.is_archived and label_sources.is_archived are copies."""

    def test_they_answer_the_same(self) -> None:
        root = Path("/surveys/GEO_2024_LFS")
        cases = {
            f"{MASTER}/Data/Archive": True,
            f"{MASTER}/Data/Archive/old/Data/Stata": True,
            f"{MASTER}/data/ARCHIVE/x.dta": True,
            f"{MASTER}/Doc/Archive/x.doc": True,
            f"{HARMONIZED}/Doc/archive/x.pdf": True,
            "Data/Archive": True,
            f"{MASTER}/Data/Stata": False,
            # CHANGED (2026-10-02, the ready-items build): Data/Stata/archive
            # was False. The owner: "In creating an archive, it should be
            # possible to create for Data/Original/Archive and
            # Data/Stata/Archive". It is an archive now, and a deeper
            # archive folder is still not one.
            f"{MASTER}/Data/Stata/archive": True,
            f"{MASTER}/Data/Original/ARCHIVE/old.sps": True,
            "Data/Stata/Archive": True,
            f"{MASTER}/Data/Stata/2022/archive": False,
            f"{MASTER}/Data/Original/x/Archive/old.sps": False,
            f"{MASTER}/Doc/Stata/Archive": False,
            f"{MASTER}/Stata/Archive": False,
            f"{MASTER}/Data/Archives": False,
            f"{MASTER}/Programs/Archive": False,
            f"{MASTER}/Archive/Data/Stata": False,
        }
        for rel, expected in cases.items():
            with self.subTest(rel=rel):
                self.assertIs(expected, survey_paths.is_archived(root, root / rel))
                self.assertIs(expected, label_sources.is_archived(root, root / rel))
        self.assertEqual(survey_paths.ARCHIVE_DIRNAME, label_sources.ARCHIVE_DIRNAME)
        self.assertEqual(survey_paths.ARCHIVE_PARENTS, label_sources.ARCHIVE_PARENTS)
        self.assertEqual(survey_paths.ARCHIVE_DATA_SUBFOLDERS,
                         label_sources.ARCHIVE_DATA_SUBFOLDERS)

    def test_a_dataset_folder_below_a_folder_archive_is_never_chosen(self) -> None:
        """A survey copy kept in Data/Stata/Archive is retired data."""
        with tempfile.TemporaryDirectory() as tmp:
            master = Path(tmp) / MASTER
            copy = master / "Data" / "Stata" / "Archive" / MASTER / "Data" / "Stata"
            copy.mkdir(parents=True)
            (copy / "old.dta").write_bytes(b"old")
            self.assertIsNone(find_stata_dir(master))
            (master / "Data" / "Stata" / "now.dta").write_bytes(b"now")
            self.assertEqual(master / "Data" / "Stata", find_stata_dir(master))


if __name__ == "__main__":
    unittest.main()
