#!/usr/bin/env python3
"""Tests for harmonization-prep: the gate that reads readiness's own logs,
and the flag-name plumbing that a shared function had to learn.

The gate is a pure function, tested without a survey, a log file, or a
terminal. Reading the real logs is tested against runlog.RunLog directly,
the same module harmonization-readiness itself writes through, so the
test fails the moment the two commands stop agreeing on a state word.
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


class TestTheGateItself(unittest.TestCase):
    """Pure. No survey, no log, no terminal."""

    def test_both_clean_is_clear(self) -> None:
        self.assertEqual("", prep.readiness_gate("OK", "PROCEED"))

    def test_data_check_not_clean_is_named(self) -> None:
        reason = prep.readiness_gate("REVIEW", "PROCEED")
        self.assertIn("data-check", reason)
        self.assertIn("REVIEW", reason)
        self.assertNotIn("doc-review", reason)

    def test_doc_review_not_clean_is_named(self) -> None:
        reason = prep.readiness_gate("OK", "BLOCKED")
        self.assertIn("doc-review", reason)
        self.assertIn("BLOCKED", reason)
        self.assertNotIn("data-check", reason)

    def test_both_unclean_are_both_named(self) -> None:
        reason = prep.readiness_gate("REVIEW", "BLOCKED")
        self.assertIn("data-check", reason)
        self.assertIn("doc-review", reason)

    def test_never_run_is_named_never_run_not_a_status_word(self) -> None:
        """None means "no log entry exists", never "found and it was bad".
        Conflating them would tell someone who never ran readiness that it
        failed, when it simply never happened."""
        reason = prep.readiness_gate(None, None)
        self.assertIn("never run", reason)
        self.assertNotIn("None", reason)

    def test_a_status_that_merely_looks_close_is_still_a_refusal(self) -> None:
        """The clean words are exact: OK and PROCEED. Nothing else, however
        close, is treated as clean."""
        self.assertNotEqual("", prep.readiness_gate("ok", "PROCEED"))
        self.assertNotEqual("", prep.readiness_gate("OK", "proceed"))
        self.assertNotEqual("", prep.readiness_gate("SUCCESS", "PROCEED"))


class TestReadingTheRealLogs(unittest.TestCase):
    """Against runlog.RunLog directly: the same module both commands write
    through, so a mismatch in the state vocabulary fails here first."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.metadata = Path(self._tmp.name)

    def log_run(self, which: str, check: str, state: str, run_id: str) -> None:
        runlog.RunLog(self.metadata, which, "GEO_2024_LFS", run_id=run_id).record(
            "run", check=check, state=state)

    def test_no_log_at_all_is_never_run(self) -> None:
        self.assertIsNone(prep.last_check_state(self.metadata, "data"))
        self.assertIsNone(prep.last_check_state(self.metadata, "doc"))

    def test_the_last_data_check_run_is_read(self) -> None:
        self.log_run("data", "Data check", "REVIEW", "r1")
        self.log_run("data", "Data check", "OK", "r2")
        self.assertEqual("OK", prep.last_check_state(self.metadata, "data"))

    def test_the_last_doc_check_run_is_read(self) -> None:
        self.log_run("doc", "Doc check", "BLOCKED", "r1")
        self.log_run("doc", "Doc check", "PROCEED", "r2")
        self.assertEqual("PROCEED", prep.last_check_state(self.metadata, "doc"))

    def test_a_dataset_relationships_run_does_not_count_as_a_data_check_run(self) -> None:
        """The data log holds more than one check's entries. Only the ones
        stamped check="Data check" answer this question."""
        self.log_run("data", "Data check", "OK", "r1")
        self.log_run("data", "Dataset relationships", "REVIEW", "r2")
        self.assertEqual("OK", prep.last_check_state(self.metadata, "data"))

    def test_the_gate_reads_a_real_pair_of_logs_and_passes(self) -> None:
        self.log_run("data", "Data check", "OK", "r1")
        self.log_run("doc", "Doc check", "PROCEED", "r1")
        self.assertEqual(
            "", prep.readiness_gate(prep.last_check_state(self.metadata, "data"),
                                    prep.last_check_state(self.metadata, "doc")))


class TestTheCLIRefuses(unittest.TestCase):
    """The whole command line, against a real (tiny) survey, no model
    backend, no Stata. Just the gate."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "GEO_2024_LFS"
        (self.survey / "GEO_2024_LFS_V01_M" / "Data" / "Stata").mkdir(parents=True)

    def run_prep(self, extra: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = prep.main([str(self.survey), "--no-chat", "--no-labels",
                              "--no-install", *extra])
        return code, buf.getvalue()

    def test_no_readiness_log_at_all_refuses_with_exit_1(self) -> None:
        code, text = self.run_prep([])
        self.assertEqual(1, code)
        self.assertIn("not run:", text)
        self.assertIn("never run", text)
        self.assertIn("harmonization-readiness", text)

    def test_a_review_state_refuses_and_names_it(self) -> None:
        out_root = self.survey / "Work" / "harmonization-readiness"
        metadata = out_root / "metadata"
        metadata.mkdir(parents=True)
        runlog.RunLog(metadata, "data", "GEO_2024_LFS", run_id="r1").record(
            "run", check="Data check", state="REVIEW")
        runlog.RunLog(metadata, "doc", "GEO_2024_LFS", run_id="r1").record(
            "run", check="Doc check", state="PROCEED")
        code, text = self.run_prep([])
        self.assertEqual(1, code)
        self.assertIn("data-check", text)
        self.assertIn("REVIEW", text)

    def test_force_overrides_and_proceeds(self) -> None:
        code, text = self.run_prep(["--force"])
        self.assertEqual(0, code)
        self.assertIn("--force given, proceeding anyway", text)
        self.assertIn("=== summary ===", text)

    def test_clean_logs_proceed_without_force(self) -> None:
        out_root = self.survey / "Work" / "harmonization-readiness"
        metadata = out_root / "metadata"
        metadata.mkdir(parents=True)
        runlog.RunLog(metadata, "data", "GEO_2024_LFS", run_id="r1").record(
            "run", check="Data check", state="OK")
        runlog.RunLog(metadata, "doc", "GEO_2024_LFS", run_id="r1").record(
            "run", check="Doc check", state="PROCEED")
        code, text = self.run_prep([])
        self.assertEqual(0, code)
        self.assertNotIn("not run:", text)
        self.assertIn("=== summary ===", text)

    def test_the_skip_message_names_its_own_flag_not_the_other_commands(self) -> None:
        """model_steps_plan is shared with harmonization-readiness, whose
        flag is --no-docs. Naming that flag here would send a person
        looking for something this command does not have."""
        code, text = self.run_prep(["--force"])
        self.assertEqual(0, code)
        self.assertIn("--no-labels was given", text)
        self.assertNotIn("--no-docs", text)

    def test_it_writes_into_the_same_metadata_folder_readiness_uses(self) -> None:
        """This fixture has no .dta, so nothing is analyzed and nothing is
        logged; TestDatasetRelationshipsRanAsPartOfPrep proves the log gets
        written when there is something to relate. This test only proves
        the FOLDER is the one readiness already uses."""
        self.run_prep(["--force"])
        out_root = self.survey / "Work" / "harmonization-readiness"
        self.assertTrue((out_root / "metadata").is_dir())


class TestDatasetRelationshipsRanAsPartOfPrep(unittest.TestCase):
    """The last step: a real 12-line survey, one dataset, so the whole
    chain (profiles with whichever engine the machine has, completeness,
    relationships) runs for real and lands in the board."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "GEO_2024_LFS"
        stata = self.survey / "GEO_2024_LFS_V01_M" / "Data" / "Stata"
        stata.mkdir(parents=True)
        rel_tests = str(Path(__file__).resolve().parents[2] / "relationships"
                        / "tests")
        sys.path.insert(0, rel_tests)
        from test_dataset_relationships import person_frame  # noqa: PLC0415

        person_frame().to_stata(stata / "person.dta", write_index=False)
        out_root = self.survey / "Work" / "harmonization-readiness"
        metadata = out_root / "metadata"
        metadata.mkdir(parents=True)
        runlog.RunLog(metadata, "data", "GEO_2024_LFS", run_id="r1").record(
            "run", check="Data check", state="OK")
        runlog.RunLog(metadata, "doc", "GEO_2024_LFS", run_id="r1").record(
            "run", check="Doc check", state="PROCEED")
        self.metadata = metadata

    def test_dataset_relationships_actually_ran_and_wrote_its_files(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = prep.main([str(self.survey), "--no-chat", "--no-labels",
                              "--no-install"])
        self.assertEqual(0, code)
        text = buf.getvalue()
        self.assertIn("dataset relationships", text)
        self.assertTrue((self.metadata / "dataset_relationships.json").is_file())
        self.assertTrue((self.metadata / "dataset_relationships.md").is_file())

    def test_the_run_is_logged_into_the_shared_data_log(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            prep.main([str(self.survey), "--no-chat", "--no-labels", "--no-install"])
        history = runlog.History(self.metadata, "data")
        checks = [e.get("check") for e in history.runs()]
        self.assertIn("Data check", checks)
        self.assertIn("Dataset relationships", checks)


class TestProfilesOnly(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.survey = Path(self.tmp.name) / "GEO_2024_LFS"
        (self.survey / "Data" / "Stata").mkdir(parents=True)

    def test_only_profiles_run_without_readiness_model_stata_or_chat(self):
        cases = (
            ({"status": "built", "datasets": ["raw.dta"], "workbook": "new.xlsx"},
             0, "ok", "Profile generation completed."),
            ({"status": "failed", "reason": "duplicate category identity"},
             1, "FAIL", "Profile generation failed."),
            ({"status": "no_datasets", "reason": "no .dta in Data/Stata"},
             0, "skip", "Profile generation skipped; no workbook was built."),
        )
        for result, expected_code, mark, ending in cases:
            with self.subTest(status=result["status"]), contextlib.ExitStack() as stack:
                module = mock.Mock()
                module.build.return_value = result
                stack.enter_context(mock.patch.dict(sys.modules, {"build_profiles": module}))
                stack.enter_context(mock.patch.object(prep, "ensure_dependencies"))
                forbidden = [stack.enter_context(mock.patch.object(
                    prep, name, side_effect=AssertionError(f"unexpected {name}")))
                    for name in ("last_check_state", "readiness_gate", "detect_model_backend",
                                 "find_stata", "run_step", "interpretation_pass",
                                 "verify_assembly_pass", "write_labels_to_workbook")]
                launch = stack.enter_context(mock.patch.object(
                    prep.subprocess, "run", side_effect=AssertionError("unexpected child process")))
                output = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                code = prep.main([str(self.survey), "--profiles-only", "--no-install",
                                  "--no-short-paths"])

                self.assertEqual(expected_code, code)
                self.assertIn(ending, output.getvalue())
                self.assertIn("=== summary ===", output.getvalue())
                self.assertEqual([mark], [row[0] for row in prep._PREP_BOARD])
                module.build.assert_called_once_with(
                    self.survey.resolve(), self.survey.resolve() / "Work" / prep.OUT_DIRNAME,
                    "", engine="python")
                for action in (*forbidden, launch):
                    action.assert_not_called()

    def test_conflicting_requested_work_is_rejected_before_any_setup(self):
        for flag in ("--labels-live", "--interpret-live", "--verify-assembly", "--apply-proposed-labels"):
            with self.subTest(flag=flag), \
                    mock.patch.object(prep, "ensure_dependencies") as setup, \
                    mock.patch.object(prep, "build_the_profiles") as build, \
                    contextlib.redirect_stderr(io.StringIO()) as errors:
                with self.assertRaises(SystemExit) as caught:
                    prep.main([str(self.survey), "--profiles-only", flag])
                self.assertEqual(2, caught.exception.code)
                self.assertIn("--profiles-only cannot be combined", errors.getvalue())
                setup.assert_not_called()
                build.assert_not_called()

    def test_fresh_workbook_reaches_python_builder(self):
        module = mock.Mock()
        module.build.return_value = {"status": "built", "datasets": ["raw.dta"], "workbook": "new.xlsx"}
        with mock.patch.dict(sys.modules, {"build_profiles": module}), \
                mock.patch.object(prep, "ensure_dependencies"), \
                contextlib.redirect_stdout(io.StringIO()):
            code = prep.main([str(self.survey), "--profiles-only", "--fresh-workbook",
                              "--no-install", "--no-short-paths"])
        self.assertEqual(0, code)
        self.assertTrue(module.build.call_args.kwargs["fresh_workbook"])
        self.assertEqual("python", module.build.call_args.kwargs["engine"])

    def test_incompatible_workbook_options_fail_before_starting(self):
        for flags in (["--fresh-workbook", "--workbook", "old.xlsx"],
                      ["--apply-proposed-labels"],
                      ["--apply-proposed-labels", "--no-labels"]):
            with self.subTest(flags=flags), mock.patch.object(prep, "ensure_dependencies") as setup, \
                    contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    prep.main([str(self.survey), *flags])
                self.assertEqual(2, caught.exception.code)
                setup.assert_not_called()


class TestFullLabelCompletion(unittest.TestCase):
    """Exercise the full CLI with real workbook writes and no model or Stata."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.survey = Path(self.tmp.name).resolve() / "GEO_2024_LFS"
        self.stata = self.survey / "Data" / "Stata"
        self.stata.mkdir(parents=True)
        for name in ("exact.dta", "gapped.dta"):
            (self.stata / name).write_bytes(b"synthetic fixture; never read")
        self.out = self.survey / "Work" / prep.OUT_DIRNAME
        self.metadata = self.out / "metadata"
        self.book = self.out / "varprofile" / "output" / "geo_harmonizer_workbook.xlsx"
        self.targets = {name: self.metadata / "variable_completeness" / name
                        for name in ("exact", "gapped")}
        self.events = []

    def summary(self, survey, dataset):
        exact = dataset.stem == "exact"
        return {
            "dataset": dataset.relative_to(survey).as_posix(),
            "counts": {"variables": 1, "complete": int(exact),
                       "unresolved": int(not exact), "closed_by_exact_source": int(exact),
                       "partially_recovered": 0},
            "variables": [{
                "variable": "age", "status": "complete" if exact else "no_variable_label",
                "needs_variable_label": not exact,
                "resolution_kind": "exact" if exact else None,
                "proposed_variable_label": "Age from import script" if exact else None,
                "variable_label_source": "Data/import.do:10" if exact else None,
            }],
        }

    def run_full(self, *, proposal_fails=False, adapter_fails=False):
        import openpyxl

        with mock.patch.object(sys, "path", [str(prep.CODES / "varprofile"), *sys.path]):
            import propose_from_documents

        def build(survey, output, stata, **kwargs):
            self.events.append("profile")
            self.assertTrue(kwargs["fresh_workbook"])
            self.assertEqual("python", kwargs["engine"])
            self.book.parent.mkdir(parents=True)
            book = openpyxl.Workbook()
            sheet = book.active
            sheet.title = "raw_variable_profile"
            sheet.append(["source_dataset", "variable", "variable_label", "storage_type"])
            sheet.append(["exact.dta", "age", None, "int"])
            sheet.append(["gapped.dta", "age", None, "int"])
            values = book.create_sheet("categorical_values")
            values.append(["source_dataset", "variable", "raw_value", "value_label"])
            book.save(self.book)
            book.close()
            return {"status": "built", "datasets": ["exact.dta", "gapped.dta"],
                    "workbook": str(self.book)}

        def write_summary(summary, target):
            target.mkdir(parents=True, exist_ok=True)
            (target / "variable_completeness.json").write_text(
                json.dumps(summary), encoding="utf-8")

        completeness = mock.Mock()
        completeness.check.side_effect = self.summary
        completeness.output_dir_for.side_effect = (
            lambda dataset, survey, output, several: output / dataset.stem)
        completeness.write_reports.side_effect = write_summary
        completeness.write_apply_labels_do.return_value = None
        builder = mock.Mock()
        builder.build.side_effect = build

        def new_adapter(backend):
            self.assertFalse((self.targets["gapped"] / "document_label_proposals.json").exists())
            if adapter_fails:
                raise RuntimeError("current adapter could not start")
            return object()

        def propose(survey, summary_path, target, adapter):
            self.events.append("model")
            self.assertEqual(self.targets["gapped"], target)
            # The previous answer must already be gone when a new call starts.
            self.assertFalse((target / "document_label_proposals.json").exists())
            if proposal_fails:
                raise RuntimeError("current proposal request failed")
            report = {"dataset": "Data/Stata/gapped.dta", "status": "proposals_ready",
                      "proposals_sure": [], "proposals_unsure": [{
                          "variable": "age", "proposed_variable_label": "Age from document"}]}
            (target / "document_label_proposals.json").write_text(
                json.dumps(report), encoding="utf-8")
            return report

        def current_labels():
            book = openpyxl.load_workbook(self.book, read_only=True)
            try:
                rows = book["raw_variable_profile"].iter_rows(values_only=True)
                headers = next(rows)
                return {row[0]: dict(zip(headers, row)) for row in rows}
            finally:
                book.close()

        def relationships(survey, metadata):
            self.events.append("relationships")
            labels = current_labels()
            self.assertEqual("Age from import script", labels["exact.dta"]["variable_label"])
            self.assertEqual("recovered (exact)", labels["exact.dta"]["label_source"])
            self.assertEqual(None if proposal_fails or adapter_fails else "Age from document",
                             labels["gapped.dta"]["variable_label"])
            self.assertEqual(None if proposal_fails or adapter_fails else "proposed (unsure)",
                             labels["gapped.dta"]["label_source"])
            return 0, {"datasets": [], "merge_sets": []}

        old_report = self.targets["gapped"] / "document_label_proposals.json"
        old_report.parent.mkdir(parents=True)
        old_report.write_text(json.dumps({
            "dataset": "Data/Stata/gapped.dta", "proposals_sure": [{
                "variable": "age", "proposed_variable_label": "STALE LABEL"}],
            "proposals_unsure": [],
        }), encoding="utf-8")
        with mock.patch.dict(sys.modules, {"build_profiles": builder, "completeness": completeness}), \
                mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "last_check_state", side_effect=lambda m, w: prep.CLEAN_STATE[w]), \
                mock.patch.object(prep, "detect_model_backend", return_value="anthropic"), \
                mock.patch.object(propose_from_documents, "build_adapter", side_effect=new_adapter), \
                mock.patch.object(propose_from_documents, "run", side_effect=propose) as model, \
                mock.patch.object(prep, "write_labels_to_workbook", wraps=prep.write_labels_to_workbook) as writer, \
                mock.patch.object(prep, "_run_relationships", side_effect=relationships), \
                mock.patch.object(prep, "interpretation_pass") as interpretation, \
                mock.patch.object(prep, "verify_assembly_pass") as verify, \
                mock.patch.object(prep, "find_stata", side_effect=AssertionError("no Stata launch")), \
                mock.patch.object(prep.subprocess, "run", side_effect=AssertionError("no subprocess")), \
                mock.patch.object(prep.ui, "ask", side_effect=AssertionError("no keyboard")), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            code = prep.main([str(self.survey), "--fresh-workbook", "--labels-live",
                              "--apply-proposed-labels", "--interpret-live", "--verify-assembly",
                              "--no-install", "--no-chat", "--no-short-paths"])

        self.assertEqual(["profile", "relationships"] if adapter_fails else
                         ["profile", "model", "relationships"], self.events)
        self.assertEqual(0 if adapter_fails else 1, model.call_count)
        writer.assert_called_once()
        self.assertTrue(writer.call_args.kwargs["apply_proposals"])
        self.assertEqual(frozenset({"variables", "values"}), writer.call_args.kwargs["kinds"])
        self.assertEqual([(self.stata / f"{name}.dta", self.targets[name])
                          for name in ("exact", "gapped")], writer.call_args.args[1])
        self.assertTrue(interpretation.call_args.kwargs["live_flag"])
        self.assertTrue(verify.call_args.kwargs["consented_by_flag"])
        self.assertEqual(b"synthetic fixture; never read", (self.stata / "exact.dta").read_bytes())
        return code, output.getvalue(), old_report

    def test_full_mode_applies_exact_and_model_labels_before_relationships(self):
        code, screen, _ = self.run_full()
        self.assertEqual(0, code)
        self.assertIn("2 labels written (0 sure, 1 unsure, 1 exact)", screen)
        self.assertIn("D01", screen)
        self.assertIn("D02", screen)
        self.assertNotIn("variable(s) without a label:", screen)
        report = (self.metadata / "label-summary.md").read_text()
        self.assertIn("exact.dta", report)
        self.assertIn("gapped.dta", report)

    def test_failed_current_model_call_cannot_apply_its_previous_report(self):
        code, screen, old_report = self.run_full(proposal_fails=True)
        self.assertEqual(1, code)
        self.assertFalse(old_report.exists())
        self.assertIn("FAIL", screen)
        self.assertIn("current proposal request failed",
                      (self.metadata / "label-summary.md").read_text())
        self.assertNotIn("STALE LABEL", screen)

    def test_failed_adapter_startup_cannot_apply_previous_model_report(self):
        code, screen, old_report = self.run_full(adapter_fails=True)
        self.assertEqual(1, code)
        self.assertFalse(old_report.exists())
        self.assertIn("current adapter could not start", screen)
        self.assertNotIn("STALE LABEL", screen)


class TestSimpleGapBlocks(unittest.TestCase):
    """The two basic questions, answered with names. These tests
    supersede the one-day-old tier tests: Angelo simplified the spec
    to the two independent gap lists, so the tier grouping went."""

    def _summary(self, records):
        return {"variables": records}

    def test_the_two_gaps_are_independent_and_can_overlap(self):
        no_label, no_cats, encode = prep.simple_gap_blocks(self._summary([
            {"variable": "both", "needs_variable_label": True,
             "needs_value_labels": True, "status": "no_variable_label",
             "unlabelled_count": 3, "observed_count": 5},
            {"variable": "only_label", "needs_variable_label": True,
             "status": "no_variable_label"},
            {"variable": "fine", "status": "complete"},
        ]))
        self.assertEqual(["both", "only_label"], no_label)
        self.assertEqual(["both (3 of 5 codes)"], no_cats)
        self.assertEqual([], encode)

    def test_a_text_coded_variable_goes_to_encode_not_categories(self):
        no_label, no_cats, encode = prep.simple_gap_blocks(self._summary([
            {"variable": "sex_str", "needs_value_labels": True,
             "status": "string_coded"},
        ]))
        self.assertEqual([], no_cats,
                         "encoding is its own fix, not a label gap")
        self.assertEqual(["sex_str"], encode)

    def test_text_storage_is_visible_when_a_variable_label_is_also_missing(self):
        no_label, no_cats, text = prep.simple_gap_blocks(self._summary([
            {"variable": "area_code", "status": "no_variable_label",
             "needs_variable_label": True, "needs_encoding": True},
        ]))
        self.assertEqual(["area_code"], no_label)
        self.assertEqual([], no_cats)
        self.assertEqual(["area_code"], text)

    def test_the_named_line_caps_at_eight_and_counts_the_rest(self):
        line = prep._named_line("lfs.dta", "variable(s) without a label",
                                [f"v{i}" for i in range(1, 13)])
        self.assertIn("12 variable(s) without a label", line)
        self.assertIn("v8", line)
        self.assertNotIn("v9", line)
        self.assertIn("and 4 more in the report", line)


class TestCurrentRunResults(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.survey = Path(self.tmp.name) / "SVY"
        (self.survey / "Data" / "Stata").mkdir(parents=True)
        self.metadata = self.survey / "Work" / prep.OUT_DIRNAME / "metadata"
        self.metadata.mkdir(parents=True)

    def seed_old_results(self):
        for name in (*prep.RELATIONSHIP_OUTPUTS, prep.INTERPRETATION_JSON,
                     prep.INTERPRETATION_MD, prep.HYPOTHESES_JSON):
            (self.metadata / name).write_text("old result")
        (self.metadata / "data_log.jsonl").write_text("history\n")
        (self.metadata / "interpretation_answers.json").write_text("cache")

    def run_main(self, stepper, *, profile_mark="ok", chat=False,
                 interpretation=None):
        output = io.StringIO()
        interpreter = interpretation or mock.Mock()
        verifier = mock.Mock()
        self.workbook_writer = mock.Mock()
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "last_check_state", side_effect=lambda m, w: prep.CLEAN_STATE[w]), \
                mock.patch.object(prep, "detect_model_backend", return_value="anthropic"), \
                mock.patch.object(prep, "build_the_profiles", side_effect=lambda *a: prep.board_row(profile_mark, "variable and categories profile", "fixture")), \
                mock.patch.object(prep, "run_step", side_effect=stepper), \
                mock.patch.object(prep, "interpretation_pass", interpreter), \
                mock.patch.object(prep, "verify_assembly_pass", verifier), \
                mock.patch.object(prep, "write_labels_to_workbook", self.workbook_writer), \
                mock.patch.object(prep.subprocess, "run", return_value=mock.Mock(returncode=0)), \
                contextlib.redirect_stdout(output):
            args = [str(self.survey), "--no-labels", "--interpret-live", "--no-install"]
            code = prep.main(args + ([] if chat else ["--no-chat"]))
        return code, output.getvalue(), interpreter, verifier

    def empty_success(self, *args):
        (self.metadata / "dataset_relationships.json").write_text(
            json.dumps({"datasets": [], "merge_sets": []}))
        return 0

    def test_failed_relationships_remove_stale_and_partial_outputs_and_block_dependents(self):
        self.seed_old_results()

        def fail(*args):
            (self.metadata / prep.VERIFY_DO_NAME).write_text("partial new output")
            return 7

        code, screen, interpreter, verifier = self.run_main(fail)
        self.assertEqual(1, code)
        interpreter.assert_not_called()
        verifier.assert_not_called()
        for name in (*prep.RELATIONSHIP_OUTPUTS, prep.INTERPRETATION_JSON,
                     prep.INTERPRETATION_MD, prep.HYPOTHESES_JSON):
            self.assertFalse((self.metadata / name).exists(), name)
        self.assertEqual("history\n", (self.metadata / "data_log.jsonl").read_text())
        self.assertEqual("cache", (self.metadata / "interpretation_answers.json").read_text())
        self.assertIn("failed step", screen)
        self.assertNotIn("Done.", screen)

    def test_exit_zero_without_a_fresh_report_is_a_failure(self):
        self.seed_old_results()
        code, _, interpreter, verifier = self.run_main(lambda *a: 0)
        self.assertEqual(1, code)
        interpreter.assert_not_called()
        verifier.assert_not_called()

    def test_profile_failure_survives_successful_later_steps_and_chat(self):
        for chat in (False, True):
            with self.subTest(chat=chat):
                code, screen, _, _ = self.run_main(self.empty_success,
                                                  profile_mark="FAIL", chat=chat)
                self.assertEqual(1, code)
                self.assertIn("variable and categories profile", screen)
                self.assertIn("1 failed step", screen)

    def test_failed_profile_refresh_does_not_offer_writes_into_retained_workbook(self):
        workbook = self.metadata.parent / "prior_workbook.xlsx"
        workbook.write_bytes(b"previous successful workbook")
        code, screen, _, _ = self.run_main(self.empty_success, profile_mark="FAIL")
        self.assertEqual(1, code)
        self.workbook_writer.assert_not_called()
        self.assertEqual(b"previous successful workbook", workbook.read_bytes())
        self.assertIn("existing workbook was left unchanged", screen)

    def test_review_and_declines_are_success_and_previous_run_failure_does_not_leak(self):
        self.run_main(self.empty_success, profile_mark="FAIL")

        def review(*args, **kwargs):
            prep.board_row("review", prep.INTERPRET_STEP, "a hypothesis was rejected")
            prep.board_row("skip", "optional step", "not confirmed")

        code, screen, _, _ = self.run_main(self.empty_success, interpretation=review)
        self.assertEqual(0, code)
        self.assertNotIn("failed step", screen)
        self.assertIn("need review", screen)

    def test_partial_completeness_failure_is_not_just_a_review(self):
        mark, text = prep.completeness_row({"unresolved": 2, "failed": 1}, 3)
        self.assertEqual("FAIL", mark)
        self.assertIn("1 failed", text)
        self.assertEqual("review", prep.completeness_row(
            {"unresolved": 2, "failed": 0}, 3)[0])

    def test_partial_completeness_execution_failure_changes_the_pipeline_exit(self):
        import completeness

        (self.survey / "Data" / "Stata" / "unreadable.dta").write_text("fixture")
        (self.survey / "Data" / "Stata" / "good.dta").write_text("fixture")

        def check(survey, dataset):
            if dataset.name == "unreadable.dta":
                raise ValueError("unreadable fixture")
            return {"counts": {"variables": 1, "complete": 1, "unresolved": 0,
                               "closed_by_exact_source": 0, "partially_recovered": 0}}

        with mock.patch.object(completeness, "check", side_effect=check), \
                mock.patch.object(completeness, "write_reports"), \
                mock.patch.object(completeness, "write_apply_labels_do", return_value=None):
            code, screen, _, _ = self.run_main(self.empty_success)
        self.assertEqual(1, code)
        self.assertIn("1 failed", screen)
        self.assertIn("variable completeness", screen)

    def test_profile_builder_failure_is_in_the_board(self):
        module = mock.Mock()
        module.build.return_value = {"status": "failed", "reason": "one file unreadable"}
        prep._PREP_BOARD.clear()
        with mock.patch.dict(sys.modules, {"build_profiles": module}), \
                mock.patch.object(prep, "find_stata", return_value=(None, "")), \
                contextlib.redirect_stdout(io.StringIO()):
            prep.build_the_profiles(self.survey, self.metadata.parent)
        self.assertEqual("FAIL", prep._PREP_BOARD[-1][0])
        self.assertIn("unreadable", prep._PREP_BOARD[-1][2])

    def test_profile_failure_never_discovers_or_falls_back_to_stata(self):
        module = mock.Mock()
        module.build.return_value = {
            "status": "failed", "reason": "duplicate category identity",
            "log": "profile-build.log",
        }
        prep._PREP_BOARD.clear()
        output = io.StringIO()
        with mock.patch.dict(sys.modules, {"build_profiles": module}), \
                mock.patch.object(prep, "find_stata", side_effect=AssertionError("no Stata discovery")), \
                contextlib.redirect_stdout(output):
            prep.build_the_profiles(self.survey, self.metadata.parent)

        module.build.assert_called_once_with(self.survey, self.metadata.parent, "", engine="python")
        self.assertEqual("FAIL", prep._PREP_BOARD[-1][0])
        self.assertIn("duplicate category identity", output.getvalue())
        self.assertIn("profile-build.log", output.getvalue())
        self.assertNotIn("trying Stata", output.getvalue())

    def test_profile_success_uses_python_and_forwards_durable_output_root(self):
        module = mock.Mock()
        module.build.return_value = {
            "status": "built", "datasets": ["data.dta"], "workbook": "current.xlsx",
        }
        short = self.survey / "short"
        durable = self.metadata.parent
        prep._PREP_BOARD.clear()
        with mock.patch.dict(sys.modules, {"build_profiles": module}), \
                mock.patch.object(prep, "find_stata", side_effect=AssertionError("no Stata discovery")), \
                contextlib.redirect_stdout(io.StringIO()):
            prep.build_the_profiles(self.survey, short, durable)

        module.build.assert_called_once_with(self.survey, short, "", engine="python",
                                             durable_out_root=durable)
        self.assertEqual("ok", prep._PREP_BOARD[-1][0])


# ---------------------------------------------------------------------------
# the agentic prep additions: the applicability pass, the assembly agent,
# the four flags, the window gates, and the write-assembly amendment
# ---------------------------------------------------------------------------

import importlib.util  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402
import types  # noqa: E402

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

REPO_ROOT = Path(__file__).resolve().parents[3]
BASE_COMMIT = "309d473"

DO_TAIL = ("* When you agree with all of the above:\n"
           '* save "assembled_survey.dta", replace\n')


def _dummy_survey(root: Path, datasets: int) -> tuple[Path, Path]:
    """A survey skeleton with N unreadable .dta and a metadata folder."""
    survey = root / "AGT_2026_LFS"
    stata = survey / "AGT_2026_LFS_V01_M" / "Data" / "Stata"
    stata.mkdir(parents=True)
    for i in range(datasets):
        (stata / f"part{i}.dta").write_bytes(b"dta fixture; never read")
    metadata = survey / "Work" / "harmonization-readiness" / "metadata"
    metadata.mkdir(parents=True)
    return survey, metadata


def _log_entries(metadata: Path) -> list[dict]:
    path = metadata / "data_log.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def _consents(metadata: Path) -> list[dict]:
    return [e for e in _log_entries(metadata) if e.get("kind") == "consent"]


def _board_rows(step: str) -> list[tuple]:
    return [row for row in prep._PREP_BOARD if row[1] == step]


class TestNewFlags(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.survey = Path(self.tmp.name) / "GEO_2024_LFS"
        (self.survey / "Data" / "Stata").mkdir(parents=True)

    def test_profiles_only_refuses_each_new_live_flag(self):
        for flag in ("--applicability-live", "--assemble-live",
                     "--write-assembly"):
            with self.subTest(flag=flag), \
                    mock.patch.object(prep, "ensure_dependencies") as setup, \
                    contextlib.redirect_stderr(io.StringIO()) as errors:
                with self.assertRaises(SystemExit) as caught:
                    prep.main([str(self.survey), "--profiles-only", flag])
                self.assertEqual(2, caught.exception.code)
                self.assertIn("--profiles-only cannot be combined",
                              errors.getvalue())
                setup.assert_not_called()

    def test_the_off_flags_are_compatible_with_profiles_only(self):
        module = mock.Mock()
        module.build.return_value = {"status": "built",
                                     "datasets": ["raw.dta"],
                                     "workbook": "new.xlsx"}
        with mock.patch.dict(sys.modules, {"build_profiles": module}), \
                mock.patch.object(prep, "ensure_dependencies"), \
                contextlib.redirect_stdout(io.StringIO()):
            code = prep.main([str(self.survey), "--profiles-only",
                              "--no-applicability", "--no-assemble",
                              "--no-install", "--no-short-paths"])
        self.assertEqual(0, code)

    def test_the_new_flags_are_tri_state_with_none_defaults(self):
        captured = []

        def grab(args, *rest):
            captured.append(args)
            return 0

        cases = (
            ([], None, None, False),
            (["--applicability-live", "--assemble-live", "--write-assembly"],
             True, True, True),
            (["--no-applicability", "--no-assemble"], False, False, False),
        )
        for extra, applicability, assemble, write in cases:
            with self.subTest(extra=extra), \
                    mock.patch.object(prep, "_run_prep", side_effect=grab), \
                    mock.patch.object(prep, "ensure_dependencies"), \
                    contextlib.redirect_stdout(io.StringIO()):
                prep.main([str(self.survey), "--no-install",
                           "--no-short-paths", *extra])
            args = captured[-1]
            self.assertIs(applicability, args.applicability_live)
            self.assertIs(assemble, args.assemble_live)
            self.assertIs(write, args.write_assembly)


class TestStageGates(unittest.TestCase):
    """Both directions: the gate refuses below its sum and admits above."""

    def test_agent_gate_refuses_below_its_sum_with_both_numbers(self):
        """The approved window: 30 min session + 35 min emission + 1
        min margin = 66 minutes. The old 61-minute assertion moved with
        the approved caps; this is a declared test change."""
        now = time.perf_counter()
        refusal = prep.agent_budget_refusal(
            now, environ={"GLD_RUN_TIMEOUT_SECONDS": "3600"})
        self.assertEqual("59 minutes remain, the stage needs 66", refusal)

    def test_agent_gate_admits_above_its_sum(self):
        now = time.perf_counter()
        self.assertEqual("", prep.agent_budget_refusal(
            now, environ={"GLD_RUN_TIMEOUT_SECONDS": "4000"}))

    def test_no_budget_variable_never_refuses(self):
        now = time.perf_counter()
        self.assertEqual("", prep.agent_budget_refusal(now, environ={}))
        self.assertEqual("", prep.agent_budget_refusal(
            now, environ={"GLD_RUN_TIMEOUT_SECONDS": "not a number"}))

    def test_stage1_gate_needs_two_minutes_per_pending_call(self):
        now = time.perf_counter()
        refusal = prep.stage_budget_refusal(
            now, 3 * prep.APPLICABILITY_SECONDS_PER_CALL,
            environ={"GLD_RUN_TIMEOUT_SECONDS": "300"})
        self.assertEqual("4 minutes remain, the stage needs 6", refusal)
        self.assertEqual("", prep.stage_budget_refusal(
            now, 3 * prep.APPLICABILITY_SECONDS_PER_CALL,
            environ={"GLD_RUN_TIMEOUT_SECONDS": "800"}))


class TestApplicabilitySweepPass(unittest.TestCase):
    """The sweep pass: run_sweep replaces run_applicability, the pass
    returns the triage, and the workbook write moved to the finalize
    step. The consent tests keep their old assertions; the pass keeps
    the same consent, gate and stale-removal behaviour."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.survey, self.metadata = _dummy_survey(Path(self.tmp.name), 2)
        prep._PREP_BOARD.clear()

    def seed_stale(self):
        for name in prep.APPLICABILITY_OUTPUTS:
            (self.metadata / name).write_text("stale", encoding="utf-8")

    def fake_module(self, result):
        return types.SimpleNamespace(
            build_adapter=mock.Mock(return_value=object()),
            run_sweep=mock.Mock(return_value=result),
            run_applicability=mock.Mock(side_effect=AssertionError(
                "the split mode must call run_sweep, not the one-shot")))

    def ready_triage(self):
        return {
            "kind": "applicability_triage",
            "status": "applicability_ready",
            "counts": {"concepts": 5, "closed": 2, "provisional": 1,
                       "open": 2, "datasets": 2},
            "calls_made": 2, "cache_hits": 1,
            "calls": [{"input_tokens": 100, "output_tokens": 20}],
            "concepts": [
                {"concept": "VAR-age", "status": "closed",
                 "acceptance": {"dataset": "part0.dta", "variable": "age",
                                "certainty": "sure", "companions": [],
                                "also_plausible": []}},
                {"concept": "VAR-wage", "status": "provisional",
                 "acceptance": {"dataset": "part1.dta", "variable": "wage",
                                "certainty": "unsure", "companions": [],
                                "also_plausible": []}},
                {"concept": "VAR-urban", "status": "open",
                 "acceptance": None},
            ],
            "failures": [], "conflicts": [], "skipped_datasets": [],
        }

    def run_pass(self, *, live_flag, backend="anthropic", fake=None,
                 ask=None, environ=None, run_started=None):
        stack = contextlib.ExitStack()
        with stack:
            if fake is not None:
                stack.enter_context(mock.patch.dict(
                    sys.modules, {"variable_applicability": fake}))
            if ask is None:
                stack.enter_context(mock.patch.object(
                    prep.ui, "ask",
                    side_effect=AssertionError("no question expected")))
            else:
                stack.enter_context(mock.patch.object(
                    prep, "_keyboard_available", return_value=True))
                stack.enter_context(mock.patch.object(
                    prep.ui, "ask", side_effect=ask))
            self.panel = stack.enter_context(mock.patch.object(
                prep.ui, "confirm_panel"))
            stack.enter_context(mock.patch.dict(
                os.environ, environ or {}, clear=False))
            if environ is not None and "GLD_RUN_TIMEOUT_SECONDS" not in environ:
                os.environ.pop("GLD_RUN_TIMEOUT_SECONDS", None)
            output = stack.enter_context(
                contextlib.redirect_stdout(io.StringIO()))
            triage = prep.applicability_sweep_pass(
                self.survey, self.metadata, backend,
                live_flag=live_flag, label_gaps=[],
                run_started=(run_started if run_started is not None
                             else time.perf_counter()))
        return triage, output.getvalue()

    def test_no_applicability_skips_and_removes_stale_outputs(self):
        self.seed_stale()
        triage, _ = self.run_pass(live_flag=False)
        self.assertIsNone(triage)
        for name in prep.APPLICABILITY_OUTPUTS:
            self.assertFalse((self.metadata / name).exists(), name)
        rows = _board_rows(prep.APPLICABILITY_STEP)
        self.assertEqual([("skip", "--no-applicability was given")],
                         [(r[0], r[2]) for r in rows])

    def test_the_stale_outputs_include_the_triage(self):
        self.assertIn("applicability_triage.json",
                      prep.APPLICABILITY_OUTPUTS)

    def test_no_backend_is_a_skip_without_the_flag_and_a_fail_with_it(self):
        triage, _ = self.run_pass(live_flag=None, backend=None)
        self.assertIsNone(triage)
        self.assertEqual("skip", _board_rows(prep.APPLICABILITY_STEP)[-1][0])
        triage, _ = self.run_pass(live_flag=True, backend=None)
        self.assertIsNone(triage)
        self.assertEqual("FAIL", _board_rows(prep.APPLICABILITY_STEP)[-1][0])

    def test_gate_refusal_prints_both_numbers_and_makes_no_call(self):
        fake = self.fake_module(self.ready_triage())
        triage, out = self.run_pass(
            live_flag=True, fake=fake,
            environ={"GLD_RUN_TIMEOUT_SECONDS": "100"},
            run_started=time.perf_counter())
        self.assertIsNone(triage)
        self.assertIn("minutes remain, the stage needs 4", out)
        row = _board_rows(prep.APPLICABILITY_STEP)[-1]
        self.assertEqual("skip", row[0])
        self.assertIn("the stage needs 4", row[2])
        fake.run_sweep.assert_not_called()

    def test_the_flag_is_the_consent_and_lands_in_the_runlog(self):
        fake = self.fake_module(self.ready_triage())
        triage, out = self.run_pass(live_flag=True, fake=fake)
        fake.run_sweep.assert_called_once()
        called = fake.run_sweep.call_args.args
        self.assertEqual(self.metadata, called[1])
        self.assertIs(fake.run_sweep.return_value, triage)
        consents = _consents(self.metadata)
        self.assertEqual(1, len(consents))
        self.assertEqual("yes", consents[0]["answer"])
        self.assertEqual("--applicability-live",
                         consents[0].get("consent_source"))
        self.assertIn("paid request", consents[0]["question"])
        self.assertIn("suggest which survey variables can supply GLD fields",
                      consents[0]["question"])
        self.assertIn("2 dataset request(s) attempted; 1 saved answer(s) reused", out)
        self.assertIn("tokens: 100 in, 20 out", out)
        row = _board_rows(prep.APPLICABILITY_STEP)[-1]
        self.assertEqual("review", row[0])
        self.assertIn("2 matched, 1 uncertain, 2 without a match (5 checked)",
                      row[2])

    def test_a_typed_yes_is_logged_and_the_panel_explains_the_search(self):
        fake = self.fake_module(self.ready_triage())
        triage, _ = self.run_pass(live_flag=None, fake=fake, ask=["yes"])
        fake.run_sweep.assert_called_once()
        self.assertIsNotNone(triage)
        consents = _consents(self.metadata)
        self.assertEqual(["yes"], [c["answer"] for c in consents])
        self.assertNotIn("consent_source", consents[0])
        self.panel.assert_called_once()
        body = "\n".join(str(line)
                         for line in self.panel.call_args.args[1])
        self.assertIn("suggest which survey variables can supply GLD fields", body)

    def test_a_typed_no_is_a_logged_decline_and_removes_stale(self):
        self.seed_stale()
        fake = self.fake_module(self.ready_triage())
        triage, _ = self.run_pass(live_flag=None, fake=fake, ask=["no"])
        self.assertIsNone(triage)
        fake.run_sweep.assert_not_called()
        consents = _consents(self.metadata)
        self.assertEqual(["no"], [c["answer"] for c in consents])
        for name in prep.APPLICABILITY_OUTPUTS:
            self.assertFalse((self.metadata / name).exists(), name)
        self.assertEqual("skip", _board_rows(prep.APPLICABILITY_STEP)[-1][0])

    def test_eof_is_an_unlogged_skip(self):
        fake = self.fake_module(self.ready_triage())
        triage, _ = self.run_pass(live_flag=None, fake=fake,
                                  ask=EOFError())
        self.assertIsNone(triage)
        fake.run_sweep.assert_not_called()
        self.assertEqual([], _consents(self.metadata))
        row = _board_rows(prep.APPLICABILITY_STEP)[-1]
        self.assertEqual(("skip", "no keyboard and no flag"),
                         (row[0], row[2]))

    def test_an_unattended_run_asks_no_question_at_all(self):
        """The keyboard probe answers False under a captured stdin, so
        the offer skips before ui.ask is called. The ask mock raises on
        any call."""
        fake = self.fake_module(self.ready_triage())
        triage, _ = self.run_pass(live_flag=None, fake=fake)
        self.assertIsNone(triage)
        fake.run_sweep.assert_not_called()
        self.assertEqual([], _consents(self.metadata))
        self.assertEqual("no keyboard and no flag",
                         _board_rows(prep.APPLICABILITY_STEP)[-1][2])

    def test_all_calls_failed_is_a_board_fail_and_no_workbook_write(self):
        result = self.ready_triage()
        result["status"] = "all_calls_failed"
        result["failures"] = [{"dataset": "part0.dta"},
                              {"dataset": "part1.dta"}]
        fake = self.fake_module(result)
        with mock.patch.object(prep, "_write_applicability_workbook") as writer:
            triage, _ = self.run_pass(live_flag=True, fake=fake)
        # The sweep pass never writes the workbook; that belongs to
        # the finalize step, after the emission.
        writer.assert_not_called()
        self.assertIsNotNone(triage)
        row = _board_rows(prep.APPLICABILITY_STEP)[-1]
        self.assertEqual("FAIL", row[0])
        self.assertIn("failed on all 2 dataset(s)", row[2])

    def test_a_ready_sweep_makes_no_workbook_write_here(self):
        fake = self.fake_module(self.ready_triage())
        with mock.patch.object(prep, "_write_applicability_workbook") as writer:
            triage, _ = self.run_pass(live_flag=True, fake=fake)
        writer.assert_not_called()
        self.assertIsNotNone(triage)

    def test_acceptance_entries_carry_concept_dataset_and_variable(self):
        entries = prep._applicability_acceptances(self.ready_triage())
        self.assertEqual(
            [("VAR-age", "part0.dta", "age"),
             ("VAR-wage", "part1.dta", "wage")],
            [(e["concept"], e["dataset"], e["variable"]) for e in entries])


class TestAssemblyAgentPass(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.survey, self.metadata = _dummy_survey(Path(self.tmp.name), 2)
        prep._PREP_BOARD.clear()

    def seed_stale(self):
        stale = (*prep.AGENT_OUTPUTS, prep.INTERPRETATION_JSON,
                 prep.INTERPRETATION_MD, prep.HYPOTHESES_JSON)
        for name in stale:
            (self.metadata / name).write_text("stale", encoding="utf-8")
        return stale

    def fake_module(self, result):
        return types.SimpleNamespace(
            AGENT_REQUEST_CAP=40, TEST_MERGE_CAP=40, ASSEMBLE_CAP=3,
            AGENT_BUDGET_SECONDS=30 * 60,
            run_session=mock.Mock(return_value=result))

    def submitted_result(self):
        return {
            "status": "submitted", "reason": "", "salvaged": False,
            "requests": 7,
            "usage": {"input_tokens": 1000, "output_tokens": 50},
            "relevance": {
                "files": [
                    {"file": "part0.dta", "ruling": "keep",
                     "evidence": "carries GLD content"},
                    {"file": "part1.dta", "ruling": "bridge",
                     "evidence": "links the person rows"}],
                "keep": ["part0.dta"], "bridge": ["part1.dta"],
                "set_aside": []},
            "hypotheses": [{
                "kind": "merge", "left": "part0.dta", "right": "part1.dta",
                "left_key": ["hhid"], "right_key": ["hhid"],
                "expected": "m:1", "certainty": "sure",
                "evidence": "tested"}],
            "pins": {
                "status": "submitted",
                "pass_through": [{
                    "concept": "VAR-age", "label": "Age",
                    "dataset": "part0.dta", "column": "age",
                    "post_assembly_column": "age",
                    "evidence": "the label", "source": "sweep"}],
                "pinned": [{
                    "concept": "VAR-wage", "dataset": "part0.dta",
                    "column": "wage", "post_assembly_column": "wage",
                    "evidence": "the duplicate column survives",
                    "source": "agent"}],
                "unresolved": []},
            "phases": [
                {"phase": 1, "name": "relevance", "outcome": "ruled",
                 "requests": 1},
                {"phase": 2, "name": "assembly", "outcome": "submitted",
                 "requests": 3},
                {"phase": 3, "name": "pinning", "outcome": "pinned",
                 "requests": 7}],
        }

    def measured_report(self):
        return {
            "datasets": [{"name": "part0.dta", "verdict": "CONSIDER"},
                         {"name": "part1.dta", "verdict": "CONSIDER"}],
            "merge_sets": [{"set": "A", "members": ["part0.dta",
                                                    "part1.dta"]}],
            "issues": [],
            "hypotheses": {"confirmed": 1, "rejected": 0,
                           "lines": ["the merge confirmed"]},
        }

    def run_pass(self, *, live_flag, backend="anthropic", fake=None,
                 ask=None, environ=None, relationships=None,
                 run_started=None, triage=None):
        stack = contextlib.ExitStack()
        with stack:
            if fake is not None:
                stack.enter_context(mock.patch.dict(
                    sys.modules, {"assembly_agent": fake}))
            if ask is None:
                stack.enter_context(mock.patch.object(
                    prep.ui, "ask",
                    side_effect=AssertionError("no question expected")))
            else:
                stack.enter_context(mock.patch.object(
                    prep, "_keyboard_available", return_value=True))
                stack.enter_context(mock.patch.object(
                    prep.ui, "ask", side_effect=ask))
            self.panel = stack.enter_context(mock.patch.object(
                prep.ui, "confirm_panel"))
            stack.enter_context(mock.patch.dict(
                os.environ, environ or {}, clear=False))
            if not environ or "GLD_RUN_TIMEOUT_SECONDS" not in environ:
                os.environ.pop("GLD_RUN_TIMEOUT_SECONDS", None)
            self.relationships = stack.enter_context(mock.patch.object(
                prep, "_run_relationships",
                side_effect=relationships
                or (lambda *a, **k: (0, self.measured_report()))))
            self.recorder = stack.enter_context(mock.patch.object(
                prep, "_record_investigations"))
            output = stack.enter_context(
                contextlib.redirect_stdout(io.StringIO()))
            emitted, session = prep.assembly_agent_pass(
                self.survey, self.metadata, backend,
                live_flag=live_flag,
                run_started=(run_started if run_started is not None
                             else time.perf_counter()),
                triage=triage)
        return emitted, session, output.getvalue()

    def test_no_assemble_removes_every_stale_file_and_takes_the_fallback(self):
        stale = self.seed_stale()
        emitted, session, _ = self.run_pass(live_flag=False)
        self.assertFalse(emitted)
        self.assertIsNone(session)
        for name in stale:
            self.assertFalse((self.metadata / name).exists(), name)
        row = _board_rows(prep.AGENT_STEP)[-1]
        self.assertEqual(("skip", "--no-assemble was given"),
                         (row[0], row[2]))

    def test_fewer_than_two_datasets_skips(self):
        survey, metadata = _dummy_survey(Path(self.tmp.name) / "one", 1)
        with contextlib.redirect_stdout(io.StringIO()):
            emitted, session = prep.assembly_agent_pass(
                survey, metadata, "anthropic", live_flag=None,
                run_started=time.perf_counter())
        self.assertFalse(emitted)
        self.assertIsNone(session)
        self.assertEqual("fewer than 2 datasets",
                         _board_rows(prep.AGENT_STEP)[-1][2])

    def test_gate_refuses_below_its_sum_with_the_printed_numbers(self):
        fake = self.fake_module(self.submitted_result())
        emitted, _, out = self.run_pass(
            live_flag=True, fake=fake,
            environ={"GLD_RUN_TIMEOUT_SECONDS": "3600"},
            run_started=time.perf_counter())
        self.assertFalse(emitted)
        self.assertIn("59 minutes remain, the stage needs 66", out)
        row = _board_rows(prep.AGENT_STEP)[-1]
        self.assertEqual("skip", row[0])
        self.assertEqual("59 minutes remain, the stage needs 66", row[2])
        fake.run_session.assert_not_called()

    def test_gate_admits_above_its_sum(self):
        fake = self.fake_module(self.submitted_result())
        emitted, _, out = self.run_pass(
            live_flag=None, fake=fake, ask=EOFError(),
            environ={"GLD_RUN_TIMEOUT_SECONDS": "4000"},
            run_started=time.perf_counter())
        self.assertFalse(emitted)
        self.assertNotIn("the stage needs 66", out)
        self.assertEqual("no keyboard and no flag",
                         _board_rows(prep.AGENT_STEP)[-1][2])

    def test_a_decline_is_logged_and_takes_the_fallback(self):
        self.seed_stale()
        fake = self.fake_module(self.submitted_result())
        emitted, _, _ = self.run_pass(live_flag=None, fake=fake,
                                      ask=["no"])
        self.assertFalse(emitted)
        fake.run_session.assert_not_called()
        consents = _consents(self.metadata)
        self.assertEqual(["no"], [c["answer"] for c in consents])
        self.assertIn("assembly session", consents[0]["question"])
        for name in prep.AGENT_OUTPUTS:
            self.assertFalse((self.metadata / name).exists(), name)
        self.assertEqual("not confirmed",
                         _board_rows(prep.AGENT_STEP)[-1][2])

    def test_the_consent_panel_states_the_session_caps(self):
        fake = self.fake_module(self.submitted_result())
        self.run_pass(live_flag=None, fake=fake, ask=["no"])
        self.panel.assert_called_once()
        body = "\n".join(str(line)
                         for line in self.panel.call_args.args[1])
        self.assertIn("40 model requests", body)
        self.assertIn("30 minutes of session time", body)
        self.assertIn("relevance, assembly, pinning", body)

    def test_the_real_module_declares_the_approved_caps(self):
        """The panel reads the module's own constants, so the approved
        numbers must stand in the real assembly_agent."""
        module, why_not = prep._load_step_module("assembly_agent",
                                                 "relationships")
        self.assertIsNotNone(module, why_not)
        self.assertEqual(40, module.AGENT_REQUEST_CAP)
        self.assertEqual(30 * 60, module.AGENT_BUDGET_SECONDS)
        question = prep.agent_question(2, module)
        self.assertIn("40 model requests in 30 minutes", question)

    def test_a_submission_emits_and_records_with_the_agent_source(self):
        fake = self.fake_module(self.submitted_result())
        triage = {"concepts": [], "conflicts": []}
        emitted, session, out = self.run_pass(live_flag=True, fake=fake,
                                              triage=triage)
        self.assertTrue(emitted)
        self.assertIs(fake.run_session.return_value, session)
        self.assertIn("7 model request(s) made", out)
        self.assertIn("tokens: 1,000 in, 50 out", out)
        fake.run_session.assert_called_once()
        self.assertEqual("anthropic",
                         fake.run_session.call_args.kwargs["provider"])
        self.assertIs(triage,
                      fake.run_session.call_args.kwargs["triage"])
        hyp_file = self.metadata / prep.AGENT_HYPOTHESES_JSON
        self.assertTrue(hyp_file.is_file())
        payload = json.loads(hyp_file.read_text(encoding="utf-8"))
        self.assertEqual(["agent"],
                         [h["source"] for h in payload["hypotheses"]])
        self.assertEqual(hyp_file,
                         self.relationships.call_args.kwargs["hypotheses"])
        self.assertEqual("agent",
                         self.recorder.call_args.kwargs["source"])
        consents = _consents(self.metadata)
        self.assertEqual("--assemble-live",
                         consents[0].get("consent_source"))
        agent_entries = [e for e in _log_entries(self.metadata)
                         if e.get("kind") == "assembly_agent"]
        self.assertEqual(1, len(agent_entries))
        self.assertEqual(7, agent_entries[0].get("requests"))
        measured = _board_rows(prep.AGENT_MEASURE_STEP)
        self.assertEqual(1, len(measured))
        row = _board_rows(prep.AGENT_STEP)[-1]
        self.assertEqual("ok", row[0])
        self.assertEqual(
            "2 file(s) kept (1 as bridge), 0 set aside; "
            "1 link(s) proven, 1 confirmed, 0 rejected; "
            "1 concept(s) pinned, 1 passed through, 0 unresolved",
            row[2])

    def test_a_set_aside_ruling_is_threaded_into_the_emission(self):
        """The session's ruling reaches the emission as the excluded
        mapping, file name to the agent's stated evidence, and the
        emission board row names the set-aside count."""
        result = self.submitted_result()
        result["relevance"]["files"].append(
            {"file": "part2.dta", "ruling": "set_aside",
             "evidence": "no GLD content and no bridge role"})
        result["relevance"]["set_aside"] = ["part2.dta"]

        def relationships(*args, **kwargs):
            report = self.measured_report()
            report["datasets"].append(
                {"name": "part2.dta", "verdict": "set_aside"})
            report["set_aside"] = [
                {"name": "part2.dta",
                 "reason": "no GLD content and no bridge role"}]
            return 0, report

        fake = self.fake_module(result)
        emitted, session, _ = self.run_pass(live_flag=True, fake=fake,
                                            relationships=relationships)
        self.assertTrue(emitted)
        self.assertIsNotNone(session)
        self.assertEqual(
            {"part2.dta": "no GLD content and no bridge role"},
            self.relationships.call_args.kwargs["excluded"])
        row = _board_rows(prep.AGENT_MEASURE_STEP)[-1]
        self.assertIn("1 set aside by the agent", row[2])

    def test_an_empty_ruling_passes_no_exclusions(self):
        """The other direction: a keep-everything session threads
        nothing, so the emission takes exactly today's child-process
        path."""
        fake = self.fake_module(self.submitted_result())
        emitted, _, _ = self.run_pass(live_flag=True, fake=fake)
        self.assertTrue(emitted)
        self.assertIsNone(self.relationships.call_args.kwargs["excluded"])

    def test_an_unresolved_pin_marks_the_session_row_review(self):
        result = self.submitted_result()
        result["pins"]["unresolved"] = [{
            "concept": "VAR-urban", "reason": "no surviving column",
            "source": "agent"}]
        fake = self.fake_module(result)
        emitted, _, _ = self.run_pass(live_flag=True, fake=fake)
        self.assertTrue(emitted)
        row = _board_rows(prep.AGENT_STEP)[-1]
        self.assertEqual("review", row[0])
        self.assertIn("1 unresolved", row[2])

    def test_agent_failed_takes_the_fallback_with_a_fail_row(self):
        result = self.submitted_result()
        result.update(status="agent_failed", hypotheses=[],
                      reason="the provider failed after 2 retries")
        fake = self.fake_module(result)
        emitted, session, out = self.run_pass(live_flag=True, fake=fake)
        self.assertFalse(emitted)
        self.assertIsNone(session)
        self.relationships.assert_not_called()
        row = _board_rows(prep.AGENT_STEP)[-1]
        self.assertEqual("FAIL", row[0])
        self.assertIn("the provider failed", row[2])
        self.assertIn("The static path runs instead", out)

    def test_agent_empty_takes_the_fallback_without_a_fail(self):
        result = self.submitted_result()
        result.update(status="agent_empty", hypotheses=[],
                      reason="the agent submitted an empty hypothesis list")
        fake = self.fake_module(result)
        emitted, session, _ = self.run_pass(live_flag=True, fake=fake)
        self.assertFalse(emitted)
        self.assertIsNone(session)
        self.relationships.assert_not_called()
        self.assertEqual("ok", _board_rows(prep.AGENT_STEP)[-1][0])

    def test_no_relevance_takes_the_fallback_as_a_review(self):
        result = self.submitted_result()
        result.update(status="no_relevance", hypotheses=[],
                      reason="capped out (time) before a relevance ruling")
        fake = self.fake_module(result)
        emitted, session, out = self.run_pass(live_flag=True, fake=fake)
        self.assertFalse(emitted)
        self.assertIsNone(session)
        self.relationships.assert_not_called()
        row = _board_rows(prep.AGENT_STEP)[-1]
        self.assertEqual("review", row[0])
        self.assertIn("before a relevance ruling", row[2])
        self.assertIn("The static path runs instead", out)

    def test_a_failed_emission_clears_the_hypotheses_and_stays_on_the_agent_path(self):
        fake = self.fake_module(self.submitted_result())
        emitted, session, out = self.run_pass(
            live_flag=True, fake=fake,
            relationships=lambda *a, **k: (5, {}))
        self.assertTrue(emitted)
        # No session comes back: no assembly stands, so the caller
        # finalizes with an empty membership and no pins.
        self.assertIsNone(session)
        self.assertFalse(
            (self.metadata / prep.AGENT_HYPOTHESES_JSON).exists())
        row = _board_rows(prep.AGENT_STEP)[-1]
        self.assertEqual("FAIL", row[0])
        self.assertIn("exited with code 5", row[2])
        self.recorder.assert_not_called()


SEAM_SESSION = {
    "status": "submitted",
    "relevance": {"keep": ["a.dta"], "bridge": ["b.dta"],
                  "set_aside": ["c.dta"], "files": []},
    "hypotheses": [{"kind": "merge", "left": "a.dta", "right": "b.dta",
                    "left_key": ["hhid"], "right_key": ["hhid"]}],
    "pins": {
        "status": "submitted",
        "pass_through": [{"concept": "VAR-age", "dataset": "a.dta",
                          "column": "age_orig",
                          "post_assembly_column": "age",
                          "evidence": "the label", "source": "sweep"}],
        "pinned": [{"concept": "VAR-wage", "dataset": "a.dta",
                    "column": "wage", "post_assembly_column": "wage",
                    "evidence": "the duplicate survives",
                    "source": "agent"}],
        "unresolved": []},
}


class TestSessionHelpers(unittest.TestCase):
    """Pure: the membership and the pins the seam derives."""

    def test_static_membership_takes_multi_sets_and_appended_sets(self):
        report = {
            "merge_sets": [
                {"set": "A", "members": ["hh.dta", "p1.dta"]},
                {"set": "B", "members": ["p2.dta"]},
                {"set": "C", "members": ["lone.dta"]}],
            "appends": [{"sets": ["A", "B"]}],
        }
        self.assertEqual(["hh.dta", "p1.dta", "p2.dta"],
                         prep.static_membership(report))

    def test_static_membership_with_no_assembly_keeps_every_member(self):
        report = {"merge_sets": [{"set": "A", "members": ["only.dta"]}],
                  "appends": []}
        self.assertEqual(["only.dta"], prep.static_membership(report))

    def test_static_membership_of_an_empty_report_is_empty(self):
        self.assertEqual([], prep.static_membership({}))

    def test_session_membership_is_keep_plus_bridge_with_renames(self):
        membership = prep.session_membership(SEAM_SESSION)
        self.assertEqual(["a.dta", "b.dta"], membership["datasets"])
        self.assertEqual([{"in": "a.dta", "from": "age_orig",
                           "to": "age"}], membership["renames"])

    def test_session_pins_are_the_agent_pins_under_post_names(self):
        self.assertEqual(
            [{"concept": "VAR-wage", "column": "wage",
              "dataset": "a.dta", "evidence": "the duplicate survives"}],
            prep.session_pins(SEAM_SESSION))

    def test_session_row_names_the_three_phases(self):
        mark, finding = prep.session_row(SEAM_SESSION, 1, 0)
        self.assertEqual("ok", mark)
        self.assertEqual(
            "2 file(s) kept (1 as bridge), 1 set aside; "
            "1 link(s) proven, 1 confirmed, 0 rejected; "
            "1 concept(s) pinned, 1 passed through, 0 unresolved",
            finding)

    def test_session_row_needs_review_without_a_confirmed_link(self):
        self.assertEqual("review", prep.session_row(SEAM_SESSION, 0, 1)[0])

    def test_session_exclusions_map_each_set_aside_file_to_its_evidence(self):
        session = {"relevance": {"files": [
            {"file": "a.dta", "ruling": "keep",
             "evidence": "carries GLD content"},
            {"file": "c.dta", "ruling": "set_aside",
             "evidence": "duplicate coverage"}],
            "set_aside": ["c.dta"]}}
        self.assertEqual({"c.dta": "duplicate coverage"},
                         prep.session_exclusions(session))

    def test_session_exclusions_cover_a_bare_name_with_a_plain_fallback(self):
        # SEAM_SESSION's relevance carries the set_aside list but no
        # files entries. The exclusion still happens, with an honest
        # placeholder where the evidence should be.
        self.assertEqual({"c.dta": "no recorded evidence"},
                         prep.session_exclusions(SEAM_SESSION))

    def test_session_exclusions_of_a_keep_everything_ruling_are_empty(self):
        session = {"relevance": {"files": [
            {"file": "a.dta", "ruling": "keep",
             "evidence": "carries GLD content"}],
            "set_aside": []}}
        self.assertEqual({}, prep.session_exclusions(session))
        self.assertEqual({}, prep.session_exclusions({}))


class TestRelationshipsScreenSetAside(unittest.TestCase):
    """The emission board row, in both directions: a set_aside verdict
    is counted and named; without one the wording is today's, byte for
    byte. A set-aside file never turns the mark to review, because the
    session already decided it."""

    def setUp(self):
        prep._PREP_BOARD.clear()

    @staticmethod
    def report(*verdicts):
        return {"datasets": [{"name": f"d{i}.dta", "verdict": verdict}
                             for i, verdict in enumerate(verdicts)],
                "issues": []}

    def test_a_set_aside_verdict_lands_in_the_finding(self):
        prep.relationships_screen(
            0, self.report("CONSIDER", "CONSIDER", "set_aside"),
            prep.AGENT_MEASURE_STEP)
        row = _board_rows(prep.AGENT_MEASURE_STEP)[-1]
        self.assertEqual("ok", row[0])
        self.assertEqual("3 datasets, 0 to dismiss, 0 superseded, "
                         "0 issue(s), 1 set aside by the agent", row[2])

    def test_without_a_set_aside_the_wording_is_unchanged(self):
        prep.relationships_screen(
            0, self.report("CONSIDER", "DISMISS"),
            "dataset relationships")
        row = _board_rows("dataset relationships")[-1]
        self.assertEqual("review", row[0])
        self.assertEqual("2 datasets, 1 to dismiss, 0 superseded, "
                         "0 issue(s)", row[2])


class TestExcludedEmission(unittest.TestCase):
    """_run_relationships with the session's set-aside mapping. With
    the mapping the emission runs in process, because only analyze()
    takes it; without the mapping the child process runs, exactly as
    before (TestFlagsOffByteIdentity proves those bytes)."""

    def test_the_mapping_reaches_the_report_and_the_do_files(self):
        from prep_fixtures import make_mini_survey  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            built = make_mini_survey(Path(tmp))
            survey = built["survey"].resolve()
            metadata = survey / "Work" / prep.OUT_DIRNAME / "metadata"
            metadata.mkdir(parents=True, exist_ok=True)
            with contextlib.redirect_stdout(io.StringIO()):
                code, report = prep._run_relationships(
                    survey, metadata,
                    excluded={"persons_visit2.dta":
                              "ruled duplicate coverage"})
            self.assertEqual(0, code)
            rows = {d["name"]: d for d in report["datasets"]}
            self.assertEqual("set_aside",
                             rows["persons_visit2.dta"]["verdict"])
            self.assertEqual([{"name": "persons_visit2.dta",
                               "reason": "ruled duplicate coverage"}],
                             report["set_aside"])
            for name in (prep.PROPOSED_DO_NAME, prep.VERIFY_DO_NAME):
                text = (metadata / name).read_text(encoding="utf-8")
                self.assertNotIn("persons_visit2", text, name)
            # The report on disk is the returned one, and the run
            # entry landed in the shared data log, as the child's does.
            on_disk = json.loads(
                (metadata / "dataset_relationships.json")
                .read_text(encoding="utf-8"))
            self.assertEqual(report, on_disk)
            entries = [e for e in _log_entries(metadata)
                       if e.get("check") == "Dataset relationships"]
            self.assertEqual(1, len(entries))
            self.assertEqual(3, entries[0].get("files"))
            self.assertEqual(2, entries[0].get("considered"))

    def test_the_seam_chooses_the_path_by_the_mapping(self):
        """Both directions of the choice: without a mapping the child
        process runs with exactly today's command line; with one the
        in-process emission runs and no child is started."""
        with tempfile.TemporaryDirectory() as tmp:
            survey, metadata = _dummy_survey(Path(tmp), 2)
            with mock.patch.object(prep, "run_step",
                                   return_value=1) as child, \
                    mock.patch.object(
                        prep, "_emit_relationships_in_process",
                        return_value=1) as in_process, \
                    contextlib.redirect_stdout(io.StringIO()):
                prep._run_relationships(survey, metadata)
                prep._run_relationships(survey, metadata, excluded=None)
                prep._run_relationships(survey, metadata, excluded={})
            self.assertEqual(3, child.call_count)
            in_process.assert_not_called()
            expected_cmd = [
                str(prep.CODES / "relationships"
                    / "dataset_relationships.py"),
                str(survey), "--out", str(metadata)]
            for called in child.call_args_list:
                self.assertEqual(expected_cmd, called.args[1])
            with mock.patch.object(prep, "run_step") as child, \
                    mock.patch.object(
                        prep, "_emit_relationships_in_process",
                        return_value=1) as in_process, \
                    contextlib.redirect_stdout(io.StringIO()):
                prep._run_relationships(
                    survey, metadata, excluded={"part1.dta": "why"})
            child.assert_not_called()
            in_process.assert_called_once()


class TestFinalizePass(unittest.TestCase):
    """The finalize pass over a mocked module: the board row appears
    when a concept was reopened or a pin was dropped, the workbook
    phrase lands on the sweep row otherwise, and no triage means no
    work."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.survey, self.metadata = _dummy_survey(Path(self.tmp.name), 2)
        prep._PREP_BOARD.clear()

    def finalized(self, *, reopened=(), dropped=(), pinned=0,
                  status="applicability_ready"):
        return {
            "status": status,
            "counts": {"concepts": 2, "closed": 1, "provisional": 0,
                       "open": 0, "reopened": len(reopened),
                       "pinned": pinned},
            "concepts": [],
            "membership": {
                "mode": "fallback",
                "datasets": ["part0.dta"],
                "dropped_datasets": ["part1.dta"],
                "renames": [],
                "reopened_out_of_assembly": list(reopened),
                "pins_applied": [], "pins_dropped": list(dropped)},
        }

    def run_finalize(self, triage, membership, pins, *, fake):
        with mock.patch.dict(sys.modules,
                             {"variable_applicability": fake}), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            prep.finalize_applicability_pass(self.survey, self.metadata,
                                             triage, membership, pins)
        return output.getvalue()

    def test_no_triage_means_no_work_and_no_board_row(self):
        fake = types.SimpleNamespace(finalize=mock.Mock(
            side_effect=AssertionError("no finalize without a triage")))
        out = self.run_finalize(None, [], None, fake=fake)
        self.assertEqual("", out)
        self.assertEqual([], _board_rows(prep.FINALIZE_STEP))

    def test_a_reopened_concept_makes_the_review_row(self):
        reopened = [{"concept": "VAR-wage", "dataset": "part1.dta",
                     "variable": "wage", "certainty": "sure",
                     "evidence": "the label"}]
        fake = types.SimpleNamespace(finalize=mock.Mock(
            return_value=self.finalized(reopened=reopened)))
        with mock.patch.object(prep, "_write_applicability_workbook",
                               return_value=""):
            out = self.run_finalize({"concepts": []}, ["part0.dta"],
                                    None, fake=fake)
        fake.finalize.assert_called_once()
        args = fake.finalize.call_args.args
        self.assertEqual(({"concepts": []}, ["part0.dta"], None,
                          self.metadata), args)
        self.assertIn("VAR-wage", out)
        self.assertIn("reopened for review", out)
        row = _board_rows(prep.FINALIZE_STEP)[-1]
        self.assertEqual("review", row[0])
        self.assertIn("1 concept(s) reopened out of the assembly",
                      row[2])

    def test_a_dropped_pin_is_named_and_reviewed(self):
        dropped = [{"pin": "VAR-x -> nope",
                    "note": "names an unknown concept"}]
        fake = types.SimpleNamespace(finalize=mock.Mock(
            return_value=self.finalized(dropped=dropped)))
        with mock.patch.object(prep, "_write_applicability_workbook",
                               return_value=""):
            out = self.run_finalize({"concepts": []}, ["part0.dta"],
                                    [{"concept": "VAR-x"}], fake=fake)
        self.assertIn("pin dropped: VAR-x -> nope", out)
        row = _board_rows(prep.FINALIZE_STEP)[-1]
        self.assertEqual("review", row[0])
        self.assertIn("1 pin(s) dropped", row[2])

    def test_a_clean_finalize_amends_the_sweep_row_with_the_workbook(self):
        prep.board_row("review", prep.APPLICABILITY_STEP,
                       "2 closed, 0 provisional")
        fake = types.SimpleNamespace(finalize=mock.Mock(
            return_value=self.finalized(pinned=1)))
        with mock.patch.object(prep, "_write_applicability_workbook",
                               return_value="3 workbook row(s) filled"):
            self.run_finalize({"concepts": []}, ["part0.dta"], [],
                              fake=fake)
        self.assertEqual([], _board_rows(prep.FINALIZE_STEP))
        row = _board_rows(prep.APPLICABILITY_STEP)[-1]
        self.assertEqual("2 closed, 0 provisional; "
                         "3 workbook row(s) filled", row[2])

    def test_a_failed_finalize_is_a_board_fail(self):
        fake = types.SimpleNamespace(finalize=mock.Mock(
            side_effect=OSError("disk full")))
        out = self.run_finalize({"concepts": []}, [], None, fake=fake)
        self.assertIn("FAILED: OSError", out)
        row = _board_rows(prep.FINALIZE_STEP)[-1]
        self.assertEqual("FAIL", row[0])


class TestPrepSeamWiring(unittest.TestCase):
    """The seam in _run_prep: the integrated order, the fallback
    membership, and the flags."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.survey = Path(self.tmp.name) / "SVY"
        (self.survey / "Data" / "Stata").mkdir(parents=True)
        self.metadata = (self.survey / "Work" / prep.OUT_DIRNAME
                         / "metadata")

    def run_seam(self, *, agent_result, extra=(), triage=None,
                 static_report=None, static_code=0):
        events = []

        def note(name, result=None):
            def side_effect(*args, **kwargs):
                events.append((name, args, kwargs))
                return result
            return side_effect

        def static(*args, **kwargs):
            events.append(("static", args, kwargs))
            if static_code == 0 and static_report is not None:
                self.metadata.mkdir(parents=True, exist_ok=True)
                (self.metadata / "dataset_relationships.json").write_text(
                    json.dumps(static_report), encoding="utf-8")
            return static_code, (static_report or {})

        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "last_check_state",
                                  side_effect=lambda m, w: prep.CLEAN_STATE[w]), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value="anthropic"), \
                mock.patch.object(prep, "build_the_profiles"), \
                mock.patch.object(prep, "applicability_sweep_pass",
                                  side_effect=note("applicability",
                                                   triage)), \
                mock.patch.object(prep, "assembly_agent_pass",
                                  side_effect=note("agent",
                                                   agent_result)), \
                mock.patch.object(prep, "_run_relationships",
                                  side_effect=static), \
                mock.patch.object(prep, "interpretation_pass",
                                  side_effect=note("interpret")), \
                mock.patch.object(prep, "finalize_applicability_pass",
                                  side_effect=note("finalize")), \
                mock.patch.object(prep, "verify_assembly_pass",
                                  side_effect=note("verify")), \
                contextlib.redirect_stdout(io.StringIO()):
            code = prep.main([str(self.survey), "--no-chat", "--no-labels",
                              "--no-install", "--no-short-paths", *extra])
        return code, events

    @staticmethod
    def named(events, name):
        return [(args, kwargs) for step, args, kwargs in events
                if step == name]

    def test_the_agent_path_finalizes_with_the_session_and_verifies(self):
        triage = {"concepts": []}
        code, events = self.run_seam(
            agent_result=(True, dict(SEAM_SESSION)), triage=triage)
        self.assertEqual(0, code)
        self.assertEqual(["applicability", "agent", "finalize", "verify"],
                         [name for name, _, _ in events])
        interpret_rows = _board_rows(prep.INTERPRET_STEP)
        self.assertEqual("the assembly agent ran instead",
                         interpret_rows[-1][2])
        args, _ = self.named(events, "finalize")[0]
        self.assertIs(triage, args[2])
        self.assertEqual({"datasets": ["a.dta", "b.dta"],
                          "renames": [{"in": "a.dta", "from": "age_orig",
                                       "to": "age"}]}, args[3])
        self.assertEqual(prep.session_pins(SEAM_SESSION), args[4])
        agent_args, agent_kwargs = self.named(events, "agent")[0]
        self.assertIs(triage, agent_kwargs["triage"])

    def test_a_failed_agent_emission_finalizes_with_nothing(self):
        code, events = self.run_seam(agent_result=(True, None),
                                     triage={"concepts": []})
        self.assertEqual(0, code)
        args, _ = self.named(events, "finalize")[0]
        self.assertEqual([], args[3])
        self.assertIsNone(args[4])

    def test_the_fallback_finalizes_with_the_static_membership(self):
        report = {"datasets": [], "issues": [],
                  "merge_sets": [{"set": "A",
                                  "members": ["a.dta", "b.dta"]}],
                  "appends": []}
        code, events = self.run_seam(agent_result=(False, None),
                                     triage={"concepts": []},
                                     static_report=report)
        self.assertEqual(0, code)
        self.assertEqual(
            ["applicability", "agent", "static", "interpret",
             "finalize", "verify"],
            [name for name, _, _ in events])
        _, static_kwargs = self.named(events, "static")[0]
        self.assertNotIn("excluded", static_kwargs,
                         "the fallback emission passes no exclusions")
        args, _ = self.named(events, "finalize")[0]
        self.assertEqual(["a.dta", "b.dta"], args[3])
        self.assertIsNone(args[4], "every fallback path passes pins=None")

    def test_a_failed_static_run_finalizes_with_an_empty_membership(self):
        code, events = self.run_seam(agent_result=(False, None),
                                     triage={"concepts": []},
                                     static_code=7)
        self.assertEqual(1, code)
        self.assertEqual([], self.named(events, "interpret"))
        self.assertEqual([], self.named(events, "verify"))
        args, _ = self.named(events, "finalize")[0]
        self.assertEqual([], args[3])
        self.assertIsNone(args[4])

    def test_flags_off_hands_no_triage_to_the_finalize(self):
        report = {"datasets": [], "issues": [], "merge_sets": [],
                  "appends": []}
        _, events = self.run_seam(agent_result=(False, None),
                                  triage=None, static_report=report)
        args, _ = self.named(events, "finalize")[0]
        self.assertIsNone(args[2])

    def test_applicability_receives_label_gaps_and_the_run_clock(self):
        _, events = self.run_seam(
            agent_result=(False, None),
            static_report={"datasets": [], "issues": [],
                           "merge_sets": [], "appends": []})
        _, kwargs = self.named(events, "applicability")[0]
        self.assertIn("label_gaps", kwargs)
        self.assertIn("run_started", kwargs)
        self.assertIsNone(kwargs["live_flag"])

    def test_write_assembly_reaches_the_verification_pass(self):
        for extra, expected in (((), False), (("--write-assembly",), True)):
            with self.subTest(extra=extra):
                _, events = self.run_seam(
                    agent_result=(True, dict(SEAM_SESSION)), extra=extra)
                _, kwargs = self.named(events, "verify")[0]
                self.assertIs(expected, kwargs["write_assembly"])


class TestWriteAssemblyAmendment(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.survey, self.metadata = _dummy_survey(Path(self.tmp.name), 2)
        prep._PREP_BOARD.clear()
        self.do_text = ("* fixture do-file\nversion 16.0\nclear all\n"
                        "merge m:1 hhid using \"part1.dta\"\n\n" + DO_TAIL)
        for name in (prep.PROPOSED_DO_NAME, prep.VERIFY_DO_NAME):
            (self.metadata / name).write_text(self.do_text,
                                              encoding="utf-8")

    def run_verify(self, *, write_assembly):
        with mock.patch.object(prep, "find_stata", return_value=(None, "")), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            prep.verify_assembly_pass(
                self.survey, self.metadata, consented_by_flag=False,
                run_started=time.perf_counter(),
                write_assembly=write_assembly)
        return output.getvalue()

    def test_without_the_flag_the_save_stays_commented_byte_for_byte(self):
        self.run_verify(write_assembly=False)
        for name in (prep.PROPOSED_DO_NAME, prep.VERIFY_DO_NAME):
            self.assertEqual(self.do_text,
                             (self.metadata / name).read_text(
                                 encoding="utf-8"), name)
        self.assertEqual([], _board_rows(prep.WRITE_ASSEMBLY_STEP))
        self.assertFalse((self.metadata.parent / "assembly").exists())

    def test_with_the_flag_both_do_files_carry_the_real_save(self):
        out = self.run_verify(write_assembly=True)
        target = prep.assembly_save_path(self.metadata)
        real_line = f'save "{target.as_posix()}", replace'
        for name in (prep.PROPOSED_DO_NAME, prep.VERIFY_DO_NAME):
            text = (self.metadata / name).read_text(encoding="utf-8")
            self.assertIn(real_line, text, name)
            self.assertNotIn('* save "assembled_survey.dta", replace',
                             text, name)
        self.assertTrue(target.parent.is_dir())
        self.assertIn("assembly", target.parent.name)
        self.assertIn("the save now targets", out)
        row = _board_rows(prep.WRITE_ASSEMBLY_STEP)[-1]
        self.assertEqual("ok", row[0])
        self.assertIn("2 do-file(s) carry the real save", row[2])
        consents = _consents(self.metadata)
        self.assertEqual(["--write-assembly"],
                         [c.get("consent_source") for c in consents])

    def test_the_amendment_is_idempotent(self):
        self.run_verify(write_assembly=True)
        first = {name: (self.metadata / name).read_text(encoding="utf-8")
                 for name in (prep.PROPOSED_DO_NAME, prep.VERIFY_DO_NAME)}
        out = self.run_verify(write_assembly=True)
        for name, text in first.items():
            self.assertEqual(text, (self.metadata / name).read_text(
                encoding="utf-8"), name)
        self.assertIn("already carries the real save", out)

    def test_no_do_files_is_a_skip(self):
        for name in (prep.PROPOSED_DO_NAME, prep.VERIFY_DO_NAME):
            (self.metadata / name).unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            prep.write_assembly_step(self.survey, self.metadata)
        row = _board_rows(prep.WRITE_ASSEMBLY_STEP)[-1]
        self.assertEqual(("skip", "no proposed assembly do-file"),
                         (row[0], row[2]))


class TestSweepOnlyReopen(unittest.TestCase):
    """The fallback proof, with the REAL finalize: a sweep-only run
    (applicability on, assemble off) writes a final file whose
    out-of-membership sure acceptances are reopened, not accepted. The
    static report keeps only part0.dta, and the sweep's sure wage
    acceptance sits in part1.dta, so the weight case cannot ship."""

    TRIAGE = {
        "kind": "applicability_triage",
        "survey": "AGT_2026_LFS",
        "checked_at_utc": "2026-09-16T00:00:00+00:00",
        "status": "applicability_ready",
        "schema_hash": "fixture",
        "scan_order": [
            {"position": 1, "dataset": "part0.dta", "variables": 1,
             "bytes": 10, "outcome": "answered"},
            {"position": 2, "dataset": "part1.dta", "variables": 1,
             "bytes": 10, "outcome": "answered"}],
        "skipped_datasets": [],
        "concepts": [
            {"concept": "age", "module": "DEM", "label": "Age",
             "data_type": "numeric_integer", "status": "closed",
             "acceptance": {"dataset": "part0.dta", "variable": "age",
                            "companions": [], "also_plausible": [],
                            "certainty": "sure",
                            "evidence": "the age label"},
             "provisional_before": None, "later_unsure": [],
             "shape_refusals": []},
            {"concept": "wage", "module": "LAB", "label": "Wage",
             "data_type": "numeric_continuous", "status": "closed",
             "acceptance": {"dataset": "part1.dta", "variable": "wage",
                            "companions": [], "also_plausible": [],
                            "certainty": "sure",
                            "evidence": "the wage label"},
             "provisional_before": None, "later_unsure": [],
             "shape_refusals": []}],
        "derived_skipped": [], "conflicts": [],
        "not_used": {"part0.dta": [], "part1.dta": []},
        "dropped": [], "failures": [],
        "calls_made": 2, "cache_hits": 0, "calls": [],
        "counts": {"concepts": 2, "closed": 2, "provisional": 0,
                   "open": 0, "datasets": 2, "failed_datasets": 0,
                   "not_used": 0, "conflicts": 0},
        "dataset_variables": {"part0.dta": ["age"],
                              "part1.dta": ["wage"]},
        "datasets": {}, "unmatched_concepts": [],
    }

    STATIC_REPORT = {
        "datasets": [
            {"name": "part0.dta", "verdict": "CONSIDER", "why": ""},
            {"name": "part1.dta", "verdict": "DISMISS",
             "why": "a dismissed fixture"}],
        "merge_sets": [{"set": "A", "members": ["part0.dta"]}],
        "appends": [], "issues": [],
    }

    def test_the_out_of_membership_sure_is_reopened_not_accepted(self):
        varprofile = str(prep.CODES / "varprofile")
        if varprofile not in sys.path:
            sys.path.insert(0, varprofile)
        import variable_applicability as real_va  # noqa: PLC0415

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        survey, metadata = _dummy_survey(Path(tmp.name), 2)
        prep._PREP_BOARD.clear()

        fake_va = types.SimpleNamespace(
            build_adapter=mock.Mock(return_value=object()),
            run_sweep=mock.Mock(
                return_value=json.loads(json.dumps(self.TRIAGE))),
            finalize=real_va.finalize)
        comp = mock.Mock()
        comp.check.side_effect = lambda survey_, dataset: {
            "dataset": dataset.name,
            "counts": {"variables": 1, "complete": 1, "unresolved": 0,
                       "closed_by_exact_source": 0,
                       "partially_recovered": 0},
            "variables": []}
        comp.output_dir_for.side_effect = (
            lambda dataset, survey_, output, several: output / dataset.stem)
        comp.write_reports.return_value = None
        comp.write_apply_labels_do.return_value = None

        def static_run(*args, **kwargs):
            (metadata / "dataset_relationships.json").write_text(
                json.dumps(self.STATIC_REPORT), encoding="utf-8")
            return 0

        with mock.patch.dict(sys.modules,
                             {"variable_applicability": fake_va,
                              "completeness": comp}), \
                mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "last_check_state",
                                  side_effect=lambda m, w: prep.CLEAN_STATE[w]), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value="anthropic"), \
                mock.patch.object(prep, "build_the_profiles"), \
                mock.patch.object(prep, "run_step",
                                  side_effect=static_run), \
                mock.patch.object(prep, "find_stata",
                                  return_value=(None, "")), \
                mock.patch.object(prep.ui, "ask",
                                  side_effect=AssertionError("no keyboard")), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            code = prep.main([str(survey), "--no-chat", "--no-labels",
                              "--no-interpret", "--no-assemble",
                              "--applicability-live",
                              "--no-install", "--no-short-paths"])

        self.assertEqual(0, code, output.getvalue())
        fake_va.run_sweep.assert_called_once()
        final = json.loads((metadata / "variable_applicability.json")
                           .read_text(encoding="utf-8"))
        by_name = {c["concept"]: c for c in final["concepts"]}
        wage = by_name["wage"]
        self.assertEqual("reopened_out_of_assembly", wage["status"])
        self.assertIsNone(wage["acceptance"])
        self.assertEqual("wage",
                         wage["reopened_out_of_assembly"]["variable"])
        self.assertEqual("the wage label",
                         wage["reopened_out_of_assembly"]["evidence"])
        age = by_name["age"]
        self.assertEqual("closed", age["status"])
        self.assertEqual("age", age["acceptance"]["assembled_column"])
        membership = final["membership"]
        self.assertEqual("fallback", membership["mode"])
        self.assertEqual(["part0.dta"], membership["datasets"])
        self.assertEqual(["part1.dta"], membership["dropped_datasets"])
        self.assertEqual(["wage"],
                         [r["concept"] for r
                          in membership["reopened_out_of_assembly"]])
        self.assertEqual(1, final["counts"]["reopened"])
        self.assertEqual(0, final["counts"]["pinned"])
        self.assertIn("## Membership",
                      (metadata / "variable_applicability.md")
                      .read_text(encoding="utf-8"))
        row = _board_rows(prep.FINALIZE_STEP)[-1]
        self.assertEqual("review", row[0])
        self.assertIn("1 concept(s) reopened out of the assembly",
                      row[2])
        self.assertEqual(1, len(_board_rows(prep.APPLICABILITY_STEP)))


class TestFlagsOffByteIdentity(unittest.TestCase):
    """A flags-off run on the mini fixture leaves the relationships
    report byte-identical: against a direct static run, and against the
    pristine 309d473 pipeline when git history is available."""

    def build_fixture(self, root: Path):
        from prep_fixtures import make_mini_survey  # noqa: PLC0415

        built = make_mini_survey(root)
        survey = built["survey"]
        metadata = survey / "Work" / "harmonization-readiness" / "metadata"
        metadata.mkdir(parents=True, exist_ok=True)
        runlog.RunLog(metadata, "data", survey.name, run_id="r1").record(
            "run", check="Data check", state="OK")
        runlog.RunLog(metadata, "doc", survey.name, run_id="r1").record(
            "run", check="Doc check", state="PROCEED")
        return survey, metadata

    def run_main(self, module, survey):
        with mock.patch.object(module, "detect_model_backend",
                               return_value=None), \
                mock.patch.object(module, "find_stata",
                                  return_value=(None, "")), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            code = module.main([str(survey), "--no-chat", "--no-labels",
                                "--no-install", "--no-short-paths"])
        return code, output.getvalue()

    def test_flags_off_matches_the_direct_static_run_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey, metadata = self.build_fixture(Path(tmp))
            for name in (*prep.APPLICABILITY_OUTPUTS, prep.AGENT_JSON,
                         prep.AGENT_JOURNAL_JSON,
                         prep.AGENT_HYPOTHESES_JSON):
                (metadata / name).write_text("stale", encoding="utf-8")
            code, _ = self.run_main(prep, survey)
            self.assertEqual(0, code)
            report = metadata / "dataset_relationships.json"
            self.assertTrue(report.is_file())
            from_main = report.read_bytes()
            proposed = (metadata / prep.PROPOSED_DO_NAME).read_bytes()
            self.assertIn(b'* save "assembled_survey.dta", replace',
                          proposed)
            for name in (*prep.APPLICABILITY_OUTPUTS, prep.AGENT_JSON,
                         prep.AGENT_JOURNAL_JSON,
                         prep.AGENT_HYPOTHESES_JSON):
                self.assertFalse((metadata / name).exists(), name)
            with contextlib.redirect_stdout(io.StringIO()):
                code, _ = prep._run_relationships(survey, metadata)
            self.assertEqual(0, code)
            self.assertEqual(from_main, report.read_bytes())

    def test_flags_off_matches_the_pristine_pipeline_byte_for_byte(self):
        probe = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "show",
             f"{BASE_COMMIT}:Codes/readiness/run_harmonization_prep.py"],
            capture_output=True, text=True)
        if probe.returncode != 0:
            self.skipTest("git history is not available here")
        with tempfile.TemporaryDirectory() as tmp:
            old_path = Path(tmp) / "run_harmonization_prep_309d473.py"
            old_path.write_text(probe.stdout, encoding="utf-8")
            spec = importlib.util.spec_from_file_location(
                "prep_309d473", old_path)
            old = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(old)
            old.CODES = prep.CODES
            survey, metadata = self.build_fixture(Path(tmp))
            code, _ = self.run_main(old, survey)
            self.assertEqual(0, code)
            report = metadata / "dataset_relationships.json"
            before = report.read_bytes()
            before_do = (metadata / prep.PROPOSED_DO_NAME).read_bytes()
            code, _ = self.run_main(prep, survey)
            self.assertEqual(0, code)
            self.assertEqual(before, report.read_bytes())
            self.assertEqual(before_do,
                             (metadata / prep.PROPOSED_DO_NAME).read_bytes())


class TestMasterRootedEntry(unittest.TestCase):
    """main() climbs from the master folder to the survey folder.

    Only the normalization point is under test, so _run_prep is replaced
    and the run stops right after find_work_folder picked the reports
    home. A full prep run is test_prep_e2e_sim's job.
    """

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        # resolve() so the paths compare equal to main's own resolved
        # survey path on macOS, where /var is a link to /private/var.
        self.tmp = Path(holder.name).resolve()
        self.container = self.tmp / "IND_1999_EUS"
        self.master = self.container / "IND_1999_EUS_V01_M"
        (self.master / "Data" / "Stata").mkdir(parents=True)
        self.harm = self.container / "IND_1999_EUS_V01_M_V01_A_GLD"
        self.harm.mkdir()

    def start(self, root: Path) -> tuple[dict, str]:
        seen: dict = {}

        def fake_run_prep(args, survey, out_root, durable_out_root):
            seen["survey"] = survey
            seen["durable"] = durable_out_root
            return 0

        out = io.StringIO()
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "_run_prep",
                                  side_effect=fake_run_prep), \
                contextlib.redirect_stdout(out):
            code = prep.main([str(root), "--no-short-paths"])
        self.assertEqual(0, code)
        return seen, out.getvalue()

    def test_master_rooted_resolves_the_same_reports_folder(self):
        from_master, text = self.start(self.master)
        from_survey, _ = self.start(self.container)
        self.assertIn("the given folder is the master folder; using its "
                      "parent IND_1999_EUS as the survey folder", text)
        self.assertEqual(from_survey["durable"], from_master["durable"])
        self.assertEqual(self.container, from_master["survey"])
        self.assertFalse((self.master / "Work").exists())

    def test_survey_rooted_start_is_unchanged(self):
        seen, text = self.start(self.container)
        self.assertNotIn("as the survey folder", text)
        self.assertEqual(self.container, seen["survey"])
        self.assertEqual(self.harm / "Work" / prep.OUT_DIRNAME,
                         seen["durable"])


if __name__ == "__main__":
    unittest.main()
