"""The doc check reads the formats that doc_readers reads, and says why a file is unreadable.

Before 2026-09-17 readability.rate rated a DDI .xml codebook, a .pptx, an .odt
and every other format outside .pdf, .txt, .csv, .dcf, .xlsx, .xlsm, .xls and
.docx as unsupported, with no reason. These tests prove the new behavior in
both directions:

  * every new extension rates machine_readable on a good file, and gets the
    right unreadable status with a specific reason on a damaged, encrypted
    (where the format has encryption), empty or unsupported file;
  * .doc and .ppt stay unsupported, get their own reason, and the doc check
    still offers to convert them;
  * explain gives a reason for every unreadable status of the old formats,
    and never changes their status (test_payload_pin.py pins their packets);
  * the text of a new format reaches the classifier packet with locations,
    and a .tsv keeps the sheet row and column limits;
  * the screen, the review table, the screen JSON and the readiness summary
    show the reason;
  * the chat's read_document reads the new formats and explains a failure,
    and it still shows .tsv, .md and .json as raw text, as at 6b92710.

No network and no model call: the classifier is a fake provider or a fake
client, and every fixture is built in a temporary folder.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import _support  # noqa: F401  (puts the module dir on sys.path)

sys.path.insert(0, str(_support.MODULE_DIR.parent / "readiness"))

import classifier_config  # noqa: E402
import classify  # noqa: E402
import doc_check  # noqa: E402
import doc_readers  # noqa: E402
import handover  # noqa: E402
import model_adapter  # noqa: E402
import readability  # noqa: E402
import run_read_path  # noqa: E402
from contracts import load_contracts  # noqa: E402
from test_doc_readers import (  # noqa: E402
    build_odt,
    build_pptx,
    odt_content,
    pptx_notes,
    pptx_slide,
)

OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

NEW_EXTENSIONS = {".xml", ".tsv", ".md", ".html", ".htm", ".asc", ".rtf",
                  ".odt", ".pptx", ".json", ".yaml", ".yml", ".do", ".ado",
                  ".dct", ".sps", ".sas"}

# A small DDI Codebook 2.5 file in the shape Nesstar Publisher exports: a
# document description, a study description, one data file and four
# variables, two of them with value labels.
DDI_CODEBOOK = """<?xml version="1.0" encoding="UTF-8"?>
<codeBook xmlns="ddi:codebook:2_5" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
          xsi:schemaLocation="ddi:codebook:2_5 http://www.ddialliance.org/Specification/DDI-Codebook/2.5/XMLSchema/codebook.xsd"
          version="2.5" ID="DDI_GEO_2024_LFS_v01_M" xml:lang="en">
  <docDscr>
    <citation>
      <titlStmt><titl>Labour Force Survey 2024</titl><IDNo>DDI_GEO_2024_LFS_v01_M</IDNo></titlStmt>
      <prodStmt><producer abbr="GeoStat">National Statistics Office of Georgia</producer></prodStmt>
    </citation>
  </docDscr>
  <stdyDscr>
    <citation>
      <titlStmt><titl>Labour Force Survey 2024</titl><altTitl>LFS 2024</altTitl><IDNo>GEO_2024_LFS_v01_M</IDNo></titlStmt>
    </citation>
    <stdyInfo><sumDscr><nation abbr="GEO">Georgia</nation><anlyUnit>Individuals aged 15 and older</anlyUnit></sumDscr></stdyInfo>
  </stdyDscr>
  <fileDscr ID="F1" URI="LFS2024_individual.dat">
    <fileTxt><fileName>LFS2024_individual</fileName><dimensns><caseQnty>48213</caseQnty><varQnty>4</varQnty></dimensns></fileTxt>
  </fileDscr>
  <dataDscr>
    <var ID="V1" name="HHID" files="F1" dcml="0" intrvl="discrete">
      <location StartPos="1" EndPos="8" width="8"/>
      <labl>Household identifier</labl>
      <varFormat type="numeric" schema="other"/>
    </var>
    <var ID="V2" name="AGE" files="F1" dcml="0" intrvl="contin">
      <location StartPos="9" EndPos="10" width="2"/>
      <labl>Age in completed years</labl>
      <qstn><qstnLit>How old is [NAME] in completed years?</qstnLit></qstn>
      <varFormat type="numeric" schema="other"/>
    </var>
    <var ID="V3" name="SEX" files="F1" dcml="0" intrvl="discrete">
      <location StartPos="11" EndPos="11" width="1"/>
      <labl>Sex of the household member</labl>
      <catgry><catValu>1</catValu><labl>Male</labl></catgry>
      <catgry><catValu>2</catValu><labl>Female</labl></catgry>
      <varFormat type="numeric" schema="other"/>
    </var>
    <var ID="V4" name="EMPSTAT" files="F1" dcml="0" intrvl="discrete">
      <location StartPos="12" EndPos="12" width="1"/>
      <labl>Labour force status</labl>
      <catgry><catValu>1</catValu><labl>Employed</labl></catgry>
      <catgry><catValu>2</catValu><labl>Unemployed</labl></catgry>
      <catgry><catValu>3</catValu><labl>Outside the labour force</labl></catgry>
      <catgry missing="Y"><catValu>9</catValu><labl>Not stated</labl></catgry>
      <varFormat type="numeric" schema="other"/>
    </var>
  </dataDscr>
</codeBook>
"""

VARIABLE_LABELS = ("Household identifier", "Age in completed years",
                   "Sex of the household member", "Labour force status")


def write(folder: Path, name: str, data: bytes | str) -> Path:
    path = folder / name
    path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    return path


def good_files(folder: Path) -> dict[str, Path]:
    """One readable file per new extension, with enough text to send."""
    syntax = ("* Labour Force Survey 2024 syntax file.\n"
              "* Builds the employment status variable from the questionnaire.\n")
    files = {
        ".xml": write(folder, "GEO_2024_LFS_codebook.xml", DDI_CODEBOOK),
        ".tsv": write(folder, "variables.tsv",
                      "name\tlabel\tquestion\nAGE\tAge in completed years\tQ4\n"
                      "SEX\tSex of the household member\tQ3\n"),
        ".md": write(folder, "notes.md",
                     "# Labour Force Survey 2024\n\nNotes on the sample design "
                     "and the weights of the survey.\n"),
        ".html": write(folder, "about.html",
                       "<html><head><title>LFS</title></head><body><h1>Labour "
                       "Force Survey 2024</h1><p>Methodology of the survey and "
                       "the sample design.</p></body></html>"),
        ".htm": write(folder, "about.htm",
                      "<html><body><h2>Interviewer manual</h2><p>How to fill in "
                      "the household roster for every member.</p></body></html>"),
        ".asc": write(folder, "layout.asc",
                      "AGE 9-10 Age in completed years\nSEX 11 Sex of the household member\n"),
        ".rtf": write(folder, "report.rtf",
                      r"{\rtf1\ansi Labour Force Survey 2024 annual report.\par "
                      r"Chapter 1 describes the labour market in the year.\par}"),
        ".odt": build_odt(folder / "manual.odt",
                          odt_content(["Interviewer manual for the Labour Force Survey",
                                       "Section 2: the household roster"])),
        ".pptx": build_pptx(folder / "training.pptx", {
            1: pptx_slide(["Labour Force Survey 2024", "Training for field staff"]),
            2: pptx_slide(["Who is employed", "Worked one hour or more last week"]),
        }, notes={1: (2, pptx_notes("Explain the one-hour rule with examples.", 2))}),
        ".json": write(folder, "metadata.json", json.dumps({
            "study": {"title": "Labour Force Survey 2024", "country": "Georgia"},
            "variables": [{"name": "AGE", "label": "Age in completed years"}]})),
        ".yaml": write(folder, "metadata.yaml",
                       "study:\n  title: Labour Force Survey 2024\n  country: Georgia\n"
                       "variables:\n  - name: AGE\n    label: Age in completed years\n"),
        ".yml": write(folder, "metadata.yml",
                      "study:\n  title: Labour Force Survey 2024\n  unit: individuals aged 15 and older\n"),
        ".do": write(folder, "build.do", syntax + "gen employed = (q10 == 1)\n"),
        ".ado": write(folder, "lfs_labels.ado",
                      "program define lfs_labels\n  label variable age \"Age in completed years\"\nend\n"),
        ".dct": write(folder, "layout.dct",
                      "dictionary {\n  _column(9) int age %2f \"Age in completed years\"\n}\n"),
        ".sps": write(folder, "build.sps", syntax + "COMPUTE employed = (q10 = 1).\n"),
        ".sas": write(folder, "build.sas", syntax + "data lfs; set raw; employed = (q10 = 1); run;\n"),
    }
    assert set(files) == NEW_EXTENSIONS
    return files


def corrupted_files(folder: Path) -> dict[str, tuple[Path, str]]:
    """One damaged file per new extension, and a phrase its reason holds."""
    not_text = b"\x00\x01\x02\x03" * 40
    files: dict[str, tuple[Path, str]] = {
        ".xml": (write(folder, "cut.xml", "<codeBook><dataDscr><var name='AGE'>"),
                 "the XML does not parse"),
        ".html": (write(folder, "bad.html", not_text), "do not decode as text"),
        ".htm": (write(folder, "bad.htm", not_text), "do not decode as text"),
        ".rtf": (write(folder, "bad.rtf", "Saved as RTF, but the header is gone."),
                 "not a valid RTF file"),
        ".odt": (write(folder, "bad.odt", "not a zip package"), "not a valid zip package"),
        ".pptx": (write(folder, "bad.pptx", "not a zip package"), "not a valid zip package"),
        ".json": (write(folder, "cut.json", '{"study": {"title": '), "the JSON does not parse"),
        ".yaml": (write(folder, "cut.yaml", "variables: [AGE, SEX\n"), "the YAML does not parse"),
        ".yml": (write(folder, "cut.yml", "variables: [AGE, SEX\n"), "the YAML does not parse"),
    }
    for ext in (".tsv", ".md", ".asc", ".do", ".ado", ".dct", ".sps", ".sas"):
        files[ext] = (write(folder, f"bad{ext}", not_text), "do not decode as text")
    assert set(files) == NEW_EXTENSIONS
    return files


def no_text_files(folder: Path) -> dict[str, Path]:
    """One well-formed file per new extension that holds no text."""
    files = {
        ".xml": write(folder, "blank.xml", "<codeBook><dataDscr><var/></dataDscr></codeBook>"),
        ".html": write(folder, "blank.html", "<html><body><div></div></body></html>"),
        ".htm": write(folder, "blank.htm", "<html><body><p> </p></body></html>"),
        ".rtf": write(folder, "blank.rtf", r"{\rtf1\ansi{\fonttbl{\f0 Arial;}}\par}"),
        ".odt": build_odt(folder / "blank.odt", odt_content(["", "  "])),
        ".pptx": build_pptx(folder / "blank.pptx", {1: pptx_slide([])}),
        ".json": write(folder, "blank.json", '{"a": [], "b": {}, "c": null}'),
        ".yaml": write(folder, "blank.yaml", "a: []\nb: {}\n"),
        ".yml": write(folder, "blank.yml", "a: null\n"),
    }
    for ext in (".tsv", ".md", ".asc", ".do", ".ado", ".dct", ".sps", ".sas"):
        files[ext] = write(folder, f"blank{ext}", " \n\t\n")
    assert set(files) == NEW_EXTENSIONS
    return files


class FolderCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def assertExplained(self, path: Path, status: str, phrase: str | None = None):
        got_status, reason = readability.explain(path)
        self.assertEqual(got_status, status, f"{path.name}: {reason}")
        self.assertEqual(readability.rate(path), got_status, path.name)
        self.assertTrue(reason.strip(), path.name)
        if phrase is not None:
            self.assertIn(phrase, reason, path.name)
        return reason


# ---------------------------------------------------------------------------
# readability: statuses and reasons
# ---------------------------------------------------------------------------


class TestNewExtensionsRate(FolderCase):
    def test_the_new_extensions_are_supported(self):
        self.assertEqual(readability.READER_EXTENSIONS, NEW_EXTENSIONS)
        self.assertLessEqual(NEW_EXTENSIONS, readability.SUPPORTED_EXTENSIONS)

    def test_the_reader_set_is_doc_readers_minus_the_old_families(self):
        old = (readability.PDF_EXTENSIONS | readability.TEXT_EXTENSIONS
               | readability.SHEET_EXTENSIONS | readability.LEGACY_SHEET_EXTENSIONS
               | readability.WORD_EXTENSIONS)
        self.assertEqual(
            readability.READER_EXTENSIONS,
            set(doc_readers.SUPPORTED_EXTENSIONS) - old
            - readability.LEGACY_OFFICE_EXTENSIONS)

    def test_a_good_file_of_every_new_extension_is_machine_readable(self):
        for ext, path in sorted(good_files(self.dir).items()):
            with self.subTest(ext=ext):
                self.assertExplained(path, "machine_readable")

    def test_a_damaged_file_is_corrupted_with_the_parser_reason(self):
        for ext, (path, phrase) in sorted(corrupted_files(self.dir).items()):
            with self.subTest(ext=ext):
                self.assertExplained(path, "corrupted", phrase)

    def test_an_encrypted_odt_and_pptx_are_encrypted(self):
        # .odt and .pptx are the only new formats with a password lock. The
        # text formats have no encryption, so they have no encrypted case.
        odt = build_odt(self.dir / "locked.odt", odt_content(["secret"]), encrypted=True)
        pptx = write(self.dir, "locked.pptx", OLE2_MAGIC + b"\x00" * 600
                     + "EncryptionInfo".encode("utf-16-le") + b"\x00" * 600)
        self.assertExplained(odt, "encrypted", "password protected")
        self.assertExplained(pptx, "encrypted", "password protected")

    def test_a_zero_byte_file_is_empty(self):
        for ext in sorted(NEW_EXTENSIONS):
            with self.subTest(ext=ext):
                path = write(self.dir, f"zero{ext}", b"")
                self.assertExplained(path, "empty", "0 bytes")

    def test_a_file_without_text_is_empty_with_the_no_text_reason(self):
        for ext, path in sorted(no_text_files(self.dir).items()):
            with self.subTest(ext=ext):
                self.assertExplained(path, "empty", "no extractable text")

    def test_a_yaml_file_above_the_reader_limit_is_unsupported_with_its_size(self):
        big = write(self.dir, "huge.yaml",
                    "a: b\n" * (doc_readers.MAX_YAML_BYTES // 5 + 1))
        reason = self.assertExplained(big, "unsupported", "above this reader's limit")
        self.assertIn(f"{doc_readers.MAX_YAML_BYTES:,}", reason)

    def test_the_rating_stops_early_on_a_large_file_and_says_so(self):
        body = "".join(f'<var name="V{n}"><labl>Label {n}</labl></var>' for n in range(5000))
        path = write(self.dir, "large.xml", f"<codeBook><dataDscr>{body}</dataDscr></codeBook>")
        self.assertExplained(path, "machine_readable",
                             f"the first {readability.RATE_MAX_UNITS} units")

    def test_a_partial_file_rates_partial_and_is_not_unreadable(self):
        path = build_pptx(self.dir / "half.pptx", {
            1: pptx_slide(["Readable slide"]), 2: "<p:sld><broken",
        })
        self.assertExplained(path, "partial", "did not parse")
        self.assertFalse(load_contracts().is_unreadable_status("partial"))


class TestLegacyOfficeStaysUnsupported(FolderCase):
    def test_doc_and_ppt_are_unsupported_with_their_own_reason(self):
        doc = write(self.dir, "Industry_code.doc", OLE2_MAGIC + b"\x00" * 64)
        ppt = write(self.dir, "training.ppt", OLE2_MAGIC + b"\x00" * 64)
        self.assertExplained(doc, "unsupported", "a legacy Word file (.doc)")
        self.assertExplained(ppt, "unsupported", "a legacy PowerPoint file (.ppt)")
        self.assertNotIn(".doc", readability.SUPPORTED_EXTENSIONS)
        self.assertNotIn(".ppt", readability.SUPPORTED_EXTENSIONS)

    def test_the_doc_check_still_offers_to_convert_doc_and_ppt(self):
        write(self.dir, "Industry_code.doc", OLE2_MAGIC + b"\x00" * 64)
        write(self.dir, "training.ppt", OLE2_MAGIC + b"\x00" * 64)
        offered = {source.name: target.name
                   for source, target in doc_check.convertible_documents(self.dir)}
        self.assertEqual(offered, {"Industry_code.doc": "Industry_code.docx",
                                   "training.ppt": "training.pdf"})

    def test_a_readable_rtf_is_not_offered_and_a_damaged_one_is(self):
        good_files(self.dir)
        write(self.dir, "damaged.rtf", "Saved as RTF, but the header is gone.")
        write(self.dir, "damaged.odt", "not a zip package")
        offered = sorted(source.name for source, _ in doc_check.convertible_documents(self.dir))
        self.assertEqual(offered, ["damaged.odt", "damaged.rtf"])

    def test_other_unsupported_files_name_their_extension(self):
        self.assertExplained(write(self.dir, "notes.xyz", "x"), "unsupported",
                             "no reader handles the .xyz extension")
        self.assertExplained(write(self.dir, "scan.png", b"\x89PNG"), "unsupported",
                             "does not run OCR")
        self.assertExplained(write(self.dir, "README", "x"), "unsupported",
                             "no extension")


class TestOldFormatsGetAReason(FolderCase):
    """explain gives each unreadable status of the old formats a reason."""

    def test_the_committed_pdf_fixtures(self):
        doc = _support.DOC_DIR
        self.assertExplained(doc / "broken.pdf", "corrupted", "the PDF does not open")
        self.assertExplained(doc / "encrypted.pdf", "encrypted", "password protected")
        self.assertExplained(doc / "empty.pdf", "empty", "0 bytes")
        self.assertExplained(doc / "scanned_form.pdf", "image_scan", "no page has a text layer")
        self.assertExplained(doc / "notes.xyz", "unsupported", ".xyz")

    def test_damaged_office_and_text_files(self):
        not_zip = "this is not a zip package"
        self.assertExplained(write(self.dir, "bad.xlsx", not_zip), "corrupted",
                             "the workbook does not open")
        self.assertExplained(write(self.dir, "bad.xls", not_zip), "corrupted",
                             "the workbook does not open")
        self.assertExplained(write(self.dir, "bad.docx", not_zip), "corrupted",
                             "not a valid .docx")
        self.assertExplained(write(self.dir, "bad.txt", b"\x00\x01\x02\x03" * 40),
                             "corrupted", "do not decode as text")
        self.assertExplained(write(self.dir, "blank.csv", " \n "), "empty", "white space")

    def test_an_ole2_workbook_says_whether_an_encryption_stream_was_found(self):
        # The status stays encrypted for both, as before. The reason tells
        # a real lock from a legacy file saved under a new extension.
        locked = write(self.dir, "locked.xlsx", OLE2_MAGIC + b"\x00" * 600
                       + "EncryptionInfo".encode("utf-16-le") + b"\x00" * 600)
        renamed = write(self.dir, "renamed.docx", OLE2_MAGIC + b"\x00" * 600)
        self.assertExplained(locked, "encrypted", "password protected")
        reason = self.assertExplained(renamed, "encrypted", "no encryption stream was found")
        self.assertIn("legacy binary file", reason)

    def test_a_reason_never_names_the_folder(self):
        _, reason = readability.explain(write(self.dir, "bad.docx", "not a zip"))
        self.assertNotIn(str(self.dir), reason)


# ---------------------------------------------------------------------------
# handover: the classifier packet
# ---------------------------------------------------------------------------


CONFIG = classifier_config.default_config()


def packet_for(path: Path, config=CONFIG) -> dict:
    return handover.build_packet(path, readability.rate(path), survey_id="GEO_2024_LFS",
                                 folder_context="master", config=config)


class TestLocatedPackets(FolderCase):
    def test_the_ddi_codebook_reaches_the_packet_with_its_variable_labels(self):
        packet = packet_for(write(self.dir, "GEO_2024_LFS_codebook.xml", DDI_CODEBOOK))
        self.assertTrue(packet["buildable"], packet["unbuildable_reason"])
        self.assertEqual(packet["payload_kind"], handover.KIND_TEXT)
        text = packet["content"]["text"]
        for label in VARIABLE_LABELS:
            self.assertIn(label, text)
        self.assertIn("[/codeBook/dataDscr/var[@name='AGE']/labl] Age in completed years", text)
        self.assertIn("[/codeBook/dataDscr/var[@name='SEX']/catgry[2]/labl] Female", text)
        self.assertIn("starts with its location in the file", packet["content"]["label"])
        block = handover.to_content_blocks(packet)[0]["text"]
        self.assertIn("Labour force status", block)

    def test_every_new_extension_builds_a_located_text_packet(self):
        for ext, path in sorted(good_files(self.dir).items()):
            with self.subTest(ext=ext):
                packet = packet_for(path)
                self.assertTrue(packet["buildable"], packet["unbuildable_reason"])
                text = packet["content"]["text"]
                lines = [line for line in text.splitlines() if line.startswith("[")]
                self.assertTrue(lines, text)
                self.assertRegex(text, r"^\[[^\]]+\] ")
                self.assertLessEqual(len(text), CONFIG.converter.text_max_chars)
                self.assertEqual(packet["content"]["chars"], len(text))

    def test_a_tsv_keeps_the_sheet_row_and_column_limits(self):
        rows = ["\t".join(f"h{col}" for col in range(1, 31))]
        rows += ["\t".join(f"r{row}c{col}" for col in range(1, 31)) for row in range(2, 61)]
        path = write(self.dir, "wide.tsv", "\n".join(rows) + "\n")
        packet = packet_for(path)
        text = packet["content"]["text"]
        settings = handover.converter_settings_from_config(CONFIG)
        cells = re.findall(r"^\[row (\d+), column (\d+)", text, flags=re.MULTILINE)
        self.assertTrue(cells)
        self.assertLessEqual(max(int(row) for row, _ in cells), settings.sheet_max_rows)
        self.assertLessEqual(max(int(col) for _, col in cells), settings.sheet_max_cols)
        self.assertEqual(len(cells), settings.sheet_max_rows * settings.sheet_max_cols)
        self.assertIn("r30c20", text)
        self.assertNotIn("r31c1", text)
        self.assertNotIn("r2c21", text)
        self.assertTrue(any("first 30 rows and 20 columns" in note for note in packet["notes"]))
        # The same table as a .csv sends every one of these cells and more.
        csv_packet = packet_for(write(self.dir, "wide.csv", "\n".join(rows).replace("\t", ",") + "\n"))
        csv_cells = sum(len(line.split(",")) for line in csv_packet["content"]["text"].splitlines())
        self.assertLessEqual(len(cells), csv_cells)

    def test_a_small_tsv_sends_every_cell_without_a_limit_note(self):
        packet = packet_for(good_files(self.dir)[".tsv"])
        self.assertEqual(packet["notes"], [])
        self.assertIn("(header: label)] Age in completed years", packet["content"]["text"])

    def test_the_text_limit_cuts_with_notes(self):
        lines = "\n".join(f"Line {n} of the survey methodology note." for n in range(4000))
        path = write(self.dir, "long.md", lines)
        settings = handover.converter_settings_from_config(CONFIG)
        packet = packet_for(path)
        self.assertTrue(packet["buildable"])
        self.assertLessEqual(len(packet["content"]["text"]), settings.text_max_chars)
        self.assertTrue(any("max_chars" in note for note in packet["notes"]), packet["notes"])
        self.assertIn("[note: the extraction stopped at one of its limits",
                      packet["content"]["text"])

    def test_one_huge_unit_still_sends_text(self):
        # 40 source lines make one unit, and here they fill the whole limit.
        path = write(self.dir, "wide.sps", "\n".join("x" * 2000 for _ in range(40)))
        packet = packet_for(path)
        text = packet["content"]["text"]
        self.assertTrue(packet["buildable"], packet["unbuildable_reason"])
        self.assertIn("[lines 1-40] xxxx", text)
        self.assertLessEqual(len(text), CONFIG.converter.text_max_chars)
        self.assertTrue(any("cut the first text unit" in note for note in packet["notes"]))

    def test_a_partial_file_sends_what_parsed_and_says_so(self):
        path = build_pptx(self.dir / "half.pptx", {
            1: pptx_slide(["Labour Force Survey 2024 training deck for field staff"]),
            2: "<p:sld><broken",
        })
        packet = packet_for(path)
        self.assertEqual(packet["readability_status"], "partial")
        self.assertTrue(packet["buildable"], packet["unbuildable_reason"])
        self.assertIn("[slide 1] Labour Force Survey 2024", packet["content"]["text"])
        self.assertTrue(any(note.startswith("partial: ") for note in packet["notes"]))

    def test_locations_do_not_count_as_substantive_text(self):
        body = "<a><b><c><d><e><f><g><h>ok</h></g></f></e></d></c></b></a>"
        packet = packet_for(write(self.dir, "tiny.xml", body))
        self.assertFalse(packet["buildable"])
        self.assertIn("no substantive text", packet["unbuildable_reason"])

    def test_an_unreadable_new_file_never_builds_a_packet(self):
        path = write(self.dir, "cut.json", '{"a": ')
        packet = handover.build_packet(path, "machine_readable", config=CONFIG)
        self.assertFalse(packet["buildable"])
        self.assertIn("corrupted: the JSON does not parse", packet["unbuildable_reason"])

    def test_the_fake_adapter_request_carries_the_located_ddi_text(self):
        packet = packet_for(write(self.dir, "GEO_2024_LFS_codebook.xml", DDI_CODEBOOK))
        adapter = model_adapter.ModelAdapter(CONFIG, load_contracts(), client=object())
        request = adapter.build_request(packet)
        blocks = request["messages"][0]["content"]
        document = blocks[1]["text"]
        self.assertTrue(document.startswith("[converted text from .xml"))
        for label in VARIABLE_LABELS:
            self.assertIn(label, document)
        context = json.loads(blocks[2]["text"])
        self.assertEqual(context["extension"], ".xml")
        self.assertEqual(context["readability_status"], "machine_readable")


# ---------------------------------------------------------------------------
# the read path, the screen and the reports
# ---------------------------------------------------------------------------


CODEBOOK_ANSWER = {
    "current_file_name": "GEO_2024_LFS_codebook.xml",
    "readability_status": "machine_readable",
    "survey_identifier_determined": True,
    "survey_identifier": "GEO_2024_LFS",
    "document_year_stated": 2024,
    "destination": "Technical",
    "type_code": "codebook",
    "descriptor": "Main",
    "certainty": "sure",
    "evidence": [{"decision": "type_code", "location": "dataDscr",
                  "finding": "Variables with labels and value codes."}],
}


class RecordingProvider:
    """A provider that wants packets, records them, and calls nothing."""

    name = "recording"
    wants_packets = True
    cached_only = False

    def __init__(self):
        self.packets: dict[str, dict] = {}

    def prefetch(self, packets):
        for packet in packets:
            self.packets[packet["current_file_name"]] = packet

    def misses(self, packets):
        return []

    def get(self, packet):
        name = packet["current_file_name"] if isinstance(packet, dict) else packet
        return dict(CODEBOOK_ANSWER, current_file_name=name)


class TestTheReasonReachesEveryReport(FolderCase):
    def setUp(self):
        super().setUp()
        self.doc = self.dir / "GEO_2024_LFS_V01_M" / "Doc"
        self.doc.mkdir(parents=True)
        write(self.doc, "GEO_2024_LFS_codebook.xml", DDI_CODEBOOK)
        write(self.doc, "cut.xml", "<codeBook><dataDscr><var name='AGE'>")
        build_odt(self.doc / "locked.odt", odt_content(["secret"]), encrypted=True)
        write(self.doc, "Industry_code.doc", OLE2_MAGIC + b"\x00" * 64)
        write(self.doc, "blank.json", "{}")
        self.contracts = load_contracts()
        self.provider = RecordingProvider()
        self.result = run_read_path.run_read_path(
            self.doc, None, self.contracts, "RUN", "1970-01-01T00:00:00Z",
            config=CONFIG, provider=self.provider)
        self.rows = {row["original_filename"]: row for row in self.result.rows}

    EXPECTED = {
        "cut.xml": ("corrupted", "Corrupted: the XML does not parse"),
        "locked.odt": ("encrypted", "Encrypted: the document is password protected"),
        "Industry_code.doc": ("unsupported",
                              "Unsupported: a legacy Word file (.doc), and no reader "
                              "on this machine opens it. Save it as .docx"),
        "blank.json": ("empty", "Empty: the file opened, and it holds no extractable text"),
    }

    def test_the_ddi_codebook_is_sent_with_its_variable_labels(self):
        self.assertEqual(set(self.provider.packets), {"GEO_2024_LFS_codebook.xml"})
        text = self.provider.packets["GEO_2024_LFS_codebook.xml"]["content"]["text"]
        for label in VARIABLE_LABELS:
            self.assertIn(label, text)
        row = self.rows["GEO_2024_LFS_codebook.xml"]
        self.assertEqual(row["readability_status"], "machine_readable")
        self.assertEqual(row["type"], "codebook")

    def test_the_review_table_carries_the_reason(self):
        table = {row["original_filename"]: row
                 for row in csv.DictReader(io.StringIO(self.result.render.csv))}
        for name, (status, phrase) in self.EXPECTED.items():
            with self.subTest(file=name):
                self.assertEqual(table[name]["readability_status"], status)
                self.assertIn(phrase, table[name]["evidence_summary"])
                self.assertIn(phrase, self.result.render.markdown)
        audit = {entry["file"]: entry for entry in self.result.render.audit_entries}
        self.assertIn("Corrupted: the XML does not parse", audit["cut.xml"]["review_reason"])

    def test_the_screen_and_its_json_show_the_reason(self):
        out = io.StringIO()
        with redirect_stdout(out):
            doc_check.terminal_report(self.result.manifest, self.result.rows,
                                      self.result.summary, self.contracts, self.doc,
                                      save_to=self.dir)
        shown = " ".join(out.getvalue().split())
        screen = json.loads((self.dir / doc_check.SCREEN_FILENAME).read_text())
        notes = " ".join(screen["notes"].values())
        for name, (status, phrase) in self.EXPECTED.items():
            with self.subTest(file=name):
                self.assertIn(phrase, shown)
                self.assertIn(phrase, notes)
                row = next(r for r in screen["rows"] if r["file"] == name)
                self.assertEqual(row["read"], doc_check.READ_CODES[status])
                self.assertIn(phrase, screen["notes"][str(row["note"])])

    def test_the_readiness_summary_shows_the_reason_beside_the_code(self):
        import run_readiness

        path = self.dir / "review_table.csv"
        path.write_text(self.result.render.csv, encoding="utf-8")
        _, _, detail = run_readiness.doc_review_row(path)
        why = dict((name, reason) for name, reason in detail)
        for name, (_, phrase) in self.EXPECTED.items():
            with self.subTest(file=name):
                self.assertIn("file_unreadable", why[name])
                self.assertIn(phrase, why[name])


class TestClassifyReason(unittest.TestCase):
    def test_the_reason_leads_and_the_remedy_follows(self):
        self.assertEqual(
            classify.unreadable_reason("a.pdf", "encrypted", "the PDF is password protected"),
            "Encrypted: the PDF is password protected. Remove the password and run again.")
        self.assertEqual(
            classify.unreadable_reason("a.xml", "corrupted", "the XML does not parse: x"),
            "Corrupted: the XML does not parse: x.")

    def test_without_a_reason_the_old_sentence_stays_and_lists_the_formats(self):
        self.assertEqual(classify.unreadable_reason("a.pdf", "corrupted"),
                         "The file is damaged and will not open.")
        sentence = classify.unreadable_reason("a.xyz", "unsupported")
        for ext in (".xml", ".pptx", ".pdf", ".dcf"):
            self.assertIn(ext, sentence)


# ---------------------------------------------------------------------------
# the chat's read_document
# ---------------------------------------------------------------------------


class TestReadDocument(FolderCase):
    def setUp(self):
        super().setUp()
        import survey_tools

        self.survey_tools = survey_tools
        self.root = self.dir / "GEO_2024_LFS_V01_M"
        self.doc = self.root / "Doc"
        self.doc.mkdir(parents=True)
        self.tools = survey_tools.SurveyTools(self.root)

    # CHANGED: the assertion expected every READER_EXTENSIONS format in
    # _LOCATED_EXTENSIONS. .tsv, .md and .json went back to the raw reader,
    # because the located reading drops true, false and null and shows fewer
    # rows of a table, so the expected set leaves them out, and the raw set
    # must hold them.
    RAW_IN_THE_CHAT = {".json", ".tsv", ".md"}

    def test_the_chat_reads_the_same_formats(self):
        self.assertEqual(self.survey_tools._LOCATED_EXTENSIONS,
                         (readability.READER_EXTENSIONS - self.RAW_IN_THE_CHAT)
                         | readability.LEGACY_OFFICE_EXTENSIONS)
        self.assertLessEqual(self.RAW_IN_THE_CHAT, self.survey_tools._RAW_TEXT_EXTENSIONS)
        self.assertFalse(self.survey_tools._LOCATED_EXTENSIONS
                         & self.survey_tools._RAW_TEXT_EXTENSIONS)

    def test_a_ddi_codebook_reads_with_locations(self):
        write(self.doc, "codebook.xml", DDI_CODEBOOK)
        out = self.tools.read_document("Doc/codebook.xml")
        self.assertIn('<document name="codebook.xml">', out)
        self.assertIn("[machine_readable: ", out)
        self.assertIn("[/codeBook/dataDscr/var[@name='EMPSTAT']/labl] Labour force status", out)

    # CHANGED: the loop expected located text for every new extension. It
    # now skips .json, .tsv and .md, which the chat reads as raw text again,
    # and checks that those three show their raw bytes.
    def test_every_new_extension_reads(self):
        for ext, path in sorted(good_files(self.doc).items()):
            with self.subTest(ext=ext):
                out = self.tools.read_document(f"Doc/{path.name}")
                self.assertIn(f'<document name="{path.name}">', out)
                if ext in self.RAW_IN_THE_CHAT:
                    self.assertEqual(out, f'<document name="{path.name}">\n'
                                          f'{path.read_text(encoding="utf-8")}\n</document>')
                    continue
                self.assertRegex(out, r"\n\[[^\]]+\] ")

    def test_a_file_that_does_not_read_gives_its_status_and_reason(self):
        write(self.doc, "cut.xml", "<codeBook><var name='AGE'>")
        write(self.doc, "zero.xml", b"")
        build_odt(self.doc / "locked.odt", odt_content(["secret"]), encrypted=True)
        self.assertEqual(
            self.tools.read_document("Doc/cut.xml"),
            "'Doc/cut.xml' cannot be read: corrupted: the XML does not parse: "
            "no element found: line 1, column 26.")
        self.assertIn("cannot be read: empty: the file is empty (0 bytes)",
                      self.tools.read_document("Doc/zero.xml"))
        self.assertIn("cannot be read: encrypted: the document is password protected",
                      self.tools.read_document("Doc/locked.odt"))

    # CHANGED: this test replaces test_a_broken_json_still_shows_its_raw_text_
    # below_the_reason, which expected a doc_readers reason above the raw
    # text. The chat reads .json as raw text again, so a broken file shows
    # its bytes as at 6b92710, with no reason line.
    def test_a_broken_json_shows_its_raw_text(self):
        write(self.doc, "cut.json", '{"study": "LFS", ')
        self.assertEqual(self.tools.read_document("Doc/cut.json"),
                         '<document name="cut.json">\n{"study": "LFS", \n</document>')

    def test_json_true_false_and_null_reach_the_chat_unchanged(self):
        # The doc_readers walk gives no unit for true, false or null. A
        # readiness output such as proposed_actions.json holds flags that the
        # agent must see, so the chat shows the raw JSON.
        flags = '{"converted": true, "archived": false, "error": null}'
        checks = json.dumps({"checks": [{"name": f"check{n}", "passed": False, "waived": None}
                                        for n in range(5)]})
        write(self.doc, "flags.json", flags)
        write(self.doc, "checks.json", checks)
        self.assertEqual(self.tools.read_document("Doc/flags.json"),
                         f'<document name="flags.json">\n{flags}\n</document>')
        out = self.tools.read_document("Doc/checks.json")
        self.assertEqual(out, f'<document name="checks.json">\n{checks}\n</document>')
        self.assertEqual(out.count('"passed": false'), 5)
        self.assertEqual(out.count('"waived": null'), 5)

    def test_a_large_tsv_shows_as_many_rows_as_at_6b92710(self):
        # 6b92710 showed the raw bytes up to the reply cap. A located reading
        # spends characters on every cell location and reaches fewer rows.
        rows = ["name\tlabel\tvalue"] + [f"v{n}\tLabel of variable {n}\t{n}"
                                          for n in range(1, 3001)]
        write(self.doc, "big.tsv", "\n".join(rows) + "\n")
        out = self.tools.read_document("Doc/big.tsv")
        self.assertFalse("[row " in out, out[:300])
        # The raw reply reaches row 655 of this table. A located reply of
        # the same length reaches about row 160.
        self.assertTrue("\nv600\tLabel of variable 600\t600\n" in out, out[-300:])
        self.assertLessEqual(len(out), self.survey_tools.MAX_TEXT_CHARS + 100)

    def test_a_first_unit_longer_than_the_reply_still_shows_its_text(self):
        # 40 syntax lines make one unit. Before the cut, render kept whole
        # units only, and the reply held only a note that the unit was cut.
        write(self.doc, "wide.sps", "\n".join("COMPUTE x = 1. " + "y" * 3000 for _ in range(40)))
        write(self.doc, "long.xml", "<codeBook><notes>" + "z" * 25_000 + "</notes></codeBook>")
        for name, marker in (("wide.sps", "[lines 1-40] COMPUTE x = 1. yyy"),
                             ("long.xml", "[/codeBook/notes] zzz")):
            with self.subTest(file=name):
                out = self.tools.read_document(f"Doc/{name}")
                self.assertIn(marker, out)
                self.assertIn("the reading stopped at its limit", out)
                self.assertLessEqual(len(out), self.survey_tools.MAX_TEXT_CHARS + 100)

    def test_the_chat_passes_the_scan_budget(self):
        # The text starts after the budget, so a reading within the budget
        # finds none. Without the budget the chat would walk the whole file.
        padding = "<pad/>" * (readability.SCAN_MAX_BYTES // 6 + 1000)
        write(self.doc, "late.xml", f"<codeBook>{padding}<titl>Late title</titl></codeBook>")
        out = self.tools.read_document("Doc/late.xml")
        self.assertIn("[partial: the reader stopped after scanning 2,000,000 bytes", out)
        self.assertNotIn("Late title", out)

    def test_doc_and_ppt_name_the_reason_and_convert_document(self):
        write(self.doc, "Industry_code.doc", OLE2_MAGIC + b"\x00" * 64)
        write(self.doc, "training.ppt", OLE2_MAGIC + b"\x00" * 64)
        doc = self.tools.read_document("Doc/Industry_code.doc")
        ppt = self.tools.read_document("Doc/training.ppt")
        self.assertIn("unsupported: a legacy Word file (.doc)", doc)
        self.assertIn("convert_document converts it to .docx", doc)
        self.assertIn("unsupported: a legacy PowerPoint file (.ppt)", ppt)
        self.assertIn("convert_document converts it to .pdf", ppt)
        write(self.doc, "zero.doc", b"")
        zero = self.tools.read_document("Doc/zero.doc")
        self.assertIn("cannot be read: empty: the file is empty (0 bytes).", zero)
        self.assertNotIn("convert_document", zero)

    def test_the_output_stays_within_the_tool_limit(self):
        body = "".join(f'<var name="V{n}"><labl>Label number {n}</labl></var>' for n in range(20000))
        write(self.doc, "big.xml", f"<codeBook><dataDscr>{body}</dataDscr></codeBook>")
        out = self.tools.read_document("Doc/big.xml")
        limit = self.survey_tools.MAX_TEXT_CHARS
        self.assertLessEqual(len(out), limit + 100)
        self.assertIn("the reading stopped at its limit", out)
        self.assertIn("[note: the render cut", out)
        self.assertTrue(out.rstrip().endswith("</document>"), out[-200:])

    def test_the_plain_text_formats_still_read_raw(self):
        write(self.doc, "note.txt", "questionnaire notes\n")
        out = self.tools.read_document("Doc/note.txt")
        self.assertEqual(out, '<document name="note.txt">\nquestionnaire notes\n\n</document>')


if __name__ == "__main__":
    unittest.main()
