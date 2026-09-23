"""Bounded candidate sessions fail closed and expose the complete inventory."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import section_agent  # noqa: E402
import section_fixtures as fx  # noqa: E402


def targets():
    return [{"variable": name, "file": f"VAR-{name}.md",
             "text": f"# {name}\nFixture definition"}
            for name in ("weight", "lstatus")]


def session(*, clock=lambda: 0.0, batch_size=1):
    inventory = section_agent.build_inventory(fx.InventoryContext(), fx.LEGEND)
    return section_agent.CandidateSession(
        section=fx.SECTION, targets=targets(), inventory=inventory,
        question_index=deepcopy(fx.QUESTION_INDEX),
        survey_context={"survey": fx.SURVEY, "datasets": fx.LEGEND},
        context=fx.InventoryContext(), clock=clock, batch_size=batch_size)


class _Runner:
    def __init__(self, held):
        self.session = held
        self.requests = 0
        self.configured = None
        self.openings = []

    def request_count(self):
        return self.requests

    def configure_limits(self, **kwargs):
        self.configured = kwargs


class Completes(_Runner):
    def run_turn(self, text):
        self.requests += 1
        self.openings.append(text)
        names = [target["variable"] for target in self.session.current_targets()]
        answer = fx.candidate_answer()
        answer["entries"] = {name: answer["entries"][name] for name in names}
        self.session.dispatch("submit_candidate_batch", {"answer": answer})


class TooManyTools(_Runner):
    def run_turn(self, text):
        self.requests += 1
        self.openings.append(text)
        for _ in range(section_agent.MAX_TOOL_CALLS_PER_TURN + 5):
            self.session.dispatch("read_gld_variable", {"variable": "weight"})


class NeverSubmits(_Runner):
    def run_turn(self, text):
        self.requests += 1
        self.openings.append(text)


class TransportFails(_Runner):
    def run_turn(self, text):
        self.requests += 1
        raise RuntimeError("gateway unavailable")


class CompletesOneThenFails(Completes):
    def run_turn(self, text):
        if self.requests:
            self.requests += 1
            raise RuntimeError("second batch failed")
        super().run_turn(text)


def test_opening_contains_every_metadata_row_and_no_raw_sentinel():
    held = session(batch_size=2)
    runner = Completes(held)
    result = section_agent.run_candidate_agent(held, runner)
    assert result["status"] == "succeeded"
    opening = runner.openings[0]
    for source in fx.SOURCE_INVENTORY:
        assert source["variable"] in opening
    assert "Form item ZX-41" in opening
    assert fx.SENTINEL_TEXT not in opening
    assert str(fx.SENTINEL_NUMBER) not in opening
    assert set(result["candidates"]["entries"]) == {"weight", "lstatus"}
    assert runner.configured["max_requests"] == section_agent.MAX_REQUESTS
    assert runner.configured["should_stop"]() is True


def test_tool_cap_ends_the_session_without_a_partial_candidate_result():
    held = session()
    result = section_agent.run_candidate_agent(held, TooManyTools(held))
    assert result["status"] == "failed"
    assert "tool calls per turn" in result["reason"]
    assert result["candidates"] is None
    assert result["spend"]["tool_calls"] == section_agent.MAX_TOOL_CALLS_PER_TURN + 1


def test_model_request_cap_is_checked_before_another_turn():
    held = session()
    runner = NeverSubmits(held)
    result = section_agent.run_candidate_agent(
        held, runner, max_requests=1, max_turns=5)
    assert result["status"] == "failed"
    assert "model request budget" in result["reason"]
    assert runner.requests == 1


def test_deadline_after_a_turn_prevents_a_second_model_request():
    now = [0.0]
    held = session(clock=lambda: now[0])

    class SpendsTime(NeverSubmits):
        def run_turn(self, text):
            super().run_turn(text)
            now[0] = 11.0

    runner = SpendsTime(held)
    result = section_agent.run_candidate_agent(
        held, runner, max_seconds=10.0, max_turns=5)
    assert result["status"] == "failed"
    assert "time budget" in result["reason"]
    assert runner.requests == 1


def test_transport_error_and_second_batch_failure_return_no_current_payload():
    held = session()
    failed = section_agent.run_candidate_agent(held, TransportFails(held))
    assert failed["status"] == "failed"
    assert "gateway unavailable" in failed["reason"]
    assert failed["candidates"] is None

    held = session()
    partial = section_agent.run_candidate_agent(held, CompletesOneThenFails(held))
    assert partial["status"] == "failed"
    assert "second batch failed" in partial["reason"]
    assert partial["candidates"] is None
