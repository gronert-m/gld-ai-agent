"""Production orchestration for Step 6 fails closed around durable state.

The lower-level candidate, gate and audit tests exercise the model-facing
contracts.  These tests cover the command-layer ordering: a result becomes
current only after its inputs and side effects still validate.
"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import revisions  # noqa: E402
import section_agent  # noqa: E402
import section_fixtures as fx  # noqa: E402
import section_state  # noqa: E402


def _survey(tmp_path: Path, name: str = fx.SURVEY) -> Path:
    survey = tmp_path / name
    survey.mkdir()
    return survey


def _inventory() -> list[dict]:
    return section_agent.build_inventory(fx.InventoryContext(), fx.LEGEND)


def _candidate_prepared(survey: Path, section: str = fx.SECTION) -> dict:
    receipt = section_state.build_receipt(
        survey, section, "candidates",
        {"assembly": {"sha256": "assembly-v1"},
         "question_index": {"sha256": "questions-v1"},
         "workbook_path": None},
    )
    return {
        "paths": {},
        "context": fx.InventoryContext(),
        "survey_context": {"survey": survey.name, "datasets": fx.LEGEND},
        "index": deepcopy(fx.QUESTION_INDEX),
        "document": survey / "questionnaire.pdf",
        "snapshot": {"path": None},
        "targets": [
            {"variable": name, "file": f"VAR-{name}.md", "text": name}
            for name in ("weight", "lstatus")
        ],
        "inventory": _inventory(),
        "approved_crosswalks": [],
        "receipt": receipt,
        "gld_schema": survey / "schema",
    }


def _candidate_result(answer: dict | None = None) -> dict:
    return {
        "status": "succeeded",
        "candidates": deepcopy(answer or fx.candidate_answer()),
        "reason": None,
        "requests": 1,
        "spend": {"turns": 1, "tool_calls": 1, "seconds": 0.01},
    }


def _publish_candidates(monkeypatch, survey: Path) -> dict:
    prepared = _candidate_prepared(survey)
    monkeypatch.setattr(section_agent, "_candidate_inputs",
                        lambda *_args, **_kwargs: prepared)
    monkeypatch.setattr(section_agent, "_assert_candidate_inputs_current",
                        lambda *_args, **_kwargs: None)
    monkeypatch.setattr(section_agent, "run_candidate_agent",
                        lambda *_args, **_kwargs: _candidate_result())

    def refresh(root, _schema):
        # Gate refresh must happen after the candidate pointer is current.
        held = section_state.load_current(
            root, fx.SECTION, "candidates", required=True)
        assert held["made_by"] == "section_agent"
        return {"status": "clear"}

    monkeypatch.setattr(section_agent, "refresh_critical_gate", refresh)
    return section_agent.run_candidates_step(
        survey, fx.SECTION, gld_schema=prepared["gld_schema"],
        run_flag=True, runner=object())


def test_candidate_command_publishes_current_before_refreshing_the_gate(
        tmp_path, monkeypatch):
    survey = _survey(tmp_path)
    result = _publish_candidates(monkeypatch, survey)

    assert result["status"] == "succeeded"
    current = section_state.load_current(
        survey, fx.SECTION, "candidates", required=True)
    assert current == result["candidates"]
    assert Path(result["path"]) == section_state.candidate_path(
        survey, fx.SECTION)
    assert result["critical_gate"] == {"status": "clear"}


def test_candidate_command_retires_an_old_result_when_revalidation_goes_stale(
        tmp_path, monkeypatch):
    survey = _survey(tmp_path)
    first = _publish_candidates(monkeypatch, survey)
    assert first["status"] == "succeeded"

    prepared = _candidate_prepared(survey)
    monkeypatch.setattr(section_agent, "_candidate_inputs",
                        lambda *_args, **_kwargs: prepared)
    monkeypatch.setattr(section_agent, "run_candidate_agent",
                        lambda *_args, **_kwargs: _candidate_result())
    monkeypatch.setattr(
        section_agent, "_assert_candidate_inputs_current",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            ValueError("questionnaire changed during the model session")))
    refreshed = []
    monkeypatch.setattr(section_agent, "refresh_critical_gate",
                        lambda *_args, **_kwargs: refreshed.append(True))

    failed = section_agent.run_candidates_step(
        survey, fx.SECTION, gld_schema=prepared["gld_schema"],
        run_flag=True, runner=object())

    assert failed["status"] == "failed"
    assert "changed during the model session" in failed["reason"]
    assert refreshed == []
    assert section_state.current_status(
        survey, fx.SECTION, "candidates")["status"] == "failed"
    assert section_state.load_current(
        survey, fx.SECTION, "candidates") is None


def test_generated_candidate_validation_rejects_tamper_and_noncanonical_copy(
        tmp_path, monkeypatch):
    survey = _survey(tmp_path)
    published = _publish_candidates(monkeypatch, survey)
    path = Path(published["path"])
    monkeypatch.setattr(section_agent, "validate_gate_for_current",
                        lambda *_args, **_kwargs: {"state": "clear"})

    assert section_agent.validate_generated_candidates(survey, path) == \
        published["candidates"]
    copy = survey / "copied-candidates.json"
    copy.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(ValueError, match="current section-agent result"):
        section_agent.validate_generated_candidates(survey, copy)

    changed = json.loads(path.read_text(encoding="utf-8"))
    changed["entries"]["weight"]["reason"] = "tampered after publication"
    path.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(ValueError, match="changed outside"):
        section_agent.validate_generated_candidates(survey, path)


def test_canonical_candidate_cannot_bypass_validation_by_dropping_made_by(
        tmp_path, monkeypatch):
    survey = _survey(tmp_path)
    published = _publish_candidates(monkeypatch, survey)
    path = Path(published["path"])
    changed = json.loads(path.read_text(encoding="utf-8"))
    changed.pop("made_by")
    path.write_text(json.dumps(changed), encoding="utf-8")

    with pytest.raises(ValueError, match="changed outside|downgrade|section-agent"):
        section_agent.validate_generated_candidates(survey, path)


def test_hand_written_noncanonical_candidates_remain_backward_compatible(
        tmp_path):
    survey = _survey(tmp_path)
    path = survey / "hand-written-candidates.json"
    artifact = {"section": "labor", "entries": {"wage": {
        "components": [{"dataset": "D1", "variable": "raw"}],
        "reason": "reviewed by a person"}}}
    path.write_text(json.dumps(artifact), encoding="utf-8")
    assert section_agent.validate_generated_candidates(survey, path) == artifact


def test_critical_command_records_real_ordered_human_decisions(
        tmp_path, monkeypatch):
    survey = _survey(tmp_path)
    artifact = fx.validated_candidates()
    artifact["entries"]["weight"] = \
        fx.missing_critical("weight")["entries"]["weight"]
    receipt = section_state.build_receipt(
        survey, fx.SECTION, "candidates", {"assembly": {"sha256": "v1"}})
    attempt = section_state.begin(survey, fx.SECTION, "candidates", receipt)
    section_state.succeed(
        survey, fx.SECTION, "candidates", attempt, artifact)
    monkeypatch.setattr(
        section_agent, "_validate_current_candidate_inputs",
        lambda root, section, _schema: section_state.load_current(
            root, section, "candidates", required=True))
    answers = iter(["yes", "w", "continue without a survey weight"])
    messages = []

    def answer(prompt):
        if prompt.startswith("Confirm that weight"):
            # CHANGED (2026-09-25): the words of the mock (screen 7).
            assert any("The search noted: weight is absent." in line
                       for line in messages)
        return next(answers)

    result = section_agent.run_critical_step(
        survey, gld_schema=survey / "schema", actor="Angelo",
        ask=answer, say=messages.append)

    assert result["status"] == "succeeded"
    gate = section_state.load_critical_gate(survey, required=True)
    assert gate["state"] == "resolved"
    assert [(row["variable"], row["action"], row["actor"])
            for row in gate["decisions"]] == [
                ("weight", "confirm_missing", "Angelo"),
                ("weight", "waive", "Angelo"),
            ]
    assert gate["decisions"][-1]["note"] == \
        "continue without a survey weight"
    # CHANGED (2026-09-25): the mock (screen 7) prints a red flag line
    # in place of "RED:", and the note of the source search reads
    # "The search noted:", because "candidate" is an internal word.
    assert "flag  The variable weight is not available in the data." \
        in messages
    assert any("The search noted: weight is absent." in line
               for line in messages)


def test_inside_the_pilot_the_gate_leaves_the_decision_line_to_the_pilot(
        tmp_path, monkeypatch):
    """The pilot prints the line of the decision after the step (the
    mock, screen 7), so the step inside the pilot prints the flag, the
    evidence and the questions only. By hand it also prints the line
    of the decision."""
    survey = _missing_weight_survey(tmp_path, monkeypatch)
    monkeypatch.setenv("GLD_PILOT", "1")
    answers = iter(["yes", "w", "no weight in this round"])
    messages = []
    result = section_agent.run_critical_step(
        survey, gld_schema=survey / "schema", actor="Angelo",
        ask=lambda prompt: next(answers), say=messages.append)
    assert result["status"] == "succeeded"
    assert "flag  The variable weight is not available in the data." \
        in messages
    assert not any("You waived" in line for line in messages)


def _missing_weight_survey(tmp_path: Path, monkeypatch) -> Path:
    survey = _survey(tmp_path)
    artifact = fx.validated_candidates()
    artifact["entries"]["weight"] = \
        fx.missing_critical("weight")["entries"]["weight"]
    receipt = section_state.build_receipt(
        survey, fx.SECTION, "candidates", {"assembly": {"sha256": "v1"}})
    attempt = section_state.begin(survey, fx.SECTION, "candidates", receipt)
    section_state.succeed(
        survey, fx.SECTION, "candidates", attempt, artifact)
    monkeypatch.setattr(
        section_agent, "_validate_current_candidate_inputs",
        lambda root, section, _schema: section_state.load_current(
            root, section, "candidates", required=True))
    return survey


class ScriptedDraftRunner:
    """The scripted fake for the email drafting session."""

    def __init__(self, dispatch):
        self.dispatch = dispatch
        self.turns = 0

    def run_turn(self, text):
        self.turns += 1
        facts = json.loads(
            text.split("[THE FACTS OF THE REQUEST]\n", 1)[1]
            .rsplit("\n\nDraft the email", 1)[0])
        answer = self.dispatch("submit_email", {"email": {
            "subject": (f"Missing {facts['missing_variable']} source "
                        f"for {facts['survey']}"),
            "body": (f"Dear colleagues,\n\nWe are harmonizing "
                     f"{facts['survey']} (round {facts['round']}) for "
                     f"GLD and found no source for "
                     f"{facts['missing_variable']}. "
                     f"{facts['search_result']} Could you tell us "
                     "whether a supplementary file supplies it?\n\n"
                     "Thank you."),
        }})
        assert "accepted" in answer


def test_gate_email_is_drafted_by_an_agent_saved_and_never_sent(
        tmp_path, monkeypatch):
    survey = _missing_weight_survey(tmp_path, monkeypatch)
    built = []

    def fake_build_runner(system, tools, dispatch):
        assert system == section_agent.EMAIL_DRAFT_SYSTEM
        assert [tool["name"] for tool in tools] == ["submit_email"]
        runner = ScriptedDraftRunner(dispatch)
        built.append(runner)
        return runner

    monkeypatch.setattr(section_agent, "build_runner", fake_build_runner)
    answers = iter(["yes", "d", "yes"])
    result = section_agent.run_critical_step(
        survey, gld_schema=survey / "schema", actor="Angelo",
        ask=lambda prompt: next(answers), say=lambda *_args: None)

    assert result["status"] == "succeeded"
    assert len(built) == 1 and built[0].turns == 1
    email_path = (section_agent.execution_context.default_paths(survey)
                  ["cards_dir"].parent / "emails" / "weight-request.md")
    saved = email_path.read_text(encoding="utf-8")
    assert saved.startswith("Subject: Missing weight source for "
                            f"{survey.name}")
    assert "found no source for weight" in saved
    assert "It has not been sent." in saved
    # No send path exists: the drafting session has exactly one tool.
    assert [tool["name"] for tool in section_agent.EMAIL_DRAFT_TOOLS] == \
        ["submit_email"]
    gate = section_state.load_critical_gate(survey, required=True)
    assert gate["state"] == "resolved"
    assert [(row["variable"], row["action"]) for row in gate["decisions"]] \
        == [("weight", "confirm_missing"), ("weight", "draft_email")]
    assert "not sent" in gate["decisions"][-1]["note"]


def test_declined_draft_consent_makes_no_call_and_waiver_still_resolves(
        tmp_path, monkeypatch):
    survey = _missing_weight_survey(tmp_path, monkeypatch)

    def refuse_build(*_args, **_kwargs):
        raise AssertionError("a declined consent must make no model call")

    monkeypatch.setattr(section_agent, "build_runner", refuse_build)
    answers = iter(["yes", "d", "no"])
    result = section_agent.run_critical_step(
        survey, gld_schema=survey / "schema", actor="Angelo",
        ask=lambda prompt: next(answers), say=lambda *_args: None)
    assert result["status"] == "needs_confirmation"
    email_path = (section_agent.execution_context.default_paths(survey)
                  ["cards_dir"].parent / "emails" / "weight-request.md")
    assert not email_path.exists()

    # The gate still resolves by waiver, as before.
    answers = iter(["yes", "w", "no usable weight in this round"])
    result = section_agent.run_critical_step(
        survey, gld_schema=survey / "schema", actor="Angelo",
        ask=lambda prompt: next(answers), say=lambda *_args: None)
    assert result["status"] == "succeeded"
    gate = section_state.load_critical_gate(survey, required=True)
    assert gate["state"] == "resolved"
    assert not email_path.exists()


def _audit_environment(tmp_path: Path, monkeypatch):
    survey = _survey(tmp_path, "IND_1999_EUS")
    paths = section_agent.execution_context.default_paths(survey)
    paths["cards_dir"].mkdir(parents=True, exist_ok=True)
    cards = fx.write_current_cards(paths["cards_dir"])
    document = survey / "questionnaire.pdf"
    document.write_bytes(b"fixture questionnaire")
    paths["question_index"].write_text("{}", encoding="utf-8")
    section_state.critical_gate_path(survey).parent.mkdir(
        parents=True, exist_ok=True)
    section_state.critical_gate_path(survey).write_text(
        '{"state":"clear"}', encoding="utf-8")
    candidate = {"section": "demography", "entries": {
        card["variable"]: {"not_found": False} for card in cards}}
    candidate_receipt = section_state.build_receipt(
        survey, "demography", "candidates",
        {"assembly": {"sha256": "assembly-v1"}})
    candidate_attempt = section_state.begin(
        survey, "demography", "candidates", candidate_receipt)
    section_state.succeed(
        survey, "demography", "candidates", candidate_attempt, candidate)
    targets = [
        {"variable": card["variable"], "file": f"VAR-{card['variable']}.md",
         "text": f"Definition of {card['variable']}",
         "fingerprint": {"sha256": card["variable"], "size": 1}}
        for card in cards
    ]
    receipt_checks = []
    context = SimpleNamespace(
        receipt={"input_revision": "assembly-v1"},
        reader=SimpleNamespace(), dataset="assembled.dta",
        upstream_cards=[], crosswalks=[],
        assembly_path=survey / "assembled.dta")
    monkeypatch.setattr(
        section_agent, "_validate_current_candidate_inputs",
        lambda *_args, **_kwargs: deepcopy(candidate))
    monkeypatch.setattr(section_agent, "validate_gate_for_current",
                        lambda *_args, **_kwargs: {"state": "clear"})
    # The loader now answers every encoded document: the combined view,
    # the PDFs by slug, and the index files by slug.
    monkeypatch.setattr(section_agent, "_load_index",
                        lambda _path: ({"entries": [],
                                        "document": str(document)},
                                       {"questionnaire": document},
                                       {"questionnaire": document}))
    monkeypatch.setattr(section_agent, "load_targets",
                        lambda *_args, **_kwargs: deepcopy(targets))
    monkeypatch.setattr(section_agent.execution_context, "load",
                        lambda *_args, **_kwargs: context)
    monkeypatch.setattr(
        section_agent.execution_context, "validate_receipt",
        lambda receipt, root, **kwargs: receipt_checks.append(
            (receipt, Path(root), kwargs)) or True)
    monkeypatch.setattr(section_agent, "_audit_frame",
                        lambda *_args, **_kwargs: pd.DataFrame(
                            {"age": [20, 30], "marital": [1, 2]}))
    return survey, paths, cards, targets, receipt_checks


def test_audit_inputs_bind_the_exact_current_card_revisions(
        tmp_path, monkeypatch):
    survey, paths, cards, _targets, receipt_checks = _audit_environment(
        tmp_path, monkeypatch)
    first = section_agent._audit_inputs(
        survey, "demography", survey / "schema")
    expected = {card["variable"]: revisions.fingerprint(card)
                for card in cards}
    assert first["receipt"]["inputs"]["cards"] == expected
    assert len(receipt_checks) == len(cards)
    assert all(root == survey for _receipt, root, _kwargs in receipt_checks)
    assert all(kwargs["assembled_path"].name == "assembled.dta"
               for _receipt, _root, kwargs in receipt_checks)

    changed = deepcopy(cards[0])
    changed["agent_flags"].append(
        {"about": "source", "reason": "new human-visible doubt"})
    # A changed agent flag is not a review member, so the change goes
    # through an explicit new attempt, not save_current.
    retry = revisions.begin(paths["cards_dir"], changed["variable"],
                            {"input_revision": "fixture-card-input"})
    revisions.succeed(paths["cards_dir"], retry, changed)
    second = section_agent._audit_inputs(
        survey, "demography", survey / "schema")
    assert second["receipt"] != first["receipt"]
    assert second["receipt"]["inputs"]["cards"][changed["variable"]] == \
        revisions.fingerprint(changed)


def test_audit_inputs_refuse_a_card_with_a_stale_execution_receipt(
        tmp_path, monkeypatch):
    survey, _paths, _cards, _targets, _checks = _audit_environment(
        tmp_path, monkeypatch)
    monkeypatch.setattr(
        section_agent.execution_context, "validate_receipt",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            ValueError("coding input receipt is stale")))

    with pytest.raises(ValueError, match="coding input receipt is stale"):
        section_agent._audit_inputs(
            survey, "demography", survey / "schema")


def test_card_stamp_failure_fails_the_audit_pointer_and_publishes_no_current_result(
        tmp_path, monkeypatch):
    survey, paths, cards, targets, _checks = _audit_environment(
        tmp_path, monkeypatch)
    receipt = section_state.build_receipt(
        survey, "demography", "audit", {"cards": {
            card["variable"]: revisions.fingerprint(card) for card in cards}})
    prepared = {
        "paths": paths,
        "candidates": {"section": "demography", "entries": {}},
        "gate": {"state": "clear"},
        "index": deepcopy(fx.QUESTION_INDEX),
        "document": survey / "questionnaire.pdf",
        "targets": targets,
        "cards": cards,
        "context": SimpleNamespace(),
        "frame": pd.DataFrame({"age": [20], "marital": [1]}),
        "receipt": receipt,
        "gld_schema": survey / "schema",
    }
    old_attempt = section_state.begin(
        survey, "demography", "audit", receipt)
    section_state.succeed(
        survey, "demography", "audit", old_attempt,
        {"section": "demography", "old": True})
    monkeypatch.setattr(section_agent, "_audit_inputs",
                        lambda *_args, **_kwargs: prepared)
    audit = section_agent.validate_audit_answer(
        fx.audit_answer(), cards=cards,
        input_revision={"section_receipt": receipt})
    monkeypatch.setattr(section_agent, "run_audit_agent",
                        lambda *_args, **_kwargs: {
                            "status": "succeeded", "audit": audit,
                            "reason": None, "requests": 1,
                            "spend": {"turns": 1, "tool_calls": 0}})
    monkeypatch.setattr(
        section_agent, "apply_audit",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("second card stamp failed")))

    failed = section_agent.run_audit_step(
        survey, "demography", gld_schema=survey / "schema",
        run_flag=True, runner=object())

    assert failed["status"] != "succeeded"
    assert "second card stamp failed" in failed.get(
        "reason", failed.get("sentence", ""))
    assert section_state.current_status(
        survey, "demography", "audit")["status"] == "failed"
    assert section_state.load_current(
        survey, "demography", "audit") is None


def test_successful_audit_binds_post_card_hashes_and_later_card_change_is_stale(
        tmp_path, monkeypatch):
    survey, paths, cards, targets, _checks = _audit_environment(
        tmp_path, monkeypatch)
    receipt = section_state.build_receipt(
        survey, "demography", "audit", {"cards": {
            card["variable"]: revisions.fingerprint(card) for card in cards},
            "stable": {"sha256": "v1"}})
    prepared = {
        "paths": paths,
        "candidates": {"section": "demography", "entries": {}},
        "gate": {"state": "clear"},
        "index": deepcopy(fx.QUESTION_INDEX),
        "document": survey / "questionnaire.pdf",
        "targets": targets, "cards": cards,
        "context": SimpleNamespace(),
        "frame": pd.DataFrame({"age": [20], "marital": [1]}),
        "receipt": receipt, "gld_schema": survey / "schema",
    }
    monkeypatch.setattr(section_agent, "_audit_inputs",
                        lambda *_args, **_kwargs: prepared)
    audit = section_agent.validate_audit_answer(
        fx.audit_answer(), cards=cards, input_revision={})
    monkeypatch.setattr(section_agent, "run_audit_agent",
                        lambda *_args, **_kwargs: {
                            "status": "succeeded", "audit": audit,
                            "reason": None, "requests": 1,
                            "spend": {"turns": 1, "tool_calls": 0}})

    result = section_agent.run_audit_step(
        survey, "demography", gld_schema=survey / "schema",
        run_flag=True, runner=object())

    assert result["status"] == "succeeded", result
    current = section_state.load_current(
        survey, "demography", "audit", required=True)
    hashes = {card["variable"]: revisions.fingerprint(card)
              for card in revisions.load_current(paths["cards_dir"])}
    assert current["output_revision"]["cards"] == hashes
    assert section_agent.validate_generated_audit(
        survey, "demography", gld_schema=survey / "schema") == current

    changed = deepcopy(revisions.load_current(paths["cards_dir"])[0])
    changed["agent_flags"].append(
        {"about": "post-audit", "reason": "new evidence"})
    # A changed agent flag needs an explicit new attempt; save_current
    # allows only checker, review and the Stata stamps.
    retry = revisions.begin(paths["cards_dir"], changed["variable"],
                            {"input_revision": "fixture-card-input"})
    revisions.succeed(paths["cards_dir"], retry, changed)
    with pytest.raises(ValueError, match="changed after the audit"):
        section_agent.validate_generated_audit(
            survey, "demography", gld_schema=survey / "schema")
