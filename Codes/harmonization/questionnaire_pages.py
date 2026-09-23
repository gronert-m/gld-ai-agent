"""Retrieve a cited questionnaire page as real document input."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import question_index

READINESS = Path(__file__).resolve().parents[1] / "readiness"
if str(READINESS) not in sys.path:
    sys.path.insert(0, str(READINESS))
from transport_control import ToolResult  # noqa: E402


def page_result(index: dict, number: int) -> ToolResult:
    """Return PDF bytes for the page and every page of its stitched questions.

    Refuse stale or unavailable sources. A filename and extracted index text
    alone do not let a model inspect printed routing arrows or instructions.
    """
    from pypdf import PdfReader

    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ValueError("read_page requires a positive integer page number")
    document = Path(str(index.get("document") or ""))
    if not document.is_file() or document.suffix.lower() != ".pdf":
        raise ValueError("questionnaire PDF is unavailable; no page was attached")
    if index.get("source_fingerprint") != question_index.source_fingerprint(document):
        raise ValueError("questionnaire index is stale or unversioned; re-encode it before reading pages")
    reader = PdfReader(str(document))
    if number > len(reader.pages):
        raise ValueError(f"page {number} is outside the questionnaire")

    pages = {number}
    ids = set()
    for question_id, source_pages in (index.get("question_pages") or {}).items():
        if number in source_pages:
            ids.add(question_id)
            pages.update(source_pages)
    entries = [entry for entry in index.get("entries") or []
               if entry.get("page") == number or entry.get("id") in ids]
    parts = question_index.page_parts(reader, sorted(pages))
    documents = [{"type": "input_file",
                  "filename": f"questionnaire-page-{part['page']:03d}.pdf",
                  "file_data": f"data:application/pdf;base64,{part['base64']}"}
                 for part in parts]
    # The tool answer names the document, never the machine path.
    text = json.dumps({"document": document.name, "requested_page": number,
                       "attached_pages": sorted(pages), "entries": entries})
    return ToolResult(text, documents=documents)
