"""Exercise the default agentic command without credentials or paid calls."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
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

    @staticmethod
    def change(answer):
        """Added (2026-10-22, reuse review fix): a subclass changes the answer."""
        return answer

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
        result = json.loads(self.dispatch("submit_assessment", self.change(answer)))
        assert result["status"] == "accepted", result
        self.requests = 1
        self.observer({"request_no": 1, "status": "completed", "tool_names": [],
                       "tool_outcomes": [], "seconds": 0.01})
        return "Saved."

    def usage(self):
        return {"requests": self.requests}


class ControlText(ScriptedRunner):
    """Added (2026-10-22, reuse review fix): an invented answer whose text
    holds terminal control sequences, as a document could inject them."""

    @staticmethod
    def change(answer):
        answer["recommendation"] = "Invented advice\x1b[2J\x1b]0;owned\x07 to check."
        answer["shared_setup"] = [{
            "kind": "assembly", "description": "Invented\x1b[31m setup note.",
            "affected_variables": [], "evidence": [{"kind": "reference_code",
                                                    "ref": "reference-do",
                                                    "line_start": 1, "line_end": 1}]}]
        return answer


class Interrupted(ScriptedRunner):
    """Added (2026-10-22, reuse review fix): an invented session that saves
    two decisions and then stops, as a lost connection would."""

    def run_turn(self, text, **kwargs):
        packet = json.loads(text)
        rows = [{"variable": name, "route": "find_fill",
                 "reason": "The source meaning has not been confirmed.",
                 "source_alignments": [], "adjustments": [], "gaps": [],
                 "evidence": [{"kind": "reference_code", "ref": "reference-do",
                               "line_start": 1, "line_end": 1}]}
                for name in packet["requested_variables"][:2]]
        reply = json.loads(self.dispatch("record_variable_assessments", {"variables": rows}))
        assert reply["status"] == "accepted", reply
        self.requests = 1
        self.observer({"request_no": 1, "status": "completed", "tool_names": [],
                       "tool_outcomes": [], "seconds": 0.01})
        raise TimeoutError("an invented lost connection")


# Added (2026-10-22, reuse review fix): a saved assessment follows the inputs
# that the model saw. Owner, 2026-10-22: "Yes it should be paid by default...
# we have tokens, we dont want to waste time".
def _assessed_pair(tmp):
    pair = fx.make_pair(Path(tmp))
    runner = mock.Mock(side_effect=ScriptedRunner)
    lines = []
    arguments = [str(pair.reference), str(pair.new)]
    assert cli.run(arguments, ask=lambda _: "yes", say=lines.append,
                   runner_factory=runner) == 0, lines
    assert runner.call_count == 1
    return pair, runner, arguments


def _older_master_without_its_own_gld(pair):
    """V01_M keeps its data, V02_M is the current master, and the only GLD
    folder is the one of V02_M (invented layout)."""
    import shutil
    newer = pair.new / pair.new_master.name.replace("_V01_M", "_V02_M")
    shutil.copytree(pair.new_master, newer)
    gld = pair.new / pair.new_gld.name.replace("_V01_M_", "_V02_M_")
    pair.new_gld.rename(gld)
    return gld / "Work" / "harmonization" / "reuse"


# CHANGED (2026-10-22, reuse review fix): the tests are methods of one
# unittest.TestCase, so `python -m unittest` runs them as well as pytest.
# Before, they were bare functions, and unittest ran 0 of them. No
# assertion changed.
class ReuseCommandTests(unittest.TestCase):
    def test_declining_starts_no_runner_and_keeps_the_existing_plan(self):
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

    def test_one_assessment_then_resume_without_another_prompt_or_request(self):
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

    def test_failed_session_does_not_publish_a_heuristic_plan_as_an_agent_decision(self):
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

    def test_older_target_version_cannot_publish_a_plan_the_next_command_would_ignore(self):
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

    def test_current_explicit_target_saves_where_harmonization_loads(self):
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

    def test_an_unrelated_new_document_keeps_the_saved_assessment_without_a_question(self):
        with tempfile.TemporaryDirectory() as tmp:
            pair, runner, arguments = _assessed_pair(tmp)
            note = pair.new_master / "Doc" / "Technical" / "note.txt"
            note.parent.mkdir(parents=True, exist_ok=True)
            note.write_text("An invented note that the assessment never read.")
            lines = []
            assert cli.run(arguments, ask=mock.Mock(side_effect=AssertionError("no prompt")),
                           say=lines.append, runner_factory=runner) == 0, lines
            assert runner.call_count == 1
            assert any("No model call needed" in line for line in lines)
            assert not any("changed" in line for line in lines)

    def test_a_changed_do_file_loads_the_saved_assessment_with_a_flag_and_enter_keeps_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            pair, runner, arguments = _assessed_pair(tmp)
            before = (pair.reuse / "assessment.json").read_bytes()
            with pair.do_file.open("a", encoding="utf-8") as handle:
                handle.write("* An invented comment line.\n")
            prompts, lines = [], []
            def enter(prompt):
                prompts.append(prompt)
                return ""
            assert cli.run(arguments, ask=enter, say=lines.append, runner_factory=runner) == 0, lines
            assert runner.call_count == 1
            assert prompts == ["Type yes to assess reuse again (Enter keeps the saved assessment): "]
            text = " ".join(lines)
            assert f"the reference do-file {pair.do_file.name}" in text
            assert 1 == text.count("The inputs of the saved reuse assessment changed")
            assert "Kept the saved reuse assessment" in text
            assert (pair.reuse / "assessment.json").read_bytes() == before
            plan = json.loads((pair.reuse / "plan.json").read_text())
            flagged = [row for row in plan["variables"] if row.get("assessment")]
            assert flagged and all(
                any("changed after the reuse assessment" in flag
                    for flag in row["assessment"].get("flags", [])) for row in flagged)
            import reuse_cards
            loaded, problem = reuse_cards.load_plan(pair.new)
            assert loaded is not None, problem
            assert loaded.notes == []

    def test_a_changed_do_file_and_yes_start_a_new_paid_assessment(self):
        with tempfile.TemporaryDirectory() as tmp:
            pair, runner, arguments = _assessed_pair(tmp)
            with pair.do_file.open("a", encoding="utf-8") as handle:
                handle.write("* An invented comment line.\n")
            lines = []
            assert cli.run(arguments, ask=lambda _: "yes", say=lines.append,
                           runner_factory=runner) == 0, lines
            assert runner.call_count == 2
            plan = json.loads((pair.reuse / "plan.json").read_text())
            assert not any(row.get("assessment", {}).get("flags") for row in plan["variables"])
            assert cli.run(arguments, ask=mock.Mock(side_effect=AssertionError("no prompt")),
                           say=lines.append, runner_factory=runner) == 0
            assert runner.call_count == 2

    def test_the_plan_keeps_the_reference_folder_relative_and_follows_a_moved_folder(self):
        """Added (2026-10-22, reuse review fix). Before, the plan held the
        absolute folder, and a move of the survey folders made it out of date."""
        with tempfile.TemporaryDirectory() as tmp:
            pair = fx.make_pair(Path(tmp) / "drive_a")
            assert cli.run([str(pair.reference), str(pair.new)], ask=lambda _: "yes",
                           say=[].append, runner_factory=ScriptedRunner) == 0
            plan = json.loads((pair.reuse / "plan.json").read_text())
            assert plan["reference"]["root"] == "."
            (Path(tmp) / "drive_a").rename(Path(tmp) / "drive_b")
            import reuse_cards
            moved = Path(tmp) / "drive_b" / pair.new.name
            loaded, problem = reuse_cards.load_plan(moved)
            assert loaded is not None, problem
            assert loaded.notes == []
            assert loaded.assessed

    # Added (2026-10-22, reuse review fix): --local never replaces the plan that
    # the harmonization run reads when that plan holds a paid assessment, and an
    # older target never writes plan.json into the Work folder of the current
    # version.
    def test_local_keeps_an_assessed_plan_and_writes_its_report_beside_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            pair, runner, arguments = _assessed_pair(tmp)
            before = (pair.reuse / "plan.json").read_bytes()
            lines = []
            assert cli.run([*arguments, "--local"], ask=mock.Mock(side_effect=AssertionError),
                           say=lines.append, runner_factory=runner) == 0, lines
            assert (pair.reuse / "plan.json").read_bytes() == before
            assert (pair.reuse / "local" / "report.md").is_file()
            assert (pair.reuse / "local" / "comparison.json").is_file()
            assert not (pair.reuse / "local" / "plan.json").exists()
            assert "keeps the assessed reuse plan" in " ".join(lines)
            assert runner.call_count == 1

    def test_local_with_no_assessed_plan_still_writes_the_free_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            pair = fx.make_pair(Path(tmp))
            lines = []
            assert cli.run([str(pair.reference), str(pair.new), "--local"], say=lines.append,
                           runner_factory=mock.Mock(side_effect=AssertionError)) == 0, lines
            plan = json.loads((pair.reuse / "plan.json").read_text())
            assert "assessment" not in plan
            assert not (pair.reuse / "local").exists()

    def test_an_older_master_with_local_never_writes_the_current_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            pair = fx.make_pair(Path(tmp))
            current = _older_master_without_its_own_gld(pair)
            lines = []
            assert cli.run([str(pair.reference), str(pair.new)], ask=lambda _: "yes",
                           say=lines.append, runner_factory=ScriptedRunner) == 0, lines
            before = (current / "plan.json").read_bytes()
            assert cli.run([str(pair.reference), str(pair.new_master), "--local"],
                           say=lines.append, runner_factory=mock.Mock(side_effect=AssertionError)) == 0, lines
            assert (current / "plan.json").read_bytes() == before
            assert (current / "local" / "report.md").is_file()
            assert not (current / "local" / "plan.json").exists()
            assert "older version writes no plan.json" in " ".join(lines)

    def test_an_older_master_with_local_and_no_plan_writes_no_plan_either(self):
        with tempfile.TemporaryDirectory() as tmp:
            pair = fx.make_pair(Path(tmp))
            current = _older_master_without_its_own_gld(pair)
            lines = []
            assert cli.run([str(pair.reference), str(pair.new_master), "--local"],
                           say=lines.append, runner_factory=mock.Mock(side_effect=AssertionError)) == 0, lines
            assert not (current / "plan.json").exists()
            assert (current / "local" / "comparison.json").is_file()

    def test_a_damaged_record_of_the_inputs_still_loads_the_saved_assessment(self):
        """Added (2026-10-22, reuse review fix): a damaged "inputs" field gives
        the no-record line, and Enter keeps the saved assessment."""
        with tempfile.TemporaryDirectory() as tmp:
            pair, runner, arguments = _assessed_pair(tmp)
            saved = json.loads((pair.reuse / "assessment.json").read_text())
            saved["inputs"] = [{"kind": "data"}]
            (pair.reuse / "assessment.json").write_text(json.dumps(saved))
            lines = []
            assert cli.run(arguments, ask=lambda _: "", say=lines.append,
                           runner_factory=runner) == 0, lines
            assert runner.call_count == 1
            assert "The saved reuse assessment has no record of its inputs." in " ".join(lines)
            plan = json.loads((pair.reuse / "plan.json").read_text())
            assert any(row.get("assessment") for row in plan["variables"])

    # Added (2026-10-22, reuse review fix): the consent screen says what goes
    # to the model and names both stops, in full sentences, and a resume
    # counts the saved decisions.
    def test_the_consent_screen_names_what_goes_to_the_model_and_both_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            pair = fx.make_pair(Path(tmp))
            lines = []
            assert cli.run([str(pair.reference), str(pair.new)], ask=lambda _: "",
                           say=lines.append, runner_factory=mock.Mock()) == 0, lines
            text = " ".join(" ".join(lines).split())
            self.assertIn("The model gets the aggregate column profiles, the value labels of "
                          "columns with at most 40 codes, the lines of the previous do-file "
                          "and the document pages that the agent reads.", text)
            self.assertIn("The session is billable. It uses at most 50 model requests.", text)
            self.assertIn("It stops after 3 requests in a row with no progress, or after 3 "
                          "refused requests in a row.", text)
            self.assertNotIn("Billable:", text)
            self.assertNotIn("of an earlier session", text)

    def test_a_resume_counts_the_saved_decisions_of_the_earlier_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            pair = fx.make_pair(Path(tmp))
            arguments = [str(pair.reference), str(pair.new)]
            lines = []
            assert cli.run(arguments, ask=lambda _: "yes", say=lines.append,
                           runner_factory=Interrupted) == 1, lines
            self.assertTrue((pair.reuse / "assessment-draft.json").is_file())
            lines = []
            assert cli.run(arguments, ask=lambda _: "", say=lines.append,
                           runner_factory=mock.Mock(side_effect=AssertionError)) == 0, lines
            text = " ".join(" ".join(lines).split())
            self.assertIn("2 decisions of an earlier session are saved. The agent goes on "
                          "from them.", text)

    # Added (2026-10-22, reuse review fix): the compare page cleans the text
    # of the model as the cards do.
    def test_the_compare_page_drops_control_characters_of_the_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            pair = fx.make_pair(Path(tmp))
            lines = []
            assert cli.run([str(pair.reference), str(pair.new)], ask=lambda _: "yes",
                           say=lines.append, runner_factory=ControlText) == 0, lines
            text = "\n".join(lines)
            self.assertNotIn("\x1b", text)
            self.assertNotIn("\x07", text)
            self.assertIn("Invented advice", text)
            self.assertIn("to check.", text)
            self.assertIn("setup note.", text)

    def test_the_compare_page_keeps_the_plain_text_of_the_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            pair = fx.make_pair(Path(tmp))
            lines = []
            assert cli.run([str(pair.reference), str(pair.new)], ask=lambda _: "yes",
                           say=lines.append, runner_factory=ScriptedRunner) == 0, lines
            self.assertIn("Investigate the current sources before reusing the code.",
                          " ".join(" ".join(lines).split()))


# Added (2026-10-28, unreadable questionnaire): a questionnaire PDF that
# pypdf cannot open stays out of the packet of the reuse assessment, one flag
# line names it, and the command goes on. Before, the command stopped with
# "Reuse assessment stopped". Owner, 2026-10-26: "Stop being so anal". Every
# file here is invented.
class TheUnreadableQuestionnaireTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.pair = fx.make_pair(Path(self._tmp.name))
        self.folder = self.pair.new_master / "Doc" / "Questionnaires"
        self.folder.mkdir(parents=True, exist_ok=True)
        from pypdf import PdfWriter  # noqa: PLC0415

        writer = PdfWriter()
        writer.add_blank_page(width=300, height=300)
        with (self.folder / "Form.pdf").open("wb") as handle:
            writer.write(handle)
        self.packets = []
        self.switch = []

    def broken(self):
        (self.folder / "Broken.pdf").write_bytes(b"%PDF-1.4 this is not a pdf")

    def run_command(self):
        import compare_assessment  # noqa: PLC0415
        import payload_builder  # noqa: PLC0415

        real = compare_assessment.build_packet

        def build(result):
            self.switch.append(payload_builder.leaves_out_unreadable())
            packet = real(result)
            self.packets.append(packet)
            return packet

        lines = []
        with mock.patch.object(compare_assessment, "build_packet", build):
            code = cli.run([str(self.pair.reference), str(self.pair.new)],
                           ask=lambda _: "yes", say=lines.append,
                           runner_factory=ScriptedRunner)
        return code, " ".join(" ".join(lines).split())

    def names(self):
        return sorted(Path(item["ref"]).name for item in self.packets[-1]["documents"])

    def test_the_command_goes_on_with_one_flag_line(self):
        self.broken()
        code, text = self.run_command()
        self.assertEqual(0, code, text)
        self.assertNotIn("Reuse assessment stopped", text)
        self.assertEqual(1, text.count("Broken.pdf of "), text)
        self.assertEqual(1, text.count("cannot be read as a PDF, so the reuse "
                                       "assessment does not get it. Replace the "
                                       "file to use it."), text)
        self.assertTrue((self.pair.reuse / "assessment.json").is_file())
        self.assertEqual(["Form.pdf"], self.names())
        self.assertEqual([True], self.switch)

    def test_the_switch_is_off_after_the_packet_and_prep_keeps_its_error(self):
        import payload_builder  # noqa: PLC0415

        self.broken()
        self.run_command()
        self.assertFalse(payload_builder.leaves_out_unreadable())
        with self.assertRaisesRegex(payload_builder.PayloadBuildError,
                                    "Questionnaire PDF cannot be read: Broken.pdf"):
            payload_builder.questionnaire_manifest(self.pair.new_master)

    def test_with_the_switch_off_the_command_still_stops(self):
        # The other direction: the switch is what lets the command go on.
        import payload_builder  # noqa: PLC0415

        self.broken()
        with mock.patch.object(payload_builder, "leaves_out_unreadable",
                               return_value=False):
            code, text = self.run_command()
        self.assertEqual(1, code, text)
        self.assertIn("Reuse assessment stopped: Questionnaire PDF cannot be read: "
                      "Broken.pdf", text)

    def test_a_readable_set_gives_no_flag_line(self):
        code, text = self.run_command()
        self.assertEqual(0, code, text)
        self.assertNotIn("cannot be read as a PDF", text)
        self.assertEqual(["Form.pdf"], self.names())


if __name__ == "__main__":
    unittest.main()
