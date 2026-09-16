"""Reader and conversion-record checks on real files, without launching Stata."""
from __future__ import annotations

import csv
from pathlib import Path
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dataset_profile as dp
import name_lineage as lineage


def write_csv(path, names, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(names)
        writer.writerows(rows)


def record_mapping(target, source, source_names, target_names, *, sheet=None):
    selection = lineage.capture_source_inventory(source)["source_selection"]
    if sheet is not None:
        selection["sheet"] = sheet
    return lineage.write_name_lineage(target, source, columns=[
        {"source_ordinal": index, "source_name": left, "target_name": right}
        for index, (left, right) in enumerate(zip(source_names, target_names), 1)],
        importer={"name": "test observed writer", "version": pd.__version__, "options": {}},
        source_selection=selection)


@pytest.mark.parametrize("headers,error", [(["a", "a"], "duplicate_column_names"),
                                          (["a", ""], "blank_column_name")])
def test_csv_headers_are_checked_before_pandas_can_mangle_them(tmp_path, headers, error):
    path = tmp_path / "source.csv"
    write_csv(path, headers, [[1, 2], [3, 4]])
    profile, = dp.profile_file(path)
    assert not profile.read_ok and profile.error == error


def test_case_and_unicode_headers_are_preserved_exactly(tmp_path):
    path = tmp_path / "source.csv"
    names = ["A", "a", "a.1", "NA", "01", "año", "  spaced  "]
    write_csv(path, names, [[1] * len(names), [2] * len(names)])
    profile, = dp.profile_file(path)
    assert profile.read_ok and [column.name for column in profile.columns] == names


def test_quoted_multiline_header_is_read_as_one_original_name(tmp_path):
    path = tmp_path / "source.csv"
    names = ["line\nbreak", "value"]
    write_csv(path, names, [[1, 2], [3, 4]])
    profile, = dp.profile_file(path)
    assert profile.read_ok and [column.name for column in profile.columns] == names


@pytest.mark.parametrize("delimiter", [",", "\t"])
def test_txt_uses_the_same_unambiguous_delimiter_as_conversion(tmp_path, delimiter):
    path = tmp_path / "source.txt"
    path.write_text(delimiter.join(["a", "b"]) + "\n1" + delimiter + "2\n3" + delimiter + "4\n")
    inventory = lineage.capture_source_inventory(path)
    profile, = dp.profile_file(path)
    assert profile.read_ok
    assert profile.source_selection["delimiter"] == inventory["source_selection"]["delimiter"]
    assert profile.n_rows == inventory["rows"] == 2


def test_latin1_fallback_in_data_rows_matches_converter_encoding(tmp_path):
    path = tmp_path / "source.csv"
    path.write_bytes("name,amount\ncafé,1\nthé,2\n".encode("latin-1"))
    inventory = lineage.capture_source_inventory(path)
    profile, = dp.profile_file(path)
    assert profile.read_ok
    assert profile.source_selection["encoding"] == inventory["source_selection"]["encoding"] == "ISO-8859-1"


@pytest.mark.parametrize("encoding", ["utf-16", "utf-32"])
def test_known_unsupported_unicode_encoding_is_not_guessed_as_latin1(tmp_path, encoding):
    path = tmp_path / "source.csv"
    path.write_bytes("name,amount\ncafé,1\nthé,2\n".encode(encoding))
    profile, = dp.profile_file(path)
    assert not profile.read_ok and profile.error == "unsupported_text_encoding:utf16_or_utf32"


def test_duplicate_dataframe_columns_return_not_checked_instead_of_crashing():
    profile = dp._profile_frame(Path("source.sav"), ".sav", pd.DataFrame([[1, 2]], columns=["x", "x"]), None)
    assert not profile.read_ok and profile.error == "duplicate_column_names"


def test_excel_uses_only_the_first_worksheet_even_if_another_matches(tmp_path):
    source, target = tmp_path / "book.xlsx", tmp_path / "target.dta"
    frame = pd.DataFrame({"pid": [1, 2], "value": [3, 4]})
    with pd.ExcelWriter(source) as writer:
        pd.DataFrame({"cover": ["Survey documentation"]}).to_excel(writer, sheet_name="Cover", index=False)
        frame.to_excel(writer, sheet_name="Data", index=False)
    frame.to_stata(target, write_index=False)
    profiles = dp.profile_file(source)
    assert len(profiles) == 1 and profiles[0].sheet == "Cover"
    assert dp.compare_profiles(dp.profile_file(target)[0], profiles[0]).verdict != "agrees"


def test_excel_numeric_and_literal_na_headers_survive_the_reader(tmp_path):
    path = tmp_path / "book.xlsx"
    frame = pd.DataFrame([[1.5, 2, 3], [2.5, 4, 5]], columns=[2001, "NA", "A"])
    frame.to_excel(path, index=False)
    profile, = dp.profile_file(path)
    assert profile.read_ok
    assert [column.name for column in profile.columns] == ["2001", "NA", "A"]


@pytest.mark.parametrize("headers,error", [(["x", "x"], "duplicate_column_names"),
                                          (["x", ""], "blank_column_name")])
def test_excel_rejects_duplicate_or_blank_original_headers(tmp_path, headers, error):
    path = tmp_path / "book.xlsx"
    pd.DataFrame([[1, 2], [3, 4]], columns=headers).to_excel(path, index=False)
    profile, = dp.profile_file(path)
    assert not profile.read_ok and profile.error == error


def test_xls_reader_reports_its_required_library_if_unavailable(tmp_path, monkeypatch):
    path = tmp_path / "legacy.xls"
    path.write_bytes(b"placeholder")
    def unavailable(*args, **kwargs):
        raise ImportError("xlrd is unavailable")
    monkeypatch.setattr(dp.pd, "ExcelFile", unavailable)
    profile, = dp.profile_file(path)
    assert not profile.read_ok and profile.error == "reader_unavailable:xlrd"


def test_verified_real_file_map_handles_case_collision_in_both_directions(tmp_path):
    source, target = tmp_path / "source.csv", tmp_path / "target.dta"
    original, actual = ["A", "a"], ["a", "a1"]
    rows = [[1, 99], [2, 88], [3, 77]]
    write_csv(source, original, rows)
    pd.DataFrame(rows, columns=actual).to_stata(target, write_index=False)
    record_mapping(target, source, original, actual)
    source_profile, = dp.profile_file(source)
    target_profile, = dp.profile_file(target)
    for left, right in ((source_profile, target_profile), (target_profile, source_profile)):
        result = dp.compare_profiles(left, right)
        assert result.verdict == "agrees", result
        assert "verified conversion lineage" in result.notes[0]


@pytest.mark.parametrize("text,verdict", [("plain ASCII", "agrees"), ("café", "not_checked")])
def test_native_ascii_evidence_requires_ascii_bytes_matching_the_fingerprint(tmp_path, text, verdict):
    source, target = tmp_path / "source.csv", tmp_path / "target.dta"
    original, actual = ["1 bad name", "amount"], ["_v1", "amount"]
    rows = [[text, 1], [text, 2]]
    write_csv(source, original, rows)
    pd.DataFrame(rows, columns=actual).to_stata(target, write_index=False, version=118)
    selection = lineage.capture_source_inventory(source)["source_selection"]
    # For the non-ASCII parameter this deliberately forges the assertion while
    # retaining valid fingerprints. The comparer must inspect the actual bytes.
    selection["encoding"] = "ASCII"
    lineage.write_name_lineage(target, source, columns=[
        {"source_ordinal": index, "source_name": left, "target_name": right}
        for index, (left, right) in enumerate(zip(original, actual), 1)],
        importer={"name": "Stata import delimited", "version": "16.0",
                  "options": {"encoding_evidence": "source_bytes_ascii", "reported_encoding": None}},
        source_selection=selection)
    source_profile, = dp.profile_file(source)
    target_profile, = dp.profile_file(target)
    for left, right in ((source_profile, target_profile), (target_profile, source_profile)):
        result = dp.compare_profiles(left, right)
        assert result.verdict == verdict, result
        if verdict == "not_checked":
            assert result.reason == "lineage_profile_mismatch"


def test_ascii_label_alone_is_not_an_alias_for_utf8(tmp_path):
    source, target = tmp_path / "source.csv", tmp_path / "target.dta"
    original, actual = ["1 bad name", "amount"], ["_v1", "amount"]
    rows = [[1, 2], [3, 4]]
    write_csv(source, original, rows)
    pd.DataFrame(rows, columns=actual).to_stata(target, write_index=False)
    selection = lineage.capture_source_inventory(source)["source_selection"]
    selection["encoding"] = "ASCII"
    lineage.write_name_lineage(target, source, columns=[
        {"source_ordinal": index, "source_name": left, "target_name": right}
        for index, (left, right) in enumerate(zip(original, actual), 1)],
        importer={"name": "unknown writer", "version": "1", "options": {}}, source_selection=selection)
    result = dp.compare_profiles(dp.profile_file(target)[0], dp.profile_file(source)[0])
    assert result.verdict == "not_checked" and result.reason == "lineage_profile_mismatch"


def test_verified_real_excel_map_uses_exact_selected_worksheet(tmp_path):
    source, target = tmp_path / "source.xlsx", tmp_path / "target.dta"
    rows = [[1, 2], [3, 4]]
    pd.DataFrame(rows, columns=[2001, "NA"]).to_excel(source, sheet_name="Data", index=False)
    pd.DataFrame(rows, columns=["A", "NA"]).to_stata(target, write_index=False)
    record_mapping(target, source, ["2001", "NA"], ["A", "NA"], sheet="Data")
    result = dp.compare_profiles(dp.profile_file(target)[0], dp.profile_file(source)[0])
    assert result.verdict == "agrees", result
    record_mapping(target, source, ["2001", "NA"], ["A", "NA"], sheet="Different sheet")
    result = dp.compare_profiles(dp.profile_file(target)[0], dp.profile_file(source)[0])
    assert result.verdict == "not_checked"


def test_changed_file_cannot_use_its_old_name_mapping(tmp_path):
    source, target = tmp_path / "source.csv", tmp_path / "target.dta"
    original, actual = ["1 bad name", "valid"], ["_v1", "valid"]
    rows = [[1, 2], [3, 4]]
    write_csv(source, original, rows)
    pd.DataFrame(rows, columns=actual).to_stata(target, write_index=False)
    record_mapping(target, source, original, actual)
    write_csv(source, original, [[99, 2], [88, 4]])
    result = dp.compare_profiles(dp.profile_file(target)[0], dp.profile_file(source)[0])
    assert result.verdict == "not_checked"
    assert any("stale" in note for note in result.notes)


def test_cached_profile_does_not_adopt_a_newer_valid_mapping(tmp_path):
    source, target = tmp_path / "source.csv", tmp_path / "target.dta"
    original, actual = ["A", "a"], ["a", "a1"]
    rows = [[1, 99], [2, 88]]
    write_csv(source, original, rows)
    pd.DataFrame(rows, columns=actual).to_stata(target, write_index=False)
    cached_source = dp.profile_file(source)[0]
    write_csv(source, original, [[8, 99], [9, 88]])
    record_mapping(target, source, original, actual)
    result = dp.compare_profiles(dp.profile_file(target)[0], cached_source)
    assert result.verdict == "not_checked"
    assert any("changed since profiling" in note for note in result.notes)


def test_profile_detects_a_file_change_during_its_read(tmp_path, monkeypatch):
    path = tmp_path / "source.csv"
    write_csv(path, ["a", "b"], [[1, 2], [3, 4]])
    real = dp.pd.read_csv
    def changing(*args, **kwargs):
        frame = real(*args, **kwargs)
        write_csv(path, ["a", "b"], [[99, 88], [77, 66]])
        return frame
    monkeypatch.setattr(dp.pd, "read_csv", changing)
    profile, = dp.profile_file(path)
    assert not profile.read_ok and profile.error == "file_changed_during_profile"
