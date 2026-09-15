"""Bounded, read-only reference excerpts and dataset metadata.

Paths are selected and confined by the caller. Script files are read as
text; datasets are opened with metadataonly=True, never for observations.
"""
from __future__ import annotations

from datetime import date, datetime
import json
import math
from pathlib import Path

MAX_CHARS = 20_000
MAX_LINES = 200
MAX_PAGES = 10
MAX_ROWS = 50
MAX_COLUMNS = 30
MAX_SCAN_BYTES = 8 * 1024 * 1024
MAX_SCAN_ROWS = 5000
MAX_VARIABLES = 200
MAX_VALUE_LABELS = 30
TEXT_SUFFIXES = {".do", ".ado", ".md", ".txt", ".csv", ".tsv", ".json", ".log"}


def _base(kind: str) -> dict:
    return {"status": "ok", "format": kind, "items": [], "truncated": False,
            "limits": {"response_chars": MAX_CHARS}, "notes": []}


def _error(kind: str, message: str, status: str = "error") -> dict:
    result = _base(kind)
    result.update(status=status, error=str(message)[:500])
    return result


def _integer(value, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


def _encoded_size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False))


def _append(result: dict, item: dict, field: str = "items") -> bool:
    """Keep valid objects whole, shortening a text excerpt when needed."""
    used = _encoded_size(result)
    available = MAX_CHARS - 1200 - used
    if available < 150:
        return False
    if _encoded_size(item) > available and "text" in item:
        text = item["text"]
        item = {**item, "text_truncated": True, "source_characters": len(text)}
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            item["text"] = text[:middle]
            if _encoded_size(item) <= available:
                low = middle
            else:
                high = middle - 1
        item["text"] = text[:low]
        if not low:
            return False
        result["truncated"] = True
    if _encoded_size(item) > available and "cells" in item:
        item = {**item, "cells": [dict(cell) for cell in item["cells"]]}
        width = 250
        while _encoded_size(item) > available:
            for cell in item["cells"]:
                value = cell["value"]
                if isinstance(value, str) and len(value) > width:
                    cell.setdefault("source_characters", len(value))
                    cell.update(value=value[:width], text_truncated=True)
            if width == 0:
                break
            width //= 2
        result["truncated"] = True
    if _encoded_size(item) > available:
        return False
    result[field].append(item)
    return True


def _finish(result: dict) -> dict:
    if result["truncated"] and result["status"] == "ok":
        result["status"] = "partial"
    return result


def _excerpt(text: str, query: str) -> tuple[str, int]:
    """Return a literal-match excerpt and its one-based character offset."""
    if not query:
        return text, 1
    folded = text.casefold()
    match = folded.find(query.casefold())
    if len(folded) != len(text) and match >= 0:
        # Casefold can expand a source character (ß -> ss). Convert the
        # match back before reporting an offset into the original text.
        folded_position = 0
        for index, character in enumerate(text):
            folded_position += len(character.casefold())
            if folded_position > match:
                match = index
                break
    start = max(0, match - 160)
    return text[start:start + 900], start + 1


def _text_reference(path: Path, start: int, maximum: int, query: str) -> dict:
    result = _base("text")
    result.update(selection={"start_line": start, "max_lines": maximum, "query": query},
                  limits={"response_chars": MAX_CHARS, "lines": MAX_LINES,
                          "scan_bytes": MAX_SCAN_BYTES}, next_start_line=None)
    size = path.stat().st_size
    read_bytes = 0
    line_number = 0
    eof = False
    with path.open("rb") as handle:
        while read_bytes < MAX_SCAN_BYTES:
            raw = handle.readline(MAX_SCAN_BYTES - read_bytes)
            if not raw:
                eof = True
                break
            read_bytes += len(raw)
            line_number += 1
            partial_line = not raw.endswith(b"\n") and read_bytes < size
            if line_number < start:
                continue
            text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if "\ufffd" in text and "Invalid UTF-8 bytes were replaced." not in result["notes"]:
                result["notes"].append("Invalid UTF-8 bytes were replaced.")
            if query and query.casefold() not in text.casefold():
                continue
            if len(result["items"]) >= maximum:
                result.update(truncated=True, next_start_line=line_number)
                break
            excerpt, column = _excerpt(text, query)
            item = {"line": line_number, "text": excerpt, "column_start": column,
                    "citation": f"line {line_number}"}
            if partial_line or len(excerpt) < len(text):
                item["text_truncated"] = True
                item["source_characters"] = len(text)
            if not _append(result, item):
                result.update(truncated=True, next_start_line=line_number)
                break
            if partial_line:
                result["truncated"] = True
    result["scanned_through_line"] = line_number
    result["scanned_bytes"] = read_bytes
    result["scan_complete"] = eof or read_bytes >= size
    if result["scan_complete"]:
        result["total_lines"] = line_number
    elif read_bytes >= MAX_SCAN_BYTES:
        result["truncated"] = True
        result["notes"].append("The byte scan limit was reached; later content was not searched.")
    if query and not result["items"]:
        result["status"] = "no_matches"
    return _finish(result)


def _page_selection(pages: str, total: int) -> tuple[list[int], bool]:
    if not pages.strip():
        return list(range(1, min(total, MAX_PAGES) + 1)), total > MAX_PAGES
    selected = []
    capped = False
    for part in pages.split(","):
        pair = part.strip().split("-")
        if len(pair) > 2 or not all(value.strip().isdigit() for value in pair):
            raise ValueError("pages must look like 1-3,7 (one-based page numbers)")
        low, high = int(pair[0]), int(pair[-1])
        if low < 1 or high < low or high > total:
            raise ValueError(f"page selection is outside this document's 1-{total} pages")
        capped |= high - low + 1 > MAX_PAGES
        for number in range(low, min(high + 1, low + MAX_PAGES + 1)):
            if number not in selected:
                if len(selected) < MAX_PAGES:
                    selected.append(number)
                else:
                    capped = True
    return selected, capped


def _pdf_reference(path: Path, pages: str, query: str) -> dict:
    import pypdf

    result = _base("pdf")
    with path.open("rb") as handle:
        reader = pypdf.PdfReader(handle)
        if reader.is_encrypted and not reader.decrypt(""):
            return _error("pdf", "This PDF requires a password; no pages were extracted.")
        total = len(reader.pages)
        selected, capped = _page_selection(pages, total)
        result.update(total_pages=total, selection={"pages": selected, "query": query},
                      limits={"response_chars": MAX_CHARS, "pages": MAX_PAGES},
                      truncated=capped, next_page=None)
        text_pages = 0
        for number in selected:
            text = reader.pages[number - 1].extract_text() or ""
            text_pages += bool(text.strip())
            if query and query.casefold() not in text.casefold():
                continue
            excerpt, column = _excerpt(text, query)
            item = {"page": number, "text": excerpt,
                    "character_start": column, "citation": f"page {number}"}
            if len(excerpt) < len(text):
                item.update(text_truncated=True, source_characters=len(text))
            if not _append(result, item):
                result.update(truncated=True, next_page=number)
                break
        if capped and result["next_page"] is None and selected:
            result["next_page"] = selected[-1] + 1
        if not text_pages:
            result["status"] = "no_text"
            result["notes"].append("No extractable text on the selected pages; they may be scanned or blank. OCR was not performed.")
        elif query and not result["items"]:
            result["status"] = "no_matches"
    return _finish(result)


def _docx_reference(path: Path, start: int, maximum: int, query: str) -> dict:
    import docx

    document = docx.Document(str(path))
    result = _base("docx")
    result.update(total_paragraphs=len(document.paragraphs),
                  selection={"start_paragraph": start, "max_paragraphs": maximum, "query": query},
                  limits={"response_chars": MAX_CHARS, "paragraphs": MAX_LINES},
                  next_start_line=None)
    for number, paragraph in enumerate(document.paragraphs, 1):
        if number < start or (query and query.casefold() not in paragraph.text.casefold()):
            continue
        excerpt, column = _excerpt(paragraph.text, query)
        item = {"paragraph": number, "text": excerpt, "character_start": column,
                "citation": f"paragraph {number}"}
        if len(excerpt) < len(paragraph.text):
            item.update(text_truncated=True, source_characters=len(paragraph.text))
        if len(result["items"]) >= maximum or not _append(result, item):
            result.update(truncated=True, next_start_line=number)
            break
    result["notes"].append("start_line selects one-based body paragraphs in DOCX; it is not a printed page number.")
    if document.tables:
        result["notes"].append(f"This document also has {len(document.tables)} table(s); body-paragraph excerpts do not include table cells.")
        result["truncated"] = True
    if not document.paragraphs:
        result["status"] = "no_text"
        result["notes"].append("No body paragraphs were available; embedded images were not read.")
    elif query and not result["items"]:
        result["status"] = "no_matches"
    return _finish(result)


def _scalar(value):
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def _column(number: int) -> str:
    name = ""
    while number:
        number, digit = divmod(number - 1, 26)
        name = chr(65 + digit) + name
    return name


def _spreadsheet_reference(path: Path, sheet: str, start: int, maximum: int, query: str) -> dict:
    legacy = path.suffix.lower() == ".xls"
    if legacy:
        import xlrd
        book = xlrd.open_workbook(str(path), on_demand=True)
        names = book.sheet_names()
    else:
        import openpyxl
        book = openpyxl.load_workbook(path, read_only=True, data_only=False)
        names = book.sheetnames
    try:
        name = sheet or (names[0] if names else "")
        if name not in names:
            result = _error("spreadsheet", "Requested sheet was not found.")
            result["available_sheets"] = names[:30]
            return result
        selected = book.sheet_by_name(name) if legacy else book[name]
        total_rows = selected.nrows if legacy else selected.max_row
        total_columns = selected.ncols if legacy else selected.max_column
        result = _base("spreadsheet")
        result.update(selection={"sheet": name, "start_row": start, "max_rows": maximum, "query": query},
                      available_sheets=names[:30], sheet_count=len(names), total_rows=total_rows,
                      total_columns=total_columns, next_start_line=None,
                      limits={"response_chars": MAX_CHARS, "rows": MAX_ROWS,
                              "columns": MAX_COLUMNS, "scan_rows": MAX_SCAN_ROWS},
                      truncated=total_columns > MAX_COLUMNS)
        stop = min(total_rows, start + MAX_SCAN_ROWS - 1)
        if legacy:
            rows = (selected.row_values(number - 1, end_colx=min(total_columns, MAX_COLUMNS))
                    for number in range(start, stop + 1))
        else:
            rows = selected.iter_rows(min_row=start, max_row=stop,
                                      max_col=min(total_columns, MAX_COLUMNS), values_only=True)
        scanned = start - 1
        for number, row in enumerate(rows, start):
            scanned = number
            if query and not any(query.casefold() in str(value).casefold() for value in row if value is not None):
                continue
            cells = []
            for column, value in enumerate(row, 1):
                value = _scalar(value)
                cell = {"cell": f"{_column(column)}{number}", "value": value}
                if isinstance(value, str) and query and query.casefold() in value.casefold():
                    excerpt, offset = _excerpt(value, query)
                    cell.update(value=excerpt, character_start=offset)
                if isinstance(value, str) and len(value) > 500:
                    cell.update(value=cell["value"][:500], text_truncated=True, source_characters=len(value))
                    result["truncated"] = True
                cells.append(cell)
            if len(result["items"]) >= maximum or not _append(
                    result, {"row": number, "cells": cells, "citation": f"{name}!{number}:{number}"}):
                result.update(truncated=True, next_start_line=number)
                break
        result["scanned_through_row"] = scanned
        if scanned == stop and stop < total_rows and result["next_start_line"] is None:
            result.update(truncated=True, next_start_line=stop + 1)
            result["notes"].append("Later rows were not searched; continue at next_start_line.")
        result["notes"].append("start_line selects a one-based worksheet row. Only the first 30 columns are read.")
        result["notes"].append("XLS cached values are shown; no recalculation was performed." if legacy else
                               "Formulas are shown as stored text; no recalculation was performed.")
        if query and not result["items"]:
            result["status"] = "no_matches"
        return _finish(result)
    finally:
        book.release_resources() if legacy else book.close()


def read_reference(path: Path, *, pages: str = "", start_line: int = 1,
                   max_lines: int = 200, query: str = "", sheet: str = "") -> dict:
    """Read cited excerpts; start_line means paragraph/row for DOCX/sheets."""
    try:
        path = Path(path)
        if not path.is_file():
            return _error("unknown", "Reference is not an existing regular file.")
        start = _integer(start_line, 1, 10**9)
        maximum = _integer(max_lines, 1, MAX_LINES)
        if len(query) > 500 or len(pages) > 1000 or len(sheet) > 200:
            return _error("unknown", "Query, pages, or sheet selection exceeds its input limit.")
        suffix = path.suffix.lower()
        if suffix in TEXT_SUFFIXES:
            return _text_reference(path, start, maximum, query)
        if suffix == ".pdf":
            return _pdf_reference(path, pages, query)
        if suffix == ".docx":
            return _docx_reference(path, start, maximum, query)
        if suffix in {".xlsx", ".xlsm", ".xls"}:
            return _spreadsheet_reference(path, sheet, start, min(maximum, MAX_ROWS), query)
        if suffix in {".dta", ".sav"}:
            return _error("dataset", "Use profile_reference_dataset for dataset metadata; observations are not read.", "unsupported")
        return _error(suffix.lstrip(".") or "unknown",
                      "No reader for this format. Legacy .doc files require a separately converted .docx reference.", "unsupported")
    except Exception as exc:
        return _error(Path(path).suffix.lower().lstrip(".") or "unknown",
                      f"Unreadable reference: {type(exc).__name__}: {exc}")


def profile_reference(path: Path, *, query: str = "", start_variable: int = 1,
                      max_variables: int = 60) -> dict:
    """Return paged variable metadata using pyreadstat's metadata-only mode."""
    try:
        import pyreadstat

        path = Path(path)
        suffix = path.suffix.lower()
        if suffix not in {".dta", ".sav"}:
            return _error("dataset_metadata", "Metadata profiles support .dta and .sav files only.", "unsupported")
        if not path.is_file():
            return _error("dataset_metadata", "Reference is not an existing regular file.")
        if len(query) > 500:
            return _error("dataset_metadata", "Query exceeds the 500-character limit.")
        start = _integer(start_variable, 1, 10**9)
        maximum = _integer(max_variables, 1, MAX_VARIABLES)
        reader = pyreadstat.read_dta if suffix == ".dta" else pyreadstat.read_sav
        _, meta = reader(str(path), metadataonly=True)
        result = _base("dataset_metadata")
        result.pop("items")
        result.update(variables=[], metadata_only=True, row_count=meta.number_rows,
                      column_count=meta.number_columns, next_start_variable=None,
                      selection={"start_variable": start, "max_variables": maximum, "query": query},
                      limits={"response_chars": MAX_CHARS, "variables": MAX_VARIABLES,
                              "value_labels_per_variable": MAX_VALUE_LABELS})
        names = meta.column_names or []
        labels = meta.column_names_to_labels or {}
        storage = meta.original_variable_types or {}
        readstat_types = getattr(meta, "readstat_variable_types", {}) or {}
        value_maps = meta.variable_value_labels or {}
        for number, name in enumerate(names, 1):
            label = labels.get(name) or ""
            if number < start or (query and query.casefold() not in f"{name} {label}".casefold()):
                continue
            if len(result["variables"]) >= maximum:
                result.update(truncated=True, next_start_variable=number)
                break
            mappings = list(value_maps.get(name, {}).items())
            shown_labels = []
            labels_clipped = False
            for code, text in mappings[:MAX_VALUE_LABELS]:
                labels_clipped |= len(str(text)) > 250
                entry = {"code": _scalar(code), "label": str(text)[:250]}
                if len(str(text)) > 250:
                    entry["text_truncated"] = True
                shown_labels.append(entry)
            item = {"index": number, "name": name, "label": str(label)[:2000],
                    "storage_type": readstat_types.get(name), "display_format": storage.get(name),
                    "value_labels": shown_labels,
                    "value_labels_total": len(mappings),
                    "value_labels_truncated": len(mappings) > MAX_VALUE_LABELS or labels_clipped,
                    "citation": f"variable {number} ({name})"}
            available = MAX_CHARS - 1200 - _encoded_size(result)
            while item["value_labels"] and _encoded_size(item) > available:
                item["value_labels"].pop()
                item["value_labels_truncated"] = True
            if not _append(result, item, "variables"):
                result.update(truncated=True, next_start_variable=number)
                break
            if item["value_labels_truncated"] or len(label) > 2000:
                result["truncated"] = True
        if query and not result["variables"]:
            result["status"] = "no_matches"
        result["notes"].append("Only file metadata was read; no observation rows or raw-value samples were requested.")
        return _finish(result)
    except Exception as exc:
        return _error("dataset_metadata", f"Unreadable metadata: {type(exc).__name__}: {exc}")
