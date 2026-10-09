"""Tests of the saved document hashes of the Doc walk (doc hash once).

Added (2026-10-08, doc hash once). Owner, 2026-10-08: "it should do this
once per survey". The walk of progress.doc_folder_files counts a copy once
by the bytes of the file. Before this build, it read every file in full at
each call, so each fill batch and each [s] start read the large PDFs of
Doc/Technical again. Now Work/harmonization/doc-hashes.json keeps the hash
of each file, keyed by its path below the survey, its size and its
modification time. progress.questionnaire_documents keeps the walk of
before and writes no file.

The tests count the whole-file reads with a fake (progress._file_digest).
Each rule is tested in both directions, and the lists are compared with a
copy of the walk of before. Every survey, folder, file name and byte in
here is invented. No model call and no network call happen.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE.parent, CODES / "questionnaire_index"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import progress  # noqa: E402

SURVEY = "TST_2030_LFS"
MASTER = "TST_2030_LFS_V01_M"
HARMONIZED = "TST_2030_LFS_V01_M_V01_A_GLD"
TECHNICAL_EXTENSIONS = {".pdf", ".xls", ".xlsx", ".xlsm", ".csv", ".txt",
                        ".docx", ".xml"}


def old_walk(survey: Path, *tail: str, extensions) -> list[Path]:
    """The walk of before this build (progress._pdfs_under at ff7c227): it
    reads every file at each call."""
    def digest(path: Path) -> bytes:
        try:
            with open(path, "rb") as handle:
                held = hashlib.sha256()
                for piece in iter(lambda: handle.read(1 << 20), b""):
                    held.update(piece)
            return held.digest()
        except OSError:
            return b"unreadable:" + str(path).encode("utf-8", "replace")

    found: list[Path] = []
    seen: dict[str, bytes] = {}
    for root in progress._roots(survey):
        folder = root.joinpath(*tail)
        if not folder.is_dir():
            continue
        try:
            batch = sorted(p for p in folder.iterdir()
                           if p.is_file() and not p.name.startswith(".")
                           and not p.name.startswith("~$")
                           and p.suffix.lower() in extensions)
        except OSError:
            continue
        for path in batch:
            held = digest(path)
            if path.name in seen and seen[path.name] == held:
                continue
            seen[path.name] = held
            found.append(path)
    return found


def write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def build_survey(root: Path, *, work: bool = True) -> Path:
    """An invented survey: a master folder, a harmonized copy of its Doc
    folder with one changed file, an Office owner file, a hidden file, an
    archive and (with ``work``) Work/harmonization."""
    survey = root / SURVEY
    master = survey / MASTER / "Doc"
    harmonized = survey / HARMONIZED / "Doc"
    for doc in (master, harmonized):
        write(doc / "Questionnaires" / "Form A.pdf", b"%PDF-1.4 invented form A")
        write(doc / "Technical" / "Manual.pdf", b"%PDF-1.4 invented manual " * 40)
        write(doc / "Technical" / "Codes.csv", b"code,label\n1,Alpha\n2,Beta\n")
    write(master / "Questionnaires" / "Form B.xlsx", b"invented sheet one")
    write(harmonized / "Questionnaires" / "Form B.xlsx", b"invented sheet two")
    write(master / "Questionnaires" / "~$Form B.xlsx", b"owner")
    write(master / "Questionnaires" / ".hidden.pdf", b"%PDF-1.4 hidden")
    write(master / "Technical" / "Notes.txt", b"Invented notes.\n")
    write(master / "Technical" / "Book.xml", b"<codeBook/>")
    write(master / "Technical" / "Archive" / "Old.pdf", b"%PDF-1.4 old")
    if work:
        (survey / HARMONIZED / "Work" / "harmonization").mkdir(parents=True)
    return survey


class Reads:
    """A fake of progress._file_digest that counts the whole-file reads."""

    def __init__(self) -> None:
        self.paths: list[str] = []
        self.real = progress._file_digest

    def __call__(self, path):
        self.paths.append(Path(path).name)
        return self.real(path)

    def patch(self):
        return mock.patch.object(progress, "_file_digest", self)


class WithSurvey(unittest.TestCase):
    work = True

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.survey = build_survey(self.root, work=self.work)
        self.index = (self.survey / HARMONIZED / "Work" / "harmonization"
                      / progress.HASHES_NAME)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def walk(self):
        """Every walk of the callers: (the lists, the files read)."""
        reads = Reads()
        with reads.patch():
            lists = (
                progress.doc_folder_files(self.survey, "Technical",
                                          TECHNICAL_EXTENSIONS),
                progress.doc_folder_files(self.survey, "Technical", {".xml"}),
                progress.doc_folder_files(self.survey, "Questionnaires",
                                          {".xml"}),
                progress.doc_folder_files(self.survey, "Questionnaires",
                                          progress.QUESTIONNAIRE_EXTENSIONS),
            )
        return lists, reads.paths

    def old(self):
        return (
            old_walk(self.survey, "Doc", "Technical",
                     extensions=TECHNICAL_EXTENSIONS),
            old_walk(self.survey, "Doc", "Technical", extensions={".xml"}),
            old_walk(self.survey, "Doc", "Questionnaires", extensions={".xml"}),
            old_walk(self.survey, "Doc", "Questionnaires",
                     extensions=progress.QUESTIONNAIRE_EXTENSIONS),
        )

    def rows(self) -> dict:
        return json.loads(self.index.read_text(encoding="utf-8"))["files"]


class TestOncePerSurvey(WithSurvey):
    def test_the_first_walk_reads_each_file_once_and_saves_it(self):
        lists, reads = self.walk()
        self.assertEqual(self.old(), lists)
        # 6 files of Doc/Technical (the archive is not walked) and 4 of
        # Doc/Questionnaires (no owner file, no hidden file). The xml walk
        # of Doc/Technical takes the saved hash of the first walk.
        self.assertEqual(10, len(reads))
        self.assertTrue(self.index.is_file())
        rows = self.rows()
        self.assertEqual(sorted(rows), sorted([
            f"{MASTER}/Doc/Questionnaires/Form A.pdf",
            f"{MASTER}/Doc/Questionnaires/Form B.xlsx",
            f"{HARMONIZED}/Doc/Questionnaires/Form A.pdf",
            f"{HARMONIZED}/Doc/Questionnaires/Form B.xlsx",
            f"{MASTER}/Doc/Technical/Book.xml",
            f"{MASTER}/Doc/Technical/Codes.csv",
            f"{MASTER}/Doc/Technical/Manual.pdf",
            f"{MASTER}/Doc/Technical/Notes.txt",
            f"{HARMONIZED}/Doc/Technical/Codes.csv",
            f"{HARMONIZED}/Doc/Technical/Manual.pdf",
        ]))
        path = self.survey / MASTER / "Doc" / "Technical" / "Manual.pdf"
        stat = path.stat()
        self.assertEqual([stat.st_size, stat.st_mtime_ns,
                          hashlib.sha256(path.read_bytes()).hexdigest()],
                         rows[f"{MASTER}/Doc/Technical/Manual.pdf"])
        self.assertEqual(progress.HASHES_VERSION,
                         json.loads(self.index.read_text())["version"])

    def test_a_second_walk_reads_no_file(self):
        first, _ = self.walk()
        saved = self.index.read_bytes()
        stamp = self.index.stat().st_mtime_ns
        second, reads = self.walk()
        self.assertEqual([], reads)
        self.assertEqual(first, second)
        self.assertEqual(self.old(), second)
        # Nothing changed, so the file is not written again.
        self.assertEqual(saved, self.index.read_bytes())
        self.assertEqual(stamp, self.index.stat().st_mtime_ns)

    def test_the_copy_rule_is_the_rule_of_before(self):
        self.walk()
        technical = progress.doc_folder_files(self.survey, "Technical",
                                              TECHNICAL_EXTENSIONS)
        # The same bytes under the same name count once; the first root wins.
        self.assertEqual([
            f"{MASTER}/Doc/Technical/Book.xml",
            f"{MASTER}/Doc/Technical/Codes.csv",
            f"{MASTER}/Doc/Technical/Manual.pdf",
            f"{MASTER}/Doc/Technical/Notes.txt",
        ], [path.relative_to(self.survey).as_posix() for path in technical])
        # Two different files with the same name both stay.
        questionnaires, _ = progress.questionnaire_documents(self.survey)
        self.assertEqual([
            f"{MASTER}/Doc/Questionnaires/Form A.pdf",
            f"{MASTER}/Doc/Questionnaires/Form B.xlsx",
            f"{HARMONIZED}/Doc/Questionnaires/Form B.xlsx",
        ], [path.relative_to(self.survey).as_posix() for path in questionnaires])


class TestTheQuestionnaireList(WithSurvey):
    """questionnaire_documents (the plan page, the payload and the resume
    scan) keeps the walk of before: it reads each file and writes no file."""

    def test_it_reads_each_file_at_each_call_and_writes_no_file(self):
        for _ in range(2):
            reads = Reads()
            with reads.patch():
                listed, _ = progress.questionnaire_documents(self.survey)
            self.assertEqual(4, len(reads.paths))
            self.assertEqual(old_walk(
                self.survey, "Doc", "Questionnaires",
                extensions=progress.QUESTIONNAIRE_EXTENSIONS), listed)
        self.assertFalse(self.index.exists())

    def test_it_ignores_the_saved_hashes(self):
        # The other direction: doc_folder_files saved the hashes, and the
        # list still reads each file.
        self.walk()
        reads = Reads()
        with reads.patch():
            listed, _ = progress.questionnaire_documents(self.survey)
        self.assertEqual(4, len(reads.paths))
        self.assertEqual(self.old()[3], listed)


class TestAChangeIsHashedAgain(WithSurvey):
    def setUp(self) -> None:
        super().setUp()
        self.walk()
        self.manual = self.survey / HARMONIZED / "Doc" / "Technical" / "Manual.pdf"

    def test_a_changed_size_is_hashed_again(self):
        write(self.manual, b"%PDF-1.4 another invented manual")
        lists, reads = self.walk()
        self.assertEqual(["Manual.pdf"], reads)
        self.assertEqual(self.old(), lists)
        # The changed copy is no longer a copy, so both manuals are listed.
        self.assertIn(self.manual, lists[0])
        self.assertEqual(self.manual.stat().st_size, self.rows()[
            f"{HARMONIZED}/Doc/Technical/Manual.pdf"][0])
        self.assertEqual([], self.walk()[1])

    def test_a_changed_time_is_hashed_again(self):
        stat = self.manual.stat()
        os.utime(self.manual, ns=(stat.st_atime_ns,
                                  stat.st_mtime_ns + 2_000_000_000))
        lists, reads = self.walk()
        self.assertEqual(["Manual.pdf"], reads)
        self.assertEqual(self.old(), lists)
        # The bytes are the same, so it is still a copy.
        self.assertNotIn(self.manual, lists[0])
        self.assertEqual([], self.walk()[1])

    def test_another_size_with_the_same_time_is_hashed_again(self):
        # The other direction of the size rule: the same time, another size.
        stat = self.manual.stat()
        write(self.manual, b"%PDF-1.4 invented manual " * 41)
        os.utime(self.manual, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(stat.st_mtime_ns, self.manual.stat().st_mtime_ns)
        lists, reads = self.walk()
        self.assertEqual(["Manual.pdf"], reads)
        self.assertEqual(self.old(), lists)

    def test_a_new_file_is_hashed_and_saved(self):
        new = write(self.survey / MASTER / "Doc" / "Technical" / "Annex.docx",
                    b"invented annex")
        lists, reads = self.walk()
        self.assertEqual(["Annex.docx"], reads)
        self.assertEqual(self.old(), lists)
        self.assertIn(new, lists[0])
        self.assertIn(f"{MASTER}/Doc/Technical/Annex.docx", self.rows())
        self.assertEqual([], self.walk()[1])

    def test_a_removed_file_leaves_the_index(self):
        self.manual.unlink()
        lists, reads = self.walk()
        self.assertEqual([], reads)
        self.assertEqual(self.old(), lists)
        rows = self.rows()
        self.assertNotIn(f"{HARMONIZED}/Doc/Technical/Manual.pdf", rows)
        # The other rows stay, also those of the other extensions.
        self.assertIn(f"{MASTER}/Doc/Technical/Manual.pdf", rows)
        self.assertIn(f"{MASTER}/Doc/Technical/Book.xml", rows)
        self.assertEqual(10 - 1, len(rows))

    def test_a_file_of_an_unwalked_extension_keeps_its_row(self):
        # The xml walk sees Manual.pdf in the folder, so its row stays.
        before = self.rows()
        reads = Reads()
        with reads.patch():
            progress.doc_folder_files(self.survey, "Technical", {".xml"})
        self.assertEqual([], reads.paths)
        self.assertEqual(before, self.rows())

    def test_a_saved_hash_stands_for_the_bytes(self):
        # A file whose size and time did not change takes its saved hash
        # and is not read. A saved hash that differs from its copy makes
        # the walk list both copies, which shows that the bytes were not
        # read.
        rows = self.rows()
        rows[f"{HARMONIZED}/Doc/Technical/Manual.pdf"][2] = "0" * 64
        self.index.write_text(json.dumps({"version": progress.HASHES_VERSION,
                                          "files": rows}), encoding="utf-8")
        lists, reads = self.walk()
        self.assertEqual([], reads)
        self.assertIn(self.manual, lists[0])


class TestABrokenIndexIsIgnored(WithSurvey):
    def check_ignored(self, text: str, reads_wanted: int) -> None:
        self.index.write_text(text, encoding="utf-8")
        lists, reads = self.walk()
        self.assertEqual(self.old(), lists)
        self.assertEqual(reads_wanted, len(reads))
        # The walk writes a good file in its place.
        self.assertEqual(10, len(self.rows()))
        self.assertEqual([], self.walk()[1])

    def test_a_file_that_does_not_parse(self):
        self.check_ignored("{not json", 10)

    def test_another_version_and_another_shape(self):
        for text in (json.dumps({"version": 2, "files": {}}),
                     json.dumps({"version": progress.HASHES_VERSION,
                                 "files": []}),
                     json.dumps([1, 2, 3]), ""):
            with self.subTest(text=text):
                self.check_ignored(text, 10)

    def test_a_bad_row_is_left_out_and_the_good_rows_stay(self):
        self.walk()
        rows = self.rows()
        name = f"{MASTER}/Doc/Technical/Notes.txt"
        for bad in ([1, 2], [rows[name][0], rows[name][1], "XYZ"],
                    [str(rows[name][0]), rows[name][1], rows[name][2]],
                    [True, rows[name][1], rows[name][2]]):
            with self.subTest(bad=bad):
                held = dict(rows)
                held[name] = bad
                self.check_ignored(json.dumps(
                    {"version": progress.HASHES_VERSION, "files": held}), 1)

    def test_a_path_out_of_the_survey_is_left_out(self):
        self.walk()
        rows = self.rows()
        row = rows[f"{MASTER}/Doc/Technical/Notes.txt"]
        for name in ("../outside.txt", "/tmp/outside.txt"):
            with self.subTest(name=name):
                held = dict(rows)
                held[name] = row
                self.index.write_text(json.dumps(
                    {"version": progress.HASHES_VERSION, "files": held}),
                    encoding="utf-8")
                held = progress._read_hashes(self.index)
                self.assertNotIn(name, held)
                # The other direction: the 10 rows of the survey stay.
                self.assertEqual(sorted(rows), sorted(held))

    def test_a_linked_index_is_not_read(self):
        self.walk()
        target = self.root / "elsewhere.json"
        target.write_text(self.index.read_text(encoding="utf-8"),
                          encoding="utf-8")
        self.index.unlink()
        self.index.symlink_to(target)
        self.assertEqual({}, progress._read_hashes(self.index))

    def test_a_failed_write_never_stops_the_walk(self):
        with mock.patch.object(progress.os, "replace",
                               side_effect=PermissionError("locked")):
            lists, reads = self.walk()
        self.assertEqual(self.old(), lists)
        # No hash is saved, so every walk reads every file: 6 + 1 + 0 + 4.
        self.assertEqual(11, len(reads))
        self.assertFalse(self.index.exists())
        folder = self.index.parent
        self.assertEqual([], [path.name for path in folder.iterdir()])
        # The next walk saves the hashes.
        lists, reads = self.walk()
        self.assertEqual(10, len(reads))
        self.assertTrue(self.index.is_file())

    def test_a_failed_read_of_the_index_hashes_as_before(self):
        self.walk()
        with mock.patch.object(progress, "_read_hashes",
                               side_effect=RuntimeError("broken")):
            lists, reads = self.walk()
        self.assertEqual(self.old(), lists)
        self.assertEqual(11, len(reads))


class TestNoWorkFolder(WithSurvey):
    work = False

    def test_no_work_folder_saves_nothing_and_hashes_as_before(self):
        for _ in range(2):
            lists, reads = self.walk()
            self.assertEqual(self.old(), lists)
            # Every walk reads every file, as before: 6 + 1 + 0 + 4.
            self.assertEqual(11, len(reads))
        self.assertFalse((self.survey / HARMONIZED / "Work").exists())
        self.assertEqual([], list(self.root.rglob(progress.HASHES_NAME)))

    def test_a_linked_harmonization_folder_saves_nothing(self):
        target = self.root / "elsewhere"
        target.mkdir()
        work = self.survey / HARMONIZED / "Work"
        work.mkdir()
        (work / "harmonization").symlink_to(target, target_is_directory=True)
        lists, reads = self.walk()
        self.assertEqual(self.old(), lists)
        self.assertEqual([], list(target.iterdir()))


class TestTheResultsOfBefore(unittest.TestCase):
    """The lists equal the walk of before on other invented folders."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        # A cleanup, so that a later cleanup (the mode of a locked file)
        # runs before it.
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def compare(self, survey: Path) -> None:
        for folder, extensions in (("Technical", TECHNICAL_EXTENSIONS),
                                   ("Technical", {".pdf"}),
                                   ("Questionnaires", {".xml"}),
                                   ("Questionnaires",
                                    progress.QUESTIONNAIRE_EXTENSIONS)):
            old = old_walk(survey, "Doc", folder, extensions=extensions)
            for turn in ("first", "second"):
                with self.subTest(folder=folder, extensions=extensions,
                                  turn=turn):
                    self.assertEqual(old, progress.doc_folder_files(
                        survey, folder, extensions))
        self.assertEqual(
            old_walk(survey, "Doc", "Questionnaires",
                     extensions=progress.QUESTIONNAIRE_EXTENSIONS),
            progress.questionnaire_documents(survey)[0])

    def test_three_roots_with_a_copy_after_a_changed_file(self):
        # The survey folder, the master and the harmonized folder hold a
        # file of the same name: A, then B (other bytes), then a copy of A.
        # The walk of before keeps all three, because the copy rule compares
        # with the last kept file of that name.
        survey = self.root / SURVEY
        write(survey / "Doc" / "Technical" / "Same.pdf", b"%PDF-1.4 A")
        write(survey / MASTER / "Doc" / "Technical" / "Same.pdf", b"%PDF-1.4 B")
        write(survey / HARMONIZED / "Doc" / "Technical" / "Same.pdf",
              b"%PDF-1.4 A")
        (survey / HARMONIZED / "Work" / "harmonization").mkdir(parents=True)
        self.compare(survey)
        self.assertEqual(3, len(progress.doc_folder_files(
            survey, "Technical", {".pdf"})))

    def test_mixed_case_suffixes_empty_files_and_no_folder(self):
        survey = self.root / SURVEY
        write(survey / MASTER / "Doc" / "Questionnaires" / "Main.PDF", b"%PDF")
        write(survey / MASTER / "Doc" / "Questionnaires" / "Empty.csv", b"")
        write(survey / HARMONIZED / "Doc" / "Questionnaires" / "Empty.csv", b"")
        write(survey / HARMONIZED / "Doc" / "Questionnaires" / "Main.PDF",
              b"%PDF")
        (survey / HARMONIZED / "Work" / "harmonization").mkdir(parents=True)
        self.compare(survey)

    def test_an_unreadable_file_is_not_saved(self):
        survey = build_survey(self.root)
        locked = survey / HARMONIZED / "Doc" / "Technical" / "Codes.csv"
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o644)
        try:
            locked.read_bytes()
        except OSError:
            pass
        else:
            self.skipTest("the file stays readable for this user")
        self.compare(survey)
        rows = json.loads((survey / HARMONIZED / "Work" / "harmonization"
                           / progress.HASHES_NAME).read_text())["files"]
        self.assertNotIn(f"{HARMONIZED}/Doc/Technical/Codes.csv", rows)
        self.assertIn(f"{MASTER}/Doc/Technical/Codes.csv", rows)


class TestAWalkWithNoSave(WithSurvey):
    """save False (the plan page and the resume scan, round 1) uses the
    saved hashes and writes no file. Added (2026-10-08, doc hash once,
    round 1): the plan page and --plan-only write no file before the yes."""

    def technical(self, **options):
        reads = Reads()
        with reads.patch():
            listed = progress.doc_folder_files(
                self.survey, "Technical", TECHNICAL_EXTENSIONS, **options)
        return listed, reads.paths

    def test_a_cold_walk_with_no_save_writes_no_file(self):
        for _ in range(2):
            listed, reads = self.technical(save=False)
            self.assertEqual(old_walk(self.survey, "Doc", "Technical",
                                      extensions=TECHNICAL_EXTENSIONS), listed)
            # No saved hashes, so each walk reads the 6 files.
            self.assertEqual(6, len(reads))
        self.assertFalse(self.index.exists())
        # The other direction: the walk of the fill (the default) saves.
        self.technical()
        self.assertTrue(self.index.is_file())

    def test_a_warm_walk_with_no_save_reads_no_file(self):
        self.technical()
        listed, reads = self.technical(save=False)
        self.assertEqual([], reads)
        self.assertEqual(old_walk(self.survey, "Doc", "Technical",
                                  extensions=TECHNICAL_EXTENSIONS), listed)

    def test_a_changed_file_is_hashed_and_not_saved(self):
        self.technical()
        saved = self.index.read_bytes()
        changed = self.survey / MASTER / "Doc" / "Technical" / "Notes.txt"
        changed.write_bytes(b"Other invented notes, a longer text.\n")
        (self.survey / MASTER / "Doc" / "Technical" / "Codes.csv").unlink()
        listed, reads = self.technical(save=False)
        self.assertEqual(["Notes.txt"], reads)
        self.assertEqual(old_walk(self.survey, "Doc", "Technical",
                                  extensions=TECHNICAL_EXTENSIONS), listed)
        # Neither the new row nor the removed row reaches the file.
        self.assertEqual(saved, self.index.read_bytes())
        # The other direction: the default walk saves both changes.
        self.technical()
        self.assertNotEqual(saved, self.index.read_bytes())
        self.assertNotIn(f"{MASTER}/Doc/Technical/Codes.csv", self.rows())

    def test_the_digests_are_the_hashes_of_the_listed_files(self):
        for save in (True, False, True):
            with self.subTest(save=save):
                pairs = progress.doc_folder_digests(
                    self.survey, "Technical", TECHNICAL_EXTENSIONS, save=save)
                self.assertEqual(progress.doc_folder_files(
                    self.survey, "Technical", TECHNICAL_EXTENSIONS),
                    [path for path, _sha in pairs])
                self.assertEqual(
                    [hashlib.sha256(path.read_bytes()).hexdigest()
                     for path, _sha in pairs], [sha for _path, sha in pairs])

    def test_an_unreadable_file_has_no_digest(self):
        locked = self.survey / HARMONIZED / "Doc" / "Technical" / "Codes.csv"
        locked.write_bytes(b"code,label\n9,Other\n")
        locked.chmod(0)
        # tearDown removes the folder first, so the mode goes back only
        # when the file is still there.
        self.addCleanup(lambda: locked.exists() and locked.chmod(0o644))
        try:
            locked.read_bytes()
        except OSError:
            pass
        else:
            self.skipTest("the file stays readable for this user")
        pairs = dict(progress.doc_folder_digests(
            self.survey, "Technical", TECHNICAL_EXTENSIONS, save=False))
        self.assertIsNone(pairs[locked])
        master = self.survey / MASTER / "Doc" / "Technical" / "Codes.csv"
        self.assertEqual(hashlib.sha256(master.read_bytes()).hexdigest(),
                         pairs[master])


if __name__ == "__main__":
    unittest.main()
