"""Immutable variable attempts plus an explicit current-result pointer.

Starting or failing a retry retires the prior result immediately. Earlier cards,
including approved cards, remain in history; their presence never means that the
latest attempt succeeded. No approval is invented by this storage layer.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import uuid


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _name(variable: str) -> str:
    if not isinstance(variable, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,31}", variable):
        raise ValueError("revision variable must be a Stata variable name")
    return variable


def _paths(cards_dir, variable):
    cards = Path(cards_dir)
    return cards / (_name(variable) + ".json"), cards.parent / "revisions" / variable


def _write(path: Path, value) -> None:
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("revision paths must not be symlinks")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".revision-", delete=False) as stream:
            temp = Path(stream.name)
            json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def _read(path):
    if path.is_symlink():
        raise ValueError("revision files must not be symlinks")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("revision file must contain an object")
    return value


def current_status(cards_dir, variable) -> dict | None:
    _, root = _paths(cards_dir, variable)
    return _read(root / "current.json") if (root / "current.json").exists() else None


def _archive_existing(card_path: Path, root: Path) -> None:
    if not card_path.exists():
        return
    card = _read(card_path)
    digest = fingerprint(card)
    path = root / ("preserved-" + digest) / "card.json"
    if not path.exists():
        _write(path, card)


def begin(cards_dir, variable: str, input_revision=None) -> dict:
    card_path, root = _paths(cards_dir, variable)
    _archive_existing(card_path, root)
    attempt = {"variable": variable, "attempt_id": uuid.uuid4().hex,
               "status": "running", "started_at": datetime.now(timezone.utc).isoformat(),
               "input_revision": deepcopy(input_revision), "card_sha256": None}
    _write(root / attempt["attempt_id"] / "attempt.json", attempt)
    _write(root / "current.json", attempt)
    return deepcopy(attempt)


def _finish(cards_dir, attempt, result, status):
    variable = _name(attempt["variable"])
    card_path, root = _paths(cards_dir, variable)
    current = current_status(cards_dir, variable)
    if not current or current.get("attempt_id") != attempt.get("attempt_id") or current.get("status") != "running":
        raise ValueError("this variable attempt was superseded or already completed")
    if result.get("variable") != variable:
        raise ValueError("attempt result names a different variable")
    record = {**current, "status": status, "finished_at": datetime.now(timezone.utc).isoformat(),
              "card_sha256": fingerprint(result)}
    archived = root / current["attempt_id"] / "card.json"
    _write(archived, result)
    _write(root / current["attempt_id"] / "attempt.json", record)
    if status == "succeeded":
        _write(card_path, result)
    else:
        _write(Path(cards_dir).parent / "failed" / (variable + ".json"), result)
    # The pointer is published last. A crash leaves the attempt non-current.
    _write(root / "current.json", record)
    return card_path if status == "succeeded" else archived


def succeed(cards_dir, attempt: dict, card: dict) -> Path:
    return _finish(cards_dir, attempt, card, "succeeded")


def fail(cards_dir, attempt: dict, failure: dict) -> Path:
    return _finish(cards_dir, attempt, failure, "failed")


def load_current(cards_dir) -> list[dict]:
    cards = Path(cards_dir)
    result = []
    for path in sorted(cards.glob("*.json")):
        variable = _name(path.stem)
        current = current_status(cards, variable)
        if current and current.get("status") != "succeeded":
            continue
        card = _read(path)
        if card.get("variable") != variable:
            raise ValueError("card filename and variable identity disagree")
        if current:
            if fingerprint(card) != current.get("card_sha256"):
                raise ValueError(f"the current card for {variable} changed outside its revision")
        else:
            # Old releases kept failure beside an otherwise-current card. Such
            # a later failure must not be silently imported as a success.
            failure = cards.parent / "failed" / path.name
            if failure.exists() and failure.stat().st_mtime_ns >= path.stat().st_mtime_ns:
                continue
        result.append(card)
    return result


def stale_upstreams(card: dict, cards_dir) -> list[str]:
    """The upstream variables whose current card no longer matches
    the receipt on ``card``.

    The card's ``upstream`` member is the upstream receipt: one
    revision hash per upstream variable the coding session used. A
    variable is stale when its current card hash differs, when its
    card is gone, or when a newer attempt retired it. A card without
    the member answers an empty list.
    """
    recorded = card.get("upstream") or {}
    stale = []
    for variable in sorted(recorded):
        path, _ = _paths(cards_dir, variable)
        current = current_status(cards_dir, variable)
        if not path.exists() or (current and current.get("status") != "succeeded"):
            stale.append(variable)
            continue
        if fingerprint(_read(path)) != recorded[variable]:
            stale.append(variable)
    return stale


# The members a review/fidelity update may change on a current card:
# the checker verdict, the review state, the benchmark block with its
# code-written status, and the numbers the Stata fidelity run stamps.
# Everything else needs an explicit new attempt.
MUTABLE_MEMBERS = ("checker", "review", "benchmark", "benchmark_status")
MUTABLE_NUMBERS = ("stata_agrees", "stata_diffs")

# The card members the coding itself determines. The benchmark
# dependency map fingerprints these, so a review stamp or a benchmark
# refresh on an upstream card never counts as a coding change.
CODING_MEMBERS = ("variable", "case", "transforms", "mapping", "logic")


def coding_fingerprint(card: dict) -> str:
    """The fingerprint of the card's coding members only."""
    return fingerprint({key: card.get(key) for key in CODING_MEMBERS})


def _immutable_view(card: dict) -> dict:
    held = {key: value for key, value in card.items()
            if key not in MUTABLE_MEMBERS}
    numbers = held.get("numbers")
    if isinstance(numbers, dict):
        held["numbers"] = {key: value for key, value in numbers.items()
                          if key not in MUTABLE_NUMBERS}
    return held


def save_current(card: dict, cards_dir) -> Path:
    """Save a review/fidelity update, preserving its prior card as history.

    The update may change only the allow-listed mutable members:
    ``checker``, ``review``, ``benchmark``, ``benchmark_status`` and
    the numbers the Stata run stamps (``stata_agrees`` and
    ``stata_diffs``). The benchmark
    block is code-derived from the cache and the engine, never agent
    content, so attaching it is a review-time update. Any other
    change, a coding block, a mapping or an engine number, needs an
    explicit new attempt. Fidelity cannot revive a card while a newer retry is
    running or after that retry failed.
    """
    variable = _name(card.get("variable"))
    existing = current_status(cards_dir, variable)
    path, _ = _paths(cards_dir, variable)
    if existing:
        if existing.get("status") != "succeeded":
            raise ValueError("cannot update a retired card; start an explicit new variable attempt")
        previous = _read(path)
        if fingerprint(previous) != existing.get("card_sha256"):
            raise ValueError("the previous card was modified outside its revision")
        if _immutable_view(previous) != _immutable_view(card):
            raise ValueError("a review update may change only checker, review "
                             "and the Stata fidelity stamps; any other change "
                             "requires an explicit new attempt")
    return succeed(cards_dir, begin(cards_dir, variable,
                    existing.get("input_revision") if existing else None), card)
