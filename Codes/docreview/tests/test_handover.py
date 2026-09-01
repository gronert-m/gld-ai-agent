"""Tests for handover.py (the content packet) and the widened readability set.

No network is touched, and no model is called: handover.py only reads files and
builds dicts. The PDF cases use the committed fixtures; the non-PDF cases build
their files in a tmpdir, because the fixture Doc folder is PDFs plus one .xyz.
"""
from __future__ import annotations

import base64
import dataclasses
import io
import json
import random
import tempfile
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()

import classifier_config
import handover
import readability
from contracts import load_contracts
from handover import ConverterSettings, HandoverError, PagePolicy
from intake import FileRecord
from pypdf import PdfReader, PdfWriter
from vendored import sha256_file

DOC = _support.DOC_DIR
SURVEY_ID = "GEO_2024_LFS"

# handover.py keeps no defaults of its own: every page and converter number
# comes from classifier_config. A test that needs a policy therefore starts
# from the shipped config and replaces only the fields it is about.
CONFIG = classifier_config.default_config()


def page_policy(**overrides) -> PagePolicy:
    """The shipped page policy, with named fields replaced."""
    return dataclasses.replace(handover.page_policy_from_config(CONFIG), **overrides)


def converter_settings(**overrides) -> ConverterSettings:
    """The shipped converter settings, with named fields replaced."""
    return dataclasses.replace(
        handover.converter_settings_from_config(CONFIG), **overrides
    )


def dict_config(pages=None, converter=None) -> dict:
    """A full duck-typed config dict: the shipped values, with overrides.

    handover keeps no defaults, so a dict config must carry every key. An
    override of max_pages carries whole_document_max_pages with it unless that
    key is overridden separately, which is the same rule _build applies.
    """
    pages = dict(pages or {})
    if "max_pages" in pages and "whole_document_max_pages" not in pages:
        pages["whole_document_max_pages"] = pages["max_pages"]
    full_pages = {
        "max_pages": CONFIG.pages.max_pages,
        "strategy": CONFIG.pages.strategy,
        "whole_document_max_pages": CONFIG.pages.whole_document_max_pages,
        "first_n_pages": CONFIG.pages.first_n_pages,
        "include_last_page": CONFIG.pages.include_last_page,
        "max_attachment_bytes": CONFIG.pages.max_attachment_bytes,
    }
    full_pages.update(pages)
    full_converter = {
        "text_max_chars": CONFIG.converter.text_max_chars,
        "min_substantive_chars": CONFIG.converter.min_substantive_chars,
        "sheet_max_sheets": CONFIG.converter.sheet_max_sheets,
        "sheet_max_rows": CONFIG.converter.sheet_max_rows,
        "sheet_max_cols": CONFIG.converter.sheet_max_cols,
    }
    full_converter.update(converter or {})
    return {"pages": full_pages, "converter": full_converter}


def make_multipage_pdf(path: Path, pages: int) -> Path:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def record_for(path: Path) -> FileRecord:
    return FileRecord(
        path=str(path.resolve()),
        name=path.name,
        sha256=sha256_file(path),
        size=path.stat().st_size,
        ext=path.suffix.lower(),
    )


# ---------------------------------------------------------------------------
# select_pages (pure)
# ---------------------------------------------------------------------------


class TestSelectPages(unittest.TestCase):
    def test_small_doc_sends_whole_document(self):
        policy = page_policy(first_n_pages=5, whole_document_max_pages=8)
        self.assertEqual(handover.select_pages(4, policy), (1, 2, 3, 4))

    def test_first_n_plus_last(self):
        policy = page_policy(
            first_n_pages=5,
            include_last_page=True,
            whole_document_max_pages=6,
            max_pages_hard_cap=8,
        )
        self.assertEqual(handover.select_pages(40, policy), (1, 2, 3, 4, 5, 40))

    def test_last_page_is_not_duplicated_when_already_in_head(self):
        policy = page_policy(
            first_n_pages=6,
            include_last_page=True,
            whole_document_max_pages=5,
            max_pages_hard_cap=8,
        )
        selection = handover.select_pages(6, policy)
        self.assertEqual(selection, (1, 2, 3, 4, 5, 6))
        self.assertEqual(len(selection), len(set(selection)))

    def test_hard_cap_keeps_the_last_page(self):
        policy = page_policy(
            first_n_pages=5,
            include_last_page=True,
            whole_document_max_pages=6,
            max_pages_hard_cap=3,
        )
        self.assertEqual(handover.select_pages(40, policy), (1, 2, 40))

    def test_hard_cap_without_last_page_takes_the_head(self):
        policy = page_policy(
            first_n_pages=5,
            include_last_page=False,
            whole_document_max_pages=6,
            max_pages_hard_cap=3,
        )
        self.assertEqual(handover.select_pages(40, policy), (1, 2, 3))

    def test_sorted_unique_and_deterministic(self):
        policy = page_policy(
            first_n_pages=5,
            include_last_page=True,
            whole_document_max_pages=6,
            max_pages_hard_cap=8,
        )
        rng = random.Random(1234)
        for _ in range(200):
            total = rng.randint(1, 900)
            first = handover.select_pages(total, policy)
            second = handover.select_pages(total, policy)
            self.assertEqual(first, second)
            self.assertEqual(list(first), sorted(first))
            self.assertEqual(len(first), len(set(first)))
            self.assertTrue(all(1 <= page <= total for page in first))
            self.assertLessEqual(len(first), max(policy.max_pages_hard_cap, total))

    def test_zero_pages_raises(self):
        with self.assertRaises(HandoverError):
            handover.select_pages(0, page_policy())

    def test_format_page_selection_labels(self):
        self.assertEqual(handover.format_page_selection((1, 2, 3), 3), "whole document")
        self.assertEqual(handover.format_page_selection((1, 2, 3, 40), 40), "pages 1-3, 40")
        self.assertEqual(handover.format_page_selection((2,), 9), "pages 2")


# ---------------------------------------------------------------------------
# config resolution
# ---------------------------------------------------------------------------


class TestConfigResolution(unittest.TestCase):
    # handover.py no longer keeps defaults of its own: every page and converter
    # parameter comes from classifier_config, and a missing key is a loud
    # HandoverError instead of a silent fallback. The old lenient tests that
    # asserted the fallback behaviour are inverted below on purpose.

    def test_the_real_config_supplies_every_parameter(self):
        policy = handover.page_policy_from_config(CONFIG)
        self.assertEqual(policy.first_n_pages, 5)
        self.assertTrue(policy.include_last_page)
        self.assertEqual(policy.whole_document_max_pages, 12)
        self.assertEqual(policy.max_pages_hard_cap, 12)
        self.assertEqual(policy.max_attachment_bytes, 20_000_000)
        settings = handover.converter_settings_from_config(CONFIG)
        self.assertEqual(settings.text_max_chars, 40_000)
        self.assertEqual(settings.min_substantive_chars, 40)
        self.assertEqual(settings.sheet_max_sheets, 12)
        self.assertEqual(settings.sheet_max_rows, 30)
        self.assertEqual(settings.sheet_max_cols, 20)

    def test_a_missing_config_fails_loudly(self):
        with self.assertRaises(HandoverError):
            handover.page_policy_from_config(None)
        with self.assertRaises(HandoverError):
            handover.converter_settings_from_config(None)

    def test_a_missing_key_names_itself(self):
        partial = dict_config()
        del partial["pages"]["include_last_page"]
        with self.assertRaises(HandoverError) as caught:
            handover.page_policy_from_config(partial)
        self.assertIn("include_last_page", str(caught.exception))

    def test_a_wrong_type_fails_loudly(self):
        with self.assertRaises(HandoverError):
            handover.page_policy_from_config(
                dict_config(pages={"max_pages": "not a number"})
            )

    def test_max_pages_still_feeds_the_hard_cap(self):
        policy = handover.page_policy_from_config(
            dict_config(pages={"max_pages": 4, "first_n_pages": 2})
        )
        self.assertEqual(policy.whole_document_max_pages, 4)
        self.assertEqual(policy.max_pages_hard_cap, 4)
        self.assertEqual(policy.first_n_pages, 2)

    def test_policy_signature_is_stable(self):
        self.assertEqual(page_policy().signature(), page_policy().signature())
        self.assertNotEqual(
            page_policy().signature(), page_policy(first_n_pages=2).signature()
        )

    def test_strategy_all_sends_every_page_up_to_the_cap(self):
        # classifier_config.yaml documents "all" as "sends the whole document".
        # It used to be accepted by the loader and then ignored here, which made
        # it a config knob that silently did nothing.
        policy = handover.page_policy_from_config(
            dict_config(pages={"max_pages": 12, "strategy": "all"})
        )
        self.assertEqual(policy.first_n_pages, 12)
        # A 30-page document cannot be sent whole under a 12-page cap, so "all"
        # means as many leading pages as fit, with the tail still kept.
        self.assertEqual(
            list(handover.select_pages(30, policy)), list(range(1, 12)) + [30]
        )
        # A document that fits under the cap goes whole, as the config says.
        self.assertEqual(list(handover.select_pages(9, policy)), list(range(1, 10)))

    def test_strategy_first_and_last_keeps_the_leading_pages_plus_the_tail(self):
        policy = handover.page_policy_from_config(
            dict_config(pages={"max_pages": 12, "strategy": "first_and_last"})
        )
        self.assertEqual(policy.first_n_pages, 5)
        self.assertEqual(list(handover.select_pages(30, policy)), [1, 2, 3, 4, 5, 30])

    def test_the_real_config_object_drives_the_strategy(self):
        self.assertEqual(CONFIG.pages.strategy, "first_and_last")
        self.assertEqual(
            handover.page_policy_from_config(CONFIG).first_n_pages,
            CONFIG.pages.first_n_pages,
        )

    def test_build_packet_without_a_config_fails_loudly(self):
        # A missing config is a run-level bug. build_packet raises before it
        # reads any file, instead of marking one file unbuildable.
        path = DOC / "GEO_2024_LFS_household_questionnaire.pdf"
        with self.assertRaises(HandoverError) as caught:
            handover.build_packet(record_for(path), "machine_readable", SURVEY_ID, "master")
        self.assertIn("classifier_config", str(caught.exception))


# ---------------------------------------------------------------------------
# PDF handover (native document block)
# ---------------------------------------------------------------------------


class TestPdfHandover(unittest.TestCase):
    def test_whole_document_attaches_the_original_bytes(self):
        path = DOC / "GEO_2024_LFS_household_questionnaire.pdf"
        packet = handover.build_packet(record_for(path), "machine_readable", SURVEY_ID, "master", CONFIG)
        self.assertTrue(packet["buildable"])
        self.assertEqual(packet["payload_kind"], "document")
        self.assertEqual(packet["content"]["media_type"], "application/pdf")
        self.assertEqual(packet["content"]["label"], "whole document")
        self.assertEqual(packet["page_selection"], [1])
        self.assertEqual(packet["total_pages"], 1)
        self.assertEqual(base64.b64decode(packet["content"]["base64"]), path.read_bytes())

    def test_base64_has_no_newlines(self):
        path = DOC / "GEO_2024_LFS_annual_report_2024.pdf"
        packet = handover.build_packet(record_for(path), "machine_readable", SURVEY_ID, "master", CONFIG)
        self.assertNotIn("\n", packet["content"]["base64"])
        self.assertNotIn("\r", packet["content"]["base64"])

    def test_image_scan_pdf_still_reaches_the_model(self):
        # The whole point of the multimodal move: a scan is not a dead end.
        path = DOC / "scanned_form.pdf"
        self.assertEqual(readability.rate(path), "image_scan")
        packet = handover.build_packet(record_for(path), "image_scan", SURVEY_ID, "master", CONFIG)
        self.assertTrue(packet["buildable"])
        self.assertEqual(packet["payload_kind"], "document")
        self.assertTrue(packet["content"]["base64"])

    def test_subset_builds_a_smaller_pdf_with_exactly_the_selected_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_multipage_pdf(Path(tmp) / "multi.pdf", 12)
            config = dict_config(pages={"first_n_pages": 3, "max_pages": 6})
            packet = handover.build_packet(
                record_for(source), "image_scan", SURVEY_ID, "master", config
            )
            self.assertTrue(packet["buildable"])
            self.assertEqual(packet["total_pages"], 12)
            self.assertEqual(packet["page_selection"], [1, 2, 3, 12])
            self.assertEqual(packet["content"]["label"], "pages 1-3, 12")
            attached = base64.b64decode(packet["content"]["base64"])
            self.assertEqual(len(PdfReader(io.BytesIO(attached)).pages), 4)
            self.assertLess(len(attached), source.stat().st_size)
            self.assertTrue(any("sent 4 of 12 pages" in note for note in packet["notes"]))

    def test_packet_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_multipage_pdf(Path(tmp) / "multi.pdf", 12)
            config = dict_config(pages={"first_n_pages": 3, "max_pages": 6})
            first = handover.build_packet(record_for(source), "image_scan", SURVEY_ID, "master", config)
            second = handover.build_packet(record_for(source), "image_scan", SURVEY_ID, "master", config)
            self.assertEqual(first["digest"], second["digest"])
            self.assertEqual(first["page_selection"], second["page_selection"])
            self.assertEqual(first["content"]["base64"], second["content"]["base64"])

    def test_oversized_attachment_degrades_then_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_multipage_pdf(Path(tmp) / "multi.pdf", 12)
            # A byte budget nothing can meet: pages are dropped from the middle,
            # then the file is reported unbuildable rather than sent anyway.
            config = dict_config(
                pages={"first_n_pages": 5, "max_pages": 6, "max_attachment_bytes": 1}
            )
            packet = handover.build_packet(
                record_for(source), "image_scan", SURVEY_ID, "master", config
            )
            self.assertFalse(packet["buildable"])
            self.assertIn("attachment", packet["unbuildable_reason"])
            self.assertTrue(any("dropped page" in note for note in packet["notes"]))

    def test_broken_pdf_is_unbuildable_not_an_exception(self):
        packet = handover.build_packet(record_for(DOC / "broken.pdf"), "corrupted", SURVEY_ID, "master", CONFIG)
        self.assertFalse(packet["buildable"])
        self.assertEqual(packet["payload_kind"], "none")
        self.assertIsNone(packet["content"])
        self.assertTrue(packet["unbuildable_reason"])

    def test_encrypted_pdf_is_unbuildable(self):
        packet = handover.build_packet(
            record_for(DOC / "encrypted.pdf"), "encrypted", SURVEY_ID, "master", CONFIG
        )
        self.assertFalse(packet["buildable"])
        self.assertIn("encrypted", packet["unbuildable_reason"])

    def test_missing_file_is_unbuildable(self):
        packet = handover.build_packet(
            str(DOC / "does_not_exist.pdf"), "machine_readable", SURVEY_ID, "master", CONFIG
        )
        self.assertFalse(packet["buildable"])
        self.assertIn("not found", packet["unbuildable_reason"])


# ---------------------------------------------------------------------------
# the small non-PDF converter
# ---------------------------------------------------------------------------


class TestConverter(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def write_workbook(self, name="codes.xlsx", rows=5, sheets=("ISIC Rev.4", "Notes")):
        import openpyxl

        workbook = openpyxl.Workbook()
        workbook.remove(workbook.active)
        for sheet_name in sheets:
            sheet = workbook.create_sheet(sheet_name)
            sheet.append(["code", "label"])
            for index in range(rows):
                sheet.append([f"A{index}", f"Agriculture {index}"])
        path = self.tmp / name
        workbook.save(path)
        return path

    def test_xlsx_emits_sheet_names_first(self):
        path = self.write_workbook()
        text, _ = handover.convert_to_text(path, ".xlsx", converter_settings())
        self.assertTrue(text.startswith("sheet names: ISIC Rev.4, Notes"))
        self.assertIn("### sheet: ISIC Rev.4", text)
        self.assertIn("code\tlabel", text)

    def test_xlsx_respects_the_row_cap(self):
        path = self.write_workbook(rows=50, sheets=("Codes",))
        settings = converter_settings(sheet_max_rows=3)
        text, _ = handover.convert_to_text(path, ".xlsx", settings)
        body = text.split("### sheet: Codes")[1].strip().splitlines()
        self.assertEqual(len(body), 3)

    def test_xlsx_respects_the_sheet_cap_and_notes_it(self):
        path = self.write_workbook(sheets=("One", "Two", "Three"))
        settings = converter_settings(sheet_max_sheets=2)
        text, notes = handover.convert_to_text(path, ".xlsx", settings)
        self.assertIn("### sheet: One", text)
        self.assertNotIn("### sheet: Three", text)
        self.assertTrue(any("showed 2 of 3 sheets" in note for note in notes))

    def test_csv_txt_and_dcf_read_as_text(self):
        cases = {
            "codes.csv": "code,label\n1,Agriculture\n2,Mining\n",
            "notes.txt": "Fieldwork notes for the labour force survey\n",
            "dictionary.dcf": "[Dictionary]\nVAR=hhid\nLABEL=Household identifier\n",
        }
        for name, body in cases.items():
            path = self.tmp / name
            path.write_text(body, encoding="utf-8")
            text, notes = handover.convert_to_text(path, path.suffix, converter_settings())
            self.assertEqual(text, body)
            self.assertEqual(notes, [])

    def test_latin1_text_is_decoded(self):
        path = self.tmp / "latin.txt"
        path.write_bytes("Enquête sur l'emploi".encode("latin-1"))
        text, _ = handover.convert_to_text(path, ".txt", converter_settings())
        self.assertIn("Enqu", text)

    def test_docx_paragraphs_and_tables(self):
        import docx

        document = docx.Document()
        document.add_paragraph("Interviewer Manual, Labour Force Survey")
        table = document.add_table(rows=1, cols=2)
        table.rows[0].cells[0].text = "Q1"
        table.rows[0].cells[1].text = "Age"
        path = self.tmp / "manual.docx"
        document.save(path)
        text, _ = handover.convert_to_text(path, ".docx", converter_settings())
        self.assertIn("Interviewer Manual", text)
        self.assertIn("### table 1", text)
        self.assertIn("Q1", text)

    def test_truncation_adds_a_note_and_lands_in_the_packet(self):
        path = self.tmp / "long.txt"
        path.write_text("a line of survey text\n" * 400, encoding="utf-8")
        settings = converter_settings(text_max_chars=200)
        text, notes = handover.convert_to_text(path, ".txt", settings)
        self.assertLessEqual(len(text), 200)
        self.assertTrue(any(note.startswith("truncated to") for note in notes))

        packet = handover.build_packet(
            record_for(path),
            "machine_readable",
            SURVEY_ID,
            "master",
            dict_config(converter={"text_max_chars": 200}),
        )
        self.assertTrue(packet["buildable"])
        self.assertTrue(any(note.startswith("truncated to") for note in packet["notes"]))

    def test_no_converter_for_an_unknown_extension(self):
        path = self.tmp / "notes.xyz"
        path.write_text("something", encoding="utf-8")
        with self.assertRaises(HandoverError):
            handover.convert_to_text(path, ".xyz", converter_settings())


# ---------------------------------------------------------------------------
# non-PDF packets and the refusal paths
# ---------------------------------------------------------------------------


class TestNonPdfPackets(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_csv_builds_a_text_payload(self):
        path = self.tmp / "GEO_2024_LFS_isic.csv"
        path.write_text("code,label\n0111,Growing of cereals\n0112,Growing of rice\n", encoding="utf-8")
        packet = handover.build_packet(record_for(path), "machine_readable", SURVEY_ID, "master", CONFIG)
        self.assertTrue(packet["buildable"])
        self.assertEqual(packet["payload_kind"], "text")
        self.assertEqual(packet["content"]["media_type"], "text/plain")
        self.assertIn("Growing of cereals", packet["content"]["text"])
        self.assertIsNone(packet["total_pages"])
        self.assertEqual(packet["page_selection"], [])

    def test_thin_text_is_refused_rather_than_paid_for(self):
        path = self.tmp / "stub.txt"
        path.write_text("hi", encoding="utf-8")
        packet = handover.build_packet(record_for(path), "machine_readable", SURVEY_ID, "master", CONFIG)
        self.assertFalse(packet["buildable"])
        self.assertIn("no substantive text", packet["unbuildable_reason"])

    def test_non_pdf_image_scan_is_refused(self):
        import docx

        document = docx.Document()
        path = self.tmp / "scans_only.docx"
        document.save(path)
        self.assertEqual(readability.rate(path), "image_scan")
        packet = handover.build_packet(record_for(path), "image_scan", SURVEY_ID, "master", CONFIG)
        self.assertFalse(packet["buildable"])
        self.assertIn("no text layer", packet["unbuildable_reason"])

    def test_unsupported_extension_is_refused(self):
        packet = handover.build_packet(
            record_for(DOC / "notes.xyz"), "unsupported", SURVEY_ID, "master", CONFIG
        )
        self.assertFalse(packet["buildable"])
        self.assertIn("unsupported extension", packet["unbuildable_reason"])


# ---------------------------------------------------------------------------
# packet shape, echoes, and what may reach the model
# ---------------------------------------------------------------------------


class TestPacketShape(unittest.TestCase):
    def packet(self, **kwargs):
        path = DOC / "GEO_2024_LFS_household_questionnaire.pdf"
        args = {
            "file_record": record_for(path),
            "readability_status": "machine_readable",
            "survey_id": SURVEY_ID,
            "folder_context": "master",
            "config": CONFIG,
        }
        args.update(kwargs)
        return handover.build_packet(**args)

    def test_context_fields_are_echoed_not_derived(self):
        packet = self.packet(survey_id="ETH_2022_LFS")
        self.assertEqual(packet["survey_identifier"], "ETH_2022_LFS")
        self.assertTrue(packet["survey_identifier_determined"])
        self.assertEqual(packet["folder_context"], "master")
        self.assertEqual(packet["source_context"], "master")
        self.assertEqual(packet["current_file_name"], "GEO_2024_LFS_household_questionnaire.pdf")
        self.assertEqual(packet["extension"], ".pdf")
        self.assertEqual(packet["readability_status"], "machine_readable")

    def test_folder_year_is_parsed_from_the_survey_id(self):
        self.assertEqual(self.packet()["folder_year"], 2024)
        self.assertEqual(self.packet(survey_id="ETH_2022_LFS")["folder_year"], 2022)
        self.assertEqual(handover.parse_folder_year("GEO_2024_LFS"), 2024)
        self.assertIsNone(handover.parse_folder_year(None))
        self.assertIsNone(handover.parse_folder_year("not-a-survey-id"))

    def test_undetermined_survey_id(self):
        packet = self.packet(survey_id=None)
        self.assertIsNone(packet["survey_identifier"])
        self.assertFalse(packet["survey_identifier_determined"])
        self.assertIsNone(packet["folder_year"])

    def test_determined_flag_can_be_forced(self):
        packet = self.packet(survey_identifier_determined=False)
        self.assertEqual(packet["survey_identifier"], SURVEY_ID)
        self.assertFalse(packet["survey_identifier_determined"])

    def test_keyword_aliases_are_accepted(self):
        path = DOC / "GEO_2024_LFS_household_questionnaire.pdf"
        packet = handover.build_packet(
            record_for(path),
            "machine_readable",
            survey_identifier=SURVEY_ID,
            source_context="harmonized",
            config=CONFIG,
        )
        self.assertEqual(packet["survey_identifier"], SURVEY_ID)
        self.assertEqual(packet["source_context"], "harmonized")

    def test_packet_carries_the_file_hash_for_the_audit(self):
        path = DOC / "GEO_2024_LFS_household_questionnaire.pdf"
        packet = self.packet()
        self.assertEqual(packet["file_hash"], sha256_file(path))
        self.assertEqual(packet["file_size"], path.stat().st_size)

    def test_packet_never_proposes_a_filename(self):
        packet = self.packet()
        blob = json.dumps({k: v for k, v in packet.items() if k != "content"})
        self.assertNotIn("proposed_file_name", blob)
        self.assertNotIn("proposed_file_name", json.dumps(handover.model_context(packet)))
        self.assertFalse(any("proposed" in key for key in packet))

    def test_model_context_hides_the_folder_year_and_the_paths(self):
        context = handover.model_context(self.packet())
        self.assertEqual(set(context), set(handover.MODEL_CONTEXT_FIELDS))
        for hidden in ("folder_year", "file_path", "file_hash", "digest"):
            self.assertNotIn(hidden, context)

    def test_minimal_packet_fields(self):
        packet = handover.minimal_packet("some_file.pdf", "machine_readable")
        self.assertEqual(packet["current_file_name"], "some_file.pdf")
        self.assertEqual(packet["extension"], ".pdf")
        self.assertEqual(packet["readability_status"], "machine_readable")
        self.assertIsNone(packet["survey_identifier"])
        self.assertFalse(packet["survey_identifier_determined"])
        self.assertIsNone(packet["source_context"])
        self.assertIsNone(packet["file_path"])
        self.assertIsNone(packet["file_hash"])
        self.assertEqual(packet["payload_kind"], "none")
        self.assertIsNone(packet["total_pages"])
        self.assertEqual(packet["page_selection"], [])
        self.assertIsNone(packet["content"])
        self.assertEqual(packet["notes"], ["no document content was attached"])
        # It must never reach a live call.
        self.assertFalse(packet["buildable"])
        self.assertEqual(handover.to_content_blocks(packet), [])

    def test_digest_changes_with_the_page_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = make_multipage_pdf(Path(tmp) / "multi.pdf", 12)
            wide = handover.build_packet(
                record_for(source), "image_scan", SURVEY_ID, "master",
                dict_config(pages={"first_n_pages": 5, "max_pages": 6}),
            )
            narrow = handover.build_packet(
                record_for(source), "image_scan", SURVEY_ID, "master",
                dict_config(pages={"first_n_pages": 2, "max_pages": 6}),
            )
            self.assertNotEqual(wide["page_selection"], narrow["page_selection"])
            self.assertNotEqual(wide["digest"], narrow["digest"])


# ---------------------------------------------------------------------------
# content blocks and the cost estimate
# ---------------------------------------------------------------------------


class TestContentBlocksAndCost(unittest.TestCase):
    def test_document_block_shape(self):
        path = DOC / "GEO_2024_LFS_annual_report_2024.pdf"
        packet = handover.build_packet(record_for(path), "machine_readable", SURVEY_ID, "master", CONFIG)
        blocks = handover.to_content_blocks(packet)
        self.assertEqual(len(blocks), 1)
        block = blocks[0]
        self.assertEqual(block["type"], "document")
        self.assertEqual(block["source"]["type"], "base64")
        self.assertEqual(block["source"]["media_type"], "application/pdf")
        self.assertEqual(base64.b64decode(block["source"]["data"]), path.read_bytes())

    def test_text_block_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "codes.csv"
            path.write_text(
                "code,label\n0111,Growing of cereals\n0112,Growing of rice\n0113,Growing of vegetables\n",
                encoding="utf-8",
            )
            packet = handover.build_packet(record_for(path), "machine_readable", SURVEY_ID, "master", CONFIG)
            blocks = handover.to_content_blocks(packet)
            self.assertEqual(len(blocks), 1)
            self.assertEqual(blocks[0]["type"], "text")
            self.assertIn("Growing of cereals", blocks[0]["text"])

    def test_estimate_cost_over_the_fixture_pdfs(self):
        packets = []
        expected_files = 0
        expected_bytes = 0
        expected_pages = 0
        for child in sorted(DOC.iterdir()):
            if not child.is_file():
                continue
            status = readability.rate(child)
            packet = handover.build_packet(record_for(child), status, SURVEY_ID, "master", CONFIG)
            packets.append(packet)
            if packet["buildable"]:
                expected_files += 1
                expected_bytes += child.stat().st_size
                expected_pages += len(PdfReader(str(child)).pages)

        totals = handover.estimate_cost(packets)
        # 8 machine_readable PDFs + 1 image_scan PDF reach the model; the two
        # unreadable PDFs, the zero-byte PDF, the encrypted PDF and notes.xyz
        # do not. One fixture has 2 pages, the rest 1.
        self.assertEqual(totals["files"], 9)
        self.assertEqual(totals["pages"], 10)
        self.assertEqual(totals["text_chars"], 0)
        self.assertEqual(totals["files"], expected_files)
        self.assertEqual(totals["pages"], expected_pages)
        self.assertEqual(totals["attachment_bytes"], expected_bytes)

    def test_estimate_cost_ignores_unbuildable_packets(self):
        packet = handover.minimal_packet("x.pdf", "machine_readable")
        self.assertEqual(
            handover.estimate_cost([packet]),
            {"files": 0, "pages": 0, "text_chars": 0, "attachment_bytes": 0},
        )


# ---------------------------------------------------------------------------
# the widened readability set (readability.py owns these statuses)
# ---------------------------------------------------------------------------


class TestReadabilityWidening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_supported_set_covers_the_taxonomy_formats(self):
        for ext in (".pdf", ".docx", ".xlsx", ".xlsm", ".csv", ".txt", ".dcf"):
            self.assertIn(ext, readability.SUPPORTED_EXTENSIONS)

    def test_image_scan_is_not_unreadable(self):
        # A multimodal model reads a scan. If a later change adds image_scan to
        # the unreadable set, every scan silently stops reaching the model.
        self.assertFalse(self.contracts.is_unreadable_status("image_scan"))
        self.assertTrue(self.contracts.is_known_status("image_scan"))

    def test_every_returned_status_is_a_contract_status(self):
        for name, body in {
            "a.csv": "code,label\n1,x\n",
            "b.txt": "some text\n",
            "c.dcf": "[Dictionary]\nVAR=hhid\n",
        }.items():
            path = self.tmp / name
            path.write_text(body, encoding="utf-8")
            self.assertTrue(self.contracts.is_known_status(readability.rate(path)))

    def test_text_family_ratings(self):
        cases = {
            "codes.csv": ("code,label\n1,Agriculture\n", "machine_readable"),
            "blank.txt": ("   \n\n", "empty"),
            "dict.dcf": ("[Dictionary]\nVAR=hhid\n", "machine_readable"),
        }
        for name, (body, expected) in cases.items():
            path = self.tmp / name
            path.write_text(body, encoding="utf-8")
            self.assertEqual(readability.rate(path), expected, name)

    def test_latin1_text_is_machine_readable(self):
        path = self.tmp / "latin.txt"
        path.write_bytes("Enquête sur l'emploi".encode("latin-1"))
        self.assertEqual(readability.rate(path), "machine_readable")

    def test_sheet_ratings(self):
        import openpyxl

        blank = self.tmp / "blank.xlsx"
        openpyxl.Workbook().save(blank)
        self.assertEqual(readability.rate(blank), "empty")

        filled = self.tmp / "codes.xlsx"
        workbook = openpyxl.Workbook()
        workbook.active.append(["code", "label"])
        workbook.save(filled)
        self.assertEqual(readability.rate(filled), "machine_readable")

        garbage = self.tmp / "garbage.xlsx"
        garbage.write_bytes(b"this is not a workbook")
        self.assertEqual(readability.rate(garbage), "corrupted")

        encrypted = self.tmp / "locked.xlsx"
        encrypted.write_bytes(b"\xd0\xcf\x11\xe0" + b"0" * 128)
        self.assertEqual(readability.rate(encrypted), "encrypted")

    def test_zero_byte_non_pdf_is_empty_not_corrupted(self):
        for name in ("zero.xlsx", "zero.csv", "zero.docx", "zero.xyz"):
            path = self.tmp / name
            path.write_bytes(b"")
            self.assertEqual(readability.rate(path), "empty", name)

    def test_word_ratings(self):
        import docx

        with_text = self.tmp / "manual.docx"
        document = docx.Document()
        document.add_paragraph("Interviewer manual")
        document.save(with_text)
        self.assertEqual(readability.rate(with_text), "machine_readable")

        no_text = self.tmp / "images_only.docx"
        docx.Document().save(no_text)
        self.assertEqual(readability.rate(no_text), "image_scan")

        broken = self.tmp / "broken.docx"
        broken.write_bytes(b"not a docx")
        self.assertEqual(readability.rate(broken), "corrupted")

    def test_unknown_extension_is_still_unsupported(self):
        path = self.tmp / "notes.xyz"
        path.write_text("something", encoding="utf-8")
        self.assertEqual(readability.rate(path), "unsupported")

    def test_missing_optional_dependency_degrades_to_unsupported(self):
        import openpyxl

        path = self.tmp / "codes.xlsx"
        workbook = openpyxl.Workbook()
        workbook.active.append(["code", "label"])
        workbook.save(path)

        original = readability._import_optional

        def raising(module_name):
            if module_name == "openpyxl":
                raise ImportError("simulated missing dependency")
            return original(module_name)

        readability._import_optional = raising
        try:
            with self.assertLogs(readability.logger, level="WARNING") as captured:
                self.assertEqual(readability.rate(path), "unsupported")
            self.assertTrue(any("openpyxl" in line for line in captured.output))
        finally:
            readability._import_optional = original


if __name__ == "__main__":
    unittest.main()
