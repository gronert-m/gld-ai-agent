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
import csv
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import readiness_rule
import run_harmonization_prep as prep
import runlog

# CHANGED (2026-10-01, one readiness rule): the run_main and run_full
# helpers below patched last_check_state to the clean states. Prep's gate
# now calls decide_readiness, the one rule the chat also uses, so the
# helpers patch that call with a ready answer. The owner: "That should be
# the same mechanism for the harmonization-prep to know im ready for prep".
# The assertions of the tests that use the helpers do not change.
READY = readiness_rule.Readiness()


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

    def test_another_checks_run_does_not_count_as_a_data_check_run(self) -> None:
        """The data log holds more than one check's entries. Only the ones
        stamped check="Data check" answer this question."""
        self.log_run("data", "Data check", "OK", "r1")
        self.log_run("data", "Nesstar conversion", "REVIEW", "r2")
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
                              "--no-classify", "--no-assemble",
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
        """This fixture has no .dta, so nothing is analyzed and nothing
        is logged. This test only proves the FOLDER.

        CHANGED (2026-09-19, one folder for prep). The test proved that
        prep wrote into readiness's own metadata folder. The owner wants
        every prep output in Work/harmonization-prep, so the test now
        proves that folder, and that prep creates nothing under
        Work/harmonization-readiness. The test keeps its name, so the
        history of the rule stays readable."""
        self.run_prep(["--force"])
        self.assertTrue((self.survey / "Work" / "harmonization-prep")
                        .is_dir())
        self.assertFalse((self.survey / "Work" / "harmonization-readiness")
                         .exists())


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
                # CHANGED (2026-10-01, one readiness rule): decide_readiness
                # joins the names that must not run. The owner: "That should
                # be the same mechanism for the harmonization-prep to know
                # im ready for prep". Prep's gate now calls decide_readiness,
                # so the guard keeps guarding the gate. It is stronger, not
                # weaker: the two older names stay forbidden too.
                forbidden = [stack.enter_context(mock.patch.object(
                    prep, name, side_effect=AssertionError(f"unexpected {name}")))
                    for name in ("last_check_state", "readiness_gate",
                                 "decide_readiness",
                                 "detect_model_backend",
                                 "write_labels_to_workbook")]
                launch = stack.enter_context(mock.patch.object(
                    prep.subprocess, "run", side_effect=AssertionError("unexpected child process")))
                output = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                code = prep.main([str(self.survey), "--profiles-only", "--no-install",
                                  "--no-short-paths"])

                self.assertEqual(expected_code, code)
                self.assertIn(ending, output.getvalue())
                self.assertIn("=== summary ===", output.getvalue())
                self.assertEqual([mark], [row[0] for row in prep._PREP_BOARD])
                # CHANGED (2026-09-19, the profile is back): the output
                # root is the prep folder, Work/harmonization-prep, where
                # it was Work/harmonization-readiness.
                module.build.assert_called_once_with(
                    self.survey.resolve(), self.survey.resolve() / "Work" / prep.PREP_DIRNAME,
                    "", engine="python")
                for action in (*forbidden, launch):
                    action.assert_not_called()

    def test_conflicting_requested_work_is_rejected_before_any_setup(self):
        for flag in ("--labels-live", "--apply-proposed-labels"):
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
        # CHANGED (2026-09-19, one folder for prep). The label reports and
        # the workbook are in the prep folder, Work/harmonization-prep,
        # where they were in Work/harmonization-readiness. out and
        # metadata are that one folder now, and every assertion reads it.
        self.out = self.survey / "Work" / prep.PREP_DIRNAME
        self.metadata = self.out
        self.book = self.out / "varprofile" / "output" / "geo_harmonizer_workbook.xlsx"
        self.reviewed = self.out / "labels" / "reviewed-labels.json"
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
            import reviewed_labels
            # label_dofile binds completeness when it is imported. It is
            # imported here, before the test replaces completeness.
            import label_dofile  # noqa: F401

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
            build_id = "full-readiness-test"
            marker = book.create_sheet(reviewed_labels.BUILD_MARKER_SHEET)
            marker.append(["key", "value"])
            marker.append(["schema_version", "1"])
            marker.append(["build_id", build_id])
            marker.sheet_state = "veryHidden"
            book.save(self.book)
            book.close()
            stub = self.book.name.removesuffix("_harmonizer_workbook.xlsx")
            build_root = self.book.parent / "builds" / build_id
            profile_csv = (
                build_root / "csv"
                / f"{stub}_variable_profile_combined.csv"
            )
            profile_csv.parent.mkdir(parents=True, exist_ok=True)
            with profile_csv.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=[
                    "source_dataset", "variable", "variable_label",
                ], lineterminator="\n")
                writer.writeheader()
                for name in ("exact.dta", "gapped.dta"):
                    writer.writerow({
                        "source_dataset": name,
                        "variable": "age",
                        "variable_label": "",
                    })
            category_csv = (
                build_root / "categorical_csv"
                / f"{stub}_categorical_breakdown_combined.csv"
            )
            category_csv.parent.mkdir(parents=True, exist_ok=True)
            with category_csv.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=[
                    "source_dataset", "variable", "raw_value",
                    "value_label", "value_kind",
                ], lineterminator="\n")
                writer.writeheader()
            candidate_csv = (
                build_root / "candidate_csv"
                / f"{stub}_gld_candidate_mapping.csv"
            )
            candidate_xlsx = (
                build_root / "candidate_xlsx"
                / f"{stub}_gld_candidate_mapping.xlsx"
            )
            for candidate in (candidate_csv, candidate_xlsx):
                candidate.parent.mkdir(parents=True, exist_ok=True)
                candidate.write_bytes(b"fixture")
            project_root = self.book.parent.parent
            artifact_paths = (
                self.book, profile_csv, category_csv,
                candidate_csv, candidate_xlsx,
            )
            artifacts = {
                item.relative_to(project_root).as_posix(): hashlib.sha256(
                    item.read_bytes()
                ).hexdigest()
                for item in artifact_paths
            }
            receipt = self.book.with_name(f"{stub}_build.json")
            receipt.write_text(json.dumps({
                "schema_version": 2,
                "state": "complete",
                "build_id": build_id,
                "workbook": self.book.name,
                "workbook_sha256": hashlib.sha256(
                    self.book.read_bytes()
                ).hexdigest(),
                "inputs": [{
                    "name": name,
                    "sha256": hashlib.sha256(
                        (self.stata / name).read_bytes()
                    ).hexdigest(),
                } for name in ("exact.dta", "gapped.dta")],
                "artifacts": artifacts,
                "name_mapping_sha256": {
                    "exact.dta": None,
                    "gapped.dta": None,
                },
            }), encoding="utf-8")
            return {"status": "built", "datasets": ["exact.dta", "gapped.dta"],
                    "workbook": str(self.book), "receipt": str(receipt),
                    "build_id": build_id}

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

        old_report = self.targets["gapped"] / "document_label_proposals.json"
        old_report.parent.mkdir(parents=True)
        old_report.write_text(json.dumps({
            "dataset": "Data/Stata/gapped.dta", "proposals_sure": [{
                "variable": "age", "proposed_variable_label": "STALE LABEL"}],
            "proposals_unsure": [],
        }), encoding="utf-8")
        with mock.patch.dict(sys.modules, {"build_profiles": builder, "completeness": completeness}), \
                mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "decide_readiness", return_value=READY), \
                mock.patch.object(prep, "detect_model_backend", return_value="company"), \
                mock.patch.object(propose_from_documents, "build_adapter", side_effect=new_adapter), \
                mock.patch.object(propose_from_documents, "run", side_effect=propose) as model, \
                mock.patch.object(prep, "write_labels_to_workbook", wraps=prep.write_labels_to_workbook) as writer, \
                mock.patch.object(prep.subprocess, "run", side_effect=AssertionError("no subprocess")), \
                mock.patch.object(prep.ui, "ask", side_effect=AssertionError("no keyboard")), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            code = prep.main([str(self.survey), "--fresh-workbook", "--labels-live",
                              "--apply-proposed-labels", "--no-classify",
                              "--no-install", "--no-chat", "--no-short-paths"])

        self.assertEqual(["profile"] if adapter_fails else ["profile", "model"],
                         self.events)
        self.assertEqual(0 if adapter_fails else 1, model.call_count)
        writer.assert_called_once()
        self.assertTrue(writer.call_args.kwargs["apply_proposals"])
        # Only variable labels are ever written.
        self.assertTrue(writer.call_args.kwargs["write_variables"])
        self.assertEqual([(self.stata / f"{name}.dta", self.targets[name])
                          for name in ("exact", "gapped")], writer.call_args.args[1])
        labels = current_labels()
        self.assertEqual("Age from import script", labels["exact.dta"]["variable_label"])
        self.assertEqual("recovered (exact)", labels["exact.dta"]["label_source"])
        self.assertEqual(None if proposal_fails or adapter_fails else "Age from document",
                         labels["gapped.dta"]["variable_label"])
        self.assertEqual(None if proposal_fails or adapter_fails else "proposed (unsure)",
                         labels["gapped.dta"]["label_source"])
        self.assertEqual(b"synthetic fixture; never read", (self.stata / "exact.dta").read_bytes())
        self.dofile = self.out / "labels" / "variable_labels.do"
        return code, output.getvalue(), old_report

    def test_full_mode_applies_the_exact_and_the_model_labels(self):
        code, screen, _ = self.run_full()
        self.assertEqual(0, code)
        self.assertIn("2 labels written (0 sure, 1 unsure, 1 exact)", screen)
        # NEW (2026-09-19): the same write puts both labels into
        # variable_labels.do in the prep folder.
        text = self.dofile.read_text(encoding="utf-8")
        self.assertIn('label variable age "Age from import script"  '
                      '// recovered (exact)', text)
        self.assertIn('label variable age "Age from document"  '
                      '// proposed (unsure)', text)
        artifact = json.loads(self.reviewed.read_text(encoding="utf-8"))
        self.assertEqual("ready", artifact["status"])
        self.assertEqual(
            {"exact_recovery", "model_proposal_unsure"},
            {item["variable_label"]["provenance"]
             for item in artifact["variables"]},
        )
        self.assertIn("D01", screen)
        self.assertIn("D02", screen)
        self.assertNotIn("variable(s) without a label:", screen)
        report = (self.metadata / "label-summary.md").read_text()
        self.assertIn("exact.dta", report)
        self.assertIn("gapped.dta", report)

    def test_failed_current_model_call_cannot_apply_its_previous_report(self):
        code, screen, old_report = self.run_full(proposal_fails=True)
        self.assertEqual(1, code)
        self.assertNotIn("STALE LABEL", self.dofile.read_text(encoding="utf-8"))
        self.assertFalse(old_report.exists())
        self.assertIn("FAIL", screen)
        self.assertIn("current proposal request failed",
                      (self.metadata / "label-summary.md").read_text())
        self.assertNotIn("STALE LABEL", screen)

    def test_the_failed_line_on_screen_names_the_error(self):
        """The laptop printed 'See the summary for the error' and nothing
        more. The prep screen now carries the reason itself."""
        _, screen, _ = self.run_full(proposal_fails=True)
        expected = ("D02: label proposals FAILED. The step stopped: "
                    "RuntimeError: current proposal request failed")
        self.assertIn("".join(expected.split()), "".join(screen.split()))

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
        import pandas as pd
        pd.DataFrame({"id": [1]}).to_stata(self.survey / "Data" / "Stata" / "persons.dta", write_index=False)

    def run_main(self, *, profile_mark="ok", extra_row=None, chat=False):
        output = io.StringIO()
        self.workbook_writer = mock.Mock()

        def profiles(*args, **kwargs):
            prep.board_row(profile_mark, "variable and categories profile",
                           "fixture")
            if extra_row:
                prep.board_row(*extra_row)
            # The profile step returns its build result now; the label
            # writes read it.
            return {"status": "built" if profile_mark == "ok" else "failed"}

        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "decide_readiness", return_value=READY), \
                mock.patch.object(prep, "detect_model_backend", return_value="company"), \
                mock.patch.object(prep, "build_the_profiles", side_effect=profiles), \
                mock.patch.object(prep, "write_labels_to_workbook", self.workbook_writer), \
                mock.patch.object(prep.subprocess, "run", return_value=mock.Mock(returncode=0)), \
                contextlib.redirect_stdout(output):
            # CHANGED (2026-09-19, the question): --profile is added. The
            # profile and the label check run only after a yes, and a run
            # with no person at the keyboard takes no.
            args = [str(self.survey), "--profile", "--no-labels",
                    "--no-classify", "--no-install"]
            code = prep.main(args + ([] if chat else ["--no-chat"]))
        return code, output.getvalue()

    def test_profile_failure_survives_successful_later_steps_and_chat(self):
        for chat in (False, True):
            with self.subTest(chat=chat):
                code, screen = self.run_main(profile_mark="FAIL", chat=chat)
                self.assertEqual(1, code)
                self.assertIn("variable and categories profile", screen)
                self.assertIn("1 failed step", screen)

    def test_failed_profile_refresh_does_not_offer_writes_into_retained_workbook(self):
        workbook = self.metadata.parent / "prior_workbook.xlsx"
        workbook.write_bytes(b"previous successful workbook")
        code, screen = self.run_main(profile_mark="FAIL")
        self.assertEqual(1, code)
        self.workbook_writer.assert_not_called()
        self.assertEqual(b"previous successful workbook", workbook.read_bytes())
        self.assertIn("existing workbook was left unchanged", screen)

    def test_review_and_declines_are_success_and_previous_run_failure_does_not_leak(self):
        self.run_main(profile_mark="FAIL")
        code, screen = self.run_main(
            extra_row=("skip", "optional step", "not confirmed"))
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
            code, screen = self.run_main()
        self.assertEqual(1, code)
        self.assertIn("1 failed", screen)
        self.assertIn("variable completeness", screen)

    def test_profile_builder_failure_is_in_the_board(self):
        module = mock.Mock()
        module.build.return_value = {"status": "failed", "reason": "one file unreadable"}
        prep._PREP_BOARD.clear()
        with mock.patch.dict(sys.modules, {"build_profiles": module}), \
                contextlib.redirect_stdout(io.StringIO()):
            prep.build_the_profiles(self.survey, self.metadata.parent)
        self.assertEqual("FAIL", prep._PREP_BOARD[-1][0])
        self.assertIn("unreadable", prep._PREP_BOARD[-1][2])

    def test_profile_failure_never_discovers_or_falls_back_to_stata(self):
        # Prep no longer knows how to find Stata at all. The assertion
        # used to patch prep.find_stata; that name is gone with the
        # assembly steps, so the guard is now structural.
        self.assertFalse(hasattr(prep, "find_stata"))
        module = mock.Mock()
        module.build.return_value = {
            "status": "failed", "reason": "duplicate category identity",
            "log": "profile-build.log",
        }
        prep._PREP_BOARD.clear()
        output = io.StringIO()
        with mock.patch.dict(sys.modules, {"build_profiles": module}), \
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
                contextlib.redirect_stdout(io.StringIO()):
            prep.build_the_profiles(self.survey, short, durable)

        module.build.assert_called_once_with(self.survey, short, "", engine="python",
                                             durable_out_root=durable)
        self.assertEqual("ok", prep._PREP_BOARD[-1][0])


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
        # CHANGED (2026-09-19): the durable output root of prep is its own
        # folder, Work/harmonization-prep, where it was
        # Work/harmonization-readiness.
        self.assertEqual(self.harm / "Work" / prep.PREP_DIRNAME,
                         seen["durable"])


if __name__ == "__main__":
    unittest.main()
