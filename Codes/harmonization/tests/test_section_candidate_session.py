"""Candidate sessions run until submission and expose the complete inventory.

The owner removed the session budgets (2026-09-23): no request, turn
or time cap and no batch split. A session ends when the model submits
the complete target packet, when the transport fails, or when the
agent stops calling tools.
"""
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


def session(*, clock=lambda: 0.0):
    inventory = section_agent.build_inventory(fx.InventoryContext(), fx.LEGEND)
    return section_agent.CandidateSession(
        section=fx.SECTION, targets=targets(), inventory=inventory,
        question_index=deepcopy(fx.QUESTION_INDEX),
        survey_context={"survey": fx.SURVEY, "datasets": fx.LEGEND},
        context=fx.InventoryContext(), clock=clock)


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


class CompletesOnTurnTen(Completes):
    """Slow but honest: reads pages for nine turns, submits on the tenth."""

    def run_turn(self, text):
        self.requests += 1
        self.openings.append(text)
        if len(self.openings) < 10:
            self.session.dispatch("read_gld_variable", {"variable": "weight"})
            return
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


def test_opening_contains_every_metadata_row_and_the_whole_target_packet():
    held = session()
    runner = Completes(held)
    result = section_agent.run_candidate_agent(held, runner)
    assert result["status"] == "succeeded"
    opening = runner.openings[0]
    for source in fx.SOURCE_INVENTORY:
        assert source["variable"] in opening
    assert "Form item ZX-41" in opening
    # Every target of the section is in the one packet; there is no
    # batch split.
    assert '"weight"' in opening and '"lstatus"' in opening
    assert set(result["candidates"]["entries"]) == {"weight", "lstatus"}
    # The runner is configured only to stop after completion; there is
    # no request or time limit.
    assert runner.configured == {"should_stop": held.finished}
    assert runner.configured["should_stop"]() is True


def test_the_session_has_no_turn_or_request_budget():
    held = session()
    runner = CompletesOnTurnTen(held)
    result = section_agent.run_candidate_agent(held, runner)
    assert result["status"] == "succeeded", result
    assert len(runner.openings) == 10
    assert set(result["candidates"]["entries"]) == {"weight", "lstatus"}


def test_tool_cap_ends_the_session_without_a_partial_candidate_result():
    held = session()
    result = section_agent.run_candidate_agent(held, TooManyTools(held))
    assert result["status"] == "failed"
    assert "tool calls per turn" in result["reason"]
    assert result["candidates"] is None
    assert result["spend"]["tool_calls"] == section_agent.MAX_TOOL_CALLS_PER_TURN + 1


def test_an_agent_that_stops_calling_tools_fails_without_a_payload():
    held = session()
    runner = NeverSubmits(held)
    result = section_agent.run_candidate_agent(held, runner)
    assert result["status"] == "failed"
    assert "stopped calling tools" in result["reason"]
    assert result["candidates"] is None
    assert runner.requests == section_agent.MAX_IDLE_TURNS


def test_transport_error_returns_no_current_payload():
    held = session()
    failed = section_agent.run_candidate_agent(held, TransportFails(held))
    assert failed["status"] == "failed"
    assert "gateway unavailable" in failed["reason"]
    assert failed["candidates"] is None
