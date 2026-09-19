"""Tests for doc_readers, the engine that reads located text for the doc check.

The tests build every fixture inside a temporary folder. The one exception is
the .xls test, which reuses the .xls fixture that the varprofile tests keep.
Each family is tested in two directions: a good file gives its text with
locations, and a bad file gives the right status and does not raise.
"""
from __future__ import annotations

import contextlib
import json
import os
import random
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.sax.saxutils import escape

import _support  # noqa: F401  (puts the module dir on sys.path)

import doc_readers
from doc_readers import (
    EMPTY_BYTES_REASON,
    ENTITY_REASON,
    LEGACY_OFFICE_REASON,
    LEGACY_WORKBOOK_REASON,
    NO_TEXT_REASON,
    OCR_IMAGE_EXTENSIONS,
    STATUSES,
    SUPPORTED_EXTENSIONS,
    Extraction,
    Unit,
    extract,
    render,
)

OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
XLS_FIXTURE = (_support.MODULE_DIR.parent / "varprofile" / "tests" / "fixtures"
               / "layout_sample.xls")

A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
NOTES_REL = ("http://schemas.openxmlformats.org/officeDocument/2006/"
             "relationships/notesSlide")
ODF_OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
ODF_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
ODF_MANIFEST = "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"


class ReaderTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def write(self, name: str, data: bytes | str, encoding: str = "utf-8") -> Path:
        path = self.dir / name
        if isinstance(data, str):
            data = data.encode(encoding)
        path.write_bytes(data)
        return path

    def assertStatus(self, result: Extraction, status: str, reason: str | None = None):
        self.assertIsInstance(result, Extraction)
        self.assertEqual(result.status, status, f"{result.reason} / {result.notes}")
        if reason is not None:
            self.assertEqual(result.reason, reason)

    @staticmethod
    def pairs(result: Extraction) -> list[tuple[str, str]]:
        return [(unit.location, unit.text) for unit in result.units]

    @staticmethod
    def all_text(result: Extraction) -> str:
        return "\n".join(unit.text for unit in result.units)


def write_zip(path: Path, members: dict[str, bytes | str]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            if isinstance(data, str):
                data = data.encode("utf-8")
            archive.writestr(name, data)
    return path


def inflate_declared_sizes(path: Path, declared: int = 0xFFFFFFF0) -> None:
    """Write a huge uncompressed size into every central directory entry.

    The members stay small on disk, but the zip directory now says that each
    one expands to about 4 GB. A reader that trusts nothing but the bytes it
    decompresses would not notice before it read them.
    """
    data = bytearray(path.read_bytes())
    position = data.find(b"PK\x01\x02")
    while position != -1:
        struct.pack_into("<I", data, position + 24, declared)
        position = data.find(b"PK\x01\x02", position + 4)
    path.write_bytes(bytes(data))


# ---------------------------------------------------------------------------
# fixture builders
# ---------------------------------------------------------------------------


def pptx_slide(paragraphs: list[str]) -> str:
    body = "".join(
        f"<a:p><a:r><a:rPr lang=\"en-US\"/><a:t>{escape(text)}</a:t></a:r></a:p>"
        for text in paragraphs
    ) or "<a:p/>"
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sld xmlns:a="{A_NS}" xmlns:p="{P_NS}"><p:cSld><p:spTree>'
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title 1"/><p:cNvSpPr/>'
        '<p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>'
        f'<p:txBody><a:bodyPr/>{body}</p:txBody></p:sp>'
        '</p:spTree></p:cSld></p:sld>'
    )


def pptx_notes(text: str, slide_number: int) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:notes xmlns:a="{A_NS}" xmlns:p="{P_NS}"><p:cSld><p:spTree>'
        '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image"/><p:cNvSpPr/>'
        '<p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr></p:sp>'
        '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Notes"/><p:cNvSpPr/>'
        '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
        f'<p:txBody><a:bodyPr/><a:p><a:r><a:t>{escape(text)}</a:t></a:r></a:p></p:txBody></p:sp>'
        '<p:sp><p:nvSpPr><p:cNvPr id="4" name="Slide Number"/><p:cNvSpPr/>'
        '<p:nvPr><p:ph type="sldNum" idx="5"/></p:nvPr></p:nvSpPr>'
        '<p:txBody><a:bodyPr/><a:p><a:fld id="{1}" type="slidenum">'
        f'<a:t>{slide_number}</a:t></a:fld></a:p></p:txBody></p:sp>'
        '</p:spTree></p:cSld></p:notes>'
    )


SLIDE_REL = ("http://schemas.openxmlformats.org/officeDocument/2006/"
             "relationships/slide")
OFFICE_DOCUMENT_REL = ("http://schemas.openxmlformats.org/officeDocument/2006/"
                       "relationships/officeDocument")
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def build_pptx(path: Path, slides: dict[int, str],
               notes: dict[int, tuple[int, str]] | None = None,
               order: list[int] | None = None,
               extra: dict[str, bytes | str] | None = None) -> Path:
    """slides maps a slide file number to its XML. notes maps a notes file
    number to (the slide number it belongs to, its XML). order lists the
    slide file numbers in p:sldIdLst, in presentation order, and it lists
    every slide in ascending number by default. extra adds or replaces
    members."""
    order = sorted(slides) if order is None else order
    slide_ids = "".join(
        f'<p:sldId id="{256 + index}" r:id="rIdSlide{number}"/>'
        for index, number in enumerate(order)
    )
    slide_rels = "".join(
        f'<Relationship Id="rIdSlide{number}" Type="{SLIDE_REL}" '
        f'Target="slides/slide{number}.xml"/>'
        for number in slides
    )
    members: dict[str, bytes | str] = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8"?><Types '
            'xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>'
        ),
        "_rels/.rels": (
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{REL_NS}">'
            f'<Relationship Id="rId1" Type="{OFFICE_DOCUMENT_REL}" '
            'Target="ppt/presentation.xml"/></Relationships>'
        ),
        "ppt/presentation.xml": (
            f'<?xml version="1.0" encoding="UTF-8"?><p:presentation xmlns:p="{P_NS}" '
            f'xmlns:r="{R_NS}"><p:sldIdLst>{slide_ids}</p:sldIdLst></p:presentation>'
        ),
        "ppt/_rels/presentation.xml.rels": (
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{REL_NS}">'
            f'{slide_rels}</Relationships>'
        ),
    }
    for number, xml in slides.items():
        members[f"ppt/slides/slide{number}.xml"] = xml
    for notes_number, (slide_number, xml) in (notes or {}).items():
        members[f"ppt/notesSlides/notesSlide{notes_number}.xml"] = xml
        members[f"ppt/slides/_rels/slide{slide_number}.xml.rels"] = (
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{REL_NS}">'
            f'<Relationship Id="rId2" Type="{NOTES_REL}" '
            f'Target="../notesSlides/notesSlide{notes_number}.xml"/></Relationships>'
        )
    members.update(extra or {})
    return write_zip(path, members)


def odt_content(paragraphs: list[str]) -> str:
    body = "".join(f"<text:p>{text}</text:p>" for text in paragraphs)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<office:document-content xmlns:office="{ODF_OFFICE}" xmlns:text="{ODF_TEXT}" '
        'office:version="1.2"><office:body><office:text>'
        f'{body}</office:text></office:body></office:document-content>'
    )


def odt_manifest(encrypted: bool) -> str:
    encryption = (
        '<manifest:encryption-data manifest:checksum-type="SHA1/1K" '
        'manifest:checksum="abc="><manifest:algorithm '
        'manifest:algorithm-name="Blowfish CFB" manifest:initialisation-vector="xyz="/>'
        '</manifest:encryption-data>'
    ) if encrypted else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<manifest:manifest xmlns:manifest="{ODF_MANIFEST}" manifest:version="1.2">'
        '<manifest:file-entry manifest:full-path="/" '
        'manifest:media-type="application/vnd.oasis.opendocument.text"/>'
        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml">'
        f'{encryption}</manifest:file-entry></manifest:manifest>'
    )


def build_odt(path: Path, content: bytes | str, encrypted: bool = False) -> Path:
    return write_zip(path, {
        "mimetype": "application/vnd.oasis.opendocument.text",
        "META-INF/manifest.xml": odt_manifest(encrypted),
        "content.xml": content,
    })


def build_xlsx(path: Path, sheets: dict[str, dict[str, object]]) -> Path:
    import openpyxl

    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    for title, cells in sheets.items():
        sheet = workbook.create_sheet(title)
        for ref, value in cells.items():
            sheet[ref] = value
    workbook.save(path)
    return path


# ---------------------------------------------------------------------------
# xml
# ---------------------------------------------------------------------------


DDI_CODEBOOK = """<?xml version="1.0" encoding="UTF-8"?>
<codeBook xmlns="ddi:codebook:2_5" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
          xsi:schemaLocation="ddi:codebook:2_5 codebook.xsd" version="2.5" ID="GEO_2024_LFS">
  <stdyDscr><citation><titlStmt><titl>Labour Force Survey 2024</titl></titlStmt></citation></stdyDscr>
  <dataDscr>
    <var ID="V1" name="age" files="F1" intrvl="contin">
      <labl>Age of the respondent</labl>
    </var>
    <var ID="V2" name="sex" files="F1" intrvl="discrete">
      <labl>Sex of the respondent</labl>
      <catgry><catValu>1</catValu><labl>Male</labl></catgry>
      <catgry missing="Y"><catValu>2</catValu><labl>Female</labl></catgry>
    </var>
  </dataDscr>
</codeBook>
"""


class TestXml(ReaderTestCase):
    def test_ddi_codebook_keeps_paths(self):
        result = extract(self.write("codebook.xml", DDI_CODEBOOK))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(result.family, "xml")
        pairs = self.pairs(result)
        age = "/codeBook/dataDscr/var[@name='age']"
        sex = "/codeBook/dataDscr/var[@name='sex']"
        for expected in [
            ("/codeBook/@ID", "GEO_2024_LFS"),
            ("/codeBook/stdyDscr/citation/titlStmt/titl", "Labour Force Survey 2024"),
            (f"{age}/@name", "age"),
            (f"{age}/@ID", "V1"),
            (f"{age}/@intrvl", "contin"),
            (f"{age}/labl", "Age of the respondent"),
            (f"{sex}/@name", "sex"),
            (f"{sex}/labl", "Sex of the respondent"),
            (f"{sex}/catgry[1]/catValu", "1"),
            (f"{sex}/catgry[1]/labl", "Male"),
            (f"{sex}/catgry[2]/@missing", "Y"),
            (f"{sex}/catgry[2]/labl", "Female"),
        ]:
            self.assertIn(expected, pairs)
        # The units come in document order.
        locations = [location for location, _ in pairs]
        self.assertLess(locations.index(f"{age}/labl"), locations.index(f"{sex}/labl"))
        self.assertLess(locations.index(f"{sex}/catgry[1]/labl"),
                        locations.index(f"{sex}/catgry[2]/labl"))
        # Namespaces are stripped, and an attribute outside the rule is not a unit.
        self.assertFalse(any("ddi:codebook" in location for location in locations))
        self.assertNotIn(("/codeBook/@version", "2.5"), pairs)

    def test_entity_declarations_are_refused_fast(self):
        laughs = "".join(
            f'<!ENTITY lol{i} "{("&lol%d;" % (i - 1)) * 10}">' for i in range(1, 10)
        )
        bomb = ('<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol0 "lol">'
                f'{laughs}]><lolz>&lol9;</lolz>')
        external = ('<?xml version="1.0"?><!DOCTYPE a [<!ENTITY xxe SYSTEM '
                    '"file:///etc/passwd">]><a>&xxe;</a>')
        parameter = ('<?xml version="1.0"?><!DOCTYPE a [<!ENTITY % p "x">]>'
                     '<a>text</a>')
        for name, text in (("bomb.xml", bomb), ("external.xml", external),
                           ("parameter.xml", parameter)):
            started = time.monotonic()
            result = extract(self.write(name, text))
            self.assertLess(time.monotonic() - started, 1.0, name)
            self.assertStatus(result, "corrupted", ENTITY_REASON)
            self.assertEqual(result.units, [])

    def test_doctype_without_entities_still_reads(self):
        text = ('<?xml version="1.0"?><!DOCTYPE codeBook SYSTEM "codebook.dtd">'
                '<codeBook><titl>Survey</titl></codeBook>')
        result = extract(self.write("dtd.xml", text))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), [("/codeBook/titl", "Survey")])

    def test_malformed_xml_is_corrupted(self):
        result = extract(self.write("broken.xml", "<codeBook><var></codeBook>"))
        self.assertStatus(result, "corrupted")
        self.assertTrue(result.reason.startswith("the XML does not parse"), result.reason)

    def test_mismatched_encoding_decodes_through_readability(self):
        raw = '<?xml version="1.0" encoding="UTF-8"?><a><b>Año de la encuesta</b></a>'
        result = extract(self.write("cp1252.xml", raw.encode("cp1252")))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), [("/a/b", "Año de la encuesta")])
        self.assertTrue(any("decoder" in note for note in result.notes))

    def test_mixed_content_tail_is_located_at_the_parent(self):
        result = extract(self.write("mixed.xml", "<txt>Before <emph>middle</emph> after</txt>"))
        self.assertEqual(self.pairs(result), [
            ("/txt", "Before"), ("/txt/emph", "middle"), ("/txt", "after"),
        ])

    def test_file_above_the_byte_limit_is_refused_before_parsing(self):
        path = self.write("big.xml", "<a>" + "x" * 5000 + "</a>")
        # CHANGED: the mock target was _parse_xml_bytes. The XML reader now
        # streams through _iter_xml, and _parse_xml_bytes no longer exists.
        with mock.patch.object(doc_readers, "_iter_xml") as parse:
            result = extract(path, max_file_bytes=1000)
        parse.assert_not_called()
        self.assertStatus(result, "unsupported")
        self.assertIn("limit of 1,000 bytes", result.reason)
        self.assertStatus(extract(path), "machine_readable")


# ---------------------------------------------------------------------------
# sheet and legacy_sheet
# ---------------------------------------------------------------------------


class TestSheet(ReaderTestCase):
    def test_two_sheets_keep_cell_references(self):
        path = build_xlsx(self.dir / "dictionary.xlsx", {
            "Variables": {"A1": "name", "B1": "label", "A2": "age",
                          "B2": "Age of respondent"},
            "Codes": {"C4": 1, "D4": "Male", "D5": 2.5},
            "Sheet two": {"A1": "quoted"},
        })
        result = extract(path)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(result.family, "sheet")
        self.assertEqual(self.pairs(result), [
            ("Variables!A1", "name"), ("Variables!B1", "label"),
            ("Variables!A2", "age"), ("Variables!B2", "Age of respondent"),
            ("Codes!C4", "1"), ("Codes!D4", "Male"), ("Codes!D5", "2.5"),
            ("'Sheet two'!A1", "quoted"),
        ])

    def test_xlsm_uses_the_same_reader(self):
        path = build_xlsx(self.dir / "macro.xlsx", {"Data": {"B3": "value"}})
        target = path.with_suffix(".xlsm")
        path.rename(target)
        result = extract(target)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), [("Data!B3", "value")])

    def test_ole2_with_encryption_info_is_encrypted(self):
        data = (OLE2_MAGIC + b"\x00" * 600 + "EncryptionInfo".encode("utf-16-le")
                + b"\x00" * 600)
        result = extract(self.write("locked.xlsx", data))
        self.assertStatus(result, "encrypted")

    def test_ole2_without_encryption_info_is_a_legacy_workbook(self):
        data = OLE2_MAGIC + b"\x00" * 600 + "Workbook".encode("utf-16-le") + b"\x00" * 600
        result = extract(self.write("renamed.xlsx", data))
        self.assertStatus(result, "corrupted", LEGACY_WORKBOOK_REASON)

    def test_zip_that_is_not_a_workbook_is_corrupted(self):
        path = write_zip(self.dir / "notbook.xlsx", {"hello.txt": "hello"})
        self.assertStatus(extract(path), "corrupted")
        self.assertStatus(extract(self.write("plain.xlsx", "just some text")), "corrupted")

    def test_one_broken_sheet_gives_partial(self):
        path = build_xlsx(self.dir / "halfbroken.xlsx", {
            "Good": {"A1": "kept"}, "Bad": {"A1": "first row", "A2": "second row"},
        })
        with zipfile.ZipFile(path) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        # A download that stopped in the middle of the second sheet. openpyxl
        # still opens the workbook, because the dimension record comes first,
        # and the sheet fails when its rows are read.
        sheet = members["xl/worksheets/sheet2.xml"]
        members["xl/worksheets/sheet2.xml"] = sheet[:sheet.index(b'<row r="2"') + 5]
        broken = write_zip(self.dir / "broken_sheet.xlsx", members)
        result = extract(broken)
        self.assertStatus(result, "partial")
        self.assertIn(("Good!A1", "kept"), self.pairs(result))
        self.assertNotIn(("Bad!A2", "second row"), self.pairs(result))
        self.assertIn("Bad", result.reason)

    def test_xls_fixture_reads_with_references(self):
        if not XLS_FIXTURE.exists():
            self.skipTest(f"the .xls fixture {XLS_FIXTURE} is not in this checkout")
        result = extract(XLS_FIXTURE)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(result.family, "legacy_sheet")
        self.assertEqual(self.pairs(result), [
            ("Sheet1!A1", "1"), ("Sheet1!B1", "What is your age?"),
            ("Sheet1!A2", "2"), ("Sheet1!B2", "Sex of respondent"),
        ])

    def test_xls_bad_bytes_and_encryption(self):
        self.assertStatus(extract(self.write("junk.xls", b"not a workbook at all")),
                          "corrupted")
        import xlrd

        path = self.write("locked.xls", OLE2_MAGIC + b"\x00" * 1000)
        with mock.patch.object(xlrd, "open_workbook",
                               side_effect=xlrd.XLRDError("Workbook is encrypted")):
            self.assertStatus(extract(path), "encrypted")

    def test_missing_packages_are_unsupported_by_name(self):
        xlsx = build_xlsx(self.dir / "ok.xlsx", {"S": {"A1": "x"}})
        docx_path = self.dir / "ok.docx"
        import docx

        docx.Document().save(docx_path)
        xls = self.write("ok.xls", OLE2_MAGIC + b"\x00" * 100)
        for module, path, package in (("openpyxl", xlsx, "openpyxl"),
                                      ("xlrd", xls, "xlrd")):
            with mock.patch.dict(sys.modules, {module: None}):
                result = extract(path)
            self.assertStatus(result, "unsupported")
            self.assertIn(package, result.reason)
        # CHANGED: a .docx without python-docx was unsupported. The .docx
        # reader now parses the package XML itself (fix F6), so the package
        # is not needed, and the blank document reads as empty.
        with mock.patch.dict(sys.modules, {"docx": None}):
            result = extract(docx_path)
        self.assertStatus(result, "empty", NO_TEXT_REASON)


# ---------------------------------------------------------------------------
# delimited
# ---------------------------------------------------------------------------


class TestDelimited(ReaderTestCase):
    def test_csv_with_a_header_row(self):
        result = extract(self.write("vars.csv", "age,sex\n34,1\n29,2\n"))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(result.family, "delimited")
        self.assertEqual(self.pairs(result), [
            ("row 1, column 1", "age"), ("row 1, column 2", "sex"),
            ("row 2, column 1 (header: age)", "34"), ("row 2, column 2 (header: sex)", "1"),
            ("row 3, column 1 (header: age)", "29"), ("row 3, column 2 (header: sex)", "2"),
        ])

    def test_csv_without_a_header_row(self):
        result = extract(self.write("numbers.csv", "1,2\n3,4\n"))
        self.assertStatus(result, "machine_readable")
        self.assertFalse(any("header" in unit.location for unit in result.units))
        self.assertIn(("row 2, column 2", "4"), self.pairs(result))

    def test_semicolon_csv_is_sniffed(self):
        result = extract(self.write("semi.csv", "name;label\nage;Age in years\nsex;Sex\n"))
        self.assertIn(("row 2, column 2 (header: label)", "Age in years"), self.pairs(result))

    def test_tsv(self):
        result = extract(self.write("vars.tsv", "name\tlabel\nage\tAge, in years\n"))
        self.assertStatus(result, "machine_readable")
        self.assertIn(("row 2, column 2 (header: label)", "Age, in years"), self.pairs(result))

    def test_cp1252_csv_decodes(self):
        text = ("variable,label\nsexo,Sexo del entrevistado\n"
                "edad,Edad en años cumplidos\nregion,Región de residencia\n")
        result = extract(self.write("es.csv", text, encoding="cp1252"))
        self.assertStatus(result, "machine_readable")
        self.assertIn(("row 3, column 2 (header: label)", "Edad en años cumplidos"),
                      self.pairs(result))

    def test_blank_csv_is_empty(self):
        self.assertStatus(extract(self.write("blank.csv", "\n\n  \n")), "empty",
                          NO_TEXT_REASON)


# ---------------------------------------------------------------------------
# text
# ---------------------------------------------------------------------------


class TestText(ReaderTestCase):
    TEXT_EXTENSIONS = (".txt", ".md", ".asc", ".do", ".ado", ".dct", ".sps",
                       ".sas", ".dcf")

    def test_every_text_extension_is_located_by_lines(self):
        lines = [f"line {number} label" for number in range(1, 46)]
        for ext in self.TEXT_EXTENSIONS:
            result = extract(self.write(f"file{ext}", "\n".join(lines) + "\n"))
            self.assertStatus(result, "machine_readable")
            self.assertEqual(result.family, "text", ext)
            self.assertEqual([unit.location for unit in result.units],
                             ["lines 1-40", "lines 41-45"], ext)
            self.assertTrue(result.units[0].text.startswith("line 1 label"))
            self.assertTrue(result.units[1].text.endswith("line 45 label"))

    def test_cp1252_syntax_file(self):
        text = ("VARIABLE LABELS edad 'Edad en años cumplidos'\n"
                " /sexo 'Sexo del entrevistado'\n /region 'Región de residencia'.\n")
        result = extract(self.write("labels.sps", text, encoding="cp1252"))
        self.assertStatus(result, "machine_readable")
        self.assertIn("Edad en años cumplidos", result.units[0].text)
        self.assertEqual(result.units[0].location, "lines 1-3")

    def test_utf8_bom_is_not_text(self):
        data = b"\xef\xbb\xbf" + 'label variable age "Âge du répondant"\n'.encode("utf-8")
        result = extract(self.write("labels.do", data))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(result.units[0].text, 'label variable age "Âge du répondant"')

    def test_blank_chunks_are_skipped_and_numbers_stay_true(self):
        text = "\n" * 50 + "the only text\n"
        result = extract(self.write("sparse.txt", text))
        self.assertEqual([unit.location for unit in result.units], ["lines 41-51"])

    def test_whitespace_only_text_is_empty(self):
        self.assertStatus(extract(self.write("blank.md", "   \n\t\n")), "empty",
                          NO_TEXT_REASON)


# ---------------------------------------------------------------------------
# html
# ---------------------------------------------------------------------------


class TestHtml(ReaderTestCase):
    def test_script_is_skipped_and_headings_locate_blocks(self):
        html = (
            "<html><head><title>HIDDEN_TITLE</title>"
            "<script>var secret = 'SCRIPT_TEXT';</script></head><body>"
            "<h1>Survey report</h1><p>Intro text.</p>"
            "<script>document.write('SECOND_SCRIPT')</script>"
            "<h2>Sample design</h2><p>Two-stage cluster sample.</p>"
            "<style>.x { color: STYLE_TEXT }</style>"
            "<div>Weights are &amp; calibrated.</div></body></html>"
        )
        result = extract(self.write("report.html", html))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(result.family, "html")
        self.assertEqual(self.pairs(result), [
            ("block 1", "Survey report"),
            ("h1 'Survey report', block 2", "Intro text."),
            ("h1 'Survey report', block 3", "Sample design"),
            ("h2 'Sample design', block 4", "Two-stage cluster sample."),
            ("h2 'Sample design', block 5", "Weights are & calibrated."),
        ])
        text = self.all_text(result)
        for hidden in ("SCRIPT_TEXT", "SECOND_SCRIPT", "STYLE_TEXT", "HIDDEN_TITLE"):
            self.assertNotIn(hidden, text)

    def test_htm_with_only_markup_is_empty(self):
        result = extract(self.write("blank.htm", "<html><body><div> </div><p></p></body></html>"))
        self.assertStatus(result, "empty", NO_TEXT_REASON)


# ---------------------------------------------------------------------------
# word
# ---------------------------------------------------------------------------


class TestWord(ReaderTestCase):
    def test_paragraphs_and_tables_keep_locations(self):
        import docx

        document = docx.Document()
        document.add_paragraph("Labour Force Survey questionnaire")
        table = document.add_table(rows=3, cols=2)
        table.cell(0, 0).text = "Code"
        table.cell(0, 1).text = "Question"
        table.cell(1, 0).text = "Q1"
        table.cell(1, 1).text = "What is your age?"
        merged = table.cell(2, 0).merge(table.cell(2, 1))
        merged.text = "Merged note"
        document.add_paragraph("")
        document.add_paragraph("End of section")
        path = self.dir / "questionnaire.docx"
        document.save(path)

        result = extract(path)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(result.family, "word")
        self.assertEqual(self.pairs(result), [
            ("paragraph 1", "Labour Force Survey questionnaire"),
            ("table 1, row 1, cell 1", "Code"),
            ("table 1, row 1, cell 2", "Question"),
            ("table 1, row 2, cell 1", "Q1"),
            ("table 1, row 2, cell 2", "What is your age?"),
            ("table 1, row 3, cell 1", "Merged note"),
            ("paragraph 3", "End of section"),
        ])

    def test_encrypted_and_broken_docx(self):
        locked = OLE2_MAGIC + b"\x00" * 300 + "EncryptionInfo".encode("utf-16-le")
        self.assertStatus(extract(self.write("locked.docx", locked)), "encrypted")
        self.assertStatus(extract(self.write("legacy.docx", OLE2_MAGIC + b"\x00" * 300)),
                          "corrupted")
        not_word = write_zip(self.dir / "notword.docx", {"hello.txt": "hello"})
        self.assertStatus(extract(not_word), "corrupted")

    def test_docx_without_text_is_empty(self):
        import docx

        document = docx.Document()
        document.add_paragraph("")
        path = self.dir / "blank.docx"
        document.save(path)
        self.assertStatus(extract(path), "empty", NO_TEXT_REASON)


# ---------------------------------------------------------------------------
# odt
# ---------------------------------------------------------------------------


class TestOdt(ReaderTestCase):
    def test_two_paragraphs(self):
        content = odt_content([
            'First<text:s text:c="2"/>paragraph<text:tab/>here.',
            "Second paragraph.",
        ])
        result = extract(build_odt(self.dir / "report.odt", content))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(result.family, "odt")
        self.assertEqual(self.pairs(result), [
            ("paragraph 1", "First  paragraph\there."),
            ("paragraph 2", "Second paragraph."),
        ])

    def test_manifest_with_encryption_is_encrypted(self):
        path = build_odt(self.dir / "locked.odt", bytes(random.Random(1).randbytes(300)),
                         encrypted=True)
        self.assertStatus(extract(path), "encrypted")

    def test_broken_content_is_corrupted(self):
        path = build_odt(self.dir / "broken.odt", "<office:document-content")
        self.assertStatus(extract(path), "corrupted")


# ---------------------------------------------------------------------------
# rtf
# ---------------------------------------------------------------------------


class TestRtf(ReaderTestCase):
    def test_paragraphs_escapes_unicode_and_skipped_destinations(self):
        rtf = (
            r"{\rtf1\ansi\ansicpg1252\deff0"
            r"{\fonttbl{\f0\fswiss Helvetica FONTNAME;}}"
            r"{\colortbl;\red255\green0\blue0;}"
            r"{\*\generator Riched20 GENERATOR;}"
            # A starred group that no list names is skipped by the star alone.
            r"{\*\companyx STAR_GROUP}"
            "\n"
            r"\pard\f0 Caf\'e9 society\par" "\n"
            r"It\u8217?s ready\par" "\n"
            r"{\b Bold} last line}"
        )
        result = extract(self.write("note.rtf", rtf, encoding="ascii"))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(result.family, "rtf")
        self.assertEqual(self.pairs(result), [
            ("paragraph 1", "Café society"),
            ("paragraph 2", "It’s ready"),
            ("paragraph 3", "Bold last line"),
        ])
        text = self.all_text(result)
        for hidden in ("FONTNAME", "GENERATOR", "STAR_GROUP", "Helvetica", "red255"):
            self.assertNotIn(hidden, text)

    def test_ansicpg_selects_the_code_page(self):
        rtf = r"{\rtf1\ansi\ansicpg1251 \'cf\'f0\'e8\'e2\'e5\'f2\par}"
        result = extract(self.write("ru.rtf", rtf, encoding="ascii"))
        self.assertEqual(self.pairs(result), [("paragraph 1", "Привет")])

    def test_file_without_rtf_header_is_corrupted(self):
        result = extract(self.write("fake.rtf", "Hello, this is not RTF."))
        self.assertStatus(result, "corrupted")

    def test_cut_short_rtf_is_partial(self):
        result = extract(self.write("cut.rtf", r"{\rtf1\ansi First\par Second {\b bold",
                                    encoding="ascii"))
        self.assertStatus(result, "partial")
        self.assertIn(("paragraph 1", "First"), self.pairs(result))


# ---------------------------------------------------------------------------
# presentation
# ---------------------------------------------------------------------------


class TestPresentation(ReaderTestCase):
    def test_three_slides_in_order_with_notes(self):
        path = self.dir / "deck.pptx"
        # The members are written out of order, and the notes file number does
        # not match its slide, so the test proves the sort and the relationship.
        build_pptx(path, {
            3: pptx_slide(["Weights"]),
            1: pptx_slide(["Labour Force Survey", "Methodology"]),
            2: pptx_slide(["Sample design"]),
        }, notes={1: (2, pptx_notes("The frame is from 2020.", 2))})
        result = extract(path)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(result.family, "presentation")
        self.assertEqual(self.pairs(result), [
            ("slide 1", "Labour Force Survey"),
            ("slide 1", "Methodology"),
            ("slide 2", "Sample design"),
            ("slide 2 notes", "The frame is from 2020."),
            ("slide 3", "Weights"),
        ])

    def test_slide_numbers_sort_numerically(self):
        # CHANGED: the old assertion expected the numbers in the part names,
        # ["slide 2", "slide 10"]. Fix F8 numbers slides by their position
        # in p:sldIdLst, as PowerPoint shows them. The builder lists the
        # parts in numeric order, so part 2 is slide 1 and part 10 is slide 2.
        path = build_pptx(self.dir / "ten.pptx", {
            10: pptx_slide(["tenth"]), 2: pptx_slide(["second"]),
        })
        self.assertEqual(self.pairs(extract(path)),
                         [("slide 1", "second"), ("slide 2", "tenth")])

    def test_one_broken_slide_gives_partial(self):
        path = build_pptx(self.dir / "broken.pptx", {
            1: pptx_slide(["Kept one"]),
            2: '<p:sld xmlns:p="x"><p:cSld><unclosed',
            3: pptx_slide(["Kept three"]),
        })
        result = extract(path)
        self.assertStatus(result, "partial")
        self.assertEqual(self.pairs(result), [("slide 1", "Kept one"), ("slide 3", "Kept three")])
        self.assertIn("slide 2", result.reason)

    def test_not_a_presentation_is_corrupted(self):
        self.assertStatus(extract(write_zip(self.dir / "zip.pptx", {"a.txt": "a"})),
                          "corrupted")
        self.assertStatus(extract(self.write("plain.pptx", "text")), "corrupted")


# ---------------------------------------------------------------------------
# structured
# ---------------------------------------------------------------------------


STRUCTURED = {
    "survey": {"name": "LFS", "year": 2024},
    "variables": [
        {"name": "age", "label": "Age", "categories": [{"value": 1, "label": "Years"}]},
        {"name": "sex", "labels": ["Male", "Female"]},
    ],
    "weird key": "spaced",
    "flag": True,
    "nothing": None,
}
EXPECTED_STRUCTURED = [
    ("$.survey.name", "LFS"),
    ("$.survey.year", "2024"),
    ("$.variables[0].name", "age"),
    ("$.variables[0].label", "Age"),
    ("$.variables[0].categories[0].value", "1"),
    ("$.variables[0].categories[0].label", "Years"),
    ("$.variables[1].name", "sex"),
    ("$.variables[1].labels[0]", "Male"),
    ("$.variables[1].labels[1]", "Female"),
    ("$['weird key']", "spaced"),
]


class TestStructured(ReaderTestCase):
    def test_json_paths(self):
        import json

        result = extract(self.write("meta.json", json.dumps(STRUCTURED)))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(result.family, "structured")
        self.assertEqual(self.pairs(result), EXPECTED_STRUCTURED)

    def test_yaml_and_yml_paths(self):
        import yaml

        text = yaml.safe_dump(STRUCTURED, sort_keys=False)
        for name in ("meta.yaml", "meta.yml"):
            result = extract(self.write(name, text))
            self.assertStatus(result, "machine_readable")
            self.assertEqual(self.pairs(result), EXPECTED_STRUCTURED, name)

    def test_yaml_without_pyyaml_is_unsupported(self):
        yaml_path = self.write("meta.yaml", "a: 1\n")
        json_path = self.write("meta.json", '{"a": "still read"}')
        with mock.patch.dict(sys.modules, {"yaml": None}):
            result = extract(yaml_path)
            json_result = extract(json_path)
        self.assertStatus(result, "unsupported")
        self.assertIn("PyYAML", result.reason)
        self.assertStatus(json_result, "machine_readable")

    def test_yaml_alias_bomb_is_walked_once(self):
        lines = ['a: &a ["lol", "lol", "lol", "lol", "lol", "lol", "lol", "lol", "lol"]']
        for previous, name in zip("abcdefgh", "bcdefghi"):
            lines.append(f"{name}: &{name} [" + ", ".join([f"*{previous}"] * 9) + "]")
        started = time.monotonic()
        result = extract(self.write("bomb.yaml", "\n".join(lines) + "\n"))
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(len(result.units), 9)

    def test_broken_json_and_yaml_are_corrupted(self):
        self.assertStatus(extract(self.write("bad.json", '{"a": [1, 2')), "corrupted")
        self.assertStatus(extract(self.write("bad.yaml", "a: [1, 2\nb: {")), "corrupted")


# ---------------------------------------------------------------------------
# legacy_office
# ---------------------------------------------------------------------------


class TestLegacyOffice(ReaderTestCase):
    def test_doc_and_ppt_without_a_reader_are_unsupported(self):
        for name in ("old.doc", "old.ppt"):
            result = extract(self.write(name, OLE2_MAGIC + b"\x00" * 100))
            self.assertStatus(result, "unsupported", LEGACY_OFFICE_REASON)
            self.assertEqual(result.family, "legacy_office")

    def test_injected_reader_units_come_back(self):
        seen = []

        def fake_reader(path):
            seen.append(path)
            return Extraction("machine_readable", "read by the fake reader", "fake",
                              [Unit("paragraph 1", "Old questionnaire"),
                               Unit("paragraph 2", "Question one")])

        path = self.write("old.doc", OLE2_MAGIC + b"\x00" * 100)
        result = extract(path, legacy_office_reader=fake_reader)
        self.assertEqual(seen, [path])
        self.assertStatus(result, "machine_readable", "read by the fake reader")
        self.assertEqual(result.family, "legacy_office")
        self.assertEqual(self.pairs(result), [("paragraph 1", "Old questionnaire"),
                                              ("paragraph 2", "Question one")])
        cut = extract(path, legacy_office_reader=fake_reader, max_units=1)
        self.assertTrue(cut.truncated)
        self.assertEqual(len(cut.units), 1)

    def test_a_failing_reader_does_not_raise(self):
        def broken_reader(path):
            raise RuntimeError("Word is not installed")

        result = extract(self.write("old.ppt", b"x" * 10), legacy_office_reader=broken_reader)
        self.assertStatus(result, "corrupted")
        self.assertIn("Word is not installed", result.reason)


# ---------------------------------------------------------------------------
# rules that cross families
# ---------------------------------------------------------------------------


class TestCrossFamily(ReaderTestCase):
    def test_supported_extensions_match_the_request(self):
        self.assertEqual(SUPPORTED_EXTENSIONS, frozenset({
            ".xml", ".xlsx", ".xls", ".xlsm", ".csv", ".tsv", ".txt", ".md",
            ".html", ".htm", ".asc", ".doc", ".docx", ".rtf", ".odt", ".ppt",
            ".pptx", ".json", ".yaml", ".yml", ".do", ".ado", ".dct", ".sps",
            ".sas", ".dcf",
        }))
        self.assertFalse(SUPPORTED_EXTENSIONS & OCR_IMAGE_EXTENSIONS)
        self.assertTrue(all(ext == ext.lower() for ext in SUPPORTED_EXTENSIONS))

    def test_zero_byte_file_of_every_family_is_empty(self):
        for ext in sorted(SUPPORTED_EXTENSIONS):
            result = extract(self.write(f"zero{ext}", b""))
            self.assertStatus(result, "empty", EMPTY_BYTES_REASON)
            self.assertEqual(result.family, doc_readers.FAMILY_BY_EXTENSION[ext])

    def test_well_formed_files_without_text_are_empty(self):
        import openpyxl
        from openpyxl.styles import Font

        workbook = openpyxl.Workbook()
        workbook.active["B2"].font = Font(bold=True)
        workbook.active["C3"] = None
        xlsx = self.dir / "blank.xlsx"
        workbook.save(xlsx)
        pptx = build_pptx(self.dir / "blank.pptx", {1: pptx_slide([])})
        odt = build_odt(self.dir / "blank.odt", odt_content(["", "  "]))
        for path in (xlsx, pptx, odt,
                     self.write("blank.xml", "<codeBook><var/>  </codeBook>"),
                     self.write("blank.json", '{"a": [], "b": {}, "c": null}'),
                     self.write("blank.rtf", r"{\rtf1\ansi{\fonttbl{\f0 Arial;}}\par}",
                                encoding="ascii")):
            result = extract(path)
            self.assertStatus(result, "empty", NO_TEXT_REASON)

    def test_zip_bomb_is_refused_without_reading_members(self):
        xlsx = build_xlsx(self.dir / "bomb.xlsx", {"S": {"A1": "x"}})
        import docx

        docx_path = self.dir / "bomb.docx"
        document = docx.Document()
        document.add_paragraph("x")
        document.save(docx_path)
        pptx = build_pptx(self.dir / "bomb.pptx", {1: pptx_slide(["x"])})
        odt = build_odt(self.dir / "bomb.odt", odt_content(["x"]))
        for path in (xlsx, docx_path, pptx, odt):
            # The same file reads before its directory is inflated.
            self.assertStatus(extract(path), "machine_readable")
            inflate_declared_sizes(path)
            with mock.patch.object(zipfile.ZipFile, "open", autospec=True,
                                   side_effect=AssertionError("a member was read")) as opened:
                started = time.monotonic()
                result = extract(path)
            self.assertEqual(opened.call_count, 0, path.name)
            self.assertLess(time.monotonic() - started, 1.0)
            self.assertStatus(result, "corrupted")
            self.assertIn("zip bomb", result.reason)

    def test_real_expansion_above_the_limit_is_refused(self):
        slide = pptx_slide(["padded"]).replace("<p:cSld>", "<p:cSld>" + " " * 2_000_000)
        path = build_pptx(self.dir / "padded.pptx", {1: slide})
        self.assertLess(path.stat().st_size, 100_000)
        # CHANGED: the old assertion expected corrupted. The owner decided
        # that a valid file above a size limit is unsupported, with the size
        # and the limit in the reason, and never a zip bomb verdict.
        refused = extract(path, max_file_bytes=1_000_000)
        self.assertStatus(refused, "unsupported")
        self.assertIn("above this reader's limit of 1,000,000 bytes", refused.reason)
        self.assertNotIn("zip bomb", refused.reason)
        self.assertStatus(extract(path), "machine_readable")

    def test_max_units_cuts_honestly(self):
        text = "\n".join(f"row {number}" for number in range(200))
        path = self.write("long.txt", text)
        full = extract(path)
        self.assertEqual(len(full.units), 5)
        self.assertFalse(full.truncated)

        cut = extract(path, max_units=2)
        self.assertStatus(cut, "machine_readable")
        self.assertTrue(cut.truncated)
        self.assertEqual([unit.location for unit in cut.units], ["lines 1-40", "lines 41-80"])
        self.assertTrue(any("max_units=2" in note for note in cut.notes))
        self.assertIn("the extraction stopped", render(cut, 100_000))

    def test_max_chars_cuts_honestly(self):
        path = self.write("chars.csv", "\n".join(["a" * 50] * 10))
        cut = extract(path, max_chars=120)
        self.assertTrue(cut.truncated)
        self.assertEqual(sum(len(unit.text) for unit in cut.units), 120)
        self.assertEqual([len(unit.text) for unit in cut.units], [50, 50, 20])
        self.assertTrue(any("max_chars=120" in note for note in cut.notes))
        exact = extract(path, max_chars=500)
        self.assertFalse(exact.truncated)
        self.assertEqual(len(exact.units), 10)

    def test_render_says_how_many_units_it_cut(self):
        extraction = Extraction("machine_readable", "ok", "text",
                                [Unit(f"u{number}", "a" * 50) for number in range(1, 6)])
        whole = render(extraction, 10_000)
        self.assertEqual(whole.count("\n"), 4)
        self.assertNotIn("note", whole)
        self.assertTrue(whole.startswith("[u1] " + "a" * 50))

        cut = render(extraction, 150)
        self.assertLessEqual(len(cut), 150)
        self.assertIn("[u1] ", cut)
        self.assertNotIn("[u2] ", cut)
        self.assertIn("the render cut 4 of 5 units", cut)

    def test_unsupported_extensions_and_ocr_images(self):
        for name in ("scan.tif", "scan.tiff", "photo.jpg", "photo.jpeg", "chart.png"):
            result = extract(self.write(name, b"\x89PNG not really"))
            self.assertStatus(result, "unsupported")
            self.assertIn("OCR", result.reason)
        for name in ("notes.xyz", "report.pdf", "data.dta", "noextension"):
            result = extract(self.write(name, b"some bytes"))
            self.assertStatus(result, "unsupported")
            self.assertEqual(result.family, doc_readers.NO_FAMILY)

    def test_vanished_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            extract(self.dir / "gone.xml")

    def test_no_bad_file_raises(self):
        rng = random.Random(20260917)
        prefixes = [b"", b"PK\x03\x04", OLE2_MAGIC, b"{\\rtf1 ", b"<?xml version='1.0'?><a>",
                    b"\xef\xbb\xbf", b"{\"a\": [", b"<html><body><h1>", b"\xff\xfe"]
        count = 0
        for ext in sorted(SUPPORTED_EXTENSIONS):
            for prefix in prefixes:
                for size in (1, 97, 2048):
                    path = self.write(f"fuzz{count}{ext}", prefix + rng.randbytes(size))
                    self._check_no_raise(path)
                    count += 1
        zip_shapes = {
            ".xlsx": ["[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml"],
            ".xlsm": ["[Content_Types].xml", "xl/workbook.xml"],
            ".docx": ["[Content_Types].xml", "word/document.xml"],
            ".pptx": ["ppt/presentation.xml", "ppt/slides/slide1.xml",
                      "ppt/slides/_rels/slide1.xml.rels"],
            ".odt": ["META-INF/manifest.xml", "content.xml"],
            ".xls": ["[Content_Types].xml", "xl/workbook.xml"],
        }
        for ext, names in zip_shapes.items():
            for _ in range(15):
                path = write_zip(self.dir / f"fuzz{count}{ext}",
                                 {name: rng.randbytes(rng.randint(0, 400)) for name in names})
                self._check_no_raise(path)
                count += 1
        directory = self.dir / "folder.txt"
        directory.mkdir()
        self._check_no_raise(directory)

        def garbage_reader(path):
            return "not an extraction"

        self._check_no_raise(self.write("odd.doc", b"abc"), legacy_office_reader=garbage_reader)

    def _check_no_raise(self, path: Path, **kwargs) -> None:
        try:
            result = extract(path, **kwargs)
        except Exception as exc:  # noqa: BLE001
            self.fail(f"{path.name} raised {type(exc).__name__}: {exc}")
        self.assertIsInstance(result, Extraction)
        self.assertIn(result.status, STATUSES, path.name)
        self.assertIsInstance(result.reason, str)
        self.assertTrue(result.reason)
        self.assertTrue(all(isinstance(unit, Unit) for unit in result.units))
        render(result, 500)


# ---------------------------------------------------------------------------
# helpers for the regression tests of the attack fixes
# ---------------------------------------------------------------------------


CHILD_SCRIPT = r"""
import json, resource, sys, time
sys.path.insert(0, sys.argv[1])
import doc_readers
kwargs = json.loads(sys.argv[3])
started = time.perf_counter()
result = doc_readers.extract(sys.argv[2], **kwargs)
seconds = time.perf_counter() - started
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
if sys.platform != "darwin":
    peak *= 1024
print(json.dumps({
    "status": result.status, "reason": result.reason, "notes": result.notes,
    "truncated": result.truncated, "units": len(result.units),
    "first": [[unit.location, unit.text] for unit in result.units[:3]],
    "seconds": seconds, "peak_rss": peak,
}))
"""
MB = 1_000_000


def extract_in_child(path: Path, timeout: float, **kwargs) -> dict:
    """Run extract in a child process with a hard timeout.

    subprocess.run kills the child when the timeout passes, and the test
    then fails with TimeoutExpired. The child measures its own peak RSS with
    resource.getrusage, so the memory of the test process does not count.
    """
    completed = subprocess.run(
        [sys.executable, "-B", "-c", CHILD_SCRIPT, str(_support.MODULE_DIR),
         str(path), json.dumps(kwargs)],
        capture_output=True, text=True, timeout=timeout,
    )
    if completed.returncode != 0:
        raise AssertionError(f"the child failed: {completed.stderr[-2000:]}")
    return json.loads(completed.stdout.strip().splitlines()[-1])


needs_resource = unittest.skipIf(sys.platform == "win32",
                                 "resource.getrusage is not on Windows")


def write_zip_stream(path: Path, members: dict[str, bytes | str], big_name: str,
                     chunk: bytes, repeat: int, head: bytes = b"",
                     tail: bytes = b"") -> Path:
    """Write a zip whose big member is streamed, so the test holds no copy."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
        with archive.open(big_name, "w", force_zip64=True) as stream:
            stream.write(head)
            for _ in range(repeat):
                stream.write(chunk)
            stream.write(tail)
    return path


@contextlib.contextmanager
def record_member_opens():
    """Record the member names that the bounded reader opens."""
    opened: list[str] = []
    original = doc_readers._Package.open

    def spy(self, name):
        opened.append(name)
        return original(self, name)

    with mock.patch.object(doc_readers._Package, "open", spy):
        yield opened


def rels(*relationships: tuple[str, str, str]) -> str:
    body = "".join(f'<Relationship Id="{rid}" Type="{rtype}" Target="{target}"/>'
                   for rid, rtype, target in relationships)
    return (f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{REL_NS}">'
            f'{body}</Relationships>')


def office_rel(kind: str) -> str:
    return f"http://schemas.openxmlformats.org/officeDocument/2006/relationships/{kind}"


CONTENT_TYPES = ('<?xml version="1.0" encoding="UTF-8"?><Types '
                 'xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
SHEET_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def build_raw_xlsx(path: Path, sheets: list[tuple[str, str]], strings: str | None = None,
                   strings_name: str = "sharedStrings.xml",
                   sheet_names: list[str] | None = None,
                   extra: dict[str, bytes | str] | None = None) -> Path:
    """sheets holds (title, the inner XML of sheetData) for each worksheet."""
    sheet_names = sheet_names or [f"worksheets/sheet{n}.xml" for n in range(1, len(sheets) + 1)]
    workbook_sheets = "".join(
        f'<sheet name="{escape(title)}" sheetId="{n}" r:id="rId{n}"/>'
        for n, (title, _) in enumerate(sheets, start=1))
    relationships = [(f"rId{n}", office_rel("worksheet"), name)
                     for n, name in enumerate(sheet_names, start=1)]
    members: dict[str, bytes | str] = {
        "[Content_Types].xml": CONTENT_TYPES,
        "_rels/.rels": rels(("rId1", office_rel("officeDocument"), "xl/workbook.xml")),
        "xl/workbook.xml": (
            f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{SHEET_NS}" '
            f'xmlns:r="{R_NS}"><sheets>{workbook_sheets}</sheets></workbook>'),
    }
    if strings is not None:
        relationships.append(("rIdStrings", office_rel("sharedStrings"), strings_name))
        members[f"xl/{strings_name}"] = (
            f'<?xml version="1.0" encoding="UTF-8"?><sst xmlns="{SHEET_NS}">{strings}</sst>')
    members["xl/_rels/workbook.xml.rels"] = rels(*relationships)
    for (title, data), name in zip(sheets, sheet_names):
        members[f"xl/{name}"] = (
            f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{SHEET_NS}">'
            f'<sheetData>{data}</sheetData></worksheet>')
    members.update(extra or {})
    return write_zip(path, members)


def inline_cell(ref: str, text: str) -> str:
    return f'<c r="{ref}" t="inlineStr"><is><t>{escape(text)}</t></is></c>'


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
WORD_NAMESPACES = (
    f'xmlns:w="{W_NS}" xmlns:r="{R_NS}" xmlns:mc="{MC_NS}" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
    'xmlns:v="urn:schemas-microsoft-com:vml"'
)


def run(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def para(inner: str) -> str:
    return f"<w:p>{inner}</w:p>"


RICH_BODY = "".join([
    para(run("Title")),
    para(run("Name: ") + "<w:sdt><w:sdtPr/><w:sdtContent>" + run("INLINE")
         + "</w:sdtContent></w:sdt>"),
    para(run("Kept ") + "<w:ins w:id=\"1\">" + run("INSERTED") + "</w:ins>"
         "<w:del w:id=\"2\"><w:r><w:delText>DELETED</w:delText></w:r></w:del>"),
    para(run("Field ")
         + '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
         '<w:r><w:instrText xml:space="preserve"> PAGE INSTRUCTION </w:instrText></w:r>'
         '<w:r><w:fldChar w:fldCharType="separate"/></w:r>' + run("7")
         + '<w:r><w:fldChar w:fldCharType="end"/></w:r>' + run(", ")
         + '<w:fldSimple w:instr=" SEQ Table ">' + run("SIMPLE") + "</w:fldSimple>"
         + run(", ") + '<w:smartTag w:uri="urn:x" w:element="place">' + run("SMART")
         + "</w:smartTag>" + run(", ") + '<w:hyperlink r:id="rId99">' + run("LINK")
         + "</w:hyperlink>"),
    para(run("Anchor") + "<w:r><mc:AlternateContent><mc:Choice Requires=\"wps\">"
         "<w:drawing><wps:txbx><w:txbxContent>" + para(run("BOX TEXT"))
         + "</w:txbxContent></wps:txbx></w:drawing></mc:Choice><mc:Fallback>"
         "<w:pict><v:shape><v:textbox><w:txbxContent>" + para(run("BOX TEXT"))
         + "</w:txbxContent></v:textbox></v:shape></w:pict></mc:Fallback>"
         "</mc:AlternateContent></w:r>"),
    "<w:tbl><w:tr><w:tc>" + para(run("BEFORE"))
    + "<w:tbl><w:tr><w:tc>" + para(run("INNER")) + "</w:tc></w:tr></w:tbl>"
    + para(run("AFTER")) + "</w:tc>"
    + "<w:sdt><w:sdtContent><w:tc>" + para(run("CELL SDT"))
    + "</w:tc></w:sdtContent></w:sdt></w:tr>"
    + "<w:sdt><w:sdtContent><w:tr><w:tc>" + para(run("ROW SDT"))
    + "</w:tc></w:tr></w:sdtContent></w:sdt></w:tbl>",
    "<w:sdt><w:sdtContent><w:p><w:r><w:t>BLOCK SDT</w:t><w:tab/><w:t>tabbed</w:t>"
    "<w:br/><w:t>broken</w:t></w:r></w:p></w:sdtContent></w:sdt>",
    '<w:p><w:pPr><w:tabs><w:tab w:val="left" w:pos="720"/></w:tabs></w:pPr>'
    + run("Tab stop is not text") + "</w:p>",
    '<w:sectPr><w:headerReference w:type="default" r:id="rIdHeader"/>'
    '<w:footerReference w:type="default" r:id="rIdFooter"/></w:sectPr>',
])
RICH_EXPECTED = [
    ("paragraph 1", "Title"),
    ("paragraph 2", "Name: INLINE"),
    ("paragraph 3", "Kept INSERTED"),
    ("paragraph 4", "Field 7, SIMPLE, SMART, LINK"),
    ("paragraph 5", "Anchor"),
    ("text box in paragraph 5", "BOX TEXT"),
    ("table 1, row 1, cell 1", "BEFORE"),
    ("table 1, row 1, cell 1, table 1, row 1, cell 1", "INNER"),
    ("table 1, row 1, cell 1", "AFTER"),
    ("table 1, row 1, cell 2", "CELL SDT"),
    ("table 1, row 2, cell 1", "ROW SDT"),
    ("paragraph 6", "BLOCK SDT\ttabbed\nbroken"),
    ("paragraph 7", "Tab stop is not text"),
    ("header 1", "Survey header"),
    ("footer 1", "Page footer"),
    ("footnote 1", "First note"),
    ("footnote 2", "Second note"),
    ("endnote 1", "End note"),
]


def word_part(root: str, inner: str) -> str:
    return (f'<?xml version="1.0" encoding="UTF-8"?><w:{root} {WORD_NAMESPACES}>'
            f"{inner}</w:{root}>")


def build_raw_docx(path: Path, body: str = RICH_BODY, main: str = "word/document.xml",
                   header: str | None = None,
                   extra: dict[str, bytes | str] | None = None) -> Path:
    """A Word package written by hand, with every part the reader reads."""
    folder, base = main.rsplit("/", 1)
    notes = ('<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r>'
             '</w:p></w:footnote><w:footnote w:type="continuationSeparator" w:id="0">'
             '<w:p><w:r><w:t>SEPARATOR TEXT</w:t></w:r></w:p></w:footnote>'
             f'<w:footnote w:id="1">{para(run("First note"))}</w:footnote>'
             f'<w:footnote w:id="2">{para(run("Second note"))}</w:footnote>')
    members: dict[str, bytes | str] = {
        "[Content_Types].xml": CONTENT_TYPES,
        "_rels/.rels": rels(("rId1", office_rel("officeDocument"), main)),
        main: word_part("document", f"<w:body>{body}</w:body>"),
        f"{folder}/_rels/{base}.rels": rels(
            ("rIdHeader", office_rel("header"), "header1.xml"),
            ("rIdFooter", office_rel("footer"), "footer1.xml"),
            ("rIdNotes", office_rel("footnotes"), "footnotes.xml"),
            ("rIdEnd", office_rel("endnotes"), "endnotes.xml"),
            ("rIdImage", office_rel("image"), "media/image1.png"),
        ),
        f"{folder}/header1.xml": header or word_part("hdr", para(run("Survey header"))),
        f"{folder}/footer1.xml": word_part("ftr", para(run("Page footer"))),
        f"{folder}/footnotes.xml": word_part("footnotes", notes),
        f"{folder}/endnotes.xml": word_part(
            "endnotes", f'<w:endnote w:id="1">{para(run("End note"))}</w:endnote>'),
        f"{folder}/media/image1.png": b"\x89PNG" + bytes(2000),
    }
    members.update(extra or {})
    return write_zip(path, members)


# ---------------------------------------------------------------------------
# F1, F2, F10 and the size decision: the bounded zip reader
# ---------------------------------------------------------------------------


class TestBoundedZipReader(ReaderTestCase):
    def test_a_member_above_the_budget_is_refused_before_it_opens(self):
        path = write_zip(self.dir / "members.zip", {"small.xml": "a" * 100,
                                                     "big.xml": "b" * 2000})
        with zipfile.ZipFile(path) as archive:
            package = doc_readers._Package(archive, 1000)
            with mock.patch.object(archive, "open", wraps=archive.open) as opened:
                self.assertEqual(package.read("small.xml"), b"a" * 100)
                with self.assertRaises(doc_readers._OverBudget) as caught:
                    package.open("big.xml")
            self.assertEqual([call.args[0].filename for call in opened.call_args_list],
                             ["small.xml"])
            self.assertEqual((caught.exception.needed, caught.exception.limit), (2100, 1000))
            # A member counts once, however often it opens.
            package.read("small.xml")
            self.assertEqual(package.used, 100)

    def test_the_member_stream_stops_at_the_declared_size(self):
        stream = doc_readers._MemberStream(io_bytes(b"x" * 100), 10)
        self.assertEqual(stream.read(4), b"xxxx")
        self.assertEqual(stream.read(), b"xxxxxx")
        self.assertEqual(stream.read(), b"")

    def test_every_zip_family_reads_members_only_through_the_bounded_reader(self):
        import docx

        document = docx.Document()
        document.add_paragraph("Body text")
        document.sections[0].header.paragraphs[0].text = "Header text"
        docx_path = self.dir / "doc.docx"
        document.save(docx_path)
        paths = [
            build_xlsx(self.dir / "book.xlsx", {"S": {"A1": "cell", "B2": 3}}),
            docx_path,
            build_pptx(self.dir / "deck.pptx", {1: pptx_slide(["slide"])},
                       notes={1: (1, pptx_notes("notes", 1))}),
            build_odt(self.dir / "text.odt", odt_content(["paragraph"])),
        ]
        real_open = zipfile.ZipFile.open
        for path in paths:
            with mock.patch.object(zipfile.ZipFile, "open", autospec=True,
                                   side_effect=real_open) as zip_open, \
                    record_member_opens() as opened:
                result = extract(path)
            self.assertStatus(result, "machine_readable")
            self.assertTrue(opened, path.name)
            self.assertEqual(zip_open.call_count, len(opened), path.name)

    def test_pptx_notes_outside_the_notes_folder_are_skipped(self):
        slide_rels = rels(("rId2", NOTES_REL, "../media/notes.xml"))
        path = build_pptx(self.dir / "bypass.pptx", {1: pptx_slide(["slide text"])},
                          extra={"ppt/slides/_rels/slide1.xml.rels": slide_rels,
                                 "ppt/media/notes.xml": pptx_notes("x" * 3 * MB, 1)})
        with record_member_opens() as opened:
            result = extract(path, max_file_bytes=1 * MB)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), [("slide 1", "slide text")])
        self.assertTrue(any("outside ppt/notesSlides/" in note for note in result.notes),
                        result.notes)
        self.assertNotIn("ppt/media/notes.xml", opened)

    def test_pptx_notes_inside_the_folder_count_toward_the_limit(self):
        path = build_pptx(self.dir / "big_notes.pptx", {1: pptx_slide(["slide text"])},
                          notes={1: (1, pptx_notes("x" * 3 * MB, 1))})
        with record_member_opens() as opened:
            result = extract(path, max_file_bytes=1 * MB)
        self.assertStatus(result, "unsupported")
        self.assertIn("above this reader's limit of 1,000,000 bytes", result.reason)
        self.assertNotIn("ppt/notesSlides/notesSlide1.xml", opened)

    def test_xlsx_part_that_is_not_xml_is_refused(self):
        strings = build_raw_xlsx(self.dir / "strings.xlsx",
                                 [("S", '<row r="1"><c r="A1" t="s"><v>0</v></c></row>')],
                                 strings="<si><t>hello</t></si>", strings_name="strings.bin")
        sheet = build_raw_xlsx(self.dir / "sheet.xlsx",
                               [("S", '<row r="1">' + inline_cell("A1", "hello") + "</row>")],
                               sheet_names=["worksheets/sheet1.bin"])
        for path, part in ((strings, "xl/strings.bin"), (sheet, "xl/worksheets/sheet1.bin")):
            with record_member_opens() as opened:
                result = extract(path)
            self.assertStatus(result, "unsupported")
            self.assertIn(part, result.reason)
            self.assertNotIn(part, opened)

    def test_xlsx_counts_the_parts_it_reads_and_nothing_else(self):
        sheet = '<row r="1"><c r="A1" t="s"><v>0</v></c></row>'
        big_strings = build_raw_xlsx(self.dir / "big_strings.xlsx", [("S", sheet)],
                                     strings="<si><t>hello</t></si>" + " " * 3 * MB)
        result = extract(big_strings, max_file_bytes=1 * MB)
        self.assertStatus(result, "unsupported")
        self.assertIn("above this reader's limit of 1,000,000 bytes", result.reason)

        media = build_raw_xlsx(self.dir / "media.xlsx", [("S", sheet)],
                               strings="<si><t>hello</t></si>",
                               extra={"xl/media/image1.png": os.urandom(2 * MB)})
        with record_member_opens() as opened:
            result = extract(media, max_file_bytes=1 * MB)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), [("S!A1", "hello")])
        self.assertNotIn("xl/media/image1.png", opened)

    def test_large_docx_with_media_reads_and_media_never_opens(self):
        path = build_raw_docx(self.dir / "photos.docx",
                              extra={"word/media/photo.jpeg": os.urandom(2 * MB)})
        with record_member_opens() as opened:
            result = extract(path, max_file_bytes=1 * MB)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), RICH_EXPECTED)
        self.assertFalse([name for name in opened if "/media/" in name], opened)

    def test_size_limit_is_unsupported_with_size_and_limit_in_every_family(self):
        import docx

        document = docx.Document()
        document.add_paragraph("x" * 500)
        docx_path = self.dir / "big.docx"
        document.save(docx_path)

        def legacy_reader(path):
            raise AssertionError("the reader ran on a file above the limit")

        paths = [
            self.write("big.xml", "<a>" + "x" * 500 + "</a>"),
            self.write("big.csv", "a,b\n" + "1,2\n" * 200),
            self.write("big.txt", "line\n" * 200),
            self.write("big.html", "<p>" + "x" * 500 + "</p>"),
            self.write("big.rtf", r"{\rtf1 " + "x" * 500 + "}"),
            self.write("big.json", '{"a": "' + "x" * 500 + '"}'),
            self.write("big.yaml", "a: " + "x" * 500 + "\n"),
            self.write("big.xls", OLE2_MAGIC + b"\x00" * 1000),
            build_xlsx(self.dir / "big.xlsx", {"S": {"A1": "x" * 500}}),
            docx_path,
            build_pptx(self.dir / "big.pptx", {1: pptx_slide(["x" * 500])}),
            build_odt(self.dir / "big.odt", odt_content(["x" * 500])),
            self.write("big.doc", OLE2_MAGIC + b"\x00" * 1000),
        ]
        for path in paths:
            result = extract(path, max_file_bytes=300, legacy_office_reader=legacy_reader)
            self.assertStatus(result, "unsupported")
            self.assertRegex(result.reason, r"[0-9][0-9,]* bytes, above this reader's "
                                            r"limit of 300 bytes", path.name)
            self.assertNotIn("zip bomb", result.reason)

    def test_stored_member_with_sizes_that_cannot_be_true_is_corrupted(self):
        path = self.dir / "stored.docx"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
            archive.writestr("word/document.xml", word_part("document", "<w:body/>"))
        inflate_declared_sizes(path, declared=5000)
        with mock.patch.object(zipfile.ZipFile, "open", autospec=True,
                               side_effect=AssertionError("a member was read")):
            result = extract(path)
        self.assertStatus(result, "corrupted")
        self.assertIn("cannot be true", result.reason)

    @needs_resource
    def test_notes_bypass_at_full_scale_stays_small(self):
        slide_rels = rels(("rId2", NOTES_REL, "../media/notes.xml"))
        base = build_pptx(self.dir / "base.pptx", {1: pptx_slide(["slide text"])},
                          extra={"ppt/slides/_rels/slide1.xml.rels": slide_rels})
        with zipfile.ZipFile(base) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        outside = write_zip_stream(self.dir / "outside.pptx", members,
                                   "ppt/media/notes.xml", b" " * (1 << 20), 60)
        inside_members = dict(members)
        inside_members["ppt/slides/_rels/slide1.xml.rels"] = rels(
            ("rId2", NOTES_REL, "../notesSlides/notesSlide1.xml"))
        inside = write_zip_stream(self.dir / "inside.pptx", inside_members,
                                  "ppt/notesSlides/notesSlide1.xml", b" " * (1 << 20), 60)
        report = extract_in_child(outside, timeout=60)
        self.assertEqual(report["status"], "machine_readable", report)
        self.assertEqual(report["first"], [["slide 1", "slide text"]])
        self.assertLess(report["peak_rss"], 150 * MB, report)
        self.assertLess(report["seconds"], 10, report)
        report = extract_in_child(inside, timeout=60)
        self.assertEqual(report["status"], "unsupported", report)
        self.assertIn("62,", report["reason"])
        self.assertLess(report["peak_rss"], 150 * MB, report)

    @needs_resource
    def test_workbook_bypass_at_full_scale_stays_small(self):
        sheet = '<row r="1"><c r="A1" t="s"><v>0</v></c></row>'
        base = build_raw_xlsx(self.dir / "base.xlsx", [("S", sheet)],
                              strings="<si><t>x</t></si>", strings_name="strings.bin")
        with zipfile.ZipFile(base) as archive:
            members = {name: archive.read(name) for name in archive.namelist()
                       if name != "xl/strings.bin"}
        path = write_zip_stream(self.dir / "strings_bin.xlsx", members, "xl/strings.bin",
                                b"<si><t>x</t></si>" * 4000, 1800,
                                head=f'<sst xmlns="{SHEET_NS}">'.encode(), tail=b"</sst>")
        report = extract_in_child(path, timeout=60)
        self.assertEqual(report["status"], "unsupported", report)
        self.assertIn("xl/strings.bin", report["reason"])
        self.assertLess(report["peak_rss"], 150 * MB, report)
        self.assertLess(report["seconds"], 10, report)


def io_bytes(data: bytes):
    import io

    return io.BytesIO(data)


# ---------------------------------------------------------------------------
# F3 and F5: streaming XML
# ---------------------------------------------------------------------------


class TestXmlStreaming(ReaderTestCase):
    def test_depth_cap_stops_with_a_note_and_partial(self):
        depth = doc_readers.MAX_XML_DEPTH
        deep = extract(self.write("deep.xml", "<a>t" * (depth + 44) + "</a>" * (depth + 44)))
        self.assertStatus(deep, "partial")
        self.assertIn(f"deeper than {depth} levels", deep.reason)
        self.assertEqual(len(deep.units), depth - 1)
        self.assertEqual(deep.units[0].location, "/a")
        self.assertEqual(deep.units[-1].location, "/a" * (depth - 1))

        exact = extract(self.write("exact.xml", "<a>t" * depth + "</a>" * depth))
        self.assertStatus(exact, "machine_readable")
        self.assertEqual(len(exact.units), depth)

    def test_sibling_index_is_known_before_the_later_sibling_is_read(self):
        result = extract(self.write("siblings.xml",
                                    "<r><a>one</a><b>two</b><a>three</a>"
                                    '<v name="x">four</v><v name="x">five</v><v>six</v></r>'))
        self.assertEqual(self.pairs(result), [
            ("/r/a[1]", "one"), ("/r/b", "two"), ("/r/a[2]", "three"),
            ("/r/v[@name='x'][1]/@name", "x"), ("/r/v[@name='x'][1]", "four"),
            ("/r/v[@name='x'][2]/@name", "x"), ("/r/v[@name='x'][2]", "five"),
            ("/r/v[3]", "six"),
        ])

    def test_max_units_stops_a_flat_file_early(self):
        path = self.write("flat.xml", "<r>" + "<v>x</v>" * 200_000 + "</r>")
        started = time.monotonic()
        result = extract(path, max_units=10)
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertStatus(result, "machine_readable")
        self.assertTrue(result.truncated)
        self.assertEqual(len(result.units), 10)

    def test_entities_in_a_utf16_file_are_refused(self):
        text = ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE a [<!ENTITY e "boom">]>'
                "<a>&e;</a>")
        result = extract(self.write("utf16.xml", text.encode("utf-16")))
        self.assertStatus(result, "corrupted", ENTITY_REASON)

    def test_wrong_declared_encoding_is_retried_once_on_a_bounded_sample(self):
        body = "".join(f"<v>Año {number}</v>" for number in range(20_000))
        raw = ('<?xml version="1.0" encoding="UTF-8"?><r>' + body + "</r>").encode("cp1252")
        good = self.write("declared.xml", raw)
        cut = self.write("cut.xml", raw[:-len(b"</r>")])
        real_iter = doc_readers._iter_xml
        real_decode = doc_readers._readability.decode_text
        for path, status in ((good, "machine_readable"), (cut, "corrupted")):
            sizes: list[int] = []

            def spy_decode(data):
                sizes.append(len(data))
                return real_decode(data)

            with mock.patch.object(doc_readers, "DETECTION_SAMPLE_BYTES", 50_000), \
                    mock.patch.object(doc_readers, "_iter_xml", side_effect=real_iter) as passes, \
                    mock.patch.object(doc_readers._readability, "decode_text",
                                      side_effect=spy_decode):
                result = extract(path, max_units=100_000)
            self.assertStatus(result, status)
            self.assertEqual(passes.call_count, 2, path.name)
            self.assertTrue(sizes)
            self.assertLessEqual(max(sizes), 50_000)
        self.assertTrue(len(raw) > 5 * 50_000)

    def test_valid_utf8_with_a_syntax_error_is_not_retried(self):
        path = self.write("syntax.xml", "<r>" + "<v>ok</v>" * 1000 + "</q>")
        with mock.patch.object(doc_readers, "_iter_xml",
                               side_effect=doc_readers._iter_xml) as passes, \
                mock.patch.object(doc_readers._readability, "decode_text") as decode:
            result = extract(path)
        self.assertStatus(result, "corrupted")
        self.assertEqual(passes.call_count, 1)
        decode.assert_not_called()

    @needs_resource
    def test_60k_deep_chain_without_text_keeps_memory_flat(self):
        tag = "variableDescriptionGroupX"
        path = self.write("chain.xml", f"<{tag}>" * 60_000 + f"</{tag}>" * 60_000)
        report = extract_in_child(path, timeout=60)
        self.assertEqual(report["status"], "partial", report)
        self.assertLess(report["peak_rss"], 120 * MB, report)
        self.assertLess(report["seconds"], 5, report)

        short = self.write("short_chain.xml", "<a>" * 2_000_000 + "</a>" * 2_000_000)
        report = extract_in_child(short, timeout=60)
        self.assertEqual(report["status"], "partial", report)
        self.assertLess(report["peak_rss"], 120 * MB, report)

    @needs_resource
    def test_45mb_flat_xml_stops_at_max_units_with_little_memory(self):
        path = self.dir / "flat45.xml"
        with path.open("wb") as handle:
            handle.write(b"<r>")
            for _ in range(560):
                handle.write(b"<v>x</v>" * 10_000)
            handle.write(b"</r>")
        report = extract_in_child(path, timeout=60)
        self.assertEqual(report["status"], "machine_readable", report)
        self.assertTrue(report["truncated"])
        self.assertLess(report["peak_rss"], 120 * MB, report)
        self.assertLess(report["seconds"], 5, report)


# ---------------------------------------------------------------------------
# F4 and F11: sheets
# ---------------------------------------------------------------------------


class TestSheetScan(ReaderTestCase):
    def test_a_wide_row_skips_the_cells_after_the_row_limit(self):
        row1 = "".join(inline_cell(f"{letter}1", f"v{index}")
                       for index, letter in enumerate("ABCDEFGHIJ"))
        path = build_raw_xlsx(self.dir / "wide.xlsx", [
            ("S", f'<row r="1">{row1}</row><row r="2">{inline_cell("A2", "next row")}</row>'),
        ])
        with mock.patch.object(doc_readers, "MAX_ROW_CELLS_SCANNED", 4):
            result = extract(path)
        self.assertStatus(result, "machine_readable")
        self.assertTrue(result.truncated)
        self.assertEqual(self.pairs(result), [("S!A1", "v0"), ("S!B1", "v1"), ("S!C1", "v2"),
                                              ("S!D1", "v3"), ("S!A2", "next row")])
        self.assertTrue(any("more than 4 cells" in note for note in result.notes))

    def test_the_total_scan_limit_stops_the_workbook(self):
        rows = "".join(f'<row r="{r}">' + "".join(inline_cell(f"{c}{r}", f"{c}{r}")
                                                 for c in "ABC") + "</row>"
                       for r in (1, 2))
        path = build_raw_xlsx(self.dir / "total.xlsx", [("One", rows), ("Two", rows)])
        with mock.patch.object(doc_readers, "MAX_SHEET_CELLS_SCANNED", 6):
            result = extract(path)
        self.assertTrue(result.truncated)
        self.assertEqual(self.pairs(result), [("One!A1", "A1"), ("One!B1", "B1"),
                                              ("One!C1", "C1"), ("One!A2", "A2")])
        self.assertTrue(any("after scanning 6 cells and rows" in note for note in result.notes))

    def test_only_empty_cells_past_a_limit_is_partial_and_not_empty(self):
        cells = '<c r="A1"/>' * 10
        path = build_raw_xlsx(self.dir / "blank_wide.xlsx", [("S", f'<row r="1">{cells}</row>')])
        with mock.patch.object(doc_readers, "MAX_ROW_CELLS_SCANNED", 4):
            result = extract(path)
        self.assertStatus(result, "partial")
        self.assertTrue(result.truncated)
        self.assertStatus(extract(path), "empty", NO_TEXT_REASON)

    def test_cells_without_references_keep_their_columns(self):
        data = ('<row r="3"><c r="B3"/><c t="inlineStr"><is><t>third column</t></is></c>'
                '<c r="E3" t="inlineStr"><is><t>fifth</t></is></c>'
                '<c t="inlineStr"><is><t>sixth</t></is></c></row>')
        result = extract(build_raw_xlsx(self.dir / "refs.xlsx", [("S", data)]))
        self.assertEqual(self.pairs(result), [("S!C3", "third column"), ("S!E3", "fifth"),
                                              ("S!F3", "sixth")])

    def test_formulas_without_cached_values_read_as_formula_text(self):
        import openpyxl

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "calc"
        sheet["A1"] = 1
        sheet["A2"] = 2
        sheet["A3"] = "=SUM(A1:A2)"
        workbook.create_sheet("only formulas")["B2"] = '=CONCAT("Region ", 1)'
        path = self.dir / "formulas.xlsx"
        workbook.save(path)
        result = extract(path)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), [
            ("calc!A1", "1"), ("calc!A2", "2"), ("calc!A3", "formula: =SUM(A1:A2)"),
            ("'only formulas'!B2", 'formula: =CONCAT("Region ", 1)'),
        ])

    def test_cached_values_win_and_shared_formulas_translate(self):
        data = ('<row r="1"><c r="A1"><v>2</v></c><c r="B1"><f>A1*2</f><v>4</v></c>'
                '<c r="C1"><f t="shared" ref="C1:C2" si="0">A1+1</f></c></row>'
                '<row r="2"><c r="A2"><v>5</v></c><c r="C2"><f t="shared" si="0"/></c></row>')
        result = extract(build_raw_xlsx(self.dir / "shared.xlsx", [("S", data)]))
        self.assertEqual(self.pairs(result), [
            ("S!A1", "2"), ("S!B1", "4"), ("S!C1", "formula: =A1+1"),
            ("S!A2", "5"), ("S!C2", "formula: =A2+1"),
        ])

    @needs_resource
    def test_two_million_empty_cells_stop_at_the_real_scan_limit(self):
        base = build_raw_xlsx(self.dir / "base.xlsx", [("S", "")])
        with zipfile.ZipFile(base) as archive:
            members = {name: archive.read(name) for name in archive.namelist()
                       if name != "xl/worksheets/sheet1.xml"}
        path = write_zip_stream(
            self.dir / "empty_cells.xlsx", members, "xl/worksheets/sheet1.xml",
            b'<c r="A1"/>' * 10_000, 210,
            head=f'<worksheet xmlns="{SHEET_NS}"><sheetData><row r="1">'.encode(),
            tail=b"</row></sheetData></worksheet>")
        report = extract_in_child(path, timeout=120)
        self.assertEqual(report["status"], "partial", report)
        self.assertTrue(report["truncated"])
        self.assertTrue(any("2,000,000" in note for note in report["notes"]), report)
        self.assertLess(report["seconds"], 30, report)
        self.assertLess(report["peak_rss"], 150 * MB, report)


# ---------------------------------------------------------------------------
# F6, F9 and F10: Word packages
# ---------------------------------------------------------------------------


class TestWordPackage(ReaderTestCase):
    def test_every_text_container_reads_once_in_document_order(self):
        result = extract(build_raw_docx(self.dir / "rich.docx"))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), RICH_EXPECTED)
        text = self.all_text(result)
        for hidden in ("DELETED", "PAGE INSTRUCTION", "SEPARATOR TEXT"):
            self.assertNotIn(hidden, text)

    def test_the_main_part_comes_from_the_package_relationship(self):
        result = extract(build_raw_docx(self.dir / "renamed_main.docx",
                                        main="word/document2.xml"))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), RICH_EXPECTED)

    def test_a_broken_header_keeps_the_body_and_gives_partial(self):
        result = extract(build_raw_docx(self.dir / "bad_header.docx",
                                        header="<w:hdr><unclosed"))
        self.assertStatus(result, "partial")
        self.assertIn("header 1", result.reason)
        self.assertIn(("paragraph 1", "Title"), self.pairs(result))
        self.assertNotIn("header 1", [location for location, _ in self.pairs(result)])

    def test_a_main_part_that_is_not_word_is_corrupted(self):
        workbook = build_xlsx(self.dir / "book.xlsx", {"S": {"A1": "x"}})
        renamed = self.dir / "book.docx"
        renamed.write_bytes(workbook.read_bytes())
        result = extract(renamed)
        self.assertStatus(result, "corrupted")
        self.assertIn("xl/workbook.xml", result.reason)

    @needs_resource
    def test_45mb_of_paragraphs_streams_with_little_memory(self):
        base = build_raw_docx(self.dir / "base.docx", body=para(run("x")))
        with zipfile.ZipFile(base) as archive:
            members = {name: archive.read(name) for name in archive.namelist()
                       if name != "word/document.xml"}
        path = write_zip_stream(
            self.dir / "paragraphs.docx", members, "word/document.xml",
            b"<w:p><w:r><w:t>x</w:t></w:r></w:p>" * 1000, 1300,
            head=f'<w:document xmlns:w="{W_NS}"><w:body>'.encode(),
            tail=b"</w:body></w:document>")
        report = extract_in_child(path, timeout=60)
        self.assertEqual(report["status"], "machine_readable", report)
        self.assertTrue(report["truncated"])
        self.assertLess(report["peak_rss"], 120 * MB, report)
        self.assertLess(report["seconds"], 5, report)


# ---------------------------------------------------------------------------
# F8: slide order
# ---------------------------------------------------------------------------


class TestSlideOrder(ReaderTestCase):
    def test_slides_follow_the_presentation_list(self):
        path = build_pptx(self.dir / "reordered.pptx", {
            1: pptx_slide(["first part"]), 2: pptx_slide(["second part"]),
            3: pptx_slide(["third part"]),
        }, notes={1: (1, pptx_notes("notes of the first part", 1))}, order=[3, 1, 2])
        self.assertEqual(self.pairs(extract(path)), [
            ("slide 1", "third part"), ("slide 2", "first part"),
            ("slide 2 notes", "notes of the first part"), ("slide 3", "second part"),
        ])

    def test_slide_parts_the_list_does_not_name_are_skipped_with_a_note(self):
        path = build_pptx(self.dir / "deleted.pptx", {
            1: pptx_slide(["kept"]), 2: pptx_slide(["deleted slide"]),
        }, order=[1])
        result = extract(path)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), [("slide 1", "kept")])
        self.assertTrue(any("ppt/slides/slide2.xml" in note for note in result.notes),
                        result.notes)


# ---------------------------------------------------------------------------
# F7: the HTML head
# ---------------------------------------------------------------------------


class TestHtmlHead(ReaderTestCase):
    def test_the_head_ends_at_a_tag_that_head_does_not_allow(self):
        html = ("<!DOCTYPE html><html><head><meta charset=utf-8><title>HIDDEN</title>"
                "<link rel=stylesheet href=x.css><h1>Visible heading</h1>"
                "<p>Visible paragraph</p></html>")
        result = extract(self.write("implied.html", html))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), [
            ("block 1", "Visible heading"),
            ("h1 'Visible heading', block 2", "Visible paragraph"),
        ])

    def test_text_after_head_elements_starts_the_body(self):
        result = extract(self.write("text.html",
                                    "<head><title>HIDDEN</title>Visible text</head>"))
        self.assertEqual(self.all_text(result), "Visible text")

    def test_a_late_head_tag_hides_nothing(self):
        html = ("<html><head><title>HIDDEN</title></head><body><p>First</p>"
                "<head><p>Second</p></body></html>")
        result = extract(self.write("late.html", html))
        self.assertEqual([text for _, text in self.pairs(result)], ["First", "Second"])


# ---------------------------------------------------------------------------
# F12 and F13: delimited text
# ---------------------------------------------------------------------------


class TestDelimitedFixes(ReaderTestCase):
    def test_an_unterminated_quote_is_partial_and_names_the_row(self):
        result = extract(self.write("open_quote.csv", 'id,name\n1,"never closed\n2,Bob\n'))
        self.assertStatus(result, "partial")
        self.assertIn("row 2", result.reason)
        self.assertIn(("row 2, column 2 (header: name)", "never closed\n2,Bob"),
                      self.pairs(result))

    def test_a_closed_quote_with_a_line_break_stays_machine_readable(self):
        result = extract(self.write("closed_quote.csv",
                                    'id,note\n1,"line one\nline two"\n2,plain'))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result)[3:], [
            ("row 2, column 2 (header: note)", "line one\nline two"),
            ("row 3, column 1 (header: id)", "2"),
            ("row 3, column 2 (header: note)", "plain"),
        ])

    def test_semicolons_with_decimal_commas_are_sniffed(self):
        result = extract(self.write("euro.csv", "North;1,5;0,3\nSouth;2,7;0,4\nEast;3,1;0,9\n"))
        self.assertEqual(self.pairs(result)[:3], [
            ("row 1, column 1", "North"), ("row 1, column 2", "1,5"), ("row 1, column 3", "0,3"),
        ])
        self.assertEqual(len(result.units), 9)

    def test_a_first_row_that_looks_like_data_is_not_a_header(self):
        result = extract(self.write("data.csv", "Male,Urban,Employed\nFemale,Rural,Unemployed\n"))
        self.assertFalse(any("header" in location for location, _ in self.pairs(result)))
        # The same shapes under a real header still get the header.
        result = extract(self.write("named.csv", "sex,area\nMale,Urban\nFemale,Rural\n"))
        self.assertIn(("row 2, column 1 (header: sex)", "Male"), self.pairs(result))


# ---------------------------------------------------------------------------
# F13: RTF shapes and ODT comments
# ---------------------------------------------------------------------------


class TestShapesAndComments(ReaderTestCase):
    def test_rtf_shape_text_is_read_once(self):
        rtf = (r"{\rtf1\ansi Before\par"
               r"{\shp{\*\shpinst\shpleft0{\sp{\sn shapeType}{\sv 202}}"
               r"{\shptxt \pard SHAPE TEXT\par}}{\shprslt RESULT COPY\par}}"
               r"After\par}")
        result = extract(self.write("shape.rtf", rtf, encoding="ascii"))
        self.assertEqual(self.pairs(result), [
            ("paragraph 1", "Before"), ("paragraph 2", "SHAPE TEXT"), ("paragraph 3", "After"),
        ])
        for hidden in ("RESULT COPY", "shapeType", "202"):
            self.assertNotIn(hidden, self.all_text(result))

    def test_odt_comment_is_its_own_unit_without_author_and_date(self):
        content = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            f'<office:document-content xmlns:office="{ODF_OFFICE}" xmlns:text="{ODF_TEXT}" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/"><office:body><office:text>'
            "<text:p>Before<office:annotation><dc:creator>Reviewer Name</dc:creator>"
            "<dc:date>2024-01-01T10:00:00</dc:date><text:p>First comment line</text:p>"
            "<text:p>Second line</text:p></office:annotation> after</text:p>"
            "<text:p>Next paragraph</text:p>"
            "</office:text></office:body></office:document-content>"
        )
        result = extract(build_odt(self.dir / "comment.odt", content))
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), [
            ("paragraph 1", "Before after"),
            ("comment in paragraph 1", "First comment line\nSecond line"),
            ("paragraph 2", "Next paragraph"),
        ])


# ---------------------------------------------------------------------------
# F5 and F14: decoding, statuses and caller errors
# ---------------------------------------------------------------------------


class TestDecodingAndStatuses(ReaderTestCase):
    def _decode_sizes(self):
        sizes: list[int] = []
        real = doc_readers._readability.decode_text

        def spy(data):
            sizes.append(len(data))
            return real(data)

        return sizes, mock.patch.object(doc_readers._readability, "decode_text",
                                        side_effect=spy)

    def test_large_text_detects_the_encoding_on_a_bounded_sample(self):
        line = "VALUE LABELS q2 1 'Café' 2 'Other'.\n".encode("cp1252")
        path = self.write("big.sps", line * (400_000 // len(line)))
        late = self.write("late.sps", b"plain ascii line\n" * 15_000 + line * 200)
        for target in (path, late):
            sizes, spy = self._decode_sizes()
            with mock.patch.object(doc_readers, "DETECTION_SAMPLE_BYTES", 50_000), spy:
                result = extract(target, max_chars=50_000_000, max_units=1_000_000)
            self.assertStatus(result, "machine_readable")
            self.assertIn("Café", self.all_text(result), target.name)
            self.assertTrue(sizes)
            self.assertLessEqual(max(sizes), 50_000, target.name)

    def test_yaml_above_its_limit_is_unsupported_without_parsing(self):
        import yaml

        path = self.write("big.yaml", "a: b\n" * (doc_readers.MAX_YAML_BYTES // 5 + 1))
        # CHANGED: the mock target was yaml.safe_load_all. The YAML reader now
        # walks yaml.parse events and never calls safe_load_all, so the old
        # mock would pass even if the file were parsed. The assertion is the
        # same: the parser is not called.
        with mock.patch.object(yaml, "parse") as parse:
            result = extract(path)
        parse.assert_not_called()
        self.assertStatus(result, "unsupported")
        self.assertIn("limit of 5,000,000 bytes", result.reason)

    def test_valid_deep_yaml_and_json_are_partial_and_not_corrupted(self):
        # PyYAML recurses in Python and fails near 330 levels. The json C
        # scanner in Python 3.12 accepts a few thousand levels, so the JSON
        # file nests deeper.
        def deep(depth: int) -> str:
            return "[" * depth + '"deep"' + "]" * depth

        for name, text, kind in (
                ("deep.yaml", f"top: kept\nnested: {deep(1200)}\n", "YAML"),
                ("deep.json", f'{{"top": "kept", "nested": {deep(20_000)}}}', "JSON")):
            result = extract(self.write(name, text))
            self.assertStatus(result, "partial")
            self.assertIn(f"the {kind} nests deeper than", result.reason)
            self.assertEqual(self.pairs(result), [("$.top", "kept")])

    def test_the_deep_fallback_reads_like_the_normal_parser(self):
        import yaml

        real_loads = json.loads

        def deep_loads(text, *args, **kwargs):
            if len(text) > 50:
                raise RecursionError("maximum recursion depth exceeded")
            return real_loads(text, *args, **kwargs)

        json_path = self.write("meta.json", json.dumps(STRUCTURED))
        with mock.patch.object(doc_readers.json, "loads", side_effect=deep_loads):
            result = extract(json_path)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), EXPECTED_STRUCTURED)

        yaml_path = self.write("meta.yaml", yaml.safe_dump(STRUCTURED, sort_keys=False))
        documents = self.write("two.yaml", "a: 1\nb: [x, y]\n---\nc: when\n")
        with mock.patch.object(yaml, "safe_load_all", side_effect=RecursionError()):
            result = extract(yaml_path)
            two = extract(documents)
        self.assertStatus(result, "machine_readable")
        self.assertEqual(self.pairs(result), EXPECTED_STRUCTURED)
        self.assertEqual(self.pairs(two), [
            ("document 1, $.a", "1"), ("document 1, $.b[0]", "x"),
            ("document 1, $.b[1]", "y"), ("document 2, $.c", "when"),
        ])

    def test_an_xls_that_is_html_or_tab_separated_text_is_read(self):
        html = self.write("portal.xls", "<html><body><table><tr><td>Region</td><td>Pop</td>"
                                        "</tr></table></body></html>")
        tabs = self.write("tabbed.xls", "Region\tPop\nNorth\t12\n")
        for path, kind in ((html, "html"), (tabs, "delimited")):
            result = extract(path)
            self.assertStatus(result, "machine_readable")
            self.assertEqual(result.family, "legacy_sheet")
            self.assertIn("Region", self.all_text(result))
            self.assertIn(f"the {kind} reader read it", result.notes[0])
        self.assertStatus(extract(self.write("junk.xls", b"not a workbook at all")),
                          "corrupted")

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                     "file permissions do not lock out this user")
    def test_a_file_without_read_permission_is_unsupported(self):
        path = self.write("locked.txt", "some text")
        os.chmod(path, 0)
        self.addCleanup(os.chmod, path, 0o644)
        result = extract(path)
        self.assertStatus(result, "unsupported",
                          "the file cannot be opened: permission denied")
        self.assertEqual(result.family, "text")

    def test_a_directory_is_unsupported(self):
        folder = self.dir / "folder.xml"
        folder.mkdir()
        self.assertStatus(extract(folder), "unsupported", doc_readers.DIRECTORY_REASON)

    def test_bad_keyword_values_raise_value_error_at_the_call(self):
        path = self.write("ok.txt", "text")
        for name in ("max_file_bytes", "max_units", "max_chars"):
            for value in (None, -1, 1.5, True, "10"):
                with self.assertRaises(ValueError, msg=f"{name}={value!r}"):
                    extract(path, **{name: value})
        with self.assertRaises(ValueError):
            extract(path, legacy_office_reader="not callable")
        self.assertStatus(extract(path, max_units=0), "machine_readable")

    @needs_resource
    def test_20mb_windows_1252_text_decodes_on_a_sample_in_bounded_time(self):
        line = "VALUE LABELS q2 1 'Café' 2 'Other'.\n".encode("cp1252")
        path = self.write("cp1252.sps", line * (20 * MB // len(line)))
        report = extract_in_child(path, timeout=120)
        self.assertEqual(report["status"], "machine_readable", report)
        self.assertIn("Café", report["first"][0][1])
        self.assertLess(report["seconds"], 30, report)
        self.assertLess(report["peak_rss"], 400 * MB, report)


if __name__ == "__main__":
    unittest.main()
