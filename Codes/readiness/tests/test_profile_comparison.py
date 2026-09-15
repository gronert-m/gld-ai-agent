"""Complete comparison counts and lossless pagination over cited differences."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from profile_comparison import compare_profiles, MAX_RESPONSE_CHARS


def category(code, label="Label", n_obs=20, source="raw"):
    return {"code": str(code), "label": label, "label_source": source,
            "n_obs": n_obs, "citation": f"categorical_values row {code}"}


def variable(label="Age", **changes):
    result = {"label": label, "label_source": "raw", "storage_type": "double",
              "display_format": "%9.0g", "value_label_name": "",
              "statistics": {"total_obs": 100, "nonmissing": 90, "missing": 10,
                             "distinct_nonmissing": 5, "mean": 3, "min": 1, "max": 5},
              "categories": {"1": category("1")}, "categories_available": True,
              "citation": "raw_variable_profile row 2"}
    result.update(changes)
    return result


def profile(variables=None, basis="observed_codes"):
    return {"source": {"path": "/reference.xlsx", "kind": "workbook", "dataset": "persons.dta"},
            "variables": {"age": variable()} if variables is None else variables,
            "category_basis": basis, "notes": []}


def bounded(result):
    text = json.dumps(result, ensure_ascii=False, allow_nan=False)
    assert len(text) <= MAX_RESPONSE_CHARS
    assert json.loads(text) == result


def test_identical_profiles_have_full_coverage_and_no_changes():
    result = compare_profiles(profile(), profile())
    assert result["summary"]["shared_unchanged"] == 1
    assert result["summary"]["no_changes"]
    assert result["summary"]["coverage_complete"]
    assert result["items"] == []
    all_rows = compare_profiles(profile(), profile(), status="all")
    assert [row["type"] for row in all_rows["items"]] == ["variable", "category"]
    assert "not observation values" in " ".join(result["notes"])


def test_exact_case_sensitive_name_join_never_guesses_renames():
    result = compare_profiles(profile({"AGE": variable()}), profile({"age": variable()}))
    assert result["summary"]["current_only"] == 1
    assert result["summary"]["reference_only"] == 1
    assert result["summary"]["common_variables"] == 0
    assert result["summary"]["overlap_percent"] == 0
    assert result["summary"]["union_variables"] == 2


def test_added_variable_keeps_proposed_provenance_and_storage():
    current = profile({"new": variable(label_source="proposed (unsure)", storage_type="str8")})
    result = compare_profiles(current, profile({}), status="current_only")
    row = next(row for row in result["items"] if row["type"] == "variable")
    assert row["current_schema"]["label_source"] == "proposed (unsure)"
    assert row["current_schema"]["storage_type"] == "str8"
    assert row["reference_schema"] is None


def test_loader_snapshot_and_coverage_notes_are_retained_with_bounds():
    current, reference = profile(), profile()
    current["notes"] = ["This is a saved workbook snapshot.", "Observed category codes only."]
    reference["notes"] = ["x" * 1000] * 20
    result = compare_profiles(current, reference, status="all")
    assert result["source_notes"]["current"]["notes"] == current["notes"]
    assert result["source_notes"]["reference"]["truncated"]
    assert len(result["source_notes"]["reference"]["notes"]) == 3
    bounded(result)


def test_global_counts_are_before_query_status_and_pagination():
    current = profile({"age": variable(), "education": variable("Schooling"), "new": variable()})
    reference = profile({"age": variable(), "education": variable("Attainment"), "old": variable()})
    result = compare_profiles(current, reference, query="Schooling", status="changed", limit=1)
    summary = result["summary"]
    assert summary["current_variables"] == summary["reference_variables"] == 3
    assert summary["current_only"] == summary["reference_only"] == 1
    assert summary["shared_changed"] == summary["shared_unchanged"] == 1
    assert summary["common_variables"] == 2
    assert summary["union_variables"] == 4
    assert summary["overlap_percent"] == 50
    assert result["items"][0]["variable"] == "education"
    assert result["returned"] == 1


def test_schema_provenance_and_each_field_change_are_evidenced():
    current = profile()
    current["variables"]["age"].update(label="Current label", label_source="proposed (sure)",
                                         storage_type="int32", display_format="%10.0g", value_label_name="new_set")
    result = compare_profiles(current, profile())
    item = result["items"][0]
    assert {change["field"] for change in item["schema_changes"]} == {
        "label", "label_source", "storage_type", "display_format", "value_label_name"}
    assert item["current_citation"] == "raw_variable_profile row 2"
    assert item["reference_citation"] == "raw_variable_profile row 2"
    assert item["type_comparison"]["numeric_statistics_comparable"]


def test_missing_fields_and_unspecified_provenance_prevent_no_changes():
    current = profile({"age": variable(label_source="unspecified", storage_type=None, statistics={})})
    result = compare_profiles(current, deepcopy(current))
    assert result["summary"]["no_detected_changes"]
    assert not result["summary"]["no_changes"]
    assert not result["summary"]["coverage_complete"]
    item = result["items"][0]
    assert item["status"] == "shared_unchanged"
    assert not item["comparison_complete"]
    assert {entry["field"] for entry in item["schema_unavailable"]} == {"label_source", "storage_type"}
    assert item["statistics_unavailable"]


def test_blank_labels_and_zero_counts_are_known_values():
    both = profile({"age": variable(label="", categories={})})
    both["variables"]["age"]["statistics"].update(missing=0, nonmissing=100)
    result = compare_profiles(both, deepcopy(both))
    assert result["summary"]["no_changes"]
    assert result["summary"]["incomplete_variables"] == 0


def test_statistics_deltas_do_not_imply_schema_changes():
    current = profile()
    current["variables"]["age"]["statistics"].update(total_obs=200, missing=40, nonmissing=160)
    result = compare_profiles(current, profile())
    item = result["items"][0]
    changes = {entry["field"]: entry for entry in item["statistics_changes"]}
    assert changes["total_obs"]["delta"] == 100
    assert changes["missing_rate"]["current"] == 20
    assert changes["missing_rate"]["reference"] == 10
    assert changes["missing_rate"]["delta"] == 10
    assert changes["missing_rate"]["unit"] == "percentage_points"
    assert result["summary"]["schema_changed_variables"] == 0
    assert result["summary"]["statistics_changed_variables"] == 1
    assert result["summary"]["current_only"] == 0


def test_counts_are_exact_while_distribution_roundoff_has_explicit_tolerance():
    current, reference = profile(), profile()
    current["variables"]["age"]["statistics"].update(total_obs=1_000_000_001, mean=3 + 1e-13)
    reference["variables"]["age"]["statistics"]["total_obs"] = 1_000_000_000
    result = compare_profiles(current, reference)
    fields = {item["field"] for item in result["items"][0]["statistics_changes"]}
    assert "total_obs" in fields
    assert "mean" not in fields
    assert result["comparison_policy"]["count_comparison"] == "exact"


def test_small_real_mean_change_above_roundoff_is_reported():
    current, reference = profile(), profile()
    current["variables"]["age"]["statistics"]["mean"] = 1_000_000.001
    reference["variables"]["age"]["statistics"]["mean"] = 1_000_000
    result = compare_profiles(current, reference)
    mean = next(change for change in result["items"][0]["statistics_changes"]
                if change["field"] == "mean")
    assert mean["delta"] == pytest.approx(.001)
    assert result["comparison_policy"]["numeric_distribution_relative_tolerance"] == 1e-12


def test_incompatible_storage_blocks_numeric_distribution_deltas():
    current = profile({"age": variable(storage_type="str12")})
    current["variables"]["age"]["statistics"]["mean"] = 500
    result = compare_profiles(current, profile())
    item = result["items"][0]
    assert not item["type_comparison"]["numeric_statistics_comparable"]
    assert "mean" not in {entry["field"] for entry in item["statistics_changes"]}
    assert any(entry["field"] == "mean" and "numeric storage" in entry["reason"]
               for entry in item["statistics_unavailable"])
    category_row = next(row for row in result["items"] if row["type"] == "category")
    assert category_row["status"] == "unavailable"
    assert "numeric and string" in category_row["unavailable_reason"]
    assert result["summary"]["category_status_counts"]["unchanged"] == 0


def test_category_union_preserves_canonical_string_and_fractional_codes():
    current = profile({"education": variable(categories={
        "str:01": category("01", "Leading zero"), "str:1": category("1", "Literal one"),
        "num:1.5": category("1.5", "Fractional"), "num:3": category("3", "New")})})
    reference = deepcopy(current)
    del reference["variables"]["education"]["categories"]["num:3"]
    reference["variables"]["education"]["categories"]["num:4"] = category("4", "Old")
    reference["variables"]["education"]["categories"]["str:1"]["label_source"] = "proposed (unsure)"
    reference["variables"]["education"]["categories"]["num:1.5"]["n_obs"] = 10
    result = compare_profiles(current, reference, status="all")
    categories = {row["canonical_code"]: row for row in result["items"] if row["type"] == "category"}
    assert len(categories) == 5
    assert categories["str:01"]["status"] == "unchanged"
    assert categories["str:1"]["status"] == "changed"
    assert categories["num:1.5"]["changes"][0]["delta"] == 10
    assert categories["num:3"]["status"] == "current_only"
    assert categories["num:4"]["status"] == "reference_only"
    assert categories["num:1.5"]["current"]["citation"]


@pytest.mark.parametrize("reference_basis", ["defined_labels", "unavailable"])
def test_mixed_or_missing_category_domains_do_not_claim_absence_or_equality(reference_basis):
    current = profile({"age": variable(categories={"1": category("1"), "2": category("2")})})
    reference = profile(basis=reference_basis)
    result = compare_profiles(current, reference)
    assert result["summary"]["category_status_counts"]["unavailable"] == 2
    assert result["summary"]["category_status_counts"]["current_only"] == 0
    assert result["summary"]["category_status_counts"]["unchanged"] == 0
    assert not result["summary"]["no_changes"]
    rows = [row for row in result["items"] if row["type"] == "category"]
    assert all(row["status"] == "unavailable" and row["unavailable_reason"] for row in rows)


def test_empty_observed_category_export_is_unknown_not_an_empty_domain():
    current = profile({"age": variable(categories={}, categories_available=False)})
    result = compare_profiles(current, profile())
    assert result["summary"]["category_status_counts"]["reference_only"] == 0
    assert result["summary"]["category_status_counts"]["unavailable"] == 1
    assert "coverage is unavailable" in result["items"][0]["categories_unavailable_reason"]


def test_every_category_difference_can_be_retrieved_across_small_pages():
    current = profile({"education": variable(categories={str(n): category(n, f"Current {n}") for n in range(90)})})
    reference = profile({"education": variable(categories={str(n): category(n, f"Reference {n}") for n in range(90)})})
    offset, seen = 0, []
    while True:
        result = compare_profiles(current, reference, offset=offset, limit=7)
        assert result["summary"]["category_status_counts"]["changed"] == 90
        assert result["matched_items"] == 91
        seen.extend((row["type"], row.get("canonical_code")) for row in result["items"])
        bounded(result)
        if result["next_offset"] is None:
            break
        assert result["next_offset"] > offset
        offset = result["next_offset"]
    assert len(seen) == len(set(seen)) == 91
    assert {code for kind, code in seen if kind == "category"} == {str(n) for n in range(90)}


def test_query_can_find_category_labels_beyond_the_first_page():
    current = profile({"education": variable(categories={str(n): category(n, "University" if n == 65 else "Other") for n in range(80)})})
    reference = deepcopy(current)
    reference["variables"]["education"]["categories"]["65"]["label"] = "Postsecondary"
    result = compare_profiles(current, reference, query="UNIVERSITY")
    assert [row["type"] for row in result["items"]] == ["variable", "category"]
    assert result["items"][1]["code"] == "65"


def test_clipping_follows_full_comparison_and_keeps_valid_bounded_json():
    prefix = '"\\' * 3000
    current = profile({"v": variable(label=prefix + "different current", categories={str(n): category(n, prefix + "current") for n in range(60)})})
    reference = profile({"v": variable(label=prefix + "different reference", categories={str(n): category(n, prefix + "reference") for n in range(60)})})
    result = compare_profiles(current, reference, limit=100)
    assert result["summary"]["category_status_counts"]["changed"] == 60
    assert result["summary"]["schema_changed_variables"] == 1
    assert result["items"][0]["item_clipped"]
    assert result["next_offset"] == result["returned"]
    assert result["returned"] > 0
    bounded(result)


@pytest.mark.parametrize("kwargs", [{"offset": True}, {"limit": False}, {"offset": -1},
                                    {"limit": 0}, {"limit": 101}, {"limit": 1.5},
                                    {"status": "renamed"}, {"status": []}, {"query": "x" * 501}])
def test_invalid_limits_are_structured_errors(kwargs):
    result = compare_profiles(profile(), profile(), **kwargs)
    assert result["status"] == "error"


def test_empty_inventories_and_past_end_offset_are_bounded():
    result = compare_profiles(profile({}), profile({}))
    assert result["summary"]["union_variables"] == 0
    assert result["summary"]["overlap_percent"] is None
    assert result["next_offset"] is None
    result = compare_profiles(profile(), profile(), status="all", offset=1000)
    assert result["items"] == []
    assert result["next_offset"] is None
    bounded(result)
