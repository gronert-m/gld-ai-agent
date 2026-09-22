"""The scripted fake adapter the question-index tests inject.

The pattern of dataset_classification's FakeAdapter: the fake answers
from a script, one outcome per call, counts its calls and keeps every
packet it was handed, so the tests can prove what was sent and that a
declined consent sends nothing. A scripted exception is raised instead
of returned, which is how the real adapter reports a transport failure
after its retries.
"""
from __future__ import annotations

import json


class FakeResult:
    """The shape of model_adapter.AdapterResult the step reads."""

    def __init__(self, obj, valid=True, errors=(), raw_text="",
                 repair_rounds=0):
        self.obj = obj
        self.valid = valid
        self.errors = tuple(errors)
        self.raw_text = raw_text or json.dumps(obj, default=str)
        self.repair_rounds = repair_rounds


class FakeAdapter:
    """Answers from a script. Counts the calls, keeps the packets."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.packets: list[dict] = []

    @property
    def calls(self) -> int:
        return len(self.packets)

    def classify(self, packet):
        self.packets.append(packet)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}
