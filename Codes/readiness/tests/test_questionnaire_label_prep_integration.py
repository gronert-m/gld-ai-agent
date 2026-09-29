"""Prep orchestration for questionnaire-derived label proposals."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_harmonization_prep as prep


def _workbook(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    book = openpyxl.Workbook()
    profile = book.active
    profile.title = "raw_variable_profile"
    profile.append([
        "source_dataset", "variable", "variable_label", "storage_type",
        "rule_based_type", "label_source",
    ])
    profile.append(["people.dta", "sex", None, "byte", "categorical", None])
    values = book.create_sheet("categorical_values")
    values.append([
        "source_dataset", "variable", "raw_value", "value_label",
        "value_kind", "label_source",
    ])
    values.append(["people.dta", "sex", 1, None, "numeric", None])
    book.save(path)
    book.close()


class TestQuestionnaireLabelPrepOrchestration(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        self.survey = self.root / "GEO_2024_LFS"
        self.stata = self.survey / "Data" / "Stata"
        self.stata.mkdir(parents=True)
        self.dataset = self.stata / "people.dta"
        self.dataset.write_bytes(b"raw dataset sentinel")
        self.prep_dir = self.survey / "Work" / prep.PREP_DIRNAME
        self.book = self.prep_dir / "varprofile" / "output" / "profile_harmonizer_workbook.xlsx"
        _workbook(self.book)
        self.summary = {
            "survey": self.survey.name,
            "dataset": "Data/Stata/people.dta",
            "counts": {
                "variables": 1, "complete": 0, "unresolved": 1,
                "closed_by_exact_source": 0, "partially_recovered": 0,
            },
            "variables": [{
                "variable": "sex", "status": "no_variable_label",
                "needs_variable_label": True, "needs_value_labels": True,
                "needs_encoding": False,
            }],
        }

    def _completeness_module(self):
        module = mock.Mock()
        module.check.return_value = self.summary
        module.output_dir_for.side_effect = (
            lambda dataset, survey, output, several: output)

        def write_reports(summary, target):
            target.mkdir(parents=True, exist_ok=True)
            (target / "variable_completeness.json").write_text(
                json.dumps(summary), encoding="utf-8")

        module.write_reports.side_effect = write_reports
        module.write_apply_labels_do.return_value = None
        return module

    def test_new_profile_retires_packet_bound_to_the_previous_workbook(self):
        packet = (self.prep_dir / prep.LABELS_FOLDER
                  / "questionnaire-label-proposals.json")
        packet.parent.mkdir(parents=True)
        packet.write_text("old revision", encoding="utf-8")

        with mock.patch.object(
                prep, "_questionnaire_label_modules",
                return_value=(SimpleNamespace(
                    ARTIFACT_NAME="questionnaire-label-proposals.json"), object())):
            retired = prep._retire_questionnaire_proposal_for_new_profile(
                {"status": "built", "workbook": str(self.book)}, self.prep_dir
            )

        self.assertTrue(retired)
        self.assertFalse(packet.exists())

    def test_failed_profile_does_not_retire_the_previous_packet(self):
        packet = (self.prep_dir / prep.LABELS_FOLDER
                  / "questionnaire-label-proposals.json")
        packet.parent.mkdir(parents=True)
        packet.write_text("still current", encoding="utf-8")

        retired = prep._retire_questionnaire_proposal_for_new_profile(
            {"status": "failed"}, self.prep_dir
        )

        self.assertTrue(retired)
        self.assertEqual("still current", packet.read_text(encoding="utf-8"))

    def test_questionnaire_stage_runs_between_completeness_and_publication(self):
        """The new stage wins over the broad document fallback when PDFs exist."""
        events: list[str] = []
        prep._PREP_BOARD.clear()
        old = self.prep_dir / prep.LABELS_FOLDER / "questionnaire-label-proposals.json"
        old.parent.mkdir(parents=True)
        old.write_text("stale", encoding="utf-8")

        artifact = {
            "proposals": [], "conflicts": [],
            "unresolved": [{
                "source_dataset": "people.dta",
                "source_variable": "sex",
                "reason": "no_safe_code_mapping",
                "needed_evidence": "a printed response-code crosswalk",
            }],
        }

        def questionnaire_run(survey, prep_dir, workbook):
            events.append("questionnaire")
            self.assertFalse(old.exists(), "stale proposals must be gone first")
            self.assertEqual(self.book, workbook)
            old.write_text(json.dumps(artifact), encoding="utf-8")
            return {"status": "proposals_written", "artifact": artifact,
                    "path": old, "candidate_count": 1, "batch_count": 1,
                    "usage": {"requests": 1}}

        def review(survey, prep_dir, workbook, document, *, apply_all=False):
            events.append("review")
            self.assertEqual(artifact, document)
            self.assertFalse(apply_all)
            return {"status": "deferred", "confirmed": False,
                    "counts": {"accept": 0, "edit": 0,
                               "reject": 0, "defer": 0}}

        def publish(*args, **kwargs):
            events.append("publish")
            current = openpyxl.load_workbook(self.book)
            try:
                current["raw_variable_profile"]["C2"] = "Legacy exact label"
                current.save(self.book)
            finally:
                current.close()

        fallback = SimpleNamespace(
            VALUE_SAMPLE=40,
            unresolved_records=lambda summary: summary["variables"],
            build_adapter=mock.Mock(side_effect=AssertionError("legacy fallback ran")),
        )
        args = SimpleNamespace(
            labels_live=True, profile_live=True, profile_how="--profile",
            apply_proposed_labels=False, workbook=None,
        )
        output = io.StringIO()
        with mock.patch.dict(sys.modules, {
                "completeness": self._completeness_module(),
                "propose_from_documents": fallback,
        }), mock.patch.object(prep, "_questionnaire_label_modules",
                             return_value=(object(), object())), \
                mock.patch.object(prep, "_questionnaire_pdfs_available",
                                  return_value=True), \
                mock.patch.object(prep, "_run_questionnaire_label_proposals",
                                  side_effect=questionnaire_run), \
                mock.patch.object(prep, "_review_questionnaire_label_proposals",
                                  side_effect=review), \
                mock.patch.object(prep, "write_labels_to_workbook",
                                  side_effect=publish), \
                contextlib.redirect_stdout(output):
            prep.check_and_propose_labels(
                args, self.survey, self.prep_dir, "wb_gateway",
                {"status": "built", "workbook": str(self.book)}, None)

        self.assertEqual(["questionnaire", "review", "publish"], events)
        proposal_rows = [row for row in prep._PREP_BOARD
                         if row[1] == "label proposals"]
        self.assertEqual("review", proposal_rows[-1][0])
        self.assertIn("people.dta / sex", output.getvalue())
        self.assertIn("no safe code mapping", output.getvalue())
        self.assertIn("a printed response-code crosswalk", output.getvalue())
        fallback.build_adapter.assert_not_called()
        self.assertFalse(
            old.exists(),
            "a later workbook mutation must retire the deferred proposal",
        )
        self.assertEqual(b"raw dataset sentinel", self.dataset.read_bytes())

    def test_confirmed_review_retires_proposal_before_publication(self):
        """A workbook decision makes its input proposal packet stale."""
        prep._PREP_BOARD.clear()
        proposal_path = (
            self.prep_dir / prep.LABELS_FOLDER /
            "questionnaire-label-proposals.json"
        )
        artifact = {"proposals": [], "conflicts": [], "unresolved": []}
        events: list[str] = []

        def questionnaire_run(survey, prep_dir, workbook):
            proposal_path.parent.mkdir(parents=True, exist_ok=True)
            proposal_path.write_text(json.dumps(artifact), encoding="utf-8")
            events.append("questionnaire")
            return {"status": "proposals_written", "artifact": artifact,
                    "path": proposal_path, "candidate_count": 1,
                    "batch_count": 1, "usage": {"requests": 1}}

        def review(survey, prep_dir, workbook, document, *, apply_all=False):
            self.assertTrue(proposal_path.is_file())
            events.append("review")
            return {"status": "applied", "confirmed": True,
                    "counts": {"accept": 1, "edit": 0,
                               "reject": 0, "defer": 0}}

        def publish_reviewed(*args, **kwargs):
            self.assertFalse(
                proposal_path.exists(),
                "confirmed workbook writes must retire their proposal input",
            )
            events.append("reviewed-labels")
            return self.prep_dir / prep.LABELS_FOLDER / "reviewed-labels.json"

        def finish(*args, **kwargs):
            events.append("workbook-publication")

        fallback = SimpleNamespace(
            VALUE_SAMPLE=40,
            unresolved_records=lambda summary: summary["variables"],
            build_adapter=mock.Mock(side_effect=AssertionError("legacy fallback ran")),
        )
        args = SimpleNamespace(
            labels_live=True, profile_live=True, profile_how="--profile",
            apply_proposed_labels=False, workbook=None,
        )
        reviewed_labels = prep._varprofile_import("reviewed_labels")
        with mock.patch.dict(sys.modules, {
                "completeness": self._completeness_module(),
                "propose_from_documents": fallback,
        }), mock.patch.object(prep, "_questionnaire_label_modules",
                             return_value=(object(), object())), \
                mock.patch.object(prep, "_questionnaire_pdfs_available",
                                  return_value=True), \
                mock.patch.object(prep, "_run_questionnaire_label_proposals",
                                  side_effect=questionnaire_run), \
                mock.patch.object(prep, "_review_questionnaire_label_proposals",
                                  side_effect=review), \
                mock.patch.object(reviewed_labels, "write_artifact",
                                  side_effect=publish_reviewed), \
                mock.patch.object(prep, "write_labels_to_workbook",
                                  side_effect=finish), \
                contextlib.redirect_stdout(io.StringIO()):
            prep.check_and_propose_labels(
                args, self.survey, self.prep_dir, "wb_gateway",
                {"status": "built", "workbook": str(self.book)}, None)

        self.assertEqual(
            ["questionnaire", "review", "reviewed-labels", "workbook-publication"],
            events,
        )
        self.assertFalse(proposal_path.exists())
        review_rows = [row for row in prep._PREP_BOARD
                       if row[1] == "questionnaire label review"]
        self.assertEqual("ok", review_rows[-1][0])
        self.assertIn("proposal file retired", review_rows[-1][2])

    def test_review_revalidates_live_inputs_through_shared_session(self):
        """Prep supplies the shared review with a current-input validator."""
        artifact = {"schema_version": 1}
        validation_calls: list[tuple] = []
        session = SimpleNamespace(
            validate_current_questionnaire_label_artifact=lambda *args: (
                validation_calls.append(args)
            )
        )

        def review_and_apply(workbook, **kwargs):
            self.assertEqual(self.book, workbook)
            self.assertIs(artifact, kwargs["artifact"])
            validate = kwargs.get("validate_current")
            self.assertTrue(callable(validate))
            # The shared review invokes this at opening and immediately before
            # a confirmed write; exercise the callback at both boundaries.
            validate()
            validate()
            receipt = Path(kwargs["receipt_dir"]) / "questionnaire-label-review-test.json"
            receipt.parent.mkdir(parents=True, exist_ok=True)
            receipt.write_text("{}", encoding="utf-8")
            return {"status": "applied", "confirmed": True,
                    "review_receipt_path": receipt}

        review = SimpleNamespace(review_and_apply=review_and_apply)
        with mock.patch.object(prep, "_questionnaire_label_modules",
                               return_value=(session, review)):
            result = prep._review_questionnaire_label_proposals(
                self.survey, self.prep_dir, self.book, artifact)

        self.assertTrue(result["confirmed"])
        expected = (
            self.survey,
            self.book,
            self.prep_dir / prep.LABELS_FOLDER,
            artifact,
        )
        self.assertEqual([expected, expected], validation_calls)

    def test_no_questionnaire_uses_the_existing_document_fallback(self):
        """The old proposer remains available only when no PDF is present."""
        completeness = self._completeness_module()
        adapter = object()
        fallback = SimpleNamespace(
            VALUE_SAMPLE=40,
            unresolved_records=lambda summary: summary["variables"],
            build_adapter=mock.Mock(return_value=adapter),
            remove_stale_outputs=mock.Mock(),
            run=mock.Mock(return_value={
                "status": "nothing_found", "proposals_sure": [],
                "proposals_unsure": [],
            }),
        )
        args = SimpleNamespace(
            labels_live=True, profile_live=True, profile_how="--profile",
            apply_proposed_labels=False, workbook=None,
        )
        with mock.patch.dict(sys.modules, {
                "completeness": completeness,
                "propose_from_documents": fallback,
        }), mock.patch.object(prep, "_questionnaire_label_modules",
                             return_value=(object(), object())), \
                mock.patch.object(prep, "_questionnaire_pdfs_available",
                                  return_value=False), \
                mock.patch.object(prep, "_run_questionnaire_label_proposals") as new, \
                mock.patch.object(prep, "write_labels_to_workbook"), \
                contextlib.redirect_stdout(io.StringIO()):
            prep.check_and_propose_labels(
                args, self.survey, self.prep_dir, "wb_gateway",
                {"status": "built", "workbook": str(self.book)}, None)

        new.assert_not_called()
        fallback.build_adapter.assert_called_once_with("wb_gateway")
        fallback.run.assert_called_once()

    def test_locked_old_questionnaire_proposal_blocks_label_writers(self):
        """An undeletable old result cannot survive a successful-looking run."""
        prep._PREP_BOARD.clear()
        proposal_path = (
            self.prep_dir / prep.LABELS_FOLDER /
            "questionnaire-label-proposals.json"
        )
        proposal_path.parent.mkdir(parents=True)
        proposal_path.write_text("old proposal", encoding="utf-8")
        real_remove = prep._remove_current_outputs

        def remove(path, names):
            if (Path(path) == proposal_path.parent
                    and tuple(names) == (proposal_path.name,)):
                raise PermissionError("locked")
            return real_remove(path, names)

        fallback = SimpleNamespace(
            VALUE_SAMPLE=40,
            unresolved_records=lambda summary: summary["variables"],
            build_adapter=mock.Mock(),
        )
        writer = mock.Mock()
        runner = mock.Mock()
        args = SimpleNamespace(
            labels_live=True, profile_live=True, profile_how="--profile",
            apply_proposed_labels=False, workbook=None,
        )
        session = SimpleNamespace(
            ARTIFACT_NAME="questionnaire-label-proposals.json"
        )
        with mock.patch.dict(sys.modules, {
                "completeness": self._completeness_module(),
                "propose_from_documents": fallback,
        }), mock.patch.object(prep, "_questionnaire_label_modules",
                             return_value=(session, object())), \
                mock.patch.object(prep, "_questionnaire_pdfs_available",
                                  return_value=True), \
                mock.patch.object(prep, "_remove_current_outputs",
                                  side_effect=remove), \
                mock.patch.object(prep, "_run_questionnaire_label_proposals",
                                  runner), \
                mock.patch.object(prep, "write_labels_to_workbook", writer), \
                contextlib.redirect_stdout(io.StringIO()):
            prep.check_and_propose_labels(
                args, self.survey, self.prep_dir, "wb_gateway",
                {"status": "built", "workbook": str(self.book)}, None,
            )

        self.assertTrue(proposal_path.exists())
        runner.assert_not_called()
        writer.assert_not_called()
        failures = [row for row in prep._PREP_BOARD
                    if row[0] == "FAIL" and row[1] == "label proposals"]
        self.assertEqual(1, len(failures))
        self.assertIn("could not be retired", failures[0][2])

    def test_failed_profile_refresh_preserves_pending_questionnaire_review(self):
        """Starting prep is not itself a reason to erase a pending packet."""
        proposal_path = (
            self.prep_dir / prep.LABELS_FOLDER /
            "questionnaire-label-proposals.json"
        )
        proposal_path.parent.mkdir(parents=True)
        proposal_path.write_text("pending review", encoding="utf-8")
        fallback = SimpleNamespace(
            VALUE_SAMPLE=40,
            unresolved_records=lambda summary: summary["variables"],
            build_adapter=mock.Mock(),
        )
        args = SimpleNamespace(
            labels_live=False, profile_live=False, profile_how="--no-profile",
            apply_proposed_labels=False, workbook=None,
        )
        with mock.patch.dict(sys.modules, {
                "completeness": self._completeness_module(),
                "propose_from_documents": fallback,
        }), mock.patch.object(prep, "_questionnaire_label_modules",
                             return_value=(object(), object())), \
                mock.patch.object(prep, "write_labels_to_workbook") as writer, \
                contextlib.redirect_stdout(io.StringIO()):
            prep.check_and_propose_labels(
                args, self.survey, self.prep_dir, None,
                {"status": "failed"}, None,
            )

        self.assertEqual("pending review", proposal_path.read_text(encoding="utf-8"))
        writer.assert_not_called()


class TestExactCategoryLabelsReachTheWorkbook(unittest.TestCase):
    def test_zero_accepted_labels_retires_an_older_label_dofile(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name).resolve()
        book = root / "profile_harmonizer_workbook.xlsx"
        _workbook(book)
        target = root / prep.LABELS_FOLDER / "variable_labels.do"
        target.parent.mkdir(parents=True)
        target.write_text('label variable old "Stale label"\n', encoding="utf-8")

        result = prep.write_label_dofile(book, [], [], root)

        self.assertIsNone(result)
        self.assertFalse(target.exists())

    def test_exact_recovery_is_not_stripped_from_the_write_plan(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name).resolve()
        survey = root / "SVY"
        survey.mkdir()
        prep_dir = survey / "Work" / prep.PREP_DIRNAME
        book = prep_dir / "varprofile" / "output" / "profile_harmonizer_workbook.xlsx"
        _workbook(book)
        target = prep_dir / "variable_completeness" / "people"
        target.mkdir(parents=True)
        (target / "variable_completeness.json").write_text(json.dumps({
            "dataset": "Data/Stata/people.dta",
            "variables": [{
                "variable": "sex", "resolution_kind": "exact",
                "proposed_variable_label": None,
                "proposed_value_labels": {"1": "Male"},
                "value_labels_source": "survey dictionary",
            }],
        }), encoding="utf-8")

        reviewed = prep._varprofile_import("reviewed_labels")
        with mock.patch.object(prep, "workbooks_in", return_value=[book]), \
                mock.patch.object(prep, "write_label_dofile", return_value=None), \
                mock.patch.object(reviewed, "write_artifact",
                                  return_value=prep_dir / "labels" / "reviewed-labels.json"), \
                mock.patch.object(prep.ui, "ask", side_effect=["all", "yes"]), \
                contextlib.redirect_stdout(io.StringIO()):
            prep.write_labels_to_workbook(
                survey, [(Path("people.dta"), target)], None, prep_dir)

        current = openpyxl.load_workbook(book, read_only=True)
        try:
            self.assertEqual("Male", current["categorical_values"]["D2"].value)
            self.assertEqual("recovered (exact)",
                             current["categorical_values"]["F2"].value)
        finally:
            current.close()
