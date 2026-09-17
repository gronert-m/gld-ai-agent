"""Prep must describe relationships without silently starting an assembly."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_harmonization_prep as prep


@pytest.fixture
def survey(tmp_path):
    root = tmp_path / "TST_2026_LFS"
    raw = root / "Data" / "Stata"
    raw.mkdir(parents=True)
    (raw / "people.dta").write_bytes(b"metadata reader is mocked")
    metadata = root / "Work" / prep.OUT_DIRNAME / "metadata"
    metadata.mkdir(parents=True)
    prep._PREP_BOARD.clear()
    return root, metadata


def arguments(**changes):
    values = dict(assemble_live=None, classify_live=None, interpret_live=None,
                  applicability_live=None, verify_assembly=False, write_assembly=False,
                  workbook=None)
    values.update(changes)
    return SimpleNamespace(**values)


def forbid(*args, **kwargs):
    raise AssertionError("Classification must not solve or assemble datasets")


@pytest.mark.parametrize("changes,enabled,source", [
    ({}, None, "--interpret-live"),
    ({"classify_live": True}, True, "--classify-live"),
    ({"interpret_live": True}, True, "--interpret-live"),
    ({"assemble_live": False, "interpret_live": False}, False, "--interpret-live"),
])
def test_default_routes_only_to_classification(survey, monkeypatch, changes, enabled, source):
    root, metadata = survey
    classify = Mock()
    monkeypatch.setattr(prep, "classification_pass", classify)
    for method in ("relationship_first_pass", "_run_relationships", "interpretation_pass",
                   "verify_assembly_pass", "assembled_applicability_pass", "find_stata"):
        monkeypatch.setattr(prep, method, forbid)
    prep.run_relationship_workflow(arguments(**changes), root, metadata, "anthropic", time.perf_counter())
    classify.assert_called_once()
    assert classify.call_args.kwargs["live_flag"] is enabled
    assert classify.call_args.kwargs["consent_source"] == source


@pytest.mark.parametrize("flags", [
    ["--verify-assembly"], ["--write-assembly"], ["--applicability-live"],
    ["--no-assemble", "--verify-assembly"], ["--classify-live", "--assemble-live"],
    ["--classify-live", "--no-interpret"], ["--profiles-only", "--classify-live"],
])
def test_followup_and_conflicting_flags_are_rejected_before_work(tmp_path, monkeypatch, flags):
    monkeypatch.setattr(prep, "ensure_dependencies", forbid)
    with pytest.raises(SystemExit) as exc:
        prep.main([str(tmp_path), *flags])
    assert exc.value.code == 2


def fake_classifier(monkeypatch, result):
    snapshot = {"status": "loaded", "labels": "current workbook labels"}
    reader = SimpleNamespace(load_metadata=Mock(return_value=snapshot), assert_unchanged=Mock())
    service = SimpleNamespace(run_session=Mock(return_value=result), invalidate=Mock())
    original = prep._load_step_module
    def load(name, folder):
        if name == "classification_agent":
            return service, ""
        if name == "workbook_metadata":
            return reader, ""
        return original(name, folder)
    monkeypatch.setattr(prep, "_load_step_module", load)
    monkeypatch.setattr(prep, "_keyboard_available", lambda: False)
    return service, reader, snapshot


def result(status="needs_review"):
    return {"status": status, "classification": {"relationships": [
        {"name": "Interview rounds", "classification": "uncertain", "files": ["people.dta"],
         "basis": "Documentation does not establish whether respondents recur."}]}}


def test_uncertainty_is_a_completed_review_not_an_assembly_failure(survey, monkeypatch):
    root, metadata = survey
    service, reader, snapshot = fake_classifier(monkeypatch, result())
    for method in ("_run_relationships", "relationship_first_pass", "find_stata"):
        monkeypatch.setattr(prep, method, forbid)
    actual = prep.classification_pass(root, metadata, "anthropic", live_flag=True,
        run_started=time.perf_counter(), workbook_path="chosen.xlsx")
    assert actual["status"] == "needs_review"
    assert prep._PREP_BOARD[-1][0] == "review"
    assert service.run_session.call_args.kwargs["workbook_metadata"] is snapshot
    assert reader.load_metadata.call_args.kwargs["workbook_path"] == "chosen.xlsx"
    assert not (metadata.parent / "assembly").exists()


def test_changed_workbook_invalidates_just_finished_classification(survey, monkeypatch):
    root, metadata = survey
    service, reader, _ = fake_classifier(monkeypatch, result())
    reader.assert_unchanged.side_effect = [None, ValueError("workbook changed")]
    actual = prep.classification_pass(root, metadata, "anthropic", live_flag=True,
                                      run_started=time.perf_counter())
    assert actual["status"] == "failed"
    service.invalidate.assert_called_once_with(metadata)
    assert prep._PREP_BOARD[-1][0] == "FAIL"


@pytest.mark.parametrize("outcome", [None, {"status": "failed", "classification": None},
                                     {"status": "classified", "classification": {"relationships": []}}])
def test_missing_classification_cannot_report_success(survey, monkeypatch, outcome):
    root, metadata = survey
    fake_classifier(monkeypatch, outcome)
    actual = prep.classification_pass(root, metadata, "anthropic", live_flag=True,
                                      run_started=time.perf_counter())
    assert actual["status"] == "failed"
    assert prep._PREP_BOARD[-1][0] == "FAIL"


@pytest.mark.parametrize("mode", ["declined", "no_backend", "profile_failed"])
def test_skipped_or_failed_classification_retires_old_reports(survey, monkeypatch, mode):
    root, metadata = survey
    for name in (*prep.CLASSIFICATION_OUTPUTS, *prep.RELATIONSHIP_OUTPUTS,
                 "relationship-plan.json", "assembled-applicability.json"):
        (metadata / name).write_text("old success")
    monkeypatch.setattr(prep, "_load_step_module", forbid)
    actual = prep.classification_pass(root, metadata, None,
        live_flag=False if mode == "declined" else True, run_started=time.perf_counter(),
        profiles_ready=mode != "profile_failed")
    assert actual is None or actual["status"] == "failed"
    assert not any((metadata / name).exists() for name in prep.CLASSIFICATION_OUTPUTS)
    assert not (metadata / "relationship-plan.json").exists()
    assert not (metadata / prep.VERIFY_DO_NAME).exists()


def test_classification_retires_receipts_but_preserves_existing_datasets_and_edited_do(survey):
    _, metadata = survey
    engine, reason = prep._load_step_module("assembly_plan", "relationships")
    assert engine is not None, reason
    artifacts, reason = prep._load_step_module("assembly_artifacts", "relationships")
    assert artifacts is not None, reason
    assembly = metadata.parent / "assembly"
    (assembly / "datasets").mkdir(parents=True)
    data = assembly / "datasets" / "people.dta"
    data.write_bytes(b"previous assembled data")
    script = assembly / "DatasetAssembly.do"
    script.write_text("* manually edited assembly")
    (assembly / "assembly-manifest.json").write_text(json.dumps({
        "managed_by": engine.OWNER, "status": "assembled", "outputs": [], "issues": []}))
    (assembly / "assembly-stata.json").write_text(json.dumps({
        "managed_by": artifacts.OWNER, "status": "verified", "script_sha256": "old hash"}))
    prep._retire_assembly_for_classification(metadata)
    for receipt in ("assembly-manifest.json", "assembly-stata.json"):
        assert json.loads((assembly / receipt).read_text())["status"] == "not_run"
    assert data.read_bytes() == b"previous assembled data"
    assert script.read_text() == "* manually edited assembly"


def test_handwritten_assembly_without_receipt_does_not_block_classification(survey, monkeypatch):
    root, metadata = survey
    assembly = metadata.parent / "assembly"
    assembly.mkdir()
    script = assembly / "DatasetAssembly.do"
    script.write_text("* handwritten assembly")
    fake_classifier(monkeypatch, result())
    actual = prep.classification_pass(root, metadata, "anthropic", live_flag=True,
                                      run_started=time.perf_counter())
    assert actual["status"] == "needs_review"
    assert script.read_text() == "* handwritten assembly"
    assert not (assembly / "assembly-stata.json").exists()


@pytest.mark.parametrize("failed", [False, True])
def test_profile_rebuild_retires_classification_before_changing_evidence(survey, monkeypatch, failed):
    root, metadata = survey
    for name in prep.CLASSIFICATION_OUTPUTS:
        (metadata / name).write_text("previous classification")

    def rebuild(*args, **kwargs):
        assert not any((metadata / name).exists() for name in prep.CLASSIFICATION_OUTPUTS)
        if failed:
            raise ValueError("incomplete rebuild")
        return {"status": "built", "datasets": ["people.dta"], "workbook": "new.xlsx"}

    monkeypatch.setitem(sys.modules, "build_profiles", SimpleNamespace(build=rebuild))
    prep.build_the_profiles(root, metadata.parent, fresh_workbook=True)
    assert prep._PREP_BOARD[-1][0] == ("FAIL" if failed else "ok")
    assert not any((metadata / name).exists() for name in prep.CLASSIFICATION_OUTPUTS)


def test_file_inventory_precedes_judgment_and_keeps_unchecked_values_unverified(monkeypatch, capsys):
    tables = []
    def table(columns, rows, **kwargs):
        tables.append((columns, rows, kwargs))
        print(kwargs.get("title", "Table"))
    monkeypatch.setattr(prep.ui, "flat_table", table)
    value = {"classification": {
        "datasets": [{"file": name, "description": description, "period": "1999"}
                     for name, description in [("master.dta", "Labour module"), ("using.dta", "Geographic names")]],
        "inventory": [{"file": "master.dta", "rows": 125, "variable_count": 80},
                      {"file": "using.dta", "rows": None, "variable_count": None}],
        "overall_judgment": {"classification": "modular", "basis": "Supplemental geography."},
        "relationships": [{"name": "Survey", "classification": "modular", "files": ["master.dta", "using.dta"],
                           "basis": "Supplemental geography.", "master_recommendation": {
                               "file": "master.dta", "criterion": "most_variables", "basis": "Person-level labour content."}}],
        "release_relationships": [{"kind": "precombined", "files": ["master.dta", "using.dta"],
                                   "certainty": "unverified", "basis": "Filename suggests combined release; documentation needed."}],
        "shared_variable_findings": [{"master": "master.dta", "using": "using.dta", "variable": "weight",
                                      "status": "unverified", "recommendation": "unverified"}]}}
    prep._show_classification(value)
    screen = capsys.readouterr().out
    assert screen.index("Dataset inventory") < screen.index("Overall judgment")
    assert tables[0][1][0][-2:] == ["125", "80"]
    assert tables[0][1][1][-2:] == ["-", "-"]
    assert any("master.dta" in str(rows) for columns, rows, _ in tables if "Recommended master" in columns)
    assert tables[-1][1][0][1:] == ["weight", "unverified", "unverified"]
    assert "0 support keeping the master" in screen
    assert "does not verify coverage" in screen
