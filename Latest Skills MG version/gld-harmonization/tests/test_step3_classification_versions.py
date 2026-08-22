"""The Step 3 semantic gate must select its ISIC/ISCO crosswalk by version.

Before the crosswalks moved into data, the gate hardcoded the ISIC Rev.3
division bands and applied them to every survey, so a correct ISIC Rev.4
harmonization could not pass Step 3 and Steps 4, 5 and 6 were blocked.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
CROSSWALKS = ROOT / "gld-harmonization/references/crosswalks"


def module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(value)
    return value


gate = module(ROOT / "gld-harmonization/scripts/validate_step3_dataset.py", "validate_step3_dataset")
SEED = json.loads((ROOT / "gld-schema/gld_schema_seed.yaml").read_text(encoding="utf-8-sig"))


def crosswalk(name: str) -> dict:
    return json.loads((CROSSWALKS / name).read_text(encoding="utf-8-sig"))


def industry_frame(isic_version: str | None, code: str, cat10, cat4=None) -> pd.DataFrame:
    data = {"industrycat_isic": [code], "industrycat10": [cat10]}
    if cat4 is not None:
        data["industrycat4"] = [cat4]
    if isic_version is not None:
        data["isic_version"] = [isic_version]
    return pd.DataFrame(data)


def occupation_frame(isco_version: str | None, code: str, occup, skill=None) -> pd.DataFrame:
    data = {"occup_isco": [code], "occup": [occup]}
    if skill is not None:
        data["occup_skill"] = [skill]
    if isco_version is not None:
        data["isco_version"] = [isco_version]
    return pd.DataFrame(data)


def run(frame: pd.DataFrame, **kwargs) -> tuple[list[str], list[dict]]:
    checks: list[dict] = []
    violations = gate.validate(frame, SEED, checks=checks, **kwargs)
    return violations, checks


def record(checks: list[dict], check: str) -> dict:
    return next(item for item in checks if item["check"] == check)


class Rev4LiveBugTests(unittest.TestCase):
    """Division 10 is food manufacturing under Rev.4 (industrycat10 = 3) and
    mining under Rev.3 (industrycat10 = 2). One table cannot serve both."""

    def test_correct_rev4_mapping_passes(self):
        violations, checks = run(industry_frame("isic_4", "1010", 3, 2))
        self.assertEqual([], violations)
        entry = record(checks, "industry_consistency")
        self.assertEqual("passed", entry["status"])
        self.assertEqual("gld-crosswalk-isic-rev4-1.0", entry["crosswalk"])
        self.assertEqual("data", entry["version_source"])

    def test_that_same_mapping_is_rejected_under_rev3(self):
        # This is exactly what the old hardcoded table did to every survey.
        violations, _ = run(industry_frame("isic_3", "1010", 3, 2))
        self.assertIn("industrycat10 is inconsistent with industrycat_isic", violations)

    def test_correct_rev3_mapping_still_passes(self):
        violations, checks = run(industry_frame("isic_3", "1010", 2, 2))
        self.assertEqual([], violations)
        self.assertEqual("gld-crosswalk-isic-rev3-1.0", record(checks, "industry_consistency")["crosswalk"])

    def test_rev3_1_is_served_by_its_own_file(self):
        violations, checks = run(industry_frame("isic_3.1", "1010", 2, 2))
        self.assertEqual([], violations)
        self.assertEqual("gld-crosswalk-isic-rev3-1-1.0", record(checks, "industry_consistency")["crosswalk"])

    def test_letter_section_codes_are_matched(self):
        self.assertEqual([], run(industry_frame("isic_4", "C", 3, 2))[0])
        self.assertIn("industrycat10 is inconsistent with industrycat_isic",
                      run(industry_frame("isic_4", "C", 2, 2))[0])

    def test_industrycat4_is_checked_against_the_same_band(self):
        violations, _ = run(industry_frame("isic_4", "1010", 3, 3))
        self.assertIn("industrycat4 is inconsistent with industrycat_isic", violations)


class NotApplicableTests(unittest.TestCase):
    """A silent skip and a passed check must not look the same."""

    def test_isic_2_yields_not_applicable_not_a_false_pass(self):
        # Under the Rev.3 table this mapping is a violation; Rev.2 has no rule,
        # so the gate must decline rather than pass it or fabricate a verdict.
        violations, checks = run(industry_frame("isic_2", "1010", 7, 3))
        self.assertEqual([], violations)
        entry = record(checks, "industry_consistency")
        self.assertEqual("not_applicable", entry["status"])
        self.assertTrue(entry["unverified"])
        self.assertEqual("isic_2", entry["version"])
        self.assertIn("Rev.2", entry["reason"])

    def test_isco_1968_yields_not_applicable_not_a_false_pass(self):
        violations, checks = run(occupation_frame("isco_1968", "1234", 7, 2))
        self.assertEqual([], violations)
        entry = record(checks, "occupation_consistency")
        self.assertEqual("not_applicable", entry["status"])
        self.assertTrue(entry["unverified"])
        self.assertEqual("isco_1968", entry["version"])

    def test_absent_columns_are_recorded_too(self):
        _, checks = run(pd.DataFrame({"age": [15, 40]}))
        self.assertEqual({"not_applicable"}, {item["status"] for item in checks})
        self.assertEqual(2, len(checks))


class VersionResolutionTests(unittest.TestCase):
    def test_explicit_argument_selects_the_table(self):
        violations, checks = run(industry_frame(None, "1010", 3, 2), isic_version="isic_4")
        self.assertEqual([], violations)
        self.assertEqual("argument", record(checks, "industry_consistency")["version_source"])

    def test_argument_disagreeing_with_data_is_fatal(self):
        with self.assertRaisesRegex(gate.CrosswalkError, "disagrees with the value carried"):
            run(industry_frame("isic_3", "1010", 2, 2), isic_version="isic_4")

    def test_unregistered_version_is_fatal_not_defaulted(self):
        with self.assertRaisesRegex(gate.CrosswalkError, "No crosswalk is registered"):
            run(industry_frame("isic_5", "1010", 3, 2))

    def test_undetermined_version_cannot_pass(self):
        violations, checks = run(industry_frame(None, "1010", 2, 2))
        self.assertTrue(any("isic_version could not be determined" in item for item in violations))
        self.assertEqual("not_verified", record(checks, "industry_consistency")["status"])
        self.assertTrue(record(checks, "industry_consistency")["assumed_version"])


class OccupationTests(unittest.TestCase):
    def test_isco_2008_first_digit_and_skill(self):
        self.assertEqual([], run(occupation_frame("isco_2008", "2310", 2, 3))[0])
        violations, _ = run(occupation_frame("isco_2008", "2310", 2, 2))
        self.assertIn("occup_skill is inconsistent with occup_isco", violations)

    def test_armed_forces_map_to_occup_10_without_a_skill_claim(self):
        self.assertEqual([], run(occupation_frame("isco_1988", "0110", 10, 1))[0])
        self.assertIn("occup is inconsistent with occup_isco",
                      run(occupation_frame("isco_1988", "0110", 1, 1))[0])


class Step5ParityTests(unittest.TestCase):
    """The Step 3 gate and the Step 5 bivariate check must not disagree."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "gld-single-year-validation/scripts"))
        from gld_validation.checks_bivariate import run_bivariate_checks
        cls.step5 = staticmethod(run_bivariate_checks)

    def step5_flags(self, frame: pd.DataFrame) -> bool:
        return any(issue.check_id == "industry_crosscat_inconsistency" for issue in self.step5(frame))

    def test_both_gates_agree_on_every_band(self):
        for version, filename in (("isic_3", "isic_rev3.json"), ("isic_4", "isic_rev4.json")):
            for band in crosswalk(filename)["bands"]:
                division = band["divisions"][0][0]
                code = f"{division:02d}00"
                right, wrong = band["industrycat10"], (band["industrycat10"] % 10) + 1
                with self.subTest(version=version, industrycat10=right):
                    frame = industry_frame(version, code, right, band["industrycat4"])
                    self.assertEqual([], run(frame)[0])
                    self.assertFalse(self.step5_flags(frame))

                    other = next(b for b in crosswalk(filename)["bands"] if b["industrycat10"] == wrong)
                    bad = industry_frame(version, code, wrong, other["industrycat4"])
                    self.assertIn("industrycat10 is inconsistent with industrycat_isic", run(bad)[0])
                    self.assertTrue(self.step5_flags(bad))

    def test_a_code_outside_every_band_fails_the_gate(self):
        """Division 04 exists in no Rev.4 band. The gate used to count such a code as
        ``codes_outside_crosswalk`` and drop it, so a dataset whose industrycat_isic
        column was entirely invalid passed with ``evaluated == 0``. Step 5 flags it."""
        frame = industry_frame("isic_4", "0410", 1, 1)
        violations, checks = run(frame)
        self.assertTrue(violations, "a code in no band must not pass the gate")
        self.assertEqual("failed", record(checks, "industry_consistency")["status"])
        self.assertTrue(self.step5_flags(frame))

    def test_the_two_gates_agree_across_the_whole_code_space(self):
        """Walking only in-band codes hides the disagreement, so walk every division."""
        collapse = {1: 1, 2: 2, 3: 2, 4: 2, 5: 2, 6: 3, 7: 3, 8: 3, 9: 3, 10: 4}
        disagreements = []
        for version in ("isic_3", "isic_4"):
            for division in range(100):
                for cat10 in range(1, 11):
                    frame = industry_frame(version, f"{division:02d}10", cat10, collapse[cat10])
                    if bool(run(frame)[0]) != self.step5_flags(frame):
                        disagreements.append((version, division, cat10))
        self.assertEqual([], disagreements[:20], f"{len(disagreements)} disagreements")


if __name__ == "__main__":
    unittest.main()
