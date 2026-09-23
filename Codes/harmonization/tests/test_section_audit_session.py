"""The adversarial checker is bounded and has aggregate-only tools."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import section_agent  # noqa: E402
import section_fixtures as fx  # noqa: E402


def session(*, clock=lambda: 0.0):
    frame = pd.DataFrame({
        "age": [20, 30, 40],
        "marital": [1, 2, 2],
        "free_note": [fx.SENTINEL_TEXT, "ordinary", "ordinary"],
    })
    targets = [{"variable": name, "text": f"# {name}\nFixture GLD rule"}
               for name in ("age", "marital")]
    gate = {"status": "ready", "variables": {
        "weight": {"source_status": "found", "resolution": "not_needed"},
        "lstatus": {"source_status": "found", "resolution": "not_needed"}}}
    return section_agent.AuditSession(
        section="demography", cards=fx.audit_cards(),
        candidates={"section": "demography", "entries": {}},
        question_index=deepcopy(fx.QUESTION_INDEX), targets=targets,
        gate=gate, frame=frame, clock=clock)


class _Runner:
    def __init__(self, held):
        self.session = held
        self.requests = 0
        self.openings = []
        self.configured = None

    def request_count(self):
        return self.requests

    def configure_limits(self, **kwargs):
        self.configured = kwargs


class Completes(_Runner):
    def run_turn(self, text):
        self.requests += 1
        self.openings.append(text)
        self.session.dispatch("variable_stats", {"variable": "age"})
        self.session.dispatch("submit_audit", {"audit": fx.audit_answer()})


class TooManyTools(_Runner):
    def run_turn(self, text):
        self.requests += 1
        for _ in range(section_agent.MAX_TOOL_CALLS_PER_TURN + 1):
            self.session.dispatch("variable_stats", {"variable": "age"})


class SpendsGlobalToolBudget(_Runner):
    def run_turn(self, text):
        self.requests += 1
        for _ in range(section_agent.MAX_TOOL_CALLS_PER_TURN):
            self.session.dispatch("variable_stats", {"variable": "age"})


class NeverSubmits(_Runner):
    def run_turn(self, text):
        self.requests += 1


class Fails(_Runner):
    def run_turn(self, text):
        self.requests += 1
        raise RuntimeError("audit gateway unavailable")


def test_opening_and_tools_never_expose_a_respondent_row():
    held = session()
    opening = held.opening()
    assert fx.SENTINEL_TEXT not in opening
    packet = json.loads(opening)
    assert packet["questionnaire"]["entry_count"] == 3
    assert "entries" not in packet["questionnaire"]
    assert packet["gld_targets"] == {
        "variables": ["age", "marital"], "available_via": "read_manual"}
    stats = held.variable_stats("age")
    assert fx.SENTINEL_TEXT not in stats
    assert "20, 30, 40" not in stats
    table = held.crosstab("age", "marital")
    assert fx.SENTINEL_TEXT not in table
    assert "both_nonmissing" in table and "agreement_share" in table
    assert "cells" not in table and "table" not in table
    assert "unknown tool" in held.dispatch(
        "benchmark_compare", {"variable": "age"})
    assert "benchmark_compare" not in {
        tool["name"] for tool in section_agent.AUDIT_TOOLS}


def test_opening_and_stats_keep_safe_aggregate_counts_and_weight_metadata():
    held = session()
    card = held.by_card["marital"]
    card["numbers"]["source_counts"] = {
        "variable": "marital_raw", "dataset": "D1",
        "by_category": {"1": 1, "2": 2},
        "missing_codes": {"9": 0},
    }
    card["numbers"]["engine"].update({
        "n": 3, "missing": 0,
        "by_category": {"1": 1, "2": 2},
        "missing_codes": {},
        "weight": "weight_final",
        "weighted": {"rows": 3, "mean": 1.6, "sum_weights": 7.5},
    })
    secret_path = "/Users/private-reviewer/respondent-source.dta"
    card["provenance"] = {
        "input_revision": {"path": secret_path},
        "attempts": [{"path": secret_path}],
    }

    packet = json.loads(held.opening())
    projected = next(row for row in packet["cards"]
                     if row["variable"] == "marital")
    assert projected["aggregate_counts"] == {
        "source": card["numbers"]["source_counts"],
        "output": card["numbers"]["engine"],
    }
    opening = held.opening()
    assert secret_path not in opening
    assert "provenance" not in opening
    assert fx.SENTINEL_TEXT not in opening

    stats = json.loads(held.variable_stats("marital"))
    assert stats["by_category"] == {"1": 1, "2": 2}
    assert stats["source_counts"] == card["numbers"]["source_counts"]
    assert stats["weight"] == "weight_final"
    assert stats["weighted"] == {
        "rows": 3, "mean": 1.6, "sum_weights": 7.5}
    rendered = json.dumps(stats)
    assert secret_path not in rendered
    assert "provenance" not in rendered
    assert fx.SENTINEL_TEXT not in rendered


def test_count_tools_are_limited_to_cards_and_their_grounded_sources():
    held = session()
    held.frame["B4_q5"] = [20, 30, 41]
    held.by_card["age"]["mapping"]["sources"][0][
        "execution_variable"] = "B4_q5"
    # The allow-list is fixed when the session starts, as it is in production.
    held.measurement_variables.add("B4_q5")

    refused = held.crosstab("age", "free_note")
    assert "limited to a current card and its grounded sources" in refused
    accepted = json.loads(held.crosstab("age", "B4_q5"))
    assert accepted["receipt_id"] == "M1"
    assert accepted["both_nonmissing"] == 3
    assert accepted["different_rows"] == 1

    refused_universe = held.universe_check("B4_q5", "age >= 18")
    assert "limited to current card outputs" in refused_universe

    unrelated_condition = held.universe_check(
        "age", f'free_note == "{fx.SENTINEL_TEXT}"')
    assert "universe_check refused" in unrelated_condition
    assert "free_note" in unrelated_condition
    assert fx.SENTINEL_TEXT not in unrelated_condition
    accepted_universe = json.loads(
        held.universe_check("age", "marital == 1"))
    assert accepted_universe["receipt_id"] == "M2"
    assert accepted_universe["inside"]["rows"] == 1


def test_audit_submit_tool_uses_the_frozen_schema_and_questions_stay_english():
    tool = next(row for row in section_agent.AUDIT_TOOLS
                if row["name"] == "submit_audit")
    nested = tool["input_schema"]["properties"]["audit"]
    assert nested["title"] == "section_audit"
    assert nested["additionalProperties"] is False

    held = session()
    held.question_index["entries"][0]["text_orig"] = "ORIGINAL_LANGUAGE_TEXT"
    held.question_index["entries"][0]["options"][0]["label_orig"] = \
        "ORIGINAL_LANGUAGE_LABEL"
    read = held.read_question("B5_q1")
    assert "Did you work last week?" in read
    assert "ORIGINAL_LANGUAGE" not in read


def test_opening_is_deterministic_compact_and_has_no_operational_identity_or_paths():
    held = session()
    secret_path = "/Users/private-reviewer/Work/audit-source.dta"
    secret_actor = "PERSON_NAME_MUST_STAY_LOCAL"
    secret_question = "QUESTION_TEXT_RETRIEVED_ON_DEMAND"
    secret_manual = "GLD_PAGE_RETRIEVED_ON_DEMAND"
    held.cards[0]["provenance"] = {
        "facts": {}, "case_derived": "A",
        "attempts": [{"attempt": 1, "tool": "try_block",
                      "outcome": secret_path}],
        "spend": {"tokens": 999},
        "input_revision": {"path": secret_path},
    }
    held.cards[0]["review"].update(
        approved_by=secret_actor,
        history=[{"actor": secret_actor, "path": secret_path}])
    held.cards[0]["logic"]["stata_block"] += f'\nuse "{secret_path}", clear'
    held.candidates.update(
        input_revision={"path": secret_path},
        spend={"tokens": 5000},
        attempt={"actor": secret_actor})
    held.gate = {
        "state": "resolved",
        "candidate_receipts": {"weight": {"path": secret_path}},
        "findings": [{"variable": "weight", "reason": "not found"}],
        "decisions": [
            {"variable": "weight", "action": "confirm_missing",
             "actor": secret_actor, "note": secret_path},
            {"variable": "weight", "action": "waive",
             "actor": secret_actor, "note": "continue"},
        ],
    }
    held.question_index["entries"][0]["text"] = secret_question
    held.targets["age"]["text"] = secret_manual

    opening = held.opening()
    assert opening == held.opening()
    assert secret_path not in opening
    assert secret_actor not in opening
    assert secret_question not in opening
    assert secret_manual not in opening
    assert '"provenance"' not in opening
    assert '"spend"' not in opening
    packet = json.loads(opening)
    age = next(card for card in packet["cards"]
               if card["variable"] == "age")
    assert "[local path omitted]" in age["logic"]["stata_block"]
    assert "numbers" not in age
    assert age["counts_available_via"] == "variable_stats"
    assert packet["critical_gate"] == {
        "state": "resolved",
        "variables": {
            "weight": {"source_status": "missing", "resolution": "waived"},
            "lstatus": {"source_status": "found", "resolution": "not_needed"},
        },
    }
    assert secret_question in held.read_question("B5_q1")
    assert secret_manual in held.read_manual("age")


def test_audit_preflight_refuses_an_oversize_opening_before_loading_rows(
        monkeypatch, tmp_path):
    held = session()
    candidates = {
        "section": "demography",
        "entries": {card["variable"]: {} for card in held.cards},
    }
    paths = {"question_index": tmp_path / "question-index.json",
             "cards_dir": tmp_path / "cards"}
    monkeypatch.setattr(section_agent.execution_context, "default_paths",
                        lambda survey: paths)
    monkeypatch.setattr(section_agent, "_validate_current_candidate_inputs",
                        lambda *args: candidates)
    monkeypatch.setattr(section_agent, "validate_gate_for_current",
                        lambda *args: held.gate)
    monkeypatch.setattr(section_agent, "_load_index",
                        lambda path: (held.question_index, tmp_path / "q.pdf"))
    monkeypatch.setattr(section_agent, "load_targets",
                        lambda *args: list(held.targets.values()))
    monkeypatch.setattr(section_agent.revisions, "load_current",
                        lambda path: held.cards)
    monkeypatch.setattr(section_agent, "MAX_AUDIT_OPENING_CHARS", 10)

    def rows_must_not_load(*args, **kwargs):
        raise AssertionError("oversize audit reached row loading")

    monkeypatch.setattr(section_agent.execution_context, "load",
                        rows_must_not_load)
    with pytest.raises(ValueError, match="compact section audit packet.*safety limit"):
        section_agent._audit_inputs(tmp_path, "demography", tmp_path)


def test_success_configures_limits_and_persists_code_derived_checkers():
    held = session()
    runner = Completes(held)
    result = section_agent.run_audit_agent(held, runner)
    assert result["status"] == "succeeded"
    assert result["audit"] is not None
    reviews = {row["variable"]: row for row in result["audit"]["card_reviews"]}
    assert reviews["age"]["checker"]["verdict"] == "flag"
    assert reviews["marital"]["checker"]["verdict"] == "ok"
    assert runner.configured["max_requests"] == section_agent.AUDIT_MAX_REQUESTS
    assert runner.configured["should_stop"]() is True


def test_per_turn_tool_cap_fails_without_an_audit_payload():
    held = session()
    result = section_agent.run_audit_agent(held, TooManyTools(held))
    assert result["status"] == "failed"
    assert "tool calls per turn" in result["reason"]
    assert result["audit"] is None


def test_whole_audit_tool_cap_cannot_be_evaded_across_turns():
    held = session()
    result = section_agent.run_audit_agent(
        held, SpendsGlobalToolBudget(held), max_requests=10, max_turns=10)
    assert result["status"] == "failed"
    assert "audit tool-call budget" in result["reason"]
    assert result["audit"] is None
    assert result["spend"]["tool_calls"] == section_agent.MAX_AUDIT_TOOL_CALLS + 1


def test_request_cap_is_checked_before_another_audit_call():
    held = session()
    runner = NeverSubmits(held)
    result = section_agent.run_audit_agent(
        held, runner, max_requests=1, max_turns=5)
    assert result["status"] == "failed"
    assert "model request budget" in result["reason"]
    assert runner.requests == 1


def test_elapsed_time_and_transport_failure_fail_closed():
    now = [0.0]
    held = session(clock=lambda: now[0])

    class SpendsTime(NeverSubmits):
        def run_turn(self, text):
            super().run_turn(text)
            now[0] = 11.0

    runner = SpendsTime(held)
    timed = section_agent.run_audit_agent(
        held, runner, max_seconds=10.0, max_turns=5)
    assert timed["status"] == "failed"
    assert "time budget" in timed["reason"]
    assert runner.requests == 1

    held = session()
    failed = section_agent.run_audit_agent(held, Fails(held))
    assert failed["status"] == "failed"
    assert "audit gateway unavailable" in failed["reason"]
    assert failed["audit"] is None
