"""Tests for the unfiling step: mis-named files come out, filed files stay."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()

import unfile
from contracts import load_contracts

CONTRACTS = load_contracts()
README = CONTRACTS.readme_filename()


def make_survey_doc(tmp: Path) -> Path:
    survey = tmp / "GEO_2024_LFS_V01_M"
    doc = survey / "Doc"
    q = survey / "Doc" / "Questionnaires"
    t = survey / "Doc" / "Technical"
    q.mkdir(parents=True)
    t.mkdir(parents=True)
    # aligned: proper GFFS names for this survey
    (q / "GEO_2024_LFS_Q-Household.pdf").write_bytes(b"%PDF ok")
    (t / "GEO_2024_LFS_ISIC-R4-CodeList.pdf").write_bytes(b"%PDF ok")
    (t / "GEO_2024_LFS_Other-03.pdf").write_bytes(b"%PDF ok")
    # protected
    (t / README).write_text("provenance")
    # mis-named: these get unfiled
    (q / "final questionnaire v2 (1).pdf").write_bytes(b"%PDF bad name")
    (q / "GEO_2024_LFS_questionnaire.pdf").write_bytes(b"%PDF no known prefix")
    (t / "isic codes.xlsx").write_bytes(b"xlsx")
    (t / "ETH_2022_LFS_Q-Main.pdf").write_bytes(b"%PDF wrong survey")
    return doc


class TestAlignment(unittest.TestCase):
    def test_the_rules(self):
        ok = lambda n: unfile.is_gffs_aligned(n, "GEO_2024_LFS", CONTRACTS)
        self.assertTrue(ok("GEO_2024_LFS_Q-Household.pdf"))
        self.assertTrue(ok("GEO_2024_LFS_Q-Household-EN.pdf"))
        self.assertTrue(ok("GEO_2024_LFS_Other-07.pdf"))
        self.assertTrue(ok(README))
        self.assertFalse(ok("final questionnaire.pdf"))
        self.assertFalse(ok("GEO_2024_LFS_questionnaire.pdf"))  # no known prefix
        self.assertFalse(ok("ETH_2022_LFS_Q-Main.pdf"))  # another survey
        self.assertFalse(ok("GEO_2024_LFS_Q-bad name.pdf"))  # space breaks shape


class TestPlanAndApply(unittest.TestCase):
    def test_plan_sorts_every_file_into_one_bucket(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = make_survey_doc(Path(tmp))
            plan = unfile.plan_unfiling(doc, CONTRACTS)
            self.assertEqual(plan.survey_id, "GEO_2024_LFS")
            self.assertEqual(len(plan.aligned), 3)
            self.assertEqual(plan.protected, [f"Doc/Technical/{README}"])
            self.assertEqual(len(plan.moves), 4)
            self.assertEqual(plan.held, [])

    def test_apply_moves_only_the_misnamed_and_records_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = make_survey_doc(Path(tmp))
            plan = unfile.plan_unfiling(doc, CONTRACTS)
            record_path = unfile.apply_unfiling(plan, doc)
            # mis-named files now sit at the top of Doc
            self.assertTrue((doc / "final questionnaire v2 (1).pdf").exists())
            self.assertTrue((doc / "isic codes.xlsx").exists())
            # aligned and protected files did not move
            self.assertTrue((doc / "Questionnaires" / "GEO_2024_LFS_Q-Household.pdf").exists())
            self.assertTrue((doc / "Technical" / README).exists())
            record = json.loads(record_path.read_text())
            self.assertEqual(len(record["moved"]), 4)
            self.assertEqual(record["held"], [])
            self.assertIn("nothing was deleted", record["note"])

    def test_a_name_collision_is_held_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = make_survey_doc(Path(tmp))
            (doc / "isic codes.xlsx").write_bytes(b"the top-level original")
            plan = unfile.plan_unfiling(doc, CONTRACTS)
            self.assertEqual(len(plan.moves), 3)
            self.assertEqual(len(plan.held), 1)
            unfile.apply_unfiling(plan, doc)
            # both copies survive, untouched
            self.assertEqual((doc / "isic codes.xlsx").read_bytes(),
                             b"the top-level original")
            self.assertTrue((doc / "Technical" / "isic codes.xlsx").exists())

    def test_unparseable_folder_name_refuses_to_judge(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "not-a-survey" / "Doc"
            (doc / "Questionnaires").mkdir(parents=True)
            with self.assertRaises(SystemExit):
                unfile.plan_unfiling(doc, CONTRACTS)


if __name__ == "__main__":
    unittest.main()
