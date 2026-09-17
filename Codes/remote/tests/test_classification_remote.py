"""Classification permissions and current reports, without paid or live calls."""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import digest
import request_run
import watch_and_run as watcher


def request(tmp_path, args, consent=()):
    survey = tmp_path / "survey"
    survey.mkdir(exist_ok=True)
    return {"id": "classification", "command": "harmonization-prep",
            "survey": str(survey), "args": args, "billable_ok": list(consent)}


@pytest.mark.parametrize("consent", [[], ["assembly"], ["labels"], ["interpretation"]])
def test_classification_needs_its_own_recorded_permission(tmp_path, monkeypatch, consent):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    result = watcher.run_request(request(tmp_path, ["--classify-live"], consent),
                                 runner=lambda *a, **k: pytest.fail("unauthorized execution"))
    assert result["exit_code"] is None
    assert "billable_ok" in result["refused"]


@pytest.mark.parametrize("args,consent", [
    (["--classify-live"], ["classification"]),
    (["--no-classify"], []),
    (["--no-interpret"], []),
    (["--interpret-live"], ["interpretation"]),
])
def test_classification_or_alias_does_not_enable_assembly(tmp_path, monkeypatch, args, consent):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    commands = []
    def run(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    result = watcher.run_request(request(tmp_path, args, consent), runner=run)
    assert result["exit_code"] == 0
    assert result["prep_mode"] == "classification"
    assert args[0] in commands[0]
    assert "--assemble-live" not in commands[0]
    assert "--applicability-live" not in commands[0]


def test_request_writer_records_classification_consent(tmp_path, monkeypatch):
    monkeypatch.setattr(request_run, "REPO", tmp_path)
    monkeypatch.setattr(request_run, "REQUESTS", tmp_path / "requests")
    assert request_run.main(["survey", "--command", "harmonization-prep",
                             "--arg=--classify-live", "--allow-billable", "classification",
                             "--no-push"]) == 0
    payload = json.loads(next((tmp_path / "requests").glob("*.json")).read_text())
    assert payload["billable_ok"] == ["classification"]
    assert payload["args"] == ["--classify-live"]


def test_classification_permission_does_not_cross_commands_or_requests(tmp_path):
    allowed = request(tmp_path, ["--classify-live"], ["classification"])
    assert "--classify-live" in watcher._allowed_flags(allowed)
    assert "--classify-live" not in watcher._allowed_flags({**allowed, "billable_ok": []})
    assert "--classify-live" not in watcher._allowed_flags({**allowed, "command": "survey-board"})


def test_default_mailbox_carries_classification_not_leftover_assembly(tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    payload = request(tmp_path, ["--classify-live"], ["classification"])
    metadata = Path(payload["survey"]) / "Work" / "metadata"
    metadata.mkdir(parents=True)
    current = {"relationship-classification.json", "relationship-classification.md",
               "relationship-classification-journal.json"}
    for name in current | {"relationship-agent.json", "assembly-manifest.json",
                           "assembled-applicability.json", "DatasetAssembly.do"}:
        (metadata / name).write_text("{}")
    nested = metadata / "assembled-applicability" / "people"
    nested.mkdir(parents=True)
    (nested / "variable_completeness.json").write_text('{"counts":{"unresolved":999}}')
    result = watcher.run_request(payload, runner=lambda *a, **k: SimpleNamespace(
        returncode=0, stdout="", stderr=""))
    assert result["exit_code"] == 0
    artifacts = tmp_path / "results" / "classification" / "artifacts"
    assert {path.name for path in artifacts.rglob("*") if path.is_file()} == current


@pytest.mark.parametrize("state,counts", [("classified", True), ("needs_review", True), ("failed", False)])
def test_classification_counts_are_descriptions_not_assembly(state, counts):
    lines = digest._headline_lines([
        (Path("relationship-classification.json"), {"status": state, "classification": {
            "datasets": [{}, {}], "relationships": [{}], "summary": "unknown panel design"}}),
        (Path("assembly-manifest.json"), {"status": "assembled", "outputs": [{"id": "old", "rows": 999}]}),
        (Path("assembled-applicability.json"), {"status": "complete", "outputs": []}),
    ])
    text = "\n".join(lines)
    assert f"Relationship classification: {state}" in text
    assert ("2 dataset(s), 1 relationship(s) described" in text) is counts
    assert "a person decides" in text
    assert "published" not in text and "Matching assembled" not in text and "999" not in text


def test_invalid_current_classification_does_not_revive_old_assembly(tmp_path):
    started = 1_700_000_000
    stamp = lambda value: datetime.fromtimestamp(value, timezone.utc).isoformat()
    (tmp_path / "status.json").write_text(json.dumps({
        "id": "classify", "prep_mode": "classification", "exit_code": 1,
        "started_at": stamp(started), "finished_at": stamp(started + 40)}))
    for name, content, when in [
        ("relationship-classification.json", "{incomplete", started + 10),
        ("assembly-manifest.json", '{"status":"assembled","outputs":[{"id":"old","rows":999}]}', started + 10),
        ("assembled-applicability.json", '{"status":"complete","outputs":[]}', started - 100),
    ]:
        path = tmp_path / "artifacts" / "metadata" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        os.utime(path, (when, when))
    brief = digest.build_brief(tmp_path)
    assert "did not parse" in brief
    assert "Relationship classification:" not in brief
    assert "published" not in brief and "Matching assembled" not in brief and "999" not in brief


def test_stale_classification_counts_are_not_current(tmp_path):
    started = 1_700_000_000
    stamp = lambda value: datetime.fromtimestamp(value, timezone.utc).isoformat()
    (tmp_path / "status.json").write_text(json.dumps({
        "id": "classify", "prep_mode": "classification", "exit_code": 0,
        "started_at": stamp(started), "finished_at": stamp(started + 40)}))
    path = tmp_path / "artifacts" / "relationship-classification.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"status": "classified", "classification": {
        "datasets": [{}, {}], "relationships": [{}], "summary": "old result"}}))
    os.utime(path, (started - 100, started - 100))
    brief = digest.build_brief(tmp_path)
    assert "From an earlier run" in brief
    assert "Relationship classification:" not in brief
    assert "2 dataset(s)" not in brief


def test_classification_chat_exposes_only_current_readonly_context(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "readiness"))
    import readiness_chat as chat
    metadata = tmp_path / "Work" / "metadata"
    metadata.mkdir(parents=True)
    (metadata / "relationship-classification.json").write_text('{"status":"needs_review"}')
    (metadata / "relationship-agent.json").write_text('{"status":"plan_ready"}')
    assembly = metadata.parent / "assembly"
    assembly.mkdir()
    (assembly / "assembly-manifest.json").write_text('{"status":"assembled"}')
    tools, dispatch = chat.build_tools(metadata, None, stage="prep-classification")
    reports = json.loads(dispatch("list_problems", {}))["reports_available"]
    assert reports == ["relationship-classification.json"]
    assert "needs_review" in dispatch("read_report", {"name": reports[0]})
    assert "not a readiness report" in dispatch("read_report", {"name": "assembly/assembly-manifest.json"})
    assert {tool["name"] for tool in tools} <= chat.CLASSIFICATION_CHAT_TOOLS
    assert "read-only" in dispatch("interpret_datasets", {})


@pytest.mark.parametrize("status,show_details", [("needs_review", True), ("failed", False)])
def test_mailbox_review_counts_distinguish_differences_and_unverified(status, show_details):
    output = "\n".join(digest._classification_lines({"status": status, "classification": {
        "schema_version": 2, "datasets": [{}, {}],
        "overall_judgment": {"classification": "modular"},
        "relationships": [{"master_recommendation": {"file": "master.dta"}}],
        "release_relationships": [{"kind": "precombined", "certainty": "unverified"}],
        "shared_variable_findings": [{"status": "different", "recommendation": "review"},
                                     {"status": "unverified", "recommendation": "unverified"}]}}))
    assert ("1 release flag(s); 1 advisory master(s)" in output) is show_details
    assert ("1 differing, 1 unverified, 1 requiring review" in output) is show_details
    assert "a person decides the assembly approach" in output
