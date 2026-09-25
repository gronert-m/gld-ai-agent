"""Candidate sessions run until submission and expose the complete inventory.

The owner removed the session budgets (2026-09-23): no request, turn
or time cap, no per-turn or per-tool call cap, and no batch split. A
session ends when the model submits the complete target packet, when
the transport fails, when the agent stops calling tools, or when the
repeat guard sees the same call a third time.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import repeat_guard  # noqa: E402
import section_agent  # noqa: E402
import section_fixtures as fx  # noqa: E402


def targets():
    return [{"variable": name, "file": f"VAR-{name}.md",
             "text": f"# {name}\nFixture definition"}
            for name in ("weight", "lstatus")]


def session(*, clock=lambda: 0.0, held_targets=None):
    inventory = section_agent.build_inventory(fx.InventoryContext(), fx.LEGEND)
    return section_agent.CandidateSession(
        section=fx.SECTION, targets=held_targets or targets(),
        inventory=inventory,
        question_index=deepcopy(fx.QUESTION_INDEX),
        survey_context={"survey": fx.SURVEY, "datasets": fx.LEGEND},
        context=fx.InventoryContext(), clock=clock)


class _Runner:
    def __init__(self, held):
        self.session = held
        self.requests = 0
        self.configured = None
        self.openings = []
        self.answers = []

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
    """Slow but honest: one different read for nine turns, then the
    submission on the tenth. Each read names a different variable, so
    the repeat guard never counts them against each other."""

    def run_turn(self, text):
        self.requests += 1
        self.openings.append(text)
        if len(self.openings) < 10:
            self.session.dispatch(
                "read_gld_variable",
                {"variable": f"probe{len(self.openings)}"})
            return
        names = [target["variable"] for target in self.session.current_targets()]
        answer = fx.candidate_answer()
        answer["entries"] = {name: answer["entries"][name] for name in names}
        self.session.dispatch("submit_candidate_batch", {"answer": answer})


def many_targets(count: int = 30) -> list[dict]:
    """weight, lstatus and invented targets up to ``count``. The THA
    SUR section that failed on 2026-09-25 had 23 targets."""
    names = ["weight", "lstatus"] + [f"sur_target{number:02d}"
                                     for number in range(1, count - 1)]
    return [{"variable": name, "file": f"VAR-{name}.md",
             "text": f"# {name}\nFixture definition of {name}"}
            for name in names]


def not_found_entry(name: str) -> dict:
    return {"provided": None, "components": [], "not_found": True,
            "reason": f"No fixture source measures {name}.",
            "rejected": [], "sure": False, "flags": []}


class ReadsEveryTargetThenSubmits(_Runner):
    """The THA fault reproduced: in one turn the model reads every GLD
    target page, one different call per target, and then submits."""

    def run_turn(self, text):
        self.requests += 1
        self.openings.append(text)
        for target in self.session.current_targets():
            self.answers.append(self.session.dispatch(
                "read_gld_variable", {"variable": target["variable"]}))
        answer = fx.candidate_answer()
        answer["entries"] = {
            target["variable"]: answer["entries"].get(
                target["variable"], not_found_entry(target["variable"]))
            for target in self.session.current_targets()}
        self.answers.append(self.session.dispatch(
            "submit_candidate_batch", {"answer": answer}))


class RepeatsOneRead(_Runner):
    """A stuck model: it asks for the same page again and again."""

    def run_turn(self, text):
        self.requests += 1
        self.openings.append(text)
        for _ in range(5):
            self.answers.append(self.session.dispatch(
                "read_gld_variable", {"variable": "weight"}))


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


def test_thirty_different_reads_in_one_turn_then_submit_succeeds():
    """The THA_2003_LFS-Q1 fault (2026-09-25): the SUR session read more
    than 8 GLD target pages in one turn and the old per-turn cap ended
    it. Normal work must finish."""
    held = session(held_targets=many_targets(30))
    runner = ReadsEveryTargetThenSubmits(held)
    result = section_agent.run_candidate_agent(held, runner)
    assert result["status"] == "succeeded", result
    assert len(runner.openings) == 1
    assert len(result["candidates"]["entries"]) == 30
    assert result["spend"]["tool_calls"] == 31
    assert result["spend"]["manual_pulls"] == 30
    assert result["spend"]["repeated_calls"] == 0
    for answer in runner.answers[:30]:
        assert answer.startswith("# "), answer
        assert "budget" not in answer and "cap of" not in answer


def test_a_repeat_answers_from_the_kept_answer_and_reads_nothing_new():
    held = session()
    first = held.dispatch("read_gld_variable", {"variable": "weight"})
    second = held.dispatch("read_gld_variable", {"variable": "weight"})
    assert second == repeat_guard.REPEAT_SENTENCE + " " + first
    assert held.manual_pulls == 1
    assert held.spend()["repeated_calls"] == 1
    assert not held.finished()


def test_the_third_identical_call_ends_the_session_with_the_reason():
    held = session()
    runner = RepeatsOneRead(held)
    result = section_agent.run_candidate_agent(held, runner)
    reason = ("the agent repeated the same call three times: "
              "read_gld_variable")
    assert result["status"] == "failed"
    assert result["reason"] == reason
    assert result["candidates"] is None
    assert runner.answers[1].startswith(repeat_guard.REPEAT_SENTENCE)
    assert runner.answers[2] == reason
    assert runner.answers[3] == "the session has ended: " + reason
    assert held.manual_pulls == 1


def test_different_calls_never_trip_the_guard():
    held = session()
    for number in range(40):
        held.dispatch("read_gld_variable", {"variable": f"name{number}"})
    # Two calls each of two variables, interleaved, stay under three.
    for _ in range(2):
        held.dispatch("read_gld_variable", {"variable": "weight"})
        held.dispatch("read_gld_variable", {"variable": "lstatus"})
    assert held.failed_reason == ""
    assert not held.finished()
    assert held.manual_pulls == 42


def test_an_identical_refused_submission_reruns_then_ends_on_the_third():
    held = session()
    wrong = fx.candidate_answer()
    # A missing target is an accepted part since partial submissions
    # (2026-09-25), so the refused fault is a malformed entry.
    wrong["entries"]["lstatus"]["sure"] = "yes"
    first = held.dispatch("submit_candidate_batch", {"answer": wrong})
    second = held.dispatch("submit_candidate_batch", {"answer": wrong})
    assert first.startswith("candidate batch refused")
    # A submit tool never answers from a kept answer.
    assert second == first
    assert not held.finished()
    third = held.dispatch("submit_candidate_batch", {"answer": wrong})
    reason = ("the agent repeated the same call three times: "
              "submit_candidate_batch")
    assert third == reason
    assert held.failed_reason == reason


def test_a_corrected_submission_after_two_refusals_is_accepted():
    held = session()
    wrong = fx.candidate_answer()
    wrong["entries"]["lstatus"]["sure"] = "yes"
    for _ in range(2):
        held.dispatch("submit_candidate_batch", {"answer": wrong})
    accepted = held.dispatch("submit_candidate_batch",
                             {"answer": fx.candidate_answer()})
    assert '"accepted"' in accepted
    assert held.failed_reason == ""
    assert set(held.result()["entries"]) == {"weight", "lstatus"}


def test_the_tool_descriptions_promise_no_call_cap():
    for tool in section_agent.CANDIDATE_TOOLS:
        assert "at most" not in tool["description"]
        assert "cap" not in tool["description"]
    prompt = section_agent.CANDIDATE_PROMPT_PATH.read_text(encoding="utf-8")
    assert "Retrieval is bounded" not in prompt
    assert "say the current caps" not in prompt
    assert "The tools have no call cap." in prompt


def test_the_candidate_consent_says_there_is_no_budget(monkeypatch, tmp_path):
    survey = tmp_path / fx.SURVEY
    survey.mkdir()
    prepared = {"inventory": [], "index": {"entries": []},
                "targets": many_targets(23)}
    monkeypatch.setattr(section_agent, "_candidate_inputs",
                        lambda *_args, **_kwargs: prepared)
    shown = []

    def decline(title, lines, run_flag, ask):
        shown.extend(lines)
        return False

    monkeypatch.setattr(section_agent, "_confirm", decline)
    result = section_agent.run_candidates_step(
        survey, fx.SECTION, gld_schema=tmp_path / "schema")
    assert result["status"] == "declined"
    text = "\n".join(shown)
    assert "Budget: at most" not in text
    # CHANGED (2026-09-25): the billable box of the mock (section 18)
    # says the same rule in its own words, in at most three lines.
    assert ("It has no time limit. It ends when the model submits or "
            "fails.") in text
    assert "budget" not in text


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
