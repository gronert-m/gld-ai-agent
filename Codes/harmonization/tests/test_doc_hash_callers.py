"""The callers of the Doc walk on the way to the first request read no
document file at a second call (doc hash once).

Added (2026-10-08, doc hash once). Owner, 2026-10-08: "it should do this
once per survey". Each fill batch and each [s] start makes the document
list (document_access.document_set, whose cache key walks Doc/Technical)
and runs the chain check (route_chain.chain_check, which walks
Doc/Questionnaires and Doc/Technical). Before, each walk read every file of
the folder in full. progress.doc_folder_files now keeps the hashes in
Work/harmonization/doc-hashes.json, so the second walk reads no file.

The whole-file reads are counted with a fake (progress._file_digest). The
survey, folders, names and bytes are invented. No model call and no network
call happen.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import document_access  # noqa: E402
import progress  # noqa: E402
import questionnaire_set  # noqa: E402
import route_chain  # noqa: E402

MASTER = "TST_2030_LFS_V01_M"
HARMONIZED = "TST_2030_LFS_V01_M_V01_A_GLD"


def write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


class TheCallersReadOnce(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.survey = Path(tmp.name) / "TST_2030_LFS"
        for root in (MASTER, HARMONIZED):
            doc = self.survey / root / "Doc"
            write(doc / "Technical" / "Big Manual.pdf",
                  b"%PDF-1.4 an invented manual " * 500)
            write(doc / "Technical" / "Codes.xlsx", b"invented workbook")
            write(doc / "Questionnaires" / "Form.pdf", b"%PDF-1.4 invented form")
        write(self.survey / MASTER / "Doc" / "Technical" / "Book.xml",
              b"<codeBook/>")
        self.harmonization = self.survey / HARMONIZED / "Work" / "harmonization"
        self.harmonization.mkdir(parents=True)

    def reads(self, call):
        paths: list[str] = []
        real = progress._file_digest

        def counted(path):
            paths.append(Path(path).name)
            return real(path)

        with mock.patch.object(progress, "_file_digest", counted):
            result = call()
        return result, paths

    def callers(self):
        return (
            document_access._technical_key(self.survey),
            route_chain._files(self.survey, "Questionnaires", route_chain._ALL),
            route_chain._files(self.survey, "Technical", route_chain._ALL),
        )

    def test_the_second_call_reads_no_file(self):
        # The first call reads each file once: the chain check takes the
        # hashes that the key saved.
        first, reads = self.reads(self.callers)
        self.assertEqual(sorted(["Big Manual.pdf", "Big Manual.pdf",
                                 "Codes.xlsx", "Codes.xlsx", "Book.xml",
                                 "Form.pdf", "Form.pdf"]), sorted(reads))
        second, reads = self.reads(self.callers)
        self.assertEqual([], reads)
        self.assertEqual(first, second)
        self.assertTrue((self.harmonization / progress.HASHES_NAME).is_file())

    def test_a_changed_file_is_read_again(self):
        self.reads(self.callers)
        write(self.survey / HARMONIZED / "Doc" / "Technical" / "Big Manual.pdf",
              b"%PDF-1.4 another invented manual")
        (key, _questionnaires, technical), reads = self.reads(self.callers)
        self.assertEqual(["Big Manual.pdf"], reads)
        # The changed copy is no longer a copy, so both manuals are listed.
        self.assertEqual(2, [path.name for path in technical].count(
            "Big Manual.pdf"))
        self.assertEqual(2, [row[0].rpartition("/")[2] for row in key].count(
            "Big Manual.pdf"))

    def test_with_no_work_folder_every_call_reads_as_before(self):
        self.harmonization.rmdir()
        for _ in range(2):
            _result, reads = self.reads(self.callers)
            # As before this build: the key reads the 5 files of
            # Doc/Technical, and the chain check reads the 2 forms and the
            # 5 files of Doc/Technical again.
            self.assertEqual(12, len(reads))
        self.assertFalse(self.harmonization.exists())


def snapshot(folder: Path) -> dict[str, tuple]:
    """Every file and folder under the folder, with the size, the time and
    the sha256 of each file."""
    held: dict[str, tuple] = {}
    for path in sorted(folder.rglob("*")):
        if path.is_dir():
            held[path.relative_to(folder).as_posix()] = ("folder",)
            continue
        stat = path.stat()
        held[path.relative_to(folder).as_posix()] = (
            stat.st_size, stat.st_mtime_ns,
            hashlib.sha256(path.read_bytes()).hexdigest())
    return held


def old_technical_count(survey: Path) -> int:
    """technical_count of before round 1 (b39f74d): the walk, then a read
    of each listed file (document_access._digest)."""
    seen: set[str] = set()
    for path in progress.doc_folder_files(
            survey, document_access.TECHNICAL,
            document_access.TECHNICAL_EXTENSIONS, save=False):
        try:
            size, sha = document_access._digest(path)
        except OSError:
            continue
        if size > 0:
            seen.add(sha)
    return len(seen)


class ThePlanPageReadsOnceAndWritesNothing(unittest.TestCase):
    """The counts and the walks of the plan page (round 1 of the check).

    Added (2026-10-08, doc hash once, round 1). technical_count read each
    listed Doc/Technical file in full again (_digest) at each call, three
    times at each command start: plan_page.py documents_listed and
    questionnaires (through plan_view), and run_start.confirm_questionnaires
    after the yes. It now counts with the digests of the walk
    (progress.doc_folder_digests). The plan page and the resume scan write
    no file before the yes, so their walks save no hashes."""

    # The survey and the read counter of TheCallersReadOnce, without its
    # tests.
    reads = TheCallersReadOnce.reads
    callers = TheCallersReadOnce.callers

    def setUp(self) -> None:
        TheCallersReadOnce.setUp(self)
        technical = self.survey / MASTER / "Doc" / "Technical"
        # The same bytes under another name count once, an empty file
        # counts not at all, and a file of the same name with other bytes
        # in the harmonized root counts.
        write(technical / "Manual copy.pdf", b"%PDF-1.4 an invented manual " * 500)
        write(technical / "Empty.csv", b"")
        write(self.survey / HARMONIZED / "Doc" / "Technical" / "Notes.txt",
              b"Invented notes of the harmonized root.")
        write(technical / "Notes.txt", b"Invented notes of the master root.")
        self.index = self.harmonization / progress.HASHES_NAME
        self.digests: list[str] = []
        real = document_access._digest

        def counted(path):
            self.digests.append(Path(path).name)
            return real(path)

        patcher = mock.patch.object(document_access, "_digest", counted)
        patcher.start()
        self.addCleanup(patcher.stop)

    def count(self):
        self.digests.clear()
        result, reads = self.reads(
            lambda: document_access.technical_count(self.survey))
        return result, reads + self.digests

    def test_the_count_is_the_count_of_before(self):
        # Big Manual.pdf with its copy, Codes.xlsx and the two Notes.txt
        # give 4 distinct files. Empty.csv is left out, and Book.xml is not
        # a Technical extension of the list.
        old = old_technical_count(self.survey)
        self.assertEqual(4, old)
        for turn in ("cold", "warm", "warm again"):
            with self.subTest(turn=turn):
                self.assertEqual(old, self.count()[0])
            if turn == "cold":
                self.reads(self.callers)
        write(self.survey / MASTER / "Doc" / "Technical" / "Manual copy.pdf",
              b"%PDF-1.4 the copy now holds other invented bytes")
        self.assertEqual(old_technical_count(self.survey), self.count()[0])
        self.assertEqual(5, self.count()[0])

    def test_a_warm_count_reads_no_file(self):
        self.reads(self.callers)
        for _ in range(3):
            count, reads = self.count()
            self.assertEqual(4, count)
            self.assertEqual([], reads)

    def test_a_cold_count_reads_each_file_once_and_writes_no_file(self):
        before = snapshot(self.survey)
        count, reads = self.count()
        self.assertEqual(4, count)
        # The walk reads the 8 files of the extensions once (both Big
        # Manual.pdf, both Codes.xlsx, both Notes.txt, the copy and
        # Empty.csv). Before round 1, _digest then read the 6 listed files
        # a second time.
        self.assertEqual(8, len(reads))
        self.assertEqual([], self.digests)
        self.assertEqual(before, snapshot(self.survey))
        self.assertFalse(self.index.exists())

    def test_a_count_after_a_change_writes_no_file(self):
        self.reads(self.callers)
        saved = self.index.read_bytes()
        changed = self.survey / MASTER / "Doc" / "Technical" / "Codes.xlsx"
        write(changed, b"another invented workbook")
        stat = changed.stat()
        os.utime(changed, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10 ** 9))
        before = snapshot(self.survey)
        count, reads = self.count()
        self.assertEqual(["Codes.xlsx"], reads)
        # The changed master Codes.xlsx is no longer a copy of the
        # harmonized one, so both count.
        self.assertEqual(5, count)
        self.assertEqual(before, snapshot(self.survey))
        self.assertEqual(saved, self.index.read_bytes())
        # The other direction: the walk of the fill saves the new row.
        self.reads(self.callers)
        self.assertNotEqual(saved, self.index.read_bytes())

    def test_the_plan_view_writes_no_file(self):
        held = questionnaire_set.read_set(self.survey)
        for turn in ("cold", "warm"):
            with self.subTest(turn=turn):
                before = snapshot(self.survey)
                view = document_access.plan_view(self.survey, held)
                self.assertEqual(4, view.technical)
                self.assertEqual(before, snapshot(self.survey))
            self.reads(self.callers)
        _view, reads = self.reads(
            lambda: document_access.plan_view(self.survey, held))
        self.assertEqual([], reads)

    def test_the_document_set_of_the_resume_scan_writes_no_file(self):
        # resume_scan._route_documents (the plan page) builds the document
        # set. The invented Form.pdf does not open, so it leaves, and the
        # label fill list reaches its walk of Doc/Technical.
        for root in (MASTER, HARMONIZED):
            (self.survey / root / "Doc" / "Questionnaires" / "Form.pdf").unlink()
        document_access.clear_cache()
        self.addCleanup(document_access.clear_cache)
        before = snapshot(self.survey)
        held = document_access.document_set(self.survey, {}, save_hashes=False)
        self.assertEqual(
            ["TST_2030_LFS_V01_M/Doc/Technical/Codes.xlsx",
             "TST_2030_LFS_V01_M/Doc/Technical/Notes.txt",
             "TST_2030_LFS_V01_M_V01_A_GLD/Doc/Technical/Notes.txt"],
            [item["ref"] for item in held.manifest["files"]
             if item["id"].startswith("technical-")])
        self.assertEqual(before, snapshot(self.survey))
        self.assertFalse(self.index.exists())
        # The other direction: the document set of a fill saves the hashes,
        # and it is the same set.
        document_access.clear_cache()
        fill = document_access.document_set(self.survey, {})
        self.assertTrue(self.index.is_file())
        self.assertEqual(held.manifest, fill.manifest)


if __name__ == "__main__":
    unittest.main()
