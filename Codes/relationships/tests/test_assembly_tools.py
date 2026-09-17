"""Local tools prove identities and coverage without returning respondent cells."""
import json
from pathlib import Path
import sys

import pandas as pd
import pyreadstat
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assembly_contract as contract
import assembly_plan as engine
import assembly_tools as local


def write(folder, name, values, **kwargs):
    folder.mkdir(exist_ok=True)
    path = folder / name
    pyreadstat.write_dta(pd.DataFrame(values), str(path), **kwargs)
    return path


def coverage(**overrides):
    return {"id": "coverage", "component": "module.dta", "combined": "combined.dta",
            "component_key": ["id"], "combined_key": ["person_id"],
            "columns": {"age": "age"}, "not_required": [],
            "evidence": "precombined release checked against the complete component", **overrides}


def messages(result):
    return " ".join(issue["message"] for issue in result.get("issues", []))


def test_identity_counts_duplicate_and_missing_rows_without_returning_values(tmp_path):
    raw = tmp_path / "raw"
    secret = "PERSON-SECRET-94712"
    write(raw, "persons.dta", {"id": [secret, secret, "", "other"], "year": [1, 1, 1, 2]})
    result = local.check_identity(raw, "persons.dta", ["id", "year"])
    assert result["status"] == "checked"
    assert result["rows"] == 4
    assert result["distinct_keys"] == 3
    assert result["duplicate_key_rows"] == 2
    assert result["missing_key_rows"] == 1
    assert not result["unique"]
    assert secret not in json.dumps(result)


def test_identity_preserves_string_zeros_and_checks_panel_time(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "persons.dta", {"id": ["01", "1", "01"], "month": [1, 1, 2]})
    assert not local.check_identity(raw, "persons.dta", ["id"])["unique"]
    result = local.check_identity(raw, "persons.dta", ["id", "month"])
    assert result["unique"]
    assert result["distinct_keys"] == 3


def test_reshape_tool_reports_grain_and_slots_without_activity_cells(tmp_path):
    raw = tmp_path / "raw"
    secret = "ACTIVITY-SECRET-52487"
    write(raw, "activities.dta", {"id": [1, 1, 2], "activity": [secret, "other", secret],
                                  "hours": [20, 3, 40]})
    result = local.test_reshape(raw, "activities.dta", ["id"], ["activity"], ["hours"])
    assert result["status"] == "ready", result
    assert result["rows"] == 2
    assert result["input_rows"] == 3
    assert result["check"]["slot_count"] == 2
    assert "activity_a001" in result["columns"]
    assert secret not in json.dumps(result)


def test_reshape_tool_blocks_unlisted_varying_fields_and_overlapping_keys(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "activities.dta", {"id": [1, 1], "activity": [1, 2], "hours": [20, 3], "income": [30, 40]})
    result = local.test_reshape(raw, "activities.dta", ["id"], ["activity"], ["hours"])
    assert result["status"] == "blocked"
    assert "vary" in messages(result)
    result = local.test_reshape(raw, "activities.dta", ["id"], ["id"], ["hours"])
    assert result["status"] == "blocked"
    assert "identifiers" in messages(result)


def test_coverage_matches_differently_named_ids_and_all_component_values(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "module.dta", {"id": ["01", "02"], "age": [20, 30]})
    write(raw, "combined.dta", {"person_id": ["02", "03", "01"], "age": [30, 40, 20], "sex": [1, 1, 2]})
    result = local.check_combined_coverage(raw, coverage())
    assert result["status"] == "covered", result
    assert result["matched_rows"] == 2
    assert result["combined_rows"] == 3
    assert result["missing_rows"] == 0
    assert all(column["status"] == "covered" for column in result["columns"])
    assert set(result["source_fingerprints"]) == {"module.dta", "combined.dta"}


def test_coverage_missing_people_and_changed_information_cannot_pass(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "module.dta", {"id": [1, 2], "age": [20, 30]})
    write(raw, "combined.dta", {"person_id": [1, 3], "age": [99, 30]})
    result = local.check_combined_coverage(raw, coverage())
    assert result["status"] == "blocked"
    assert result["missing_rows"] == 1
    assert next(row for row in result["columns"] if row["component_variable"] == "age")["mismatched_values"] == 1


def test_coverage_allows_filling_source_missing_cells_but_never_losing_present_ones(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "module.dta", {"id": [1, 2], "age": [None, 30]})
    write(raw, "combined.dta", {"person_id": [1, 2], "age": [20, 30]})
    assert local.check_combined_coverage(raw, coverage())["status"] == "covered"
    write(raw, "combined.dta", {"person_id": [1, 2], "age": [20, None]})
    assert local.check_combined_coverage(raw, coverage())["status"] == "blocked"


def test_coverage_requires_accounting_for_every_component_column(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "module.dta", {"id": [1], "age": [20], "admin_flag": [9]})
    write(raw, "combined.dta", {"person_id": [1], "age": [20]})
    result = local.check_combined_coverage(raw, coverage())
    assert result["status"] == "blocked"
    assert "every component column" in messages(result)
    check = coverage(not_required=[{"variable": "admin_flag", "reason": "internal release marker, no analytical content"}])
    assert local.check_combined_coverage(raw, check)["status"] == "covered"
    check["not_required"][0]["reason"] = ""
    assert local.check_combined_coverage(raw, check)["status"] == "blocked"


@pytest.mark.parametrize("different", ["key_type", "duplicates", "code_labels", "variable_label", "date_format"])
def test_coverage_blocks_ambiguous_identity_and_definitions(tmp_path, different):
    raw = tmp_path / "raw"
    source, target = {"id": [1, 2], "age": [1, 2]}, {"person_id": [1, 2], "age": [1, 2]}
    source_options, target_options = {}, {}
    if different == "key_type":
        target["person_id"] = ["1", "2"]
    elif different == "duplicates":
        target["person_id"] = [1, 1]
    elif different == "code_labels":
        source_options["variable_value_labels"] = {"age": {1: "Young", 2: "Old"}}
        target_options["variable_value_labels"] = {"age": {1: "Old", 2: "Young"}}
    elif different == "variable_label":
        source_options["column_labels"] = {"age": "Age in years"}
        target_options["column_labels"] = {"age": "Age in months"}
    else:
        source_options["variable_format"] = {"age": "%td"}
        target_options["variable_format"] = {"age": "%tm"}
    write(raw, "module.dta", source, **source_options)
    write(raw, "combined.dta", target, **target_options)
    result = local.check_combined_coverage(raw, coverage())
    assert result["status"] == "blocked", result


def test_tool_errors_and_comparisons_never_echo_respondent_cells(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    secret = "RESPONDENT-SECRET-664288"
    write(raw, "module.dta", {"id": [1], "age": [secret]})
    write(raw, "combined.dta", {"person_id": [1], "age": ["different"]})
    result = local.check_combined_coverage(raw, coverage())
    assert result["status"] == "blocked"
    assert secret not in json.dumps(result)
    def fail(path):
        raise ValueError(secret)
    monkeypatch.setattr(engine, "_read", fail)
    result = local.check_identity(raw, "module.dta", ["id"])
    assert result["status"] == "blocked"
    assert secret not in json.dumps(result)


def test_tool_checks_refuse_path_escape_and_detect_source_changes(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    write(raw, "module.dta", {"id": [1], "age": [20]})
    assert local.check_identity(raw, "../module.dta", ["id"])["status"] == "blocked"
    fingerprint = engine._fingerprint
    calls = []
    def changed(path):
        calls.append(path)
        result = fingerprint(path)
        if len(calls) > 1:
            result["sha256"] = "changed"
        return result
    monkeypatch.setattr(engine, "_fingerprint", changed)
    result = local.check_identity(raw, "module.dta", ["id"])
    assert result["status"] == "blocked"
    assert "changed" in messages(result)


def test_contract_error_reports_field_and_rule_without_rejected_value():
    secret = "BAD PRIVATE VALUE!"
    with pytest.raises(ValueError) as captured:
        contract.validate("identity-input", {"dataset": "people.dta", "columns": [secret]})
    assert secret not in str(captured.value)
    assert "columns" in str(captured.value)
    assert "pattern" in str(captured.value)


def test_embedded_coverage_contract_matches_the_standalone_tool_contract():
    embedded = contract.load_schema('assembly-plan')['properties']['coverage_checks']['items']
    assert embedded == contract.input_schema('coverage-check')


def test_all_assembly_contracts_are_valid_json_schemas():
    import jsonschema
    for path in contract.SCHEMAS.glob('*.schema.json'):
        jsonschema.Draft202012Validator.check_schema(json.loads(path.read_text()))
