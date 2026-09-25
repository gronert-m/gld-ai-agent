"""The Step 6 checker audits current cards without becoming a code editor."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import revisions  # noqa: E402
import card_fixtures  # noqa: E402
import section_agent  # noqa: E402
import section_fixtures as fx  # noqa: E402


def validate(answer=None, cards=None, receipts=()):
    return section_agent.validate_audit_answer(
        deepcopy(answer if answer is not None else fx.audit_answer()),
        cards=deepcopy(cards if cards is not None else fx.audit_cards()),
        tool_receipts=deepcopy(list(receipts)),
        input_revision={"input_revision": "fixture-audit-input"},
    )


def without_checker(card):
    value = deepcopy(card)
    value.pop("checker", None)
    return value


def test_audit_covers_each_current_card_once_and_code_derives_verdicts():
    found = validate()
    assert found["status"] == "complete"
    reviews = {row["variable"]: row for row in found["card_reviews"]}
    assert set(reviews) == {"age", "marital"}
    assert reviews["age"]["checker"]["verdict"] == "flag"
    assert reviews["marital"]["checker"] == {"verdict": "ok", "flags": []}
    assert found["ranking"] == [{"variable": "age", "priority": "yellow",
                                  "why": "Its universe is not fully documented."}]


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda a: a["card_reviews"].pop(), "marital|every|missing|exact"),
        (lambda a: a["card_reviews"].append(deepcopy(a["card_reviews"][0])),
         "age|duplicate|once"),
        (lambda a: a["card_reviews"][0].update(variable="foreign"),
         "foreign|current|card"),
        (lambda a: a["card_reviews"][0].update(verdict="ok"),
         "additional|verdict"),
        (lambda a: a["ranking"].append(
            {"variable": "marital", "priority": "red", "why": "invented"}),
         "marital|unflagged|ranking"),
    ],
)
def test_missing_duplicate_foreign_or_model_authored_verdicts_are_refused(mutate, message):
    answer = fx.audit_answer()
    mutate(answer)
    with pytest.raises(ValueError, match=message):
        validate(answer)


def test_fabricated_measurement_or_number_is_refused_without_a_receipt():
    answer = fx.audit_answer()
    flag = answer["card_reviews"][0]["flags"][0]
    flag.update(basis="measured", text="The disagreement rate is 37 percent.",
                receipt_ids=["made-up-receipt"],
                evidence=[{"source": "measurement", "id": "made-up-receipt",
                           "quote": "37 percent"}])
    with pytest.raises(ValueError, match="receipt|measurement"):
        validate(answer)


def test_measurement_receipt_must_belong_to_the_reviewed_card():
    answer = fx.audit_answer()
    flag = answer["card_reviews"][0]["flags"][0]
    flag.update(
        basis="measured", text="The measured count is 37.",
        receipt_ids=["M1"],
        evidence=[{"source": "measurement", "id": "M1", "quote": "37"}],
    )
    receipt = {"id": "M1", "tool": "variable_stats",
               "arguments": {"variable": "marital"},
               "result": {"n": 37}}
    with pytest.raises(ValueError, match="different card variable"):
        validate(answer, receipts=[receipt])


def test_b1_crosstab_can_compare_a_card_with_its_grounded_source():
    cards = fx.audit_cards()
    cards[0]["mapping"]["sources"][0]["execution_variable"] = "raw_age"
    answer = fx.audit_answer()
    flag = answer["card_reviews"][0]["flags"][0]
    flag.update(
        basis="measured", text="The comparison has 37 differing rows.",
        receipt_ids=["M1"],
        evidence=[{"source": "measurement", "id": "M1", "quote": "37"}],
    )
    receipt = {"id": "M1", "tool": "crosstab",
               "arguments": {"a": "age", "b": "raw_age"},
               "result": {"different_rows": 37}}
    found = validate(answer, cards=cards, receipts=[receipt])
    assert found["card_reviews"][0]["flags"][0]["receipt_ids"] == ["M1"]


def test_fidelity_disagreement_cannot_be_overridden_by_a_model_saying_no_flags():
    cards = fx.audit_cards()
    cards[1]["numbers"]["stata_agrees"] = False
    cards[1]["numbers"]["stata_diffs"] = [
        {"statistic": "missing", "engine": 10, "stata": 11}]
    answer = fx.audit_answer()
    answer["card_reviews"][1] = {"variable": "marital", "flags": [], "note": ""}
    found = validate(answer, cards)
    review = next(row for row in found["card_reviews"]
                  if row["variable"] == "marital")
    assert review["checker"]["verdict"] == "flag"
    assert any(flag["kind"] == "fidelity"
               for flag in review["checker"]["flags"])


def test_missing_fidelity_result_is_visible_instead_of_becoming_ok():
    cards = fx.audit_cards()
    cards[1]["numbers"]["stata_agrees"] = None
    found = validate(cards=cards)
    review = next(row for row in found["card_reviews"]
                  if row["variable"] == "marital")
    assert review["checker"]["verdict"] == "flag"
    assert any(flag["kind"] == "fidelity"
               for flag in review["checker"]["flags"])
    assert any(row["variable"] == "marital"
               for row in found["ranking"])


def test_contract_source_judgment_is_a_mandatory_checker_flag():
    cards = fx.audit_cards()
    cards[1]["contract_validation"] = {
        "status": "review_required",
        "checks": [{"check": "source_precedence",
                    "status": "review_required",
                    "message": ("the agent says exact_age_years is "
                                "unavailable")}]}
    found = validate(cards=cards)
    review = next(row for row in found["card_reviews"]
                  if row["variable"] == "marital")
    self_flags = review["checker"]["flags"]
    assert review["checker"]["verdict"] == "flag"
    assert any(flag["kind"] == "source"
               and "Contract review" in flag["text"]
               for flag in self_flags)


def test_a_legacy_card_without_a_contract_receipt_is_flagged():
    cards = fx.audit_cards()
    del cards[0]["contract_validation"]
    found = validate(cards=cards)
    review = next(row for row in found["card_reviews"]
                  if row["variable"] == "age")
    assert review["checker"]["verdict"] == "flag"
    assert any("no compiled-contract" in flag["text"]
               for flag in review["checker"]["flags"])


def test_apply_audit_changes_only_checker_and_preserves_agent_warnings(tmp_path):
    cards_dir = tmp_path / "cards"
    originals = fx.write_current_cards(cards_dir)
    answer = validate(cards=originals)
    updated = section_agent.apply_audit(cards_dir, answer)
    by_name = {card["variable"]: card for card in updated}
    old = {card["variable"]: card for card in originals}
    assert by_name["age"]["checker"]["verdict"] == "flag"
    assert by_name["marital"]["checker"]["verdict"] == "ok"
    assert by_name["age"]["agent_flags"] == old["age"]["agent_flags"]
    for variable in old:
        assert without_checker(by_name[variable]) == without_checker(old[variable])
    assert {card["variable"] for card in revisions.load_current(cards_dir)} == {
        "age", "marital"}
    history = cards_dir.parent / "revisions" / "age"
    assert len(list(history.rglob("card.json"))) >= 2


def test_apply_audit_ignores_current_cards_from_other_sections(tmp_path):
    cards_dir = tmp_path / "cards"
    originals = fx.write_current_cards(cards_dir)
    other = card_fixtures.occup_card()
    attempt = revisions.begin(cards_dir, other["variable"],
                              {"input_revision": "other-section"})
    revisions.succeed(cards_dir, attempt, other)

    updated = section_agent.apply_audit(
        cards_dir, validate(cards=originals))

    assert {card["variable"] for card in updated} == {"age", "marital"}
    current = {card["variable"]: card
               for card in revisions.load_current(cards_dir)}
    assert current["occup_isco"] == other


def test_a_newer_running_attempt_retires_the_card_before_audit_can_apply(tmp_path):
    cards_dir = tmp_path / "cards"
    originals = fx.write_current_cards(cards_dir)
    answer = validate(cards=originals)
    revisions.begin(cards_dir, "age", {"input_revision": "new-input"})
    with pytest.raises(ValueError, match="current|retired|running|missing"):
        section_agent.apply_audit(cards_dir, answer)
    current = {card["variable"]: card for card in revisions.load_current(cards_dir)}
    assert current["marital"]["checker"]["verdict"] == "not_run"
    assert "age" not in current


def test_invalid_second_review_cannot_partially_stamp_the_first_card(tmp_path):
    cards_dir = tmp_path / "cards"
    originals = fx.write_current_cards(cards_dir)
    answer = fx.audit_answer()
    answer["card_reviews"][1]["variable"] = "not_a_card"
    with pytest.raises(ValueError):
        validated = validate(answer, originals)
        section_agent.apply_audit(cards_dir, validated)
    current = {card["variable"]: card for card in revisions.load_current(cards_dir)}
    assert current["age"]["checker"]["verdict"] == "not_run"
    assert current["marital"]["checker"]["verdict"] == "not_run"


def test_second_card_write_failure_rolls_back_the_first_checker_stamp(
        tmp_path, monkeypatch):
    cards_dir = tmp_path / "cards"
    originals = fx.write_current_cards(cards_dir)
    answer = validate(cards=originals)
    save = revisions.save_current
    calls = []

    def fail_second(card, folder):
        calls.append(card["variable"])
        if card["variable"] == "marital":
            raise RuntimeError("simulated second write failure")
        return save(card, folder)

    monkeypatch.setattr(revisions, "save_current", fail_second)
    with pytest.raises(RuntimeError, match="second write failure"):
        section_agent.apply_audit(cards_dir, answer)

    current = {card["variable"]: card
               for card in revisions.load_current(cards_dir)}
    assert calls == ["age", "marital"]
    assert current == {card["variable"]: card for card in originals}


def test_no_respondent_value_enters_the_audit_artifact():
    found = validate()
    serialized = fx.dump(found)
    assert fx.SENTINEL_TEXT not in serialized
    assert str(fx.SENTINEL_NUMBER) not in serialized
