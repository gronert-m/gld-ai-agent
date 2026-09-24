"""The repeat guard: the stuck-agent rule of the harmonization sessions.

The owner ruled on 2026-09-23 that a session has no budget. A count cap
that normal work reaches is a budget, so the section agent and the
variable agent keep no request, turn, time, per-turn or per-tool cap.
Two rules end a stuck session. Two turns in a row with no tool call end
it (``MAX_IDLE_TURNS`` in each agent). The repeat guard in this module
ends a session that asks the same thing again and again.

The guard remembers each tool call as the tool name and the canonical
JSON of its arguments. It counts only the same call:

* The first call runs, and the guard keeps its answer.
* The same call a second time costs nothing new. The guard answers
  with the kept answer after the sentence ``REPEAT_SENTENCE``.
* The same call a third time ends the session with the reason
  "the agent repeated the same call three times: <name>".

A submit tool never gets a kept answer, because a resubmission after a
fault is legitimate work. A byte-identical resubmission of an answer
that code already refused counts toward the guard, so the third
identical refused submission ends the session. An accepted submission
clears its count. Different calls never count against each other.

A session whose tool answer depends on session state passes that state
to ``check``. The state is part of the call's identity, so the same
arguments against a changed state are a different call.

A kept answer comes back as text. A page answer that attached PDF
pages the first time does not attach them again, because the pages are
already in the conversation.
"""
from __future__ import annotations

import json
from typing import Any, Iterable, NamedTuple

REPEAT_SENTENCE = "You asked this before; the answer is the same."
REPEAT_LIMIT = 3


def call_key(name: str, args: Any, state: Any = None) -> str:
    """The identity of one call: the tool name, the canonical JSON of
    its arguments, and the session state its answer depends on."""
    identity: dict[str, Any] = {"tool": str(name),
                                "arguments": {} if args is None else args}
    if state is not None:
        identity["state"] = state
    return json.dumps(identity, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str)


def repeat_reason(name: str) -> str:
    """The measured reason that ends a session on the third repeat."""
    return f"the agent repeated the same call three times: {name}"


class Check(NamedTuple):
    """What the guard says about one call before it runs.

    ``stop`` is the reason that ends the session, else empty.
    ``cached`` is the answer to return without running the tool, else
    None. With both empty, the tool runs and the session gives its
    answer to ``remember``."""

    key: str
    name: str
    cached: str | None
    stop: str


class RepeatGuard:
    """One session's memory of its calls."""

    def __init__(self, submit_tools: Iterable[str]) -> None:
        self.submit_tools = frozenset(str(name) for name in submit_tools)
        self._counts: dict[str, int] = {}
        self._answers: dict[str, str] = {}
        self.repeats = 0

    def check(self, name: str, args: Any, *, state: Any = None) -> Check:
        """Count one call and say whether it runs, answers from the
        kept answer, or ends the session."""
        key = call_key(name, args, state)
        count = self._counts.get(key, 0)
        if count == 0:
            return Check(key, str(name), None, "")
        count += 1
        self._counts[key] = count
        self.repeats += 1
        if count >= REPEAT_LIMIT:
            return Check(key, str(name), None, repeat_reason(str(name)))
        if name in self.submit_tools:
            return Check(key, str(name), None, "")
        return Check(key, str(name),
                     REPEAT_SENTENCE + " " + self._answers[key], "")

    def remember(self, check: Check, answer: Any, *,
                 refused: bool = False) -> None:
        """Keep the answer of a call that ran.

        For a submit tool, ``refused`` says whether code refused the
        answer. A refused submission starts or keeps its count, and an
        accepted one clears it."""
        if check.name in self.submit_tools:
            if refused:
                self._counts[check.key] = max(
                    self._counts.get(check.key, 0), 1)
            else:
                self._counts.pop(check.key, None)
            return
        if check.key not in self._answers:
            self._answers[check.key] = str(answer)
            self._counts[check.key] = 1
