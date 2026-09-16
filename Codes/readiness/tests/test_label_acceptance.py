#!/usr/bin/env python3
"""Per-proposal label acceptance: grouped consent over the workbook write.

The flow under test replaces the old single batch yes. Proposals are
shown numbered, grouped per dataset. Per group a person writes all,
chooses numbers, or presses Enter to skip. One typed yes at the end is
the consent, and it covers exactly the chosen set.

Three rules these tests defend, in both directions:

  * the workbook receives ONLY the chosen labels, and a chosen subset
    is aimed by stable key, never by row number;
  * every decision lands in the DATA log: one consent entry for the
    confirmed write, one decline per group with the count of skipped
    labels;
  * a run with no keyboard writes nothing and logs nothing. A logged
    decline is a person's decision, and EOF has no person behind it.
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
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "varprofile"))

import openpyxl

import run_harmonization_prep as prep
import ui
import workbook_labels as wl

PROFILE_HEAD = ["source_dataset", "variable", "variable_label", "storage_type"]
VALUES_HEAD = ["source_dataset", "variable", "variable_label", "raw_value",
               "value_label", "n_obs"]


def build_workbook(path: Path, profile_rows, value_rows) -> Path:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = wl.PROFILE_SHEET
    sheet.append(PROFILE_HEAD)
    for row in profile_rows:
        sheet.append(list(row))
    values = book.create_sheet(wl.VALUES_SHEET)
    values.append(VALUES_HEAD)
    for row in value_rows:
        values.append(list(row))
    book.save(path)
    book.close()
    return path


def write_report(target: Path, dataset: str, sure=(), unsure=()) -> None:
    target.mkdir(parents=True, exist_ok=True)
    (target / "document_label_proposals.json").write_text(json.dumps({
        "dataset": f"S_V01_M/Data/Stata/{dataset}",
        "proposals_sure": list(sure),
        "proposals_unsure": list(unsure),
    }), encoding="utf-8")


class AcceptanceCase(unittest.TestCase):
    """A two-dataset survey with five proposed labels.

    The numbered listing is fixed: hh.dta holds 1 age, 2 sex, 3 sex = 1,
    4 sex = 2; ind.dta holds 5 job. region already carries a label, so
    it is never offered, only marked raw when a write happens.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.survey = self.tmp / "GEO_2024_LFS"
        self.metadata = (self.survey / "Work" / "harmonization-readiness"
                         / "metadata")
        self.metadata.mkdir(parents=True)
        self.book = build_workbook(
            self.survey / "geo_harmonizer_workbook.xlsx",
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

    # -- reading the results back -----------------------------------------

    def consent_entries(self) -> list[dict]:
        path = self.metadata / "data_log.jsonl"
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
        self.run_flow(["1-2,4", "", "yes"])
        profile, values = self.read_cells()
        self.assertEqual(("Age of the person", wl.SURE),
                         profile[("hh.dta", "age")])
        self.assertEqual(("Sex", wl.SURE), profile[("hh.dta", "sex")])
        self.assertEqual(("Female", wl.UNSURE),
                         values[("hh.dta", "sex", "2")])
        # Number 3 was not chosen and ind.dta was skipped whole.
        self.assertEqual((None, None), values[("hh.dta", "sex", "1")])
        self.assertEqual((None, None), profile[("ind.dta", "job")])
        # The raw mark records a fact and writes no label.
        self.assertEqual(("Region name", wl.RAW),
                         profile[("hh.dta", "region")])

    def test_the_rest_is_one_decline_per_group_with_the_count(self) -> None:
        self.run_flow(["1-2,4", "", "yes"])
        entries = self.consent_entries()
        approved = [e for e in entries if e["answer"] == "yes"]
        declined = [e for e in entries if e["answer"] == "no"]
        self.assertEqual(1, len(approved))
        self.assertIn("3 of 5", approved[0]["question"])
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
        out = self.run_flow(["banana", "9", "0", "3-1", "1-2,4", "", "yes"])
        self.assertIn("Enter to skip", out)
        profile, _ = self.read_cells()
        self.assertEqual(("Age of the person", wl.SURE),
                         profile[("hh.dta", "age")])
        self.assertEqual(3, len(self.consent_entries()))


class TestSkippingAndDeclining(AcceptanceCase):
    def test_enter_on_every_group_writes_nothing(self) -> None:
        out = self.run_flow(["", ""])
        self.assertEqual(self.before, self.book.read_bytes())
        self.assertIn("nothing written", out)

    def test_enter_on_every_group_logs_one_decline_per_group(self) -> None:
        self.run_flow(["", ""])
        entries = self.consent_entries()
        self.assertEqual(["no", "no"], [e["answer"] for e in entries])
        counts = {e["dataset"]: e["labels"] for e in entries}
        self.assertEqual({"hh.dta": 4, "ind.dta": 1}, counts)

    def test_the_final_no_writes_nothing_and_declines_every_group(self) -> None:
        # The chooser is a selection, not a consent. The typed yes at the
        # end is the consent, and a no there covers the whole write.
        out = self.run_flow(["all", "all", "no"])
        self.assertEqual(self.before, self.book.read_bytes())
        self.assertIn("nothing written", out)
        entries = self.consent_entries()
        self.assertEqual(["no", "no"], [e["answer"] for e in entries])
        counts = {e["dataset"]: e["labels"] for e in entries}
        self.assertEqual({"hh.dta": 4, "ind.dta": 1}, counts)


class TestWritingAll(AcceptanceCase):
    def test_all_in_every_group_writes_all_behind_one_typed_yes(self) -> None:
        out = self.run_flow(["all", "all", "yes"])
        profile, values = self.read_cells()
        self.assertEqual(("Age of the person", wl.SURE),
                         profile[("hh.dta", "age")])
        self.assertEqual(("Sex", wl.SURE), profile[("hh.dta", "sex")])
        self.assertEqual(("Job of the person", wl.UNSURE),
                         profile[("ind.dta", "job")])
        self.assertEqual(("Male", wl.SURE), values[("hh.dta", "sex", "1")])
        self.assertEqual(("Female", wl.UNSURE),
                         values[("hh.dta", "sex", "2")])
        self.assertIn("5 label(s) written", out)
        entries = self.consent_entries()
        self.assertEqual(1, len(entries))
        self.assertEqual("yes", entries[0]["answer"])
        self.assertIn("5 of 5", entries[0]["question"])


class TestNoKeyboard(AcceptanceCase):
    """Remote behavior is unchanged on purpose: a keyboardless run never
    writes the workbook, and it never logs either. A logged decline is a
    person's decision, and EOF has no person behind it."""

    def test_eof_on_the_first_question_writes_nothing_logs_nothing(self) -> None:
        out = self.run_flow([])
        self.assertEqual(self.before, self.book.read_bytes())
        self.assertIn("no keyboard", out)
        self.assertEqual([], self.consent_entries())
        self.assertFalse((self.metadata / "data_log.jsonl").exists())

    def test_eof_at_the_final_yes_writes_nothing_logs_nothing(self) -> None:
        # This is why the final gate is not ask_to: ask_to reads EOF as a
        # no, and a no here is logged as a person's decline.
        out = self.run_flow(["all", "all"])
        self.assertEqual(self.before, self.book.read_bytes())
        self.assertIn("no keyboard", out)
        self.assertEqual([], self.consent_entries())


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
        proposals = wl.load_proposals(reports)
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
        self.assertEqual('sex = 1: "Male" (sure)', texts[3])
        self.assertEqual('sex = 2: "Female" (unsure)', texts[4])
        self.assertEqual('job: "Job of the person" (unsure)', texts[5])


class TestApplyWithKeys(AcceptanceCase):
    """The subset write in workbook_labels itself, below the chooser."""

    def proposals(self):
        return wl.load_proposals([target / "document_label_proposals.json"
                                  for _, target in self.label_gaps])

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
        # The raw mark is made on every write, chosen subset or not.
        self.assertEqual(("Region name", wl.RAW),
                         profile[("hh.dta", "region")])
        self.assertEqual(1, written["marked_raw"])

    def test_no_keys_is_the_old_full_write(self) -> None:
        written = wl.apply(self.book, self.proposals())
        self.assertEqual(5, written["filled"])

    def test_a_later_full_write_still_offers_the_rest(self) -> None:
        wl.apply(self.book, self.proposals(), keys=[("hh.dta", "age")])
        written = wl.apply(self.book, self.proposals())
        self.assertEqual(4, written["filled"])
        profile, values = self.read_cells()
        self.assertEqual(("Sex", wl.SURE), profile[("hh.dta", "sex")])
        self.assertEqual(("Male", wl.SURE), values[("hh.dta", "sex", "1")])


if __name__ == "__main__":
    unittest.main()
