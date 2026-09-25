"""Tests for the two free input passes. No model, no network.

The fixture plan and classification are invented, in the shapes
assembly.py and dataset_classification.py write. The golden outputs
pin the whole object. The alias tests prove that a written path and a
printed sentence name the durable folder, through durable_text.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import crosswalk_inventory  # noqa: E402
import survey_context  # noqa: E402

REPO = HERE.parent.parent.parent

PLAN = {
    "survey": "QRV_2020_LFS",
    "master": "persons.dta",
    "master_key": ["hhid", "pid"],
    "append_key": [],
    "steps": [
        {"n": 1, "operation": "merge", "input": "occ_codes.dta"},
        {"n": 2, "operation": "merge", "input": "educ.dta"},
    ],
    "no_join": [{"dataset": "island.dta",
                 "reason": "no key column overlaps"}],
    "keys": [
        {"dataset": "persons.dta", "key": ["hhid", "pid"],
         "status": "unique_primary_key_found", "duplicates": 0},
        {"dataset": "occ_codes.dta", "key": ["occ"],
         "status": "unique_primary_key_found", "duplicates": 0},
        {"dataset": "educ.dta", "key": ["hhid", "pid"],
         "status": "candidates_measured_not_unique", "duplicates": 12},
        {"dataset": "island.dta", "key": [],
         "status": "candidates_not_measured"},
    ],
}

CLASSIFICATION = {
    "survey": "QRV_2020_LFS",
    "rows": [
        {"dataset": "persons.dta", "classification": "all-in-one",
         "position": "M", "relevant": True,
         "relevance_reason": "it holds the survey", "note": 1},
        {"dataset": "occ_codes.dta",
         "classification": "occupation-lookup", "position": "U",
         "relevant": True,
         "relevance_reason": "it translates the occupation codes",
         "note": 2},
        {"dataset": "educ.dta", "classification": "educ",
         "position": "U", "relevant": True,
         "relevance_reason": "it holds the education module", "note": 3},
    ],
}

GOLDEN_CONTEXT = {
    "survey": "QRV_2020_LFS",
    "country": "QRV", "year": "2020", "acronym": "LFS",
    "datasets": {"D1": "persons.dta", "D2": "occ_codes.dta",
                 "D3": "educ.dta", "D4": "island.dta"},
    "no_join": ["island.dta"],
    "currency": None,
    "currency_note": survey_context.CURRENCY_NOTE,
}

GOLDEN_INVENTORY = {
    "survey": "QRV_2020_LFS",
    "crosswalks": [
        {"dataset": "occ_codes.dta",
         "classification": "occupation-lookup",
         "kinds": ["occupation-lookup"],
         "key": ["occ"],
         "key_status": "unique_primary_key_found",
         "duplicate_rows": 0},
    ],
}


class TestSurveyContext(unittest.TestCase):
    def test_the_golden_context(self):
        built = survey_context.build_context("/data/QRV_2020_LFS", PLAN)
        self.assertEqual(built, GOLDEN_CONTEXT)

    def test_an_unparsed_folder_name_keeps_the_name_with_a_note(self):
        built = survey_context.build_context("/data/OddSurvey", PLAN)
        self.assertEqual(built["survey"], "OddSurvey")
        self.assertIsNone(built["country"])
        self.assertIn("does not split into CCC_YYYY_SURV",
                      built["name_note"])

    def test_the_run_writes_the_golden_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan_path = Path(tmp) / "assembly-plan.json"
            plan_path.write_text(json.dumps(PLAN), encoding="utf-8")
            out_path = Path(tmp) / "harmonization" / "survey_context.json"
            result = survey_context.run(Path(tmp) / "QRV_2020_LFS",
                                        plan_path=plan_path,
                                        out_path=out_path)
            self.assertEqual(result["status"], "written")
            saved = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(saved, GOLDEN_CONTEXT)

    def test_a_missing_plan_gives_a_plain_sentence(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = survey_context.run(
                Path(tmp) / "QRV_2020_LFS",
                plan_path=Path(tmp) / "assembly-plan.json",
                out_path=Path(tmp) / "out.json")
            self.assertEqual(result["status"], "no_plan")
            self.assertIn("assembly-plan.json", result["sentence"])
            self.assertIn("nothing was written",
                          result["sentence"].lower())

    def test_the_command_line_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan_path = Path(tmp) / "assembly-plan.json"
            plan_path.write_text(json.dumps(PLAN), encoding="utf-8")
            out_path = Path(tmp) / "survey_context.json"
            done = subprocess.run(
                [sys.executable, "-X", "pycache_prefix=" + tmp,
                 str(REPO / "Codes/harmonization/survey_context.py"),
                 str(Path(tmp) / "QRV_2020_LFS"),
                 "--plan", str(plan_path), "--out", str(out_path)],
                capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            # CHANGED (2026-09-25): the mock counts with one plural
            # helper ("4 datasets"), never with "(s)".
            self.assertIn("survey context ready: 4 datasets in the legend",
                          done.stdout)
            self.assertNotIn("dataset(s)", done.stdout)
            self.assertEqual(
                json.loads(out_path.read_text(encoding="utf-8")),
                GOLDEN_CONTEXT)

    def test_no_alias_in_the_sentence(self):
        sys.path.insert(0, str(REPO / "Codes" / "readiness"))
        import short_paths  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            alias = Path(tmp) / "alias"
            durable = Path(tmp) / "durable"
            alias.mkdir()
            plan_path = alias / "assembly-plan.json"
            plan_path.write_text(json.dumps(PLAN), encoding="utf-8")
            with short_paths.shown_as(alias, durable):
                result = survey_context.run(
                    alias / "QRV_2020_LFS", plan_path=plan_path,
                    out_path=alias / "survey_context.json")
            self.assertEqual(result["status"], "written")
            self.assertNotIn(str(alias), result["sentence"])
            self.assertIn(str(durable), result["sentence"])


class TestCrosswalkInventory(unittest.TestCase):
    def test_the_golden_inventory(self):
        built = crosswalk_inventory.build_inventory(CLASSIFICATION, PLAN)
        self.assertEqual(built, GOLDEN_INVENTORY)

    def test_a_survey_without_structure_tables_says_so(self):
        thin = {"survey": "QRV_2020_LFS",
                "rows": [CLASSIFICATION["rows"][0]]}
        built = crosswalk_inventory.build_inventory(thin, PLAN)
        self.assertEqual(built["crosswalks"], [])
        self.assertEqual(built["note"],
                         crosswalk_inventory.NONE_SENTENCE)

    def test_a_two_word_classification_is_found_by_its_word(self):
        rows = {"survey": "QRV_2020_LFS", "rows": [
            {"dataset": "geo.dta",
             "classification": "geography-lookup & demog",
             "position": "U", "relevant": True,
             "relevance_reason": "", "note": 1}]}
        built = crosswalk_inventory.build_inventory(rows, PLAN)
        self.assertEqual(len(built["crosswalks"]), 1)
        self.assertEqual(built["crosswalks"][0]["kinds"],
                         ["geography-lookup"])
        self.assertEqual(built["crosswalks"][0]["key_status"],
                         "candidates_not_measured")

    def test_the_run_writes_the_golden_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            classification_path = Path(tmp) / "dataset-classification.json"
            plan_path = Path(tmp) / "assembly-plan.json"
            classification_path.write_text(json.dumps(CLASSIFICATION),
                                           encoding="utf-8")
            plan_path.write_text(json.dumps(PLAN), encoding="utf-8")
            out_path = Path(tmp) / "harmonization" / "crosswalks.json"
            result = crosswalk_inventory.run(
                Path(tmp) / "QRV_2020_LFS",
                classification_path=classification_path,
                plan_path=plan_path, out_path=out_path)
            self.assertEqual(result["status"], "written")
            saved = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(saved, GOLDEN_INVENTORY)

    def test_a_missing_report_gives_a_plain_sentence(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan_path = Path(tmp) / "assembly-plan.json"
            plan_path.write_text(json.dumps(PLAN), encoding="utf-8")
            result = crosswalk_inventory.run(
                Path(tmp) / "QRV_2020_LFS",
                classification_path=Path(tmp) / "gone.json",
                plan_path=plan_path, out_path=Path(tmp) / "out.json")
            self.assertEqual(result["status"], "no_input")
            self.assertIn("gone.json", result["sentence"])

    def test_no_alias_in_the_sentence(self):
        sys.path.insert(0, str(REPO / "Codes" / "readiness"))
        import short_paths  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            alias = Path(tmp) / "alias"
            durable = Path(tmp) / "durable"
            alias.mkdir()
            classification_path = alias / "dataset-classification.json"
            plan_path = alias / "assembly-plan.json"
            classification_path.write_text(json.dumps(CLASSIFICATION),
                                           encoding="utf-8")
            plan_path.write_text(json.dumps(PLAN), encoding="utf-8")
            with short_paths.shown_as(alias, durable):
                result = crosswalk_inventory.run(
                    alias / "QRV_2020_LFS",
                    classification_path=classification_path,
                    plan_path=plan_path,
                    out_path=alias / "crosswalks.json")
            self.assertEqual(result["status"], "written")
            self.assertNotIn(str(alias), result["sentence"])
            self.assertIn(str(durable), result["sentence"])


if __name__ == "__main__":
    unittest.main()
