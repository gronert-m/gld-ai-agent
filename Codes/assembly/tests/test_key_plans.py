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

CHANGED (2026-09-19, every U dataset joins the master on a join the key
agent submitted and the code measured). Every plan shape now carries
no_join, the U datasets with no join, and the plans are compared with
it. Nineteen of the 22 plans are the plans of 6fa9853. Three change, and
the table holds the new plan of each:

  * THA_NO_DO. Without the do-file line, 6fa9853 left the crosswalk out
    with needs_mapping_evidence, because no rule could pair cwd with
    subnatid2. The model now decides the join by meaning: the scripted
    agent pairs the geography columns, the measurement refuses reg =
    subnatid2 (no shared value) and accepts cwd = subnatid2 (m:1). The
    crosswalk is merged, as in THA with the do-file.
  * ALT_NO_DO, the anti-overfit case, for the same reason: prov_code =
    subnatid1 is submitted by meaning and measured m:1, and the lookup is
    merged, as in ALT with the do-file.
  * TWO_ROSTERS. The second roster was left out as unsafe_many_to_many.
    A U dataset is never left out now: its join, hhid, was measured 1:m
    against hh.dta, but after dwell.dta joins 1:m the running master
    repeats hhid, so the join does not fit. The plan is incomplete and
    names persons.dta in no_join with join_does_not_fit.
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
        "no_join": [[g["dataset"], g["status"]]
                    for g in result.get("no_join") or []],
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
        "no_join": [],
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
        "steps": [
            ["merge", "prov_lookup.dta", ["prov_code"], ["subnatid1"], "m:1",
             "join_key_names_differ"],
        ],
        "left_out": [],
        "no_join": [],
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
        "no_join": [],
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
        "no_join": [],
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
        "no_join": [],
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
    # CHANGED (2026-09-19, the best key). The scripted agent measured
    # hhid, then hhid region, and neither is unique. The two leave the
    # same duplicate rows, and the owner's rule keeps the best key: the
    # fewest duplicate rows, then the fewest columns. So the key of
    # people.dta is hhid, and the master key and the key after the
    # appends follow it. The merge of hh.dta does not change.
    "DUPLICATED_MASTER": {
        "master": "people.dta",
        "master_key": ["hhid"],
        "append_key": ["hhid"],
        "steps": [
            ["merge", "hh.dta", ["hhid"], ["hhid"], "1:1", None],
        ],
        "left_out": [],
        "no_join": [],
        "keys": [
            ["hh.dta", ["hhid"], "unique_primary_key_found", "household"],
            ["people.dta", ["hhid"],
             "candidates_measured_not_unique", "household"],
        ],
    },
    # CHANGED (2026-09-19, the best key). The scripted agent grew the key
    # to psu hhno line month region, and no set is unique. month and
    # region split nothing, so psu hhno line leaves the same 40
    # duplicate rows with fewer columns. The owner's rule keeps the best
    # key: the fewest duplicate rows, then the fewest columns.
    "EXPLAINED": {
        "master": "roster.dta",
        "master_key": ["psu", "hhno", "line"],
        "append_key": ["psu", "hhno", "line"],
        "steps": [],
        "left_out": [],
        "no_join": [],
        "keys": [
            ["roster.dta", ["psu", "hhno", "line"],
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
        "no_join": [],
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
        "no_join": [],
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
        "no_join": [],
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
        "no_join": [],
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
        "no_join": [],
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
        "no_join": [],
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
        "no_join": [],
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
        "no_join": [],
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
        "no_join": [],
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
        "steps": [
            ["merge", "changwad_subnatid2_prev.dta", ["cwd"], ["subnatid2"],
             "m:1", "join_key_names_differ"],
        ],
        "left_out": [],
        "no_join": [],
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
        "no_join": [],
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
        "left_out": [],
        "no_join": [
            ["persons.dta", "join_does_not_fit"],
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
        "no_join": [],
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
        "no_join": [],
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
        "no_join": [],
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
        test plan and a path that holds the submission, and each step
        of the path carries a reason.

        CHANGED (2026-09-19). The path ended in submit_key. A U dataset
        now also submits its join after its key, so the path holds the
        submit_key step, and every step after it is a submit_join step.
        The test finds the last submit_key and checks both.

        CHANGED (2026-09-19, the best key). When no measured key is
        unique, the record keeps the best key the agent measured, which
        can be shorter than the one it submitted. The submission then
        stays in submitted_key, and the kept key is one the path
        measured. The test checks the submission against the last
        submit_key in that case."""
        checked = 0
        for name, result in self.results.items():
            for record in result["keys"]:
                if not record["key"]:
                    continue
                with self.subTest(case=name, dataset=record["dataset"]):
                    self.assertTrue(record["test_plan"])
                    path = record["path"]
                    keyed = [step for step in path
                             if step["tool"] == "submit_key"]
                    self.assertTrue(keyed)
                    if record.get("chosen_by_code"):
                        self.assertEqual(record["submitted_key"],
                                         keyed[-1]["columns"])
                        self.assertIn(record["key"],
                                      [step["columns"] for step in path
                                       if step["tool"] == "measure_key"])
                    else:
                        self.assertEqual(record["key"],
                                         keyed[-1]["columns"])
                    after = path[path.index(keyed[-1]) + 1:]
                    self.assertTrue(all(step["tool"] == "submit_join"
                                        for step in after))
                    self.assertTrue(all(step["reason"] for step in path))
                    checked += 1
        self.assertGreater(checked, 30)

    def test_every_merge_is_a_submitted_join(self):
        """New at 2026-09-19. Every merge step of every plan is the join
        the key agent submitted and the code accepted, and every U dataset
        is merged or named in no_join."""
        for name, result in self.results.items():
            keys = {k["dataset"]: k for k in result["keys"]}
            merged = set()
            for step in result["steps"]:
                if step["operation"] != "merge":
                    continue
                with self.subTest(case=name, dataset=step["input"]):
                    join = keys[step["input"]]["join"]
                    self.assertEqual(join["master_columns"],
                                     step["left_key"])
                    self.assertEqual(join["columns"], step["right_key"])
                    self.assertEqual(join["master_columns"],
                                     step["join"]["master_columns"])
                    merged.add(step["input"])
            used = {k["dataset"] for k in result["keys"]
                    if k.get("position") == key_agent.USED}
            missing = {g["dataset"] for g in result["no_join"]}
            with self.subTest(case=name):
                self.assertEqual(used, merged | missing)
                self.assertFalse(merged & missing)


if __name__ == "__main__":
    unittest.main()
