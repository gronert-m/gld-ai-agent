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


if __name__ == "__main__":
    unittest.main()
