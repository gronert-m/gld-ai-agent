"""Tests that no label source comes from the archive of a Doc subfolder.

The owner, 2026-10-04: "It should be permitted to do that for
Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It should not
create the Archive in Data or Doc top folders". 2026-10-06: "And also the
archive rule for readiness, lets do that". So Doc/Technical/Archive and
Doc/Questionnaires/Archive are archives, beside Data/Original/Archive and
Data/Stata/Archive. A label in them describes a retired document, so the
completeness check must not use it.

Every test runs in both directions with the detectors of
test_archive_sources.py. A source in a Doc subfolder archive closes nothing
and is never opened or listed. The same source directly in Doc/Technical
closes the gaps (test_archive_sources.py pins that direction for every
source kind), and a codebook there is a candidate.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import completeness  # noqa: E402
import label_sources  # noqa: E402
from test_archive_sources import (CAN_WRITE_DATA, MASTER, NOTHING,  # noqa: E402
                                  OPEN_GAPS, SOURCES, Recorder, SurveyCase,
                                  named)

# The archives of the two Doc subfolders, in the capitals a person may give.
DOC_ARCHIVES = ("Doc/Technical/Archive", "Doc/Questionnaires/Archive",
                "Doc/Technical/archive", "Doc/questionnaires/ARCHIVE")


@unittest.skipUnless(CAN_WRITE_DATA, "pandas and pyreadstat are needed to write the datasets")
class TestADocSubfolderArchiveClosesNothing(SurveyCase):

    def archive(self, master: Path, rel: str) -> Path:
        """Make ``rel`` below the master folder with the capitals given."""
        doc, sub, name = rel.split("/")
        current = next(child for child in (master / doc).iterdir()
                       if child.name.casefold() == sub.casefold())
        if current.name != sub:
            temporary = master / doc / (sub + "_renaming")
            current.rename(temporary)
            temporary.rename(master / doc / sub)
        folder = master / doc / sub / name
        folder.mkdir()
        return folder

    def test_each_source_in_a_doc_archive_closes_nothing(self) -> None:
        for kind, (writer, key) in SOURCES.items():
            for rel in DOC_ARCHIVES:
                with self.subTest(kind=kind, archive=rel):
                    survey, master, _ = self.fresh()
                    folder = self.archive(master, rel)
                    dataset = self.delivered(master)
                    name = writer(folder)
                    with Recorder() as recorder:
                        summary = completeness.check(survey, dataset)
                    self.assertEqual(OPEN_GAPS, summary["counts"]["unresolved"])
                    self.assertEqual(
                        0, summary["counts"]["closed_by_exact_source"])
                    self.assertNotIn(name, named(summary, key))
                    self.assertEqual(NOTHING, recorder.touched([folder]))

    def test_an_archived_codebook_is_not_a_candidate(self) -> None:
        survey, master, dataset = self.fresh()
        folder = self.archive(master, "Doc/Technical/Archive")
        (folder / "codebook.pdf").write_bytes(b"%PDF-1.4 an invented codebook")
        (master / "Doc" / "Questionnaires" / "Archive").mkdir()
        (master / "Doc" / "Questionnaires" / "Archive"
         / "codebook_q.pdf").write_bytes(b"%PDF-1.4 an invented codebook")
        with Recorder() as recorder:
            summary = completeness.check(survey, dataset)
        self.assertEqual([], summary["candidate_documents"])
        self.assertEqual(NOTHING, recorder.touched(
            [folder, master / "Doc" / "Questionnaires" / "Archive"]))
        # The other direction: the same codebook directly in Doc/Technical.
        (master / "Doc" / "Technical" / "codebook.pdf").write_bytes(
            b"%PDF-1.4 an invented codebook")
        summary = completeness.check(survey, dataset)
        self.assertEqual([f"{MASTER}/Doc/Technical/codebook.pdf"],
                         [entry["file"]
                          for entry in summary["candidate_documents"]])


class TestTheRuleForTheDocSubfolders(unittest.TestCase):
    """label_sources.is_archived and walk_unarchived on the new archives."""

    ROOT = Path("/survey/GEO_2024_LFS")

    def test_the_doc_subfolder_archives_are_archived(self) -> None:
        for rel in (*DOC_ARCHIVES, "Doc/Archive", "Data/Archive",
                    "Data/Original/Archive", "Data/Stata/Archive"):
            with self.subTest(rel=rel):
                self.assertTrue(label_sources.is_archived(
                    self.ROOT, self.ROOT / MASTER / rel / "x.do"))

    def test_other_folders_are_current(self) -> None:
        for rel in ("Doc/Technical", "Doc/Technical/2022/Archive",
                    "Doc/Other/Archive", "Work/Technical/Archive",
                    "Data/Technical/Archive", "Doc/Original/Archive",
                    "Doc/Technical/Archives"):
            with self.subTest(rel=rel):
                self.assertFalse(label_sources.is_archived(
                    self.ROOT, self.ROOT / MASTER / rel / "x.do"))

    def test_the_walk_leaves_the_doc_archives_out(self) -> None:
        import tempfile  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "GEO_2024_LFS"
            for rel in ("Doc/Technical/Archive/old.do",
                        "Doc/Questionnaires/archive/old.sps",
                        "Doc/Technical/labels.do"):
                path = root / MASTER / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("* invented\n", encoding="utf-8")
            files = [path.relative_to(root).as_posix()
                     for path in label_sources.walk_unarchived(root)
                     if path.is_file()]
        self.assertEqual([f"{MASTER}/Doc/Technical/labels.do"], files)


if __name__ == "__main__":
    unittest.main()
