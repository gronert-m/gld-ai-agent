#!/usr/bin/env python3
"""Per-proposal label acceptance: grouped consent over the workbook write.

The flow under test replaces the old single batch yes. Proposals are
shown numbered, grouped per dataset. Per group a person writes all,
chooses numbers, or presses Enter to skip. One typed yes at the end is
the consent, and it covers exactly the chosen set.

Three rules these tests defend, in both directions:

  * the workbook receives ONLY the chosen labels, and a chosen subset
    is aimed by stable key, never by row number;
  * every decision lands in the PREP log: one consent entry for the
    confirmed write, one decline per group with the count of skipped
    labels;
  * a run with no keyboard writes nothing and logs nothing. A logged
    decline is a person's decision, and EOF has no person behind it.

RESTORED (2026-09-19). The owner brought the profile workbook back, and
these tests with it, from commit ac23170^. Three things changed, each
declared where it happens. The decisions go into the prep log,
prep_log.jsonl in the prep folder, where they went into the data log of
the readiness metadata folder: every prep output is in
Work/harmonization-prep now. The same typed yes also writes the accepted
labels into labels/variable_labels.do in the prep folder, and new
assertions check that file. Prep looks for its workbook in its own
folder (prep.workbooks_in), where it searched the whole survey
(workbook_labels.find_workbooks), so the ambiguity test patches that.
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
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "varprofile"))

import openpyxl

import run_harmonization_prep as prep
import reviewed_labels as reviewed
import ui
import workbook_labels as wl

PROFILE_HEAD = ["source_dataset", "variable", "variable_label", "storage_type"]
VALUES_HEAD = ["source_dataset", "variable", "variable_label", "raw_value",
               "value_label", "n_obs"]


def build_workbook(path: Path, profile_rows, value_rows) -> Path:
    profile_rows = [list(row) for row in profile_rows]
    value_rows = [list(row) for row in value_rows]
    path.parent.mkdir(parents=True, exist_ok=True)
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = wl.PROFILE_SHEET
    sheet.append(PROFILE_HEAD)
    for row in profile_rows:
        sheet.append(row)
    values = book.create_sheet(wl.VALUES_SHEET)
    values.append(VALUES_HEAD)
    for row in value_rows:
        values.append(row)
    marker = book.create_sheet(reviewed.BUILD_MARKER_SHEET)
    marker.append(["key", "value"])
    marker.append(["schema_version", "1"])
    marker.append(["build_id", "test-build"])
    marker.sheet_state = "veryHidden"
    book.save(path)
    book.close()
    if path.name.endswith("_harmonizer_workbook.xlsx"):
        datasets = sorted({str(row[0]) for row in [*profile_rows, *value_rows]})
        stub = path.name.removesuffix("_harmonizer_workbook.xlsx")
        build_id = "test-build"
        build_root = path.parent / "builds" / build_id
        profile_csv = (
            build_root / "csv" / f"{stub}_variable_profile_combined.csv"
        )
        profile_csv.parent.mkdir(parents=True, exist_ok=True)
        with profile_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=[
                "source_dataset", "variable", "variable_label",
            ], lineterminator="\n")
            writer.writeheader()
            for row in profile_rows:
                writer.writerow({
                    "source_dataset": row[0],
                    "variable": row[1],
                    "variable_label": row[2] or "",
                })
        category_csv = (
            build_root / "categorical_csv"
            / f"{stub}_categorical_breakdown_combined.csv"
        )
        category_csv.parent.mkdir(parents=True, exist_ok=True)
        with category_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=[
                "source_dataset", "variable", "raw_value", "value_label",
                "value_kind",
            ], lineterminator="\n")
            writer.writeheader()
            for row in value_rows:
                writer.writerow({
                    "source_dataset": row[0],
                    "variable": row[1],
                    "raw_value": row[3],
                    "value_label": row[4] or "",
                    "value_kind": (
                        "string" if isinstance(row[3], str) else "numeric"
                    ),
                })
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
        project_root = path.parent.parent
        artifact_paths = (
            path, profile_csv, category_csv, candidate_csv, candidate_xlsx,
        )
        artifacts = {
            item.relative_to(project_root).as_posix(): hashlib.sha256(
                item.read_bytes()
            ).hexdigest()
            for item in artifact_paths
        }
        path.with_name(f"{stub}_build.json").write_text(json.dumps({
            "schema_version": 2,
            "state": "complete",
            "build_id": build_id,
            "workbook": path.name,
            "workbook_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "inputs": [{
                "name": name,
                "sha256": hashlib.sha256(name.encode()).hexdigest(),
            } for name in datasets],
            "artifacts": artifacts,
            "name_mapping_sha256": {name: None for name in datasets},
        }), encoding="utf-8")
    return path


def write_report(target: Path, dataset: str, sure=(), unsure=()) -> None:
    target.mkdir(parents=True, exist_ok=True)
    (target / "document_label_proposals.json").write_text(json.dumps({
        "dataset": f"S_V01_M/Data/Stata/{dataset}",
        "proposals_sure": list(sure),
        "proposals_unsure": list(unsure),
    }), encoding="utf-8")


class AcceptanceCase(unittest.TestCase):
    """A two-dataset survey whose reports hold five proposed labels.

    Three of them are VARIABLE labels and two are category labels. Only
    the variable labels are ever offered and written, so the numbered
    listing is hh.dta 1 age, 2 sex and ind.dta 3 job. The two category
    proposals stay in the reports and reach no cell. region already
    carries a label, so it is never offered, only marked raw when a
    write happens.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.survey = self.tmp / "GEO_2024_LFS"
        # CHANGED (2026-09-19, one folder for prep): the prep folder,
        # where it was Work/harmonization-readiness/metadata.
        self.metadata = self.survey / "Work" / "harmonization-prep"
        self.metadata.mkdir(parents=True)
        self.dofile = self.metadata / "labels" / "variable_labels.do"
        self.reviewed = self.metadata / "labels" / reviewed.ARTIFACT_NAME
        self.book = build_workbook(
            self.metadata / "varprofile" / "output"
            / "geo_harmonizer_workbook.xlsx",
            profile_rows=[
                ["hh.dta", "age", None, "int"],
                ["hh.dta", "sex", None, "byte"],
                ["hh.dta", "region", "Region name", "byte"],
                ["ind.dta", "job", None, "str"],
            ],
            value_rows=[
                ["hh.dta", "sex", None, 1, None, 40],
                ["hh.dta", "sex", None, 2, None, 60],
            ])
        hh_dir = self.metadata / "labels" / "hh"
        ind_dir = self.metadata / "labels" / "ind"
        write_report(
            hh_dir, "hh.dta",
            sure=[{"variable": "age",
                   "proposed_variable_label": "Age of the person"},
                  {"variable": "sex", "proposed_variable_label": "Sex",
                   "proposed_value_labels": {"1": "Male"}}],
            unsure=[{"variable": "sex",
                     "proposed_value_labels": {"2": "Female"}}])
        write_report(
            ind_dir, "ind.dta",
            unsure=[{"variable": "job",
                     "proposed_variable_label": "Job of the person"}])
        self.label_gaps = [(Path("hh.dta"), hh_dir), (Path("ind.dta"), ind_dir)]
        self.before = self.book.read_bytes()

    # -- driving the flow -------------------------------------------------

    def run_flow(self, answers: list[str]) -> str:
        """Run the offer with scripted answers. Exhausted answers raise
        EOFError, which is exactly what a run with no keyboard gives."""
        it = iter(answers)

        def scripted_ask(prompt: str) -> str:
            try:
                return next(it)
            except StopIteration:
                raise EOFError

        out = io.StringIO()
        with mock.patch.object(ui, "ask", scripted_ask):
            with contextlib.redirect_stdout(out):
                prep.write_labels_to_workbook(
                    self.survey, self.label_gaps, str(self.book),
                    self.metadata)
        return out.getvalue()

    def exact_category_report(self, dataset="hh.dta", variable="sex",
                              mapping=None, folder_name="exact") -> Path:
        """An exact category recovery, with source evidence.

        A model proposes no category label, so this report is the one way
        a category label still reaches the plan. It sits in its own folder,
        outside the label_gaps targets, so the offer flow never reads it.
        """
        folder = self.metadata / folder_name
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "variable_completeness.json"
        path.write_text(json.dumps({
            "dataset": f"S_V01_M/Data/Stata/{dataset}",
            "variables": [{
                "variable": variable, "resolution_kind": "exact",
                "proposed_value_labels": mapping or {"1": "Male", "2": "Female"},
                "value_labels_source": "Data/Original/hh.sav",
            }],
        }), encoding="utf-8")
        return path

    # -- reading the results back -----------------------------------------

    def consent_entries(self) -> list[dict]:
        # CHANGED (2026-09-19): the prep log, where it was the data log.
        path = self.metadata / "prep_log.jsonl"
        if not path.is_file():
            return []
        entries = [json.loads(line) for line
                   in path.read_text(encoding="utf-8").splitlines()
                   if line.strip()]
        return [e for e in entries if e.get("kind") == "consent"]

    def read_cells(self) -> tuple[dict, dict]:
        book = openpyxl.load_workbook(self.book, read_only=True)
        try:
            profile: dict = {}
            rows = book[wl.PROFILE_SHEET].iter_rows(values_only=True)
            head = list(next(rows))
            for row in rows:
                record = dict(zip(head, row))
                profile[(record["source_dataset"], record["variable"])] = (
                    record.get("variable_label"),
                    record.get(wl.SOURCE_COLUMN))
            values: dict = {}
            rows = book[wl.VALUES_SHEET].iter_rows(values_only=True)
            head = list(next(rows))
            for row in rows:
                record = dict(zip(head, row))
                key = (record["source_dataset"], record["variable"],
                       str(record["raw_value"]))
                values[key] = (record.get("value_label"),
                               record.get(wl.SOURCE_COLUMN))
            return profile, values
        finally:
            book.close()


class TestChoosingNumbers(AcceptanceCase):
    def test_chosen_numbers_write_exactly_those(self) -> None:
        self.run_flow(["1", "", "yes"])
        profile, values = self.read_cells()
        self.assertEqual(("Age of the person", wl.SURE),
                         profile[("hh.dta", "age")])
        # Number 2 was not chosen and ind.dta was skipped whole.
        self.assertEqual((None, None), profile[("hh.dta", "sex")])
        self.assertEqual((None, None), profile[("ind.dta", "job")])
        # No category label is ever written, whatever the report holds.
        self.assertEqual((None, None), values[("hh.dta", "sex", "1")])
        self.assertEqual((None, None), values[("hh.dta", "sex", "2")])
        # This legacy fixture has no provenance column, so the text is kept
        # but cannot be promoted to a trusted raw label.
        self.assertEqual(("Region name", wl.UNKNOWN),
                         profile[("hh.dta", "region")])

    def test_the_rest_is_one_decline_per_group_with_the_count(self) -> None:
        self.run_flow(["1", "", "yes"])
        entries = self.consent_entries()
        approved = [e for e in entries if e["answer"] == "yes"]
        declined = [e for e in entries if e["answer"] == "no"]
        self.assertEqual(1, len(approved))
        self.assertIn("1 of 3", approved[0]["question"])
        self.assertIn(self.book.name, approved[0]["question"])
        self.assertNotIn("outcome", approved[0])
        by_dataset = {e["dataset"]: e for e in declined}
        self.assertEqual({"hh.dta", "ind.dta"}, set(by_dataset))
        self.assertEqual(1, by_dataset["hh.dta"]["labels"])
        self.assertEqual(1, by_dataset["ind.dta"]["labels"])
        for entry in declined:
            self.assertEqual("declined", entry["outcome"])
            self.assertTrue(entry["question"].startswith("write "))

    def test_an_invalid_answer_is_asked_again_not_read_as_a_decline(self) -> None:
        # banana parses to nothing, 9 and 0 are outside the group, and
        # 3-1 is a reversed range. None of them is a decision, so each
        # one re-asks and none reaches the log.
        out = self.run_flow(["banana", "9", "0", "3-1", "1", "", "yes"])
        self.assertIn("Enter to skip", out)
        profile, _ = self.read_cells()
        # NEW (2026-09-19): the one chosen label is in the do-file too.
        self.assertIn('label variable age "Age of the person"  '
                      '// proposed (sure)', self.dofile.read_text())
        self.assertEqual(("Age of the person", wl.SURE),
                         profile[("hh.dta", "age")])
        self.assertEqual(3, len(self.consent_entries()))


class TestSkippingAndDeclining(AcceptanceCase):
    def test_enter_on_every_group_writes_nothing(self) -> None:
        out = self.run_flow(["", ""])
        self.assertEqual(self.before, self.book.read_bytes())
        self.assertIn("nothing written", out)
        self.assertFalse(self.dofile.exists())
        self.assertFalse(self.reviewed.exists())

    def test_enter_on_every_group_logs_one_decline_per_group(self) -> None:
        self.run_flow(["", ""])
        entries = self.consent_entries()
        self.assertEqual(["no", "no"], [e["answer"] for e in entries])
        counts = {e["dataset"]: e["labels"] for e in entries}
        self.assertEqual({"hh.dta": 2, "ind.dta": 1}, counts)

    def test_the_final_no_writes_nothing_and_declines_every_group(self) -> None:
        # The chooser is a selection, not a consent. The typed yes at the
        # end is the consent, and a no there covers the whole write.
        out = self.run_flow(["all", "all", "no"])
        self.assertEqual(self.before, self.book.read_bytes())
        self.assertIn("nothing written", out)
        self.assertFalse(self.dofile.exists())
        self.assertFalse(self.reviewed.exists())
        entries = self.consent_entries()
        self.assertEqual(["no", "no"], [e["answer"] for e in entries])
        counts = {e["dataset"]: e["labels"] for e in entries}
        self.assertEqual({"hh.dta": 2, "ind.dta": 1}, counts)


class TestWritingAll(AcceptanceCase):
    def test_all_in_every_group_writes_all_behind_one_typed_yes(self) -> None:
        out = self.run_flow(["all", "all", "yes"])
        profile, values = self.read_cells()
        self.assertEqual(("Age of the person", wl.SURE),
                         profile[("hh.dta", "age")])
        self.assertEqual(("Sex", wl.SURE), profile[("hh.dta", "sex")])
        self.assertEqual(("Job of the person", wl.UNSURE),
                         profile[("ind.dta", "job")])
        self.assertEqual((None, None), values[("hh.dta", "sex", "1")])
        self.assertEqual((None, None), values[("hh.dta", "sex", "2")])
        self.assertIn("3 label(s) written", out)
        entries = self.consent_entries()
        self.assertEqual(1, len(entries))
        self.assertEqual("yes", entries[0]["answer"])
        self.assertIn("3 of 3", entries[0]["question"])
        # NEW (2026-09-19): the same yes writes the three labels into the
        # do-file, one label variable line each, under each dataset.
        text = self.dofile.read_text()
        self.assertIn("* S_V01_M/Data/Stata/hh.dta", text)
        self.assertIn('label variable age "Age of the person"  '
                      '// proposed (sure)', text)
        self.assertIn('label variable sex "Sex"  // proposed (sure)', text)
        self.assertIn('label variable job "Job of the person"  '
                      '// proposed (unsure)', text)
        self.assertNotIn("Male", text)
        self.assertIn("variable_labels.do: 3 label(s) for 2 dataset(s)",
                      " ".join(out.split()))
        artifact = reviewed.load_artifact(self.reviewed)
        variables = {item["source_variable"]: item
                     for item in artifact["variables"]}
        self.assertEqual("model_proposal_sure",
                         variables["age"]["variable_label"]["provenance"])
        self.assertEqual("model_proposal_unsure",
                         variables["job"]["variable_label"]["provenance"])
        # This legacy fixture had no label_source column. Its existing region
        # text is retained in the workbook but omitted from the artifact
        # because its origin cannot be proven.
        self.assertNotIn("region", variables)
        # "Sex" only repeats the variable name, and the model's category
        # guess never entered the workbook. Neither can masquerade as reviewed
        # meaning in the artifact.
        self.assertNotIn("sex", variables)
        self.assertIn(reviewed.ARTIFACT_NAME, out)
        self.assertIn("accepted workbook labels published", out)


class TestNoKeyboard(AcceptanceCase):
    """Without the explicit apply flag, EOF is not a person's consent."""

    def test_eof_on_the_first_question_writes_nothing_logs_nothing(self) -> None:
        out = self.run_flow([])
        self.assertEqual(self.before, self.book.read_bytes())
        self.assertIn("no keyboard", out)
        self.assertEqual([], self.consent_entries())
        self.assertFalse((self.metadata / "prep_log.jsonl").exists())
        self.assertFalse(self.dofile.exists())
        self.assertFalse(self.reviewed.exists())

    def test_eof_at_the_final_yes_writes_nothing_logs_nothing(self) -> None:
        # This is why the final gate is not ask_to: ask_to reads EOF as a
        # no, and a no here is logged as a person's decline.
        out = self.run_flow(["all", "all"])
        self.assertEqual(self.before, self.book.read_bytes())
        self.assertIn("no keyboard", out)
        self.assertEqual([], self.consent_entries())
        self.assertFalse(self.reviewed.exists())


class TestExplicitApply(AcceptanceCase):
    def apply_explicit(self, *, override="fixture", label_gaps=None):
        if override == "fixture":
            override = self.book
        output = io.StringIO()
        with mock.patch.object(ui, "ask", side_effect=AssertionError(
                "explicit consent must not ask for a keyboard")), \
                mock.patch.object(prep, "board_row") as board, \
                contextlib.redirect_stdout(output):
            prep.write_labels_to_workbook(
                self.survey, self.label_gaps if label_gaps is None else label_gaps,
                override, self.metadata, apply_proposals=True)
        return output.getvalue(), board.call_args_list

    def test_writes_both_confidences_without_keyboard_and_records_flag(self):
        raw = self.survey / "hh.dta"
        raw.write_bytes(b"raw data must not be opened or changed")
        output, rows = self.apply_explicit()
        profile, values = self.read_cells()
        self.assertEqual(("Age of the person", wl.SURE), profile[("hh.dta", "age")])
        self.assertEqual(("Job of the person", wl.UNSURE), profile[("ind.dta", "job")])
        self.assertEqual((None, None), values[("hh.dta", "sex", "1")])
        self.assertEqual((None, None), values[("hh.dta", "sex", "2")])
        self.assertEqual(("Region name", wl.UNKNOWN),
                         profile[("hh.dta", "region")])
        self.assertEqual(b"raw data must not be opened or changed", raw.read_bytes())
        self.assertIn("3 label(s) written", output)
        self.assertEqual("ok", rows[-1].args[0])
        self.assertIn("3 labels written (2 sure, 1 unsure", rows[-1].args[2])
        consent, = self.consent_entries()
        self.assertEqual("yes", consent["answer"])
        self.assertEqual("--apply-proposed-labels", consent["consent_source"])
        self.assertEqual(3, consent["labels"])
        # NEW (2026-09-19): the flag writes the do-file too.
        self.assertIn("in variable_labels.do", rows[-1].args[2])
        self.assertIn('label variable job "Job of the person"',
                      self.dofile.read_text())

    def test_existing_and_previously_proposed_cells_are_not_relabelled(self):
        self.apply_explicit()
        before_second = self.book.read_bytes()
        output, rows = self.apply_explicit()
        self.assertEqual(before_second, self.book.read_bytes())
        self.assertEqual("ok", rows[-1].args[0])
        self.assertIn("0 labels written", rows[-1].args[2])
        self.assertIn("Nothing to write", output)
        self.assertEqual(1, len(self.consent_entries()))

    def test_unmarked_existing_labels_are_not_exported_with_guessed_provenance(self):
        build_workbook(
            self.book,
            profile_rows=[["hh.dta", "region", "Region name", "byte"]],
            value_rows=[],
        )
        report_dir = self.metadata / "labels" / "region_only"
        write_report(report_dir, "hh.dta", sure=[{
            "variable": "region", "proposed_variable_label": "Region name",
        }])

        output, rows = self.apply_explicit(
            label_gaps=[(Path("hh.dta"), report_dir)]
        )

        self.assertFalse(self.reviewed.exists())
        self.assertEqual("ok", rows[-1].args[0])
        self.assertIn("source markers unresolved", rows[-1].args[2])
        self.assertIn("was not published", output)

    def test_new_proposal_does_not_promote_an_unmarked_legacy_label(self):
        build_workbook(
            self.book,
            profile_rows=[
                ["hh.dta", "region", "Legacy text", "byte"],
                ["hh.dta", "age", None, "byte"],
            ],
            value_rows=[],
        )
        report_dir = self.metadata / "labels" / "mixed_legacy"
        write_report(report_dir, "hh.dta", sure=[{
            "variable": "age",
            "proposed_variable_label": "Age in completed years",
        }])

        self.apply_explicit(label_gaps=[(Path("hh.dta"), report_dir)])

        document = json.loads(self.reviewed.read_text(encoding="utf-8"))
        exported = {
            item["source_variable"]: item for item in document["variables"]
        }
        self.assertEqual({"age"}, set(exported))
        self.assertEqual("model_proposal_sure",
                         exported["age"]["variable_label"]["provenance"])
        profile, _ = self.read_cells()
        self.assertEqual(("Legacy text", wl.UNKNOWN),
                         profile[("hh.dta", "region")])

    def test_no_targets_is_an_explicit_zero_count(self):
        _, rows = self.apply_explicit(label_gaps=[])
        self.assertEqual("ok", rows[-1].args[0])
        self.assertIn("0 labels written", rows[-1].args[2])
        self.assertEqual(self.before, self.book.read_bytes())

    def test_no_targets_publish_a_complete_profile_snapshot(self):
        book = openpyxl.load_workbook(self.book)
        for sheet_name in (wl.PROFILE_SHEET, wl.VALUES_SHEET):
            sheet = book[sheet_name]
            source_at = sheet.max_column + 1
            sheet.cell(1, source_at).value = wl.SOURCE_COLUMN
            label_at = 3 if sheet_name == wl.PROFILE_SHEET else 5
            for row in range(2, sheet.max_row + 1):
                sheet.cell(row, source_at).value = (
                    wl.RAW if sheet.cell(row, label_at).value else "missing"
                )
        book.save(self.book)
        book.close()
        before = self.book.read_bytes()

        _, rows = self.apply_explicit(label_gaps=[])

        self.assertEqual(before, self.book.read_bytes())
        self.assertEqual("ok", rows[-1].args[0])
        artifact = reviewed.load_artifact(self.reviewed)
        variables = {
            item["source_variable"]: item for item in artifact["variables"]
        }
        self.assertEqual("source_data",
                         variables["region"]["variable_label"]["provenance"])

    def test_missing_and_ambiguous_workbooks_are_failures(self):
        # CHANGED (2026-09-19): prep looks in its own folder
        # (prep.workbooks_in), so the patch is there.
        for found in ([], [self.book, self.book.with_name("other.xlsx")]):
            with self.subTest(found=found), \
                    mock.patch.object(prep, "workbooks_in", return_value=found):
                _, rows = self.apply_explicit(override=None)
            self.assertEqual("FAIL", rows[-1].args[0])
            self.assertEqual(self.before, self.book.read_bytes())

    def test_missing_required_sheet_does_not_apply_a_partial_write(self):
        # The sheet under test is the variable profile. It used to be the
        # categorical values sheet, which no write needs any more. The
        # values sheet keeps its header and loses its rows, because a
        # value row with no profile row makes the whole book unreadable
        # and that is a different failure.
        book = openpyxl.load_workbook(self.book)
        del book[wl.PROFILE_SHEET]
        values = book[wl.VALUES_SHEET]
        values.delete_rows(2, values.max_row)
        book.save(self.book)
        book.close()
        before = self.book.read_bytes()
        _, rows = self.apply_explicit()
        self.assertEqual("FAIL", rows[-1].args[0])
        self.assertIn("sheets", rows[-1].args[2])
        self.assertEqual(before, self.book.read_bytes())

    def test_missing_or_damaged_proposal_reports_are_failures(self):
        report = self.label_gaps[0][1] / "document_label_proposals.json"
        original = report.read_bytes()
        for text in (None, "broken json", "[]", "{}",
                     json.dumps({"dataset": "hh.dta", "proposals_sure": "bad"})):
            with self.subTest(text=text):
                if text is None:
                    report.unlink()
                else:
                    report.write_text(text, encoding="utf-8")
                _, rows = self.apply_explicit()
                self.assertEqual("FAIL", rows[-1].args[0])
                self.assertEqual(self.before, self.book.read_bytes())
                report.write_bytes(original)

    def test_failed_model_report_is_not_applied_even_with_partial_proposals(self):
        report = self.label_gaps[0][1] / "document_label_proposals.json"
        content = json.loads(report.read_text())
        for status in ("model_call_failed", "model_output_invalid"):
            with self.subTest(status=status):
                content["status"] = status
                report.write_text(json.dumps(content), encoding="utf-8")
                _, rows = self.apply_explicit()
                self.assertEqual("FAIL", rows[-1].args[0])
                self.assertEqual(self.before, self.book.read_bytes())

    def test_dataset_name_collision_is_a_failure_before_any_write(self):
        collision = self.metadata / "labels" / "other_hh"
        write_report(collision, "hh.dta", sure=[{
            "variable": "age", "proposed_variable_label": "Different age"}])
        path = collision / "document_label_proposals.json"
        content = json.loads(path.read_text())
        content["dataset"] = "another_folder/hh.dta"
        path.write_text(json.dumps(content), encoding="utf-8")
        _, rows = self.apply_explicit(
            label_gaps=[*self.label_gaps, (Path("hh.dta"), collision)])
        self.assertEqual("FAIL", rows[-1].args[0])
        self.assertIn("ambiguous", rows[-1].args[2])
        self.assertEqual(self.before, self.book.read_bytes())

    def test_permission_failure_is_reported_and_original_workbook_survives(self):
        with mock.patch.object(wl, "apply", side_effect=PermissionError("Excel is open")):
            output, rows = self.apply_explicit()
        self.assertIn("Excel is open", output)
        self.assertEqual("FAIL", rows[-1].args[0])
        self.assertEqual(self.before, self.book.read_bytes())
        self.assertFalse(self.dofile.exists())

    def test_reviewed_artifact_failure_is_truthful_and_keeps_other_outputs(self):
        with mock.patch.object(reviewed, "write_artifact",
                               side_effect=OSError("artifact is locked")):
            output, rows = self.apply_explicit()
        profile, _ = self.read_cells()
        self.assertEqual(("Age of the person", wl.SURE),
                         profile[("hh.dta", "age")])
        self.assertTrue(self.dofile.exists())
        self.assertFalse(self.reviewed.exists())
        self.assertIn("artifact is locked", output)
        self.assertEqual("FAIL", rows[-1].args[0])
        self.assertIn(f"{reviewed.ARTIFACT_NAME} could not be written",
                      rows[-1].args[2])

        # The accepted workbook is now complete, so there are no blank cells
        # on a retry. That retry must still repair the derived artifact.
        retry_output, retry_rows = self.apply_explicit()
        self.assertTrue(self.reviewed.is_file())
        self.assertEqual("ok", retry_rows[-1].args[0])
        self.assertIn(f"{reviewed.ARTIFACT_NAME} published",
                      retry_rows[-1].args[2])
        self.assertIn("accepted workbook labels published", retry_output)

    def test_string_codes_keep_leading_zero_identity(self):
        # Prep writes no category label, so the identity rule is asserted
        # on workbook_labels.apply itself, one level below the offer.
        build_workbook(self.book,
                       [["hh.dta", "code", None, "str2"]],
                       [["hh.dta", "code", None, "01", None, 1],
                        ["hh.dta", "code", None, "1", None, 1]])
        exact = self.exact_category_report(
            variable="code", mapping={"01": "Leading zero", "1": "Single digit"})
        proposals = wl.load_proposals((), exact_paths=[exact])
        written = wl.apply(self.book, proposals)
        _, values = self.read_cells()
        self.assertEqual(("Leading zero", wl.RECOVERED),
                         values[("hh.dta", "code", "01")])
        self.assertEqual(("Single digit", wl.RECOVERED),
                         values[("hh.dta", "code", "1")])
        self.assertEqual(2, written["filled"])

    def test_no_category_label_reaches_the_workbook(self):
        """The report carries two category proposals. Neither is written."""
        self.apply_explicit()
        _, values = self.read_cells()
        self.assertEqual((None, None), values[("hh.dta", "sex", "1")])
        self.assertEqual((None, None), values[("hh.dta", "sex", "2")])

    def test_exact_recovery_without_model_report_is_applied_with_own_marker(self):
        target = self.label_gaps[0][1]
        (target / "document_label_proposals.json").unlink()
        (target / "variable_completeness.json").write_text(json.dumps({
            "dataset": "Data/Stata/hh.dta", "variables": [{
                "variable": "age", "resolution_kind": "exact",
                "proposed_variable_label": "Age from exact source",
                "proposed_value_labels": {},
                "variable_label_source": "Data/Codebook/import.do:18",
            }],
        }), encoding="utf-8")
        _, rows = self.apply_explicit(label_gaps=[self.label_gaps[0]])
        profile, _ = self.read_cells()
        self.assertEqual(("Age from exact source", "recovered (exact)"),
                         profile[("hh.dta", "age")])
        self.assertEqual("ok", rows[-1].args[0])
        self.assertIn("1 exact", rows[-1].args[2])


class TestReadGroupChoice(unittest.TestCase):
    """Pure. No workbook, no terminal."""

    VALID = set(range(1, 8))

    def choice(self, answer: str):
        return prep.read_group_choice(answer, self.VALID)

    def test_enter_means_skip(self) -> None:
        self.assertEqual(("skip", set()), self.choice(""))
        self.assertEqual(("skip", set()), self.choice("   "))

    def test_all_means_every_number(self) -> None:
        self.assertEqual(("all", self.VALID), self.choice("all"))
        self.assertEqual(("all", self.VALID), self.choice(" ALL "))

    def test_number_lists_and_ranges(self) -> None:
        self.assertEqual(("some", {1, 2, 3, 7}), self.choice("1-3,7"))
        self.assertEqual(("some", {7}), self.choice("7"))
        self.assertEqual(("some", {1, 2, 3}), self.choice("1 - 3"))
        self.assertEqual(("some", {2, 4}), self.choice("4,2"))

    def test_what_does_not_parse_is_invalid_not_a_skip(self) -> None:
        for answer in ("banana", "3-1", "0", "8", "1,,2", "1-2-3", "yes"):
            self.assertEqual(("invalid", set()), self.choice(answer), answer)

    def test_a_number_outside_the_group_voids_the_whole_answer(self) -> None:
        # Writing a different subset than the person named is worse than
        # asking again, so 1-3 is not salvaged from 1-3,9.
        self.assertEqual(("invalid", set()), self.choice("1-3,9"))


class TestGrouping(AcceptanceCase):
    def plan_groups(self):
        reports = [target / "document_label_proposals.json"
                   for _, target in self.label_gaps]
        proposals = wl.load_proposals(
            reports, exact_paths=[self.exact_category_report()])
        return prep.group_label_proposals(wl.plan(self.book, proposals))

    def test_numbers_are_stable_and_grouped_per_dataset(self) -> None:
        groups = self.plan_groups()
        self.assertEqual(["hh.dta", "ind.dta"], [g["dataset"] for g in groups])
        numbers = [item["n"] for g in groups for item in g["items"]]
        self.assertEqual([1, 2, 3, 4, 5], numbers)
        # The same plan shows the same numbers on every run.
        again = self.plan_groups()
        self.assertEqual([item["key"] for g in groups for item in g["items"]],
                         [item["key"] for g in again for item in g["items"]])

    def test_every_item_carries_its_stable_key(self) -> None:
        groups = self.plan_groups()
        keys = [item["key"] for g in groups for item in g["items"]]
        self.assertEqual([("hh.dta", "age"), ("hh.dta", "sex"),
                          ("hh.dta", "sex", "numeric:1e0"),
                          ("hh.dta", "sex", "numeric:2e0"),
                          ("ind.dta", "job")], keys)

    def test_the_display_line_shows_label_and_certainty(self) -> None:
        groups = self.plan_groups()
        texts = {item["n"]: item["text"] for g in groups for item in g["items"]}
        self.assertEqual('age: "Age of the person" (sure)', texts[1])
        self.assertEqual('sex = 1: "Male" (from exact source)', texts[3])
        self.assertEqual('sex = 2: "Female" (from exact source)', texts[4])
        self.assertEqual('job: "Job of the person" (unsure)', texts[5])

    def test_exact_source_is_not_displayed_as_unsure(self) -> None:
        groups = prep.group_label_proposals({"sheets": {"profile": {"changes": [{
            "key": ("hh.dta", "age"), "label": "Age", "mark": "recovered (exact)",
        }]}}})
        self.assertEqual('age: "Age" (from exact source)', groups[0]["items"][0]["text"])


class TestApplyWithKeys(AcceptanceCase):
    """The subset write in workbook_labels itself, below the chooser."""

    def proposals(self):
        return wl.load_proposals(
            [target / "document_label_proposals.json"
             for _, target in self.label_gaps],
            exact_paths=[self.exact_category_report()])

    def test_only_the_named_keys_are_written(self) -> None:
        written = wl.apply(self.book, self.proposals(),
                           keys=[("hh.dta", "age")])
        self.assertEqual(1, written["filled"])
        self.assertEqual(1, written["sheets"][wl.PROFILE_SHEET]["sure"])
        profile, values = self.read_cells()
        self.assertEqual(("Age of the person", wl.SURE),
                         profile[("hh.dta", "age")])
        self.assertEqual((None, None), profile[("hh.dta", "sex")])
        self.assertEqual((None, None), values[("hh.dta", "sex", "1")])
        # A legacy label without provenance is retained but stays unverified.
        self.assertEqual(("Region name", wl.UNKNOWN),
                         profile[("hh.dta", "region")])
        self.assertEqual(0, written["marked_raw"])
        self.assertEqual(1, written["marked_unknown"])

    def test_no_keys_is_the_old_full_write(self) -> None:
        written = wl.apply(self.book, self.proposals())
        self.assertEqual(5, written["filled"])

    def test_a_later_full_write_still_offers_the_rest(self) -> None:
        wl.apply(self.book, self.proposals(), keys=[("hh.dta", "age")])
        written = wl.apply(self.book, self.proposals())
        self.assertEqual(4, written["filled"])
        profile, values = self.read_cells()
        self.assertEqual(("Sex", wl.SURE), profile[("hh.dta", "sex")])
        self.assertEqual(("Male", wl.RECOVERED), values[("hh.dta", "sex", "1")])


if __name__ == "__main__":
    unittest.main()


class TestTheDoFileFollowsTheWorkbook(AcceptanceCase):
    """NEW (2026-09-19). The do-file holds every label the workbook holds
    from a proposal or an exact recovery, the ones of an earlier run too,
    so the two agree after every write."""

    def test_a_second_write_keeps_the_first_labels_in_the_do_file(self):
        self.run_flow(["1", "", "yes"])
        self.run_flow(["all", "all", "yes"])
        text = self.dofile.read_text()
        for line in ('label variable age "Age of the person"',
                     'label variable sex "Sex"',
                     'label variable job "Job of the person"'):
            self.assertEqual(1, text.count(line), line)

    def test_a_raw_label_never_reaches_the_do_file(self):
        self.run_flow(["all", "all", "yes"])
        self.assertNotIn("Region name", self.dofile.read_text())

    def test_the_do_file_opens_and_saves_no_dataset(self):
        self.run_flow(["all", "all", "yes"])
        lines = [line.strip() for line in self.dofile.read_text().splitlines()
                 if line.strip() and not line.strip().startswith("*")]
        self.assertTrue(lines)
        self.assertTrue(all(line.startswith("label variable ")
                            for line in lines), lines)
