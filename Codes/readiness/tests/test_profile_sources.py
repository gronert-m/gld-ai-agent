"""Profile comparisons consume complete metadata or explicitly reject the source."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import profile_sources as sources


PROFILE = ["source_dataset", "variable", "variable_label", "storage_type", "value_label_name"]
CATEGORY = ["source_dataset", "variable", "raw_value", "value_label", "n_obs"]
GOLDEN = Path(__file__).resolve().parents[2] / "varprofile/tests/fixtures/golden/twinfix_2021_lfs_raw_harmonizer_workbook.xlsx"


def workbook(tmp_path, profiles, categories=None, *, profile_header=PROFILE, category_header=CATEGORY, suffix=".xlsx"):
    import openpyxl

    path = tmp_path / ("profile" + suffix)
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = sources.PROFILE_SHEET
    sheet.append(profile_header)
    for row in profiles:
        sheet.append(row)
    if categories is not None:
        sheet = book.create_sheet(sources.CATEGORY_SHEET)
        sheet.append(category_header)
        for row in categories:
            sheet.append(row)
    book.save(path)
    book.close()
    return path


def profile_csv(tmp_path, rows, header=PROFILE):
    path = tmp_path / "fixture_variable_profile_combined.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def test_committed_producer_workbook_needs_exact_dataset_selection():
    with pytest.raises(sources.ProfileSelectionError) as error:
        sources.load_profile(GOLDEN)
    assert error.value.available_datasets == ["B_upper.dta", "a_lower.dta"]
    assert error.value.available_dataset_count == 2
    result = sources.load_profile(GOLDEN, "B_upper.dta")
    assert len(result["variables"]) == 15
    assert result["category_basis"] == "observed_codes"
    assert result["variables"]["sex"]["categories"]["1"]["label"] == "Male"
    assert not result["variables"]["wage"]["categories_available"]
    assert result["source"]["dataset"] == "B_upper.dta"
    assert "snapshot" in " ".join(result["notes"])


@pytest.mark.parametrize("suffix", [".xlsx", ".xlsm"])
def test_workbook_preserves_provenance_statistics_and_citations(tmp_path, suffix):
    path = workbook(tmp_path,
        [["people.dta", "sex", "Gender proposal", "byte", "sex_lbl", "proposed (sure)", 10, 8, 2, 2, 1.5, 1, 2, "ignored target"]],
        [["people.dta", "sex", 1, "Male", 4, "raw"], ["people.dta", "sex", 2, "Female proposal", 4, "reviewed"]],
        profile_header=PROFILE + ["label_source", *sources.STATISTICS, "selected_gld_target"],
        category_header=CATEGORY + ["label_source"], suffix=suffix)
    before = path.read_bytes()
    result = sources.load_profile(path)
    item = result["variables"]["sex"]
    assert item["label_source"] == "proposed (sure)"
    assert item["statistics"] == {"total_obs": 10, "nonmissing": 8, "missing": 2,
        "distinct_nonmissing": 2, "mean": 1.5, "min": 1, "max": 2}
    assert item["categories"]["2"]["label_source"] == "reviewed"
    assert item["categories"]["1"]["n_obs"] == 4
    assert item["categories"]["1"]["citation"] == "categorical_values!2:2"
    assert item["citation"] == "raw_variable_profile!2:2"
    assert item["categories_available"]
    assert "selected_gld_target" not in item
    assert path.read_bytes() == before
    json.dumps(result, allow_nan=False)


def test_numeric_placeholders_are_missing_but_literal_labels_and_proposals_survive(tmp_path):
    path = workbook(tmp_path,
        [["a.dta", "plain", "", "byte", ""], ["a.dta", "labelled", "", "byte", "set"],
         ["a.dta", "proposal", "", "byte", ""], ["a.dta", "text", "", "str2", ""]],
        [["a.dta", "plain", "1.5", "1.50", 2, ""], ["a.dta", "labelled", 1, "1", 2, "raw"],
         ["a.dta", "proposal", 1, "1", 2, "proposed (unsure)"],
         ["a.dta", "text", "01", "01", 2, ""], ["a.dta", "text", "1", "1", 2, ""]],
        category_header=CATEGORY + ["label_source"])
    variables = sources.load_profile(path)["variables"]
    assert variables["plain"]["categories"]["1.5"]["label"] == ""
    assert variables["plain"]["categories"]["1.5"]["label_source"] == "missing"
    assert variables["labelled"]["categories"]["1"]["label"] == "1"
    assert variables["proposal"]["categories"]["1"]["label_source"] == "proposed (unsure)"
    assert set(variables["text"]["categories"]) == {"01", "1"}
    assert variables["text"]["categories"]["01"]["label_source"] == "unspecified"
    assert variables["plain"]["label_source"] == "unspecified"


def test_csv_preserves_literal_na_nan_and_never_reads_sibling_categories(tmp_path):
    path = profile_csv(tmp_path, [["NA", "nan", "NA", "str3", "", "0", "", "nan"]],
                       PROFILE + ["total_obs", "mean", "selected_gld_target"])
    (tmp_path / "fixture_categorical_breakdown_combined.csv").write_text("not valid CSV at all")
    result = sources.load_profile(path)
    variable = result["variables"]["nan"]
    assert result["source"]["dataset"] == "NA"
    assert variable["label"] == "NA"
    assert variable["statistics"] == {"total_obs": 0}
    assert variable["value_label_name"] == ""
    assert variable["display_format"] is None
    assert variable["label_source"] == "unspecified"
    assert not variable["categories_available"]
    assert result["category_basis"] == "unavailable"
    assert "No companion file was read" in " ".join(result["notes"])


@pytest.mark.parametrize("categories", [None, []])
def test_absent_or_header_only_category_sheet_does_not_imply_zero_values(tmp_path, categories):
    path = workbook(tmp_path, [["a.dta", "x", "", "byte", ""]], categories)
    result = sources.load_profile(path)
    assert result["category_basis"] == ("unavailable" if categories is None else "observed_codes")
    assert not result["variables"]["x"]["categories_available"]
    assert result["variables"]["x"]["categories"] == {}


def test_selector_is_exact_and_choices_are_bounded(tmp_path):
    rows = [[f"folder_{n:02}/people.dta", "x", "", "byte", ""] for n in range(45)]
    path = profile_csv(tmp_path, rows)
    with pytest.raises(sources.ProfileSelectionError) as error:
        sources.load_profile(path, "people.dta")
    assert len(error.value.available_datasets) == sources.MAX_DATASET_CHOICES
    assert error.value.available_dataset_count == 45
    assert len(str(error.value)) < 300
    assert sources.load_profile(path, "folder_04/people.dta")["source"]["dataset"] == "folder_04/people.dta"


def test_selection_choices_bound_json_escaping_and_do_not_leak_requested_text():
    error = sources.ProfileSelectionError(["\x01" * 1500, "normal.dta"], "secret" * 5000)
    assert len(json.dumps(error.available_datasets, ensure_ascii=False)) <= sources.MAX_CHOICE_CHARS + 2
    assert error.available_datasets == ["normal.dta"]
    assert error.available_dataset_count == 2
    assert error.available_datasets_truncated
    assert "secret" not in str(error)


@pytest.mark.parametrize("raw, expected", [("01.00", "1"), ("1e0", "1"), (".5000", "0.5"),
    ("9007199254740993", "9007199254740993"), ("123456789012345678901234567890.50", "123456789012345678901234567890.5"),
    ("-0.00", "0"), (".a", ".a")])
def test_numeric_code_normalization_is_exact(raw, expected):
    assert sources.canonical_code(raw, numeric=True) == expected


@pytest.mark.parametrize("code", ["01", "1", "NA", "nan", " "])
def test_string_codes_are_not_coerced(code):
    assert sources.canonical_code(code, numeric=False) == code


@pytest.mark.parametrize("code", ["", "nan", "Infinity", "1e999999999", True])
def test_invalid_numeric_codes_are_rejected(code):
    with pytest.raises(sources.ProfileSourceError):
        sources.canonical_code(code, numeric=True)


@pytest.mark.parametrize("failure", ["duplicate_variable", "duplicate_code", "orphan_category", "bad_statistic", "unknown_storage"])
def test_malformed_inventories_are_rejected_in_full(tmp_path, failure):
    rows = [["a.dta", "x", "", "byte", "", 10]]
    cats = [["a.dta", "x", "1", "Yes", 2]]
    if failure == "duplicate_variable":
        rows.append(rows[0])
    elif failure == "duplicate_code":
        cats.append(["a.dta", "x", "1.0", "Same", 3])
    elif failure == "orphan_category":
        cats[0][1] = "absent"
    elif failure == "bad_statistic":
        rows[0][-1] = -1
    else:
        rows[0][3] = "ambiguous"
    path = workbook(tmp_path, rows, cats, profile_header=PROFILE + ["nonmissing"])
    with pytest.raises(sources.ProfileSourceError):
        sources.load_profile(path)


def test_invalid_unselected_dataset_cannot_hide_a_partial_input(tmp_path):
    path = profile_csv(tmp_path, [["a.dta", "x", "", "byte", ""],
        ["b.dta", "y", "", "byte", ""], ["b.dta", "y", "", "byte", ""]])
    with pytest.raises(sources.ProfileSourceError, match="duplicate"):
        sources.load_profile(path, "a.dta")


@pytest.mark.parametrize("header,rows", [([], []), (PROFILE, []),
    (["variable"], [["x"]]), (PROFILE + ["variable"], [["a", "x", "", "byte", "", "y"]]),
    (PROFILE, [["a", "x"]])])
def test_empty_and_malformed_csv_tables_are_rejected(tmp_path, header, rows):
    path = profile_csv(tmp_path, rows, header)
    with pytest.raises(sources.ProfileSourceError):
        sources.load_profile(path)


def test_formula_source_field_is_rejected_but_review_formula_is_ignored(tmp_path):
    path = workbook(tmp_path, [["a.dta", "x", "Label", "byte", "", "=1+1"]],
                    profile_header=PROFILE + ["harmonizer_note"])
    assert sources.load_profile(path)["variables"]["x"]["label"] == "Label"
    path = workbook(tmp_path, [["a.dta", "x", "=1+1", "byte", ""]])
    with pytest.raises(sources.ProfileSourceError, match="formula"):
        sources.load_profile(path)


@pytest.mark.parametrize("bound,value", [("MAX_RECORDS", 1), ("MAX_FIELD_CHARS", 3),
    ("MAX_INPUT_CHARS", 10), ("MAX_TABLE_BYTES", 1)])
def test_table_bounds_reject_instead_of_truncating_inventory(tmp_path, monkeypatch, bound, value):
    path = profile_csv(tmp_path, [["a.dta", "x", "label", "byte", ""], ["a.dta", "y", "", "byte", ""]])
    monkeypatch.setattr(sources, bound, value)
    with pytest.raises(sources.ProfileSourceError):
        sources.load_profile(path)


@pytest.mark.parametrize("suffix", [".dta", ".sav"])
def test_dataset_metadata_has_full_defined_labels_and_no_observation_statistics(tmp_path, monkeypatch, suffix):
    import pandas as pd
    import pyreadstat

    path = tmp_path / ("people" + suffix)
    frame = pd.DataFrame({"code": [1.0, 2.0], "secret": ["never return this row", "nor this one"]})
    labels = {number: f"Defined category {number}" for number in range(1, 305)}
    writer = pyreadstat.write_dta if suffix == ".dta" else pyreadstat.write_sav
    writer(frame, str(path), column_labels={"code": "All defined categories"}, variable_value_labels={"code": labels})
    read_name = "read_dta" if suffix == ".dta" else "read_sav"
    reader = getattr(pyreadstat, read_name)
    calls = []

    def metadata_only(*args, **kwargs):
        calls.append(kwargs)
        assert kwargs == {"metadataonly": True}
        return reader(*args, **kwargs)

    monkeypatch.setattr(pyreadstat, read_name, metadata_only)
    before = path.read_bytes()
    result = sources.load_profile(path)
    assert calls == [{"metadataonly": True}]
    item = result["variables"]["code"]
    assert item["statistics"] == {"total_obs": 2}
    assert len(item["categories"]) == 304
    assert item["categories"]["304"]["n_obs"] is None
    assert item["label_source"] == "raw"
    assert item["categories_available"]
    assert result["variables"]["secret"]["categories_available"]
    assert result["variables"]["secret"]["categories"] == {}
    assert result["category_basis"] == "defined_labels"
    assert "never return this row" not in json.dumps(result)
    assert path.read_bytes() == before


def test_metadata_inventory_limits_and_duplicates_are_not_silently_truncated(tmp_path, monkeypatch):
    import pyreadstat

    path = tmp_path / "fixture.dta"
    path.write_bytes(b"fixture metadata is injected")
    meta = SimpleNamespace(column_names=["x", "x"], number_columns=2, number_rows=1,
        column_names_to_labels={}, readstat_variable_types={"x": "double"},
        original_variable_types={}, variable_to_label={}, variable_value_labels={})
    monkeypatch.setattr(pyreadstat, "read_dta", lambda *a, **k: (None, meta))
    with pytest.raises(sources.ProfileSourceError, match="duplicate"):
        sources.load_profile(path)
    meta.column_names = ["x"]
    with pytest.raises(sources.ProfileSourceError, match="incomplete"):
        sources.load_profile(path)
    meta.number_columns = 1
    meta.variable_value_labels = {"x": {1: "Yes", "1.0": "Duplicate"}}
    with pytest.raises(sources.ProfileSourceError, match="Duplicate category"):
        sources.load_profile(path)
    meta.variable_value_labels = {"x": {1: "Yes"}}
    monkeypatch.setattr(sources, "MAX_RECORDS", 1)
    with pytest.raises(sources.ProfileSourceError, match="complete-input"):
        sources.load_profile(path)


def test_dataset_and_workbook_agree_on_missing_and_present_label_provenance(tmp_path):
    import pandas as pd
    import pyreadstat

    data = tmp_path / "people.dta"
    pyreadstat.write_dta(pd.DataFrame({"blank": [1.0, 2.0], "labelled": [1.0, 2.0]}), str(data),
        column_labels={"labelled": "Question label"},
        variable_value_labels={"labelled": {1: "", 2: "Two"}})
    saved = workbook(tmp_path,
        [["people.dta", "blank", "", "double", "", "missing"],
         ["people.dta", "labelled", "Question label", "double", "labels", "raw"]],
        [["people.dta", "labelled", 1, "", 1, "missing"],
         ["people.dta", "labelled", 2, "Two", 1, "raw"]],
        profile_header=PROFILE + ["label_source"], category_header=CATEGORY + ["label_source"])
    direct = sources.load_profile(data)["variables"]
    snapshot = sources.load_profile(saved)["variables"]
    for name in ("blank", "labelled"):
        assert (direct[name]["label"], direct[name]["label_source"]) == (snapshot[name]["label"], snapshot[name]["label_source"])
    for code in ("1", "2"):
        direct_category = direct["labelled"]["categories"][code]
        snapshot_category = snapshot["labelled"]["categories"][code]
        assert (direct_category["label"], direct_category["label_source"]) == (snapshot_category["label"], snapshot_category["label_source"])


def test_unsupported_or_missing_sources_are_clear(tmp_path):
    with pytest.raises(sources.ProfileSourceError, match="existing"):
        sources.load_profile(tmp_path / "missing.dta")
    path = tmp_path / "other.csv"
    path.write_text("not a profile")
    with pytest.raises(sources.ProfileSourceError, match="variable_profile_combined"):
        sources.load_profile(path)
