"""The invented questionnaire the question-index tests run on.

Everything here is invented: the survey, the questions, the codes and
the "Qorvish" language are made up for the tests. The PDF is built with
pypdf only, no other library. Page 1 and page 3 carry a real text
layer; page 2 is a blank page with no text layer, and it stands in for
an image scan. The scripted answers carry the nasty shapes the step
must survive: a question split across pages, printed gotos, a universe
line, a doubtful entry, and one page in a non-English wording whose
answer carries the _orig fields.
"""
from __future__ import annotations

import io
from pathlib import Path

SURVEY = "QRV_2020_LFS"
DOCUMENT_NAME = "QRV_2020_LFS_Q-Household.pdf"

PAGE_1_LINES = [
    "BLOCK 4. DEMOGRAPHY AND WORK",
    "Ask all household members.",
    "5. Age in completed years? ____",
    "6. Did you work last week?",
    "   1. Yes  -> go to 8",
    "   2. No",
]
PAGE_3_LINES = [
    "8. Vor za bruk?",
    "   1. Tovna",
    "   2. Kompo  -> zim 10",
]


def _escape(text: str) -> str:
    return (text.replace("\\", r"\\").replace("(", r"\(")
            .replace(")", r"\)"))


def _add_text_page(writer, lines: list[str]) -> None:
    """One page with a real text layer, built with pypdf primitives."""
    from pypdf.generic import (DictionaryObject, NameObject,  # noqa: PLC0415
                               StreamObject)

    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    font_ref = writer._add_object(font)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref}),
    })
    body = "BT /F1 11 Tf 72 720 Td 14 TL " + " ".join(
        f"({_escape(line)}) Tj T*" for line in lines) + " ET"
    stream = StreamObject()
    stream.set_data(body.encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)


def build_pdf(path: Path, blank_pages: int = 0) -> Path:
    """The three-page fixture questionnaire, plus optional blank pages.

    Page 1: English, with a text layer. Page 2: no text layer (a scan
    stand-in). Page 3: invented "Qorvish" wording, with a text layer.
    """
    from pypdf import PdfWriter  # noqa: PLC0415

    writer = PdfWriter()
    _add_text_page(writer, PAGE_1_LINES)
    writer.add_blank_page(width=612, height=792)
    _add_text_page(writer, PAGE_3_LINES)
    for _ in range(blank_pages):
        writer.add_blank_page(width=612, height=792)
    buffer = io.BytesIO()
    writer.write(buffer)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buffer.getvalue())
    return path


def build_blank_pdf(path: Path, pages: int) -> Path:
    """A questionnaire of only blank pages, for the batching test."""
    from pypdf import PdfWriter  # noqa: PLC0415

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    buffer = io.BytesIO()
    writer.write(buffer)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buffer.getvalue())
    return path


# ---------------------------------------------------------------------------
# the scripted answers
# ---------------------------------------------------------------------------


def entry_q5() -> dict:
    return {"id": "B4_q5", "block": "4", "number": "5", "page": 1,
            "text": "Age in completed years?", "options": [],
            "universe": "all household members", "goto": None,
            "source": "page_model", "sure": True, "continues_from": None}


def entry_q6() -> dict:
    return {"id": "B4_q6", "block": "4", "number": "6", "page": 1,
            "text": "Did you work last week?",
            "options": [{"code": "1", "label": "Yes", "goto": "8"},
                        {"code": "2", "label": "No"}],
            "universe": None, "goto": None, "source": "page_model",
            "sure": True, "continues_from": None}


def entry_q7_start() -> dict:
    """The split question's first half, on the scan page, doubtful."""
    return {"id": "B4_q7", "block": "4", "number": "7", "page": 2,
            "text": "What kind of work did you", "options": [],
            "universe": None, "goto": None, "source": "page_model",
            "sure": False, "continues_from": None}


def entry_q7_cont() -> dict:
    """The split question's second half, on the Qorvish page."""
    return {"id": "B4_q7_cont", "block": "4", "number": "7", "page": 3,
            "text": "do in the last seven days?", "options": [],
            "universe": None, "goto": None, "source": "page_model",
            "sure": True, "continues_from": "B4_q7"}


def entry_q8() -> dict:
    """A Qorvish entry: English text, the printed wording in _orig."""
    return {"id": "B4_q8", "block": "4", "number": "8", "page": 3,
            "text": "Where do you live?", "text_orig": "Vor za bruk?",
            "options": [
                {"code": "1", "label": "Town", "label_orig": "Tovna"},
                {"code": "2", "label": "Country", "label_orig": "Kompo",
                 "goto": "10"}],
            "universe": "persons who worked",
            "universe_orig": "Zi verkann", "goto": "9",
            "source": "page_model", "sure": True, "continues_from": None}


def answer_all_pages() -> dict:
    """One call's answer for all three pages."""
    return {"language": "multi",
            "entries": [entry_q5(), entry_q6(), entry_q7_start(),
                        entry_q7_cont(), entry_q8()]}


def answer_pages_1_2() -> dict:
    """The first call of a two-call run (pages 1 and 2, English)."""
    return {"language": "English",
            "entries": [entry_q5(), entry_q6(), entry_q7_start()]}


def answer_page_3() -> dict:
    """The second call of a two-call run (page 3, Qorvish)."""
    return {"language": "Qorvish",
            "entries": [entry_q7_cont(), entry_q8()]}
