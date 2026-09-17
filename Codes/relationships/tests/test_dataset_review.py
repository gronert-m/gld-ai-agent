"""Documented-key comparisons disclose counts without assembling or leaking rows."""
import json
import os
from pathlib import Path
import sys

import pandas as pd
import pyreadstat
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dataset_review as review


def write(tmp_path, name, values, **options):
    path = tmp_path / name
    frame = pd.DataFrame(values)
    options.setdefault("column_labels", {column: "Definition of " + column for column in frame})
    pyreadstat.write_dta(frame, str(path), **options)
    return path


def pair(tmp_path, left=None, right=None, **options):
    return {"master.dta": write(tmp_path, "master.dta", left or {"id": [1., 2.], "weight": [10., 20.]}, **options),
            "using.dta": write(tmp_path, "using.dta", right or {"id": [2., 1.], "weight": [20., 10.]}, **options)}


def compare(paths, identifiers=None):
    return review.compare_shared_variables(paths, "master.dta", "using.dta", identifiers or [{"master": "id", "using": "id"}])


def variable(receipt, name="weight"):
    return next(entry for entry in receipt["variables"] if entry["name"] == name)


def test_inventory_only_reads_headers_and_returns_measured_metadata(tmp_path, monkeypatch):
    paths = {"sample.dta": write(tmp_path, "sample.dta", {"id": [1., 2.], "answer": [1., 2.], "comment": ["PRIVATE-ROW", "OTHER-ROW"]},
                               variable_value_labels={"answer": {1: "Yes", 2: "No"}})}
    original = review._read
    def headers_only(path, **kwargs):
        assert kwargs == {"metadataonly": True}
        return original(path, **kwargs)
    monkeypatch.setattr(review, "_read", headers_only)
    monkeypatch.setattr(review, "_content_hash", lambda *args: pytest.fail("Inventory must not hash raw observations"))
    result = review.inventory(paths)
    assert result["status"] == "measured"
    measured = result["datasets"][0]
    assert (measured["file"], measured["rows"], measured["variable_count"]) == ("sample.dta", 2, 3)
    answer = measured["variables"][1]
    assert answer["type"] == "numeric"
    assert answer["category_definitions"] == [{"code": "1", "code_type": "numeric", "label": "Yes"}, {"code": "2", "code_type": "numeric", "label": "No"}]
    assert "PRIVATE-ROW" not in json.dumps(result)
    review.assert_unchanged(result)


def test_header_snapshot_detects_label_change_with_preserved_size_and_mtime(tmp_path):
    path = write(tmp_path, "sample.dta", {"id": [1.]}, column_labels={"id": "First"})
    snapshot = review.inventory({path.name: path})
    old_stat = path.stat()
    write(tmp_path, path.name, {"id": [1.]}, column_labels={"id": "Other"})
    assert path.stat().st_size == old_stat.st_size
    os.utime(path, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
    with pytest.raises(review.DatasetReviewError, match="changed"):
        review.assert_unchanged(snapshot)


def test_numeric_missing_category_definitions_are_not_reported_as_string_codes(tmp_path):
    path = write(tmp_path, "sample.dta", {"answer": [1., "a"]},
                 missing_user_values={"answer": ["a"]}, variable_value_labels={"answer": {1: "Yes", "a": "Refused"}})
    facts = review.inventory({path.name: path})
    definitions = facts["datasets"][0]["variables"][0]["category_definitions"]
    assert {"code": ".a", "code_type": "stata_missing", "label": "Refused"} in definitions


def test_inventory_does_not_claim_invalid_files_are_measured(tmp_path):
    path = tmp_path / "bad.dta"
    path.write_text("not a dataset")
    result = review.inventory({path.name: path})
    assert result["status"] == "unverified"
    assert result["datasets"][0]["rows"] is None


def test_shuffled_differently_named_keys_compare_shared_weights_with_master_extra_rows(tmp_path):
    paths = pair(tmp_path, {"person": [1., 2., 3.], "weight": [10., 20., 30.], "master_only": [9., 8., 7.]},
                 {"pid": [2., 1.], "weight": [20., 10.], "using_only": [4., 5.]})
    before = {name: path.read_bytes() for name, path in paths.items()}
    result = compare(paths, [{"master": "person", "using": "pid"}])
    assert result["status"] == "compared", result
    assert result["counts"] == {"matched": 2, "master_only": 1, "using_only": 0, "master_missing_keys": 0,
                                "using_missing_keys": 0, "master_duplicate_keys": 0, "using_duplicate_keys": 0}
    assert [item["name"] for item in result["variables"]] == ["weight"]
    assert variable(result)["recommendation"] == "retain_master"
    assert variable(result)["counts"]["equal_values"] == 2
    assert before == {name: path.read_bytes() for name, path in paths.items()}
    assert set(path.name for path in tmp_path.iterdir()) == set(paths)


def test_shared_names_are_compared_only_after_composite_identifier_alignment(tmp_path):
    paths = pair(tmp_path, {"household": [1., 1., 2.], "id": [1., 2., 1.], "weight": [10., 20., 30.]},
                 {"household": [2., 1., 1.], "id": [1., 2., 1.], "weight": [30., 20., 10.]})
    result = compare(paths, [{"master": "household", "using": "household"}, {"master": "id", "using": "id"}])
    assert result["status"] == "compared"
    assert variable(result)["recommendation"] == "retain_master"


@pytest.mark.parametrize("using_ids,expected_matched", [([1., 3.], 1), ([3., 4.], 0)])
def test_unmatched_using_population_is_never_recommended_away(tmp_path, using_ids, expected_matched):
    result = compare(pair(tmp_path, {"id": [1., 2.], "weight": [10., 20.]}, {"id": using_ids, "weight": [10., 20.]}))
    assert result["status"] == "compared"
    assert result["counts"]["matched"] == expected_matched
    assert variable(result)["status"] == ("equal" if expected_matched else "unverified")
    assert variable(result)["recommendation"] != "retain_master"


@pytest.mark.parametrize("side", ["master", "using"])
def test_duplicates_are_unverified_not_deduplicated(tmp_path, side):
    paths = pair(tmp_path)
    write(tmp_path, side + ".dta", {"id": [1., 1.], "weight": [10., 10.]})
    result = compare(paths)
    assert result["status"] == "unverified"
    assert result["counts"][side + "_duplicate_keys"] == 2
    assert result["counts"]["matched"] is None
    assert "m:1/1:m" in result["issues"][0]
    assert variable(result)["recommendation"] == "unverified"


@pytest.mark.parametrize("missing", [float("nan"), "a", "z"])
def test_numeric_missing_identifier_states_are_not_matched(tmp_path, missing):
    paths = pair(tmp_path)
    options = {"missing_user_values": {"id": [missing]}} if isinstance(missing, str) else {}
    write(tmp_path, "using.dta", {"id": [1., missing], "weight": [10., 20.]}, **options)
    result = compare(paths)
    assert result["status"] == "unverified"
    assert result["counts"]["using_missing_keys"] == 1


def test_literal_string_identifier_codes_are_not_numeric_or_extended_missing(tmp_path):
    paths = pair(tmp_path, {"id": ["a", "01", "1"], "weight": [10., 20., 30.]},
                 {"id": ["1", "a", "01"], "weight": [30., 10., 20.]})
    result = compare(paths)
    assert result["status"] == "compared"
    assert result["counts"]["matched"] == 3
    write(tmp_path, "using.dta", {"id": ["a", ""], "weight": [10., 20.]})
    assert compare(paths)["counts"]["using_missing_keys"] == 1


def test_identifier_types_are_never_coerced(tmp_path):
    result = compare(pair(tmp_path, {"id": [1., 2.], "weight": [10., 20.]}, {"id": ["1", "2"], "weight": [10., 20.]}))
    assert result["status"] == "unverified"
    assert "types differ" in result["issues"][0]


def test_missing_states_and_value_differences_are_separate_aggregate_counts(tmp_path):
    paths = pair(tmp_path, {"id": list(range(1, 9)), "weight": [1., 2., None, None, 5., "a", "a", "b"]},
                 {"id": list(range(1, 9)), "weight": [1., 3., None, 4., None, "a", "b", None]},
                 missing_user_values={"weight": ["a", "b"]})
    result = compare(paths)
    assert result["status"] == "compared", result
    item = variable(result)
    assert item["counts"] == {"matched_rows": 8, "equal_values": 1, "different_values": 1, "both_missing": 4,
                               "master_missing": 1, "using_missing": 1, "different_missing_codes": 2}
    assert item["status"] == "different"
    assert item["recommendation"] == "review"


def test_all_missing_values_do_not_establish_equality(tmp_path):
    result = compare(pair(tmp_path, {"id": [1., 2.], "weight": [float("nan"), float("nan")]},
                          {"id": [1., 2.], "weight": [float("nan"), float("nan")]}))
    assert result["status"] == "compared"
    assert variable(result)["counts"]["both_missing"] == 2
    assert variable(result)["status"] == "unverified"
    assert variable(result)["recommendation"] == "unverified"


def test_exact_numeric_and_string_equality_has_no_tolerance_or_normalization(tmp_path):
    paths = pair(tmp_path, {"id": [1., 2.], "weight": [1., 2.], "code": ["a", "01"]},
                 {"id": [1., 2.], "weight": [1. + 1e-12, 2.], "code": ["a", "1"]})
    result = compare(paths)
    assert variable(result)["counts"]["different_values"] == 1
    assert variable(result, "code")["counts"]["different_values"] == 1
    assert variable(result, "code")["counts"]["equal_values"] == 1


@pytest.mark.parametrize("conflict", ["label", "categories", "unlabeled", "date", "storage"])
def test_equal_values_with_metadata_conflicts_require_review(tmp_path, conflict):
    paths = pair(tmp_path)
    options = {}
    if conflict == "label":
        options["column_labels"] = {"id": "Person", "weight": "Household weight"}
    elif conflict == "categories":
        options["variable_value_labels"] = {"weight": {10.: "Ten", 20.: "Twenty"}}
    elif conflict == "unlabeled":
        write(tmp_path, "master.dta", {"id": [1., 2.], "weight": [10., 20.]}, column_labels={})
        options["column_labels"] = {}
    elif conflict == "date":
        options["variable_format"] = {"weight": "%td"}
    if conflict == "storage":
        pd.DataFrame({"id": [1., 2.], "weight": pd.Series([10, 20], dtype="int8")}).to_stata(paths["using.dta"], write_index=False,
                variable_labels={"id": "Definition of id", "weight": "Definition of weight"})
    else:
        write(tmp_path, "using.dta", {"id": [1., 2.], "weight": [10., 20.]}, **options)
    result = compare(paths)
    assert result["status"] == "compared", result
    assert variable(result)["counts"]["equal_values"] == 2
    assert variable(result)["status"] == "equal"
    assert variable(result)["metadata_conflicts"]
    assert variable(result)["recommendation"] == "review"


@pytest.mark.parametrize("limit,value", [("MAX_FILE_BYTES", 1), ("MAX_ROWS", 1), ("MAX_SELECTED_CELLS", 1)])
def test_bounds_prevent_observation_reads(tmp_path, monkeypatch, limit, value):
    paths = pair(tmp_path)
    original = review._read
    def headers_only(path, **kwargs):
        assert kwargs == {"metadataonly": True}
        return original(path, **kwargs)
    monkeypatch.setattr(review, "_read", headers_only)
    monkeypatch.setattr(review, limit, value)
    result = compare(paths)
    assert result["status"] == "unverified"
    assert "limit" in result["issues"][0]


def test_comparison_reads_only_identifiers_and_exact_shared_columns(tmp_path, monkeypatch):
    paths = pair(tmp_path, {"id": [1., 2.], "weight": [10., 20.], "private_master": ["SECRET-A", "SECRET-B"]},
                 {"id": [1., 2.], "weight": [10., 20.], "private_using": ["SECRET-C", "SECRET-D"]})
    original = review._read
    selected = []
    def observe(path, **kwargs):
        if "usecols" in kwargs:
            selected.append(kwargs["usecols"])
        return original(path, **kwargs)
    monkeypatch.setattr(review, "_read", observe)
    result = compare(paths)
    assert result["status"] == "compared", result
    assert selected == [["id", "weight"], ["id", "weight"]]
    assert "SECRET-" not in json.dumps(result)


def test_observed_strings_and_reader_exception_details_never_leak(tmp_path, monkeypatch):
    paths = pair(tmp_path, {"id": ["PRIVATE-ID"], "weight": ["PRIVATE-ANSWER"]}, {"id": ["PRIVATE-ID"], "weight": ["OTHER-ANSWER"]})
    result = compare(paths)
    assert result["status"] == "compared"
    assert "PRIVATE-" not in json.dumps(result)
    original = review._read
    def fail(path, **kwargs):
        if "usecols" in kwargs:
            raise ValueError("Failed on respondent PRIVATE-ID")
        return original(path, **kwargs)
    monkeypatch.setattr(review, "_read", fail)
    result = compare(paths)
    assert result["status"] == "unverified"
    assert "PRIVATE-ID" not in json.dumps(result)


def test_content_snapshot_detects_changed_values_after_comparison(tmp_path):
    paths = pair(tmp_path)
    result = compare(paths)
    old = paths["using.dta"].stat()
    write(tmp_path, "using.dta", {"id": [2., 1.], "weight": [21., 10.]})
    os.utime(paths["using.dta"], ns=(old.st_atime_ns, old.st_mtime_ns))
    with pytest.raises(review.DatasetReviewError, match="changed"):
        review.assert_unchanged(result)


def test_content_change_during_read_removes_every_recommendation(tmp_path, monkeypatch):
    paths = pair(tmp_path)
    original = review._read
    def change(path, **kwargs):
        result = original(path, **kwargs)
        if path.name == "using.dta" and "usecols" in kwargs:
            write(tmp_path, "using.dta", {"id": [2., 1.], "weight": [21., 10.]})
        return result
    monkeypatch.setattr(review, "_read", change)
    result = compare(paths)
    assert result["status"] == "unverified"
    assert variable(result)["recommendation"] == "unverified"
    assert any("changed" in issue for issue in result["issues"])


def test_header_change_before_snapshot_is_not_compared_using_stale_metadata(tmp_path, monkeypatch):
    paths = pair(tmp_path)
    original = review._content_hash
    changed = False
    def change(path):
        nonlocal changed
        if not changed and path.name == "using.dta":
            changed = True
            write(tmp_path, "using.dta", {"id": [2., 1.], "weight": [20., 10.]}, column_labels={"weight": "New definition", "id": "Person"})
        return original(path)
    monkeypatch.setattr(review, "_content_hash", change)
    result = compare(paths)
    assert result["status"] == "unverified"
    assert "metadata changed" in result["issues"][0]


@pytest.mark.parametrize("identifiers", [[], [{"master": "missing", "using": "id"}], [{"master": "id", "using": "id", "extra": "no"}],
                                          [{"master": "id", "using": "id"}, {"master": "id", "using": "id"}]])
def test_only_explicit_existing_identifier_pairs_are_accepted(tmp_path, identifiers):
    result = review.compare_shared_variables(pair(tmp_path), "master.dta", "using.dta", identifiers)
    assert result["status"] == "unverified"
    assert result["counts"]["matched"] is None


def test_no_identifiers_are_guessed_for_similar_datasets(tmp_path):
    paths = pair(tmp_path)
    result = review.compare_shared_variables(paths, "master.dta", "using.dta", None)
    assert result["status"] == "unverified"
    assert result["variables"] == []


def test_symlink_and_out_of_inventory_filenames_are_rejected(tmp_path):
    paths = pair(tmp_path)
    link = tmp_path / "link.dta"
    link.symlink_to(paths["using.dta"])
    paths[link.name] = link
    result = review.compare_shared_variables(paths, "master.dta", "link.dta", [{"master": "id", "using": "id"}])
    assert result["status"] == "unverified"
    assert "regular raw DTA" in result["issues"][0]
    assert review.compare_shared_variables(paths, "master.dta", "../using.dta", [{"master": "id", "using": "id"}])["status"] == "unverified"
