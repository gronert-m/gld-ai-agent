#!/usr/bin/env python3
"""Writing applicability acceptances into the harmonizer workbook.

The one rule every test here defends: a human decision is never
overwritten. The pass touches a row only when harmonizer_review_status
is blank, "not_reviewed", "machine_proposed", or "needs_review". A
filled needs_review row keeps the refresh flag sentence in its note,
and every written note carries the first-match guard line.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                       / "readiness" / "tests"))

import openpyxl

import prep_fixtures
import variable_applicability as va
import workbook_applicability as wa

HEAD = ["source_dataset", "variable", "variable_label",
        "harmonizer_review_status", "selected_gld_target", "harmonizer_note"]


def build_workbook(path: Path, rows) -> Path:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = wa.PROFILE_SHEET
    sheet.append(HEAD)
    for row in rows:
        sheet.append(list(row))
    book.save(path)
    book.close()
    return path


def read_rows(path: Path) -> dict:
    """Rows keyed by (dataset, variable), values keyed by column name."""
    book = openpyxl.load_workbook(path, read_only=True)
    sheet = book[wa.PROFILE_SHEET]
    rows = sheet.iter_rows(values_only=True)
    head = list(next(rows))
    body = {}
    for row in rows:
        record = dict(zip(head, row))
        body[(record["source_dataset"], record["variable"])] = record
    book.close()
    return body


def acceptance(concept, dataset, variable, also_plausible=(), **extra):
    return {"concept": concept, "dataset": dataset, "variable": variable,
            "also_plausible": list(also_plausible), **extra}


class WorkbookCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.book = build_workbook(
            self.tmp / "geo_2023_harmonizer_workbook.xlsx",
            rows=[
                # A person accepted this row. It must survive every run.
                ["hh.dta", "age", "Age of the person",
                 "accepted", "age", "checked against the questionnaire"],
                # A blank status, an untouched machine default, an earlier
                # machine proposal, and a refresh-flagged row.
                ["hh.dta", "sex", "Sex", None, None, None],
                ["hh.dta", "urb", "Urban or rural", "not_reviewed", "", ""],
                ["hh.dta", "wage", "Monthly wage", "machine_proposed",
                 "wage_total", "accepted wage as first match"],
                ["hh.dta", "region", "Region code", "needs_review",
                 "subnatid1", "an old human note"],
                # A person typed a target but left the status default.
                ["hh.dta", "relharm", "Relationship", "not_reviewed",
                 "relationharm", ""],
            ])


class TestGuardLine(unittest.TestCase):
    def test_the_guard_line_renders_with_the_unexamined_names(self):
        self.assertEqual(
            "accepted q104 as first match; also plausible, not examined: "
            "age_yrs, q105",
            wa.guard_line("q104", ["age_yrs", "q105"]))

    def test_no_later_candidates_gives_the_short_form(self):
        self.assertEqual("accepted q104 as first match", wa.guard_line("q104"))


class TestTheStatusGate(WorkbookCase):
    def test_a_human_row_survives(self):
        """The direction that must hold: a person's decision stands."""
        wa.apply(self.book, [acceptance("age", "hh.dta", "age", ["q4"])])
        row = read_rows(self.book)[("hh.dta", "age")]
        self.assertEqual("accepted", row["harmonizer_review_status"])
        self.assertEqual("age", row["selected_gld_target"])
        self.assertEqual("checked against the questionnaire",
                         row["harmonizer_note"])

    def test_the_untouched_human_row_is_reported_not_hidden(self):
        outcome = wa.apply(self.book, [acceptance("age", "hh.dta", "age")])
        self.assertEqual([("hh.dta", "age")],
                         [entry["key"] for entry in outcome["kept_human"]])
        self.assertFalse(outcome["written"])

    def test_a_blank_row_is_filled(self):
        outcome = wa.apply(
            self.book, [acceptance("male", "hh.dta", "sex", ["gender2"])])
        row = read_rows(self.book)[("hh.dta", "sex")]
        self.assertEqual("machine_proposed", row["harmonizer_review_status"])
        self.assertEqual("male", row["selected_gld_target"])
        self.assertIn("accepted sex as first match; also plausible, "
                      "not examined: gender2", row["harmonizer_note"])
        self.assertEqual(1, outcome["filled_blank"])
        self.assertTrue(outcome["written"])

    def test_a_not_reviewed_row_is_filled(self):
        outcome = wa.apply(self.book, [acceptance("urban", "hh.dta", "urb")])
        row = read_rows(self.book)[("hh.dta", "urb")]
        self.assertEqual("machine_proposed", row["harmonizer_review_status"])
        self.assertEqual("urban", row["selected_gld_target"])
        self.assertEqual(1, outcome["filled_not_reviewed"])

    def test_a_machine_proposed_row_is_replaced(self):
        outcome = wa.apply(
            self.book, [acceptance("wage_nc", "hh.dta", "wage", ["earn2"])])
        row = read_rows(self.book)[("hh.dta", "wage")]
        self.assertEqual("machine_proposed", row["harmonizer_review_status"])
        self.assertEqual("wage_nc", row["selected_gld_target"])
        self.assertIn("accepted wage as first match; also plausible, "
                      "not examined: earn2", row["harmonizer_note"])
        self.assertEqual(1, outcome["replaced_machine"])

    def test_a_needs_review_row_is_filled_and_keeps_the_flag(self):
        outcome = wa.apply(
            self.book, [acceptance("subnatid1", "hh.dta", "region", ["reg2"])])
        row = read_rows(self.book)[("hh.dta", "region")]
        self.assertEqual("machine_proposed", row["harmonizer_review_status"])
        self.assertEqual("subnatid1", row["selected_gld_target"])
        self.assertIn(wa.REFRESH_FLAG, row["harmonizer_note"])
        self.assertIn("accepted region as first match; also plausible, "
                      "not examined: reg2", row["harmonizer_note"])
        self.assertEqual(1, outcome["filled_needs_review"])

    def test_the_flag_survives_a_second_machine_write(self):
        """The refresh flag must not vanish when a later run rewrites
        the machine-proposed note it landed in."""
        wa.apply(self.book, [acceptance("subnatid1", "hh.dta", "region")])
        wa.apply(self.book, [acceptance("subnatid2", "hh.dta", "region")])
        row = read_rows(self.book)[("hh.dta", "region")]
        self.assertEqual("subnatid2", row["selected_gld_target"])
        self.assertIn(wa.REFRESH_FLAG, row["harmonizer_note"])

    def test_a_typed_target_under_a_default_status_is_not_erased(self):
        outcome = wa.apply(
            self.book, [acceptance("relationcs", "hh.dta", "relharm")])
        row = read_rows(self.book)[("hh.dta", "relharm")]
        self.assertEqual("relationharm", row["selected_gld_target"])
        self.assertEqual([("hh.dta", "relharm")],
                         [entry["key"]
                          for entry in outcome["skipped_inconsistent"]])

    def test_a_rejected_status_also_survives(self):
        """Any status outside the fillable four is a human decision."""
        build_workbook(self.tmp / "one.xlsx",
                       [["hh.dta", "sex", "Sex", "rejected", "", "no"]])
        outcome = wa.apply(self.tmp / "one.xlsx",
                           [acceptance("male", "hh.dta", "sex")])
        row = read_rows(self.tmp / "one.xlsx")[("hh.dta", "sex")]
        self.assertEqual("rejected", row["harmonizer_review_status"])
        self.assertEqual(1, len(outcome["kept_human"]))
        self.assertFalse(outcome["written"])


class TestBothDirectionsInOneRun(WorkbookCase):
    def test_one_run_fills_the_machine_rows_and_spares_the_human_row(self):
        outcome = wa.apply(self.book, [
            acceptance("age", "hh.dta", "age", ["q4"]),
            acceptance("male", "hh.dta", "sex", ["gender2"]),
            acceptance("urban", "hh.dta", "urb"),
            acceptance("wage_nc", "hh.dta", "wage"),
            acceptance("subnatid1", "hh.dta", "region"),
        ])
        rows = read_rows(self.book)
        self.assertEqual("accepted",
                         rows[("hh.dta", "age")]["harmonizer_review_status"])
        for variable, target in (("sex", "male"), ("urb", "urban"),
                                 ("wage", "wage_nc"), ("region", "subnatid1")):
            self.assertEqual("machine_proposed",
                             rows[("hh.dta", variable)]["harmonizer_review_status"])
            self.assertEqual(target,
                             rows[("hh.dta", variable)]["selected_gld_target"])
        self.assertEqual(4, len(outcome["changes"]))
        self.assertEqual(1, len(outcome["kept_human"]))

    def test_a_second_identical_run_changes_nothing(self):
        acceptances = [acceptance("male", "hh.dta", "sex", ["gender2"]),
                       acceptance("subnatid1", "hh.dta", "region")]
        wa.apply(self.book, acceptances)
        before = read_rows(self.book)
        wa.apply(self.book, acceptances)
        self.assertEqual(before, read_rows(self.book))


class TestBookkeeping(WorkbookCase):
    def test_an_acceptance_with_no_workbook_row_lands_in_unmatched(self):
        outcome = wa.apply(self.book,
                           [acceptance("male", "hh.dta", "missing_var")])
        self.assertEqual([{"dataset": "hh.dta", "variable": "missing_var",
                           "concept": "male"}], outcome["unmatched"])
        self.assertFalse(outcome["written"])

    def test_two_concepts_on_one_variable_write_the_first_and_report(self):
        outcome = wa.apply(self.book, [
            acceptance("male", "hh.dta", "sex"),
            acceptance("gender_cs", "hh.dta", "sex"),
        ])
        row = read_rows(self.book)[("hh.dta", "sex")]
        self.assertEqual("male", row["selected_gld_target"])
        self.assertEqual([{"dataset": "hh.dta", "variable": "sex",
                           "written": "male", "skipped": "gender_cs"}],
                         outcome["conflicts"])

    def test_the_dataset_matches_on_the_basename(self):
        wa.apply(self.book,
                 [acceptance("male", "S_V01_M/Data/Stata/hh.dta", "sex")])
        row = read_rows(self.book)[("hh.dta", "sex")]
        self.assertEqual("male", row["selected_gld_target"])

    def test_an_unsure_acceptance_says_so_in_the_note(self):
        wa.apply(self.book,
                 [acceptance("male", "hh.dta", "sex", certainty="unsure")])
        row = read_rows(self.book)[("hh.dta", "sex")]
        self.assertIn("unsure", row["harmonizer_note"])

    def test_companions_are_named_in_the_note(self):
        wa.apply(self.book, [acceptance("wage_nc", "hh.dta", "wage",
                                        companions=["wage_unit"])])
        row = read_rows(self.book)[("hh.dta", "wage")]
        self.assertIn("companions: wage_unit", row["harmonizer_note"])

    def test_a_missing_profile_sheet_is_reported_without_a_write(self):
        path = self.tmp / "other.xlsx"
        book = openpyxl.Workbook()
        book.active.title = "something_else"
        book.save(path)
        book.close()
        before = path.read_bytes()
        outcome = wa.apply(path, [acceptance("male", "hh.dta", "sex")])
        self.assertTrue(outcome["missing_sheet"])
        self.assertFalse(outcome["written"])
        self.assertEqual(before, path.read_bytes())

    def test_a_workbook_without_the_review_columns_is_refused(self):
        path = build_workbook(self.tmp / "bare.xlsx", [])
        book = openpyxl.load_workbook(path)
        book[wa.PROFILE_SHEET].delete_cols(HEAD.index("harmonizer_note") + 1)
        book.save(path)
        book.close()
        with self.assertRaisesRegex(ValueError, "harmonizer_note"):
            wa.apply(path, [acceptance("male", "hh.dta", "sex")])

    def test_duplicate_workbook_rows_are_refused_without_a_write(self):
        path = build_workbook(self.tmp / "twice.xlsx", [
            ["hh.dta", "sex", "Sex", None, None, None],
            ["hh.dta", "sex", "Sex again", None, None, None],
        ])
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "duplicate variable identity"):
            wa.apply(path, [acceptance("male", "hh.dta", "sex")])
        self.assertEqual(before, path.read_bytes())


class TestLoadingTheReport(unittest.TestCase):
    def test_a_flat_acceptances_list_loads(self):
        report = {"acceptances": [acceptance("male", "hh.dta", "sex")]}
        self.assertEqual(1, len(wa.load_acceptances(report)))

    def test_per_dataset_groups_fill_the_dataset_field(self):
        report = {"datasets": [
            {"dataset": "hh.dta",
             "acceptances": [{"concept": "male", "variable": "sex"}]}]}
        loaded = wa.load_acceptances(report)
        self.assertEqual([("male", "hh.dta", "sex")],
                         [(a["concept"], a["dataset"], a["variable"])
                          for a in loaded])

    def test_per_concept_groups_fill_the_concept_field(self):
        # The key is "acceptance", the name variable_applicability.py
        # writes. The loader read "accepted" before, a key no shipped
        # file ever carried, and returned [] on every real report.
        report = {"concepts": [
            {"concept": "male",
             "acceptance": {"dataset": "hh.dta", "variable": "sex"}}]}
        loaded = wa.load_acceptances(report)
        self.assertEqual([("male", "hh.dta", "sex")],
                         [(a["concept"], a["dataset"], a["variable"])
                          for a in loaded])

    def test_an_open_concept_carries_none_and_is_skipped(self):
        report = {"concepts": [
            {"concept": "male",
             "acceptance": {"dataset": "hh.dta", "variable": "sex"}},
            {"concept": "urban", "acceptance": None}]}
        loaded = wa.load_acceptances(report)
        self.assertEqual(["male"], [a["concept"] for a in loaded])

    def test_the_dead_key_accepted_is_not_read(self):
        # No shipped writer ever used "accepted" (checked against the
        # whole git history of variable_applicability.py), so the
        # loader must not resurrect it.
        report = {"concepts": [
            {"concept": "male",
             "accepted": {"dataset": "hh.dta", "variable": "sex"}}]}
        self.assertEqual([], wa.load_acceptances(report))

    def test_an_incomplete_entry_is_dropped(self):
        report = {"acceptances": [{"concept": "male", "dataset": "hh.dta"}]}
        self.assertEqual([], wa.load_acceptances(report))

    def test_a_report_file_on_disk_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "variable_applicability.json"
            path.write_text(
                '{"acceptances": [{"concept": "male", "dataset": "hh.dta",'
                ' "variable": "sex"}]}', encoding="utf-8")
            self.assertEqual(1, len(wa.load_acceptances(path)))


class _RealWriterOutcome:
    """The outcome shape run_applicability expects from an adapter."""

    def __init__(self, obj):
        self.obj = obj
        self.valid = True
        self.errors = ()


class _RealWriterAdapter:
    """One scripted outcome per classify call, cache-keyed like the
    sibling suite's fake."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.config = SimpleNamespace(model=SimpleNamespace(id="fake-wb-1"))

    def classify(self, packet):
        return self.outcomes.pop(0)

    def attribution(self):
        return {"provider": "fake"}


class TestLoadingTheFileTheWriterWrites(unittest.TestCase):
    """load_acceptances against variable_applicability.json exactly as
    run_applicability writes it, not against a hand-shaped dict. This
    is the pairing the workbook writer runs on in the pipeline."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.fixture = prep_fixtures.make_mini_survey(Path(cls._tmp.name))
        cls.metadata_dir = cls.fixture["metadata_dir"]

    def setUp(self):
        # A repeat run with identical packets answers from the disk
        # cache. Each test must reach its own adapter, so start cold.
        (self.metadata_dir / va.CACHE_NAME).unlink(missing_ok=True)

    def run_pass(self, adapter):
        return va.run_applicability(self.fixture["stata_dir"],
                                    self.metadata_dir, adapter,
                                    schema_root=self.fixture["schema_root"])

    def sidecar(self) -> Path:
        return self.metadata_dir / va.SIDECAR_JSON

    def test_a_real_report_returns_the_acceptances(self):
        answer = _RealWriterOutcome({"acceptances": [
            {"concept": "age", "variable": "age", "certainty": "sure",
             "evidence": "label Age in years",
             "companions": [], "also_plausible": []}]})
        empty = lambda: _RealWriterOutcome({"acceptances": []})  # noqa: E731
        result = self.run_pass(
            _RealWriterAdapter([answer, empty(), empty()]))
        self.assertEqual("applicability_ready", result["status"])
        loaded = wa.load_acceptances(self.sidecar())
        self.assertEqual([("age", "persons_visit1.dta", "age")],
                         [(a["concept"], a["dataset"], a["variable"])
                          for a in loaded])

    def test_a_real_report_with_no_acceptances_returns_empty(self):
        empty = lambda: _RealWriterOutcome({"acceptances": []})  # noqa: E731
        result = self.run_pass(
            _RealWriterAdapter([empty(), empty(), empty()]))
        self.assertEqual("nothing_accepted", result["status"])
        self.assertEqual([], wa.load_acceptances(self.sidecar()))


if __name__ == "__main__":
    unittest.main()
