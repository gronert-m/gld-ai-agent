"""Stata artifacts have ownership receipts and never inherit stale success."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import Mock

import pandas as pd
import pyreadstat
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assembly_artifacts as artifacts
import assembly_contract as contract
import assembly_plan as engine
import assembly_stata


@pytest.fixture
def checked(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    pyreadstat.write_dta(pd.DataFrame({"id": [1, 2], "age": [20, 30]}), str(raw / "people.dta"))
    plan = {"schema_version": 2, "files": [{"file": "people.dta", "module": "roster", "observation_unit": "person",
        "population": "all people", "period": "2020", "role": "population", "disposition": "include", "evidence": "complete roster"}],
        "groups": [], "outputs": ["people.dta"], "coverage_checks": [], "issues": [],
        "output_specs": [{"output": "people.dta", "unit": "person", "person_key": ["id"], "time_key": [],
            "population": [{"file": "people.dta", "key": ["id"], "output_key": ["id"], "constants": {}}],
            "weight_columns": [], "design_columns": [], "evidence": "all respondents"}]}
    root = tmp_path / "assembly"
    result = engine.execute_plan(plan, raw, root)
    assert result["status"] == "assembled", result
    return plan, result, raw, root


@pytest.fixture
def compiler(monkeypatch):
    generate = Mock(return_value="version 15\n* generated test assembly\n")
    verify = Mock(return_value={"status": "verified", "outputs": [{"id": "people.dta", "rows": 2, "matched": True}], "issues": []})
    monkeypatch.setattr(assembly_stata, "generate_do", generate)
    monkeypatch.setattr(assembly_stata, "verify_do", verify)
    return generate, verify


def read_receipt(root):
    return json.loads((root / artifacts.RECEIPT).read_text())


def test_generated_script_does_not_claim_stata_verification(checked, compiler):
    result = artifacts.publish(*checked)
    root = checked[-1]
    assert result["status"] == "generated"
    assert "generated" in (root / artifacts.REPORT).read_text()
    assert "run prep with --verify-assembly" in result["issues"][0]["message"]
    assert read_receipt(root)["status"] == "generated"
    assert artifacts._sha(root / artifacts.SCRIPT) == result["script_sha256"]
    compiler[1].assert_not_called()


def test_verified_receipt_requires_all_real_outputs_to_match(checked, compiler):
    result = artifacts.publish(*checked, verify=True, stata_executable="/test/stata")
    assert result["status"] == "verified"
    assert result["outputs"] == [{"id": "people.dta", "rows": 2, "matched": True}]
    assert read_receipt(checked[-1])["status"] == "verified"
    compiler[1].assert_called_once()


@pytest.mark.parametrize("bad", [
    {"status": "verified", "outputs": [], "issues": []},
    {"status": "verified", "outputs": [{"id": "people.dta", "rows": 1, "matched": True}], "issues": []},
    {"status": "verified", "outputs": [{"id": "people.dta", "rows": 2, "matched": False}], "issues": []},
    {"status": "verified", "outputs": [{"id": "other", "rows": 2, "matched": True}], "issues": []},
    {"status": "ready", "outputs": [], "issues": []},
])
def test_bad_verifier_receipts_never_become_verified(checked, compiler, bad):
    compiler[1].return_value = bad
    result = artifacts.publish(*checked, verify=True, stata_executable="/test/stata")
    assert result["status"] == "failed"
    assert result["outputs"] == []
    assert read_receipt(checked[-1])["status"] == "failed"


def test_no_stata_executable_has_honest_failure_and_keeps_reviewable_script(checked, compiler):
    result = artifacts.publish(*checked, verify=True)
    assert result["status"] == "failed"
    assert "no Stata executable" in result["issues"][0]["message"]
    assert (checked[-1] / artifacts.SCRIPT).is_file()
    compiler[1].assert_not_called()


def test_failed_stata_run_replaces_prior_success(checked, compiler):
    artifacts.publish(*checked, verify=True, stata_executable="/test/stata")
    compiler[1].return_value = {"status": "failed", "outputs": [], "issues": [{"severity": "blocking", "message": "Stata did not complete"}]}
    result = artifacts.publish(*checked, verify=True, stata_executable="/test/stata")
    assert result["status"] == "failed"
    assert read_receipt(checked[-1])["status"] == "failed"
    assert "Stata did not complete" in (checked[-1] / artifacts.REPORT).read_text()


def test_generator_failure_removes_prior_current_script_and_redacts_unexpected_error(checked, compiler):
    artifacts.publish(*checked, verify=True, stata_executable="/test/stata")
    compiler[0].side_effect = RuntimeError("RESPONDENT-SECRET-7676")
    result = artifacts.publish(*checked)
    assert result["status"] == "failed"
    assert not (checked[-1] / artifacts.SCRIPT).exists()
    assert "RESPONDENT-SECRET" not in json.dumps(result)
    assert read_receipt(checked[-1])["status"] == "failed"


def test_retirement_preserves_manual_script_edits_and_removes_stale_success(checked, compiler):
    artifacts.publish(*checked, verify=True, stata_executable="/test/stata")
    root = checked[-1]
    (root / artifacts.SCRIPT).write_text("* manual changes\n")
    with pytest.raises(ValueError, match="edited"):
        artifacts.invalidate(root)
    assert (root / artifacts.SCRIPT).read_text() == "* manual changes\n"
    assert read_receipt(root)["status"] == "not_run"
    assert read_receipt(root)["outputs"] == []


@pytest.mark.parametrize("name", [artifacts.SCRIPT, artifacts.REPORT])
def test_symlink_script_or_report_is_preserved_and_owned_receipt_retired(checked, compiler, name):
    artifacts.publish(*checked, verify=True, stata_executable="/test/stata")
    root = checked[-1]
    destination = root.parent / "private-user-file"
    destination.write_text("do not change")
    (root / name).unlink()
    (root / name).symlink_to(destination)
    with pytest.raises(ValueError, match="symlinks"):
        artifacts.invalidate(root)
    assert destination.read_text() == "do not change"
    assert (root / name).is_symlink()
    assert read_receipt(root)["status"] == "not_run"


def test_receipt_symlink_never_changes_external_receipt(checked, compiler):
    artifacts.publish(*checked)
    root = checked[-1]
    original = root / artifacts.RECEIPT
    external = root.parent / "external-receipt.json"
    original.replace(external)
    original.symlink_to(external)
    before = external.read_bytes()
    with pytest.raises(ValueError, match="symlinks"):
        artifacts.invalidate(root)
    assert external.read_bytes() == before
    assert original.is_symlink()


def test_unowned_files_and_receipts_are_never_replaced(checked, compiler):
    root = checked[-1]
    (root / artifacts.SCRIPT).write_text("* user authored\n")
    with pytest.raises(ValueError, match="unowned"):
        artifacts.publish(*checked)
    assert (root / artifacts.SCRIPT).read_text() == "* user authored\n"
    (root / artifacts.RECEIPT).write_text(json.dumps({"managed_by": "another-tool", "status": "verified"}))
    with pytest.raises(ValueError, match="unowned"):
        artifacts.invalidate(root)
    assert read_receipt(root)["status"] == "verified"


def test_staging_never_overwrites_unowned_predictable_tempfile(checked, compiler):
    root = checked[-1]
    old_temp = root / (artifacts.SCRIPT + ".tmp")
    old_temp.write_text("user file\n")
    assert artifacts.publish(*checked)["status"] == "generated"
    assert old_temp.read_text() == "user file\n"
    assert not list(root.glob(".assembly-do-*.tmp"))


def test_old_verification_is_retired_when_new_run_is_skipped(checked, compiler):
    artifacts.publish(*checked, verify=True, stata_executable="/test/stata")
    root = checked[-1]
    artifacts.invalidate(root)
    assert read_receipt(root)["status"] == "not_run"
    assert not (root / artifacts.SCRIPT).exists()
    assert "not_run" in (root / artifacts.REPORT).read_text()


def test_artifact_generation_uses_actual_checked_engine_outputs(checked):
    # Exercise the real compiler without invoking Stata or any model call.
    result = artifacts.publish(*checked)
    assert result["status"] == "generated", result
    source = (checked[-1] / artifacts.SCRIPT).read_text()
    assert "people.dta" in source
    assert "isid id" in source
    assert "gld_src001" in source


def test_engine_results_validate_against_strict_result_schema(checked):
    plan, result, raw, root = checked
    contract.validate("assembly-result", result)
    contract.validate("assembly-result", engine.preview_plan(plan, raw))
    engine.invalidate_outputs(root)
    contract.validate("assembly-result", json.loads((root / "assembly-manifest.json").read_text()))
    bad_plan = deepcopy(plan)
    bad_plan["output_specs"][0]["person_key"] = ["missing"]
    blocked = engine.preview_plan(bad_plan, raw)
    assert blocked["status"] == "blocked"
    contract.validate("assembly-result", blocked)


@pytest.mark.parametrize("change", [
    lambda r: r.update(outputs=[]),
    lambda r: r["issues"].append({"severity": "blocking", "message": "Assembly is unsafe"}),
    lambda r: r.update(population_checks=[]),
    lambda r: r["outputs"][0].update(rows=-1),
    lambda r: r["outputs"][0].pop("sha256"),
    lambda r: r["outputs"][0].update(respondent_values=["private"]),
    lambda r: r["population_reconciliation"][0].update(missing=1),
    lambda r: r["population_reconciliation"][0].update(status="blocked"),
    lambda r: r["source_fingerprints"]["people.dta"].update(sha256="unknown"),
])
def test_result_schema_rejects_false_success_and_unstructured_payloads(checked, change):
    result = deepcopy(checked[1])
    change(result)
    with pytest.raises(ValueError):
        contract.validate("assembly-result", result)


def test_requested_verification_respects_remote_time_budget(checked, compiler):
    result = artifacts.publish(*checked, verify=True, stata_executable='fixture',
                               verification_refusal='Too little time remains in the watcher run.')
    assert result['status'] == 'failed'
    assert result['issues'][0]['message'] == 'Too little time remains in the watcher run.'
    assert (checked[-1] / artifacts.SCRIPT).is_file()
    assert read_receipt(checked[-1])['status'] == 'failed'
    compiler[1].assert_not_called()
