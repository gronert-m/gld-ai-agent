"""A Stata verdict can only update the coding attempt whose inputs were checked."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import fidelity
import fidelity_fixtures as fx
import execution_context as ec
import revisions


def test_failed_retry_prevents_manual_old_card_fidelity(tmp_path):
    cards = fx.three_cards()
    survey = fx.build_survey(tmp_path, cards)
    folder = fidelity.cards_folder(survey)
    attempt = revisions.begin(folder, "age")
    revisions.fail(folder, attempt, {"variable": "age", "review": {"state": "agent_failed"}})
    asked = []
    result = fidelity.run_fidelity(cards, survey, section="demo", confirm=lambda _: asked.append(True))
    assert result["status"] == "refused"
    assert "retired" in result["refusal"]
    assert asked == []
    assert {card["variable"] for card in fidelity.load_cards(folder)} == {"child", "wage"}


def test_changed_input_cannot_receive_an_old_success(tmp_path):
    cards = fx.three_cards()
    survey = fx.build_survey(tmp_path, cards)
    assembled = ec.default_paths(survey)["assembled"]
    # Add one byte without changing the saved row count: the byte receipt still catches it.
    assembled.write_bytes(assembled.read_bytes() + b"stale")
    with patch.object(fidelity.stata_exec, "run_guarded") as run:
        result = fidelity.run_fidelity(cards, survey, section="demo", confirm=lambda _: True)
    assert result["status"] == "refused"
    assert "differs from the coding input" in result["refusal"]
    run.assert_not_called()


def test_changed_evidence_receipt_refused_even_when_assembly_unchanged(tmp_path):
    cards = fx.three_cards()
    survey = fx.build_survey(tmp_path, cards)
    evidence = survey / "questionnaire.pdf"
    evidence.write_bytes(b"original evidence")
    receipt = cards[0]["provenance"]["input_revision"]
    receipt["questionnaire_pdf"] = {"path": str(evidence), **ec.file_fingerprint(evidence)}
    receipt["input_revision"] = revisions.fingerprint({k: v for k, v in receipt.items() if k != "input_revision"})
    evidence.write_bytes(b"changed evidence")
    with pytest.raises(ValueError, match="evidence changed"):
        ec.validate_receipt(receipt, survey)


def test_approval_during_confirmation_cannot_revive_failed_retry(tmp_path):
    cards = fx.three_cards()
    survey = fx.build_survey(tmp_path, cards)
    def confirm(_):
        revisions.begin(fidelity.cards_folder(survey), "age")
        return True
    with patch.object(fidelity.stata_exec, "run_guarded") as run:
        result = fidelity.run_fidelity(cards, survey, section="demo", confirm=confirm, stata_exe="fixture")
    assert result["status"] == "refused" and "retired" in result["refusal"]
    run.assert_not_called()


def test_a_pending_same_run_candidate_needs_no_separate_approval(tmp_path):
    """The option-b ruling: a coding receipt may name a pending card
    that is itself a candidate of this fidelity run. Its block runs in
    the same do-file, so no separate approval is required."""
    cards = fx.three_cards()
    survey = fx.build_survey(tmp_path, cards)
    folder = fidelity.cards_folder(survey)
    current = {c["variable"]: c for c in revisions.load_current(folder)}
    child = deepcopy(current["child"])
    receipt = child["provenance"]["input_revision"]
    receipt["upstream"] = [{"variable": "age",
                            "card_sha256": revisions.fingerprint(current["age"])}]
    receipt["input_revision"] = revisions.fingerprint(
        {k: v for k, v in receipt.items() if k != "input_revision"})
    revisions.succeed(folder, revisions.begin(folder, "child"), child)
    held = revisions.load_current(folder)
    selected = fidelity._current_inputs(held, survey, folder, None, ())
    assert selected == []
    # The variables not in the run still need their approval.
    others = [c for c in held if c["variable"] != "age"]
    with pytest.raises(ValueError, match="upstream approval"):
        fidelity._current_inputs(others, survey, folder, None, ())
