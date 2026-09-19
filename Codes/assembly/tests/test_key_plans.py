"""The fixtures plan as they did at 6fa9853 under the flags.

The owner's design turns the word checks into flags. On the survey
fixtures, a careful model keeps the same universes and finds the same
keys, so every plan must be the plan of 6fa9853. This file holds those
plans, read from a run of 6fa9853's code and 6fa9853's scripted agent on
the same fixtures: the THA case with and without its do-file, the jobs
fixture, the anti-overfit fixture with and without its do-file, the
industry fixture, the person files, eleven assembly fixtures, and four
runs with the universes of test_key_universe.

The first test is a guard and not a red-first test: it passes at 6fa9853
by construction, because it records 6fa9853's plans. The second test
fails at 6fa9853, because no record carried a path then.

No model and no network. The scripted agent is agent_fakes.GreedySearch.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import agent_fakes as fakes  # noqa: E402
import assembly  # noqa: E402
import assembly_fixtures as af  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import key_tools  # noqa: E402
import link_fixtures as lf  # noqa: E402
import test_key_universe as tku  # noqa: E402


class FakeOutcome:
    def __init__(self, obj):
        self.obj, self.valid, self.errors = obj, True, ()


class FakeAdapter:
    """Answers the classification from a script. No model."""

    def __init__(self, answer):
        self.answer = answer

    def classify(self, packet):
        return FakeOutcome(json.loads(json.dumps(self.answer)))

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


def _folder(name):
    return lambda survey: Path(survey) / name / "Data" / "Stata"


def _only_folder(survey):
    return next(Path(survey).glob("*/Data/Stata"))


# name: (builder, where the datasets are, the classification answer, the
# universe the scripted agent submits, or None for the careful reader's).
CASES = {
    "THA": (lf.build_tha, lf.tha_stata_dir, lf.THA_ANSWER, None),
    "THA_NO_DO": (lambda root: lf.build_tha(root, do_file=False),
                  lf.tha_stata_dir, lf.THA_ANSWER, None),
    "JOBS": (lf.build_jobs, lf.job_stata_dir, lf.JOB_ANSWER, None),
    "ALT": (lf.build_alt, lf.alt_stata_dir, lf.ALT_ANSWER, None),
    "ALT_NO_DO": (lambda root: lf.build_alt(root, do_file=False),
                  lf.alt_stata_dir, lf.ALT_ANSWER, None),
    "INDUSTRY": (lf.build_industry, lf.ind_stata_dir, lf.IND_ANSWER, None),
    "PERSON_FILES": (lf.build_person_files, lf.pf_stata_dir, lf.PF_ANSWER,
                     None),
    "ASM": (af.build, _folder(af.MASTER_FOLDER), af.CLASSIFICATION_ANSWER,
            None),
    "SLICES": (af.build_three_slices, _folder("SLI_2026_LFS_V01_M"),
               af.SLICE_ANSWER, None),
    "TYPE_MISMATCH": (af.build_type_mismatch, _folder("TYP_2026_LFS_V01_M"),
                      af.TYPE_MISMATCH_ANSWER, None),
    "ZERO_PADDED": (af.build_zero_padded, _folder("ZER_2026_LFS_V01_M"),
                    af.ZERO_PADDED_ANSWER, None),
    "DUPLICATED_MASTER": (af.build_duplicated_master,
                          _folder("DUM_2026_LFS_V01_M"),
                          af.DUPLICATED_MASTER_ANSWER, None),
    "HPJ": (af.build_household_person_job, _folder("HPJ_2026_LFS_V01_M"),
            af.HOUSEHOLD_PERSON_JOB_ANSWER, None),
    "TWO_ROSTERS": (af.build_two_rosters, _folder("TWO_2026_LFS_V01_M"),
                    af.TWO_ROSTERS_ANSWER, None),
    "USING_ONLY": (af.build_using_only_rows, _folder("ONL_2026_LFS_V01_M"),
                   af.USING_ONLY_ROWS_ANSWER, None),
    "SHARED_TEXT_MASTER": (
        lambda root: af.build_shared_type_mismatch(root, master_is_text=True),
        _only_folder, af.SHARED_TYPE_MISMATCH_ANSWER, None),
    "SHARED_NUMBER_MASTER": (
        lambda root: af.build_shared_type_mismatch(root,
                                                   master_is_text=False),
        _only_folder, af.SHARED_TYPE_MISMATCH_ANSWER, None),
    "EXPLAINED": (af.build_explained, _folder("EXP_2026_LFS_V01_M"),
                  af.EXPLAINED_ANSWER, None),
    "THA_U": (lf.build_tha, lf.tha_stata_dir, lf.THA_ANSWER,
              tku.THA_UNIVERSE),
    "JOBS_U": (lf.build_jobs, lf.job_stata_dir, lf.JOB_ANSWER,
               tku.JOBS_UNIVERSE),
    "ALT_U": (lf.build_alt, lf.alt_stata_dir, lf.ALT_ANSWER,
              tku.ALT_UNIVERSE),
    "AREA_U": (lf.build_area, lf.area_stata_dir, lf.AREA_ANSWER,
               tku.AREA_UNIVERSE),
}


def plan_of(result: dict) -> dict:
    """The shape of a plan: the fields PLANS_AT_6FA9853 holds."""
    return {
        "master": result["master"], "master_key": result["master_key"],
        "append_key": result["append_key"],
        "steps": [[s["operation"], s["input"], s["left_key"],
                   s["right_key"], s["expected"],
                   (s.get("link") or {}).get("status")]
                  for s in result["steps"]],
        "left_out": [[g["dataset"], g["status"]]
                     for g in result["left_out"]],
        "keys": [[k["dataset"], k["key"], k["status"], k["grain"]]
                 for k in result["keys"]],
    }


def run_case(name: str) -> dict:
    builder, stata_of, answer, universe = CASES[name]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        survey = builder(root)
        stata = stata_of(survey)
        out = root / "out"
        out.mkdir()
        records = dc.collect_facts(stata)
        classification = dc.classify(survey.name, records, out,
                                     FakeAdapter(answer))
        reader = key_tools.DatasetReader(stata)
        session = key_agent.KeySession(reader, reader.names())
        runner = fakes.GreedySearch(session, universe=universe)
        return assembly.run(survey.name, stata, out, classification, runner,
                            records=records, confirm=lambda lines: True,
                            reader=reader, session=session)


PLANS_AT_6FA9853 = {
    "ALT": {
        "master": "persons.dta",
        "master_key": ["psu", "hhid", "pid"],
        "append_key": ["psu", "hhid", "pid"],
        "steps": [
            ["merge", "prov_lookup.dta", ["prov_code"], ["subnatid1"], "m:1",
             "join_key_names_differ"],
        ],
        "left_out": [],
        "keys": [
            ["persons.dta", ["psu", "hhid", "pid"],
             "unique_primary_key_found", "person"],
            ["prov_lookup.dta", ["subnatid1"], "unique_primary_key_found",
             "geography"],
        ],
    },
    "ALT_NO_DO": {
        "master": "persons.dta",
        "master_key": ["psu", "hhid", "pid"],
        "append_key": ["psu", "hhid", "pid"],
        "steps": [],
        "left_out": [
            ["prov_lookup.dta", "needs_mapping_evidence"],
        ],
        "keys": [
            ["persons.dta", ["psu", "hhid", "pid"],
             "unique_primary_key_found", "person"],
            ["prov_lookup.dta", ["subnatid1"], "unique_primary_key_found",
             "geography"],
        ],
    },
    "ALT_U": {
        "master": "persons.dta",
        "master_key": ["psu", "hhid", "pid"],
        "append_key": ["psu", "hhid", "pid"],
        "steps": [
            ["merge", "prov_lookup.dta", ["prov_code"], ["subnatid1"], "m:1",
             "join_key_names_differ"],
        ],
        "left_out": [],
        "keys": [
            ["persons.dta", ["psu", "hhid", "pid"],
             "unique_primary_key_found", "person"],
            ["prov_lookup.dta", ["subnatid1"], "unique_primary_key_found",
             "geography"],
        ],
    },
    "AREA_U": {
        "master": "persons.dta",
        "master_key": ["psu", "area", "hhno", "line"],
        "append_key": ["psu", "area", "hhno", "line"],
        "steps": [
            ["merge", "households.dta", ["psu", "area", "hhno"],
             ["psu", "area", "hhno"], "m:1", None],
        ],
        "left_out": [],
        "keys": [
            ["households.dta", ["psu", "area", "hhno"],
             "unique_primary_key_found", "household"],
            ["persons.dta", ["psu", "area", "hhno", "line"],
             "unique_primary_key_found", "person"],
        ],
    },
    "ASM": {
        "master": "persons_jan.dta",
        "master_key": ["hhid", "pid"],
        "append_key": ["hhid", "pid", "month"],
        "steps": [
            ["append", "persons_feb.dta", ["hhid", "pid", "month"],
             ["hhid", "pid", "month"], "rows add", None],
            ["merge", "hh.dta", ["hhid"], ["hhid"], "m:1", None],
            ["merge", "educ.dta", ["hhid", "pid", "month"],
             ["hhid", "pid", "month"], "1:1", None],
        ],
        "left_out": [],
        "keys": [
            ["educ.dta", ["hhid", "pid", "month"], "unique_primary_key_found",
             "person"],
            ["hh.dta", ["hhid"], "unique_primary_key_found", "household"],
            ["persons_feb.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
            ["persons_jan.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
        ],
    },
    "DUPLICATED_MASTER": {
        "master": "people.dta",
        "master_key": ["hhid", "region"],
        "append_key": ["hhid", "region"],
        "steps": [
            ["merge", "hh.dta", ["hhid"], ["hhid"], "m:1", None],
        ],
        "left_out": [],
        "keys": [
            ["hh.dta", ["hhid"], "unique_primary_key_found", "household"],
            ["people.dta", ["hhid", "region"],
             "candidates_measured_not_unique", "household"],
        ],
    },
    "EXPLAINED": {
        "master": "roster.dta",
        "master_key": ["psu", "hhno", "line", "month", "region"],
        "append_key": ["psu", "hhno", "line", "month", "region"],
        "steps": [],
        "left_out": [],
        "keys": [
            ["roster.dta", ["psu", "hhno", "line", "month", "region"],
             "candidates_measured_not_unique", "person"],
        ],
    },
    "HPJ": {
        "master": "hh.dta",
        "master_key": ["hhid"],
        "append_key": ["hhid"],
        "steps": [
            ["merge", "persons.dta", ["hhid"], ["hhid"], "1:m", None],
            ["merge", "jobs.dta", ["hhid", "pid"], ["hhid", "pid"], "1:m",
             None],
        ],
        "left_out": [],
        "keys": [
            ["hh.dta", ["hhid"], "unique_primary_key_found", "household"],
            ["jobs.dta", ["hhid", "pid", "recordno"],
             "unique_primary_key_found", "person"],
            ["persons.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
        ],
    },
    "INDUSTRY": {
        "master": "persons.dta",
        "master_key": ["hhid", "pid"],
        "append_key": ["hhid", "pid"],
        "steps": [
            ["merge", "isic_lookup.dta", ["isic_code"], ["isic4"], "m:1",
             "join_key_names_differ"],
        ],
        "left_out": [],
        "keys": [
            ["isic_lookup.dta", ["isic4"], "unique_primary_key_found",
             "industry"],
            ["persons.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
        ],
    },
    "JOBS": {
        "master": "persons.dta",
        "master_key": ["hhid", "pid"],
        "append_key": ["hhid", "pid"],
        "steps": [
            ["merge", "isco_lookup.dta", ["occup_isco"], ["isco08"], "m:1",
             "join_key_names_differ"],
            ["merge", "isic_lookup.dta", ["industrycat_isic"], ["class4"],
             "m:1", "join_key_names_differ"],
        ],
        "left_out": [],
        "keys": [
            ["isco_lookup.dta", ["isco08"], "unique_primary_key_found",
             "occupation"],
            ["isic_lookup.dta", ["class4"], "unique_primary_key_found",
             "industry"],
            ["persons.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
        ],
    },
    "JOBS_U": {
        "master": "persons.dta",
        "master_key": ["hhid", "pid"],
        "append_key": ["hhid", "pid"],
        "steps": [
            ["merge", "isco_lookup.dta", ["occup_isco"], ["isco08"], "m:1",
             "join_key_names_differ"],
            ["merge", "isic_lookup.dta", ["industrycat_isic"], ["class4"],
             "m:1", "join_key_names_differ"],
        ],
        "left_out": [],
        "keys": [
            ["isco_lookup.dta", ["isco08"], "unique_primary_key_found",
             "occupation"],
            ["isic_lookup.dta", ["class4"], "unique_primary_key_found",
             "industry"],
            ["persons.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
        ],
    },
    "PERSON_FILES": {
        "master": "persons_jan.dta",
        "master_key": ["hhid", "pid"],
        "append_key": ["hhid", "pid", "month"],
        "steps": [
            ["append", "persons_feb.dta", ["hhid", "pid", "month"],
             ["hhid", "pid", "month"], "rows add", None],
            ["merge", "health.dta", ["hhid", "pid", "month"],
             ["hhid", "pid", "month"], "1:1", None],
        ],
        "left_out": [],
        "keys": [
            ["health.dta", ["hhid", "pid", "month"],
             "unique_primary_key_found", "person"],
            ["persons_feb.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
            ["persons_jan.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
        ],
    },
    "SHARED_NUMBER_MASTER": {
        "master": "hh.dta",
        "master_key": ["hhid"],
        "append_key": ["hhid"],
        "steps": [
            ["merge", "persons.dta", ["hhid"], ["hhid"], "1:m", None],
        ],
        "left_out": [],
        "keys": [
            ["hh.dta", ["hhid"], "unique_primary_key_found", "household"],
            ["persons.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
        ],
    },
    "SHARED_TEXT_MASTER": {
        "master": "hh.dta",
        "master_key": ["hhid"],
        "append_key": ["hhid"],
        "steps": [
            ["merge", "persons.dta", ["hhid"], ["hhid"], "1:m", None],
        ],
        "left_out": [],
        "keys": [
            ["hh.dta", ["hhid"], "unique_primary_key_found", "household"],
            ["persons.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
        ],
    },
    "SLICES": {
        "master": "persons_january.dta",
        "master_key": ["hhid", "pid"],
        "append_key": ["hhid", "pid", "month"],
        "steps": [
            ["append", "persons_february.dta", ["hhid", "pid", "month"],
             ["hhid", "pid", "month"], "rows add", None],
            ["append", "persons_april.dta", ["hhid", "pid", "month"],
             ["hhid", "pid", "month"], "rows add", None],
        ],
        "left_out": [],
        "keys": [
            ["persons_april.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
            ["persons_february.dta", ["hhid", "pid"],
             "unique_primary_key_found", "person"],
            ["persons_january.dta", ["hhid", "pid"],
             "unique_primary_key_found", "person"],
        ],
    },
    "THA": {
        "master": "lfs461.dta",
        "master_key": ["ea", "hhno", "mem_no"],
        "append_key": ["ea", "hhno", "mem_no"],
        "steps": [
            ["merge", "changwad_subnatid2_prev.dta", ["cwd"], ["subnatid2"],
             "m:1", "join_key_names_differ"],
        ],
        "left_out": [],
        "keys": [
            ["changwad_subnatid2_prev.dta", ["subnatid2"],
             "unique_primary_key_found", "crosswalk"],
            ["lfs461.dta", ["ea", "hhno", "mem_no"],
             "unique_primary_key_found", "person"],
        ],
    },
    "THA_NO_DO": {
        "master": "lfs461.dta",
        "master_key": ["ea", "hhno", "mem_no"],
        "append_key": ["ea", "hhno", "mem_no"],
        "steps": [],
        "left_out": [
            ["changwad_subnatid2_prev.dta", "needs_mapping_evidence"],
        ],
        "keys": [
            ["changwad_subnatid2_prev.dta", ["subnatid2"],
             "unique_primary_key_found", "crosswalk"],
            ["lfs461.dta", ["ea", "hhno", "mem_no"],
             "unique_primary_key_found", "person"],
        ],
    },
    "THA_U": {
        "master": "lfs461.dta",
        "master_key": ["ea", "hhno", "mem_no"],
        "append_key": ["ea", "hhno", "mem_no"],
        "steps": [
            ["merge", "changwad_subnatid2_prev.dta", ["cwd"], ["subnatid2"],
             "m:1", "join_key_names_differ"],
        ],
        "left_out": [],
        "keys": [
            ["changwad_subnatid2_prev.dta", ["subnatid2"],
             "unique_primary_key_found", "crosswalk"],
            ["lfs461.dta", ["ea", "hhno", "mem_no"],
             "unique_primary_key_found", "person"],
        ],
    },
    "TWO_ROSTERS": {
        "master": "hh.dta",
        "master_key": ["hhid"],
        "append_key": ["hhid"],
        "steps": [
            ["merge", "dwell.dta", ["hhid"], ["hhid"], "1:m", None],
        ],
        "left_out": [
            ["persons.dta", "unsafe_many_to_many"],
        ],
        "keys": [
            ["dwell.dta", ["hhid", "dwellno"], "unique_primary_key_found",
             "household"],
            ["hh.dta", ["hhid"], "unique_primary_key_found", "household"],
            ["persons.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
        ],
    },
    "TYPE_MISMATCH": {
        "master": "hh.dta",
        "master_key": ["hhid"],
        "append_key": ["hhid"],
        "steps": [
            ["merge", "persons.dta", ["hhid"], ["hhid"], "1:m", None],
        ],
        "left_out": [],
        "keys": [
            ["hh.dta", ["hhid"], "unique_primary_key_found", "household"],
            ["persons.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
        ],
    },
    "USING_ONLY": {
        "master": "hh.dta",
        "master_key": ["hhid"],
        "append_key": ["hhid"],
        "steps": [
            ["merge", "persons.dta", ["hhid"], ["hhid"], "1:m", None],
        ],
        "left_out": [],
        "keys": [
            ["hh.dta", ["hhid"], "unique_primary_key_found", "household"],
            ["persons.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
        ],
    },
    "ZERO_PADDED": {
        "master": "dwell.dta",
        "master_key": ["hhid"],
        "append_key": ["hhid"],
        "steps": [
            ["merge", "hh.dta", ["hhid"], ["hhid"], "1:1", None],
            ["merge", "persons.dta", ["hhid"], ["hhid"], "1:m", None],
        ],
        "left_out": [],
        "keys": [
            ["dwell.dta", ["hhid"], "unique_primary_key_found", "household"],
            ["hh.dta", ["hhid"], "unique_primary_key_found", "household"],
            ["persons.dta", ["hhid", "pid"], "unique_primary_key_found",
             "person"],
        ],
    },
}


class TestTheFixturesPlanAsAt6fa9853(unittest.TestCase):
    """The flags change no plan when the model keeps the same universes
    and finds the same keys."""

    @classmethod
    def setUpClass(cls):
        cls.results = {name: run_case(name) for name in CASES}

    def test_the_plans_are_the_plans_of_6fa9853(self):
        self.assertEqual(22, len(CASES))
        self.assertEqual(set(CASES), set(PLANS_AT_6FA9853))
        for name in CASES:
            with self.subTest(case=name):
                self.assertEqual(PLANS_AT_6FA9853[name],
                                 plan_of(self.results[name]))

    def test_every_submitted_record_carries_its_path(self):
        """New at 2026-09-18. Every key the scripted agent submitted has a
        test plan and a path that ends in the submission, and each step
        of the path carries a reason."""
        checked = 0
        for name, result in self.results.items():
            for record in result["keys"]:
                if not record["key"]:
                    continue
                with self.subTest(case=name, dataset=record["dataset"]):
                    self.assertTrue(record["test_plan"])
                    path = record["path"]
                    self.assertEqual("submit_key", path[-1]["tool"])
                    self.assertEqual(record["key"], path[-1]["columns"])
                    self.assertTrue(all(step["reason"] for step in path))
                    checked += 1
        self.assertGreater(checked, 30)


if __name__ == "__main__":
    unittest.main()
