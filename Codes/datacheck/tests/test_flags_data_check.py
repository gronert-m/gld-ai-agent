#!/usr/bin/env python3
"""Tests for the flags of data-check (check audit, 2026-10-27).

The owner, 2026-10-26: "checks flag, never block". Three findings of
data-check gave REVIEW, and harmonization-prep stopped, although prep reads
only the .dta files of Data/Stata:

  * a lone source that no reader opens, such as a notes.csv of one line of
    text (the TUR 2021 case);
  * a format that no reader opens beside a .dta of the same name that
    reads, such as a .missRecode file;
  * a .dta that disagrees with its source, with no way for a person to
    record that the .dta is right.

The first two are flags now, and the state stays OK. A disagreement is a
flag of the report. A decision of the person settles it: an entry of
manual_conversions.json whose "dta_is_right_over" names the source that
disagrees, bound to the sha256 of that source. A conversion record settles
nothing, also when the Nesstar converter wrote it. Each rule is tested in
both directions. data-check runs for real. The survey TST_2021_LFS, its
files and its values are invented.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import pandas as pd  # noqa: E402

SCRIPT = HERE.parent / "data_check.py"
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "NO_COLOR": "1"}


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.survey = self.tmp / "TST_2021_LFS"
        self.raw = self.survey / "TST_2021_LFS_V01_M"
        self.original = self.raw / "Data" / "Original"
        self.stata = self.raw / "Data" / "Stata"
        self.original.mkdir(parents=True)
        self.stata.mkdir(parents=True)
        pd.DataFrame({"hhid": [1, 2, 3], "age": [30, 41, 52]}).to_stata(
            self.stata / "lfs.dta", write_index=False)
        self.meta = self.survey / "Work" / "metadata"

    def check(self) -> tuple[dict, dict, str]:
        """(the report, the last run entry of the data log, the screen)."""
        done = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.survey),
             "--metadata-dir", str(self.meta)],
            capture_output=True, text=True, env=ENV, timeout=300)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        report = json.loads((self.meta / "data_check.json").read_text())
        entries = [json.loads(line) for line in
                   (self.meta / "data_log.jsonl").read_text().splitlines()
                   if line.strip()]
        runs = [entry for entry in entries if entry.get("kind") == "run"]
        return report, runs[-1], done.stdout


class TestASourceThatNoReaderOpens(Case):

    def test_a_one_line_notes_file_is_a_flag_and_the_state_is_ok(self):
        (self.original / "notes.csv").write_text(
            "Notes from the office about the round\n", encoding="utf-8")
        report, entry, screen = self.check()
        self.assertEqual("success", report["status"])
        self.assertEqual("OK", entry["state"])
        self.assertEqual({}, entry["stops"])
        self.assertEqual(0, report["counts"]["conversions_needed"])
        self.assertEqual(1, report["counts"]["sources_not_read"])
        flag = ("notes.csv: no reader opens it as a table, so it is not "
                "converted.")
        self.assertEqual([flag], report["flags"])
        self.assertEqual([flag], entry["flags"])
        self.assertIn("Flags (1). They do not change the state.", screen)
        self.assertIn(flag, screen)
        markdown = (self.meta / "data_check.md").read_text()
        self.assertIn("## Flags", markdown)
        # No name disagrees, so the report has no section about a decision.
        self.assertNotIn("## Recording that the .dta is right", markdown)

    def test_the_note_gives_the_reason_once(self):
        import data_check  # noqa: PLC0415

        def note(reader_notes: list[str]) -> str:
            summary = {"names": [{"filename": "notes", "bucket": "C",
                                  "files": [{"name": "notes.csv"}],
                                  "notes": reader_notes}]}
            return data_check.issue_notes(summary)["notes"]

        self.assertEqual("No .dta in Data/Stata. notes.csv is not converted. "
                         "No reader opens it as a table.", note([]))
        said = note(["notes.csv: unreadable: content_not_tabular"])
        self.assertTrue(said.startswith(
            "No .dta in Data/Stata. notes.csv is not converted. "), said)
        self.assertNotIn("No reader opens it", said)

    def test_a_source_that_reads_still_needs_its_conversion(self):
        pd.DataFrame({"code": [1, 2], "region": ["North", "South"]}).to_csv(
            self.original / "regions.csv", index=False)
        report, entry, _ = self.check()
        self.assertEqual("completed_with_findings", report["status"])
        self.assertEqual("REVIEW", entry["state"])
        self.assertEqual({"conversions_needed": 1}, entry["stops"])
        # The key is absent when there is no flag.
        self.assertNotIn("flags", report)
        self.assertNotIn("sources_not_read", report["counts"])


class TestAFormatBesideADtaThatReads(Case):

    def test_an_unreadable_sibling_is_a_flag_and_the_state_is_ok(self):
        (self.stata / "lfs.missRecode").write_bytes(b"\x00\x01invented")
        report, entry, _ = self.check()
        self.assertEqual("success", report["status"])
        self.assertEqual("OK", entry["state"])
        # The counts keep the fact, and the flagged part is named.
        self.assertEqual(1, report["counts"]["formats_not_read"])
        self.assertEqual(1, report["counts"]["formats_not_read_flagged"])
        self.assertEqual(1, report["counts"]["names_not_checked_flagged"])
        self.assertEqual(["lfs.missRecode: no reader opens this format. "
                          "lfs.dta reads, and prep uses it."],
                         report["flags"])

    def test_a_dta_that_does_not_read_keeps_the_finding(self):
        (self.stata / "lfs.dta").write_bytes(b"not a stata file")
        pd.DataFrame({"hhid": [1, 2, 3]}).to_csv(self.stata / "lfs.csv",
                                                 index=False)
        report, entry, _ = self.check()
        self.assertEqual("completed_with_findings", report["status"])
        self.assertEqual("REVIEW", entry["state"])
        self.assertNotIn("flags", report)


class TestADisagreementThatAPersonSettles(Case):

    def disagreeing_source(self) -> Path:
        source = self.original / "lfs.csv"
        pd.DataFrame({"hhid": [1, 2, 3], "age": [30, 41, 99]}).to_csv(
            source, index=False)
        return source

    @staticmethod
    def sha(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def record(self, *entries: dict) -> None:
        self.meta.mkdir(parents=True, exist_ok=True)
        (self.meta / "manual_conversions.json").write_text(
            json.dumps({"manual_conversions": list(entries)}),
            encoding="utf-8")

    @staticmethod
    def decision(over: str, digest: str) -> dict:
        """A decision entry of a person: the .dta is right over `over`."""
        return {"produced": "Data/Stata/lfs.dta", "dta_is_right_over": over,
                "source_sha256": digest, "decided_by": "a person",
                "decided_on": "2026-10-27"}

    def assert_open(self, report: dict, entry: dict) -> None:
        """The disagreement is a flag, and nothing settles it."""
        self.assertEqual("completed_with_findings", report["status"])
        self.assertEqual("REVIEW", entry["state"])
        self.assertEqual({"names_disagreed": 1}, entry["stops"])
        self.assertNotIn("names_disagreed_settled", report["counts"])
        # The flag of the disagreement. Another flag of the name, such as
        # a container that no reader opens, can stand beside it.
        mine = [flag for flag in report["flags"] if flag.startswith("lfs:")]
        self.assertEqual(["lfs: the formats disagree, and data_check.md "
                          "gives the reasons."],
                         [flag[:len("lfs: the formats disagree, and "
                                    "data_check.md gives the reasons.")]
                          for flag in mine])
        self.assertEqual(report["flags"], entry["flags"])

    def assert_settled(self, report: dict, entry: dict) -> None:
        self.assertEqual("success", report["status"])
        self.assertEqual("OK", entry["state"])
        self.assertEqual({}, entry["stops"])
        self.assertNotIn("flags", report)
        self.assertNotIn("flags", entry)
        self.assertEqual(1, report["counts"]["names_disagreed"])
        self.assertEqual(1, report["counts"]["names_disagreed_settled"])

    def test_a_disagreement_is_a_flag_until_a_person_decides(self):
        source = self.disagreeing_source()
        report, entry, _ = self.check()
        self.assert_open(report, entry)
        # The flag holds no value of the data, and it says how to decide.
        self.assertNotIn("99", report["flags"][0])
        self.assertIn('"dta_is_right_over"', report["flags"][0])
        self.record(self.decision("Data/Original/lfs.csv", self.sha(source)))
        report, entry, screen = self.check()
        self.assert_settled(report, entry)
        said = ("lfs.dta: a person recorded on 2026-10-27 that this .dta is "
                "right over lfs.csv. The sha256 of lfs.csv is verified.")
        self.assertIn(said, report["names"][0]["notes"])
        self.assertIn(said, " ".join(screen.split()))
        # A decision is no conversion record, so no conversion note shows.
        self.assertNotIn("conversion attested",
                         " ".join(report["names"][0]["notes"]))
        markdown = (self.meta / "data_check.md").read_text()
        self.assertIn("## Recording that the .dta is right", markdown)

    def test_a_bare_file_name_names_the_source(self):
        source = self.disagreeing_source()
        self.record(self.decision("lfs.csv", self.sha(source)))
        report, entry, _ = self.check()
        self.assert_settled(report, entry)

    def test_a_conversion_record_of_a_person_settles_nothing(self):
        # The provenance entry that a person wrote before 2026-10-27. Its
        # documented meaning is a note, so it stays a note.
        source = self.disagreeing_source()
        self.record({"stem": "lfs", "source_file": "Data/Original/lfs.csv",
                     "source_sha256": self.sha(source),
                     "produced": "Data/Stata/lfs.dta",
                     "converted_by": "a person",
                     "converted_on": "2026-10-27"})
        report, entry, _ = self.check()
        self.assert_open(report, entry)
        notes = " ".join(report["names"][0]["notes"])
        self.assertIn("human conversion attested by a person", notes)
        self.assertNotIn("is right over", notes)

    def test_the_record_of_the_nesstar_converter_settles_nothing(self):
        # The entry in the shape of conversion_records._merge_attestation:
        # the source is the container, and recorded_by_tool is set.
        self.disagreeing_source()
        container = self.original / "lfs.nesstar"
        container.write_bytes(b"invented container bytes")
        self.record({"stem": "lfs", "produced": "Data/Stata/lfs.dta",
                     "source_file": "Data/Original/lfs.nesstar",
                     "source_sha256": self.sha(container),
                     "tool": "nesstar-converter 1.0.7",
                     "converted_by": "tool user",
                     "converted_on": "2026-10-27",
                     "recorded_by_tool": "convert_nesstar_to_dta"})
        report, entry, _ = self.check()
        self.assert_open(report, entry)
        notes = " ".join(report["names"][0]["notes"])
        self.assertIn("conversion by nesstar-converter 1.0.7", notes)
        self.assertNotIn("is right over", notes)
        self.assertNotIn("a person recorded", notes)

    def test_a_decision_in_an_entry_of_a_tool_does_not_count(self):
        source = self.disagreeing_source()
        entry = self.decision("Data/Original/lfs.csv", self.sha(source))
        entry["recorded_by_tool"] = "convert_nesstar_to_dta"
        self.record(entry)
        report, run, _ = self.check()
        self.assert_open(report, run)
        self.assertIn("lfs.dta: the decision about lfs.csv does not count. A "
                      "tool wrote the entry, and only a person decides. Write "
                      "the decision in an entry of its own.",
                      report["names"][0]["notes"])

    def test_a_decision_with_another_hash_is_void(self):
        source = self.disagreeing_source()
        self.record(self.decision("Data/Original/lfs.csv", "0" * 64))
        report, entry, _ = self.check()
        self.assert_open(report, entry)
        notes = " ".join(report["names"][0]["notes"])
        self.assertIn("lfs.dta: the decision about lfs.csv is void.", notes)
        self.assertNotIn("is right over", notes)
        # The source changes after a valid decision: the decision ends.
        self.record(self.decision("Data/Original/lfs.csv", self.sha(source)))
        self.assert_settled(*self.check()[:2])
        pd.DataFrame({"hhid": [1, 2, 3], "age": [30, 41, 98]}).to_csv(
            source, index=False)
        self.assert_open(*self.check()[:2])

    def test_a_decision_about_another_file_settles_nothing(self):
        source = self.disagreeing_source()
        # One entry names a source that is not on disk, and one names
        # another .dta. Neither is a decision about lfs.csv and lfs.dta.
        self.record(self.decision("Data/Original/other.csv", "1" * 64),
                    {**self.decision("Data/Original/lfs.csv", self.sha(source)),
                     "produced": "Data/Stata/another.dta"})
        self.assert_open(*self.check()[:2])

    def test_each_source_that_disagrees_needs_a_decision(self):
        first = self.disagreeing_source()
        second = self.stata / "lfs.csv"
        pd.DataFrame({"hhid": [1, 2, 3], "age": [30, 41, 98]}).to_csv(
            second, index=False)
        self.record(self.decision("Data/Original/lfs.csv", self.sha(first)))
        self.assert_open(*self.check()[:2])
        self.record(self.decision("Data/Original/lfs.csv", self.sha(first)),
                    self.decision("Data/Stata/lfs.csv", self.sha(second)))
        self.assert_settled(*self.check()[:2])


if __name__ == "__main__":
    unittest.main()
