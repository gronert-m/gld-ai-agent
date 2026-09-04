from __future__ import annotations

import builtins
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _support
_support.ensure_fixtures()

import readability
from contracts import load_contracts

DOC = _support.DOC_DIR


class TestReadability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()

    def test_machine_readable(self):
        self.assertEqual(readability.rate(DOC / "GEO_2024_LFS_household_questionnaire.pdf"), "machine_readable")
        self.assertEqual(readability.rate(DOC / "GEO_2024_LFS_annual_report_2024.pdf"), "machine_readable")

    def test_image_scan(self):
        self.assertEqual(readability.rate(DOC / "scanned_form.pdf"), "image_scan")

    def test_corrupted(self):
        self.assertEqual(readability.rate(DOC / "broken.pdf"), "corrupted")

    def test_encrypted(self):
        self.assertEqual(readability.rate(DOC / "encrypted.pdf"), "encrypted")

    def test_empty(self):
        self.assertEqual(readability.rate(DOC / "empty.pdf"), "empty")

    def test_unsupported(self):
        self.assertEqual(readability.rate(DOC / "notes.xyz"), "unsupported")

    def test_unreadable_set_recognized(self):
        for name in ("broken.pdf", "encrypted.pdf", "empty.pdf", "notes.xyz"):
            status = readability.rate(DOC / name)
            self.assertTrue(self.contracts.is_unreadable_status(status), f"{name} -> {status}")


if __name__ == "__main__":
    unittest.main()


class TestNonLatinEncodings(unittest.TestCase):
    """A document is not English by default.

    The decoder used to try UTF-8 and then latin-1. latin-1 accepts every
    possible byte, so it can never fail: a Thai questionnaire in TIS-620 was
    silently turned into Latin gibberish, rated machine_readable, and sent
    to the classifier, which was then paid to read nonsense. Nothing was
    flagged, because nothing had failed.
    """

    # Real sentences, because an encoding detector needs prose to work on.
    THAI = ("แบบสอบถามการสำรวจภาวะการทำงานของประชากร พ.ศ. 2562 "
            "สำนักงานสถิติแห่งชาติ กระทรวงดิจิทัลเพื่อเศรษฐกิจและสังคม ") * 4
    RUSSIAN = ("Обследование населения по проблемам занятости. Настоящий "
               "вопросник содержит вопросы о трудовой деятельности. ") * 4
    SPANISH = ("Encuesta Nacional de Ocupación y Empleo. Situación laboral "
               "de la población de 15 años y más. ") * 4
    GEORGIAN = ("შრომის ბაზრის კვლევა. კითხვარი მოიცავს შეკითხვებს "
                "დასაქმების შესახებ. ") * 4

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def write(self, name, text, encoding):
        path = self.tmp / name
        path.write_bytes(text.encode(encoding))
        return path

    def test_every_script_decodes_to_its_own_text(self):
        for label, text, encoding in (
            ("Thai, TIS-620", self.THAI, "tis-620"),
            ("Thai, UTF-8", self.THAI, "utf-8"),
            ("Russian, cp1251", self.RUSSIAN, "cp1251"),
            ("Spanish, cp1252", self.SPANISH, "windows-1252"),
            ("Georgian, UTF-8", self.GEORGIAN, "utf-8"),
        ):
            with self.subTest(label):
                raw = text.encode(encoding)
                got, used = readability.decode_text(raw)
                self.assertEqual(got, text, f"{label} decoded with {used}")

    def test_a_thai_file_is_machine_readable_and_not_mojibake(self):
        path = self.write("questionnaire.txt", self.THAI, "tis-620")
        self.assertEqual(readability.rate(path), "machine_readable")
        self.assertEqual(readability.read_text_bytes(path.read_bytes()), self.THAI)

    def test_the_old_latin1_fallback_would_have_been_wrong(self):
        # The bug, stated as a fact about the bytes: latin-1 accepts them
        # and returns something that is not the document.
        raw = self.THAI.encode("tis-620")
        self.assertNotEqual(raw.decode("latin-1"), self.THAI)
        self.assertEqual(readability.decode_text(raw)[0], self.THAI)

    def test_utf8_wins_over_any_detector(self):
        # UTF-8 validates itself, so a file that decodes as UTF-8 is never
        # handed to a detector that might prefer a code page.
        for text in (self.THAI, self.RUSSIAN, self.GEORGIAN, "plain ascii"):
            with self.subTest(text[:12]):
                got, used = readability.decode_text(text.encode("utf-8"))
                self.assertEqual(got, text)
                self.assertEqual(used, "utf-8")

    def test_a_byte_order_mark_settles_it(self):
        # "utf-16" writes a BOM; "utf-16-le" and "utf-16-be" do not, which
        # is why they are not listed here.
        for encoding, bom in (("utf-8-sig", b"\xef\xbb\xbf"),
                              ("utf-16", b"\xff\xfe")):
            with self.subTest(encoding):
                raw = self.SPANISH.encode(encoding)
                self.assertTrue(raw.startswith(bom))
                self.assertEqual(readability.decode_text(raw)[0], self.SPANISH)

    def test_it_still_works_with_no_detector_installed(self):
        # The detectors are optional. Without them the common code pages are
        # still tried in order, so Thai still reads correctly.
        real = builtins.__import__

        def blocked(name, *a, **kw):
            if name in ("chardet", "charset_normalizer"):
                raise ImportError(name)
            return real(name, *a, **kw)

        raw = self.THAI.encode("tis-620")
        with mock.patch.object(builtins, "__import__", blocked):
            got, used = readability.decode_text(raw)
        self.assertEqual(got, self.THAI)
        self.assertEqual(used, "cp874")

    def test_bytes_nothing_can_read_return_none(self):
        # latin-1 is last and always succeeds, so this can only happen when
        # the bytes are not text at all. An empty result is None, never a
        # string of replacement characters.
        got, used = readability.decode_text(b"\x00\x01\x02\x03" * 40)
        self.assertIsNone(got)
        self.assertEqual(used, "")

    def test_no_character_is_ever_silently_replaced(self):
        for text, encoding in ((self.THAI, "tis-620"), (self.RUSSIAN, "cp1251")):
            with self.subTest(encoding):
                got = readability.decode_text(text.encode(encoding))[0]
                self.assertNotIn("\ufffd", got)
                self.assertNotIn("?", got)


class TestLegacyOfficeFormats(unittest.TestCase):
    """The pre-2007 Microsoft formats.

    A national statistics office that published in 2003 published .xls and
    .doc. Rating .xls unsupported meant 12 of the 17 documents in a real
    Thai LFS folder were reported unreadable when they read perfectly well.
    """

    FOLDER = Path.home() / "Downloads" / "thaifiles"

    def setUp(self):
        try:
            import xlrd  # noqa: F401
        except ImportError:  # pragma: no cover - depends on the machine
            self.skipTest("xlrd is needed to read .xls")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def write_xls(self, name="book.xls", rows=(("ISIC", "Rev.4"), ("1110", "Growing"))):
        # xlwt writes the pre-2007 format. It is a test-only need, so it is
        # not a dependency of the tool and the test skips without it.
        try:
            import xlwt  # noqa: PLC0415
        except ImportError:
            self.skipTest("xlwt is needed to write a test .xls")

        book = xlwt.Workbook()
        sheet = book.add_sheet("codes")
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                sheet.write(r, c, value)
        path = self.tmp / name
        book.save(str(path))
        return path

    def test_xls_is_a_supported_extension(self):
        self.assertIn(".xls", readability.SUPPORTED_EXTENSIONS)
        self.assertIn(".xls", readability.LEGACY_SHEET_EXTENSIONS)

    def test_doc_stays_unsupported_because_nothing_here_can_read_it(self):
        # Deliberate: reading .doc needs a converter this repo does not ship
        # and cannot assume on a bank laptop.
        (self.tmp / "old.doc").write_bytes(b"\xd0\xcf\x11\xe0" + b"\x00" * 64)
        self.assertEqual(readability.rate(self.tmp / "old.doc"), "unsupported")
        self.assertNotIn(".doc", readability.SUPPORTED_EXTENSIONS)

    def test_an_xls_is_never_mistaken_for_an_encrypted_file(self):
        # An .xls is an OLE2 container by design, and the OLE2 magic is what
        # marks an ENCRYPTED .xlsx. Applying that test here would call every
        # .xls encrypted.
        path = self.write_xls()
        self.assertTrue(readability._has_ole2_magic(path))
        self.assertEqual(readability.rate(path), "machine_readable")

    @unittest.skipUnless(FOLDER.is_dir(), "the Thai sample folder is not on this machine")
    def test_the_real_thai_folder_reads(self):
        rated = {f.name: readability.rate(f)
                 for f in sorted(self.FOLDER.iterdir()) if f.is_file()}
        unreadable = {n: r for n, r in rated.items()
                      if r in ("unsupported", "corrupted", "empty", "encrypted")}
        # Only the two .doc files may remain unreadable.
        self.assertEqual(sorted(unreadable), ["Industry_code.doc", "Occupation_Code.doc"])
        self.assertTrue(all(rated[n] == "machine_readable"
                            for n in rated if n.lower().endswith(".xls")))
        # The scans are NOT unreadable: they still go to the model.
        self.assertTrue(all(rated[n] == "image_scan"
                            for n in rated if n.lower().endswith(".pdf")))
