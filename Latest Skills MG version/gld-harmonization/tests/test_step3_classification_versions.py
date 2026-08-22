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


class TrapTests(unittest.TestCase):
    """The three traps where the original bug lived, asserted explicitly through
    the real gate, in BOTH token forms: a two-digit division and a section letter.

      * Rev.3 fishing (division 05 / section B) is GLD 1 Agriculture, NOT mining.
      * Division 10 is MINING (GLD 2) under Rev.3 but MANUFACTURING (GLD 3) under Rev.4.
    """

    # --- Trap 1: Rev.3 fishing (div 05, section B) -> industrycat10 1 (Agriculture) ---
    def test_rev3_fishing_division_05_is_agriculture_not_mining(self):
        self.assertEqual([], run(industry_frame("isic_3", "0510", 1, 1))[0])
        self.assertIn("industrycat10 is inconsistent with industrycat_isic",
                      run(industry_frame("isic_3", "0510", 2))[0])  # miscoded as mining -> caught

    def test_rev3_fishing_section_letter_B_is_agriculture(self):
        self.assertEqual([], run(industry_frame("isic_3", "B", 1, 1))[0])
        self.assertIn("industrycat10 is inconsistent with industrycat_isic",
                      run(industry_frame("isic_3", "B", 2))[0])

    # --- Trap 2: division 10 is MINING under Rev.3 ---
    def test_rev3_division_10_is_mining(self):
        self.assertEqual([], run(industry_frame("isic_3", "1010", 2, 2))[0])
        self.assertIn("industrycat10 is inconsistent with industrycat_isic",
                      run(industry_frame("isic_3", "1010", 3))[0])

    # --- Trap 3: the SAME division 10 is MANUFACTURING under Rev.4 ---
    def test_rev4_division_10_is_manufacturing(self):
        self.assertEqual([], run(industry_frame("isic_4", "1010", 3, 2))[0])
        self.assertIn("industrycat10 is inconsistent with industrycat_isic",
                      run(industry_frame("isic_4", "1010", 2))[0])

    def test_division_10_diverges_between_rev3_and_rev4(self):
        """One division, two revisions, two answers: proof one table cannot serve both."""
        self.assertEqual(2, gate.isic_band("1010", crosswalk("isic_rev3.json"))["industrycat10"])
        self.assertEqual(3, gate.isic_band("1010", crosswalk("isic_rev4.json"))["industrycat10"])

    # --- both token forms resolve to the same band for a section that spans it ---
    def test_section_letter_and_division_agree(self):
        # Rev.4 manufacturing: section C and any division in 10-33 both -> GLD 3.
        self.assertEqual(3, gate.isic_band("C", crosswalk("isic_rev4.json"))["industrycat10"])
        self.assertEqual(3, gate.isic_band("2500", crosswalk("isic_rev4.json"))["industrycat10"])
        # Rev.3 agriculture: section A and division 01 both -> GLD 1.
        self.assertEqual(1, gate.isic_band("A", crosswalk("isic_rev3.json"))["industrycat10"])
        self.assertEqual(1, gate.isic_band("0100", crosswalk("isic_rev3.json"))["industrycat10"])


class MalformedCrosswalkTests(unittest.TestCase):
    """The [lo, hi] ordering rule that JSON Schema cannot enforce is delegated to
    the loader; a reversed range must be a hard error, not a silent no-match."""

    def test_reversed_division_range_is_rejected(self):
        bad = {"$id": "gld-crosswalk-bad", "bands": [
            {"industrycat10": 3, "industrycat4": 2, "divisions": [[33, 10]],
             "sections": ["C"], "label": "reversed"}]}
        with self.assertRaisesRegex(gate.CrosswalkError, "lo <= hi"):
            gate._validate_isic_crosswalk(bad)

    def test_well_formed_crosswalk_passes(self):
        # every shipped supported ISIC crosswalk must survive the guard
        for name in ("isic_rev2.json", "isic_rev3.json", "isic_rev3_1.json", "isic_rev4.json"):
            gate._validate_isic_crosswalk(crosswalk(name))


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

    # ------------------------------------------------------------------ #
    # CONTRACT CHANGE (stated loudly). The crosswalk data files were        #
    # corrected to carry each section's OWN division range verbatim from    #
    # VAR-industrycat10.md, so they no longer collapse across division       #
    # numbers the dictionary omits (Rev.4 GLD 8 is                           #
    # [[64,66],[68,68],[69,75],[77,82]], not [[64,82]]). Step 5              #
    # (checks_bivariate.py) still carries the OLD collapsed hulls            #
    # (_in(64,82), _in(80,99), ...). The two gates therefore no longer agree #
    # on every integer 0..99: they diverge exactly on ISIC division numbers  #
    # that do NOT exist in that revision. On every division that does exist   #
    # they still agree completely, and in every divergence Step 3/the         #
    # crosswalk is the one that matches the dictionary (it flags the           #
    # nonexistent-division code) while Step 5 is loose. The old single test    #
    # asserted whole-space agreement -- true only while the crosswalks were    #
    # wrongly collapsed -- and is replaced by the two stricter tests below,    #
    # which pin the exact divergence set instead of tolerating the first 20.   #
    # ------------------------------------------------------------------ #

    KNOWN_NONEXISTENT_DIVERGENCES = {
        "isic_3": {3, 4, 53, 54, 68, 69, 81, 82, 83, 84, 86, 87, 88, 89, 94, 96, 97, 98},
        "isic_4": {67, 76, 89},
    }

    @staticmethod
    def _covered_divisions(filename: str) -> set:
        divs: set = set()
        for band in crosswalk(filename)["bands"]:
            for lo, hi in band["divisions"]:
                divs |= set(range(lo, hi + 1))
        return divs

    def test_gates_agree_on_every_real_division(self):
        """For every division that actually exists in the revision (is covered by a
        crosswalk band), Step 3 and Step 5 agree for all ten industrycat10 values."""
        collapse = {1: 1, 2: 2, 3: 2, 4: 2, 5: 2, 6: 3, 7: 3, 8: 3, 9: 3, 10: 4}
        for version, filename in (("isic_3", "isic_rev3.json"), ("isic_4", "isic_rev4.json")):
            for division in sorted(self._covered_divisions(filename)):
                for cat10 in range(1, 11):
                    frame = industry_frame(version, f"{division:02d}10", cat10, collapse[cat10])
                    with self.subTest(version=version, division=division, cat10=cat10):
                        self.assertEqual(bool(run(frame)[0]), self.step5_flags(frame))

    def test_the_only_divergences_are_nonexistent_divisions_where_crosswalk_is_correct(self):
        """Walk the whole 0..99 code space. Every disagreement must be (a) on a
        division no crosswalk band covers, (b) with Step 3 flagging and Step 5
        passing -- the crosswalk matches the dictionary, Step 5 is loose -- and the
        set of such divisions must equal the pinned known set exactly, so either a
        crosswalk regression (a divergence on a real division) or a tightened Step 5
        breaks this test."""
        collapse = {1: 1, 2: 2, 3: 2, 4: 2, 5: 2, 6: 3, 7: 3, 8: 3, 9: 3, 10: 4}
        for version, filename in (("isic_3", "isic_rev3.json"), ("isic_4", "isic_rev4.json")):
            covered = self._covered_divisions(filename)
            seen: set = set()
            for division in range(100):
                for cat10 in range(1, 11):
                    frame = industry_frame(version, f"{division:02d}10", cat10, collapse[cat10])
                    s3, s5 = bool(run(frame)[0]), self.step5_flags(frame)
                    if s3 != s5:
                        seen.add(division)
                        self.assertNotIn(division, covered,
                                         f"{version} div {division}: gates disagree on a REAL division")
                        self.assertTrue(s3 and not s5,
                                        f"{version} div {division}: expected Step 3 strict, Step 5 loose")
            self.assertEqual(self.KNOWN_NONEXISTENT_DIVERGENCES[version], seen,
                             f"{version}: divergence set changed from the pinned known set")


if __name__ == "__main__":
    unittest.main()
