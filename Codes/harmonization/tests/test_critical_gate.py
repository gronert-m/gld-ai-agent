"""The critical-variable gate records human decisions, never model defaults."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import section_agent  # noqa: E402
import section_state  # noqa: E402
import section_fixtures as fx  # noqa: E402


def survey(tmp_path):
    path = tmp_path / fx.SURVEY
    path.mkdir()
    return path


def receipts(weight="w1", lstatus="l1"):
    return {
        "weight": {"section": "sampling", "artifact_sha256": weight},
        "lstatus": {"section": "labor", "artifact_sha256": lstatus},
    }


def finding(variable="weight"):
    return {"variable": variable, "reason": f"no source for {variable}",
            "rejected": [{"dataset": "D1", "variable": "xopaque",
                          "question": None, "why": "unrelated label"}]}


def test_all_available_is_a_silent_clear_gate_with_no_human_decision(tmp_path):
    root = survey(tmp_path)
    section_state.save_critical_gate(root, receipts(), [])
    gate = section_state.validate_critical_gate(root, receipts())
    assert gate["state"] == "clear"
    assert gate["findings"] == []
    assert gate["decisions"] == []


def test_missing_source_remains_unconfirmed_and_is_never_auto_waived(tmp_path):
    root = survey(tmp_path)
    section_state.save_critical_gate(root, receipts(), [finding()])
    gate = section_state.validate_critical_gate(root, receipts())
    assert gate["state"] == "needs_confirmation"
    assert gate["decisions"] == []
    assert not any(row.get("action") == "waive" for row in gate["decisions"])


def test_waive_or_draft_requires_a_named_human_confirmation_first(tmp_path):
    root = survey(tmp_path)
    held = receipts()
    section_state.save_critical_gate(root, held, [finding()])
    for action in ("waive", "draft_email"):
        with pytest.raises(ValueError, match="confirm"):
            section_state.record_critical_decision(
                root, held, variable="weight", action=action,
                actor="Angelo", note="explicit test decision")
    with pytest.raises(ValueError, match="person|actor"):
        section_state.record_critical_decision(
            root, held, variable="weight", action="confirm_missing",
            actor="", note="")


def test_explicit_confirm_then_waive_is_logged_against_exact_candidates(tmp_path):
    root = survey(tmp_path)
    held = receipts()
    section_state.save_critical_gate(root, held, [finding()])
    section_state.record_critical_decision(
        root, held, variable="weight", action="confirm_missing",
        actor="Angelo", note="confirmed after reviewing the inventory")
    section_state.record_critical_decision(
        root, held, variable="weight", action="waive", actor="Angelo",
        note="continue unweighted", state="resolved")
    gate = section_state.validate_critical_gate(root, held)
    assert gate["state"] == "resolved"
    assert [row["action"] for row in gate["decisions"]] == [
        "confirm_missing", "waive"]
    assert all(row["candidate_revision"] == gate["candidate_revision"]
               for row in gate["decisions"])
    assert all(row["actor"] == "Angelo" for row in gate["decisions"])


def test_changed_candidates_void_an_old_waiver_instead_of_carrying_it_forward(tmp_path):
    root = survey(tmp_path)
    old = receipts()
    section_state.save_critical_gate(root, old, [finding()])
    section_state.record_critical_decision(
        root, old, variable="weight", action="confirm_missing",
        actor="Angelo")
    section_state.record_critical_decision(
        root, old, variable="weight", action="waive", actor="Angelo",
        note="old waiver", state="resolved")
    changed = receipts(weight="w2")
    with pytest.raises(ValueError, match="stale|changed"):
        section_state.validate_critical_gate(root, changed)
    section_state.save_critical_gate(root, changed, [finding()])
    current = section_state.validate_critical_gate(root, changed)
    assert current["state"] == "needs_confirmation"
    assert current["decisions"] == []


def test_model_shaped_decision_cannot_be_smuggled_into_candidates(tmp_path):
    """The state layer rejects decisions without a real named person."""
    root = survey(tmp_path)
    held = receipts()
    with pytest.raises(ValueError, match="person|actor"):
        section_state.save_critical_gate(
            root, held, [finding()], decisions=[{
                "variable": "weight", "action": "waive", "actor": "",
                "note": "the model chose this",
                "candidate_revision": section_state.fingerprint(held),
            }], state="resolved")
