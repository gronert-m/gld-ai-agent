"""The adversarial checker: free tool answers, clean persisted outputs.

The boundary rule (2026-09-23): a tool answer may enumerate freely
because the deployment is sandboxed. Every persisted output, here the
saved audit artifact and the checker-stamped cards, passes through the
enumeration allow-list, so a raw value cannot persist by construction.
The sentinel tests prove both directions.
"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import repeat_guard  # noqa: E402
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
        self.answers = []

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


class ManyDifferentCallsThenSubmits(_Runner):
    """Normal thorough work past the old caps (8 calls per turn, 24 per
    session, 6 pages): 30 different calls over three turns, then the
    submission on the fourth turn."""

    def run_turn(self, text):
        self.requests += 1
        self.openings.append(text)
        turn = len(self.openings)
        if turn <= 3:
            for number in range(10):
                self.answers.append(self.session.dispatch(
                    "read_question", {"id": f"T{turn}_Q{number}"}))
            return
        self.answers.append(self.session.dispatch(
            "submit_audit", {"audit": fx.audit_answer()}))


class RepeatsOneCount(_Runner):
    """A stuck model: it asks for the same count again and again."""

    def run_turn(self, text):
        self.requests += 1
        for _ in range(5):
            self.answers.append(self.session.dispatch(
                "variable_stats", {"variable": "age"}))


class NeverSubmits(_Runner):
    def run_turn(self, text):
        self.requests += 1


class Fails(_Runner):
    def run_turn(self, text):
        self.requests += 1
        raise RuntimeError("audit gateway unavailable")


def test_opening_shape_and_the_tool_roster():
    held = session()
    opening = held.opening()
    packet = json.loads(opening)
    assert packet["questionnaire"]["entry_count"] == 3
    assert "entries" not in packet["questionnaire"]
    assert packet["gld_targets"] == {
        "variables": ["age", "marital"], "available_via": "read_manual"}
    table = held.crosstab("age", "marital")
    assert "both_nonmissing" in table and "agreement_share" in table
    assert "cells" not in table and "table" not in table
    assert "unknown tool" in held.dispatch(
        "benchmark_compare", {"variable": "age"})
    assert "benchmark_compare" not in {
        tool["name"] for tool in section_agent.AUDIT_TOOLS}


def test_planted_sentinels_never_persist_and_coded_counts_do():
    """The sentinel pattern of TestRawValueBoundary, on the audit's
    PERSISTED artifact: plant sentinel values, let the tools enumerate
    them freely, and prove the saved artifact withholds them while a
    coded categorical keeps its codes and counts."""
    held = session()
    # The model-facing tool may enumerate the sentinel: the free-text
    # card copy below is a card output over the wall.
    held.by_card["free_note"] = {
        "variable": "free_note", "section": "demography",
        "numbers": {"engine": {"n": 3, "missing": 0, "by_category": {
            fx.SENTINEL_TEXT: 1, "ordinary": 2}}},
        "mapping": {"sources": []},
    }
    held.measurement_variables.add("free_note")
    free = json.loads(held.variable_stats("free_note"))
    assert fx.SENTINEL_TEXT in json.dumps(free)
    coded = json.loads(held.variable_stats("marital"))
    assert coded["by_category"] == {"1": 1, "2": 2}
    del held.by_card["free_note"]

    answer = fx.audit_answer()
    artifact = section_agent.validate_audit_answer(
        answer, held.cards, tool_receipts=held.receipts,
        input_revision={}, question_index=held.question_index,
        targets=list(held.targets.values()))
    saved = fx.dump(artifact)
    # The persisted artifact withholds the free-text enumeration with
    # the count and the reason.
    assert fx.SENTINEL_TEXT not in saved
    assert "categories_withheld" in saved
    receipts = {row["id"]: row for row in artifact["tool_receipts"]}
    withheld = receipts["M1"]["result"]["categories_withheld"]
    assert withheld["distinct_values"] == 2
    assert "not integer codes" in withheld["reason"]
    # The positive direction: the coded categorical persists its codes
    # and counts.
    assert receipts["M2"]["result"]["by_category"] == {"1": 1, "2": 2}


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


def test_success_persists_code_derived_checkers_without_session_budgets():
    held = session()
    runner = Completes(held)
    result = section_agent.run_audit_agent(held, runner)
    assert result["status"] == "succeeded"
    assert result["audit"] is not None
    reviews = {row["variable"]: row for row in result["audit"]["card_reviews"]}
    assert reviews["age"]["checker"]["verdict"] == "flag"
    assert reviews["marital"]["checker"]["verdict"] == "ok"
    # The runner is configured only to stop after completion; there is
    # no request or time limit (the owner's decision, 2026-09-23).
    assert runner.configured == {"should_stop": held.finished}
    assert runner.configured["should_stop"]() is True


def test_the_audit_runs_past_the_old_turn_budget_until_it_submits():
    held = session()

    class CompletesOnTurnFifteen(_Runner):
        # One different read per turn, so the repeat guard never
        # counts the reads against each other.
        def run_turn(self, text):
            self.requests += 1
            self.openings.append(text)
            if len(self.openings) < 15:
                self.session.dispatch(
                    "read_question", {"id": f"B5_q{len(self.openings)}"})
                return
            self.session.dispatch("submit_audit", {"audit": fx.audit_answer()})

    result = section_agent.run_audit_agent(held, CompletesOnTurnFifteen(held))
    assert result["status"] == "succeeded", result
    assert result["spend"]["turns"] == 15


def test_thirty_different_calls_past_the_old_caps_then_submit_succeeds():
    held = session()
    runner = ManyDifferentCallsThenSubmits(held)
    result = section_agent.run_audit_agent(held, runner)
    assert result["status"] == "succeeded", result
    assert result["spend"]["tool_calls"] == 31
    assert result["spend"]["repeated_calls"] == 0
    for answer in runner.answers[:30]:
        assert "budget" not in answer and "cap" not in answer


def test_a_repeat_answers_from_the_kept_answer_and_measures_nothing_new():
    held = session()
    first = held.dispatch("variable_stats", {"variable": "age"})
    second = held.dispatch("variable_stats", {"variable": "age"})
    assert second == repeat_guard.REPEAT_SENTENCE + " " + first
    # The kept answer names the same receipt; no second receipt exists.
    assert len(held.receipts) == 1
    assert not held.finished()


def test_the_third_identical_call_ends_the_audit_with_the_reason():
    held = session()
    runner = RepeatsOneCount(held)
    result = section_agent.run_audit_agent(held, runner)
    reason = "the agent repeated the same call three times: variable_stats"
    assert result["status"] == "failed"
    assert result["reason"] == reason
    assert result["audit"] is None
    assert runner.answers[1].startswith(repeat_guard.REPEAT_SENTENCE)
    assert runner.answers[2] == reason
    assert len(held.receipts) == 1


def test_different_audit_calls_never_trip_the_guard():
    held = session()
    for number in range(30):
        held.dispatch("read_question", {"id": f"Q{number}"})
    for _ in range(2):
        held.dispatch("variable_stats", {"variable": "age"})
        held.dispatch("variable_stats", {"variable": "marital"})
        held.dispatch("crosstab", {"a": "age", "b": "marital"})
    assert held.failed_reason == ""
    assert not held.finished()
    assert len(held.receipts) == 3


def test_the_call_identity_is_canonical_json_of_the_arguments():
    held = session()
    first = held.dispatch("crosstab", {"a": "age", "b": "marital"})
    # The same arguments in another key order are the same call.
    same = held.dispatch("crosstab", {"b": "marital", "a": "age"})
    assert same == repeat_guard.REPEAT_SENTENCE + " " + first
    # Swapped values are different arguments, so a different call.
    swapped = held.dispatch("crosstab", {"a": "marital", "b": "age"})
    assert not swapped.startswith(repeat_guard.REPEAT_SENTENCE)
    assert len(held.receipts) == 2


def test_an_identical_refused_audit_reruns_then_ends_on_the_third():
    held = session()
    wrong = fx.audit_answer()
    wrong["card_reviews"] = wrong["card_reviews"][:1]
    first = held.dispatch("submit_audit", {"audit": wrong})
    second = held.dispatch("submit_audit", {"audit": wrong})
    assert first.startswith("audit refused")
    assert second == first
    assert not held.finished()
    third = held.dispatch("submit_audit", {"audit": wrong})
    reason = "the agent repeated the same call three times: submit_audit"
    assert third == reason
    assert held.failed_reason == reason


def test_the_audit_tools_and_prompt_promise_no_call_cap():
    for tool in section_agent.AUDIT_TOOLS:
        assert "cap" not in tool["description"]
        assert "at most" not in tool["description"]
    prompt = section_agent.AUDIT_PROMPT_PATH.read_text(encoding="utf-8")
    assert "hard total tool-call cap" not in prompt
    assert "The tools have no call cap." in prompt


def test_the_audit_consent_says_there_is_no_budget(monkeypatch, tmp_path):
    survey = tmp_path / fx.SURVEY
    survey.mkdir()
    monkeypatch.setattr(section_agent, "_audit_inputs",
                        lambda *_args, **_kwargs: {"cards": fx.audit_cards()})
    shown = []

    def decline(title, lines, run_flag, ask):
        shown.extend(lines)
        return False

    monkeypatch.setattr(section_agent, "_confirm", decline)
    result = section_agent.run_audit_step(
        survey, "demography", gld_schema=tmp_path / "schema")
    assert result["status"] == "declined"
    text = "\n".join(shown)
    assert "Budget: at most" not in text
    # CHANGED (2026-09-25): the billable box of the mock (section 18)
    # says the same rule in its own words, in at most three lines.
    assert ("It has no time limit. It ends when the model submits or "
            "fails.") in text
    assert "budget" not in text


def test_an_idle_agent_and_a_transport_failure_fail_closed():
    held = session()
    runner = NeverSubmits(held)
    result = section_agent.run_audit_agent(held, runner)
    assert result["status"] == "failed"
    assert "stopped calling tools" in result["reason"]
    assert runner.requests == section_agent.MAX_IDLE_TURNS

    held = session()
    failed = section_agent.run_audit_agent(held, Fails(held))
    assert failed["status"] == "failed"
    assert "audit gateway unavailable" in failed["reason"]
    assert failed["audit"] is None
