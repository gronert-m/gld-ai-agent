"""Prep orchestration for questionnaire-derived label proposals.

CHANGED (2026-10-02, label fill build): the patches of the old PDF check
become patches of _label_sources (reason R4: the fill no longer depends on
a PDF; owner, 2026-10-01: "sometimes there is no questionnaire then it
should rely on codebooks in that case"). The fakes of the session and the review take the new keyword
arguments (sources, exact_variables, include); no assertion of those tests
changes, except the printed reason of the first questionnaire test
(no_safe_code_mapping becomes no_question_found, reason R1) and the
recorded validator call, which now also records include=(). Tests 37 to
41 of the spec are new.
"""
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


def _sources(*, listed: bool):
    """A document list with one listed PDF, or with nothing listed."""
    fill = prep._varprofile_import("label_fill_sources")
    documents = [{"id": "questionnaire-q", "ref": "Doc/Questionnaires/q.pdf",
                  "sha256": "a" * 64, "size": 1, "pages": 1}] if listed else []
    return fill.FillSources(
        manifest={"source": "questionnaire_folder" if listed else "none",
                  "documents": documents},
        document_list=())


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
        """The new stage wins over the broad document fallback when the
        document list names a file."""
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
                "reason": "no_question_found",
                "needed_evidence": "a printed response-code crosswalk",
            }],
        }

        def questionnaire_run(survey, prep_dir, workbook, **_kwargs):
            events.append("questionnaire")
            self.assertFalse(old.exists(), "stale proposals must be gone first")
            self.assertEqual(self.book, workbook)
            old.write_text(json.dumps(artifact), encoding="utf-8")
            return {"status": "proposals_written", "artifact": artifact,
                    "path": old, "candidate_count": 1, "batch_count": 1,
                    "usage": {"requests": 1}}

        def review(survey, prep_dir, workbook, document, *, apply_all=False,
                   **_kwargs):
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
                mock.patch.object(prep, "_label_sources",
                                  return_value=(_sources(listed=True), None)), \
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
        self.assertIn("no question found", output.getvalue())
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

        def questionnaire_run(survey, prep_dir, workbook, **_kwargs):
            proposal_path.parent.mkdir(parents=True, exist_ok=True)
            proposal_path.write_text(json.dumps(artifact), encoding="utf-8")
            events.append("questionnaire")
            return {"status": "proposals_written", "artifact": artifact,
                    "path": proposal_path, "candidate_count": 1,
                    "batch_count": 1, "usage": {"requests": 1}}

        def review(survey, prep_dir, workbook, document, *, apply_all=False,
                   **_kwargs):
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
                mock.patch.object(prep, "_label_sources",
                                  return_value=(_sources(listed=True), None)), \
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
        # CHANGED (2026-10-02, label fill build): the validator also gets
        # include=(), the flagged files that the person included. The test
        # now records and checks it.
        session = SimpleNamespace(
            validate_current_questionnaire_label_artifact=lambda *args, **kwargs: (
                validation_calls.append((*args, kwargs))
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
            {"include": ()},
        )
        self.assertEqual([expected, expected], validation_calls)

    def test_no_questionnaire_uses_the_existing_document_fallback(self):
        """The old proposer remains available only when no document is
        listed and the list did not fail."""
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
                mock.patch.object(prep, "_label_sources",
                                  return_value=(_sources(listed=False), None)), \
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
                mock.patch.object(prep, "_label_sources",
                                  return_value=(_sources(listed=True), None)), \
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


def _marked_workbook(path: Path, variables=("sex",), categories=()) -> Path:
    """A profile workbook that read_workbook_context accepts: it carries
    the hidden build marker of a real profiler run."""
    path.parent.mkdir(parents=True, exist_ok=True)
    book = openpyxl.Workbook()
    profile = book.active
    profile.title = "raw_variable_profile"
    profile.append(["source_dataset", "variable", "variable_label",
                    "storage_type", "rule_based_type", "label_source"])
    for name in variables:
        profile.append(["people.dta", name, None, "byte", "categorical", None])
    values = book.create_sheet("categorical_values")
    values.append(["source_dataset", "variable", "raw_value", "value_label",
                   "value_kind", "label_source"])
    for row in categories:
        values.append(list(row))
    marker = book.create_sheet("_gld_profile_build")
    marker.append(["key", "value"])
    marker.append(["schema_version", "1"])
    marker.append(["build_id", "test-build"])
    marker.sheet_state = "veryHidden"
    book.save(path)
    book.close()
    return path


def _pdf(path: Path, text: str | None) -> Path:
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, StreamObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    if text is not None:
        font = writer._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica")}))
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = StreamObject()
        stream.set_data(f"BT /F1 11 Tf 72 720 Td ({text}) Tj ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


class TestTheLabelFillInPrep(unittest.TestCase):
    """Spec tests 37 and 39 to 41. All files and names are invented."""

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        self.survey = self.root / "GEO_2024_LFS"
        self.master = self.survey / "GEO_2024_LFS_V01_M"
        stata = self.master / "Data" / "Stata"
        stata.mkdir(parents=True)
        (stata / "people.dta").write_bytes(b"raw dataset sentinel")
        self.prep_dir = self.survey / "Work" / prep.PREP_DIRNAME
        self.book = _marked_workbook(
            self.prep_dir / "varprofile" / "output"
            / "profile_harmonizer_workbook.xlsx",
            variables=[f"v{i}" for i in range(1, 11)])
        self.summary = {
            "survey": self.survey.name,
            "dataset": "GEO_2024_LFS_V01_M/Data/Stata/people.dta",
            "counts": {"variables": 1, "complete": 0, "unresolved": 1,
                       "closed_by_exact_source": 0, "partially_recovered": 0},
            "variables": [{
                "variable": "v1", "status": "no_variable_label",
                "needs_variable_label": True, "needs_value_labels": False,
                "needs_encoding": False,
            }],
        }
        prep._PREP_BOARD.clear()

    def completeness(self):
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

    def fallback(self):
        return SimpleNamespace(
            VALUE_SAMPLE=40,
            unresolved_records=lambda summary: [
                item for item in summary["variables"]
                if item.get("needs_variable_label")],
            build_adapter=mock.Mock(return_value=object()),
            remove_stale_outputs=mock.Mock(),
            run=mock.Mock(return_value={
                "status": "nothing_found", "proposals_sure": [],
                "proposals_unsure": []}),
        )

    def run_labels(self, *, fallback=None, runner=None, answer=None,
                   view=None):
        """Run the label step with the real document list. Returns the
        screen text, the fallback and the runner. CHANGED (2026-10-09,
        labels progress): ``view`` is the vertical screen, or None."""
        fallback = fallback or self.fallback()
        runner = runner or mock.Mock(return_value={
            "status": "proposals_written",
            "artifact": {"proposals": [], "conflicts": [], "unresolved": []},
            "planned_batches": 1, "failed_batches": ()})
        args = SimpleNamespace(labels_live=True, profile_live=True,
                               profile_how="--profile",
                               apply_proposed_labels=False, workbook=None)
        output = io.StringIO()
        session = SimpleNamespace(ARTIFACT_NAME="questionnaire-label-proposals.json")
        with mock.patch.dict(sys.modules, {
                "completeness": self.completeness(),
                "propose_from_documents": fallback,
        }), mock.patch.object(prep, "_questionnaire_label_modules",
                             return_value=(session, object())), \
                mock.patch.object(prep, "_run_questionnaire_label_proposals",
                                  runner), \
                mock.patch.object(prep, "_review_questionnaire_label_proposals",
                                  return_value={"confirmed": False, "counts": {}}), \
                mock.patch.object(prep, "read_yes_no", return_value=answer), \
                mock.patch.object(prep, "write_labels_to_workbook"), \
                contextlib.redirect_stdout(output):
            prep.check_and_propose_labels(
                args, self.survey, self.prep_dir, "wb_gateway",
                {"status": "built", "workbook": str(self.book)}, None,
                view=view)
        return output.getvalue(), fallback, runner

    def board(self) -> dict:
        return {row[1]: row for row in prep._PREP_BOARD}

    def test_37_a_sheet_or_a_technical_pdf_starts_the_fill(self) -> None:
        sheet = self.master / "Doc" / "Questionnaires" / "layout.xlsx"
        sheet.parent.mkdir(parents=True)
        book = openpyxl.Workbook()
        book.active.append(["Name", "Label"])
        book.active.append(["v1", "First question"])
        book.save(sheet)
        _, fallback, runner = self.run_labels()
        runner.assert_called_once()
        sources = runner.call_args.kwargs["sources"]
        self.assertEqual(["layout.xlsx"], [Path(item["ref"]).name
                                           for item in sources.manifest["files"]])
        fallback.build_adapter.assert_not_called()

        sheet.unlink()
        _pdf(self.master / "Doc" / "Technical" / "manual.pdf", "Q1. Your age?")
        _, fallback, runner = self.run_labels()
        runner.assert_called_once()
        sources = runner.call_args.kwargs["sources"]
        self.assertEqual(["manual.pdf"], [Path(item["ref"]).name for item
                                          in sources.manifest["documents"]])
        fallback.build_adapter.assert_not_called()

    def write_export(self, folder: str) -> Path:
        # Every data cell holds the sentinel. The header names 10 of the
        # dataset's variables.
        path = self.master / "Doc" / folder / "export.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = [",".join(f"v{i}" for i in range(1, 11))]
        rows += [",".join(["SENTINEL_LEAK"] * 5 + ["424242"] * 5)] * 25
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        return path

    def test_39_a_flagged_table_and_a_failed_list(self) -> None:
        import hashlib

        export = self.write_export("Technical")
        # (C) no person at the keyboard: the file is left out, prep prints
        # counts only, and the legacy proposer runs without it.
        screen, fallback, runner = self.run_labels(answer=None)
        runner.assert_not_called()
        self.assertIn("Doc/Technical/export.csv looks like a data export: "
                      "The file has a row with 10 of the dataset's variable "
                      "names", screen)
        self.assertIn("These files look like data exports with respondent "
                      "rows: export.csv. Include them? (y/n)",
                      prep.EXPORTS_QUESTION.format(names="export.csv"))
        self.assertIn("The label fill did not read Doc/Technical/export.csv.",
                      screen)
        self.assertNotIn("SENTINEL_LEAK", screen)
        self.assertNotIn("424242", screen)
        # The prep log keeps the lines and the declined question, and no
        # cell.
        log = (self.prep_dir / "prep_log.jsonl").read_text(encoding="utf-8")
        entries = [json.loads(line) for line in log.splitlines()]
        notes = [entry for entry in entries
                 if entry.get("kind") == "label_fill_notes"]
        self.assertEqual(1, len(notes))
        self.assertIn("looks like a data export", notes[0]["lines"][0])
        self.assertNotIn("SENTINEL_LEAK", log)
        self.assertNotIn("424242", log)
        fallback.run.assert_called_once()
        self.assertEqual(
            (hashlib.sha256(export.read_bytes()).hexdigest(),),
            fallback.run.call_args.kwargs["exclude_sha256"])
        # (W) a yes lists the file for the session.
        prep._PREP_BOARD.clear()
        _, fallback, runner = self.run_labels(answer=True)
        runner.assert_called_once()
        sources = runner.call_args.kwargs["sources"]
        self.assertEqual(["export.csv"], [Path(item["ref"]).name
                                          for item in sources.manifest["files"]])
        fallback.build_adapter.assert_not_called()
        # (C) a broken Questionnaires PDF fails the list: skip with the
        # reason, and the legacy proposer does not run.
        export.unlink()
        broken = self.master / "Doc" / "Questionnaires" / "q.pdf"
        broken.parent.mkdir(parents=True)
        broken.write_bytes(b"%PDF-1.4 broken")
        prep._PREP_BOARD.clear()
        screen, fallback, runner = self.run_labels()
        runner.assert_not_called()
        fallback.build_adapter.assert_not_called()
        fallback.run.assert_not_called()
        row = self.board()["label proposals"]
        self.assertEqual("skip", row[0])
        self.assertIn("the document list failed: PayloadBuildError", row[2])
        self.assertIn("The label fill did not run. The document list failed",
                      screen)

    def test_39_the_legacy_proposer_never_sends_a_left_out_file(self) -> None:
        import hashlib
        legacy = prep._varprofile_import("propose_from_documents")
        export = self.write_export("Questionnaires")
        copy = self.survey / "Programs" / "codebook export.csv"
        copy.parent.mkdir(parents=True)
        copy.write_bytes(export.read_bytes())
        candidates = [{"file": str(path.relative_to(self.survey))}
                      for path in (export, copy)]
        used, skipped = legacy.gather_documents(self.survey, candidates)
        self.assertEqual(2, len(used))
        used, skipped = legacy.gather_documents(
            self.survey, candidates,
            exclude_sha256=[hashlib.sha256(export.read_bytes()).hexdigest()])
        self.assertEqual([], used)
        self.assertEqual({"left out: it looks like a data export"},
                         {item["note"] for item in skipped})

    def test_40_only_category_gaps_start_no_session(self) -> None:
        _pdf(self.master / "Doc" / "Questionnaires" / "q.pdf", "Q1. Your age?")
        self.summary["variables"][0].update(
            status="no_value_labels", needs_variable_label=False,
            needs_value_labels=True)
        _, fallback, runner = self.run_labels()
        runner.assert_not_called()
        fallback.build_adapter.assert_not_called()
        row = self.board()["label proposals"]
        self.assertEqual(("skip", "every variable has a label"), (row[0], row[2]))

    def test_41_the_lines_and_the_board(self) -> None:
        _pdf(self.master / "Doc" / "Questionnaires" / "q.pdf", "Q1. Your age?")
        (self.master / "Doc" / "Technical").mkdir(parents=True)
        (self.master / "Doc" / "Technical" / "r.pdf").write_bytes(b"%PDF broken")
        self.write_export("Questionnaires")
        runner = mock.Mock(return_value={
            "status": "proposals_written",
            "artifact": {"proposals": [{"proposed_variable_label": {"text": "A"}}],
                         "conflicts": [], "unresolved": [{}] * 3},
            "planned_batches": 4,
            "failed_batches": ({"number": 2, "error": "GatewayError",
                                "variables": 20},)})
        survey_tools = prep._varprofile_import("label_fill_sources").survey_tools
        real = survey_tools.document_rows

        def cut(path):
            found = real(path)
            return survey_tools.DocumentRows(found.rows, found.problem, True)

        with mock.patch.object(survey_tools, "document_rows", side_effect=cut):
            screen, _, _ = self.run_labels(runner=runner, answer=False)
        # The not-listed line and the left-out line come before the
        # session step, and the Questionnaires line says that harmonization
        # agents can still read the file.
        step = screen.index("questionnaire label proposals")
        pdf_line = screen.index("The label fill did not read Doc/Technical/r.pdf. "
                                "The PDF does not open")
        left = screen.index("The label fill did not read "
                            "Doc/Questionnaires/export.csv.")
        self.assertLess(pdf_line, step)
        self.assertLess(left, step)
        self.assertIn(prep.STILL_READABLE, screen[left:step])
        # The board line has no category count and names the failed batch.
        row = self.board()["label proposals"]
        self.assertNotIn("category", row[2])
        self.assertEqual(
            "1 variable label proposal(s); 0 conflict(s); 3 unresolved; "
            "1 of 4 batches failed (GatewayError). Its 20 variables stay "
            "open; 1 data export(s) left out", row[2])

    def test_the_fill_gets_the_live_line_of_the_screen(self) -> None:
        # Added (2026-10-09, labels progress). Owner, 2026-10-09: "maybe it
        # should provide update on wahts happening like whats in the section
        # agents...".
        import prep_screen

        _pdf(self.master / "Doc" / "Questionnaires" / "q.pdf", "Q1. Your age?")
        view = prep_screen.PilotView(
            self.survey, self.prep_dir, stream=io.StringIO(),
            ask=lambda prompt: self.fail(f"a question was asked: {prompt}"))
        _, _, runner = self.run_labels(view=view)
        # (W) on the vertical screen, the fill gets the live line.
        runner.assert_called_once()
        self.assertIsInstance(runner.call_args.kwargs["progress"],
                              prep_screen.LabelFillProgress)
        self.assertIsNone(view.live)
        # (C) without the vertical screen, the fill gets no display.
        prep._PREP_BOARD.clear()
        _, _, runner = self.run_labels()
        self.assertIsNone(runner.call_args.kwargs["progress"])

    def test_the_display_reaches_the_session(self) -> None:
        seen = {}

        def run(*args, **kwargs):
            seen.update(kwargs)
            return SimpleNamespace(artifact={}, artifact_path=Path("x"),
                                   candidate_count=0, batch_count=0, usage={})

        display = object()
        session = SimpleNamespace(run_questionnaire_label_proposals=run)
        with mock.patch.object(prep, "_questionnaire_label_modules",
                               return_value=(session, None)):
            prep._run_questionnaire_label_proposals(
                self.survey, self.prep_dir, self.book, progress=display)
        # (W) the display goes to the session as it is.
        self.assertIs(display, seen["progress"])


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


class TestExactFactsComeFirst(unittest.TestCase):
    """Spec test 38. It closes probe A: before this build, the session took
    its candidates from the workbook before the exact facts reached it, so
    a model guess could win over a DDI label. The run uses the real
    profiler, the real completeness check, the real session and the real
    review. Only the model is a script. All files are invented."""

    DDI = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<codeBook xmlns="ddi:codebook:2_5"><fileDscr ID="F1"><fileTxt>'
           '<fileName>people.dta</fileName></fileTxt></fileDscr>'
           '<var name="x"><labl>Exact label of x</labl></var></codeBook>')

    def test_38_a_ddi_label_is_not_sent_and_reaches_the_workbook(self) -> None:
        import pandas as pd

        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        survey = Path(holder.name).resolve() / "GEO_2024_LFS"
        master = survey / "GEO_2024_LFS_V01_M"
        stata = master / "Data" / "Stata"
        stata.mkdir(parents=True)
        pd.DataFrame({"x": [1.5, 2.5, 3.5, 4.5] * 5,
                      "q2": [10, 20, 30, 40] * 5}).to_stata(
            stata / "people.dta", write_index=False)
        technical = master / "Doc" / "Technical"
        technical.mkdir(parents=True)
        (technical / "codebook.xml").write_text(self.DDI, encoding="utf-8")
        _pdf(master / "Doc" / "Questionnaires" / "q.pdf",
             "Q2. How many hours did you work?")
        prep_dir = survey / "Work" / prep.PREP_DIRNAME
        with contextlib.redirect_stdout(io.StringIO()):
            profile = prep.build_the_profiles(survey, prep_dir)
        self.assertEqual("built", profile["status"])

        session = prep._varprofile_import("questionnaire_label_session")
        assigned: list[str] = []

        class Runner:
            def __init__(self, dispatch, observer):
                self.dispatch, self.observer = dispatch, observer

            def queue_documents(self, documents):
                raise AssertionError("no document is attached")

            def run_turn(self, text, *, retry_text=None):
                opening = json.loads(text)
                assigned.extend(item["source_variable"]
                                for item in opening["assigned_sources"])
                pdf = opening["questionnaire_manifest"]["documents"][0]["id"]
                self.observer({"request_no": 1, "status": "completed",
                               "input_tokens": 1, "output_tokens": 1,
                               "tool_calls": [], "outcomes": [],
                               "empty_reply": False, "elapsed_seconds": 0.1})
                reply = json.loads(self.dispatch(session.TOOL_NAME, {
                    "proposals": [{
                        "source_dataset": "people.dta", "source_variable": "q2",
                        "question": {"document_id": pdf, "page": 1,
                                     "question_id": "Q2",
                                     "text_en": "How many hours did you work?",
                                     "text_original": None,
                                     "translation_status": "source_english"},
                        "source_binding": {"basis": "exact_question_id",
                                           "evidence": "printed id",
                                           "certainty": "high"},
                        "proposed_variable_label": {
                            "text": "Hours worked last week",
                            "certainty": "high", "limitations": []},
                        "certainty": "high", "limitations": []}],
                    "unresolved": []}))
                assert reply["status"] == "accepted", reply

            def usage(self):
                return {"requests": 1, "input_tokens": 1, "output_tokens": 1}

        def factory(_provider, _prompt, _tools, dispatch, *, observer=None):
            return Runner(dispatch, observer)

        args = SimpleNamespace(labels_live=True, profile_live=True,
                               profile_how="--profile",
                               apply_proposed_labels=True, workbook=None)
        prep._PREP_BOARD.clear()
        with mock.patch.object(session.readiness_chat, "build_runner", factory), \
                contextlib.redirect_stdout(io.StringIO()):
            prep.check_and_propose_labels(
                args, survey, prep_dir, "wb_gateway", profile, None)

        # (C) x has an exact DDI label, so the model never got it.
        self.assertEqual(["q2"], assigned)
        book = openpyxl.load_workbook(profile["workbook"], read_only=True)
        try:
            rows = book["raw_variable_profile"].iter_rows(values_only=True)
            heading = list(next(rows))
            by_name = {row[heading.index("variable")]: dict(zip(heading, row))
                       for row in rows}
        finally:
            book.close()
        # The DDI label reaches the workbook as an exact recovery, and the
        # reviewed model proposal fills q2.
        self.assertEqual("Exact label of x", by_name["x"]["variable_label"])
        self.assertEqual("recovered (exact)", by_name["x"]["label_source"])
        self.assertEqual("Hours worked last week", by_name["q2"]["variable_label"])
        self.assertEqual("reviewed", by_name["q2"]["label_source"])
