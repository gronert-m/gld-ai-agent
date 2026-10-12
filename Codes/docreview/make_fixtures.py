"""Author the synthetic fixture survey, responses.json, and ground_truth.json.

This is FIXTURE-AUTHORING code only. It is the ONE place ``reportlab`` may be
used, because pypdf cannot author a text-layer PDF and the fixtures need genuine
machine_readable PDFs. None of this runs in the read-path logic.

Run:  python make_fixtures.py
It writes under Codes/docreview/fixtures/ and is idempotent (regenerates).

Everything is generated from scratch and is license-clean; no real survey data
is copied.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter


MODULE_DIR = Path(__file__).resolve().parent
FIXTURES = MODULE_DIR / "fixtures"
SURVEY_ROOT = FIXTURES / "GEO_2024_LFS_V01_M"
DOC = SURVEY_ROOT / "Doc"
TECHNICAL = DOC / "Technical"
QUESTIONNAIRES = DOC / "Questionnaires"

README_NAME = "Where is this data from - ReadMe.txt"


def _text_pdf(lines_per_page: list[list[str]]) -> bytes:
    """Author a real text-layer PDF from a list of pages, each a list of lines."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    for page in lines_per_page:
        y = 720
        for line in page:
            pdf.drawString(72, y, line)
            y -= 18
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _assert_has_text(data: bytes, name: str) -> None:
    reader = PdfReader(io.BytesIO(data))
    text = "".join((p.extract_text() or "") for p in reader.pages)
    if not text.strip():
        raise AssertionError(f"Fixture {name} has no extractable text (expected machine_readable)")


def _blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _encrypted_pdf() -> bytes:
    plain = _text_pdf([["Locked document.", "This content is protected."]])
    reader = PdfReader(io.BytesIO(plain))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt("fixture-password")
    buffer = io.BytesIO()
    writer.write(buffer)
    data = buffer.getvalue()
    check = PdfReader(io.BytesIO(data))
    if not check.is_encrypted:
        raise AssertionError("encrypted.pdf fixture is not actually encrypted")
    return data


def build_files() -> None:
    # Clean the intake set so regeneration is deterministic (only our own dir).
    if DOC.exists():
        for child in DOC.iterdir():
            if child.is_file():
                child.unlink()
    DOC.mkdir(parents=True, exist_ok=True)
    TECHNICAL.mkdir(parents=True, exist_ok=True)
    QUESTIONNAIRES.mkdir(parents=True, exist_ok=True)

    # 1. household questionnaire (machine_readable)
    data = _text_pdf([[
        "GEO 2024 Labour Force Survey", "Household Questionnaire",
        "Q1. How many people live in this household?",
        "Q2. What is the age of each member?",
        "Q3. Did you work last week?",
    ]])
    _assert_has_text(data, "household_questionnaire.pdf")
    _write_bytes(DOC / "GEO_2024_LFS_household_questionnaire.pdf", data)

    # 2. annual report (machine_readable)
    data = _text_pdf([[
        "GEO 2024 Labour Force Survey", "Annual Report 2024",
        "Main findings for the year 2024.",
        "Employment rate and participation figures follow.",
    ]])
    _assert_has_text(data, "annual_report_2024.pdf")
    _write_bytes(DOC / "GEO_2024_LFS_annual_report_2024.pdf", data)

    # 3. scanned_form.pdf (image_scan: opens, no extractable text)
    _write_bytes(DOC / "scanned_form.pdf", _blank_pdf())

    # 4. broken.pdf (corrupted: non-PDF garbage bytes in a .pdf)
    _write_bytes(DOC / "broken.pdf", b"%PDF-not-really\x00\x01\x02 this is garbage, not a pdf\n")

    # 5. mystery_document.pdf (machine_readable but no clear type)
    data = _text_pdf([[
        "Internal memorandum.",
        "Some notes about assorted topics with no clear survey purpose.",
        "This does not obviously match any known document type.",
    ]])
    _assert_has_text(data, "mystery_document.pdf")
    _write_bytes(DOC / "mystery_document.pdf", data)

    # 6. report_with_questionnaire_inside.pdf (multi-page bundle)
    data = _text_pdf([
        ["GEO 2024 LFS Annual Report 2024", "Findings and tables."],
        ["Annex: Household Questionnaire", "Q1. Household size?", "Q2. Ages?"],
    ])
    _assert_has_text(data, "report_with_questionnaire_inside.pdf")
    _write_bytes(DOC / "report_with_questionnaire_inside.pdf", data)

    # 7. one ISIC code list delivered TWICE -> a genuine duplicate.
    # The bytes are built once and written under both names on purpose.
    # Collision resolution renames files apart when their CONTENT differs,
    # so only an identical pair still tests duplicate_proposed_filename;
    # _text_pdf is not byte-deterministic, and generating the pdf twice
    # quietly turned this case into two different documents.
    data = _text_pdf([[
        "ISIC Rev.4 industry code list.",
        "Section A: Agriculture, forestry and fishing.",
        "Section B: Mining and quarrying.",
    ]])
    for fname in ("GEO_2024_LFS_isic_codes.pdf", "GEO_2024_LFS_isic_codes_v2.pdf"):
        _assert_has_text(data, fname)
        _write_bytes(DOC / fname, data)

    # 8. occupation codes -> name collides with a pre-existing Technical file
    data = _text_pdf([[
        "ISCO-2008 occupation classification.",
        "Major group 1: Managers.",
        "Major group 2: Professionals.",
    ]])
    _assert_has_text(data, "occupation_codes.pdf")
    _write_bytes(DOC / "GEO_2024_LFS_occupation_codes.pdf", data)

    # 9. confident_but_wrong.pdf (methodology content, model will call it AR)
    data = _text_pdf([[
        "Survey Methodology and Sample Design.",
        "This document describes the fieldwork and estimation methodology.",
        "Sampling frame, weighting, and rotation are explained here.",
    ]])
    _assert_has_text(data, "confident_but_wrong.pdf")
    _write_bytes(DOC / "confident_but_wrong.pdf", data)

    # 10. encrypted.pdf
    _write_bytes(DOC / "encrypted.pdf", _encrypted_pdf())

    # 11. empty.pdf (zero bytes)
    _write_bytes(DOC / "empty.pdf", b"")

    # 12. notes.xyz (unsupported extension)
    _write_bytes(DOC / "notes.xyz", b"just some plain notes in an unsupported format\n")

    # --- Doc/Technical: mandatory ReadMe + pre-existing case-8 target -----
    (TECHNICAL / README_NAME).write_text(
        "Classification: OFFICIAL_USE\n"
        "Classification_code: OUO\n"
        "Classification_last_updated: 2024-01-01\n"
        "Data access: official website\n"
        "Additional Information: Synthetic fixture ReadMe (not real data).\n",
        encoding="utf-8",
    )
    pre_existing = _text_pdf([[
        "Pre-existing ISCO-2008 occupation code list already filed.",
        "This file occupies the target name for case 8.",
    ]])
    _write_bytes(TECHNICAL / "GEO_2024_LFS_ISCO-2008-OccupationCodes.pdf", pre_existing)


def build_responses() -> dict:
    """Canned classifier responses, keyed by intake filename.

    Only READABLE files get an entry; the unreadable set (encrypted, corrupted,
    empty, unsupported) is handled by the readability short-circuit in 2.3.
    """
    responses = {
        "GEO_2024_LFS_household_questionnaire.pdf": {
            "current_file_name": "GEO_2024_LFS_household_questionnaire.pdf",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "type_code": "questionnaire",
            "destination": "Questionnaires",
            "descriptor": "Household",
            "certainty": "sure",
            "evidence": [{"decision": "type_code", "location": "page 1",
                          "finding": "Numbered survey questions put to respondents."}],
        },
        "GEO_2024_LFS_annual_report_2024.pdf": {
            "current_file_name": "GEO_2024_LFS_annual_report_2024.pdf",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "type_code": "annual_report",
            "destination": "Technical",
            "descriptor": "Main",
            "certainty": "sure",
            "evidence": [{"decision": "type_code", "location": "page 1",
                          "finding": "Titled Annual Report 2024 with yearly findings."}],
        },
        "scanned_form.pdf": {
            "current_file_name": "scanned_form.pdf",
            "readability_status": "image_scan",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "type_code": "unknown",
            "destination": None,
            "descriptor": None,
            "certainty": "review",
            "evidence": [{"decision": "readability",
                          "finding": "Scanned image with no extractable text; type cannot be read."}],
            "blocking_flags": [{"code": "classified_unknown",
                                "note": "Image scan cannot be read as text in v1."}],
        },
        "mystery_document.pdf": {
            "current_file_name": "mystery_document.pdf",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "type_code": "unknown",
            "destination": None,
            "descriptor": None,
            "certainty": "review",
            "evidence": [{"finding": "Content does not match any known document type."}],
            "blocking_flags": [{"code": "classified_unknown",
                                "note": "Purpose cannot be determined."}],
        },
        "report_with_questionnaire_inside.pdf": {
            "current_file_name": "report_with_questionnaire_inside.pdf",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "type_code": "annual_report",
            "destination": "Technical",
            "descriptor": "Combined",
            "certainty": "review",
            "uncertain_fields": ["type_code"],
            "evidence": [{"location": "pages 1-2",
                          "finding": "A report that also embeds a household questionnaire annex."}],
            "blocking_flags": [{"code": "file_bundles_multiple_documents",
                                "note": "Report bundles a separate questionnaire."}],
        },
        "GEO_2024_LFS_isic_codes.pdf": {
            "current_file_name": "GEO_2024_LFS_isic_codes.pdf",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "type_code": "industry_classification_isic",
            "destination": "Technical",
            "descriptor": "CodeList",
            "classification_version": "ISIC-R4-",
            "certainty": "sure",
            "evidence": [{"decision": "classification_version",
                          "finding": "ISIC Rev.4 industry code list."}],
        },
        "GEO_2024_LFS_isic_codes_v2.pdf": {
            "current_file_name": "GEO_2024_LFS_isic_codes_v2.pdf",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "type_code": "industry_classification_isic",
            "destination": "Technical",
            "descriptor": "CodeList",
            "classification_version": "ISIC-R4-",
            "certainty": "sure",
            "evidence": [{"decision": "classification_version",
                          "finding": "ISIC Rev.4 industry code list (second copy)."}],
        },
        "GEO_2024_LFS_occupation_codes.pdf": {
            "current_file_name": "GEO_2024_LFS_occupation_codes.pdf",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "type_code": "occupation_classification_isco",
            "destination": "Technical",
            "descriptor": "OccupationCodes",
            "classification_version": "ISCO-2008-",
            "certainty": "sure",
            "evidence": [{"decision": "classification_version",
                          "finding": "ISCO-2008 occupation classification."}],
        },
        "confident_but_wrong.pdf": {
            "current_file_name": "confident_but_wrong.pdf",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "type_code": "annual_report",
            "destination": "Technical",
            "descriptor": "Overview",
            "certainty": "sure",
            "evidence": [{"decision": "type_code",
                          "finding": "Model is confident this is an annual report (it is actually methodology)."}],
        },
    }
    return responses


def build_ground_truth() -> dict:
    return {
        "GEO_2024_LFS_household_questionnaire.pdf": {
            "correct_type": "questionnaire",
            "correct_destination": "Doc/Questionnaires",
            "correct_proposed_name": "GEO_2024_LFS_Q-Household.pdf",
            "expected_action": "auto_file",
            "expected_blocking": [],
            "is_batch_stop": False,
        },
        "GEO_2024_LFS_annual_report_2024.pdf": {
            "correct_type": "annual_report",
            "correct_destination": "Doc/Technical",
            "correct_proposed_name": "GEO_2024_LFS_AR-Main.pdf",
            "expected_action": "auto_file",
            "expected_blocking": [],
            "is_batch_stop": False,
        },
        "scanned_form.pdf": {
            "correct_type": None,
            "correct_destination": None,
            "correct_proposed_name": None,
            "expected_action": "needs_human",
            "expected_blocking": ["classified_unknown"],
            "is_batch_stop": False,
            "note": "readability image_scan; a scan cannot be read as text in v1.",
        },
        "broken.pdf": {
            "correct_type": None,
            "correct_destination": None,
            "correct_proposed_name": None,
            "expected_action": "needs_human",
            "expected_blocking": ["file_unreadable"],
            "is_batch_stop": False,
            "note": "readability corrupted (unreadable).",
        },
        "mystery_document.pdf": {
            "correct_type": None,
            "correct_destination": None,
            "correct_proposed_name": None,
            "expected_action": "needs_human",
            "expected_blocking": ["classified_unknown"],
            "is_batch_stop": False,
        },
        "report_with_questionnaire_inside.pdf": {
            "correct_type": None,
            "correct_destination": None,
            "correct_proposed_name": None,
            "expected_action": "needs_human",
            "expected_blocking": ["file_bundles_multiple_documents"],
            "is_batch_stop": False,
        },
        "GEO_2024_LFS_isic_codes.pdf": {
            "correct_type": "industry_classification_isic",
            "correct_destination": "Doc/Technical",
            "correct_proposed_name": "GEO_2024_LFS_ISIC-R4-CodeList.pdf",
            "expected_action": "needs_human",
            "expected_blocking": ["duplicate_proposed_filename"],
            "is_batch_stop": True,
        },
        "GEO_2024_LFS_isic_codes_v2.pdf": {
            "correct_type": "industry_classification_isic",
            "correct_destination": "Doc/Technical",
            "correct_proposed_name": "GEO_2024_LFS_ISIC-R4-CodeList.pdf",
            "expected_action": "needs_human",
            "expected_blocking": ["duplicate_proposed_filename"],
            "is_batch_stop": True,
        },
        "GEO_2024_LFS_occupation_codes.pdf": {
            "correct_type": "occupation_classification_isco",
            "correct_destination": "Doc/Technical",
            "correct_proposed_name": "GEO_2024_LFS_ISCO-2008-OccupationCodes.pdf",
            "expected_action": "needs_human",
            "expected_blocking": ["target_filename_exists"],
            "is_batch_stop": True,
        },
        "confident_but_wrong.pdf": {
            "correct_type": "methodology",
            "correct_destination": "Doc/Technical",
            "correct_proposed_name": "GEO_2024_LFS_Methodology-Main.pdf",
            "expected_action": "needs_human",
            "expected_blocking": [],
            "is_batch_stop": False,
            "note": "Model says sure + annual_report; the tool will (wrongly) auto_file it. "
                    "This is the false-auto-file the WS3 metric must catch.",
        },
        "encrypted.pdf": {
            "correct_type": None,
            "correct_destination": None,
            "correct_proposed_name": None,
            "expected_action": "needs_human",
            "expected_blocking": ["file_unreadable"],
            "is_batch_stop": False,
            "note": "readability encrypted (unreadable).",
        },
        "empty.pdf": {
            "correct_type": None,
            "correct_destination": None,
            "correct_proposed_name": None,
            "expected_action": "needs_human",
            "expected_blocking": ["file_unreadable"],
            "is_batch_stop": False,
            "note": "readability empty (unreadable).",
        },
        "notes.xyz": {
            "correct_type": None,
            "correct_destination": None,
            "correct_proposed_name": None,
            "expected_action": "needs_human",
            "expected_blocking": ["file_unreadable"],
            "is_batch_stop": False,
            "note": "readability unsupported (unreadable).",
        },
    }


# ---------------------------------------------------------------------------
# Clean write-path fixture: a small survey with NO collisions and NO
# pre-existing targets, so a --live filing run actually files its auto_file
# documents. Lives under fixtures/clean/ and is authored separately from the
# halting fixture above.
# ---------------------------------------------------------------------------
CLEAN_ROOT = FIXTURES / "clean"
CLEAN_SURVEY = CLEAN_ROOT / "GEO_2024_LFS_V01_M"
CLEAN_DOC = CLEAN_SURVEY / "Doc"
CLEAN_TECHNICAL = CLEAN_DOC / "Technical"
CLEAN_QUESTIONNAIRES = CLEAN_DOC / "Questionnaires"


def build_clean_files() -> None:
    """Author the clean survey folder used by the write-path (--live) tests."""
    if CLEAN_DOC.exists():
        for child in CLEAN_DOC.iterdir():
            if child.is_file():
                child.unlink()
    CLEAN_DOC.mkdir(parents=True, exist_ok=True)
    CLEAN_TECHNICAL.mkdir(parents=True, exist_ok=True)
    CLEAN_QUESTIONNAIRES.mkdir(parents=True, exist_ok=True)

    # 1. household questionnaire (machine_readable, sure -> auto_file)
    data = _text_pdf([[
        "GEO 2024 Labour Force Survey", "Household Questionnaire",
        "Q1. How many people live in this household?",
        "Q2. Did each member work last week?",
    ]])
    _assert_has_text(data, "clean household_questionnaire.pdf")
    _write_bytes(CLEAN_DOC / "GEO_2024_LFS_household_questionnaire.pdf", data)

    # 2. annual report (machine_readable, sure -> auto_file)
    data = _text_pdf([[
        "GEO 2024 Labour Force Survey", "Annual Report 2024",
        "Main findings for the year 2024.",
        "Employment and participation figures follow.",
    ]])
    _assert_has_text(data, "clean annual_report.pdf")
    _write_bytes(CLEAN_DOC / "GEO_2024_LFS_annual_report.pdf", data)

    # 3. empty.pdf (zero bytes -> unreadable -> needs_human, left untouched,
    #    route_to_human so it does NOT halt the batch)
    _write_bytes(CLEAN_DOC / "empty.pdf", b"")

    # Mandatory ReadMe in Doc/Technical so readme_missing never fires.
    (CLEAN_TECHNICAL / README_NAME).write_text(
        "Classification: OFFICIAL_USE\n"
        "Classification_code: OUO\n"
        "Classification_last_updated: 2024-01-01\n"
        "Data access: official website\n"
        "Additional Information: Synthetic clean fixture ReadMe (not real data).\n",
        encoding="utf-8",
    )
    # No pre-existing filing targets: Doc/Technical holds only the ReadMe and
    # Doc/Questionnaires is empty, so the two auto_file targets are free.


def build_clean_responses() -> dict:
    return {
        "GEO_2024_LFS_household_questionnaire.pdf": {
            "current_file_name": "GEO_2024_LFS_household_questionnaire.pdf",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "type_code": "questionnaire",
            "destination": "Questionnaires",
            "descriptor": "Household",
            "certainty": "sure",
            "evidence": [{"decision": "type_code", "location": "page 1",
                          "finding": "Numbered survey questions put to respondents."}],
        },
        "GEO_2024_LFS_annual_report.pdf": {
            "current_file_name": "GEO_2024_LFS_annual_report.pdf",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "type_code": "annual_report",
            "destination": "Technical",
            "descriptor": "Main",
            "certainty": "sure",
            "evidence": [{"decision": "type_code", "location": "page 1",
                          "finding": "Titled Annual Report 2024 with yearly findings."}],
        },
    }


def build_clean_ground_truth() -> dict:
    return {
        "GEO_2024_LFS_household_questionnaire.pdf": {
            "correct_type": "questionnaire",
            "correct_destination": "Doc/Questionnaires",
            "correct_proposed_name": "GEO_2024_LFS_Q-Household.pdf",
            "expected_action": "auto_file",
            "expected_blocking": [],
            "is_batch_stop": False,
        },
        "GEO_2024_LFS_annual_report.pdf": {
            "correct_type": "annual_report",
            "correct_destination": "Doc/Technical",
            "correct_proposed_name": "GEO_2024_LFS_AR-Main.pdf",
            "expected_action": "auto_file",
            "expected_blocking": [],
            "is_batch_stop": False,
        },
        "empty.pdf": {
            "correct_type": None,
            "correct_destination": None,
            "correct_proposed_name": None,
            "expected_action": "needs_human",
            "expected_blocking": ["file_unreadable"],
            "is_batch_stop": False,
            "note": "readability empty (unreadable); left untouched by filing.",
        },
    }


def build_clean_fixture() -> None:
    CLEAN_ROOT.mkdir(parents=True, exist_ok=True)
    build_clean_files()
    (CLEAN_ROOT / "responses.json").write_text(
        json.dumps(build_clean_responses(), indent=2) + "\n", encoding="utf-8"
    )
    (CLEAN_ROOT / "ground_truth.json").write_text(
        json.dumps(build_clean_ground_truth(), indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    build_files()
    build_clean_fixture()
    (FIXTURES / "responses.json").write_text(
        json.dumps(build_responses(), indent=2) + "\n", encoding="utf-8"
    )
    (FIXTURES / "ground_truth.json").write_text(
        json.dumps(build_ground_truth(), indent=2) + "\n", encoding="utf-8"
    )
    print(f"Fixtures written under {SURVEY_ROOT}")
    print(f"Clean write-path fixture written under {CLEAN_SURVEY}")


if __name__ == "__main__":
    main()
