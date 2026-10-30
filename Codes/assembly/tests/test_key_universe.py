"""Tests for the identification universe: the model chooses the candidates.

The owner's request: "the universe of variables for candidate should use
LLM". The key agent's model reads every variable of a dataset (metadata
only) and submits the variables that identify or locate a record. Key
measurement works inside that universe. Three hard vetoes stay in code and
only stop a column, and a person can overrule them.

CHANGED (2026-09-18, flags). The owner approved: "Word checks become
flags. Only measured facts block." The tests of the vetoes read from
words now assert flags, and the tests of the decimal columns still assert
refusals. Each changed test says so in a note that starts with
"CHANGED (2026-09-18".

No model and no network: a scripted agent submits the universe a careful
reader would. Every test runs the real session, the real vetoes, the real
measurements, the real links and the real plan. The tests run in BOTH
directions: a column the owner's design lets in enters, and a column a
veto stops stays out whatever the agent says.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd
import pyreadstat

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import agent_fakes as fakes  # noqa: E402
import assembly  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import key_columns as kc  # noqa: E402
import key_tools  # noqa: E402
import link_evidence  # noqa: E402
import link_fixtures as lf  # noqa: E402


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


def assemble(root: Path, builder, stata_of, answer, *, runner=None) -> dict:
    """Build, classify, find the keys and the links, and assemble."""
    survey = builder(root)
    stata = stata_of(survey)
    out = Path(root) / f"out-{survey.name}"
    out.mkdir(parents=True, exist_ok=True)
    records = dc.collect_facts(stata)
    classification = dc.classify(survey.name, records, out,
                                 FakeAdapter(answer))
    reader = key_tools.DatasetReader(stata)
    session = key_agent.KeySession(reader, reader.names())
    agent = runner(session) if runner else fakes.GreedySearch(session)
    result = assembly.run(survey.name, stata, out, classification, agent,
                          records=records, confirm=lambda lines: True,
                          reader=reader, session=session)
    return {"survey": survey, "stata": stata, "out": out, "result": result,
            "reader": reader, "session": session, "runner": agent}


def session_with_context(stata: Path, survey: Path, answer: dict,
                         **options) -> key_agent.KeySession:
    """A session with the classification roles and the do-file evidence."""
    reader = key_tools.DatasetReader(stata)
    session = key_agent.KeySession(reader, reader.names(), **options)
    roles = {}
    for row in answer["datasets"]:
        words = row["classification"].replace("-", "_").split()
        roles[row["file"]] = next((w for w in words
                                   if w in kc.DATASET_ROLES),
                                  kc.OBSERVATIONAL)
    session.set_context(roles, link_evidence.partners(
        link_evidence.mappings(survey)))
    return session


def plan_summary(result: dict) -> dict:
    """The shape of a plan, as 1b1a186 wrote it for the same fixture.

    CHANGED. The summary held "run_rows", the row count of the pandas run
    of the plan. The other build removes that run from assembly.run, so
    the field is gone after the merge. The plan fields that remain (the
    master, the keys, the steps, the links and the datasets left out)
    prove that the plans are equal.
    """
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


def row(name, role, reason):
    return {"variable": name, "role": role, "reason": reason}


# ---------------------------------------------------------------------------
# the universes a careful reader submits for the three named fixtures
# ---------------------------------------------------------------------------

THA_UNIVERSE = {
    lf.THA_MASTER_FILE: [
        row("ea", kc.SAMPLING_UNIT, "the label says enumeration area"),
        row("hhno", kc.HOUSEHOLD, "the label says household number"),
        row("mem_no", kc.PERSON_LINE, "the label says member number, the "
                                      "roster line"),
        row("reg", kc.GEOGRAPHY, "the label says region, 5 codes"),
        row("cwd", kc.GEOGRAPHY, "changwad is the Thai province; 76 "
                                 "whole-number codes")],
    lf.THA_CROSSWALK: [
        row("subnatid2", kc.GEOGRAPHY, "the GLD name of the second "
                                       "subnational level"),
        row("subnatid2_prev", kc.GEOGRAPHY, "the previous coding of that "
                                            "level")],
}

JOBS_UNIVERSE = {
    lf.JOB_PERSONS: [
        row("hhid", kc.HOUSEHOLD, "the label says household identifier"),
        row("pid", kc.PERSON_LINE, "the label says person line number"),
        row("industrycat_isic", kc.INDUSTRY_CODE,
            "ISIC code of the primary job; the survey holds an ISIC lookup"),
        row("occup_isco", kc.OCCUPATION_CODE,
            "ISCO code of the primary job; the survey holds an ISCO lookup")],
    lf.JOB_ISIC: [row("class4", kc.INDUSTRY_CODE,
                      "ISIC Rev.4 class, one row per class")],
    lf.JOB_ISCO: [row("isco08", kc.OCCUPATION_CODE,
                      "ISCO-08 unit group, one row per group")],
}

ALT_UNIVERSE = {
    lf.ALT_PERSONS: [
        row("psu", kc.SAMPLING_UNIT, "the label says primary sampling unit"),
        row("hhid", kc.HOUSEHOLD, "the label says household identifier"),
        row("pid", kc.PERSON_LINE, "the label says person line number"),
        row("prov_code", kc.GEOGRAPHY, "the label says province code")],
    lf.ALT_LOOKUP: [row("subnatid1", kc.GEOGRAPHY,
                        "the GLD name of the first subnational level")],
}

# The plans 1b1a186 built for the same three fixtures, read from a run of
# that commit's code on these fixtures. Point 7 asks for exactly these.
PLANS_AT_1B1A186 = {
    "THA": {
        "master": "lfs461.dta", "master_key": ["ea", "hhno", "mem_no"],
        "append_key": ["ea", "hhno", "mem_no"],
        "steps": [["merge", "changwad_subnatid2_prev.dta", ["cwd"],
                   ["subnatid2"], "m:1", "join_key_names_differ"]],
        "left_out": [],
        "keys": [["changwad_subnatid2_prev.dta", ["subnatid2"],
                  "unique_primary_key_found", "crosswalk"],
                 ["lfs461.dta", ["ea", "hhno", "mem_no"],
                  "unique_primary_key_found", "person"]]},
    "JOBS": {
        "master": "persons.dta", "master_key": ["hhid", "pid"],
        "append_key": ["hhid", "pid"],
        "steps": [["merge", "isco_lookup.dta", ["occup_isco"], ["isco08"],
                   "m:1", "join_key_names_differ"],
                  ["merge", "isic_lookup.dta", ["industrycat_isic"],
                   ["class4"], "m:1", "join_key_names_differ"]],
        "left_out": [],
        "keys": [["isco_lookup.dta", ["isco08"], "unique_primary_key_found",
                  "occupation"],
                 ["isic_lookup.dta", ["class4"], "unique_primary_key_found",
                  "industry"],
                 ["persons.dta", ["hhid", "pid"], "unique_primary_key_found",
                  "person"]]},
    "ALT": {
        "master": "persons.dta", "master_key": ["psu", "hhid", "pid"],
        "append_key": ["psu", "hhid", "pid"],
        "steps": [["merge", "prov_lookup.dta", ["prov_code"], ["subnatid1"],
                   "m:1", "join_key_names_differ"]],
        "left_out": [],
        "keys": [["persons.dta", ["psu", "hhid", "pid"],
                  "unique_primary_key_found", "person"],
                 ["prov_lookup.dta", ["subnatid1"],
                  "unique_primary_key_found", "geography"]]},
}


class TestTheNamedFixturesPlanAsBefore(unittest.TestCase):
    """Point 7. The THA case, the jobs fixture and the anti-overfit
    fixture plan exactly as at 1b1a186, when the scripted agent submits
    the universe a careful reader would."""

    def check(self, name, builder, stata_of, answer, universe):
        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp), builder, stata_of, answer,
                             runner=lambda session: fakes.GreedySearch(
                                 session, universe=universe))
        # CHANGED. The other build removes the pandas run from
        # assembly.run, so after the merge the result has no "run". The
        # check reads the plan without it, as the merged code returns it.
        plan = {k: v for k, v in built["result"].items() if k != "run"}
        self.assertEqual(PLANS_AT_1B1A186[name], plan_summary(plan))
        return built

    def test_the_tha_case(self):
        built = self.check("THA", lf.build_tha, lf.tha_stata_dir,
                           lf.THA_ANSWER, THA_UNIVERSE)
        step = built["result"]["steps"][0]
        self.assertIn("gen subnatid2 = cwd", step["link"]["evidence"])

    def test_the_jobs_fixture(self):
        self.check("JOBS", lf.build_jobs, lf.job_stata_dir, lf.JOB_ANSWER,
                   JOBS_UNIVERSE)

    def test_the_anti_overfit_fixture(self):
        self.check("ALT", lf.build_alt, lf.alt_stata_dir, lf.ALT_ANSWER,
                   ALT_UNIVERSE)


# ---------------------------------------------------------------------------
# the owner's case: municipal or non-municipal is part of the design
# ---------------------------------------------------------------------------

AREA_UNIVERSE = {
    lf.AREA_HOUSEHOLDS: [
        row("psu", kc.SAMPLING_UNIT, "the label says primary sampling unit"),
        row("area", kc.AREA_TYPE, "labelled Area, with the categories "
                                  "Municipal and Non-municipal: the area "
                                  "type of the design"),
        row("hhno", kc.HOUSEHOLD, "the label says household number")],
    lf.AREA_PERSONS: [
        row("psu", kc.SAMPLING_UNIT, "the label says primary sampling unit"),
        row("area", kc.AREA_TYPE, "labelled Area, with the categories "
                                  "Municipal and Non-municipal"),
        row("hhno", kc.HOUSEHOLD, "the label says household number"),
        row("line", kc.PERSON_LINE, "the label says line number")],
}


class TestTheAreaTypeEntersOnTheModelsReason(unittest.TestCase):
    """Point 7. "Area" with the categories Municipal and Non-municipal
    enters the universe on the agent's reason, and it is part of the
    unique key because the data says so. The old word list refused it,
    and no key of that file was unique."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.built = assemble(Path(cls._tmp.name), lf.build_area,
                             lf.area_stata_dir, lf.AREA_ANSWER,
                             runner=lambda session: fakes.GreedySearch(
                                 session, universe=AREA_UNIVERSE))
        cls.result = cls.built["result"]
        cls.keys = {k["dataset"]: k for k in cls.result["keys"]}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_area_is_in_the_unique_key(self):
        record = self.keys[lf.AREA_HOUSEHOLDS]
        self.assertEqual(["psu", "area", "hhno"], record["key"])
        self.assertTrue(record["unique"])
        self.assertEqual("unique_primary_key_found", record["status"])
        # The data says so: the key without the area repeats.
        self.assertEqual([["psu"], ["psu", "area"]],
                         [r["key"] for r in record["rejected"]])
        without = key_tools.measure_key(self.built["reader"],
                                        lf.AREA_HOUSEHOLDS, ["psu", "hhno"])
        self.assertFalse(without["unique"])
        self.assertEqual(["psu", "area", "hhno", "line"],
                         self.keys[lf.AREA_PERSONS]["key"])

    def test_the_universe_table_carries_the_models_reason(self):
        """CHANGED (2026-09-18, flags). The row's "veto" field is "block"
        now, and the row has a "flags" list. The area has neither."""
        table = {r["variable"]: r
                 for r in self.keys[lf.AREA_HOUSEHOLDS]["universe"]}
        self.assertEqual(["psu", "area", "hhno"], list(table))
        area = table["area"]
        self.assertEqual(kc.AREA_TYPE, area["role"])
        self.assertIn("Municipal and Non-municipal", area["reason"])
        self.assertEqual("model", area["source"])
        self.assertTrue(area["may_key"])
        self.assertEqual("", area["block"])
        self.assertEqual([], area["flags"])
        self.assertEqual("area_type", area["concept"])

    def test_the_plan_joins_on_the_area(self):
        step = next(s for s in self.result["steps"]
                    if s["input"] == lf.AREA_HOUSEHOLDS)
        self.assertEqual(["psu", "area", "hhno"], step["key"])
        self.assertEqual("m:1", step["expected"])
        self.assertEqual([], self.result["left_out"])

    def test_the_model_saw_the_categories_and_no_veto_on_the_area(self):
        text = self.built["runner"].turns[0]
        line = next(l for l in text.splitlines()
                    if l.strip().startswith("area |"))
        self.assertIn("categories: 1 = Municipal; 2 = Non-municipal", line)
        self.assertNotIn("never", line)

    def test_the_report_on_disk_carries_the_universe(self):
        """CHANGED (2026-09-18, flags). The field "veto" became "block",
        and "flags" was added."""
        blob = json.loads((self.built["out"] / assembly.JSON_NAME)
                          .read_text())
        record = next(k for k in blob["keys"]
                      if k["dataset"] == lf.AREA_HOUSEHOLDS)
        self.assertEqual({"variable", "role", "reason", "source", "concept",
                          "may_key", "may_join", "block", "flags",
                          "person_decision"},
                         set(record["universe"][0]))
        self.assertEqual(["psu", "area", "hhno"],
                         [r["variable"] for r in record["universe"]])


class TestAnOpaqueIdentifierEntersOnAReason(unittest.TestCase):
    """Point 7. ``v107`` has no label and a name that says nothing. The
    agent reads its counts and puts it in the universe with a reason, and
    it keys the file. The old word list refused it."""

    def test_v107_keys_the_file(self):
        universe = {lf.OPQ_FILE: [row(
            "v107", kc.HOUSEHOLD,
            "no label, but 400 distinct whole numbers in 400 rows and no "
            "missing value: the household serial")]}
        with tempfile.TemporaryDirectory() as tmp:
            survey = lf.build_opaque(Path(tmp))
            reader = key_tools.DatasetReader(lf.opaque_stata_dir(survey))
            session = key_agent.KeySession(reader, reader.names())
            runner = fakes.GreedySearch(session, universe=universe)
            result = key_agent.run_key_agent(session, runner, "OPQ")
        record = result["datasets"][0]
        self.assertEqual(["v107"], record["key"])
        self.assertTrue(record["unique"])
        self.assertEqual("household", record["level"])
        self.assertEqual("model", record["universe"][0]["source"])
        self.assertIn("400 distinct", record["universe"][0]["reason"])
        # The rent column never entered: the model left it out, and a veto
        # would have stopped it anyway.
        self.assertEqual(["v107"],
                         [r["variable"] for r in record["universe"]])


# ---------------------------------------------------------------------------
# the three hard vetoes, and the person's decision
# ---------------------------------------------------------------------------


class TestEachBlockHoldsAndEachFlagIsShown(unittest.TestCase):
    """Point 7. The agent puts sex and age in a person key, a decimal
    household serial, and "Monthly pay (pesos)" under the name q31.

    CHANGED (2026-09-18, flags). The class was
    TestEachVetoRefusesWhateverTheAgentSays, and it asserted that each
    of the four columns was refused. sex and age are flags now: they are
    measured, and the answers name their flags. hh_serial2 and q31 hold
    decimal values, so the measured block still refuses both, whatever
    the agent says, and a person's decision is the only way past it."""

    CARELESS = [
        row("psu", kc.SAMPLING_UNIT, "primary sampling unit"),
        row("area", kc.AREA_TYPE, "Municipal and Non-municipal"),
        row("hhno", kc.HOUSEHOLD, "household number"),
        row("line", kc.PERSON_LINE, "line number"),
        row("sex", kc.PERSON_LINE, "two codes per household member"),
        row("age", kc.PERSON_LINE, "separates the members"),
        row("hh_serial2", kc.HOUSEHOLD, "the label says household serial"),
        row("q31", kc.INTERVIEW, "a distinct number per person")]

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.survey = lf.build_area(Path(cls._tmp.name))
        cls.stata = lf.area_stata_dir(cls.survey)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def session(self, **options):
        session = session_with_context(self.stata, self.survey,
                                       lf.AREA_ANSWER, **options)
        session.dispatch("submit_universe", {"dataset": lf.AREA_PERSONS,
                                             "variables": self.CARELESS})
        return session

    def measure(self, session, columns):
        return session.dispatch("measure_key", {"dataset": lf.AREA_PERSONS,
                                                "columns": columns})

    def test_the_answer_to_the_submission_names_each_flag_and_block(self):
        """CHANGED (2026-09-18, flags). Was
        test_the_answer_to_the_submission_names_each_veto. sex and age
        were "never in its primary key"; they are marked "flag" and they
        are usable. q31 was "never a key, the label says ..."; its decimal
        values block it first now, so it reads "never a key, the values
        say ..."."""
        session = session_with_context(self.stata, self.survey,
                                       lf.AREA_ANSWER)
        answer = session.dispatch("submit_universe", {
            "dataset": lf.AREA_PERSONS, "variables": self.CARELESS})
        self.assertIn("sex [person line]: flag, the name says it is the sex "
                      "of the person", answer)
        self.assertIn("age [person line]: flag, the name says it is the age "
                      "of the person", answer)
        self.assertIn("hh_serial2 [household]: never a key, the values say",
                      answer)
        self.assertIn("q31 [interview]: never a key, the values say", answer)
        self.assertEqual(["psu", "area", "hhno", "line", "sex", "age"],
                         session.allowed_names(lf.AREA_PERSONS))

    def test_sex_and_age_are_measured_with_their_flags(self):
        """CHANGED (2026-09-18, flags). Was
        test_sex_and_age_never_enter_a_person_key, which asserted a
        refusal and no measurement. The owner's design measures a flagged
        column and names the flag in the answer."""
        session = self.session()
        for column, said in (("sex", "sex of the person"),
                             ("age", "age of the person")):
            with self.subTest(column=column):
                answer = json.loads(self.measure(
                    session, ["psu", "area", "hhno", column]))
                self.assertEqual(288, answer["rows"])
                self.assertEqual([column], [r["column"] for r in
                                            answer["flagged_columns"]])
                self.assertIn(said, answer["flagged_columns"][0]["flags"][0])
        self.assertEqual(2, session.measurement_count)

    def test_a_decimal_column_is_never_a_key(self):
        session = self.session()
        answer = self.measure(session, ["hh_serial2", "line"])
        self.assertIn("hh_serial2 is refused", answer)
        self.assertIn("fractional part", answer)
        self.assertEqual(0, session.measurement_count)

    def test_monthly_pay_with_decimals_is_never_a_key(self):
        """CHANGED (2026-09-18, flags). Was
        test_monthly_pay_is_never_a_key, which asserted the words "the
        label says it is an amount of money" in the refusal. The label's
        money words are a flag now. q31 holds decimal values, so the
        measured block refuses it, and the refusal says "fractional
        part"."""
        session = self.session()
        answer = self.measure(session, ["psu", "q31"])
        self.assertIn("q31 is refused", answer)
        self.assertIn("fractional part", answer)
        answer = session.dispatch("compare_columns", {
            "file_a": lf.AREA_PERSONS, "file_b": lf.AREA_PERSONS,
            "column": "q31"})
        self.assertIn("q31 is refused", answer)
        self.assertEqual(0, session.measurement_count)

    def test_a_new_role_or_a_resubmission_does_not_get_past_a_block(self):
        """CHANGED (2026-09-18, flags). Was
        test_a_new_role_or_a_resubmission_does_not_get_past_a_veto, on
        age. age is a flag now. The test runs on hh_serial2, which the
        measured block stops."""
        session = self.session()
        for role in kc.UNIVERSE_ROLES:
            session.dispatch("submit_universe", {
                "dataset": lf.AREA_PERSONS,
                "variables": [row("hh_serial2", role, "try again")]})
            self.assertIn("hh_serial2 is refused",
                          self.measure(session, ["hh_serial2"]))
        self.assertEqual(0, session.measurement_count)

    def test_the_persons_decision_is_the_only_way_past(self):
        """CHANGED (2026-09-18, flags). The person's decisions were on age
        and q31, and the test asserted that sex stayed refused. age and
        sex need no decision now. The decision is on q31, and hh_serial2,
        which no person allowed, stays refused."""
        session = self.session(overrides={(lf.AREA_PERSONS, "q31")})
        answer = json.loads(self.measure(session,
                                         ["psu", "area", "hhno", "age"]))
        self.assertEqual(288, answer["rows"])
        self.assertEqual(1, session.measurement_count)
        json.loads(self.measure(session, ["q31"]))
        self.assertEqual(2, session.measurement_count)
        # The decision is per column: hh_serial2 stays refused.
        self.assertIn("hh_serial2 is refused",
                      self.measure(session, ["hh_serial2"]))
        table = {r["variable"]: r
                 for r in session.universe_table(lf.AREA_PERSONS)}
        self.assertTrue(table["q31"]["may_key"])
        self.assertTrue(table["q31"]["person_decision"].startswith(
            "person's decision"))
        self.assertEqual("", table["hh_serial2"]["person_decision"])
        self.assertFalse(table["hh_serial2"]["may_key"])

    def test_a_person_can_add_a_column_the_model_left_out(self):
        session = session_with_context(
            self.stata, self.survey, lf.AREA_ANSWER,
            overrides=[{"dataset": lf.AREA_HOUSEHOLDS, "column": "income"}])
        session.dispatch("submit_universe", {
            "dataset": lf.AREA_HOUSEHOLDS,
            "variables": AREA_UNIVERSE[lf.AREA_HOUSEHOLDS]})
        table = {r["variable"]: r
                 for r in session.universe_table(lf.AREA_HOUSEHOLDS)}
        self.assertEqual("person", table["income"]["source"])
        self.assertIn("person's decision", table["income"]["person_decision"])
        self.assertIn("income", session.allowed_names(lf.AREA_HOUSEHOLDS))

    def test_the_view_marks_the_flags_the_blocks_and_the_decision(self):
        """CHANGED (2026-09-18, flags). Was
        test_the_view_marks_the_vetoes_and_the_persons_decision. sex was
        marked "never in the primary key: ..."; it is marked "flag: ..."
        with the same reason. The person's decision is on q31 in place of
        age, because age carries a flag and no block. The four design
        columns carry no mark at all."""
        session = session_with_context(
            self.stata, self.survey, lf.AREA_ANSWER,
            overrides={(lf.AREA_PERSONS, "q31")})
        lines = {l.split(" | ")[0].strip(): l for l in key_agent
                 .variable_view_text(session, lf.AREA_PERSONS)}
        self.assertIn("flag: the name says it is the sex of the person",
                      lines["sex"])
        self.assertIn("flag: the name says it is the age of the person",
                      lines["age"])
        self.assertIn("never a key: the values say", lines["hh_serial2"])
        self.assertIn("person's decision: the person allowed it",
                      lines["q31"])
        self.assertIn("flag: the label says it is an amount of money",
                      lines["q31"])
        for name in ("psu", "area", "hhno", "line"):
            self.assertNotIn("never", lines[name], name)
            self.assertNotIn("flag:", lines[name], name)

    def test_run_key_agent_takes_the_persons_decisions(self):
        """CHANGED (2026-09-18, flags). The decision was on age. age needs
        none now, so the decision is on hh_serial2, and its universe row
        says so."""
        session = session_with_context(self.stata, self.survey,
                                       lf.AREA_ANSWER)
        runner = fakes.GreedySearch(
            session, universe={lf.AREA_PERSONS: self.CARELESS,
                               lf.AREA_HOUSEHOLDS:
                                   AREA_UNIVERSE[lf.AREA_HOUSEHOLDS]},
            order={lf.AREA_PERSONS: ["psu", "area", "hhno", "age"]})
        result = key_agent.run_key_agent(
            session, runner, "ARE",
            overrides={(lf.AREA_PERSONS, "hh_serial2")})
        self.assertEqual([{"dataset": lf.AREA_PERSONS,
                           "column": "hh_serial2",
                           "decision": "person's decision"}],
                         result["person_decisions"])
        record = next(r for r in result["datasets"]
                      if r["dataset"] == lf.AREA_PERSONS)
        serial = next(r for r in record["universe"]
                      if r["variable"] == "hh_serial2")
        self.assertIn("person's decision", serial["person_decision"])

    # -- a caller's own list of candidates ----------------------------------

    BLOCK_WORDS = {"hh_serial2": "fractional part",
                   "q31": "fractional part"}

    def explain(self, session, key, allowed):
        return key_tools.explain_duplicates(
            session.reader, lf.AREA_PERSONS, key,
            dataset_role=session.role(lf.AREA_PERSONS),
            documented=session.documented, allowed=allowed)

    def test_a_callers_own_list_does_not_get_past_a_block(self):
        """NEW. key_tools.explain_duplicates runs the vetoes on every key
        column, also when the caller hands in its own list of candidates.
        The prep chat and later tools call it directly, and such a caller
        can put a vetoed column in its list by hand. Before the fix, the
        tool checked only that the column was in the list, so it measured
        age in a person key.

        CHANGED (2026-09-18, flags). Was
        test_a_callers_own_list_does_not_get_past_a_veto, on sex, age,
        hh_serial2 and q31. sex and age are flags now, so a caller's list
        with them is measured and the answer names the flag. The two
        decimal columns are still refused."""
        session = self.session()
        usable = session.candidates(lf.AREA_PERSONS)[0]
        for column, said in self.BLOCK_WORDS.items():
            with self.subTest(column=column):
                crafted = usable + [kc.Decision(column, True, kc.PERSON_LINE,
                                                "put in the list by hand")]
                with self.assertRaises(ValueError) as caught:
                    self.explain(session, ["psu", "area", "hhno", column],
                                 crafted)
                self.assertIn(f"{column} is refused as a key column of "
                              f"{lf.AREA_PERSONS}", str(caught.exception))
                self.assertIn(said, str(caught.exception))
        for column in ("sex", "age"):
            with self.subTest(column=column):
                found = self.explain(session,
                                     ["psu", "area", "hhno", column], usable)
                self.assertEqual([column], [r["column"] for r in
                                            found["flagged_columns"]])

    def test_a_callers_list_passes_a_block_on_the_persons_decision_only(self):
        """NEW. The person's decision still works through a caller's list:
        the session's entry for an overruled column carries it. The same
        entry without the person's decision is refused. Before the fix,
        the entry without the decision was measured too.

        CHANGED (2026-09-18, flags). Was
        test_a_callers_list_passes_a_veto_on_the_persons_decision_only,
        with the decision on age. age needs none now, so the decision is
        on hh_serial2, whose decimal values the block stops."""
        session = self.session(overrides={(lf.AREA_PERSONS, "hh_serial2")})
        usable = session.candidates(lf.AREA_PERSONS)[0]
        serial = next(found for found in usable
                      if found.column == "hh_serial2")
        self.assertTrue(serial.person_decision)
        key = ["psu", "area", "hhno", "hh_serial2"]
        found = self.explain(session, key, usable)
        self.assertEqual(key, found["key"])
        self.assertEqual(288, found["rows"])
        without = [d for d in usable if d.column != "hh_serial2"]
        with self.assertRaises(ValueError) as caught:
            self.explain(session, key,
                         without + [serial._replace(person_decision=False)])
        self.assertIn("fractional part", str(caught.exception))
        # The session's own tool gives the same counts, for one measurement.
        answer = json.loads(session.dispatch(
            "explain_duplicates", {"dataset": lf.AREA_PERSONS, "key": key}))
        answer.pop("measurements_left")
        self.assertEqual(found, answer)
        self.assertEqual(1, session.measurement_count)


class TestARepeatedLookupKeyIsExplainedInItsOwnRole(unittest.TestCase):
    """NEW. When the agent submits a key that is not unique, the session
    explains the duplicates for the record. The key tool now runs the
    vetoes itself, so the session must hand it the dataset's own role. An
    industry code may key an industry lookup, and it may not key a survey
    file. This test guards the record path: it passes before and after
    the fix, with the same counts."""

    def test_the_record_explains_a_repeated_industry_code(self):
        frame = pd.DataFrame({"class4": [1011.0, 1011.0, 1020.0, 1030.0],
                              "title": ["Meat", "Meat", "Fish", "Fruit"]})
        with tempfile.TemporaryDirectory() as tmp:
            stata = Path(tmp)
            pyreadstat.write_dta(frame, str(stata / "isic.dta"),
                                 column_labels={"class4": "ISIC Rev.4 class",
                                                "title": "Class title"})
            reader = key_tools.DatasetReader(stata)
            session = key_agent.KeySession(reader, reader.names())
            session.set_context({"isic.dta": kc.INDUSTRY_LOOKUP}, {})
            session.dispatch("submit_universe", {
                "dataset": "isic.dta",
                "variables": [row("class4", kc.INDUSTRY_CODE,
                                  "ISIC Rev.4 class, one row per class")]})
            # CHANGED (2026-09-18, flags). The same code was refused as a
            # key of a survey file. It carries the domain flag there now,
            # and no flag in its own lookup.
            in_survey = key_tools.decide_column(
                reader, "isic.dta", "class4", role=kc.INDUSTRY_CODE)
            self.assertTrue(in_survey.allowed)
            self.assertEqual([kc.DOMAIN_FLAG],
                             [f.kind for f in in_survey.flags])
            self.assertEqual((), session.decide("isic.dta", "class4").flags)
            answer = session.dispatch("submit_key", {
                "dataset": "isic.dta", "columns": ["class4"],
                "level": "household"})
            explained = json.loads(session.dispatch(
                "explain_duplicates", {"dataset": "isic.dta",
                                       "key": ["class4"]}))
        self.assertTrue(answer.startswith("recorded for isic.dta"), answer)
        record = session.submissions["isic.dta"]
        self.assertEqual(key_agent.NOT_UNIQUE, record["status"])
        self.assertEqual(1, record["duplicates"])
        self.assertEqual(
            {"exact_copies": explained["exact_copies"],
             "missing_key_collisions": explained["missing_key_collisions"],
             "missing_key_collisions_by_column":
                 explained["missing_key_collisions_by_column"],
             "other_collisions": explained["other_collisions"]},
            record["duplicates_explained"])
        self.assertEqual(1, explained["duplicates"])


# ---------------------------------------------------------------------------
# no universe from the model: the step stops, and no rule fills in
# ---------------------------------------------------------------------------


class SubmitsFor:
    """Submits the careful universe of the named datasets only, then
    solves every dataset it can."""

    def __init__(self, session, names):
        self.inner = fakes.GreedySearch(session)
        self.session = session
        self.names = set(names)

    def request_count(self):
        return self.inner.request_count()

    def run_turn(self, text):
        self.inner.turns.append(text)
        for name in self.session.datasets:
            if name in self.names and not self.session.has_universe(name):
                self.inner.submit_universe(name)
        for name in self.session.open_datasets():
            self.inner._solve(name)
        return "done"


class TestNoUniverseMeansNoKey(unittest.TestCase):
    """Point 2 and point 7. A dataset the model gave no universe gets the
    status no_universe_from_model, and no word list fills in."""

    def test_a_dataset_without_a_universe_stops_there(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp), lf.build_tha, lf.tha_stata_dir,
                             lf.THA_ANSWER,
                             runner=lambda session: SubmitsFor(
                                 session, [lf.THA_MASTER_FILE]))
            text = Path(built["result"]["do_file"]).read_text()
        result = built["result"]
        records = {k["dataset"]: k for k in result["keys"]}
        crosswalk = records[lf.THA_CROSSWALK]
        self.assertEqual("no_universe_from_model", crosswalk["status"])
        self.assertEqual([], crosswalk["key"])
        self.assertEqual([], crosswalk["universe"])
        self.assertEqual([], crosswalk["link_candidates"])
        self.assertEqual([], crosswalk["rejected"])
        self.assertIn("no rule filled in", crosswalk["note"])
        self.assertEqual("unique_primary_key_found",
                         records[lf.THA_MASTER_FILE]["status"])
        # The report says so.
        # CHANGED (2026-09-19, every U dataset needs a join). The crosswalk
        # was left out with the status no_universe_from_model. A U dataset
        # is never left out now: it has no join, the plan is incomplete,
        # and its reason carries the key status.
        self.assertEqual([], result["left_out"])
        self.assertEqual([[lf.THA_CROSSWALK, "no_join"]],
                         [[g["dataset"], g["status"]]
                          for g in result["no_join"]])
        self.assertIn("no_universe_from_model",
                      result["no_join"][0]["reason"])
        # CHANGED (2026-10-29, a dataset with no join is left out): the
        # status was "incomplete". The crosswalk is left out, and the
        # master alone may run. This run has no Stata.
        self.assertEqual("planned", result["status"])
        self.assertIn("status no_universe_from_model", text)
        self.assertEqual([lf.THA_CROSSWALK],
                         result["agent"]["no_universe_from_model"])
        # Nothing of the crosswalk was measured or joined.
        self.assertEqual([], result["steps"])
        self.assertEqual(
            0, len(built["session"].measurements[lf.THA_CROSSWALK]))

    def test_no_rule_fills_in_a_missing_universe(self):
        """The GLD names subnatid2 and subnatid2_prev were enough for the
        old allow list. Without the model's universe nothing is a
        candidate, for a key or for a link."""
        with tempfile.TemporaryDirectory() as tmp:
            survey = lf.build_tha(Path(tmp))
            session = session_with_context(lf.tha_stata_dir(survey), survey,
                                           lf.THA_ANSWER)
            self.assertEqual(([], []), session.candidates(lf.THA_CROSSWALK))
            self.assertEqual([], session.allowed_names(lf.THA_CROSSWALK))
            self.assertEqual([], session.link_candidates(lf.THA_CROSSWALK,
                                                         []))
            answer = session.dispatch("measure_key", {
                "dataset": lf.THA_CROSSWALK, "columns": ["subnatid2"]})
            self.assertIn("no identification universe yet", answer)
            self.assertEqual(0, session.measurement_count)

    def test_a_model_that_is_unavailable_gives_no_key_anywhere(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp), lf.build_tha, lf.tha_stata_dir,
                             lf.THA_ANSWER,
                             runner=lambda session: fakes.Boom())
        result = built["result"]
        self.assertEqual({"no_universe_from_model"},
                         {k["status"] for k in result["keys"]})
        self.assertEqual([], result["steps"])
        self.assertEqual([], result["links"])
        self.assertIn("no key was found for the master", result["reason"])

    def test_a_link_column_outside_the_universe_never_joins(self):
        """The do-file maps cwd to subnatid2, but the model left cwd out
        of the survey file's universe. The link needs a universe column,
        so the crosswalk is not joined, and no rule fills in.

        CHANGED (2026-09-19, every U dataset needs a join). The crosswalk
        was left out with needs_mapping_evidence. The key agent submits
        the join now. The scripted agent pairs the geography columns of
        its universes, reg = subnatid2, which shares no value and is
        refused. A join on cwd is refused because cwd is outside the
        universe. The plan names the crosswalk in no_join."""
        universe = dict(THA_UNIVERSE)
        universe[lf.THA_MASTER_FILE] = [
            r for r in THA_UNIVERSE[lf.THA_MASTER_FILE]
            if r["variable"] != "cwd"]
        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp), lf.build_tha, lf.tha_stata_dir,
                             lf.THA_ANSWER,
                             runner=lambda session: fakes.GreedySearch(
                                 session, universe=universe))
        result = built["result"]
        self.assertEqual([], result["steps"])
        self.assertEqual("no_join", result["no_join"][0]["status"])
        # CHANGED (2026-10-29, a dataset with no join is left out): the
        # status was "incomplete". This run has no Stata.
        self.assertEqual("planned", result["status"])
        self.assertNotIn("cwd", json.dumps(result["links"]))
        self.assertNotIn('"cwd"', json.dumps(result["no_join"]))
        answer = built["session"].dispatch("submit_join", {
            "dataset": lf.THA_CROSSWALK, "master_columns": ["cwd"],
            "columns": ["subnatid2"], "reason": "the do-file maps them"})
        self.assertIn("cwd is refused", answer)
        self.assertIn("not in the identification universe", answer)
        self.assertNotIn(lf.THA_CROSSWALK, built["session"].joins)


# ---------------------------------------------------------------------------
# the view: every variable, metadata only, and no word list's opinion
# ---------------------------------------------------------------------------


class TestTheViewCarriesNoAllowListOpinion(unittest.TestCase):
    """Point 2 and point 7. The view the model gets shows no role and no
    candidate list, and it treats a GLD-looking name like any other."""

    def test_an_allow_list_name_and_an_opaque_name_look_the_same(self):
        """Two files that differ only in one column's name. The old list
        read hhid as a household serial and refused v107. The view gives
        both the same line, apart from the name."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            values = [5001 + n for n in range(50)]
            pyreadstat.write_dta(pd.DataFrame({"hhid": values}),
                                 str(folder / "a.dta"))
            pyreadstat.write_dta(pd.DataFrame({"v107": values}),
                                 str(folder / "b.dta"))
            reader = key_tools.DatasetReader(folder)
            session = key_agent.KeySession(reader, reader.names())
            first = key_agent.variable_view_text(session, "a.dta")
            second = key_agent.variable_view_text(session, "b.dta")
        self.assertEqual([line.replace("hhid", "NAME") for line in first],
                         [line.replace("v107", "NAME") for line in second])

    def test_the_tha_prompt_shows_every_variable_and_no_role(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = lf.build_tha(Path(tmp))
            session = session_with_context(lf.tha_stata_dir(survey), survey,
                                           lf.THA_ANSWER)
            text = key_agent.opening_prompt(session, lf.THA_SURVEY)
        for column in list(lf.THA_LABELS) + ["subnatid2", "subnatid2_prev"]:
            self.assertRegex(text, rf"(?m)^  {column} \| ")
        variable_lines = [l for l in text.splitlines()
                          if re.match(r"^  \S+ \| ", l)]
        self.assertEqual(13, len(variable_lines))
        for line in variable_lines:
            fields = line.strip().split(" | ")
            # name, label, type, whole numbers, distinct, missing, and a
            # veto mark at most. No role, no candidate word.
            self.assertLessEqual(len(fields), 7, line)
            for role in kc.UNIVERSE_ROLES:
                self.assertNotIn(f"[{role}]", line)
            self.assertNotIn("candidate", line)
        cwd = next(l for l in variable_lines if l.startswith("  cwd |"))
        self.assertEqual("  cwd | changwad | double | whole numbers | "
                         "76 distinct | 0 missing", cwd)

    def test_the_decision_code_holds_no_allow_list(self):
        for gone in ("ALLOW_RULES", "_allowed_by_rules"):
            self.assertFalse(hasattr(kc, gone), gone)
        source = (HERE.parent / "key_agent.py").read_text()
        self.assertNotIn("ALLOW_RULES", source)


class TestThePromptCarriesMetadataAndNoValue(unittest.TestCase):
    """Point 6. Only names, labels, category texts and counts reach the
    prompt and the answers. The sentinels sit in data cells: the largest
    income, a note, the largest rent of the opaque file."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.area = lf.build_area(root / "a")
        cls.opaque = lf.build_opaque(root / "o")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_sentinels_are_in_the_data(self):
        reader = key_tools.DatasetReader(lf.area_stata_dir(self.area))
        frame = reader.frame(lf.AREA_HOUSEHOLDS)
        self.assertEqual(float(lf.SENTINEL_NUMBER), frame["income"].max())
        self.assertIn(lf.SENTINEL_TEXT, set(frame["note"]))

    def test_the_prompt_carries_value_labels_and_counts_and_no_value(self):
        for survey, stata, answer in (
                (self.area, lf.area_stata_dir(self.area), lf.AREA_ANSWER),
                (self.opaque, lf.opaque_stata_dir(self.opaque),
                 {"datasets": [{"file": lf.OPQ_FILE,
                                "classification": "demog"}]})):
            session = session_with_context(stata, survey, answer)
            text = key_agent.opening_prompt(session, survey.name)
            with self.subTest(survey=survey.name):
                self.assertNotIn(lf.SENTINEL_TEXT, text)
                self.assertNotIn(str(lf.SENTINEL_NUMBER), text)
        session = session_with_context(lf.area_stata_dir(self.area),
                                       self.area, lf.AREA_ANSWER)
        text = key_agent.opening_prompt(session, lf.AREA_SURVEY)
        self.assertIn("categories: 1 = Municipal; 2 = Non-municipal", text)
        self.assertIn("categories: 1 = Male; 2 = Female", text)
        self.assertIn("income | Household income | double | not whole "
                      "numbers | 96 distinct | 0 missing", text)
        self.assertIn("note | Interviewer note | str", text)
        # No household number, sampling unit or amount appears as a value:
        # the numbers in a line are the counts.
        line = next(l for l in text.splitlines() if l.startswith("  psu |"))
        self.assertEqual("  psu | Primary sampling unit | double | whole "
                         "numbers | 12 distinct | 0 missing", line)

    def test_no_answer_or_record_carries_a_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = assemble(Path(tmp), lf.build_area, lf.area_stata_dir,
                             lf.AREA_ANSWER,
                             runner=lambda session: fakes.GreedySearch(
                                 session, universe=AREA_UNIVERSE))
            text = (json.dumps(built["result"], default=str)
                    + "\n".join(built["runner"].answers)
                    + "\n".join(built["runner"].turns)
                    + (built["out"] / assembly.MD_NAME).read_text())
        # The guard is worth nothing if no measurement was made.
        self.assertTrue(any('"distinct"' in answer
                            for answer in built["runner"].answers))
        self.assertTrue(any("recorded the identification universe" in answer
                            for answer in built["runner"].answers))
        self.assertNotIn(lf.SENTINEL_TEXT, text)
        self.assertNotIn(str(lf.SENTINEL_NUMBER), text)


# ---------------------------------------------------------------------------
# the tool itself
# ---------------------------------------------------------------------------


class TestSubmitUniverse(unittest.TestCase):
    """The new tool: what it records, what it refuses, what it costs."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.survey = lf.build_area(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def session(self):
        return session_with_context(lf.area_stata_dir(self.survey),
                                    self.survey, lf.AREA_ANSWER)

    def test_a_new_submission_replaces_the_old_one(self):
        session = self.session()
        session.dispatch("submit_universe", {
            "dataset": lf.AREA_HOUSEHOLDS,
            "variables": [row("psu", kc.SAMPLING_UNIT, "psu")]})
        self.assertEqual(["psu"], session.allowed_names(lf.AREA_HOUSEHOLDS))
        session.dispatch("submit_universe", {
            "dataset": lf.AREA_HOUSEHOLDS,
            "variables": AREA_UNIVERSE[lf.AREA_HOUSEHOLDS]})
        self.assertEqual(["psu", "area", "hhno"],
                         session.allowed_names(lf.AREA_HOUSEHOLDS))
        self.assertEqual(2, session.universe_submissions)

    def test_a_bad_entry_is_named_and_the_good_ones_are_kept(self):
        session = self.session()
        answer = session.dispatch("submit_universe", {
            "dataset": lf.AREA_HOUSEHOLDS, "variables": [
                row("psu", kc.SAMPLING_UNIT, "primary sampling unit"),
                row("ghost", kc.HOUSEHOLD, "not in the file"),
                row("hhno", "serial", "a role that does not exist"),
                row("area", kc.AREA_TYPE, "")]})
        self.assertIn("'ghost' is not a variable", answer)
        self.assertIn("the role 'serial' is not one of", answer)
        self.assertIn("area: give a one-line reason", answer)
        self.assertEqual(["psu"], session.allowed_names(lf.AREA_HOUSEHOLDS))

    def test_nothing_valid_records_nothing(self):
        session = self.session()
        answer = session.dispatch("submit_universe", {
            "dataset": lf.AREA_HOUSEHOLDS,
            "variables": [row("ghost", kc.HOUSEHOLD, "not in the file")]})
        self.assertIn("Nothing was recorded", answer)
        self.assertFalse(session.has_universe(lf.AREA_HOUSEHOLDS))

    def test_an_empty_universe_is_an_answer(self):
        """The model says no variable identifies a record. The dataset
        has a universe, and it holds no candidate."""
        session = self.session()
        session.dispatch("submit_universe", {"dataset": lf.AREA_HOUSEHOLDS,
                                             "variables": []})
        self.assertTrue(session.has_universe(lf.AREA_HOUSEHOLDS))
        record = session.unsolved_record(lf.AREA_HOUSEHOLDS, "no key")
        self.assertEqual("no_allowed_candidate", record["status"])

    def test_the_universe_adds_no_paid_call(self):
        """The universe comes from the agent's own turns: one turn solves
        the whole survey, and every universe arrives through the tools of
        the same session."""
        session = self.session()
        runner = fakes.GreedySearch(session, universe=AREA_UNIVERSE)
        result = key_agent.run_key_agent(session, runner, lf.AREA_SURVEY)
        self.assertEqual(1, result["turns"])
        self.assertEqual(2, session.universe_submissions)
        self.assertEqual("every dataset has a key", result["stop_reason"])
        self.assertEqual("submit_universe",
                         key_agent.TOOL_SCHEMAS[0]["name"])
        schema = key_agent.TOOL_SCHEMAS[0]["input_schema"]
        self.assertEqual(list(kc.UNIVERSE_ROLES),
                         schema["properties"]["variables"]["items"]
                         ["properties"]["role"]["enum"])

    def test_the_system_prompt_puts_the_universe_first(self):
        text = key_agent.SYSTEM
        self.assertIn("THE IDENTIFICATION UNIVERSE", text)
        self.assertIn("submit_universe", text)
        self.assertLess(text.index("submit_universe"),
                        text.index("measure it"))
        self.assertIn("no word list fills in a dataset you skip", text)


if __name__ == "__main__":
    unittest.main()
