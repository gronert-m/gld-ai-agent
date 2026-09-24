"""A retry cannot leave an earlier approval current, even after a crash."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import revisions


def card(state="approved", block="gen coded = raw"):
    return {"variable": "coded", "logic": {"stata_block": block}, "review": {"state": state}}


def test_failed_retry_preserves_approval_but_retires_current(tmp_path):
    cards = tmp_path / "cards"
    first = revisions.begin(cards, "coded", {"sha": "old"})
    revisions.succeed(cards, first, card())
    second = revisions.begin(cards, "coded", {"sha": "new"})
    assert revisions.load_current(cards) == []
    revisions.fail(cards, second, card("agent_failed"))
    assert revisions.load_current(cards) == []
    assert revisions.current_status(cards, "coded")["status"] == "failed"
    previous = json.loads((tmp_path / "revisions/coded" / first["attempt_id"] / "card.json").read_text())
    assert previous["review"]["state"] == "approved"
    with pytest.raises(ValueError, match="retired"):
        revisions.save_current(card(), cards)


def test_older_attempt_cannot_publish_over_newer_attempt(tmp_path):
    first = revisions.begin(tmp_path / "cards", "coded")
    second = revisions.begin(tmp_path / "cards", "coded")
    with pytest.raises(ValueError, match="superseded"):
        revisions.succeed(tmp_path / "cards", first, card())
    revisions.succeed(tmp_path / "cards", second, card("pending_review"))
    assert revisions.load_current(tmp_path / "cards")[0]["review"]["state"] == "pending_review"


def test_review_update_has_history_and_tampering_refuses(tmp_path):
    cards = tmp_path / "cards"
    attempt = revisions.begin(cards, "coded", {"assembly": "same"})
    revisions.succeed(cards, attempt, card("pending_review"))
    revisions.save_current(card(), cards)
    assert revisions.load_current(cards) == [card()]
    assert revisions.current_status(cards, "coded")["input_revision"] == {"assembly": "same"}
    with pytest.raises(ValueError, match="checker, review"):
        revisions.save_current(card(block="gen coded = 9"), cards)
    (cards / "coded.json").write_text(json.dumps(card(block="gen coded = 9")))
    with pytest.raises(ValueError, match="outside its revision"):
        revisions.load_current(cards)


def test_review_update_may_change_only_the_documented_members(tmp_path):
    cards = tmp_path / "cards"
    held = card("pending_review")
    held["checker"] = {"verdict": "not_run", "flags": []}
    held["numbers"] = {"engine": {"n": 3, "missing": 0, "by_category": {}},
                       "stata_agrees": None, "prior_year": None,
                       "benchmark": None}
    attempt = revisions.begin(cards, "coded", {"assembly": "same"})
    revisions.succeed(cards, attempt, held)

    # The allow-listed members change: checker, review and the Stata
    # fidelity stamps.
    stamped = deepcopy(held)
    stamped["checker"] = {"verdict": "ok", "flags": []}
    stamped["review"] = {"state": "approved"}
    stamped["numbers"]["stata_agrees"] = True
    revisions.save_current(stamped, cards)
    assert revisions.load_current(cards) == [stamped]

    # A numbers.engine mutation refuses: the engine numbers are not a
    # review member.
    mutated = deepcopy(stamped)
    mutated["numbers"]["engine"]["n"] = 999
    with pytest.raises(ValueError, match="checker, review"):
        revisions.save_current(mutated, cards)


def test_legacy_later_failure_does_not_reactivate_old_card(tmp_path):
    cards = tmp_path / "cards"
    failed = tmp_path / "failed"
    cards.mkdir(); failed.mkdir()
    (cards / "coded.json").write_text(json.dumps(card()))
    (failed / "coded.json").write_text(json.dumps(card("agent_failed")))
    os.utime(cards / "coded.json", (10, 10))
    os.utime(failed / "coded.json", (20, 20))
    assert revisions.load_current(cards) == []
    attempt = revisions.begin(cards, "coded")
    revisions.succeed(cards, attempt, card("pending_review"))
    assert revisions.load_current(cards) == [card("pending_review")]



def test_a_benchmark_attach_saves_and_a_logic_edit_refuses(tmp_path):
    """Attaching the code-derived benchmark block is a review update;
    a logic edit still needs a new attempt."""
    attempt = revisions.begin(tmp_path, "lstatus")
    card = {"variable": "lstatus", "logic": {"stata_block": "x"},
            "review": {"state": "pending_review", "history": [],
                       "approved_by": None, "approved_at": None}}
    revisions.succeed(tmp_path, attempt, card)
    with_bench = dict(card)
    with_bench["benchmark"] = {"rows": [], "band": 1.5}
    revisions.save_current(with_bench, tmp_path)
    edited = dict(with_bench)
    edited["logic"] = {"stata_block": "y"}
    with pytest.raises(ValueError):
        revisions.save_current(edited, tmp_path)


def test_stale_upstreams_names_the_changed_and_the_retired_upstream(tmp_path):
    lstatus = {"variable": "lstatus", "logic": {"stata_block": "gen lstatus = 1"},
               "review": {"state": "pending_review"}}
    revisions.succeed(tmp_path, revisions.begin(tmp_path, "lstatus"), lstatus)
    age = {"variable": "age", "logic": {"stata_block": "gen age = 1"},
           "review": {"state": "pending_review"}}
    revisions.succeed(tmp_path, revisions.begin(tmp_path, "age"), age)
    empstat = {"variable": "empstat",
               "logic": {"stata_block": "replace empstat = 1 if lstatus == 1"},
               "review": {"state": "pending_review"},
               "upstream": {"lstatus": revisions.fingerprint(lstatus),
                            "age": revisions.fingerprint(age)}}
    revisions.succeed(tmp_path, revisions.begin(tmp_path, "empstat"), empstat)
    assert revisions.stale_upstreams(empstat, tmp_path) == []
    # A card without the member answers an empty list.
    assert revisions.stale_upstreams(lstatus, tmp_path) == []
    changed = dict(lstatus)
    changed["logic"] = {"stata_block": "gen lstatus = 2"}
    revisions.succeed(tmp_path, revisions.begin(tmp_path, "lstatus"), changed)
    assert revisions.stale_upstreams(empstat, tmp_path) == ["lstatus"]
    # A running retry retires age, so age is stale too.
    revisions.begin(tmp_path, "age")
    assert revisions.stale_upstreams(empstat, tmp_path) == ["age", "lstatus"]
