"""Durable Step 6 results never let an older candidate pass look current."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import section_fixtures as fx  # noqa: E402
import section_state  # noqa: E402


def survey(tmp_path):
    path = tmp_path / fx.SURVEY
    path.mkdir()
    return path


def receipt(root, marker="one", kind="candidates"):
    return section_state.build_receipt(
        root, fx.SECTION, kind,
        {"assembly": {"sha256": marker},
         "question_index": {"sha256": "questions"},
         "targets": ["weight", "lstatus"]},
    )


def test_succeeded_candidate_is_current_and_matches_the_existing_public_path(tmp_path):
    root = survey(tmp_path)
    held = receipt(root)
    attempt = section_state.begin(root, fx.SECTION, "candidates", held)
    path = section_state.succeed(
        root, fx.SECTION, "candidates", attempt, fx.validated_candidates())
    assert path == section_state.candidate_path(root, fx.SECTION)
    assert section_state.load_current(
        root, fx.SECTION, "candidates", input_receipt=held) == fx.validated_candidates()
    assert json.loads(path.read_text()) == fx.validated_candidates()


def test_beginning_or_failing_a_rerun_retires_old_candidates_but_keeps_history(tmp_path):
    root = survey(tmp_path)
    old_receipt = receipt(root, "old")
    first = section_state.begin(root, fx.SECTION, "candidates", old_receipt)
    section_state.succeed(root, fx.SECTION, "candidates", first,
                          fx.validated_candidates())
    second = section_state.begin(root, fx.SECTION, "candidates",
                                 receipt(root, "new"))
    assert section_state.load_current(root, fx.SECTION, "candidates") is None
    section_state.fail(root, fx.SECTION, "candidates", second,
                       "the model request budget is spent")
    assert section_state.load_current(root, fx.SECTION, "candidates") is None
    assert section_state.current_status(root, fx.SECTION, "candidates")["status"] == "failed"
    paths = section_state.default_paths(root, fx.SECTION)
    preserved = paths["candidate_revisions"] / first["attempt_id"] / "artifact.json"
    assert json.loads(preserved.read_text()) == fx.validated_candidates()
    assert section_state.candidate_path(root, fx.SECTION).is_file()
    with pytest.raises(ValueError, match="failed"):
        section_state.load_current(root, fx.SECTION, "candidates", required=True)


def test_superseded_attempt_cannot_publish_over_a_newer_one(tmp_path):
    root = survey(tmp_path)
    held = receipt(root)
    first = section_state.begin(root, fx.SECTION, "candidates", held)
    second = section_state.begin(root, fx.SECTION, "candidates", held)
    with pytest.raises(ValueError, match="superseded"):
        section_state.succeed(root, fx.SECTION, "candidates", first,
                              fx.validated_candidates())
    section_state.succeed(root, fx.SECTION, "candidates", second,
                          fx.validated_candidates())


def test_changed_input_receipt_or_modified_public_file_is_rejected(tmp_path):
    root = survey(tmp_path)
    held = receipt(root, "original")
    attempt = section_state.begin(root, fx.SECTION, "candidates", held)
    section_state.succeed(root, fx.SECTION, "candidates", attempt,
                          fx.validated_candidates())
    with pytest.raises(ValueError, match="stale"):
        section_state.load_current(
            root, fx.SECTION, "candidates",
            input_receipt=receipt(root, "changed"), required=True)
    public = section_state.candidate_path(root, fx.SECTION)
    changed = fx.validated_candidates()
    changed["entries"]["weight"]["reason"] = "tampered"
    public.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match="changed outside"):
        section_state.load_current(root, fx.SECTION, "candidates", required=True)


def test_audit_and_candidates_have_independent_current_pointers(tmp_path):
    root = survey(tmp_path)
    candidates_receipt = receipt(root, kind="candidates")
    candidate_attempt = section_state.begin(
        root, fx.SECTION, "candidates", candidates_receipt)
    section_state.succeed(root, fx.SECTION, "candidates", candidate_attempt,
                          fx.validated_candidates())
    audit_receipt = receipt(root, kind="audit")
    audit_attempt = section_state.begin(root, fx.SECTION, "audit", audit_receipt)
    assert section_state.load_current(root, fx.SECTION, "candidates") is not None
    assert section_state.load_current(root, fx.SECTION, "audit") is None
    section_state.fail(root, fx.SECTION, "audit", audit_attempt, "audit failed")
    assert section_state.load_current(root, fx.SECTION, "candidates") is not None
    assert section_state.load_current(root, fx.SECTION, "audit") is None


def critical_receipts():
    return {
        "weight": {"section": "sampling", "artifact_sha256": "weight-v1"},
        "lstatus": {"section": "labor", "artifact_sha256": "lstatus-v1"},
    }


def critical_finding(variable="weight"):
    return {"variable": variable, "reason": f"no source for {variable}"}


def critical_decision(receipts, variable, action, *, actor="Angelo", note=""):
    return {
        "variable": variable,
        "action": action,
        "actor": actor,
        "note": note,
        "candidate_revision": section_state.fingerprint(receipts),
    }


@pytest.mark.parametrize("variable", ["age", "Weight", "", None])
def test_critical_gate_rejects_noncritical_findings(tmp_path, variable):
    root = survey(tmp_path)
    with pytest.raises(ValueError, match="only weight or lstatus"):
        section_state.save_critical_gate(
            root, critical_receipts(), [critical_finding(variable)])


def test_critical_gate_rejects_duplicate_findings_and_unrelated_decisions(tmp_path):
    root = survey(tmp_path)
    held = critical_receipts()
    with pytest.raises(ValueError, match="repeat.*weight"):
        section_state.save_critical_gate(
            root, held, [critical_finding(), critical_finding()])
    unrelated = critical_decision(held, "lstatus", "confirm_missing")
    with pytest.raises(ValueError, match="current finding"):
        section_state.save_critical_gate(
            root, held, [critical_finding("weight")], decisions=[unrelated])


@pytest.mark.parametrize(
    ("variable", "action", "actor", "expected"),
    [
        ("age", "confirm_missing", "Angelo", "weight or lstatus"),
        ("weight", "approve", "Angelo", "unknown action"),
        ("weight", "confirm_missing", "", "name its person"),
        ("weight", "confirm_missing", 42, "name its person"),
    ],
)
def test_critical_gate_rejects_invalid_decision_identity_or_action(
        tmp_path, variable, action, actor, expected):
    root = survey(tmp_path)
    held = critical_receipts()
    decision = critical_decision(held, variable, action, actor=actor)
    with pytest.raises(ValueError, match=expected):
        section_state.save_critical_gate(
            root, held, [critical_finding()], decisions=[decision])


@pytest.mark.parametrize(
    ("findings", "decisions", "state", "expected"),
    [
        ([], [], "needs_confirmation", "must be clear"),
        ([critical_finding()], [], "clear", "must be needs_confirmation"),
        ([critical_finding()], [], "resolved", "must be needs_confirmation"),
    ],
)
def test_critical_gate_rejects_a_state_that_contradicts_its_content(
        tmp_path, findings, decisions, state, expected):
    root = survey(tmp_path)
    with pytest.raises(ValueError, match=expected):
        section_state.save_critical_gate(
            root, critical_receipts(), findings,
            decisions=decisions, state=state)


@pytest.mark.parametrize("action", ["draft_email", "waive"])
def test_critical_gate_requires_ordered_confirmation_before_resolution(
        tmp_path, action):
    root = survey(tmp_path)
    held = critical_receipts()
    decision = critical_decision(
        held, "weight", action, note="explicit waiver" if action == "waive" else "")
    with pytest.raises(ValueError, match="confirm"):
        section_state.save_critical_gate(
            root, held, [critical_finding()], decisions=[decision])


def test_critical_gate_requires_nonblank_waiver_note(tmp_path):
    root = survey(tmp_path)
    held = critical_receipts()
    decisions = [
        critical_decision(held, "weight", "confirm_missing"),
        critical_decision(held, "weight", "waive", note="   "),
    ]
    with pytest.raises(ValueError, match="nonblank note"):
        section_state.save_critical_gate(
            root, held, [critical_finding()], decisions=decisions)


def test_critical_gate_derives_resolved_only_after_every_finding_is_resolved(tmp_path):
    root = survey(tmp_path)
    held = critical_receipts()
    findings = [critical_finding("weight"), critical_finding("lstatus")]
    decisions = [
        critical_decision(held, "weight", "confirm_missing"),
        critical_decision(held, "weight", "waive", note="continue unweighted"),
        critical_decision(held, "lstatus", "confirm_missing"),
    ]
    section_state.save_critical_gate(
        root, held, findings, decisions=decisions)
    assert section_state.load_critical_gate(root)["state"] == "needs_confirmation"
    draft = (section_state.default_paths(root, "critical")["work"] /
             "emails" / "lstatus-request.md")
    draft.parent.mkdir(parents=True, exist_ok=True)
    draft.write_text("Editable request for lstatus; not sent.\n")
    decisions.append(critical_decision(held, "lstatus", "draft_email"))
    section_state.save_critical_gate(
        root, held, findings, decisions=decisions)
    assert section_state.load_critical_gate(root)["state"] == "resolved"
    draft.unlink()
    with pytest.raises(ValueError, match="draft must exist"):
        section_state.load_critical_gate(root, required=True)


def test_loading_rechecks_the_critical_content_invariant(tmp_path):
    root = survey(tmp_path)
    held = critical_receipts()
    section_state.save_critical_gate(root, held, [critical_finding()])
    paths = section_state.default_paths(root, "critical")
    pointer = json.loads(
        (paths["critical_revisions"] / "current.json").read_text())
    history_path = (paths["critical_revisions"] / pointer["attempt_id"] /
                    "artifact.json")
    artifact = json.loads(history_path.read_text())
    artifact["state"] = "clear"
    digest = section_state.fingerprint(artifact)
    history_path.write_text(json.dumps(artifact))
    paths["critical_gate"].write_text(json.dumps(artifact))
    pointer["artifact_sha256"] = digest
    (paths["critical_revisions"] / "current.json").write_text(json.dumps(pointer))
    with pytest.raises(ValueError, match="must be needs_confirmation"):
        section_state.load_critical_gate(root, required=True)
