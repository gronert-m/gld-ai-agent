"""Mailbox summaries distinguish proposed plans, publication and final matches."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import digest


def test_planner_and_published_outputs_are_separate():
    text = "\n".join(digest._headline_lines([
        (Path("metadata/relationship-agent.json"), {
            "status": "plan_ready", "plan": {
                "files": [{"disposition": "include"}, {"disposition": "include"},
                          {"disposition": "unresolved"}],
                "groups": [{"id": "people_all_months"}]}}),
        (Path("assembly/assembly-manifest.json"), {
            "status": "assembled", "outputs": [
                {"id": "people_all_months", "rows": 3000, "columns": ["id", "month"]}]}),
    ]))
    assert "Relationship planner: plan_ready" in text
    assert "assembly is a separate step" in text
    assert "2 included, 0 excluded, 1 unresolved" in text
    assert "1 named assembly group(s) proposed" in text
    assert "1 output dataset(s) published" in text
    assert "people_all_months: 3,000 rows, 2 columns" in text


def test_failed_publication_does_not_turn_preview_counts_into_output():
    text = "\n".join(digest._headline_lines([
        (Path("relationship-agent.json"), {"status": "blocked", "issues": [{}, {}]}),
        (Path("assembly-manifest.json"), {
            "status": "failed", "outputs": [{"id": "people", "rows": 999}]}),
    ]))
    assert "Relationship planner: blocked. 2 issue(s)" in text
    assert "Assembly: failed; no completed publication confirmed" in text
    assert "999" not in text
    assert "published" not in text


def test_output_matching_counts_remain_scoped_and_invalidated_counts_are_hidden():
    text = "\n".join(digest._headline_lines([
        (Path("assembled-applicability.json"), {
            "status": "partial", "outputs": [
                {"id": "men", "status": "complete",
                 "counts": {"closed": 2, "provisional": 1, "open": 3}},
                {"id": "women", "status": "invalidated", "counts": {"closed": 999}}]}),
        (Path("assembled-applicability/men/variable_applicability.json"),
         {"counts": {"accepted": 123}}),
        (Path("metadata/variable_applicability.json"), {"counts": {"accepted": 888}}),
        (Path("metadata/assembly_agent.json"), {"status": "submitted"}),
        (Path("assembled-applicability/men/variable_completeness.json"),
         {"counts": {"unresolved": 700}}),
    ]))
    assert "partial, 1/2 output(s) completed" in text
    assert "men: complete; 2 matched, 1 uncertain, 3 without a match" in text
    assert "women: invalidated" in text
    assert "proposals for review" in text
    for historical in ("999", "123", "888", "700", "Assembly agent:"):
        assert historical not in text


def _result(tmp_path):
    started = 1_700_000_000
    stamp = lambda value: datetime.fromtimestamp(value, timezone.utc).isoformat()
    (tmp_path / "status.json").write_text(json.dumps({
        "id": "prep", "exit_code": 1, "machine": "WINDOWS",
        "command": ["python", "run_harmonization_prep.py", "survey"],
        "started_at": stamp(started), "finished_at": stamp(started + 40)}))

    def write(name, data, *, stale=False):
        path = tmp_path / "artifacts" / "metadata" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data))
        when = started - 3600 if stale else started + 10
        os.utime(path, (when, when))
    return write


def test_stale_relationship_and_mapping_results_never_become_headlines(tmp_path):
    write = _result(tmp_path)
    write("relationship-agent.json", {"status": "plan_ready"}, stale=True)
    write("assembled-applicability.json", {"status": "complete", "outputs": []}, stale=True)
    write("variable_applicability.json", {"counts": {"accepted": 999}}, stale=True)
    brief = digest.build_brief(tmp_path)
    assert "From an earlier run" in brief
    assert "Relationship planner:" not in brief
    assert "Matching assembled outputs:" not in brief
    assert "999" not in brief


def test_unreadable_current_planner_does_not_revive_old_mapping(tmp_path):
    write = _result(tmp_path)
    write("relationship-agent.json", "{incomplete")
    write("variable_applicability.json", {"counts": {"accepted": 999}})
    brief = digest.build_brief(tmp_path)
    assert "did not parse" in brief
    assert "999" not in brief
    assert "Applicability:" not in brief


def test_failed_aggregate_never_confirms_leftover_complete_entry():
    text = "\n".join(digest._assembled_applicability_lines({
        "status": "failed", "outputs": [
            {"id": "people", "status": "complete", "counts": {"closed": 999}}]}))
    assert "failed, 0/1 output(s) completed" in text
    assert "999" not in text
    assert "proposals for review" not in text


def test_stata_receipt_never_equates_generation_with_verification():
    for status, phrase in (("generated", "Stata has not verified it"),
                           ("verified", "ran in Stata and matched the Python outputs"),
                           ("failed", "generation or verification failed"),
                           ("not_run", "no current Stata verification")):
        text = "\n".join(digest._headline_lines([
            (Path("assembly/assembly-stata.json"), {"status": status})]))
        assert phrase in text
        if status != "verified":
            assert "ran in Stata and matched" not in text


def test_stale_stata_receipt_is_not_a_current_success(tmp_path):
    write = _result(tmp_path)
    write("assembly-stata.json", {"status": "verified"}, stale=True)
    brief = digest.build_brief(tmp_path)
    assert "From an earlier run" in brief
    assert "ran in Stata and matched" not in brief
