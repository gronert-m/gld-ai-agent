"""Exercise the default agentic command without credentials or paid calls."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import compare_fixtures as fx
import harmonize_compare as cli


class ScriptedRunner:
    """A model that reports uncertainty, so ordinary Find/Fill remains available."""

    def __init__(self, provider, prompt, tools, dispatch, *, observer):
        self.dispatch, self.observer = dispatch, observer
        self.requests = 0

    def configure_limits(self, **limits):
        self.limits = limits

    def run_turn(self, text, **kwargs):
        packet = json.loads(text)
        evidence = [{"kind": "reference_code", "ref": "reference-do",
                     "line_start": 1, "line_end": 1}]
        answer = {
            "schema": "gld-reuse-assessment/1",
            "input_revision": packet["input_revision"],
            "recommendation": "Investigate the current sources before reusing the code.",
            "variables": [{"variable": name, "route": "find_fill",
                           "reason": "The source meaning has not been confirmed.",
                           "source_alignments": [], "adjustments": [],
                           "evidence": evidence, "gaps": []}
                          for name in packet["requested_variables"]],
            "new_source_review": [], "shared_setup": [],
        }
        for source in packet["new_sources"]:
            profile = next(row for row in packet["profile_index"]
                           if row["side"] == "target"
                           and row["dataset"] == source["dataset"]
                           and row["variable"] == source["variable"])
            answer["new_source_review"].append({
                "source": source, "disposition": "unresolved",
                "affected_variables": [], "reason": "Needs investigation.",
                "evidence": [{"kind": "profile", "ref": profile["id"]}]})
        result = json.loads(self.dispatch("submit_assessment", answer))
        assert result["status"] == "accepted", result
        self.requests = 1
        self.observer({"request_no": 1, "status": "completed", "tool_names": [],
                       "tool_outcomes": [], "seconds": 0.01})
        return "Saved."

    def usage(self):
        return {"requests": self.requests}


def test_declining_starts_no_runner_and_keeps_the_existing_plan():
    with tempfile.TemporaryDirectory() as tmp:
        pair = fx.make_pair(Path(tmp))
        pair.reuse.mkdir(parents=True)
        old = pair.reuse / "plan.json"
        old.write_text("existing work")
        runner = mock.Mock(side_effect=AssertionError("must not sign in"))
        lines = []
        result = cli.run([str(pair.reference), str(pair.new)], ask=lambda _: "",
                         say=lines.append, runner_factory=runner)
        assert result == 0, lines
        runner.assert_not_called()
        assert old.read_text() == "existing work"
        assert not (pair.reuse / "assessment.json").exists()


def test_one_assessment_then_resume_without_another_prompt_or_request():
    with tempfile.TemporaryDirectory() as tmp:
        pair = fx.make_pair(Path(tmp))
        runner = mock.Mock(side_effect=ScriptedRunner)
        prompts, lines = [], []
        def yes(prompt):
            prompts.append(prompt)
            return "yes"
        arguments = [str(pair.reference), str(pair.new)]
        assert cli.run(arguments, ask=yes, say=lines.append, runner_factory=runner) == 0, lines
        assert len(prompts) == 1
        assert runner.call_count == 1
        assert (pair.reuse / "assessment.json").is_file()
        saved = json.loads((pair.reuse / "plan.json").read_text())
        assert all(row["card"]["source"] != "code"
                   for row in saved["variables"] if row["class"] != "built_by_code")
        text = " ".join(lines)
        assert "Find + Fill" in text
        assert "Approve accepts the mapping and result together" in text
        assert "Current-year results are calculated" in text
        assert cli.run(arguments, ask=mock.Mock(side_effect=AssertionError("no prompt")),
                       say=lines.append, runner_factory=runner) == 0, lines
        assert runner.call_count == 1
        assert any("No model call needed" in line for line in lines)


def test_failed_session_does_not_publish_a_heuristic_plan_as_an_agent_decision():
    with tempfile.TemporaryDirectory() as tmp:
        pair = fx.make_pair(Path(tmp))
        lines = []
        runner = mock.Mock(side_effect=TimeoutError("credentials must not be printed"))
        result = cli.run([str(pair.reference), str(pair.new)], ask=lambda _: "yes",
                         say=lines.append, runner_factory=runner)
        assert result == 1
        assert not (pair.reuse / "plan.json").exists()
        assert "credentials must not be printed" not in " ".join(lines)
        assert any("saved" in line.lower() for line in lines)


def test_older_target_version_cannot_publish_a_plan_the_next_command_would_ignore():
    with tempfile.TemporaryDirectory() as tmp:
        pair = fx.make_pair(Path(tmp))
        (pair.new / "XYZ_2031_LFS_V01_M_V02_A_GLD").mkdir()
        runner = mock.Mock(side_effect=AssertionError("must not start a model"))
        ask = mock.Mock(side_effect=AssertionError("must fail before paid confirmation"))
        lines = []
        arguments = [str(pair.reference), str(pair.new_gld)]
        assert cli.run(arguments, ask=ask, say=lines.append, runner_factory=runner) == 1
        assert any("older version" in line for line in lines)
        assert not (pair.reuse / "plan.json").exists()
        assert cli.run([*arguments, "--local"], ask=ask, say=lines.append,
                       runner_factory=runner) == 0
        assert (pair.reuse / "plan.json").exists()
        runner.assert_not_called()


def test_current_explicit_target_saves_where_harmonization_loads():
    with tempfile.TemporaryDirectory() as tmp:
        pair = fx.make_pair(Path(tmp))
        lines = []
        assert cli.run([str(pair.reference), str(pair.new_gld)], ask=lambda _: "yes",
                       say=lines.append, runner_factory=ScriptedRunner) == 0, lines
        import reuse_cards
        plan, problem = reuse_cards.load_plan(pair.new)
        assert plan is not None, problem
        assert plan.path.samefile(pair.reuse / "plan.json")
        expected = f'Next: harmonization "{pair.new.resolve()}"'
        assert "".join(expected.split()) in "".join("".join(lines).split())
