"""Observed lineage is complete, immutable-file-bound and never a rename guess."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import shutil
import sys

import pandas as pd
import pyreadstat
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import name_lineage as lineage


def write_csv(path, names, rows=((1, 2),), delimiter=","):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        writer.writerow(names)
        writer.writerows(rows)


@pytest.fixture
def pair(tmp_path):
    source, target = tmp_path / "original.csv", tmp_path / "converted.dta"
    write_csv(source, ["long source name", "Age"])
    pd.DataFrame({"_v1": [1.0], "Age": [2.0]}).to_stata(target, write_index=False, version=118)
    columns = [{"source_ordinal": 1, "source_name": "long source name", "target_name": "_v1"},
               {"source_ordinal": 2, "source_name": "Age", "target_name": "Age"}]
    kwargs = dict(columns=columns, importer={"name": "test importer", "version": "1", "options": {}},
                  source_selection={"sheet": None, "header_row": 1, "full_table": True, "order_preserved": True},
                  source_fingerprint=lineage.fingerprint_file(source))
    return source, target, kwargs


def test_complete_mapping_includes_unchanged_name_and_verifies_actual_files(pair):
    source, target, kwargs = pair
    path = lineage.write_name_lineage(target, source, **kwargs)
    assert path == Path(str(target) + ".names.json")
    report = lineage.read_verified_lineage(target, source)
    assert report["status"] == "verified"
    assert report["columns"] == kwargs["columns"]
    assert report["source"] == lineage.fingerprint_file(source)
    assert report["target"] == lineage.fingerprint_file(target)
    assert str(target.parent) not in path.read_text()


def test_sidecar_staging_relocation_keeps_same_basename_valid(pair, tmp_path):
    source, target, kwargs = pair
    sidecar = lineage.write_name_lineage(target, source, **kwargs)
    destination = tmp_path / "published"
    destination.mkdir()
    final = destination / target.name
    target.rename(final)
    sidecar.rename(lineage.sidecar_path(final))
    assert lineage.read_verified_lineage(final, source)["status"] == "verified"


@pytest.mark.parametrize("changed", ["source", "target"])
def test_stale_content_cannot_provide_columns(pair, changed):
    source, target, kwargs = pair
    lineage.write_name_lineage(target, source, **kwargs)
    with (source if changed == "source" else target).open("ab") as handle:
        handle.write(b"changed")
    report = lineage.read_verified_lineage(target, source)
    assert report["status"] == "stale" and report["columns"] == []
    assert changed in report["warnings"][0]


def test_changed_source_after_inventory_does_not_publish(pair):
    source, target, kwargs = pair
    source.write_text("different header\n1\n")
    with pytest.raises(lineage.LineageError, match="source changed"):
        lineage.write_name_lineage(target, source, **kwargs)
    assert not lineage.sidecar_path(target).exists()


def test_wrong_actual_output_order_or_partial_mapping_is_refused(pair):
    source, target, kwargs = pair
    for columns in (kwargs["columns"][:1], [dict(c, target_name=n) for c, n in zip(kwargs["columns"], ["Age", "_v1"]) ]):
        with pytest.raises(lineage.LineageError, match="actual reopened"):
            lineage.write_name_lineage(target, source, **{**kwargs, "columns": columns})
    assert not lineage.sidecar_path(target).exists()


def test_duplicate_source_headers_are_preserved_by_ordinal(pair):
    source, target, kwargs = pair
    columns = [dict(c, source_name="same") for c in kwargs["columns"]]
    lineage.write_name_lineage(target, source, **{**kwargs, "columns": columns})
    assert lineage.read_verified_lineage(target, source)["columns"] == columns


@pytest.mark.parametrize("mutation", ["schema_bool", "ordinal", "target_duplicate", "partial", "no_order", "unsafe_source_name"])
def test_malformed_manifest_is_invalid_not_usable(pair, mutation):
    source, target, kwargs = pair
    sidecar = lineage.write_name_lineage(target, source, **kwargs)
    record = json.loads(sidecar.read_text())
    if mutation == "schema_bool":
        record["schema_version"] = True
    elif mutation == "ordinal":
        record["columns"][0]["source_ordinal"] = 2
    elif mutation == "target_duplicate":
        record["columns"][1]["target_name"] = "_v1"
    elif mutation == "partial":
        record["source_selection"]["full_table"] = False
    elif mutation == "no_order":
        record["source_selection"]["order_preserved"] = False
    else:
        record["source"]["name"] = "../secret.csv"
    sidecar.write_text(json.dumps(record))
    report = lineage.read_verified_lineage(target, source)
    assert report["status"] == "invalid" and report["columns"] == []


def test_hash_valid_but_wrong_names_is_invalid(pair):
    source, target, kwargs = pair
    sidecar = lineage.write_name_lineage(target, source, **kwargs)
    record = json.loads(sidecar.read_text())
    record["columns"][0]["target_name"] = "invented"
    sidecar.write_text(json.dumps(record))
    report = lineage.read_verified_lineage(target, source)
    assert report["status"] == "invalid" and "reopened" in report["warnings"][0]


def test_absent_source_is_unverified_and_header_does_not_follow_it(pair, monkeypatch):
    source, target, kwargs = pair
    lineage.write_name_lineage(target, source, **kwargs)
    source.unlink()
    assert lineage.read_lineage_header(target)["source"]["name"] == source.name
    report = lineage.read_verified_lineage(target, source)
    assert report["status"] == "unverified" and "unavailable" in report["warnings"][0]
    monkeypatch.setattr(lineage, "fingerprint_file", lambda *a: pytest.fail("no implicit source reads"))
    report = lineage.read_verified_lineage(target)
    assert report["status"] == "unverified" and report["columns"] == []


def test_sidecar_read_is_bounded_and_links_are_refused(pair, tmp_path, monkeypatch):
    source, target, kwargs = pair
    path = lineage.write_name_lineage(target, source, **kwargs)
    monkeypatch.setattr(lineage, "MAX_SIDECAR_BYTES", 1)
    assert lineage.read_verified_lineage(target, source)["status"] == "invalid"
    monkeypatch.undo()
    external = tmp_path / "elsewhere.json"
    path.rename(external)
    path.symlink_to(external)
    assert lineage.read_verified_lineage(target, source)["status"] == "invalid"


@pytest.mark.parametrize("extension,delimiter", [(".csv", ","), (".tsv", "\t"), (".tab", "\t"), (".txt", "\t")])
def test_delimited_headers_preserve_case_duplicates_blanks_unicode_and_na(tmp_path, extension, delimiter):
    path = tmp_path / ("source" + extension)
    names = ["Age", "age", "01", "", "bad name", "a" * 33, "NA", "nan", "école", "Age"]
    write_csv(path, names, [range(len(names))], delimiter)
    inventory = lineage.capture_source_inventory(path)
    assert inventory["names"] == names and inventory["rows"] == 1
    assert inventory["source_selection"]["delimiter"] == delimiter
    assert inventory["source_selection"]["header_row"] == 1


def test_latin1_source_encoding_is_recorded(tmp_path):
    path = tmp_path / "data.csv"
    path.write_bytes("âge,nom\n1,é\n".encode("latin-1"))
    inventory = lineage.capture_source_inventory(path)
    assert inventory["names"] == ["âge", "nom"]
    assert inventory["source_selection"]["encoding"] == "ISO-8859-1"


@pytest.mark.parametrize("encoding", ["utf-16", "utf-32"])
def test_unicode_bom_is_not_misidentified_as_latin1(tmp_path, encoding):
    path = tmp_path / "data.csv"
    path.write_bytes("age,name\n1,a\n".encode(encoding))
    with pytest.raises(lineage.LineageError, match="unsupported_text_encoding"):
        lineage.capture_source_inventory(path)


@pytest.mark.parametrize("contents,extension", [("a,b\n1,2,3\n", ".csv"), ('"a\nb",c\n1,2\n', ".csv"), ("a,b\tc\n1,2\t3\n", ".txt")])
def test_ambiguous_or_partial_header_layout_is_not_guessed(tmp_path, contents, extension):
    path = tmp_path / ("data" + extension)
    path.write_text(contents)
    with pytest.raises(lineage.LineageError):
        lineage.capture_source_inventory(path)


def test_sav_inventory_uses_metadata_names_and_rows(tmp_path):
    path = tmp_path / "data.sav"
    pyreadstat.write_sav(pd.DataFrame({"Age": [1, 2], "place": ["A", "B"]}), str(path))
    inventory = lineage.capture_source_inventory(path)
    assert inventory["names"] == ["Age", "place"] and inventory["rows"] == 2


def test_excel_inventory_first_sheet_numeric_headers_and_order(tmp_path):
    import openpyxl
    path = tmp_path / "data.xlsx"
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Source table"
    sheet.append(["Name", 2001, "01", "Name"])
    sheet.append(["a", 2, 3, 4])
    workbook.create_sheet("Other").append(["must not select"])
    workbook.save(path)
    inventory = lineage.capture_source_inventory(path)
    assert inventory["names"] == ["Name", "2001", "01", "Name"]
    assert inventory["source_selection"]["sheet"] == "Source table"
    assert inventory["source_selection"]["cellrange"] == "A1"


@pytest.mark.parametrize("header", [None, "=1+1"])
def test_excel_ambiguous_origin_or_formula_header_is_unverified(tmp_path, header):
    import openpyxl
    path = tmp_path / "data.xlsx"
    workbook = openpyxl.Workbook()
    workbook.active.append([header, "age"])
    workbook.active.append([1, 2])
    workbook.save(path)
    with pytest.raises(lineage.LineageError, match="explicit reviewed selection"):
        lineage.capture_source_inventory(path)


def test_missing_xls_reader_is_an_explicit_unverified_capability(tmp_path, monkeypatch):
    path = tmp_path / "data.xls"
    path.write_bytes(b"old workbook")
    monkeypatch.setitem(sys.modules, "xlrd", None)
    with pytest.raises(lineage.LineageError, match="xlrd is unavailable"):
        lineage.capture_source_inventory(path)
