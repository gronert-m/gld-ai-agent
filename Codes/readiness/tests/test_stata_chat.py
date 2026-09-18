#!/usr/bin/env python3
"""Tests for the chat face of the Stata loop.

The guarded runner itself is proven in test_stata_exec.py. This file
proves the face the chat sees: the gate shows the full code, a typed no
and an EOF both leave a recorded decline, flagged code never reaches the
gate, the stata_run entry lands in the data log with the code hash and
both inventories, and the merge investigation verbs keep the playbook
discipline (evidence before hypothesis, the per-pair bound, both
outcomes documented).

The runner is mocked here: stata_exec.run_guarded is replaced with a
canned result, so no test needs Stata. Both directions are tested: the
guard refuses what it must refuse, and clean work passes through.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import readiness_chat as rc
import runlog
import survey_tools
from survey_tools import SurveyTools

CLEAN_CODE = ('use "Data/Stata/hh.dta", clear\n'
              "describe\n"
              "tempfile probe\n"
              "save `probe'\n")


def make_survey(tmp: Path) -> Path:
    survey = tmp / "SCN_2024_LFS_V01_M"
    (survey / "Data" / "Stata").mkdir(parents=True)
    (survey / "Doc").mkdir()
    (survey / "Work").mkdir()
    (survey / "Data" / "Stata" / "hh.dta").write_bytes(b"not a real dta")
    return survey


def fake_result(**overrides) -> dict:
    """The shape stata_exec.run_guarded returns, with a clean default."""
    base = {
        "exit": 0,
        "log_path": "/scratch/guarded_x_0.log",
        "log_tail": "end of do-file",
        "flagged_lines": [],
        "data_readonly_window": {"applied": True, "paths": 3,
                                 "restored": True, "restore_errors": []},
        "inventory_diff": {"added": [], "removed": [], "changed": [],
                           "data_stata_before": ["hh.dta"],
                           "data_stata_after": ["hh.dta"]},
        "timed_out": False,
        "refused": False,
        "code_sha256": "ab" * 32,
        "staged_do": "/scratch/guarded_x_0.do",
        "r_codes": [],
        "scratch_created": ["guarded_x_0.do", "guarded_x_0.log"],
        "duration_seconds": 0.5,
    }
    base.update(overrides)
    return base


class ChatFaceCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.survey = make_survey(tmp)
        self.metadata = tmp / "metadata"
        self.metadata.mkdir()
        self.tools = SurveyTools(self.survey, metadata_dir=self.metadata)

    def data_entries(self) -> list[dict]:
        return list(runlog.read_entries(self.metadata / "data_log.jsonl"))

    def run_gated(self, result=None, answer="yes", **kwargs) -> tuple:
        """run_stata with the exe, the gate, and the runner all mocked."""
        gate_calls = []

        def gate(action, lines, confirm):
            gate_calls.append((action, list(lines)))
            return survey_tools.ui.is_yes(confirm("  Type yes: "))

        runner = mock.Mock(return_value=result or fake_result())
        with mock.patch.object(SurveyTools, "_stata_exe",
                               return_value="/fake/stata"), \
             mock.patch.object(survey_tools.ui, "gate_confirm",
                               side_effect=gate), \
             mock.patch.object(survey_tools.stata_exec, "run_guarded",
                               runner):
            reply = self.tools.run_stata(confirm=lambda _: answer, **kwargs)
        return reply, gate_calls, runner


class TestRunStataGate(ChatFaceCase):
    """The consent surface: full code, typed yes, EOF a recorded no."""

    def test_no_metadata_folder_refuses(self) -> None:
        bare = SurveyTools(self.survey)
        reply = bare.run_stata(code="describe")
        self.assertIn("no metadata folder", reply)

    def test_exactly_one_input_form_is_required(self) -> None:
        self.assertIn("exactly one", self.tools.run_stata())
        self.assertIn("exactly one",
                      self.tools.run_stata(code="describe",
                                           do_file="Work/x.do"))

    def test_the_panel_shows_the_full_code_and_its_hash(self) -> None:
        reply, gate_calls, runner = self.run_gated(code=CLEAN_CODE)
        self.assertEqual(1, len(gate_calls))
        _, lines = gate_calls[0]
        text = "\n".join(lines)
        for code_line in CLEAN_CODE.splitlines():
            self.assertIn(code_line, text)
        digest = hashlib.sha256(CLEAN_CODE.encode("utf-8")).hexdigest()
        self.assertIn(digest, text)
        self.assertIn("Stata CAN write files", text)
        self.assertTrue(runner.called)
        self.assertIn("ran guarded_x_0.do", reply)

    def test_a_typed_no_runs_nothing_and_is_recorded(self) -> None:
        reply, _, runner = self.run_gated(code=CLEAN_CODE, answer="no")
        self.assertIn("did not confirm", reply)
        self.assertFalse(runner.called)
        entries = self.data_entries()
        self.assertEqual(1, len(entries))
        self.assertEqual("consent", entries[0]["kind"])
        self.assertEqual("no", entries[0]["answer"])
        self.assertIn("run stata code", entries[0]["question"])

    def test_eof_at_the_prompt_is_a_recorded_no(self) -> None:
        """A run with no keyboard must not hang and must leave the same
        decline a typed no leaves. The REAL gate runs here."""

        def no_keyboard(_prompt):
            raise EOFError

        with mock.patch.object(SurveyTools, "_stata_exe",
                               return_value="/fake/stata"), \
             mock.patch.object(survey_tools.stata_exec, "run_guarded") \
                as runner, \
             contextlib.redirect_stdout(io.StringIO()):
            reply = self.tools.run_stata(code=CLEAN_CODE,
                                         confirm=no_keyboard)
        self.assertIn("did not confirm", reply)
        self.assertFalse(runner.called)
        entries = self.data_entries()
        self.assertEqual(["consent"], [e["kind"] for e in entries])
        self.assertEqual("no", entries[0]["answer"])

    def test_the_real_gate_makes_control_characters_visible(self) -> None:
        """An escape byte in the code must reach the person as \\x1b, not
        as an invisible terminal command. The REAL gate renders here;
        only the panel printer is captured."""
        shown: list[str] = []
        with mock.patch.object(SurveyTools, "_stata_exe",
                               return_value="/fake/stata"), \
             mock.patch.object(survey_tools.ui, "confirm_panel",
                               side_effect=lambda _a, lines:
                               shown.extend(lines)):
            reply = self.tools.run_stata(code="display \x1b[31m 1",
                                         confirm=lambda _: "no")
        self.assertIn("did not confirm", reply)
        text = "\n".join(shown)
        self.assertIn("\\x1b", text)
        self.assertNotIn("\x1b", text)

    def test_flagged_code_is_refused_before_the_gate(self) -> None:
        boom = mock.Mock(side_effect=AssertionError("the gate opened"))
        with mock.patch.object(SurveyTools, "_stata_exe",
                               return_value="/fake/stata"), \
             mock.patch.object(survey_tools.ui, "gate_confirm", boom):
            reply = self.tools.run_stata(
                code="shell rm -rf /\nerase hh.dta\ndescribe")
        self.assertIn("refusing", reply)
        self.assertIn("line 1", reply)
        self.assertIn("line 2", reply)
        self.assertIn("shell rm -rf /", reply)
        self.assertFalse(boom.called)

    def test_a_save_outside_the_tempfile_rule_is_refused(self) -> None:
        reply = self.tools.run_stata(code='save "out.dta"')
        self.assertIn("refusing", reply)
        self.assertIn("tempfile", reply)

    def test_oversized_inline_code_asks_for_the_file_form(self) -> None:
        big = "describe\n" * 2000
        reply = self.tools.run_stata(code=big)
        self.assertIn("do_file", reply)
        self.assertIn("sha256", reply)

    def test_missing_stata_is_an_honest_sentence(self) -> None:
        with mock.patch.object(SurveyTools, "_stata_exe",
                               return_value=""):
            reply = self.tools.run_stata(code=CLEAN_CODE)
        self.assertIn("Stata was not found", reply)
        self.assertIn("STATA_EXE", reply)


class TestRunStataDoFileForm(ChatFaceCase):
    """The file form: confined to Work, pinned by its sha256."""

    def write_do(self, code: str = CLEAN_CODE) -> tuple[str, str]:
        path = self.survey / "Work" / "probe.do"
        path.write_text(code, encoding="utf-8")
        return "Work/probe.do", hashlib.sha256(
            code.encode("utf-8")).hexdigest()

    def test_a_do_file_outside_work_is_refused(self) -> None:
        target = self.survey / "Doc" / "probe.do"
        target.write_text(CLEAN_CODE, encoding="utf-8")
        reply = self.tools.run_stata(do_file="Doc/probe.do", sha256="x")
        self.assertIn("Work folder", reply)

    def test_the_file_form_requires_the_checksum(self) -> None:
        rel, digest = self.write_do()
        reply = self.tools.run_stata(do_file=rel)
        self.assertIn("requires its sha256", reply)
        self.assertIn(digest, reply)

    def test_a_wrong_checksum_is_refused(self) -> None:
        rel, digest = self.write_do()
        reply = self.tools.run_stata(do_file=rel, sha256="0" * 64)
        self.assertIn("does not match", reply)
        self.assertIn(digest, reply)

    def test_the_panel_pins_the_file_and_the_text_runs(self) -> None:
        """The gated text is what runs: run_guarded gets the file's TEXT,
        so the file cannot be swapped between the panel and the run."""
        rel, digest = self.write_do()
        reply, gate_calls, runner = self.run_gated(do_file=rel,
                                                   sha256=digest)
        text = "\n".join(gate_calls[0][1])
        self.assertIn(rel, text)
        self.assertIn(digest, text)
        passed = runner.call_args[0][1]
        self.assertEqual(CLEAN_CODE, passed)
        self.assertIn("ran ", reply)


class TestRunStataRecord(ChatFaceCase):
    """The stata_run entry: code hash, both inventories, honest words."""

    def test_the_entry_carries_hash_and_both_inventories(self) -> None:
        reply, _, runner = self.run_gated(code=CLEAN_CODE)
        entries = self.data_entries()
        self.assertEqual(["stata_run"], [e["kind"] for e in entries])
        entry = entries[0]
        self.assertEqual("ab" * 32, entry["code_sha256"])
        self.assertEqual(["hh.dta"], entry["data_stata_before"])
        self.assertEqual(["hh.dta"], entry["data_stata_after"])
        self.assertEqual([], entry["changed_outside_work"])
        self.assertEqual(["guarded_x_0.do", "guarded_x_0.log"],
                         entry["scratch_new"])
        self.assertNotIn("outcome", entry)
        # The runner got the survey root and the budget in seconds.
        args, kwargs = runner.call_args
        self.assertEqual(self.survey.resolve(), Path(args[0]).resolve())
        self.assertEqual(20 * 60, kwargs["timeout_seconds"])
        self.assertIn("informational", reply)
        self.assertIn("unchanged", reply)
        self.assertIn("end of do-file", reply)

    def test_a_timeout_is_marked_not_verified(self) -> None:
        result = fake_result(timed_out=True, exit=None)
        reply, _, _ = self.run_gated(result=result, code=CLEAN_CODE,
                                     timeout_minutes=5)
        self.assertIn("not verified: timed out after 5 minute(s)", reply)
        entry = self.data_entries()[0]
        self.assertEqual("timed_out", entry["outcome"])
        self.assertEqual(5, entry["budget_minutes"])

    def test_a_change_outside_work_is_shouted(self) -> None:
        diff = {"added": ["Doc/evil.txt"], "removed": [],
                "changed": ["Data/Stata/hh.dta"],
                "data_stata_before": ["hh.dta"],
                "data_stata_after": ["hh.dta"]}
        reply, _, _ = self.run_gated(result=fake_result(
            inventory_diff=diff), code=CLEAN_CODE)
        self.assertIn("CHANGED OUTSIDE WORK", reply)
        self.assertIn("Doc/evil.txt", reply)
        entry = self.data_entries()[0]
        self.assertEqual(["Data/Stata/hh.dta", "Doc/evil.txt"],
                         entry["changed_outside_work"])

    def test_r_codes_reach_the_reply(self) -> None:
        reply, _, _ = self.run_gated(result=fake_result(r_codes=[459]),
                                     code=CLEAN_CODE)
        self.assertIn("r(459)", reply)


class TestHypothesisDiscipline(ChatFaceCase):
    """record_hypothesis: evidence required, recorded BEFORE any run,
    bounded per pair."""

    def record(self, n: int = 1, pair: str = "person.dta + hh.dta",
               **kwargs):
        return self.tools.record_hypothesis(
            pair, f"merge m:1 on key{n}",
            kwargs.pop("evidence", f"the label of key{n} says household id"),
            **kwargs)

    def investigations(self) -> dict:
        path = self.metadata / "merge_investigations.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def test_evidence_is_required(self) -> None:
        reply = self.tools.record_hypothesis("a + b", "merge on id", "")
        self.assertIn("evidence field is required", reply)
        self.assertFalse(
            (self.metadata / "merge_investigations.json").exists())

    def test_evidence_must_not_repeat_the_hypothesis(self) -> None:
        reply = self.tools.record_hypothesis("a + b", "merge on id",
                                             "merge on id")
        self.assertIn("repeats the hypothesis", reply)

    def test_the_record_lands_before_any_run(self) -> None:
        reply = self.record()
        self.assertIn("recorded hypothesis 1 of 3", reply)
        blob = self.investigations()
        entry = blob["investigations"][0]["hypotheses"][0]
        self.assertEqual("not yet run", entry["outcome"])
        self.assertEqual("hh.dta + person.dta",
                         blob["investigations"][0]["pair"])
        self.assertTrue(
            (self.metadata / "merge_investigations.md").exists())
        kinds = [e["kind"] for e in self.data_entries()]
        self.assertEqual(["hypothesis"], kinds)

    def test_pair_order_does_not_split_the_count(self) -> None:
        self.record(1, pair="person.dta + hh.dta")
        self.record(2, pair="hh.dta + person.dta")
        blob = self.investigations()
        self.assertEqual(1, len(blob["investigations"]))
        self.assertEqual(2, len(blob["investigations"][0]["hypotheses"]))

    def test_the_fourth_hypothesis_needs_an_explicit_override(self) -> None:
        for n in (1, 2, 3):
            self.record(n)
        reply = self.record(4)
        self.assertIn("refusing", reply)
        self.assertIn("3", reply)
        self.assertEqual(3, len(
            self.investigations()["investigations"][0]["hypotheses"]))
        reply = self.record(4, override=True)
        self.assertIn("recorded hypothesis 4", reply)
        entry = self.investigations()["investigations"][0]["hypotheses"][3]
        self.assertTrue(entry["override"])


class TestOutcomeRecord(ChatFaceCase):
    """record_outcome: both outcomes documented, in the json and the log."""

    def setUp(self) -> None:
        super().setUp()
        self.tools.record_hypothesis(
            "person.dta + hh.dta", "merge m:1 on hhid",
            "the questionnaire names hhid as the household id")

    def test_verified_updates_the_record_and_the_log(self) -> None:
        reply = self.tools.record_outcome(
            "hh.dta + person.dta", 1, "verified",
            "3 matched, 0 master-only, 1 using-only; the shared age "
            "column agrees on every matched row", code_sha256="cd" * 32)
        self.assertIn("verified", reply)
        blob = json.loads((self.metadata / "merge_investigations.json")
                          .read_text(encoding="utf-8"))
        entry = blob["investigations"][0]["hypotheses"][0]
        self.assertEqual("verified", entry["outcome"])
        self.assertEqual("cd" * 32, entry["code_sha256"])
        kinds = [e["kind"] for e in self.data_entries()]
        self.assertEqual(["hypothesis", "merge_verified"], kinds)
        md = (self.metadata / "merge_investigations.md").read_text()
        self.assertIn("VERIFIED", md)
        self.assertIn("3 matched", md)

    def test_a_dead_end_is_documented_too(self) -> None:
        reply = self.tools.record_outcome(
            "person.dta + hh.dta", 1, "dead_end",
            "r(459) on the merge; hhid is not unique in hh.dta")
        self.assertIn("dead_end", reply)
        self.assertIn("does not repeat the hunt", reply)
        kinds = [e["kind"] for e in self.data_entries()]
        self.assertEqual(["hypothesis", "merge_failed"], kinds)

    def test_the_measurement_is_required(self) -> None:
        reply = self.tools.record_outcome("person.dta + hh.dta", 1,
                                          "verified", "")
        self.assertIn("measurement field is required", reply)

    def test_an_unknown_outcome_word_is_refused(self) -> None:
        reply = self.tools.record_outcome("person.dta + hh.dta", 1,
                                          "maybe", "something")
        self.assertIn("verified", reply)
        self.assertIn("dead_end", reply)

    def test_an_unrecorded_hypothesis_cannot_get_an_outcome(self) -> None:
        reply = self.tools.record_outcome("x.dta + y.dta", 1, "verified",
                                          "counts")
        self.assertIn("record_hypothesis comes FIRST", reply)


class TestRunlogSentences(unittest.TestCase):
    """The four kinds render as sentences, and the pipeline shapes the
    verification pass writes still render after the pair extension."""

    def test_stata_run(self) -> None:
        text = runlog.sentence({
            "kind": "stata_run", "code_sha256": "ab" * 32, "exit": 0,
            "log": "guarded_x.log", "scratch_new": ["a.do", "a.log"],
            "changed_outside_work": [],
        })
        self.assertIn("Ran Stata code abababab", text)
        self.assertIn("informational", text)
        self.assertIn("2 new file(s)", text)
        self.assertIn("unchanged", text)

    def test_stata_run_timed_out_and_changed(self) -> None:
        text = runlog.sentence({
            "kind": "stata_run", "code_sha256": "ff" * 32,
            "timed_out": True, "budget_minutes": 5,
            "r_codes": [601], "changed_outside_work": ["Doc/x"],
        })
        self.assertIn("Not verified: timed out after 5 minute(s)", text)
        self.assertIn("r(601)", text)
        self.assertIn("CHANGED OUTSIDE WORK: Doc/x", text)

    def test_hypothesis(self) -> None:
        text = runlog.sentence({
            "kind": "hypothesis", "number": 2, "pair": "a.dta + b.dta",
            "hypothesis": "merge m:1 on hhid.",
            "evidence": "the label says household id",
        })
        self.assertIn("Hypothesis 2 for a.dta + b.dta", text)
        self.assertIn("the label says household id", text)

    def test_merge_kinds_render_both_writers(self) -> None:
        pair_ok = runlog.sentence({
            "kind": "merge_verified", "pair": "a.dta + b.dta",
            "number": 1, "measurement": "3 matched, 0 unmatched",
        })
        self.assertIn("Verified the merge for a.dta + b.dta", pair_ok)
        self.assertIn("3 matched", pair_ok)
        pipeline_ok = runlog.sentence({
            "kind": "merge_verified", "set": "A", "step": 2,
            "do_file": "DatasetAssembly_VERIFY.do", "matched": 9,
            "master_only": 1, "using_only": 0,
        })
        self.assertIn("Verified A step 2", pipeline_ok)
        pair_bad = runlog.sentence({
            "kind": "merge_failed", "pair": "a.dta + b.dta", "number": 1,
            "why": "hhid is not unique",
        })
        self.assertIn("dead end", pair_bad)
        pipeline_bad = runlog.sentence({
            "kind": "merge_failed", "r_code": 459, "error": "not unique",
        })
        self.assertIn("r(459)", pipeline_bad)


class TestChatWiring(unittest.TestCase):
    """The verbs are registered in both chats' shared tool builder."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.survey = make_survey(tmp)
        self.metadata = tmp / "metadata"
        self.metadata.mkdir()

    def test_schemas_and_dispatch_carry_the_loop_verbs(self) -> None:
        with mock.patch.object(rc, "TOOLS_DIR", Path(self._tmp.name)
                               / "no_packs"):
            tools, dispatch = rc.build_tools(self.metadata, None,
                                             survey_root=self.survey)
        names = {t["name"] for t in tools}
        for verb in ("run_stata", "record_hypothesis", "record_outcome"):
            self.assertIn(verb, names)
        reply = dispatch("record_hypothesis", {
            "pair": "person.dta + hh.dta",
            "hypothesis": "merge m:1 on hhid",
            "evidence": "the codebook labels hhid as the household id",
        })
        self.assertIn("recorded hypothesis 1", reply)
        reply = dispatch("record_outcome", {
            "pair": "person.dta + hh.dta", "number": 1,
            "outcome": "dead_end", "measurement": "r(459); not unique",
        })
        self.assertIn("dead_end", reply)

    def test_the_addendum_points_at_the_playbook(self) -> None:
        self.assertIn("merge_playbook", rc.SURVEY_ADDENDUM)
        self.assertIn("record_hypothesis", rc.SURVEY_ADDENDUM)
        self.assertIn("run_stata", rc.SURVEY_ADDENDUM)
        self.assertIn("merge_playbook", rc.CONTRACTS)
        filename, _ = rc.CONTRACTS["merge_playbook"]
        self.assertTrue((rc.CONTRACTS_DIR / filename).is_file(),
                        "the playbook file the chat points at must exist")
        # The assembly verification sidecars went with the assembly
        # steps. The investigation record is the chat's own and stays.
        sidecars = {"merge_investigations.json", "merge_investigations.md"}
        self.assertTrue(sidecars <= rc.DATA_REPORTS)


if __name__ == "__main__":
    unittest.main()
