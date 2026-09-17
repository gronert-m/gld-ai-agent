#!/usr/bin/env python3
"""The dataset interpretation step: interpret first, measure always.

Every test injects a fake interpretation module, and the fake adapter
counts its calls, so no test can reach a model or a real survey. The
.dta files in the fixture are built with pandas from invented rows;
they exist only so Data/Stata holds real datasets for the path checks.
The measuring re-run is a fake subprocess seam: the fake records the
command line and writes the regenerated report the real run would.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_harmonization_prep as prep
import runlog


# The hypothesis shape from the interface contract, verbatim.
ALIAS_HYPOTHESIS = {
    "kind": "merge", "left": "person.dta", "right": "hh.dta",
    "left_key": ["fsu_p", "seg_p", "hhno_p"],
    "right_key": ["fsu_h", "seg_h", "hhno_h"],
    "expected": "m:1", "certainty": "unsure",
    "evidence": "the design note names the household id parts",
    "source": "interpretation",
}


def considered(*names: str) -> list[dict]:
    return [{"name": name, "rows": 2, "variables": 4, "gld_shaped": 1,
             "verdict": "CONSIDER", "why": "GLD-shaped"} for name in names]


def two_singletons_report() -> dict:
    """The alias-key shape: two CONSIDER datasets, no measured link."""
    return {"datasets": considered("hh.dta", "person.dta"),
            "merge_sets": [
                {"set": "hh.dta", "members": ["hh.dta"], "links": []},
                {"set": "person.dta", "members": ["person.dta"],
                 "links": []}],
            "appends": [], "links": [], "issues": []}


def singleton_beside_set_report() -> dict:
    """One merged pair and one dataset standing alone: two components."""
    return {"datasets": considered("hh.dta", "person.dta", "lookup.dta"),
            "merge_sets": [
                {"set": "A", "members": ["hh.dta", "person.dta"],
                 "links": [{"a": "person.dta", "b": "hh.dta",
                            "on": "hhid"}]},
                {"set": "lookup.dta", "members": ["lookup.dta"],
                 "links": []}],
            "appends": [], "links": [], "issues": []}


def connected_report() -> dict:
    """Every CONSIDER dataset in one merge set: one component."""
    return {"datasets": considered("hh.dta", "person.dta", "lookup.dta"),
            "merge_sets": [
                {"set": "A",
                 "members": ["hh.dta", "lookup.dta", "person.dta"],
                 "links": [{"a": "person.dta", "b": "hh.dta",
                            "on": "hhid"}]}],
            "appends": [], "links": [], "issues": []}


def measured_report(confirmed: int, rejected: int, line: str) -> dict:
    """What the measuring re-run writes when a hypothesis was measured."""
    report = two_singletons_report()
    if confirmed:
        edge = {"a": "person.dta", "b": "hh.dta", "on": "fsu seg hhno",
                "found_by": "interpretation"}
        report["links"] = [edge]
        report["merge_sets"] = [
            {"set": "A", "members": ["hh.dta", "person.dta"],
             "links": [edge]}]
    report["hypotheses"] = {"proposed": confirmed + rejected,
                            "measured": confirmed + rejected,
                            "confirmed": confirmed, "rejected": rejected,
                            "lines": [line]}
    return report


class FakeAdapter:
    """Counts its calls. Any real use is a test failure: no billable
    call may ever leave a test."""

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, *args, **kwargs):  # noqa: ANN002, ANN003
        self.calls += 1
        raise AssertionError("no test may reach a model")


class TestTheTrigger(unittest.TestCase):
    """Pure. No survey, no module, no terminal."""

    def test_a_singleton_beside_a_connected_set_is_two_components(self) -> None:
        self.assertEqual(
            2, prep.consider_components(singleton_beside_set_report()))

    def test_two_singletons_are_two_components(self) -> None:
        self.assertEqual(2, prep.consider_components(two_singletons_report()))

    def test_a_fully_connected_survey_is_one_component(self) -> None:
        self.assertEqual(1, prep.consider_components(connected_report()))

    def test_an_append_group_joins_its_sets(self) -> None:
        """A measured append already relates its datasets. Quarters that
        append are not offered a billable key hunt."""
        report = {"merge_sets": [
            {"set": "q1.dta", "members": ["q1.dta"], "links": []},
            {"set": "q2.dta", "members": ["q2.dta"], "links": []}],
            "appends": [{"sets": ["q1.dta", "q2.dta"], "rows": 100}]}
        self.assertEqual(1, prep.consider_components(report))

    def test_an_empty_report_is_zero_components(self) -> None:
        self.assertEqual(0, prep.consider_components({}))

    def test_the_question_names_the_cost_ceiling(self) -> None:
        question = prep.interpretation_question(2)
        self.assertIn("one model call for the whole survey, plus the "
                      "adapter's own retry budget", question)
        self.assertIn("2 groups", question)
        self.assertIn("interpret each dataset", question)

    def test_the_connected_question_says_so(self) -> None:
        question = prep.interpretation_question(1)
        self.assertIn("connected every dataset on its own", question)
        self.assertIn("one model call for the whole survey", question)


class PassCase(unittest.TestCase):
    """Shared scaffolding. Everything billable or subprocess-shaped is
    faked, and the fake adapter counts its calls."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "SVY_2020_LFS"
        stata = self.survey / "SVY_2020_LFS_V01_M" / "Data" / "Stata"
        stata.mkdir(parents=True)
        # Invented rows, the IND alias shape: per-file suffixed key
        # parts. The files exist only so Data/Stata holds real .dta.
        import pandas as pd  # noqa: PLC0415
        pd.DataFrame({"fsu_h": [1, 2], "seg_h": [1, 1],
                      "hhno_h": [1, 2], "hhsize": [3, 4]}).to_stata(
            stata / "hh.dta", write_index=False)
        pd.DataFrame({"fsu_p": [1, 1, 2], "seg_p": [1, 1, 1],
                      "hhno_p": [1, 1, 2], "age": [30, 5, 44]}).to_stata(
            stata / "person.dta", write_index=False)
        self.stata_dir = stata
        self.metadata = (self.survey / "Work" / "harmonization-readiness"
                         / "metadata")
        self.metadata.mkdir(parents=True)
        self.rows: list[tuple] = []
        patcher = mock.patch.object(prep, "board_row",
                                    lambda *row: self.rows.append(row))
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_module(self, result: dict | None = None) -> mock.Mock:
        module = mock.Mock()
        self.adapter = FakeAdapter()
        module.build_adapter = mock.Mock(return_value=self.adapter)
        module.run_interpretation = mock.Mock(return_value=result)
        return module

    def run_pass(self, report: dict, module: mock.Mock, *,
                 live_flag: bool | None = None, ask=None,
                 run_step=None, real_tools: bool = False,
                 backend: str | None = "anthropic") -> str:
        self.fake_tools = mock.Mock()
        self.stepper = run_step if run_step is not None else mock.Mock(
            side_effect=AssertionError("the measuring run must not start"))
        self.asker = ask if ask is not None else mock.Mock(
            side_effect=AssertionError("nothing may be asked"))
        modules = {"interpret_datasets": module}
        if not real_tools:
            modules["survey_tools"] = self.fake_tools
        out = io.StringIO()
        with mock.patch.dict(sys.modules, modules), \
                mock.patch.object(prep, "run_step", self.stepper), \
                mock.patch.object(prep.ui, "confirm_panel",
                                  lambda *a, **k: None), \
                mock.patch.object(prep.ui, "ask", self.asker), \
                contextlib.redirect_stdout(out):
            prep.interpretation_pass(self.survey, self.metadata,
                                     backend, report,
                                     live_flag=live_flag)
        return out.getvalue()

    def data_log_entries(self) -> list[dict]:
        path = self.metadata / "data_log.jsonl"
        return list(runlog.read_entries(path)) if path.exists() else []

    def consent_entries(self) -> list[dict]:
        return [e for e in self.data_log_entries()
                if e.get("kind") == "consent"]

    def interpretation_entries(self) -> list[dict]:
        return [e for e in self.data_log_entries()
                if e.get("kind") == "interpretation"]


class TestTheTriggerInThePass(PassCase):
    def test_explicit_interpretation_without_backend_fails_instead_of_skipping(self):
        module = self.fake_module()
        for live_flag, expected in ((True, "FAIL"), (None, "skip")):
            with self.subTest(live_flag=live_flag):
                self.run_pass(two_singletons_report(), module,
                              live_flag=live_flag, backend=None)
                self.assertEqual((expected, prep.INTERPRET_STEP, "no model backend"),
                                 self.rows[-1][:3])
                module.build_adapter.assert_not_called()
                module.run_interpretation.assert_not_called()
                self.asker.assert_not_called()
                self.stepper.assert_not_called()

    def test_explicit_interpretation_without_module_fails_instead_of_skipping(self):
        module = self.fake_module()
        for live_flag, expected in ((True, "FAIL"), (None, "skip")):
            with self.subTest(live_flag=live_flag), mock.patch.object(
                    prep, "_load_interpret_module", return_value=(None, "missing dependency")):
                self.run_pass(two_singletons_report(), module, live_flag=live_flag)
                self.assertEqual((expected, prep.INTERPRET_STEP, "module not available"),
                                 self.rows[-1][:3])
                module.build_adapter.assert_not_called()
                module.run_interpretation.assert_not_called()
                self.asker.assert_not_called()
                self.stepper.assert_not_called()

    def test_two_components_fire_the_offer_once(self) -> None:
        module = self.fake_module()
        screen = self.run_pass(singleton_beside_set_report(), module,
                               ask=mock.Mock(return_value="no"))
        self.assertEqual(1, self.asker.call_count)
        self.assertIn("not confirmed", screen)

    def test_a_fully_connected_survey_is_still_offered(self) -> None:
        """The model interprets every multi-dataset survey. The shape
        check's own success does not silence the offer; the question
        says the datasets are already connected."""
        module = self.fake_module()
        screen = self.run_pass(connected_report(), module,
                               ask=mock.Mock(return_value="no"))
        self.assertEqual(1, self.asker.call_count)
        self.assertIn("not confirmed", screen)
        declines = [e for e in self.data_log_entries()
                    if e.get("kind") == "consent"]
        self.assertEqual(1, len(declines))
        self.assertIn("connected every dataset on its own",
                      declines[0].get("question", ""))

    def test_a_single_dataset_survey_is_never_asked(self) -> None:
        module = self.fake_module()
        report = {"merge_sets": [{"set": "A", "members": ["only.dta"],
                                  "links": []}]}
        screen = self.run_pass(report, module)
        self.assertIn("only one CONSIDER dataset", screen)
        self.assertEqual(("skip", prep.INTERPRET_STEP,
                          "only one dataset"), self.rows[-1][:3])
        self.assertEqual(0, module.run_interpretation.call_count)
        self.assertEqual(0, module.build_adapter.call_count)

    def test_no_interpret_skips_before_anything_else(self) -> None:
        module = self.fake_module()
        screen = self.run_pass(two_singletons_report(), module,
                               live_flag=False)
        self.assertIn("--no-interpret was given", screen)
        self.assertEqual(0, module.run_interpretation.call_count)

    def test_all_early_skips_invalidate_old_interpretation_results(self):
        cases = [({}, None, None), (two_singletons_report(), False, None),
                 (two_singletons_report(), None, mock.Mock(side_effect=EOFError))]
        for report, flag, asker in cases:
            with self.subTest(flag=flag, report=bool(report)):
                for name in (prep.INTERPRETATION_JSON, prep.INTERPRETATION_MD,
                             prep.HYPOTHESES_JSON):
                    (self.metadata / name).write_text("old success")
                self.run_pass(report, self.fake_module(), live_flag=flag, ask=asker)
                for name in (prep.INTERPRETATION_JSON, prep.INTERPRETATION_MD,
                             prep.HYPOTHESES_JSON):
                    self.assertFalse((self.metadata / name).exists(), name)


class TestTheConsent(PassCase):
    def test_a_decline_logs_the_exact_question_and_makes_zero_calls(self) -> None:
        module = self.fake_module()
        screen = self.run_pass(two_singletons_report(), module,
                               ask=mock.Mock(return_value="nope"))
        self.assertIn("not confirmed", screen)
        self.assertIn("No model call was made", screen)
        self.assertEqual(0, module.build_adapter.call_count)
        self.assertEqual(0, module.run_interpretation.call_count)
        self.assertEqual(0, self.adapter.calls)
        entries = self.consent_entries()
        self.assertEqual(1, len(entries))
        entry = entries[0]
        self.assertEqual("declined", entry.get("outcome"))
        self.assertEqual("no", entry.get("answer"))
        self.assertEqual("person", entry.get("actor"))
        self.assertEqual(prep.interpretation_question(2),
                         entry.get("question"))

    def test_eof_is_no_and_logs_nothing(self) -> None:
        """A run with no keyboard reaches EOF. Silence has no person
        behind it, so no decline is logged and no call is made."""
        module = self.fake_module()
        screen = self.run_pass(two_singletons_report(), module,
                               ask=mock.Mock(side_effect=EOFError))
        self.assertIn("No model call was made", screen)
        self.assertIn("--interpret-live did not arrive", screen)
        self.assertEqual(0, module.run_interpretation.call_count)
        self.assertEqual(0, self.adapter.calls)
        self.assertEqual([], self.consent_entries())
        self.assertEqual(("skip", prep.INTERPRET_STEP,
                          "no keyboard and no flag"), self.rows[-1][:3])

    def test_a_decline_removes_the_stale_sidecars(self) -> None:
        """A declined run must not leave yesterday's proposals standing
        as if they were today's."""
        stale_json = self.metadata / prep.INTERPRETATION_JSON
        stale_md = self.metadata / prep.INTERPRETATION_MD
        stale_json.write_text("{}", encoding="utf-8")
        stale_md.write_text("# old", encoding="utf-8")
        self.run_pass(two_singletons_report(), self.fake_module(),
                      ask=mock.Mock(return_value="no"))
        self.assertFalse(stale_json.exists())
        self.assertFalse(stale_md.exists())

    def test_the_flag_is_the_consent_and_nothing_is_asked(self) -> None:
        module = self.fake_module({"status": "nothing_proposed",
                                   "hypotheses": [], "calls_made": 1,
                                   "roles": []})
        screen = self.run_pass(two_singletons_report(), module,
                               live_flag=True)
        self.assertIn("the flag is the consent", screen)
        self.assertEqual(1, module.run_interpretation.call_count)

    def test_a_typed_yes_runs_and_logs_the_approval(self) -> None:
        module = self.fake_module({"status": "nothing_proposed",
                                   "hypotheses": [], "calls_made": 1,
                                   "roles": []})
        self.run_pass(two_singletons_report(), module,
                      ask=mock.Mock(return_value="yes"))
        self.assertEqual(1, module.run_interpretation.call_count)
        entries = self.consent_entries()
        self.assertEqual(1, len(entries))
        self.assertEqual("yes", entries[0].get("answer"))
        self.assertEqual(prep.interpretation_question(2),
                         entries[0].get("question"))

    def test_the_module_gets_the_contract_arguments(self) -> None:
        """run_interpretation(stata_dir, metadata_dir, adapter, doc_root)
        per the interface contract."""
        module = self.fake_module({"status": "nothing_proposed",
                                   "hypotheses": [], "calls_made": 1,
                                   "roles": []})
        self.run_pass(two_singletons_report(), module, live_flag=True)
        args, kwargs = module.run_interpretation.call_args
        self.assertEqual((self.stata_dir, self.metadata, self.adapter,
                          self.survey), args)
        self.assertEqual({}, kwargs)


class TestTheFailureStatuses(PassCase):
    """Each status prints its honest sentence, the measuring run never
    starts, and the pass returns so the pipeline continues."""

    def status_pass(self, status: str) -> str:
        module = self.fake_module({"status": status, "hypotheses": [],
                                   "calls_made": 1, "roles": []})
        return self.run_pass(two_singletons_report(), module,
                             live_flag=True)

    def test_no_readable_documents_skips_with_the_sentence(self) -> None:
        screen = self.status_pass("no_readable_documents")
        self.assertIn("no readable documents, so no model call was made",
                      screen)
        self.assertEqual("skip", self.rows[-1][0])

    def test_model_call_failed_fails_and_the_verdict_stands(self) -> None:
        screen = self.status_pass("model_call_failed")
        self.assertIn("the model call failed", screen)
        self.assertIn("the shapes verdict stands", screen)
        self.assertEqual("FAIL", self.rows[-1][0])

    def test_model_output_invalid_fails_and_the_verdict_stands(self) -> None:
        screen = self.status_pass("model_output_invalid")
        self.assertIn("failed the schema", screen)
        self.assertIn("the shapes verdict stands", screen)
        self.assertEqual("FAIL", self.rows[-1][0])

    def test_nothing_proposed_is_an_ok_row(self) -> None:
        screen = self.status_pass("nothing_proposed")
        self.assertIn("proposed no relationship", screen)
        self.assertEqual("ok", self.rows[-1][0])

    def test_every_status_lands_one_interpretation_log_entry(self) -> None:
        self.status_pass("model_call_failed")
        entries = self.interpretation_entries()
        self.assertEqual(1, len(entries))
        self.assertEqual("model_call_failed", entries[0].get("status"))
        self.assertEqual("failed", entries[0].get("outcome"))

    def test_a_raising_module_is_a_fail_row_not_a_crash(self) -> None:
        module = self.fake_module()
        module.run_interpretation = mock.Mock(
            side_effect=RuntimeError("boom"))
        screen = self.run_pass(two_singletons_report(), module,
                               live_flag=True)
        self.assertIn("the shapes verdict stands", screen)
        self.assertEqual("FAIL", self.rows[-1][0])


class TestTheConfirmedPath(PassCase):
    """The hypothesis is written to a file, the relationships step runs
    once more with --hypotheses, and the measured outcome is recorded."""

    def measuring_run(self, report: dict):
        self.measure_cmds: list[list[str]] = []

        def fake_run_step(title: str, cmd: list, quiet: bool = False) -> int:
            self.measure_cmds.append([str(part) for part in cmd])
            (self.metadata / "dataset_relationships.json").write_text(
                json.dumps(report), encoding="utf-8")
            return 0

        return fake_run_step

    def confirmed_pass(self, real_tools: bool = False) -> str:
        self.result = {"status": "proposals_ready",
                       "hypotheses": [dict(ALIAS_HYPOTHESIS)],
                       "calls_made": 1, "cache_hits": 0, "roles": []}
        module = self.fake_module(self.result)
        line = ("person.dta merges hh.dta on the proposed key; "
                "confirmed by measurement")
        self.measured = measured_report(1, 0, line)
        return self.run_pass(
            two_singletons_report(), module, live_flag=True,
            run_step=self.measuring_run(self.measured),
            real_tools=real_tools)

    def test_the_re_run_gets_the_hypotheses_flag_and_file(self) -> None:
        self.confirmed_pass()
        self.assertEqual(1, len(self.measure_cmds))
        cmd = self.measure_cmds[0]
        self.assertIn("--hypotheses", cmd)
        hyp_path = Path(cmd[cmd.index("--hypotheses") + 1])
        self.assertEqual(prep.HYPOTHESES_JSON, hyp_path.name)
        self.assertEqual(self.metadata, hyp_path.parent)
        self.assertTrue(hyp_path.is_file())
        payload = json.loads(hyp_path.read_text(encoding="utf-8"))
        self.assertEqual([ALIAS_HYPOTHESIS], payload["hypotheses"])
        self.assertIn(str(self.survey), cmd)
        self.assertIn("--out", cmd)

    def test_the_measured_lines_reach_the_screen(self) -> None:
        screen = self.confirmed_pass()
        self.assertIn("confirmed by measurement", screen)
        self.assertIn("reads the .dta files a second time", screen)

    def test_the_results_are_recorded_through_survey_tools(self) -> None:
        """The pipeline records the way the chat verb does: the join
        builds the measured items, and the recorder writes them."""
        self.confirmed_pass()
        join = self.fake_tools._measured_results
        self.assertEqual(1, join.call_count)
        self.assertEqual(([ALIAS_HYPOTHESIS], self.measured),
                         join.call_args[0])
        recorder = self.fake_tools.record_interpretation_results
        self.assertEqual(1, recorder.call_count)
        self.assertEqual((self.metadata, join.return_value),
                         recorder.call_args[0])

    def test_the_record_lands_in_merge_investigations_for_real(self) -> None:
        """The real survey_tools seam, free and offline: the confirmed
        proposal lands tagged source=interpretation, not yet run."""
        import survey_tools as st  # noqa: PLC0415
        if not hasattr(st, "record_interpretation_results"):
            self.skipTest("survey_tools does not carry the record yet")
        self.confirmed_pass(real_tools=True)
        blob = json.loads(
            (self.metadata / "merge_investigations.json").read_text(
                encoding="utf-8"))
        entries = [h for inv in blob["investigations"]
                   for h in inv.get("hypotheses", [])
                   if h.get("source") == "interpretation"]
        self.assertEqual(1, len(entries))
        self.assertEqual("not yet run", entries[0].get("outcome"))

    def test_the_log_carries_the_measured_counts(self) -> None:
        self.confirmed_pass()
        entries = self.interpretation_entries()
        self.assertEqual(1, len(entries))
        entry = entries[0]
        self.assertEqual(1, entry.get("proposals"))
        self.assertEqual(1, entry.get("confirmed"))
        self.assertEqual(0, entry.get("rejected"))
        self.assertEqual(1, entry.get("calls_made"))
        self.assertEqual(2, entry.get("datasets"))

    def test_the_board_row_counts_the_outcome(self) -> None:
        self.confirmed_pass()
        marks = {row[1]: row for row in self.rows}
        self.assertIn(prep.MEASURE_STEP, marks)
        row = marks[prep.INTERPRET_STEP]
        self.assertEqual("ok", row[0])
        self.assertEqual("1 proposed, 1 confirmed, 0 rejected", row[2])

    def test_a_rejected_hypothesis_is_a_review_row_and_still_recorded(self) -> None:
        """The liar's path: measurement rejects, no edge, the honest
        line prints, and the record still lands."""
        self.result = {"status": "proposals_ready",
                       "hypotheses": [dict(ALIAS_HYPOTHESIS)],
                       "calls_made": 1, "roles": []}
        module = self.fake_module(self.result)
        line = ("the interpretation proposed fsu/seg/hhno; measured "
                "overlap 0.02; not used")
        screen = self.run_pass(
            two_singletons_report(), module, live_flag=True,
            run_step=self.measuring_run(measured_report(0, 1, line)))
        self.assertIn("not used", screen)
        row = {r[1]: r for r in self.rows}[prep.INTERPRET_STEP]
        self.assertEqual("review", row[0])
        self.assertEqual("1 proposed, 0 confirmed, 1 rejected", row[2])
        self.assertEqual(
            1, self.fake_tools.record_interpretation_results.call_count)

    def test_a_failed_measuring_run_records_nothing(self) -> None:
        self.result = {"status": "proposals_ready",
                       "hypotheses": [dict(ALIAS_HYPOTHESIS)],
                       "calls_made": 1, "roles": []}
        module = self.fake_module(self.result)

        def failing_run(title: str, cmd: list, quiet: bool = False) -> int:
            (self.metadata / prep.VERIFY_DO_NAME).write_text("partial assembly")
            return 7

        screen = self.run_pass(two_singletons_report(), module,
                               live_flag=True, run_step=failing_run)
        self.assertIn("No current assembly is available", screen)
        self.assertFalse((self.metadata / prep.VERIFY_DO_NAME).exists())
        self.assertFalse((self.metadata / prep.HYPOTHESES_JSON).exists())
        self.assertEqual(
            0, self.fake_tools.record_interpretation_results.call_count)
        row = {r[1]: r for r in self.rows}[prep.INTERPRET_STEP]
        self.assertEqual("FAIL", row[0])


class TestTheFlagRoutes(unittest.TestCase):
    """Legacy interpretation flags now route to descriptive classification."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "SVY_2020_LFS"
        (self.survey / "SVY_2020_LFS_V01_M" / "Data" / "Stata").mkdir(
            parents=True)

    def route(self, extra: list[str]) -> bool | None:
        seen: dict = {}

        def fake_pass(survey, metadata_dir, backend, *, live_flag, **kwargs):
            seen["live_flag"] = live_flag

        with mock.patch.object(prep, "classification_pass", fake_pass), \
                mock.patch.object(prep, "interpretation_pass", side_effect=AssertionError("must not solve")), \
                contextlib.redirect_stdout(io.StringIO()):
            code = prep.main([str(self.survey), "--no-chat", "--no-labels",
                              "--no-install", "--force", *extra])
        self.assertEqual(0, code)
        self.assertIn("live_flag", seen)
        return seen["live_flag"]

    def test_interpret_live_routes_true(self) -> None:
        self.assertIs(True, self.route(["--interpret-live"]))

    def test_no_interpret_routes_false(self) -> None:
        self.assertIs(False, self.route(["--no-interpret"]))

    def test_the_default_is_none_the_ask_state(self) -> None:
        self.assertIsNone(self.route([]))


if __name__ == "__main__":
    unittest.main()
