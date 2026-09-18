"""Fake chat runners for the key agent tests. No model, no network.

Each fake stands where ``readiness_chat.build_runner`` stands: it has
``run_turn(text)`` and ``request_count()``, and it drives the real tools
through the real session. So every test exercises the real allowed-column
rule, the real measurements and the real caps; only the thing that would
cost money is replaced.

``GreedySearch`` is the honest one. It grows a key one allowed column at
a time until the key is unique, exactly as the prompt asks a model to,
and it submits. It is how the tests prove the tools can FIND a key rather
than only refuse a bad one.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import key_columns  # noqa: E402


def _as_json(text: str):
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


class GreedySearch:
    """Grows a key one allowed column at a time, then submits.

    ``order`` may name the columns to try, per dataset, when a test wants
    a particular path. The default is the session's own candidate list,
    which is the frame's column order.
    """

    def __init__(self, session, *, order=None, per_turn=None,
                 submit_when_not_unique=True):
        self.session = session
        self.order = dict(order or {})
        self.per_turn = per_turn
        self.submit_when_not_unique = submit_when_not_unique
        self.requests = 0
        self.turns: list[str] = []

    def request_count(self) -> int:
        return self.requests

    def _call(self, name: str, args: dict) -> str:
        self.requests += 1
        return self.session.dispatch(name, args)

    def _level(self, dataset: str, key: list[str]) -> str:
        labels = dict(self.session.reader.columns(dataset))
        roles = [key_columns.decide(c, labels.get(c, "")).role for c in key]
        return key_columns.level_of(roles)

    def _solve(self, dataset: str) -> None:
        columns = self.order.get(dataset) or self.session.allowed_names(dataset)
        key: list[str] = []
        unique = False
        for column in columns:
            key.append(column)
            answer = _as_json(self._call("measure_key",
                                         {"dataset": dataset,
                                          "columns": list(key)}))
            if answer is None:
                # A refusal or a cap note. Nothing more can be measured.
                key.pop()
                break
            if answer.get("unique"):
                unique = True
                break
        if not key:
            return
        if not unique and not self.submit_when_not_unique:
            return
        self._call("submit_key", {"dataset": dataset, "columns": list(key),
                                  "level": self._level(dataset, key)})

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        open_now = list(self.session.open_datasets())
        if self.per_turn is not None:
            open_now = open_now[:self.per_turn]
        for dataset in open_now:
            self._solve(dataset)
        return "done"


class NeverStops:
    """Measures the same key over and over and never submits.

    The session's caps are the only thing that can end it, which is what
    the cap tests need.
    """

    def __init__(self, session, dataset: str, columns: list[str]):
        self.session = session
        self.dataset = dataset
        self.columns = list(columns)
        self.requests = 0
        self.answers: list[str] = []

    def request_count(self) -> int:
        return self.requests

    def run_turn(self, text: str) -> str:
        self.requests += 1
        for _ in range(10):
            self.requests += 1
            self.answers.append(self.session.dispatch(
                "measure_key", {"dataset": self.dataset,
                                "columns": self.columns}))
        return "still looking"


class SaysNothing:
    """Answers every turn without touching a tool."""

    def __init__(self):
        self.requests = 0
        self.turns: list[str] = []

    def request_count(self) -> int:
        return self.requests

    def run_turn(self, text: str) -> str:
        self.turns.append(text)
        self.requests += 1
        return "I have nothing to add."


class Boom:
    """The transport fails on the first turn."""

    def __init__(self, message: str = "the gateway said no"):
        self.message = message
        self.requests = 0

    def request_count(self) -> int:
        return self.requests

    def run_turn(self, text: str) -> str:
        raise RuntimeError(self.message)
