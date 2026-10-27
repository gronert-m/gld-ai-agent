#!/usr/bin/env python3
"""Tests for the conversion plan JSON and the conversion history.

Runs under pytest and also standalone (prints a PASS/FAIL summary). No
Stata: every scenario here either has nothing to convert (so the converter
never reaches Stata) or runs with --dry-run.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ensure_stata_inputs


def build_survey(tmp: Path, *, sources: list[str], dtas: list[str]) -> Path:
    """A minimal GEO_2024_LFS-shaped folder. The files hold no data: the
    name-match guard settles a plan without opening anything."""
    survey = tmp / "GEO_2024_LFS"
    raw = survey / "GEO_2024_LFS_V01_M"
    (raw / "Data" / "Original").mkdir(parents=True)
    (raw / "Data" / "Stata").mkdir(parents=True)
    (survey / "GEO_2024_LFS_V01_M_V01_A_GLD").mkdir(parents=True)
    for name in sources:
        (raw / "Data" / "Original" / name).write_bytes(b"x")
    for name in dtas:
        (raw / "Data" / "Stata" / name).write_bytes(b"x")
    return survey


def run_main(argv: list[str]) -> None:
    with mock.patch.object(sys, "argv", ["ensure_stata_inputs.py", *argv]):
        ensure_stata_inputs.main()


class TestPlanJson(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_dry_run_writes_the_plan_and_nothing_else(self):
        survey = build_survey(self.tmp, sources=["hh.sav", "person.sav"],
                              dtas=["hh.dta"])
        plan_path = self.tmp / "out" / "conversion_plan.json"
        run_main([str(survey), "--dry-run", "--plan-json", str(plan_path)])
        plan = json.loads(plan_path.read_text())
        self.assertEqual([Path(p).name for p in plan["to_convert"]],
                         ["person.sav"])
        self.assertEqual(len(plan["already_present"]), 1)
        self.assertEqual(plan["status_if_run"], "stata_created_partial")
        # --dry-run still writes nothing anywhere else: no do-file, no
        # metadata outputs, no history.
        harm = survey / "GEO_2024_LFS_V01_M_V01_A_GLD"
        self.assertFalse((harm / "Work").exists())
        self.assertFalse(
            (survey / "GEO_2024_LFS_V01_M" / "Programs").exists())

    def test_a_clean_plan_reports_nothing_to_convert(self):
        survey = build_survey(self.tmp, sources=["hh.sav"], dtas=["hh.dta"])
        plan_path = self.tmp / "plan.json"
        run_main([str(survey), "--dry-run", "--plan-json", str(plan_path)])
        plan = json.loads(plan_path.read_text())
        self.assertEqual(plan["to_convert"], [])
        self.assertEqual(plan["status_if_run"], "already_stata_available")


class TestAHelperTableIsPlannedLikeAnySource(unittest.TestCase):
    """Added 2026-10-27 (check audit). A source whose name held crosswalk,
    lookup, codelist, code_list or helper was left out of the plan, and only
    --force passed the readiness gate. The owner's rule of 2026-10-08 is
    against word rules. The file names here are invented."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_a_lookup_table_is_planned_for_conversion(self):
        names = ["region_lookup.csv", "isco_crosswalk.csv",
                 "codelist_2024.csv", "code_list.csv", "helper.csv"]
        survey = build_survey(self.tmp, sources=names, dtas=[])
        plan_path = self.tmp / "plan.json"
        run_main([str(survey), "--dry-run", "--plan-json", str(plan_path)])
        plan = json.loads(plan_path.read_text())
        self.assertEqual(sorted(names),
                         sorted(Path(p).name for p in plan["to_convert"]))
        self.assertFalse(hasattr(ensure_stata_inputs, "HELPER_TOKENS"))
        self.assertFalse(hasattr(ensure_stata_inputs, "is_helper"))

    def test_a_lookup_table_with_its_dta_is_not_converted_again(self):
        survey = build_survey(self.tmp, sources=["region_lookup.csv"],
                              dtas=["region_lookup.dta"])
        plan_path = self.tmp / "plan.json"
        run_main([str(survey), "--dry-run", "--plan-json", str(plan_path)])
        plan = json.loads(plan_path.read_text())
        self.assertEqual([], plan["to_convert"])
        self.assertEqual(1, len(plan["already_present"]))

    def test_the_household_list_stays_out_of_the_plan(self):
        # The guard of rule 4 (respondent data) next to the removed rule.
        survey = build_survey(self.tmp, sources=["household-heads.csv",
                                                 "region_lookup.csv"], dtas=[])
        plan_path = self.tmp / "plan.json"
        run_main([str(survey), "--dry-run", "--plan-json", str(plan_path)])
        plan = json.loads(plan_path.read_text())
        self.assertEqual(["region_lookup.csv"],
                         [Path(p).name for p in plan["to_convert"]])


class TestNoHarmonizedFolder(unittest.TestCase):
    """Added 2026-10-27 (check audit). The converter stopped when the
    survey had no *_A_GLD folder, also with --metadata-dir. It reads only
    the _M folder, so the folder is optional when --metadata-dir names the
    place of the reports."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.survey = build_survey(self.tmp, sources=["hh.sav"], dtas=[])
        (self.survey / "GEO_2024_LFS_V01_M_V01_A_GLD").rmdir()

    def test_metadata_dir_makes_the_folder_optional(self):
        plan_path = self.tmp / "plan.json"
        meta = self.survey / "Work" / "metadata"
        run_main([str(self.survey), "--dry-run", "--plan-json",
                  str(plan_path), "--metadata-dir", str(meta)])
        plan = json.loads(plan_path.read_text())
        self.assertEqual(["hh.sav"], [Path(p).name for p in plan["to_convert"]])
        raw, harmonized = ensure_stata_inputs.infer_folders(
            self.survey, need_harmonized=False)
        self.assertEqual("GEO_2024_LFS_V01_M", raw.name)
        self.assertIsNone(harmonized)

    def test_with_no_metadata_dir_the_converter_still_stops(self):
        # No place for the reports is known, so the run stops and says so.
        with self.assertRaises(SystemExit) as stop:
            run_main([str(self.survey), "--dry-run"])
        self.assertIn("No harmonized *_A_GLD folder found", str(stop.exception))
        self.assertIn("--metadata-dir", str(stop.exception))

    def test_no_master_folder_still_stops(self):
        with self.assertRaises(SystemExit) as stop:
            ensure_stata_inputs.infer_folders(self.tmp, need_harmonized=False)
        self.assertIn("No raw *_M folder found", str(stop.exception))


class TestConversionHistory(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_each_real_run_appends_one_record(self):
        # Nothing to convert, so no Stata is needed; the run still leaves
        # its record, which is what lets a later run prove the state.
        survey = build_survey(self.tmp, sources=["hh.sav"], dtas=["hh.dta"])
        metadata = self.tmp / "metadata"
        run_main([str(survey), "--metadata-dir", str(metadata)])
        run_main([str(survey), "--metadata-dir", str(metadata)])
        history = json.loads(
            (metadata / "conversion_history.json").read_text())
        self.assertEqual(len(history["runs"]), 2)
        entry = history["runs"][-1]
        self.assertEqual(entry["status"], "already_stata_available")
        self.assertEqual(entry["converted"], [])
        self.assertEqual(entry["already_present_count"], 1)
        self.assertIn("at_utc", entry)

    def test_metadata_dir_option_redirects_the_reports(self):
        survey = build_survey(self.tmp, sources=["hh.sav"], dtas=["hh.dta"])
        metadata = self.tmp / "elsewhere"
        run_main([str(survey), "--metadata-dir", str(metadata)])
        for name in ("stata_input_preparation.json",
                     "stata_input_preparation.md",
                     "stata_input_preparation.csv",
                     "conversion_history.json"):
            self.assertTrue((metadata / name).exists(), name)
        default = (survey / "GEO_2024_LFS_V01_M_V01_A_GLD" / "Work"
                   / "ai_run" / "metadata")
        self.assertFalse(default.exists())

    def test_a_converted_file_is_recorded_with_its_target(self):
        survey = build_survey(self.tmp, sources=["person.sav"], dtas=[])
        metadata = self.tmp / "metadata"
        stata_dir = (survey / "GEO_2024_LFS_V01_M" / "Data" / "Stata")

        def fake_stata(cmd, **kwargs):
            # Stand in for Stata: create the .dta the do-file would save.
            (stata_dir / "person.dta").write_bytes(b"y")
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(ensure_stata_inputs.subprocess, "run",
                               side_effect=fake_stata):
            run_main([str(survey), "--metadata-dir", str(metadata)])
        history = json.loads(
            (metadata / "conversion_history.json").read_text())
        entry = history["runs"][-1]
        self.assertEqual(entry["status"], "stata_created")
        self.assertEqual(len(entry["converted"]), 1)
        record = entry["converted"][0]
        self.assertTrue(record["source"].endswith("person.sav"))
        self.assertTrue(record["target"].endswith("person.dta"))
        self.assertTrue(record["target_exists"])
        self.assertIn("target_mtime_utc", record)


class TestTheConversionBatchCommand(unittest.TestCase):
    """The conversion must never launch Windows /b, which stops on a
    dialog and holds the readiness run until a person clicks OK."""

    def test_windows_exits_unattended(self) -> None:
        self.assertEqual(["stata.exe", "/e", "do", "convert.do"],
                         ensure_stata_inputs.stata_batch_command(
                             "stata.exe", "convert.do", platform="nt"))

    def test_other_platforms_keep_dash_b(self) -> None:
        self.assertEqual(["stata", "-b", "do", "convert.do"],
                         ensure_stata_inputs.stata_batch_command(
                             "stata", "convert.do", platform="posix"))

    def test_the_conversion_call_uses_the_rule(self) -> None:
        """A static guard. No runtime test drives the Stata conversion,
        so the source must route the call through the rule and carry no
        literal batch flag."""
        source = Path(ensure_stata_inputs.__file__).read_text(encoding="utf-8")
        self.assertIn("stata_batch_command(stata_exe, conversion_dofile)", source)
        self.assertNotIn('"-b", "do"', source)


if __name__ == "__main__":
    unittest.main()


class TestContentPassComparesProfiles(unittest.TestCase):
    """The second guard, for a source whose NAME matches no .dta.

    It used to compare the row count and the column count only. Two
    unrelated datasets of the same dimensions matched, so a real source was
    called "already converted" and skipped, and nothing downstream caught
    it: the two carry different names, so data-check never lands them on
    the same row. It now runs data-check's six criteria.
    """

    def setUp(self):
        try:
            import pandas  # noqa: F401
            import pyreadstat  # noqa: F401
        except Exception:  # pragma: no cover - depends on the machine
            self.skipTest("pandas and pyreadstat are needed")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "GEO_2024_LFS"
        self.raw = self.survey / "GEO_2024_LFS_V01_M"
        (self.raw / "Data" / "Original").mkdir(parents=True)
        (self.raw / "Data" / "Stata").mkdir(parents=True)
        (self.survey / "GEO_2024_LFS_V01_M_A_GLD").mkdir(parents=True)

    def frame(self, **columns):
        import pandas as pd
        return pd.DataFrame(columns)

    def write_source(self, name, frame):
        frame.to_csv(self.raw / "Data" / "Original" / name, index=False)

    def write_dta(self, name, frame):
        import pyreadstat
        pyreadstat.write_dta(frame, str(self.raw / "Data" / "Stata" / name))

    def decide(self):
        sources = sorted((self.raw / "Data" / "Original").iterdir())
        dtas = sorted((self.raw / "Data" / "Stata").iterdir())
        return {d.source.name: d for d in
                ensure_stata_inputs.plan_conversions(sources, dtas)}

    def test_same_shape_but_different_data_is_still_converted(self):
        # The bug this pins. Both are 4 rows by 2 columns, and nothing else
        # about them agrees.
        self.write_source("income.csv",
                          self.frame(hhid=[1, 2, 3, 4], wage=[10.0, 20.0, 30.0, 40.0]))
        self.write_dta("unrelated.dta",
                       self.frame(pid=[9, 8, 7, 6], age=[55.0, 44.0, 33.0, 22.0]))
        decision = self.decide()["income.csv"]
        self.assertEqual(decision.action, ensure_stata_inputs.ACTION_CONVERT)
        self.assertIn("none of the", decision.note)

    def test_the_same_data_under_another_name_is_a_content_match(self):
        frame = self.frame(hhid=[1, 2, 3, 4], wage=[10.0, 20.0, 30.0, 40.0])
        self.write_source("income.csv", frame)
        self.write_dta("add1.dta", frame)
        decision = self.decide()["income.csv"]
        self.assertEqual(decision.action, ensure_stata_inputs.ACTION_CONTENT_MATCH)
        self.assertEqual(decision.matched.name, "add1.dta")
        self.assertIn("holds the same data", decision.note)
        self.assertIn("every comparison criterion agrees", decision.note)

    def test_two_dta_files_holding_the_same_data_are_ambiguous(self):
        frame = self.frame(hhid=[1, 2, 3, 4], wage=[10.0, 20.0, 30.0, 40.0])
        self.write_source("income.csv", frame)
        self.write_dta("first.dta", frame)
        self.write_dta("second.dta", frame)
        decision = self.decide()["income.csv"]
        self.assertEqual(decision.action,
                         ensure_stata_inputs.ACTION_CONTENT_AMBIGUOUS)
        self.assertIn("holds the same data as 2 unmatched", decision.note)

    def test_a_shape_twin_no_longer_hides_the_real_match(self):
        # The improvement the stronger check buys: a decoy of the same size
        # used to make this ambiguous, so the real conversion was refused.
        frame = self.frame(hhid=[1, 2, 3, 4], wage=[10.0, 20.0, 30.0, 40.0])
        self.write_source("income.csv", frame)
        self.write_dta("add1.dta", frame)
        self.write_dta("decoy.dta",
                       self.frame(pid=[9, 8, 7, 6], age=[55.0, 44.0, 33.0, 22.0]))
        decision = self.decide()["income.csv"]
        self.assertEqual(decision.action, ensure_stata_inputs.ACTION_CONTENT_MATCH)
        self.assertEqual(decision.matched.name, "add1.dta")


class TestTheDataLogHoldsEveryConversionDecision(unittest.TestCase):
    """The data-log entries _record_conversions writes. A refusal is worth
    as much as an action: next month the question is "why was this one
    never converted", and only the log can still answer it."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.raw = tmp / "GEO_2024_LFS_V01_M"
        self.stata = self.raw / "Data" / "Stata"
        self.original = self.raw / "Data" / "Original"
        self.stata.mkdir(parents=True)
        self.original.mkdir(parents=True)

    def entries(self):
        path = self.meta / "data_log.jsonl"
        return [json.loads(line) for line
                in path.read_text().splitlines() if "kind" in line]

    def record(self, decisions, converted, returncode, unsupported=None):
        summary = {"survey_id": "GEO_2024_LFS", "returncode": returncode,
                   "conversion_dofile": "convert.do"}
        ensure_stata_inputs._record_conversions(
            self.meta, summary, decisions, converted, self.stata,
            unsupported=unsupported)

    def test_a_failed_stata_run_is_logged(self):
        source = self.original / "person.sav"
        source.write_bytes(b"x")
        decisions = [ensure_stata_inputs.Decision(
            source=source, action=ensure_stata_inputs.ACTION_CONVERT)]
        self.record(decisions, [source], returncode=198)
        kinds = [e["kind"] for e in self.entries()]
        self.assertIn("conversion_failed", kinds)
        entry = [e for e in self.entries()
                 if e["kind"] == "conversion_failed"][0]
        self.assertEqual(198, entry["returncode"])
        self.assertEqual("failed", entry["outcome"])
        # And no converted_dataset entry: the clean exit never happened.
        self.assertNotIn("converted_dataset", kinds)

    def test_a_superseded_source_is_a_logged_refusal(self):
        source = self.original / "person.por"
        source.write_bytes(b"x")
        decisions = [ensure_stata_inputs.Decision(
            source=source, action=ensure_stata_inputs.ACTION_SUPERSEDED,
            note="person.sav is the richer format")]
        self.record(decisions, [], returncode=0)
        entry = [e for e in self.entries()
                 if e["kind"] == "not_converted"][0]
        self.assertEqual("skipped", entry["outcome"])
        self.assertIn("richer format", entry["why"])

    def test_an_unsupported_source_is_a_logged_refusal(self):
        source = self.original / "person.por"
        source.write_bytes(b"x")
        self.record([], [], returncode=0, unsupported=[source])
        entry = [e for e in self.entries()
                 if e["kind"] == "not_converted"][0]
        self.assertIn("unsupported format", entry["why"])

    def test_a_container_without_the_parser_names_the_install(self):
        source = self.original / "person.Nesstar"
        source.write_bytes(b"x")
        self.record([], [], returncode=0, unsupported=[source])
        entry = [e for e in self.entries()
                 if e["kind"] == "not_converted"][0]
        self.assertIn("pip install", entry["why"])

    def test_a_clean_run_still_logs_the_conversions(self):
        # The other direction: the new branches must not eat the old one.
        source = self.original / "person.sav"
        source.write_bytes(b"x")
        (self.stata / "person.dta").write_bytes(b"y")
        decisions = [ensure_stata_inputs.Decision(
            source=source, action=ensure_stata_inputs.ACTION_CONVERT)]
        self.record(decisions, [source], returncode=0)
        kinds = [e["kind"] for e in self.entries()]
        self.assertIn("converted_dataset", kinds)
        self.assertNotIn("conversion_failed", kinds)


class TestLabelSetRenaming(unittest.TestCase):
    """A converted .sav must not keep import spss's shared label names.

    Two files converted with the default names labels0, labels1 and so
    on collide on a later merge, and variables show another file's
    labels. The generated do renames every set with a per-file prefix.
    """

    def test_the_sav_do_renames_every_label_set(self):
        lines = ensure_stata_inputs.stata_import_lines(Path("/x/LFS_ECSTAT_ENG_2024.sav"))
        text = "\n".join(lines)
        self.assertIn("label copy `__gld_lab' LLFSECSTA_`__gld_lab'",
                      text)
        self.assertIn("label values `__gld_v' LLFSECSTA_`__gld_lab'",
                      text)

    def test_two_files_get_two_prefixes(self):
        first = "\n".join(ensure_stata_inputs.stata_import_lines(
            Path("/x/LFS_ECSTAT_ENG_2024.sav")))
        second = "\n".join(ensure_stata_inputs.stata_import_lines(
            Path("/x/LFS_Demographic_ENG_2024.sav")))
        self.assertIn("LLFSECSTA_", first)
        self.assertIn("LLFSDemog_", second)
        self.assertNotIn("LLFSDemog_", first)
