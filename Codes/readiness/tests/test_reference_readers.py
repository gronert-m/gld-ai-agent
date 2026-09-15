"""Reference readers keep citations, bounds, and metadata-only access honest."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reference_readers as readers


@pytest.fixture
def root(tmp_path):
    return tmp_path


def assert_bounded(result):
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
    assert len(encoded) <= readers.MAX_CHARS
    assert json.loads(encoded) == result


def test_do_pages_and_late_literal_search(root):
    path = root / "reference.do"
    path.write_text("\n".join(f"line {n}" if n != 410 else "* EDUCATION recodes: educat7"
                              for n in range(1, 451)) + "\n")
    page = readers.read_reference(path, start_line=201, max_lines=3)
    assert [item["line"] for item in page["items"]] == [201, 202, 203]
    assert page["items"][0]["citation"] == "line 201"
    assert page["next_start_line"] == 204
    assert page["truncated"]
    found = readers.read_reference(path, query="education")
    assert found["status"] == "ok"
    assert found["items"][0]["line"] == 410
    assert found["total_lines"] == 450
    assert found["scan_complete"]
    assert readers.read_reference(path, query="[no regex]")["status"] == "no_matches"
    assert_bounded(found)


@pytest.mark.parametrize("suffix", [".ado", ".md", ".txt", ".csv", ".tsv", ".json", ".log"])
def test_plain_formats_are_read_as_text_without_execution(root, suffix):
    path = root / ("reference" + suffix)
    path.write_text("erase important_file\nEducation labels\n")
    result = readers.read_reference(path)
    assert [item["text"] for item in result["items"]] == ["erase important_file", "Education labels"]
    assert len(list(root.iterdir())) == 1


def test_line_and_character_caps_produce_valid_objects(root):
    path = root / "large.do"
    path.write_text("normal\n" * 250)
    result = readers.read_reference(path, max_lines=9999)
    assert len(result["items"]) == 200
    assert result["next_start_line"] == 201
    path.write_text('"\\' * 20000 + "\nsecond line\n")
    result = readers.read_reference(path)
    assert result["items"][0]["text_truncated"]
    assert result["truncated"]
    assert_bounded(result)


def test_search_scan_cap_does_not_claim_document_was_fully_searched(root, monkeypatch):
    monkeypatch.setattr(readers, "MAX_SCAN_BYTES", 32)
    path = root / "scan.do"
    path.write_text("padding\n" * 10 + "education\n")
    result = readers.read_reference(path, query="education")
    assert result["status"] == "no_matches"
    assert not result["scan_complete"]
    assert result["truncated"]
    assert "total_lines" not in result


def test_invalid_unicode_has_an_explicit_note(root):
    path = root / "legacy.do"
    path.write_bytes(b"a\xffb\n")
    result = readers.read_reference(path)
    assert "replaced" in " ".join(result["notes"])
    assert result["items"][0]["line"] == 1


def test_casefold_expansion_preserves_original_character_offsets(root):
    path = root / "unicode.do"
    text = "ß" * 200 + " -- Education " + "context " * 200
    path.write_text(text + "\n")
    result = readers.read_reference(path, query="education")
    item = result["items"][0]
    start = text.index("Education") - 160
    assert item["column_start"] == start + 1
    assert item["text"] == text[start:start + 900]
    assert "Education" in item["text"]


def test_pdf_pages_and_scanned_no_text(root):
    from reportlab.pdfgen.canvas import Canvas
    from pypdf import PdfWriter
    path = root / "report.pdf"
    canvas = Canvas(str(path))
    for number in range(1, 13):
        canvas.drawString(72, 720, f"Education reference page {number}")
        canvas.showPage()
    canvas.save()
    result = readers.read_reference(path, pages="3,7")
    assert [item["page"] for item in result["items"]] == [3, 7]
    assert result["items"][1]["citation"] == "page 7"
    assert "page 7" in result["items"][1]["text"]
    first = readers.read_reference(path)
    assert len(first["items"]) == 10
    assert first["next_page"] == 11
    assert first["truncated"]
    assert readers.read_reference(path, pages="0")["status"] == "error"
    blank = root / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    with blank.open("wb") as handle:
        writer.write(handle)
    scanned = readers.read_reference(blank)
    assert scanned["status"] == "no_text"
    assert "OCR was not performed" in " ".join(scanned["notes"])
    assert_bounded(first)


def test_docx_paragraph_offsets_and_incomplete_tables_are_explicit(root):
    from docx import Document
    path = root / "report.docx"
    doc = Document()
    for number in range(1, 8):
        doc.add_paragraph(f"Paragraph {number}: education")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "A table-only fact"
    doc.save(path)
    result = readers.read_reference(path, start_line=3, max_lines=2)
    assert [item["paragraph"] for item in result["items"]] == [3, 4]
    assert result["next_start_line"] == 5
    assert result["truncated"]
    assert "table cells" in " ".join(result["notes"])
    assert_bounded(result)


def test_xlsx_sheet_rows_cells_search_and_formulas(root):
    from openpyxl import Workbook
    path = root / "report.xlsx"
    book = Workbook()
    book.active.title = "Overview"
    book.active.append(["Education", "=1+1"])
    sheet = book.create_sheet("Mappings")
    for number in range(1, 66):
        sheet.append([number, "education" if number == 62 else "row"])
    book.save(path)
    book.close()
    result = readers.read_reference(path, sheet="Mappings", start_line=10, max_lines=2)
    assert [item["row"] for item in result["items"]] == [10, 11]
    assert result["items"][0]["cells"][0] == {"cell": "A10", "value": 10}
    assert result["next_start_line"] == 12
    found = readers.read_reference(path, sheet="Mappings", query="education")
    assert found["items"][0]["row"] == 62
    formula = readers.read_reference(path)
    assert formula["items"][0]["cells"][1]["value"] == "=1+1"
    missing = readers.read_reference(path, sheet="Absent")
    assert missing["status"] == "error"
    assert missing["available_sheets"] == ["Overview", "Mappings"]
    assert_bounded(result)


def test_xlsx_caps_are_visible(root):
    from openpyxl import Workbook
    path = root / "wide.xlsx"
    book = Workbook()
    for _ in range(75):
        book.active.append(list(range(40)))
    book.save(path)
    book.close()
    result = readers.read_reference(path, max_lines=10000)
    assert len(result["items"]) <= 50
    assert all(len(item["cells"]) == 30 for item in result["items"])
    assert result["truncated"]
    assert result["total_columns"] == 40
    assert result["next_start_line"] is not None
    assert_bounded(result)


def test_sheet_scan_limit_keeps_the_unreturned_match_for_next_page(root, monkeypatch):
    from openpyxl import Workbook
    monkeypatch.setattr(readers, "MAX_SCAN_ROWS", 3)
    path = root / "scan_edge.xlsx"
    book = Workbook()
    for text in ("education first", "other", "education last scanned", "later"):
        book.active.append([text])
    book.save(path)
    book.close()
    first = readers.read_reference(path, max_lines=1, query="education")
    assert first["items"][0]["row"] == 1
    assert first["next_start_line"] == 3
    second = readers.read_reference(path, max_lines=1, query="education",
                                    start_line=first["next_start_line"])
    assert second["items"][0]["row"] == 3


def test_large_quoted_spreadsheet_cells_still_make_pagination_progress(root):
    from openpyxl import Workbook
    path = root / "large_cells.xlsx"
    book = Workbook()
    book.active.append(['"\\' * 1000 for _ in range(30)])
    book.save(path)
    book.close()
    result = readers.read_reference(path)
    assert len(result["items"]) == 1
    assert result["truncated"]
    assert result["items"][0]["cells"][0]["text_truncated"]
    assert_bounded(result)


def test_xls_uses_real_legacy_fixture(root):
    fixture = Path(__file__).resolve().parents[2] / "varprofile/tests/fixtures/layout_sample.xls"
    path = root / "reference.xls"
    shutil.copyfile(fixture, path)
    result = readers.read_reference(path)
    assert result["status"] == "ok"
    assert result["items"]
    assert "What is your age?" in json.dumps(result)
    assert "cached" in " ".join(result["notes"])


@pytest.mark.parametrize("extension", [".dta", ".sav"])
def test_dataset_profile_reads_genuine_metadata_only(root, extension):
    import pandas as pd
    import pyreadstat
    path = root / ("reference" + extension)
    frame = pd.DataFrame({"education": [1, 2], "sensitive": ["DO_NOT_RETURN_RAW_SAMPLE", "private"]})
    writer = pyreadstat.write_dta if extension == ".dta" else pyreadstat.write_sav
    writer(frame, str(path), column_labels={"education": "Highest education completed"},
           variable_value_labels={"education": {1: "Primary", 2: "Secondary"}})
    name = "read_dta" if extension == ".dta" else "read_sav"
    original = getattr(pyreadstat, name)
    with mock.patch.object(pyreadstat, name, wraps=original) as observed:
        result = readers.profile_reference(path)
    assert observed.call_args.kwargs == {"metadataonly": True}
    assert result["status"] == "ok"
    assert result["metadata_only"]
    assert result["row_count"] == 2
    assert result["column_count"] == 2
    variable = result["variables"][0]
    assert variable["label"] == "Highest education completed"
    assert variable["value_labels"] == [{"code": 1.0, "label": "Primary"}, {"code": 2.0, "label": "Secondary"}]
    assert variable["storage_type"]
    assert "DO_NOT_RETURN_RAW_SAMPLE" not in json.dumps(result)
    redirected = readers.read_reference(path)
    assert redirected["status"] == "unsupported"
    assert "profile_reference_dataset" in redirected["error"]
    assert_bounded(result)


def test_wide_metadata_paginates_and_searches_beyond_default_page(root):
    import pandas as pd
    import pyreadstat
    path = root / "wide.dta"
    values = {f"v{number}": [1, 2] for number in range(1, 81)}
    values["education"] = [1, 2]
    pyreadstat.write_dta(pd.DataFrame(values), str(path),
                        column_labels={"education": "Highest schooling level"})
    first = readers.profile_reference(path, max_variables=3)
    assert len(first["variables"]) == 3
    assert first["next_start_variable"] == 4
    following = readers.profile_reference(path, start_variable=4, max_variables=2)
    assert following["variables"][0]["name"] == "v4"
    found = readers.profile_reference(path, query="schooling")
    assert found["variables"][0]["index"] == 81
    assert found["variables"][0]["name"] == "education"
    assert readers.profile_reference(path, query="absent")["status"] == "no_matches"
    assert_bounded(found)


def test_value_label_budget_is_explicit_and_returns_the_variable(root):
    import pandas as pd
    import pyreadstat
    path = root / "many_labels.dta"
    pyreadstat.write_dta(pd.DataFrame({"education": [1, 2]}), str(path),
                        variable_value_labels={"education": {number: '"\\' * 200
                                                               for number in range(50)}})
    result = readers.profile_reference(path)
    assert len(result["variables"]) == 1
    variable = result["variables"][0]
    assert variable["value_labels_total"] == 50
    assert len(variable["value_labels"]) <= 30
    assert variable["value_labels_truncated"]
    assert_bounded(result)


def test_unsupported_and_damaged_files_are_honest(root):
    legacy = root / "report.doc"
    legacy.write_bytes(b"old Word")
    assert readers.read_reference(legacy)["status"] == "unsupported"
    broken = root / "broken.pdf"
    broken.write_bytes(b"not a PDF")
    assert readers.read_reference(broken)["status"] == "error"
    assert readers.read_reference(root / "missing.do")["status"] == "error"
    assert readers.profile_reference(legacy)["status"] == "unsupported"
    broken_data = root / "broken.dta"
    broken_data.write_bytes(b"not a dataset")
    assert readers.profile_reference(broken_data)["status"] == "error"
