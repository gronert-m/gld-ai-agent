"""Tests for file_inspect.inspect_file, the read-only file inspector.

Every fixture is built in a temporary folder inside the test. The tests go
in both directions. A refusal test pairs with a test that the same kind of
correct call still works, and a signature test pairs with a lookalike that
must not match.
"""
from __future__ import annotations

import bz2
import codecs
import contextlib
import errno
import gzip
import hashlib
import io
import json
import os
import struct
import sys
import tempfile
import threading
import time
import tracemalloc
import types
import unittest
import zipfile
from datetime import datetime
from pathlib import Path
from unittest import mock

try:
    import fcntl
except ImportError:  # Windows has no fcntl.
    fcntl = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import file_inspect as fi  # noqa: E402
from file_inspect import InspectError, inspect_file  # noqa: E402

SURVEY_DIR = "IND_1999_EUS_V01_M/Data/Stata"
MIB = 1_048_576
CONTENT_KEYS = ("text", "encoding", "encoding_basis", "warning", "hex",
                "strings", "strings_truncated")


def _zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in members.items():
            archive.writestr(name, body)
    return buffer.getvalue()


def _ooxml(prefix: str) -> bytes:
    return _zip_bytes({
        "[Content_Types].xml": b'<?xml version="1.0"?><Types/>',
        "_rels/.rels": b"<Relationships/>",
        f"{prefix}document.xml": b"<doc/>",
    })


def _random_bytes(count: int, seed: int = 7) -> bytes:
    # A fixed seed keeps the fixture the same on every run.
    import random
    return random.Random(seed).randbytes(count)


def _run_with_timeout(case: unittest.TestCase, function, seconds: float,
                      on_timeout=None):
    """Run function in a thread and fail the test when it runs too long.

    on_timeout runs before the failure, so that a test can end the work
    that keeps a stuck call alive.
    """
    outcome: dict = {}

    def call():
        try:
            outcome["value"] = function()
        except BaseException as exc:  # Give the error to the test thread.
            outcome["error"] = exc

    worker = threading.Thread(target=call, daemon=True)
    worker.start()
    worker.join(timeout=seconds)
    if worker.is_alive():
        if on_timeout is not None:
            on_timeout()
        case.fail(f"The call ran for more than {seconds} seconds.")
    if "error" in outcome:
        raise outcome["error"]
    return outcome["value"]


def _no_readability():
    """Patch out the plausibility test and the code pages of readability.py."""
    return mock.patch.object(fi, "_load_readability_checks",
                             lambda: (None, ()))


def _no_helpers():
    """Patch out both detectors and readability.py for the fixed chain."""
    return mock.patch.multiple(fi, _chardet_detect=None,
                               _charset_from_bytes=None,
                               _load_readability_checks=lambda: (None, ()))


def _answers(*answers: str):
    """Patch the detectors so that they give these answers in this order."""
    return mock.patch.object(fi, "_detector_answers",
                             lambda _sample: list(answers))


def _charset_normalizer_answer(encoding: str):
    """Patch charset_normalizer so that its best match has this encoding.

    The real _detector_answers still runs, so the patch changes only the
    answer of the installed version.
    """
    best = types.SimpleNamespace(encoding=encoding)
    matches = types.SimpleNamespace(best=lambda: best)
    return mock.patch.object(fi, "_charset_from_bytes",
                             lambda _sample: matches)


def _is_utf16(answer: str) -> bool:
    try:
        return codecs.lookup(answer).name.startswith("utf-16")
    except LookupError:
        return False


def _ascii_head(size: int) -> str:
    """Return size characters of Stata lines that end with a line feed."""
    unit = "replace inc_1 = inc_1 * 12 if freq_3 == 3 & !missing(inc_1)\n"
    return (unit * (size // len(unit) + 2))[:size - 1] + "\n"


class SurveyCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.root = self.base / "survey"
        self.root.mkdir()

    def put(self, rel: str, data: bytes) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def inspect(self, rel: str, **kwargs) -> dict:
        return inspect_file(self.root, rel, **kwargs)

    def symlink_or_skip(self, link: Path, target: Path, is_dir=False):
        try:
            os.symlink(target, link, target_is_directory=is_dir)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"This platform cannot make a symlink: {exc}")


class MissRecodeFixtureTests(SurveyCase):
    """The .missRecode files go through the generic code paths."""

    def test_text_missrecode_is_plain_text(self):
        lines = (b"* Missing value recodes for the labour module\n"
                 b"recode age (-99 = .a) (-98 = .b)\n"
                 b"recode wage (999999 = .a)\n"
                 b"mvdecode empstat, mv(-9 = .c)\n")
        rel = f"{SURVEY_DIR}/example.missRecode"
        self.put(rel, lines)
        result = self.inspect(rel)
        self.assertEqual(result["path"], rel)
        self.assertEqual(result["extension"], ".missRecode")
        self.assertEqual(result["detected_type"], "text/plain")
        self.assertEqual(result["detection_basis"], "text_heuristic")
        self.assertEqual(result["content_kind"], "text")
        self.assertEqual(result["text"], lines.decode("ascii"))
        self.assertEqual(result["encoding"], "utf-8")
        self.assertIsNone(result["extension_type"])
        self.assertNotIn("hex", result)

    def test_binary_missrecode_gives_hex_and_strings(self):
        data = (b"\x00\x01\x02\x03recode_block\x00\xff\xfe\x10\x11"
                + b"\x00" * 40 + b"missing values\x00\x07\x08")
        rel = f"{SURVEY_DIR}/example.missRecode"
        self.put(rel, data)
        result = self.inspect(rel)
        self.assertEqual(result["extension"], ".missRecode")
        self.assertEqual(result["detected_type"], "application/octet-stream")
        self.assertEqual(result["detection_basis"], "fallback")
        self.assertEqual(result["content_kind"], "binary")
        self.assertNotIn("text", result)
        self.assertEqual(result["hex"][0]["offset"], 0)
        self.assertEqual(result["hex"][0]["hex"][:11], "00 01 02 03")
        texts = [item["text"] for item in result["strings"]]
        self.assertIn("recode_block", texts)
        self.assertIn("missing values", texts)

    def test_pdf_content_beats_the_extension(self):
        self.put("x.missRecode", b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n" + b"\x00" * 16)
        result = self.inspect("x.missRecode")
        self.assertEqual(result["detected_type"], "application/pdf")
        self.assertEqual(result["signature"], "PDF")
        self.assertEqual(result["detection_basis"], "content_signature")
        self.assertEqual(result["extension"], ".missRecode")

    def test_module_source_never_names_the_extension(self):
        source = Path(fi.__file__).read_text(encoding="utf-8")
        self.assertNotIn("missrecode", source.lower())


class SignatureTests(SurveyCase):
    SIGNATURES = [
        ("pdf", b"%PDF-1.4\n" + b"\x00" * 8, "application/pdf", "PDF"),
        ("zip", _zip_bytes({"a.txt": b"hello"}), "application/zip", "ZIP"),
        ("empty zip", _zip_bytes({}), "application/zip",
         "ZIP (empty archive)"),
        ("ole2", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 24,
         "application/x-ole-storage", "OLE2 compound file"),
        ("png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", "image/png", "PNG"),
        ("jpeg", b"\xff\xd8\xff\xe0\x00\x10JFIF\x00", "image/jpeg", "JPEG"),
        ("gif87a", b"GIF87a\x01\x00\x01\x00\x00\x00\x00", "image/gif", "GIF"),
        ("gif89a", b"GIF89a\x01\x00\x01\x00\x00\x00\x00", "image/gif", "GIF"),
        ("gzip", gzip.compress(b"hello", mtime=0), "application/gzip", "gzip"),
        ("bzip2", bz2.compress(b"hello"), "application/x-bzip2", "bzip2"),
        ("bzip2 empty", bz2.compress(b""), "application/x-bzip2", "bzip2"),
        ("7z", b"7z\xbc\xaf\x27\x1c\x00\x04" + b"\x00" * 24,
         "application/x-7z-compressed", "7z"),
        ("rar4", b"Rar!\x1a\x07\x00" + b"\x00" * 16, "application/vnd.rar",
         "RAR"),
        ("rar5", b"Rar!\x1a\x07\x01\x00" + b"\x00" * 16, "application/vnd.rar",
         "RAR"),
        ("stata 118",
         b"<stata_dta><header><release>118</release><byteorder>LSF"
         b"</byteorder>" + b"\x00" * 8,
         "application/x-stata-dta", "Stata dta (release 118)"),
        ("stata xml no release", b"<stata_dta>" + b"\x00" * 8,
         "application/x-stata-dta", "Stata dta (release 117 or later)"),
        ("stata 115", bytes([115, 2, 1, 0]) + b"\x05\x00" + b"\x00" * 60,
         "application/x-stata-dta", "Stata dta (release 115)"),
        ("stata 104", bytes([104, 1, 1, 0]) + b"\x00" * 60,
         "application/x-stata-dta", "Stata dta (release 104)"),
        ("spss sav", b"$FL2@(#) IBM SPSS STATISTICS 64-bit" + b"\x00" * 16,
         "application/x-spss-sav", "SPSS sav"),
        ("spss zsav", b"$FL3@(#) IBM SPSS STATISTICS 64-bit" + b"\x00" * 16,
         "application/x-spss-sav", "SPSS zsav"),
        ("sas xport",
         b"HEADER RECORD*******LIBRARY HEADER RECORD!!!!!!!"
         b"000000000000000000000000000000  " + b"\x00" * 16,
         "application/x-sas-xport", "SAS XPORT"),
        ("rtf", b"{\\rtf1\\ansi\\deff0 Hello}", "application/rtf", "RTF"),
    ]

    def test_every_binary_signature(self):
        for label, data, mime, name in self.SIGNATURES:
            with self.subTest(label):
                self.put("sig.bin", data)
                result = self.inspect("sig.bin")
                self.assertEqual(result["detected_type"], mime)
                self.assertEqual(result["signature"], name)
                self.assertEqual(result["detection_basis"],
                                 "content_signature")

    def test_rtf_is_a_signature_and_still_text(self):
        self.put("doc.rtf", b"{\\rtf1\\ansi Hello}")
        result = self.inspect("doc.rtf")
        self.assertEqual(result["content_kind"], "text")
        self.assertEqual(result["text"], "{\\rtf1\\ansi Hello}")

    def test_byte_order_marks(self):
        cases = [
            ("utf-8", codecs.BOM_UTF8 + "héllo".encode("utf-8"),
             "UTF-8 byte order mark"),
            ("utf-16-le", codecs.BOM_UTF16_LE + "héllo".encode("utf-16-le"),
             "UTF-16LE byte order mark"),
            ("utf-16-be", codecs.BOM_UTF16_BE + "héllo".encode("utf-16-be"),
             "UTF-16BE byte order mark"),
            ("utf-32-le", codecs.BOM_UTF32_LE + "héllo".encode("utf-32-le"),
             "UTF-32LE byte order mark"),
        ]
        for codec, data, name in cases:
            with self.subTest(codec):
                self.put("bom.txt", data)
                result = self.inspect("bom.txt")
                self.assertEqual(result["signature"], name)
                self.assertEqual(result["detection_basis"],
                                 "content_signature")
                self.assertEqual(result["detected_type"], "text/plain")
                self.assertEqual(result["content_kind"], "text")
                self.assertEqual(result["encoding"], codec)
                self.assertEqual(result["encoding_basis"], "bom")
                self.assertEqual(result["text"], "héllo")

    def test_office_open_xml_refines_the_zip(self):
        cases = [
            ("word/", "application/vnd.openxmlformats-officedocument."
                      "wordprocessingml.document", "docx"),
            ("xl/", "application/vnd.openxmlformats-officedocument."
                    "spreadsheetml.sheet", "xlsx"),
            ("ppt/", "application/vnd.openxmlformats-officedocument."
                     "presentationml.presentation", "pptx"),
        ]
        for prefix, mime, short in cases:
            with self.subTest(short):
                self.put("report.bin", _ooxml(prefix))
                result = self.inspect("report.bin")
                self.assertEqual(result["detected_type"], mime)
                self.assertEqual(result["signature"],
                                 f"ZIP (Office Open XML {short})")

    def test_zip_refinement_extracts_nothing(self):
        self.put("Doc/report.docx", _ooxml("word/"))
        before = sorted(p.relative_to(self.base).as_posix()
                        for p in self.base.rglob("*"))
        self.inspect("Doc/report.docx")
        after = sorted(p.relative_to(self.base).as_posix()
                       for p in self.base.rglob("*"))
        self.assertEqual(before, after)

    def test_lookalikes_do_not_match(self):
        cases = [
            ("stata release 116", bytes([116, 2, 1, 0]) + b"\x00" * 20,
             "application/octet-stream"),
            ("stata release 103", bytes([103, 2, 1, 0]) + b"\x00" * 20,
             "application/octet-stream"),
            ("stata byte order 3", bytes([115, 3, 1, 0]) + b"\x00" * 20,
             "application/octet-stream"),
            ("stata file type 2", bytes([115, 2, 2, 0]) + b"\x00" * 20,
             "application/octet-stream"),
            ("gzip magic without deflate", b"\x1f\x8b\x00" + b"\x00" * 20,
             "application/octet-stream"),
            ("BZh in plain text", b"BZh is the start of this line.\n",
             "text/plain"),
            ("pdf marker later in the file", b"see %PDF-1.4 below\n",
             "text/plain"),
        ]
        for label, data, mime in cases:
            with self.subTest(label):
                self.put("look.bin", data)
                result = self.inspect("look.bin")
                self.assertEqual(result["detected_type"], mime)
                self.assertIsNone(result["signature"])

    def test_zip_without_content_types_stays_zip(self):
        self.put("fake.docx", _zip_bytes({"word/document.xml": b"<doc/>"}))
        result = self.inspect("fake.docx")
        self.assertEqual(result["detected_type"], "application/zip")
        self.assertEqual(result["signature"], "ZIP")

    def test_damaged_zip_stays_zip(self):
        self.put("cut.zip", _ooxml("word/")[:40])
        result = self.inspect("cut.zip")
        self.assertEqual(result["detected_type"], "application/zip")

    def test_text_types_after_decode(self):
        cases = [
            ("xml", b'<?xml version="1.0"?>\n<codebook/>\n', "application/xml"),
            ("doctype", b"<!DOCTYPE html>\n<html><body/></html>\n",
             "text/html"),
            ("html tag", b"  <HTML><body>x</body></HTML>", "text/html"),
            ("json object", b'{"country": "IND", "year": 1999}\n',
             "application/json"),
            ("json array", b"[1, 2, 3]", "application/json"),
            ("broken json", b'{"country": "IND", \n', "text/plain"),
            ("lone number", b"42\n", "text/plain"),
            ("plain", b"Survey notes.\n", "text/plain"),
        ]
        for label, data, mime in cases:
            with self.subTest(label):
                self.put("t.txt", data)
                result = self.inspect("t.txt")
                self.assertEqual(result["detected_type"], mime)
                self.assertEqual(result["detection_basis"], "text_heuristic")

    def test_truncated_json_is_not_called_json(self):
        body = json.dumps({"rows": list(range(500))}).encode("ascii")
        self.put("big.json", body)
        cut = self.inspect("big.json", max_bytes=100)
        self.assertTrue(cut["truncated"])
        self.assertEqual(cut["detected_type"], "text/plain")
        whole = self.inspect("big.json", max_bytes=len(body))
        self.assertEqual(whole["detected_type"], "application/json")

    def test_empty_file(self):
        self.put("empty.dat", b"")
        for mode in fi.MODES:
            with self.subTest(mode):
                result = self.inspect("empty.dat", mode=mode)
                self.assertEqual(result["content_kind"], "empty")
                self.assertEqual(result["detection_basis"], "empty")
                self.assertEqual(result["bytes_inspected"], 0)
                self.assertFalse(result["truncated"])
                self.assertEqual(result["sha256"], hashlib.sha256(b"").hexdigest())


class EncodingTests(SurveyCase):
    def test_utf8_without_bom(self):
        self.put("a.txt", "café, niño, Ελλάδα\n".encode("utf-8"))
        result = self.inspect("a.txt")
        self.assertEqual(result["encoding"], "utf-8")
        self.assertEqual(result["encoding_basis"], "strict_decode")
        self.assertEqual(result["text"], "café, niño, Ελλάδα\n")

    def test_utf8_with_bom(self):
        self.put("a.txt", codecs.BOM_UTF8 + "café\n".encode("utf-8"))
        result = self.inspect("a.txt")
        self.assertEqual(result["encoding"], "utf-8")
        self.assertEqual(result["encoding_basis"], "bom")
        self.assertEqual(result["text"], "café\n")

    def test_utf16le_with_bom(self):
        self.put("a.txt", codecs.BOM_UTF16_LE + "label var age\n".encode(
            "utf-16-le"))
        result = self.inspect("a.txt")
        self.assertEqual(result["content_kind"], "text")
        self.assertEqual(result["encoding"], "utf-16-le")
        self.assertEqual(result["encoding_basis"], "bom")
        self.assertEqual(result["text"], "label var age\n")

    def test_utf16le_without_bom(self):
        text = "label variable age \"Age in years\"\n" * 4
        self.put("a.txt", text.encode("utf-16-le"))
        result = self.inspect("a.txt")
        self.assertEqual(result["content_kind"], "text")
        self.assertEqual(result["encoding"], "utf-16-le")
        self.assertEqual(result["encoding_basis"], "utf16_pattern")
        self.assertEqual(result["detected_type"], "text/plain")
        self.assertEqual(result["text"], text)

    def test_utf16be_without_bom(self):
        text = "recode sex (2 = 0)\n" * 4
        self.put("a.txt", text.encode("utf-16-be"))
        result = self.inspect("a.txt")
        self.assertEqual(result["encoding"], "utf-16-be")
        self.assertEqual(result["text"], text)

    def test_nul_blocks_and_small_integer_arrays_stay_binary(self):
        cases = [
            ("all zero", b"\x00" * 600),
            ("uint16 array", b"".join(i.to_bytes(2, "little")
                                      for i in range(1, 9)) * 40),
        ]
        for label, data in cases:
            with self.subTest(label):
                self.put("z.bin", data)
                result = self.inspect("z.bin")
                self.assertEqual(result["content_kind"], "binary")
                self.assertEqual(result["detected_type"],
                                 "application/octet-stream")

    def test_control_bytes_above_ten_percent_are_binary(self):
        text_like = b"a" * 91 + b"\x01" * 9
        binary_like = b"a" * 89 + b"\x01" * 11
        self.put("t.bin", text_like)
        self.put("b.bin", binary_like)
        self.assertEqual(self.inspect("t.bin")["content_kind"], "text")
        self.assertEqual(self.inspect("b.bin")["content_kind"], "binary")

    def test_cp1252_quote_without_helper(self):
        data = b"The label says \x93Employed\x94 for code 1.\n"
        self.put("a.txt", data)
        with _no_helpers():
            result = self.inspect("a.txt")
        self.assertEqual(result["content_kind"], "text")
        self.assertEqual(result["encoding"], "cp1252")
        self.assertEqual(result["encoding_basis"], "strict_decode")
        self.assertIn("\u201cEmployed\u201d", result["text"])

    def test_latin1_fallback_without_helper(self):
        # Byte 0x81 has no cp1252 character, so only latin-1 decodes it.
        data = b"caf\xe9 \x81 notes\n"
        self.put("a.txt", data)
        with _no_helpers():
            result = self.inspect("a.txt")
        self.assertEqual(result["content_kind"], "text")
        self.assertEqual(result["encoding"], "latin-1")
        self.assertEqual(result["encoding_basis"], "fallback")
        self.assertEqual(result["text"], data.decode("latin-1"))

    def test_helper_gives_a_heuristic_encoding_when_present(self):
        if fi._charset_from_bytes is None:
            self.skipTest("charset_normalizer is not importable here.")
        data = b"The label says \x93Employed\x94 for code 1.\n" * 3
        self.put("a.txt", data)
        result = self.inspect("a.txt")
        self.assertEqual(result["content_kind"], "text")
        self.assertEqual(result["encoding_basis"], "heuristic")
        self.assertEqual(result["text"], data.decode(result["encoding"]))

    def test_helper_failure_falls_through(self):
        def broken(_data):
            raise RuntimeError("helper broke")

        self.put("a.txt", b"caf\xe9 notes\n")
        # chardet breaks, and then both detectors break.
        with _no_readability(), mock.patch.multiple(
                fi, _chardet_detect=broken, _charset_from_bytes=None):
            result = self.inspect("a.txt")
        self.assertEqual(result["encoding"], "cp1252")
        with _no_readability(), mock.patch.multiple(
                fi, _chardet_detect=broken, _charset_from_bytes=broken):
            result = self.inspect("a.txt")
        self.assertEqual(result["encoding"], "cp1252")
        # With readability.py, two broken detectors lead to its code pages.
        _, pages = fi._load_readability_checks()
        with mock.patch.multiple(fi, _chardet_detect=broken,
                                 _charset_from_bytes=broken):
            result = self.inspect("a.txt")
        self.assertIn(result["encoding"],
                      {fi._candidate_name(page) for page in pages})

    def test_multibyte_character_cut_at_max_bytes_stays_text(self):
        data = ("a" * 9 + "é" + "b" * 20).encode("utf-8")
        self.put("a.txt", data)
        result = self.inspect("a.txt", max_bytes=10)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["bytes_inspected"], 10)
        self.assertEqual(result["content_kind"], "text")
        self.assertEqual(result["encoding"], "utf-8")
        self.assertEqual(result["encoding_basis"], "strict_decode")
        self.assertEqual(result["text"], "a" * 9)

    def test_incomplete_sequence_at_the_real_end_is_not_utf8(self):
        self.put("a.txt", b"abcdefghi\xc3")
        with mock.patch.object(fi, "_charset_from_bytes", None):
            result = self.inspect("a.txt")
        self.assertFalse(result["truncated"])
        self.assertNotEqual(result["encoding"], "utf-8")

    def test_text_mode_on_binary_warns(self):
        self.put("b.bin", b"\x00\x01\x02\xffdata\x00")
        result = self.inspect("b.bin", mode="text")
        self.assertEqual(result["content_kind"], "binary")
        self.assertEqual(result["encoding"], "utf-8")
        self.assertEqual(result["encoding_basis"], "fallback")
        self.assertIn("looks binary", result["warning"])
        self.assertIn("\ufffd", result["text"])
        self.assertNotIn("hex", result)


class PayloadShapeTests(SurveyCase):
    def test_hex_rows(self):
        data = bytes(range(32)) + b"ABCD"
        self.put("h.bin", data)
        result = self.inspect("h.bin", mode="hex")
        rows = result["hex"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0], {
            "offset": 0,
            "hex": "00 01 02 03 04 05 06 07 08 09 0a 0b 0c 0d 0e 0f",
            "ascii": "................"})
        self.assertEqual(rows[2], {"offset": 32, "hex": "41 42 43 44",
                                   "ascii": "ABCD"})
        self.assertNotIn("strings", result)
        self.assertNotIn("text", result)

    def test_strings_ascii_and_utf16(self):
        # The bytes 01 02 keep "c" and a NUL from joining the UTF-16 run.
        data = (b"\x00\x01hello world\x00\x02abc\x00\x01\x02"
                + "wide".encode("utf-16-le") + b"\x00\x09")
        self.put("s.bin", data)
        result = self.inspect("s.bin", mode="strings")
        self.assertIn({"offset": 2, "encoding": "ascii",
                       "text": "hello world"}, result["strings"])
        wide = [s for s in result["strings"] if s["encoding"] == "utf-16-le"]
        self.assertEqual(len(wide), 1)
        self.assertEqual(wide[0]["text"], "wide")
        self.assertNotIn("abc", [s["text"] for s in result["strings"]])
        self.assertFalse(result["strings_truncated"])
        self.assertFalse(result["output_truncated"])

    def test_strings_cap_and_long_run(self):
        self.put("many.bin", b"abcd\x00" * 300)
        many = self.inspect("many.bin", mode="strings")
        self.assertEqual(len(many["strings"]), fi.MAX_STRINGS)
        self.assertTrue(many["strings_truncated"])
        self.assertTrue(many["output_truncated"])

        self.put("long.bin", b"\x00" + b"A" * 500 + b"\x00")
        long = self.inspect("long.bin", mode="strings")
        self.assertEqual(len(long["strings"][0]["text"]), fi.MAX_STRING_CHARS)
        self.assertEqual(long["strings"][0]["full_length"], 500)
        self.assertTrue(long["output_truncated"])

    def test_auto_mode_payloads(self):
        self.put("t.txt", b"plain\n")
        self.put("b.bin", b"\x00\x01binary data\x00")
        text = self.inspect("t.txt")
        binary = self.inspect("b.bin")
        self.assertIn("text", text)
        self.assertNotIn("hex", text)
        self.assertIn("hex", binary)
        self.assertIn("strings", binary)
        self.assertNotIn("text", binary)

    def test_metadata_mode_has_no_content(self):
        self.put("b.bin", b"\x00\x01binary data\x00")
        result = self.inspect("b.bin", mode="metadata")
        for key in CONTENT_KEYS:
            self.assertNotIn(key, result)
        self.assertEqual(result["detected_type"], "application/octet-stream")
        self.assertEqual(result["sha256"],
                         hashlib.sha256(b"\x00\x01binary data\x00").hexdigest())

    def test_metadata_fields_and_timestamps(self):
        path = self.put("Data/file.TXT", b"x\n")
        result = self.inspect("Data\\file.TXT")
        self.assertEqual(result["path"], "Data/file.TXT")
        self.assertEqual(result["extension"], ".TXT")
        self.assertEqual(result["size_bytes"], 2)
        self.assertFalse(result["is_symlink"])
        self.assertNotIn("link_target", result)
        info = os.stat(path)
        modified = datetime.fromisoformat(result["modified_utc"])
        self.assertIsNotNone(modified.tzinfo)
        self.assertAlmostEqual(modified.timestamp(), info.st_mtime, delta=1)
        if hasattr(info, "st_birthtime") or sys.platform == "win32":
            self.assertIn("created_utc", result)
        else:
            self.assertNotIn("created_utc", result)
        self.put("noext", b"x")
        self.assertEqual(self.inspect("noext")["extension"], "")

    def test_bad_mode_is_refused(self):
        self.put("a.txt", b"x")
        with self.assertRaisesRegex(InspectError, "mode must be one of"):
            self.inspect("a.txt", mode="raw")


class ConfinementTests(SurveyCase):
    def setUp(self):
        super().setUp()
        self.outside = self.base / "outside.txt"
        self.outside.write_bytes(b"secret outside the survey\n")
        self.outside_dir = self.base / "outside_dir"
        self.outside_dir.mkdir()
        (self.outside_dir / "secret.txt").write_bytes(b"secret\n")
        self.put("Data/real.txt", b"inside\n")

    def test_dot_dot_is_refused(self):
        for rel in ("../outside.txt", "Data/../../outside.txt",
                    "Data/../real.txt"):
            with self.subTest(rel):
                with self.assertRaisesRegex(InspectError, r"'\.\.'"):
                    self.inspect(rel)

    def test_absolute_paths_are_refused(self):
        for rel in (str(self.outside), str(self.root / "Data" / "real.txt"),
                    "/etc/passwd", "C:/Windows/win.ini", "c:\\Windows",
                    "\\\\server\\share\\file.txt"):
            with self.subTest(rel):
                with self.assertRaisesRegex(InspectError, "absolute"):
                    self.inspect(rel)

    def test_backslash_traversal_is_refused(self):
        for rel in ("..\\outside.txt", "Data\\..\\..\\outside.txt"):
            with self.subTest(rel):
                with self.assertRaisesRegex(InspectError, r"'\.\.'"):
                    self.inspect(rel)

    def test_backslash_path_inside_works(self):
        result = self.inspect("Data\\real.txt")
        self.assertEqual(result["path"], "Data/real.txt")
        self.assertEqual(result["text"], "inside\n")

    def test_file_symlink_escaping_is_refused(self):
        self.symlink_or_skip(self.root / "escape.txt", self.outside)
        with self.assertRaisesRegex(InspectError, "outside the survey root"):
            self.inspect("escape.txt")

    def test_directory_symlink_escaping_is_refused(self):
        self.symlink_or_skip(self.root / "escape_dir", self.outside_dir,
                             is_dir=True)
        with self.assertRaisesRegex(InspectError, "outside the survey root"):
            self.inspect("escape_dir/secret.txt")

    def test_dangling_symlink_escaping_is_refused(self):
        self.symlink_or_skip(self.root / "gone.txt", self.base / "missing.txt")
        with self.assertRaisesRegex(InspectError, "outside the survey root"):
            self.inspect("gone.txt")

    def test_inside_file_symlink_is_allowed(self):
        self.symlink_or_skip(self.root / "alias.txt",
                             self.root / "Data" / "real.txt")
        result = self.inspect("alias.txt")
        self.assertTrue(result["is_symlink"])
        self.assertEqual(result["link_target"], "Data/real.txt")
        self.assertEqual(result["path"], "alias.txt")
        self.assertEqual(result["text"], "inside\n")

    def test_inside_directory_symlink_is_allowed(self):
        self.symlink_or_skip(self.root / "DataAlias", self.root / "Data",
                             is_dir=True)
        result = self.inspect("DataAlias/real.txt")
        self.assertTrue(result["is_symlink"])
        self.assertEqual(result["link_target"], "Data/real.txt")
        self.assertEqual(result["text"], "inside\n")

    def test_directory_is_refused(self):
        with self.assertRaisesRegex(InspectError, "is a folder"):
            self.inspect("Data")

    @unittest.skipUnless(hasattr(os, "mkfifo"),
                         "os.mkfifo is not available on this platform.")
    def test_fifo_is_refused_without_blocking(self):
        fifo = self.root / "Data" / "pipe"
        try:
            os.mkfifo(fifo)
        except OSError as exc:
            self.skipTest(f"This file system cannot hold a FIFO: {exc}")
        outcome: dict = {}

        def call():
            try:
                inspect_file(self.root, "Data/pipe")
                outcome["result"] = "returned"
            except InspectError as exc:
                outcome["error"] = str(exc)
            except BaseException as exc:  # Record any other failure.
                outcome["other"] = exc

        worker = threading.Thread(target=call, daemon=True)
        worker.start()
        worker.join(timeout=5)
        if worker.is_alive():
            # Open the write end so that a blocked reader returns, then fail.
            try:
                os.close(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))
            except OSError:
                pass
            self.fail("inspect_file blocked on a FIFO for more than 5 seconds.")
        self.assertIn("error", outcome, outcome)
        self.assertIn("named pipe", outcome["error"])

    def test_missing_file_is_refused(self):
        with self.assertRaisesRegex(InspectError, "does not exist"):
            self.inspect("Data/none.txt")

    def test_empty_and_non_string_paths_are_refused(self):
        for rel in ("", ".", "./", "/"):
            with self.subTest(rel):
                with self.assertRaises(InspectError):
                    self.inspect(rel)
        with self.assertRaisesRegex(InspectError, "must be a string"):
            self.inspect(None)

    def test_missing_root_is_refused(self):
        with self.assertRaisesRegex(InspectError, "survey root"):
            inspect_file(self.base / "no_such_root", "Data/real.txt")


class BoundTests(SurveyCase):
    def bound(self, max_output_chars=fi.DEFAULT_MAX_OUTPUT_CHARS):
        return max_output_chars + fi.OUTPUT_ENVELOPE_CHARS

    def test_max_bytes_above_ceiling_is_clamped(self):
        self.put("big.bin", _random_bytes(2 * MIB))
        result = self.inspect("big.bin", mode="metadata", max_bytes=5 * MIB)
        self.assertEqual(result["max_bytes_requested"], 5 * MIB)
        self.assertEqual(result["max_bytes_applied"], fi.MAX_BYTES_CEILING)
        self.assertTrue(result["max_bytes_clamped"])
        self.assertEqual(result["bytes_inspected"], fi.MAX_BYTES_CEILING)
        self.assertTrue(result["truncated"])
        self.assertTrue(any("ceiling" in note for note in result["notes"]))

    def test_max_bytes_at_or_below_ceiling_is_kept(self):
        self.put("big.bin", _random_bytes(2 * MIB))
        for value in (1, 1000, fi.MAX_BYTES_CEILING):
            with self.subTest(value):
                result = self.inspect("big.bin", mode="metadata",
                                      max_bytes=value)
                self.assertEqual(result["max_bytes_applied"], value)
                self.assertFalse(result["max_bytes_clamped"])
                self.assertEqual(result["bytes_inspected"], value)
                self.assertEqual(result["notes"], [])

    def test_bad_max_bytes_is_refused(self):
        self.put("a.txt", b"x")
        for value in (0, -1, 1.5, 100.0, True, "100", None):
            with self.subTest(repr(value)):
                with self.assertRaisesRegex(InspectError, "max_bytes"):
                    self.inspect("a.txt", max_bytes=value)

    def test_bad_max_output_chars_is_refused(self):
        self.put("a.txt", b"x")
        for value in (-1, 2.5, False, "10"):
            with self.subTest(repr(value)):
                with self.assertRaisesRegex(InspectError, "max_output_chars"):
                    self.inspect("a.txt", max_output_chars=value)

    def test_truncation_on_a_200_kb_file(self):
        data = (b"recode var (1 = 0)\n" * 11_000)[:200_000]
        self.put("big.txt", data)
        default = self.inspect("big.txt", mode="metadata")
        self.assertEqual(default["size_bytes"], 200_000)
        self.assertEqual(default["bytes_inspected"], fi.DEFAULT_MAX_BYTES)
        self.assertTrue(default["truncated"])
        exact = self.inspect("big.txt", mode="metadata", max_bytes=200_000)
        self.assertEqual(exact["bytes_inspected"], 200_000)
        self.assertFalse(exact["truncated"])
        larger = self.inspect("big.txt", mode="metadata", max_bytes=500_000)
        self.assertEqual(larger["bytes_inspected"], 200_000)
        self.assertFalse(larger["truncated"])

    def test_every_mode_on_1_mib_random_stays_in_bound(self):
        self.put("random.bin", _random_bytes(MIB))
        for max_bytes in (fi.DEFAULT_MAX_BYTES, fi.MAX_BYTES_CEILING):
            for mode in fi.MODES:
                with self.subTest(mode=mode, max_bytes=max_bytes):
                    result = self.inspect("random.bin", mode=mode,
                                          max_bytes=max_bytes)
                    size = len(json.dumps(result))
                    self.assertLessEqual(size, self.bound())
                    if mode == "metadata":
                        # Metadata mode returns no content by design, so
                        # nothing was cut and the flag stays False.
                        self.assertFalse(result["output_truncated"])
                    else:
                        self.assertTrue(result["output_truncated"])

    def test_small_output_bound_holds(self):
        self.put("random.bin", _random_bytes(MIB))
        for limit in (0, 500, 3000):
            for mode in fi.MODES:
                with self.subTest(mode=mode, limit=limit):
                    result = self.inspect("random.bin", mode=mode,
                                          max_output_chars=limit)
                    applied = max(limit, fi.MIN_OUTPUT_CHARS)
                    self.assertLessEqual(len(json.dumps(result)),
                                         self.bound(applied))
                    self.assertTrue(any("which is the floor" in note
                                        for note in result["notes"]))

    def test_auto_binary_keeps_both_hex_and_strings(self):
        self.put("random.bin", _random_bytes(MIB))
        result = self.inspect("random.bin", max_bytes=fi.MAX_BYTES_CEILING)
        self.assertGreater(len(result["hex"]), 0)
        self.assertGreater(len(result["strings"]), 0)
        self.assertTrue(result["strings_truncated"])
        rows = result["hex"]
        self.assertEqual([row["offset"] for row in rows],
                         list(range(0, len(rows) * fi.HEX_WIDTH, fi.HEX_WIDTH)))

    def test_large_text_is_cut_to_a_prefix(self):
        data = b"label define empstat 1 \"Employed\" 2 \"Unemployed\"\n" * 7000
        self.put("labels.do", data)
        result = self.inspect("labels.do", max_bytes=fi.MAX_BYTES_CEILING)
        self.assertLessEqual(len(json.dumps(result)), self.bound())
        self.assertTrue(result["output_truncated"])
        self.assertGreater(len(result["text"]), 1000)
        self.assertTrue(data.decode("ascii").startswith(result["text"]))

    def test_small_file_is_not_cut_in_any_mode(self):
        self.put("small.bin", b"\x00\x01hello there\x00" * 4)
        self.put("small.txt", b"recode age (-99 = .a)\n")
        for rel in ("small.bin", "small.txt"):
            for mode in fi.MODES:
                with self.subTest(rel=rel, mode=mode):
                    result = self.inspect(rel, mode=mode)
                    self.assertFalse(result["output_truncated"])
                    self.assertFalse(result["truncated"])
                    self.assertFalse(result.get("strings_truncated", False))


class ReadOnlyTests(SurveyCase):
    def snapshot(self) -> dict:
        state = {}
        for path in sorted(self.base.rglob("*")):
            rel = path.relative_to(self.base).as_posix()
            info = os.lstat(path)
            body = None
            if path.is_file() and not path.is_symlink():
                body = path.read_bytes()
            state[rel] = (info.st_mode, info.st_size, info.st_mtime_ns, body)
        return state

    def test_no_mode_changes_anything(self):
        self.put(f"{SURVEY_DIR}/example.missRecode", b"recode x (1 = 2)\n")
        self.put("Data/raw.bin", b"\x00\x01payload\x00" * 50)
        self.put("Doc/report.docx", _ooxml("word/"))
        self.put("Data/big.bin", _random_bytes(300_000))
        rels = [f"{SURVEY_DIR}/example.missRecode", "Data/raw.bin",
                "Doc/report.docx", "Data/big.bin"]
        try:
            os.symlink(self.root / "Data" / "raw.bin", self.root / "link.bin")
            rels.append("link.bin")
        except (OSError, NotImplementedError):
            pass
        root_mtime = os.stat(self.root).st_mtime_ns
        for rel in rels:
            for mode in fi.MODES:
                with self.subTest(rel=rel, mode=mode):
                    before = self.snapshot()
                    self.inspect(rel, mode=mode, max_bytes=1024)
                    self.assertEqual(self.snapshot(), before)
        self.assertEqual(os.stat(self.root).st_mtime_ns, root_mtime)

    def test_source_has_no_process_or_write_calls(self):
        source = Path(fi.__file__).read_text(encoding="utf-8")
        for needle in ("subprocess", "os.system", "exec(", "eval(",
                       ".extract", "os.remove", "os.rename", "os.replace",
                       "unlink", "shutil", "O_WRONLY", "O_RDWR", "O_CREAT",
                       ".write("):
            with self.subTest(needle):
                self.assertNotIn(needle, source)


class HashTests(SurveyCase):
    def test_sha256_covers_the_whole_file(self):
        data = _random_bytes(200_000, seed=11)
        self.put("h.bin", data)
        result = self.inspect("h.bin", mode="metadata", max_bytes=1024)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["bytes_inspected"], 1024)
        self.assertEqual(result["sha256"], hashlib.sha256(data).hexdigest())
        self.assertNotEqual(result["sha256"],
                            hashlib.sha256(data[:1024]).hexdigest())

    def test_sha256_over_several_chunks(self):
        data = _random_bytes(fi.HASH_CHUNK_BYTES * 2 + 123, seed=3)
        self.put("h.bin", data)
        result = self.inspect("h.bin", mode="metadata")
        self.assertEqual(result["sha256"], hashlib.sha256(data).hexdigest())

    def test_hash_ceiling(self):
        data = b"x" * 1000
        self.put("h.bin", data)
        with mock.patch.object(fi, "HASH_CEILING_BYTES", 999):
            above = self.inspect("h.bin", mode="metadata")
        self.assertIsNone(above["sha256"])
        self.assertIn("hash ceiling", above["sha256_skipped_reason"])
        with mock.patch.object(fi, "HASH_CEILING_BYTES", 1000):
            at = self.inspect("h.bin", mode="metadata")
        self.assertEqual(at["sha256"], hashlib.sha256(data).hexdigest())
        self.assertNotIn("sha256_skipped_reason", at)



# Regression tests for the six defects that an attack on this module found.
# Each class names the defect in its docstring.

SECRET = b"SECRET-OUTSIDE-ROOT-4711\n"


def _descriptor_path(descriptor: int) -> str:
    """Return the real path of an open descriptor on macOS or Linux.

    The Windows branch tests use it in place of GetFinalPathNameByHandleW.
    F_GETPATH on macOS and /proc/self/fd on Linux answer the same question.
    """
    getpath = getattr(fcntl, "F_GETPATH", None) if fcntl else None
    if getpath is not None:
        raw = fcntl.fcntl(descriptor, getpath, bytes(1024))
        return os.fsdecode(raw.split(b"\x00", 1)[0])
    proc = f"/proc/self/fd/{descriptor}"
    if os.path.islink(proc):
        return os.readlink(proc)
    raise OSError("This platform gives no path for a descriptor.")


def _can_find_descriptor_paths() -> bool:
    with tempfile.TemporaryFile() as handle:
        try:
            return bool(_descriptor_path(handle.fileno()))
        except OSError:
            return False


@unittest.skipIf(sys.platform == "win32",
                 "Windows refuses to rename a folder that holds an open file.")
class SwapRaceTests(SurveyCase):
    """Defect 1: a folder swapped for a link between the check and the open.

    A swapper thread renames a real entry and a link to the outside in a
    loop for a fixed number of rounds. The reader must never get the
    outside content. A read after the swaps must still work.
    """

    ROUNDS = 3000

    def race(self, rel: str, real: Path, link: Path) -> dict:
        hold = real.with_name(real.name + "_hold")
        done = threading.Event()
        errors: list[BaseException] = []

        def swapper():
            try:
                for _ in range(self.ROUNDS):
                    os.rename(real, hold)
                    os.rename(link, real)  # The name now holds the link.
                    os.rename(real, link)
                    os.rename(hold, real)  # The name holds the real entry.
            except BaseException as exc:  # Give the error to the test.
                errors.append(exc)
            finally:
                done.set()

        counts = {"inside": 0, "outside": 0, "refused": 0}
        thread = threading.Thread(target=swapper, daemon=True)
        thread.start()
        deadline = time.monotonic() + 120
        while not done.is_set() and time.monotonic() < deadline:
            try:
                result = inspect_file(self.root, rel)
            except InspectError:
                counts["refused"] += 1
                continue
            if "SECRET" in result.get("text", ""):
                counts["outside"] += 1
            else:
                counts["inside"] += 1
        thread.join(timeout=30)
        self.assertFalse(thread.is_alive(), "The swapper did not stop.")
        self.assertEqual(errors, [])
        return counts

    def test_folder_swap_never_reads_outside(self):
        real = self.root / "Data" / "sw"
        real.mkdir(parents=True)
        (real / "f.txt").write_bytes(b"inside content\n")
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "f.txt").write_bytes(SECRET)
        link = self.root / "Data" / "sw_link"
        self.symlink_or_skip(link, outside, is_dir=True)
        counts = self.race("Data/sw/f.txt", real, link)
        self.assertEqual(counts["outside"], 0, counts)
        self.assertGreater(sum(counts.values()), 20, counts)
        self.assertEqual(self.inspect("Data/sw/f.txt")["text"],
                         "inside content\n")

    def test_file_swap_never_reads_outside(self):
        real = self.put("Data/f.txt", b"inside content\n")
        outside = self.base / "outside.txt"
        outside.write_bytes(SECRET)
        link = self.root / "Data" / "f_link"
        self.symlink_or_skip(link, outside)
        counts = self.race("Data/f.txt", real, link)
        self.assertEqual(counts["outside"], 0, counts)
        self.assertGreater(sum(counts.values()), 20, counts)
        self.assertEqual(self.inspect("Data/f.txt")["text"],
                         "inside content\n")


class LinkWalkTests(SurveyCase):
    """Defects 1 and 2: the walk follows inside links and refuses the rest."""

    def setUp(self):
        super().setUp()
        self.put("Data/real.txt", b"inside\n")
        (self.base / "outside.txt").write_bytes(SECRET)

    def test_link_that_leaves_and_comes_back_is_allowed(self):
        self.symlink_or_skip(self.root / "Data" / "up.txt",
                             Path("..") / ".." / "survey" / "Data" / "real.txt")
        result = self.inspect("Data/up.txt")
        self.assertEqual(result["text"], "inside\n")
        self.assertEqual(result["link_target"], "Data/real.txt")

    def test_relative_link_that_climbs_out_is_refused(self):
        self.symlink_or_skip(self.root / "Data" / "out.txt",
                             Path("..") / ".." / "outside.txt")
        with self.assertRaisesRegex(InspectError, "outside the survey root"):
            self.inspect("Data/out.txt")

    def test_hop_limit_in_both_directions(self):
        for count, allowed in ((fi.MAX_LINK_HOPS, True),
                               (fi.MAX_LINK_HOPS + 1, False)):
            with self.subTest(count=count):
                folder = self.root / f"chain{count}"
                folder.mkdir()
                for index in range(1, count + 1):
                    target = (f"l{index + 1}" if index < count
                              else "../Data/real.txt")
                    self.symlink_or_skip(folder / f"l{index}", Path(target))
                if allowed:
                    result = self.inspect(f"chain{count}/l1")
                    self.assertEqual(result["text"], "inside\n")
                else:
                    with self.assertRaisesRegex(InspectError,
                                                "more than 40 links"):
                        self.inspect(f"chain{count}/l1")

    def test_link_loop_is_refused_quickly(self):
        self.symlink_or_skip(self.root / "loopA", self.root / "loopB")
        self.symlink_or_skip(self.root / "loopB", self.root / "loopA")
        for rel in ("loopA", "loopB/x"):
            with self.subTest(rel):
                with self.assertRaisesRegex(InspectError, "links"):
                    _run_with_timeout(self, lambda: self.inspect(rel), 10)

    @unittest.skipUnless(os.path.exists("/dev/null"), "needs /dev/null")
    def test_link_to_a_device_is_refused(self):
        self.symlink_or_skip(self.root / "null.dat", Path("/dev/null"))
        with self.assertRaisesRegex(InspectError, "outside the survey root"):
            _run_with_timeout(self, lambda: self.inspect("null.dat"), 10)

    def test_file_used_as_a_folder_is_refused(self):
        # POSIX says "not a directory". Windows says the path is not found.
        with self.assertRaisesRegex(InspectError,
                                    "cannot be opened|does not exist"):
            self.inspect("Data/real.txt/more.txt")


class IdentityContainmentTests(SurveyCase):
    """Defect 2: containment by device and inode numbers, not by text."""

    def setUp(self):
        super().setUp()
        self.put("Data/real.txt", b"inside\n")
        (self.base / "outside.txt").write_bytes(SECRET)

    def test_case_variant_link_is_allowed_on_a_disk_that_ignores_case(self):
        variant = self.root.parent / self.root.name.upper()
        if not variant.exists() or not os.path.samefile(variant, self.root):
            self.skipTest("This file system tells case apart.")
        self.symlink_or_skip(self.root / "case_link.txt",
                             variant / "Data" / "real.txt")
        result = self.inspect("case_link.txt")
        self.assertEqual(result["text"], "inside\n")
        self.assertEqual(result["link_target"], "Data/real.txt")
        via_variant_root = inspect_file(variant, "case_link.txt")
        self.assertEqual(via_variant_root["text"], "inside\n")

    def test_symlinked_root_keeps_working(self):
        root_link = self.base / "root_link"
        self.symlink_or_skip(root_link, self.root, is_dir=True)
        self.symlink_or_skip(self.root / "via_root_link.txt",
                             root_link / "Data" / "real.txt")
        self.symlink_or_skip(self.root / "escape.txt",
                             self.base / "outside.txt")
        for root in (self.root, root_link):
            with self.subTest(root=root.name):
                plain = inspect_file(root, "Data/real.txt")
                self.assertEqual(plain["text"], "inside\n")
                through = inspect_file(root, "via_root_link.txt")
                self.assertEqual(through["text"], "inside\n")
                self.assertEqual(through["link_target"], "Data/real.txt")
                with self.assertRaisesRegex(InspectError,
                                            "outside the survey root"):
                    inspect_file(root, "escape.txt")


_NEEDS_DESCRIPTOR_PATHS = unittest.skipUnless(
    _can_find_descriptor_paths(),
    "This platform gives no path for a descriptor.")


class WindowsBranchTests(SurveyCase):
    """Defect 1 on Windows: the check runs on the open handle.

    This Mac cannot call GetFinalPathNameByHandleW, so the tests inject the
    ctypes pieces or a function that answers the same question.
    """

    def setUp(self):
        super().setUp()
        self.put("Data/real.txt", b"inside\n")
        self.outside_dir = self.base / "outside_dir"
        self.outside_dir.mkdir()
        (self.outside_dir / "secret.txt").write_bytes(SECRET)

    def windows_branch(self):
        def final_path(descriptor):
            return "\\\\?\\" + _descriptor_path(descriptor)

        return mock.patch.multiple(fi, _HAS_DIR_FD=False,
                                   _final_path_by_handle=final_path)

    def test_final_path_by_handle_with_injected_ctypes(self):
        calls = []
        long_path = "\\\\?\\C:\\Surveys\\" + "d" * 1500 + "\\file.txt"

        def get_final_path(handle, buffer, size, flags):
            calls.append((handle, size, flags))
            if size <= len(long_path):
                return len(long_path) + 1  # The size that the path needs.
            buffer.value = long_path
            return len(long_path)

        kernel32 = types.SimpleNamespace(
            GetFinalPathNameByHandleW=get_final_path)
        path = fi._final_path_by_handle(7, get_osfhandle=lambda fd: fd + 1000,
                                        kernel32=kernel32)
        self.assertEqual(path, long_path)
        self.assertEqual([call[0] for call in calls], [1007, 1007])
        self.assertEqual([call[2] for call in calls], [0, 0])
        self.assertEqual(fi._strip_extended_prefix(path),
                         "C:\\Surveys\\" + "d" * 1500 + "\\file.txt")

        failing = types.SimpleNamespace(
            GetFinalPathNameByHandleW=lambda *args: 0)
        with self.assertRaises(OSError):
            fi._final_path_by_handle(7, get_osfhandle=lambda fd: fd,
                                     kernel32=failing)

    def test_strip_extended_prefix(self):
        cases = [
            ("\\\\?\\C:\\data\\a.txt", "C:\\data\\a.txt"),
            ("\\\\?\\UNC\\server\\share\\a.txt", "\\\\server\\share\\a.txt"),
            ("C:\\data\\a.txt", "C:\\data\\a.txt"),
        ]
        for raw, plain in cases:
            with self.subTest(raw):
                self.assertEqual(fi._strip_extended_prefix(raw), plain)

    @_NEEDS_DESCRIPTOR_PATHS
    def test_inside_file_and_inside_link_are_allowed(self):
        self.symlink_or_skip(self.root / "alias", self.root / "Data",
                             is_dir=True)
        with self.windows_branch():
            plain = self.inspect("Data/real.txt")
            through = self.inspect("alias/real.txt")
        self.assertEqual(plain["text"], "inside\n")
        self.assertFalse(plain["is_symlink"])
        self.assertEqual(through["text"], "inside\n")
        self.assertTrue(through["is_symlink"])
        self.assertEqual(through["link_target"], "Data/real.txt")

    @_NEEDS_DESCRIPTOR_PATHS
    def test_escaping_links_are_refused(self):
        self.symlink_or_skip(self.root / "escape_dir", self.outside_dir,
                             is_dir=True)
        self.symlink_or_skip(self.root / "gone.txt",
                             self.base / "missing.txt")
        with self.windows_branch():
            with self.assertRaisesRegex(InspectError,
                                        "outside the survey root"):
                self.inspect("escape_dir/secret.txt")
            with self.assertRaisesRegex(InspectError,
                                        "outside the survey root"):
                self.inspect("gone.txt")
            with self.assertRaisesRegex(InspectError, "does not exist"):
                self.inspect("Data/none.txt")
            with self.assertRaisesRegex(InspectError, "is a folder"):
                self.inspect("Data")

    def test_handle_outside_the_root_is_refused(self):
        # The injected answer plays a swap that moved the open file out.
        outside = str(self.outside_dir / "secret.txt")
        with mock.patch.multiple(fi, _HAS_DIR_FD=False,
                                 _final_path_by_handle=lambda fd: outside):
            with self.assertRaisesRegex(InspectError,
                                        "outside the survey root"):
                self.inspect("Data/real.txt")

    def test_no_final_path_means_no_read(self):
        def broken(_descriptor):
            raise OSError(6, "The handle is invalid")

        with mock.patch.multiple(fi, _HAS_DIR_FD=False,
                                 _final_path_by_handle=broken):
            with self.assertRaisesRegex(InspectError, "real location"):
                self.inspect("Data/real.txt")
        if sys.platform != "win32":
            # Without an injection, msvcrt is missing here, and the call
            # still refuses.
            with mock.patch.object(fi, "_HAS_DIR_FD", False):
                with self.assertRaisesRegex(InspectError, "real location"):
                    self.inspect("Data/real.txt")


class GrowingFileTests(SurveyCase):
    """Defect 3: the hash covers the size from the first fstat, no more."""

    def growing_hasher(self, grow, limit: int):
        """Return a fake hashlib whose update calls grow up to limit times."""
        real_sha256 = hashlib.sha256
        calls = []

        class Hasher:
            def __init__(self, data=b""):
                self._inner = real_sha256(data)

            def update(self, chunk):
                self._inner.update(chunk)
                if len(calls) < limit:
                    calls.append(len(chunk))
                    grow()

            def hexdigest(self):
                return self._inner.hexdigest()

        return types.SimpleNamespace(sha256=Hasher), calls

    def test_hash_covers_exactly_the_first_fstat_size(self):
        original = _random_bytes(3 * MIB + 5, seed=21)
        path = self.put("append.log", original)

        def grow():
            with open(path, "ab") as handle:
                handle.write(b"\xaa" * MIB)

        fake, _ = self.growing_hasher(grow, limit=64)
        with mock.patch.object(fi, "hashlib", fake):
            result = _run_with_timeout(
                self, lambda: self.inspect("append.log", mode="metadata"), 30)
        self.assertEqual(result["size_bytes"], len(original))
        self.assertEqual(result["sha256"],
                         hashlib.sha256(original).hexdigest())
        self.assertIn(
            "The file changed during the inspection; the hash covers the "
            f"first {len(original)} bytes.", result["notes"])

    def test_same_size_change_adds_the_note(self):
        original = _random_bytes(2 * MIB, seed=5)
        path = self.put("edit.bin", original)
        before = os.stat(path).st_mtime_ns

        def touch():
            os.utime(path, ns=(before, before + 5_000_000_000))

        fake, _ = self.growing_hasher(touch, limit=1)
        with mock.patch.object(fi, "hashlib", fake):
            result = self.inspect("edit.bin", mode="metadata")
        self.assertEqual(result["sha256"],
                         hashlib.sha256(original).hexdigest())
        self.assertTrue(any(note.startswith("The file changed")
                            for note in result["notes"]))

    def test_unchanged_file_has_no_change_note(self):
        self.put("still.bin", _random_bytes(2 * MIB, seed=6))
        result = self.inspect("still.bin", mode="metadata")
        self.assertFalse(any("changed" in note for note in result["notes"]))

    @unittest.skipUnless(sys.platform in ("darwin", "linux"),
                         "The test needs sparse files.")
    def test_sparse_growth_does_not_hang(self):
        path = self.root / "growing.log"
        with open(path, "wb") as handle:
            handle.write(b"header\n")
            handle.truncate(2 * MIB)

        def grow():
            os.truncate(path, os.stat(path).st_size + 256 * MIB)

        # A reader that follows the growth would read 48 GiB of zeros.
        fake, calls = self.growing_hasher(grow, limit=192)
        with mock.patch.object(fi, "hashlib", fake):
            result = _run_with_timeout(
                self,
                lambda: self.inspect("growing.log", mode="metadata",
                                     max_bytes=16),
                20, on_timeout=lambda: os.truncate(path, 0))
        self.assertEqual(result["size_bytes"], 2 * MIB)
        self.assertLessEqual(len(calls), 3)
        expected = hashlib.sha256(b"header\n" + b"\x00" * (2 * MIB - 7))
        self.assertEqual(result["sha256"], expected.hexdigest())
        self.assertTrue(any(note.startswith("The file changed")
                            for note in result["notes"]))


def _zip_end(entries: int, directory_size: int, directory_offset: int,
             comment: bytes = b"") -> bytes:
    return struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, entries, entries,
                       directory_size, directory_offset,
                       len(comment)) + comment


def _central_entry(name: bytes, offset: int) -> bytes:
    return struct.pack("<4s4B4HL2L5H2L", b"PK\x01\x02", 20, 0, 20, 0, 0, 0,
                       0, 0, 0, 0, 0, len(name), 0, 0, 0, 0, 0,
                       offset) + name


class ZipDirectoryTests(SurveyCase):
    """Defect 4: the ZIP directory check has a size ceiling and a header check."""

    def test_claim_above_the_ceiling_is_not_read(self):
        size = 40 * MIB
        path = self.root / "claim.zip"
        with open(path, "wb") as handle:
            handle.write(b"PK\x03\x04")
            handle.truncate(size - 22)
            handle.seek(size - 22)
            handle.write(_zip_end(1, size - 26, 4))
        tracemalloc.start()
        try:
            result = _run_with_timeout(
                self, lambda: self.inspect("claim.zip", mode="metadata",
                                           max_bytes=16), 60)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertEqual(result["detected_type"], "application/zip")
        self.assertEqual(result["signature"], "ZIP")
        self.assertLess(peak, 8 * MIB)
        self.assertTrue(any(f"claims {size - 26} bytes" in note
                            for note in result["notes"]), result["notes"])

    def test_zip64_claim_above_the_ceiling_is_not_read(self):
        body = b"PK\x03\x04" + b"\x00" * 100
        record_at = len(body)
        claim = 5 * 1024 ** 3
        record = struct.pack("<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0,
                             1, 1, claim, 0)
        locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, record_at, 1)
        end = struct.pack("<4s4H2LH", b"PK\x05\x06", 0xFFFF, 0xFFFF, 0xFFFF,
                          0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0)
        self.put("claim64.zip", body + record + locator + end)
        result = _run_with_timeout(
            self, lambda: self.inspect("claim64.zip", mode="metadata"), 30)
        self.assertEqual(result["detected_type"], "application/zip")
        self.assertTrue(any(f"claims {claim} bytes" in note
                            for note in result["notes"]), result["notes"])

    def test_ceiling_boundary_in_both_directions(self):
        data = _ooxml("word/")
        directory_size = struct.unpack("<4s4H2LH", data[-22:])[5]
        self.put("report.docx", data)
        with mock.patch.object(fi, "ZIP_DIRECTORY_CEILING", directory_size):
            at = self.inspect("report.docx", mode="metadata")
        self.assertEqual(at["signature"], "ZIP (Office Open XML docx)")
        self.assertEqual(at["notes"], [])
        with mock.patch.object(fi, "ZIP_DIRECTORY_CEILING",
                               directory_size - 1):
            above = self.inspect("report.docx", mode="metadata")
        self.assertEqual(above["signature"], "ZIP")
        self.assertTrue(any("central directory claims" in note
                            for note in above["notes"]))

    def test_forged_directory_stays_zip(self):
        names = (b"[Content_Types].xml", b"word/document.xml")
        directory = b"".join(_central_entry(name, 0) for name in names)
        junk = _random_bytes(300, seed=9)
        data = (b"PK\x03\x04" + junk + directory
                + _zip_end(len(names), len(directory), 0))
        self.put("forged.docx", data)
        result = self.inspect("forged.docx", mode="metadata")
        self.assertEqual(result["detected_type"], "application/zip")
        self.assertEqual(result["signature"], "ZIP")

    def test_prefixed_and_commented_archives_still_refine(self):
        docx = _ooxml("word/")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.comment = b"made by a survey tool"
            archive.writestr("[Content_Types].xml", b"<Types/>")
            archive.writestr("ppt/presentation.xml", b"<p/>")
        cases = [
            ("prefixed", b"PK\x03\x04" + b"\x00" * 50 + docx, "docx"),
            ("comment", buffer.getvalue(), "pptx"),
        ]
        for label, data, short in cases:
            with self.subTest(label):
                self.put("archive.bin", data)
                result = self.inspect("archive.bin", mode="metadata")
                self.assertEqual(result["signature"],
                                 f"ZIP (Office Open XML {short})")

    def test_200000_entry_xlsx_refines(self):
        path = self.root / "wide.xlsx"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
            archive.writestr("[Content_Types].xml", b"<Types/>")
            for index in range(1, 200_000):
                archive.writestr(f"xl/worksheets/sheet{index}.xml", b"")
        with open(path, "rb") as handle:
            handle.seek(-200, os.SEEK_END)
            self.assertIn(b"PK\x06\x07", handle.read())
        result = _run_with_timeout(
            self, lambda: self.inspect("wide.xlsx", mode="metadata"), 120)
        self.assertEqual(
            result["detected_type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertEqual(result["notes"], [])


class LegacyDecodingTests(SurveyCase):
    """Defect 5: a code page text must not decode as CJK or as C1 controls.

    These tests run with chardet and charset_normalizer present and with
    the plausibility test and code pages from Codes/docreview/readability.py.
    """

    PROBE_SAMPLES = {
        "es_do": 'label define educ 1 "Ninguno" 2 "Primaria" 3 "Secundaria" '
                 '4 "Educación superior"\nlabel var p05 "Años cumplidos del '
                 'niño"\nlabel var p07 "¿Asiste a la escuela?"\n',
        "fr_do": 'label var q1 "Âge de la personne interrogée"\nlabel var q2 '
                 '"Français ou étranger"\nlabel var q3 "Niveau d\'éducation '
                 'atteint"\n',
        "pt_do": 'label var v1 "Situação no domicílio"\nlabel var v2 '
                 '"Condição de ocupação"\nlabel var v3 "Rendimento mensal em '
                 'reais"\n',
        "es_short": "Año\n",
        "de_quotes": "Die „Straße“ und das Mädchen, groß und schön.\n",
        "mixed": "naïve señor café “quoted” – dash\n",
        "tr_do": 'label var s1 "Çalışma durumu"\n',
    }

    def test_helpers_are_present_and_not_patched(self):
        import charset_normalizer  # noqa: F401 - the import is the check.
        # requirements.txt lists chardet. Without it, charset_normalizer
        # 3.3.2 answers cp1250 for "mixed", cp1006 for "naïve señor café",
        # and johab for "Образование: высшее", and each answer decodes. This
        # import names the cause of those failures.
        import chardet  # noqa: F401 - the import is the check.
        self.assertIsNotNone(fi._chardet_detect)
        self.assertIsNotNone(fi._charset_from_bytes)
        plausible, pages = fi._load_readability_checks()
        self.assertIsNotNone(plausible)
        self.assertEqual(plausible.__name__, "_is_plausible")
        self.assertEqual(Path(plausible.__code__.co_filename).name,
                         "readability.py")
        readability = sys.modules[plausible.__module__]
        self.assertEqual(pages, tuple(readability._CODE_PAGES))
        self.assertIn("cp1251", pages)

    def check(self, label: str, text: str, raw: bytes):
        with self.subTest(label):
            self.put("legacy.txt", raw)
            result = self.inspect("legacy.txt", mode="text")
            self.assertEqual(result["text"], text,
                             f"{label} decoded as {result['encoding']}")

    def test_probe_samples_decode_correctly(self):
        checked = 0
        for name, text in self.PROBE_SAMPLES.items():
            for codec in ("cp1252", "latin-1"):
                try:
                    raw = text.encode(codec)
                except UnicodeEncodeError:
                    continue  # The probe also skips a text the codec lacks.
                self.check(f"{name} in {codec}", text, raw)
                checked += 1
        self.assertEqual(checked, 10)

    def test_short_spanish_and_accented_words(self):
        self.check("Año", "Año\n", "Año\n".encode("cp1252"))
        self.check("naïve señor café", "naïve señor café",
                   "naïve señor café".encode("cp1252"))

    def test_cyrillic_and_thai_paragraphs(self):
        cyrillic = ("Обследование рабочей силы проводится ежеквартально. "
                    "Возраст респондента, пол и уровень образования "
                    "записаны в анкете.\n")
        thai = ("การสำรวจภาวะการทำงานของประชากร ดำเนินการทุกไตรมาส "
                "อายุ เพศ และระดับการศึกษาของผู้ตอบ\n")
        self.check("cp1251 paragraph", cyrillic, cyrillic.encode("cp1251"))
        self.check("cp874 paragraph", thai, thai.encode("cp874"))

    def test_a_wide_unicode_guess_is_never_used(self):
        raw = "Año\n".encode("cp1252")
        self.put("short.txt", raw)
        guesses = ["utf_16_be", "UTF-16", "utf-32-le"]
        # The code page step is off in this test, so the test proves only
        # that the wide guess is refused.
        for guess in guesses:
            with self.subTest(guess):
                fake = mock.Mock(return_value=[guess])
                with _no_readability(), mock.patch.object(
                        fi, "_detector_answers", fake):
                    result = self.inspect("short.txt", mode="text")
                fake.assert_called()
                self.assertEqual(result["text"], "Año\n")
                self.assertEqual(result["encoding"], "cp1252")
        # With chardet blocked, the real charset_normalizer gives a UTF-16
        # answer for these bytes, and the chain refuses it too.
        with _no_readability(), mock.patch.object(fi, "_chardet_detect",
                                                  None):
            answers = fi._detector_answers(raw)
            if not any(answer.lower().replace("-", "_").startswith("utf_16")
                       for answer in answers):
                self.skipTest("charset_normalizer gives no UTF-16 answer "
                              f"here. It gives {answers}.")
            result = self.inspect("short.txt", mode="text")
        self.assertEqual(result["text"], "Año\n")
        self.assertEqual(result["encoding"], "cp1252")

    def test_a_guess_with_c1_controls_is_not_used(self):
        raw = b"The label says \x93Employed\x94 for code 1.\n"
        self.put("quotes.txt", raw)
        # The code page step is off, so the result does not depend on
        # readability.py. The result shows that the final cp1252 step ran
        # after the refusal.
        with _no_readability(), _answers("latin-1"):
            result = self.inspect("quotes.txt", mode="text")
        self.assertEqual(result["encoding"], "cp1252")
        self.assertEqual(result["encoding_basis"], "strict_decode")
        self.assertIn("“Employed”", result["text"])

    def test_cut_multibyte_read_keeps_the_guessed_codec(self):
        text = ("劳动力调查每季度进行一次。受访者的年龄、性别和教育程度"
                "记录在问卷中。\n") * 40
        raw = text.encode("gbk")
        self.put("zh.txt", raw)
        # 1001 bytes ends inside a two-byte character.
        result = self.inspect("zh.txt", mode="text", max_bytes=1001)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["encoding_basis"], "heuristic")
        self.assertGreater(len(result["text"]), 400)
        self.assertTrue(text.startswith(result["text"]))


    # The re-attack defect A. chardet answers MacCyrillic for both texts,
    # and the old chain took that first answer.
    CYRILLIC_REGRESSIONS = (
        "Министерство труда и социальной защиты населения проводит ежегодное "
        "обследование рабочей силы. Вопросы касаются занятости, безработицы, "
        "доходов и образования членов домохозяйства.\n",
        "Образование: высшее\n",
    )

    def test_cyrillic_capitals_survive_the_real_detectors(self):
        for text in self.CYRILLIC_REGRESSIONS:
            with self.subTest(text[:12]):
                self.put("cyrillic.txt", text.encode("cp1251"))
                result = self.inspect("cyrillic.txt", mode="text")
                self.assertEqual(result["text"], text,
                                 f"decoded as {result['encoding']}")
                self.assertEqual(result["encoding"], "cp1251")
                self.assertEqual(result["encoding_basis"], "heuristic")

    def test_one_wrong_detector_answer_does_not_win(self):
        short, paragraph = (self.CYRILLIC_REGRESSIONS[1],
                            self.CYRILLIC_REGRESSIONS[0])
        thai = "การสำรวจภาวะการทำงานของประชากร ดำเนินการทุกไตรมาส\n"
        quotes = "The label says “Employed” for code 1.\n"
        # Each case is (label, text, code page, detector answers, codec).
        cases = [
            ("a Mac answer gives the Windows code page", short, "cp1251",
             ("MacCyrillic", "johab"), "cp1251"),
            ("a wide answer moves to the next answer", paragraph, "cp1251",
             ("UTF-16LE", "windows-1251"), "cp1251"),
            ("an answer that does not decode moves on", paragraph, "cp1251",
             ("ascii", "windows-1251"), "cp1251"),
            ("an unknown answer moves on", paragraph, "cp1251",
             ("no-such-codec", "windows-1251"), "cp1251"),
            ("a C1 answer moves on", quotes, "cp1252",
             ("ISO-8859-1", "windows-1252"), "cp1252"),
            ("no detector answer leads to the code pages in order", thai,
             "cp874", (), "cp874"),
        ]
        for label, text, code_page, answers, codec in cases:
            with self.subTest(label):
                self.put("chain.txt", text.encode(code_page))
                with _answers(*answers):
                    result = self.inspect("chain.txt", mode="text")
                self.assertEqual(result["text"], text,
                                 f"decoded as {result['encoding']}")
                self.assertEqual(result["encoding"], codec)
                self.assertEqual(result["encoding_basis"], "heuristic")
        # The re-attack defect F1. When the read has an accented Latin word
        # and the chain refuses every answer, the code pages are not tried.
        # The final cp1252 step reads the bytes. "Straße" also decodes
        # strictly in cp874, so a code page step would give a wrong letter.
        latin = "Straße weiblich\n"
        with self.subTest("refused answers skip the code pages for Latin"):
            self.put("chain.txt", latin.encode("cp1252"))
            with _answers("UTF-16", "mac-iceland"):
                result = self.inspect("chain.txt", mode="text")
            self.assertEqual(result["encoding"], "cp1252")
            self.assertEqual(result["encoding_basis"], "strict_decode")
            self.assertEqual(result["text"], latin)
        # Rule P of round four. The Thai read has no accented Latin word, so
        # the code pages follow the refused answers.
        with self.subTest("refused answers lead to the code pages for Thai"):
            self.put("chain.txt", thai.encode("cp874"))
            with _answers("UTF-16", "mac-iceland"):
                result = self.inspect("chain.txt", mode="text")
            self.assertEqual(result["encoding"], "cp874")
            self.assertEqual(result["encoding_basis"], "heuristic")
            self.assertEqual(result["text"], thai)

    def test_a_mac_code_page_is_never_used(self):
        self.put("short.txt", "Образование: высшее\n".encode("cp1251"))
        # A Mac answer with a Windows code page for its script gives that
        # code page. The mac-iceland answer has none and is skipped.
        cases = [("MacCyrillic", "cp1251"), ("MacRoman", "cp1252"),
                 ("macgreek", "cp1253"), ("mac_latin2", "cp1250"),
                 ("mac-turkish", "cp1254"), ("mac-iceland", None)]
        for answer, codec in cases:
            with self.subTest(answer):
                with _answers(answer):
                    result = self.inspect("short.txt", mode="text")
                self.assertFalse(result["encoding"].startswith("mac"),
                                 result["encoding"])
                if codec is not None:
                    self.assertEqual(result["encoding"], codec)

    # The re-attack defect F1. Each detector answer below is refused, and
    # the old chain then took the first code page that decoded the bytes.
    def test_strasse_reads_as_cp1252_with_the_real_detectors(self):
        raw = "Straße".encode("cp1252")
        self.put("word.txt", raw)
        answers = fi._detector_answers(raw)
        result = self.inspect("word.txt", mode="text")
        self.assertEqual(result["text"], "Straße",
                         f"decoded as {result['encoding']}. The detectors "
                         f"answered {answers}.")
        self.assertEqual(result["encoding"], "cp1252")

    def test_late_undefined_byte_keeps_the_spanish_accents(self):
        text = self.PROBE_SAMPLES["es_do"] * 600
        start = text.encode("cp1252")
        self.assertGreater(len(start), fi.HEURISTIC_SAMPLE_BYTES)
        # 0x81 is the byte that the task names. The other four bytes are
        # also undefined in cp1252, and the last item is a pasted UTF-8
        # fragment. Each one sits after the sample that the detectors see.
        tails = [bytes([value]) for value in (0x81, 0x8D, 0x8F, 0x90, 0x9D)]
        tails.append("ÍNDICE ÁREA".encode("utf-8"))
        for tail in tails:
            with self.subTest(tail=tail):
                raw = start + tail + b"\n"
                self.assertGreaterEqual(raw.index(tail),
                                        fi.HEURISTIC_SAMPLE_BYTES)
                self.put("late.do", raw)
                result = self.inspect("late.do", mode="text",
                                      max_bytes=1_048_576)
                self.assertFalse(result["truncated"])
                # The first line holds each word. A short head keeps the
                # failure message short.
                head = result["text"][:200]
                for word in ("Educación", "Años", "niño"):
                    self.assertTrue(word in head,
                                    f"{word!r} is not in {head!r}, decoded "
                                    f"as {result['encoding']}")
                self.assertEqual(result["encoding"], "latin-1")

    def test_short_word_without_chardet_reads_as_cp1252(self):
        # This is the state of Apple /usr/bin/python3, which has
        # charset_normalizer and no chardet. readability.py stays on.
        raw = "Año\n".encode("cp1252")
        self.put("short.txt", raw)
        with mock.patch.object(fi, "_chardet_detect", None):
            answers = fi._detector_answers(raw)
            result = self.inspect("short.txt", mode="text")
        self.assertEqual(result["text"], "Año\n",
                         f"decoded as {result['encoding']}. The detectors "
                         f"answered {answers}.")
        self.assertEqual(result["encoding"], "cp1252")

    def test_an_implausible_candidate_is_refused(self):
        # A vertical tab is not a control byte for the text test, but it
        # counts against _is_plausible, which allows less than 1 percent.
        text = "Возраст\x0b" * 8 + "\n"
        self.put("tabs.txt", text.encode("cp1251"))
        with _answers("windows-1251"), _no_readability():
            accepted = self.inspect("tabs.txt", mode="text")
        self.assertEqual(accepted["content_kind"], "text")
        self.assertEqual(accepted["encoding"], "cp1251")
        self.assertEqual(accepted["text"], text)
        with _answers("windows-1251"):
            refused = self.inspect("tabs.txt", mode="text")
        self.assertEqual(refused["encoding"], "cp1252")
        self.assertEqual(refused["encoding_basis"], "strict_decode")


class CodePagesAfterAnswersTests(SurveyCase):
    """Rule P of round four: the code pages can follow the detector answers.

    When a detector answers and the read has no accented Latin word, the
    code pages of readability.py follow the answers. Each regression names
    the round-four failure that it covers. The labels are invented samples.
    """

    NOTE = ("chardet is not installed, so this legacy encoding is a weaker "
            "guess.")
    THAI = ("เพศ", "อายุ", "ชาย", "หญิง", "จังหวัด", "การศึกษา",
            "สถานภาพสมรส", "อาชีพหลัก", "รายได้ต่อเดือน", "ในเขตเทศบาล")
    RUSSIAN = ("Пол", "Возраст", "Семейное положение", "Уровень образования",
               "Тип поселения", "Основное занятие", "Доход за месяц",
               "Городская местность", "Сельская местность",
               "Статус занятости", "Отношение к главе семьи", "Регион")
    CJK = "調査データ" * 16  # 80 characters and 240 UTF-8 bytes.

    def thai_do_file(self) -> bytes:
        # The ASCII head has 63,999 bytes and a line feed. The Thai line
        # goes past the default read, so the sample for the detectors ends
        # at that line feed and holds only ASCII.
        labels = " ".join(f'{number} "{self.THAI[number % len(self.THAI)]}"'
                          for number in range(1, 400))
        line = f"label define prov {labels}\n"
        raw = _ascii_head(64_000).encode("ascii") + line.encode("cp874")
        self.assertGreater(len(raw), fi.DEFAULT_MAX_BYTES)
        self.assertTrue(
            fi._heuristic_sample(raw[:fi.DEFAULT_MAX_BYTES], True).isascii())
        return raw

    def check_thai_do_file(self) -> None:
        raw = self.thai_do_file()
        self.put("labels.do", raw)
        result = self.inspect("labels.do", mode="text",
                              max_output_chars=200_000)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["bytes_inspected"], fi.DEFAULT_MAX_BYTES)
        self.assertEqual(result["encoding"], "cp874")
        self.assertEqual(result["encoding_basis"], "heuristic")
        self.assertFalse(result["output_truncated"])
        self.assertEqual(result["text"],
                         raw[:fi.DEFAULT_MAX_BYTES].decode("cp874"))

    def test_thai_do_file_after_a_long_ascii_head(self):
        # Round-four failure F-A. The detectors answer ascii for the
        # sample, and round three then read the Thai bytes as cp1252.
        self.check_thai_do_file()

    def test_thai_do_file_after_a_long_ascii_head_without_chardet(self):
        # Round-four failure F-A with chardet blocked.
        with mock.patch.object(fi, "_chardet_detect", None):
            self.check_thai_do_file()

    def test_short_thai_labels_with_a_utf16_answer_and_no_chardet(self):
        # Round-four failure F-B. Without chardet, charset_normalizer 3.3.2
        # and 3.4.7 answer utf_16_le or utf_16_be for these cp874 labels.
        # The chain refuses a UTF-16 answer, and round three then read the
        # bytes as cp1252. The run with the patched utf_16 answer covers an
        # installed version that gives another answer.
        for text in ("เพศ\n", "ชาย\n", 'label var v1 "การศึกษา"\n'):
            raw = text.encode("cp874")
            self.put("short.do", raw)
            with mock.patch.object(fi, "_chardet_detect", None):
                answers = fi._detector_answers(raw)
            runs = [("patched answer utf_16",
                     _charset_normalizer_answer("utf_16"))]
            if any(_is_utf16(answer) for answer in answers):
                runs.insert(0, (f"real answer {answers}",
                                contextlib.nullcontext()))
            for label, answer_patch in runs:
                with self.subTest(text=text, answer=label):
                    with mock.patch.object(fi, "_chardet_detect", None), \
                            answer_patch:
                        result = self.inspect("short.do", mode="text")
                    self.assertEqual(result["encoding"], "cp874")
                    self.assertEqual(result["encoding_basis"], "heuristic")
                    self.assertEqual(result["text"], text)

    def dct_file(self, labels) -> str:
        lines = ['infile dictionary using "lfs2019.dat" {']
        for number, label in enumerate(labels):
            lines.append(f'  _column({1 + 2 * number:4d})  byte  '
                         f'v{number:03d}  %2f  "{label}"')
        return "\n".join(lines) + "\n}\n"

    def test_russian_dct_with_a_utf8_part_and_a_mac_greek_answer(self):
        # Round-four failure F-C. The .dct file holds cp1251 labels and
        # then a pasted part in UTF-8. Without chardet, charset_normalizer
        # 3.3.2 and 3.4.7 answer mac_greek. The chain refuses the cp1253
        # reading that stands for that answer, and round three then gave
        # latin-1. The run with the patched answer covers an installed
        # version that gives another answer.
        legacy = self.dct_file(self.RUSSIAN)
        raw = (legacy.encode("cp1251")
               + self.dct_file(self.RUSSIAN[:3]).encode("utf-8"))
        self.put("lfs.dct", raw)
        with mock.patch.object(fi, "_chardet_detect", None):
            answers = fi._detector_answers(raw)
        runs = [("patched answer mac_greek",
                 _charset_normalizer_answer("mac_greek"))]
        if "mac_greek" in answers:
            runs.insert(0, (f"real answer {answers}",
                            contextlib.nullcontext()))
        for label, answer_patch in runs:
            with self.subTest(answer=label):
                with mock.patch.object(fi, "_chardet_detect", None), \
                        answer_patch:
                    result = self.inspect("lfs.dct", mode="text")
                self.assertEqual(result["encoding"], "cp1251")
                self.assertEqual(result["encoding_basis"], "heuristic")
                self.assertTrue(result["text"].startswith(legacy),
                                result["text"][:200])

    def test_german_words_after_a_64_kib_ascii_head_still_read_right(self):
        # A guard for rule P. The detectors see only the ASCII head, and
        # the chain refuses each answer. The read has an accented Latin
        # word, so the code pages stay off and the cp1252 step reads it.
        # "Straße" also decodes strictly in cp874.
        head = _ascii_head(65_536)
        self.assertEqual(len(head), fi.HEURISTIC_SAMPLE_BYTES)
        states = [("installed detectors", contextlib.nullcontext()),
                  ("without chardet",
                   mock.patch.object(fi, "_chardet_detect", None))]
        for state, detector_patch in states:
            for word in ("Straße\n", "Größe"):
                with self.subTest(state=state, word=word):
                    self.put("tail.do",
                             head.encode("ascii") + word.encode("cp1252"))
                    with detector_patch:
                        result = self.inspect(
                            "tail.do", mode="text",
                            max_bytes=fi.MAX_BYTES_CEILING,
                            max_output_chars=200_000)
                    self.assertFalse(result["truncated"])
                    self.assertEqual(result["encoding"], "cp1252")
                    self.assertEqual(result["text"], head + word)

    def test_no_chardet_note_only_without_chardet(self):
        text = "Образование: высшее\n"
        self.put("short.do", text.encode("cp1251"))
        self.put("utf8.do", text.encode("utf-8"))

        def fake_chardet(_sample):
            return {"encoding": "windows-1251", "confidence": 0.99}

        # The answer of charset_normalizer is fixed, so the basis does not
        # depend on the installed version.
        with self.subTest("without chardet"), \
                mock.patch.object(fi, "_chardet_detect", None), \
                _charset_normalizer_answer("windows-1251"):
            for mode in ("text", "auto"):
                result = self.inspect("short.do", mode=mode)
                self.assertEqual(result["encoding"], "cp1251")
                self.assertEqual(result["encoding_basis"], "heuristic")
                self.assertEqual(result["notes"].count(self.NOTE), 1)
        with self.subTest("with a chardet answer"), \
                mock.patch.object(fi, "_chardet_detect", fake_chardet):
            result = self.inspect("short.do", mode="text")
            self.assertEqual(result["encoding"], "cp1251")
            self.assertEqual(result["encoding_basis"], "heuristic")
            self.assertNotIn(self.NOTE, result["notes"])
        if fi._chardet_detect is not None:
            with self.subTest("with the installed chardet"):
                result = self.inspect("short.do", mode="text")
                self.assertEqual(result["encoding_basis"], "heuristic")
                self.assertNotIn(self.NOTE, result["notes"])
        # Without chardet, a result with another basis or with no encoding
        # field gets no note.
        with mock.patch.object(fi, "_chardet_detect", None):
            for rel, mode in (("utf8.do", "text"), ("short.do", "hex"),
                              ("short.do", "strings"),
                              ("short.do", "metadata")):
                with self.subTest(rel=rel, mode=mode):
                    result = self.inspect(rel, mode=mode)
                    if mode == "text":
                        self.assertEqual(result["encoding_basis"],
                                         "strict_decode")
                    else:
                        self.assertNotIn("encoding_basis", result)
                    self.assertNotIn(self.NOTE, result["notes"])

    @unittest.skipUnless(fi._HAS_DIR_FD,
                         "The test builds the path with dir_fd.")
    def test_no_chardet_note_stays_in_the_output_bound(self):
        # A path longer than the envelope, the floor note, the cut note, and
        # the chardet note all count against the smallest output bound.
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        folder = os.open(self.root, flags)
        depth = 14
        try:
            for _ in range(depth):
                os.mkdir(self.CJK, dir_fd=folder)
                child = os.open(self.CJK, flags, dir_fd=folder)
                os.close(folder)
                folder = child
            descriptor = os.open("labels.do", os.O_WRONLY | os.O_CREAT,
                                 0o644, dir_fd=folder)
            try:
                os.write(descriptor, self.thai_do_file())
            finally:
                os.close(descriptor)
        finally:
            os.close(folder)
        rel = "/".join([self.CJK] * depth + ["labels.do"])
        self.assertGreater(len(json.dumps(rel)), fi.OUTPUT_ENVELOPE_CHARS)
        limit = fi.MIN_OUTPUT_CHARS + fi.OUTPUT_ENVELOPE_CHARS
        with mock.patch.object(fi, "_chardet_detect", None):
            result = self.inspect(rel, mode="text", max_output_chars=0)
        self.assertLessEqual(len(json.dumps(result)), limit)
        self.assertEqual(result["encoding"], "cp874")
        self.assertTrue(result["output_truncated"])
        self.assertIn(self.NOTE, result["notes"])
        self.assertTrue(any("which is the floor" in note
                            for note in result["notes"]))
        self.assertGreater(len(result["text"]), 0)


    def symbol_file(self, label: str, utf8_line: bool = False) -> bytes:
        # An ASCII head longer than the detector sample, then 12 label lines
        # in cp1252. The only non-ASCII bytes are Latin symbols next to
        # digits or spaces, so the read has no _LATIN_ACCENT match. The
        # labels are invented.
        lines = "".join(f'label define v{number} 1 "{label}" 2 "none"\n'
                        for number in range(12))
        raw = _ascii_head(66_000).encode("ascii") + lines.encode("cp1252")
        if utf8_line:
            raw += 'label define cost 1 "€"\n'.encode("utf-8")
        self.assertTrue(fi._heuristic_sample(raw, False).isascii())
        return raw

    def test_symbol_labels_after_a_long_ascii_head_read_as_cp1252(self):
        # Round-five failure. Rule P tried the code pages after the refused
        # ascii answers, and cp874 read "0-10°" as "0-10ฐ". A Latin symbol is
        # a run of one byte, so the code pages must not follow the answers.
        for label in ("0-10°", "£5", "1º", "© 2020", "1½"):
            with self.subTest(label=label):
                raw = self.symbol_file(label)
                self.put("symbols.do", raw)
                result = self.inspect("symbols.do", mode="text",
                                      max_bytes=1_048_576,
                                      max_output_chars=200_000)
                self.assertEqual(result["encoding"], "cp1252")
                self.assertEqual(result["text"], raw.decode("cp1252"))

    def test_a_pasted_utf8_symbol_does_not_move_the_labels(self):
        # One pasted UTF-8 euro sign is a run of three bytes. The 24 degree
        # signs still hold most of the non-ASCII bytes, so the read stays
        # cp1252 and the labels stay right.
        raw = self.symbol_file("0-10°", utf8_line=True)
        self.put("symbols.do", raw)
        result = self.inspect("symbols.do", mode="text",
                              max_bytes=1_048_576, max_output_chars=200_000)
        self.assertEqual(result["encoding"], "cp1252")
        self.assertIn('"0-10°"', result["text"])

    def test_a_lone_accent_without_chardet_reads_as_cp1252(self):
        # Rule P read "é" alone on a line as cp874 without chardet. One byte
        # is not a long run, so the code pages do not follow the answers.
        self.put("short.txt", "é\n".encode("cp1252"))
        with mock.patch.object(fi, "_chardet_detect", None):
            result = self.inspect("short.txt", mode="text")
        self.assertEqual(result["encoding"], "cp1252")
        self.assertEqual(result["text"], "é\n")

class OutputEnvelopeTests(SurveyCase):
    """Defect 6: long non-ASCII paths and a floor on max_output_chars."""

    CJK = "調査データ" * 16  # 80 characters and 240 UTF-8 bytes.

    def limit(self, max_output_chars: int) -> int:
        return (max(max_output_chars, fi.MIN_OUTPUT_CHARS)
                + fi.OUTPUT_ENVELOPE_CHARS)

    def test_probe_shape_long_path_stays_in_bound(self):
        parts = [self.CJK, self.CJK, self.CJK, "x" * 40 + ".dat"]
        rel = "/".join(parts)
        try:
            self.put(rel, _random_bytes(200_000))
            self.symlink_or_skip(self.root / (self.CJK + ".lnk"),
                                 self.root.joinpath(*parts))
        except OSError as exc:
            self.skipTest(f"This platform cannot hold the long path: {exc}")
        for target in (rel, self.CJK + ".lnk"):
            for chars in (0, 100, 16_000):
                for mode in ("auto", "metadata"):
                    with self.subTest(target=target[-8:], chars=chars,
                                      mode=mode):
                        result = self.inspect(target, mode=mode,
                                              max_output_chars=chars)
                        self.assertLessEqual(len(json.dumps(result)),
                                             self.limit(chars))
                        floor_noted = any("which is the floor" in note
                                          for note in result["notes"])
                        self.assertEqual(floor_noted,
                                         chars < fi.MIN_OUTPUT_CHARS)

    def test_floor_applies_only_below_it(self):
        self.put("random.bin", _random_bytes(MIB))
        for chars in (fi.MIN_OUTPUT_CHARS - 1, fi.MIN_OUTPUT_CHARS):
            with self.subTest(chars=chars):
                result = self.inspect("random.bin", max_output_chars=chars)
                self.assertLessEqual(len(json.dumps(result)),
                                     self.limit(chars))
                noted = any(f"The tool used {fi.MIN_OUTPUT_CHARS}, which is "
                            "the floor." in note for note in result["notes"])
                self.assertEqual(noted, chars < fi.MIN_OUTPUT_CHARS)

    def make_deep_file(self, depth: int) -> str:
        """Build a path longer than PATH_MAX with dir_fd calls."""
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        folder = os.open(self.root, flags)
        try:
            for _ in range(depth):
                os.mkdir(self.CJK, dir_fd=folder)
                child = os.open(self.CJK, flags, dir_fd=folder)
                os.close(folder)
                folder = child
            descriptor = os.open("deep.txt", os.O_WRONLY | os.O_CREAT, 0o644,
                                 dir_fd=folder)
            try:
                os.write(descriptor, b"deep content\n")
            finally:
                os.close(descriptor)
        finally:
            os.close(folder)
        return "/".join([self.CJK] * depth + ["deep.txt"])

    @unittest.skipUnless(fi._HAS_DIR_FD, "The test builds the path with dir_fd.")
    def test_path_longer_than_the_envelope_is_shortened(self):
        rel = self.make_deep_file(14)
        self.assertGreater(len(json.dumps(rel)), fi.OUTPUT_ENVELOPE_CHARS)

        result = self.inspect(rel)
        self.assertLessEqual(len(json.dumps(result)), self.limit(16_000))
        self.assertEqual(result["text"], "deep content\n")
        self.assertEqual(result["path_full"], rel)
        self.assertLessEqual(len(json.dumps(result["path"])),
                             fi.OUTPUT_ENVELOPE_CHARS // 2)
        self.assertIn("\u2026", result["path"])
        self.assertTrue(result["path"].endswith("deep.txt"))

        small = self.inspect(rel, max_output_chars=0)
        self.assertLessEqual(len(json.dumps(small)), self.limit(0))
        if "path_full" in small:
            self.assertEqual(small["path_full"], rel)
        else:
            self.assertTrue(any(note.startswith(f"The full path has {len(rel)}")
                                for note in small["notes"]), small["notes"])

        self.symlink_or_skip(self.root / "alias", Path(self.CJK),
                             is_dir=True)
        through = "alias/" + rel.split("/", 1)[1]
        linked = self.inspect(through)
        self.assertLessEqual(len(json.dumps(linked)), self.limit(16_000))
        self.assertTrue(linked["is_symlink"])
        self.assertEqual(linked["link_target_full"], rel)
        self.assertEqual(linked["path_full"], through)

    def test_short_path_is_not_shortened(self):
        rel = "/".join([self.CJK, "file.txt"])
        self.put(rel, b"x\n")
        result = self.inspect(rel, max_output_chars=0)
        self.assertEqual(result["path"], rel)
        self.assertNotIn("path_full", result)


# Regression tests for defects B and C that a re-attack on this module found.
# Defect A has its tests in LegacyDecodingTests.

@unittest.skipUnless(fi._HAS_DIR_FD, "The test needs the POSIX walk.")
@unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0,
                 "The root user ignores folder modes.")
class SearchOnlyFolderTests(SurveyCase):
    """Defect B: a folder that gives search permission and no read permission.

    Mode 0311 lets a user open a file below the folder but not list the
    folder. The walk must still read the file, and a folder without search
    permission must still stop it.
    """

    def set_mode(self, folder: Path, mode: int) -> None:
        # The cleanup runs before the temporary folder is removed.
        self.addCleanup(os.chmod, folder, 0o755)
        os.chmod(folder, mode)

    def test_search_only_folder_on_the_path_reads(self):
        self.put("Data/real.txt", b"inside\n")
        self.put("Data/xonly/Stata/f.txt", b"inside x-only\n")
        xonly = self.root / "Data" / "xonly"
        self.symlink_or_skip(xonly / "up.txt", Path("..") / "real.txt")
        self.set_mode(xonly, 0o311)
        with self.assertRaises(PermissionError):
            os.listdir(xonly)  # The fixture really hides the folder list.
        result = self.inspect("Data/xonly/Stata/f.txt")
        self.assertEqual(result["text"], "inside x-only\n")
        through = self.inspect("Data/xonly/up.txt")
        self.assertEqual(through["text"], "inside\n")
        self.assertEqual(through["link_target"], "Data/real.txt")

    def test_search_only_root_reads(self):
        self.put("Data/real.txt", b"inside\n")
        self.set_mode(self.root, 0o311)
        self.assertEqual(self.inspect("Data/real.txt")["text"], "inside\n")

    def test_folder_without_search_permission_is_refused(self):
        for mode in (0o644, 0o000):
            with self.subTest(mode=oct(mode)):
                folder = self.root / f"closed{mode:o}"
                self.put(f"{folder.name}/f.txt", b"hidden\n")
                self.set_mode(folder, mode)
                with self.assertRaisesRegex(InspectError,
                                            "cannot be opened"):
                    self.inspect(f"{folder.name}/f.txt")

    def test_folder_flags_ask_for_search_permission_only(self):
        expected = (getattr(os, "O_PATH", 0) or getattr(os, "O_SEARCH", 0)
                    or (0x40000000 if sys.platform == "darwin" else 0))
        if not expected:
            self.skipTest("This platform has no search-only open flag.")
        self.assertEqual(fi._SEARCH_ONLY, expected)
        for flags in (fi._DIR_FLAGS, fi._ANCHOR_FLAGS):
            self.assertEqual(flags & expected, expected)
            self.assertTrue(flags & os.O_DIRECTORY)
            self.assertTrue(flags & getattr(os, "O_CLOEXEC", 0)
                            or not hasattr(os, "O_CLOEXEC"))
        self.assertTrue(fi._DIR_FLAGS & os.O_NOFOLLOW)

    def test_a_kernel_without_the_search_flag_still_reads(self):
        if not fi._SEARCH_ONLY:
            self.skipTest("This platform has no search-only open flag.")
        self.put("Data/Stata/f.txt", b"inside\n")
        real_open = os.open
        calls: list[int] = []
        # Apple Python 3.9 defines O_SEARCH as O_EXEC with O_DIRECTORY. The
        # kernel refuses only the bits that are not O_DIRECTORY.
        search_bits = fi._SEARCH_ONLY & ~os.O_DIRECTORY

        def old_kernel_open(path, flags, mode=0o777, *, dir_fd=None):
            calls.append(flags)
            if flags & search_bits:
                raise OSError(errno.EINVAL, "Invalid argument")
            return real_open(path, flags, mode, dir_fd=dir_fd)

        with mock.patch.object(os, "open", old_kernel_open):
            result = self.inspect("Data/Stata/f.txt")
        self.assertEqual(result["text"], "inside\n")
        refused = [flags for flags in calls if flags & search_bits]
        # The root, Data, and Stata each get a refused open and a retry.
        self.assertEqual(len(refused), 3, calls)
        retries = [flags for flags in calls
                   if flags & os.O_DIRECTORY and not flags & search_bits]
        self.assertEqual(len(retries), 3, calls)
        self.assertEqual(sum(1 for flags in retries
                             if flags & os.O_NOFOLLOW), 2, calls)


@unittest.skipUnless(fi._HAS_DIR_FD, "The test needs the POSIX walk.")
class SearchFlagRetryTests(SurveyCase):
    """Defect F2: the EINVAL retry must keep O_DIRECTORY.

    Apple Python 3.9 exports O_SEARCH as O_EXEC with O_DIRECTORY. The old
    retry took away the whole flag and so also O_DIRECTORY. A FIFO as a
    folder component then blocked the open. These tests give the module
    that O_SEARCH value and a kernel that refuses O_EXEC on every build.
    """

    O_EXEC = 0x40000000
    FAKE_SEARCH = O_EXEC | getattr(os, "O_DIRECTORY", 0)

    def fake_search_flag(self):
        # The folder flags are built at import, so they get the fake value
        # too. On macOS the values do not change. On Linux they replace
        # O_PATH, which this simulated kernel does not refuse.
        cloexec = getattr(os, "O_CLOEXEC", 0)
        return mock.patch.multiple(
            fi, _SEARCH_ONLY=self.FAKE_SEARCH,
            _DIR_FLAGS=(self.FAKE_SEARCH | os.O_DIRECTORY | os.O_NOFOLLOW
                        | cloexec),
            _ANCHOR_FLAGS=self.FAKE_SEARCH | os.O_DIRECTORY | cloexec)

    def kernel_without_exec(self, calls: list):
        real_open = os.open

        def old_kernel_open(path, flags, mode=0o777, *, dir_fd=None):
            refused = bool(flags & self.O_EXEC)
            calls.append((os.fspath(path), flags, refused))
            if refused:
                raise OSError(errno.EINVAL, "Invalid argument")
            return real_open(path, flags, mode, dir_fd=dir_fd)

        return mock.patch.object(os, "open", old_kernel_open)

    def check_retries(self, calls: list) -> list:
        """Check that each refused open has a retry that keeps its flags."""
        refused = [index for index, call in enumerate(calls) if call[2]]
        for index in refused:
            path, flags, _ = calls[index]
            retry_path, retry, retry_refused = calls[index + 1]
            with self.subTest(path=path):
                self.assertEqual(retry_path, path)
                self.assertFalse(retry_refused)
                self.assertTrue(retry & os.O_DIRECTORY, hex(retry))
                self.assertEqual(retry & os.O_NOFOLLOW,
                                 flags & os.O_NOFOLLOW)
                cloexec = getattr(os, "O_CLOEXEC", 0)
                self.assertEqual(retry & cloexec, flags & cloexec)
                self.assertEqual(retry, (flags & ~self.O_EXEC) | os.O_RDONLY)
        return refused

    def test_every_retry_keeps_the_folder_flags(self):
        self.put("Data/Stata/f.txt", b"inside\n")
        calls: list = []
        with self.fake_search_flag(), self.kernel_without_exec(calls):
            result = self.inspect("Data/Stata/f.txt")
        self.assertEqual(result["text"], "inside\n")
        refused = self.check_retries(calls)
        # The root, Data, and Stata each get a refused open and a retry.
        self.assertEqual(len(refused), 3, calls)
        self.assertEqual(sum(1 for index in refused
                             if calls[index + 1][1] & os.O_NOFOLLOW), 2)

    def test_fifo_folder_component_is_refused_after_a_retry(self):
        fifo = self.root / "Data" / "pipe"
        fifo.parent.mkdir()
        try:
            os.mkfifo(fifo)
        except OSError as exc:
            self.skipTest(f"This file system cannot hold a FIFO: {exc}")
        real_open = os.open
        calls: list = []

        def inspect_pipe() -> str:
            with self.assertRaises(InspectError) as caught:
                self.inspect("Data/pipe/f.txt")
            return str(caught.exception)

        def unblock():
            # A writer lets a blocked open of the read end return.
            try:
                os.close(real_open(fifo, os.O_WRONLY | os.O_NONBLOCK))
            except OSError:
                pass

        with self.fake_search_flag(), self.kernel_without_exec(calls):
            message = _run_with_timeout(self, inspect_pipe, 5,
                                        on_timeout=unblock)
        self.assertIn("cannot be opened for reading", message)
        self.check_retries(calls)
        self.assertIn(("pipe", True),
                      [(path, refused) for path, _, refused in calls])


def _local_entry(name: bytes) -> bytes:
    return struct.pack("<4s2B4HL2L2H", b"PK\x03\x04", 20, 0, 0, 0, 0, 0, 0,
                       0, 0, len(name), 0) + name


class LocalHeaderNameTests(SurveyCase):
    """Defect C: the local header must name [Content_Types].xml.

    A forged directory can point at offset 0, where every ZIP file has the
    local header signature, or at a signature planted in junk bytes. The
    forges must stay a plain ZIP, and real archives must still refine.
    """

    def forge(self, head: bytes, content_types_at: int) -> bytes:
        directory = (_central_entry(b"[Content_Types].xml", content_types_at)
                     + _central_entry(b"word/document.xml", 0))
        return head + directory + _zip_end(2, len(directory), len(head))

    def test_forged_directories_stay_zip(self):
        junk = bytearray(_random_bytes(300, seed=11))
        planted = bytes(junk[:96]) + b"PK\x03\x04" + bytes(junk[100:])
        other_name = _local_entry(b"word/document.xml") + bytes(junk)
        same_length = _local_entry(b"[Content_Types].xmX") + bytes(junk)
        cases = [
            ("member offset 0 with a correct directory offset",
             self.forge(b"PK\x03\x04" + bytes(junk), 0)),
            ("signature planted in junk",
             self.forge(b"PK\x03\x04" + planted, 100)),
            ("local header of another member", self.forge(other_name, 0)),
            ("local name of the same length", self.forge(same_length, 0)),
        ]
        for label, data in cases:
            with self.subTest(label):
                self.put("forged.docx", data)
                result = self.inspect("forged.docx", mode="metadata")
                self.assertEqual(result["detected_type"], "application/zip")
                self.assertEqual(result["signature"], "ZIP")

    def test_real_archives_with_content_types_later_refine(self):
        cases = [("word/", "docx"), ("xl/", "xlsx")]
        for prefix, short in cases:
            with self.subTest(short):
                buffer = io.BytesIO()
                with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                    zf.writestr("_rels/.rels", b"<Relationships/>")
                    zf.writestr(f"{prefix}main.xml", b"<main/>" * 500)
                    zf.writestr("[Content_Types].xml", b"<Types/>")
                self.put(f"small.{short}", buffer.getvalue())
                result = self.inspect(f"small.{short}", mode="metadata")
                self.assertEqual(result["signature"],
                                 f"ZIP (Office Open XML {short})")

    def test_zip64_archive_with_content_types_last_refines(self):
        path = self.root / "many.xlsx"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
            for index in range(70_000):
                archive.writestr(f"xl/worksheets/sheet{index}.xml", b"")
            archive.writestr("[Content_Types].xml", b"<Types/>")
        with open(path, "rb") as handle:
            handle.seek(-200, os.SEEK_END)
            self.assertIn(b"PK\x06\x07", handle.read())
        result = _run_with_timeout(
            self, lambda: self.inspect("many.xlsx", mode="metadata"), 120)
        self.assertEqual(result["signature"], "ZIP (Office Open XML xlsx)")
        self.assertEqual(result["notes"], [])


if __name__ == "__main__":
    unittest.main()
