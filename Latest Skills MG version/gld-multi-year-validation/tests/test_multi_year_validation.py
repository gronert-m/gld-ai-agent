from __future__ import annotations

import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import run_multi_year_validation as runner
from gld_multi_year.checks import check_advisory, check_category_shares
from gld_multi_year.io import discover_wave_manifest, parse_identity
from gld_multi_year.statistics import weighted_ks_test
from validate_multi_year_output import validate_packet


def sample_frame(year: int, category: list[int]) -> pd.DataFrame:
    size = len(category)
    return pd.DataFrame({
        "countrycode": ["AAA"] * size,
        "year": [year] * size,
        "survname": ["LFS"] * size,
        "age": [20, 30, 40, 50][:size],
        "weight": [1.0] * size,
        "lstatus": [1, 2, 1, 2][:size],
        "empstat": [1, np.nan, 1, np.nan][:size],
        "educat7": [2, 7, 2, 7][:size],
        "educat5": [2, 5, 2, 5][:size],
        "educat4": [2, 4, 2, 4][:size],
        "industrycat10": category,
        "industrycat4": [1 if value == 1 else 2 for value in category],
        "occup": [1, np.nan, 2, np.nan][:size],
        "wage_no_compen": [100, np.nan, 200, np.nan][:size],
        "unitwage": [5, np.nan, 5, np.nan][:size],
        "whours": [40, np.nan, 40, np.nan][:size],
    })


class MultiYearTests(unittest.TestCase):
    def _series(self, root: Path) -> Path:
        for year, versions in [(2020, [(2, 1), (10, 1)]), (2024, [(1, 1)])]:
            wave = root / f"AAA_{year}_LFS"
            for master, alt in versions:
                gld = wave / f"AAA_{year}_LFS_V{master:02d}_M_V{alt:02d}_A_GLD"
                data = gld / "Data" / "Harmonized"
                data.mkdir(parents=True)
                sample_frame(year, [1, 1, 2, 2]).to_csv(data / "harmonized.csv", index=False)
        (root / "AAA_2022_HIES").mkdir()
        (root / "not_a_survey_folder").mkdir()
        current = root / "AAA_2024_LFS" / "AAA_2024_LFS_V01_M_V01_A_GLD"
        step5 = current / "Work" / "5 - Single Year Validation"
        step5.mkdir(parents=True)
        (step5 / "AAA_2024_LFS_Single_Year_Validation_Summary.json").write_text(
            json.dumps({"advance_to_step_6": True}), encoding="utf-8"
        )
        return current

    def test_exact_series_and_numeric_version_selection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            current = self._series(Path(directory))
            identity = parse_identity(current)
            manifest = discover_wave_manifest(identity)
            self.assertEqual([row["year"] for row in manifest], [2020, 2024])
            self.assertEqual(manifest[0]["vermast"], 10)
            self.assertNotIn("HIES", " ".join(row["wave_folder"] for row in manifest))

    def test_current_wave_uses_supplied_root_not_other_version(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            current = self._series(root)
            other = root / "AAA_2024_LFS" / "AAA_2024_LFS_V99_M_V99_A_GLD" / "Data" / "Harmonized"
            other.mkdir(parents=True)
            sample_frame(2024, [2, 2, 2, 2]).to_csv(other / "harmonized.csv", index=False)
            manifest = discover_wave_manifest(parse_identity(current))
            current_row = next(row for row in manifest if row["year"] == 2024)
            self.assertEqual(current_row["vermast"], 1)
            self.assertEqual(Path(current_row["gld_root"]), current)

    def test_future_wave_is_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            current_wave = root / "AAA_2023_LFS"
            current = current_wave / "AAA_2023_LFS_V01_M_V01_A_GLD"
            current_data = current / "Data" / "Harmonized"
            current_data.mkdir(parents=True)
            sample_frame(2023, [1, 1, 2, 2]).to_csv(current_data / "harmonized.csv", index=False)
            step5 = current / "Work" / "5 - Single Year Validation"
            step5.mkdir(parents=True)
            (step5 / "AAA_2023_LFS_Single_Year_Validation_Summary.json").write_text(
                json.dumps({"advance_to_step_6": True}), encoding="utf-8"
            )
            future_data = root / "AAA_2024_LFS" / "AAA_2024_LFS_V01_M_V01_A_GLD" / "Data" / "Harmonized"
            future_data.mkdir(parents=True)
            sample_frame(2024, [1, 1, 2, 2]).to_csv(future_data / "harmonized.csv", index=False)

            manifest = discover_wave_manifest(parse_identity(current))

            self.assertEqual([row["year"] for row in manifest], [2023])

    def test_zero_share_transition_uses_symmetric_score(self) -> None:
        first = sample_frame(2020, [2, 2, 2, 2])
        second = sample_frame(2024, [1, 1, 2, 2])
        rows, _ = check_category_shares(
            {2020: first, 2024: second}, ["industrycat10"],
            {"industrycat10": "employed_15_64"},
            {"average_share_floor_pp": 0.5, "score_warning": 1, "score_error": 4,
             "z_min_instances": 12, "z_min_abs_change_pp": 2, "z_warning": 2.5, "z_error": 3.5},
        )
        appeared = next(row for row in rows if row["category"] == "1")
        self.assertEqual(appeared["transition"], "appeared")
        self.assertTrue(np.isfinite(appeared["adaptive_score"]))

    def test_integer_and_float_category_codes_match(self) -> None:
        first = sample_frame(2020, [1, 1, 2, 2])
        second = sample_frame(2024, [1, 1, 2, 2])
        first["industrycat10"] = first["industrycat10"].astype(int)
        second["industrycat10"] = second["industrycat10"].astype(float)
        rows, _ = check_category_shares(
            {2020: first, 2024: second}, ["industrycat10"],
            {"industrycat10": "employed_15_64"},
            {"average_share_floor_pp": 0.5, "score_warning": 1, "score_error": 4,
             "z_min_instances": 12, "z_min_abs_change_pp": 2, "z_warning": 2.5, "z_error": 3.5},
        )
        self.assertEqual({row["category"] for row in rows}, {"1", "2"})
        self.assertTrue(all(row["change_abs"] == 0 for row in rows))

    def test_education_uses_all_people_15_64(self) -> None:
        first = sample_frame(2020, [1, 1, 2, 2])
        second = sample_frame(2024, [1, 1, 2, 2])
        rows, _ = check_advisory(
            {2020: first, 2024: second},
            [{"variable": "educat7", "higher_codes": [6, 7]}],
            [{"variable": "industrycat10", "codes": [1]}],
            {"education_change_pp": 3, "agriculture_change_pp": 3},
        )
        education = next(row for row in rows if row["check_id"] == "education_continuity")
        self.assertEqual(education["universe"], "all_15_64")
        self.assertAlmostEqual(education["value_from"], 0.5)

    def test_weighted_ks_identical_samples(self) -> None:
        result = weighted_ks_test([1, 2, 3], [1, 1, 1], [1, 2, 3], [1, 1, 1])
        self.assertAlmostEqual(result["d"], 0.0)
        self.assertAlmostEqual(result["p_value"], 1.0)

    def test_availability_distinguishes_absent_and_all_missing(self) -> None:
        from gld_multi_year.checks import check_availability
        first = sample_frame(2020, [1, 1, 2, 2]).drop(columns=["educat5"])
        second = sample_frame(2024, [1, 1, 2, 2])
        second["educat5"] = np.nan
        rows, findings = check_availability({2020: first, 2024: second}, ["educat5"])
        self.assertEqual(rows[0]["transition"], "absent_to_all_missing")
        self.assertEqual(rows[0]["status"], "flagged")
        self.assertEqual(len(findings), 1)

    def test_nonconsecutive_waves_are_adjacent_with_gap_recorded(self) -> None:
        rows, _ = check_category_shares(
            {2020: sample_frame(2020, [1, 1, 2, 2]), 2024: sample_frame(2024, [1, 1, 2, 2])},
            ["industrycat10"], {"industrycat10": "employed_15_64"},
            {"average_share_floor_pp": 0.5, "score_warning": 1, "score_error": 4,
             "z_min_instances": 12, "z_min_abs_change_pp": 2, "z_warning": 2.5, "z_error": 3.5},
        )
        self.assertTrue(rows)
        self.assertTrue(all(row["year_gap"] == 4 for row in rows))

    def test_failed_intermediate_wave_is_not_bridged(self) -> None:
        waves = {
            2020: sample_frame(2020, [1, 1, 2, 2]),
            2024: sample_frame(2024, [1, 1, 2, 2]),
        }
        rows, _ = check_category_shares(
            waves, ["industrycat10"], {"industrycat10": "employed_15_64"},
            {"average_share_floor_pp": 0.5, "score_warning": 1, "score_error": 4,
             "z_min_instances": 12, "z_min_abs_change_pp": 2, "z_warning": 2.5, "z_error": 3.5},
            eligible_pairs=[],
        )
        self.assertEqual(rows, [])

    def test_runner_finalizes_and_validates_packet(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            current = self._series(Path(directory))
            args = argparse.Namespace(
                current_gld_root=str(current), series_root=None, step5_summary=None,
                rules=str(SKILL_ROOT / "references" / "multi_year_rules.json"), external_timeout=1.0,
            )
            event = {"source": "World Bank API", "series": "FP.CPI.TOTL", "status": "passed", "detail": "test CPI", "url": "test"}
            with patch.object(runner, "fetch_world_bank_cpi", return_value=({2020: 90.0, 2024: 110.0}, event)):
                summary = runner.run(args)
            self.assertFalse(summary["execution_failed"])
            validated = validate_packet(summary["outputs"]["summary_json"])
            self.assertTrue(validated["advance_to_next_step"])

    def test_text_outputs_are_deterministic_across_two_runs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            current = self._series(Path(directory))
            args = argparse.Namespace(
                current_gld_root=str(current), series_root=None, step5_summary=None,
                rules=str(SKILL_ROOT / "references" / "multi_year_rules.json"), external_timeout=1.0,
            )
            event = {"source": "World Bank API", "series": "FP.CPI.TOTL", "status": "passed", "detail": "test CPI", "url": "test"}
            with patch.object(runner, "fetch_world_bank_cpi", return_value=({2020: 90.0, 2024: 110.0}, event)):
                first = runner.run(args)
                before = {key: Path(path).read_bytes() for key, path in first["outputs"].items() if key != "workbook"}
                second = runner.run(args)
                after = {key: Path(path).read_bytes() for key, path in second["outputs"].items() if key != "workbook"}
            self.assertEqual(before, after)

    def test_independent_checks_continue_after_category_failure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            current = self._series(Path(directory))
            args = argparse.Namespace(
                current_gld_root=str(current), series_root=None, step5_summary=None,
                rules=str(SKILL_ROOT / "references" / "multi_year_rules.json"), external_timeout=1.0,
            )
            event = {"source": "World Bank API", "series": "FP.CPI.TOTL", "status": "passed", "detail": "test CPI", "url": "test"}
            with patch.object(runner, "check_category_shares", side_effect=RuntimeError("category boom")), patch.object(
                runner, "fetch_world_bank_cpi", return_value=({2020: 90.0, 2024: 110.0}, event)
            ):
                summary = runner.run(args)
            checks = pd.read_csv(summary["outputs"]["checks_csv"])
            comparisons = pd.read_csv(summary["outputs"]["comparisons_csv"])
            category = checks.loc[checks["check_id"] == "category_share_stability", "status"].iloc[0]
            self.assertEqual(category, "failed")
            self.assertIn("wage_sample_coverage", set(comparisons["check_id"]))
            self.assertFalse(summary["advance_to_next_step"])

    def test_inaccessible_cpi_is_nonblocking(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            current = self._series(Path(directory))
            args = argparse.Namespace(
                current_gld_root=str(current), series_root=None, step5_summary=None,
                rules=str(SKILL_ROOT / "references" / "multi_year_rules.json"), external_timeout=1.0,
            )
            event = {"source": "World Bank API", "series": "FP.CPI.TOTL", "status": "not_accessible", "detail": "offline", "url": "test"}
            with patch.object(runner, "fetch_world_bank_cpi", return_value=({}, event)):
                summary = runner.run(args)
            checks = pd.read_csv(summary["outputs"]["checks_csv"])
            cpi_status = checks.loc[checks["check_id"] == "external_cpi_access", "status"].iloc[0]
            wage_status = checks.loc[checks["check_id"] == "wage_distribution_stability", "status"].iloc[0]
            self.assertEqual(cpi_status, "not_accessible")
            self.assertEqual(wage_status, "not_accessible")
            self.assertTrue(summary["advance_to_next_step"])

    def test_step5_rejection_still_finalizes_report(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            current = self._series(Path(directory))
            summary_path = next((current / "Work" / "5 - Single Year Validation").glob("*_Summary.json"))
            summary_path.write_text(json.dumps({"advance_to_step_6": False}), encoding="utf-8")
            args = argparse.Namespace(
                current_gld_root=str(current), series_root=None, step5_summary=None,
                rules=str(SKILL_ROOT / "references" / "multi_year_rules.json"), external_timeout=1.0,
            )
            summary = runner.run(args)
            self.assertTrue(summary["execution_failed"])
            self.assertTrue(Path(summary["outputs"]["report_md"]).is_file())
            self.assertEqual(summary["wave_count"], 0)


if __name__ == "__main__":
    unittest.main()
